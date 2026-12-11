#!/bin/sh
# Exercise tty2 login and restart a failed kiosk on a disposable guest.
set -eu
cd "$(dirname "$0")/.."
base=$(cd .local-build/vm && pwd)
instance=$(cd "${1:?provide a provisioned guest directory}" && pwd)
grep -qx 'HERMES_PROVISION_OK[[:space:]]*' "$instance/serial.log"
work=$(mktemp -d "$base/recovery.XXXXXX")
cat > "$work/user-data" <<'SEED'
#cloud-config
users: []
ssh_pwauth: false
bootcmd:
  - [systemctl, mask, --now, serial-getty@ttyS0.service]
runcmd:
  - |
    exec >/dev/ttyS0 2>&1
    set -eu
    mount -o ro LABEL=cidata /mnt
    # Keep the temporary login hash in RAM. Never unlock the installed image.
    awk -F: 'BEGIN{OFS=":"} $1=="root"{getline h < "/mnt/login.hash"; $2=h} {print}' /etc/shadow > /run/recovery-shadow
    chmod 600 /run/recovery-shadow
    mount --bind /run/recovery-shadow /etc/shadow
    install -m 0700 /mnt/recover /usr/local/sbin/recover
    systemctl stop hermes-chat
    systemctl start getty@tty2
    watch_tty() {
        for i in $(seq 1 180); do
            if grep -aq "$1" /dev/vcs2; then return 0; fi
            sleep 1
        done
        return 1
    }
    # VT_ACTIVATE on tty0 selects the maintenance console.
    python3 -c 'import fcntl; fcntl.ioctl(open("/dev/tty0", "rb"), 0x5606, 2)'
    watch_tty 'login:'
    echo RECOVERY_LOGIN_READY
    watch_tty 'Password:'
    echo RECOVERY_PASSWORD_READY
    watch_tty 'root@'
    echo RECOVERY_SHELL_READY
    for i in $(seq 1 300); do
        if test -f /run/recovered && systemctl is-active --quiet hermes-chat && grep -aiq ctx /dev/vcs1; then
            echo HERMES_RECOVERY_PASS
            exit 0
        fi
        sleep 2
    done
    exit 1
power_state:
  mode: poweroff
  timeout: 30
SEED
echo 'instance-id: hermes-recovery-test' > "$work/meta-data"
cat > "$work/recover" <<'RESCUE'
#!/bin/sh
set -eu
test "$(id -u)" = 0
test "$(tty)" = /dev/tty2
systemctl restart hermes-chat
touch /run/recovered
RESCUE
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges \
    -v "$base/debian-13-genericcloud-amd64.qcow2:/base.qcow2:ro" \
    -v "$instance/overlay.qcow2:/installed.qcow2:ro" -v "$work:/vm" \
    hermes-os/vm-tools:local bash -ec '
    umask 077
    password=$(od -An -N16 -tx1 /dev/urandom | tr -d " \n")
    printf "%s\n" "$password" | openssl passwd -6 -stdin > /dev/shm/login.hash
    genisoimage -quiet -output /dev/shm/seed.iso -volid cidata -rock user-data meta-data recover /dev/shm/login.hash
    qemu-img create -q -f qcow2 -F qcow2 -b /installed.qcow2 recovery.qcow2
    timeout 25m qemu-system-x86_64 -machine q35 -accel tcg -cpu max -m 2048 -smp 2 \
        -no-reboot -nic none -display none -monitor tcp:127.0.0.1:4545,server,nowait \
        -serial file:serial.log -drive file=recovery.qcow2,if=virtio -drive file=/dev/shm/seed.iso,media=cdrom,readonly=on &
    guest=$!
    await_marker() {
        until grep -aq "^$1" serial.log 2>/dev/null; do kill -0 "$guest"; sleep 1; done
    }
    await_marker RECOVERY_LOGIN_READY
    exec 3<>/dev/tcp/127.0.0.1/4545
    type_word() {
        local word=$1
        while test -n "$word"; do
            echo "sendkey ${word:0:1}" >&3
            word=${word:1}
            sleep 0.15
        done
        echo "sendkey ret" >&3
    }
    type_word root
    await_marker RECOVERY_PASSWORD_READY
    type_word "$password"
    unset password
    await_marker RECOVERY_SHELL_READY
    type_word recover
    sleep 2
    echo "sendkey ctrl-alt-f1" >&3
    exec 3>&-
    wait "$guest"
    grep -a "^HERMES_RECOVERY_PASS" serial.log'
printf 'Recovery evidence in %s\n' "$work"
