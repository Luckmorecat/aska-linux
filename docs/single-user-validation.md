# Configurable primary-user checkpoint

This refactor replaces the fixed-role setup from `8dade23` with one managed
primary account. The old checkpoint remains in Git history; the role preset,
role-specific key options, account library, tests, and setup guides are removed
from the current tree. Additional users are managed manually.

`setup.sh --user NAME` selects the sudo/SSH account (`admin` if omitted).
`--admin NAME` remains an alias, and ambiguous duplicate selections are refused.
The live-ISO installer accepts `--user NAME`, stages it in
`/etc/aska-install-user`, and uses it for the home, SSH key, and sudo rule during
chroot configuration. At that checkpoint, the base preset still enabled key-only SSH;
this checkpoint does not split SSH into a separate optional preset.

## Validation procedure

Run `python -m unittest discover -s tests -v`, syntax-check the shell scripts
with `bash -n`, and run `git diff --check`.

On a fresh disposable Arch VM, select a name other than admin. Check preview,
interactive password setup, exactly one regular user, private home/key
permissions, a fresh SSH connection, password-required sudo, confirmation,
reapplication without credential changes, and reboot persistence. Confirm that
root SSH and unselected usernames cannot log in.

On a VM with the old accounts preset confirmed, apply without that preset using
the previously confirmed primary username. Compare account database and key
hashes without writing or printing password hashes. Before confirming, check
that SSH permits only the primary user, then roll back: the previous SSH policy
and old accounts marker must remain. Reapply, test fresh primary-user SSH/sudo,
and confirm. Only then should the old marker disappear. Extra users and homes
must remain intact. Reboot and verify the resulting policy and services.

## Results on 14 November 2026

- 20 automated tests passed. Coverage includes custom username/alias parsing,
  rejection of removed multi-account options, exact SSH allowlists, rollback
  failure handling, and retiring legacy metadata only after matching confirmation.
- All shell syntax and whitespace checks passed.
- The fresh VM created only `alex` (UID/GID 1000), with home/SSH directory mode
  `0700` and authorized_keys mode `0600`. Fresh alex SSH and password-required
  sudo succeeded; root and the absent default admin were denied SSH. No fixed
  role accounts or extra sudo user were created.
- Confirmation, verification through the `--admin alex` compatibility alias,
  and reapplication passed. Account/password/key and access-policy hashes were
  unchanged on reapply. Verification passed again after reboot, with boot ID
  `4e97d51d-d087-44af-906f-89bc31ab3499`, no failed services, pending transaction,
  or active rollback timer, and working DNS/HTTPS.
- Both VMs' staged scripts, presets, and package manifests match the checkout
  byte-for-byte.
- The playground migration and explicit rollback passed. Account databases,
  passwords, and existing role keys were unchanged. Rollback restored the previous
  SSH policy and retained the old accounts marker.
- Reapplication and fresh admin sudo confirmation passed. Confirmation removed
  the old accounts marker. Existing worker/hobby/gamer accounts and homes were
  retained; worker/hobby SSH access was removed by the primary-user policy.
- Playground verification passed after reboot; boot ID changed to
  `3d77cf1c-f45a-4dac-aae2-e4c925363d2d`. SSH/UFW/guest-agent checks passed, the
  system reported running with no failed units, fstab validation passed, and
  no pending transaction or active rollback timer remained.

The disposable test uses a new overlay of the previously signature-verified
`Arch-Linux-x86_64-cloudimg-20261101.620452.qcow2` image. It began with no regular
users and no Aska state. Its full package upgrade triggered the existing
kernel-module guard before creating a user; testing resumed after reboot into
`7.3.4-arch1-1`.

Local evidence is excluded from Git under `.local/single-user-checkpoint/`.
The playground source is staged at `/home/admin/single-user-checkpoint` and the
disposable source at `/opt/aska-single-user`. Disk images, keys, passwords, and
raw logs are not committed. The full live-ISO disk installation was not repeated
for this refactor; its changed scripts received syntax checks. Physical hardware
and desktop/login integration remain later validation steps.

The later [basic desktop checkpoint](basic-validation.md) separates SSH into an
optional preset. The evidence above records the earlier account refactor.
