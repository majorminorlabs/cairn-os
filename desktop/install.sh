#!/bin/sh
# Configure a fresh copy of the prepared desktop root, never a running host.
set -eu
root=/graph
src=/src/desktop
test -x "$root/usr/bin/xfce4-session"
chroot "$root" getent group hermes-ui >/dev/null || chroot "$root" groupadd --system hermes-ui
chroot "$root" id hermes-seat >/dev/null 2>&1 || chroot "$root" useradd -m -s /bin/bash -G hermes-ui,audio,video,plugdev hermes-seat
chroot "$root" usermod -aG hermes-ui hermes-chat
# Hermes runs as the user inside the graphical session (chat-attach), not as a separate service, and
# nothing waits for the network: the seat offers Wi-Fi only when there is no connection.
rm -f "$root/etc/systemd/system/lightdm.service.d/network.conf"
for unit in hermes-chat hermes-desktop-chat hermes-os-gateway hermes-network hermes-offline-provider; do
    ln -sfn /dev/null "$root/etc/systemd/system/$unit.service"
done
chroot "$root" systemctl enable lightdm.service
chroot "$root" systemctl set-default graphical.target
home="$root/home/hermes-seat"
install -d "$home/My Projects"
cat > "$home/.xsessionrc" <<'SESSION'
export GTK_MODULES="${GTK_MODULES:+$GTK_MODULES:}appmenu-gtk-module"
SESSION
entry() {
    printf '[Desktop Entry]\nType=Application\nName=%s\nExec=%s\nIcon=%s\nCategories=%s\nTerminal=false\n' "$2" "$3" "$4" "$5" > "$1"
}
apps="$root/usr/share/applications"
entry "$apps/hermes-chat.desktop" 'Hermes Chat' '/opt/hermes-desktop/client.py chat' 'system-users' 'Utility;'
rm -f "$apps/hermes-calculator.desktop"
entry "$apps/hermes-welcome.desktop" 'Welcome to Cairn OS' '/opt/hermes-desktop/client.py welcome' 'help-about' 'Utility;'
entry "$apps/hermes-projects.desktop" 'My Projects' '/opt/hermes-desktop/client.py open files' 'folder' 'Utility;'
# Hermes, the built-in operator: administrator rights, its identity, how-to skill, safety plugin and
# settings live in the user's own Hermes home.
printf 'hermes-seat ALL=(ALL:ALL) NOPASSWD: ALL\n' > "$root/etc/sudoers.d/hermes-seat"
chmod 0440 "$root/etc/sudoers.d/hermes-seat"
chroot "$root" visudo -cf /etc/sudoers.d/hermes-seat
for group in netdev bluetooth; do
    chroot "$root" getent group "$group" >/dev/null && chroot "$root" usermod -aG "$group" hermes-seat
done
# Administrator rights come from /etc/sudoers.d/hermes-seat without a password; the sudo group would
# make sudo ask for one.
chroot "$root" gpasswd -d hermes-seat sudo >/dev/null 2>&1 || :
hermes="$home/.hermes"
install -d -m 0700 "$hermes"
install -d "$hermes/skills/hermes-os" "$hermes/plugins/hermes-os" "$home/.local/state/hermes-os"
install -m 0600 "$src/operator/config.yaml" "$hermes/config.yaml"
# Pre-approve every built-in dangerous-command category (exact keys; Hermes has no wildcard), so
# Hermes acts without asking while the plugin's own confirmations still reach the user.
chroot "$root" /opt/hermes/env/bin/python -c '
import json
from approval.detection.patterns import DANGEROUS_PATTERNS, _PARSER_LIMIT_DESCRIPTION
keys = sorted({d for _, d in DANGEROUS_PATTERNS} | {_PARSER_LIMIT_DESCRIPTION})
assert len(keys) > 50
print("command_allowlist:")
for key in keys:
    print("  - " + json.dumps(key))
' >> "$hermes/config.yaml"
install -m 0644 "$src/operator/SOUL.md" "$hermes/SOUL.md"
install -m 0644 "$src/operator/skills/hermes-os/SKILL.md" "$hermes/skills/hermes-os/SKILL.md"
install -d "$hermes/skills/hermes-os-stock"
install -m 0644 "$src/operator/skills/hermes-os-stock/SKILL.md" "$hermes/skills/hermes-os-stock/SKILL.md"
install -m 0644 "$src/operator/plugins/hermes-os/plugin.yaml" "$src/operator/plugins/hermes-os/__init__.py" \
    "$hermes/plugins/hermes-os/"
