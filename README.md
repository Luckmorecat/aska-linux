# Aska Linux

A modular setup for a fresh x86-64 Arch Linux installation, with five Hyprland
and Niri desktop profiles. Choose a desktop, then add independent presets for
firewall rules, SSH, gaming, GPU support, or QEMU integration.

Aska uses explicit package lists, configuration files, and repeatable shell
scripts. It manages one primary user with a private home and password-protected
sudo. Physical machines are the target; integration testing currently uses
QEMU/KVM guests, and physical hardware validation is still pending.

## Get started

Install and boot Arch first, with working networking and your chosen disk
layout, bootloader, kernel, and hardware support. Download the `aska-cli` package from the
[latest release](https://github.com/Luckmorecat/aska-linux/releases/latest),
check it against `SHA256SUMS`, and install it with
`pacman -U ./aska-cli-x86_64.pkg.tar.zst`. The command then works from any
directory without a source checkout. See
[package installation, versions and local builds](docs/cli.md); there is no
pacman repository or package signing key yet.
Physical-machine disk preparation and OS installation are separate. Applying
to an existing Omarchy installation is refused.

The [quick start](docs/quickstart.md) is the one-page path; the
[bootstrap guide](docs/bootstrap.md) has the full workflow. For a local Hyprland/Waybar desktop with a firewall, open a text
console such as **Ctrl+Alt+F2** and run:

```sh
aska setup --user alex --desktop hyprland-waybar --preset security --plan
sudo aska setup --user alex --desktop hyprland-waybar --preset security --apply
```

Replace `alex` with your primary account. Setup creates or reuses that account;
without `--user`, it selects the current user or the original caller through
`sudo`. Direct root sessions must supply `--user NAME`. Other accounts are
managed separately. If a password is needed, apply prompts in the terminal.

Preview is the default and makes no changes. Apply performs a full package
upgrade with `pacman -Syu --needed`, installs the selection, and backs up managed
configuration before changing it. By default, it finishes after verification
and locks the root password; no separate confirmation is required.

After apply, test a new password login and password-protected sudo with
`sudo -k` followed by `sudo -v`. After reboot, verify the saved selection:

```sh
sudo aska verify
```

Apply records the user, presets and SSH source. `--verify`, `--confirm`,
`--plan` and `--apply` reuse that record when no `--desktop`, `--preset` or
`--ssh-from` is given; naming any of them replaces it for that command.

For a ten-minute automatic rollback window, add `--require-confirmation` to
the apply (and optionally its ordinary preview):

```sh
sudo aska setup --user alex --desktop hyprland-waybar --preset security --apply --require-confirmation
# Test a new password login and sudo before confirming.
sudo aska setup --confirm
```

In this mode, confirm within ten minutes and before rebooting. Confirmation
reuses the pending selection. Confirmation cancels the
rollback timer and locks the root password. The timer does not survive reboot.

Use `sudo aska setup --rollback` to restore a pending setup or the latest
completed apply, including after reboot. Rollback restores managed configuration
and service state, retaining the primary user's sudo access after a completed
apply. It does not undo package upgrades, remove created accounts, or reset
personal desktop files. See
[maintenance and recovery](docs/maintenance-recovery.md) for updates and repair.

The checkout entry points `./aska setup` and `./setup.sh` remain supported
with the same setup options. `aska --version` reports the CLI release; future
CLI artifacts are installed with pacman without rerunning setup.

## Choose a desktop

| `--desktop` | Interface | Browser included |
| --- | --- | --- |
| [`hyprland-waybar`](docs/desktop-hyprland.md) (default) | Hyprland, Waybar, Mako and Fuzzel | Chrome |
| [`hyprland`](docs/desktop-minimal.md) | Minimal Hyprland with Hyprlock/Hypridle and MATE authentication | None |
| [`lucid`](docs/desktop-lucid.md) | Hyprland with the pinned Lucid shell; alias `lucid-shell` | Chrome |
| [`niri`](docs/desktop-niri.md) | Minimal Niri with Swaylock/Swayidle and MATE authentication | None |
| [`niri-noctalia`](docs/desktop-niri.md) | Niri with native Noctalia | None |

All profiles include password login, Kitty, audio, screen-sharing portals,
locking, graphical authentication, BlueZ Bluetooth support, and
[GNOME Keyring](docs/keyring.md). Password login unlocks the keyring; run
`aska-keyring-check` inside the desktop to check it. `bluetoothctl` is available
for pairing when there is no graphical Bluetooth manager. The minimal profiles
include no bar, launcher, or notification shell.

With no selection options, `aska setup` previews `hyprland-waybar`. Explicit
presets replace that default selection: `--preset base` selects administration
only, and `--preset game` does not add a desktop. Use `--desktop NAME` alongside
optional presets when you want both. `--preset desktop-hyprland` is the preset
form of `--desktop hyprland-waybar`.

Choose one complete desktop. Setup checks for conflicting profiles and packages;
switching an already installed desktop requires a separate migration. Personal
configuration is preserved on repeat runs.

## Add optional presets

Each optional preset includes `base` through its dependencies. Each `--preset`
accepts one or more names up to the next option; repeated flags also work.

| Preset | Adds |
| --- | --- |
| `base` | Primary account, private home, password-protected sudo, and management packages |
| [`recommended`](docs/upkeep.md) | `security`, `upkeep`, `microcode` and `gpu` together; a good starting point. Add `swap-zram` on a machine without swap |
| `security` | UFW firewall with no inbound exceptions unless SSH is also selected |
| [`upkeep`](docs/upkeep.md) | Weekly SSD trim and package cache cleanup, clock sync, a 200 MB journal cap, `systemd-oomd`, and manual pages |
| [`microcode`](docs/upkeep.md#microcode) | Intel or AMD CPU microcode on a physical machine; nothing in a virtual machine |
| `ssh` | Key-only OpenSSH access for the primary user; no root SSH |
| `chrome` | Independently installable Google Chrome and system browser fallback defaults |
| [`docker`](docs/docker.md) | Docker Engine, Compose, and Buildx with a system daemon accessed through `sudo docker` |
| [`apparmor`](docs/apparmor.md) | AppArmor with its stock profiles; may add an `lsm=` kernel parameter to systemd-boot entries, active after a reboot |
| [`swap-zram`](docs/swap.md) | Compressed swap in RAM (half of RAM, at most 8 GiB) |
| [`swap-file`](docs/swap.md) | RAM-sized swap file on a Btrfs or ext4 root |
| [`hibernate`](docs/swap.md#hibernate) | Suspend-to-disk into the swap file; may add resume parameters to boot entries |
| [`game`](docs/gaming.md) | Steam, Gamescope, MangoHud/GOverlay, GameMode, and compatibility libraries |
| [`gpu`](docs/hardware.md#automatic-choice) | GPU drivers chosen for the detected AMD, Intel or NVIDIA graphics; nothing in a virtual machine |
| [`hardware-amd`](docs/hardware.md) | AMD GPU firmware and 64/32-bit Mesa and Vulkan libraries |
| [`hardware-nvidia`](docs/hardware.md) | NVIDIA open modules and 64/32-bit userspace for Turing and newer GPUs, using Arch's `linux` kernel |
| `vm` | QEMU guest agent; select only on QEMU/KVM |

For gaming or either GPU preset, [enable multilib first](docs/gaming.md#enable-multilib-first).
GPU and gaming presets are independent of the desktop. For example:

```sh
aska setup --user alex --desktop niri-noctalia --preset game hardware-amd security --plan
aska setup --user alex --desktop niri --preset chrome vm security --plan
aska setup --user alex --desktop niri --preset docker --plan
aska setup --user alex --preset base --plan
```

Local setup needs no SSH key. For remote access, select `ssh` and supply
`--ssh-key /path/to/public-key.pub`, or use valid keys already installed for the
primary user. Combining `security` and `ssh` also requires `--ssh-from IPV4`
for the allowed client. Test a new SSH login and sudo after applying, before
confirming if you selected `--require-confirmation`; see
[remote setup and confirmation](docs/bootstrap.md#preview-then-apply).

Selections are additive on repeat runs: omitting a preset does not uninstall
its packages or disable its services. Keep using the previously confirmed
primary account. Preview maintenance with `aska update --plan`, then run
`sudo aska update` for a full system upgrade plus installed Chrome, reviewed
Lucid and managed session helpers. Active Lucid profiles wait for a safe login;
new CLI/reviewed Lucid targets require a newer trusted CLI artifact. See
[application updates](docs/maintenance-recovery.md#update-and-install-applications).

## Inspect selections

List the registered choices or inspect package origins and declared conflicts
without running host/account checks or changing the system:

```sh
aska setup --list-desktops
aska setup --list-presets
aska setup --plan --explain --desktop niri-noctalia --preset game hardware-amd
aska setup --plan --json --desktop lucid > selection.json
aska setup --catalog --json > catalog.json
```

Add `--check-installed` to an explain or JSON report to read installed package
versions and check declared conflicts. These reports do not resolve package
versions or prove the target is ready to apply. See
[selection reports](docs/bootstrap.md#explaining-a-selection) for the schema
and static Atlas exporter.

## Validation and scope

The [VM validation records](vm/docs/) document the tested source snapshots,
package versions, results, and limits. They cover fresh installation, setup and
confirmation, rollback, desktop login and locking, virtual audio, screen sharing,
and cold boot. Recent records include
[real old Chrome/Lucid upgrades and migration recovery](vm/docs/update-validation.md),
[the installed CLI package, version upgrades and recovery](vm/docs/cli-package-validation.md),
[Niri/Noctalia](vm/docs/niri-validation.md),
[gaming](vm/docs/gaming-validation.md), and
[keyring login, password changes, and persistence](vm/docs/keyring-validation.md).

Physical GPU rendering, multiple monitors, suspend/resume, peripherals, and real
gaming acceptance remain unvalidated. Automated backups, snapshots, encryption,
Secure Boot, and a physical-machine installer are not implemented. The
[VM playground](vm/docs/playground.md) and [Arch base guide](vm/docs/arch-base.md)
describe the separate development installation environment.

Run the nonprivileged automated checks with:

```sh
python -m unittest discover -s tests -v
```

## Repository layout

- `aska`, `setup.sh`, `scripts/lib/` — CLI, compatibility entry point, selection, and setup lifecycle.
- `VERSION`, `packaging/aska-cli/`, `scripts/package-cli.py` — versioned CLI package and snapshot/staging tools.
- `presets/`, `packages/` — preset definitions, package manifests, and custom package recipes.
- `scripts/modules/`, `scripts/session/`, `config/` — feature implementations, session launchers, and configuration templates. See [adding modules and desktops](docs/modules.md).
- `.github/workflows/release.yml` — builds and attaches the CLI package when a version tag is pushed.
- `docs/` — quick start, setup, desktop, hardware, gaming, credential storage, and recovery guides.
- `tests/` — automated CLI, composition, configuration, and recovery checks.
- `vm/` — host playground helpers, guest installation scripts, and validation records.

Keep disk images, installer ISOs, credentials, and machine-local values outside Git.
