# Install and maintain the Aska CLI

Aska's `aska-cli` package supplies the `aska` command and all setup resources.
Use a booted x86-64 Arch installation with systemd, a working network, a correct
clock, and access to a root console. The live installer and Arch derivatives
are unsupported; setup also refuses to reconfigure an Omarchy installation.
Disk partitioning, boot installation and hardware qualification are separate.

## Install a package

Each version tag publishes a GitHub release holding the package, a copy under
the stable name `aska-cli-x86_64.pkg.tar.zst`, and `SHA256SUMS`:

```sh
base=https://github.com/Luckmorecat/aska-linux/releases/latest/download
curl -fLO "$base/aska-cli-x86_64.pkg.tar.zst" -fLO "$base/SHA256SUMS"
sha256sum --check --ignore-missing SHA256SUMS
```

While the repository is private, download with an authenticated GitHub CLI:
`gh release download --repo Luckmorecat/aska-linux --pattern 'aska-cli-*' --pattern SHA256SUMS`.
Replace `latest/download` with `download/v0.2.0` to pin a release.

The checksum detects a corrupted or truncated download. It comes from the same
place as the package, so it does not authenticate it: the trust is in HTTPS and
the GitHub repository. There is no pacman repository or distribution signing
key yet. Release packages are built by `.github/workflows/release.yml`; their
source commit is recorded in `/usr/share/doc/aska-cli/build-info.json`.

From a root console, perform a full Arch upgrade with `pacman -Syu`; reboot if
needed so the running kernel has its installed modules. Then install the
downloaded package:

```sh
pacman -U ./aska-cli-x86_64.pkg.tar.zst
aska --version
aska --help
```

Package installation supplies code, resources and CLI dependencies. It does not
create the primary user, configure a desktop/firewall, enable feature services,
or select graphics drivers. No checkout or local build is required. Setup still
fetches selected applications over the network, including verified Chrome and
the pinned Lucid source when those features are selected.

## Preview and apply

At a root console, explicitly choose a regular primary user. For example:

```sh
aska setup --user alex --desktop lucid --preset security --plan
aska setup --user alex --desktop lucid --preset security --apply
```

Keep the console open until a fresh login works. Package installation and new
account password prompts are interactive. Normal apply completes after its
checks pass and locks root's password. Log in afresh as `alex`, run `sudo -k`
and `sudo -v` to check password-required administration, then reboot and verify:

```sh
sudo reboot
# After logging back in:
sudo aska verify
```

`aska verify` is an alias for `aska setup --verify`. Apply records the user,
presets and SSH source under `/var/lib/aska`. When `--desktop`, `--preset` and
`--ssh-from` are all omitted, verify, confirm, plan and apply reuse the record
of an unfinished apply, otherwise of the latest completed one, and print what
they reused. The record is root-only, so use sudo; without it the command asks
for sudo instead of previewing a default. Naming any of those options uses
exactly the given selection instead. `--user` may be repeated but must match
the saved user. The record is the latest apply's selection, not everything
ever installed. Selection reports (`--json`, `--explain`) never read it.

With an explicit selection and no `--user`, a regular user's invocation
defaults to that user and sudo to its invoking user. Root must supply `--user`
(or the compatibility alias `--admin`). Update discovers installed components
without setup selections.

Use `--preset base` for a setup without a desktop. Add `vm` only for a VM;
choose `gpu` (part of `recommended`) or `hardware-amd`/`hardware-nvidia` for relevant physical hardware.
The `game`, `hardware-amd` and `hardware-nvidia` presets require multilib preparation as described in the
source bootstrap guide. Optional `ssh` requires a public key; `security` with
`ssh` also requires `--ssh-from IPV4`.

## Optional timed access confirmation

For a ten-minute watchdog, add `--require-confirmation` to apply:

```sh
aska setup --user alex --desktop lucid --preset security --apply --require-confirmation
```

Before the deadline and before rebooting, perform a NEW password login as alex
and check `sudo -k` then `sudo -v`. Confirm; the pending selection is reused:

```sh
sudo aska setup --confirm
```

Only this optional mode waits for access confirmation. If SSH was selected,
also test a new SSH login first. The transient watchdog
does not survive reboot; its saved recovery artifact does.

## Reports and recovery

```sh
aska setup --list-desktops
aska setup --list-presets
aska setup --desktop lucid --plan --json
aska setup --catalog --json
sudo aska setup --rollback
```

Help, version, discovery and selection reports make no host changes. Reports
retain schema version 1 and do not load feature modules. `--explain` gives a text
selection report; `--check-installed` adds read-only package inventory checks.
Ordinary `aska setup` remains preview-only. Apply, confirm, verify and rollback
require root/sudo.

Rollback restores captured configuration and service state for the pending or
latest completed apply, including after reboot. Completed-install rollback
retains the primary user's sudo access because root is locked. It does not undo
package upgrades, account creation, password changes or personal data. Failed
configuration also attempts recovery automatically. Keep complete backup
directories in `/var/lib/aska/backups`; saved `rollback.sh` scripts are standalone
and older pending artifacts remain executable without the original checkout.
If completion was interrupted, run `sudo aska setup --confirm` first.

## CLI versions and upgrades

`VERSION` is the CLI's MAJOR.MINOR.PATCH release; `aska --version` reports it.
`pacman -Q aska-cli` also reports the package revision (for example `0.2.0-1`).
Bump the CLI release when shipped behavior/resources change and bump the package
revision for packaging-only corrections. Build metadata and per-source hashes
are installed at `/usr/share/doc/aska-cli/build-info.json`, including the source
commit and whether the source checkout was dirty when the snapshot was made.

