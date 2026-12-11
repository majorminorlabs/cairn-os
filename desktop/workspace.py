"""The Hermes-authored workspace project: settings and components in a local Git repository.

The seat owns the repository. Hermes proposes a change through the seat's control socket.
The seat builds a candidate tree, checks it, loads it live and commits only what loaded.
Undo restores the previous accepted tree in a new commit. User documents live elsewhere.
"""
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path.home() / "My Projects"
REPO = ROOT / "Workspace"
STATE = Path.home() / ".local/state/hermes-workspace"
SEED = Path(__file__).resolve().parent / "defaults"
# Shipped layouts (defaults/layouts/NAME.json): which components a layout has, with manifest changes,
# and its settings. Before setup chooses one, a new workspace starts with the default layout.
LAYOUTS = SEED / "layouts"
DEFAULT_LAYOUT = "minimal"
FORMAT = 2
DEFAULTS = {"format": FORMAT, "name": "Hermes", "theme": "dark", "tip": None,
            "chat_side": "right", "chat_width": 38, "chat_idle": "full"}
FIELDS = {"set_theme": "theme", "set_tip": "tip", "name_machine": "name", "set_chat_side": "chat_side",
          "set_chat_width": "chat_width", "set_chat_idle": "chat_idle"}
# Undo never crosses these commits: the first workspace and the format upgrade.
BOUNDARY = ("Initial workspace", "Workspace format")
BOOTED = "refs/hermes/booted"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.(html|css|js|json|svg|txt|md)")
MAX_FILE = 256 * 1024
MAX_TREE = 2 * 1024 * 1024
MAX_COMPONENTS = 16
PLACEMENTS = ("top", "bottom", "left", "right", "background", "floating")
MANIFEST = {"title", "description", "placement", "size", "order", "entry", "keyboard", "rect", "appMenus"}


class Rejected(ValueError):
    """A candidate failed validation. Each problem is one line for the author."""

    def __init__(self, problems):
        self.problems = [str(p) for p in problems][:40]
        super().__init__("\n".join(self.problems))


def git(*args, data=None, binary=False):
    result = subprocess.run(["git", "-C", str(REPO), *args], input=data, capture_output=True,
                            text=not binary, check=False)
    if result.returncode:
        raise RuntimeError(f"git {args[0]} failed: {result.stderr.strip()[:300]}")
    return result.stdout if binary else result.stdout.strip()


def rev(name):
    result = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--verify", "--quiet", name + "^{commit}"],
                            capture_output=True, text=True)
    return result.stdout.strip() or None


def subject(commit):
    return git("show", "-s", "--format=%s", commit)


# Settings ---------------------------------------------------------------------------------
def settings():
    try:
        values = json.loads((REPO / "workspace.json").read_text())
    except (OSError, ValueError):
        values = {}
    return DEFAULTS | {k: v for k, v in values.items() if k in DEFAULTS}


def check_settings(values):
    problems = []
    if not isinstance(values, dict):
        return ["workspace.json must contain a JSON object."]
    for key in values:
        if key not in DEFAULTS:
            problems.append(f"workspace.json: unknown setting {key!r}. Allowed: {', '.join(DEFAULTS)}.")
    merged = DEFAULTS | values
    if merged["format"] != FORMAT:
        problems.append(f"workspace.json: format must be {FORMAT}.")
    name = merged["name"]
    if not isinstance(name, str) or not name.strip() or len(name) > 48 or not name.isprintable():
        problems.append("workspace.json: name must be 1 to 48 printable characters.")
    if merged["theme"] not in ("dark", "light"):
        problems.append("workspace.json: theme must be dark or light.")
    tip = merged["tip"]
    if tip is not None and (isinstance(tip, bool) or not isinstance(tip, (int, float)) or not 0 < tip <= 100):
        problems.append("workspace.json: tip must be null or a percentage above 0 and at most 100.")
    if merged["chat_side"] not in ("left", "right"):
        problems.append("workspace.json: chat_side must be left or right.")
    width = merged["chat_width"]
    if isinstance(width, bool) or not isinstance(width, int) or not 25 <= width <= 60:
        problems.append("workspace.json: chat_width must be a whole percentage from 25 to 60.")
    if merged["chat_idle"] not in ("full", "side"):
        problems.append("workspace.json: chat_idle must be full or side.")
    return problems


