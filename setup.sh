#!/usr/bin/env bash
# Entry point for a booted Arch installation. Preview is the default.
set -euo pipefail
export LC_ALL=C
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
usage() {
  cat <<'USAGE'
Usage: ./setup.sh [--plan|--apply|--confirm|--verify|--rollback]
                  [--preset NAME]... [--user NAME]
                  [--ssh-key /path/to/public-key.pub] [--ssh-from IPV4]
       ./setup.sh --list-presets

Default: read-only plan, base preset, one sudo user named admin.
Choose your primary account with --user NAME; --admin is a compatibility alias.
Additional users are created and managed manually, outside this bootstrap.
Optional presets include base automatically. SSH requires --preset ssh.
Presets: base, ssh, vm, security, desktop-hyprland, hardware-amd, hardware-nvidia.
hardware-nvidia supports Turing and newer GPUs with Arch's linux kernel.
security + ssh requires --ssh-from; security alone opens no inbound ports.
Use root/sudo for apply, confirm, verify, and rollback. Apply retains pacman's
transaction confirmation and prompts interactively if admin needs a password.
After apply: test a NEW local password login (or SSH when selected) and sudo,
then repeat the same preset,
admin and SSH-source arguments with --confirm within 10 minutes, before reboot.
No passwords are accepted as command-line options or saved by the runner.
USAGE
}
source "$project_dir/scripts/lib/presets.sh"
source "$project_dir/scripts/lib/bootstrap.sh"
source "$project_dir/scripts/lib/desktop.sh"
source "$project_dir/scripts/lib/transaction.sh"
mode=plan
mode_set=false
admin_user=admin
user_selected=false
key_file=
public_key=
ssh_source=
state=/var/lib/aska
transaction=
declare -a requested_presets=() selected_presets=() packages=() steps=()
declare -A preset_seen=() package_seen=() step_seen=()
while (($#)); do
  case $1 in
    --help|-h) usage; exit 0 ;;
    --list-presets)
      printf 'base      Primary user, sudo, and management packages\nssh       Base plus key-only SSH access\nvm        Base plus QEMU guest integration\nsecurity  Base plus UFW; no inbound exceptions unless ssh is selected\n'
      printf 'desktop-hyprland  Base plus Hyprland, greetd/tuigreet password login and desktop tools\n'
      printf 'hardware-amd     Base plus AMD GPU firmware, Mesa and Vulkan\n'
      printf 'hardware-nvidia  Base plus NVIDIA open modules/userspace (Turing+, Arch linux kernel)\n'
      exit 0 ;;
    --plan|--apply|--confirm|--verify|--rollback)
      [[ $mode_set == false ]] || die 'Select exactly one operation'
      mode=${1#--}; mode_set=true; shift ;;
    --preset|--user|--admin|--ssh-key|--ssh-from)
      (($# >= 2)) || die "Missing value for $1"
      case $1 in
        --preset) requested_presets+=("$2") ;;
        --user|--admin)
          [[ $user_selected == false ]] || die 'Select the primary user only once (--user or --admin)'
          admin_user=$2; user_selected=true ;;
        --ssh-key) key_file=$2 ;;
        --ssh-from) ssh_source=$2 ;;
      esac
      shift 2 ;;
    *) die "Unknown argument: $1 (use --help)" ;;
  esac
done
# Recovery does not depend on the currently broken account, key, or preset data.
if [[ $mode == rollback ]]; then
  ((EUID == 0)) || die 'Run rollback through sudo or a root console'
  check_platform
  [[ -f $state/pending ]] || die 'No pending transaction to restore'
  transaction=$(cat "$state/pending")
  [[ $transaction == "$state"/backups/apply.* && -f $transaction/rollback.sh ]] || die 'Invalid pending transaction'
  /bin/bash "$transaction/rollback.sh"
  # A retained transaction may be recovered after reboot, when the transient
  # timer no longer exists. The restored transaction no longer needs a watchdog.
  systemctl stop aska-bootstrap-rollback.timer 2>/dev/null || true
  printf 'Previous managed configuration restored.\n'
  exit 0
