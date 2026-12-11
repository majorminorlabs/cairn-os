#!/bin/sh
# Run only inside the disposable VM from the read-only HERMESDATA volume.
set -eu
media=/mnt/hermes-media
test -f "$media/runtime.tar"
test "$(systemd-detect-virt)" = qemu
test "$(uname -m)" = x86_64
export DEBIAN_FRONTEND=noninteractive
# Install by package name from a local APT index so APT orders pre-dependencies.
repo=/var/tmp/hermes-debs
mkdir -p "$repo"
mount --bind "$media/debs" "$repo"
index=/var/tmp/hermes-apt
mkdir -p "$index"
ln -s "$repo" "$index/debs"
for archive in "$repo"/*.deb; do
    dpkg-deb --field "$archive"
    printf 'Filename: debs/%s\n' "${archive##*/}"
    printf 'Size: %s\n' "$(stat -c %s "$archive")"
    printf 'SHA256: %s\n\n' "$(sha256sum "$archive" | cut -d' ' -f1)"
done > "$index/Packages"
printf 'deb [trusted=yes] file:%s ./\n' "$index" > "$index/offline.list"
local_apt() { apt-get -o Dir::Etc::sourcelist="$index/offline.list" -o Dir::Etc::sourceparts=- "$@"; }
local_apt update
local_apt -y --no-install-recommends install gcc libc6-dev bubblewrap git ca-certificates
umount "$repo"
tar -xf "$media/runtime.tar" -C /
install -d -m 0755 /opt/hermes-os /etc/hermes-os
install -m 0644 "$media/app.py" "$media/adapter.py" "$media/offline-provider.py" /opt/hermes-os/
install -m 0644 "$media/hermes-chat.service" "$media/hermes-os-gateway.service" "$media/hermes-offline-provider.service" /etc/systemd/system/
if ! id hermes-chat >/dev/null 2>&1; then
    useradd --system --create-home --home-dir /var/lib/hermes-chat --shell /usr/sbin/nologin hermes-chat
fi
state=/var/lib/hermes-chat
install -d -o hermes-chat -g hermes-chat -m 0700 "$state/profile"
as_chat() { runuser -u hermes-chat -- env HOME="$state" "$@"; }
as_chat git config --global user.name 'Hermes OS'
as_chat git config --global user.email 'workspace@hermes.invalid'
if ! test -d "$state/app.git"; then
    as_chat /opt/hermes/env/bin/python /opt/hermes-os/app.py "$state/app.git" init
fi
install -m 0644 "$media/config.yaml" /etc/hermes-os/config.yaml
touch "$state/profile/config.yaml"
systemctl daemon-reload
systemctl mask getty@tty1.service systemd-networkd-wait-online.service
systemctl enable hermes-offline-provider.service hermes-chat.service
