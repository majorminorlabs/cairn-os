# Local x86-64 prototype

The guest boots Debian 13, starts the pinned Hermes CLI on tty1 and runs the test inference provider on loopback. QEMU emulates x86-64 on the development Mac. The guest has no network interface. In this profile, “build night shift” selects a scripted C app and “undo” restores the previous Git tree. Free-form inference requires a separate provider integration.

## Build and operate

From the project root, run `./vm/prepare.sh` with Docker running to fetch the pinned cloud image, package the Hermes runtime and download the compiler dependencies. Run `./vm/build-guest.sh` to provision a fresh guest offline. It prints the instance directory after an in-guest success marker and clean shutdown.

Pass that directory to `./vm/verify-console.sh` to test two cold boots on a separate writable overlay. The test types into the guest using QEMU keyboard events, checks the active Git tree and runs the committed app. It keeps its serial logs and console captures under the printed test directory.

Use `./vm/start-guest.sh INSTANCE_DIRECTORY` to open the text console interactively. The writable guest overlay and its matching read-only Debian base are both required. Keep both files when moving a local build.

## Build evidence

The reference build used Debian cloud image 20261130-2678 and Hermes revision 0009d168594ffabd0f326f9d63ac70bc264260fa. The prepared runtime archive weighed 573 MiB and had SHA-256 127c1bf3bafa558fabd82650116eb6de9ca9799631bdbb352d7e8647e4be713a. The payload manifest records SHA-256 for each of the 91 downloaded Debian archives. Apt package versions depend on the repository snapshot at preparation time; retain those archives and the manifest to reproduce this input set.

Provisioning and clean shutdown passed on the first restricted-profile disk. An initial boot showed the Hermes metrics prompt, prompting an explicit opt-out in the offline profile. Use the two-boot verifier's exit status and its in-guest pass markers for the integrated chat result. Physical Wi-Fi, AMD graphics, suspend, persistent Portal sign-in and USB boot require separate checks.

In a cold boot under QEMU software emulation, the independent systemd gateway signalled readiness before the chat service started. The Hermes banner appeared at guest uptime 281.06 seconds with 2,101,012 KiB available out of 2,983,352 KiB. The guest confirmed its chat identity had read-only access to each protected path. This measurement was from a failed personalization run: the banner showed zero tools. The adapter imported the MCP 1.x API while the guest had MCP 2.3.0. After migrating the adapter, a stdio client running with the exact amd64 guest runtime discovered apply_source, current_source and undo_change. Disk-based keyboard and persistence checks are separate from that runtime check.

### Portable VM disk

Run `./vm/export-guest.sh INSTANCE_DIRECTORY` on a powered-off provisioned guest. It flattens the Debian base and guest overlay into one QCOW2 file, checks its structure, compares its guest-visible sectors with the source and writes a SHA-256 sidecar. After transferring both files, run `shasum -a 256 -c hermes-os-offline-amd64.qcow2.sha256` in their destination directory.

To open a disposable session on a host with QEMU for x86 installed, run the following command in that directory. QEMU sends writes to a temporary overlay and discards them at exit. For a persistent personal workspace, copy the verified image to a writable working directory and omit `-snapshot` when starting that copy.

    qemu-system-x86_64 -machine q35 -accel tcg -cpu max -m 3072 -smp 2 \
        -display curses -monitor none -serial none -nic none -snapshot \
        -drive file=hermes-os-offline-amd64.qcow2,format=qcow2,if=virtio

The QCOW2 file is a virtual disk for QEMU. Preparing a ThinkPad USB boot image is a separate hardware milestone.

Run `./vm/verify-recovery.sh INSTANCE_DIRECTORY` to repeat the recovery check on a disposable guest. Its temporary credential only works in that test.
