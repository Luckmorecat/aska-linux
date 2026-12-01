"""Every tool a shipped key binding or startup line calls is in the shared desktop packages."""
from pathlib import Path
import unittest

PROJECT = Path(__file__).resolve().parents[1]
# Tool name -> package that provides it.
TOOLS = {'brightnessctl': 'brightnessctl', 'playerctl': 'playerctl', 'grim': 'grim', 'slurp': 'slurp',
         'wl-copy': 'wl-clipboard', 'wpctl': 'wireplumber', 'xdg-user-dir': 'xdg-user-dirs',
         'xdg-user-dirs-update': 'xdg-user-dirs', 'kitty': 'kitty'}


def packages(name):
    return {line.strip() for line in (PROJECT / 'packages/presets' / name).read_text().splitlines()
            if line.strip() and not line.startswith('#')}


class ComfortTests(unittest.TestCase):
    def test_core_bindings_only_call_tools_from_the_shared_desktop_packages(self):
        common = packages('desktop-common.txt')
        for config in ['config/hyprland-core/hypr/hyprland.lua', 'config/niri-core/niri/config.kdl']:
            text = (PROJECT / config).read_text()
            for tool, package in TOOLS.items():
                with self.subTest(config=config, tool=tool):
                    self.assertIn(package, common)
            for key in ['XF86MonBrightnessUp', 'XF86MonBrightnessDown', 'XF86AudioPlay', 'XF86AudioNext',
                        'XF86AudioPrev', 'XF86AudioMicMute', 'XF86AudioMute', 'Print']:
                with self.subTest(config=config, key=key):
                    self.assertIn(key, text)
            for tool in ['brightnessctl', 'playerctl', 'wpctl']:
                self.assertIn(tool, text)
        hyprland = (PROJECT / 'config/hyprland-core/hypr/hyprland.lua').read_text()
        for tool in ['grim', 'slurp', 'wl-copy', 'xdg-user-dir PICTURES']:
            self.assertIn(tool, hyprland)

    def test_every_desktop_creates_the_standard_home_folders_at_startup(self):
        for config in ['config/hyprland-desktop/hypr/aska-shell.lua', 'config/waybar-desktop/hypr/aska-shell.lua',
                       'config/lucid-desktop/hypr/aska-shell.lua', 'config/niri-core/niri/config.kdl']:
            with self.subTest(config=config):
                self.assertIn('xdg-user-dirs-update', (PROJECT / config).read_text())

    def test_shared_desktop_and_upkeep_carry_the_comfort_packages(self):
        self.assertLessEqual({'noto-fonts-emoji', 'udisks2', 'xdg-user-dirs', 'slurp'}, packages('desktop-common.txt'))
        self.assertLessEqual({'unzip', '7zip', 'fwupd'}, packages('upkeep.txt'))


if __name__ == '__main__':
    unittest.main()
