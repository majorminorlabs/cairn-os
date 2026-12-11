#!/bin/sh
# Build the Cairn OS ISO from the Debian live ISO and the prepared Cairn root. Written straight to a USB
# stick, it boots its own Cairn menu (iso-grub.cfg for UEFI, isolinux.cfg for BIOS): Try runs Cairn OS from
# the stick with Cairn's own kernel and start-up image; Install runs the installer with hermes-install.cfg.
set -eu
cd /tmp
mkdir -p hermes-master/live
cd hermes-master
ln -s /payload/installed-base.squashfs live/filesystem.squashfs
unsquashfs -q -n -d /tmp/cairn-boot /payload/installed-base.squashfs boot
test "$(ls /tmp/cairn-boot/boot/vmlinuz-* | wc -l)" = 1 && test "$(ls /tmp/cairn-boot/boot/initrd.img-* | wc -l)" = 1
cp /tmp/cairn-boot/boot/vmlinuz-* live/vmlinuz
cp /tmp/cairn-boot/boot/initrd.img-* live/initrd.img
mkdir -p isolinux
cp /src/isolinux.cfg isolinux/isolinux.cfg
cp /src/hermes-finalize /src/hermes-install.cfg .
# The graphical installer is not used (the stick boots the text installer from its own files), so it is
# left out to save space. The ISO's own menus start the text installer instead.
mkdir -p boot/grub
cp /src/iso-grub.cfg boot/grub/grub.cfg
for cfg in install.cfg install_start.cfg; do
    xorriso -osirrox on -indev /debian.iso -extract "/boot/grub/$cfg" "/tmp/$cfg.original" -end
    sed 's#/install/gtk/#/install/#g; s# vga=788##g' "/tmp/$cfg.original" > "boot/grub/$cfg"
done
for cmd in sha256sum md5sum; do
    xorriso -osirrox on -indev /debian.iso -extract "/$cmd.txt" "/tmp/$cmd.original" -end
    awk '$2 !~ /^\.\/live\// && $2 !~ /^\.\/install\/gtk\// && $2 != "./boot/grub/grub.cfg" &&
         $2 != "./boot/grub/loopback.cfg" && $2 != "./isolinux/isolinux.cfg" &&
         $2 != "./boot/grub/install.cfg" && $2 != "./boot/grub/install_start.cfg"' "/tmp/$cmd.original" > "$cmd.txt"
    "$cmd" ./live/filesystem.squashfs ./live/vmlinuz ./live/initrd.img ./hermes-finalize ./hermes-install.cfg \
        ./boot/grub/grub.cfg ./isolinux/isolinux.cfg \
        ./boot/grub/install.cfg ./boot/grub/install_start.cfg >> "$cmd.txt"
done
xorriso -indev /debian.iso -outdev /export/hermes-os-install.partial \
    -boot_image any replay \
    -rm_r /live /install/gtk /boot/grub/loopback.cfg -- \
    -map /payload/installed-base.squashfs /live/filesystem.squashfs \
    -map live/vmlinuz /live/vmlinuz -map live/initrd.img /live/initrd.img \
    -map boot/grub/grub.cfg /boot/grub/grub.cfg -map isolinux/isolinux.cfg /isolinux/isolinux.cfg \
    -map boot/grub/install.cfg /boot/grub/install.cfg -map boot/grub/install_start.cfg /boot/grub/install_start.cfg \
    -map hermes-finalize /hermes-finalize -map hermes-install.cfg /hermes-install.cfg \
    -map sha256sum.txt /sha256sum.txt -map md5sum.txt /md5sum.txt -commit -end
mv /export/hermes-os-install.partial /export/hermes-os-install.iso
