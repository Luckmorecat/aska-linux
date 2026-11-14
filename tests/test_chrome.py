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
    target=${@: -1}
    mkdir -p "$target"
    touch "$target/chrome.deb" "$target/aska-source.json"
    printf 'touch "%s/executed-as-root"\\n' "$TEST_ROOT" > "$target/PKGBUILD" ;;
  runuser)
    [[ $* == *'makepkg --cleanbuild --clean'* ]] || exit 98
    [[ ${TEST_BUILD_FAIL:-0} == 0 ]] || exit 17
    touch "${@: -1}/google-chrome-1-1-x86_64.pkg.tar.zst" ;;
  pacman)
    if [[ $1 == -Qp ]]; then printf 'google-chrome 1-1\\n'; fi ;;
  useradd|userdel|chown|pkill) : ;;
  *) exit 99 ;;
esac
''')
        mock.chmod(0o755)
        for command in ['mktemp', 'python', 'runuser', 'pacman', 'useradd', 'userdel', 'chown', 'pkill']:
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
