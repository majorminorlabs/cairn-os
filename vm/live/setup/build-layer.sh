#!/bin/sh
# Run in a fresh amd64 live-media-tools container with /src, /out and /base.squashfs mounted.
set -eu
apt-get update -qq
apt-get install -y --no-install-recommends rsync
unsquashfs -no-progress -processors 4 -d /base /base.squashfs
cp -a --reflink=auto /base /new
cp --remove-destination /etc/resolv.conf /new/etc/resolv.conf
printf '#!/bin/sh\nexit 101\n' > /new/usr/sbin/policy-rc.d
chmod 755 /new/usr/sbin/policy-rc.d
printf 'deb https://deb.debian.org/debian trixie main\n' > /new/tmp/wifi.list
guest_apt() { chroot /new apt-get -o Dir::Etc::sourcelist=/tmp/wifi.list -o Dir::Etc::sourceparts=- "$@"; }
guest_apt update -qq
DEBIAN_FRONTEND=noninteractive guest_apt install -y --no-install-recommends network-manager
chroot /new apt-get clean
rm /new/usr/sbin/policy-rc.d /new/tmp/wifi.list
exec sh /src/vm/live/setup/apply.sh
