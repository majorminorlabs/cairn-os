#!/bin/sh
# Guest-side probe for a credential-free verification overlay.
set -eu
exec >/dev/ttyS0 2>&1
repo=/var/lib/hermes-chat/app.git
state=/var/lib/hermes-chat
as_chat() { runuser -u hermes-chat -- env HOME="$state" HERMES_OS_RUNNER=bubblewrap "$@"; }
head_id() { as_chat git --git-dir="$repo" rev-parse HEAD; }
phase=${1:?apply or undo}
# Only this explicitly credential-free fixture may emit its console diagnostics.
if ! grep -q 'offline-integration' /etc/hermes-os/config.yaml; then exit 2; fi
diagnose() {
    status=$?
    if test "$status" -ne 0; then
        systemctl show hermes-chat.service -p ActiveState -p SubState -p NRestarts -p ExecMainStatus
        journalctl -b -u hermes-chat.service -n 15 --no-pager
        journalctl -b -u hermes-os-gateway.service -n 15 --no-pager
        journalctl -b -u hermes-offline-provider.service -n 5 --no-pager
        fold -w 80 /dev/vcs1 | tail -20
    fi
}
trap diagnose EXIT
initial=$(head_id)
case "$phase" in
    apply) test -z "$(as_chat git --git-dir="$repo" ls-tree HEAD)" ;;
    undo)
        test "$(as_chat /opt/hermes/env/bin/python /opt/hermes-os/app.py "$repo" run)" = "Night Shift"
        echo "HERMES_REBOOT_PERSISTED $initial"
        ;;
    *) exit 2 ;;
esac
for i in $(seq 1 180); do
    systemctl is-active --quiet hermes-chat.service && grep -aiq 'ctx' /dev/vcs1 && break
    if test "$((i % 30))" -eq 0; then
        systemctl show hermes-chat.service -p NRestarts -p MainPID -p SubState
        ps -u hermes-chat -o pid,etime,pcpu,comm
    fi
    sleep 2
done
systemctl is-active --quiet hermes-chat.service
grep -aiq 'ctx' /dev/vcs1
pid=$(systemctl show hermes-chat.service -p MainPID --value)
test "$pid" -gt 1
for path in /boot /opt/hermes/env/bin/hermes /etc/systemd/system/hermes-chat.service "$state/profile/config.yaml"; do
    nsenter --target "$pid" --mount -- runuser -u hermes-chat -- sh -ec 'test -e "$1" && test ! -w "$1"' sh "$path"
done
echo "HERMES_PROTECTED_PATHS_OK"
echo "HERMES_SCREEN_READY $phase"
awk '{print "Guest seconds to observed Hermes screen:", $1}' /proc/uptime
awk '/^MemTotal:|^MemAvailable:/{print}' /proc/meminfo
for i in $(seq 1 180); do
    current=$(head_id)
    if test "$initial" != "$current"; then
        parent=$(as_chat git --git-dir="$repo" rev-parse "$current^")
        test "$parent" = "$initial"
        output=$(as_chat /opt/hermes/env/bin/python /opt/hermes-os/app.py "$repo" run)
        case "$phase" in
            apply) test "$output" = 'Night Shift' ;;
            undo)
                test "$output" = 'Empty workspace'
                restored=$(as_chat git --git-dir="$repo" rev-parse "$current^{tree}")
                baseline=$(as_chat git --git-dir="$repo" rev-parse "$initial^^{tree}")
                test "$restored" = "$baseline"
                ;;
        esac
        echo "HERMES_CONSOLE_PASS $phase $current"
        exit 0
    fi
    sleep 2
done
echo "Console edit timed out"
exit 1
