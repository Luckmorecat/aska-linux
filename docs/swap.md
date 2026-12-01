# Swap and hibernation

Arch installs no swap by default, and neither does Aska's base. Three optional
presets add it. Combine them freely:

| Preset | Adds |
| --- | --- |
| `swap-zram` | Compressed swap in RAM: half of RAM, at most 8 GiB, priority 100 |
| `swap-file` | A swap file the size of RAM on the root filesystem, priority 10 |
| `hibernate` | Suspend-to-disk into that swap file; selects `swap-file` itself |

```sh
aska setup --user alex --desktop lucid --preset swap-zram --plan
aska setup --user alex --desktop lucid --preset swap-zram hibernate --plan
```

With both, the kernel fills zram first and uses the disk file as overflow. It
never hibernates to zram, so the file holds the hibernation image. The
`vm.swappiness=180` tuning from `swap-zram` applies to all swap, so once zram
is full the kernel swaps to the disk file just as eagerly.

## swap-zram

Installs `zram-generator` with `/etc/systemd/zram-generator.conf` (zstd), the
Arch Wiki zram sysctl tuning in `/etc/sysctl.d/99-aska-zram.conf`
(`vm.swappiness=180`, `vm.page-cluster=0`, watermark tuning) and
`/etc/tmpfiles.d/aska-zswap.conf`. The last one turns zswap off at boot
without changing the kernel command line, because zswap would otherwise
compress pages a second time in front of zram.

Setup refuses an existing different `zram-generator.conf`, any
`zram-generator.conf.d` drop-in, an active zram swap device that Aska didn't
create, or a different file at either managed sysctl or tmpfiles path.

## swap-file

| Root filesystem | Location | Created with |
| --- | --- | --- |
| Btrfs | `/swap/swapfile` in a nested `/swap` subvolume | `btrfs filesystem mkswapfile` (NOCOW, uncompressed) |
| ext4 | `/swapfile` | `mkswap --file` |

Other root filesystems are refused. On Btrfs, install `btrfs-progs` first if
it is missing; setup checks for it before installing packages. Btrfs needs a single device and the
`single` data profile, and the nested subvolume keeps the file out of
snapshots of `/`. If `/` is later replaced by a
snapshot rollback (for example with snapper), the subvolume stays behind
inside the old root and the swap unit fails at boot. Run `swap-file` again
after such a rollback, or move the file yourself. A top-level subvolume mounted at
`/swap` would avoid this, but it needs an fstab line, which Aska does not
manage. The size is the total RAM rounded up to whole GiB. Setup
needs 10% more free space than that.

The Aska-owned unit `/etc/systemd/system/swap-swapfile.swap` (or
`swapfile.swap` on ext4) activates the file, so `/etc/fstab` is never edited.
Setup refuses an existing file or `/swap` that Aska didn't create, a different
unit, or an fstab line for the same path.

A later apply keeps an existing Aska swap file even if RAM has changed; the
plan warns when it is smaller than RAM. To resize it, run
`sudo swapoff <path>`, delete the file, then apply again. On the busybox
initramfs path described below, also remove Aska's `resume=` and
`resume_offset=` from the boot entries before you reapply.

## hibernate

Requirements:

- UEFI boot, mkinitcpio (not dracut or booster), and no kernel lockdown. Secure
  Boot lockdown blocks hibernation.
- NVIDIA drivers are refused for now, because preserving video memory across
  hibernation hasn't been validated.

Image paths come from the default build of each `/etc/mkinitcpio.d/*.preset`,
so `/efi`, `/boot` and unified kernel images are all found. Setup refuses
before changing anything if a preset image is missing.

What Aska changes depends on the initramfs `HOOKS`:

| HOOKS | What Aska changes |
| --- | --- |
| `systemd` (current Arch default) | Nothing at boot. systemd 255+ records the image location in the `HibernateLocation` EFI variable and the initramfs resumes from it. |
| `udev` (busybox) | Adds the `resume` hook before `filesystems` (after `encrypt`/`lvm2`) through `/etc/mkinitcpio.conf.d/90-aska-resume.conf`, test-builds and then rebuilds images, and appends `resume=UUID=… resume_offset=…` to systemd-boot entries that boot this root. Reboot once before hibernating. |

The drop-in is installed in both cases. It does nothing with `systemd` hooks,
so switching hooks later stays safe. The busybox path also requires booting
with systemd-boot, no `/etc/kernel/cmdline`, and no unified kernel images (their
command line is embedded). Entries already carrying
different `resume=` parameters, or with CRLF line ends, are refused.

`aska verify` checks that the built images contain resume support. On the
busybox path it also checks that every entry's `resume_offset` still matches
the swap file, because a Btrfs balance can move the file. It reports logind's
`CanHibernate` only for information: that answer is `no` while used memory
exceeds free swap.

The hibernation image contains everything in RAM, including unlocked keyrings,
and is written unencrypted unless the root filesystem itself is encrypted.

## Rollback

`aska setup --rollback` removes only what that apply created:

- swap-zram:
  - Stops a zram device that the apply added.
  - Restores the earlier swappiness, watermark and zswap values that are in effect now.
- swap-file:
  - Turns off and deletes a swap file and subvolume that the apply created.
  - Before that, it checks there is enough free RAM to take back the swapped pages, and stops with a message if not.
- hibernate:
  - Removes the drop-in.
  - Removes only the exact `resume` tokens it appended, so later edits to the entries are kept and the rest of each entry stays byte for byte.
  - Rebuilds the images when the apply had rebuilt them.

A file or entry that an earlier apply created is left in place. To remove swap
added by an earlier apply, do it manually:

1. Run `sudo systemctl disable --now` on the swap unit.
2. Delete the unit and the file.
3. On Btrfs, run `btrfs subvolume delete /swap`.

## Validation status

Unit tests cover:

- Preset selection.
- Where the drop-in places the `resume` hook.
- Appending and stripping the resume parameters.
- The ext4 offset calculation.
- That recovery handlers are standalone.

Not yet validated in the VM:

- Hibernate and resume on both initramfs paths.
- Rollback after a reboot.
- A reapply after RAM changes.
- Hibernating while zram is nearly full.
