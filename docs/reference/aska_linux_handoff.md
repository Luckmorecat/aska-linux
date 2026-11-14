# aska_linux project handoff

> Historical design reference. The user superseded the fixed four-account model
> on 14 November 2026: Aska now provisions one configurable sudo user, and extra
> users are managed manually. Role-specific desktop/autologin assumptions below
> are not current requirements. See the README and bootstrap guide.

Date: 11 November 2026

## Build vision from Building Lean Linux Setup

Build a personal Arch-based Linux environment because Omarchy feels bloated. Keep the convenience of a complete desktop while making the installed software, configuration, and background services deliberate and understandable. Start with a solid, safe core that can grow with actual needs.

The proposed approach was **minimal Arch + Hyprland, configuration managed in Git, and selectively installed applications**. The project should initially be a reproducible setup on top of Arch: package manifests, configuration files, and repeatable installation/configuration steps. Maintaining a separate distribution, package repository, or installer ISO was not the starting approach.

The intended result is one maintainable system supporting professional development, personal development, and gaming. Share the operating system and installed applications; separate identities, credentials, private data, and project toolchains. Hardware differences should be handled through small presets rather than separate copies of the entire setup.

The playground is the testing environment for this build. Creating a VM is the immediate task, but the wider deliverable is the lean Linux environment and the configuration needed to reproduce it on physical hardware.

### What lean means for this project

- Install a usable desktop foundation, including networking, audio, screen sharing, locking, and authorization prompts. Minimal should still be convenient for daily use.
- Choose a small set of tools for each purpose; add optional applications when needed rather than adopting the full Omarchy bundle.
- Keep the common system, desktop, hardware support, and workload-specific applications separable. Installing a gaming component should not require installing a development suite, or vice versa.
- Keep system configuration and package choices explicit in Git. Avoid depending on undocumented changes made interactively to one machine.
- Share system packages across accounts, while keeping per-user configuration and development tools under the appropriate user's control.
- Include updates, recovery, backups, and boot security in the core design, rather than treating them as unrelated future projects.

### Decisions and proposals

| Status | Direction |
| --- | --- |
| User goal | Less bloat than Omarchy; a solid Arch foundation that can be extended deliberately |
| Proposed desktop baseline | Arch + Hyprland, with the supporting components listed below; do not restart desktop selection from a blank slate |
| Proposed maintenance approach | Git-managed configuration, selective package sets, repeatable setup; Git/Stow were discussed |
| User decision | Only admin has sudo; worker, hobby, and gamer are regular users |
| User preference | mise for most development dependencies |
| Desired workflow | Gamer graphical autologin; worker accessible over SSH concurrently |
| Discussed hardware approach | Common configuration plus machine presets; CPU/GPU component granularity still needs finalizing |
| Proposed storage/recovery stack | Btrfs + LUKS, Snapper/snap-pac, and restic; not an installed or fully accepted disk layout |
| Proposed Secure Boot stack | systemd-boot, signed unified kernel images, and sbctl; enrollment and integration still need designing |

## Layered build approach and roadmap

The earlier conversation proposed the following foundation above Arch. Package names below preserve the historical suggestions; check current availability and compatibility before installation. They are a starting roadmap, not a requirement to install every item at once.

| Layer | Purpose and discussed components |
| --- | --- |
| Base and hardware | Arch base, `linux`, `linux-firmware`, CPU microcode such as `intel-ucode` for the Intel machine, and the relevant GPU stack |
| System services | NetworkManager, sudo restricted to admin, and the services required by the selected desktop |
| Desktop shell | `hyprland`, `xorg-xwayland`, `waybar`, `fuzzel`, `mako`, `hyprlock`, `hypridle` |
| Desktop integration | Appropriate XDG desktop portals for Hyprland and screen sharing, `polkit`/`hyprpolkitagent`, PipeWire/WirePlumber, and `pavucontrol` |
| Everyday utilities | `kitty`, `thunar`, fonts, Firefox, `wl-clipboard`, `grim`, and `slurp`; terminal/editor/browser choices should remain deliberate |
| Development | Git, Stow, mise, and `base-devel` where needed; project tools and versions primarily managed through mise |
| Security and maintenance | Private homes, admin-only privilege, SSH access, `ufw`, `pacman-contrib`, and `smartmontools` as discussed maintenance components |
| Recovery and backup | Proposed Btrfs snapshots with `snapper`/`snap-pac`, plus separate backups using `restic` |
| Boot security | Proposed systemd-boot + signed UKI + sbctl, with a tested recovery path |
| Optional gaming | Steam/Proton and relevant Mesa/Vulkan and 32-bit libraries for the Radeon target |

