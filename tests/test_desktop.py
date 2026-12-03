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
        source = source.replace('source /usr/local/lib/aska/session.sh', 'source "$TEST_SESSION_LIB"')
        helper = self.root / 'session.sh'
        helper.write_text((PROJECT / 'scripts/session/aska-session.sh').read_text()
                          .replace('/etc/aska/session-before-start', str(self.root / 'session-before-start')))
        self.script = self.root / 'session'
        self.script.write_text(source)
        defaults = self.root / 'defaults'
        shutil.copytree(PROJECT / 'config/hyprland-core', defaults)
        shutil.copytree(PROJECT / 'config/waybar-desktop', defaults, dirs_exist_ok=True)
        self.env = {**os.environ, 'HOME': str(self.root), 'XDG_CONFIG_HOME': str(self.config),
                    'TEST_DEFAULTS': str(defaults), 'TEST_SESSION_LIB': str(helper),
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

    def test_minimal_login_seeds_essentials_without_a_bar_or_browser_defaults(self):
        defaults = self.root / 'defaults'
        shutil.rmtree(defaults)
        shutil.copytree(PROJECT / 'config/hyprland-core', defaults)
        shutil.copytree(PROJECT / 'config/hyprland-desktop', defaults, dirs_exist_ok=True)
        (self.root / 'desktop-shell').write_text('hyprland\n')
        self.run_session()
        for name in ['hypr/hyprland.lua', 'hypr/aska-shell.lua', 'hypr/hypridle.conf',
                     'hypr/hyprlock.conf', 'systemd/user/aska-polkit-agent.service']:
            self.assertTrue((self.config / name).is_file(), name)
        self.assertEqual((self.config / 'hypr/.aska-profile').read_text(), 'hyprland\n')
        self.assertFalse((self.config / 'waybar').exists())
        self.assertFalse((self.config / 'mimeapps.list').exists())
        self.assertFalse((self.config / 'quickshell').exists())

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

    def test_present_unexecutable_session_hook_prevents_compositor_start(self):
        hook = self.root / 'session-before-start'
        hook.write_text('#!/bin/sh\nexit 0\n')
        hook.chmod(0o600)
        result = subprocess.run(['bash', str(self.script)], env=self.env,
                                text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.config / 'hypr/hyprland.lua').is_file())
        self.assertNotIn('session-started', result.stdout)

