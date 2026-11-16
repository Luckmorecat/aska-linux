# Aska Linux

A lean, convenient Arch Linux setup with complete Hyprland and Niri choices.
Aska keeps the useful parts of a complete desktop while making every package,
service, and configuration choice deliberate and understandable.

Aska targets physical x86-64 machines with a reproducible configuration on top
of Arch: explicit package lists, system configuration, per-user dotfiles, and
small, repeatable setup steps. The VM playground is the development and testing
environment. Current integration evidence comes from that playground; physical
hardware validation is still pending.
Historical VM checkpoints describe their recorded commits and package versions.
[Fresh Niri and Noctalia VM validation](vm/docs/niri-validation.md) demonstrates
native configuration checks, password login and locking, virtual audio,
consumed screen-sharing frames and cold boot for both profiles. Physical GPU
and output behavior, multiple monitors, full idle deadlines and suspend/resume
remain unvalidated.

## Principles

- Start with a working core: boot, networking, audio, authorization, locking,
  and screen sharing belong in a usable desktop.
- Keep core, desktop, development, gaming, and hardware choices separable.
- Add applications when needed and keep configuration in Git.
- Share system packages while separating identities, private data, credentials,
  and development toolchains.
- Design updates, recovery, backups, and boot security alongside the system.

## Account model

Start with one regular primary user, chosen with `--user NAME` (`admin` if
omitted). That user has a private home and password-protected sudo; there is no
required separate maintenance account or predefined work/gaming role.

Aska does not provision additional users. Add them manually if needed and choose
their permissions explicitly. Existing users and their data are preserved.
The optional `ssh` preset permits only the selected primary user. Desktop login
uses normal local accounts without assuming a fixed username.

All desktop profiles include [GNOME Keyring credential storage](docs/keyring.md),
unlocked through password login, with support for normal password changes.
Run `aska-keyring-check` inside the desktop to verify the default keyring is
available and unlocked. Base-only installations do not select this support.
See the [fresh-install keyring validation](vm/docs/keyring-validation.md) for
Lucid and Niri/Noctalia login, password-change, persistence and rollback checks.

## Apply to an installed Arch system

Use [the reusable bootstrap guide](docs/bootstrap.md) after installing and
booting Arch. Copy the complete source repository. SSH is optional; local setup
needs no key. Preview is the default; application requires an explicit flag:

```sh
./setup.sh --user alex --preset base --plan
sudo ./setup.sh --user alex --preset base --apply
```

The `security` preset adds UFW with no inbound exceptions. Add `--preset ssh`
and a public key for remote access; combining SSH with security requires
`--ssh-from IPV4`. The `vm` preset adds QEMU integration. The `desktop-hyprland` preset adds password login and a
usable desktop with Google Chrome as the default browser for new profiles;
see [the desktop guide](docs/desktop-hyprland.md) for verified Google downloads and updates. All include
`base`. Add `hardware-amd` or `hardware-nvidia` for the machine's GPU; see
[hardware selection and validation](docs/hardware.md). Test a new local password
login and sudo (also a new SSH login when selected), then repeat the same
preset/user/source arguments with `--confirm` before the 10-minute rollback
expires. Confirm before rebooting, then use `--verify`.

Add `--preset game` for Steam, Gamescope, MangoHud/GOverlay, GameMode and game
compatibility libraries. The existing AMD/NVIDIA presets include their matching
32-bit graphics libraries. Enable Arch's multilib repository before selecting
`game` or either GPU preset; see [gaming setup](docs/gaming.md) for preparation,
composition examples and validation limits.

The runner configures administration and selected services on an existing
system. Disk preparation and boot installation remain separate. Only one primary
user is managed; multi-account provisioning has been removed. Desktop profiles
are optional presets.

With no `--preset` arguments, `./setup.sh` selects `hyprland-waybar`, the Hyprland
desktop with the compact Waybar design. Choose `--desktop hyprland` for a
[minimal Hyprland setup](docs/desktop-minimal.md) with terminal, audio, portals,
locking and authentication, or `--desktop lucid` for the
[Lucid desktop](docs/desktop-lucid.md). Explicit presets remain additive:
`--preset base` alone still selects only the administration baseline. When
combining security, VM or hardware presets, include `--preset desktop-hyprland`
for Waybar, or select any desktop with `--desktop NAME`. Each `--preset` accepts
one or more names, for example `--preset game hardware-amd security`, up to the
next option. Repeated `--preset` flags also work. `--list-desktops` lists
registered names and aliases; `--desktop hyprland-waybar` selects Waybar explicitly.
The five complete choices are:

