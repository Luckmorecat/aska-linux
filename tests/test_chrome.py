"""Exercise verified Google installation without network, root operations, or host packages."""
import importlib.util
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
from datetime import datetime, timezone
from unittest import mock
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class ChromeInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        source = (PROJECT / 'scripts/install-google-chrome.sh').read_text()
        # Bypass only host/terminal guards; every privileged command is mocked.
        source = '\n'.join(line for line in source.splitlines()
                           if not line.startswith(('(( EUID', '[[ -f /etc/arch-release', '[[ -t 0')))
        self.script = self.root / 'install.sh'
        source = source.replace('project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)', 'project_dir="$TEST_PROJECT"')
        self.script.write_text(source)
        mock = self.bin / 'mock'
        mock.write_text('''#!/bin/bash
set -eu
command=${0##*/}
printf '%s %s\\n' "$command" "$*" >> "$TEST_ROOT/trace"
case $command in
  mktemp) /usr/bin/mktemp -d "$TEST_ROOT/build.XXXXXXXX" ;;
  python)
    [[ ${TEST_VERIFY_FAIL:-0} == 0 ]] || exit 18
    if [[ $2 == -c ]]; then printf '2.0.0.0-1.1\\n'; exit 0; fi
    target=$3
    mkdir -p "$target"
    if [[ ${@: -1} == --payload ]]; then
      touch "$target/chrome.deb" "$target/aska-source.json"
      printf 'touch "%s/executed-as-root"\\n' "$TEST_ROOT" > "$target/PKGBUILD"
    fi
    printf '{"package_version":"2.0.0.0-1.1"}\\n' ;;
  runuser)
    [[ $* == *'makepkg --cleanbuild --clean'* ]] || exit 98
    [[ ${TEST_BUILD_FAIL:-0} == 0 ]] || exit 17
    touch "${@: -1}/google-chrome-2.0.0.0-1.1-x86_64.pkg.tar.zst" ;;
  pacman)
    if [[ $1 == -U ]]; then touch "$TEST_ROOT/installed";
    elif [[ $1 == -Qp ]]; then printf '%s\\n' "${TEST_PACKAGE:-google-chrome 2.0.0.0-1.1}";
    elif [[ $1 == -Q ]]; then
      [[ ${TEST_INSTALLED:-0} == 1 || -f $TEST_ROOT/installed ]] || exit 1
      printf 'google-chrome 2.0.0.0-2\\n'
    fi ;;
  vercmp) printf '%s\\n' "${TEST_COMPARE:-1}" ;;
  bsdtar) printf 'arch = %s\\n' "${TEST_ARCH:-x86_64}" ;;
  useradd|userdel|chown|pkill) : ;;
  *) exit 99 ;;
esac
''')
        mock.chmod(0o755)
        for command in ['mktemp', 'python', 'runuser', 'pacman', 'useradd', 'userdel', 'chown', 'pkill', 'vercmp', 'bsdtar']:
            (self.bin / command).symlink_to(mock)
        self.env = {**os.environ, 'PATH': str(self.bin) + ':' + os.environ['PATH'],
                    'TEST_ROOT': str(self.root), 'TEST_PROJECT': str(PROJECT)}

    def run_install(self, answer='y\n'):
        result = subprocess.run(['bash', str(self.script)], env=self.env,
                                input=answer, text=True, capture_output=True)
        self.assertFalse((self.root / 'executed-as-root').exists())
        self.assertEqual(list(self.root.glob('build.*')), [])
        return result, (self.root / 'trace').read_text()

    def test_install_resolves_dependencies_builds_unprivileged_and_cleans_up(self):
        result, trace = self.run_install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('pacman -Syu --needed base-devel curl gnupg python', trace)
        self.assertIn('runuser -u aska-chrome-', trace)
        self.assertIn('env -i HOME=', trace)
        self.assertIn('pacman -U -- ', trace)
        self.assertIn('userdel aska-chrome-', trace)

    def test_verification_failure_does_not_build_or_install(self):
        self.env['TEST_VERIFY_FAIL'] = '1'
        result, trace = self.run_install()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('useradd ', trace)
        self.assertNotIn('pacman -U ', trace)

    def test_failed_build_removes_temporary_identity_without_installing(self):
        self.env['TEST_BUILD_FAIL'] = '1'
        result, trace = self.run_install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('userdel aska-chrome-', trace)
        self.assertNotIn('pacman -U ', trace)

    def test_current_or_newer_skips_payload_builder_and_install(self):
        self.env['TEST_INSTALLED'] = '1'
        for comparison in ['0', '1']:
            self.env['TEST_COMPARE'] = comparison
            result, trace = self.run_install()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn('--payload', trace)
            self.assertNotIn('useradd ', trace)
            self.assertNotIn('pacman -U ', trace)

    def test_built_wrong_version_or_architecture_cannot_install(self):
        for key, value in [('TEST_PACKAGE', 'google-chrome 1.0.0.0-1.1'), ('TEST_ARCH', 'any')]:
            with self.subTest(key=key):
                self.env[key] = value
                result, trace = self.run_install()
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('pacman -U ', trace)
                del self.env[key]

    def test_configured_compression_and_signature_sidecar_keep_package_validation(self):
        builder = self.bin / 'mock'
        original = builder.read_text()
        name = 'google-chrome-2.0.0.0-1.1-x86_64.pkg.tar.zst'
        command = 'touch "${@: -1}/' + name + '"'
        for suffix in ('.xz', '.gz', ''):
            with self.subTest(suffix=suffix):
                artifact = name.removesuffix('.zst') + suffix
                builder.write_text(original.replace(command, 'touch "${@: -1}/' + artifact +
                                                    '" "${@: -1}/' + artifact + '.sig"'))
                (self.root / 'installed').unlink(missing_ok=True)
                (self.root / 'trace').unlink(missing_ok=True)
                result, trace = self.run_install()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('/' + artifact + '\n', trace)
                self.assertNotIn(artifact + '.sig', trace)
                self.assertIn('pacman -Qp -- ', trace)
                self.assertIn('bsdtar -xOf ', trace)
                self.assertIn('pacman -U -- ', trace)


class ChromeDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.system = self.root / 'system'
        for directory in ['scripts', 'presets', 'packages']:
            shutil.copytree(PROJECT / directory, self.root / directory)
        shutil.copytree(PROJECT / 'config/chrome', self.root / 'config/chrome')
        shutil.copy(PROJECT / 'setup.sh', self.root / 'setup.sh')
        # Independence includes being able to load and preflight without any
        # desktop code or starter tree present, rather than just a module list.
        for module in (self.root / 'scripts/modules').glob('*.sh'):
            if module.stem not in ['chrome', 'admin']:
                module.unlink()
        chrome = self.root / 'scripts/modules/chrome.sh'
        chrome.write_text(chrome.read_text()
                          .replace('/etc/', str(self.system / 'etc') + '/')
                          .replace('== 0:644', f'== {os.getuid()}:644'))
        helper = self.root / 'scripts/lib/config-files.sh'
        helper.write_text(helper.read_text().replace('/$file', '${TEST_SYSTEM}/$file'))
        transaction = self.root / 'scripts/lib/transaction.sh'
        transaction.write_text(transaction.read_text()
                               .replace('/$relative', '${TEST_SYSTEM}/$relative')
                               .replace('state=/var/lib/aska', 'state="$TEST_STATE"'))
        runner = self.root / 'scripts/lib/runner.sh'
        runner.write_text(runner.read_text().replace('/usr/share/omarchy', str(self.root / 'no-omarchy')))
        with (self.root / 'scripts/lib/bootstrap.sh').open('a') as script:
            script.write('\ncheck_platform() { :; }\nroot_preflight() { module_chrome_preflight privileged; }\n')
        with (self.root / 'scripts/modules/admin.sh').open('a') as script:
            script.write('\nmodule_admin_preflight() { admin_home=$HOME; }\n')
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        for name, body in [('pacman', 'exit 0'), ('logger', 'exit 0')]:
            command = self.bin / name
            command.write_text('#!/bin/sh\n' + body + '\n')
            command.chmod(0o755)
        self.personal = self.root / 'home/.config/mimeapps.list'
        self.personal.parent.mkdir(parents=True)
        self.personal.write_text('[Default Applications]\nx-scheme-handler/https=firefox.desktop;\n')
        self.original = self.personal.read_text()
        self.state = self.root / 'state'
        (self.state / 'backups').mkdir(parents=True)
        self.env = {**os.environ, 'HOME': str(self.personal.parent.parent),
                    'TEST_SYSTEM': str(self.system), 'TEST_STATE': str(self.state),
                    'PATH': str(self.bin) + ':' + os.environ['PATH']}

    def test_independent_plan_and_defaults_lifecycle_preserve_personal_choices(self):
        result = subprocess.run(['bash', str(self.root / 'setup.sh'), '--user', 'alex', '--preset', 'chrome', '--plan'],
                                env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.system / 'etc/xdg/mimeapps.list').exists())
        self.assertFalse((self.state / 'pending').exists())
        result = subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