class LoginPolicyTests(unittest.TestCase):
    def test_shared_login_resources_need_no_hyprland_sources_or_module(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for directory in ['scripts/lib', 'scripts/session']:
                (root / directory).mkdir(parents=True)
            shutil.copy(PROJECT / 'scripts/lib/config-files.sh', root / 'scripts/lib')
            shutil.copy(PROJECT / 'scripts/session/aska-session.sh', root / 'scripts/session')
            result = subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$2
source "$1/scripts/modules/desktop.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
declare -A module_exclusive=([example]=desktop-compositor)
steps=(desktop example)
module_example_launcher() { echo /usr/local/bin/aska-example; }
module_desktop_preflight unprivileged
module_desktop_files
module_desktop_greetd_config
''', 'test', str(PROJECT), str(root)], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('usr/local/lib/aska/session.sh', result.stdout)
            self.assertIn('--cmd /usr/local/bin/aska-example', result.stdout)
            self.assertNotIn('hyprland', result.stdout.lower())

    def generated(self, function, user='alex'):
        result = subprocess.run(
            ['bash', '-c', 'project_dir=$1; source "$1/scripts/lib/modules.sh"; '
             'source "$1/scripts/modules/desktop.sh"; source "$1/scripts/modules/hyprland-core.sh"; '
             'steps=(desktop hyprland-core); admin_user=$2; "$3"',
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



class DesktopSourceTests(unittest.TestCase):
    def test_incomplete_or_failed_source_inputs_stop_before_mutation(self):
        cases = [
            ('hyprland-waybar', 'config/hyprland-core', 'missing', 'hyprland_core'),
            ('hyprland-waybar', 'config/chrome/mimeapps.list', 'missing', 'chrome'),
            ('hyprland-waybar', 'config/hyprland-core/hypr/hyprland.lua', 'unreadable', 'hyprland_core'),
            ('hyprland-waybar', 'config/waybar-desktop', 'missing', 'waybar'),
            ('hyprland-waybar', 'config/waybar-desktop/waybar/style.css', 'missing', 'waybar'),
            ('hyprland-waybar', 'config/waybar-desktop/hypr', 'symlink-directory', 'waybar'),
            ('hyprland', 'config/hyprland-desktop/hypr/aska-shell.lua', 'missing', 'hyprland'),
            ('hyprland', 'config/hyprland-desktop/hypr/hyprlock.conf', 'unreadable', 'hyprland'),
            ('hyprland', 'config/hyprland-desktop/hypr', 'symlink-directory', 'hyprland'),
            ('lucid', 'config/lucid-desktop/lucid/aska-prefs.json', 'unreadable', 'lucid'),
            ('hyprland-waybar', 'scripts/session/aska-hyprland', 'missing', 'hyprland_core'),
            ('hyprland-waybar', 'scripts/session/aska-session.sh', 'missing', 'desktop'),
            ('lucid', 'scripts/session/aska-lucid', 'missing', 'lucid'),
            ('lucid', 'scripts/session/aska-lucid-before-start', 'missing', 'lucid'),
            ('lucid', 'config/systemd/greetd-lucid.conf', 'missing', 'lucid'),
            ('hyprland-waybar', '', 'enumeration', 'hyprland_core'),
            ('niri', 'scripts/session/aska-niri', 'missing', 'niri_core'),
            ('niri', 'config/niri-core/niri/config.kdl', 'missing', 'niri_core'),
            ('niri', 'config/niri-core/xdg-desktop-portal/niri-portals.conf', 'missing', 'niri_core'),
            ('niri', 'config/niri-desktop/systemd/user/aska-niri-idle.service', 'missing', 'niri'),
            ('niri', 'config/niri-desktop/swaylock/config', 'missing', 'niri'),
            ('niri', 'config/niri-desktop/niri', 'symlink-directory', 'niri'),
            ('niri-noctalia', 'config/noctalia-desktop/noctalia/config.toml', 'missing', 'noctalia'),
            ('niri-noctalia', 'config/noctalia-desktop/niri/aska-shell.kdl', 'missing', 'noctalia'),
            ('niri', '', 'enumeration', 'niri_core'),
            ('niri-noctalia', '', 'enumeration', 'noctalia'),
            ('hyprland', '', 'enumeration', 'hyprland'),
            ('hyprland-waybar', '', 'enumeration', 'chrome'),
            ('lucid', '', 'enumeration', 'lucid'),
        ]
        for desktop, asset, fault, owner in cases:
            with self.subTest(asset=asset, fault=fault, owner=owner), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                for directory in ['scripts', 'config', 'presets', 'packages']:
                    shutil.copytree(PROJECT / directory, root / directory)
                shutil.copy(PROJECT / 'setup.sh', root / 'setup.sh')
                system = root / 'system'
                for name in ['desktop', 'chrome', 'hyprland-core', 'lucid', 'niri-core']:
                    module = root / f'scripts/modules/{name}.sh'
                    module.write_text(module.read_text()
                                      .replace('/etc/', str(system / 'etc') + '/')
                                      .replace('/usr/local/', str(system / 'usr/local') + '/'))
                runner = root / 'scripts/lib/runner.sh'
                runner.write_text(runner.read_text()
                                  .replace('state=/var/lib/aska', 'state=$project_dir/state')
                                  .replace('/usr/share/omarchy', str(root / 'no-omarchy'))
                                  .replace('((EUID == 0))', 'true'))
                with (root / 'scripts/lib/bootstrap.sh').open('a') as bootstrap:
                    bootstrap.write('\ncheck_platform() { :; }\n')
                commands = root / 'bin'
                commands.mkdir()
                trace = root / 'trace'
                for name in ['pacman', 'install', 'systemctl', 'chown', 'chmod', 'modprobe']:
                    command = commands / name
                    query = '[ "$1" != -Q ] || exit 1\n' if name == 'pacman' else ''
                    command.write_text('#!/bin/sh\n' + query + 'printf "%s\\n" "' + name + ' $*" >> "$TEST_TRACE"\n')
                    command.chmod(0o755)
                if fault == 'enumeration':
                    command = commands / 'find'
                    # Even a producer returning partial output must fail closed.
                    command.write_text('#!/bin/sh\n/usr/bin/find "$@"\nexit 1\n')
                    command.chmod(0o755)
                elif fault == 'unreadable':
                    (root / asset).chmod(0)
                elif fault == 'symlink-directory':
                    original = root / 'original-sources'
                    (root / asset).rename(original)
                    (root / asset).symlink_to(original, target_is_directory=True)
                elif (root / asset).is_dir():
                    shutil.rmtree(root / asset)
                else:
                    (root / asset).unlink()
                env = {**os.environ, 'TEST_TRACE': str(trace),
                       'PATH': str(commands) + ':' + os.environ['PATH']}
                cli = subprocess.run(['bash', str(root / 'setup.sh'), '--user', 'alex', '--apply', '--desktop', desktop],
                                     env=env, text=True, capture_output=True)
                self.assertNotEqual(cli.returncode, 0)
                self.assertIn('configuration source', cli.stderr)
                self.assertFalse(trace.exists(), trace.read_text() if trace.exists() else '')
                # Direct lifecycle consumers must also reject accidental empty
                # sets instead of recording a selection or starting login.
                for phase in ['backup', 'configure', 'verify']:
                    result = subprocess.run(['bash', '-c', r"""
set -euo pipefail
project_dir=$1
source "$project_dir/scripts/lib/modules.sh"
declare -A package_seen=()
source "$project_dir/scripts/modules/desktop.sh"
source "$project_dir/scripts/modules/chrome.sh"
source "$project_dir/scripts/modules/hyprland-core.sh"
source "$project_dir/scripts/modules/hyprland.sh"
source "$project_dir/scripts/modules/waybar.sh"
source "$project_dir/scripts/modules/lucid.sh"
source "$project_dir/scripts/modules/niri-core.sh"
source "$project_dir/scripts/modules/niri.sh"
source "$project_dir/scripts/modules/noctalia.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
"module_${2}_${3}"
""", 'test', str(root), owner, phase], env=env, text=True, capture_output=True)
                    self.assertNotEqual(result.returncode, 0, result.stderr)
                    self.assertIn('configuration source', result.stderr)
                    self.assertFalse(trace.exists(), trace.read_text() if trace.exists() else '')


class LoginActivationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.trace = Path(self.temp.name) / 'trace'

    def run_desktop(self, body, mode, active='inactive', start='ok'):
        # File comparisons pass here; the login service checks are under test.
        return subprocess.run(['bash', '-c', r"""
set -euo pipefail
project_dir=$1
mode=$2
admin_user=alex
source "$project_dir/scripts/lib/modules.sh"
source "$project_dir/scripts/modules/desktop.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
module_desktop_files() { echo etc/greetd/config.toml; }
module_desktop_launcher() { echo /usr/local/bin/aska-niri; }
cmp() { :; }
stat() { echo 0:644; }
sleep() { printf 'sleep %s\n' "$*" >> "$TEST_TRACE"; }
systemctl() {
  printf '%s\n' "$*" >> "$TEST_TRACE"
  case "$*" in
    get-default) echo graphical.target ;;
    'is-enabled greetd.service') echo enabled ;;
    'is-active greetd.service') echo "$TEST_ACTIVE"; [[ $TEST_ACTIVE == active ]] ;;
    'start greetd.service')
      [[ $TEST_START != fail ]] || return 1
      [[ $TEST_START != stays-inactive ]] || return 0
      TEST_ACTIVE=active ;;
    *) printf 'Unexpected systemctl: %s\n' "$*" >&2; exit 99 ;;
  esac
}
""" + body, 'test', str(PROJECT), mode], text=True, capture_output=True,
                              env={**os.environ, 'TEST_TRACE': str(self.trace),
                                   'TEST_ACTIVE': active, 'TEST_START': start})

    def calls(self):
        return self.trace.read_text().splitlines() if self.trace.exists() else []

    def test_apply_verifies_enablement_before_login_has_started(self):
        result = self.run_desktop('module_desktop_verify\n', 'apply')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('greetd.service: enabled\n', result.stdout)
        self.assertNotIn('greetd.service: active', result.stdout)
        self.assertEqual(self.calls(), ['get-default', 'is-enabled greetd.service'])

    def test_later_verification_requires_running_login(self):
        for mode in ['verify', 'confirm']:
            for active in ['active', 'inactive']:
                with self.subTest(mode=mode, active=active):
                    result = self.run_desktop('module_desktop_verify\n', mode, active=active)
                    if active == 'active':
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn('greetd.service: enabled\ngreetd.service: active\n', result.stdout)
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn('greetd.service is not active (inactive)', result.stderr)
                        self.assertNotIn('checks passed', result.stdout)

    def test_activation_starts_login_and_requires_it_to_run(self):
        result = self.run_desktop('module_desktop_activate\n', 'apply')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'greetd.service: active\n')
        # A greeter that cannot run exits just after starting; the check waits for that.
        self.assertEqual(self.calls(), ['start greetd.service', 'sleep 2', 'is-active greetd.service'])
        for start in ['fail', 'stays-inactive']:
            with self.subTest(start=start):
                result = self.run_desktop('module_desktop_activate\necho unexpectedly-continued\n',
                                          'apply', start=start)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('unexpectedly-continued', result.stdout)


if __name__ == '__main__':
    unittest.main()
