# AppArmor

The optional `apparmor` preset installs AppArmor, enables its profile loader
and, where needed, adds the kernel parameter that turns AppArmor on. It
requires only `base`.

```sh
aska setup --user alex --preset apparmor --plan
sudo aska setup --user alex --preset apparmor --apply
sudo reboot
sudo aska verify
```

AppArmor confines only programs that have a loaded profile. Arch packages
ship few profiles, so most desktop applications keep running unconfined; the
preset gives you the mechanism and the stock profiles from the `apparmor`
package, not a hardened desktop. With the [`docker`](docker.md) preset, Docker
applies its `docker-default` profile to containers once AppArmor is active.

## What setup changes

- Installs `apparmor` and enables `apparmor.service`, which loads the profiles
  in `/etc/apparmor.d` at boot.
- If AppArmor is not yet active in the running kernel, appends one `lsm=`
  parameter to every systemd-boot entry that boots this root filesystem.

The Arch kernels include AppArmor but leave it off, so the parameter is
required. Aska builds it from the modules the running kernel reports in
`/sys/kernel/security/lsm`, drops the built-in `capability`, and inserts
`apparmor` before `bpf`. The plan prints the exact value; for example:

```text
lsm=landlock,lockdown,yama,apparmor,bpf
```

If AppArmor is already active, setup leaves boot entries alone and only
enables and starts the service.

## When setup stops

Setup changes nothing and tells you to add the parameter yourself when:

| Situation | Why |
| --- | --- |
| The system did not boot with systemd-boot (GRUB, Limine, rEFInd, BIOS) | Aska edits only systemd-boot entries |
| `/etc/kernel/cmdline` exists | Entries are generated from it, so an edit would be overwritten |
| The system booted a unified kernel image | Its command line is embedded in the image |
| An entry already has `lsm=` without `apparmor`, or any `security=` or `apparmor=` parameter | Aska does not rewrite security parameters it did not add |
| An entry is unreadable or has CRLF line ends | An appended parameter would not reach the kernel |
| SELinux or Smack is active | They and AppArmor cannot run together |
| No entry boots this root filesystem | There is nothing to edit |
| `apparmor.service` is masked | Someone turned it off on purpose |
| The kernel was built without AppArmor | The parameter would do nothing |

For GRUB, add the parameter to `GRUB_CMDLINE_LINUX_DEFAULT` in
`/etc/default/grub`, run `grub-mkconfig -o /boot/grub/grub.cfg` and reboot.
Then apply the preset: with AppArmor active it installs the package and
enables the service without touching the boot loader.

## Checking it

`aska verify` reports one of two states:

- Before the reboot: `AppArmor configured; reboot to activate it.` Every entry
  for this root carries the parameter and the service is enabled.
- After the reboot: AppArmor is active, the service is running, and the
  number of loaded profiles.

It fails if the kernel was booted with `apparmor` in `lsm=` and AppArmor is
still not active. If it still reports "reboot to activate it" after a reboot,
the machine started from an entry Aska did not edit, such as a unified kernel
image or an entry for another root.

`sudo aa-status` lists the loaded profiles and the processes they confine.
`aa-complain`, `aa-enforce` and `aa-disable` switch a single profile's mode.
Denials are in the kernel log: `journalctl -k -g 'apparmor="DENIED"'`.

A wrong `lsm=` value does not stop the machine booting; the kernel ignores
names it does not know. To boot once without AppArmor, press `e` on the entry
in the boot menu and add `apparmor=0`.

## Rollback

`aska setup --rollback` removes only the exact `lsm=` token that apply added,
so later edits to the entries are kept, and restores the earlier enablement of
`apparmor.service`. An entry that already carried the parameter is left as it
was, including one a previous apply edited. The package stays installed.

Profiles that are already loaded stay loaded until the next reboot, because
stopping the service does not unload them. Run `sudo aa-teardown` to unload
them at once.

The 10-minute rollback timer cannot protect this change, because the parameter
takes effect only after a reboot. Run the rollback yourself if AppArmor causes
trouble, then reboot.

## Validation status

Unit tests cover:

- Building the `lsm=` value from several kernel module lists.
- Telling apart entries that lack the parameter, carry it, or need review.
- Appending the parameter once and recording it.
- Rollback restoring an entry byte for byte, including tabs, repeated spaces
  and file mode, and keeping later edits.
- Each case in which setup stops, with the host checks replaced by stubs.
- That the recovery handler is standalone.

Not yet validated in a VM:

- Apply, reboot and verify on an Arch system.
- Login, screen unlock and `sudo` with the stock profiles enforced.
- The EFI variable checks for systemd-boot and unified kernel images.
- Rollback after the reboot.
- The combination with `docker` and with `hibernate` on a busybox initramfs.
