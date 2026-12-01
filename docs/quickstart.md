# Quick start

From a freshly installed Arch system to a working desktop. This page is the
short path; the [bootstrap guide](bootstrap.md) covers remote setup, timed
confirmation, repeat runs and every edge case.

## Before you start

- A booted x86-64 Arch installation with networking. Aska does not partition
  disks or install the bootloader, kernel or network manager.
- A text console such as **Ctrl+Alt+F2**. The first desktop apply refuses tty1
  because the login greeter takes that console over.
- For `game`, `hardware-amd` or `hardware-nvidia`:
  [enable multilib first](gaming.md#enable-multilib-first).

## 1. Install the CLI

Download the package and its checksum from the
[latest release](https://github.com/Luckmorecat/aska-linux/releases/latest),
check it, and install it:

```sh
base=https://github.com/Luckmorecat/aska-linux/releases/latest/download
curl -fLO "$base/aska-cli-x86_64.pkg.tar.zst" -fLO "$base/SHA256SUMS"
sha256sum --check --ignore-missing SHA256SUMS
sudo pacman -Syu
sudo pacman -U ./aska-cli-x86_64.pkg.tar.zst
```

While the repository is private, `curl` cannot fetch release files. Use an
authenticated GitHub CLI instead of the `curl` line:

```sh
gh release download --repo Luckmorecat/aska-linux \
  --pattern aska-cli-x86_64.pkg.tar.zst --pattern SHA256SUMS
```

See [release downloads](cli.md#install-a-package) for what the checksum does
and does not prove, and [local builds](cli.md#build-and-inspect-locally) for
building the package yourself.

## 2. Choose

```sh
aska setup --list-desktops
aska setup --list-presets
```

Pick one desktop and any presets. `recommended` is a sensible default: it adds the
firewall, routine upkeep, CPU microcode and the GPU drivers for the graphics it
detects (see [upkeep](upkeep.md) and [hardware](hardware.md)). Add
[`swap-zram`](swap.md) if the machine has no swap; the Arch installer usually
sets up zram swap already. Add `vm` only on QEMU/KVM.

## 3. Preview, then apply

Replace `alex` with your account. Setup creates it if it does not exist and
prompts for its password.

```sh
aska setup --user alex --desktop hyprland-waybar --preset recommended --plan
sudo aska setup --user alex --desktop hyprland-waybar --preset recommended --apply
```

The preview changes nothing. Apply runs a full `pacman -Syu`, installs the
selection, backs up the configuration it manages, and verifies the result.
On a physical machine, pacman also asks to install the CPU microcode package
and the GPU drivers right after the upgrade; both take effect at the next boot.

Three things apply does that you should expect:

- It **locks the root password**. Your account's password-protected sudo
  becomes the way to administer the machine.
- It sets your home directory to mode `0700`.
- It records the selection, so later commands do not need it repeated.

## 4. Check, reboot, verify

Keep the console open. On another console or at the greeter, log in as your
user and check sudo:

```sh
sudo -k && sudo -v
```

Then reboot and verify the saved selection:

```sh
sudo aska verify
```

## Afterwards

| To | Run |
| --- | --- |
| Check the installed selection | `sudo aska verify` |
| Preview or reapply the same selection | `sudo aska setup --plan`, `sudo aska setup --apply` |
| Add something | Repeat the full selection with the addition, for example `sudo aska setup --user alex --desktop hyprland-waybar --preset recommended docker --apply` |
| Update the system and installed components | `aska update --plan`, then `sudo aska update` |
| Undo the latest apply's configuration | `sudo aska setup --rollback` |

Naming `--desktop`, `--preset` or `--ssh-from` replaces the saved selection
for that command, so give the whole selection when you change it. Leaving a
preset out never uninstalls it, and switching desktops is not supported.
Rollback restores managed configuration and services; it does not undo package
upgrades or remove accounts.

## If something stops

| Message | What to do |
| --- | --- |
| `Use a booted, installed Arch system` | Run on installed Arch, not the live ISO or another distribution. |
| Desktop apply refuses tty1 | Switch to **Ctrl+Alt+F2** and rerun. |
| `conflicts with installed package` | Another desktop is installed; Aska does not migrate between them. |
| Running kernel modules are unavailable | The upgrade replaced the kernel. Reboot, then preview and apply again. |
| `A saved setup exists but only root can read it` | Use `sudo`, or name the selection explicitly. |
| Multilib errors | [Enable multilib](gaming.md#enable-multilib-first), then rerun. |

Next: [desktop guides](../README.md#choose-a-desktop),
[remote setup with SSH](bootstrap.md#preview-then-apply),
[maintenance and recovery](maintenance-recovery.md).
