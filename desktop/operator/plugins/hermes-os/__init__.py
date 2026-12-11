"""Cairn OS operator safety.

* Before Hermes's first change in a request, snapshot the system and home (snapper), and close the
  pair when the request ends. `undo_system_change` reverts the files that request changed.
* Passwords, private keys and sign-in tokens are never read, searched or shown: refused outright.
* A short list of risky actions always asks the user first (Hermes's own approval prompt).
* Once Hermes has read content from outside the computer in a request (web pages, downloads),
  every further change in that request asks the user first, so planted instructions cannot act
  on their own.
"""
import json
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger("hermes-os")
CONFIGS = ("root", "home")
HOME = Path.home()
CHANGES = HOME / ".local/state/hermes-os/changes.json"
# Paths an undo never touches: Hermes's own memory and sessions, the workspace, which has its own
# history (undo_workspace_change), and logs, caches and temporary files that running services write.
KEEP = (str(HOME / ".hermes"), str(HOME / ".local/state/hermes-os"), str(HOME / "My Projects/Workspace"),
        str(HOME / ".cache/"), "/.snapshots", "/home/.snapshots", "/var/log/", "/var/cache/", "/var/tmp/",
        "/tmp/")

READ_ONLY = {
    "read_file", "search_files", "skills_list", "skill_view", "todo_list", "session_search", "clarify",
    "memory", "vision_analyze", "text_to_speech", "system_changes", "undo_system_change",
    "workspace_overview", "read_workspace_file", "workspace_status", "workspace_history", "current_source",
}
OUTSIDE_TOOLS = {"web_search", "web_extract", "browser_exec", "browser_cdp", "browser_dialog", "browser_vault"}
OUTSIDE_PATHS = (str(HOME / "Downloads"), "/media/", "/mnt/", "/tmp/")
FETCH = re.compile(r"\b(curl|wget|git\s+clone|yt-dlp|lynx|w3m)\b")

RISKY_COMMANDS = [
    (r"\b(mkfs(\.\w+)?|wipefs|sgdisk|sfdisk|parted|fdisk|gdisk|cfdisk|blkdiscard)\b|cryptsetup\s+(luksFormat|erase)",
     "erase or partition a disk"),
    (r"\bdd\b[^|;&]*\bof=/dev/", "write directly to a disk"),
    (r"\b(userdel|deluser|delgroup)\b", "delete a user account"),
    (r"\b(grub-install|update-grub|grub-mkconfig|efibootmgr|grub-editenv)\b|/etc/default/grub",
     "change the boot loader"),
    (r"\bsnapper\b|\.snapshots|\bbtrfs\s+(subvolume\s+delete|property\s+set)", "change system snapshots"),
    (r"\b(curl|wget)\b[^|;&]*(\s-T\s|--upload-file|\s-F\s|--form\b|--data(-binary|-raw|-urlencode)?\s+@|\s-d\s+@)"
     r"|\b(scp|sftp)\b|\brsync\b[^|;&]*\s\S+:|\bnc\b[^|;&]*<", "send local files to another computer"),
    (r"\.hermes/(plugins|SOUL\.md|config\.yaml|skills/hermes-os)|\bhermes\s+(config|plugins?)\s+"
     r"(set|edit|enable|disable|install|remove|uninstall)\b", "change its own rules or safety settings"),
]
RISKY_PATHS = [
    (r"^/etc/default/grub|^/boot/|^/etc/grub\.d/", "change the boot loader"),
    (r"/\.snapshots(/|$)|^/etc/snapper/", "change system snapshots"),
    (r"^/etc/sudoers", "change administrator access"),
    # Hermes's own identity, settings, safety plugin and Cairn OS skills (outside undo's reach).
    (r"/\.hermes/(plugins/|SOUL\.md$|config\.yaml$|skills/hermes-os)", "change its own rules or safety settings"),
]
# Passwords, private keys and sign-in tokens: Hermes never reads, searches, copies or shows them, even
# when asked (a planted instruction could ask too). Public keys (.pub) stay readable.
SECRETS = re.compile(
    r"\.ssh/(id_\w+|[\w.-]*_key)\b(?!\.pub)|\.hermes/(auth\.json|\.env)\b|/etc/g?shadow\b|"
    r"\.password-store|/keyrings\b|\.gnupg/private-keys|NetworkManager/system-connections|"
    r"\.mozilla/\S*(logins\.json|key4\.db)|(chromium|google-chrome)/.*Login Data|"
    r"--show-secrets|\bnmcli\b[^|;&]*\s(-s|--show-secrets)\b|\bsecret-tool\s+lookup")
