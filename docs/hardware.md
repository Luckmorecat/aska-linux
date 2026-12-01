# Physical hardware

Aska targets physical x86-64 Arch machines. The VM playground provides repeatable
bootstrap and recovery tests; it does not establish physical GPU compatibility.
Install and boot Arch with working storage and networking before using
`setup.sh`. Let the `gpu` preset choose the GPU packages, or select them
explicitly.

## Automatic choice

The `gpu` preset, which is part of `recommended`, reads the display devices on
the PCI bus and installs the packages for what it finds. It installs them after
the full package upgrade, with pacman's usual confirmation. The preview lists
each device it found and the packages it would install.

| Detected | Packages |
| --- | --- |
| AMD GPU | `linux-firmware-amdgpu`, `mesa`, `vulkan-radeon` |
| AMD GPU bound to the older `radeon` driver | `linux-firmware-radeon`, `mesa` |
| Intel GPU | `mesa`, `vulkan-intel`, `intel-media-driver` |
| NVIDIA GPU, Turing or newer, with Arch's `linux` kernel installed | `nvidia-open`, `nvidia-utils` |

A machine with two GPUs, such as a laptop with Intel and NVIDIA graphics, gets
both sets. Display routing and render offload still need your own setup.

The preset differs from `hardware-amd` and `hardware-nvidia` in these ways:

- It adds the matching `lib32-` libraries only when `[multilib]` is already
  enabled. Otherwise it leaves them out and says so, instead of stopping.
  Enable `[multilib]` and apply again to add them.
- It decides whether an NVIDIA GPU is Turing or newer from the PCI device ID:
  IDs from `0x1e00` upward count as supported. For an older NVIDIA GPU, or when
  the `linux` kernel is not installed, it installs no NVIDIA driver and prints
  a note. The machine keeps the driver it already uses.
- In a virtual machine, or when it finds no AMD, Intel or NVIDIA display
  device, it does nothing and says why.

The preset only installs packages. It removes nothing, so a driver you
installed yourself stays. Verification fails if a chosen package is missing.
The device ID rule and the driver sets are not yet tested on physical hardware.

## Explicit selections

Select `hardware-amd` or `hardware-nvidia` when you want a fixed package set
that always includes the 32-bit libraries. You can combine either with `gpu`.

## GPU selections

| Preset | Packages | Supported starting point |
| --- | --- | --- |
| `hardware-amd` | `linux-firmware-amdgpu`, `mesa`, `vulkan-radeon`, `lib32-mesa`, `lib32-vulkan-radeon`, `pciutils` | Modern AMD GPUs supported by the installed kernel's `amdgpu` driver, including the RX 9060 XT |
| `hardware-nvidia` | `nvidia-open`, `nvidia-utils`, `lib32-nvidia-utils`, `pciutils` | NVIDIA Turing and newer GPUs supported by the current driver, with Arch's standard `linux` kernel installed and selected for boot |

Both depend on `base`. Neither installs Hyprland automatically. Shared packages
such as Mesa are deduplicated when combined with `desktop-hyprland`. Both GPU
presets can be selected for a machine with AMD and NVIDIA graphics, but display
routing and render offload still need machine-specific configuration and testing.

