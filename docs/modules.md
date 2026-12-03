# Setup modules

Presets remain data: `requires` composes presets, `packages` selects manifests,
and `step` selects an allowed module. The registry in `scripts/lib/modules.sh`
maps each module ID to a file under `scripts/modules/` and explicitly lists its
implemented phases. Parsing a preset validates IDs without loading module code.
After all presets resolve, the runner loads the selected files and verifies
their declared hooks. Dependency order and deduplication come from the preset
resolver; the module registry rejects missing or late implementation prerequisites
without reordering them. Filenames do not determine execution order.

## Entry point and phase order

`setup.sh` enables strict Bash error handling, locates the checkout, and calls
`setup_main` from `scripts/lib/runner.sh`. The runner owns CLI parsing and the
workflow; `bootstrap.sh` supplies shared host eligibility and verification,
`presets.sh` resolves data, `desktops.sh` discovers desktop names/aliases/defaults,
and `transaction.sh` owns recovery. `plan.sh` renders selection reports and
`diagnostics.sh` collects the existing validation results for those reports. The runner accepts `--desktop NAME` and calls
the generic resolver; it contains no desktop names or variant replacement rules.

The apply sequence is: resolve/load selected modules → preflight options →
platform check → preflight unprivileged → preflight account → plan output →
privileged preflight → state lock → privileged preflight → official packages →
module install → privileged preflight → all module backups → watchdog → all
module configuration → package/module verification → activation. Privileged checks repeat
because installation can introduce new conflicts. The locked check also protects
the mutation boundary. Confirmation verifies before locking the root password.

Default and explicit plans stop after read-only checks and descriptions. Root
plans also perform privileged checks. They never acquire the state lock, create
state, install packages, or run backup/configuration hooks. Rollback bypasses
preset/account validation and executes the previously saved recovery artifact.

## Hook contract

Name hooks `module_<id>_<phase>`, replacing hyphens in IDs with underscores.
Keep module files limited to function definitions and loading pure support
libraries that only define functions. Loading a module or its libraries must
have no system effects. Namespace private helpers with the same prefix and declare
temporary variables `local`. List only implemented phases in the registry;
an undeclared phase is deliberately absent, while a declared missing function
is an error.

| Phase | Contract |
| --- | --- |
| `plan` | Print intended changes; perform only read-only queries |
| `preflight options` | Validate the selected feature's CLI options without querying system state |
| `preflight unprivileged` | Check machine prerequisites, before account discovery, without requiring root or changing state |
| `preflight account` | Discover account/key context read-only, after machine checks and before plan output |
| `preflight privileged` | Check privileged conflicts; remain read-only and tolerate repeated calls before/after installation |
| `install` | Install special packages after the combined official package transaction, before the rollback watchdog |
| `backup` | Capture managed configuration and service state in the current transaction before any module configures the system |
| `configure` | Apply the selected feature's configuration after backups and watchdog setup |
| `verify` | Check the resulting state without modifying it |
| `activate` | Start what would interrupt the console running apply, after verification and still inside the transaction; a failure rolls back |

Run phases through `modules_run`, directly under `set -euo pipefail`. Do not
wrap phase dispatch in `if`, `!`, `&&` or `||`: Bash would suppress `errexit`
inside called hooks. A failed command must stop the phase and reach the runner's
failure/recovery handling. Use explicit checks only for expected probe failures.

## Shared context

The runner provides `project_dir`, `mode`, `admin_user`, `admin_home`,
`admin_exists`, `key_file`, `public_key`, `ssh_source`, `state`, and
`transaction`. The admin module produces `admin_home` and `admin_exists` in
`preflight account`; selected SSH then produces `public_key`. Account context
is available after this scope. Earlier `options` and `unprivileged` scopes must
not depend on it. Keeping machine checks separate ensures NVIDIA's kernel guard
runs before account inspection regardless of requested preset order.
`transaction` is valid during backup/configuration and transaction verification.
Other verification may run without a pending transaction.

The registry also loads `module_unit_report UNIT enabled|active [systemctl
options]` from `scripts/lib/unit-status.sh`. Use it in `verify` instead of a
bare `systemctl is-enabled` or `is-active`: it prints `UNIT: state`, so the
report says which unit each line is about, and stops with the unit's name when
the check fails.

Read selections through `steps`, `selected_presets`, `packages`, and `has_step`.
Modules must not change the selection arrays or registry while phases execute.
Use `die` for explicit errors and `save_file` for backed-up paths relative to
`/`. Backups describe the state before configuration; package changes are outside
configuration rollback. The runner owns locks, the watchdog, confirmation, and
the standalone saved rollback script.

