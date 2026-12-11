#!/bin/sh
# Save what was built on this Cairn OS computer onto the USB stick this script is on, before a
# reinstall: the workspace and its history, settings, system configuration and Hermes's own record of
# what it did. Nothing on the computer changes. Passwords, keys, Wi-Fi secrets and the Portal sign-in
# are left out. Run as the administrator from the stick:  sudo sh save-my-work.sh
# or with the folder to save into:  sudo sh /opt/hermes-os/save-my-work.sh /mnt/stick
set -u
if test "$(id -u)" != 0; then
    echo 'Run this as the administrator: sudo sh save-my-work.sh' >&2
    exit 1
fi
here=$(cd "$(dirname "$0")" && pwd)
out="${1:-$here}/Saved from $(hostname)/$(date +%Y-%m-%d-%H%M)"
mkdir -p "$out" || { echo "Cannot write to the stick at $here. Mount it without -o ro." >&2; exit 1; }
echo "Saving to $out"

# Secrets and bulky things that are never copied.
skip="$out/.skip"
cat > "$skip" <<'SKIP'
*/auth.json
*/.env
*/.ssh
*/.gnupg
*/.password-store
*/keyrings
*/.mozilla
*/.config/mozilla
*/.config/google-chrome*
*/.config/chromium
*/.local/share/pki
*/logins.json
*/key4.db
*/cookies.sqlite*
*/.bash_history
*/.Xauthority
*/.cache
*/Trash
*/Downloads
*/node_modules
etc/shadow*
etc/gshadow*
etc/ssh/ssh_host_*
etc/ssl/private
etc/NetworkManager/system-connections
etc/wpa_supplicant
var/lib/hermes-chat/profile/audio_cache
var/lib/hermes-chat/profile/image_cache
*/.hermes/cache
*/.hermes/audio_cache
*/.hermes/image_cache
SKIP

# Everything that may hold a change: homes (workspace, settings), /etc, Hermes's old home with its
# sessions and memory, the seat and tools as installed, and local programs.
paths=""
for p in home root etc var/lib/hermes-chat var/lib/hermes-os opt/hermes-desktop opt/hermes-os usr/local \
         var/lib/AccountsService; do
    test -e "/$p" && paths="$paths $p"
done
# Hermes's own folder (memories, skills, settings, sessions) is a separate snapshot volume, which
# --one-file-system skips inside home; named here, it is saved too.
for h in /home/*/.hermes; do
    test -d "$h" && paths="$paths ${h#/}"
done
# shellcheck disable=SC2086
tar -C / --exclude-from="$skip" --one-file-system -czf "$out/files.tar.gz" $paths 2> "$out/tar-warnings.txt"
echo "  files: $(du -h "$out/files.tar.gz" | cut -f1)"

# Lists that describe the machine and what was installed or switched on.
{
    echo "# hostname"; hostname
    echo "# kernel"; uname -a; cat /proc/cmdline
    echo "# hardware"; cat /sys/class/dmi/id/sys_vendor /sys/class/dmi/id/product_name /sys/class/dmi/id/product_version 2>/dev/null
    lspci 2>/dev/null; lsusb 2>/dev/null
    echo "# backlights and lights"; ls /sys/class/backlight /sys/class/leds 2>/dev/null
    echo "# input devices"; cat /proc/bus/input/devices
} > "$out/machine.txt" 2>&1
apt-mark showmanual > "$out/packages-manual.txt" 2>/dev/null
dpkg-query -W -f '${Package}\t${Version}\n' > "$out/packages-all.txt" 2>/dev/null
systemctl list-unit-files --state=enabled --no-pager > "$out/services-enabled.txt" 2>&1
for home in /home/*; do
    u=$(basename "$home")
    id "$u" >/dev/null 2>&1 || continue
    if test -n "$(pgrep -u "$u" -x Xorg 2>/dev/null)$(pgrep -u "$u" xfwm4 2>/dev/null)"; then
        su -s /bin/sh "$u" -c 'DISPLAY=:0 XAUTHORITY=$HOME/.Xauthority xinput list --name-only 2>/dev/null |
            while read -r d; do echo "## $d"; DISPLAY=:0 XAUTHORITY=$HOME/.Xauthority xinput list-props "$d" 2>/dev/null; done' \
            > "$out/input-settings-$u.txt" 2>&1
    fi
done
rm -f "$skip"
sync
echo "Done. Unmount the stick (sudo umount on its mount point) before removing it."
