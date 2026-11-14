# Modular setup validation

Validated on 14 November 2026 against the modular refactor based on
`9a57ae3c65a03bd714651a9fa40835b2df2f5fd7`. The source manifest SHA256 is
`21ebd10cef46162248809435d3b73fb33b72a50fb18fe5626eb3a144e92bbebe`. The source files delivered to the guest matched that manifest
before setup and after the recovery drills. This record covers the lifecycle
contract in [the module guide](../../docs/modules.md).

## Fresh Arch baseline

A new independent blank 80 GiB qcow2 disk was installed through the repository's
`partition-vm.sh`, `install-base.sh --preset vm --user alex`, and chroot
configuration scripts. The guest used UEFI, KVM, four vCPUs, 6 GiB RAM,
virtio-vga-gl, a dedicated guest-agent channel and localhost-only user-network
forwarding. The existing playground and earlier test disks were not used as
installation sources or targets.

The November Arch ISO's detached signature verified against the release key
`3E80CA1A8B89F69CBA57D98A76A5EF9054449A5C` from the host's Arch package keyring.
ISO SHA256:
`01bcdcf01af2f7d58f2794899c834770d25c9bfc945bd092b32bb66672a4a216`.
The readable local copy of that signed ISO was used because the external copy's
file ACL did not permit access by the test process.

Temporary key-only SSH existed in the live installer for transferring source.
It was not copied to the installed system. The first disk-only boot had Arch
kernel `7.3.4-arch1-1`, no `/var/lib/aska`, no desktop templates, no user `.ssh`
directory, and no OpenSSH, Hyprland, Chrome, greetd or UFW packages. The initial
system had no failed units.

## Setup and access checks

| Check | Evidence |
| --- | --- |
| Read-only planning | Both normal-user and root plans preserved package selections, sync database hashes and service definitions; no Aska state/configuration was created |
| Local-only apply | Actual `security`, `desktop-hyprland` and `vm` apply completed through a fresh local password login and password-required sudo, with primary user `alex` |
| Installation boundary | The real apply log shows Chrome installation finishing before `aska-bootstrap-rollback.timer` activation |
| Access confirmation | A second fresh local password login and password-required sudo succeeded before matching `--confirm` |
| Graphical login | Password authentication at tuigreet opened Hyprland; the captured desktop was visually inspected |
| Desktop session | Graphical-session, PipeWire, WirePlumber, polkit and Hyprland portal units were active; new-profile HTML/HTTP/HTTPS defaults selected Chrome |
| Reboot | Full `--verify` passed after reboot; no TCP listening socket or failed system unit existed in the local-only state |
| Reapply | The same selections applied successfully with existing packages and configuration |
| Standalone rollback | After changing managed files and renaming the checkout away, the saved rollback restored every backed-up file; no SSH files/service were included in the local-only transaction |
| Failed configure hook | An isolated copy inside the guest deliberately changed greetd configuration then failed; automatic EXIT recovery restored configuration/firewall and cleared pending state; original source remained unchanged |
| Explicit SSH | Opt-in installed OpenSSH and exactly one source-limited exception for the VM host; a host key pinned through the guest agent allowed a fresh key login and password-required sudo confirmation |
| SSH omission | A base-only apply/rollback preserved SSH configuration, authorized keys and sshd PID; removing or changing the managed firewall source was refused |
| Root access | SSH as root was rejected; the normal profile verifies root password locking |

The console helper initially sent uppercase password characters without Shift,
causing an expected authentication rejection. Correcting that test helper made
graphical login pass; no product source change was needed.

## Watchdog and final state

The full profile's unmodified ten-minute watchdog passed natural expiry. It was
armed at guest monotonic 162.196599 seconds; systemd started recovery at
762.849366 seconds, after 600.653 seconds. Recovery completed at 764.456950
seconds. No shortened timeout or manual trigger was used. Harmless markers in
sudo/greetd configuration disappeared, every saved file matched its backup,
and the pending transaction and timer cleared while the checkout was unavailable.
After returning the checkout to its original path, source hashes, full preset
verification and system health passed.

The base installer initially locks root. A separate boundary drill therefore
set a random root password generated privately inside this disposable guest.
Root stayed in password state `P` after apply, and `--verify` correctly refused
completion until access confirmation. A fresh SSH login and password-required
sudo followed by `--confirm` changed root to locked state `L`.

The final guest passed full verification with `security`, `desktop-hyprland`,
`vm` and explicit `ssh`, no pending transaction, no active rollback timer, no
failed system or user units, and unchanged source hashes. Graphical password
login still worked; Chrome had also rendered successfully in the real session,
with no Hyprland configuration errors. Versions included Hyprland `0.57.2-1`,
Chrome `157.0.8103.78-1.1`, greetd `0.10.3-2` and UFW `0.36.2-7`.

The disposable guest was cleanly powered off and its offline qcow2 integrity
check found no errors. The original playground remained running with its same
process identity; its live disk was not hashed or opened for validation. The
separate test disk and launch helper are retained. From the repository, restart
only this guest with `python .local/modular-setup/vm/start-vm.py` when host KVM,
render and external-storage access are available.

All 66 automated tests passed again, all 21 maintained Bash files passed syntax,
and `git diff --check` passed. The real GPG test needs host
permission for its temporary agent. No product code changed during VM testing.

## Evidence and scope

Raw logs, screenshots, source manifest, dedicated credentials and launch helpers
are ignored under `.local/modular-setup/vm/`. The disposable disk is kept in its
own `modular-setup-20261114` directory on the external playground filesystem.
The guest uses its own UEFI state, sockets, PID file and localhost ports; no test
command targets the existing running playground or its disk.

This is VM integration evidence. Physical AMD/NVIDIA hardware, suspend/resume,
Wi-Fi and real audio devices are not claimed as tested. Package changes remain
outside configuration rollback. The final test guest is retained powered off for inspection.