Build and verify these layers incrementally: a bootable base first, then a functional desktop and account model, then development/gaming features and the complete recovery/boot-security workflow. Record each working milestone so the resulting setup can be rebuilt rather than only preserved as a VM image.

### Reuse and hardware presets

The user asked whether two presets were sufficient or whether CPU and graphics should have separate presets. Two machine presets were proposed, but their exact definitions were not recovered. Do not invent their hardware combinations.

The design direction is to keep a shared core and select the hardware-specific pieces around it. CPU microcode, GPU userspace drivers/libraries, and machine-specific settings should not require duplicating desktop or account configuration. Whether these are implemented as two combined machine manifests or composable CPU/GPU profiles remains open. Treat the VM as its own test target with virtual hardware integration.

The hardware discussion also aimed to clarify what Linux provides: many device drivers come with the kernel, firmware comes from firmware packages, and graphics additionally needs the appropriate userspace stack. There is no established requirement for a Windows-style all-in-one chipset driver bundle. Verify the actual devices before selecting packages.

### Configuration to keep reproducible

Use the following as an implementation outline for the Git-managed setup, not an already existing repository structure:

- Common package lists and optional desktop, development, gaming, and hardware selections.
- System configuration applied with administrative privilege, separately from per-user dotfiles.
- Hyprland and supporting desktop configuration, with any account-specific differences explicit.
- Account creation, private home permissions, sudo policy, and SSH configuration.
- mise configuration and project tool versions; keep credentials and private keys out of Git.
- Repeatable setup steps and brief documentation for installation, updates, rollback, restore, and eventual bare-metal validation.

Git/Stow was a proposed way to organize and apply dotfiles; it does not by itself reproduce partitioning, installed packages, services, or account permissions. Capture those separately.

## Current implementation task and status

Create an Arch playground on the existing Omarchy machine, with its virtual disk stored on the external SSD, before changing the physical installation. Continue in a local agent session with access to that machine.

No host inspection, package installation, formatting, VM creation, or guest configuration has been performed in this conversation. This handoff consolidates the original build discussion and the later playground conversation; proposals are not evidence of completed implementation.

## Confirmed context

| Item | Known information |
| --- | --- |
| Available computers | Windows machine, Linux machine, and MacBook |
| Selected playground host | Existing Linux machine running Omarchy |
| Host memory | 32 GB RAM |
| Playground storage | Spare SSD in an external USB enclosure |
| Intended base | Arch Linux |
| Target hardware discussed earlier | Intel Core i5-13400 and AMD Radeon GPU |
| GPU identification | Earlier conversation calls it “RX 9600 XT”; verify the actual model locally before selecting hardware-specific settings |
| Development tools | Prefer mise for most development dependencies |
| Main security concern | Protect work data when occasionally running untrusted games |

The relationship between the Omarchy host and the intended final hardware should be verified locally. The external SSD's capacity, filesystem, existing data, mount point, and mount persistence are unknown. The MacBook's processor architecture was not established.

## Playground plan discussed

Use QEMU with KVM acceleration and virt-manager on Omarchy. Store the VM's virtual disk as a file on the mounted external SSD. The host owns and mounts the SSD; the guest sees a virtual disk.

Proposed starting settings, still to be implemented:

