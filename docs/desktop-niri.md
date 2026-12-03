# Niri and Niri with Noctalia

`--desktop niri` and `--desktop niri-noctalia` are complete alternatives to the
three Hyprland profiles. Their equivalent presets have the same names. Choose
one desktop for a fresh installed Arch system. The default remains
`hyprland-waybar`; explicit `--preset base` stays headless.

Both Niri profiles include Kitty, PipeWire/WirePlumber, fonts, clipboard and
screenshot tools, password login, GNOME screencasting and GTK file-dialog
portals, and Xwayland satellite. Neither selects Chrome, Hyprland, its portal,
Waybar, Lucid or Quickshell. Add `--preset chrome` for the independent browser
module and its system fallback defaults; personal browser preferences win.

| Choice | Service ownership |
| --- | --- |
| `niri` | Swaylock, Swayidle and MATE authentication agent; no bar, application launcher or notification shell |
| `niri-noctalia` | Native Noctalia owns bar, launcher, notifications, lock screen, idle and authentication; no standalone lock/idle/agent services |

## Installation

Use a separate text console such as Ctrl+Alt+F2 on the target Arch installation:

```sh
./setup.sh --user alex --desktop niri --plan
sudo ./setup.sh --user alex --desktop niri --apply
```

For Noctalia with optional Chrome:

```sh
./setup.sh --user alex --desktop niri-noctalia --preset chrome --plan
sudo ./setup.sh --user alex --desktop niri-noctalia --preset chrome --apply
```

Add security, optional SSH, VM or GPU presets as described in
[bootstrap](bootstrap.md). Apply finishes after verification. Test a fresh local
password login and sudo, then use `--verify` after reboot. Timed confirmation
is optional through `--require-confirmation`; see bootstrap for its deadline
and matching `--confirm` command. Configuration verification does not
prove working graphical login or screen sharing.

The shared greetd/tuigreet greeter uses tty1, remembers the username and still
requires a password. It runs `/usr/local/bin/aska-niri` as the authenticated
user. That wrapper seeds missing personal configuration, requires any managed
before-start hook to succeed, then executes `niri-session`. The distribution's
session script supplies systemd session targets and portal environment handling.
No autologin or Noctalia greeter is installed.

## Controls and configuration

Super is usually the Windows key. The starter keyboard layout is US; change
`input.keyboard.xkb.layout` in your personal Niri config for another layout.

| Shortcut | Action |
| --- | --- |
| Super+Enter | Kitty terminal |
| Super+Q | Close focused window |
| Super+Left/Right | Focus a column |
| Super+Up/Down | Focus a window in a column |
| Super+Shift+arrows | Move a column or window |
| Super+Page Up/Down | Change workspace |
| Super+Ctrl+Page Up/Down | Move column to another workspace |
| Super+[ / Super+] | Move a window into or out of the neighbouring column |
| Super+R | Cycle preset column widths |
| Super+M | Maximize the column |
| Super+F | Fullscreen |
| Super+V | Toggle floating |
| Super+Shift+V | Switch focus between floating and tiled windows |
| Super+O | Overview |
| Super+L | Password lock through the selected profile |
| Super+D | Noctalia launcher; unbound in minimal Niri |
| Super+Shift+E | Request logout with Niri confirmation |
| Super+Shift+/ | Show Niri's list of important shortcuts |
| Print | Niri screenshot picker |
| Volume and microphone mute keys | PipeWire volume/mute |
| Brightness keys | Screen brightness in 5% steps |
| Play, next and previous keys | Control the active media player |

Minimal Niri shows that list at each login; Noctalia shows its own welcome
instead, so its overlay skips the list at startup.

An account that already has its own `config.kdl` keeps it and does not get
bindings added later.

Minimal Niri starts `aska-niri-idle.service` and `aska-polkit-agent.service`
through Niri's startup configuration. They stop with the graphical session.
Swayidle locks after five minutes, turns monitors off after ten, and requests
locking on logind lock and before sleep. Its `-w` plus Swaylock's `-f` waits for
the lock before releasing the sleep inhibitor. Ordinary input wakes Niri's
monitors. MATE supplies only the authentication agent, not its desktop.

