"""Desktop selection, conflict boundaries and private Lucid onboarding."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_lucid_migration import fixture_bundle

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
        (self.origin / 'ASKA_COMMIT').write_text('d1bcf8a69ddf76e8ed4be6bd4fc351b67ace3e00\n')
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
        self.bundle = fixture_bundle(self.root, self.origin,
                                     commit='d1bcf8a69ddf76e8ed4be6bd4fc351b67ace3e00')
        (self.bundle / 'scripts/lib').mkdir(parents=True)
        for name in ['lucid_profile.py', 'lucid_release.py']:
            shutil.copy(PROJECT / 'scripts/lib' / name, self.bundle / 'scripts/lib' / name)
        code = (PROJECT / 'scripts/session/aska-lucid').read_text()
        code = code.replace('lifecycle=/usr/lib/aska/scripts/lib/lucid_profile.py',
                            'lifecycle=' + str(self.bundle / 'scripts/lib/lucid_profile.py'))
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
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(str(helper), result.stderr)
        self.assertFalse((self.config / 'quickshell').exists())
        self.assertNotEqual(self.seed().returncode, 0)
        self.assertTrue(helper.is_symlink())
        self.assertEqual(personal.stat().st_mode & 0o777, 0o600)
        self.assertEqual(personal.read_text(), '# personal wallpaper helper\n')


    def test_login_profile_survives_system_rollback_and_same_desktop_reapply(self):
        system = self.root / 'system'
        project = self.root / 'project'
        shutil.copytree(PROJECT / 'config', project / 'config')
        shutil.copytree(PROJECT / 'scripts/session', project / 'scripts/session')
        shutil.copy(PROJECT / 'scripts/install-lucid.sh', project / 'scripts/install-lucid.sh')
        shutil.copytree(PROJECT / 'packages/lucid', project / 'packages/lucid')
        (self.origin / 'ASKA_COMMIT').write_text('d1bcf8a69ddf76e8ed4be6bd4fc351b67ace3e00\n')
        # Redirect only system filesystem and command boundaries. Use the real
        # configure, backup, saved rollback, login seed and reapply preflight.
        (project / 'scripts/lib').mkdir()
        for name in ['lucid_profile.py', 'lucid_release.py']:
            shutil.copy(PROJECT / 'scripts/lib' / name, project / 'scripts/lib' / name)
        shutil.copy(self.bundle / 'config/update/lucid-baselines.json', project / 'config/update/lucid-baselines.json')
        shutil.copy(self.bundle / 'packages/lucid/release.json', project / 'packages/lucid/release.json')
        (project / 'scripts/lib/config-files.sh').write_text(
            (PROJECT / 'scripts/lib/config-files.sh').read_text().replace('/$file', '${TEST_SYSTEM}/$file'))
        for name in ['desktop', 'bluetooth', 'hyprland-core', 'lucid']:
            code = (PROJECT / f'scripts/modules/{name}.sh').read_text()
            code = code.replace('/etc/', str(system / 'etc') + '/')
            code = code.replace('/usr/local/', str(system / 'usr/local') + '/')
            code = code.replace('/$file', '${TEST_SYSTEM}/$file')
            code = code.replace('"0:$expected_mode"', f'"{os.getuid()}:$expected_mode"')
            (project / (name + '.sh')).write_text(code)
        common = project / 'scripts/session/aska-hyprland'
        common.write_text(common.read_text()
                          .replace('defaults=/etc/aska/desktop', 'defaults="' + str(system / 'etc/aska/desktop') + '"')
                          .replace('/etc/aska/desktop-shell', str(system / 'etc/aska/desktop-shell'))
                          .replace('/usr/local/lib/aska/session.sh', str(system / 'usr/local/lib/aska/session.sh')))
        helper = project / 'scripts/session/aska-session.sh'
        helper.write_text(helper.read_text().replace('/etc/aska/session-before-start', str(system / 'etc/aska/session-before-start')))
        hook = project / 'scripts/session/aska-lucid-before-start'
        hook.write_text(hook.read_text().replace('/usr/local/bin/aska-lucid', str(system / 'usr/local/bin/aska-lucid')))
        shutil.copy(self.launcher, project / 'scripts/session/aska-lucid')
        transaction_lib = project / 'transaction.sh'
        transaction_lib.write_text((PROJECT / 'scripts/lib/transaction.sh').read_text()
                                   .replace('/$relative', '${TEST_SYSTEM}/$relative')
                                   .replace('state=/var/lib/aska', 'state="$TEST_STATE"'))
        commands = self.root / 'bin'
        commands.mkdir()
        for name, body in {
            'systemctl': '''echo "$*" >> "$TEST_SERVICES"
case $1 in
  get-default) echo multi-user.target ;;
  show) printf '%s\\n' LoadState=loaded UnitFileState=disabled ActiveState=inactive ;;
  is-enabled) echo disabled; exit 1 ;;
  is-active) echo inactive; exit 3 ;;
esac
''',
            'chown': ':\n', 'logger': ':\n',
            'modprobe': 'printf "modprobe %s\\n" "$*" >> "$TEST_SERVICES"\n',
            'vercmp': 'echo 1\n',
            'id': 'exec /usr/bin/id -u\n',
            'runuser': 'shift 3; exec "$@"\n',
            'start-hyprland': 'test -f "$HOME/.config/hypr/hyprland.lua" && test -f "$HOME/.config/quickshell/lucidprefs/prefs.json" || exit 9\necho session-started\n',
        }.items():
            command = commands / name
            command.write_text('#!/bin/sh\n' + body)
            command.chmod(0o755)
        state = self.root / 'state'
        (state / 'backups').mkdir(parents=True)
        services = self.root / 'services'
        env = {**self.env, 'TEST_SYSTEM': str(system), 'TEST_STATE': str(state),
               'TEST_SERVICES': str(services),
               'PATH': str(commands) + ':' + os.environ['PATH']}
        program = r"""
