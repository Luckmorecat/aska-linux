"""Swap presets: selection, initramfs drop-in, resume parameters and standalone recovery."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
MODULES = ('swap-zram', 'swap-file', 'hibernate')


class SwapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.trace = self.root / 'trace'
        self.trace.touch()
        bindir = self.root / 'bin'
        bindir.mkdir()
        # Record privileged commands instead of running them.
        for command in ('systemctl', 'btrfs', 'swapoff', 'mkinitcpio', 'sysctl', 'filefrag'):
            stub = bindir / command
            stub.write_text('#!/usr/bin/env bash\nprintf "%s %s\\n" "${0##*/}" "$*" >> "$TEST_TRACE"\n'
                            '[[ ${0##*/} != filefrag ]] || printf "%s\\n" "$TEST_FILEFRAG"\n')
            stub.chmod(0o755)
        self.env = {**os.environ, 'PATH': f'{bindir}:{os.environ["PATH"]}',
                    'TEST_TRACE': str(self.trace), 'TEST_FILEFRAG': ''}

    def bash(self, module, body, *args, **env):
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
module=$2
shift 2
die() { printf '%s\n' "$*" >&2; exit 1; }
has_step() { return 1; }
source "$project_dir/scripts/modules/$module.sh"
''' + body, 'test', str(PROJECT), module, *args],
            env={**self.env, **env}, text=True, capture_output=True)

    def calls(self):
        return self.trace.read_text().splitlines()

    def test_hibernate_preset_pulls_in_the_swap_file_before_itself(self):
        result = subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
source "$1/scripts/lib/presets.sh"
declare -a selected_presets=() packages=() steps=()
declare -A preset_seen=() package_seen=() step_seen=()
load_preset hibernate
printf '%s\n' "${steps[*]}" "${packages[*]}"
''', 'test', str(PROJECT)], text=True, capture_output=True, cwd=PROJECT)
        self.assertEqual(result.returncode, 0, result.stderr)
        steps, packages = result.stdout.splitlines()
        self.assertEqual(steps, 'admin swap-file hibernate')
        self.assertIn('util-linux', packages.split())
        self.assertNotIn('btrfs-progs', packages.split())
        self.assertIn('mkinitcpio', packages.split())

    def test_registered_phases_are_implemented(self):
        for module in MODULES:
            result = self.bash(module, r'''
source "$project_dir/scripts/lib/modules.sh"
for phase in ${module_phases[$module]}; do
  declare -F "module_${module//-/_}_$phase" >/dev/null || { echo "missing $phase"; exit 1; }
done
''')
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.bash('hibernate', r'''
source "$project_dir/scripts/lib/modules.sh"
printf '%s\n' "${module_requires[hibernate]}"
''')
        self.assertEqual(result.stdout, 'swap-file\n')

    def test_zram_sources_are_complete(self):
        result = self.bash('swap-zram', 'module_swap_zram_sources')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 3)

    def hooks_after_dropin(self, hooks):
        result = subprocess.run(['bash', '-c', 'set -euo pipefail\nHOOKS=($2)\nsource "$1"\nsource "$1"\n'
                                 'printf "%s\\n" "${HOOKS[*]}"',
                                 'test', str(PROJECT / 'config/hibernate/mkinitcpio-resume.conf'), hooks],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_dropin_places_resume_after_encryption_and_lvm_once(self):
        self.assertEqual(
            self.hooks_after_dropin('base udev autodetect block encrypt lvm2 filesystems fsck'),
            'base udev autodetect block encrypt lvm2 resume filesystems fsck')

    def test_dropin_leaves_systemd_and_existing_resume_images_unchanged(self):
        for hooks in ('base systemd autodetect block sd-encrypt filesystems fsck',
                      'base udev block resume filesystems'):
            self.assertEqual(self.hooks_after_dropin(hooks), hooks)

    def test_initramfs_kind_needs_systemd_or_udev_with_filesystems(self):
        for hooks, expected in (('base systemd filesystems', 'systemd\n'),
                                ('base udev block filesystems', 'udev\n'),
                                ('base udev block', 'unsupported\n')):
            result = self.bash('hibernate', r'''
test_hooks=$1
module_hibernate_hooks() { tr ' ' '\n' <<< "$test_hooks"; }
module_hibernate_kind || echo unsupported
''', hooks)
            self.assertEqual(result.stdout, expected, hooks)

    def write_entry(self, name, options):
        entry = self.root / name
        entry.write_text(f'title Aska\nlinux /vmlinuz-linux\noptions {options}\n')
        return entry

    def test_entry_tokens_are_appended_and_parsed(self):
        entry = self.write_entry('a.conf', 'root=UUID=r rw')
        entry.write_text(entry.read_text() + 'options quiet\n')
        result = self.bash('hibernate', r'''
boot_entries_append "$1" 'resume=UUID=r resume_offset=533760'
module_hibernate_entry_tokens "$1"
''', str(entry))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'resume=UUID=r resume_offset=533760\n')
        self.assertTrue(entry.read_text().endswith(
            'options root=UUID=r rw\noptions quiet resume=UUID=r resume_offset=533760\n'))

    def test_recovery_strips_only_the_tokens_it_added(self):
        edited = self.write_entry('a.conf', 'root=UUID=r rw resume=UUID=r resume_offset=533760 quiet')
        untouched = self.write_entry('b.conf', 'root=UUID=r rw resume=UUID=x')
        transaction = self.root / 'transaction'
        transaction.mkdir()
        (transaction / 'hibernate-entries').write_text(
            f'{edited}\tresume=UUID=r resume_offset=533760\n'
            f'{self.root / "missing.conf"}\tresume=UUID=r resume_offset=1\n')
        result = self.bash('hibernate', 'module_hibernate_restore_entries "$1"', str(transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('options root=UUID=r rw quiet\n', edited.read_text())
        self.assertIn('options root=UUID=r rw resume=UUID=x\n', untouched.read_text())
        self.assertEqual(sorted(path.name for path in self.root.glob('*.conf')), ['a.conf', 'b.conf'])

    def test_append_and_recovery_keep_whitespace_quotes_and_mode(self):
        entry = self.root / 'a.conf'
        before = 'title\tAska\noptions\troot=UUID=r  rw   "foo=a  b"\tquiet\noptions  nowatchdog\n'
        tokens = 'resume=UUID=r resume_offset=533760'
        entry.write_text(before)
        entry.chmod(0o600)
        transaction = self.root / 'transaction'
        transaction.mkdir()
        (transaction / 'hibernate-entries').write_text(f'{entry}\t{tokens}\n')
        result = self.bash('hibernate', 'boot_entries_append "$1" "$2"', str(entry), tokens)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(entry.read_text(), before[:-1] + f' {tokens}\n')
        for _ in range(2):
            result = self.bash('hibernate', 'module_hibernate_restore_entries "$1"', str(transaction))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(entry.read_text(), before)
            self.assertEqual(entry.stat().st_mode & 0o777, 0o600)

    def test_recovery_ignores_a_longer_token_that_contains_the_recorded_one(self):
        entry = self.write_entry('a.conf', 'root=UUID=r resume=UUID=rx resume_offset=5337600')
        before = entry.read_text()
        transaction = self.root / 'transaction'
        transaction.mkdir()
        (transaction / 'hibernate-entries').write_text(f'{entry}\tresume=UUID=r resume_offset=533760\n')
        result = self.bash('hibernate', 'module_hibernate_restore_entries "$1"', str(transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(entry.read_text(), before)

    def test_apparmor_and_hibernate_share_an_entry_and_undo_separately(self):
        entry = self.write_entry('a.conf', 'root=UUID=r\trw')
        before = entry.read_text()
        resume, lsm = 'resume=UUID=r resume_offset=533760', 'lsm=landlock,apparmor,bpf'
        transaction = self.root / 'transaction'
        transaction.mkdir()
        (transaction / 'hibernate-entries').write_text(f'{entry}\t{resume}\n')
        (transaction / 'apparmor-entries').write_text(f'{entry}\t{lsm}\n')
        result = self.bash('hibernate', 'boot_entries_append "$1" "$2"\nboot_entries_append "$1" "$3"',
                           str(entry), resume, lsm)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.bash('hibernate', 'module_hibernate_restore_entries "$1"', str(transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(entry.read_text(), before[:-1] + f' {lsm}\n')
        result = self.bash('apparmor', 'module_apparmor_restore_entries "$1"', str(transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(entry.read_text(), before)

    def test_image_recovery_rebuilds_only_after_an_aska_rebuild(self):
        transaction = self.root / 'transaction'
        transaction.mkdir()
        for rebuild, expected in (('no', []), ('yes', ['mkinitcpio -P'])):
            self.trace.write_text('')
            (transaction / 'hibernate-state').write_text(f'kind=udev\nrebuild={rebuild}\n')
            result = self.bash('hibernate', 'module_hibernate_restore_images "$1"', str(transaction))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.calls(), expected)

    def test_preflight_refuses_when_no_image_could_be_verified(self):
        image = self.root / 'initramfs-linux.img'
        image.write_text('image')
        cases = (
            ('', 'udev', 'No mkinitcpio preset'),
            (f'/boot/vmlinuz-linux\t{self.root / "missing.img"}\timage', 'systemd', 'image is missing'),
            (f'/boot/vmlinuz-linux\t{image}\tuki', 'udev', 'Unified kernel images'),
            (f'/boot/vmlinuz-linux\t{image}\tuki', 'systemd', None),
            (f'/boot/vmlinuz-linux\t{image}\timage', 'udev', None),
        )
        for presets, kind, error in cases:
            result = self.bash('hibernate', r'''
module_hibernate_presets() { [[ -z $TEST_PRESETS ]] || printf '%b\n' "$TEST_PRESETS"; }
module_hibernate_check_images "$1"
module_hibernate_images
''', kind, TEST_PRESETS=presets)
            if error:
                self.assertNotEqual(result.returncode, 0, presets)
                self.assertIn(error, result.stderr)
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f'{image}\n')

    def test_btrfs_root_without_btrfs_progs_names_the_missing_package(self):
        result = self.bash('swap-file', r'''
command() { return 1; }
module_swap_file_require_tools /swap/swapfile
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('btrfs-progs', result.stderr)
        result = self.bash('swap-file', 'command() { return 1; }\nmodule_swap_file_require_tools /swapfile')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_ext4_resume_offset_is_in_page_units(self):
        swapfile = self.root / 'swapfile'
        swapfile.write_bytes(b'\0' * 4096)
        result = self.bash('swap-file', r'''
module_swap_file_fstype() { echo ext4; }
stat() { echo 1024; }
getconf() { echo 4096; }
module_swap_file_resume_offset "$1"
''', str(swapfile), TEST_FILEFRAG='   0:        0..   32767:      34816..     67583:  32768:')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '8704\n')

    def test_swap_file_unit_is_owned_by_exact_content(self):
        result = self.bash('swap-file', 'module_swap_file_unit_content /swap/swapfile')
        self.assertIn('What=/swap/swapfile\nPriority=10\n', result.stdout)
        self.assertIn('WantedBy=swap.target\n', result.stdout)

    def swap_state(self, created, subvolume=''):
        transaction = self.root / 'transaction'
        transaction.mkdir(exist_ok=True)
        swapfile = self.root / 'swap/swapfile'
        swapfile.parent.mkdir(exist_ok=True)
        swapfile.write_text('swap')
        (transaction / 'swap-file-state').write_text(
            f'unit=swap-swapfile.swap\npath={swapfile}\ncreated={created}\nsubvolume={subvolume}\n')
        return transaction, swapfile

    def test_recovery_removes_only_a_file_this_apply_created(self):
        transaction, swapfile = self.swap_state('no')
        result = self.bash('swap-file', 'module_swap_file_restore "$1"', str(transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(swapfile.exists())
        self.assertEqual(self.calls(), [])

        transaction, swapfile = self.swap_state('yes', str(self.root / 'swap'))
        result = self.bash('swap-file', 'module_swap_file_restore "$1"', str(transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(swapfile.exists())
        self.assertEqual(self.calls(), [f'btrfs subvolume delete {self.root / "swap"}'])

    def test_recovery_handlers_are_standalone(self):
        for module, handler in (('swap-zram', 'module_swap_zram_restore_device'),
                                ('swap-zram', 'module_swap_zram_restore_runtime'),
                                ('swap-file', 'module_swap_file_restore'),
                                ('hibernate', 'module_hibernate_restore_entries'),
                                ('hibernate', 'module_hibernate_restore_images')):
            result = self.bash(module, 'declare -f "$1"', handler)
            body = result.stdout
            for helper in ('die ', 'has_step', 'module_swap_file_path', '$project_dir'):
                self.assertNotIn(helper, body, f'{handler} uses {helper}')

    def test_zram_recovery_keeps_a_device_from_an_earlier_apply(self):
        transaction = self.root / 'transaction'
        transaction.mkdir()
        (transaction / 'swap-zram-sysctl').write_text('vm.swappiness=60\n')
        for prior, expected in (('present', []),
                                ('absent', ['systemctl stop systemd-zram-setup@zram0.service'])):
            self.trace.write_text('')
            (transaction / 'swap-zram-prior').write_text(prior + '\n')
            result = self.bash('swap-zram', 'module_swap_zram_restore_device "$1"', str(transaction))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.calls(), expected)
        self.trace.write_text('')
        result = self.bash('swap-zram', 'module_swap_zram_restore_runtime "$1"', str(transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['systemctl daemon-reload', 'sysctl -q -w vm.swappiness=60'])


if __name__ == '__main__':
    unittest.main()
