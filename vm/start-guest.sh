#!/bin/sh
# Open the guest's VGA text console in the current terminal.
set -eu
cd "$(dirname "$0")/.."
vm_dir=$(cd .local-build/vm && pwd)
instance=$(cd "${1:?provide the provisioned guest directory}" && pwd)
case "$instance" in "$vm_dir"/hermes.*) ;; *) echo "Expected a project guest directory" >&2; exit 1 ;; esac
grep -qx 'HERMES_PROVISION_OK[[:space:]]*' "$instance/serial.log" || {
    echo "Guest provisioning did not pass" >&2
    exit 1
}
test -f "$instance/overlay.qcow2"
base="$vm_dir/debian-13-genericcloud-amd64.qcow2"
exec docker run --rm -it --network none --cap-drop ALL --security-opt no-new-privileges \
    -e LC_ALL=C.utf8 -e TERM=xterm-256color -v "$base:/base.qcow2:ro" -v "$instance:/vm" \
    hermes-os/vm-tools:local qemu-system-x86_64 -machine q35 -accel tcg -cpu max \
    -m 3072 -smp 2 -display curses -serial file:chat-boot.log -monitor none \
    -nic none -drive file=overlay.qcow2,if=virtio
