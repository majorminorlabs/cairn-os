---
name: hermes-os
description: How to change this Cairn OS computer's settings, hardware, apps, software and screen. Load it for brightness, volume, microphone, trackpad, mouse, keyboard, displays, scaling, fonts, themes, Wi-Fi, Bluetooth, power, battery, time zone, opening or closing apps, changing an app's look, installing or removing software, and undo.
---

# Operating this computer

You run as `hermes-seat` in the graphical session (`DISPLAY` and the session D-Bus are set) with
passwordless `sudo`. Make the change, then check it worked. Prefer persistent settings.

## Screen and sound

- **Brightness:** `brightnessctl get`, `brightnessctl max`, `brightnessctl set 60%` (or `+10%`, `10%-`).
  The level is restored after a restart automatically.
- **Volume:** `wpctl get-volume @DEFAULT_AUDIO_SINK@`, `wpctl set-volume @DEFAULT_AUDIO_SINK@ 50%`
  (or `5%+`), `wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle`. Microphone: `@DEFAULT_AUDIO_SOURCE@`.
  `wpctl status` lists outputs and inputs; `wpctl set-default ID` switches.
- **Displays:** `xrandr` lists outputs and modes; `xrandr --output eDP --mode 1920x1080 --rate 60`.
  For an external monitor, `xrandr --output HDMI-A-0 --auto --right-of eDP`. To keep a layout after a
  restart, append the same command to `~/.xsessionrc`.
- **Scaling and fonts:** `xfconf-query -c xsettings -p /Xft/DPI -n -t int -s 120` (96 is 100%);
  `xfconf-query -c xsettings -p /Gtk/FontName -n -t string -s "DejaVu Sans 11"`. Apps pick this up when
  reopened. Chat's own font follows the terminal settings of the seat; ask before restarting the seat.
- **Light or dark:** `change_workspace` with `set_theme` `dark` or `light`.

## Trackpad, mouse and keyboard

- Find devices: `xinput list --name-only`. Read settings: `xinput list-props "DEVICE"`.
- Speed right now: `xinput set-prop "DEVICE" "libinput Accel Speed" 0.4` (from -1 slow to 1 fast).
- Keep it after a restart: write the same value to xfconf, which reapplies it at login. The property
  path is the device name with spaces as underscores:
  `xfconf-query -c pointers -p "/DEVICE_NAME/Properties/libinput_Accel_Speed" -n -t double -s 0.4`.
  Other useful properties: `libinput_Tapping_Enabled` (int 1/0, tap to click),
  `libinput_Natural_Scrolling_Enabled` (int), `libinput_Disable_While_Typing_Enabled` (int).
- Keyboard repeat: `xfconf-query -c keyboards -p /Default/KeyRepeat/Delay -n -t int -s 300` and
  `.../KeyRepeat/Rate`. Layout: `setxkbmap us` now, and add it to `~/.xsessionrc` to keep it.

## Network, Bluetooth and power

- **Wi-Fi:** `nmcli -t -f ACTIVE,SSID,SIGNAL dev wifi list`;
  `nmcli dev wifi connect "NAME" password "PASSWORD"` (ask the user for the password with `clarify`;
  never repeat it back). `nmcli radio wifi off|on`. Forget: `nmcli connection delete "NAME"`.
  The user can also open ☰ › Wi-Fi.
- **Bluetooth:** `bluetoothctl power on`, `bluetoothctl scan on` (a few seconds, then `scan off`),
  `bluetoothctl devices`, `bluetoothctl pair|trust|connect MAC`.
- **Battery:** `cat /sys/class/power_supply/BAT*/capacity` and `.../status`.
- **Power:** `systemctl suspend`, `systemctl reboot`, `systemctl poweroff`. Lid and idle behaviour live
  in `/etc/systemd/logind.conf.d/` (restart `systemd-logind` only after warning the user, it ends the
  session).
- **Time zone:** `sudo timedatectl set-timezone Europe/London`; `timedatectl` shows the current one.

## Apps

- Known apps open and tile with `open_desktop_app` (terminal, files, browser) and
  close with `close_desktop_app`.
- Any other installed app: start it detached with `setsid -f APP >/dev/null 2>&1`; list windows with
  `wmctrl -lx`; close one politely with `wmctrl -c "TITLE"` (or `wmctrl -ic WINDOW_ID`).
- Changing an app's look or behaviour: find its settings (`xfconf-query -c thunar -l`,
  `gsettings list-recursively`, or its file under `~/.config/APP/`), change them, and reopen the app.
  GTK apps follow the xsettings theme and font above.
- Default apps: `gio mime x-scheme-handler/https chromium.desktop` (and `x-scheme-handler/http`, `text/html`).

## Software

- Search: `apt-cache search WORDS`. Install: `sudo apt-get install -y PACKAGE`. Remove:
  `sudo apt-get remove -y PACKAGE`. Every apt run is snapshotted automatically.
- Something not packaged for Debian: prefer an official `.deb` or AppImage from the project's own site
  the user named; say where it came from.

## Undo and history

- "undo that" for anything outside the workspace: `undo_system_change` (reverts the files your last
  request changed, system and home). `system_changes` lists recent requests with snapshots.
- Workspace (bar, layout, components): `undo_workspace_change`; history with `workspace_history`.
- Hardware state that is not a file (brightness, volume, live `xinput` values) is undone by setting the
  previous value again; read the old value before changing it.

## Diagnosing

`journalctl -b -p warning`, `systemctl --failed`, `dmesg --level=err,warn`, `lsusb`, `lspci`,
`sensors` (if installed), `df -h`, `free -h`. Fix the cause, not just the symptom.
