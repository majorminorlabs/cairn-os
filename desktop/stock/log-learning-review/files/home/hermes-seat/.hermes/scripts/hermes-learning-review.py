#!/usr/bin/python3
"""hermes-learning-review - digest of this machine's change log, for the weekly
self-review job.

Read-only. Prints a compact, bounded digest of the last 30 days:

  - the user's requests (from the request snapshots Hermes takes)
  - the files each request actually changed, in / and in /home
  - files that keep showing up request after request
  - software installed or removed
  - interface commits
  - drift in the inventory of files and services added to this machine
  - the curated entries written with `hermes-log add`

The digest is injected into the reviewing agent's prompt. It never changes
anything, so it is safe to run at any time.
"""
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

HOME = Path.home()
BASE = HOME / "My Projects" / "System Log"
WORKSPACE = HOME / "My Projects" / "Workspace"
APT_HISTORY = Path("/var/log/apt/history.log")
STAMP = "%a %d %b %Y %I:%M:%S %p %Z"
DAYS = 30
MAX_FILES = 10
MAX_REQUESTS = 40

NOISE = re.compile(
    r"^/(var/log|var/cache|var/tmp|var/lib/(apt|systemd|snapper|upower)|var/spool/anacron|tmp|run|proc|sys)/"
    r"|^/(var/log|etc)/(machine-id|snapper\.log|ld\.so\.cache)"
    r"|^/root/\.cache/"
    r"|^" + re.escape(str(HOME)) + r"/\.(cache|mozilla|config/chromium|local/share/[A-Za-z0-9._-]*[Cc]ache)/"
    r"|\.journal$|^/var/lib/dpkg/(status-old|lock)"
    # Hermes' own machinery is noise for learning about the user's machine:
    # the log's own pages and state are rewritten on every request, and skills,
    # memory and caches are the review's output, not evidence about the user.
    r"|^" + re.escape(str(HOME)) + r"/\.hermes/"
    r"|^" + re.escape(str(HOME)) + r"/My Projects/System Log/"
    r"|^" + re.escape(str(HOME)) + r"/\.local/state/hermes-os/"
)


def run(args, timeout=90, need_root=False):
    if need_root:
        args = ["sudo", "-n"] + args
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout if done.returncode == 0 else ""


def snapshots(config):
    out = run(["snapper", "-c", config, "list", "--columns",
               "number,type,pre-number,date,userdata,description"], need_root=True)
    rows = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 6 or not parts[0].isdigit():
            continue
        try:
            when = datetime.strptime(parts[3], STAMP)
        except ValueError:
            continue
        rows.append({
            "number": int(parts[0]),
            "type": parts[1],
            "pre": int(parts[2]) if parts[2].isdigit() else None,
            "when": when,
            "userdata": parts[4],
            "description": "|".join(parts[5:]).strip(),
        })
    return sorted(rows, key=lambda r: r["number"])


def status(config, first, second):
    out = run(["snapper", "-c", config, "status", "%d..%d" % (first, second)], need_root=True)
    files = []
    for line in out.splitlines():
        fields = line.split(None, 1)
        if len(fields) != 2:
            continue
        prefix, path = fields[0], fields[1].strip()
        if NOISE.search(path):
            continue
        files.append((prefix[:1], path))
    return files


def requests_in_window():
    """[{when, request, files:[(flag, path)], config}] for each request snapshot."""
    cutoff = datetime.now() - timedelta(days=DAYS)
    found = []
    for config in ("root", "home"):
        rows = snapshots(config)
        by_number = {r["number"]: r for r in rows}
        for row in rows:
            if row["type"] != "pre" or "hermes=1" not in row["userdata"]:
                continue
            if row["when"] < cutoff:
                continue
            post = next((r for r in rows if r["type"] == "post" and r["pre"] == row["number"]), None)
            files = status(config, row["number"], post["number"]) if post else []
            request = row["description"]
            if request.startswith("Hermes:"):
                request = request[len("Hermes:"):].strip()
            # Cron runs snapshot themselves; they are not things the user asked.
            if request.startswith("[IMPORTANT:") or "running as a scheduled cron job" in request[:200]:
                continue
            found.append({"when": row["when"], "request": request,
                          "files": files[:40], "config": config,
                          "snapshot": row["number"]})
    # Each request gets one snapshot per config (/ and /home); merge them.
    merged = []
    for r in sorted(found, key=lambda r: r["when"]):
        prev = merged[-1] if merged else None
        same = (prev and prev["request"][:120] == r["request"][:120]
                and abs((r["when"] - prev["when"]).total_seconds()) <= 180)
        if same:
            prev["files"].extend(r["files"])
            prev["files"] = prev["files"][:40]
            continue
        merged.append(dict(r))
    return merged


