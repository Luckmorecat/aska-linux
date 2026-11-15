"""Desktop selection, conflict boundaries and private Lucid onboarding."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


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
