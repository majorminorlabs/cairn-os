# System log

A record of what has been changed on this machine, and why. It is read in the **History** app
(☰ › Apps › History) — there is no web page.

In the app:
- **Changes** — one row per request that changed something, with the files it touched and an
  **Undo** button for that change alone.
- **Log** — the written note for each change: what you asked, what changed, how to undo.
- **This machine** — the files and services we added, with their state checked live (`present` or
  `MISSING`), plus software installed and interface changes.

The files here are the log's data:

- **`log.json`** — everything the app shows, collected from the sources below.
- **`changes.md`** — the same content in plain markdown, for reading or grepping anywhere.
- **`entries.json`** — the written notes: what you asked, what changed, how to undo. One entry per
  request.

Rebuild the log from the sources:

    hermes-log              # rebuild log.json and changes.md
    hermes-log open         # rebuild and open the History app
    hermes-log add '{"request": "...", "summary": "...", "changes": ["..."], "undo": "..."}'

`hermes-log` lives in `~/.local/bin/`. It reads, besides `entries.json`:

- **snapper** — a btrfs snapshot is taken around every request, so the log can list exactly which
  files changed for each one, and the app can undo a single request. Look yourself with
  `sudo snapper -c root list` and `sudo snapper -c root status N..M`; roll a change back with
  `sudo snapper -c root undochange N..M`.
- **the workspace git log** — every interface change (bar, dock, panels).
- **`/var/log/apt/history.log`** — software installed or removed.
- **a list of the files and units we added** — checked live, so the app says `present` or `MISSING`.

If something breaks, start here: find the request that touched it in the Changes tab, then the
snapshot number, then `sudo snapper -c root status` for that range — or just press its Undo.
