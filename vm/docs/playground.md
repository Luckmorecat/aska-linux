# VM playground

The first milestone provides an isolated place to build Aska incrementally.
Complete the host and installer VM first, then decide the guest disk layout and
install the Arch base in the next step.

## Host inspection — 11 November 2026

Read-only checks on the actual host established:

- Omarchy 4.0.4, x86-64; Intel Core i5-13400; 32 GB RAM.
- Intel virtualization and KVM are available; `/dev/kvm` is accessible.
- Physical GPU: AMD Radeon RX 9060 XT. The VM initially uses virtual graphics.
- Internal storage: WD_BLACK SN7100 1 TB, with the existing encrypted host system.
- External USB storage: Patriot M.2 P320 256 GB (238.5 GiB usable device size),
  initially containing an EFI partition and a ZFS `boot-pool`, unmounted.
- QEMU desktop, libvirt, virt-manager, UEFI firmware, and dnsmasq were absent.

The user explicitly authorized erasing the external Patriot SSD for this
playground. Identify it again by model, serial, and stable device path before
formatting. Device letters such as `/dev/sda` can change.

## Storage plan

Use one GPT partition with ext4 for the host's VM files, mounted by filesystem
UUID at `/mnt/aska-playground`. This keeps the host storage simple; it does not
choose the guest's eventual filesystem, encryption, or boot layout.

Keep disks and installer media under `/mnt/aska-playground/aska-linux/`.
The libvirt QEMU process needs access to this directory. Grant access only to
the VM directory, leaving unrelated directories and home permissions alone.
Configure a predictable mount and verify it before creating or starting a VM.
An absent external SSD must never cause images to be created on the internal
disk at the empty mount point. Leave the VM's autostart disabled.

## Host virtualization

Use the installed Omarchy package wrapper to install the host dependencies:

```sh
omarchy pkg add qemu-desktop libvirt virt-manager edk2-ovmf dnsmasq
```

Run this in a host terminal so administrative authentication is available.
`virt-manager` brings in `virt-install`. Use `qemu:///system` for libvirt NAT;
authenticate with the host's existing administrative policy when required.
Select the available libvirt daemon mode after installation and verify it
with `virsh -c qemu:///system list --all` and `virt-host-validate qemu`.
Reuse an existing NAT network if present. Do not expose a libvirt TCP listener
or bridge the guest onto the LAN for this first milestone.

