#!/usr/bin/env bash
# Destructive only to a blank 80 GiB /dev/vda inside the Arch live KVM guest.
set -euo pipefail
[[ ${1:-} == --erase-empty-vm-disk ]] || { echo 'Pass --erase-empty-vm-disk explicitly.' >&2; exit 1; }
[[ $EUID -eq 0 && -d /run/archiso && -f /etc/arch-release ]]
[[ $(systemd-detect-virt) == kvm ]]
[[ -d /sys/firmware/efi ]]
[[ $(blockdev --getsize64 /dev/vda) == 85899345920 ]]
[[ $(lsblk -nr -o NAME /dev/vda | wc -l) -eq 1 ]]
[[ -z $(wipefs --noheadings --output TYPE /dev/vda) ]]
if findmnt --mountpoint /mnt >/dev/null; then
  echo '/mnt must be unmounted before partitioning.' >&2
  exit 1
fi

sfdisk /dev/vda <<'LAYOUT'
label: gpt
size=1GiB, type=U, name="Aska EFI"
type=L, name="Aska root"
LAYOUT
udevadm settle
mkfs.fat -F 32 -n ASKA_EFI /dev/vda1
mkfs.btrfs -L ASKA_ROOT /dev/vda2

mount /dev/vda2 /mnt
for volume in @ @home @log @pkg; do
  btrfs subvolume create "/mnt/$volume"
done
umount /mnt
mount -o subvol=@,compress=zstd:3,noatime /dev/vda2 /mnt
install -d /mnt/home /mnt/var/log /mnt/var/cache/pacman/pkg /mnt/boot
mount -o subvol=@home,compress=zstd:3,noatime /dev/vda2 /mnt/home
mount -o subvol=@log,compress=zstd:3,noatime /dev/vda2 /mnt/var/log
mount -o subvol=@pkg,compress=zstd:3,noatime /dev/vda2 /mnt/var/cache/pacman/pkg
mount -o umask=0077 /dev/vda1 /mnt/boot
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINTS /dev/vda
findmnt -R /mnt
