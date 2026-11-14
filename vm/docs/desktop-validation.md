# Hyprland password-login checkpoint

Validated on the existing `aska-playground` Arch VM on 14 November 2026,
starting from the configurable-user checkpoint `37484ba`. The preset is
`desktop-hyprland`; the primary user remains `admin`. No additional human
accounts were created, and no automatic login was configured.

## Automated checks

28 unit tests pass with `python -m unittest discover -s tests -v`. New coverage
checks desktop dependency resolution, password-login policy, the configurable
polkit administrator, private first-login seeding, preservation of existing and
legacy configuration/symlinks, and restoring the boot target and tty1 even when
recovery operations fail. Shell syntax and `git diff --check` also pass.

## VM checks

- Read-only preview and installation from official Arch repositories passed.
  Tested versions include Hyprland 0.57.2, greetd 0.10.3, tuigreet 0.11.1,
  Hyprlock 0.9.7, Hypridle 0.1.8, and MATE polkit 1.28.1.
- The pre-existing non-admin `hobby` account also logged into Hyprland. It
  received its own configuration (mode `0600`) inside its private home
  (`0700`), with no configuration errors and no sudo permission.
- Real keyboard input through SPICE verified incorrect-password rejection and
  successful password login. Hyprland ran as the regular primary user, not root.
- `hyprctl reload` succeeded and `hyprctl configerrors` was empty. Terminal and
  application-launcher shortcuts worked; keyboard and virtual pointer devices,
  the 1280×800 monitor, workspaces, and Waybar were present.
- Hyprlock rejected an incorrect password and accepted the correct password,
  returning to the existing desktop. Logout returned to the password greeter.
- The graphical authentication prompt accepted the primary user's password and
  `pkexec id` then reported UID 0. The preset retains password-required sudo and
  key-only SSH for the selected primary user.
- Native graphical-session targets, the polkit agent, PipeWire, WirePlumber,
  and both portal backends were active. The user manager had no failed units.
  Clipboard copy/paste round-tripped correctly.
- PipeWire discovered the VM analog stereo sink and played a generated test
  tone successfully. This checks the playback path; human assessment of output
  quality and microphone capture remains separate.
- An actual FileChooser portal request displayed the GTK dialog and returned
  success with `file:///etc/hostname` after selection.
- An actual ScreenCast portal request displayed the monitor picker, accepted
  the selected `Virtual-1` monitor, and returned a PipeWire stream with
  1280×800 dimensions. No browser/conferencing application was installed or
  tested for this checkpoint.
- Explicit pending rollback restored the stock greetd configuration, disabled
  greetd, restored the previous boot target and tty1 console, and removed the
  managed desktop launcher/polkit rule. SSH and UFW remained working.
- Reapplication passed. Personal Hyprland, Waybar, and user-service file hashes
  remained unchanged. Fresh SSH/sudo confirmation cancelled the watchdog;
  privileged verification reported no pending transaction or failed system units.

- Final reboot passed with boot ID `ad53f87b-f113-43df-9d03-9eaeb08e5cc3`.
  The system reported running, greetd/SSH/UFW/QEMU-agent checks passed, fstab
  verification passed, and no failed system units, pending transaction, or
  active rollback timer remained. The console was left at the admin password
  prompt for user testing.
- All staged VM scripts, presets, package manifests, and desktop templates
  matched the checkout byte-for-byte.

## Graphics and scope

The VM initially had unaccelerated virtio graphics. Hyprland itself ran with
software rendering, but Hyprtoolkit-based utilities crashed while allocating
GPU buffers. The desktop uses the independently tested GTK MATE authentication
agent, which does not require the rest of the MATE desktop.

The user applied the prepared host helper to enable an EGL renderer and
`virtio-vga-gl`. The original explicit `device=virtio-vga` overrode `accel3d=yes`;
fixing that device was necessary. The guest kernel then reported `+virgl` and
the screen-sharing picker/portal test passed. The host VM definition and its
backups remain machine-local. The desktop preset does not modify the host GPU
or embed VM rendering overrides.

This checkpoint tests the installed-system desktop preset, not a new full-disk
Arch installation. Physical GPU drivers, multi-monitor layouts, suspend/resume,
gaming performance, browser screen capture, and peripherals remain hardware or
application acceptance tests. Idle locking is configured; manual lock/unlock
was exercised rather than waiting through the full inactivity interval.

Local logs, portal probes, screenshots, and helper scripts are excluded from
Git under `.local/desktop-checkpoint/`. Guest source is staged at
`/home/admin/desktop-checkpoint`. Test passwords, private keys, VM images, raw
core dumps, and machine-specific host helpers are not committed.
