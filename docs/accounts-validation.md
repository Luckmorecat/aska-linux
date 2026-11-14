# Accounts checkpoint validation

Validated on 14 November 2026 in the existing `aska-playground` VM, starting
from bootstrap checkpoint `fc1129d`. This milestone extends the installed-system
bootstrap; it does not rerun disk installation or add a desktop.

## Repeatable acceptance procedure

1. Start from a healthy, confirmed base/security/vm setup with admin access.
   Generate distinct worker and hobby client keys, transfer only public keys,
   and stage the complete bootstrap source.
2. Run normal and root previews. Compare account databases and managed access
   files before/after; neither preview should create accounts or pending state.
3. Apply accounts/security/vm interactively. Supply test passwords through the
   terminal. Require private homes, separate primary groups, public-key SSH for
   admin/worker/hobby, and no sudo grants for the three roles.
4. Use fresh, non-multiplexed SSH connections with an explicitly selected key and
   no SSH agent. Check successful worker/hobby login, rejection of each role's
   key for the other role, and rejected gamer/root SSH. Check the complete
   effective SSH allowlist and disabled SSH password authentication.
5. Test each role's local password through an unprivileged `su` login. For gamer,
   use `su --pty` when testing an interactive sudo prompt. Supply the correct
   account password to sudo and require refusal for all three roles. Confirm
   admin can still authenticate sudo.
6. As each role's real UID, try listing, reading a test file in, and writing to
   every other role's home. Also require denied access to admin's home. Give
   test files mode `0644` so denial demonstrates the enclosing home restriction.
7. Before initial confirmation, explicitly roll back. Require admin-only SSH,
   preserved role identities/files, no accounts marker, and no pending state.
   Verify admin SSH works and worker SSH is rejected.
8. Exercise temporary conflicting direct and group-based sudo grants, wheel
   membership, a symlinked authorized_keys, and an admin/role name collision.
   Each apply must refuse before starting a transaction. Remove each fixture.
9. In a disposable source copy, override the final guest-agent step to fail.
   Apply all three presets and require automatic restoration of SSH/sudo/UFW,
   unchanged account databases/passwords/keys, and cleared pending state.
10. Reapply with different preset ordering. Require unchanged account databases,
    passwords, files, and keys; no duplicate keys or firewall rules. Reject a
    mismatched confirmation, then confirm through fresh admin SSH and sudo.
11. Require plan/apply/verify without `accounts` to refuse once it is confirmed.
    Reapply including accounts without key inputs, using each user's installed
    authorized_keys. Confirm again after fresh role/admin connections.
12. Reboot, require a changed boot ID, and repeat access, permissions, firewall,
    and system-health checks. Confirm no pending transaction or active watchdog.

Run the host-safe automated suite and syntax checks:

```sh
python -m unittest discover -s tests -v
for script in setup.sh scripts/lib/*.sh scripts/guest/*.sh scripts/*.sh; do
  bash -n "$script" || exit
done
git diff --check
```

## Results

- 25 automated tests passed, covering preset/CLI behavior, exact SSH allowlists,
  public-key input validation, role/admin collisions, shared UID/group refusal,
  sudo diagnostic handling, the accounts omission guard, and rollback failures.
  All shell syntax and whitespace checks passed.
- Non-root and root previews passed; root preview left passwd/group/shadow,
  managed SSH/sudo, and firewall files unchanged.
- Created worker UID/GID 1001, hobby 1002, and gamer 1003. Each home is owned by
  its user/group with mode `0700`; neither supplementary groups nor role sudo
  grants are present. Admin remains UID 1000 with password-protected sudo.
- Distinct worker/hobby Ed25519 keys authenticate successfully. Cross-role keys
  and gamer/root SSH are rejected. SSH allows exactly admin, worker, and hobby;
  password and keyboard-interactive authentication remain disabled.
- All three local passwords authenticated. Correct-password sudo was rejected
  for worker, hobby, and gamer. All nine attempted cross-user home traversals
  (including each role accessing admin's home) were denied. Cross-role reads
  of public-mode test files and write attempts were denied.
- Explicit rollback restored admin-only SSH and preserved created users/files.
  A controlled failure after SSH/firewall changes restored all compared access
  files and left account/password hashes unchanged, with no pending transaction.
- All conflict fixtures were refused and removed. Mismatched confirmation was
  refused without losing the pending transaction. Confirmation accepted changed
  preset argument order. Confirmed reapplication without key arguments preserved
  account and policy hashes. Each SSH user retains one key; UFW retains its one
  source-restricted SSH rule.
- Reboot changed the boot ID from `27c3d69f-ae36-4dcf-be85-2207aa51854b`
  to `4d086730-93b0-44b2-a586-9ed9fcd332c6`. All account/isolation and SSH
  checks passed again on kernel `7.3.4-arch1-1`. The system reports `running`,
  has no failed units, pending transaction, or active rollback timer, and passes
  fstab, DNS, and HTTPS checks. Test probe files were removed.
- Every staged VM script, preset, and package manifest matches the checkout
  byte-for-byte. The VM remains running with the confirmed account policy.

OpenSSH on this image emits mixed-case option names. An initial test helper
assumed lowercase output and stopped after its permission checks; the helper
was corrected and rerun successfully. The shipped verifier already normalizes
option names. A burst of intentional failed logins was followed by temporary SSH
connection resets; subsequent legitimate connections succeeded without changing SSH
protection settings.

Local evidence and client keys are under `.local/accounts-checkpoint/`, excluded
from Git. The VM source is staged at `/home/admin/accounts-checkpoint`. No
passwords, private keys, account database hashes, disk images, or raw logs are
part of this checkpoint. The ten-minute timer itself was unchanged; its full
expiry was validated in the [bootstrap checkpoint](bootstrap-validation.md).
This accounts checkpoint tests explicit rollback and injected-failure recovery.

Physical hardware, graphical login, development and gaming packages, additional
device groups, and separate per-user encryption remain outside this milestone.
