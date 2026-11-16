# Installed update validation on fresh Arch

Validation date: 2026-11-16. This record covers the final CLI built from
`755595358b0db1cf1c89a8181e922e56bcfa65ec` with the accompanying uncommitted user
documentation. Final acceptance passed, including real old-package upgrades, deferred next-login
activation, repeated maintenance and cold graphical boot. Earlier candidate
runs are retained privately and are not substituted for the final artifact.

## Isolated machine and genuine old baseline

The test used a newly created 48 GiB disposable qcow2 overlay, not an existing
user VM: `/mnt/aska-playground/aska-linux/update-validation-20261116/update.qcow2`.
Its official Arch cloud-image base was
`Arch-Linux-x86_64-cloudimg-20261101.620452.qcow2`, verified against the downloaded
`image.SHA256`: `794eb4889b39e1f0ed7d5ae998b2a1ed2137db8cf8c3476cf2962c7437ecb003`.
QEMU used KVM/q35, four CPUs, 6 GiB RAM and virtio graphics, fresh UEFI variables,
loopback SSH 2272/SPICE 5942, and private cloud-init credentials. Seed media was
removed after preparation. No host packages/configuration or other VM was changed.

The clean image was fully upgraded before old-package preparation. Ordinary
installed CLI setup configured `updatetest` (UID 1000), Lucid, security and VM
presets, followed by fresh password login/sudo, confirmation and verification.
The old CLI pins Lucid 1.21, so a separate, explicitly historical fixture used
its unchanged packaging/seeding rules with the genuine 1.20.1 source identity.
This does not assert that Aska previously shipped 1.20.1. `legacypin` (UID 1001)
retained a genuine legacy 1.21 profile for same-release adoption.

| Old artifact/source | SHA256 |
| --- | --- |
| CLI 0.1.0-1 package | `780370c05558b09c979cd86691127edf0e79286f070c4dbb01d2af06b4372be1` |
| Chrome 155.0.8059.39-2 package | `8fcf22baa25630a68f2f6660d3cb6d8b0b284e6846f991ec6e82fcf46a915b36` |
| Historical Lucid 1.20.1-1 package | `59a434ddba746d54965b110dd5504b8bb9837ded302da603264d2560dde38ed9` |
| Legacy Lucid 1.21-1 package | `98f318d02acd3ab24655a59c672308dfb01e2e0ea7b9bcffa778149b235d48f8` |
| Lucid 1.20.1 archive, commit `3d6ed3b84edf7c31d24117eb58ed86cb357113c5` | `dbf541728787f57e3cd0eea723e962144c2a88367d82bbc94545117108a94d50` |
| Lucid 1.21 archive, commit `d1bcf8a69ddf76e8ed4be6bd4fc351b67ace3e00` | `53f662731ee81ebb3048027a46c81d1e8e59840fca693bc166828d01bfcf23e5` |

Chrome 155 was a real cached Omarchy package with a valid, fully trusted signature
from key `40DFB630FF42BCFFB047046CF0134EE680CAC571`, checked before guest delivery.
It deliberately had no Aska Google receipt; no provenance was fabricated.
Both old applications ran graphically, and their package files passed integrity
checks. The primary profile was customized with barHeight 36, a 12-hour clock,
seven workspaces, Chrome-before-Terminal pins, app usage, a real personal wallpaper,
a personal theme/note, current theme `nord`, and unknown safe text inside the
runtime tree. Original managed code remained byte-for-byte unchanged.

A clean shutdown retained `genuine-old-apps-pre-update` and matching
`OVMF_OLD_BASELINE.fd`. Final acceptance restored only this stopped disposable
snapshot, preserving the genuine sources, old packages and personal data.

## Exact final candidate and update sources

The shipped CLI documentation was finalized before building:

```sh
python scripts/package-cli.py prepare .local/update-validation-20261116/build-cli-accepted
cd .local/update-validation-20261116/build-cli-accepted
makepkg --cleanbuild --clean
```

