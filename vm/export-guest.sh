#!/bin/sh
# Flatten the installed guest and compare all guest-visible sectors before delivery.
set -eu
cd "$(dirname "$0")/.."
vm_dir=$(cd .local-build/vm && pwd)
instance=$(cd "${1:?provide the installed instance}" && pwd)
grep -qx 'HERMES_PROVISION_OK[[:space:]]*' "$instance/serial.log"
output=$(mktemp -d "$PWD/.local-build/export-guest.XXXXXX")
name=hermes-os-offline-amd64.qcow2
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges \
    -v "$vm_dir/debian-13-genericcloud-amd64.qcow2:/base.qcow2:ro" \
    -v "$instance/overlay.qcow2:/installed.qcow2:ro" -v "$output:/export" \
    hermes-os/vm-tools:local sh -ec '
        qemu-img convert -O qcow2 /installed.qcow2 /export/candidate.partial
        qemu-img check /export/candidate.partial
        qemu-img compare /installed.qcow2 /export/candidate.partial
        mv /export/candidate.partial "/export/$1"
    ' sh "$name"
(cd "$output" && shasum -a 256 "$name" > "$name.sha256")
printf 'Standalone guest in %s\n' "$output"
