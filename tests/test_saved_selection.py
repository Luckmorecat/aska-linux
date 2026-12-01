"""Repeat operations reuse the recorded selection unless one is given."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
# Run the real runner up to its preview, relocating only the state directory
# and replacing host inspection and feature modules with fixtures.
PROGRAM = r'''
set -euo pipefail
project_dir=$1
source "$2/runner.sh"
check_platform() { :; }
modules_load_selected() { :; }
modules_run() { admin_home=/home/$admin_user; if [[ $1 == plan ]]; then printf 'SOURCE=%s\n' "$ssh_source"; fi; }
pacman() { return 1; }
shift 2
setup_main "$@"
'''


class SavedSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / 'state'
        runner = (PROJECT / 'scripts/lib/runner.sh').read_text()
        self.assertIn('state=/var/lib/aska', runner)
        (self.root / 'runner.sh').write_text(
            runner.replace('state=/var/lib/aska', 'state=' + str(self.state)))

    def record(self, directory, admin='alex', presets=('base', 'security', 'ssh'), source='192.0.2.1'):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / 'admin').write_text(admin + '\n')
        (directory / 'presets').write_text(''.join(name + '\n' for name in presets))
        if source is not None:
            (directory / 'ssh-source').write_text(source + '\n')

    def setup(self, *arguments):
        env = {**os.environ, 'SUDO_USER': 'caller'}
        return subprocess.run(['bash', '-c', PROGRAM, 'test', str(PROJECT), str(self.root), *arguments],
                              capture_output=True, text=True, env=env)

    def test_completed_selection_is_reused_without_options(self):
        self.record(self.state)
        result = self.setup('--plan')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('saved selection from the latest completed apply', result.stdout)
        self.assertIn('Presets: base security ssh\n', result.stdout)
        self.assertIn('Primary user: alex ', result.stdout)
        self.assertIn('SOURCE=192.0.2.1\n', result.stdout)

    def test_unfinished_apply_takes_precedence_for_confirmation(self):
        self.record(self.state, presets=('base',), source=None)
        transaction = self.state / 'backups/apply.test'
        self.record(transaction, presets=('base', 'docker'), source='')
        for marker in ['pending', 'confirming']:
            with self.subTest(marker=marker):
                (self.state / marker).write_text(str(transaction) + '\n')
                result = self.setup('--plan')
                (self.state / marker).unlink()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('saved selection from the unfinished apply', result.stdout)
                self.assertIn('Presets: base docker\n', result.stdout)

    def test_explicit_selection_ignores_saved_state(self):
        self.record(self.state)
        for arguments in [['--preset', 'docker'], ['--desktop', 'niri']]:
            with self.subTest(arguments=arguments):
                result = self.setup('--plan', *arguments)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn('saved selection', result.stdout)
                self.assertIn('Primary user: caller ', result.stdout)
                self.assertNotIn('security', result.stdout.split('Presets: ')[1].splitlines()[0])

    def test_no_state_keeps_the_default_desktop_and_caller(self):
        for prepare in [lambda: None, lambda: self.state.mkdir()]:
            prepare()
            result = self.setup('--plan')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn('saved selection', result.stdout)
            self.assertIn('desktop-hyprland', result.stdout)
            self.assertIn('Primary user: caller ', result.stdout)

    def test_matching_user_is_accepted_and_another_is_refused(self):
        self.record(self.state)
        self.assertEqual(self.setup('--plan', '--user', 'alex').returncode, 0)
        result = self.setup('--plan', '--user', 'sam')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('differs from the saved primary user alex', result.stderr)

    def test_invalid_or_redirected_records_are_refused(self):
        cases = {
            'admin': 'Root User\n', 'presets': '../base\n', 'empty': '',
        }
        for name, content in cases.items():
            with self.subTest(name=name):
                self.record(self.state)
                (self.state / ('presets' if name == 'empty' else name)).write_text(content)
                result = self.setup('--plan')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('pass the selection explicitly', result.stderr)
        self.record(self.state)
        (self.state / 'presets').unlink()
        (self.state / 'presets').symlink_to(self.state / 'admin')
        self.assertIn('symlinked saved selection', self.setup('--plan').stderr)
        (self.state / 'presets').unlink()
        self.record(self.state)
        (self.state / 'pending').write_text(str(self.root / 'elsewhere') + '\n')
        self.assertIn('Invalid pending transaction', self.setup('--plan').stderr)

    @unittest.skipIf(os.geteuid() == 0, 'root can read every state directory')
    def test_unreadable_state_asks_for_sudo_instead_of_previewing_a_default(self):
        self.record(self.state)
        self.state.chmod(0o000)
        self.addCleanup(self.state.chmod, 0o700)
        result = self.setup('--plan')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('rerun with sudo', result.stderr)
        self.assertEqual(self.setup('--plan', '--preset', 'base').returncode, 0)


if __name__ == '__main__':
    unittest.main()
