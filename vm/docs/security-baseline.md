> This guide records the SSH-enabled playground policy. For a local desktop,
> use `--preset security` without SSH options: it opens no inbound ports.
> Remote commands using `setup.sh` now also require `--preset ssh`.
> The legacy `setup-security.sh` wrapper selects both. See [bootstrap](../../docs/bootstrap.md).

# Security baseline

The reusable `security` preset adds UFW to a booted Arch system and includes the
`base` administrative-access preset. It is verified inside `aska-vm`; that
guest's firewall is separate from the host's UFW/libvirt NAT configuration.
See [the bootstrap guide](../../docs/bootstrap.md) for a fresh installation. No VM hostname
or old installation marker is required by the reusable runner.

## Package layers

- `packages/arch-base.txt` contains the common bootable packages.
- `packages/presets/vm.txt` adds `qemu-guest-agent` for QEMU/KVM integration.
  During a fresh VM installation, select it with
  `vm/install/install-base.sh --preset vm --user alex`. Without the VM preset,
  the common base does not install the guest agent. The existing VM retains its agent.
- `packages/security.txt` contains `ufw`. Installing a firewall package is not
  sufficient: its rules and boot service are configured by `setup.sh --preset security`.

The setup uses `pacman -Syu --needed` with a normal transaction confirmation.
This upgrades the guest as needed alongside installing UFW, avoiding a partial
Arch upgrade. Manifests are package selections, not version locks.

## Firewall policy

| Direction | Default |
| --- | --- |
| Incoming | Deny |
| Outgoing | Allow |
| Routed | Deny |

IPv6 filtering is enabled as well as IPv4. The only explicit user allow rule is
TCP port 22 from one supplied IPv4 address. This VM currently sees its host SSH
client as `192.168.122.1`, verified using `SSH_CONNECTION`; the rule does not
allow the entire virtual subnet. No IPv6 SSH exception is installed.

Standard UFW before-rules remain, including loopback, established/related
traffic, DHCP, selected ICMP/IPv6 control traffic, and its default multicast
discovery exceptions. A default incoming deny is not a replacement for reviewing
those rules. Low-volume, rate-limited UFW kernel logging is enabled.
UFW may display routed traffic as `disabled` while kernel forwarding is off;
the configured forwarding policy and IPv4/IPv6 FORWARD chains still deny it.

The script refuses an existing unmanaged UFW policy and an active or enabled
nftables/firewalld service. It never resets the firewall or removes unrelated
packages. A repeat apply uses the same source address and verifies the expected
single SSH rule; changing that address requires a reviewed migration.

## Apply in stages

Copy the entire repository into the target, preserving its relative paths.
The examples assume an existing admin account and a checkout in `~/aska-linux`.
For a new admin, supply its public key as described in the bootstrap guide.
First confirm your client address with `printf '%s\n' "$SSH_CONNECTION"`.

```sh
cd ~/aska-linux
./setup.sh --preset security --preset ssh --plan --ssh-from 192.168.122.1 --require-confirmation
sudo ./setup.sh --preset security --preset ssh --apply --ssh-from 192.168.122.1 --require-confirmation
```

These remote-access examples opt into timed confirmation. Ordinary apply
finishes after verification without a timer. The plan is read-only. Apply
backs up managed SSH/sudo/UFW settings under
`/var/lib/aska/backups`, then schedules a rollback in 10 minutes before changing
policy. It adds the SSH allow rule before enabling UFW and enables `ufw.service`
at boot. If setup fails or is not confirmed, rollback restores the previous
managed configuration and service state. It does not undo package upgrades or
remove accounts/keys; see the bootstrap guide for the recovery boundary.

Open a **new** SSH connection from the host, without connection multiplexing.
Keeping the original SSH session alive does not prove new connections work.
In the fresh connection, inspect and confirm before the timer expires:

```sh
cd ~/aska-linux
sudo ./setup.sh --preset security --preset ssh --confirm --ssh-from 192.168.122.1
```

