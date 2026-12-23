# Health

Four tabs, from "am I fine?" to "is it getting worse?".

## Overview

- **What went wrong** reads this PC's own logs for the last 7 days and says what they mean and what to do. *Got it, clear these* hides
  them until something new happens. If your account can't read the system log, it says so.
- **Temperature, last hour.** Click a moment to see which apps were busy and which held the memory. The small triangles are things that
  went wrong. This lives in memory only and is recorded while Tech Station runs, in the tray too.
- **Is it being held back?** Heat, a power limit, or a limit you set in Power & restart. NVIDIA cards and Intel processors report heat
  themselves. A processor's power limit is worked out from its clock speed, and the page says so.
- **Crash protection.** zram and earlyoom.

## Details

CPU and memory graphs, every sensor, and the biggest apps. A browser's helpers count as one app. An app that keeps climbing for half an
hour or more is pointed out: it may be leaking memory. When memory is about to run out you get a notification with the biggest apps, so
you can save your work first (switch it off in Settings → Notifications).

## Over time

**Is cooling getting worse?** Compares temperature and fan speed *at the same kind of work*, the first two weeks against the last two. It
needs about four weeks before it says anything. Fans that turn faster for the same temperature are often the first sign of dust. After a
cleaning or new thermal paste, press the button and it starts comparing from that day. A warmer room shows up here too.

**Are the drives wearing out?** Off until you switch it on. Drives only tell administrators how worn they are, so a small background job
(`jays-tech-station-drivelog`) asks once a day:

- it reads the built-in drives' own health numbers and writes one line per drive to `/var/lib/jays-tech-station/drives.json`
- it takes no input, has no network, can't write anywhere else, and leaves sleeping hard drives asleep
- serial numbers aren't stored
- the switch turns it off again, and `uninstall.sh` removes it with its notes

A forecast needs about a month and at least 1% of wear. Drives often outlive the number, so treat it as a reminder to keep backups.

## Checkup

Three minutes: a quiet moment, the drive's speed, memory, every processor core flat out, and cooling down.

- **Is it stable?** Every core does the same sum over and over and checks the answer. One wrong answer means unstable hardware. Memory is
  filled with patterns and read back. (A quick look: MemTest86+ overnight is the real memory test.)
- **Is it cool?** The hottest it got, and whether it slowed itself down for heat.
- **Is it up to speed?** The speed score at the end against the first seconds. Laptops normally settle 10 to 30% lower.

Save your work and plug it in first. It refuses to run on battery, stops after 10 seconds at 100°C, and stops when you press Stop or close
Tech Station. Don't run it on a drive that's failing. It writes and deletes one 256 MB file in your home folder.

Results are kept in `~/.local/share/jays-tech-station/checkups`. Run one before and one after you clean or change something. **Use it in a
repair job** turns it into a diagnostics report you can pick as Before or After on a job. On someone else's PC, run it from the toolkit
stick: `bash station-diag.sh --checkup`.