| `--desktop` | Included interface | Browser |
| --- | --- | --- |
| `hyprland` | Minimal Hyprland, Hyprlock/Hypridle and MATE authentication | Optional |
| `hyprland-waybar` (default) | Hyprland, Waybar, Mako and Fuzzel | Chrome |
| `lucid` (`lucid-shell` alias) | Hyprland and pinned Lucid | Chrome |
| `niri` | Minimal Niri, Swaylock/Swayidle and MATE authentication | Optional |
| `niri-noctalia` | Niri and native Noctalia | Optional |

All share password login, terminal, audio and the BlueZ Bluetooth backend, with
`bluetoothctl` available for pairing even without a graphical Bluetooth manager.
Each desktop can provide its own Bluetooth interface. Each compositor owns its
session and portals. See [the Niri guide](docs/desktop-niri.md) for both new alternatives.
The minimal profiles add no bar, launcher or notification shell. Chrome is an
independent module: add `--preset chrome` to base or any desktop, for example
`./setup.sh --desktop niri-noctalia --preset chrome --plan`. Waybar and Lucid
retain their Chrome inclusion. Chrome owns system browser fallback defaults;
personal MIME preferences take precedence. Competing desktop selections and
packages are refused; Aska does not migrate or coinstall desktop profiles.
Desktop names, aliases and the default are registered in preset metadata;
adding another desktop does not require changing the runner. See
[desktop registration](docs/modules.md#registering-a-desktop).

See [maintenance and recovery](docs/maintenance-recovery.md) for updates, console
recovery, and tested backup restoration.

## First milestone: VM playground

Build a fresh x86-64 Arch VM on the current Omarchy host using QEMU/KVM and
virt-manager. Store its virtual disk as a file on the external SSD.

| Component | Starting configuration |
| --- | --- |
| CPU / memory | 4 vCPUs / 8 GiB RAM |
| Firmware | UEFI |
| Disk | 80 GiB sparse qcow2 on the external SSD |
| Networking | libvirt NAT |
| Host storage | Dedicated filesystem on the external SSD |

Follow [the playground setup and current status](vm/docs/playground.md). The SSD
hosts VM files; the guest receives a virtual disk. The first guest installation
uses unencrypted Btrfs and UEFI, as described in [the Arch base guide](vm/docs/arch-base.md).

The Arch base is installed and verified: it cold-boots from its virtual disk,
with working networking, admin SSH/sudo, and no failed systemd units. The
[guest security baseline](vm/docs/security-baseline.md) is also applied: UFW persists
after reboot and permits SSH from the host. The configurable primary user has
a private home and password-protected sudo. The Hyprland desktop with
greetd/tuigreet password login is implemented; see
[desktop checkpoint validation](vm/docs/desktop-validation.md).

See the [bootstrap validation record](vm/docs/bootstrap-validation.md) for the
checkpoint checks, clean-VM reproduction, recovery behavior, and test procedure.

The [basic desktop checkpoint](vm/docs/basic-validation.md) verifies a complete
blank-disk VM installation with local password access, optional SSH, and tested
console/file/VM recovery. The base is ready for independent use within that
VM-tested scope; physical hardware remains a separate milestone.

## Build in steps

1. Prepare the repository, host virtualization, external storage, and an Arch
   installer VM.
2. Install a bootable Arch base; verify networking and administrative access.
3. Apply the guest firewall and verify administrative access after reboot.
4. Verify one configurable primary user, private home, sudo, and SSH access.
5. Verify Hyprland, optional SSH, maintenance, and basic recovery on a fresh VM.
6. Add development and gaming selections independently, only when needed.
7. Evaluate automated backups, snapshots, encryption, and boot security.
8. Reproduce the accepted setup on physical hardware and validate real graphics,
   gaming, suspend/resume, and peripherals.

Common configuration is reusable with explicit `hardware-amd` and
`hardware-nvidia` GPU selections. The VM has its own virtual hardware needs;
use `vm` for guest integration. Other physical hardware selections remain open.
Btrfs + LUKS, Snapper/snap-pac, restic, and systemd-boot with signed UKIs/sbctl
are proposals to evaluate when their milestones arrive.

## Explain package selections

Inspect package sharing and declared conflicts without loading feature modules
or checking/modifying the host:

```sh
./setup.sh --plan --explain --desktop niri-noctalia --preset game --preset hardware-amd
./setup.sh --plan --json --desktop lucid > selection.json
```

Add `--check-installed` to read installed versions and declared installed-package
conflicts. JSON reports return 1 for blockers and explicitly identify unchecked
areas, including version compatibility. See [selection reports](docs/bootstrap.md#explaining-a-selection)
for the schema, JSON import, and the static Atlas exporter.

## Repository

- `vm/docs/playground.md` — first milestone, setup procedure, and validation.
- `vm/docs/arch-base.md` — staged Arch installation, guest layout, and access.
- `docs/bootstrap.md` — fresh-Arch prerequisites, preview/apply/confirm workflow,
  rollback, preset format, and tested limitations.
- `vm/docs/bootstrap-validation.md` — acceptance procedure and checkpoint evidence.
- `vm/docs/preset-list-validation.md` — multiple names per `--preset` on clean Arch, including apply, confirmation, rollback and cold boot.
- `docs/desktop-hyprland.md` — password login, desktop controls, customization, and recovery.
- `docs/desktop-minimal.md` — minimal Hyprland selection, included essentials, and controls.
- `docs/desktop-niri.md` — minimal Niri and native Noctalia selections, controls and validation limits.
- `docs/hardware.md` — AMD/NVIDIA presets, compatibility, and physical GPU validation.
- `docs/gaming.md` — Steam and game tools, multilib preparation, and per-game usage.
- `vm/docs/desktop-validation.md` — desktop acceptance evidence and hardware limitations.
- `vm/docs/lucid-desktop-validation.md` — fresh Arch validation of the default Waybar and explicit Lucid desktops.
- `vm/docs/minimal-hyprland-validation.md` — fresh Arch validation of minimal Hyprland, portals, locking, recovery, and cold boot.
- `vm/docs/niri-validation.md` — two fresh Arch Niri/Noctalia guests, password login/locking, measured audio, consumed sharing frames, and cold boot.
- `vm/docs/gaming-validation.md` — gaming installation, GOverlay dependency fix, runtime probes, recovery, and virtual GPU limits.
- `docs/maintenance-recovery.md` — updates, text-console repair, and backup restoration.
- `vm/docs/basic-validation.md` — full fresh-VM installation and recovery evidence.
- `vm/docs/modular-setup-validation.md` — fresh-Arch validation of the modular runner and recovery lifecycle.
- `vm/docs/single-user-validation.md` — configurable-user and migration checks.
- `vm/docs/security-baseline.md` — guest firewall policy, safe application, and
  verification before and after reboot.
- `docs/reference/aska_linux_handoff.md` — original design context, retained as
  a historical reference. Its proposals are not completed implementation.
- `vm/inspect-host.sh` — read-only host and storage checks.
- `vm/create-playground.sh` — creates the installer VM on prepared external
  storage; requires an already verified Arch ISO.
- `packages/arch-base.txt` — common base packages, without VM integration.
- `setup.sh` and `scripts/lib/runner.sh` — installed-system entry point and shared
  lifecycle; `presets/` contains data-only package/module selections.
- `scripts/modules/` — feature checks, installation, configuration and recovery;
  [the module guide](docs/modules.md) explains how to add capabilities.
- `packages/bootstrap.txt` — management packages for an already booted Arch system.
- `packages/presets/vm.txt` — optional QEMU guest agent; select explicitly with
  `vm/install/install-base.sh --preset vm` during a new VM installation.
- `packages/security.txt` and `scripts/setup-security.sh` — UFW installation,
  and a compatibility wrapper for the reusable security preset.
- `vm/install/` — partitioning, Arch installation, and boot configuration
  for the specific KVM playground disk layout; run inside the installer VM.
- `scripts/session/` — desktop session launchers used on the installed system.

The top-level `vm/` directory contains playground tooling: its host helpers
inspect virtualization support and create the VM, while `vm/install/` runs
inside the installer VM. `vm/docs/` contains playground guides and VM validation
records; `docs/` contains shared setup, desktop, and maintenance guides.
The `scripts/` directory contains shared machine setup and session code.
`setup.sh`, `scripts/lib/`, `scripts/modules/`, and `scripts/session/` serve the installed system on
VMs or physical hardware. A physical-hardware installer is not implemented yet;
install Arch separately before using `setup.sh` there.

Add package manifests, system configuration, and dotfiles as each layer is
implemented and verified. Keep disk images, installer ISOs, credentials, and
machine-local values outside Git.
