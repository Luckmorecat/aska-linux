# Basic desktop checkpoint

Validated on 14 November 2026, starting from desktop checkpoint `ba07515`.
This milestone makes SSH opt-in and verifies the complete repository VM
installation flow, maintenance, and recovery. The original `aska-playground`
was left unchanged; all destructive drills used a separate disposable VM.

## Fresh installation

- Started with a blank, independent 80 GiB qcow2 disk, UEFI, 4 vCPUs, 6 GiB RAM,
  virtio networking and `virtio-vga-gl` accelerated graphics. No installed-image
  clone, old user home, or playground disk was used as the installation source.
- Used the official November Arch ISO, verified with its detached signature
  against the previously verified Arch release signing key. A temporary key-only
  SSH connection existed in the live installer for transferring source; neither
  its key nor its SSH configuration was copied into the installed system.
- Ran `partition-vm.sh --erase-empty-vm-disk`, then
  `install-base.sh --preset vm --user alex`, chroot configuration, and interactive
  password setup. Installed the documented Btrfs subvolumes and systemd-boot.
- Cold-booted the installed disk with both ISO/seed media removed. Local console
  login and password-required sudo worked. OpenSSH was absent, there was no
  `/home/alex/.ssh`, and no TCP listening socket was present.
- From the local serial console, previewed and applied `security`,
  `desktop-hyprland`, and `vm` with `--user alex`. No SSH arguments were supplied.
  Fresh local login and sudo were tested before confirmation.
- Hyprland password login, terminal shortcut, lock, incorrect-password rejection,
  and unlock worked. Graphical-session, polkit, PipeWire/WirePlumber and the
  Hyprland portal services were active, with no failed user services and no
  Hyprland configuration errors.
- UFW filtered IPv4/IPv6 with no inbound exceptions. DNS/HTTPS, clock
  synchronization, private home permissions, sudo policy, and fstab checks passed.
  The system reported `running` with no failed system units.
- All operational scripts, manifests, presets, and desktop templates matched
  the source checkout byte-for-byte before backup and after restoration.

Versions included kernel `7.3.4-arch1-1`, Hyprland `0.57.2-1`, greetd `0.10.3-2`,
tuigreet `0.11.1-2`, and UFW `0.36.2-7`. The primary account was `alex` (UID 1000),
proving that the flow does not depend on the default name `admin`.

## Maintenance and recovery drills

The procedures are described in [maintenance and recovery](../../docs/maintenance-recovery.md).

| Drill | Result |
| --- | --- |
| Full `pacman -Syu` maintenance check | Passed; the fresh installation was already current, so this check changed no package versions |
| Local-only reapply and pending rollback | Passed; every saved file matched afterward; transaction backups contained no SSH files/service; no pending transaction or timer remained |
| Broken greetd configuration | Deliberate malformed TOML stopped graphical login; Ctrl+Alt+F2 still allowed password login and sudo; restoring the saved configuration and restarting greetd restored the greeter |
| Persistent text-mode recovery | Disabled greetd, selected `multi-user.target`, rebooted, and logged in locally; restored graphical target and greetd successfully |
| Broken personal Hyprland configuration | Introduced a temporary Lua syntax error, observed it with `hyprctl configerrors`, restored the starter file, reloaded, and confirmed errors were empty |
| Home backup and restore | Created a tar archive including hidden files, modes, xattrs/ACL support and symlinks; copied it to the separate host disk; removed the guest archive and a drill document; transferred the backup back and extracted into staging; checksum, configuration comparison, mode 0600, symlink target, and restored document content passed |
| Complete offline VM backup and restore | Cleanly powered off the test VM, checked qcow2 integrity, copied its disk, UEFI variables and launch definition onto the separate host disk; verified checksums, restored into different disk/UEFI files, and cold-booted the restored copy |

The restored VM returned to the saved local-only state: no OpenSSH package or
user SSH directory, zero firewall exceptions, the restored document intact,
source hashes matching, successful graphical password login, no failed units,
and successful full preset verification. Its boot ID was
`abbf14ab-52b6-49ae-bfce-4b29b474fa54`. Original and restored copies were never
running simultaneously.

## Optional SSH and compatibility

After taking the local-only backup, the original disposable test disk exercised
remote access separately:

- Explicitly added `--preset ssh --ssh-key PUBLIC_KEY --ssh-from 10.0.2.2`
  alongside the existing security/desktop/VM selections. OpenSSH was installed
  and exactly one source-limited IPv4 TCP/22 exception was added.
- Pinned the guest's public SSH host key through the trusted local guest-agent
  channel. A fresh key-authenticated `alex` connection and password-required
  sudo succeeded, and the matching confirmation cancelled the rollback timer.
- Root SSH was rejected. Effective policy verification required public-key-only
  login and exactly the selected primary user.
- Applied and rolled back `base` alone. SSH configuration/key hashes and the
  running sshd PID remained unchanged, demonstrating that omission preserves
  an existing server.
- Attempts to remove the existing firewall source or replace it with a different
  source were refused during preview. Adding the first exception to a previously
  confirmed local-only setup was accepted.
- The whole-VM restore then returned to the earlier state without OpenSSH,
  demonstrating actual restoration rather than manually undoing these changes.

Old remote `setup.sh` commands now need `--preset ssh` explicitly. SSH-related
flags without that preset are rejected. The legacy `setup-security.sh` wrapper
still selects both security and SSH. Omission is not an uninstall operation.

## Automated checks and scope

37 nonprivileged tests pass with `python -m unittest discover -s tests -v`.
New cases cover optional key requirements, local account setup without SSH
files, transaction scope, service verification, preset composition, explicit
SSH selection, firewall source transitions, remote-session refusal for local
security, and refusal to start the first desktop apply from tty1, including sudo PTY wrapping. The final guard was also
exercised in the restored VM with `SUDO_TTY=/dev/tty1`; it refused before
creating a transaction, and normal verification passed afterward. The final
source was synchronized and hash-checked again after this fix. All 12 shell
files pass Bash syntax checks, relative documentation links resolve, and
`git diff --check` passes.

Local logs, screenshots, public-key pinning records, VM helpers and private
backup artifacts are under ignored `.local/basic-checkpoint/`; VM disks are in
the separate test directory on external storage. No passwords, private keys,
archives, disk images, or host-specific launch helpers are committed. The test
VMs were shut down after verification; the original playground remains available.

This is a usable, reproducible **VM-tested** base. It does not install scheduled
backups or snapshot rollback, and the ten-minute setup rollback does not undo
package upgrades. Recovery tests cover a failed login service, personal
configuration, file restoration and a full offline VM restore; they do not claim
repair of arbitrary bootloader corruption or interrupted package transactions.
Physical installation, firmware/drivers, Wi-Fi, microphone quality, suspend,
Secure Boot and encryption remain separate work. Detailed portal/audio tests
from the preceding [desktop checkpoint](desktop-validation.md) remain relevant;
this fresh run checked their services rather than repeating browser/conferencing
or physical-device acceptance tests.
