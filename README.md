# Cairn OS

**A computer you change by asking.**

Cairn OS is a Linux system built around Hermes, an AI assistant that can make system-wide changes. You tell Hermes what you want ("put a clock and my battery in the top bar", "build me a focus mode", "install VS Code"), and it can build and apply changes while you work. If you don't like the result, say "undo that".

Cairn OS is built on Debian 13 and [Hermes Agent](https://hermes-agent.nousresearch.com) by Nous Research.

> **Use a spare computer or an isolated VM.** The session signs in automatically. Hermes and other programs running as the signed-in user have passwordless administrator access.

> **Early release.** Cairn OS has been developed and tested on one laptop, a ThinkPad T14 Gen 2 (AMD). Try it from a USB stick before you install it.

## What it's like

- **Chat first.** Hermes is the screen. Apps open beside the chat, and the Windows key shows or hides it from anywhere.
- **You build your own desktop.** Docks, top bars, widgets, shortcuts and themes are small pieces Hermes writes for you. Ask for a new one, or ask it to change one you have.
- **Undo and recovery.** Say “undo that” or press Ctrl+Alt+Z to undo a workspace change. Startup snapshots can help recover from boot failures. Keep separate backups.
- **Two layouts to start from.** *Familiar* gives you a dock with your apps, a top bar with the clock, Wi-Fi and battery, and the chat at the side. *Minimal* is the chat full screen and a slim top bar. You choose during setup, and you can switch any time by asking.
- **Keep what you like.** When Hermes builds something new, it asks whether to save it to *stock* so it's part of every future install. `/save-build` copies your whole setup to a USB stick.

## Try it

1. Download `cairn-os.iso` and `SHA256SUMS` from this repository’s Releases page. Check the hash against the release notes before writing the image.
2. Writing the image erases the USB stick. Write it to a USB stick (8 GB or larger) with [balenaEtcher](https://etcher.balena.io) or [Rufus](https://rufus.ie) (choose DD mode if Rufus asks). Copying the file onto a stick won't make it bootable.
3. Restart the computer and choose the USB stick from its boot menu. On ThinkPads that's F12; other computers use F9, F11, F12 or Esc.
4. Choose **Try Cairn OS (nothing is installed)**.

Try mode runs a temporary session. The boot options disable the NVMe driver. Other drives, including SATA and USB storage, may remain accessible. Disconnect drives you want to protect.

## Install it

From the same stick, choose **Install Cairn OS**.

> **Installing erases the whole disk you pick.** Back up anything you want to keep first. Installing next to Windows or another system isn't supported yet.

The installer copies Cairn OS from the stick, so you don't need internet to install. Review the chosen disk and partition changes before confirming. It then sets up:

- an EFI partition and a 1 GB `/boot`;
- the system on btrfs (40–120 GB), which the start-up snapshots cover;
- 8 GB of swap;
- your home folder on its own btrfs volume, with the rest of the disk.

You need a disk of at least 80 GB.

## First start

A short setup asks you to:

- name the computer;
- choose one password;
- pick your time zone;
- connect to Wi-Fi;
- choose a layout;
- add a full browser, if you want one.

Then you sign Hermes in to a model.

**Hermes is only as good as its model.** Cairn OS starts with Nous Portal and DeepSeek V4.1 Flash. You can switch to another provider or model any time with `/model`. Very small or free models often can't build working apps, so if something keeps failing, try a stronger model first.

After setup, Cairn offers a first build to try (a focus mode, a new dock style, or a developer activity monitor), or you can type your own idea.

## Keys

| Key | What it does |
|---|---|
| Windows key | Show or hide the chat |
| Ctrl+Alt+Space | Show the chat |
| Ctrl+Alt+Z | Undo the last change to the screen |
| Microphone key (F4 on ThinkPads) | Talk to Hermes. The first press downloads the voice files once, about 200 MB |
| Ctrl+Alt+Esc | Pause everything Hermes built, if something on screen misbehaves |
| Ctrl+Alt+F2 | Text console, for recovery |

## What's included

- **Cairn Web**, a small built-in browser. For a full browser, pick Chromium, Chrome or Firefox in setup, or ask Hermes to install one later.
- **Terminal**, **Files** and a **History** app that shows every change Hermes has made.
- **Voice** (speech to text and back), downloaded the first time you use it.
- **Debian underneath.** Ask Hermes to install software from Debian’s repositories.

## Updates

Treat this ISO as a fresh installation. Back up files and export custom workspace changes before reinstalling.

## Requirements

- A 64-bit Intel or AMD computer (UEFI or older BIOS)
- At least 80 GB of disk to install; 8 GB of RAM recommended
- Internet for Hermes's model, which runs in the cloud. The computer itself works offline.

## Source and build scripts

The [desktop source](desktop/) includes the chat session, workspace controls, stock recipes and system services. The [installer](vm/installer/) contains the boot menus, disk setup and ISO packer. The [VM guide](vm/README.md) covers the earlier terminal prototype and its verification scripts.

To trace the installer build, start with [the runtime image](vm/runtime.Dockerfile), [the root filesystem builder](desktop/build-root.sh) and [the ISO packer](vm/installer/pack.sh). The root builder expects a prepared Debian live filesystem with Hermes installed. These scripts have not been verified to reproduce the published ISO byte for byte.

## Credits

Cairn OS is built on [Debian](https://www.debian.org) and [Hermes Agent](https://hermes-agent.nousresearch.com) by [Nous Research](https://nousresearch.com). It is an independent project and isn't affiliated with or endorsed by either.

## Licensing

Original Cairn OS code, documentation, and artwork are licensed under the MIT License. Third-party components, including Hermes Agent and Debian packages, retain their respective licenses. See [LICENSE](LICENSE).

## Related projects

[Hermes Voice](https://github.com/majorminorlabs/hermes-voice) · [Talaria](https://github.com/majorminorlabs/tools-talaria) · [All projects](https://github.com/majorminorlabs/majorminorlabs)