def setting_change(action, value):
    """Translate a predefined change_workspace action into new workspace.json content."""
    if action not in FIELDS:
        raise ValueError("Unknown workspace action.")
    field = FIELDS[action]
    if field == "tip":
        value = float(value)
        if not 0 < value <= 100:
            raise ValueError("Tip must be greater than 0 and at most 100 percent.")
    elif field == "chat_width":
        value = int(float(value))
    elif field == "name":
        if not isinstance(value, str) or not value.strip() or len(value) > 48 or not value.isprintable():
            raise ValueError("Use a display name of 1 to 48 printable characters.")
        value = value.strip()
    values = settings() | {field: value}
    problems = check_settings(values)
    if problems:
        raise Rejected(problems)
    return json.dumps(values, indent=2, ensure_ascii=False) + "\n", f"Set {field} to {value}"


# Repository -------------------------------------------------------------------------------
def initialize():
    """Create or recover the repository and upgrade older workspaces. Returns HEAD."""
    REPO.mkdir(parents=True, exist_ok=True)
    STATE.mkdir(parents=True, exist_ok=True)
    for stale in STATE.glob("stage-*"):
        shutil.rmtree(stale, ignore_errors=True)
    if not (REPO / ".git").exists():
        git("init", "-q", "-b", "workspace")
    for key, value in (("user.name", "Cairn OS"), ("user.email", "workspace@hermes.invalid"),
                       ("core.fsync", "committed"), ("core.quotePath", "false")):
        git("config", key, value)
    if rev("HEAD") is None:
        tree = Path(tempfile.mkdtemp(prefix="stage-", dir=STATE))
        try:
            seed(tree, dict(DEFAULTS))
            commit(tree, "Initial workspace", parent=None)
        finally:
            shutil.rmtree(tree, ignore_errors=True)
    else:
        # Recover an interrupted write from the last accepted commit. Untracked files stay.
        git("reset", "-q", "--hard", "HEAD")
        migrate()
    return rev("HEAD")


def seed(tree, values):
    (tree / "workspace.json").write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n")
    seed_components(tree)


def seed_components(tree):
    """The seed components, less those that belong only to layouts other than the default one."""
    shutil.copytree(SEED / "components", tree / "components", dirs_exist_ok=True)
    keep = set(layouts().get(DEFAULT_LAYOUT, {}).get("components", {}))
    for name in layout_parts() - keep:
        shutil.rmtree(tree / "components" / name, ignore_errors=True)


# Layouts ----------------------------------------------------------------------------------
def layouts():
    """{name: spec} for the shipped layouts."""
    found = {}
    for path in sorted(LAYOUTS.glob("*.json")):
        try:
            found[path.stem] = json.loads(path.read_text())
        except ValueError:
            continue
    return found


def layout_parts():
    """Every component some layout manages. Components outside this set are the user's own."""
    return {name for spec in layouts().values() for name in spec.get("components", {})}


def layout_change(name):
    """The writes and deletions that switch the active workspace to a shipped layout. The user's own
    components stay, and a component the layout keeps (such as the top bar) keeps its changes."""
    specs = layouts()
    name = str(name or "").strip().lower()
    if name not in specs:
        raise ValueError("Choose a layout: " + ", ".join(sorted(specs)) + ".")
    spec = specs[name]
    present = {path.split("/")[1] for path, _ in files() if path.startswith("components/") and path.count("/") >= 2}
    writes, delete = {}, []
    for part, overrides in spec.get("components", {}).items():
        if part in present:
            manifest = json.loads(read(f"components/{part}/component.json"))
        else:
            source = SEED / "components" / part
            if not source.is_dir():
                raise ValueError(f"The {spec.get('title', name)} layout needs the {part} component, which this "
                                 "system does not have.")
            for item in source.iterdir():
                if item.is_file():
                    writes[f"components/{part}/{item.name}"] = item.read_text()
            manifest = json.loads(writes[f"components/{part}/component.json"])
        if overrides:
            manifest |= overrides
            writes[f"components/{part}/component.json"] = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    for part in sorted(layout_parts() - set(spec.get("components", {}))):
        if part in present:
            delete.append(f"components/{part}")
    values = settings() | spec.get("settings", {})
    writes["workspace.json"] = json.dumps(values, indent=2, ensure_ascii=False) + "\n"
    return writes, delete, f"Layout: {spec.get('title', name)}"


