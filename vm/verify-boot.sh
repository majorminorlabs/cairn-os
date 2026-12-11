#!/bin/sh
# Boot a disposable copy of the Debian base with QEMU software emulation.
set -eu
cd "$(dirname "$0")/.."
base_dir=$(cd .local-build/vm && pwd)
base=debian-13-genericcloud-amd64.qcow2
expected=f5bb8e84eb2b99de53f38b2cfaad68364bdcebace3007235c367678f03b628d18b09fc20ee214c25c85a6f3e6eb4cdb68fce9978337e8939ca1f35d76ecf8407
printf '%s  %s\n' "$expected" "$base_dir/$base" | shasum -a 512 -c -
run=$(mktemp -d "$base_dir/boot.XXXXXX")
cat > "$run/user-data" <<'SEED'
#cloud-config
users: []
ssh_pwauth: false
runcmd:
  - [sh, -ec, 'test "$(uname -m)" = x86_64 && echo HERMES_BASE_BOOT_OK > /dev/ttyS0']
power_state:
  mode: poweroff
  timeout: 30
SEED
echo 'instance-id: hermes-os-base-verification' > "$run/meta-data"
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges \
    -v "$base_dir/$base:/base.qcow2:ro" -v "$run:/vm" hermes-os/vm-tools:local \
    sh -ec 'genisoimage -quiet -output seed.iso -volid cidata -joliet -rock user-data meta-data
            qemu-img create -q -f qcow2 -F qcow2 -b /base.qcow2 overlay.qcow2
            timeout 15m qemu-system-x86_64 -machine q35 -accel tcg -cpu max \
                -m 1536 -smp 2 -display none -serial file:serial.log -monitor none \
                -nic none -no-reboot -drive file=overlay.qcow2,if=virtio \
                -drive file=seed.iso,media=cdrom,readonly=on'
grep -x 'HERMES_BASE_BOOT_OK[[:space:]]*' "$run/serial.log"
printf 'Guest evidence in %s\n' "$run"
