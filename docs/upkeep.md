# Upkeep, microcode and the recommended preset

These optional presets cover routine care that suits nearly any Arch machine.
`upkeep`, `microcode` and `gpu` each require only `base`. All of them work with
any desktop or without one.

| Preset | Adds |
| --- | --- |
| `upkeep` | Weekly SSD trim, weekly package cache cleanup, clock sync, a journal size cap, `systemd-oomd`, and the `man-db`, `less`, `bash-completion`, `unzip`, `7zip` and `fwupd` packages |
| `microcode` | The Intel or AMD CPU microcode package on a physical machine; nothing in a virtual machine |
| `gpu` | The driver packages for the detected AMD, Intel or NVIDIA graphics; nothing in a virtual machine. See [hardware](hardware.md#automatic-choice) |
| `recommended` | `security`, `upkeep`, `microcode` and `gpu` together |

Preview and apply the recommended starting point:

```sh
aska setup --user alex --desktop niri --preset recommended --plan
sudo aska setup --user alex --desktop niri --preset recommended --apply
sudo aska setup --user alex --desktop niri --preset recommended --verify
```

Replace `alex` and `niri` with your managed account and desktop. For a machine
without a desktop, omit `--desktop niri`. You can also select `upkeep` or
`microcode` on its own.

`recommended` is a bundle preset. It contains only `requires` lines, so it adds
nothing of its own. It stops wherever one of its members stops, before
changing anything:

- `security` refuses an active nftables or firewalld, existing firewall rules
  that Aska did not write, and an apply over SSH without the `ssh` preset.
- `upkeep` refuses a masked unit or a different file at its journal drop-in
  path.

In that case, select the other members by name instead, for example
`--preset upkeep microcode gpu`.

Swap is not part of the bundle, because the Arch installer (archinstall) sets
up zram swap by default and [`swap-zram`](swap.md) refuses a zram
configuration it did not write. On a machine without swap, add it by name:
`--preset recommended swap-zram`.

## Upkeep

Upkeep enables these systemd units and starts them:

- `fstrim.timer` trims unused blocks on SSDs once a week.
- `paccache.timer`, from `pacman-contrib`, removes old cached packages once a
  week and keeps the three most recent versions of each.
- `systemd-timesyncd.service` keeps the clock in sync.
- `systemd-oomd.service` and its socket.

Upkeep never edits `/etc/pacman.conf` and never touches microcode, the
initramfs or the boot loader.

### Firmware updates

Upkeep installs `fwupd` but runs nothing. To check for and install firmware
updates yourself, run `fwupdmgr refresh`, then `fwupdmgr update`.

### Clock sync

If `chrony`, `ntp`, `openntpd`, `ntpd-rs` or `ntpsec` is installed, one of
their services is running, or another daemon is registered in
`/usr/lib/systemd/ntp-units.d` or `/etc/systemd/ntp-units.d`, upkeep leaves
clock sync to it. It does not
enable `systemd-timesyncd`, and the preview names the daemon it found. The rest
of the preset still applies.

### Journal size cap

Upkeep writes `/etc/systemd/journald.conf.d/50-aska-upkeep.conf`, which sets
`SystemMaxUse=200M`. If a different file already exists at that path, apply
stops before changing anything; review or remove that file first.

If `journald.conf` or another drop-in already sets `SystemMaxUse`, upkeep
leaves the journal size to that setting and writes nothing, because its
drop-in would otherwise override it. The preview names the file it found.

Apply does not restart or reload journald, so the cap takes effect at the next
boot. To trim the journal now, run `sudo journalctl --vacuum-size=200M`.

### Out-of-memory daemon

`systemd-oomd` acts on memory pressure, and it reacts in time mainly when swap
exists, so pair upkeep with a [swap preset](swap.md).
It only watches units that have an out-of-memory policy (`ManagedOOMSwap=` or `ManagedOOMMemoryPressure=`). Arch
ships no such policy, so enabling the daemon alone does not make it kill
anything. The daemon needs pressure stall information from the kernel; without
it, the service stays inactive and verification reports that instead of
failing.

### Recovery

A masked unit stops apply until you review it. Backup saves the enablement and
activity of each unit that upkeep enables. Rollback restores those states and
removes the journal drop-in only if that apply created it. Rollback never
restarts a unit that was already running. Packages stay installed.

Rollback cannot undo what the timers already did: package versions that
`paccache` removed from the cache, and journal entries that journald deleted
after a reboot applied the cap.

## Microcode

The `microcode` preset reads `vendor_id` in `/proc/cpuinfo` and installs
`intel-ucode` for `GenuineIntel` or `amd-ucode` for `AuthenticAMD`. It installs
the package after the full package upgrade, with pacman's usual confirmation.
The update takes effect at the next boot.

In a virtual machine, or when the vendor is neither Intel nor AMD, the preset
does nothing. The preview and verification say why. The host of a virtual
machine applies microcode itself.

### How microcode is loaded

Aska does not edit `mkinitcpio.conf` or boot loader entries. With Arch's
current `mkinitcpio`, loading works like this:

- The default `HOOKS` include `microcode`. That hook embeds the microcode for
  this CPU at the start of the initramfs.
- The microcode packages install files under `/usr/lib/firmware`. Installing or
  upgrading them runs the mkinitcpio pacman hook, which rebuilds every image.

The preview, install and verification read the `HOOKS` lines in
`/etc/mkinitcpio.conf` and `/etc/mkinitcpio.conf.d/*.conf`. If `microcode` is
missing, or if `mkinitcpio` is not installed, Aska prints a warning with the
manual step instead of failing. For mkinitcpio, add `microcode` after
`autodetect` in `HOOKS`, then run `sudo mkinitcpio -P`. Alternatively, make
your boot loader load `/boot/intel-ucode.img` or `/boot/amd-ucode.img` as the
first initrd. With dracut or booster, check that generator's own microcode
setting. The check does not read a configuration file named inside a
mkinitcpio preset, and it does not follow a `HOOKS` array split across lines.

To confirm that microcode loaded after a reboot, run
`journalctl -k --grep=microcode`.

Rollback leaves the microcode package installed, as it does for every package.