def migrate():
    """Upgrade a desktop-era workspace (settings only) to the component format."""
    current = settings()
    try:
        raw = json.loads((REPO / "workspace.json").read_text())
    except (OSError, ValueError):
        raw = {}
    if raw.get("format") == FORMAT:
        return
    tree = stage("HEAD")
    try:
        values = {k: v for k, v in current.items() if k in DEFAULTS} | {"format": FORMAT}
        (tree / "workspace.json").write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n")
        if not (tree / "components").exists():
            seed_components(tree)
        commit(tree, "Workspace format 2: chat-first shell with an authored launcher bar")
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def stage(commit_name="HEAD"):
    """Export a commit's tree into a private candidate directory."""
    STATE.mkdir(parents=True, exist_ok=True)
    tree = Path(tempfile.mkdtemp(prefix="stage-", dir=STATE))
    archive = git("archive", "--format=tar", commit_name, binary=True)
    subprocess.run(["tar", "-x", "-C", str(tree)], input=archive, check=True)
    return tree


def tree_id(tree):
    """The Git tree object a candidate directory would commit as."""
    index = STATE / "candidate.index"
    index.unlink(missing_ok=True)
    env = dict(os.environ, GIT_INDEX_FILE=str(index))
    base = ["git", "--git-dir", str(REPO / ".git"), "--work-tree", str(tree)]
    try:
        subprocess.run(base + ["add", "-A", "."], env=env, check=True, capture_output=True)
        return subprocess.run(base + ["write-tree"], env=env, check=True, capture_output=True,
                              text=True).stdout.strip()
    finally:
        index.unlink(missing_ok=True)


def unchanged(tree):
    return tree_id(tree) == git("rev-parse", "HEAD^{tree}")


def commit(tree, message, parent="HEAD"):
    """Commit the exact candidate tree and update the visible worktree. Returns the commit."""
    new_tree = tree_id(tree)
    head = rev(parent) if parent else None
    if head and git("rev-parse", head + "^{tree}") == new_tree:
        return None
    new = git("commit-tree", new_tree, "-m", message, *(["-p", head] if head else []))
    git("update-ref", "HEAD", new, *([head] if head else []))
    git("reset", "-q", "--hard", "HEAD")
    return new


def files(commit_name="HEAD"):
    listing = git("ls-tree", "-r", "-l", "--full-tree", commit_name)
    result = []
    for line in listing.splitlines():
        meta, path = line.split("\t", 1)
        result.append((path, int(meta.split()[3])))
    return result


def read(path, commit_name="HEAD"):
    check_path(path)
    try:
        return git("show", f"{commit_name}:{path}")
    except RuntimeError:
        raise ValueError(f"{path} does not exist in the active workspace.") from None


def history(limit=10):
    out = git("log", f"-n{int(limit)}", "--format=%h%x09%ad%x09%s", "--date=format:%Y-%m-%d %H:%M")
    return [line.split("\t", 2) for line in out.splitlines()]


# Candidate edits and validation -----------------------------------------------------------
def check_path(path, deleting=False):
    if not isinstance(path, str) or "\\" in path or path.startswith("/") or ".." in path.split("/"):
        raise ValueError(f"{path!r} is outside the workspace project.")
    parts = path.split("/")
    if path == "workspace.json":
        return
    if len(parts) == 3 and parts[0] == "components" and NAME.fullmatch(parts[1]) and FILE.fullmatch(parts[2]):
        return
    if deleting and len(parts) == 2 and parts[0] == "components" and NAME.fullmatch(parts[1]):
        return
    raise ValueError(f"{path!r} is not an editable workspace path. Use workspace.json or "
                     "components/<name>/<file> where name is lowercase letters, digits and hyphens and "
                     "the file ends in .html, .css, .js, .json, .svg, .txt or .md.")


def edit(tree, writes=None, replacements=None, delete=None):
    for path in delete or []:
        check_path(path, deleting=True)
        target = tree / path
        if path == "workspace.json":
            raise ValueError("workspace.json holds the settings and cannot be deleted.")
        if target.is_dir():
            shutil.rmtree(target)
        elif target.is_file():
            target.unlink()
            if target.parent != tree / "components" and not any(target.parent.iterdir()):
                target.parent.rmdir()
        else:
            raise ValueError(f"Cannot delete {path}: it does not exist.")
    for path, content in (writes or {}).items():
        check_path(path)
        if not isinstance(content, str):
            raise ValueError(f"{path}: content must be text.")
        data = content.encode()
        if len(data) > MAX_FILE:
            raise ValueError(f"{path}: {len(data)} bytes exceeds the {MAX_FILE} byte limit.")
        (tree / path).parent.mkdir(parents=True, exist_ok=True)
        (tree / path).write_bytes(data)
    for number, change in enumerate(replacements or [], 1):
        if not isinstance(change, dict) or not {"path", "old", "new"} <= set(change):
            raise ValueError(f"Replacement {number} needs path, old and new.")
        path, old, new = change["path"], change["old"], change["new"]
        check_path(path)
        if not isinstance(old, str) or not isinstance(new, str) or not old:
            raise ValueError(f"Replacement {number}: old must be non-empty text and new must be text.")
        try:
            text = (tree / path).read_text()
        except FileNotFoundError:
            raise ValueError(f"Replacement {number}: {path} does not exist.") from None
        count = text.count(old)
        if count != 1:
            raise ValueError(f"Replacement {number}: the old text occurs {count} times in {path}; "
                             "it must occur exactly once. Include more surrounding text.")
        (tree / path).write_text(text.replace(old, new))


