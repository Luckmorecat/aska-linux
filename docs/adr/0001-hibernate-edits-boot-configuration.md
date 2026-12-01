# Hibernate may edit boot entries and the initramfs

Aska otherwise leaves the bootloader, kernel parameters and initramfs alone.
The `hibernate` preset is the exception, because hibernation can't work
without resume support at boot. To limit what can be broken:

- With a systemd initramfs, Aska relies on UEFI's `HibernateLocation` and
  changes nothing at boot.
- Only busybox images get an Aska-owned `mkinitcpio.conf.d` drop-in and
  token-level `resume=`/`resume_offset=` edits. Rollback strips exactly those
  tokens rather than restoring saved copies of `mkinitcpio.conf` or the
  entries. Restoring whole files would revert any edits the user made later.

## Considered options

- Byte-restoring `/etc/mkinitcpio.conf`, `/etc/fstab` and boot entries like
  other managed files. Rejected: a late rollback would silently drop the user's
  later encryption or driver changes and could leave the system unbootable.
- Printing manual steps only. Rejected: the user asked for setup to configure
  hibernation completely.
