#!/bin/sh
# Inside the Debian build container. /new is the prepared Hermes Wi-Fi root.
set -eu
test -x /new/opt/hermes/env/bin/hermes
test ! -e /graph
cp -a /new /graph
# The Hermes runtime with its voice extras (vm/runtime.Dockerfile), when given.
if test -n "${RUNTIME:-}"; then
    rm -rf /graph/opt/hermes
    tar -xf "$RUNTIME" -C /graph
    test -x /graph/opt/hermes/env/bin/hermes
fi
# Hermes is installed read-only, so compile its Python once here instead of on every start.
chroot /graph /opt/hermes/env/bin/python -m compileall -q --invalidation-mode unchecked-hash /opt/hermes >/dev/null || :
cp --remove-destination /etc/resolv.conf /graph/etc/resolv.conf
printf '#!/bin/sh\nexit 101\n' >/graph/usr/sbin/policy-rc.d
chmod 755 /graph/usr/sbin/policy-rc.d
# The live medium's package source (file:/run/live/medium) exists neither here nor on the installed
# disk, and makes every apt update fail; the network mirror stays.
sed -i '/file:\/run\/live\/medium/d' /graph/etc/apt/sources.list
chroot /graph apt-get update
# The base packages and those of every stock recipe (desktop/stock/NAME/packages).
cat /src/desktop/packages /src/desktop/stock/*/packages 2>/dev/null |
    xargs chroot /graph env DEBIAN_FRONTEND=noninteractive apt-get -y --no-install-recommends install
chroot /graph apt-get clean
rm /graph/usr/sbin/policy-rc.d
sh /src/desktop/install.sh
mksquashfs /graph /out/installed-base.squashfs -comp zstd -noappend -no-progress
