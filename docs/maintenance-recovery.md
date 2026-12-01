# Maintain and recover the basic desktop

Aska is an Arch installation with optional presets. Use your chosen primary
account; examples use `alex`. The setup runner is not an update manager or a
whole-system backup tool. SSH is optional throughout these procedures.

## Keep a record and a backup

Record `aska --version`, `pacman -Q aska-cli`, the chosen username, presets,
and any SSH source. Package build provenance is available in
`/usr/share/doc/aska-cli/build-info.json`. With checkout-based setup, keep the
source and record its commit (`git rev-parse HEAD`). After completion, root can also inspect
`/var/lib/aska/admin` and `/var/lib/aska/presets`. `sudo aska verify` reuses
that record; omitting a preset from a later apply does not uninstall it.

Before important changes, close applications and back up your home, including
hidden files, to a separate disk or backup service. Keep credentials private;
a copy on the same disk does not cover disk failure. A simple manual home
backup and restore drill is shown below. It does not back up the OS or bootloader.

For a full **VM** recovery point, shut the guest down cleanly, confirm it is
stopped, and copy its qcow2 disk, UEFI variable store, and VM definition to a
separate destination. Never copy a running qcow2 as an ordinary file backup.
Restore to a separate VM/disk first and verify it boots. Our checkpoint tests
this offline disk/UEFI recovery method. Physical-system backup automation,
snapshots, encryption, and Secure Boot are not implemented by this milestone.

## Upgrade the CLI package

