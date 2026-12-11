#!/bin/sh
# In an amd64 Debian trixie container with the project at /src and the prepared root at /graph
# (read only):
# assemble an offline update folder at /out/"Hermes Update" with the exact package archives.
set -eu
out="/out/Hermes Update"
rm -rf "$out"
install -d "$out/debs"
cd /src/desktop
cp appmenu.py bridge.js chat-attach client.py COMPONENTS.md components.py controls.py firststart.py \
   get-browser.sh get-voice.sh HERMES.md provision.sh seat.py session tools.py update-installed.sh web.py workspace.py "$out/"
cp /src/vm/live/setup/network "$out/"
cp -R defaults "$out/defaults"
# Resolve against the installed system's package database, read-only, with this container's apt.
work=$(mktemp -d)
mkdir -p "$work/lists/partial" "$work/archives/partial"
printf 'deb http://deb.debian.org/debian trixie main\n' > "$work/sources.list"
apt_graph() {
    apt-get -o Dir::State::status=/graph/var/lib/dpkg/status -o Dir::State::Lists="$work/lists" \
        -o Dir::Cache::archives="$work/archives" -o Dir::Etc::sourcelist="$work/sources.list" \
        -o Dir::Etc::sourceparts=- -o APT::Architecture=amd64 "$@"
}
apt_graph -qq update
apt_graph -y -qq --download-only --no-install-recommends install gir1.2-webkit2-4.1 gir1.2-wnck-3.0
mv "$work"/archives/*.deb "$out/debs/"
rm -rf "$work"
cd "$out"
find . -type f ! -name SHA256SUMS | sort | xargs sha256sum > SHA256SUMS
echo "$out: $(ls debs | wc -l) packages, $(du -sh . | cut -f1)"
