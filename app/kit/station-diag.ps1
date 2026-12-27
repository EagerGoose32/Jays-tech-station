# Repair kit diagnostics for Windows. Read-only: it looks at the hardware, saves a report on this stick.
$ErrorActionPreference = 'SilentlyContinue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$out = Join-Path $here 'reports'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$f = New-Object System.Collections.ArrayList
$cs = Get-CimInstance Win32_ComputerSystem
$bios = Get-CimInstance Win32_BIOS
$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$r = [ordered]@{ tool='station-diag'; version=2; source='windows'; when=(Get-Date -Format 's') }
$r.machine = [ordered]@{ maker=$cs.Manufacturer; model=$cs.Model; serial=$bios.SerialNumber;
  bios="$($bios.SMBIOSBIOSVersion) ($($bios.ReleaseDate))" }
$r.windows = [ordered]@{ name=$os.Caption; build=$os.BuildNumber; installed="$($os.InstallDate)";
  free_c_gb=[math]::Round((Get-PSDrive C).Free/1e9,1) }
$r.cpu = [ordered]@{ name=$cpu.Name.Trim(); threads=$cpu.NumberOfLogicalProcessors }
$mods = @(Get-CimInstance Win32_PhysicalMemory | ForEach-Object { [ordered]@{ gb=[math]::Round($_.Capacity/1GB,1); speed=$_.Speed; type=$_.PartNumber.Trim() } })
$r.ram = [ordered]@{ total_gb=[math]::Round($cs.TotalPhysicalMemory/1GB,1); modules=$mods }
$r.gpu = @(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name })
$disks = @()
foreach ($d in Get-PhysicalDisk) {
  $rel = $d | Get-StorageReliabilityCounter
  $kind = "$($d.MediaType)"; if ($d.BusType -eq 'NVMe') { $kind = 'NVMe SSD' }
  $sm = [ordered]@{ passed = ($d.HealthStatus -eq 'Healthy'); hours=$rel.PowerOnHours; temp_c=$rel.Temperature;
    life_left = $(if ($rel.Wear -ne $null) { 100 - $rel.Wear } else { $null });
    uncorrectable=$rel.ReadErrorsUncorrected }
  $name = "$($d.FriendlyName)"
  if ($d.HealthStatus -ne 'Healthy') { [void]$f.Add("Drive $name reports $($d.HealthStatus): back up now and replace it.") }
  if ($sm.life_left -ne $null -and $sm.life_left -lt 20) { [void]$f.Add("SSD $name has $($sm.life_left)% life left.") }
  if ($d.MediaType -eq 'HDD' -and $d.BusType -ne 'USB') { [void]$f.Add("$name is a spinning hard drive: an SSD upgrade would make this PC feel several times faster.") }
  $disks += [ordered]@{ name="disk$($d.DeviceId)"; model=$name; size_gb=[math]::Round($d.Size/1e9,1); bus="$($d.BusType)";
    kind=$kind; serial="$($d.SerialNumber)".Trim(); smart=$sm; partitions=@() }
}
$r.disks = $disks
# battery: powercfg writes an XML report we can read
$bx = Join-Path $env:TEMP 'jb-battery.xml'
powercfg /batteryreport /xml /output $bx | Out-Null
if (Test-Path $bx) {
  [xml]$x = Get-Content $bx
  $b = $x.BatteryReport.Batteries.Battery | Select-Object -First 1
  if ($b -and [double]$b.DesignCapacity -gt 0) {
    $h = [math]::Round(100 * [double]$b.FullChargeCapacity / [double]$b.DesignCapacity)
    $r.battery = [ordered]@{ health_pct=$h; cycles=$b.CycleCount; model=$b.Id; maker=$b.Manufacturer }
    if ($h -lt 60) { [void]$f.Add("Battery holds only $h% of its original charge: replace it.") }
    elseif ($h -lt 80) { [void]$f.Add("Battery is worn ($h% of original capacity).") }
  }
  Remove-Item $bx
}
$t = @(Get-CimInstance -Namespace root/wmi MSAcpi_ThermalZoneTemperature | ForEach-Object {
  [ordered]@{ zone=$_.InstanceName; c=[math]::Round($_.CurrentTemperature/10 - 273.15) } })
$r.temps = $t
if ($r.ram.total_gb -lt 7.5) { [void]$f.Add("Only $($r.ram.total_gb) GB of RAM: Windows 10/11 will be sluggish; 16 GB recommended.") }
if ($r.windows.free_c_gb -lt 15) { [void]$f.Add("Only $($r.windows.free_c_gb) GB free on C:, so clear some space; Windows updates fail below ~20 GB.") }
$boot = (Get-Date) - $os.LastBootUpTime
$r.windows.uptime_days = [math]::Round($boot.TotalDays,1)
$crashes = @(Get-WinEvent -FilterHashtable @{LogName='System'; Id=41,1001; StartTime=(Get-Date).AddDays(-30)})
$r.windows.crashes_30d = $crashes.Count
if ($crashes.Count -ge 3) { [void]$f.Add("$($crashes.Count) crashes / unexpected shutdowns in the last 30 days.") }

