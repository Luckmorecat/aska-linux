# Automatic completion and optional timed rollback

Validated on 16 November 2026 in a fresh QEMU/KVM guest backed by the pristine
official `Arch-Linux-x86_64-cloudimg-20261101.620452.qcow2` image. Before setup,
the guest had no regular user or Aska state. The image already provided boot,
networking, OpenSSH, sudo and the guest agent. Cloud-init supplied private test
credentials for the initial root console; this was not a cloned desktop.

The separate 32 GiB overlay used four vCPUs, 4 GiB RAM, UEFI, a serial console,
and user-mode networking with a loopback-only SSH forward. The existing
playground and backing image were preserved. A full Arch upgrade and reboot
prepared kernel `7.3.4-arch1-2` before Aska installed its selected packages.

## Source

The initial source archive contained 159 working-tree files based on
`de31fd7c21ea4a35fc6bc918e0329386d2ee12c2`, including the uncommitted account
default and install lifecycle changes. Its SHA256 was
`b04231b7aceabfbd34c740f278fc31d1dd9bc6de9fd4c926c94cf0a60572bb13`.
All archive files matched their manifest inside the guest before and after
testing. The 42 operational scripts also matched the final workspace; that
manifest's SHA256 was
`e0d682aaa89f1212589c0805b5bd3d429aa43b4bbbd6eeb8e5a2c622aecc0b38`.
Documentation and additional local regression tests were finished afterward.

## Actual installation and recovery checks

The first install ran through a password-authenticated root serial console:

```sh
./setup.sh --user installtest --desktop niri --preset vm security --plan
./setup.sh --user installtest --desktop niri --preset vm security --apply
./setup.sh --user installtest --desktop niri --preset vm security --verify
```

Pacman's confirmation and the new account's password prompts were answered
interactively. Later checks used fresh password logins as `installtest` and
password-protected sudo, omitting `--user` to exercise caller detection.

| Check | Result |
| --- | --- |
| Normal apply | Created the user, installed Niri/security/VM selections, verified them, locked root's password and finalized without `--confirm`. No pending transaction or active timer remained; `last-apply` selected the saved backup. |
| Caller detection | Ordinary preview selected `installtest`; commands through sudo selected the same user. |
| Cold boot | Clean poweroff/start without seed media changed the boot ID. Fresh user login, sudo and selected-profile verification passed. |
| Completed rollback after reboot | `--rollback` succeeded. Desktop and UFW services stopped, the rollback target cleared, and the user's sudo rule, password, managed identity and personal sentinel file remained. Root stayed locked and installed packages remained. |
| Real timer expiry | `--apply --require-confirmation` armed the real ten-minute systemd timer. It was left unconfirmed until it fired; pending state cleared, prior configuration returned, and password-required sudo still worked. |
| Apply failure | A separate source copy injected a verification failure. Ordinary apply returned failure and immediately restored configuration without an active timer. SHA256 checks matched the prior sudo, greetd and UFW files. |
| Optional confirmation | Omitting the VM preset from `--confirm` was rejected without clearing pending state. Matching confirmation completed installation and cancelled the timer; verification passed. |
| Delayed watchdog | Invoking the completed transaction's saved script without `--manual` did nothing. Verification still passed. |
| Rollback after confirmation | Manual rollback restored the prior file hashes and preserved sudo. A second rollback was rejected because the completed target had been consumed. |
| Final reapply | Ordinary apply finished again without confirmation, with active greetd/UFW/guest-agent services, a retained completed backup, no pending/confirming state, no active timer and no failed system units. |

The first post-cold-boot harness assumed `multi-user.target` and exited after
successful rollback and sudo checks because this cloud image used
`graphical.target`. The reusable harness now compares the saved target; the
follow-up access and restored-service checks passed. No production workaround
was needed for that test assertion.

Versions included Niri `26.04-1`, systemd `262.2-1`, sudo `1.9.17.p2-7`, greetd
`0.10.3-2` and UFW `0.36.2-7`. The sole regular account was `installtest`, UID
1000, with `/home/installtest`.

## Automated checks and retained evidence

All 146 repository tests passed. Coverage includes ordinary completion,
optional confirmation, completed and pending rollback, previous metadata,
administrator preservation, stale backups/watchdogs, interrupted completion
and retry, and failures before and after the completion boundary. Bash syntax
checks and `git diff --check` passed.

Ignored `.local/install-lifecycle-20261116/` retains the source archive and
manifests, private credentials, serial transcripts, timer properties and
journal, source verification and final state. The guest was shut down cleanly;
the retained overlay is
`/mnt/aska-playground/aska-linux/install-lifecycle-20261116/test.qcow2`.
Its offline `qemu-img check` passed, and the pristine backing image's SHA256
was unchanged.

This validates installation and recovery on fresh Arch. It does not repeat
the live-ISO disk installation or validate graphical rendering, physical
hardware, or remote SSH/firewall lockout behavior. User login and sudo were
tested through the serial console; the SSH preset was not selected.
