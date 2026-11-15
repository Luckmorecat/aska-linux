"""Desktop selection, conflict boundaries and private Lucid onboarding."""
import json
import os
from pathlib import Path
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
  printf 'steps=%s\\npackages=%s\\n' "${steps[*]}" "${packages[*]}"
  exit 0
}
''')

    def run_setup(self, *args):
        return subprocess.run(['bash', str(self.root / 'setup.sh'), *args],
                              text=True, capture_output=True)

    def test_default_and_explicit_lucid_select_only_one_complete_desktop(self):
        for args, chosen, excluded in [
            ([], 'waybar', {'quickshell'}),
            (['--lucid-desktop'], 'lucid', {'waybar', 'mako', 'fuzzel', 'mate-polkit', 'hyprlock'}),
            (['--preset', 'desktop-hyprland', '--lucid-desktop'], 'lucid', {'waybar'}),
            (['--lucid-desktop', '--preset', 'desktop-hyprland'], 'lucid', {'waybar'}),
            (['--preset', 'lucid'], 'lucid', {'waybar'}),
            (['--preset', 'base', '--lucid-desktop'], 'lucid', {'waybar'}),
        ]:
            with self.subTest(args=args):
                result = self.run_setup(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = dict(line.split('=', 1) for line in result.stdout.splitlines())
                self.assertEqual(lines['steps'].split(), ['admin', 'desktop', chosen])
                packages = set(lines['packages'].split())
                self.assertTrue({'hyprland', 'greetd', 'pipewire', 'polkit', 'hypridle'} <= packages)
                self.assertTrue(packages.isdisjoint(excluded))

    def test_explicit_base_still_supports_a_system_without_a_desktop(self):
        result = self.run_setup('--preset', 'base')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('steps=admin\n', result.stdout)
        self.assertNotIn('hyprland', result.stdout)

    def test_incompatible_presets_fail_in_both_orders_before_platform_checks(self):
        for names in [('desktop-hyprland', 'lucid'), ('lucid', 'desktop-hyprland')]:
            with self.subTest(names=names):
                result = self.run_setup('--preset', names[0], '--preset', names[1], '--apply')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('both provide desktop-shell', result.stderr)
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
        ]:
            with self.subTest(installed=installed, shell=shell):
                result = subprocess.run(['bash', '-c', program, 'test', str(PROJECT), installed, shell],
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode != 0, blocked, result.stderr)
                if blocked:
                    self.assertIn('conflicts with installed package', result.stderr)
                self.assertNotIn('unexpected mutation', result.stderr)


class LucidSeedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / 'home'
        self.config = self.home / '.config'
        (self.config / 'lucid').mkdir(parents=True)
        shutil.copy(PROJECT / 'config/lucid-desktop/lucid/aska-prefs.json',
                    self.config / 'lucid/aska-prefs.json')
        self.origin = self.root / 'runtime'
        self.origin.mkdir()
        (self.origin / 'ASKA_COMMIT').write_text('pinned-revision\n')
        for directory in ['defaults', 'lucidprefs', 'lucidbar', 'luciddocks', 'lucidmoji',
                          'lucidkeys', 'lucidwidgets', 'support/lucid/themes/test',
                          'support/lucid/themes/nord', 'support/wallpaper',
                          'support/matugen/templates', 'support/cava']:
            (self.origin / directory).mkdir(parents=True)
        for name in ['prefs', 'blur', 'clock_reminders', 'mpris_shazam', 'usage',
                     'wallpaper', 'moji-config', 'moji-state', 'keys-state', 'widgets']:
            (self.origin / 'defaults' / (name + '.json')).write_text('{"upstream": true}\n')
        for name in ['launch-shell.sh', 'helper.py']:
            (self.origin / 'support/lucid' / name).write_text('# fixture\n')
        for name in ['support/wallpaper/set-wallpaper.sh',
                     'support/matugen/templates/quickshell-colors.json',
                     'support/cava/quickshell.conf', 'support/lucid/wallpaper-outputs.conf',
                     'support/lucid/themes/nord/quickshell.json']:
            (self.origin / name).write_text('{}\n')
        code = (PROJECT / 'scripts/session/aska-lucid').read_text()
        code = code.replace('source_dir=/usr/share/aska/lucid', 'source_dir="$TEST_SOURCE"')
        self.launcher = self.root / 'aska-lucid'
        self.launcher.write_text(code)
        self.env = {**os.environ, 'HOME': str(self.home), 'XDG_CONFIG_HOME': str(self.config),
                    'TEST_SOURCE': str(self.origin)}

    def seed(self):
        return subprocess.run(['bash', str(self.launcher), '--seed'],
                              env=self.env, text=True, capture_output=True)

    def test_new_profile_is_private_and_repeat_preserves_personal_settings(self):
        result = self.seed()
        self.assertEqual(result.returncode, 0, result.stderr)
        preferences = self.config / 'quickshell/lucidprefs/prefs.json'
        data = json.loads(preferences.read_text())
        self.assertEqual(data['workspacesStyle'], 'numbers')
        self.assertTrue(data['idleEnabled'])
        self.assertTrue(data['upstream'])
        self.assertEqual(preferences.stat().st_mode & 0o777, 0o600)
        preferences.write_text('{"personal": true}\n')
        result = self.seed()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(preferences.read_text()), {'personal': True})
        self.assertFalse(list(self.config.glob('.aska-lucid.*')))

    def test_existing_unmanaged_profile_and_symlink_are_preserved(self):
        for symlink in [False, True]:
            with self.subTest(symlink=symlink):
                target = self.config / 'quickshell'
                if symlink:
                    target.symlink_to(self.root / 'personal')
                else:
                    target.mkdir()
                    (target / 'personal.txt').write_text('keep me')
                result = self.seed()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('refusing to replace', result.stderr)
                if symlink:
                    self.assertTrue(target.is_symlink())
                    target.unlink()
                else:
                    self.assertEqual((target / 'personal.txt').read_text(), 'keep me')
                    shutil.rmtree(target)

    def test_failed_seed_cleans_staging_and_can_be_retried(self):
        overrides = self.config / 'lucid/aska-prefs.json'
        saved = overrides.read_text()
        overrides.write_text('invalid JSON')
        result = self.seed()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.config / 'quickshell').exists())
        self.assertFalse(list(self.config.glob('.aska-lucid.*')))
        overrides.write_text(saved)
        result = self.seed()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_existing_wallpaper_helper_symlink_is_not_chmodded_or_replaced(self):
        helper = self.config / 'hypr/scripts/wallpaper/set-wallpaper.sh'
        helper.parent.mkdir(parents=True)
        personal = self.root / 'personal.sh'
        personal.write_text('# personal wallpaper helper\n')
        personal.chmod(0o600)
        helper.symlink_to(personal)
        result = self.seed()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(helper.is_symlink())
        self.assertEqual(personal.stat().st_mode & 0o777, 0o600)
        self.assertEqual(personal.read_text(), '# personal wallpaper helper\n')


if __name__ == '__main__':
    unittest.main()
