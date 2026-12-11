#!/bin/sh
# In an amd64 Debian build container, assemble a FAT-compatible USB file tree.
set -eu
: "${ISO:?set ISO to the verified Debian standard live ISO}"
mkdir -p /build /out/live /out/boot/grub
cd /build
root=/build/root
if ! test -d "$root/var/lib/hermes-chat/profile"; then
xorriso -osirrox on -indev "$ISO" -extract /live /build/live -extract /EFI /out/EFI -end
unsquashfs -no-progress -processors 2 -d /build/root /build/live/filesystem.squashfs
# Debian Live's RAM overlay holds the session. No installer or swap is started.
cp --remove-destination /etc/resolv.conf "$root/etc/resolv.conf"
printf '#!/bin/sh\nexit 101\n' > "$root/usr/sbin/policy-rc.d"
chmod 755 "$root/usr/sbin/policy-rc.d"
printf 'deb https://deb.debian.org/debian trixie main\n' > "$root/tmp/hermes-build.list"
apt_live() { chroot "$root" apt-get -o Dir::Etc::sourcelist=/tmp/hermes-build.list -o Dir::Etc::sourceparts=- "$@"; }
apt_live -o Acquire::Retries=2 update
DEBIAN_FRONTEND=noninteractive apt_live -y --no-install-recommends install gcc libc6-dev bubblewrap git ca-certificates
chroot "$root" apt-get clean
rm "$root/usr/sbin/policy-rc.d" "$root/tmp/hermes-build.list"
tar -xf /payload/runtime.tar -C "$root"
install -d "$root/opt/hermes-os" "$root/etc/hermes-os"
install -m 0644 /src/prototype/app.py /src/prototype/adapter.py /src/vm/offline-provider.py "$root/opt/hermes-os/"
install -m 0644 /src/vm/config.yaml "$root/etc/hermes-os/config.yaml"
install -m 0644 /src/vm/*.service "$root/etc/systemd/system/"
chroot "$root" useradd --system --create-home --home-dir /var/lib/hermes-chat --shell /usr/sbin/nologin hermes-chat
chroot "$root" install -d -o hermes-chat -g hermes-chat -m 0700 /var/lib/hermes-chat/profile
fi
# devtmpfs supplies the real device on boot; Git needs writable null in the chroot.
rm -f "$root/dev/null"
mknod -m 666 "$root/dev/null" c 1 3
test -c "$root/dev/urandom" || mknod -m 444 "$root/dev/urandom" c 1 9
if test -d "$root/var/lib/hermes-chat/app.git"; then mv "$root/var/lib/hermes-chat/app.git" "/build/incomplete-repo.$$"; fi
chroot "$root" runuser -u hermes-chat -- sh -ec '
    export HOME=/var/lib/hermes-chat
    git config --global user.name "Hermes OS"
    git config --global user.email workspace@hermes.invalid
    touch "$HOME/profile/config.yaml"
    /opt/hermes/env/bin/python /opt/hermes-os/app.py "$HOME/app.git" init'
chroot "$root" systemctl mask getty@tty1.service live-config.service
chroot "$root" systemctl enable hermes-offline-provider.service hermes-chat.service
mksquashfs "$root" /out/live/filesystem.squashfs -noappend -no-progress -comp zstd -processors 2
cp -L /build/live/vmlinuz /out/live/vmlinuz
cp -L /build/live/initrd.img /out/live/initrd.img
cp /src/vm/live/grub.cfg /out/boot/grub/grub.cfg
xorriso -osirrox on -indev "$ISO" -extract /.disk /out/.disk -end
touch /out/live/hermes-usb.marker
efi=$(find /out/EFI -iname bootx64.efi -print -quit)
test -n "$efi"
cp /src/vm/live/grub.cfg "$(dirname "$efi")/grub.cfg"
