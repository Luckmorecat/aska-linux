"""Registered desktop discovery, aliases and selection without host changes."""
from pathlib import Path
from itertools import permutations
import shutil
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class DesktopSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ['scripts', 'presets', 'packages']:
            shutil.copytree(PROJECT / name, self.root / name)
        shutil.copy(PROJECT / 'setup.sh', self.root / 'setup.sh')
        # Stop before host inspection: keep the real CLI, resolver and validation.
        with (self.root / 'scripts/lib/bootstrap.sh').open('a') as file:
            file.write('''
check_platform() {
  printf 'steps=%s\\npackages=%s\\npresets=%s\\n' "${steps[*]}" "${packages[*]}" "${selected_presets[*]}"
  exit 0
}
''')

    def run_setup(self, *args):
        return subprocess.run(['bash', str(self.root / 'setup.sh'), '--user', 'alex', *args],
                              text=True, capture_output=True)

    def test_each_desktop_selects_only_its_own_shell_and_packages(self):
        for args, chosen, excluded in [
            ([], 'waybar', {'quickshell'}),
            (['--desktop', 'hyprland-waybar'], 'waybar', {'quickshell'}),
            (['--desktop', 'default'], 'waybar', {'quickshell'}),
            (['--desktop', 'hyprland'], 'hyprland', {'waybar', 'mako', 'fuzzel', 'quickshell', 'base-devel', 'curl'}),
            (['--preset', 'hyprland'], 'hyprland', {'waybar', 'quickshell'}),
            (['--desktop', 'lucid'], 'lucid', {'waybar', 'mako', 'fuzzel', 'mate-polkit', 'hyprlock'}),
            (['--desktop', 'lucid-shell'], 'lucid', {'waybar'}),
            (['--preset', 'desktop-hyprland', '--desktop', 'lucid'], 'lucid', {'waybar'}),
            (['--desktop', 'lucid', '--preset', 'desktop-hyprland'], 'lucid', {'waybar'}),
            (['--preset', 'lucid'], 'lucid', {'waybar'}),
            (['--preset', 'base', '--desktop', 'lucid'], 'lucid', {'waybar'}),
            (['--desktop', 'niri'], 'niri', {'hyprland', 'xdg-desktop-portal-hyprland', 'noctalia', 'waybar', 'mako', 'fuzzel', 'quickshell', 'base-devel', 'curl'}),
            (['--preset', 'niri'], 'niri', {'hyprland', 'noctalia'}),
            (['--desktop', 'niri-noctalia'], 'noctalia', {'hyprland', 'xdg-desktop-portal-hyprland', 'swayidle', 'swaylock', 'hypridle', 'hyprlock', 'mate-polkit', 'waybar', 'mako', 'fuzzel', 'quickshell', 'base-devel', 'curl'}),
            (['--preset', 'niri-noctalia'], 'noctalia', {'hyprland', 'swayidle', 'mate-polkit'}),
        ]:
            with self.subTest(args=args):
                result = self.run_setup(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = dict(line.split('=', 1) for line in result.stdout.splitlines())
                niri = chosen in {'niri', 'noctalia'}
                expected = ['admin', 'desktop', 'bluetooth', 'keyring', 'niri-core' if niri else 'hyprland-core']
                if chosen in {'waybar', 'lucid'}:
                    expected.append('chrome')
                self.assertEqual(lines['steps'].split(), expected + [chosen])
                packages = set(lines['packages'].split())
                self.assertTrue({'greetd', 'kitty', 'pipewire', 'wireplumber', 'polkit', 'bluez', 'bluez-utils', 'gnome-keyring', 'libsecret'} <= packages)
                self.assertEqual('bluez-obex' in packages, chosen == 'lucid')
                if niri:
                    self.assertNotIn('chrome', lines['steps'])
                    self.assertTrue({'niri', 'xdg-desktop-portal-gnome', 'xdg-desktop-portal-gtk', 'xwayland-satellite'} <= packages)
                    self.assertTrue(({'swaylock', 'swayidle', 'mate-polkit'} if chosen == 'niri' else {'noctalia'}) <= packages)
                else:
                    self.assertTrue({'hyprland', 'hypridle'} <= packages)
                self.assertTrue(packages.isdisjoint(excluded))

    def test_minimal_desktop_never_loads_the_browser_or_other_shells(self):
        for name in ['chrome', 'waybar', 'lucid']:
            (self.root / f'scripts/modules/{name}.sh').write_text('exit 99\n')
        result = self.run_setup('--desktop', 'hyprland')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('steps=admin desktop bluetooth keyring hyprland-core hyprland\n', result.stdout)

    def test_explicit_base_still_supports_a_system_without_a_desktop(self):
        result = self.run_setup('--preset', 'base')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('steps=admin\n', result.stdout)
        self.assertNotIn('hyprland', result.stdout)
        self.assertNotIn('bluetooth', result.stdout)
        self.assertNotIn('bluez', result.stdout)
        self.assertNotIn('keyring', result.stdout)
        self.assertNotIn('libsecret', result.stdout)

    def test_chrome_composes_with_base_and_each_desktop_once(self):
        for args in [('--preset', 'base'), ('--desktop', 'hyprland'),
                     ('--desktop', 'hyprland-waybar'), ('--desktop', 'lucid'),
                     ('--desktop', 'niri'), ('--desktop', 'niri-noctalia')]:
            for selection in [(*args, '--preset', 'chrome'), ('--preset', 'chrome', *args)]:
                with self.subTest(selection=selection):
                    result = self.run_setup(*selection)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    selected = dict(line.split('=', 1) for line in result.stdout.splitlines())
                    steps = selected['steps'].split()
                    self.assertEqual(steps.count('chrome'), 1)
                    if args == ('--preset', 'base'):
                        self.assertEqual(steps, ['admin', 'chrome'])
                        self.assertNotIn('hyprland', selected['packages'])

    def test_selector_replaces_direct_desktop_presets_in_either_direction(self):
        for chosen, previous, module in [
            ('lucid', 'desktop-hyprland', 'lucid'),
            ('hyprland-waybar', 'lucid', 'waybar'),
            ('hyprland', 'desktop-hyprland', 'hyprland'),
            ('hyprland-waybar', 'hyprland', 'waybar'),
        ]:
            with self.subTest(chosen=chosen):
                result = self.run_setup('--preset', 'security', '--preset', previous,
                                        '--preset', 'vm', '--desktop', chosen)
                self.assertEqual(result.returncode, 0, result.stderr)
                selected = dict(line.split('=', 1) for line in result.stdout.splitlines())
                expected = ['admin', 'firewall', 'desktop', 'bluetooth', 'keyring', 'hyprland-core']
                if module != 'hyprland':
                    expected.append('chrome')
                self.assertEqual(selected['steps'].split(), expected + [module, 'guest-agent'])

    def test_selector_does_not_override_conflicting_preset_dependencies(self):
        (self.root / 'presets/indirect.preset').write_text('requires lucid\n')
        result = self.run_setup('--preset', 'indirect', '--desktop', 'hyprland-waybar')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('both provide desktop-shell', result.stderr)
        self.assertNotIn('steps=', result.stdout)

    def test_two_registered_desktops_conflict_even_when_reusing_one_provider(self):
        (self.root / 'presets/alternative.preset').write_text(
            'desktop alternative\nrequires hyprland-core\nstep waybar\n')
        result = self.run_setup('--preset', 'desktop-hyprland', '--preset', 'alternative')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Conflicting desktop selections', result.stderr)
        self.assertNotIn('steps=', result.stdout)

    def test_canonical_and_alias_selections_produce_identical_saved_selections(self):
        for names in [('hyprland-waybar', 'default'), ('lucid', 'lucid-shell')]:
            with self.subTest(names=names):
                results = [self.run_setup('--desktop', name) for name in names]
                for result in results:
                    self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(results[0].stdout, results[1].stdout)

    def test_default_can_be_changed_in_registration_data_without_runner_edits(self):
        runner = (self.root / 'scripts/lib/runner.sh').read_bytes()
        waybar = self.root / 'presets/desktop-hyprland.preset'
        waybar.write_text(waybar.read_text().replace('desktop-default yes', 'desktop-default no'))
        lucid = self.root / 'presets/lucid.preset'
        lucid.write_text(lucid.read_text() + 'desktop-default yes\n')
        for args in [[], ['--desktop', 'default']]:
            with self.subTest(args=args):
                result = self.run_setup(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('steps=admin desktop bluetooth keyring hyprland-core chrome lucid\n', result.stdout)
        self.assertEqual((self.root / 'scripts/lib/runner.sh').read_bytes(), runner)

    def test_invalid_missing_and_repeated_desktop_arguments_are_rejected(self):
        for args in [
            ['--desktop'], ['--desktop', ''], ['--desktop', '../lucid'],
            ['--desktop', 'unknown'], ['--desktop', 'waybar'], ['--desktop', '$(touch unsafe)'],
            ['--desktop', 'lucid', '--desktop', 'waybar'],
            ['--desktop', 'lucid', '--desktop', 'lucid'], ['--lucid-desktop'],
            ['--preset', '', '--desktop', 'lucid'],
        ]:
            with self.subTest(args=args):
                result = self.run_setup(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Error:', result.stderr)
                self.assertNotIn('steps=', result.stdout)
        self.assertFalse((self.root / 'unsafe').exists())

    def test_help_and_listing_discover_desktops_without_loading_feature_code(self):
        (self.root / 'scripts/modules/lucid.sh').write_text('exit 99\n')
        path = self.root / 'presets/lucid.preset'
        path.write_text(path.read_text().replace(
            'Hyprland with the pinned Lucid desktop shell', 'Example $(touch unsafe)'))
        for flag in ['--help', '--list-desktops']:
            with self.subTest(flag=flag):
                result = self.run_setup(flag)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('hyprland-waybar (default)', result.stdout)
                self.assertIn('Minimal Hyprland', result.stdout)
                self.assertIn('lucid-shell', result.stdout)
                self.assertIn('niri-noctalia', result.stdout)
                self.assertIn('Minimal Niri', result.stdout)
                self.assertIn('Example $(touch unsafe)', result.stdout)
                self.assertNotIn('steps=', result.stdout)
        self.assertFalse((self.root / 'unsafe').exists())

    def test_duplicate_names_aliases_and_defaults_fail_before_loading_modules(self):
        path = self.root / 'presets/lucid.preset'
        original = path.read_text()
        for metadata, error in [
            ('desktop hyprland-waybar\n', 'Duplicate desktop name or alias'),
            ('desktop extra\ndesktop-alias hyprland-waybar\n', 'Duplicate desktop name or alias'),
            ('desktop extra\ndesktop-alias hyprland\n', 'Duplicate desktop name or alias'),
            ('desktop extra\ndesktop-alias repeat\ndesktop-alias repeat\n', 'Duplicate desktop name or alias'),
            ('desktop extra\ndesktop-default yes\n', 'Multiple default desktops'),
            ('desktop extra\ndesktop other\n', 'Multiple desktop declarations'),
            ('desktop extra\ndesktop-default yes\ndesktop-default no\n', 'Multiple desktop-default declarations'),
        ]:
            with self.subTest(metadata=metadata):
                path.write_text(metadata + 'requires base\n')
                result = self.run_setup('--list-desktops')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)
                self.assertNotIn('steps=', result.stdout)
        path.write_text(original)

    def test_invalid_registration_data_and_missing_default_are_rejected(self):
        path = self.root / 'presets/lucid.preset'
        original = path.read_text()
        for metadata in [
            'desktop default\n', 'desktop ../outside\n', 'desktop $(touch unsafe)\n',
            'desktop lucid extra\n', 'desktop\n', 'desktop-alias standalone\n',
            'desktop-default yes\n', 'desktop lucid\ndesktop-default sometimes\n',
        ]:
            with self.subTest(metadata=metadata):
                path.write_text(metadata + 'requires base\n')
                result = self.run_setup('--list-desktops')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Error:', result.stderr)
        path.write_text(original)
        default = self.root / 'presets/desktop-hyprland.preset'
        default.write_text(default.read_text().replace('desktop-default yes', 'desktop-default no'))
        result = self.run_setup('--list-desktops')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('exactly one default desktop', result.stderr)
        self.assertFalse((self.root / 'unsafe').exists())

    def test_registered_desktop_requires_a_shell_provider(self):
        (self.root / 'presets/broken.preset').write_text('desktop broken\nrequires base\n')
        result = self.run_setup('--desktop', 'broken')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('must select a module providing desktop-shell', result.stderr)
        self.assertNotIn('steps=', result.stdout)

    def test_desktop_discovery_rejects_symlinked_preset_files(self):
        (self.root / 'presets/linked.preset').symlink_to(self.root / 'presets/lucid.preset')
        result = self.run_setup('--list-desktops')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Invalid preset file', result.stderr)

    def test_incompatible_presets_fail_in_both_orders_before_platform_checks(self):
        for names in permutations(['desktop-hyprland', 'lucid', 'hyprland', 'niri', 'niri-noctalia'], 2):
            with self.subTest(names=names):
                result = self.run_setup('--preset', names[0], '--preset', names[1], '--apply')
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stderr, 'both provide desktop-(shell|compositor)')
                self.assertNotIn('steps=', result.stdout)

    def test_common_core_alone_requires_a_shell_provider(self):
        result = self.run_setup('--preset', 'hyprland-core')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('requires a desktop shell', result.stderr)

    def test_installed_conflicts_fail_without_package_mutation_and_keep_backends(self):
        program = r'''
set -euo pipefail
source "$1/scripts/lib/presets.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
declare -A package_seen=()
# Keep the installed fixture separate from pacman's positional parameters.
installed=$2
pacman() { [[ $1 == -Q ]] || exit 90; [[ $2 == "$installed" ]]; }
modules_check_package_conflicts "$3"
'''
        for installed, shell, blocked in [
            ('waybar', 'lucid', True), ('mako', 'lucid', True),
            ('mate-polkit', 'lucid', True), ('aska-lucid', 'waybar', True),
            ('dunst', 'waybar', True), ('swaync', 'waybar', True),
            ('hypridle', 'lucid', False), ('polkit', 'lucid', False),
            ('pipewire', 'lucid', False), ('quickshell', 'waybar', False),
            ('waybar', 'hyprland', True), ('aska-lucid', 'hyprland', True),
            ('fuzzel', 'hyprland', True), ('hyprlock', 'hyprland', False),
            ('mate-polkit', 'hyprland', False), ('pipewire', 'hyprland', False),
            ('niri', 'hyprland', True), ('noctalia', 'waybar', True),
            ('hyprland', 'niri-core', True), ('xdg-desktop-portal-hyprland', 'niri-core', True),
            ('noctalia', 'niri', True), ('hypridle', 'niri', True),
            ('swayidle', 'noctalia', True), ('mate-polkit', 'noctalia', True),
            ('polkit', 'noctalia', False), ('pipewire', 'noctalia', False),
        ]:
            with self.subTest(installed=installed, shell=shell):
                result = subprocess.run(['bash', '-c', program, 'test', str(PROJECT), installed, shell],
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode != 0, blocked, result.stderr)
                if blocked:
                    self.assertIn('conflicts with installed package', result.stderr)
                self.assertNotIn('unexpected mutation', result.stderr)



if __name__ == '__main__':
    unittest.main()
