# Keyboard backlight follows the screen

The ThinkPad keyboard light follows the screen brightness: off below 25%, dim to 75%, bright above.
Needs a ThinkPad keyboard backlight (tpacpi::kbd_backlight) and an AMD screen backlight (amdgpu_bl0);
on other computers it does nothing.
Check: turn the screen brightness down and up; the keyboard light changes with it.
