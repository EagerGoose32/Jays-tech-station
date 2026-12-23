Repair kit diagnostics
======================
Read-only: these only LOOK at the computer. Nothing is installed or changed.

Windows PC (it boots):
  Plug this stick in, open this folder, double-click Diagnose.cmd and say Yes to the admin prompt.

PC that won't boot Windows:
  Boot a live Linux from this Ventoy stick (Linux Mint / SystemRescue), open this folder
  in a terminal and run:   bash station-diag.sh

Is it stable, does it overheat?
  Same as above, with a 3-minute checkup:   bash station-diag.sh --checkup
  It works the PC hard: fans get loud, and it stops by itself if it gets too hot. Plug the charger in first,
  and skip it on a PC with a dying drive: rescue the files first.

The report lands in the "reports" folder next to this file (date_time_make-model.json + .txt).
Back home, plug the stick in and open Jay's Tech Station > Toolkit stick > "Attach to a job…" (run it at check-in AND when you finish for a before/after).