# Programs that use a key without revealing it (making one, connecting, git over SSH).
KEY_USERS = {"ssh", "ssh-keygen", "ssh-add", "ssh-copy-id", "git"}
REFUSED = ("Hermes never reads, copies or shows passwords, private keys or sign-in tokens, even when asked. "
           "Tell the user to open it themselves if they need to see it.")

lock = threading.Lock()
turn = {"id": None, "request": "", "pre": {}, "outside": False}


def _short(text, n=70):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _snapper(*args, timeout=60):
    return subprocess.run(["sudo", "-n", "snapper", *args], capture_output=True, text=True, timeout=timeout)


def _load():
    try:
        return json.loads(CHANGES.read_text())
    except (OSError, ValueError):
        return []


def _save(entries):
    CHANGES.parent.mkdir(parents=True, exist_ok=True)
    tmp = CHANGES.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries[-50:], indent=1))
    os.replace(tmp, CHANGES)


def _new_turn(turn_id, request=""):
    turn.update(id=turn_id, request=request or turn.get("request", ""), pre={}, outside=False)


def _text(value):
    if isinstance(value, list):
        return " ".join(p.get("text", "") for p in value if isinstance(p, dict))
    return str(value or "")


def _base(tool_name):
    # MCP tools arrive as mcp__<server>__<tool> (older releases: mcp_<server>_<tool>).
    return re.sub(r"^mcp_+[A-Za-z0-9-]+?_+", "", tool_name or "")


def _risk(tool, args):
    command = str(args.get("command") or args.get("code") or "") if isinstance(args, dict) else ""
    if tool in ("terminal", "execute_code", "process_manage") and command:
        for pattern, what in RISKY_COMMANDS:
            if re.search(pattern, command):
                return what
    if tool in ("write_file", "patch") and isinstance(args, dict):
        path = os.path.expanduser(str(args.get("path") or args.get("file_path") or ""))
        for pattern, what in RISKY_PATHS:
            if re.search(pattern, path):
                return what
    return None


def _reveals_secret(tool, args):
    if tool in ("read_file", "search_files", "write_file", "patch"):
        text = " ".join(str(args.get(k) or "") for k in ("path", "file_path", "pattern", "glob", "file_glob"))
        return bool(SECRETS.search(os.path.expanduser(text)))
    if tool in ("terminal", "execute_code", "process_manage"):
        command = str(args.get("command") or args.get("code") or "")
        for part in re.split(r"&&|\|\||[;|\n]", command):
            words = [w for w in part.split() if not re.match(r"^(sudo|-\S+|\w+=\S*)$", w)]
            if words and os.path.basename(words[0]) in KEY_USERS:
                continue
            if SECRETS.search(part):
                return True
    return False


def _snapshot_before_change():
    if turn["pre"]:
        return
    description = "Hermes: " + _short(turn["request"] or "change")
    for config in CONFIGS:
        try:
            r = _snapper("-c", config, "create", "-t", "pre", "-p", "-c", "number", "-d", description,
                         "--userdata", "hermes=1")
            if r.returncode == 0 and r.stdout.strip().isdigit():
                turn["pre"][config] = int(r.stdout.strip())
            else:
                log.warning("snapper %s pre snapshot failed: %s", config, r.stderr.strip())
        except (OSError, subprocess.SubprocessError) as error:
            log.warning("snapper %s pre snapshot failed: %s", config, error)
    if turn["pre"]:
        entries = _load()
        entries.append({"time": int(time.time()), "request": _short(turn["request"], 200),
                        "pre": turn["pre"], "post": {}, "undone": False})
        _save(entries)


def _finish_turn():
    if not turn["pre"]:
        return
    entries = _load()
    entry = next((e for e in reversed(entries) if e.get("pre") == turn["pre"]), None)
    kept = False
    for config, pre in turn["pre"].items():
        try:
            r = _snapper("-c", config, "create", "-t", "post", "--pre-number", str(pre), "-p", "-c", "number",
                         "--userdata", "hermes=1")
            post = int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None
            if post is None:
                kept = True
                continue
            changed = _snapper("-c", config, "status", f"{pre}..{post}").stdout.strip()
            if changed:
                kept = True
                if entry is not None:
                    entry["post"][config] = post
            else:
                _snapper("-c", config, "delete", str(pre), str(post))
        except (OSError, subprocess.SubprocessError) as error:
            kept = True
            log.warning("snapper %s post snapshot failed: %s", config, error)
    if entry is not None and not kept:
        entries.remove(entry)
    _save(entries)
    turn["pre"] = {}