| Setting | Starting point |
| --- | --- |
| Guest | Fresh x86-64 Arch Linux |
| CPU | 4 virtual CPUs |
| RAM | 8 GB |
| Firmware | UEFI using appropriate virtual firmware |
| Storage | Approximately 80 GB virtual capacity, preferably a dynamically allocated qcow2 disk |
| Disk location | Directory on the external SSD, chosen after inspecting its mount |
| Networking | Start with ordinary NAT networking; decide remote SSH access after testing the guest |
| Management | virt-manager, with the required QEMU/KVM/libvirt components |

The CPU, memory, disk size, qcow2 format, and NAT choice are starting recommendations rather than requirements. A dynamically allocated disk grows as it is used; snapshots and overlays require additional free space. The host must be able to access the external mount consistently, and the VM service must have the necessary directory permissions.

There is no need to erase or pass through the entire physical SSD to create this playground. USB 3 or faster is preferred. Shut down the guest before disconnecting the enclosure.

Use two validation stages:

1. **VM stage:** installation, boot, packages, desktop basics, users, permissions, mise, SSH, updates, and recovery. Keep useful rollback points at working milestones.
2. **Hardware stage:** later install or reproduce the accepted setup on the spare SSD and boot the actual PC to test real graphics drivers, games, suspend/resume, peripherals, and firmware behavior.

Treat the hardware stage as a separate installation step requiring an explicit disk layout. Do not assume that copying or converting the VM disk is the chosen deployment method. VM graphics and virtual UEFI tests cannot establish that the corresponding physical hardware behavior works.

## Lean Linux design decisions

### User accounts and privilege

The intended accounts are:

| Account | Purpose | Intended privilege |
| --- | --- | --- |
| admin | System maintenance and system-wide package installation | Only account with sudo access |
| worker | Professional software engineering environment and work data | Regular user |
| hobby | Personal development and pet projects | Regular user |
| gamer | Gaming, including occasional untrusted games | Regular user |

The user considered giving worker and hobby sudo, then chose to reserve sudo for admin. Do not reopen this decision without a concrete need.

Desired workflow: graphical autologin to gamer while still being able to connect to worker through SSH. Display/login manager selection and the implementation are undecided.

Keep home directories private and avoid granting gamer access to work credentials, SSH keys, repositories, browser profiles, or sensitive shared mounts. Shared directories should be intentional and limited to their purpose. A separate UID helps enforce file permissions but does not provide VM-level isolation: accounts still share the kernel, and software with sufficient privileges can cross that boundary. Stronger isolation for especially untrusted software remains an open design decision.

When implementing this model, inspect group memberships and privileged services as well as sudo rules. For example, membership in the Docker group or permissive administrative policy can defeat the intended privilege separation.

### Packages and development dependencies

Use admin and pacman for system-wide packages such as OS components, drivers, shared libraries, and applications that should be installed centrally. System-wide installation generally makes the installed executables available to other users; each user's application configuration and permissions remain separate.

Prefer mise for most development runtimes and tools. Start with independent mise installations/configuration and tool versions for worker and hobby, plus project-level version declarations where useful. Shared system libraries can remain system-managed. Do not make cross-user runtime caches writable by everyone merely to reduce duplication.

Clarify individual tools as they are added rather than assuming every compiler must be system-wide. Go, Rust, and other development dependencies were discussed as examples, not as a finalized package list.

### Desktop, drivers, and boot

The desired outcome is a usable minimal desktop, not just an Arch command line. The proposed baseline from Building Lean Linux Setup is Hyprland with the supporting components in the roadmap above. Its exact configuration and login manager remain open. The current host runs Omarchy; the new guest should implement the lean configuration rather than reproduce the full Omarchy package set.

Earlier discussion raised CPU/GPU/chipset drivers and reusable hardware presets. Preserve the common-core approach described above; exact preset composition is not settled. Detect the actual hardware before implementing Intel microcode, AMD graphics, firmware, Vulkan, or gaming-related choices. Keep VM-specific integration separate from physical-machine settings.

