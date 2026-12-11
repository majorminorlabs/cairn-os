#!/bin/sh
# Apply a profile revision to a new, independent overlay of a provisioned guest.
set -eu
cd "$(dirname "$0")/.."
vm_dir=$(cd .local-build/vm && pwd)
source_dir=$(cd "${1:?provide a provisioned guest directory}" && pwd)
grep -qx 'HERMES_PROVISION_OK[[:space:]]*' "$source_dir/serial.log"
out=$(mktemp -d "$vm_dir/hermes.XXXXXX")
cp vm/config.yaml "$out/new-profile.yaml"
cp prototype/app.py prototype/adapter.py "$out/"
cp vm/hermes-chat.service vm/hermes-os-gateway.service "$out/"
echo "instance-id: profile-${out##*/}" > "$out/meta-data"
cat > "$out/user-data" <<'SEED'
#cloud-config
users: []
ssh_pwauth: false
bootcmd:
  - [systemctl, mask, --runtime, hermes-chat.service, hermes-os-gateway.service]
  - [systemctl, mask, --now, serial-getty@ttyS0.service]
runcmd:
  - |
    set -eu
    mkdir -p /mnt/profile-seed
    mount -o ro LABEL=cidata /mnt/profile-seed
    install -m 0644 /mnt/profile-seed/new-profile.yaml /etc/hermes-os/config.yaml
    install -m 0644 /mnt/profile-seed/*.service /etc/systemd/system/
    install -m 0644 /mnt/profile-seed/app.py /mnt/profile-seed/adapter.py /opt/hermes-os/
    systemctl daemon-reload
    cmp /mnt/profile-seed/new-profile.yaml /etc/hermes-os/config.yaml
    echo HERMES_PROVISION_OK > /dev/ttyS0
power_state:
  mode: poweroff
  timeout: 30
SEED
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges \
    -v "$vm_dir/debian-13-genericcloud-amd64.qcow2:/base.qcow2:ro" \
    -v "$source_dir/overlay.qcow2:/installed.qcow2:ro" -v "$out:/vm" \
    hermes-os/vm-tools:local sh -ec '
        qemu-img convert -O qcow2 -B /base.qcow2 -F qcow2 /installed.qcow2 overlay.qcow2
        genisoimage -quiet -output seed.iso -volid cidata -rock user-data meta-data new-profile.yaml app.py adapter.py *.service
        timeout 15m qemu-system-x86_64 -machine q35 -accel tcg -cpu max -smp 2 -m 2048 \
            -display none -serial file:serial.log -monitor none -nic none -no-reboot \
            -drive file=overlay.qcow2,if=virtio -drive file=seed.iso,media=cdrom,readonly=on'
grep -qx 'HERMES_PROVISION_OK[[:space:]]*' "$out/serial.log"
printf 'Provisioned guest in %s\n' "$out"
