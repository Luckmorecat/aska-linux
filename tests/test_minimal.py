"""Minimal Hyprland's managed files, verification and migration boundary."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class MinimalDesktopLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.system = self.root / 'system'
        self.trace = self.root / 'trace'
        self.backups = self.root / 'backups'
        source = (PROJECT / 'scripts/modules/desktop.sh').read_text()
        helper = self.root / 'config-files.sh'
        helper.write_text((PROJECT / 'scripts/lib/config-files.sh').read_text()
                          .replace('/$file', '$TEST_SYSTEM/$file'))
        source = (source.replace('source "$project_dir/scripts/lib/config-files.sh"', f'source "{helper}"')
                  .replace('/etc/', str(self.system / 'etc') + '/')
                  .replace('parent=/$file', 'parent="$TEST_SYSTEM/$file"')
                  .replace('== 0:644', f'== {os.getuid()}:644'))
        self.module = self.root / 'desktop.sh'
        self.module.write_text(source)

    def run_lifecycle(self, commands):
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
source "$project_dir/scripts/lib/modules.sh"
declare -A package_seen=()
source "$2"
source "$project_dir/scripts/modules/hyprland.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
pacman() { [[ $1 == -Q ]] || exit 90; return 1; }
systemctl() { printf '%s\n' "$*" >> "$TEST_TRACE"; }
# The fixture uses the test user's ownership instead of requiring root.
chown() { :; }
save_file() { printf '%s\n' "$1" >> "$TEST_BACKUPS"; }
''' + commands, 'test', str(PROJECT), str(self.module)],
                              env={**os.environ, 'TEST_SYSTEM': str(self.system),
                                   'TEST_TRACE': str(self.trace), 'TEST_BACKUPS': str(self.backups)},
                              text=True, capture_output=True)

    def test_apply_reapply_and_verify_manage_all_essentials(self):
        for _ in range(2):
            result = self.run_lifecycle('''
module_hyprland_preflight unprivileged
module_hyprland_preflight privileged
module_hyprland_backup
module_hyprland_configure
module_hyprland_verify
''')
            self.assertEqual(result.returncode, 0, result.stderr)
        expected = {
            'etc/aska/desktop-shell',
            'etc/aska/desktop/hypr/aska-shell.lua',
            'etc/aska/desktop/hypr/hypridle.conf',
            'etc/aska/desktop/hypr/hyprlock.conf',
            'etc/aska/desktop/systemd/user/aska-polkit-agent.service',
        }
        self.assertEqual(set(self.backups.read_text().splitlines()), expected)
        self.assertEqual({str(path.relative_to(self.system))
                          for path in self.system.rglob('*') if path.is_file()}, expected)
        self.assertEqual((self.system / 'etc/aska/desktop-shell').read_text(), 'hyprland\n')
        self.assertEqual(self.trace.read_text().splitlines(),
                         ['enable --now greetd.service'] * 2)
        lock = self.system / 'etc/aska/desktop/hypr/hyprlock.conf'
        lock.write_text('changed\n')
        result = self.run_lifecycle('module_hyprland_verify\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Desktop starter file differs', result.stderr)

    def test_another_desktop_is_refused_before_backups_or_service_changes(self):
        marker = self.system / 'etc/aska/desktop-shell'
        marker.parent.mkdir(parents=True)
        for previous in ['waybar', 'lucid']:
            with self.subTest(previous=previous):
                marker.write_text(previous + '\n')
                result = self.run_lifecycle('''
module_hyprland_preflight privileged
module_hyprland_backup
module_hyprland_configure
''')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('automatic desktop migration is not supported', result.stderr)
                self.assertEqual(marker.read_text(), previous + '\n')
                self.assertFalse(self.trace.exists())
                self.assertFalse(self.backups.exists())


if __name__ == '__main__':
    unittest.main()
