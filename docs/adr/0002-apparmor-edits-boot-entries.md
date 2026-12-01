# AppArmor may add a kernel parameter to boot entries

[ADR 0001](0001-hibernate-edits-boot-configuration.md) made `hibernate` the
one preset that edits boot entries. `apparmor` is the second, because the Arch
kernels leave AppArmor off unless `lsm=` names it. It follows the same rules:

- systemd-boot Type 1 entries only; setup stops for generated entries, unified
  kernel images and other boot loaders.
- One appended token, recorded in the transaction; rollback strips exactly
  that token.
- Existing `lsm=`, `security=` or `apparmor=` parameters are never rewritten.

The value is built from the running kernel's `/sys/kernel/security/lsm`, not
a fixed list, so it keeps whatever defaults that kernel ships.

Both presets use the entry helpers in `scripts/lib/boot-entries.sh`. Their
recovery handlers stay separate copies, because a saved handler must run
without the checkout.

## Considered options

- Printing the parameter for the user to add. Rejected: the preset would then
  enable a service that never starts.
- Supporting GRUB as well. Deferred: it needs `grub-mkconfig`, which
  regenerates the whole configuration and cannot be undone token by token.