# --- BitLocker: check BEFORE anyone swaps a drive, resets the BIOS/TPM or reinstalls Windows
# A drive only counts as not encrypted when Windows says so. No answer is written down as Unknown, never as Off.
$bl = @()
foreach ($v in @(Get-BitLockerVolume)) {
  if ($v.MountPoint) { $bl += [ordered]@{ drive=$v.MountPoint; protection="$($v.ProtectionStatus)"; status="$($v.VolumeStatus)"; pct=$v.EncryptionPercentage; locked=("$($v.LockStatus)" -eq 'Locked') } }
}
if (-not $bl.Count) {
  # the same facts straight from Windows, as numbers (manage-bde answers in the PC's own language)
  $prot = @('Off','On'); $conv = @('FullyDecrypted','FullyEncrypted','EncryptionInProgress','DecryptionInProgress','EncryptionPaused','DecryptionPaused')
  foreach ($v in @(Get-CimInstance -Namespace root/CIMV2/Security/MicrosoftVolumeEncryption Win32_EncryptableVolume)) {
    if (-not $v.DriveLetter) { continue }
    $p = 'Unknown'; if ($v.ProtectionStatus -ne $null -and $v.ProtectionStatus -lt 2) { $p = $prot[$v.ProtectionStatus] }
    $s = ''; if ($v.ConversionStatus -ne $null -and $v.ConversionStatus -lt 6) { $s = $conv[$v.ConversionStatus] }
    $bl += [ordered]@{ drive=$v.DriveLetter; protection=$p; status=$s; pct=$null; locked=$false }
  }
}
$want = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object { $_.DeviceID })
if (-not $want.Count) { $want = @('C:') }
$have = @($bl | ForEach-Object { "$($_.drive)".TrimEnd('\') })
foreach ($d in $want) {
  if ($have -notcontains $d) { $bl += [ordered]@{ drive=$d; protection='Unknown'; status=''; pct=$null; locked=$false } }
}
$r.bitlocker = $bl
$on = @($bl | Where-Object { $_.protection -eq 'On' -or $_.locked } | ForEach-Object { $_.drive })
$rest = @($bl | Where-Object { $on -notcontains $_.drive })
$paused = @($rest | Where-Object { $_.protection -eq 'Off' -and $_.status -and $_.status -ne 'FullyDecrypted' } | ForEach-Object { $_.drive })
$unsure = @($rest | Where-Object { $_.protection -ne 'Off' -or -not $_.status } | ForEach-Object { $_.drive })
$byhand = "Check by hand (Settings > Privacy & security > Device encryption, or 'Manage BitLocker') BEFORE replacing drives, resetting the BIOS/TPM or reinstalling."
if ($unsure.Count) { [void]$f.Insert(0, "Couldn't tell if BitLocker is on for $($unsure -join ', '). $byhand") }
if ($paused.Count) { [void]$f.Insert(0, "$($paused -join ', ') is encrypted, but BitLocker's lock is paused or not finished, and it can switch on by itself. $byhand") }
if ($on.Count) { [void]$f.Insert(0, "BitLocker is ON for $($on -join ', '). Get the recovery key (aka.ms/myrecoverykey, or the customer's printout) BEFORE replacing drives, resetting the BIOS/TPM or reinstalling.") }
# --- how long Windows takes to start (last boot, from Windows' own measurement)
$ev = Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Diagnostics-Performance/Operational'; Id=100} -MaxEvents 1
if ($ev) {
  $bt = ([xml]$ev.ToXml()).Event.EventData.Data | Where-Object { $_.Name -eq 'BootTime' } | Select-Object -First 1
  if ($bt) { $r.windows.boot_ms = [int]$bt.'#text'; if ([int]$bt.'#text' -gt 90000) { [void]$f.Add("Windows takes $([math]::Round([int]$bt.'#text'/1000)) s to start up: trim startup apps and check the drive.") } }
}
# --- what starts with Windows
$st = @(Get-CimInstance Win32_StartupCommand | ForEach-Object { $_.Name } | Sort-Object -Unique)
$r.windows.startup_count = $st.Count
$r.windows.startup = $st
if ($st.Count -ge 12) { [void]$f.Add("$($st.Count) apps start with Windows: trimming them speeds up start-up.") }
# --- antivirus / Defender
$sec = [ordered]@{ antivirus=@(Get-CimInstance -Namespace root/SecurityCenter2 AntiVirusProduct | ForEach-Object { $_.displayName } | Sort-Object -Unique) }
$mp = Get-MpComputerStatus
if ($mp) {
  $sec.defender_on = [bool]$mp.RealTimeProtectionEnabled
  $sec.signature_age_days = $mp.AntivirusSignatureAge
  $sec.last_quick_scan_days = $mp.QuickScanAge
  $th = @(Get-MpThreatDetection)
  $sec.threats = $th.Count
  $sec.active_threats = @($th | Where-Object { $_.ActionSuccess -ne $true }).Count
  if ($sec.active_threats -gt 0) { [void]$f.Add("Defender found $($sec.active_threats) threat(s) it couldn't remove: malware cleanup needed.") }
  if (-not $mp.RealTimeProtectionEnabled -and $sec.antivirus.Count -le 1) { [void]$f.Add("Real-time virus protection is OFF.") }
  if ($mp.AntivirusSignatureAge -gt 14) { [void]$f.Add("Virus definitions are $($mp.AntivirusSignatureAge) days old: Windows Update may be stuck.") }
}
$r.security = $sec
# --- Windows activation
$lic = Get-CimInstance SoftwareLicensingProduct -Filter "PartialProductKey IS NOT NULL AND Name LIKE 'Windows%'" | Select-Object -First 1
if ($lic) { $r.windows.activated = ($lic.LicenseStatus -eq 1); if ($lic.LicenseStatus -ne 1) { [void]$f.Add("Windows is NOT activated.") } }
# --- devices with driver problems (yellow ! in Device Manager)
$bad = @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.ConfigManagerErrorCode -ne 0 } | ForEach-Object { "$($_.Name) (code $($_.ConfigManagerErrorCode))" })
$r.windows.driver_errors = $bad
if ($bad.Count) { [void]$f.Add("$($bad.Count) device(s) with driver problems: $(($bad | Select-Object -First 3) -join '; ')") }
# --- blue screens, junk files, installed programs
$r.windows.minidumps = @(Get-ChildItem "$env:SystemRoot\Minidump" -Filter *.dmp).Count
if ($r.windows.minidumps -gt 0) { [void]$f.Add("$($r.windows.minidumps) blue-screen crash dump(s) saved in Windows\Minidump.") }
$tmp = 0
foreach ($p in @($env:TEMP, "$env:SystemRoot\Temp", "$env:SystemRoot\SoftwareDistribution\Download")) { $tmp += (Get-ChildItem $p -Recurse -Force -File | Measure-Object Length -Sum).Sum }
$r.windows.temp_gb = [math]::Round($tmp/1e9,1)
if ($r.windows.temp_gb -gt 5) { [void]$f.Add("$($r.windows.temp_gb) GB of temporary/junk files can be cleared.") }
$keys = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*','HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*','HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'
$r.windows.programs = @(Get-ItemProperty $keys | Where-Object { $_.DisplayName -and -not $_.SystemComponent } | ForEach-Object { $_.DisplayName } | Sort-Object -Unique).Count
$r.findings = @($f)
$nm = (("$($cs.Manufacturer)-$($cs.Model)") -replace '[^A-Za-z0-9-]+','-').Trim('-')
$base = Join-Path $out ("{0}_{1}" -f (Get-Date -Format 'yyyy-MM-dd_HHmm'), $nm)
$r | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 "$base.json"
$txt = @("Repair kit diagnostics, $($r.when)", "$($cs.Manufacturer) $($cs.Model)  ($($os.Caption))",
  "CPU: $($r.cpu.name)", "RAM: $($r.ram.total_gb) GB")
foreach ($d in $disks) { $txt += "Drive: $($d.model) $($d.size_gb) GB $($d.kind) health=$($d.smart.passed) life=$($d.smart.life_left)" }
if ($r.battery) { $txt += "Battery health: $($r.battery.health_pct)%" }
if ($r.windows.boot_ms) { $txt += "Start-up time: $([math]::Round($r.windows.boot_ms/1000)) s" }
$txt += "Startup apps: $($r.windows.startup_count)   Junk files: $($r.windows.temp_gb) GB   Programs: $($r.windows.programs)"
$bt = @()
if ($on.Count) { $bt += 'ON for ' + ($on -join ', ') }
if ($paused.Count) { $bt += 'encrypted but paused on ' + ($paused -join ', ') + ' (check by hand)' }
if ($unsure.Count) { $bt += "couldn't tell for " + ($unsure -join ', ') + ' (check by hand)' }
$txt += "BitLocker: $(if ($bt.Count) { $bt -join '; ' } else { 'off' })"
$txt += ''; $txt += 'Findings:'
if ($f.Count) { $f | ForEach-Object { $txt += " - $_" } } else { $txt += ' - Nothing alarming.' }
$txt | Set-Content -Encoding UTF8 "$base.txt"
$txt | ForEach-Object { Write-Host $_ }
Write-Host "`nSaved $base.json - take the stick back to Tech Station."
