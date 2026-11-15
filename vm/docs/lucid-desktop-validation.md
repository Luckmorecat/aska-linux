# Waybar and Lucid desktop selections

Validated on 15 November 2026 in two independent fresh Arch VMs. The existing
playground was not used as an installation source or modified by these tests.

The original installation commands below used the earlier `--lucid-desktop`
option. Its current equivalent is `--desktop lucid`; the registered selector
resolves to the same desktop preset and modules.

## Installation paths

Each guest started with its own blank 80 GiB qcow2 disk, UEFI, four vCPUs,
4 GiB RAM, virtio-vga-gl and a dedicated guest-agent channel. The official
November Arch ISO verified against signing key
`3E80CA1A8B89F69CBA57D98A76A5EF9054449A5C`; its SHA256 was
`01bcdcf01af2f7d58f2794899c834770d25c9bfc945bd092b32bb66672a4a216`.

Both ran the repository's `partition-vm.sh --erase-empty-vm-disk`,
`install-base.sh --preset vm` and chroot configuration, followed by interactive
password setup. Temporary key-only SSH in the live installer was not copied to
the installed system. Both cold-booted from disk with all installer media
removed; the initial systems had no Aska state, user desktop profile, Hyprland,
Waybar, Quickshell, greetd, Chrome or OpenSSH package.

From a password-authenticated local admin console, the Waybar guest ran
`./setup.sh --plan` and `sudo ./setup.sh --apply` without preset arguments.
The other ran those operations with `--lucid-desktop`. The Arch upgrade changed
the kernel package from `7.3.4.arch1-1` to `7.3.4.arch1-2`. Both correctly refused
configuration while the running kernel's modules were missing. Rebooting into
the upgraded kernel and repeating setup succeeded. Fresh local login and
password-required sudo preceded confirmation.

The integration was refined on these guests, then reapplied. Final starter
files were also tested with newly seeded user profiles after preserving the
initial test profiles. Operational scripts, manifests, presets, tests and
configuration were hash-checked against the workspace.

## Results

| Check | Waybar default | Explicit Lucid |
| --- | --- | --- |
| Password login and reboot persistence | Passed | Passed |
| Hyprland reload and configuration errors | No errors | No errors |
| Compact bar and numbered workspaces | Rendered | Rendered |
| Notification ownership | Mako | Lucid/Quickshell |
| Graphical authentication | Mate agent authenticated a harmless root `id` command | Lucid agent authenticated the same command |
| Screen lock | Super+L; incorrect password rejected, correct password unlocked | Same, using Lucid's login-PAM locker |
| Audio and portal units | Active | Active |
| Competing desktop selection | Refused installed `aska-lucid` | Refused installed Waybar |
| Reapplication and pending rollback | All managed files restored | All managed files and Bluetooth enablement/activity restored |
| New-profile seeding | Private files, existing profiles preserved | Private runtime, numbered workspaces, idle settings and bundled app launchers |
| Additional shell functions | Existing Waybar controls | Wallpaper setting and Matugen palette generation; Lumen and Clock windows opened |

Lucid is v1.21 at commit `d1bcf8a69ddf76e8ed4be6bd4fc351b67ace3e00`, installed
from the checksum-verified Aska recipe; pacman reported 785 files and zero
altered package files. Other versions included Hyprland `0.57.2-1`, Waybar
`0.16.0-1`, Quickshell `0.3.2-1`, Qt `6.12.0` and Matugen `4.2.0-1`.

Lucid's polling exposed a missing BlueZ backend when no adapter was present.
The module now loads the Bluetooth core and starts BlueZ with greetd, even
when no hardware activates `bluetooth.target`. It backs up/restores the files
and service state and reloads restored unit definitions. This avoids waiting `bluetoothctl`
processes in the VM. Radio operation remains a physical-hardware check.

The final systems have no pending setup transaction or rollback timer, no
failed system units and no TCP listening sockets. Lucid dependencies installed
OpenSSH through `gcr-4`, but sshd remained disabled/inactive; no user SSH keys or
SSH policy were provisioned. Waybar retained the local-only package baseline.

75 nonprivileged automated tests passed, alongside Bash syntax, Waybar JSON/GTK
CSS, Matugen TOML and documentation-link checks. The tests cover default/flag
selection, conflicting presets in either order, installed package conflicts,
preservation of shared backends, private/idempotent seeding, symlink preservation
and cleanup/retry after a failed seed.

Logs, source hash manifests, VM helpers and actual 1280x800 screenshots are kept
under ignored `.local/lucid-desktop/`; external test disks and all credentials
are excluded from Git. This validates VM installation and session behavior,
not physical GPUs, Wi-Fi, Bluetooth pairing, suspend or arbitrary third-party
desktop migrations. See [the Lucid guide](../../docs/desktop-lucid.md) for the
supported integration scope and remaining optional tools.

## Registered desktop selector

This records the earlier selector behavior. The current desktop names are
`hyprland-waybar`, `hyprland` (a separate minimal option), and `lucid`.
The `waybar` name and its `hyprland` alias below are historical. Minimal
Hyprland has a separate [fresh-VM validation record](minimal-hyprland-validation.md).

The later registry refactor replaces the module-specific flag with
`--desktop NAME`. Both installed test VMs passed read-only planning and full
verification using their canonical names and aliases (`waybar`/`hyprland` and
`lucid`/`lucid-shell`). Canonical and alias plans matched byte-for-byte; Waybar's
implicit-default plan matched too. Snapshots before and after planning showed
unchanged configuration contents, package versions and enabled system units.
The test VMs were shut down afterward.

87 automated tests pass after the refactor. The added checks cover data-only
registration discovery, alias/default changes, name collisions, conflicting
dependencies, two desktop variations reusing one provider, and registration of
a third desktop that runs the lifecycle without modifying the runner.
Registry test logs live under ignored `.local/desktop-registry/`; each VM's
selector validation log remains under `.local/lucid-desktop/`.
