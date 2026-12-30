# Repair kit

Four pages for people who fix computers for others. Everything is stored on your PC, in your repair
folder (Settings → Your data → Repair kit folder; `~/Documents/Repair Kit` by default): `jobs.db`, a folder per job
(`Jobs/J-0042/`: photos, diagnostics, printed papers), and `jobs.csv` for spreadsheets.

## A job, start to finish

1. **Check in** (Jobs → *+ Check in a device*): customer, device, serial, what's wrong, condition,
   what they left with it. Take photos of the device with your phone, plug the phone in (USB debugging
   on) and press *Grab new photos from my phone*. Tick *Customer agreed to the drop-off terms* and
   **print the check-in sheet**: it has a signature line and a claim ticket with a QR code to tear off.
2. **BitLocker**: run the diagnostics stick (below) or check *Settings → Privacy & security → Device
   encryption* on the PC. If it's on and the customer doesn't have the recovery key
   (aka.ms/myrecoverykey), don't swap the drive, reset/update the BIOS or TPM, or reinstall: Windows will
   ask for the key and the data is gone without it. The job shows a red banner until it's sorted.
   If the report says **couldn't tell** or **paused**, that is not "off": look on the PC yourself, then
   pick what you found under *Drive encryption*.
3. **Diagnose**: run the toolkit stick's diagnostics, then attach the report as **Before** (Toolkit
   stick → *Attach to a job…*, or pick it in the job). Its findings fill in *What I found*.
4. **Quote**: add lines from your price list (set it under *Business details, prices & house-call
   rules*), tick *House call* and the minutes away, and **print the quote**. The job moves to *Waiting on
   approval*.
5. **Fix it**, then run the diagnostics again and attach it as **After**. The report gets a
   *Before & after* table and a headline like "Starts 63 s faster, 9 fewer apps at startup, 38.2 GB freed".
6. **Pickup**: mark it *Picked up*, tick *Paid* and how, and **print the job report / receipt**. The
   guarantee starts counting (30 days by default). If that customer brings something back while it's
   running, the new job shows "this may be a comeback".

## House-call rules

Set once: the fee, *free if closer than N minutes*, *free if the repair is at least $X*, and whether the
fee still applies when they decline the repair. Every quote and invoice applies them and says why
("Free: the repair is over $150").

## Diagnostics stick

Toolkit stick → *Put the kit on the stick*. On a client's Windows PC: open the stick's kit folder,
double-click **Diagnose.cmd**, say Yes. It only reads; nothing is installed or changed. On a PC that
won't boot: boot a live Linux from the stick and run `bash station-diag.sh`. Add `--checkup` to also work the PC hard for
3 minutes (heat, speed, memory and processor errors): run it before and after a cleaning and the report says things like
"11°C cooler under load". Charger in first, and never on a PC whose drive is dying: rescue the files first. Reports land in the kit's
`reports` folder.

It checks drives (SMART), RAM, battery wear, temperatures, **BitLocker**, start-up time, apps that start
with Windows, Defender/antivirus and threats, Windows activation, devices with driver problems,
blue-screen dumps, junk files and installed programs.

## ISO updates

Toolkit stick → *Check for newer versions*. For Linux Mint, Ubuntu (LTS) and SystemRescue it downloads
the new version from the official site and only keeps it if its SHA-256 matches the published checksum.
Then press *Sync to stick*. Other tools: *Where to download tools*.

Syncing only adds to the stick, unless you tick *Also delete ISOs from the stick that aren't in the
library*. Then it shows which ones and asks first. If your ISO folder is empty or can't be found (its drive
is unplugged), nothing on the stick is touched.

## Data transfer

Plug the old drive in by USB, pick its `Users/Name` folder (Tech Station offers to remount it
read-only first), tick the folders to bring, pick the destination and the job. It copies with rsync,
then reads **every file on both sides** and compares SHA-256; any mismatch is copied again and checked
once more. A CSV list of every file goes next to the copy and into the job folder.

## Privacy

Customer data never leaves your PC. Don't type customers' passwords into jobs: the *Sign-in* field only
records how you'll get in (they sign in themselves, or it's in your password manager).
