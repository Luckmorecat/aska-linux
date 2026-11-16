# Versioned CLI package on fresh Arch

Validated on 16 November 2026 (Europe/Kyiv) using two independent QEMU/KVM
overlays of a clean, fully upgraded official Arch cloud image. The package
was built as an unprivileged user and installed through pacman. No Aska source
checkout or source archive was copied into either guest.

## Source and artifact

The working tree was based on `69a8d152d5f1f53b64c25c3d4c4ab6078532756d`,
including the CLI changes before commit. This baseline includes shared
Bluetooth, GNOME Keyring, invoking-user defaults, automatic setup completion,
optional timed confirmation and rollback of the latest completed apply.
The older single-command contract's mandatory-confirmation default was not
restored: the package preserves these newer behaviors.

- Package: `aska-cli-0.1.0-1-x86_64.pkg.tar.zst`.
- Retained artifact: `.local/cli-build-02/aska-cli-0.1.0-1-x86_64.pkg.tar.zst`.
- Package SHA256: `780370c05558b09c979cd86691127edf0e79286f070c4dbb01d2af06b4372be1`.
- Source archive SHA256: `02833aefbc470c150911f543860de52c654689fbfdf911b01025b6650a0b901d`.
- `aska --version`: `aska 0.1.0`; pacman version: `0.1.0-1`.

`BUILD-INFO.json` records the source commit, dirty status and hashes of every
included source file. Its installed copy is
`/usr/share/doc/aska-cli/build-info.json`. Every recorded source hash still
matched the working tree at completion; the validation record and navigation
links were added afterward and are not runtime package inputs.

The build used `python scripts/package-cli.py prepare .local/cli-build-02`
followed by `makepkg --cleanbuild --clean` in that directory. `pacman -Qip` and
`pacman -Qlp` inspected the archive. There is no install script or service hook,
and dependencies contain CLI runtimes, not optional desktop packages. The
archive contains the libraries/modules, session helpers, presets, manifests,
configuration templates, Chrome downloader/recipe and Lucid recipe. It excludes
test/development tools, credentials, `.local/`, VM disks and managed state.
`pacman -Qkk aska-cli` reported 164 total files and zero altered files.

## VM preparation

The backing image was the existing verified
`Arch-Linux-x86_64-cloudimg-20261101.620452.qcow2`. A new 32 GiB overlay was
fully upgraded and shut down before creating separate `base-only.qcow2` and
`lucid.qcow2` overlays. Both started without Aska state, the `clitest` account,
or desktop/browser/firewall packages. The cloud image already supplied sudo,
OpenSSH, Python and the guest agent; its unrelated default account was retained.

The guests used four vCPUs, 4 GiB RAM, UEFI, virtio graphics, a serial console
and a guest-agent channel. Networking used a loopback-only SSH forward; setup
and access tests used password-authenticated local consoles. A private cloud-init
seed supplied root access and was removed before the validation overlays booted.
The cloud image's time-wait service was stopped in the disposable guest when
needed, as in earlier cloud-image validation. The running kernel after preparation
was `7.3.4-arch1-2`.

Retained disks are under `/mnt/aska-playground/aska-linux/cli-validation-20261116/`.
Only these new test disks and their private firmware files were modified.

## Installed command checks

From each root serial console, with the package transferred to `/var/tmp`:

```sh
cd /var/tmp
pacman -U /var/tmp/aska-cli-0.1.0-1-x86_64.pkg.tar.zst
aska --version
aska --help
```

Hashes of `/etc/passwd` and `/etc/shadow`, and the enabled-system-unit inventory,
were unchanged by package installation. No Aska state or `clitest` account was
created. Optional desktop/browser/firewall/keyring packages were absent.

The base-only guest ran:

```sh
aska setup --user clitest --preset base --plan
aska setup --user clitest --preset base --apply
aska verify --user clitest --preset base
```

Normal apply finalized automatically, locked root, retained `last-apply`, and
left no pending/confirming receipt or rollback timer. A fresh password login as
`clitest`, `sudo -k`, and password-authenticated `sudo -v` passed.
`sudo aska verify --preset base` then verified the invoking-user default.
The final package inventory contained none of Hyprland, Niri, greetd, Chrome,
Lucid, UFW or GNOME Keyring. `aska update` failed without running setup.

