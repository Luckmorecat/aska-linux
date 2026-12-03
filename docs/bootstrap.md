# Apply Aska to an installed Arch system

New here? The [quick start](quickstart.md) is the one-page version of this guide.

`aska setup` configures a booted x86-64 Arch installation. The checkout
compatibility entry point `setup.sh` invokes the same runner. It defaults to a
read-only preview of the Hyprland/Waybar desktop and accepts explicit, additive
presets. `--desktop hyprland` selects minimal Hyprland; `--desktop lucid` selects
the Lucid alternative. `--desktop niri` and `--desktop niri-noctalia` select
complete Niri alternatives. It does not require the playground VM's hostname, disk
layout, or installation markers.
Physical machines are the target; the VM is a testing playground.
After setup, use `aska update --plan` and `sudo aska update` for installed-component
maintenance without repeating setup selections. See [the CLI guide](cli.md#update-installed-components)
for coverage, trusted-bundle delivery and deferred Lucid activation.

Every complete desktop includes [shared GNOME Keyring support](keyring.md).
Password login unlocks the Login keyring, and normal user password changes
update its password. After setup, run `aska-keyring-check` as the logged-in
desktop user; root verification checks system configuration only.

## Starting point

Install Arch first, including your chosen disk layout, bootloader, kernel,
hardware support, and working networking. Boot that installed system. Keep
root console access available for the first bootstrap.

Install the prebuilt CLI package following [the package guide](cli.md), or
copy the entire source repository to a location such as `/opt/aska-linux`,
excluding `.local/` and private material. The examples below retain checkout
syntax: replace `./setup.sh` or `/opt/aska-linux/setup.sh` with `aska setup`
when using the package. Every setup option has the same meaning. If obtaining
the source through Git, install Git first using a full Arch upgrade. Release
packages are attached to GitHub releases; there is no signing identity yet.

For optional remote access, select `--preset ssh` and bring the **public** SSH
key for the future administrator, for example at
`/root/alex.pub`. Keep its private key on the client. Supported inputs are one
plain Ed25519, RSA, or ECDSA public key, without authorized_keys options.

Your primary regular account receives password-protected sudo. By default,
setup uses `SUDO_USER` when nonempty, otherwise the current account from
`id -un`, so running through `sudo` selects the original caller. Use
`--user NAME` consistently to choose another account. Direct root sessions
must supply a regular account with `--user NAME`. A separate maintenance
account is not required. `--admin` remains a compatibility alias.
For an existing setup, keep selecting the previously confirmed account; the
new default does not migrate it to whichever user runs the command.
The runner creates or reuses only this one user and does not manage additional
users, their groups, or their sudo grants. Existing accounts must have
`/home/NAME` and a login shell listed in `/etc/shells` that the account can
execute. Setup checks the shell again before locking root. Existing authorized
keys are retained; a supplied key is added once.
When `ssh` is selected without `--ssh-key`, the existing administrator must
already have readable, valid authorized keys. Local setup neither needs nor
touches SSH keys, configuration, or services. An existing SSH server is not
disabled by omitting the preset.

## Available presets

| Preset | Dependencies | What it applies |
| --- | --- | --- |
| `base` | None | Git and its Perl runtime, sudo; private primary-user home and password-protected sudo |
| `ssh` | `base` | OpenSSH, public key, key-only primary-user SSH on port 22; no root SSH |
| `security` | `base` | UFW IPv4/IPv6 filtering, no inbound exceptions; with `ssh`, requires `--ssh-from IPV4` for one SSH exception |
| `vm` | `base` | QEMU guest agent, started when its virtio channel exists |
| `desktop-hyprland` (`--desktop hyprland-waybar`, default) | `base` | Hyprland with Waybar, Mako, Fuzzel, Google Chrome (verified Google download), password login, audio, portals, locking, and graphical authentication |
| `hyprland` (`--desktop hyprland`) | `base` | Minimal Hyprland, Kitty, password login, audio, portals, Hyprlock, Hypridle and Mate Polkit; no browser, bar, launcher or notification shell |
| `lucid` (`--desktop lucid`) | `base` | Shared Hyprland desktop with pinned Lucid replacing Waybar, Mako, Fuzzel, Hyprlock and the Mate authentication agent |
| `niri` (`--desktop niri`) | `base` | Minimal Niri, Kitty, password login, audio, GNOME/GTK portals, Xwayland satellite, Swaylock/Swayidle and Mate Polkit; no browser, bar, launcher or notification shell |
| `niri-noctalia` (`--desktop niri-noctalia`) | `base` | Niri with native Noctalia owning bar, launcher, notifications, lock/idle and authentication; no browser |
| `chrome` | `base` | Independently verified Google Chrome installation and system browser fallback defaults, preserving personal MIME choices; selects no desktop |
| `game` | `base` | Steam, Gamescope, MangoHud/GOverlay, GameMode, Vulkan diagnostics, audio/media libraries and fonts; requires enabled multilib |
| `hardware-amd` | `base` | AMD GPU firmware, 64/32-bit Mesa OpenGL and RADV Vulkan, and PCI diagnostics; requires enabled multilib; uses the kernel's `amdgpu` driver |
| `hardware-nvidia` | `base` | NVIDIA open kernel modules and matching 64/32-bit userspace for Turing and newer GPUs; requires enabled multilib and the installed Arch `linux` kernel; PCI diagnostics |

Use `./setup.sh --list-presets` to list them. Select more than one with
`--preset game hardware-amd security`; names continue until the next option.
Repeated `--preset` flags can be used on their own or mixed with lists.
Dependencies and overlapping packages/steps are applied once.
See [preset-list VM validation](../vm/docs/preset-list-validation.md) for the
clean Arch apply, confirmation, rollback and cold-boot checks.
The `vm` preset requires QEMU/KVM. Omit it on physical hardware.

All desktop selections include the shared Bluetooth module: `bluez`, `bluez-utils`
and an enabled `bluetooth.service`. Use `bluetoothctl` for pairing when the desktop
has no graphical manager. BlueZ may remain inactive without the kernel Bluetooth
subsystem; physical devices still need appropriate firmware. Lucid additionally
starts BlueZ without an adapter for its device queries.

With no preset arguments, the default desktop is selected from the registry
(currently `hyprland-waybar` through `desktop-hyprland`). Explicit presets replace
that default selection, so `--preset base` remains a minimal system without a desktop.
`--desktop NAME` selects a registered desktop by canonical name or alias; it
replaces directly requested desktop presets and adds that desktop alongside
other presets. Conflicting dependencies still cause an error. For example:

```sh
./setup.sh --plan
./setup.sh --desktop hyprland-waybar --plan
./setup.sh --desktop hyprland --plan
./setup.sh --desktop lucid --plan
./setup.sh --desktop niri --plan
./setup.sh --desktop niri-noctalia --preset chrome --plan
./setup.sh --preset security --preset vm --desktop lucid --plan
./setup.sh --list-desktops
```

`lucid-shell` is an alias for Lucid. `hyprland` is a separate minimal desktop,
and the former `waybar` desktop name is now `hyprland-waybar`.
`--desktop default` selects the registered default. Names, aliases and the
single default come from preset metadata; adding a desktop needs no runner edits.
The generic option replaces the earlier `--lucid-desktop` flag.

After an apply, confirm, verify, plan and apply reuse the saved selection when
no `--desktop`, `--preset` or `--ssh-from` is given; see
[saved selections](cli.md#preview-and-apply). When given explicitly, canonical
names and aliases resolve to the same presets, including for confirmation. Selecting more
than one complete desktop is an error, including indirect dependencies.
`desktop-core`, `hyprland-core` and `niri-core` are internal composition presets;
select a complete desktop rather than a core alone. Aska refuses installed
competing packages or a different desktop marker; it does not migrate or remove
packages. See [Lucid conflicts](desktop-lucid.md) and [Niri ownership](desktop-niri.md).

Waybar and Lucid retain Chrome. Minimal Hyprland and both Niri profiles omit it;
add `--preset chrome` explicitly to any selection, including base alone.
Chrome owns `/etc/xdg/mimeapps.list` fallback defaults and preserves personal
preferences. Different existing system content requires review before mutation.
See [Chrome installation and updates](desktop-hyprland.md#install).

`packages/arch-base.txt` belongs to the separate live-ISO installation phase.
This installed-system runner uses `packages/bootstrap.txt` instead. Hardware
presets add the selected GPU stack; the runner does not choose a new kernel,
filesystems, or a network manager. NVIDIA selection refuses systems without the
standard `linux` package rather than installing another kernel as a dependency.
See [hardware selection](hardware.md) for compatibility, reboot, and validation.
For `game` or either GPU preset, [enable multilib first](gaming.md#enable-multilib-first).
The shared check refuses disabled/unreadable repository configuration before
account or package changes. Add `--preset game` alongside any desktop and the
intended GPU preset; it does not select either automatically. See the
[gaming guide](gaming.md) for the package bundle and per-game tool usage.
See [the Waybar desktop guide](desktop-hyprland.md) or
[the minimal Hyprland guide](desktop-minimal.md) or [the Niri guide](desktop-niri.md)
for the chosen setup. [Fresh Niri and Noctalia VM validation](../vm/docs/niri-validation.md)
covers native configuration checks, password login and locking, virtual audio,
consumed screen-sharing frames and cold boot for both profiles, alongside local
selection, seeding and recovery checks. Physical GPU and output behavior,
multiple monitors, full idle deadlines and suspend/resume remain unvalidated.
Historical VM checkpoints describe their recorded commits and package versions.
Development and secret-store presets are not implemented yet.

## Preview, then apply

For a local desktop, use a text console such as **Ctrl+Alt+F2**. The first
desktop apply refuses tty1 because starting greetd takes over that console.
Choose your username, then run:

```sh
cd /opt/aska-linux
./setup.sh --user alex --preset security --preset desktop-hyprland --plan
sudo ./setup.sh --user alex --preset security --preset desktop-hyprland --apply
```

Add `--preset hardware-amd` or `--preset hardware-nvidia` for the physical GPU.
Use `--preset vm` on QEMU/KVM; ordinary virtual graphics need neither vendor
preset. No SSH key or source address is required.
Apply finishes after verification, with no separate confirmation or timer.
Its last step starts the greeter, which takes over the display: a login screen
means verification passed. Switch back to the console that ran apply (for
example **Ctrl+Alt+F2**) to read the result.
Make a fresh local password login on another console or at the greeter and run
`sudo -k` then `sudo -v`. Keep the original console open until this succeeds.
After reboot, run `sudo ./setup.sh --verify`; it checks the saved selection.
The [fresh Arch lifecycle validation](../vm/docs/install-lifecycle-validation.md)
covers automatic completion, cold boot, completed rollback, optional confirmation,
real timer expiry, and failure recovery.

The following examples select **remote administration** and opt into timed
confirmation with `--require-confirmation`.

These examples are run on the **new target machine**, from a root console or
through a working administrative account. `192.168.122.1` is only the playground
host's address; replace it with the trusted SSH client's address on your network.
For an existing IPv4 SSH session, the first field of `SSH_CONNECTION` identifies
the source address seen by the target. Subnet masks and IPv6 SSH sources are not
supported by this first version.

```sh
cd /opt/aska-linux
./setup.sh --user alex --preset security --preset ssh --ssh-key /root/alex.pub \
  --ssh-from 192.168.122.1 --plan --require-confirmation
```

Preview does not request sudo, refresh package databases, create state files,
or change services. It lists installed/missing selected packages and proposed
account, SSH, and firewall actions. Without root, privileged password and
firewall-conflict checks are deferred to apply. A root preview checks those too.
Package dependencies and upgrade versions are resolved by pacman at apply time;
the preview does not claim to be an exact package transaction.

After reviewing the preview, run the same selections with `--apply` as root,
or use sudo when operating as an existing administrator:

```sh
./setup.sh --user alex --preset security --preset ssh --ssh-key /root/alex.pub \
  --ssh-from 192.168.122.1 --apply --require-confirmation
```

On a VM, add `--preset vm` to both commands. Apply uses a normal
`pacman -Syu --needed` transaction, retaining pacman's confirmation. If the
selected admin is new or has no usable password, apply prompts for that password
in the terminal. Noninteractive apply refuses that situation; create/set the
account password interactively first. Passwords have no command-line or config
option and are never written by Aska.

If that upgrade removes the running kernel's modules, apply stops before
changing accounts, SSH, sudo, or firewall policy. Reboot into the installed
kernel, reconnect through the original access method, then repeat preview and
apply. Installed package upgrades remain in place. This stop has no pending
access transaction to confirm; it is different from an apply that completed
and armed the confirmation timer below.

Apply backs up managed configuration before changing administrative access.
It configures sudo and, when SSH is selected, a valid admin key before
restricting SSH. The SSH preset disables root SSH. Ordinary apply verifies the
result, records the selected user and presets, locks the root password, and
retains the latest backup for manual rollback. Existing
unrelated sudo rules and group memberships are preserved; NOPASSWD grants for
the selected administrator cause verification to fail instead of silently
weakening the password requirement.

With `--require-confirmation`, apply arms a 10-minute rollback before changing
configuration and leaves the root password unchanged until `--confirm`.
The watchdog uses a fixed monotonic deadline relative to boot, so reloading
systemd units cannot extend the confirmation window. Perl, already required by
Git, supplies the same monotonic clock used by the timer. Suspend pauses that
clock; keep the machine awake during confirmation. Reboot discards the timer.

## Optional timed confirmation

This step is needed only when apply used `--require-confirmation`. The option
also works with ordinary `--plan`; it is not accepted with selection-only
`--json`/`--explain` reports or with confirm, verify, and rollback operations.

For local setup, use the fresh console login described above. For SSH setup,
from a separate client connection, log in using the selected admin and the
matching private SSH key. Disable connection multiplexing for this test so an
old connection cannot hide a broken new login. Run `sudo -v` with the admin
password, then confirm. The pending selection is reused:

```sh
sudo /opt/aska-linux/setup.sh --confirm
```

Passing the user, presets and SSH source explicitly also works; they must then
match the pending apply. `--ssh-key` is not needed for confirmation. Confirmation verifies the settings,
finishes the installation and cancels the timer. Manual rollback remains
available afterward. Both ordinary apply and confirmation use a resumable
completion step: an interruption after automatic rollback is retired leaves a
root-only receipt. Run `--confirm` again to finish, even
if no timer is active. New apply and rollback operations wait for that step to
finish. Errors before that boundary trigger immediate configuration recovery
during apply, or leave the timer available during optional confirmation.
The command is your explicit assertion that a fresh admin login and sudo worked;
it cannot prove possession of the private key by itself.

**Confirm before rebooting.** The watchdog is a transient systemd timer and
does not survive reboot. Once confirmed, reboot, reconnect, and verify:

```sh
sudo /opt/aska-linux/setup.sh --verify
```

The runner never reboots automatically. Verification checks selected packages,
sudo permissions, optional SSH restrictions/key permissions, enabled/active
services, and selected firewall/agent state. Independently review
`systemctl --failed` and test networking on the target hardware.

## Rollback and repeat runs

An apply failure after backup triggers immediate configuration recovery. With
timed confirmation, expiry also triggers recovery. To undo the pending setup
or the latest completed apply, use a root console or working admin session:

```sh
sudo /opt/aska-linux/setup.sh --rollback
```

Backups are root-only under `/var/lib/aska/backups`. Rollback selects a pending
transaction first, otherwise the completed transaction in `/var/lib/aska/last-apply`.
Completed rollback works after reboot and consumes that rollback target; it
does not walk backward through older installs. A failed pending apply leaves
the previous completed target available. State locking prevents concurrent
apply, completion, and recovery. Saved scripts and handlers run independently
of the source checkout; completed recovery requires their explicit `--manual`
argument, so a delayed watchdog cannot undo a completed install.

Recovery attempts all saved files and service states even if a firewall command
fails. If any restoration step fails, it reports incomplete recovery and retains
the rollback target; an immediate failure also leaves any active watchdog
available for its scheduled attempt. Repair the problem from a console and rerun
`--rollback`. A retained backup can be restored after reboot even though its
transient timer no longer exists. Do not assume that an incomplete recovery
restored the firewall just because SSH became accessible again.

Rollback covers managed SSH/sudo/UFW configuration, saved selection metadata,
and service state. Completed rollback retains the primary user's sudo rule
and managed identity because the root password is already locked. It does not
unlock root. Pending rollback restores the previous sudo configuration. When the
desktop is selected it also restores desktop system files, the previous default
boot target, and greetd/tty1 service states. It ends the graphical session during
recovery. Per-user desktop files seeded at login are retained. It does
not undo package upgrades, delete created accounts, remove added public keys,
revert account passwords or home permissions, or remove generated SSH host keys.
Those steps establish identities; retaining them avoids deleting access or data during recovery.

Reapplying presets is additive: installed packages are not reinstalled when
current, keys/rules are not duplicated, and unrelated packages are not removed.
Leaving a preset off a later command does not uninstall it or disable its service.
Normal apply finishes automatically; add `--require-confirmation` when a new
timed access check is wanted. Changing the managed administrator or an existing
nonempty firewall source requires a reviewed
migration. Adding `ssh` and its first source exception to a confirmed local-only
security setup is supported; repeat all desired presets and test a new SSH
login, confirming if timed mode was selected. Removing `ssh` does not disable an
existing server, and dropping its
managed firewall exception is refused rather than risking remote lockout.
Local-only security should be applied from a local console; a detected SSH
session is refused. This check is a safeguard, not proof of console access if
sudo or another wrapper strips the SSH environment.

Existing unmanaged UFW rules, enabled/active competing firewall services, masked
managed services, custom SSH Match blocks, and conflicting effective SSH options block application or
cause restoration. An earlier confirmed Aska VM firewall can be adopted when
its single source rule matches. Applying to an Omarchy installation is refused.
This is a fresh-Arch bootstrap, not a general configuration merger.

## Explaining a selection

Use the read-only report path to inspect composition without loading feature
modules or running platform/account preflight. It works from a development host:

```sh
./setup.sh --plan --explain --desktop niri-noctalia --preset game --preset hardware-amd
./setup.sh --plan --json --desktop lucid --preset hardware-amd > selection.json
./setup.sh --plan --json --check-installed --desktop lucid
./setup.sh --catalog --json > catalog.json
```

`--explain` prints every selected package's preset, manifest and source line.
Shared package names retain all origins and are installed once. Module entries
retain the presets that selected them. These origins do not assign individual
packages to module hooks: a preset can select both packages and several modules.

`--json` emits one schema-version-1 document with the original request, normalized
request, resolved presets/modules, package origins, manifests, diagnostics and
check statuses. Selection errors return exit status 1 with a valid JSON report;
successful reports return 0. Diagnostics have stable codes, a severity and a
message, plus related module/package/capability fields when applicable. Existing
module prerequisites/order, exclusive providers, complete desktop selection and
declared selected-package conflicts are checked together. Malformed input remains
an error and does not execute preset contents.

The diagnostic codes in schema version 1 are:

| Code | Meaning |
| --- | --- |
| `module_prerequisite`, `module_order` | A required module is missing or selected too late |
| `exclusive_capability`, `missing_capability` | A capability has competing providers or no required provider |
| `desktop_selection` | More than one complete desktop was resolved |
| `selected_package_conflict`, `installed_package_conflict` | A module rejects a selected or installed package |
| `installed_query_failed` | The requested installed inventory could not be read |
| `missing_admin` | The resolved selection lacks the mandatory admin module |
| `invalid_input` | Invalid CLI/preset/manifest/registration data stopped resolution |

The default report does not query pacman or prove the target can be configured.
`--check-installed` additionally reads `pacman -Q` once, reports installed versions
of selected packages, and checks the registry's installed-package conflicts.
A failed inventory query is reported as unavailable and returns 1. Neither path
refreshes databases, installs packages, takes a state lock, reads account keys,
or runs module preflight/install/configure hooks. Reports cannot be combined with
apply, verify, confirm or rollback. The ordinary `--plan` and apply preflight
continue to perform their existing machine-specific checks.

Package manifests still accept names only. Version compatibility, package-manager
dependency solving, platform, account, module preflight and runtime checks are
explicitly `not_checked` in this increment. Special install outputs such as Chrome
and the pinned Lucid package are not represented as official manifest packages;
their owning modules remain visible in the report.

The static Module Atlas consumes these exact CLI documents. Its capability
checkboxes use the displayed order; importing `selection.json` preserves any
custom CLI order and any installed-package diagnostics. To refresh the complete
browser data from the current checkout, run the developer-only Python exporter:

```sh
python scripts/export-plan-atlas.py --output /tmp/plan-atlas.json
```

The exporter invokes the actual report CLI for every exposed desktop/capability
combination and stores repeated records once. It includes deliberate conflict
examples and source snapshots. It does not implement a second resolver. The
catalog command exports preset, module, package-origin and desktop definitions
without feature-module execution. Neither export is a package version lock.

## Extending presets

Files under `presets/` are validated data, never shell programs. For example,
`presets/security.preset` contains:

```text
requires base
packages security.txt
step firewall
```

Manifest paths are relative to `packages/`. Manifests accept package names,
blank lines, and `#` comments. The resolver rejects traversal, invalid names,
unknown steps, symlinked files, and dependency cycles. Each `step` selects a
module registered in `scripts/lib/modules.sh`; defining a preset does not allow
arbitrary shell execution. Add a `# Description: ...` comment for the description
shown by `--help` and `--list-presets`.

Desktop presets can also declare `desktop NAME`, repeated `desktop-alias NAME`
entries, and `desktop-default yes` on exactly one desktop. These declarations
register selection names without executing module code. `--list-desktops` reads
that registry. See [desktop registration](modules.md#registering-a-desktop).

`setup.sh` delegates the workflow to `scripts/lib/runner.sh`. Feature modules in
`scripts/modules/` own descriptions, checks, special installation, backups,
configuration and verification. The runner executes each phase across the
selected modules, preserving installation before the access watchdog and backup
before configuration. See [the module contract and extension example](modules.md)
for registration, shared context and standalone recovery requirements.

## Validation

[Installed CLI package validation](../vm/docs/cli-package-validation.md) covers
fresh base-only and Lucid installations without a checkout, CLI version upgrades,
graphical login/keyring, cold boot and pending/completed/historical rollback.

Run nonprivileged resolver/CLI tests with:

```sh
python -m unittest discover -s tests -v
```

On 11 November 2026 the playground verified non-root preview, unchanged managed
file hashes/service state after root preview, disposable fresh-account creation
and cleanup, apply, explicit rollback restoring all saved hashes/service states,
automatic restoration after a controlled failure,
reapplication, a fresh primary-user SSH/sudo confirmation, and successful verification
after reboot. One public key and one UFW user rule remained, with no pending
rollback or failed systemd units. These are VM integration tests; an independent
physical-machine installation remains untested.

Local evidence is excluded from Git in `.local/bootstrap-*.txt`.

The [14 November checkpoint and repeatable validation procedure](../vm/docs/bootstrap-validation.md)
cover the independent clean-image test, real timer expiry, kernel upgrades,
failure recovery, conflict refusal, and the expanded automated regression suite.

## Migrating from the removed accounts preset

The fixed-role `accounts` preset and its role-key options have been removed.
Use the same previously confirmed primary user with `--user NAME`, and select
`ssh` alongside your other desired presets. A new apply replaces the managed SSH
allowlist with that primary user only. The preview reports this policy change.
Test a fresh primary-user SSH connection and sudo; if you selected timed mode,
confirm before its deadline. Completion retires the old accounts marker;
rollback restores the old
SSH policy and leaves that marker intact.

Existing extra users, homes, passwords, groups, keys, and unrelated sudo rules
are preserved. The bootstrap neither deletes them nor enforces a global limit
on user/admin counts. Future users are managed manually. SSH is now opt-in.
Older remote commands need `--preset ssh`; the legacy
`scripts/setup-security.sh` wrapper still selects both security and SSH.
Do not omit `ssh` as a way to remove access.

See [maintenance and recovery](maintenance-recovery.md) for day-to-day operation
and [the basic desktop checkpoint](../vm/docs/basic-validation.md) for fresh-install evidence.
