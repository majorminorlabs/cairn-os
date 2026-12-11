#!/bin/sh
# Assemble a fresh VM overlay from the tested cloud image and offline payload.
set -eu
cd "$(dirname "$0")/.."
vm_dir=$(cd .local-build/vm && pwd)
media=$(cd .local-build/guest-media && pwd)
base="$vm_dir/debian-13-genericcloud-amd64.qcow2"
expected=f5bb8e84eb2b99de53f38b2cfaad68364bdcebace3007235c367678f03b628d18b09fc20ee214c25c85a6f3e6eb4cdb68fce9978337e8939ca1f35d76ecf8407
printf '%s  %s\n' "$expected" "$base" | shasum -a 512 -c -
test -f "$media/runtime.tar"
test -n "$(find "$media/debs" -name 'gcc_*.deb' -print -quit)"
run=$(mktemp -d "$vm_dir/hermes.XXXXXX")
cp prototype/app.py prototype/adapter.py vm/hermes-chat.service vm/hermes-os-gateway.service vm/hermes-offline-provider.service vm/offline-provider.py vm/config.yaml vm/provision-guest.sh "$media/"
cat > "$run/user-data" <<'SEED'
#cloud-config
users: []
ssh_pwauth: false
runcmd:
  - |
    set -e
    mkdir -p /mnt/hermes-media
    mount -o ro LABEL=HERMESDATA /mnt/hermes-media
    sh /mnt/hermes-media/provision-guest.sh > /var/log/hermes-provision.log 2>&1 || { tail -20 /var/log/hermes-provision.log > /dev/ttyS0; exit 1; }
    echo HERMES_PROVISION_OK > /dev/ttyS0
power_state:
  mode: poweroff
  timeout: 30
SEED
echo 'instance-id: hermes-os-provision' > "$run/meta-data"
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges \
    -v "$base:/base.qcow2:ro" -v "$media:/media-src:ro" -v "$run:/vm" hermes-os/vm-tools:local sh -ec '
    genisoimage -quiet -output seed.iso -volid cidata -joliet -rock user-data meta-data
    genisoimage -quiet -iso-level 3 -output payload.iso -volid HERMESDATA -rock /media-src
    qemu-img create -q -f qcow2 -F qcow2 -b /base.qcow2 overlay.qcow2 16G
    timeout 60m qemu-system-x86_64 -machine q35 -accel tcg -cpu max -m 3072 -smp 2 \
        -display none -serial file:serial.log -monitor none -nic none -no-reboot \
        -drive file=overlay.qcow2,if=virtio -drive file=seed.iso,media=cdrom,readonly=on \
        -drive file=payload.iso,media=cdrom,readonly=on'
grep -x 'HERMES_PROVISION_OK[[:space:]]*' "$run/serial.log"
printf 'Provisioned guest in %s\n' "$run"
