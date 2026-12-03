"""Aska's Niri session, source independence and managed-file recovery."""
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class NiriTests(unittest.TestCase):
    def test_niri_preflight_and_login_need_no_hyprland_tree_or_shell(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            shutil.copytree(PROJECT / 'scripts', root / 'scripts')
            shutil.copytree(PROJECT / 'config/niri-core', root / 'config/niri-core')
            for provider in ['niri', 'noctalia']:
                shutil.copytree(PROJECT / f'config/{provider}-desktop',
                                root / f'config/{provider}-desktop')
            for name in ['hyprland-core', 'hyprland', 'waybar', 'lucid', 'chrome']:
                (root / f'scripts/modules/{name}.sh').unlink()
            result = subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
source "$project_dir/scripts/lib/modules.sh"
steps=(desktop niri-core niri)
declare -A package_seen=()
die() { printf '%s\n' "$*" >&2; exit 1; }
pacman() { [[ $1 == -Q ]] || exit 90; return 1; }
modules_load_selected
modules_run preflight unprivileged
source "$project_dir/scripts/modules/noctalia.sh"
module_noctalia_preflight unprivileged
module_desktop_greetd_config
''', 'test', str(root)], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            login = tomllib.loads(result.stdout)
            self.assertEqual(login['default_session']['command'],
                             'tuigreet --time --remember --cmd /usr/local/bin/aska-niri')
            self.assertNotIn('initial_session', login)

    def test_session_seeds_each_profile_preserves_personal_files_and_requires_hook_success(self):
        for provider in ['niri', 'noctalia']:
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                defaults, config = root / 'defaults', root / 'personal'
                shutil.copytree(PROJECT / 'config/niri-core', defaults)
                shutil.copytree(PROJECT / f'config/{provider}-desktop', defaults, dirs_exist_ok=True)
                script = root / 'session'
                script.write_text((PROJECT / 'scripts/session/aska-niri').read_text()
                                  .replace('/usr/local/lib/aska/session.sh', str(root / 'session.sh'))
                                  .replace('defaults=/etc/aska/desktop', f'defaults="{defaults}"'))
                (root / 'session.sh').write_text((PROJECT / 'scripts/session/aska-session.sh').read_text()
                                               .replace('/etc/aska/session-before-start', str(root / 'hook')))
                commands = root / 'bin'
                commands.mkdir()
                command = commands / 'niri-session'
                command.write_text('#!/bin/sh\ntest -f "$XDG_CONFIG_HOME/niri/config.kdl" || exit 9\necho session-started\n')
                command.chmod(0o755)
                env = {**os.environ, 'HOME': str(root), 'XDG_CONFIG_HOME': str(config),
                       'PATH': str(commands) + ':' + os.environ['PATH']}

                def login():
                    return subprocess.run(['bash', str(script)], env=env, text=True, capture_output=True)

                result = login()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('session-started', result.stdout)
                main = config / 'niri/config.kdl'
                self.assertEqual(main.stat().st_mode & 0o777, 0o600)
                main.write_text('// personal config\n')
                shell = config / 'niri/aska-shell.kdl'
                shell.unlink()
                shell.symlink_to(root / 'missing-personal-shell')
                if provider == 'noctalia':
                    settings = tomllib.loads((config / 'noctalia/config.toml').read_text())
                    self.assertTrue(settings['shell']['polkit_agent'])
                    self.assertTrue(settings['idle']['behavior']['lock']['enabled'])
                    self.assertEqual(settings['lockscreen']['grace_period_seconds'], 0)
                    (config / 'noctalia/config.toml').write_text('# personal shell settings\n')
                result = login()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(main.read_text(), '// personal config\n')
                self.assertTrue(shell.is_symlink())
                self.assertFalse((root / 'missing-personal-shell').exists())
                if provider == 'noctalia':
                    self.assertEqual((config / 'noctalia/config.toml').read_text(), '# personal shell settings\n')
                hook = root / 'hook'
                hook.write_text('#!/bin/sh\nexit 8\n')
                hook.chmod(0o755)
                result = login()
                self.assertEqual(result.returncode, 8)
                self.assertNotIn('session-started', result.stdout)

    def test_profiles_backup_verify_and_rollback_all_managed_resources(self):
        for provider in ['niri', 'noctalia']:
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                project, system, state = root / 'project', root / 'system', root / 'state'
                shutil.copytree(PROJECT / 'scripts', project / 'scripts')
                shutil.copytree(PROJECT / 'config', project / 'config')
                # Redirect only filesystem/command boundaries; use Aska's actual
                # compositor/profile lifecycle and saved transaction recovery.
                for name in ['desktop', 'niri-core', provider]:
                    module = project / f'scripts/modules/{name}.sh'
                    module.write_text(module.read_text()
                                      .replace('/etc/', str(system / 'etc') + '/')
                                      .replace('/usr/local/', str(system / 'usr/local') + '/')
                                      .replace('/$file', '${TEST_SYSTEM}/$file')
                                      .replace('"0:$expected_mode"', f'"{os.getuid()}:$expected_mode"')
                                      .replace('== 0:644', f'== {os.getuid()}:644'))
                helper = project / 'scripts/lib/config-files.sh'
                helper.write_text(helper.read_text().replace('/$file', '${TEST_SYSTEM}/$file'))
                transaction = project / 'scripts/lib/transaction.sh'
                transaction.write_text(transaction.read_text()
                                       .replace('/$relative', '${TEST_SYSTEM}/$relative')
                                       .replace('state=/var/lib/aska', 'state="$TEST_STATE"'))
                (state / 'backups').mkdir(parents=True)
                commands = root / 'bin'
                commands.mkdir()
                for name, body in {
                    'systemctl': '''echo "$*" >> "$TEST_TRACE"
case $1 in
  get-default) echo multi-user.target ;;
  show) printf '%s\\n' LoadState=loaded UnitFileState=disabled ActiveState=inactive ;;
  is-enabled) echo disabled; exit 1 ;;
  is-active) echo inactive; exit 3 ;;