fi
[[ $admin_user =~ ^[a-z_][a-z0-9_-]{0,30}$ && $admin_user != root ]] || die 'Choose a regular administrator name'
if [[ -n $ssh_source ]]; then validate_ipv4 "$ssh_source" || die 'Supply one IPv4 SSH client address without a subnet mask'; fi
((${#requested_presets[@]})) || requested_presets=(base)
for preset in "${requested_presets[@]}"; do load_preset "$preset"; done
has_step admin || die 'Presets must include the base admin step'
if ! has_step ssh; then
  [[ -z $key_file && -z $ssh_source ]] || die 'SSH options require --preset ssh'
fi
if has_step firewall && has_step ssh; then
  [[ -n $ssh_source ]] || die 'security with ssh requires --ssh-from IPV4'
fi
if [[ -n $ssh_source ]] && ! has_step firewall; then
  die '--ssh-from requires --preset security'
fi
if has_step guest-agent; then
  case $(systemd-detect-virt --vm 2>/dev/null || true) in kvm|qemu) ;; *) die 'The vm preset requires QEMU/KVM';; esac
fi
check_platform
hardware_preflight

read_admin

if [[ $mode == plan || $mode == apply ]]; then
  printf 'Target: %s (%s)\nPresets: %s\nPrimary user: %s (%s)\n' \
    "$(uname -n)" "$(uname -m)" "${selected_presets[*]}" "$admin_user" "$admin_home"
  printf '\nPackage selections (installed database only; no refresh during preview):\n'
  for package in "${packages[@]}"; do
    if version=$(pacman -Q "$package" 2>/dev/null); then
      printf '  present  %s\n' "$version"
    else
      printf '  add      %s\n' "$package"
    fi
  done
  printf '\nActions:\n'
  printf '  - Upgrade/install selected official packages with pacman -Syu --needed.\n'
  printf '  - Create or reuse %s; private home and password-protected sudo.\n' "$admin_user"
  if has_step ssh; then
    if [[ -n $key_file ]]; then
      printf '  - Add public key from %s; retain existing authorized keys.\n' "$key_file"
    else
      printf '  - Retain existing admin authorized_keys.\n'
    fi
    printf '  - Enable SSH on port 22; only %s may log in, using public keys.\n' "$admin_user"
  else
    printf '  - Leave SSH packages, keys, configuration and services unmanaged.\n'
  fi
  if has_step firewall; then
    printf '  - Enable UFW IPv4/IPv6: deny incoming/routed, allow outgoing.\n'
    if has_step ssh; then printf '  - Allow incoming TCP/22 from %s only.\n' "$ssh_source"; fi
  fi
  if has_step guest-agent; then printf '  - Install the QEMU agent; start it if its virtio channel exists.\n'; fi
  if [[ ${preset_seen[hardware-amd]:-} == done ]]; then
    printf '  - Install AMD GPU firmware, Mesa and Vulkan; use the kernel amdgpu driver.\n'
  fi
  if [[ ${preset_seen[hardware-nvidia]:-} == done ]]; then
    printf '  - Install NVIDIA open modules for the installed Arch linux kernel (Turing+ GPUs).\n'
    printf '  - Use Arch package defaults/hooks for NVIDIA; confirm console access before rebooting.\n'
  fi
  if [[ ${preset_seen[hardware-amd]:-} == done || ${preset_seen[hardware-nvidia]:-} == done ]]; then
    printf '  - Reboot after confirmation, then validate GPU rendering; package checks do not test hardware.\n'
  fi
  if has_step desktop; then
    printf '  - Install Hyprland and greetd/tuigreet password login on tty1; enable graphical boot.\n'
    if ! pacman -Q google-chrome >/dev/null 2>&1; then
      printf '  - Download Chrome from Google; verify Google-signed metadata and the package SHA256.\n'
      printf '  - Repackage as a temporary unprivileged user and install with pacman -U.\n'
      printf '  - Install build/verification tools and Chrome dependencies from official Arch repositories.\n'
    fi
    printf '  - Default new desktop profiles to Google Chrome for web links and HTML.\n'
    printf '  - Seed missing desktop files as each user logs in; retain personal configuration.\n'
    printf '  - Use %s as the graphical administrator; no automatic login.\n' "$admin_user"
  fi
  printf '  - Back up managed configuration; arm a 10-minute access rollback.\n'
  printf '  - Lock the root password only after explicit access confirmation.\n'
  printf '  - Leave other users, homes, passwords, and sudo grants untouched.\n'
  if [[ -f $state/accounts ]]; then
    printf '  - Retire the earlier accounts-preset marker on confirmation.\n'
  fi
  printf '\nThe installed disk layout, bootloader, kernel and network manager remain in place.\n'
  printf 'Package upgrades/dependencies are resolved at apply; this preview is not a version lock.\n'
else
  printf 'Operation: %s\nTarget: %s\nPresets: %s\nPrimary user: %s\n' \
    "$mode" "$(uname -n)" "${selected_presets[*]}" "$admin_user"
fi
if [[ $mode == plan ]]; then
  if [[ -d /usr/share/omarchy ]]; then
    printf '\nBLOCKER: this is an Omarchy installation; apply is limited to fresh Arch.\n' >&2
    exit 1
  fi
  if ((EUID == 0)); then
    root_preflight
  else
    printf '\nPrivileged conflict/password checks are deferred to apply (or sudo --plan).\n'
  fi
  printf '\nPreview only: no sudo, package refresh, writes, or service changes were performed.\n'
  exit 0
fi
((EUID == 0)) || die 'Review the preview, then run this operation with sudo or as root'
[[ ! -d /usr/share/omarchy ]] || die 'Apply targets fresh Arch; refusing to reconfigure an Omarchy installation'
[[ ! -L $state ]] || die 'Refusing symlinked Aska state directory'
if [[ $mode == apply ]]; then
  root_preflight
  install -d -m 0700 "$state" "$state/backups"
else
  [[ -d $state ]] || die 'No Aska state exists; run preview and apply first'
fi
exec 9> "$state/lock"
flock -n 9 || die 'Another Aska operation is running'

case $mode in
  confirm) confirm_transaction; exit 0 ;;
  verify)
    verify_setup
    [[ $(passwd -S root | awk '{print $2}') == L ]] || die 'Root password is not locked; complete access confirmation'
    exit 0 ;;
esac
[[ ! -e $state/pending ]] || die 'An apply is pending; confirm it or run --rollback'
root_preflight
pacman -Syu --needed "${packages[@]}"
# Download/verification/packaging can take longer than the access rollback window.
if has_step desktop && ! pacman -Q google-chrome >/dev/null 2>&1; then
  bash "$project_dir/scripts/install-google-chrome.sh"
fi
# Recheck package-dependent conflicts after the transaction, before policy changes.
root_preflight
begin_transaction
for step in "${steps[@]}"; do
  case $step in
    admin) configure_admin ;;
    ssh) configure_ssh ;;
    firewall) configure_firewall ;;
    guest-agent) configure_guest_agent ;;
    desktop) configure_desktop ;;
  esac
done
verify_setup
trap - EXIT
printf '\nApply completed. Backup: %s\n' "$transaction"
if has_step ssh; then
  printf 'Within 10 minutes, test a NEW SSH login as %s and password-protected sudo.\n' "$admin_user"
else
  printf 'Within 10 minutes, test a NEW local password login as %s and password-protected sudo.\n' "$admin_user"
fi
printf 'Then repeat the same preset/admin/source arguments with --confirm BEFORE rebooting.\n'
