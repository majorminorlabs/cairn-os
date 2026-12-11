Screenshots from the keyboard, saved or copied

What it does
Ctrl+Windows+Shift+3 saves a shot of the whole screen to ~/Media/Screenshots.
Ctrl+Windows+Shift+4 lets you drag a box and saves that part.
The same two chords without Shift put the shot on the clipboard instead of
saving it: Ctrl+Windows+3 and Ctrl+Windows+4.

Asked for
"build in a screenshot skill. ctrl+windows+shift+3 for fullscreen.
ctrl+windows+shift+4 for drag box screenshot. i think they should probably go
into /media folder. make this a /stock feature" — 2026-12-06, then "we also
want the same feature but copied to clipboard instead of saved, when omitting
the shift key. so ctrl+windows+3/4 copies to clipboard. all of that should be
/stock" — same day.

Hardware
A keyboard with a Windows key. This feature makes that key a real Windows
(Super) key again: the base system maps it to Ctrl with the xkb option
altwin:ctrl_win, and without that change the chords cannot be pressed (the
Windows key would send Ctrl, so Ctrl+Windows+3 arrives as Ctrl+3).

What gets installed
- /usr/local/bin/hermes-screenshot — full|region, save|copy; saves to
  ~/Media/Screenshots/Screenshot_<date>_<time>.png, or puts image/png on the
  clipboard with xclip. Esc cancels a region shot and nothing is written.
- /etc/X11/xorg.conf.d/00-keyboard.conf — XkbOptions emptied so the Windows
  key is Super_L (Super+E and Super+R come back with it).
- Four XFCE keyboard shortcuts (channel xfce4-keyboard-shortcuts, merged into
  ~/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-keyboard-shortcuts.xml):
  <Primary><Super>3, <Primary><Super>4, <Primary><Super><Shift>numbersign,
  <Primary><Super><Shift>dollar. The last two are written with the symbol
  Shift produces, because XFCE matches shortcuts by keysym and
  "<Shift>3" never fires (Shift+3 arrives as numbersign).
- ~/.hermes/skills/media/screenshots/SKILL.md — tells Hermes to use this helper
  instead of a browser capture, and how to diagnose the shortcuts.
- packages: maim, xclip.

How to check it works
  (Run on a live machine, log out and back in first: the running
  settings daemon keeps its own copy of the shortcuts until then.)
  Ctrl+Windows+Shift+3   new file appears in ~/Media/Screenshots
  Ctrl+Windows+3         paste (Ctrl+V) into any app, the shot appears
  xfconf-query -c xfce4-keyboard-shortcuts -lv | grep hermes-screenshot
  setxkbmap -query                     options line is now empty

Undo
  xfconf-query -c xfce4-keyboard-shortcuts -r \
      -p "/commands/custom/<Primary><Super>3" \
      -p "/commands/custom/<Primary><Super>4" \
      -p "/commands/custom/<Primary><Super><Shift>numbersign" \
      -p "/commands/custom/<Primary><Super><Shift>dollar"
  sudo rm /usr/local/bin/hermes-screenshot
  put altwin:ctrl_win back in /etc/X11/xorg.conf.d/00-keyboard.conf to make
  the Windows key a Ctrl key again.
