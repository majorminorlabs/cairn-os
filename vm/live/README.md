# Hermes OS live USB

The first hardware image uses Debian's amd64 standard live kernel and initramfs, AMD firmware, and the signed removable-media EFI loader. GRUB selects the Hermes live entry automatically. The live root uses a RAM overlay. The boot arguments disable swap, automatic GPT discovery, and the NVMe driver for the ThinkPad test. A power cycle clears edits made in the live session.

The build input was Debian Live 13.8.0 Standard (amd64), verified against SHA-512 `ad6ecd351993f03a5863f73f0cf5a06a43c230a5fa73d6823fe6d11c8dd2eeb6df43da5153a01c6fa1c4356c5c77a22910a81c8d2e47987df5a20138fd31ebcf`. The test ran the staged file tree on an emulated removable USB device as the only boot disk. OVMF and the Linux EFI stub reported Secure Boot enabled. The full-screen Hermes CLI accepted a keyboard prompt and returned the scripted offline reply. The [console capture](../evidence/live-usb-chat.png) shows the exchange.

On the T14, open the one-time boot menu using F12, select **USB HDD: Generic USB Device** and press Enter. Wait for the Hermes input prompt. The offline demo recognizes `build night shift` and `undo`. Live Portal chat and full-disk installation are separate steps.

## Wi-Fi and Portal edition

The USB loads `live/hermes-network.squashfs` above the base filesystem. On tty1, a usable default route skips network setup. Otherwise NetworkManager opens its network picker. Select an SSID with the arrow keys, press Enter, enter the password and press Esc once connected. If there is no route, Enter retries and S continues offline. Hermes opens directly with Nous configured. Use `/login` in chat to authorize Portal. Wi-Fi profiles and sign-in state live in the RAM overlay for this boot.

To rebuild the layer, run `setup/build-layer.sh` in a fresh amd64 live-media-tools container with the project mounted read-only at `/src`, the verified original SquashFS at `/base.squashfs`, and a writable output directory at `/out`. Copy the resulting layer to `live/` alongside the base. Use `setup/grub.cfg` for both GRUB configurations. This edition includes no test access point or scripted inference provider in the startup path.

A hardware-simulated WPA2 access point was detected in the pre-chat picker. Selecting it and entering the test password completed the four-way handshake, obtained a DHCP lease, and activated the client connection. The test AP existed only in the test VM. Physical reception on the T14 and live Portal authentication require the user’s network and account.
