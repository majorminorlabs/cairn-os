#!/bin/sh
# History: the change log as an app, with an undo button for every change.
#
# Installs the app, the log's data files and the desktop entry, registers the app in the desktop's
# own list, and drops the old web-page entry from the menu. Safe to run twice.
#
# Usage: setup.sh [desktop-directory]      (default /opt/hermes-desktop)
set -eu

USER_NAME=hermes-seat
HOME_DIR=/home/$USER_NAME
DESKTOP=${1:-/opt/hermes-desktop}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
src="$here/files"

install -m 0755 "$src/usr/local/bin/hermes-history" /usr/local/bin/hermes-history
install -m 0644 "$src/usr/share/applications/hermes-history.desktop" \
    /usr/share/applications/hermes-history.desktop
install -d -m 0755 "$HOME_DIR/.local/bin" "$HOME_DIR/My Projects/System Log"
install -m 0755 -o "$USER_NAME" -g "$USER_NAME" \
    "$src/home/$USER_NAME/.local/bin/hermes-log" "$HOME_DIR/.local/bin/hermes-log"
install -m 0644 -o "$USER_NAME" -g "$USER_NAME" \
    "$src/home/$USER_NAME/My Projects/System Log/README.md" \
    "$HOME_DIR/My Projects/System Log/README.md"

# Register the app with the desktop's own list, and take the old web page out of the menu.
/usr/bin/python3 - "$DESKTOP" <<'PY'
import pathlib
import sys

desktop = pathlib.Path(sys.argv[1])

controls = desktop / "controls.py"
text = controls.read_text()
changed = False
if '"history"' not in text:
    last = '    "browser": ("cairn-web", [sys.executable, WEB]),\n}'
    if last not in text:
        sys.exit("controls.py: no app list to add History to — port the change by hand")
    text = text.replace(last, '    "browser": ("cairn-web", [sys.executable, WEB]),\n'
                                 '    "history": ("hermes-history", '
                                 '[sys.executable, "/usr/local/bin/hermes-history"]),\n}')
    changed = True
if '"log": ("System log"' in text:
    text = "\n".join(line for line in text.splitlines()
                     if '"log": ("System log"' not in line) + "\n"
    changed = True
if "files or browser." in text:
    text = text.replace("files or browser.", "files, browser or history.")
    changed = True
if changed:
    controls.write_text(text)

names = desktop / "components.py"
text = names.read_text()
if '"history": "History"' not in text:
    if '"browser": "Browser"}' not in text:
        sys.exit("components.py: no app names to add History to — port the change by hand")
    names.write_text(text.replace('"browser": "Browser"}', '"browser": "Browser", "history": "History"}'))
print("desktop: History registered in %s" % desktop)
PY

# Build the log's data as the user, and remove the page the old log wrote.
su - "$USER_NAME" -c "cd $HOME_DIR && HOME=$HOME_DIR '$HOME_DIR/.local/bin/hermes-log'" || true
rm -f "$HOME_DIR/My Projects/System Log/index.html"

echo "history-app: installed. Restart the desktop so the bar's menu and window tiling pick it up."
