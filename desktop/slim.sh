#!/bin/sh
# Make the installed image smaller. Run by install.sh on the build root (never on a running system).
# Removes only things a laptop install does not use; anything here can be put back with apt.
set -eu
root=${1:?usage: slim.sh ROOT}
in_root() { chroot "$root" env DEBIAN_FRONTEND=noninteractive "$@"; }
installed() {
    for p in "$@"; do
        in_root dpkg-query -W -f='${db:Status-Abbrev}${Package}\n' "$p" 2>/dev/null | awk '/^ii/ {print $2}'
    done
}

# Spelling dictionaries and word lists for other languages (the setup is English; English ones stay).
dictionaries=$(in_root dpkg-query -W -f='${Package}|${Provides}\n' |
    grep -E 'ispell-dictionary|wordlist|aspell-dictionary|hunspell-dictionary|myspell-dictionary' |
    cut -d'|' -f1 | grep -vxE 'wamerican|iamerican|ibritish|wbritish|hunspell-en-us|aspell-en' || :)
# Firmware for server network cards and switches, never found in a laptop.
server_firmware="firmware-netronome firmware-marvell-prestera firmware-bnx2x firmware-netxen
    firmware-myricom firmware-qlogic firmware-cavium firmware-liquidio"
# Leftovers from the Debian live base: an input-method framework, and a password-prompt agent that
# only starts in the UKUI and MATE desktops but pulls in Qt and about 300 MB of image libraries.
# lxpolkit (in packages) satisfies the network applet's need for an agent instead.
leftovers="ibus ibus-data ibus-m17n ukui-polkit"
# Full browsers are downloaded only when the user picks one (setup, or by asking Hermes).
browsers="firefox-esr chromium"
# Apps people can have Hermes build or install when they want them.
extras="mtpaint"

remove=$(installed $dictionaries $server_firmware $leftovers $browsers $extras)
if test -n "$remove"; then
    in_root apt-get -y -q purge $remove
fi
in_root apt-get -y -q autoremove --purge
in_root apt-get clean
# lxpolkit is there only because the network applet requires an agent. The old one never started in
# this session, so keep it that way: no surprise password prompts.
if test -f "$root/etc/xdg/autostart/lxpolkit.desktop"; then
    printf '[Desktop Entry]\nType=Application\nName=LXPolkit\nHidden=true\n' >"$root/etc/xdg/autostart/lxpolkit.desktop"
fi

# The agent's own test suite, its desktop app (Cairn has its own screen), and a second
# Python the agent downloads on demand.
rm -rf "$root/opt/hermes/source/tests" "$root/opt/hermes/source/apps/desktop" "$root/home/hermes-seat/.hermes/tools"
# Of the website, keep only the model catalogue the agent reads offline (website/static/api).
site="$root/opt/hermes/source/website"
if test -d "$site/static/api"; then
    find "$site" -mindepth 1 -maxdepth 1 ! -name static -exec rm -rf {} +
    find "$site/static" -mindepth 1 -maxdepth 1 ! -name api -exec rm -rf {} +
fi
# Speech files: downloaded once on first use instead (get-voice.sh), to keep the installer under 2 GB.
rm -rf "$root/opt/hermes/models/faster-whisper-base" "$root/opt/hermes/voices"
# Package documentation except the licences, and translations for languages other than English.
find "$root/usr/share/doc" -type f ! -name copyright -delete
find "$root/usr/share/doc" -type d -empty -delete
find "$root/usr/share/locale" -mindepth 1 -maxdepth 1 -type d ! -name 'en*' -exec rm -rf {} +
# Caches that are rebuilt on use.
rm -rf "$root/home/hermes-seat/.hermes/cache" "$root/var/cache/man"
find "$root/var/log" -type f -name '*.gz' -delete
# Build leftovers that should not ship: scratch files in /tmp, root's caches (an onnxruntime device ID
# that every install would share), Hermes's config backups and logs from build-time runs.
find "$root/tmp" "$root/var/tmp" -mindepth 1 -delete
rm -rf "$root/root/.cache" "$root/home/hermes-seat/.cache" "$root/home/hermes-seat/.hermes/backups"
find "$root/root/.hermes/logs" "$root/home/hermes-seat/.hermes/logs" -type f -delete 2>/dev/null || :
# The build container's DNS server is no use on a real computer: point resolv.conf at NetworkManager's,
# as the installer does (hermes-finalize). The next build copies a real one back in before apt runs.
ln -sfn /run/NetworkManager/resolv.conf "$root/etc/resolv.conf"