This was an unprivileged host build without dependency installation. The guest
received only the package and private validation scripts, never a source checkout.
Normal interactive `sudo pacman -U /var/tmp/aska-cli-0.2.0-1-x86_64.pkg.tar.zst`
installed it. Build metadata honestly reports source revision above and
`dirty: true` for the accompanying docs. All 119 recorded source hashes match the
final workspace contents; the complete manifest is retained with the artifact
and installed at `/usr/share/doc/aska-cli/build-info.json`.

| Final input/artifact | SHA256 |
| --- | --- |
| CLI 0.2.0-1 package | `1c7b65eb4b54a75ca880a8cd3325791746559943dfc597b256b8a5c6341171c6` |
| CLI source snapshot | `abac2bbbe03c6d12499aadafea141d8837daf56ee93e860bc5b91d7e8d7bb7b1` |
| Installed CLI and Lucid fallback lifecycle helper | `58d092b220ef477996ed6d34710c8243b0b33bcca45aeb92fb763330f7b4e9cc` |
| Google Chrome 157.0.8103.78 Debian payload | `4d740636b5c96f687798602c5aad6a5a270f44dd02e48db0638ae77aa4867b1b` |

The updater fetched and authenticated current Google stable metadata using pinned
primary key `EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796`, checked freshness and verified
the 147,497,676-byte payload. It downloaded the 1,271,742,130-byte reviewed Lucid
archive from HTTPS codeload and checked the exact SHA256 above before building.
Both packages were built in the guest under temporary locked, unprivileged
accounts with exact name/version/architecture checks before pacman installation.
The target Lucid package includes the final lifecycle fallback. Installers remove
transient package archives normally; this record does not invent archive hashes.
Source hashes, recipes, signed metadata/receipts, build logs, installed file hashes
and package integrity provide the recorded application provenance.

## Final acceptance sequence

The final guest commands used the installed package from a normal user console:

```sh
aska update --plan --json
sudo aska update
# After the update reports deferred activation, stop affected applications:
systemctl --user stop aska-validation-old-chrome.service
systemctl --user stop aska-lucid.service
# Log out with the normal Super+Shift+E binding, then log in through greetd.
sudo aska update
sudo aska verify --user updatetest --desktop lucid --preset security vm
sudo pacman -Qkk aska-cli aska-lucid google-chrome
aska-keyring-check
hyprctl configerrors
```

The browser unit is private test harness state, not a product requirement.
Production users should close their affected applications normally. Every package
transaction used the normal interactive confirmation; no unattended-install flag
or trust bypass was used.

| Check | Observed final result |
| --- | --- |
| Non-root plan | Exit 0; 4,984 package-database, setup-state, helper and profile paths identical before/after. Own stopped profile eligible; private setup/other-account checks honestly unknown. No refresh, source download or update state created. |
| CLI installed before target runtime | Trusted lifecycle `apply --seed` returned `deferred_package` for the valid old profile without creating a migration journal; old graphical login remained usable. |
| Managed-helper conflict | Appended a harmless comment to the user's managed wallpaper helper. Interactive update exited 1 at preflight with the exact conflict path; package inventory and pacman log unchanged. Restored exact original bytes/mode and retry succeeded. |
| System transaction | One normal full `pacman -Syu`; python-jsonpatch upgraded to 1.47-1. The later provider transactions did not run another system refresh. |
| Genuine application upgrades | Chrome package 155.0.8059.39-2 → 157.0.8103.78-1.1; actual executable 155.0.8059.39 → 157.0.8103.78. Lucid package 1.20.1-1 → 1.21-2 and runtime commit 3d6ed3… → d1bcf8…. |
| Active primary user | Package steps complete, profile explicitly `deferred_active`; old profile pin remains 3d6ed3… while the old session runs. |
| Inactive secondary legacy user | Real legacy 1.21 profile adopted with `activated`, target identity, private backup and completed journal. |
| Next-login activation | After explicit app/service stop and normal logout, old pin still 3d6ed3…, journal still deferred, inspection eligible. Actual greetd login changed pin to d1bcf8… and journal to complete before the new desktop started. |
| Repeat update | Exit 0, overall complete; Chrome/Lucid both current and both profiles current. Only signed Chrome metadata was fetched; the new run's source directory contained no `.deb` or Lucid archive, and no makepkg invocation occurred. |
| Delivered source identity | All 119 source inputs match the artifact manifest; all 116 installed runtime/launcher/document files match their recorded source hashes. Package-owned Lucid fallback matches the final lifecycle helper exactly. |
| Installed verification | `aska verify` passes before and after cold boot. CLI 173 files, Lucid 798 files and Chrome 306 files: zero altered. Managed sourced library remains root:root 0644. |

