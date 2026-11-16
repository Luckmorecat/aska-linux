# Install and maintain the Aska CLI

Aska's `aska-cli` package supplies the `aska` command and all setup resources.
Use a booted x86-64 Arch installation with systemd, a working network, a correct
clock, and access to a root console. The live installer and Arch derivatives
are unsupported; setup also refuses to reconfigure an Omarchy installation.
Disk partitioning, boot installation and hardware qualification are separate.

## Install a package

Obtain the package from a trusted maintainer and verify its checksum through
your trusted delivery channel. This project does not yet publish a package
repository, download endpoint or distribution signing key. A checksum delivered
alongside an untrusted download does not authenticate it.

From a root console, perform a full Arch upgrade with `pacman -Syu`; reboot if
needed so the running kernel has its installed modules. Then install the actual
artifact (replace the illustrative path):

```sh
pacman -U /path/to/aska-cli-0.1.0-1-x86_64.pkg.tar.zst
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
sudo aska verify --user alex --desktop lucid --preset security
```

`aska verify` is an alias for `aska setup --verify`. Repeat the same user,
desktop/presets and SSH source for verification. A regular user's invocation
defaults to that user; sudo defaults to its invoking user. Root must supply
`--user` (or the compatibility alias `--admin`). No command selects saved
presets implicitly.

Use `--preset base` for a setup without a desktop. Add `vm` only for a VM;
choose `hardware-amd`/`hardware-nvidia` explicitly for relevant physical hardware.
The `game` and GPU presets require multilib preparation as described in the
source bootstrap guide. Optional `ssh` requires a public key; `security` with
`ssh` also requires `--ssh-from IPV4`.

## Optional timed access confirmation

For a ten-minute watchdog, add `--require-confirmation` to apply:

```sh
aska setup --user alex --desktop lucid --preset security --apply --require-confirmation
```

Before the deadline and before rebooting, perform a NEW password login as alex
and check `sudo -k` then `sudo -v`. Confirm with the same selections:

```sh
sudo aska setup --user alex --desktop lucid --preset security --confirm
```

Only this optional mode waits for access confirmation. If SSH was selected,
also test a new SSH login and repeat its source option. The transient watchdog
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
If completion was interrupted, repeat the matching `--confirm` first.

## CLI versions and upgrades

`VERSION` is the CLI's MAJOR.MINOR.PATCH release; `aska --version` reports it.
`pacman -Q aska-cli` also reports the package revision (for example `0.1.0-1`).
Bump the CLI release when shipped behavior/resources change and bump the package
revision for packaging-only corrections. Build metadata and per-source hashes
are installed at `/usr/share/doc/aska-cli/build-info.json`, including the source
commit and whether the source checkout was dirty when the snapshot was made.

Install a newer trusted artifact with `sudo pacman -U /path/to/new-package`.
Finish or roll back any in-progress setup before upgrading. Package upgrades
replace the tool/resources without applying configuration or changing saved
state, session helpers or personal files. Verification compares against the
new bundle; resource differences may require a reviewed setup reapply.
A future pacman repository can deliver these upgrades through `pacman -Syu`.
`aska update` is not implemented; it fails without running setup.

## Build and inspect locally

As an unprivileged maintainer with Arch packaging tools and Python:

```sh
python scripts/package-cli.py prepare .local/cli-build
cd .local/cli-build
makepkg --cleanbuild --clean
pacman -Qip aska-cli-0.1.0-1-x86_64.pkg.tar.zst
pacman -Qlp aska-cli-0.1.0-1-x86_64.pkg.tar.zst
sha256sum aska-cli-0.1.0-1-x86_64.pkg.tar.zst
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
installation; they retain their existing behavior and are not a unified updater.
