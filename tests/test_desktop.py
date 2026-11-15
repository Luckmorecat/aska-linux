"""Desktop onboarding must preserve users' files and recover login failures."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class DesktopSeedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / 'config'
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        launcher = self.bin / 'start-hyprland'
        launcher.write_text('#!/bin/sh\nprintf "session-started\\n"\n')
        launcher.chmod(0o755)
        source = (PROJECT / 'scripts/session/aska-hyprland').read_text()
        source = source.replace('defaults=/etc/aska/desktop', 'defaults="$TEST_DEFAULTS"')
        source = source.replace('/etc/aska/desktop-shell', str(self.root / 'desktop-shell'))
        self.script = self.root / 'session'
        self.script.write_text(source)
        defaults = self.root / 'defaults'
        shutil.copytree(PROJECT / 'config/desktop', defaults)
        shutil.copytree(PROJECT / 'config/waybar-desktop', defaults, dirs_exist_ok=True)
        self.env = {**os.environ, 'HOME': str(self.root), 'XDG_CONFIG_HOME': str(self.config),
                    'TEST_DEFAULTS': str(defaults),
                    'PATH': str(self.bin) + ':' + os.environ['PATH']}

    def run_session(self):
        result = subprocess.run(['bash', str(self.script)], env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('session-started', result.stdout)

    def test_first_login_seeds_private_files_and_repeat_preserves_changes(self):
        self.run_session()
        main = self.config / 'hypr/hyprland.lua'
        self.assertTrue(main.is_file())
        self.assertEqual(main.stat().st_mode & 0o777, 0o600)
        main.write_text('-- my custom desktop\n')
        self.run_session()
        self.assertEqual(main.read_text(), '-- my custom desktop\n')
        self.assertTrue((self.config / 'waybar/config.jsonc').is_file())

    def test_existing_legacy_hyprland_config_is_not_shadowed(self):
        (self.config / 'hypr').mkdir(parents=True)
        legacy = self.config / 'hypr/hyprland.conf'
        legacy.write_text('# personal Hyprlang config\n')
        self.run_session()
        self.assertFalse((self.config / 'hypr/hyprland.lua').exists())
        self.assertEqual(legacy.read_text(), '# personal Hyprlang config\n')

    def test_chrome_defaults_are_seeded_without_overwriting_user_choices(self):
        import configparser
        self.run_session()
        mimeapps = self.config / 'mimeapps.list'
        config = configparser.ConfigParser()
        config.read(mimeapps)
        for mime in ['text/html', 'application/xhtml+xml',
                     'x-scheme-handler/http', 'x-scheme-handler/https']:
            self.assertEqual(config['Default Applications'][mime], 'google-chrome.desktop;')
        personal = '[Default Applications]\nx-scheme-handler/https=firefox.desktop;\n'
        mimeapps.write_text(personal)
        self.run_session()
        self.assertEqual(mimeapps.read_text(), personal)

    def test_existing_and_dangling_symlinks_are_preserved(self):
        (self.config / 'hypr').mkdir(parents=True)
        destination = self.root / 'personal'
        destination.write_text('personal\n')
        main = self.config / 'hypr/hyprland.lua'
        main.symlink_to(destination)
        lock = self.config / 'hypr/hyprlock.conf'
        lock.symlink_to(self.root / 'not-created')
        self.run_session()
        self.assertTrue(main.is_symlink())
        self.assertTrue(lock.is_symlink())
        self.assertEqual(destination.read_text(), 'personal\n')
        self.assertFalse((self.root / 'not-created').exists())

class LoginPolicyTests(unittest.TestCase):
    def generated(self, function, user='alex'):
        result = subprocess.run(
            ['bash', '-c', 'source "$1/scripts/modules/desktop.sh"; admin_user=$2; "$3"',
             'test', str(PROJECT), user, function], text=True, capture_output=True, check=True)
        return result.stdout

    def test_greeter_requires_authentication_and_has_no_fixed_login_user(self):
        import tomllib
        config = tomllib.loads(self.generated('module_desktop_greetd_config'))
        self.assertNotIn('initial_session', config)
        self.assertEqual(config['default_session']['user'], 'greeter')
        self.assertIn('/usr/local/bin/aska-hyprland', config['default_session']['command'])
        self.assertNotIn('alex', config['default_session']['command'])

    def test_graphical_admin_identity_uses_the_selected_primary_user(self):
        for user in ['alex', 'admin', 'my-user']:
            with self.subTest(user=user):
                rules = self.generated('module_desktop_polkit_config', user)
                self.assertIn('unix-user:' + user, rules)
                self.assertNotIn('polkit.Result.YES', rules)
                self.assertNotIn('unix-group:wheel', rules)


if __name__ == '__main__':
    unittest.main()
