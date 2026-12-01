"""GPU driver choice from PCI display devices, without reading or changing the host."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
AMD = ['linux-firmware-amdgpu', 'mesa', 'vulkan-radeon']
INTEL = ['mesa', 'vulkan-intel', 'intel-media-driver']
NVIDIA = ['nvidia-open', 'nvidia-utils']


class GpuTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.trace = self.root / 'trace'
        self.trace.touch()
        self.devices = self.root / 'devices'
        self.devices.mkdir()
        (self.root / 'module.sh').write_text(
            (PROJECT / 'scripts/modules/gpu.sh').read_text()
            .replace('/sys/bus/pci/devices', str(self.devices)))
        self.env = {**os.environ, 'TEST_TRACE': str(self.trace), 'TEST_INSTALLED': 'linux',
                    'TEST_VIRT': '', 'TEST_REPOS': 'core extra'}
        # A network card and a bridge must never count as a GPU.
        self.device('0000:00:00.0', '0x060000', '0x8086', '0x4660')
        self.device('0000:02:00.0', '0x020000', '0x10ec', '0x8168')

    def device(self, address, pci_class, vendor, device, driver=None):
        path = self.devices / address
        path.mkdir()
        (path / 'class').write_text(pci_class + '\n')
        (path / 'vendor').write_text(vendor + '\n')
        (path / 'device').write_text(device + '\n')
        if driver:
            (path / 'driver').symlink_to(f'../../../bus/pci/drivers/{driver}')

    def run_module(self, body='module_gpu_plan\nmodule_gpu_install\nmodule_gpu_verify', **env):
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
source "$1/module.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
systemd-detect-virt() {
  [[ $* == --vm ]] || return 99
  if [[ -n $TEST_VIRT ]]; then echo "$TEST_VIRT"; else echo none; return 1; fi
}
pacman-conf() {
  [[ $* == --repo-list ]] || return 99
  [[ $TEST_REPOS != broken ]] || return 1
  printf '%s\n' $TEST_REPOS
}
pacman() {
  printf 'pacman %s\n' "$*" >> "$TEST_TRACE"
  case $1 in
    -Q) [[ " $TEST_INSTALLED " == *" $2 "* ]] && printf '%s 1\n' "$2" ;;
    -S) [[ $2 == --needed && $# -ge 3 ]] || return 98; shift 2; TEST_INSTALLED+=" $*" ;;
    *) return 99 ;;
  esac
}
''' + body, 'test', str(self.root)], env={**self.env, **env}, text=True, capture_output=True)

    def installs(self):
        return [line for line in self.trace.read_text().splitlines() if line.startswith('pacman -S')]

    def test_each_vendor_selects_its_driver_set(self):
        cases = [('0x1002', '0x7550', 'amdgpu', AMD, 'AMD GPU'),
                 ('0x8086', '0x4680', 'i915', INTEL, 'Intel GPU'),
                 ('0x10de', '0x2684', None, NVIDIA, 'Turing or newer')]
        for vendor, device, driver, packages, found in cases:
            with self.subTest(vendor=vendor):
                gpu = self.devices / '0000:01:00.0'
                if gpu.exists():
                    for path in gpu.iterdir():
                        path.unlink()
                    gpu.rmdir()
                self.device('0000:01:00.0', '0x030000', vendor, device, driver)
                self.trace.write_text('')
                result = self.run_module()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.installs(), ['pacman -S --needed ' + ' '.join(packages)])
                self.assertIn('Install GPU drivers after the package upgrade: ' + ' '.join(packages), result.stdout)
                self.assertIn(found, result.stdout)
                self.assertIn('GPU driver packages are installed', result.stdout)
                self.assertIn('[multilib] is not enabled', result.stdout)

    def test_multilib_adds_the_matching_32_bit_libraries(self):
        self.device('0000:00:02.0', '0x030000', '0x8086', '0x4680', 'i915')
        self.device('0000:01:00.0', '0x030200', '0x10de', '0x25a2')
        result = self.run_module(TEST_REPOS='core extra multilib')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.installs(), [
            'pacman -S --needed mesa vulkan-intel intel-media-driver lib32-mesa lib32-vulkan-intel '
            'nvidia-open nvidia-utils lib32-nvidia-utils'])
        self.assertNotIn('[multilib]', result.stdout)
        for repositories in ['core extra multilib-testing', 'broken']:
            with self.subTest(repositories=repositories):
                self.trace.write_text('')
                result = self.run_module(TEST_REPOS=repositories)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn('lib32', ' '.join(self.installs()))

    def test_only_missing_packages_are_installed(self):
        self.device('0000:01:00.0', '0x030000', '0x1002', '0x7550', 'amdgpu')
        result = self.run_module(TEST_INSTALLED='linux mesa linux-firmware-amdgpu')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.installs(), ['pacman -S --needed vulkan-radeon'])
        self.trace.write_text('')
        result = self.run_module(TEST_INSTALLED='linux ' + ' '.join(AMD))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.installs(), [])
        self.assertIn('Keep the installed GPU drivers', result.stdout)
        self.assertNotIn('Reboot', result.stdout)

    def test_old_radeon_driver_gets_its_own_firmware(self):
        self.device('0000:01:00.0', '0x030000', '0x1002', '0x6779', 'radeon')
        result = self.run_module(TEST_REPOS='core extra multilib')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.installs(), ['pacman -S --needed linux-firmware-radeon mesa lib32-mesa'])

    def test_nvidia_is_left_alone_when_the_open_driver_does_not_fit(self):
        cases = [('0x1c82', 'linux', 'older than Turing'), ('0x1d81', 'linux', 'older than Turing'),
                 ('', 'linux', 'older than Turing'), ('0x2684', 'linux-lts', 'needs the Arch linux kernel')]
        for device, installed, note in cases:
            with self.subTest(device=device, installed=installed):
                gpu = self.devices / '0000:01:00.0'
                if gpu.exists():
                    for path in gpu.iterdir():
                        path.unlink()
                    gpu.rmdir()
                self.device('0000:01:00.0', '0x030000', '0x10de', device)
                self.trace.write_text('')
                result = self.run_module(TEST_INSTALLED=installed)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.installs(), [])
                self.assertIn('Skip GPU drivers', result.stdout)
                self.assertIn(note, result.stdout)
        # The first Turing ID is accepted.
        (self.devices / '0000:01:00.0/device').write_text('0x1e02\n')
        result = self.run_module()
        self.assertEqual(self.installs(), ['pacman -S --needed nvidia-open nvidia-utils'])

    def test_hybrid_laptop_keeps_the_intel_set_when_nvidia_is_too_old(self):
        self.device('0000:00:02.0', '0x030000', '0x8086', '0x3e9b', 'i915')
        self.device('0000:01:00.0', '0x030200', '0x10de', '0x1c8c', 'nouveau')
        result = self.run_module()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.installs(), ['pacman -S --needed ' + ' '.join(INTEL)])
        self.assertIn('No NVIDIA driver chosen for 0000:01:00.0', result.stdout)

    def test_virtual_machines_and_machines_without_a_known_gpu_are_clean_no_ops(self):
        result = self.run_module()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('no display device was found', result.stdout)
        self.device('0000:01:00.0', '0x030000', '0x1a03', '0x2000', 'ast')
        result = self.run_module()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('unknown vendor 0x1a03', result.stdout)
        self.device('0000:03:00.0', '0x030000', '0x1002', '0x7550', 'amdgpu')
        result = self.run_module(TEST_VIRT='kvm')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('virtual machine', result.stdout)
        self.assertEqual(self.trace.read_text(), '')

    def test_verification_requires_the_chosen_packages(self):
        self.device('0000:01:00.0', '0x030000', '0x1002', '0x7550', 'amdgpu')
        result = self.run_module('module_gpu_verify\necho unexpectedly-continued',
                                 TEST_INSTALLED='linux mesa')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not installed: linux-firmware-amdgpu vulkan-radeon', result.stderr)
        self.assertNotIn('unexpectedly-continued', result.stdout)

    def test_module_only_reads_and_installs_packages(self):
        source = '\n'.join(line for line in (PROJECT / 'scripts/modules/gpu.sh').read_text().splitlines()
                           if not line.lstrip().startswith('#'))
        for forbidden in ['sed ', 'mkinitcpio', 'modprobe', 'bootctl', 'grub', 'install -', 'cp ', 'mv ',
                          'systemctl', 'tee ', '>>', 'pacman -R']:
            self.assertNotIn(forbidden, source)

    def test_preset_selects_only_the_gpu_module_and_no_fixed_packages(self):
        result = subprocess.run(['bash', str(PROJECT / 'setup.sh'), '--preset', 'gpu', '--plan', '--json'],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual([module['id'] for module in report['selection']['modules']], ['admin', 'gpu'])
        base = subprocess.run(['bash', str(PROJECT / 'setup.sh'), '--preset', 'base', '--plan', '--json'],
                              text=True, capture_output=True)
        self.assertEqual(report['packages'], json.loads(base.stdout)['packages'])


if __name__ == '__main__':
    unittest.main()
