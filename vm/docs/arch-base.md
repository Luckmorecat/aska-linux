# Arch base in the VM

This milestone installs a small, bootable Arch system into the existing
`aska-playground` VM. The user selected an unencrypted first installation;
LUKS, Secure Boot, snapshots, and backup restoration remain later milestones.
All installation commands below operate inside the guest unless labelled host.

Current milestone status:

- [x] Boot and verify the live installer, UEFI, SSH, time, and Internet access.
- [x] Partition the blank virtual disk and mount the selected Btrfs layout.
- [x] Install base packages and configure fstab, boot, services, and admin access.
- [x] Set the guest admin password interactively; shut down the installer cleanly.
- [x] Cold-boot the installed disk without any installation media.
- [x] Verify installed-system services, networking, SSH, and admin sudo.

The installed base has passed its first cold boot and verification. The VM is
running from the external virtual disk, with no installer or bootstrap CD
attached. It no longer depends on installation media to boot.

Verified on 11 November 2026:

- Arch Linux kernel `7.2.15-arch1-1`; hostname `aska-vm`.
- UEFI systemd-boot `262.2-1-arch`, current entry `aska.conf`.
- Root `@`, home `@home`, log `@log`, and package-cache `@pkg` mounts correct;
  the FAT EFI partition is mounted at `/boot`. Fstab validation passes.
- NetworkManager, sshd, systemd-timesyncd, and the QEMU guest agent are active.
- System state `running`, with no failed systemd units.
- DHCP, DNS, HTTPS HTTP 200, and NTP synchronization verified.
- Admin SSH access and private home/key permissions verified.
- Password-protected admin sudo verified interactively; it successfully ran
  `bootctl status` against the installed system.

The first automated readiness probe incorrectly called `hostname`, which is
not included in this minimal package set. The obsolete retry loop was stopped,
the helper was corrected to use `uname -n`, and independent installed-system
checks passed. This was a verification-helper error, not a failed guest boot.
Local evidence is in `.local/base-verification.txt` and
`.local/admin-sudo-verification.log`, excluded from Git.

The [14 November bootstrap checkpoint](bootstrap-validation.md) subsequently
verified a full upgrade to kernel `7.3.4-arch1-1`, reapplication, and another
successful reboot with the same mounts, administrative access, and services.

## Selected layout

| Device | Size | Format | Mount |
| --- | --- | --- | --- |
| `/dev/vda1` | 1 GiB | FAT32 EFI System Partition | `/boot` |
| `/dev/vda2` | Remaining approximately 79 GiB | Btrfs | Subvolumes below |

The Btrfs subvolumes are `@` for `/`, `@home` for `/home`, `@log` for `/var/log`,
and `@pkg` for `/var/cache/pacman/pkg`. They use zstd compression and noatime.
UUID-based fstab entries mount each subvolume explicitly. The EFI partition is
mounted with `umask=0077`. No swap was configured in this milestone.

The following procedure now defaults to local password access. Historical
verification above describes the earlier SSH-enabled playground.

## Installation stages

1. Boot the verified Arch ISO in UEFI mode. A separate read-only seed CD carries
   a public SSH key and a bootstrap script; the private key stays on the host.
   The live installer accepts that key for root SSH so steps can be run and
   reviewed individually. This bootstrap does not format storage.
2. Inspect the live guest, network, clock, and disk. Unmount the seed CD from
   `/mnt`, then run `vm/install/partition-vm.sh --erase-empty-vm-disk`.
   The script refuses to proceed outside the Arch live KVM environment, without
   UEFI, with a mounted target, or if `/dev/vda` is not a blank 80 GiB disk.
3. Run `vm/install/install-base.sh --preset vm --user alex`. Choose your
   desired primary username. The default is the sudo caller or current user;
   the live ISO's root session must specify a regular account explicitly. It checks
   the mounted root and EFI partition against the guest partition UUIDs, uses
   `pacstrap -K` with
   `packages/arch-base.txt` plus `packages/presets/vm.txt`, and generates
   `/mnt/etc/fstab`. Omitting `--preset vm` installs only the common base. For optional installed
   SSH access, add `--ssh-key /path/to/alex.pub` explicitly. The live installer
   key is never copied automatically into the installed system.