Confirm checks firewall state and existing SSH/sudo settings, then cancels the
timer. Manual `--rollback` remains available for the latest completed apply,
including after reboot, while retaining the primary user's sudo access.
The transient rollback timer does not survive reboot, so timed confirmation
must happen before rebooting. Do not edit or delete the pending state under
`/var/lib/aska` to bypass this step. Use the same preset selections for apply
and confirm; if the VM preset was also selected, repeat it in both operations.

Record `cat /proc/sys/kernel/random/boot_id`, reboot using guest admin sudo,
and reconnect. Check the boot ID changed, then run:

```sh
sudo ./setup.sh --preset security --preset ssh --verify --ssh-from 192.168.122.1
```

Verify checks active/enabled UFW, incoming/outgoing/routed defaults, the expected
SSH exception, IPv4/IPv6 kernel chain policies, active SSH, effective SSH
restrictions, locked root password, the admin password and sudo rule. Separately
inspect `systemctl --failed`, listening sockets, and working networking.
Verification does not reboot or change firewall policy.

`scripts/setup-security.sh` is a compatibility wrapper around this same
runner with `--preset security --preset ssh`. Copying only that wrapper is insufficient.
The earlier confirmed VM firewall is adopted only when its known single SSH
source rule matches; other existing firewall policies require review.

The SSH configuration allows only the primary user selected with `--user NAME`
(defaulting to the sudo caller or current user). Authentication requires a public
key and root login remains disabled. Extra users are managed manually outside this bootstrap. Account
passwords and private keys are never included in the scripts. Per-user secret stores, graphical locking, disk
encryption, boot security, and broader recovery are later milestones.

## Verification record

Verified on 11 November 2026:

- UFW `0.36.2-7` installed, active, and enabled at boot.
- A fresh public-key SSH connection from `192.168.122.1` succeeded before
  confirmation. The rollback was cancelled before reboot.
- The guest rebooted: boot ID changed from
  `1b4c50e7-6ea5-47c4-8941-0d2ebbb626be` to
  `58648e91-cf2b-4475-96fd-324ce8e09d91`.
- A fresh SSH connection and password-authenticated admin sudo worked after
  reboot. Firewall policy, effective SSH restrictions, locked root password,
  admin sudo configuration, and system health checks all passed.
- A temporary TCP listener was reachable within the guest, but connections to it
  from the host timed out. The guest kernel recorded the matching `UFW BLOCK`
  packets, demonstrating filtering rather than a missing listener. The temporary
  listener was removed afterwards; only SSH TCP listeners remain.
- Outbound DNS resolution and HTTPS HTTP 200 worked after reboot.
- IPv4 and IPv6 INPUT/FORWARD policies were DROP; OUTPUT was ACCEPT. The host
  bridge has no IPv6 address, so IPv6 was checked through rules and kernel policy,
  without a remote IPv6 packet test.
- Reapplying and confirming the script preserved a single SSH rule. No rollback
  timer remains armed. The QEMU guest agent remains active in this VM.
- The reusable runner later repeated preview, apply, restoration from backups,
  fresh SSH/sudo confirmation, and reboot checks successfully. See
  [the bootstrap verification record](../../docs/bootstrap.md#validation).

The initial audit expected lowercase OpenSSH option names; this version prints
mixed-case names. Its failure was identified, the prior firewall was restored,
and the audit was corrected to normalize case before reapplication. SSH policy
was unchanged throughout that correction.

Machine-local evidence is in `.local/security-apply-autonomous.log`,
`.local/security-before-reboot.txt`, `.local/security-after-reboot.txt`,
`.local/security-network-verification.txt`, `.local/security-repeat-apply.log`,
and `.local/security-final.txt`. Logs, credentials, and guest staging files are
excluded from Git. The verification helper used the user-authorized VM password
through standard input without saving it in scripts or logs.

## References

- [UFW commands and default rules](https://man.archlinux.org/man/ufw.8.en)
- [Arch guidance on partial upgrades](https://wiki.archlinux.org/title/System_maintenance#Partial_upgrades_are_unsupported)
- [QEMU guest agent](https://www.qemu.org/docs/master/interop/qemu-ga.html)
