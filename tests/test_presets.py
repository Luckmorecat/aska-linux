"""Nonprivileged contract tests for the data-only preset resolver and CLI."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class PresetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "presets").mkdir()
        (self.root / "packages").mkdir()

    def tearDown(self):
        self.temporary.cleanup()

    def write(self, path, contents):
        (self.root / path).write_text(contents)

    def resolve(self, *presets):
        program = r'''
set -euo pipefail
die() { printf '%s\n' "$*" >&2; exit 1; }
source "$1/scripts/lib/presets.sh"
project_dir=$2
shift 2
declare -a selected_presets=() packages=() steps=()
declare -A preset_seen=() package_seen=() step_seen=()
for name in "$@"; do load_preset "$name"; done
printf 'presets=%s\npackages=%s\nsteps=%s\n' "${selected_presets[*]}" "${packages[*]}" "${steps[*]}"
'''
        return subprocess.run(
            ["bash", "-c", program, "test", str(PROJECT), str(self.root), *presets],
            capture_output=True, text=True,
        )

    def test_dependencies_and_overlapping_packages_are_applied_once(self):
        self.write("presets/base.preset", "packages base.txt\nstep admin\nstep ssh\n")
        self.write("packages/base.txt", "# comment\nopenssh\nsudo\n")
        self.write("presets/vm.preset", "requires base\npackages vm.txt\nstep guest-agent\n")
        self.write("packages/vm.txt", "sudo\nqemu-guest-agent")
        result = self.resolve("vm", "base", "vm")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("presets=base vm\n", result.stdout)
        self.assertIn("packages=openssh sudo qemu-guest-agent\n", result.stdout)
        self.assertIn("steps=admin ssh guest-agent\n", result.stdout)

    def test_dependency_cycles_fail_before_execution(self):
        self.write("presets/a.preset", "requires b\n")
        self.write("presets/b.preset", "requires a\n")
        result = self.resolve("a")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cycle", result.stderr)

    def test_dependency_order_is_independent_of_line_order(self):
        self.write("presets/base.preset", "step admin\nstep ssh\n")
        self.write("presets/security.preset", "step firewall\nrequires base\n")
        result = self.resolve("security")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("steps=admin ssh firewall\n", result.stdout)

    def test_package_data_cannot_execute_shell(self):
        self.write("presets/base.preset", "packages bad.txt\n")
        sentinel = self.root / "executed"
        self.write("packages/bad.txt", f"$(touch {sentinel})\n")
        result = self.resolve("base")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(sentinel.exists())

    def test_paths_and_unknown_steps_are_rejected(self):
        for directive in ["packages ../outside.txt\n", "step repartition\n", "eval dangerous\n"]:
            with self.subTest(directive=directive):
                self.write("presets/base.preset", directive)
                self.assertNotEqual(self.resolve("base").returncode, 0)
        self.assertNotEqual(self.resolve("../base").returncode, 0)

    def test_manifest_symlink_is_rejected(self):
        self.write("presets/base.preset", "packages linked.txt\n")
        self.write("packages/real.txt", "sudo\n")
        (self.root / "packages/linked.txt").symlink_to("real.txt")
        self.assertNotEqual(self.resolve("base").returncode, 0)

    def test_common_installed_preset_does_not_include_vm_agent_or_kernel(self):
        shutil.rmtree(self.root)
        shutil.copytree(PROJECT / "presets", self.root / "presets")
        shutil.copytree(PROJECT / "packages", self.root / "packages")
        result = self.resolve("base")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("qemu-guest-agent", result.stdout)
        self.assertNotIn("linux", result.stdout)
        self.assertNotIn("ufw", result.stdout)
        result = self.resolve("security", "vm")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ufw", result.stdout)
        self.assertIn("qemu-guest-agent", result.stdout)

    def test_primary_user_defaults_overrides_and_legacy_alias(self):
        # Stop at the platform boundary: exercise the real parser/resolver,
        # but never inspect or modify this host's users or system settings.
        shutil.copytree(PROJECT / "scripts", self.root / "scripts")
        shutil.copytree(PROJECT / "presets", self.root / "presets", dirs_exist_ok=True)
        shutil.copytree(PROJECT / "packages", self.root / "packages", dirs_exist_ok=True)
        shutil.copy(PROJECT / "setup.sh", self.root / "setup.sh")
        with (self.root / "scripts/lib/bootstrap.sh").open("a") as script:
            script.write('\ncheck_platform() { printf "selected=%s\\n" "$admin_user"; exit 0; }\n')
        # Exercise the installer's real parser only, stopping before live-ISO
        # checks and all installation commands.
        installer = (PROJECT / "vm/install/install-base.sh").read_text()
        parser, boundary, _ = installer.partition('[[ $EUID -eq 0')
        self.assertTrue(boundary)
        (self.root / "install-base.sh").write_text(
            parser + 'printf "selected=%s\\n" "$primary_user"\n')
        commands = self.root / "bin"
        commands.mkdir()
        identity = commands / "id"
        identity.write_text('#!/bin/bash\n[[ $* == -un ]] || exit 99\nprintf "%s\\n" "$TEST_CURRENT_USER"\n')
        identity.chmod(0o755)
        cases = [
            ("alex", None, [], "alex"),
            ("alex", "", [], "alex"),
            ("root", "alex", [], "alex"),
            ("root", "alex", ["--user", "gamer"], "gamer"),
            ("root", None, ["--user", "alex"], "alex"),
            ("root", "root", ["--user", "alex"], "alex"),
            ("root", None, [], None),
            ("root", "", [], None),
            ("root", "root", [], None),
            ("root", "a/b", [], None),
            ("root", "alex", ["--user", "root"], None),
        ]
        for entrypoint in ["setup.sh", "install-base.sh"]:
            selections = cases.copy()
            modes = ["--plan", "--apply", "--confirm", "--verify"] if entrypoint == "setup.sh" else [None]
            if entrypoint == "setup.sh":
                selections.append(("root", "alex", ["--admin", "gamer"], "gamer"))
            for current_user, sudo_user, args, expected in selections:
                for mode in modes:
                    with self.subTest(entrypoint=entrypoint, current_user=current_user,
                                      sudo_user=sudo_user, args=args, mode=mode):
                        environment = {**os.environ, "TEST_CURRENT_USER": current_user,
                                       "USER": "misleading", "LOGNAME": "misleading",
                                       "PATH": str(commands) + os.pathsep + os.environ["PATH"]}
                        environment.pop("SUDO_USER", None)
                        if sudo_user is not None:
                            environment["SUDO_USER"] = sudo_user
                        command = ["bash", str(self.root / entrypoint), *args]
                        if mode:
                            command.append(mode)
                        result = subprocess.run(command, env=environment, text=True, capture_output=True)
                        if expected is None:
                            self.assertNotEqual(result.returncode, 0)
                            self.assertIn("--user NAME", result.stderr)
                            self.assertNotIn("selected=", result.stdout)
                        else:
                            self.assertEqual(result.returncode, 0, result.stderr)
                            self.assertEqual(result.stdout.strip(), "selected=" + expected)

    def test_desktop_resolves_base_and_deduplicates_with_other_presets(self):
        shutil.rmtree(self.root)
        shutil.copytree(PROJECT / "presets", self.root / "presets")
        shutil.copytree(PROJECT / "packages", self.root / "packages")
        result = self.resolve("desktop-hyprland", "security", "vm", "desktop-hyprland")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("presets=base desktop-core hyprland-core desktop-hyprland security vm\n", result.stdout)
        self.assertIn("steps=admin desktop bluetooth keyring hyprland-core chrome waybar firewall guest-agent\n", result.stdout)
        package_line = next(line for line in result.stdout.splitlines() if line.startswith("packages="))
        packages = package_line.removeprefix("packages=").split()
        self.assertEqual(packages.count("greetd"), 1)
        self.assertEqual(packages.count("hyprland"), 1)
        self.assertIn("greetd-tuigreet", packages)

    def test_cli_rejects_ambiguous_or_unsafe_arguments(self):
        arguments = [
            ["--apply", "--plan"], ["--admin", "root"], ["--preset", "../base"],
            ["--preset"], ["--preset", "--plan"], ["--preset", "base", "--preset"],
            ["--ssh-from", "192.168.122.0/24"], ["--ssh-from", "256.1.2.3"],
            ["--ssh-from", "01.2.3.4"], ["--admin"], ["--password", "not-supported"],
            ["--preset", "security", "--preset", "ssh"], ["--user", "root"], ["--user", "a/b"],
            ["--user", "alex", "--admin", "other"], ["--user"],
            ["--preset", "accounts"], ["--worker-key", "unused.pub"], ["--hobby-key", "unused.pub"],
        ]
        for args in arguments:
            with self.subTest(args=args):
                result = subprocess.run(
                    ["bash", str(PROJECT / "setup.sh"), *args],
                    capture_output=True, text=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Error:", result.stderr)

    def test_hardware_selections_are_independent_and_can_be_combined(self):
        shutil.copytree(PROJECT / "presets", self.root / "presets", dirs_exist_ok=True)
        shutil.copytree(PROJECT / "packages", self.root / "packages", dirs_exist_ok=True)
        for preset, expected, excluded in [
            ("hardware-amd", {"linux-firmware-amdgpu", "mesa", "vulkan-radeon", "lib32-mesa", "lib32-vulkan-radeon"},
             {"nvidia-open", "nvidia-utils", "lib32-nvidia-utils"}),
            ("hardware-nvidia", {"nvidia-open", "nvidia-utils", "lib32-nvidia-utils"},
             {"linux-firmware-amdgpu", "vulkan-radeon", "lib32-vulkan-radeon"}),
        ]:
            with self.subTest(preset=preset):
                result = self.resolve(preset)
                self.assertEqual(result.returncode, 0, result.stderr)
                package_line = next(line for line in result.stdout.splitlines() if line.startswith("packages="))
                packages = set(package_line.removeprefix("packages=").split())
                self.assertTrue(expected <= packages)
                self.assertTrue(packages.isdisjoint(excluded | {"hyprland", "qemu-guest-agent", "linux"}))
                self.assertIn(f"steps=admin multilib {preset}\n", result.stdout)

        result = self.resolve("hardware-amd", "hardware-nvidia", "desktop-hyprland", "game", "hardware-amd", "game")
        self.assertEqual(result.returncode, 0, result.stderr)
        package_line = next(line for line in result.stdout.splitlines() if line.startswith("packages="))
        packages = package_line.removeprefix("packages=").split()
        self.assertEqual(len(packages), len(set(packages)))
        self.assertIn("mesa", packages)
        self.assertIn("nvidia-open", packages)
        self.assertIn("steps=admin multilib hardware-amd hardware-nvidia desktop bluetooth keyring hyprland-core chrome waybar\n", result.stdout)

    def test_game_names_a_provider_for_goverlays_virtual_font_requirement(self):
        # pacman stops to ask among every ttf-font-nerd provider unless one is named.
        shutil.copytree(PROJECT / "presets", self.root / "presets", dirs_exist_ok=True)
        shutil.copytree(PROJECT / "packages", self.root / "packages", dirs_exist_ok=True)
        result = self.resolve("game")
        self.assertEqual(result.returncode, 0, result.stderr)
        package_line = next(line for line in result.stdout.splitlines() if line.startswith("packages="))
        packages = package_line.removeprefix("packages=").split()
        self.assertIn("goverlay", packages)
        self.assertIn("ttf-jetbrains-mono-nerd", packages)

    def test_nvidia_cli_checks_kernel_before_account_or_package_changes(self):
        shutil.copytree(PROJECT / "scripts", self.root / "scripts")
        shutil.copytree(PROJECT / "presets", self.root / "presets", dirs_exist_ok=True)
        shutil.copytree(PROJECT / "packages", self.root / "packages", dirs_exist_ok=True)
        shutil.copy(PROJECT / "setup.sh", self.root / "setup.sh")
        # Exercise the CLI guard without consulting host packages or accounts.
        # Any unexpected pacman operation must fail, even in --apply mode.
        script = self.root / "scripts/lib/bootstrap.sh"
        original = script.read_text()
        with (self.root / "scripts/modules/admin.sh").open("a") as module:
            module.write("\nmodule_admin_read() { printf 'account-boundary\\n'; exit 0; }\n")
        for installed in [False, True]:
            script.write_text(original + f'''
check_platform() {{ :; }}
pacman-conf() {{ printf 'core\\nextra\\nmultilib\\n'; }}
pacman() {{
  [[ "$*" == '-Q linux' ]] || {{ printf 'unexpected package operation' >&2; exit 99; }}
  return {0 if installed else 1}
}}

''')
            for preset in ["hardware-amd", "hardware-nvidia"]:
                for mode in ["--plan", "--apply"]:
                    with self.subTest(installed=installed, preset=preset, mode=mode):
                        result = subprocess.run(
                            ["bash", str(self.root / "setup.sh"), "--user", "alex", "--preset", preset, mode],
                            capture_output=True, text=True,
                        )
                        if preset == "hardware-nvidia" and not installed:
                            self.assertNotEqual(result.returncode, 0)
                            self.assertIn("requires the installed Arch linux kernel", result.stderr)
                            self.assertNotIn("account-boundary", result.stdout)
                        else:
                            self.assertEqual(result.returncode, 0, result.stderr)
                            self.assertIn("account-boundary", result.stdout)


if __name__ == "__main__":
    unittest.main()