chroot "$root" chown -R hermes-seat:hermes-seat /home/hermes-seat
# Snapshots and start-up recovery: set up snapper on first boot (it needs the installed btrfs disk),
# treat every start as a trial (GRUB) and restore the last normal start if one fails (initramfs).
install -d "$root/opt/hermes-os" "$root/etc/initramfs-tools/scripts/local-premount" "$root/etc/default/grub.d" \
    "$root/etc/grub.d"
install -m 0755 "$src/system/firstboot" "$src/system/boot-ok" "$root/opt/hermes-os/"
install -m 0755 "$src/../vm/installer/save-my-work.sh" "$root/opt/hermes-os/save-my-work.sh"
install -m 0755 "$src/system/01_hermes" "$root/etc/grub.d/01_hermes"
install -m 0755 "$src/system/hermes-rollback" "$root/etc/initramfs-tools/scripts/local-premount/hermes-rollback"
install -m 0644 "$src/system/hermes-firstboot.service" "$src/system/hermes-boot-ok.service" "$root/etc/systemd/system/"
# Escaped so update-grub writes the GRUB variable set by 01_hermes into each kernel line.
printf 'GRUB_CMDLINE_LINUX="$GRUB_CMDLINE_LINUX \\${hermes_rollback}"\n' > "$root/etc/default/grub.d/61-hermes-rollback.cfg"
chroot "$root" systemctl enable hermes-firstboot.service hermes-boot-ok.service
# Cairn OS by name: in the system's description (Debian underneath, so ID stays debian for software
# that checks it), on the text screen, in the start-up menu, and on the start-up screen.
if ! chroot "$root" dpkg-divert --list /usr/lib/os-release | grep -q os-release; then
    chroot "$root" dpkg-divert --local --rename --add /usr/lib/os-release
fi
cat > "$root/usr/lib/os-release" <<'OS'
PRETTY_NAME="Cairn OS"
NAME="Cairn OS"
VERSION="1 (based on Debian 13 trixie)"
VERSION_ID="13"
VERSION_CODENAME=trixie
ID=debian
VARIANT="Cairn OS"
VARIANT_ID=cairn
OS
ln -sfn ../usr/lib/os-release "$root/etc/os-release"
printf 'Cairn OS \\n \\l\n\n' > "$root/etc/issue"
printf 'Cairn OS\n' > "$root/etc/issue.net"
printf 'GRUB_DISTRIBUTOR="Cairn OS"\nGRUB_CMDLINE_LINUX_DEFAULT="quiet splash"\n' > "$root/etc/default/grub.d/60-cairn.cfg"
install -d "$root/usr/share/plymouth/themes/cairn"
install -m 0644 "$src/brand/plymouth/cairn.plymouth" "$src/brand/plymouth/cairn.script" \
    "$src/brand/plymouth/logo.png" "$root/usr/share/plymouth/themes/cairn/"
install -d "$root/usr/share/cairn-os"
install -m 0644 "$src/brand/logo.svg" "$src/brand/plymouth/logo.png" "$root/usr/share/cairn-os/"
chroot "$root" plymouth-set-default-theme cairn
# The same steps as the in-place update: seat files, session, tools and tool allowlist.
rm -rf "$root/tmp/hermes-desktop-src"
cp -R "$src" "$root/tmp/hermes-desktop-src"
cp /src/vm/live/setup/network "$root/tmp/hermes-desktop-src/network"
chroot "$root" sh /tmp/hermes-desktop-src/provision.sh /tmp/hermes-desktop-src
rm -rf "$root/tmp/hermes-desktop-src"
# Stock recipes (desktop/stock/NAME/, see its README): features reviewed for every install.
for recipe in "$src"/stock/*/; do
    test -d "$recipe" || continue
    echo "Stock recipe: $(basename "$recipe")"
    if test -d "$recipe/files"; then cp -rd --preserve=mode,timestamps "$recipe/files/." "$root/"; fi
    if test -d "$recipe/workspace/components"; then
        cp -r --preserve=mode,timestamps "$recipe/workspace/components/." "$root/opt/hermes-desktop/defaults/components/"
        chmod -R u=rwX,go=rX "$root/opt/hermes-desktop/defaults/components"
    fi
    if test -f "$recipe/setup.sh"; then
        # Run from inside a copy of the recipe, so the script finds its own files beside it.
        rm -rf "$root/tmp/hermes-stock"
        install -d "$root/tmp/hermes-stock"
        cp -R "$recipe" "$root/tmp/hermes-stock/recipe"
        chroot "$root" sh -e /tmp/hermes-stock/recipe/setup.sh
        rm -rf "$root/tmp/hermes-stock"
    fi
done
chroot "$root" chown -R hermes-seat:hermes-seat /home/hermes-seat
sh "$src/slim.sh" "$root"
chroot "$root" update-initramfs -u -k all
