#!/usr/bin/env bash
# Run only as: arch-chroot /mnt /bin/bash /root/aska-configure.sh
set -euo pipefail
[[ $EUID -eq 0 && $(cat /etc/aska-install-target) == aska-vm ]]
[[ $(systemd-detect-virt --vm) == kvm ]]
primary_user=$(cat /etc/aska-install-user)
[[ $primary_user =~ ^[a-z_][a-z0-9_-]{0,30}$ && $primary_user != root ]]
primary_home=/home/$primary_user
# This live-ISO step initializes a new account only; reuse is handled by setup.sh.
if getent passwd "$primary_user" >/dev/null || getent group "$primary_user" >/dev/null; then
  echo 'The installation account/group already exists; use setup.sh on the booted system' >&2
  exit 1
fi
[[ ! -e $primary_home && ! -L $primary_home ]]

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

useradd --create-home --user-group --shell /bin/bash "$primary_user"
chmod 0700 "$primary_home"
if [[ -s /root/aska-admin.pub ]]; then
  install -d -o "$primary_user" -g "$primary_user" -m 0700 "$primary_home/.ssh"
  install -o "$primary_user" -g "$primary_user" -m 0600 /root/aska-admin.pub "$primary_home/.ssh/authorized_keys"
fi
printf '%s ALL=(ALL:ALL) ALL\n' "$primary_user" > "/etc/sudoers.d/10-$primary_user"
chmod 0440 "/etc/sudoers.d/10-$primary_user"
visudo -cf /etc/sudoers
passwd -l root

if [[ -s /root/aska-admin.pub ]]; then
install -d /etc/ssh/sshd_config.d
cat > /etc/ssh/sshd_config.d/00-aska-base.conf <<SSH
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AllowUsers $primary_user
SSH
ssh-keygen -A
sshd -t
systemctl enable sshd.service
rm /root/aska-admin.pub
fi
systemctl enable NetworkManager.service systemd-timesyncd.service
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
printf 'Base configured. Set the password with: passwd %s (inside the chroot), before rebooting.\n' "$primary_user"
