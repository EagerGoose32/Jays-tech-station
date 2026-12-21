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
$r = [ordered]@{ tool='station-diag'; version=1; source='windows'; when=(Get-Date -Format 's') }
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
$r.findings = @($f)
$nm = (("$($cs.Manufacturer)-$($cs.Model)") -replace '[^A-Za-z0-9-]+','-').Trim('-')
$base = Join-Path $out ("{0}_{1}" -f (Get-Date -Format 'yyyy-MM-dd'), $nm)
$r | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 "$base.json"
$txt = @("Repair kit diagnostics, $($r.when)", "$($cs.Manufacturer) $($cs.Model)  ($($os.Caption))",
  "CPU: $($r.cpu.name)", "RAM: $($r.ram.total_gb) GB")
foreach ($d in $disks) { $txt += "Drive: $($d.model) $($d.size_gb) GB $($d.kind) health=$($d.smart.passed) life=$($d.smart.life_left)" }
if ($r.battery) { $txt += "Battery health: $($r.battery.health_pct)%" }
$txt += ''; $txt += 'Findings:'
if ($f.Count) { $f | ForEach-Object { $txt += " - $_" } } else { $txt += ' - Nothing alarming.' }
$txt | Set-Content -Encoding UTF8 "$base.txt"
$txt | ForEach-Object { Write-Host $_ }
Write-Host "`nSaved $base.json - take the stick back to Tech Station."