Noctalia starts with `spawn-at-startup "noctalia"` in the selected Niri overlay.
Aska uses the official Arch `noctalia` package and the native
[v5.5.0 integration](https://docs.noctalia.dev/noctalia/v5.5.0/compositor-settings/niri/).
There is no private runtime, upstream installer or legacy Quickshell command.
The starter enables Noctalia's polkit agent, password lock and lock-before-sleep,
with no passwordless grace or empty-password submission. Its native idle
behaviors explicitly lock after 600 seconds and turn monitors off after 660
seconds. Suspend is not scheduled automatically. These settings matter because
[polkit](https://docs.noctalia.dev/noctalia/v5.5.0/configuration/shell/) and
[idle behaviors](https://docs.noctalia.dev/noctalia/v5.5.0/services/idle/) default
to disabled upstream. Configure additional shell features through Noctalia.
The shared desktop core provides [GNOME Keyring](keyring.md), unlocked through
password login, for Noctalia's encrypted persistent storage and calendar
credentials. An existing profile's default collection must also be unlocked;
run `aska-keyring-check` in the session. See upstream
[Secret Service requirements](https://docs.noctalia.dev/noctalia/v5.5.0/configuration/secret-service/).

System starter sources combine `config/niri-core/` with either
`config/niri-desktop/` or `config/noctalia-desktop/`, installed under
`/etc/aska/desktop`. The main Niri file includes the selected `aska-shell.kdl`.
Niri >=25.11 is required for these configuration includes. First login copies
missing files into `${XDG_CONFIG_HOME:-$HOME/.config}` with private permissions.
Existing files, existing/dangling symlinks and personal edits survive login and
reapply. If an existing Niri config lacks Aska's include, review and incorporate
the service startup and bindings yourself; Aska does not overwrite that config.

Native Noctalia reads direct `*.toml` files in `~/.config/noctalia/`, including
the seeded `config.toml`. GUI overrides under
`${XDG_STATE_HOME:-$HOME/.local/state}/noctalia/settings.toml` merge last and can
override the starter. Aska leaves that state untouched. Standard XDG config
paths work; a custom `NOCTALIA_CONFIG_HOME` is a separate home root whose
`noctalia/` directory must be configured by the user. See
[configuration and validation](https://docs.noctalia.dev/noctalia/v5.5.0/configuration/).

## Portals, compatibility and recovery

The Niri-specific `xdg-desktop-portal/niri-portals.conf` selects GNOME for
ScreenCast and GTK for FileChooser, so Nautilus is not required for dialogs.
PipeWire supplies screencast transport. Do not set `GDK_BACKEND` globally.
Niri starts `xwayland-satellite` >=0.7 on demand and exports `DISPLAY` itself;
no manual satellite autostart or fixed `DISPLAY` is configured. See upstream
[session startup](https://niri-wm.github.io/niri/Getting-Started.html),
[portals](https://niri-wm.github.io/niri/Important-Software.html) and
[X11 integration](https://niri-wm.github.io/niri/Xwayland.html).

Profile conflicts are checked read-only before package changes, after installation
and during verification. Installed Hyprland or its portal blocks Niri; installed
Niri or Noctalia blocks Hyprland profiles. The profile marker also refuses
switches between minimal Niri and Noctalia. Competing bars, notifications,
launchers and profile-specific lock/idle/agent packages are refused. Aska does
not remove packages, migrate desktops or disable personal autostarts.

Use Ctrl+Alt+F2 for repair. Pending `--rollback` stops greetd and restores managed
system files, the previous boot target and login service states. It retains
installed packages and personal files, including Noctalia GUI state. See
[maintenance and recovery](maintenance-recovery.md).

Local tests cover profile resolution/exclusion, source checks, password-login
configuration, safe user seeding, hook failures, managed-file verification and
saved rollback in temporary fixtures. [Fresh VM validation](../vm/docs/niri-validation.md)
also established native Niri/Noctalia configuration validation, password login
and unlock, graphical authentication, virtual audio with sink-monitor capture,
actual screen-sharing frame consumption and cold boot for both profiles.
Physical GPU/output behavior, multiple monitors, full idle deadlines and
suspend/resume remain unvalidated. Historical Hyprland VM records
apply to their recorded commits.