def curated_entries():
    try:
        data = json.loads((BASE / "entries.json").read_text())
    except (OSError, ValueError):
        return []
    if isinstance(data, dict):
        data = data.get("entries", [])
    return [e for e in data if isinstance(e, dict)]


def apt_events(cutoff):
    try:
        text = APT_HISTORY.read_text(errors="replace")
    except OSError:
        return []
    events, current = [], None
    for line in text.splitlines():
        if line.startswith("Start-Date:"):
            when = line.split(":", 1)[1].strip()
            try:
                dt = datetime.strptime(when, "%Y-%m-%d  %H:%M:%S")
            except ValueError:
                dt = None
            current = {"when": dt, "cmd": "", "lines": []} if dt and dt >= cutoff else None
            if current and "/tmp/" in line:
                current = None
            if current:
                events.append(current)
        elif current is not None:
            if line.startswith("Commandline:"):
                cmd = line.split(":", 1)[1].strip()
                if "/tmp/" in cmd or "debootstrap" in cmd or "--no-remove" in cmd:
                    events.pop()
                    current = None
                    continue
                current["cmd"] = cmd
            elif line.split(":", 1)[0] in ("Install", "Remove", "Purge", "Upgrade"):
                current["lines"].append(line[:200])
    return events


def workspace_commits(cutoff):
    if not (WORKSPACE / ".git").exists():
        return []
    out = run(["git", "-C", str(WORKSPACE), "log",
               "--since", cutoff.strftime("%Y-%m-%d"), "--pretty=%h %ad %s",
               "--date=short"], timeout=30)
    return [l for l in out.splitlines() if l.strip()][:20]


def inventory_drift():
    path = BASE / "changes.md"
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return []
    drift, inside = [], False
    for line in lines:
        if line.startswith("## Files and services we added"):
            inside = True
            continue
        if inside and line.startswith("## "):
            break
        if inside and line.startswith("- "):
            tail = line.rsplit("—", 1)[-1].strip()
            if not tail.startswith("present"):
                drift.append(line[2:][:220])
    return drift


def main():
    cutoff = datetime.now() - timedelta(days=DAYS)
    out = []
    out.append("# Weekly digest of the System log, last %d days (to %s)"
               % (DAYS, datetime.now().strftime("%Y-%m-%d")))
    out.append("")

    reqs = requests_in_window()
    out.append("## Requests (%d in window)" % len(reqs))
    per_path = Counter()
    path_requests = defaultdict(set)
    for i, r in enumerate(reqs[-MAX_REQUESTS:]):
        out.append("%s  %s" % (r["when"].strftime("%Y-%m-%d %H:%M"), r["request"][:160]))
        paths = [p for _, p in r["files"]]
        if paths:
            shown = ", ".join(paths[:MAX_FILES])
            more = "" if len(paths) <= MAX_FILES else " (+%d more)" % (len(paths) - MAX_FILES)
            out.append("    changed: " + shown + more)
        for p in paths:
            per_path[p] += 1
            path_requests[p].add(r["when"].strftime("%Y-%m-%d %H:%M"))
    out.append("")

    repeated = [(p, n) for p, n in per_path.most_common(15) if n >= 2]
    out.append("## Files changed by more than one request")
    if repeated:
        for p, n in repeated:
            out.append("%dx  %s   (%s)" % (n, p, ", ".join(sorted(path_requests[p]))))
    else:
        out.append("none")
    out.append("")

    events = apt_events(cutoff)
    out.append("## Software (%d apt operations)" % len(events))
    for e in events[-15:]:
        out.append("%s  %s" % (e["when"].strftime("%Y-%m-%d"), e["cmd"][:120]))
        for l in e["lines"][:3]:
            out.append("    " + l)
    out.append("")

    commits = workspace_commits(cutoff)
    out.append("## Interface commits (%d)" % len(commits))
    out.extend(commits if commits else ["none"])
    out.append("")

    drift = inventory_drift()
    out.append("## Inventory drift")
    if drift:
        for d in drift[:15]:
            out.append("- " + d)
    else:
        out.append("none — every file and service we added is still in place")
    out.append("")

    entries = curated_entries()
    out.append("## Curated entries (%d total)" % len(entries))
    for e in entries[-15:]:
        when = str(e.get("when", ""))[:16]
        out.append("%s  request: %s" % (when, str(e.get("request", ""))[:140]))
        if e.get("summary"):
            out.append("    summary: " + str(e["summary"])[:200])
        changes = e.get("changes") or []
        if isinstance(changes, list) and changes:
            out.append("    changes: " + ", ".join(str(c) for c in changes[:6]))
    out.append("")

    print("\n".join(out))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