The deliberate conflict helper's original SHA256 is
`28fc68b375e54eedc74443c7e30b10a3cf33d550af27b5a7ba7743d01561fb60`.
No identity marker, ownership, proc visibility or fixture permission was changed
to bypass admission. The final installed process guard accepts genuine system
managers while the actual old compositor/Quickshell and uninspectable live
applications correctly defer activation.

Primary deferred journal time was `2026-11-16 21:16:35.020489786 UTC`; after actual
greeter login it completed at `21:17:49.995124419 UTC`. The unchanged earlier
global run truthfully remains a record of deferred work; the later repeat run
reports complete from current state.

All nine recorded personal-file SHA256 values remained identical at the stopped
old checkpoint, after migration/new login, and after cold boot. These include
preferences, pinned apps, usage, wallpaper JSON, unknown safe personal text,
the personal theme and note, theme selection, and the real wallpaper image.
The representative settings remain barHeight 36, clock24h false and
workspacesShown 7, with Chrome then Terminal pins. No runtime-generated write was
misclassified as migration loss.

Both users' state and backup directories are mode 0700, journals mode 0600, with
no ownership/symlink violations. Primary backup:
`/home/updatetest/.config/.aska-lucid-state/18b343a1cbf1406cb141b1e8be2d9951/backup`;
secondary backup:
`/home/legacypin/.config/.aska-lucid-state/1e23560b545e40eba13217e86bf35338/backup`.
They retain the genuine original runtime commits and personal data. Root update
state is private (directory 0700, records 0600).

The original standalone setup recovery artifact
`/var/lib/aska/backups/apply.hni3tU62/rollback.sh` remains syntactically valid and
unchanged: SHA256
`f9fd3d23388df045db661f0b7b0fbac672f34427ed9526d24d578d32a2830529`.
It was inspected, not executed; this does not claim package rollback.

## Cold boot and final checks

The upgraded guest was cleanly powered off and its QEMU process verified absent,
then started again. Boot ID changed from
`9cf7b77b-09ed-4637-a504-a6aff82bdc3a` to
`0ca975fc-c81a-445e-ba62-22bb13c4fb1b`. Kernel remained 7.3.4-arch1-2, with
Hyprland 0.57.2-1 and Quickshell 0.3.2-1.

Fresh greetd password login succeeded. Lucid was active, `hyprctl configerrors`
was empty, both system and user failed-unit lists were empty, GNOME Keyring's
default collection was unlocked without reading secrets, and the actual Chrome
157 window/process was visible. Both profile pins and all preserved data remained
correct. Installed verification and exact runtime hashes passed again.

`findmnt --verify` returned zero errors and the cloud-image swap-file warning
that its non-bind mount source is a regular file. Logs retain the VM's unsupported
TDX message, transient greeter/keyring startup messages (the authenticated user's
keyring check passed), and pre-existing Lucid/Quickshell warnings about unavailable
optional power/profile integrations, generated optional files, portal registration
and the Quickshell network backend. These warnings also occurred with the old
runtime; network-panel functionality is not asserted by this update test.