The independent Lucid guest ran:

```sh
aska setup --user clitest --desktop lucid --preset security vm --plan
aska setup --user clitest --desktop lucid --preset security vm --apply --require-confirmation
# From a NEW password-authenticated clitest console, after sudo -k / sudo -v:
sudo aska setup --user clitest --desktop lucid --preset security vm --confirm
sudo aska verify --user clitest --desktop lucid --preset security vm
```

Package confirmations and new-account password prompts were answered
interactively. Setup installed Chrome `157.0.8103.78-1.1` using Google-signed
metadata and the packaged verification/template inputs, then built and installed
the pinned Lucid `1.21-1` recipe. Both completed before the access timer was armed.
Wrong-user confirmation was rejected while retaining pending state; the matching
confirmation succeeded, stopped the timer and locked root.

## Observed results

| Boundary | Result |
| --- | --- |
| Cold boot | Poweroff/start changed the boot ID; the installed command verified the same user and selection. A later unchanged cold boot also passed. |
| Graphical login | Password login through greetd started Hyprland `0.57.2-1` and Lucid. `hyprctl configerrors` was empty, the Lucid user service was active, and no user units had failed. A desktop screenshot was captured with `grim`. |
| Keyring | `aska-keyring-check` reported the default collection available and unlocked in the new graphical session, without reading secrets. |
| Pending rollback | After logging out, a managed Hyprland template was changed and Bluetooth was disabled/stopped. Timed reapply replaced the template and started the service; rollback restored every captured existing file and the disabled/inactive service state. Package inventory and personal-file hashes were retained. |
| Completed rollback | Default reapply finalized, then manual rollback restored the previous configuration while retaining the primary user's sudo rule and usable administration. Another normal reapply returned the guest to a fully verified setup. |
| CLI upgrade | A local `0.1.1-1` test fixture exercised pacman's version upgrade and `aska --version`. Hashes of configuration, transaction/backups, account files, session helpers, personal configuration and keyring files matched before/after; enabled services were unchanged and verification passed. The delivered `0.1.0-1` artifact was then restored and checked. The fixture is not a published release. |
| Historical recovery | A legacy-format pending backup used the unchanged rollback body emitted at `de31fd7`, with a captured synthetic configuration file and Bluetooth state. Reinstalling the CLI preserved its script and pending marker hashes. After an unchanged cold boot, `aska setup --rollback` restored it without old checkout access; the saved script remained byte-identical and verification passed. |
| Final state | CLI `0.1.0-1`, active greetd/Bluetooth/UFW, locked root, retained latest-apply backup, no pending/confirming state, no failed system units, and zero altered CLI package files. |

An initial graphical-console harness adjustment temporarily added a virtual
audio controller, changing PCI addressing and leaving the VM in firmware PXE
boot. The controller was removed and the saved private UEFI variables restored.
No Aska source or guest bootloader repair was required. The later recovery cold
boot used unchanged hardware and firmware settings and succeeded. Screenshots
used in-session `grim` because the headless GL display did not provide an active
QMP screenshot surface.

Both validation overlays and their prepared backing disk passed offline
`qemu-img check`. The original official image's SHA256 remained unchanged. The
test guests were shut down cleanly.

## Automated evidence and limits

All 166 tests passed with a usable disposable GnuPG test-agent environment:

```sh
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v
git diff --check
```

Shell syntax passed for 41 runtime entry points/libraries/helpers. New tests run
the shipped launcher and staging code from unrelated directories after deleting
the build source. They compare checkout/package reports and diagnostics, cover
every registered desktop and alias, reject caller-directory/environment resource
substitution and missing installer inputs, and exercise ordering, failure,
locking, optional confirmation and historical recovery through the dispatcher.
The existing Atlas exporter also produced all 2,051 source-checkout reports.

Ignored `.local/cli-validation-20261116/` retains package inspection, unit-test
output, console transcripts, hashes, VM definitions, screenshots, recovery and
upgrade evidence, and private test credentials. The complete installed-CLI
graphical flow was tested for Lucid; other desktop selections were covered by
reports and automated tests. Physical GPU/output behavior, actual Bluetooth
pairing, audio hardware, multiple monitors, suspend/resume, browser UI and
production release distribution were not qualified by this run.