4. Review fstab, then run:

   ```sh
   arch-chroot /mnt /bin/bash /root/aska-configure.sh
   ```

   This is the copy of `vm/install/configure-base.sh` staged by the preceding
   step. It checks a target marker before configuring the new root filesystem.
5. Set the chosen user's password interactively, for example
   `arch-chroot /mnt passwd alex`.
   The password is entered in a terminal and is never stored by the host scripts.
6. Sync and unmount the target, shut down the installer, then cold-boot the VM
   using its disk-only persistent definition. No installation media is attached
   for this verification.
7. Verify local password login, password-protected sudo, boot, networking, services,
   mounts, and the absence of failed systemd units.

Do not rerun the partition script on an installed guest. These scripts are
specific to this VM layout; they are not a bare-metal installation procedure.

## Package and configuration choices

The common manifest includes `base`, `linux`, `btrfs-progs`, `dosfstools`,
`networkmanager`, `sudo`, and `nano`. OpenSSH is added only when
`--ssh-key` is supplied to the VM installer. The optional VM preset adds
`qemu-guest-agent`; it is already installed in this VM. Dependencies are resolved
by pacman. Kernel firmware and CPU microcode are omitted for the virtual hardware;
physical-machine packages will be selected separately. The bootstrap scripts still
guard this specific VM layout; separating manifests does not make them a general
bare-metal installer.

The hostname is `aska-vm`, timezone `Europe/Kyiv`, locale `en_US.UTF-8`, and
console keymap `us`. NetworkManager handles the virtio Ethernet connection.
NetworkManager and systemd-timesyncd are enabled; sshd is enabled only when
an installation key was supplied. The QEMU guest agent is
a static unit activated by its virtio channel through a udev rule.

systemd-boot loads `/vmlinuz-linux` and `/initramfs-linux.img` from the EFI
partition. Its entry identifies the root filesystem by UUID and selects `@`.
The installer writes the standard fallback EFI loader as well, enabling a
disk-only first boot without depending on an installer-created firmware entry.
Serial-console output is enabled alongside the graphical console.

The sole regular user created at this stage is the selected `--user` (the
original playground used `admin`). The installer stages that choice in
`/etc/aska-install-user`; configuration validates it before changing the system.
The user receives a private `0700` home and a dedicated
`/etc/sudoers.d/10-NAME` rule granting password-required sudo. The root password
is locked. Set the primary user password before reboot or there will be no
usable login. If a public key was explicitly supplied, installed SSH permits only the chosen user, uses public keys, and disables password authentication and root login. The live
installer's root SSH bootstrap is not copied into the installed root account.

Continue with the [bootstrap guide](../../docs/bootstrap.md), selecting desktop/security
and optionally SSH, repeating
`--user NAME` for the selected account. Additional users are created manually
only if needed; desktop setup follows separately.

## Host access and lifecycle

The dedicated host identity is `.local/vm-admin-key`, with mode `0600`, and
connection settings are in `.local/ssh-config`. Both are ignored by Git. The
installed system's public SSH host key is collected through the installer and
pinned under the separate `aska-base` alias before its first SSH connection.
Do not publish the private key or treat an ignored file as a backup.

From the repository root on the host:

```sh
# Connect to the installed VM.
ssh -F .local/ssh-config aska-vm

# Shut down cleanly; prompts for the guest admin password.
ssh -t -F .local/ssh-config aska-vm 'sudo systemctl poweroff'

# Inspect VM state without host administrative authentication.
virsh -r -c qemu:///system domstate aska-playground
```

To start a stopped VM, first verify the external mount, then use host sudo:

```sh
findmnt --mountpoint /mnt/aska-playground
sudo virsh -c qemu:///system start aska-playground
```

The DHCP address can change. Inspect leases with
`virsh -r -c qemu:///system net-dhcp-leases default` and update the local SSH
configuration when needed. The previous host UFW/NAT rules are reused; this
installation does not add host port forwards or firewall allowances.

## References

- [Arch installation guide](https://wiki.archlinux.org/title/Installation_guide)
- [pacstrap](https://man.archlinux.org/man/pacstrap.8.en)
- [bootctl](https://man.archlinux.org/man/bootctl.1.en)
- [Btrfs subvolumes](https://wiki.archlinux.org/title/Btrfs)
