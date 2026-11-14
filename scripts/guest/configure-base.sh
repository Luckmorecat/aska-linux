#!/usr/bin/env bash
# Run only as: arch-chroot /mnt /bin/bash /root/aska-configure.sh
set -euo pipefail
[[ $EUID -eq 0 && $(cat /etc/aska-install-target) == aska-vm ]]
[[ $(systemd-detect-virt --vm) == kvm ]]
[[ -s /root/aska-admin.pub ]]

ln -sf /usr/share/zoneinfo/Europe/Kyiv /etc/localtime
hwclock --systohc --utc
printf 'en_US.UTF-8 UTF-8\n' > /etc/locale.gen
locale-gen
printf 'LANG=en_US.UTF-8\n' > /etc/locale.conf
printf 'KEYMAP=us\n' > /etc/vconsole.conf
printf 'aska-vm\n' > /etc/hostname
cat > /etc/hosts <<'HOSTS'
127.0.0.1 localhost
::1 localhost
127.0.1.1 aska-vm.localdomain aska-vm
HOSTS

if ! id admin >/dev/null 2>&1; then
  useradd --create-home --user-group --shell /bin/bash admin
fi
chmod 0700 /home/admin
install -d -o admin -g admin -m 0700 /home/admin/.ssh
install -o admin -g admin -m 0600 /root/aska-admin.pub /home/admin/.ssh/authorized_keys
printf 'admin ALL=(ALL:ALL) ALL\n' > /etc/sudoers.d/10-admin
chmod 0440 /etc/sudoers.d/10-admin
visudo -cf /etc/sudoers
passwd -l root

install -d /etc/ssh/sshd_config.d
cat > /etc/ssh/sshd_config.d/00-aska-base.conf <<'SSH'
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AllowUsers admin
SSH
ssh-keygen -A
sshd -t
systemctl enable NetworkManager.service sshd.service systemd-timesyncd.service
# The optional VM preset supplies qemu-guest-agent. Its packaged udev rule starts
# the static service when the hypervisor's virtio channel is available.

mkinitcpio -P
bootctl --esp-path=/boot --no-variables install
install -d /boot/loader/entries
cat > /boot/loader/loader.conf <<'LOADER'
default aska.conf
timeout 3
editor no
LOADER
root_uuid=$(blkid -s UUID -o value /dev/vda2)
[[ -n $root_uuid ]]
cat > /boot/loader/entries/aska.conf <<ENTRY
title Aska Linux (Arch base)
linux /vmlinuz-linux
initrd /initramfs-linux.img
options root=UUID=$root_uuid rw rootflags=subvol=@ console=tty0 console=ttyS0,115200n8
ENTRY
[[ -s /boot/vmlinuz-linux && -s /boot/initramfs-linux.img && -s /boot/EFI/BOOT/BOOTX64.EFI ]]
printf 'base-configured\n' > /etc/aska-base-status
rm /root/aska-admin.pub
echo 'Base configured. Set the admin password interactively before rebooting.'
