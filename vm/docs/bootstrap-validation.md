# Bootstrap validation

Run the bootstrap acceptance checks before adding desktop presets.
Use a disposable Arch VM for deliberate failures, and keep its console available.
The existing playground provides an upgrade/reapply regression target; it does
not replace a clean-system test.

## Automated checks

From the repository root, without sudo:

```sh
python -m unittest discover -s tests -v
for script in setup.sh scripts/lib/*.sh vm/install/*.sh \
  vm/*.sh scripts/session/* scripts/*.sh; do
  bash -n "$script" || exit
done
git diff --check
```

The tests exercise preset resolution and CLI rejection, effective SSH policy,
unreadable firewall state, and the generated rollback script's behavior when
firewall, file restoration, or service commands fail. System-mutating commands
are replaced by test doubles; these tests do not configure the host.

## VM acceptance procedure

1. Start with a booted Arch installation with networking and independent console
   or initial SSH access, no Aska state, and no selected admin account. Copy the
   source and a public key; keep passwords and private client keys outside the
   source. Record the image identity, kernel, initial services, and SSH policy.
2. Run root preview with the desired presets and public key. Compare managed
   file hashes and service states before/after; no admin or pending transaction
   should appear. Also exercise a non-root preview after the admin exists.
3. Apply interactively. If the package upgrade replaces the running kernel's
   module directory, require a nonzero exit before access changes, unchanged
   managed file hashes, and no pending transaction. Reboot using the original
   access method and repeat apply. Do not reboot an unconfirmed successful apply.
4. Connect through a fresh admin SSH connection with connection multiplexing
   disabled, authenticate sudo with the admin password, and run verification.
   Confirm key/home permissions, selected services, and the single SSH rule.
5. For the timeout test, **do not confirm**. Record the pending backup directory
   and timer's monotonic deadline. Let the production ten-minute timer expire
   without shortening or manually triggering it. Reload systemd units and
   require the deadline to remain unchanged. Reconnect through the original
   access method. Compare every file listed in the backup's `existing` manifest;
   require every path in `absent` to be absent. Compare saved service states,
   require no pending transaction, and check the journal for timer-driven restore.
   Created accounts, keys, passwords, and upgraded packages intentionally remain.
6. Apply again, confirm from a fresh admin SSH/sudo connection, then repeat the
   apply/confirm cycle. Require unchanged key content/count and one firewall rule.
   Reboot only after confirmation; verify again, compare boot IDs, inspect failed
   services, validate mounts, and test DNS and HTTPS.
7. In the disposable VM, exercise wrong admin/source/preset confirmations,
   concurrent operations, custom SSH `Match` blocks, extra `AllowUsers`, and
   enabled competing firewall services. Require rejection without losing the
   pending transaction or changing managed policy. Remove each test fixture.
8. Exercise immediate failure and explicit rollback. When a firewall operation
   fails, SSH/sudo files must still be restored and the pending backup retained.
   Repair the cause and retry rollback, including recovery after reboot when no
   transient timer exists. Restore or shut down the disposable VM afterwards.

The source checkout must match the version under test. Preserve evidence outside
Git, and record failed tests and fixes as well as the final passing result.

## 14 November 2026 checkpoint

The existing `aska-playground` and an independent official Arch cloud image were
used. The latter was `Arch-Linux-x86_64-cloudimg-20261101.620452.qcow2`, verified
against its SHA256 checksum and the signing key published by the official
[arch-boxes project](https://gitlab.archlinux.org/archlinux/arch-boxes/-/blob/master/README.md).
It ran under unprivileged QEMU/KVM with a separate writable overlay on the
external SSD and a localhost-only SSH forward. Its initial state had no Aska
configuration or admin account; cloud-init provided only initial root SSH access
and a pinned SSH host key. It used systemd-networkd rather than the playground's
NetworkManager, and had no guest-agent channel.

The clean-image package upgrade exposed missing modules for the still-running
kernel. UFW failed, and the original rollback stopped before restoring SSH.
The corrected runner now stops before policy changes when the running module
directory is missing, rejects an unreadable UFW status, and attempts all recovery
steps before reporting failure. Recovery after reboot tolerates an absent timer.
An additional SSH allowlist regression now rejects extra allowed users.

The original relative watchdog also moved its deadline when the conflict tests
reloaded systemd units. A separate harmless timer reproduced this behavior.
The runner now uses a fixed boot-relative deadline computed with
`CLOCK_MONOTONIC`; a reload no longer postpones recovery. This clock also avoids
counting earlier suspend time as additional time to wait. Keep the machine awake
during a pending transaction; the timer does not survive reboot.

The playground independently reproduced the kernel-upgrade guard: the package
transaction upgraded the kernel from `7.2.15-arch1-1` to `7.3.4-arch1-1`, then
stopped with all eight recorded managed/key file hashes unchanged and no pending
transaction. Reboot and reapplication succeeded; another fresh SSH/sudo
confirmation preserved the same hashes and a single key/rule.

Completed checks include 17 automated tests, shell syntax and diff checks,
root/non-root previews, new-admin creation, controlled apply failure, explicit
rollback, incomplete-recovery handling, and the playground's final reboot.
Wrong admin/source/preset confirmations, concurrent operations, SSH `Match`
blocks, extra allowed SSH users, unmanaged UFW policy, and an enabled nftables
service were rejected. The conflict fixtures were removed after each check.

The playground's final state is kernel `7.3.4-arch1-1`, healthy systemd,
validated fstab/mounts, working DNS/HTTPS, active SSH/UFW/network/time/guest-agent
services, one admin key and one SSH firewall rule, and no pending transaction
or rollback timer. No worker, hobby, or gamer account was created.

The fixed watchdog's full-duration test passed without manual triggering:
the timer was armed at 01:45:56 Kyiv time and its rollback service started at
01:55:56 on 14 November. Every saved file matched its backup, newly introduced
SSH/sudo policy files were absent again, SSH returned to enabled/active and UFW
to disabled/inactive, original root SSH worked, and the pending record was gone.
Systemd reported a healthy system. The timer deadline remained unchanged across
a manager reload. The first relative-timer attempt was discarded after exposing
the reload issue; it is not counted as a passing timeout test.

After timeout restoration, the clean VM applied and confirmed the final source,
reapplied without duplicate keys/rules or changed configuration hashes, and
passed verification after another reboot. Root SSH was denied, admin SSH/sudo
worked, DNS/HTTPS worked, and no failed services or pending rollback remained.
Explicit rollback also succeeded after its transient timer was removed.
Both VMs' final source/manifests matched the checkpoint checkout byte-for-byte.
The disposable VM was then shut down; the original playground was left running.

Machine-local logs and disposable test helpers are in
`.local/checkpoint-20261114/`, excluded from Git. Physical hardware, remote IPv6
packet filtering, and recovery from power loss during a pending transaction are
outside this checkpoint. The timer remains transient; confirmation before reboot
is required. Package upgrades are not rolled back.

The later [basic desktop checkpoint](basic-validation.md) tests a blank-disk
installation including the desktop and local-only access. When repeating this
earlier SSH-based procedure with current source, select `--preset ssh` explicitly.