The existing combined repository suite passed **218 tests** in 15.2 seconds;
Python parsing, Bash syntax and `git diff --check` passed. New checks in the
implementation target migration/recovery, trust/version decisions, installed
execution and real process-liveness boundaries; no third-party or superficial
TDD exercise was added for this acceptance run.

Additional provenance:

| Retained installed/build manifest | SHA256 |
| --- | --- |
| Complete final `BUILD-INFO.json` | `0168a1209723d863f071f5949f7539c9fc67ceca5bf167f724a37f414c16236e` |
| Installed Lucid pacman mtree | `3e990509a47bbd430e243b93961f1df4a5cbec549214c11dc27e809ed92691c8` |
| Installed Chrome pacman mtree | `74aca2dd64c9d6697eb7d4884cef7a0bda4f2e6f725e9049e053e2b2352e19f7` |

Final VM shutdown/checkpoint details are retained in H/c3-accepted-final-state.json.


## Private evidence and boundaries

Private evidence root H is
`/home/kisshot/development/aska-linux/.local/update-validation-20261116/`.
It contains the harness, artifacts, source manifests, raw console transcripts,
JSON results and screenshots. Key final evidence (paths relative to H):

| Evidence | File |
| --- | --- |
| Artifact and full source manifest | `c3-accepted-provenance.json`, `build-cli-accepted/BUILD-INFO.json` |
| Read-only plan and real conflict refusal | `c3-accepted-plan-readonly.json`, `c3-accepted-conflict.txt` |
| Interactive upgrade and authenticated receipt | `c3-accepted-update.txt`, `c3-accepted-update-result.json`, `c3-accepted-google-receipt.json` |
| Controlled stopped checkpoint and actual login | `c3-accepted-controlled-stop.txt`, `c3-accepted-stopped-inspection.txt`, `c3-accepted-login-progress.txt` |
| Per-user backup/journal and personal preservation | `c3-accepted-updatetest-audit.json`, `c3-accepted-legacypin-audit.json`, `c3-accepted-post-login-preservation.json` |
| Repeat skip and source inventory | `c3-accepted-repeat.txt`, `c3-accepted-repeat-result.json`, `c3-accepted-repeat-sources.txt` |
| Cold boot/session/installed verification | `c3-accepted-cold-boot.txt`, `c3-accepted-cold-session.txt`, `c3-accepted-cold-verify.txt` |
| Exact delivered hashes and cold data preservation | `c3-accepted-cold-installed-hashes.json`, `c3-accepted-cold-preservation.json` |
| Actual cold graphical evidence | `c3-accepted-cold-greeter.png`, `c3-accepted-cold-chrome.png`, `c3-accepted-cold-windows.txt` |

Regression log: `/tmp/aska-update-weave/c3-accepted-regression.log`. Credentials, keys, raw logs, screenshots and disks
remain outside Git. The original preparation is documented in
`/tmp/aska-update-weave/c0-report.md`; final aggregate report is
`/tmp/aska-update-weave/c3-report.md`.

Intermediate candidate runs exposed incorrect session-library mode metadata and
protected/live-process inspection boundaries. Independently reviewed fixes are
included in the final commit above. Those earlier artifact hashes and sessions
are historical evidence only. A forced `loginctl terminate-session` experiment
left the existing user service's restart policy active after compositor death;
it safely migrated after the affected processes stopped, then failed to connect
to the vanished display. Its evidence is retained under H/forced-logout-attempt.
Final validation explicitly stops Lucid/browser services before normal compositor
logout and verifies the old pin before the actual greeter login.

This is virtual-machine acceptance, not physical GPU, Wi-Fi, suspend, peripherals
or gaming qualification. Upstream optional-integration and first-run warnings are
recorded separately from Aska integrity/activation results. No signed Aska package
repository was added: CLI upgrades and future reviewed Lucid targets still
require a newer trusted CLI artifact. Foreign packages without a provider remain
outside unified update coverage. Setup rollback is configuration recovery, not
package or profile-migration rollback.
