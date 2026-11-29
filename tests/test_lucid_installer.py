"""Check Lucid artifact selection/validation without builds or package changes."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class LucidInstallerTests(unittest.TestCase):
    def test_plan_before_python_is_installed(self):
        script = 'set -eu; project_dir=$1; source "$1/scripts/modules/lucid.sh"; module_lucid_plan'
        with tempfile.TemporaryDirectory() as empty_path:
            result = subprocess.run(['/bin/bash', '-c', script, 'test', str(PROJECT)],
                                    env={**os.environ, 'PATH': empty_path}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('pinned commit and SHA256', result.stdout)
        version = json.loads((PROJECT / 'packages/lucid/release.json').read_text())['version']
        installed = subprocess.run(['/bin/bash', '-c', script, 'test', str(PROJECT)],
                                   check=True, capture_output=True, text=True)
        self.assertIn(f'Lucid v{version}', installed.stdout)

    def test_configured_formats_preserve_exact_metadata_and_artifact_boundary(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            commands = root / 'bin'
            commands.mkdir()
            source = (PROJECT / 'scripts/install-lucid.sh').read_text()
            # Bypass only host/terminal guards; privileged commands are stubs.
            source = '\n'.join(line for line in source.splitlines()
                               if not line.startswith(('(( EUID', '[[ -f /etc/arch-release', '[[ -t 0')))
            source = source.replace('project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)',
                                    'project_dir="$TEST_PROJECT"')
            installer = root / 'installer.sh'
            installer.write_text(source)
            command = commands / 'mock'
            command.write_text('''#!/bin/bash
set -eu
command=${0##*/}
printf '%s %s\\n' "$command" "$*" >> "$TEST_ROOT/trace"
case $command in
  mktemp) /usr/bin/mktemp -d "$TEST_ROOT/build.XXXXXXXX" ;;
  runuser)
    [[ $* == *'makepkg --cleanbuild --clean'* ]] || exit 98
    artifact="${@: -1}/aska-lucid-$TEST_VERSION-any.pkg.tar$TEST_SUFFIX"
    [[ ${TEST_SIGNATURE_ONLY:-0} == 1 ]] || touch "$artifact"
    touch "$artifact.sig"
    [[ ${TEST_DUPLICATE:-0} == 0 ]] || touch "$artifact.extra" ;;
  pacman)
    case $1 in
      -Q) exit 1 ;;
      -Qp) printf '%s\\n' "$TEST_METADATA" ;;
      -U) : ;;
      *) exit 99 ;;
    esac ;;
  bsdtar) printf 'arch = %s\\n' "$TEST_ARCH" ;;
  useradd|userdel|chown|pkill) : ;;
  *) exit 99 ;;
esac
''')
            command.chmod(0o755)
            for name in ['mktemp', 'runuser', 'pacman', 'bsdtar', 'useradd', 'userdel', 'chown', 'pkill']:
                (commands / name).symlink_to(command)
            release = json.loads((PROJECT / 'packages/lucid/release.json').read_text())
            version = f"{release['version']}-{release['pkgrel']}"
            environment = {**os.environ, 'PATH': str(commands) + ':' + os.environ['PATH'],
                           'TEST_ROOT': str(root), 'TEST_PROJECT': str(PROJECT),
                           'TEST_VERSION': version, 'TEST_METADATA': f'aska-lucid {version}',
                           'TEST_ARCH': 'any', 'TEST_SUFFIX': '.xz'}
            cases = [(dict(TEST_SUFFIX=suffix), True) for suffix in ['.zst', '.xz', '.gz', '']]
            cases += [(dict(TEST_METADATA='another-package ' + version), False),
                      (dict(TEST_METADATA='aska-lucid 0.0-1'), False),
                      (dict(TEST_ARCH='x86_64'), False),
                      (dict(TEST_DUPLICATE='1'), False),
                      (dict(TEST_SIGNATURE_ONLY='1'), False)]
            for override, accepted in cases:
                with self.subTest(**override):
                    (root / 'trace').unlink(missing_ok=True)
                    result = subprocess.run(['bash', str(installer), '--after-system-upgrade'],
                                            env={**environment, **override}, text=True, capture_output=True)
                    trace = (root / 'trace').read_text()
                    self.assertEqual(result.returncode == 0, accepted, result.stderr)
                    self.assertEqual('pacman -U -- ' in trace, accepted, trace)
                    if accepted:
                        artifact = f"aska-lucid-{version}-any.pkg.tar{override['TEST_SUFFIX']}"
                        self.assertIn('/' + artifact + '\n', trace)
                        self.assertIn('pacman -Qp -- ', trace)
                        self.assertIn('bsdtar -xOf ', trace)
                    self.assertNotIn('.sig', trace)
                    self.assertIn('userdel aska-lucid-', trace)
                    self.assertEqual(list(root.glob('build.*')), [])


if __name__ == '__main__':
    unittest.main()
