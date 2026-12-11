# Permanent installation on the ThinkPad

Boot the stick from **F12 → USB HDD: Generic USB Device**. Select **Install Cairn OS on the internal SSD**. The installer carries the whole system locally, so network setup during installation can be skipped.

Identify the intended internal disk by model and capacity before choosing guided partitioning of the entire disk. The installer then applies the Cairn OS layout and shows it for review:
- an EFI partition;
- `/boot` (ext4, 1 GB), where the boot loader records each start;
- the system on btrfs (40 to 120 GB), which is what snapshots cover;
- 8 GB swap;
- home on its own btrfs filesystem, with the rest of the disk.

Confirm the write only after checking that the target is the intended internal disk. This replaces everything on it. The installer asks for no password: Cairn OS's own setup asks for one on the first start and uses it for the account and the administrator.

At the installer’s restart prompt, remove the USB. The computer starts straight into full-screen Hermes chat, with no boot menu. Hold Esc during start-up to see one. There is no desktop, and nothing asks about the network when a saved network connects. Without a connection, a notice above chat offers **Connect to Wi-Fi**. The ☰ menu at the top left opens apps, places and Wi-Fi.

Use `/login` once to sign in to Nous Portal. Hermes is the computer's built-in operator. It runs as your account with administrator rights, so you ask for things and it does them: open or close apps, change brightness, sound, the trackpad, Wi-Fi, an app's look, install software, or redesign the workspace. Press the microphone key (F4) anywhere to speak a request and press it again to stop; speech is recognised on this computer. The first press downloads the voice files once (about 200 MB); after that voice works offline. Hermes never reads or shows passwords, private keys or sign-in tokens, even when asked. Type `/stock` after a change to keep it for every future install, and `/save-build` to copy your whole build to a USB stick.

Undo and recovery:
- Before Hermes's first change in each request, the system and home are snapshotted, so “undo that” reverts system changes as well as workspace changes.
- Erasing disks, deleting accounts, boot loader changes, sending your files elsewhere and revealing passwords always ask first. So does any change Hermes makes after reading web pages or downloads in the same request.
- If a change stops the computer from starting normally, the next start restores the system as it last started and says so above the chat.
- Ctrl+Alt+F2 opens the administrator console. The Windows key opens and closes the chat (Ctrl+Alt+Space also brings it back), and Ctrl+Alt+Escape pauses workspace components.

## Updating an installed computer

The update keeps files, Wi-Fi networks, the Portal sign-in and the workspace history. Build the update folder with `desktop/make-update.sh` in the build container. Copy the `Hermes Update` folder to a USB stick. On the computer, press Ctrl+Alt+F2 and log in as the administrator. Find the stick with `lsblk -o NAME,LABEL,SIZE` and mount it read-only, for example `sudo mount -o ro /dev/sdb1 /mnt`. Then run `cd "/mnt/Hermes Update" && sudo sh update-installed.sh`. If the administrator has no sudo rights, run the same command after `su -`. The script checks every file against `SHA256SUMS` and installs the bundled packages offline. A failure stops it before any seat file changes. The previous seat stays in `/opt/hermes-desktop.previous`. Unmount and remove the stick, then restart with `sudo reboot`. With the stick still in, the computer may start from it and show its two-entry menu (install, or try from USB) instead of Cairn OS. The installed system starts without a boot menu; hold Esc while it starts to show one. It shows the Wi-Fi picker only if no saved network connects. Ctrl+Alt+F1 returns to the Hermes session without restarting.

## Media composition

Use the Debian amd64 standard live ISO and the matching Debian Installer hd-media kernel and initrd. Verify their upstream digests. The USB boots the signed EFI loader. The hd-media installer finds the rebuilt ISO in the USB root and installs its merged SquashFS to the chosen disk. Both GRUB config paths use the same menu. The other menu entry starts the earlier terminal live environment.

Build the graphical filesystem from the prepared Hermes Wi-Fi root with `desktop/build-root.sh` in the build container. Run `pack.sh` with the original Debian ISO mounted at `/debian.iso`, the prepared filesystem directory at `/payload`, this directory at `/src`, and a clean output directory at `/export`. Test-only disk preseeding belongs solely in the disposable VM. The shipped configuration keeps the partition review interactive.
