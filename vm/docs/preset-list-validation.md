# Multiple preset names in a clean Arch VM

Validated on 16 November 2026 in a new QEMU/KVM guest backed by the pristine
official `Arch-Linux-x86_64-cloudimg-20261101.620452.qcow2` image. The guest had
no Aska state, `presettest` account, desktop, Steam, UFW or AMD graphics packages
before preparation. Cloud-init provided a private root console password and
test SSH key; OpenSSH, sudo and the QEMU guest agent were already in the image.

The disposable 32 GiB overlay is retained at
`/mnt/aska-playground/aska-linux/preset-list-validation-20261116/test.qcow2`.
It used four vCPUs, 4 GiB RAM, UEFI, a serial console, a guest-agent channel and
user-mode networking with a loopback-only SSH forward. The source image and
existing playground VM were preserved.

## Source and preparation

The archive contained all 146 tracked files from the working tree based on
`ed1445ccc79188432e76cf1fe2874711a0f3900b`, including the uncommitted preset-list
parser, help, documentation and regression-test changes. Archive SHA256:
`7a1cfa98f1a80442e56347eb7710261ef0a59a6d2e47eab37170e291b1ca79ca`.
Every included guest file matched its source manifest before and after testing.
This validation record and its navigation links were added afterward.

Multilib was enabled explicitly in the guest. A full Arch upgrade and reboot
prepared the running `7.3.4-arch1-2` kernel before invoking Aska. No selected
gaming, firewall or AMD package was installed by that preparation. The cloud
image's wait for network time was released by stopping
`systemd-time-wait-sync.service` inside the disposable guest on each boot.

## Actual runner checks

From a password-authenticated root serial console, the real runner executed:

```sh
./setup.sh --user presettest --preset game hardware-amd security vm --plan
./setup.sh --user presettest --preset game hardware-amd security vm --apply
```

Pacman's installation confirmation and the new user's password prompts were
answered interactively. A fresh serial login as `presettest` then authenticated
password-required sudo and completed confirmation using mixed syntax:

```sh
sudo ./setup.sh --user presettest --preset game hardware-amd --preset security vm --confirm
sudo ./setup.sh --user presettest --preset game hardware-amd security vm --verify
```

| Check | Result |
| --- | --- |
| Grouped versus repeated flags | JSON plans matched byte for byte, including request, resolved selection, modules and package origins. |
| Resolution | `base game hardware-amd security vm`; all 24 unique selected packages present. |
| Preview | Completed before apply without creating Aska state or the primary account. |
| Apply | Installed the selected packages, created the primary account and armed the rollback timer. |
| Wrong confirmation | Omitting `vm` was rejected with `Presets do not match pending setup`; the pending transaction remained. |
| Mixed-syntax confirmation | Accepted the equivalent selection, cancelled rollback and locked the root password. |
| Access | Fresh local password login and password-required sudo passed. |
| Reapply and rollback | Both succeeded. SHA256 checks confirmed exact restoration of the sudo rule and four UFW files. Selected packages remained installed. |
| Invalid selection | Missing preset values, an unknown name within a list and conflicting desktop names returned failing JSON reports inside the guest. |
| Cold boot | Full poweroff/start without seed media changed the boot ID; grouped-preset verification passed again. |

The final state had active UFW and QEMU guest-agent services, no inbound UFW
exceptions, no failed system units, no pending/confirming transaction and no
active rollback timer. No complete desktop was selected or installed.

This validates real package installation and the runner lifecycle. The VM has
no physical AMD GPU, so AMD rendering and firmware behavior were not tested.
Steam, Gamescope and other gaming applications were not launched in this run.

Ignored `.local/preset-list-validation-20261116/` retains the source archive and
manifest, initial package inventory, matching JSON plans, serial transcripts,
pre/post-cold-boot verification, private test credentials and VM helpers. The
guest was shut down cleanly after validation; its offline image passed
`qemu-img check`, and the backing image's SHA256 remained unchanged.
