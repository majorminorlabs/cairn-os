#!/bin/sh
# Update an installed Cairn OS computer in place. From the extracted update folder, run as
# the administrator:  sudo sh update-installed.sh
# Files, Wi-Fi networks, the Portal sign-in and the workspace history are left as they are.
set -eu
cd "$(dirname "$0")"
if test "$(id -u)" != 0; then
    echo 'Run this as the administrator: sudo sh update-installed.sh' >&2
    exit 1
fi
if ! test -f /etc/hermes-os/config.yaml || ! test -f /opt/hermes-desktop/seat.py; then
    echo 'This computer does not have the Cairn OS graphical seat installed.' >&2
    exit 1
fi
sha256sum --quiet -c SHA256SUMS
sh ./provision.sh "$PWD"
echo 'Hermes can now build and revise your workspace. Restart the computer when ready.'
