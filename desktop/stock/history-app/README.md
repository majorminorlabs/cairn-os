# History: the change log as an app

What it does
This computer keeps a log of everything that has been changed on it. History is the app you read it
in: one row per request that changed something, with the files it touched and an Undo button for
that change alone — so any change can be undone, not only the most recent one. A second tab holds
the written note for each change, and a third shows what was added to this machine and whether it is
still there, plus software installed and interface changes.

Asked for
"i want to move the log to an app. keep it simple, but add undo options to changes so i can undo any
of them, and not just the most recent one" and then "the log should also be in the app ... the log
completely moved to an app, with undo buttons. no web interface".

Hardware
None. Uses the snapshot system already on the machine (snapper, configs root and home) and the log's
folder at ~/My Projects/System Log (entries.json, log.json, changes.md). GTK3 and python3 are part
of the base image; no extra packages.

What gets installed
- /usr/local/bin/hermes-history — the app (GTK3). Opens from the ☰ menu under Apps, or as
  `hermes-history`. Also `hermes-history --list` (numbered changes as JSON) and
  `hermes-history --undo N` (undo change N, for use from chat).
- /usr/share/applications/hermes-history.desktop — the desktop entry.
- ~/.local/bin/hermes-log — the log's collector, changed: it now writes log.json (what the app
  reads) and changes.md, and no longer builds a web page. `hermes-log open` starts the app.
- ~/My Projects/System Log/README.md — the folder's readme, rewritten for the app.
- The app is registered in the desktop's own app list (/opt/hermes-desktop/controls.py and
  components.py, edited in place by setup.sh) and the old "System log" web-page entry is removed
  from the ☰ menu.

How to check it works
  hermes-history --list                    the recorded changes, numbered
  /opt/hermes-desktop/client.py open history    opens and tiles the app (menu path)
  ls ~/My Projects/System Log/             log.json and changes.md, no index.html
  grep -n '"history"' /opt/hermes-desktop/controls.py /opt/hermes-desktop/components.py

Undo of any single change is real: it restores that request's files from its snapper pre/post pair
(~/.local/state/hermes-os/changes.json), skipping the paths the safety plugin protects
(~/.hermes, the workspace, logs, caches). Undoing an older change also rolls back later edits to the
same files.

Notes for whoever builds the installer
- setup.sh edits controls.py and components.py in place instead of overwriting them, and is safe to
  run twice (a second run changes nothing). It takes an optional desktop directory for testing:
  `setup.sh /tmp/copy-of-desktop`.
- The hermes-os skill in this build documents the app (the sections "Recording a change in the
  System log" and "Undoing one change out of many"); port that text if the installer's copy differs.
- The desktop has to restart once after installing, so the bar's menu and window tiling pick the app
  up. On a fresh install that is the first boot anyway.

Undo
  hermes-log is the only changed file outside the app: restore its page-building block, delete
  /usr/local/bin/hermes-history and the .desktop file, drop the "history" entries from controls.py
  and components.py, then restart the desktop. On this machine the change is also in the History app
  itself, ready to undo.
