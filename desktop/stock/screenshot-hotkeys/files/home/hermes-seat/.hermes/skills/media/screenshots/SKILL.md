---
name: screenshots
description: "Take a screenshot here: full or region, saved or clipboard."
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [Screenshots, Desktop, Media]
    related_skills: []
---

# Screenshots

## When to Use

The user asks for a screenshot of the screen ("grab that", "shot of this",
"copy the window"), or you need to look at the desktop yourself. Never answer a
desktop screenshot request with a browser screenshot.

Use the machine's own helper:

## Commands

    hermes-screenshot full save      whole screen -> ~/Media/Screenshots
    hermes-screenshot region save    drag a box  -> ~/Media/Screenshots
    hermes-screenshot full copy      whole screen -> clipboard
    hermes-screenshot region copy    drag a box  -> clipboard

Saved files are ~/Media/Screenshots/Screenshot_<date>_<time>.png (adds -2, -3 on collision).
`region` waits for a drag; Esc cancels and writes nothing. `copy` hands the PNG to xclip, which keeps
serving the selection after the script exits.

## The user's hotkeys

Ctrl+Win+Shift+3 save full, Ctrl+Win+Shift+4 save region, Ctrl+Win+3 copy full, Ctrl+Win+4 copy
region. The Windows key is a real Super key on this machine (XkbOptions in
/etc/X11/xorg.conf.d/00-keyboard.conf is empty).

If a hotkey stops working, check in this order:
- `setxkbmap -query` — options must be empty; `altwin:ctrl_win` turns Win into Ctrl and kills all
  four chords.
- `xfconf-query -c xfce4-keyboard-shortcuts -lv | grep hermes-screenshot` — the four entries must
  exist.
- The Shift variants are stored as `<Shift>numbersign` and `<Shift>dollar`, never `"<Shift>3/4"`:
  XFCE matches by keysym and Shift+3 arrives as numbersign, so a literal `<Shift>3` never fires.

To simulate one without a keyboard, send keycodes 37 (Ctrl), 133 (Super), 50 (Shift) and 12 (3) or
13 (4) through XTEST; 12, not 11, is the 3 key.

This is a stock feature: ~/Stock/screenshot-hotkeys rebuilds it.