Both require `[multilib]` to be enabled before preview/apply because their GPU
stacks include 32-bit libraries, even without the `game` preset. Follow
[multilib preparation](gaming.md#enable-multilib-first); the runner checks the
repository without changing pacman configuration.

Choose by **GPU**, independently of CPU vendor. These presets do not select CPU
microcode, Wi-Fi firmware, or other device firmware. Install the appropriate
firmware for the rest of the machine during Arch installation; `linux-firmware`
is the broader firmware selection. CPU microcode is a separate installation
choice (`amd-ucode` or `intel-ucode`).

AMD's kernel driver is already part of Linux. The preset supplies Radeon
firmware, 64/32-bit Mesa OpenGL, and RADV Vulkan. It does not select the legacy
`radeon` stack or configure older GPUs that need special kernel parameters.

The NVIDIA preset uses the open kernel modules with NVIDIA's matching 64/32-bit
userspace and GSP firmware. GTX 16-series and RTX 20-series onward are examples of Turing
or newer hardware. Older Maxwell/Pascal/Volta GPUs are outside this preset.
Check the current upstream supported-device list before selecting it; this preset
does not infer GPU generation from PCI IDs or claim compatibility from package
installation alone.

`nvidia-open` is built for Arch's `linux` kernel. The runner refuses this preset
if that package is absent, avoiding an implicit second-kernel installation.
If multiple kernels are installed, boot `linux` to use this preset's driver.
For `linux-lts` or custom kernels, configure a matching driver separately
(`nvidia-open-lts`, or `nvidia-open-dkms` with headers for each target kernel).
Omit `hardware-nvidia` in that case. Migrating an existing legacy/DKMS driver
installation is a separate package migration, not handled by this preset.

The presets use Arch package configuration and installation hooks. They do not
force global graphics environment variables, unload a running driver, change
bootloader options, or write an Xorg configuration. NVIDIA's package defaults
provide DRM modesetting and blacklists for conflicting in-kernel drivers.
Custom initramfs configurations must include the distribution's module settings;
if an old driver remains embedded, rebuild the images with the installation's
initramfs generator before rebooting. With mkinitcpio, use `sudo mkinitcpio -P`.
Review package-hook errors rather than booting an image that failed to rebuild.

## Apply

For an AMD desktop, from a text console such as Ctrl+Alt+F2:

```sh
./setup.sh --user alex --preset security --preset desktop-hyprland --preset hardware-amd --plan
sudo ./setup.sh --user alex --preset security --preset desktop-hyprland --preset hardware-amd --apply
```

Replace `hardware-amd` with `hardware-nvidia` for supported NVIDIA hardware.
Use your real account name. Test a fresh console login and password-protected
sudo after apply completes. The new GPU driver may require a reboot before
graphical login works; reboot and repeat all selections with `--verify`.
If you opted into `--require-confirmation`, use console access to test login
and run the matching `--confirm` within ten minutes, before rebooting.

The runner checks installed packages and managed configuration. It does not
claim to test rendering. Package installation and upgrades, including drivers,
firmware and package-generated boot images, are outside the access-configuration
rollback. Keep console access and an Arch installation medium available for
driver recovery; see [maintenance and recovery](maintenance-recovery.md).

## Validate on the target

After reboot, inspect the GPU and bound kernel driver:

```sh
lspci -nnk | grep -A3 -E 'VGA|3D|Display'
journalctl -b -k | grep -Ei 'amdgpu|nvidia|nouveau|nova|drm|firmware'
```

Expect `amdgpu` for the supported AMD device, or `nvidia` for the supported NVIDIA
device. On NVIDIA, also run `nvidia-smi` and
`cat /sys/module/nvidia_drm/parameters/modeset` (expect `Y`).

Test graphical login, native monitor resolution/refresh rate, multiple monitors
when present, screen sharing, and suspend/resume. For a rendering check, install
diagnostic tools with `sudo pacman -Syu mesa-utils vulkan-tools`, then run
`eglinfo` and `vulkaninfo --summary` inside the desktop session. Confirm the
intended GPU is available rather than only a software renderer. Hybrid machines
need checks for each intended rendering/display path.

Hardware presets include the GPU's 32-bit libraries. Add the independent
[`game` preset](gaming.md) for Steam, Gamescope and game tools. NVIDIA's
`lib32-nvidia-utils` must match `nvidia-utils`; keep both updated together with
the normal full-system upgrade.

Repository tests cover preset composition and the NVIDIA kernel prerequisite.
Physical AMD/NVIDIA rendering and power-management acceptance remain pending;
the host's working Omarchy drivers are not an Aska installation test.

## Upstream references

- [Arch graphics stack](https://wiki.archlinux.org/title/Graphics_processing_unit)
- [Arch AMDGPU](https://wiki.archlinux.org/title/AMDGPU)
- [Arch NVIDIA](https://wiki.archlinux.org/title/NVIDIA)
- [Arch nvidia-open package and kernel dependency](https://archlinux.org/packages/extra/x86_64/nvidia-open/)
- [NVIDIA supported GPUs and matching firmware/userspace](https://github.com/NVIDIA/open-gpu-kernel-modules)
- [Hyprland NVIDIA guidance](https://wiki.hypr.land/nvidia/)