Finish or roll back an in-progress setup, then install a newer trusted artifact
with `sudo pacman -U /path/to/new-aska-cli-package`. Package upgrades replace
CLI code/resources without applying configuration or changing private state.
Run `sudo aska update` afterward to refresh supported installed components and
managed session/helpers. Keep the same setup selection for verification; broader
template changes may need a reviewed reapply. See
[CLI versions and builds](cli.md#cli-versions-and-upgrades).

## Update and install applications

1. Read [Arch news](https://archlinux.org/news/) for required manual actions.
2. Finish or roll back any pending Aska setup before updating or rebooting.
3. Check free space with `df -h / /boot /home`; make a current backup.
4. Preview with `aska update --plan`, then run `sudo aska update`, read the
   proposed full pacman transaction, and let it finish.
   Resolve errors before installing anything else. Review `.pacnew`/`.pacsave`
   files rather than overwriting your settings blindly.
5. Reboot after kernel/system updates, then check login, sudo, networking,
   desktop, sound, and the checks below.

Use full upgrades; do not refresh package databases with `pacman -Sy` alone.
To add an application, for example Firefox, use `sudo pacman -Syu firefox`.
The base does not prescribe a browser, file manager, development tools, or games.
The `hyprland-waybar` and `lucid` desktops include Google Chrome downloaded
directly from Google and verified against Google-signed repository metadata.
The unified update maintains installed Chrome and the bundled reviewed Lucid
package, refreshes managed session helpers, and migrates eligible user profiles.
It skips optional components that are absent. Other foreign packages are listed
without a provider. The CLI and future reviewed Lucid releases require manually
installing a newer trusted CLI artifact; there is no signed Aska repository.

The standalone `sudo bash /usr/lib/aska/scripts/install-google-chrome.sh` and
`sudo bash /usr/lib/aska/scripts/install-lucid.sh` remain available for initial
installation or focused maintenance. `pacman -Syu` alone does not discover those
external releases. Relaunch Chrome after its update. Close affected Lucid apps
and log out/in if profile activation was deferred; package success alone does
not mean every user's profile is active.
Minimal `hyprland` does not select a browser or manage browser defaults.
See [Arch maintenance](https://wiki.archlinux.org/title/System_maintenance) and
[the pacman manual](https://man.archlinux.org/man/pacman.8.en).

Useful checks after a reboot:

```sh
systemctl --failed
systemctl --user --failed
nmcli general status
timedatectl status
sudo findmnt --verify
sudo -k
sudo -v
sudo aska setup --user alex --preset security \
  --preset desktop-hyprland --preset vm --verify
```

Omit `vm` on physical hardware; include `ssh` and its source if selected.
Inside Hyprland, run `hyprctl configerrors`. Inspect errors with
`journalctl -b -p err` and `journalctl --user -b`. Network connections can be
managed with `nmtui`; actual Wi-Fi and suspend require hardware testing.

## Update results and recovery

Inspect the last run as root:

```sh
sudo cat /var/lib/aska/updates/latest.json
```

Retained per-run records distinguish preflight, system packages, Chrome, Lucid,
managed helper refresh and individual profile activation. A deferred result is
successful package maintenance with unfinished user activation; it is not full
profile success. Login completion is recorded in that user's journal, not written
back into the earlier global result. A repeat update reinspects actual state and
skips current optional payloads/builds.

Each managed user's `~/.config/.aska-lucid-state/journal.json` records activation
progress; private transaction directories beside it hold staged files and backups.
Keep those files private and retain them until recovery is verified. An interrupted
activation requires the matching trusted bundle and stopped affected applications
so it can recover forward. Do not remove state or change identity markers to hide
a conflict.

For modified managed code or a helper conflict, preserve the named file, compare
it with the known original, and reconcile it deliberately. Restore a trusted
baseline only after preserving any wanted customization, then rerun
`sudo aska update` or retry login for deferred profile activation. Unsupported
profiles need manual review. If pacman failed, resolve its actual error before
rerunning; never delete its lock while another package operation owns it.

The updater shares setup's operation lock and refuses pending/confirming setup.
Finish matching confirmation or use setup recovery first. A failed update can
leave successful package transactions installed; its result records that partial
success. Setup's saved rollback restores captured configuration/service state,
**not package versions or a Lucid migration**. Use your separate backup/recovery
plan if you need to restore an entire system.

## Recover when the desktop fails

Press **Ctrl+Alt+F2**, log in with the regular username/password, and run
`sudo -v`. In a VM, send the key combination through the viewer if the host
intercepts it. Keep this console open until graphical login works again.

Inspect first:

```sh
systemctl status greetd --no-pager
journalctl -b -u greetd --no-pager
journalctl --user -b --no-pager
```

If a personal Hyprland edit caused the problem, preserve the broken file and
restore the known-good copy you made before editing it. For the default Aska
Lua configuration, a deliberate reset of just that file is:

```sh
mv ~/.config/hypr/hyprland.lua ~/.config/hypr/hyprland.lua.failed-$(date +%s)
install -m 600 /etc/aska/desktop/hypr/hyprland.lua ~/.config/hypr/hyprland.lua
```

This example applies to the seeded Lua configuration. If you use a legacy
`hyprland.conf` or custom includes, repair those files instead. After returning
to the desktop, run `hyprctl reload` and `hyprctl configerrors`; the latter
should be empty. Reapplying Aska deliberately preserves personal configuration.

For either Niri profile, inspect `~/.config/niri/config.kdl` and its
`aska-shell.kdl` include, then run `niri validate` from the console. With native
Noctalia, run `noctalia config validate`; GUI overrides in
`~/.local/state/noctalia/settings.toml` take precedence over the base TOML.
Preserve personal files before repairing them from `/etc/aska/desktop`.
See [Niri configuration](desktop-niri.md) for the selected profile's startup.

For a broken greetd configuration, repair it from tty2 using the recorded
backup or the expected configuration in the source. Restarting greetd ends any
active desktop session, so save work first:

```sh
sudo systemctl restart greetd
```

Ctrl+Alt+F1 returns to the greeter. If you need to stay in text mode across
reboots while investigating:

```sh
sudo systemctl disable --now greetd
sudo systemctl set-default multi-user.target
```

After repair, restore graphical boot:

```sh
sudo systemctl set-default graphical.target
sudo systemctl enable --now greetd
```

## Roll back an installation

From a working console, run:

```sh
sudo aska setup --rollback
```

This restores a pending setup first, otherwise the latest completed apply
recorded in `/var/lib/aska/last-apply`. It works after reboot and restores
managed configuration, selection metadata, and previous service states,
including console login. It stops the desktop when the desktop preset was
part of the transaction. Completed rollback retains the primary user's sudo
rule and managed identity; root stays locked. It does not undo package upgrades,
personal files, account creation, or password changes.

A successful completed rollback consumes that target. Older backups remain
on disk but are not selected by another `--rollback`. A failed recovery keeps
its target for retry. If completion was interrupted, repeat the matching
`--confirm` command to finish before rolling back.

The optional `--require-confirmation` timer does not survive reboot. Confirm
that mode before rebooting; a retained pending transaction can still be
rolled back manually afterward. Ordinary apply needs no separate confirmation.

## Practice restoring personal files

Run as your regular user, with applications that write these files closed.
The destination below must be an existing, user-writable directory on your
mounted backup disk. Replace the example path before running it.

```sh
backup_dir=/path/on/backup-disk/aska-home
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"
umask 077
archive="$backup_dir/home-$(date +%Y%m%d-%H%M%S).tar"
tar --acls --xattrs -cpf "$archive" -C "$HOME" .
sha256sum "$archive" > "$archive.sha256"
```

Keep the destination outside your home so the archive cannot include itself.
Review tar's exit status; files changing during backup need a retry after their
applications are closed. Archives may contain SSH keys and browser sessions;
store them privately, preferably on encrypted media.

Test the backup by extracting into a new staging directory, never directly over
your live home:

```sh
sha256sum -c "$archive.sha256"
restore_dir=$(mktemp -d "$backup_dir/restore.XXXXXXXX")
tar --acls --xattrs -xpf "$archive" -C "$restore_dir"
cmp ~/.config/hypr/hyprland.lua "$restore_dir/.config/hypr/hyprland.lua"
stat -c '%a %n' "$restore_dir/.config/hypr/hyprland.lua"
```

Inspect important documents, hidden configuration, file modes, and symlinks.
To restore an accidentally deleted file, copy that specific verified file from
staging to its original location. For a full home restore after reinstalling,
log out the affected user, preserve their current home first, and restore with
matching ownership; do not merge an unreviewed archive over an active session.

## If the machine cannot boot

A text-console repair requires a bootable kernel and usable account. If neither
works, boot verified Arch installation media. Inspect `lsblk -f`, identify the
installed disk, and mount its root and EFI filesystems before using
`arch-chroot`. For the documented VM layout, root is Btrfs subvolume `@`, with
separate `@home`, `@log`, and `@pkg` subvolumes; `/boot` is the FAT EFI partition.
Do not run the partitioning or installation scripts as a recovery shortcut.

Boot repair depends on the actual failure. Restore a tested full VM backup or
follow [Arch troubleshooting](https://wiki.archlinux.org/title/General_troubleshooting)
for the diagnosed kernel/initramfs/bootloader problem. A home archive cannot
restore boot files, installed packages, or system configuration. The tested
recovery scope and remaining limitations are recorded in
[the checkpoint evidence](../vm/docs/basic-validation.md).