## Feature ownership and dependencies

The data-only `module_exclusive` registry declares capabilities with one allowed
provider. `modules_validate_selection` checks the complete resolved selection
before loading feature code or checking the platform. `hyprland-core` and
`niri-core` provide `desktop-compositor`; `hyprland`, `waybar`, `lucid`, `niri`
and `noctalia` provide `desktop-shell`. Exactly one provider of each capability
is required for a desktop selection.
`module_requires` declares shared implementation and context dependencies: SSH
and desktop need admin first. Each compositor needs desktop; its profiles also
need that compositor first (Lucid uses admin context and requires Bluetooth
before its adapter-free startup workaround). A prerequisite must be
selected earlier in resolved order. Niri providers never load Hyprland code.
The separate
`module_package_conflicts` registry lists packages rejected during read-only
preflight and verification; shared backend dependencies are excluded. Package
checks repeat after installation and under the state lock. The Lucid package
also declares its competing tools in pacman `conflicts`. Aska does not uninstall
packages to resolve a conflict.

`desktop-core` composes base, the compositor-neutral `desktop`, `bluetooth` and `keyring`
modules and `packages/presets/desktop-common.txt` (password login, terminal, audio,
fonts and shared tools). `desktop` owns greetd, graphical administrator identity, boot/login
recovery and `/usr/local/lib/aska/session.sh`. `bluetooth` selects BlueZ and
`bluetoothctl` through `packages/presets/bluetooth.txt`; it owns the masked-service
check, enablement, service-state backup and verification. Verification requires
an active service only when `/sys/class/bluetooth` exists, matching BlueZ's
startup condition, and rejects a failed service even if that path is absent.
Desktop shells own their Bluetooth interfaces; Lucid retains
`bluez-obex` for file transfers. Compositor modules own their
launcher, configuration, version requirements and portal backend packages/config.

`keyring` selects GNOME Keyring and libsecret, manages optional greetd/password
PAM hooks and global enablement of the packaged user socket, and installs
`aska-keyring-check` for availability checks inside the logged-in user's session.
Its backup captures PAM/helper files and previous global socket enablement;
a saved recovery handler restores enablement without depending on the checkout.
Personal keyrings and existing user services are not modified by setup or
rollback. See [credential storage](keyring.md) for adoption and recovery limits.

The selected shell owns its overlay, desktop selection
marker and startup. All files/services are backed up before either configures
the system; the shell enables greetd only after its overlay is ready, and the
desktop core's `activate` hook starts it once the whole selection has verified,
because greetd takes over the display. Verification during apply therefore
checks that greetd is enabled; `--verify` and `--confirm` also require it active. Lucid's
special package build runs in `install`, before the access watchdog. Its private
runtime is seeded as the logging-in user, preserving existing personal files.
Each compositor launcher uses the shared seeding library to copy missing starter
files and run an optional managed `/etc/aska/session-before-start` executable.
It then executes `start-hyprland` or `niri-session` for the selected compositor.
An installed hook must succeed before the compositor starts. Lucid owns its
hook, launcher, Bluetooth module-load file and greetd dependency, including
their source validation, managed-path checks, backup and verification. It loads
the Bluetooth core and explicitly starts BlueZ after the shared module has
enabled it, so device queries finish even without an adapter. Lucid also verifies
that BlueZ is active in that case.
Each desktop owner declares its complete required source inputs and checks
enumeration before package mutation. Backup, configuration and verification
repeat those checks; missing or incomplete starter trees never count as an
empty successful resource set.

Admin owns the primary user's identity, password and sudo policy. All existing
presets require `base`, so admin discovery/configuration precedes dependent
features. The mandatory admin module rejects SSH options when SSH is unselected,
without loading SSH code or inspecting SSH files. Selected SSH owns key handling,
SSH policy and its requirement that a source address also selects the firewall.
Firewall owns the required source address when combined with SSH and the rules
for adopting or changing prior firewall state. These checks use selected module
IDs; alphabetical loading order has no meaning.

Before enabling SSH, its configure hook explicitly calls `module_admin_verify`
and its own access verifier. This preserves the requirement that local password
and sudo access work before SSH policy is activated. Desktop owns login/display
configuration. The `chrome` module owns browser installation and starter MIME
defaults in `/etc/xdg/mimeapps.list`. Its preset requires only base; Waybar and
Lucid retain their direct inclusion, and all other profiles can add it explicitly.
It loads `scripts/lib/config-files.sh` independently and needs no desktop source
tree or session. Personal MIME files remain untouched. Guest integration and
each GPU choice own their machine checks and descriptions; the runner verifies
selected official packages.

