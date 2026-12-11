#!/bin/sh
# Install the full browser chosen in setup and make it the default. Waits until the computer is
# online and keeps trying, so a choice made offline still arrives later.
#   get-browser.sh chromium|chrome|firefox [WISH_FILE]
# WISH_FILE (the seat's record of the choice) is removed once the browser is installed.
set -u
choice=${1:?chromium, chrome or firefox}
wish=${2:-}
log=${XDG_STATE_HOME:-$HOME/.local/state}/cairn-get-browser.log
mkdir -p "$(dirname "$log")"
exec >>"$log" 2>&1
echo "$(date) installing $choice"

case $choice in
    chromium) package=chromium; app=chromium ;;
    chrome) package=google-chrome-stable; app=google-chrome ;;
    firefox) package=firefox-esr; app=firefox-esr ;;
    *) echo "unknown browser: $choice"; exit 2 ;;
esac

install_it() {
    if test "$choice" = chrome; then
        # Google does not allow Chrome to be shipped with other systems, so it comes from Google.
        # Its package adds Google's software source, which keeps it updated.
        deb=$(mktemp --suffix=.deb) || return 1
        wget -q -O "$deb" https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb &&
            sudo -n env DEBIAN_FRONTEND=noninteractive apt-get install -y -q "$deb"
        status=$?
        rm -f "$deb"
        return $status
    fi
    sudo -n apt-get update -q &&
        sudo -n env DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends "$package"
}

tries=0
until dpkg-query -W -f='${db:Status-Abbrev}' "$package" 2>/dev/null | grep -q '^ii'; do
    if nm-online -q -t 30 2>/dev/null; then
        install_it && break
        tries=$((tries + 1)); echo "attempt $tries failed"
    fi
    test "$tries" -ge 20 && { echo "giving up after $tries attempts"; exit 1; }
    sleep 60
done

# Its package makes it the system's x-www-browser (it outranks Cairn Web). Also make it the app
# that opens web links for this account (Hermes's /login, links in apps). Cairn Web stays installed.
for type in x-scheme-handler/http x-scheme-handler/https text/html; do
    gio mime "$type" "$app.desktop" >/dev/null || :
done
test -n "$wish" && rm -f "$wish"
echo "$(date) $package installed and set as the default browser"
