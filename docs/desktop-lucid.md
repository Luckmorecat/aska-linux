# Lucid desktop

Lucid is a separate desktop choice from the default `hyprland-waybar` and
[minimal Hyprland](desktop-minimal.md), with two further [Niri choices](desktop-niri.md).
Lucid and Waybar both use Aska's
Hyprland, greetd/tuigreet password login, Chrome, audio, graphical administrator
identity and portal configuration. Lucid owns the bar, notifications, application
launcher, screen locker and graphical authentication agent. Hypridle remains a
dependency and is configured by Lucid; the Polkit daemon remains shared.

## Installation

On a fresh, booted Arch installation, from a separate local console:

```sh
./setup.sh --desktop lucid --plan
sudo ./setup.sh --desktop lucid --apply
```

Use `--user NAME` for another primary account. Add optional security, SSH, VM or
GPU presets as in [bootstrap](bootstrap.md). `--desktop lucid` adds the desktop
even with other presets and replaces a directly requested desktop preset.
The equivalent standalone preset is `--preset lucid`.

Apply finishes after verification. Test a new local password login and
password-required sudo, then verify after reboot:

```sh
sudo ./setup.sh --desktop lucid --verify
```

Timed confirmation is optional: add `--require-confirmation` to apply, then
repeat the same user/preset/SSH arguments with `--confirm` within ten minutes,
before rebooting. Repeat the same selections for verification. No desktop selector
defaults to `hyprland-waybar` when there are no explicit presets. `--preset base`
alone continues to select an administration baseline without a desktop.
`--desktop lucid-shell` is an alias for Lucid. Use `--list-desktops` to discover
all registered names and aliases. The generic selector replaces the former
`--lucid-desktop` option.

## Package and configuration ownership

Aska pins Lucid v1.21 at commit
`d1bcf8a69ddf76e8ed4be6bd4fc351b67ace3e00`. The reviewed recipe in
`packages/lucid/release.json` records its version, package revision (`1.21-2`),
commit, archive SHA256 and migration schema. The recipe in
`packages/lucid/PKGBUILD` verifies that archive before extracting it.
It builds `aska-lucid` as a temporary locked system user, then asks pacman to
install it. The runtime lives under `/usr/share/aska/lucid`. Official Arch
packages supply Quickshell, Qt and the selected feature dependencies. There is
no AUR helper and Aska does not execute Lucid's upstream installer.

The source archive currently includes a large optional wallpaper collection,
so downloading it takes about 1.2 GiB. That collection is excluded from the
installed runtime. Upstream code and asset license files are retained.
The upstream dock applications, cursor plugin, SDDM theme and application-default
changes are not installed automatically. Aska keeps greetd and the GTK file
chooser portal. The module includes wallpaper palettes, image/video wallpapers,
capture/OCR, recording, Cava, storage controls and the bundled Lumen, Lens and
Clock app launchers. Integrations such as KDE Connect, SongRec music recognition
and Pywal need their tools installed separately. The shell's settings show
unavailable integrations.

System starter files combine `config/hyprland-core/` and `config/lucid-desktop/`.
The independent Chrome module uses `config/chrome/` for `/etc/xdg/mimeapps.list`
system fallback defaults; personal browser preferences take precedence.
`/etc/aska/desktop-shell` records the selected desktop. At first login, the user
launcher creates a private writable Lucid copy under `~/.config/quickshell`,
seeds upstream defaults plus Aska's compact bar, numbered workspaces and
five-minute idle lock, and copies theme/wallpaper helpers and a shell-only
Matugen template. App launchers are registered without taking over MIME defaults
or file chooser portals.
The shared launcher copies starter files first, then runs Lucid's managed
`/etc/aska/session-before-start` hook to invoke `aska-lucid --seed`. Hyprland
starts only after onboarding succeeds; a failed seed can be retried at login.
It refuses an existing unmanaged Quickshell profile. Existing settings survive
subsequent logins and reapplication. Upstream currently requires the default
`~/.config` location; an alternative `XDG_CONFIG_HOME` is refused for Lucid.

