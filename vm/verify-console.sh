#!/bin/sh
# Boot twice with real emulated key presses and independent in-guest assertions.
set -eu
cd "$(dirname "$0")/.."
instance=$(cd "${1:?provide a provisioned guest directory}" && pwd)
base_dir=$(cd .local-build/vm && pwd)
grep -qx 'HERMES_PROVISION_OK[[:space:]]*' "$instance/serial.log"
run=$(mktemp -d "$base_dir/console.XXXXXX")
cp vm/observe-console.sh "$run/"
for phase in apply undo; do
    cat > "$run/user-data" <<SEED
#cloud-config
users: []
ssh_pwauth: false
bootcmd:
  - [systemctl, mask, --now, serial-getty@ttyS0.service]
runcmd:
  - |
    exec >/dev/ttyS0 2>&1
    set -ex
    mkdir -p /mnt/testseed
    mount -o ro LABEL=cidata /mnt/testseed
    sh -x /mnt/testseed/observe-console.sh $phase
power_state:
  mode: poweroff
  timeout: 30
SEED
    echo "instance-id: hermes-console-$phase" > "$run/meta-data"
    docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges \
        -e PHASE="$phase" -v "$base_dir/debian-13-genericcloud-amd64.qcow2:/base.qcow2:ro" \
        -v "$instance/overlay.qcow2:/installed.qcow2:ro" -v "$run:/vm" hermes-os/vm-tools:local bash -ec '
        test -f test.qcow2 || qemu-img create -q -f qcow2 -F qcow2 -b /installed.qcow2 test.qcow2
        genisoimage -quiet -output seed.iso -volid cidata -rock user-data meta-data observe-console.sh
        log=$PHASE.log
        timeout 30m qemu-system-x86_64 -machine q35 -accel tcg -cpu max -smp 2 -m 3072 \
            -display none -serial file:$log -monitor tcp:127.0.0.1:4545,server,nowait -nic none \
            -no-reboot -drive file=test.qcow2,if=virtio -drive file=seed.iso,media=cdrom,readonly=on &
        guest=$!
        while kill -0 "$guest" 2>/dev/null && ! grep -aq "^HERMES_SCREEN_READY" "$log" 2>/dev/null; do sleep 2; done
        if kill -0 "$guest" 2>/dev/null; then
            exec 3<>/dev/tcp/127.0.0.1/4545
            echo "screendump /vm/$PHASE-ready.ppm" >&3
            keys="b u i l d spc n i g h t spc s h i f t ret"
            if test "$PHASE" = undo; then keys="u n d o ret"; fi
            for key in $keys; do echo "sendkey $key" >&3; sleep 0.2; done
            echo "screendump /vm/$PHASE-submitted.ppm" >&3
            exec 3>&-
        fi
        wait "$guest"
        grep -a "^HERMES_CONSOLE_PASS $PHASE " "$log"'
done
printf 'Console evidence in %s\n' "$run"
