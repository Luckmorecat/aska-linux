# Aska setup

Aska combines a system baseline with optional capabilities and one selected
desktop experience.

## Language

**Desktop**:
A selectable graphical desktop setup, such as minimal Hyprland,
Hyprland with Waybar, or Lucid on Hyprland.
A system can select one desktop alongside other capabilities.

**Desktop alias**:
An alternative name for the same desktop, with the same behavior and choices.

**Preset**:
A named, composable selection of capabilities and packages for a system.
A desktop is selected through a preset.

**Bundle preset**:
A preset that only selects other presets together, such as `recommended`.
_Avoid_: Wrapper preset, meta-preset

**Module**:
A capability with responsibility for its installation, configuration,
verification and recovery.
