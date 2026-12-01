# Hyprland with Waybar and password login

`--desktop hyprland-waybar` (preset `desktop-hyprland`) adds a local desktop to
the installed Arch bootstrap. It depends on `base`, uses the chosen primary
administrator, and creates no extra
human accounts. No SSH key is needed. Remote access is a separate `ssh` preset;
local password login does not enable password authentication over SSH.

This is the default when no preset arguments are supplied. Use
`--desktop hyprland` to choose [minimal Hyprland](desktop-minimal.md), or
`--desktop lucid` for the [Lucid desktop](desktop-lucid.md), or choose either
[Niri profile](desktop-niri.md);
explicit `--preset base` still supports installation without a desktop.

## Install

From the target's source checkout on tty2 (Ctrl+Alt+F2), select the desktop:

```sh
sudo ./setup.sh --user alex --preset security --preset desktop-hyprland --plan
sudo ./setup.sh --user alex --preset security --preset desktop-hyprland --apply
```

Use your actual username. On physical machines, add `--preset hardware-amd`
or `--preset hardware-nvidia` as described in [hardware selection](hardware.md).
Add `--preset vm` on QEMU/KVM. For remote access,
add `--preset ssh`, a public key, and `--ssh-from IPV4` as in the
[bootstrap guide](bootstrap.md). Apply finishes after verification. Test a fresh
local password login and sudo, then use `--verify` after reboot. Add
`--require-confirmation` to apply only if you want the optional ten-minute
confirmation window. Configuration verification does not replace
testing password login and rendering at the VM or physical console.

The package manifest selects official Arch packages, with Hyprland >= 0.57 for
Lua configuration. Google Chrome Stable is downloaded directly from Google's
official Linux repository and repackaged for pacman using Aska's local recipe.
No AUR code is downloaded or executed. Google supplies DEB/RPM packages, not
an official Arch package; this is an Aska package containing Google's binaries.