The package-only `game` preset selects Steam and game tools independently of
the desktop and GPU. It shares the internal `multilib` module with both GPU
presets, which own their matching 64/32-bit libraries. That module checks the
effective pacman repository list in unprivileged/privileged preflight and
verification. It owns no configuration, backup or installation phase; repository
preparation remains an explicit prerequisite before the official package
transaction. Selecting multiple consumers deduplicates the check's module step.

The independent `docker` preset selects Docker Engine, Compose and Buildx. Its
module enables Docker and containerd, rejects masked units, and verifies the
local daemon and CLI plugins without running containers. The shared recovery
restores the Docker socket, Docker service, and containerd in that order.
It grants no Docker group membership and owns no daemon or
workload configuration. See [Docker](docker.md) for access and UFW behavior.

The independent `swap-zram` and `swap-file` presets add compressed RAM swap
and a RAM-sized swap file activated by an Aska-owned swap unit. `hibernate`
requires `swap-file` first and reuses its path and offset helpers. Their
recovery handlers remove only what the rolled-back apply created, stop swap
only when free RAM can absorb it, and strip only the exact boot-entry tokens
they added instead of restoring whole shared files. See [swap](swap.md) and
[the boot configuration ADR](adr/0001-hibernate-edits-boot-configuration.md).

The independent `apparmor` preset selects the `apparmor` package. Its module
enables `apparmor.service` and, when AppArmor is not active in the running
kernel, appends one `lsm=` token to the systemd-boot entries for this root.
The token is built from `/sys/kernel/security/lsm`. Entries with any other `lsm=`,
`security=` or `apparmor=` parameters, generated entries, unified kernel
images and other boot loaders are refused in privileged preflight. It shares
`scripts/lib/boot-entries.sh` with `hibernate`; its recovery handler strips
only the token it recorded. See [AppArmor](apparmor.md) and
[the second boot configuration ADR](adr/0002-apparmor-edits-boot-entries.md).

The independent `upkeep` preset selects `pacman-contrib`, `man-db`, `less`,
`bash-completion`, `unzip`, `7zip` and `fwupd`. Its module enables `fstrim.timer`, `paccache.timer`,
`systemd-oomd` and, unless another time daemon is installed or running,
`systemd-timesyncd`. It owns the journald drop-in
`/etc/systemd/journald.conf.d/50-aska-upkeep.conf` and refuses a different
existing file at that path. It does not restart journald. Backup saves each
unit it enables; the oomd service is saved before its socket, because disabling
the service also disables the socket. Recovery removes the drop-in only when
that apply created it. Upkeep owns no pacman, microcode, initramfs or boot
configuration.

The independent `microcode` preset has no manifest, because the package
depends on the CPU. Its module's `install` phase installs `intel-ucode` or
`amd-ucode` after the official package transaction and relies on the
mkinitcpio pacman hook to rebuild the initramfs. In a virtual machine or on an
unknown vendor it does nothing. It never edits `mkinitcpio.conf` or boot loader
entries; when it cannot find the `microcode` hook it warns instead of failing.
It has no backup phase, because rollback does not remove packages.

