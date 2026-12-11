#!/bin/sh
# Install or update the Cairn OS seat inside the target system (a chroot or the running
# computer). The fresh installer and the in-place update both run exactly this script.
#   sh provision.sh SOURCE_DIRECTORY
# SOURCE_DIRECTORY holds the files of desktop/ and, for an offline update, a debs/ folder.
set -eu
src=$(cd "${1:?give the directory that holds the Hermes desktop files}" && pwd)
d=/opt/hermes-desktop
test -f /etc/hermes-os/config.yaml
test -f /opt/hermes-os/adapter.py
id hermes-seat >/dev/null
id hermes-chat >/dev/null

# 1. Packages. Offline updates carry the exact archives; a missing dependency stops here,
#    before anything else changes.
if ls "$src"/debs/*.deb >/dev/null 2>&1; then
    # Empty package sources keep this offline. (--no-download would also refuse the local files.)
    debs=$(mktemp -d); chmod 0755 "$debs"
    trap 'rm -rf "$debs"' EXIT
    cp "$src"/debs/*.deb "$debs/"
    install -d "$debs/sources.list.d"
    : > "$debs/sources.list"
    apt-get install -y --no-install-recommends \
        -o Dir::Etc::sourcelist="$debs/sources.list" -o Dir::Etc::sourceparts="$debs/sources.list.d" \
        "$debs"/*.deb
fi
python3 -c 'import gi; gi.require_version("WebKit2", "4.1"); gi.require_version("Wnck", "3.0"); from gi.repository import WebKit2, Wnck'
for tool in xprop wmctrl xfconf-query bwrap git tar; do command -v "$tool" >/dev/null; done

# 2. Seat files. The previous version stays beside it for recovery from the admin console.
rm -rf "$d.new"
install -d "$d.new"
install -m 0755 "$src"/appmenu.py "$src"/client.py "$src"/components.py \
    "$src"/controls.py "$src"/firststart.py "$src"/seat.py "$src"/tools.py "$src"/web.py \
    "$src"/workspace.py "$src"/get-browser.sh "$src"/get-voice.sh "$src"/chat-attach "$src"/session "$d.new/"
install -m 0644 "$src"/bridge.js "$src"/COMPONENTS.md "$d.new/"
cp -R "$src"/defaults "$d.new/defaults"
chmod -R u=rwX,go=rX "$d.new/defaults"
python3 -m py_compile "$d.new"/*.py
rm -rf "$d.new/__pycache__"
if test -d "$d"; then
    rm -rf "$d.previous"
    mv "$d" "$d.previous"
fi
mv "$d.new" "$d"

# 3. The graphical session: autologin straight into chat-first Hermes. No desktop.
install -d /usr/share/xsessions /etc/lightdm/lightdm.conf.d /etc/tmpfiles.d
printf '[Desktop Entry]\nName=Cairn OS\nExec=/opt/hermes-desktop/session\nType=Application\n' \
    > /usr/share/xsessions/hermes.desktop
printf '[Seat:*]\nautologin-user=hermes-seat\nautologin-user-timeout=0\nuser-session=hermes\nautologin-session=hermes\n' \
    > /etc/lightdm/lightdm.conf.d/60-hermes.conf
printf 'd /run/hermes-ui 2750 hermes-seat hermes-ui -\n' > /etc/tmpfiles.d/hermes-ui.conf
# The desktop-first build started the seat from XFCE autostart; the session starts it now.
rm -f /etc/xdg/autostart/hermes-seat.desktop

# Cairn Web, the small built-in browser. It opens web links until the user installs a full browser,
# whose own x-www-browser entry (higher priority) and mime defaults then take over.
printf '#!/bin/sh\nexec python3 /opt/hermes-desktop/web.py "$@"\n' > /usr/bin/cairn-web
chmod 0755 /usr/bin/cairn-web
cat > /usr/share/applications/cairn-web.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Cairn Web
GenericName=Web Browser
Comment=The small browser built into Cairn OS
Exec=cairn-web %U
Icon=web-browser
Terminal=false
Categories=Network;WebBrowser;
MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;
StartupWMClass=cairn-web
DESKTOP
update-alternatives --install /usr/bin/x-www-browser x-www-browser /usr/bin/cairn-web 30 >/dev/null
if ! grep -qs 'x-scheme-handler/https' /etc/xdg/mimeapps.list; then
    printf '[Default Applications]\nx-scheme-handler/http=cairn-web.desktop\nx-scheme-handler/https=cairn-web.desktop\ntext/html=cairn-web.desktop\n' >> /etc/xdg/mimeapps.list
fi
update-desktop-database -q /usr/share/applications 2>/dev/null || :

# 4. Hermes tools: register the seat's tools with the pinned adapter and allow them.
python3 - /opt/hermes-os/adapter.py <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1]); s = p.read_text()
if 'from tools import register' not in s:
    marker = 'if __name__ == "__main__":'
    assert marker in s
    p.write_text(s.replace(marker, 'sys.path.insert(0, "/opt/hermes-desktop")\nfrom tools import register\nregister(server)\n\n' + marker))
PY
python3 - /etc/hermes-os/config.yaml <<'PY'
import os, pathlib, re, sys
tools = ("current_source, apply_source, undo_change, workspace_overview, read_workspace_file, "
         "apply_workspace_change, workspace_status, workspace_history, undo_workspace_change, "
         "change_workspace, open_desktop_app, close_desktop_app, tile_two_apps")
p = pathlib.Path(sys.argv[1]); s = p.read_text()
new, count = re.subn(r"include: \[[^\]]*\]", "include: [" + tools + "]", s, count=1)
assert count == 1, "tool allowlist not found"
if new != s:
    temp = p.with_name(p.name + ".new")
    temp.write_text(new)
    os.chmod(temp, 0o644)
    os.replace(temp, p)
PY
grep -q 'apply_workspace_change' /etc/hermes-os/config.yaml
# 5. Start-up: boot straight into Cairn OS (Esc during start-up shows the boot menu), and show
#    the Wi-Fi picker only when saved networks fail to connect.
install -d /etc/default/grub.d
printf 'GRUB_TIMEOUT=0\nGRUB_TIMEOUT_STYLE=hidden\nGRUB_TERMINAL="console serial"\n' > /etc/default/grub.d/60-hermes.cfg
if test -d /boot/grub && command -v update-grub >/dev/null; then
    update-grub || echo 'Could not refresh the boot menu; it applies after the next kernel update.' >&2
fi
if test -f "$src"/network && test -d /opt/hermes-os; then install -m 0755 "$src"/network /opt/hermes-os/network; fi

# Tell Hermes which computer it is on. It reads .hermes.md from the chat's working directory.
install -o root -g root -m 0644 "$src"/HERMES.md /var/lib/hermes-chat/.hermes.md
