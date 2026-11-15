# Minimal Hyprland desktop validation

Validated on 15 November 2026 in a fresh Arch VM using
`--desktop hyprland --preset vm`. No installer or desktop changes were needed
during this validation.

## Fresh installation

The guest used a new blank 80 GiB qcow2 disk on the external playground SSD,
UEFI, four vCPUs, 4 GiB RAM, virtio-vga-gl with virgl acceleration, virtual HDA
audio, and a dedicated QEMU guest-agent channel. The existing playground and
Waybar/Lucid guests were not installation sources or modified by this run.

The November Arch ISO was verified against trusted release signing key
`3E80CA1A8B89F69CBA57D98A76A5EF9054449A5C`. Its SHA256 was
`01bcdcf01af2f7d58f2794899c834770d25c9bfc945bd092b32bb66672a4a216`.

The repository's `partition-vm.sh --erase-empty-vm-disk`,
`install-base.sh --preset vm`, and chroot configuration installed the base.
Temporary key-only SSH access belonged to the live installer only. The installed
system cold-booted with both installer CDs removed and had no Aska state, user
desktop profile, Hyprland, greetd, browser, or OpenSSH package.

From a password-authenticated local admin console, the guest ran:

```sh
./setup.sh --desktop hyprland --preset vm --plan
sudo ./setup.sh --desktop hyprland --preset vm --apply
```

A new local password login and password-required sudo preceded matching
`--confirm` and `--verify` operations. Login remained password-protected after
a clean shutdown and subsequent cold boot.

## Results

| Check | Result |
| --- | --- |
| Graphical login and rendering | Tuigreet password login started Hyprland at 1280×800; no automatic login |
| Configuration and shortcuts | Reload reported no configuration errors; Super+Enter opened Kitty and Super+2 switched to workspace 2 |
| Minimal package selection | Chrome, Waybar, Mako, Fuzzel, Lucid, Quickshell and OpenSSH absent |
| User onboarding | Private starter files and `hyprland` provenance marker created; no browser defaults or competing shell configuration seeded |
| Audio | PipeWire/WirePlumber exposed the virtual HDA sink; a test WAV played successfully through `pw-play` |
| Graphical authentication | MATE polkit agent authenticated a harmless root `id` command |
| Locking | Super+L locked; incorrect password rejected by PAM, correct password unlocked; Hypridle also responded to a session lock request |
| Screen-sharing portal | Picker rendered; selecting Virtual-1 returned a 1280×800 PipeWire stream |
| File-chooser portal | GTK dialog returned the selected test file's URI |
| Read-only planning | Package versions, enabled unit files and recorded managed configuration hashes unchanged |
| Desktop conflicts | Waybar selection refused automatic migration; Lucid selection refused installed competing packages |
| Reapplication and rollback | Personal file hashes preserved; pending rollback restored all recorded managed file hashes, boot target and greetd enablement/activity |
| Cold boot | New boot ID, installer media absent, password greeter present; subsequent session and full verification passed |

The portal probes used a temporary host-compiled GLib/GIO client with the
guest's existing runtime libraries. No additional guest packages were installed
for these checks. Audio playback validates the virtual audio path; physical
output quality and devices remain hardware checks.

After rollback testing, the desktop was reapplied and confirmed. Final checks
found no pending transaction, rollback timer, failed system/user units or TCP
listeners. Root remained locked, personal changes were retained, and the guest
was shut down cleanly afterward.

Versions included Linux `7.3.4-arch1-2`, Hyprland `0.57.2-1`, Kitty `0.50.0-1`,
Hyprlock `0.9.7-2`, Hypridle `0.1.8-2`, Mate Polkit `1.28.1-4`, PipeWire
`1.6.11-1`, and the Hyprland portal `1.5.0-1`.

## Evidence and scope

Ignored `.local/minimal-hyprland/` contains installation/console logs, source
hashes, personal-file verification logs, control helpers, screenshots, portal responses and
the cold-cycle record. The source archive SHA256 is
`eb3640003b38221f1ada3aef450193d9bdcd551f0292afecec59f67795e02a31`;
the guest's operational source files were checked against the workspace
snapshot. The guest disk is
`/mnt/aska-playground/aska-linux/minimal-hyprland-20261115/fresh.qcow2`.
Test credentials, media and disks remain outside Git.

This establishes the fresh-VM installation and session behavior of the
[minimal desktop](../../docs/desktop-minimal.md). Physical GPUs, Bluetooth,
Wi-Fi, suspend/resume and arbitrary desktop migrations remain outside this
validation. The five-minute idle policy was checked in configuration; the full
idle timeout was not timed during this run.