esac
''',
                    'chown': ':\n', 'logger': ':\n', 'vercmp': 'echo 1\n',
                    'pacman': 'case "$*" in "-Q niri") echo "niri 26.04";; "-Q xwayland-satellite") echo "xwayland-satellite 0.7";; *) exit 1;; esac\n',
                }.items():
                    command = commands / name
                    command.write_text('#!/bin/sh\n' + body)
                    command.chmod(0o755)
                env = {**os.environ, 'TEST_SYSTEM': str(system), 'TEST_STATE': str(state),
                       'TEST_TRACE': str(root / 'trace'), 'PATH': str(commands) + ':' + os.environ['PATH']}
                program = r'''
set -euo pipefail
project_dir=$1
provider=$2
source "$project_dir/scripts/lib/modules.sh"
steps=(desktop niri-core "$provider")
declare -A package_seen=()
die() { printf '%s\n' "$*" >&2; exit 1; }
modules_load_selected
source "$project_dir/scripts/lib/transaction.sh"
arm_rollback() { :; }
state=$TEST_STATE
admin_user=alex
ssh_source=
selected_presets=(base desktop-core niri-core "$provider")
if [[ $3 == apply ]]; then
  # Privileged managed-file checks must accept this fresh tree.
  module_niri_core_preflight privileged
  "module_${provider}_preflight" privileged
  begin_transaction
  modules_run configure
  module_niri_core_verify
  "module_${provider}_verify"
  trap - EXIT
else
  "module_${provider}_preflight" privileged
fi
'''
                result = subprocess.run(['bash', '-c', program, 'test', str(project), provider, 'apply'],
                                        env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                backup = Path((state / 'pending').read_text().strip())
                installed = {str(file.relative_to(system)) for file in system.rglob('*') if file.is_file()}
                metadata = {str(state / name).lstrip('/') for name in ['admin', 'presets', 'accounts']}
                self.assertEqual(set((backup / 'absent').read_text().splitlines()), installed | metadata)
                self.assertIn('usr/local/bin/aska-niri', installed)
                self.assertEqual((system / 'etc/aska/desktop-shell').read_text(), provider + '\n')
                # A changed installed profile must fail before replacing files.
                marker = system / 'etc/aska/desktop-shell'
                marker.write_text('waybar\n')
                result = subprocess.run(['bash', '-c', program, 'test', str(project), provider, 'preflight'],
                                        env=env, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('automatic desktop migration', result.stderr)
                restored = subprocess.run(['bash', str(backup / 'rollback.sh')], env=env,
                                          text=True, capture_output=True)
                self.assertEqual(restored.returncode, 0, restored.stderr)
                self.assertFalse((state / 'pending').exists())
                self.assertFalse(any(file.is_file() for file in system.rglob('*')))
                trace = (root / 'trace').read_text()
                self.assertIn('set-default multi-user.target', trace)
                self.assertIn('stop greetd.service', trace)

    def test_key_list_has_every_standard_action_and_distinct_program_labels(self):
        core = (PROJECT / 'config/niri-core/niri/config.kdl').read_text()
        # Niri's key list prints "(not bound)" beside each of these it cannot find.
        for action in ['show-hotkey-overlay', 'toggle-overview', 'close-window', 'focus-column-left',
                       'focus-column-right', 'move-column-left', 'move-column-right',
                       'focus-workspace-down', 'focus-workspace-up', 'move-column-to-workspace-down',
                       'move-column-to-workspace-up', 'switch-preset-column-width', 'maximize-column',
                       'consume-or-expel-window-left', 'consume-or-expel-window-right',
                       'toggle-window-floating', 'switch-focus-between-floating-and-tiling',
                       'screenshot', 'quit']:
            with self.subTest(action=action):
                self.assertRegex(core, rf'(?m)^\s*[A-Z]\S*[^\n{{]*\{{\s*{action}\b')
        bind = re.compile(r'(?m)^\s*(Mod\+\S+)([^\n{]*)\{\s*spawn(?:-sh)?\s+"([^"]+)"')
        title = re.compile(r'hotkey-overlay-title="([^"]+)"')
        for provider in ['niri', 'noctalia']:
            shell = (PROJECT / f'config/{provider}-desktop/niri/aska-shell.kdl').read_text()
            labels = []
            # The list names a program bind "Spawn PROGRAM" unless the bind has a title.
            for key, properties, program in bind.findall(core + shell):
                named = title.search(properties)
                labels.append(named.group(1) if named else f'Spawn {program}')
            with self.subTest(provider=provider):
                self.assertGreater(len(labels), 1)
                self.assertEqual(sorted(labels), sorted(set(labels)))
                # Noctalia opens its own welcome at first login; minimal Niri has
                # nothing else to teach the keys.
                self.assertEqual('skip-at-startup' in shell, provider == 'noctalia')


if __name__ == '__main__':
    unittest.main()
