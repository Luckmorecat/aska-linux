# Private role accounts

The `accounts` preset extends `base` with `worker`, `hobby`, and `gamer`. Apply it
to the booted Arch system after verifying admin SSH and sudo. The live-ISO disk
installation stays separate; it only needs to establish the initial admin.
The same preset can be selected alongside `base`, `security`, and `vm` on first
bootstrap. Account creation runs before the SSH allowlist is expanded, regardless
of preset argument order.

| Account | Home and primary group | Sudo | SSH |
| --- | --- | --- | --- |
| `admin` (or `--admin NAME`) | Private home; existing admin group | Password required | Public key |
| `worker` | `/home/worker`, group `worker` | Denied | Public key |
| `hobby` | `/home/hobby`, group `hobby` | Denied | Public key |
| `gamer` | `/home/gamer`, group `gamer` | Denied | Denied |

All homes use mode `0700`. Worker/hobby `.ssh` directories use `0700` and their
`authorized_keys` use `0600`. New roles have Bash login shells, their own primary
groups, and no supplementary groups. Root SSH and SSH password authentication
remain disabled. The firewall source restriction applies to all permitted SSH
users. Admin can inspect other homes through sudo; these are filesystem
permissions, not encryption or separate kernels.

## Keys and passwords

Generate separate worker and hobby SSH keys on the client using `ssh-keygen`.
Keep private keys on the client and copy only the `.pub` files to the target.
The runner accepts one plain public key per role; it rejects private keys,
authorized-key options, and multiple keys in an input file. Existing authorized
keys are retained. The runner never generates or transfers private client keys.

Apply prompts for a local password for each new role, including gamer. Existing
usable passwords are preserved; an account without a usable password needs an
interactive password prompt again. Local passwords support console login and a
later graphical login, but do not enable SSH password authentication. No
password options or password configuration files are supported.

## Preview, apply, and confirm

Example for the playground, from an admin session in the copied source directory:

```sh
sudo ./setup.sh --preset security --preset vm --preset accounts \
  --ssh-from 192.168.122.1 \
  --worker-key /path/to/worker.pub --hobby-key /path/to/hobby.pub --plan

sudo ./setup.sh --preset security --preset vm --preset accounts \
  --ssh-from 192.168.122.1 \
  --worker-key /path/to/worker.pub --hobby-key /path/to/hobby.pub --apply
```

Use your actual SSH client source for `--ssh-from`. Omit `vm` on physical
hardware. If creating admin during first bootstrap, also supply its `--ssh-key`
and set its password interactively. A non-root preview works with readable key
inputs; use `sudo --plan` to inspect private existing keys and privileged policy.

Within the ten-minute rollback window, use fresh client connections with the
appropriate keys to check admin, worker, and hobby SSH. Test admin sudo, denied
role sudo, denied access between homes, and denied gamer/root SSH. Then confirm
from the new admin connection:

```sh
sudo ./setup.sh --preset security --preset vm --preset accounts \
  --ssh-from 192.168.122.1 --confirm
```

Once installed, key arguments can be omitted because root can validate the
existing authorized keys. Repeat any custom `--admin` selection. After
confirmation, reboot and run the same command with `--verify`.

## Reapplication and conflicts

Reapplication preserves user IDs, files, usable passwords, and existing keys.
Identical key lines are not appended twice. The accounts preset adds no packages
beyond its `base` dependency. Each apply still performs the bootstrap's full
package upgrade and requires fresh access confirmation.

Existing role accounts must have their standard home, Bash shell, unique regular
UID, individual primary group, and no supplementary groups. Existing unowned
homes, conflicting groups, symlinked managed paths, hard-linked key files, and
unexpected ownership are refused. The selected admin cannot be named worker,
hobby, or gamer.

Preflight and verification inspect effective sudo policy for every regular user
other than admin (UID at least 1000, excluding nobody). Existing direct, group,
and alias grants cause refusal; the preset does not silently rewrite unrelated
sudoers policy. Newly created roles are checked for inherited grants before
receiving passwords or keys. Root retains normal system privileges.

Confirmation records the managed accounts. Later apply/verify operations must
include `--preset accounts`; omitting it is refused so that another preset cannot
silently remove worker/hobby SSH access. Removing a role or changing the account
model requires an explicit migration. Old bootstrap copies predate this guard;
use the current source for maintenance.

## Recovery and scope

The existing timer and `--rollback` restore managed SSH, sudo, and selected UFW
configuration and service state. They preserve created users, groups, homes,
passwords, added public keys, and tightened home permissions. Rolling back the
first accounts apply restores admin-only SSH; it does not undo account creation
or remove local password access. Correct conflicts and reapply to resume.

No desktop, development tools, gaming packages, shared folders, extra device
groups, or per-user secret stores are configured by this preset. Those follow
as separate milestones. See [account validation](accounts-validation.md) for
checks and VM evidence.
