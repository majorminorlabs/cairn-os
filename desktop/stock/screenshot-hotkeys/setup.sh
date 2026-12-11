#!/bin/sh
# Installs the screenshot keyboard shortcuts: the hermes-screenshot helper, the
# keyboard setting that makes the Windows key a real Super key, and the four
# XFCE shortcuts (save / clipboard, full screen / drag box).
# Safe to run twice.
set -eu

USER_NAME=hermes-seat
HOME_DIR=/home/$USER_NAME
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

# The helper, the keyboard setting and the skill are plain files.
install -D -m 0755 "$here/files/usr/local/bin/hermes-screenshot" \
    /usr/local/bin/hermes-screenshot
install -D -m 0644 "$here/files/etc/X11/xorg.conf.d/00-keyboard.conf" \
    /etc/X11/xorg.conf.d/00-keyboard.conf
install -D -m 0644 "$here/files/home/$USER_NAME/.hermes/skills/media/screenshots/SKILL.md" \
    "$HOME_DIR/.hermes/skills/media/screenshots/SKILL.md"
chown -R "$USER_NAME:$USER_NAME" "$HOME_DIR/.hermes/skills/media/screenshots"

# XFCE keeps keyboard shortcuts in one XML per user. Merge the four entries in
# instead of replacing the file, so a fresh install keeps its other shortcuts.
shortcuts="$HOME_DIR/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-keyboard-shortcuts.xml"
install -d -m 0755 "$HOME_DIR/.config/xfce4/xfconf/xfce-perchannel-xml"

python3 - "$shortcuts" <<'PY'
import os, sys, xml.etree.ElementTree as ET

path = sys.argv[1]
binds = [
    ("<Primary><Super>3", "hermes-screenshot full copy"),
    ("<Primary><Super>4", "hermes-screenshot region copy"),
    # Shift+3 arrives as numbersign and Shift+4 as dollar; XFCE matches the
    # keysym, so "<Shift>3" would never fire. Writing the symbol does.
    ("<Primary><Super><Shift>numbersign", "hermes-screenshot full save"),
    ("<Primary><Super><Shift>dollar", "hermes-screenshot region save"),
]

if os.path.exists(path):
    tree = ET.parse(path)
    root = tree.getroot()
else:
    root = ET.Element("channel",
                      {"name": "xfce4-keyboard-shortcuts", "version": "1.0"})
    tree = ET.ElementTree(root)


def child(parent, name):
    for c in parent.findall("property"):
        if c.get("name") == name:
            return c
    return ET.SubElement(parent, "property", {"name": name, "type": "empty"})


custom = child(child(root, "commands"), "custom")
existing = {}
for prop in list(custom.findall("property")):
    existing[prop.get("name")] = prop

for accel, value in binds:
    prop = existing.get(accel)
    if prop is None:
        prop = ET.SubElement(custom, "property", {"name": accel})
    prop.set("type", "string")
    prop.set("value", value)

ET.indent(tree, space="  ")
tree.write(path, encoding="UTF-8", xml_declaration=True)
PY

chown "$USER_NAME:$USER_NAME" "$shortcuts" 2>/dev/null || true

echo "screenshot-hotkeys: installed (log out and back in if this ran on a live session)"
