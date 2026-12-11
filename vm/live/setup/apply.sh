#!/bin/sh
# Prepare the add-on after installing NetworkManager in a copy of the live root.
set -eu
root=/new
src=/src/vm/live/setup
install -m 0755 "$src/network" "$root/opt/hermes-os/"
install -m 0644 "$src"/*.service "$root/etc/systemd/system/"
sed -e '/^# Offline/d' -e 's/provider: custom/provider: nous/' -e '/base_url:/d' \
    -e 's@default: offline-integration@default: deepseek/deepseek-v4.1-flash@' -e '/context_length:/d' \
    /src/vm/config.yaml > "$root/etc/hermes-os/config.yaml"
sed -e 's/After=hermes-offline-provider.service/After=hermes-network.service/' \
    -e 's/Wants=hermes-offline-provider.service/Requires=hermes-network.service/' \
    /src/vm/hermes-os-gateway.service > "$root/etc/systemd/system/hermes-os-gateway.service"
# Mask the lower layer's offline responder, including its enabled symlink.
ln -sfn /dev/null "$root/etc/systemd/system/hermes-offline-provider.service"
ln -sfn /dev/null "$root/etc/systemd/system/NetworkManager-wait-online.service"
chroot "$root" systemctl enable NetworkManager.service
# NetworkManager owns DHCP and DNS in this live session.
ln -sfn /run/NetworkManager/resolv.conf "$root/etc/resolv.conf"
test -x "$root/usr/bin/nmtui-connect"
mkdir -p /delta
rsync -aH --compare-dest=/base/ "$root/" /delta/
mksquashfs /delta /out/hermes-network.squashfs -noappend -no-progress -comp zstd -processors 2