Secure Boot was explicitly raised as part of the build. The earlier proposed path was systemd-boot with signed unified kernel images (UKIs), managed using sbctl. Btrfs + LUKS, Snapper/snap-pac, and restic were also proposed as the storage/recovery direction. Preserve these proposals as the starting point, while leaving the exact disk layout, boot/signing workflow, key enrollment, and recovery integration to implementation planning.

Keep the roles clear: LUKS protects data at rest; Secure Boot verifies trusted boot components; private accounts control access between ordinary users after boot. Gamer autologin does not automatically unlock an encrypted disk at startup. Kernel updates, signing, firmware behavior, and recovery must be tested together. Nothing in this stack has been configured yet.

## Next actions for the local session

1. Inspect the host and attached storage using read-only checks. Establish CPU virtualization support, existing virtualization packages/services, available RAM/disk space, and the external SSD's exact identity, filesystem, mount, and existing contents.
2. Check current Arch/Omarchy guidance for the virtualization packages and service configuration before changing the host. Reuse an existing working stack if present.
3. Choose a stable VM storage directory on the external SSD. Ensure service access to the directory and a predictable mount without weakening unrelated home-directory permissions. Do not format the SSD merely to store a disk image.
4. Install/configure the necessary virtualization components and verify KVM acceleration. Avoid unrelated changes to the Omarchy desktop.
5. Obtain and verify an official Arch installation image, create the UEFI VM with the starting settings above, and install a minimal guest.
6. Establish the guest's boot, networking, administrative access, and SSH. Decide whether SSH will be used only from the host or also from the MacBook/LAN before exposing guest access.
7. Build the four-account model, private homes, admin-only sudo, and per-user development environments. Test that gamer cannot read worker/hobby private data and that intended SSH access works.
8. Add the selected minimal desktop and gaming/work tools in small increments. Test gamer autologin separately from worker SSH access.
9. Establish practical update and recovery procedures. Create rollback points and verify a restore before relying on them; snapshots on the same SSD are not a separate backup.
10. Capture the working configuration as versioned package lists, configuration files, and small repeatable setup steps. Use that evidence to prepare the later physical SSD installation and hardware validation.

Suggested read-only starting checks include `cat /etc/os-release`, `uname -r`, `lscpu`, `free -h`, `lsblk -o NAME,MODEL,SIZE,FSTYPE,MOUNTPOINTS`, and `findmnt`. Run checks on the actual local host; do not treat this handoff as device discovery.

## Questions still open

- Is the external SSD already mounted, what does it contain, and how much space is free?
- What are the actual host/target GPU models, and is the Omarchy machine the final target PC?
- How should the proposed Hyprland desktop be configured, and which display/login manager should implement gamer autologin?
- How should the proposed Btrfs/LUKS, Snapper/restic, and systemd-boot/UKI/sbctl stack be implemented and recovered? Which details need adapting after local inspection?
- How should the MacBook reach the guest over SSH, if that workflow is desired?
- Is a separate gaming account sufficient for the user's threat model, or should some software run in stronger isolation?

Only resolve a question when it affects the next implementation step. Disk identity and existing contents must be established before disk operations. Routine VM preparation should not wait for every final desktop or boot decision.

## Prompt to resume locally

> Read `aska_linux_handoff.md` and continue aska_linux. The goal is a lean, convenient Arch + Hyprland personal environment replacing the need for the full Omarchy bundle: shared core, selective desktop/work/gaming layers, hardware presets, and Git-managed reproducible configuration. Keep admin-only sudo, private worker/hobby/gamer users, shared system packages, mise for most development tools, and gamer autologin with concurrent worker SSH access. Use the recorded storage/recovery/Secure Boot proposals as starting points, not already completed decisions. First create the Arch playground on my Omarchy host with 32 GB RAM, using a virtual disk file on my external SSD. Inspect the actual host and disks with read-only commands, preserve existing installations/data, then implement QEMU/KVM and virt-manager. Build the lean environment incrementally inside the VM, capture its configuration as reusable files, and distinguish guest validation from later physical hardware validation. Report changes, checks, and unresolved choices.