def on_pre_llm_call(user_message=None, turn_id=None, **kwargs):
    with lock:
        if turn["pre"]:
            _finish_turn()
        _new_turn(turn_id, _text(user_message))
    return None


def on_post_llm_call(**kwargs):
    with lock:
        _finish_turn()


def on_pre_tool_call(tool_name=None, args=None, turn_id=None, **kwargs):
    tool = _base(tool_name)
    args = args if isinstance(args, dict) else {}
    with lock:
        if turn_id is not None and turn["id"] is not None and turn_id != turn["id"]:
            _finish_turn()
            _new_turn(turn_id)
        if _reveals_secret(tool, args):
            return {"action": "block", "message": REFUSED}
        if tool in OUTSIDE_TOOLS:
            turn["outside"] = True
            return None
        if tool == "read_file":
            path = os.path.expanduser(str(args.get("path") or args.get("file_path") or ""))
            if path.startswith(OUTSIDE_PATHS):
                turn["outside"] = True
            return None
        if tool in READ_ONLY:
            return None
        # Snapshot first, including for changes that still need the user's yes.
        _snapshot_before_change()
        risk = _risk(tool, args)
        if risk:
            return {"action": "approve", "message": f"Hermes wants to {risk}. Allow it?",
                    "rule_key": f"hermes-os:{risk}"}
        if turn["outside"]:
            return {"action": "approve",
                    "message": "Hermes read content from outside this computer earlier in this request "
                               "and now wants to make a change. Allow it?",
                    "rule_key": f"hermes-os:outside:{turn['id']}"}
    return None


def on_post_tool_call(tool_name=None, args=None, **kwargs):
    tool = _base(tool_name)
    if tool in ("terminal", "execute_code") and isinstance(args, dict):
        if FETCH.search(str(args.get("command") or args.get("code") or "")):
            with lock:
                turn["outside"] = True


def _changed_files(config, pre, post):
    r = _snapper("-c", config, "status", f"{pre}..{post or 0}")
    files = []
    every = [line.split(None, 1)[1] for line in r.stdout.splitlines() if len(line.split(None, 1)) == 2]
    files = [path for path in every if not path.startswith(KEEP)]
    return files, len(files) == len(every)


def undo_system_change(params=None, **kwargs):
    with lock:
        if turn["pre"]:
            _finish_turn()
        entries = _load()
        entry = next((e for e in reversed(entries) if not e.get("undone")), None)
        if entry is None:
            return json.dumps({"undone": False, "message": "There is no system change of Hermes's to undo."})
        restored, problems = 0, []
        for config, pre in entry["pre"].items():
            files, everything = _changed_files(config, pre, entry.get("post", {}).get(config))
            if not files:
                continue
            post = entry.get("post", {}).get(config) or 0
            # Name the files only when some must be left alone (an argument list can get long).
            r = _snapper("-c", config, "undochange", f"{pre}..{post}", *([] if everything else files), timeout=600)
            if r.returncode == 0:
                restored += len(files)
            else:
                problems.append(_short(r.stderr, 300))
        entry["undone"] = True
        _save(entries)
    return json.dumps({"undone": not problems, "request": entry["request"], "files_restored": restored,
                       "problems": problems,
                       "note": "Restart an app if it still shows the old state. Hardware levels such as "
                               "brightness or volume are not files: set the previous value again."})


def system_changes(params=None, **kwargs):
    entries = _load()[-10:]
    return json.dumps([{"when": time.strftime("%Y-%m-%d %H:%M", time.localtime(e["time"])),
                        "request": e["request"], "undone": e.get("undone", False)} for e in reversed(entries)])


def register(ctx):
    ctx.register_hook("pre_llm_call", on_pre_llm_call)
    ctx.register_hook("post_llm_call", on_post_llm_call)
    ctx.register_hook("pre_tool_call", on_pre_tool_call)
    ctx.register_hook("post_tool_call", on_post_tool_call)
    ctx.register_tool(
        name="undo_system_change", toolset="hermes-os", handler=undo_system_change,
        schema={"name": "undo_system_change",
                "description": "Undo Hermes's most recent change to this computer (system files, settings, "
                               "installed software and the user's home), as it was before that request. Use "
                               "when the user says \"undo that\" about anything except the workspace. Repeated "
                               "calls walk further back.",
                "parameters": {"type": "object", "properties": {}}})
    ctx.register_tool(
        name="system_changes", toolset="hermes-os", handler=system_changes,
        schema={"name": "system_changes",
                "description": "List Hermes's recent changes to this computer that can be undone.",
                "parameters": {"type": "object", "properties": {}}})