set -euo pipefail
project_dir=$1
source "$project_dir/desktop.sh"
source "$project_dir/bluetooth.sh"
source "$project_dir/lucid.sh"
source "$project_dir/hyprland-core.sh"
declare -A module_exclusive=([hyprland-core]=desktop-compositor)
declare -A module_state_files=()
steps=(desktop bluetooth hyprland-core lucid)
source "$project_dir/transaction.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
modules_check_package_conflicts() { :; }
modules_run() { "module_desktop_$1"; "module_bluetooth_$1"; "module_hyprland_core_$1"; "module_lucid_$1"; }
arm_rollback() { :; }
pacman() { echo 'hyprland 0.57'; }
state=$TEST_STATE
admin_user=alex
admin_home=$HOME
ssh_source=
selected_presets=(base hyprland-core lucid)
mode=apply
module_bluetooth_preflight privileged
module_lucid_preflight privileged
if [[ $2 == apply ]]; then
  begin_transaction
  module_desktop_configure
  module_bluetooth_configure
  module_hyprland_core_configure
  module_lucid_configure
  module_hyprland_core_verify
  trap - EXIT
fi
"""
        def run(action):
            return subprocess.run(['bash', '-c', program, 'test', str(project), action],
                                  env=env, text=True, capture_output=True)

        managed_hook = system / 'etc/aska/session-before-start'
        managed_hook.parent.mkdir(parents=True)
        managed_hook.symlink_to(self.root / 'unrelated-hook')
        result = run('preflight')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Refusing symlinked managed path', result.stderr)
        managed_hook.unlink()
        result = run('apply')
        self.assertEqual(result.returncode, 0, result.stderr)
        configured = services.read_text().splitlines()
        self.assertEqual(configured.count('enable --now bluetooth.service'), 1)
        self.assertLess(configured.index('enable --now bluetooth.service'),
                        configured.index('modprobe bluetooth'))
        self.assertLess(configured.index('modprobe bluetooth'),
                        configured.index('start bluetooth.service'))
        self.assertLess(configured.index('start bluetooth.service'),
                        configured.index('enable --now greetd.service'))
        backup = Path((state / 'pending').read_text().strip())
        self.assertEqual((backup / 'services').read_text().splitlines().count(
            'bluetooth disabled inactive'), 1)
        # Variant onboarding failure must stop the actual selected login path.
        overrides = self.config / 'lucid/aska-prefs.json'
        overrides.write_text('invalid JSON')
        login = subprocess.run(['bash', str(system / 'usr/local/bin/aska-hyprland')],
                               env=env, text=True, capture_output=True)
        self.assertNotEqual(login.returncode, 0)
        self.assertNotIn('session-started', login.stdout)
        self.assertFalse((self.config / 'quickshell').exists())
        # Retrying with missing overrides proves shared starters are copied
        # before the variant needs them, and runtime exists before Hyprland.
        overrides.unlink()
        login = subprocess.run(['bash', str(system / 'usr/local/bin/aska-hyprland')],
                               env=env, text=True, capture_output=True)
        self.assertEqual(login.returncode, 0, login.stderr)
        self.assertIn('session-started', login.stdout)
        marker = self.config / 'hypr/.aska-profile'
        self.assertEqual(marker.read_text(), 'lucid\n')
        preferences = self.config / 'quickshell/lucidprefs/prefs.json'
        preferences.write_text('{"personal": true}\n')
        main = self.config / 'hypr/hyprland.lua'
        main.write_text('-- personal Aska compositor settings\n')
        backup = Path((state / 'pending').read_text().strip())
        services.write_text('')
        restored = subprocess.run(['bash', str(backup / 'rollback.sh')], env=env,
                                  text=True, capture_output=True)
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertFalse((system / 'etc/aska/desktop-shell').exists())
        self.assertFalse((system / 'usr/local/bin/aska-lucid').exists())
        for path in ['usr/local/lib/aska/session.sh', 'usr/local/bin/aska-hyprland',
                     'etc/aska/desktop/hypr/hyprland.lua',
                     'etc/aska/session-before-start', 'etc/modules-load.d/aska-lucid.conf',
                     'etc/systemd/system/greetd.service.d/50-aska-lucid.conf']:
            self.assertFalse((system / path).exists(), path)
        restored_services = services.read_text().splitlines()
        self.assertLess(restored_services.index('daemon-reload'),
                        restored_services.index('stop greetd.service', 1))
        self.assertIn('disable bluetooth.service', restored_services)
        self.assertIn('stop bluetooth.service', restored_services)
        result = run('apply')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(preferences.read_text(), '{"personal": true}\n')
        self.assertEqual(main.read_text(), '-- personal Aska compositor settings\n')
        # Simulate a retained profile again to exercise the admission boundary.
        (system / 'etc/aska/desktop-shell').unlink()
        marker.unlink()
        result = run('preflight')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('personal Hyprland', result.stderr)
        marker.write_text('lucid\n')
        pin = self.config / 'quickshell/ASKA_COMMIT'
        pin.write_text('incompatible\n')
        result = run('preflight')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Quickshell', result.stderr)
        pin.write_text((self.origin / 'ASKA_COMMIT').read_text())
        main.unlink()
        main.symlink_to(self.root / 'unrelated.lua')
        result = run('preflight')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('personal Hyprland', result.stderr)


if __name__ == '__main__':
    unittest.main()