class _References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for key in ("src", "href"):
            if attrs.get(key) and (tag in ("script", "img", "link", "iframe", "audio", "video", "source")):
                self.refs.append((tag, attrs[key]))


def validate(tree):
    """Static checks of a candidate tree. Returns a list of problems."""
    problems, total = [], 0
    for path in sorted(tree.rglob("*")):
        rel = path.relative_to(tree).as_posix()
        if path.is_symlink():
            problems.append(f"{rel}: symbolic links are not allowed.")
            continue
        if path.is_dir():
            continue
        try:
            check_path(rel)
        except ValueError as exc:
            problems.append(str(exc))
            continue
        size = path.stat().st_size
        total += size
        if size > MAX_FILE:
            problems.append(f"{rel}: {size} bytes exceeds the {MAX_FILE} byte limit.")
        try:
            path.read_text()
        except UnicodeDecodeError:
            problems.append(f"{rel}: must be UTF-8 text.")
    if total > MAX_TREE:
        problems.append(f"The workspace totals {total} bytes; the limit is {MAX_TREE}.")
    try:
        problems += check_settings(json.loads((tree / "workspace.json").read_text()))
    except (OSError, ValueError) as exc:
        problems.append(f"workspace.json: {exc}")
    components = sorted(p for p in (tree / "components").iterdir() if p.is_dir()) \
        if (tree / "components").is_dir() else []
    if len(components) > MAX_COMPONENTS:
        problems.append(f"At most {MAX_COMPONENTS} components are allowed.")
    for directory in components:
        problems += check_component(directory)
    return problems


def check_component(directory):
    where = f"components/{directory.name}"
    try:
        manifest = json.loads((directory / "component.json").read_text())
    except FileNotFoundError:
        return [f"{where}: add component.json describing its placement."]
    except ValueError as exc:
        return [f"{where}/component.json: invalid JSON: {exc}"]
    if not isinstance(manifest, dict):
        return [f"{where}/component.json must contain a JSON object."]
    problems = [f"{where}/component.json: unknown key {key!r}. Allowed: {', '.join(sorted(MANIFEST))}."
                for key in manifest if key not in MANIFEST]
    placement = manifest.get("placement")
    if placement not in PLACEMENTS:
        problems.append(f"{where}/component.json: placement must be one of {', '.join(PLACEMENTS)}.")
    size = manifest.get("size", 32)
    if placement in ("top", "bottom", "left", "right") and (
            isinstance(size, bool) or not isinstance(size, int) or not 8 <= size <= 400):
        problems.append(f"{where}/component.json: size must be a whole number of pixels from 8 to 400.")
    order = manifest.get("order", 0)
    if isinstance(order, bool) or not isinstance(order, int):
        problems.append(f"{where}/component.json: order must be a whole number.")
    if not isinstance(manifest.get("keyboard", False), bool):
        problems.append(f"{where}/component.json: keyboard must be true or false.")
    if not isinstance(manifest.get("appMenus", False), bool):
        problems.append(f"{where}/component.json: appMenus must be true or false.")
    if placement == "floating":
        rect = manifest.get("rect")
        if not isinstance(rect, dict) or not all(
                isinstance(rect.get(k), int) and not isinstance(rect.get(k), bool) for k in ("x", "y", "width", "height")):
            problems.append(f"{where}/component.json: floating components need rect with whole-number "
                            "x, y, width and height (negative x or y counts from the right or bottom).")
    entry = manifest.get("entry", "index.html")
    if not isinstance(entry, str) or not entry.endswith(".html") or not (directory / entry).is_file():
        problems.append(f"{where}: entry page {entry!r} is missing.")
        return problems
    present = {p.name for p in directory.iterdir()}
    for page in directory.glob("*.html"):
        parser = _References()
        try:
            parser.feed(page.read_text())
        except (UnicodeDecodeError, AssertionError):
            continue
        for tag, ref in parser.refs:
            if re.match(r"^[a-z][a-z0-9+.-]*:", ref, re.I) and not ref.startswith(("data:", "blob:")):
                problems.append(f"{where}/{page.name}: <{tag}> refers to {ref[:80]}. Components cannot "
                                "load network or system files; put the content in the component.")
            elif not ref.startswith(("data:", "blob:", "#")):
                name = ref.split("?")[0].split("#")[0].removeprefix("./")
                if "/" in name or name not in present:
                    problems.append(f"{where}/{page.name}: <{tag}> refers to {ref[:80]}, "
                                    f"which is not a file in {where}/.")
    for data in directory.glob("*.json"):
        if data.name != "component.json":
            try:
                json.loads(data.read_text())
            except ValueError as exc:
                problems.append(f"{where}/{data.name}: invalid JSON: {exc}")
    return problems


