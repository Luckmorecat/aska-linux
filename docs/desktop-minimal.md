# Minimal Hyprland

`--desktop hyprland` selects a minimal Aska Hyprland setup. The equivalent
preset is `--preset hyprland`. This is a separate desktop choice from the
default `hyprland-waybar`, `lucid`, and the two [Niri choices](desktop-niri.md).

It includes Hyprland, greetd/tuigreet password login, Kitty, PipeWire/WirePlumber,
Hyprland and GTK portals, clipboard and screenshot tools, fonts, and XWayland.
Hyprlock, Hypridle and the MATE polkit agent provide password locking and
graphical authentication. Hypridle locks after five idle minutes and before
suspend. The MATE desktop is not installed.

No browser, bar, application launcher, notification shell, Lucid or Quickshell
is selected. Add `--preset chrome` to include the independent browser module
and its system fallback defaults. Without it, no browser defaults are set. The starter
configuration supplies basic keybindings and window settings; it is a small
Aska configuration rather than Hyprland's factory configuration.

## Installation

On a fresh installed Arch system, use a separate console such as Ctrl+Alt+F2:

```sh
./setup.sh --user alex --desktop hyprland --plan
sudo ./setup.sh --user alex --desktop hyprland --apply
```

Add security, SSH, VM or GPU presets as described in [bootstrap](bootstrap.md).
Apply finishes after verification. Test a new password login and sudo, then
use `--verify` after reboot. Timed confirmation is optional: add
`--require-confirmation` to apply and confirm within ten minutes, before rebooting.

## Daily use and configuration

Super+Enter opens Kitty; launch applications from the terminal. Super+L locks,
Super+Q closes the focused window, and Super+Shift+E logs out. Workspace, focus,
window and audio controls match the [Waybar desktop](desktop-hyprland.md).
Super+D has no binding because no application launcher is included.

Sources combine `config/hyprland-core/` with `config/hyprland-desktop/`. First login
copies missing files into the user's configuration directory, preserving
existing files and later personal edits. Reapplying updates system starter
files only. Add preferred applications and desktop tools explicitly.

Desktop choices are exclusive. Changing an installed Aska desktop requires
manual review; the installer does not remove packages or migrate profiles.
The shared password-login and recovery behavior is described in the
[Waybar guide](desktop-hyprland.md#recovery-and-hardware).

The minimal selection has automated resolver, onboarding and lifecycle checks.
The historical [fresh-VM validation](../vm/docs/minimal-hyprland-validation.md) records password
login, rendering, shortcuts, locking, authentication, audio, portals,
reapplication, rollback and cold-boot persistence. Physical-hardware validation
remains separate; that checkpoint predates the shared desktop refactor and Niri support.
