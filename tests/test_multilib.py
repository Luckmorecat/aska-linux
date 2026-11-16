"""Repository prerequisite failures stop before account and package mutations."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class MultilibTests(unittest.TestCase):
    def shell(self, body):
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
source "$1/scripts/modules/multilib.sh"
''' + body, 'test', str(PROJECT)], text=True, capture_output=True)

    def test_repository_query_failure_is_not_accepted_even_with_matching_output(self):
        result = self.shell(r'''
pacman-conf() { printf 'multilib\n'; return 1; }
module_multilib_preflight unprivileged
echo continued
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Cannot read pacman repository configuration', result.stderr)
        self.assertNotIn('continued', result.stdout)

    def test_missing_pacman_conf_is_actionable(self):
        result = self.shell('PATH=/nonexistent\nmodule_multilib_preflight unprivileged\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('pacman-conf is required', result.stderr)

    def test_later_preflight_and_verification_recheck_current_configuration(self):
        for later in ['module_multilib_preflight privileged', 'module_multilib_verify']:
            with self.subTest(later=later):
                result = self.shell(r'''
test_repositories=$'core\nextra\nmultilib'
pacman-conf() { printf '%s\n' "$test_repositories"; }
module_multilib_preflight unprivileged
test_repositories=$'core\nextra'
''' + later + '\necho continued\n')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('requires [multilib]', result.stderr)
                self.assertNotIn('continued', result.stdout)

    def test_options_and_account_phases_do_not_query_repositories(self):
        result = self.shell(r'''
pacman-conf() { echo unexpected-query; exit 99; }
module_multilib_preflight options
module_multilib_preflight account
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')

    def test_cli_requires_multilib_only_for_selected_packages_before_account_or_mutation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for directory in ['scripts', 'presets', 'packages']:
                shutil.copytree(PROJECT / directory, root / directory)
            shutil.copy(PROJECT / 'setup.sh', root / 'setup.sh')
            with (root / 'scripts/modules/admin.sh').open('a') as module:
                module.write("\nmodule_admin_read() { echo account-boundary; exit 0; }\n")
            bootstrap = root / 'scripts/lib/bootstrap.sh'
            original = bootstrap.read_text()
            for repositories, available in [('core extra multilib', True),
                                             ('core extra', False),
                                             ('core extra multilib-testing', False)]:
                bootstrap.write_text(original + r'''
check_platform() { :; }
pacman-conf() {
  [[ "$*" == '--repo-list' ]] || exit 99
  printf '%s\n' ''' + repositories + r'''
}
pacman() {
  [[ "$*" == '-Q linux' ]] || { echo unexpected-package-operation >&2; exit 99; }
}
''')
                for preset in ['base', 'game', 'hardware-amd', 'hardware-nvidia']:
                    for mode in ['--plan', '--apply']:
                        with self.subTest(repositories=repositories, preset=preset, mode=mode):
                            result = subprocess.run(
                                ['bash', str(root / 'setup.sh'), '--user', 'alex', '--preset', preset, mode],
                                text=True, capture_output=True,
                            )
                            if available or preset == 'base':
                                self.assertEqual(result.returncode, 0, result.stderr)
                                self.assertIn('account-boundary', result.stdout)
                            else:
                                self.assertNotEqual(result.returncode, 0)
                                self.assertIn('requires [multilib]', result.stderr)
                                self.assertIn('/etc/pacman.conf', result.stderr)
                                self.assertNotIn('account-boundary', result.stdout)
                            self.assertNotIn('unexpected-package-operation', result.stderr)


if __name__ == '__main__':
    unittest.main()