Install a newer trusted artifact with `sudo pacman -U /path/to/new-package`.
Finish or roll back any in-progress setup before upgrading. Installing the CLI
replaces package-owned code/resources without applying configuration or changing
personal files. Then use `sudo aska update` to refresh supported installed
components and narrowly managed session/helper copies. Broader template changes
still need a reviewed setup reapply. A future signed pacman repository could
deliver CLI artifacts through the system upgrade; none is published today.

To publish a release, a maintainer bumps `VERSION`, merges, and pushes the tag
`vMAJOR.MINOR.PATCH` (or `vMAJOR.MINOR.PATCH-N` for packaging revision N). The
workflow refuses a tag that does not match `VERSION`.

## Update installed components

```sh
aska update --plan
aska update --plan --json
sudo aska update
```

The plan is local, read-only and available without sudo. It reports installed
components, the bundled Lucid target, managed-helper/profile eligibility and
foreign packages without a provider. It does not fetch Google targets, refresh
pacman's databases, create update state or change profiles. Private setup state
and other users' profiles can be reported as unknown; root apply checks them.
A plan is not a claim that every package is current.

Apply requires an interactive terminal. It takes the shared Aska operation lock,
refuses unfinished setup and an existing pacman lock, authenticates needed
sources and checks profile/helper conflicts and available space before package
changes. It performs one full `pacman -Syu` with normal confirmation, then updates
only installed supported optional packages. It does not select presets, add an
absent Chrome/Lucid, reapply account/firewall policy, log users out or reboot.

| Component | Update source and limit |
| --- | --- |
| Repository packages | Full pacman system upgrade using configured repositories |
| Installed `google-chrome` | Google stable metadata, pinned signing key, freshness and SHA256 checks; compatible non-Aska packages can be adopted |
| Installed `aska-lucid` | Reviewed target in this CLI bundle: currently v1.21, package `1.21-2`; no arbitrary upstream installer |
| `aska-cli` and future Lucid targets | Download a newer release package and install it with `pacman -U`; there is no pacman repository |
| Other foreign/local packages | Listed without an Aska update provider; maintain them separately |

Current/newer Chrome skips its payload and build; current Lucid skips its source
and build. Neither is silently downgraded. A Lucid runtime newer than the bundle
requires a matching/newer trusted CLI. Package revision and runtime content are
part of the Lucid identity. An update uses a frozen trusted bundle throughout;
if pacman replaces the CLI, rerun afterward to use its newer reviewed targets.
The standalone installers still support initial installation.

Managed Lucid profiles migrate as their owners, preserving settings, pins,
themes, wallpaper references and safe personal data. Modified managed code,
unsafe paths and unsupported origins block replacement with path-specific
conflicts. If Lucid or an affected application is running, package installation
can finish with profile activation explicitly deferred. Close those applications,
log out and log in to activate the profile before the desktop starts. Each eligible
account is handled separately; one user's result does not imply another's success.

Root can read `/var/lib/aska/updates/latest.json` and the retained per-run JSON
records for package, helper and per-user outcomes. Each user's migration journal
is `~/.config/.aska-lucid-state/journal.json`; private transaction directories
there retain runtime/support backups. The global record describes that run and
does not change when a later login completes activation. A new plan or repeat
update inspects the current profile state.

On failure, preserve the named conflicting file and review its origin. Restore
only an understood managed file from its known original or trusted baseline;
do not forge a marker, delete the journal or overwrite personal code to bypass
admission. After resolving the conflict, rerun `sudo aska update`. Interrupted
profile activation recovers forward with its matching trusted bundle, after
affected applications stop. Retain journals/backups for diagnosis; there is no
automatic package rollback. See [maintenance and recovery](maintenance-recovery.md).
Relaunch Chrome and reboot when system changes require it.

## Build and inspect locally

As an unprivileged maintainer with Arch packaging tools and Python:

```sh
python scripts/package-cli.py prepare .local/cli-build
cd .local/cli-build
makepkg --cleanbuild --clean
pacman -Qip aska-cli-0.2.0-1-x86_64.pkg.tar.zst
pacman -Qlp aska-cli-0.2.0-1-x86_64.pkg.tar.zst
sha256sum aska-cli-0.2.0-1-x86_64.pkg.tar.zst
```

Use an empty build directory for each preparation; `--pkgrel N` selects the
packaging revision. The helper snapshots an explicit set of code/resource types,
validates the catalog, rejects source symlinks, records source hashes and emits
a checksummed local archive plus PKGBUILD. `makepkg` verifies that archive;
staging checks its individual source hashes again. Private files, `.local/`,
tests, VM disks and development exporters are excluded from the runtime.

The package installs code under `/usr/lib/aska`, data under
`/usr/share/aska/cli`, and relative package-owned links connecting the existing
resource layout. The launcher derives this layout only from its own executable
location, never an environment override or caller-directory lookup. Setup keeps
its managed `/usr/local/bin` session launchers and `/usr/local/lib/aska` helper.
The separate `aska-lucid` package retains `/usr/share/aska/lucid`.

Checkout entry points remain supported: `./setup.sh`, `./aska setup`, and
`scripts/setup-security.sh` with their existing options. The special-package
maintenance scripts remain available in the checkout and at
`/usr/lib/aska/scripts/install-google-chrome.sh` and `install-lucid.sh` after
installation; they remain usable independently, including to install an absent application.
Routine maintenance of installed components uses `sudo aska update`.