The independent `gpu` preset works the same way. Its module reads the display
devices under `/sys/bus/pci/devices`, chooses the AMD, Intel or NVIDIA package
set, and installs the missing packages in the `install` phase. It adds the
32-bit libraries only when `[multilib]` is already enabled, and it writes no
driver, initramfs or boot configuration. See [hardware](hardware.md#automatic-choice).

`recommended` is a bundle preset: only `requires security`, `requires upkeep`,
`requires microcode` and `requires gpu`. Swap stays a separate choice, because `swap-zram`
refuses the zram configuration the Arch installer writes by default. It has no module of its own. See
[upkeep and microcode](upkeep.md).

## Saved recovery

A module's backup hook calls `save_file` and `save_service` for managed resources.
`save_unit UNIT start` also accepts sockets and timers and preserves an already active
daemon when its configuration does not need reloading. Backup requires a
loaded unit with readable, restorable enablement and activity.
Desktop also saves the default boot target. All selected backup hooks finish
before the watchdog is armed or any configuration hook runs.

For the concrete firewall and desktop recovery needs, `save_recovery PHASE
FUNCTION` captures a namespaced function into the protected transaction directory.
The phases are `before-files` (before restoring configuration), `after-files`
(after configuration, before services), and `before-service` (after restoring
that service's enablement, before its activity).
Handlers run in registration order, derived from selected module order. Each
receives the transaction path as `$1`; `before-service` also receives the service
name as `$2` and must ignore unrelated services. `after-files` receives the
recovery mode (`pending` or `completed`) as `$2` and the state directory as `$3`.
The admin handler uses it to retain password-protected sudo after completed
rollback, when root is locked. Its sudo rule and managed identity are listed
in `retain-on-rollback` so completed recovery does not remove them first.

Captured handlers must be self-contained: use only arguments, saved transaction
files, and installed system commands. They cannot call helpers from the checkout
or rely on the apply process's globals. A handler must attempt each of its own
restoration steps, accumulate failures, and return nonzero if any fail. The
recovery engine runs each saved handler in a separate Bash process, continues
with other handlers/files/services after failure, and retains the rollback target if
anything failed. Keep the whole backup directory when transporting a recovery
artifact: `rollback.sh`, saved files, metadata and captured `recovery/` scripts.
No live module file or source checkout is needed to execute it.

Existing saved rollback scripts remain directly executable; the runner does not
rewrite them. Feature confirmation metadata is declared in `module_state_files`
in the registry. Firewall retains `ssh-source`; the runner copies it from the
matching transaction after verification, automatically on normal apply or after
explicit confirmation in timed mode. Its previous values are backed up with
the runner's `admin`, `presets`, and legacy `accounts` metadata. This also
works for pending transactions created before modules existed. Confirmation
prepares all retained metadata before atomically renaming `pending` to a
`confirming` receipt under the state lock. That rename fences historical
rollback scripts before root can be locked. Afterward, errors retain the receipt
and verified sudo configuration; a matching confirmation retry verifies again
and finishes publication, timer cancellation and root locking. An absent or
inactive timer is acceptable on that retry. New apply operations remain blocked
until the receipt is cleared; pending rollback is never recreated.

New transactions record `confirmation-mode` as `automatic` or `timed`; only
timed mode arms the watchdog. Completion publishes `last-apply` atomically
before removing the receipt. `--rollback` prioritizes pending setup, otherwise
uses that completed target. Saved scripts require `--manual` and a matching
`last-apply` to undo a completed install; timer invocations can restore only
pending setup. Completed rollback clears its target after successful recovery.
Older saved scripts retain their original pending-only behavior and are not
advertised as completed rollback targets.


## Adding a capability

For an ordinary application, edit the selected package manifest. Add a preset
when users need a separate selection or bundle. Add a module when configuration,
checks, special installation, or recovery require executable behavior.

A small example that manages `/etc/aska-example.conf` needs no runner edits:

1. Add `config/example.conf` and `scripts/modules/example.sh`:

   ```bash
   module_example_plan() {
     printf '  - Install the example configuration.\n'
   }
   module_example_backup() { save_file etc/aska-example.conf; }
   module_example_configure() {
     install -m 0644 "$project_dir/config/example.conf" /etc/aska-example.conf
   }
   module_example_verify() {
     cmp -s "$project_dir/config/example.conf" /etc/aska-example.conf
   }
   ```

2. Add `example` to the `module_files` and `module_phases` declarations in
   `scripts/lib/modules.sh`:

   ```bash
   # In module_files:
   [example]=example.sh
   # In module_phases:
   [example]='plan backup configure verify'
   ```

   If its implementation uses another module's helpers or produced context,
   declare that prerequisite in `module_requires` and select it earlier through
   the preset's dependencies.

3. Add `presets/example.preset`:

   ```text
   # Description: Base plus example configuration
   requires base
   step example
   ```

4. Test `./setup.sh --preset example --plan` in an eligible test environment,
   then exercise apply/verification/rollback in a disposable VM. Add preflight
   checks for any feature-specific conflicts and tests for its failure behavior.

The first `# Description: ...` comment supplies each preset's description in
`--help` and `--list-presets`. Listing reads these comments as literal text and
never loads feature code. Presets without a description still list by name.
Package manifests may be shared by presets; module IDs need not match preset
names (`desktop-hyprland` composes `desktop`, `hyprland-core`, `chrome` and `waybar` for the
`hyprland-waybar` desktop). A new registered module is inactive until a selected
preset includes its `step`.

## Implementing a compositor or profile

A compositor declares `desktop-compositor` and depends on `desktop`. Its
`module_<id>_launcher` returns a safe absolute `/usr/local/bin/` launcher;
greetd resolves the selected provider without hard-coded compositor names.
Its `sources` hook checks the required launcher with
`module_config_require_source`, then enumerates its `config/<id>/` tree with
`module_config_source_files` and every mandatory relative filename.
The shared `module_desktop_compositor_{files,backup,configure,verify}` helpers
map this tree into `/etc/aska/desktop`, and include the launcher in backup and
content/mode verification. Privileged preflight checks the complete managed set
with `module_config_check_files`. See `niri-core.sh` or `hyprland-core.sh`.

A profile provides `desktop-shell`, depends on its compositor, enumerates its
`config/<provider>-desktop/` overlay, and calls the shared
`module_desktop_shell_{preflight,backup,configure,verify}` helpers. Configure
writes the overlay and `/etc/aska/desktop-shell` before enabling greetd. Any
additional resources must be ready first and join every lifecycle phase.
Existing marker IDs remain `hyprland`, `waybar`, `lucid`; new IDs are `niri`
and `noctalia`. A different installed marker is refused without migration.
The `desktop-shell` capability also identifies minimal profiles that have no bar
or launcher: it denotes the complete session's service ownership.

`aska-niri` seeds missing files, requires hook success, then executes
`niri-session`. Niri's `aska-shell.kdl` overlay starts either session-bound
minimal services or native Noctalia after the compositor is ready. The Noctalia
profile contains no competing authentication/idle user services. Noctalia's
TOML starter enables its authentication and idle behavior explicitly, following
v5.5.0; it shares neither Lucid's runtime nor its onboarding hook.

## Registering a desktop

A desktop is a complete selectable preset. Its modules implement the behavior;
its preset registers the name and aliases used by the CLI. For example:

```text
# Description: Hyprland with an example shell
desktop example
desktop-alias example-ui
requires hyprland-core
packages presets/example-desktop.txt
step example-shell
```

Register `example-shell` in `module_files` and `module_phases` as for any other
module, and declare `module_exclusive[example-shell]=desktop-shell`. The preset
must resolve to a module providing that capability. Implement its required
configuration and recovery hooks. This is enough to make `--desktop example`
and `--desktop example-ui` select the new variant without runner changes.

`desktop-default yes` marks the default desktop. Exactly one registration must
have it; change that metadata to change the default. `default` is a reserved
alias that always resolves to that registration. Canonical names and aliases
must be unique, use lowercase names with digits/hyphens, and cannot be `default`.
Multiple aliases use repeated `desktop-alias` lines.

`--help` and `--list-desktops` discover registrations using only preset data.
Malformed registrations, duplicate names/aliases/defaults and symlinked preset
files are rejected. Module files remain unloaded during discovery. The selector
normalizes aliases to one preset and replaces directly requested desktop presets
in place, preserving the order of other selections. Preset dependencies remain
explicit: a dependency on an incompatible desktop is rejected by capability
validation rather than rewritten. Selecting two registered desktops is rejected
even when both reuse the same shell module; compose a shared core when defining
a variant instead of depending on another complete desktop. Without a selector,
explicit presets retain their existing meaning; with no presets, the registered
default is selected.

## Selection reports and origins

`load_packages MANIFEST [PRESET]` retains every parsed package occurrence in
parallel origin arrays (preset, manifest and physical line number), including
shared manifests and repeated names. The existing `packages` array remains the
deduplicated pacman target list. Modules retain their selecting presets too.
Standalone installer manifest loads have an empty preset origin.

Selection validators call `selection_diagnostic` with stable codes. Ordinary
setup keeps the existing fail-fast behavior; the report path enables collection
and renders all declared conflicts. Selected-package conflict checks are shared
by selection validation and module preflight. Installed checks in reports are
opt-in, read-only inventory checks; they do not replace repeated privileged
preflight or module verification. See [report usage and schema](bootstrap.md#explaining-a-selection).

## Installed CLI bundle

`aska setup` dispatches to the same `setup_main` as checkout `setup.sh`;
`aska verify` supplies `--verify` to that runner. Feature logic stays here in
modules. The package preserves the runtime tree under `/usr/lib/aska` and links
its `config`, `packages` and `presets` directories to package-owned data under
`/usr/share/aska/cli`. Existing session destinations and saved recovery scripts
remain unchanged. JSON source paths stay logical repository-relative paths.

The packaging helper enumerates runtime resource types and checks the catalog
against the bundle inventory. Include new resource types in
`scripts/package-cli.py`; declare required special-installer inputs in the
module source checks so a broken bundle fails before package/policy changes.
See [building and inspecting the CLI package](cli.md#build-and-inspect-locally).
