# Gaming

The optional `game` preset installs Steam, Gamescope and gaming tools from
official Arch repositories. Select the desktop and GPU independently. The
existing `hardware-amd` and `hardware-nvidia` presets own their complete 64-bit
and 32-bit graphics libraries; there are no separate gaming GPU presets.

## Packages

| Purpose | Packages selected by `game` |
| --- | --- |
| Steam and game presentation | `steam`, `gamescope` |
| Overlay and configuration | `mangohud`, `lib32-mangohud`, `goverlay`, `which` (tool detection), `ttf-jetbrains-mono-nerd` (GOverlay's required Nerd Font) |
| Per-game performance settings | `gamemode`, `lib32-gamemode` |
| Vulkan diagnostics | `vulkan-tools` |
| Audio compatibility | `pipewire-alsa`, `openal` |
| Media and fonts | `gst-plugins-base-libs`, `ttf-liberation` |

Pacman installs required dependencies, including Steam's audio libraries and
device-access rules. The manifest does not select Protontricks, Winetricks,
system Wine, additional launchers, or a custom Proton build. Steam downloads its
own Proton and runtime versions as needed. Log into Steam as the regular user
and use Valve's Proton initially; game-specific compatibility choices belong
in Steam. Installing these packages does not change Steam preferences or enable
tools for every game.

GOverlay uses `which` to detect MangoHud, so the preset includes it explicitly.
Its current first-launch setup also downloads optional graphics components into
the user's profile; those downloads are separate from Aska's package transaction.

## Enable multilib first

`game`, `hardware-amd` and `hardware-nvidia` require Arch's `[multilib]`
repository, including when a GPU preset is selected without `game`. Before
preview/apply, enable the existing section in `/etc/pacman.conf` by uncommenting
both lines:

```ini
[multilib]
Include = /etc/pacman.d/mirrorlist
```

If the repository is already configured through another included file, retain
that configuration rather than adding a duplicate. Check the effective list:

```sh
pacman-conf --repo-list
```

It must include `multilib`; `multilib-testing` alone is insufficient. The shared
internal `multilib` module checks configuration before account discovery and
package installation, repeats the check in privileged preflight and verifies
it afterward. It does not edit pacman configuration or refresh databases.
The normal apply transaction runs `pacman -Syu --needed` for a complete upgrade
and installation; no separate database refresh is needed during preview.

## Select and apply

For an AMD machine using Hyprland/Waybar:

```sh
./setup.sh --user alex --desktop hyprland-waybar --preset hardware-amd --preset game --plan
sudo ./setup.sh --user alex --desktop hyprland-waybar --preset hardware-amd --preset game --apply
```

Use your actual account and selected desktop. Replace `hardware-amd` with
`hardware-nvidia` for supported NVIDIA hardware. See [hardware requirements](hardware.md)
before selecting a driver. An existing manually managed GPU stack can be used
without either hardware preset, but it must provide the correct 64/32-bit
OpenGL and Vulkan drivers; review any provider selection offered by pacman.

Apply finishes automatically. Test a fresh local login and sudo, reboot for
driver changes when needed, then repeat the selections with `--verify`.
If apply used `--require-confirmation`, run the matching `--confirm` within
ten minutes and before rebooting. As with other presets, package changes
and upgrades are outside configuration rollback.

`--preset game` alone requires only `base`; it does not select a compositor,
browser or GPU. Include `--desktop NAME` when setting up a desktop. Existing
personal desktop files and Steam data are not managed by this preset.

## Use tools per game

Steam launch options can enable GameMode or MangoHud independently:

```text
gamemoderun %command%
mangohud %command%
```

To run a game in fullscreen Gamescope, use:

```text
gamescope -f -- %command%
```

For an overlay inside Gamescope, use its MangoApp integration rather than
wrapping Gamescope in ordinary MangoHud:

```text
gamescope -f --mangoapp -- %command%
```

Some Niri games need the SDL backend and cursor grab workaround:

```text
gamescope -f --backend sdl --force-grab-cursor -- %command%
```

Apply workarounds only to affected games. Keep the desktop's normal lock/idle
behavior and check that gameplay inhibits idle appropriately. If Ananicy is
managed separately, review its interaction with GameMode before combining them.
No global GPU overrides, shader-cache limits, kernel parameters, firewall rules
or Bluetooth service changes are applied by `game`.

## Validation scope

Automated checks cover selection composition and multilib refusal before
account/package changes. `--verify` checks selected packages and repository
configuration; it does not log into Steam, launch a game or measure rendering.
The [VM validation record](../vm/docs/gaming-validation.md) covers actual
installation/confirmation, reapply/rollback, cold boot, Steam/GOverlay startup,
64/32-bit rendering, audio flow and the GOverlay `which` dependency fix. It also
records the virtual GPU's Gamescope/MangoApp and CPU-governor limitations.
Physical gaming acceptance remains pending. On the intended machine, test:

- Hardware Vulkan rendering (`vulkaninfo --summary`), native and Proton games,
  and a real 32-bit rendering path.
- Audio, fullscreen/alt-tab behavior, mouse capture and the intended monitor
  resolution/refresh rate.
- Controller input when used, idle inhibition, suspend/resume and a cold boot.
- GameMode/MangoHud and Gamescope separately before combining them.

## Upstream references

- [Arch Steam package and dependencies](https://archlinux.org/packages/multilib/x86_64/steam/)
- [Valve Proton](https://github.com/ValveSoftware/Proton)
- [Gamescope](https://github.com/ValveSoftware/gamescope)
- [MangoHud and MangoApp integration](https://github.com/flightlessmango/MangoHud#gamescope)
- [GameMode](https://github.com/FeralInteractive/gamemode)
- [Niri fullscreen game guidance](https://niri-wm.github.io/niri/Application-Issues.html#fullscreen-games)