Before extracting anything, the installer verifies the repository signature
against Google's pinned active primary key
`EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796`, then checks the package index and
DEB against the sizes and SHA256 hashes in the signed metadata. A different
primary key, invalid signature, changed download, or repository metadata older
than 30 days fails installation. Signing subkeys certified by the pinned key
can rotate normally. See [Google's signing-key documentation](https://www.google.com/linuxrepositories/).

When Chrome is missing, apply installs build/verification tools and runtime
dependencies from official Arch repositories. Packaging runs as a temporary
locked system user with no sudo access; `pacman -U` installs the result. Google's
browser files, launcher, and desktop entry are preserved, with binary stripping
disabled. Aska omits Debian updater/repository integration, adds icon locations
and a command symlink, and records the source URL, version, SHA256, and signing
fingerprint in `/usr/share/doc/google-chrome/aska-source.json`.
This happens before
the optional ten-minute access rollback timer starts. Build files and the temporary user
are removed afterward; build tools and installed packages remain. An existing
`google-chrome` installation is retained; it is not retroactively authenticated.
Run the helper below explicitly to replace a prior AUR installation with a
fresh Google-verified package.

Apply performs a full Arch upgrade. It refuses an enabled
competing display manager or a customized unmanaged greetd configuration.
It enables greetd on tty1 and selects `graphical.target` for subsequent boots.
Reapplication does not restart a running desktop.

Chrome's independent module supplies HTTP/HTTPS and HTML fallback defaults in
`/etc/xdg/mimeapps.list`. Personal MIME settings take precedence and are
preserved. Different existing system defaults require review before apply.
The `chrome` preset also works with base alone or any other desktop; Waybar
and Lucid retain their inclusion. To switch an existing profile, run these
commands as that user inside the desktop session:

```sh
xdg-settings set default-web-browser google-chrome.desktop
xdg-mime default google-chrome.desktop text/html application/xhtml+xml x-scheme-handler/http x-scheme-handler/https
xdg-settings get default-web-browser
xdg-open https://www.google.com
```

Chrome updates are separate from `pacman -Syu`. After confirming any pending
setup, run `sudo bash scripts/install-google-chrome.sh` from the source checkout
to verify and install the latest Google version, then relaunch Chrome. The same
helper can install Chrome independently on an existing Arch desktop. It does
not change personal browser preferences.

## Login and daily use

At boot, tuigreet displays the local username/password prompt. Enter your
Linux account credentials. Remembering the last username does not bypass the
password. There is no `initial_session` or automatic login.

greetd authenticates through the distribution's PAM stack and starts
`/usr/local/bin/aska-hyprland` as the authenticated user. The launcher seeds
missing personal configuration and executes `start-hyprland`. Hyprland provides
its native systemd graphical-session integration; UWSM is not required.

| Shortcut | Action |
| --- | --- |
| Super + Enter | Kitty terminal |
| Super + D | Fuzzel application launcher |
| Super + Q | Close focused window |
| Super + arrows | Move focus |
| Super + 1…0 | Switch workspaces |
| Super + Shift + 1…0 | Move a window to a workspace |
| Super + F | Toggle fullscreen |
| Super + V | Toggle floating |
| Super + mouse drag | Move with left button; resize with right button |
| Super + L | Lock with Hyprlock |
| Super + Shift + E | Log out and return to tuigreet |
| Print | Screenshot of the whole screen |
| Shift + Print | Screenshot of a region you select |
| Volume and microphone mute keys | PipeWire volume and mute |
| Brightness keys | Screen brightness in 5% steps |
| Play, next and previous keys | Control the active media player |

Screenshots are saved to `Pictures/Screenshots` and copied to the clipboard.
These bindings are in the starter `hyprland.lua`. An account that already has
its own copy keeps it; copy the lines from `/etc/aska/desktop/hypr/hyprland.lua`.

Super is usually the Windows key. The Waybar starter uses compact, 28-pixel-high
floating groups inspired by [Lucid](https://github.com/Sn3akyy1/lucid): five
persistent numbered workspace buttons on each display (higher workspaces appear
when used), a media pill when a player is available, an accented clock, a tray,
network/audio/battery status, and Lock and Logout icons. Battery status appears
on machines with a battery. Click the media pill to play/pause, right-click for the next track,
or middle-click for the previous track. Click volume to mute and scroll it to
adjust volume. Hover status icons for details. The icon font is supplied by
`otf-font-awesome`.

Logout closes the desktop session; save your work first. The initial keyboard
layout is US. Change `input.kb_layout` in your personal Hyprland configuration
for another layout. The console login layout is configured separately by Arch.

Hypridle requests a lock after five minutes of inactivity and before suspend.
Unlock uses the same account password. Suspend/resume requires hardware-specific
verification. PipeWire/WirePlumber provide audio; Mako provides notifications;
Hyprland and GTK portal backends handle screen sharing and file dialogs.

The MATE polkit agent provides graphical password prompts without installing
the MATE desktop. `/etc/polkit-1/rules.d/40-aska-admin.rules` identifies the
selected primary user for actions requiring administrator authentication. It
does not automatically approve actions or grant every local user sudo. Normal
distribution rules for active local users still apply to actions such as power
management. Existing custom polkit rules may change effective authorization.

## Configuration and additional users

Root-owned starter files live under `/etc/aska/desktop`; their sources are in
`config/hyprland-core/` (compositor and portals) and
`config/waybar-desktop/` (Waybar tools). `config/chrome/` separately owns system
browser defaults under `/etc/xdg`, outside the session starter tree.
`hypr/aska-shell.lua` owns shell startup and the launcher/lock shortcuts.
On first Aska login, each regular user receives missing files
under `${XDG_CONFIG_HOME:-$HOME/.config}`. Copying runs as that user with a private
umask. Existing files and symlinks are retained, and an existing
`hypr/hyprland.conf` prevents a new Lua file from shadowing it.

Your copies belong to you. Reapplying updates system starter files, not personal
copies. Review and copy newer defaults manually if desired. Missing files are
seeded again on a subsequent Aska login. The agent's user service is started by
the default Hyprland configuration and stops with the graphical session.

Additional manually created users with a usable password and login shell can
use the same greeter and receive their own starter files. They gain neither
sudo nor SSH access from this preset. Greeter session selection can also launch
the distribution's stock Hyprland session, which bypasses Aska's seed launcher;
keep the default Aska command for normal first login.

## Recovery and hardware

A separate text console (Ctrl+Alt+F2) allows password login even if the desktop
is broken. SSH is optional. See [maintenance and recovery](maintenance-recovery.md)
for console repair and backup restoration. Pending setup or the latest completed
apply can be restored with `sudo ./setup.sh --rollback`, including after reboot.
It restores managed desktop
system files, the previous boot target, and login service states along with
the access baseline. It stops the graphical session. Installed packages and
personal files are retained. Completed rollback keeps the primary user's sudo
access and leaves root locked.

Accelerated graphics are recommended for a usable physical desktop and VM.
The playground uses `virtio-vga-gl` with 3D acceleration and an EGL render
backend. Plain virtio can run parts of the desktop with software rendering,
but the screen-sharing picker requires working GPU buffer allocation. Merely
setting `accel3d=yes` does not override an explicitly selected `virtio-vga`
device: choose `virtio-vga-gl` as well. No VM-specific rendering environment
override is baked into the preset. Physical GPU packages are selected through
the hardware presets; driver operation, monitor layouts, suspend/resume, and
high-refresh performance require separate tests on the target machine.

Upstream references: [launching Hyprland](https://wiki.hypr.land/getting-started/master-tutorial/),
[systemd integration](https://wiki.hypr.land/configuring/extra/systemd/),
[tuigreet](https://github.com/tuigreet/tuigreet), and
[desktop integration](https://wiki.hypr.land/useful-utilities/must-have/).