def tree_settings(tree):
    try:
        return DEFAULTS | json.loads((tree / "workspace.json").read_text())
    except (OSError, ValueError):
        return dict(DEFAULTS)


# Undo -------------------------------------------------------------------------------------
def _restored(title):
    return title.split()[1].rstrip(":")


def undo_target():
    """Return (commit to restore, the edit being undone) or None at the starting workspace."""
    edit_commit = rev("HEAD")
    title = subject(edit_commit)
    while title.startswith("Restore "):
        edit_commit = rev(_restored(title))
        title = subject(edit_commit)
    if title.startswith(BOUNDARY):
        return None
    parents = git("rev-list", "--parents", "-n1", edit_commit).split()[1:]
    if not parents:
        return None
    return parents[0], title


# Start-up trial and rollback --------------------------------------------------------------
TRIAL = "start-trial.json"
NOTICE = "notice.json"


def _state(name):
    try:
        return json.loads((STATE / name).read_text())
    except (OSError, ValueError):
        return {}


def _write_state(name, value):
    STATE.mkdir(parents=True, exist_ok=True)
    temp = STATE / (name + ".tmp")
    with open(temp, "w") as handle:
        json.dump(value, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, STATE / name)


def notice():
    return _state(NOTICE).get("text")


def set_notice(text):
    _write_state(NOTICE, {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "text": text})


def clear_notice():
    (STATE / NOTICE).unlink(missing_ok=True)


def last_started():
    return rev(BOOTED)


def fallback_for(head):
    """The commit to return to when head cannot start: the last commit that started, else the
    newest format-2 baseline (the upgrade or the initial workspace)."""
    good = last_started()
    if good and good != head:
        return good
    for line in git("log", "--format=%H%x09%s", head).splitlines():
        sha, title = line.split("\t", 1)
        if sha == head or not title.startswith(BOUNDARY):
            continue
        try:
            if json.loads(git("show", f"{sha}:workspace.json")).get("format") == FORMAT:
                return sha
        except (RuntimeError, ValueError):
            continue
    return None


def restore(target, message):
    tree = stage(target)
    try:
        return commit(tree, message) or rev("HEAD")
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def rollback_unproven():
    """Restore the last workspace that started, if HEAD has not started yet. Returns the new head."""
    head = rev("HEAD")
    if head == last_started():
        return None
    target = fallback_for(head)
    if not target:
        return None
    title = subject(head)
    new = restore(target, f"Restore {target}: the workspace did not start after “{title}”")
    set_notice(f"Hermes restored your last working workspace because the change “{title}” "
               "stopped it from starting. Ask Hermes what happened or to try again.")
    _write_state(TRIAL, {"commit": new, "attempts": 1})
    return new


def begin_start():
    """Record a start attempt. If this workspace already failed to start twice, roll it back.

    Returns (commit to load, rolled_back)."""
    head = rev("HEAD")
    if head == last_started():
        (STATE / TRIAL).unlink(missing_ok=True)
        return head, False
    trial = _state(TRIAL)
    attempts = trial.get("attempts", 0) if trial.get("commit") == head else 0
    if attempts >= 2:
        new = rollback_unproven()
        if new:
            return new, True
    _write_state(TRIAL, {"commit": head, "attempts": attempts + 1})
    return head, False


def confirm_start(commit_name):
    git("update-ref", BOOTED, commit_name)
    (STATE / TRIAL).unlink(missing_ok=True)


def failed_start(commit_name, problems):
    """The components of commit_name failed to load at start. Roll back; return the new head."""
    target = fallback_for(commit_name)
    if not target:
        return None
    title = subject(commit_name)
    new = restore(target, f"Restore {target}: the workspace did not start after “{title}”")
    detail = "; ".join(problems)[:300]
    set_notice(f"Hermes restored your last working workspace because the change “{title}” "
               f"failed when the computer started ({detail}). Ask Hermes to fix it or try again.")
    return new
