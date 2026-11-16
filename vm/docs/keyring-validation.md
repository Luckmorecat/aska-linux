# Shared keyring fresh-install validation

Validated on 16 November 2026 on two independent blank-disk Arch installations:
Lucid/Hyprland and Niri/Noctalia, each with the `vm security` presets. Both use
the shared `desktop-core` keyring module. Automated selection tests cover all
five desktops; graphical runtime checks in this record cover these two.

## Installation and source

Each guest started with a new 80 GiB qcow2 disk, UEFI, four vCPUs, 4 GiB RAM,
KVM and virtio-vga-gl. The November Arch ISO had a valid detached signature
from release fingerprint `3E80CA1A8B89F69CBA57D98A76A5EF9054449A5C`; its SHA256
was `01bcdcf01af2f7d58f2794899c834770d25c9bfc945bd092b32bb66672a4a216`.
The repository's blank-disk partition, base installation and chroot setup
scripts installed each base. These guests were not cloned from an existing
configured desktop. Installer access used a disposable key; installed-system
setup and confirmation used local password login and password-required sudo.

The tested source was the working tree based on `562e0bf`, including the shared
keyring changes and the existing shared Bluetooth work. Source archives were
copied to `/opt/aska-linux` and verified file by file with SHA256 manifests.
The final manifest SHA256 in both guests was
`fd0286366288c3f3757cfb1a7c86b48cd3c7417004c91b452b2cd7c03d234f10`.
The final portal starter configuration was reapplied during validation, then
tested in new sessions and after cold boot. Only these disposable profiles had
their generated portal files removed to exercise first-login seeding again.
Normal setup preserves existing personal configuration.

Each guest applied and confirmed its complete selection:

```sh
./setup.sh --desktop lucid --preset vm security --plan
sudo ./setup.sh --desktop lucid --preset vm security --apply
# Test a new local password login and sudo before confirmation.
sudo ./setup.sh --desktop lucid --preset vm security --confirm
sudo ./setup.sh --desktop lucid --preset vm security --verify
```

The other guest substituted `niri-noctalia`. Graphical login used greetd and the
account password; no autologin was configured.

## Results

| Check | Lucid | Niri/Noctalia |
| --- | --- | --- |
| Fresh password login | GNOME Keyring owns Secret Service; default collection unlocked | Same |
| PAM integration | greetd journal records Login keyring unlock | Same |
| Storage | Disposable secret stored and retrieved through `secret-tool`; keyring file owned by the user with mode 0600; test value absent from raw file | Same |
| Password change | Normal user `passwd` succeeds; PAM records keyring password update | Same |
| New password login | New graphical login unlocks the original keyring and retrieves the same test secret | Same |
| Secret portal | Frontend exposes `org.freedesktop.portal.Secret`, version 1; backend routes to GNOME Keyring | Same |
| Configuration rollback | Restores saved PAM/helper bytes and deliberately disabled global socket; personal keyring checksum unchanged | Same |
| Reapply and recovery | Reapply, new local password login, sudo, confirmation and selected-profile verification succeed | Same |
| Cold boot | Clean poweroff and disk-only startup change boot ID; compositor absent before authentication; new password unlocks retained secret | Same |
| User services | No failed user units after the final persistence check | Same |
| Final system checks | Selected-profile verification and source hashes pass; no failed system units, pending transaction, active rollback timer or SSH server | Same |

Rollback was tested with a pending reapplication: after saving the managed
files, the test deliberately replaced greetd's PAM file, then invoked the saved
rollback through the existing recovery console. It verified the prior files
and socket state, then reapplied and confirmed the working configuration.
The encrypted user keyring was not restored from a backup or recreated.

Chrome on Lucid, launched with a disposable profile and without a password-store
override, created an item with its `application=chrome` attribute in the Login
collection. The check inspected item existence without reading its secret.
After the portal configuration update, Chrome restarted without the previous
missing Secret portal interface error.
This demonstrates use of Secret Service in that profile; it does not establish
migration or password-storage behavior for every existing browser profile.
Noctalia's running desktop had the unlocked default collection available;
calendar account setup and clipboard/notification history persistence were
not separately exercised.

The Secret portal registers asynchronously after its bus name appears. A
one-shot introspection initially missed Niri's interface; polling the version
property after startup confirmed readiness. The test controller also needed
correct guest-agent connection reuse and synchronization after a disconnected
client. Those were validation-tool issues. No production service workaround
was added for either issue.

## Evidence and limits

Both guests used GNOME Keyring `1:51.1-1`, libsecret `0.21.8.2-1`, greetd
`0.10.3-2` and Linux `7.3.4.arch1-2`. The Niri guest used Niri `26.04-1` and
Noctalia `5.5.0-1`; Lucid used the project's pinned 1.21 release and Chrome
`157.0.8103.78-1.1`.

Ignored `.local/keyring-validation-20261116/{lucid,niri-noctalia}/` retains
source manifests, console/apply/confirm records, redacted password-change logs,
rollback records, cold-boot results, runtime checks and desktop screenshots.
Disposable credentials remain private and excluded from Git. Both guests were
shut down cleanly after final checks. Their retained VM disks are:

- `/mnt/aska-playground/aska-linux/keyring-lucid-20261116/fresh.qcow2`
- `/mnt/aska-playground/aska-linux/keyring-niri-noctalia-20261116/fresh.qcow2`

This checks shared credential storage on the specified virtual hardware. It
does not test physical GPUs, suspend/resume, every application, administrator
password resets or migration of existing personal keyrings. Screen locking
does not lock an already unlocked keyring. See the [keyring guide](../../docs/keyring.md)
for the integration's protection boundaries and existing-profile behavior.

All 135 repository tests passed, including PAM adoption/refusal, repeat
application, standalone saved rollback, preservation of personal keyring data,
runtime availability diagnostics and desktop selection coverage. Bash syntax
and `git diff --check` also passed.