source "$project_dir/scripts/modules/chrome.sh"
source "$project_dir/scripts/lib/transaction.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
module_chrome_preflight unprivileged
module_chrome_preflight privileged
state=$TEST_STATE
admin_user=alex
ssh_source=
selected_presets=(base chrome)
modules_run() { module_chrome_backup; }
arm_rollback() { :; }
begin_transaction
module_chrome_configure
module_chrome_verify
trap - EXIT
''', 'test', str(self.root)], env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        defaults = self.system / 'etc/xdg/mimeapps.list'
        self.assertEqual(defaults.read_text(), (PROJECT / 'config/chrome/mimeapps.list').read_text())
        self.assertEqual(self.personal.read_text(), self.original)
        backup = Path((self.state / 'pending').read_text().strip())
        absent = (backup / 'absent').read_text().splitlines()
        self.assertIn('etc/xdg/mimeapps.list', absent)
        self.assertEqual(len(absent), 4)  # MIME defaults and three lifecycle metadata files.
        result = subprocess.run(['bash', str(backup / 'rollback.sh')], env=self.env,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(defaults.exists())
        self.assertEqual(self.personal.read_text(), self.original)

    def test_unmanaged_system_mime_associations_stop_before_backup_or_changes(self):
        defaults = self.system / 'etc/xdg/mimeapps.list'
        defaults.parent.mkdir(parents=True)
        original = '[Default Applications]\napplication/pdf=personal-reader.desktop;\n'
        defaults.write_text(original)
        result = subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
source "$project_dir/scripts/modules/chrome.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
save_file() { touch "$project_dir/unexpected-backup"; }
module_chrome_preflight privileged
module_chrome_backup
module_chrome_configure
''', 'test', str(self.root)], env=self.env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Existing system MIME defaults need manual review', result.stderr)
        self.assertFalse((self.root / 'unexpected-backup').exists())
        self.assertEqual(defaults.read_text(), original)
        self.assertEqual(self.personal.read_text(), self.original)


class ChromeMetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('chrome_download', PROJECT / 'scripts/lib/chrome_download.py')
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_authenticated_digest_rejects_tampering_and_wrong_size(self):
        import hashlib
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'chrome.deb'
            path.write_bytes(b'original')
            checksum = hashlib.sha256(b'original').hexdigest()
            self.module.verify_hash(path, checksum, 8)
            with self.assertRaises(ValueError):
                self.module.verify_hash(path, checksum, 9)
            path.write_bytes(b'modified')
            with self.assertRaises(ValueError):
                self.module.verify_hash(path, checksum, 8)

    def test_signed_index_selects_only_expected_stable_package_path(self):
        entry = ('Package: google-chrome-stable\nArchitecture: amd64\n'
                 'Version: 157.0.8103.78-1\nFilename: pool/main/g/google-chrome-stable/'
                 'google-chrome-stable_157.0.8103.78-1_amd64.deb\n')
        self.assertEqual(self.module.stable_package(entry)['Version'], '157.0.8103.78-1')
        for invalid in [entry.replace('pool/main', '../../'),
                        entry.replace('amd64', 'arm64'), entry + '\n' + entry,
                        entry.replace('157.0.8103.78-1', '$(id)')]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.module.stable_package(invalid)

    def test_stale_or_future_signed_metadata_is_rejected(self):
        release = ('Origin: Google LLC\nSuite: stable\nDate: Fri, 13 Nov 2026 20:08:48 UTC\n'
                   'SHA256:\n ' + 'a' * 64 + ' 42 main/binary-amd64/Packages\n')
        now = datetime(2026, 11, 14, tzinfo=timezone.utc)
        self.assertEqual(self.module.release_index(release, now), ['a' * 64, '42'])
        for date in ['13 Sep 2026', '13 Dec 2026']:
            with self.assertRaises(ValueError):
                self.module.release_index(release.replace('13 Nov 2026', date), now)

    def test_bad_signature_stops_before_index_and_payload_downloads(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(self.module, 'download') as download, mock.patch.object(
                    self.module, 'verify_signature', side_effect=ValueError('bad signature')):
                with self.assertRaisesRegex(ValueError, 'bad signature'):
                    self.module.fetch_verified(Path(directory))
                self.assertEqual(download.call_count, 3)

    def test_only_pinned_key_is_exported_and_empty_export_fails(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(
                self.module.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'pinned fingerprint'):
                self.module.verify_signature(Path(directory))
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0][-2:], ['--export', self.module.FINGERPRINT])

    @unittest.skipUnless(shutil.which('gpg') and shutil.which('gpgv'), 'GnuPG is required')
    def test_real_signature_accepts_pinned_key_and_rejects_other_bundled_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / 'signer'
            home.mkdir(mode=0o700)
            gpg = ['gpg', '--batch', '--no-options', '--homedir', str(home),
                   '--pinentry-mode', 'loopback', '--passphrase', '']

            def run(*args, **kwargs):
                return subprocess.run([*gpg, *args], check=True, stderr=subprocess.DEVNULL, **kwargs)

            for identity in ['Trusted test key', 'Untrusted test key']:
                run('--quick-generate-key', identity, 'ed25519', 'sign', '0')
            listing = run('--with-colons', '--list-keys', 'Trusted test key',
                          stdout=subprocess.PIPE, text=True).stdout
            fingerprint = next(line.split(':')[9] for line in listing.splitlines()
                               if line.startswith('fpr:'))
            bundle = run('--export', stdout=subprocess.PIPE).stdout
            for signer, tampered, success in [('Trusted test key', False, True),
                                              ('Trusted test key', True, False),
                                              ('Untrusted test key', False, False)]:
                with self.subTest(signer=signer, tampered=tampered):
                    target = root / ('case-' + str(len(list(root.iterdir()))))
                    target.mkdir()
                    (target / 'google.pub').write_bytes(bundle)
                    release = target / 'Release'
                    release.write_text('authenticated repository metadata\n')
                    run('--local-user', signer, '--output', str(target / 'Release.gpg'),
                        '--detach-sign', str(release))
                    if tampered:
                        release.write_text('modified metadata\n')
                    with mock.patch.object(self.module, 'FINGERPRINT', fingerprint):
                        if success:
                            self.module.verify_signature(target)
                        else:
                            with self.assertRaises(subprocess.CalledProcessError):
                                self.module.verify_signature(target)


if __name__ == '__main__':
    unittest.main()