The user service `aska-lucid.service` starts with Hyprland and stops with the
graphical session. Super+D toggles Lucid's launcher; Super+L locks through
Lucid, and Super+E opens Lumen. Other shortcuts match the [shared desktop](desktop-hyprland.md).
Lucid uses the distribution's login PAM service for password unlocking.

The shared `bluetooth` module in `desktop-core` installs BlueZ and enables its
service for every desktop. Lucid additionally loads the kernel's Bluetooth core
at boot and starts BlueZ even without an adapter. A managed greetd dependency
starts the backend at login even when no hardware activates `bluetooth.target`.
This lets Lucid's device queries finish promptly in VMs;
actual pairing and radio operation require physical-hardware testing. Bluetooth
service state, the module-load file, login dependency and onboarding hook
participate in configuration rollback.
Some desktop dependencies pull in the OpenSSH package for client support. This
does not enable sshd or change Aska's opt-in SSH policy.

Aska retains its shared Hyprland Lua settings and shortcuts. Lucid's upstream
full compositor configuration and its keybinding/settings modules are not
installed; edit the Aska Lua files for those compositor settings. Shell settings
such as bar layout, themes, dock and idle behavior remain available in Lucid.

Lucid's daily update check is off in Aska's initial preferences. Update the
reviewed pin through a newer trusted Aska CLI bundle rather than the in-shell
installer. `aska update --plan` inspects the installed runtime and managed profiles;
`sudo aska update` installs the bundled target and migrates eligible profiles.
The supported legacy origins are the reviewed v1.20.1 and v1.21 runtime baselines,
with Aska Hyprland provenance and unchanged managed code. The v1.20.1 route also
supports the genuine historical-source validation fixture; it does not imply
that Aska previously shipped that version.

Migration preserves settings, app pins and usage data, personal themes and
wallpapers, and safe unknown data. It records runtime identity, schema and baseline
hashes, stages and validates a replacement, and retains private backups under
`~/.config/.aska-lucid-state/`. Managed executable changes, unknown added code,
symlinks and unsafe ownership require review before replacement. Never change
only `ASKA_COMMIT` to force a profile to match.

A running Lucid session or affected application defers activation, while the
package can already be updated. Close affected apps, log out and log back in;
the trusted before-start lifecycle completes migration before the new session.
If activation was interrupted, the matching trusted bundle recovers forward
from its journal. Keep the reported backup and journal paths and resolve any
named conflict before retrying. See [update recovery](maintenance-recovery.md#update-results-and-recovery).

## Conflict policy and recovery

All five complete desktop profiles are mutually exclusive. Conflict detection
runs before package changes, again after installation, and during verification.
Lucid refuses installed Waybar, Mako, Dunst, SwayNC, Fuzzel, Mate Polkit,
Hyprlock or Swayidle; Waybar refuses `aska-lucid`, Dunst, SwayNC and Swayidle.
The local Lucid package also
declares these conflicts to pacman. Niri and Noctalia are also refused by the
Hyprland profiles. Shared Hypridle, Polkit, audio and portal
packages are allowed.

Aska refuses changing a configured desktop or adopting an existing personal
Hyprland/Quickshell profile for Lucid. After rollback, the same pinned Lucid
profile can resume when its Hyprland config was seeded by Aska at login (recorded
in `~/.config/hypr/.aska-profile`). Edited settings remain untouched. A matching
Quickshell pin alone does not establish that provenance; unknown, symlinked or
incompatible profiles still require manual review. It does not remove competing packages,
disable arbitrary personal autostarts or migrate existing desktops. Review such
a migration separately. Selecting a module controls Aska's installation; users
can still install or configure other software manually afterward.

Pending rollback restores managed system files and login service state; it does
not undo package installation or remove personal files created at login. Use a
text console for recovery and follow [maintenance and recovery](maintenance-recovery.md).

Upstream: [Lucid](https://github.com/Sn3akyy1/lucid),
[reviewed installer](https://github.com/Sn3akyy1/lucid/blob/d1bcf8a69ddf76e8ed4be6bd4fc351b67ace3e00/install.sh).
