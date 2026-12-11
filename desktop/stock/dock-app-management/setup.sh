#!/bin/sh
# The dock: keep only the apps you want. Right-click a tile to remove it or to close the app,
# right-click a running app on the right to keep it. Safe to run twice.
#
# The dock itself is the workspace component in workspace/ (the installer seeds it). This script
# adds the one thing the desktop is missing for it: a small persistent store per component, which
# is what remembers which apps the user keeps in the dock.
#
# Usage: setup.sh [desktop-directory]      (default /opt/hermes-desktop)
set -eu

DESKTOP=${1:-/opt/hermes-desktop}

/usr/bin/python3 - "$DESKTOP" <<'PY'
"""Give workspace components a small persistent store (components.py + bridge.js)."""
import pathlib
import sys

desktop = pathlib.Path(sys.argv[1])

methods = '''    # A component's own small store: one JSON file per component, in the user's state directory.
    def store_path(self):
        directory = Path.home() / ".local/state/hermes-workspace"
        directory.mkdir(parents=True, exist_ok=True)
        return directory / f"{self.name}.json"

    def store_get(self, key):
        try:
            return json.loads(self.store_path().read_text()).get(str(key))
        except (OSError, ValueError, AttributeError):
            return None

    def store_set(self, key, value):
        path = self.store_path()
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data[str(key)] = value
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1))
        os.replace(tmp, path)
        return True

'''
anchor_methods = "    # Bridge -----------------------------------------------------------------------------\n"

dispatch = '''            elif method == "storeGet":
                reply(component.store_get(args[0]))
            elif method == "storeSet":
                reply(component.store_set(args[0], args[1]))
'''
anchor_dispatch = '            elif method == "overlay":\n'

bridge = '''    store: {
      get: (key) => call("storeGet", key),
      set: (key, value) => call("storeSet", key, value),
    },
'''
anchor_bridge = '    undoWorkspaceChange: () => call("undo"),\n'


def patch(path, anchor, addition):
    text = path.read_text()
    if addition.strip() in text:
        return False
    if anchor not in text:
        sys.exit("%s: anchor not found - port this change by hand" % path.name)
    path.write_text(text.replace(anchor, addition + anchor, 1))
    return True


changed = []
if patch(desktop / "components.py", anchor_methods, methods):
    changed.append("components.py methods")
if patch(desktop / "components.py", anchor_dispatch, dispatch):
    changed.append("components.py dispatch")
if patch(desktop / "bridge.js", anchor_bridge, bridge):
    changed.append("bridge.js store")
print("component store: %s" % (", ".join(changed) if changed else "already present"))
PY

echo "dock-app-management: ready. Restart the desktop once so the store is loaded."