Package references: [QEMU desktop](https://archlinux.org/packages/extra/x86_64/qemu-desktop/),
[libvirt and its NAT dependency](https://archlinux.org/packages/extra/x86_64/libvirt/),
and [libvirt daemon modes](https://libvirt.org/daemons.html).

## Installer VM

1. Download an x86-64 ISO and its signature from an official
   [Arch download mirror](https://archlinux.org/download/). Verify the signature
   against a trusted Arch release key and compare the official checksum.
2. Confirm the external filesystem is mounted, writable, and has enough space.
3. Create `aska-playground` with 4 vCPUs, 8192 MiB RAM, UEFI, an 80 GiB sparse
   qcow2 disk, virtual graphics, and a virtio NIC on the NAT network.
4. Boot the installer and verify UEFI mode and network access.
5. Shut down the VM cleanly. Record the exact disk path, ISO version, and checks
   below before starting the guest installation milestone.

Once storage, libvirt, and the verified ISO are ready, create the VM from the
repository root in a host terminal:

```sh
sudo bash vm/create-playground.sh /mnt/aska-playground \
  /mnt/aska-playground/aska-linux/archlinux-2026.11.01-x86_64.iso
virt-manager --connect qemu:///system --show-domain-console aska-playground
```

The creation script refuses an absent mount, storage without a USB parent,
an ISO outside the external VM directory, or an existing VM/disk. It leaves
autostart disabled and requires signature/checksum verification beforehand.

Sparse images consume space as data is written. Allow extra room for snapshots.
Shut down the guest and unmount the SSD before unplugging it. VM tests cover
installation and configuration; physical GPU and firmware validation comes later.

## Milestone status

- [x] Read and preserve the handoff.
- [x] Initialize Git on `main`; describe the project and staged approach.
- [x] Inspect the actual host, KVM, and external SSD.
- [x] Obtain authorization to erase the external SSD.
- [x] Install and validate the host virtualization stack.
- [x] Format and mount external storage; verify VM service access.
- [x] Download and verify the official Arch installation image.
- [x] Create the VM and verify the installer boots with working networking.

Arch base installation and its first disk boot are complete and verified, as
described in [Arch base](arch-base.md). Recovery and Secure Boot remain
future milestones.

## Verified playground — 11 November 2026

| Item | Verified state |
| --- | --- |
| Host stack | QEMU/KVM, libvirt, virt-manager, OVMF, and dnsmasq installed; libvirtd active |
| External filesystem | ext4, label `ASKA_VM`, UUID mounted at `/mnt/aska-playground` through fstab |
| Disk image | `/mnt/aska-playground/aska-linux/aska-playground.qcow2`, 80 GiB virtual capacity |
| Installation media | Arch 2026.11.01; SHA256 and trusted Pierre Schmitz release signature verified |
| Guest | `aska-playground`; Arch base installed, cold-booted without an ISO, and verified; running at validation time |
| Virtual hardware | KVM acceleration, UEFI, 4 vCPUs, 8 GiB RAM, virtio disk/NIC |
| Network | Default libvirt NAT; DHCP address `192.168.122.171` at validation time |
| Internet check | DNS resolution and HTTPS request to `archlinux.org` returning HTTP 200 |
| Autostart | Disabled; mount the external SSD before starting the guest |

The guest disk now contains an unencrypted Arch base and systemd-boot. Do not
rerun external disk preparation or guest partitioning for this existing system.
The DHCP address may change after a future boot.

### Installed-system state and installation media

The installer was powered off cleanly after the base installation, and the
installed system passed a cold boot. Check its current state with
`virsh -r -c qemu:///system domstate aska-playground`; VM autostart remains
disabled. The external SSD is still mounted; libvirtd and the default NAT
network remain enabled and active.

The saved definition has an empty CD-ROM device and hard-disk boot selected.
For installation, the ISO and a read-only SSH bootstrap CD were attached only
to the live boot; the disk-only saved definition was restored immediately.
The first cold boot verified the installed disk with no ISO attached.

The SSD is also mounted by the desktop at `/run/media/kisshot/ASKA_VM`. Both
mounts need to be unmounted before disconnecting the SSD.

Storage permissions use the actual `libvirt-qemu` account, with named/default
ACLs for the VM directory. The creation script now checks this account's access
before allocating a disk.

The host uses UFW. In addition to libvirt NAT, these rules were added, following
the [Arch libvirt networking guidance](https://wiki.archlinux.org/title/Libvirt):

- UDP port 67 arriving on `virbr0` for guest DHCP requests.
- TCP/UDP port 53 from `192.168.122.0/24` to `192.168.122.1` for guest DNS.
- Forwarding from that subnet through the host's current outbound interface.

UFW remains enabled. The validation script was corrected to wait for DHCP;
an initial check ran just before the lease appeared. Internet access was then
verified independently inside the guest.

The configured Omarchy mirror returned 404 responses for required package
versions. The exact versions in the existing pacman database and their
signatures were obtained from the official
[Arch Linux archive](https://archive.archlinux.org/packages/); pacman verified
and installed them without changing mirrors or refreshing package databases.

Local logs, domain XML, console images, and host-specific setup scripts are in
`.local/`, excluded from Git. The host's graphical authentication agent is
unavailable, so privileged libvirt management currently uses sudo in a host
terminal. The local SPICE console can be accessed without host administration.

## Hyprland checkpoint — 14 November 2026

The VM now boots to greetd/tuigreet password login. The optional
`desktop-hyprland` preset supplies the desktop; see the
[desktop guide](../../docs/desktop-hyprland.md) and [validation record](desktop-validation.md).
The primary account remains `admin`. There is no automatic login.

Graphics now use `virtio-vga-gl` with 3D acceleration and an EGL headless
renderer on the host's render device, while retaining the local SPICE console.
Both the 3D flag and the GL device selection are required; the earlier explicit
`virtio-vga` device prevented virgl despite the flag. The host change was applied
with a machine-local helper; its saved definitions are in
`.local/desktop-checkpoint/`. Do not rerun installer or disk preparation scripts.
