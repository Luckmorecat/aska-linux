#!/usr/bin/env bash
# Entry point for a booted Arch installation. Preview is the default.
set -euo pipefail
export LC_ALL=C
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
usage() {
  cat <<'USAGE'
Usage: ./setup.sh [--plan|--apply|--confirm|--verify|--rollback]
                  [--preset base|vm|security|accounts]... [--admin USER]
                  [--ssh-key /path/to/public-key.pub] [--ssh-from IPV4]
                  [--worker-key /path/to/worker.pub] [--hobby-key /path/to/hobby.pub]
       ./setup.sh --list-presets

Default: read-only plan, base preset, admin account named admin.
security, vm, and accounts include base automatically. security requires --ssh-from.
Use root/sudo for apply, confirm, verify, and rollback. Apply retains pacman's
transaction confirmation and prompts interactively if an account needs a password.
After apply: test a NEW admin SSH login and sudo, then repeat the same preset,
admin and SSH-source arguments with --confirm within 10 minutes, before reboot.
No passwords are accepted as command-line options or saved by the runner.
USAGE
}
source "$project_dir/scripts/lib/presets.sh"
source "$project_dir/scripts/lib/bootstrap.sh"
source "$project_dir/scripts/lib/accounts.sh"
source "$project_dir/scripts/lib/transaction.sh"
mode=plan
mode_set=false
admin_user=admin
key_file=
public_key=
ssh_source=
worker_key_file=
hobby_key_file=
declare -A account_keys=()
state=/var/lib/aska
transaction=
declare -a requested_presets=() selected_presets=() packages=() steps=()
declare -A preset_seen=() package_seen=() step_seen=()
while (($#)); do
  case $1 in
    --help|-h) usage; exit 0 ;;
    --list-presets)
      printf 'base      Admin, sudo, key-only SSH, and management packages\nvm        Base plus QEMU guest integration\nsecurity  Base plus UFW; requires an IPv4 SSH source address\naccounts  Base plus private worker/hobby/gamer accounts; worker/hobby SSH\n'
      exit 0 ;;
    --plan|--apply|--confirm|--verify|--rollback)
      [[ $mode_set == false ]] || die 'Select exactly one operation'
      mode=${1#--}; mode_set=true; shift ;;
    --preset|--admin|--ssh-key|--ssh-from|--worker-key|--hobby-key)
      (($# >= 2)) || die "Missing value for $1"
      case $1 in
        --preset) requested_presets+=("$2") ;;
        --admin) admin_user=$2 ;;
        --ssh-key) key_file=$2 ;;
        --ssh-from) ssh_source=$2 ;;
        --worker-key) worker_key_file=$2 ;;
        --hobby-key) hobby_key_file=$2 ;;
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
has_step admin && has_step ssh || die 'Presets must include the base admin and SSH steps'
if has_step firewall; then [[ -n $ssh_source ]] || die 'security requires --ssh-from IPV4'; fi
if has_step guest-agent; then
  case $(systemd-detect-virt --vm 2>/dev/null || true) in kvm|qemu) ;; *) die 'The vm preset requires QEMU/KVM';; esac
fi
if ! has_step accounts; then
  [[ -z $worker_key_file && -z $hobby_key_file ]] || die 'Worker/hobby keys require --preset accounts'
fi
check_platform

read_admin
ssh_users=("$admin_user")
if has_step accounts; then
  read_accounts
  ssh_users+=(worker hobby)
fi

if [[ $mode == plan || $mode == apply ]]; then
  printf 'Target: %s (%s)\nPresets: %s\nAdmin: %s (%s)\n' \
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
  printf '  - Create or reuse %s; private home, public SSH key, password-protected sudo.\n' "$admin_user"
  if [[ -n $key_file ]]; then
    printf '  - Add public key from %s; retain existing authorized keys.\n' "$key_file"
  else
    printf '  - Retain existing admin authorized_keys.\n'
  fi
  printf '  - Enable SSH on port 22; only %s may log in, using public keys.\n' "${ssh_users[*]}"
  if has_step accounts; then
    printf '  - Create/reuse worker, hobby, gamer with individual groups and private 0700 homes.\n'
    printf '  - Set missing local passwords interactively; preserve existing passwords and files.\n'
    printf '  - Add supplied worker/hobby public keys; retain existing keys. Deny gamer SSH.\n'
    printf '  - Require admin-only sudo among regular users; refuse conflicting grants/groups.\n'
  fi
  if has_step firewall; then
    printf '  - Enable UFW IPv4/IPv6: deny incoming/routed, allow outgoing.\n'
    printf '  - Allow incoming TCP/22 from %s only.\n' "$ssh_source"
  fi
  if has_step guest-agent; then printf '  - Install the QEMU agent; start it if its virtio channel exists.\n'; fi
  printf '  - Back up managed configuration; arm a 10-minute access rollback.\n'
  printf '  - Lock the root password only after explicit access confirmation.\n'
  printf '\nThe installed disk layout, bootloader, kernel and network manager remain in place.\n'
  printf 'Package upgrades/dependencies are resolved at apply; this preview is not a version lock.\n'
else
  printf 'Operation: %s\nTarget: %s\nPresets: %s\nAdmin: %s\n' \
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
# Recheck package-dependent conflicts after the transaction, before policy changes.
root_preflight
begin_transaction
for step in admin accounts ssh firewall guest-agent; do
  has_step "$step" || continue
  case $step in
    admin) configure_admin ;;
    accounts) configure_accounts ;;
    ssh) configure_ssh ;;
    firewall) configure_firewall ;;
    guest-agent) configure_guest_agent ;;
  esac
done
verify_setup
trap - EXIT
printf '\nApply completed. Backup: %s\n' "$transaction"
printf 'Within 10 minutes, test a NEW SSH login as %s and password-protected sudo.\n' "$admin_user"
if has_step accounts; then printf 'Also test fresh worker/hobby SSH, denied gamer SSH, home isolation, and denied role sudo.\n'; fi
printf 'Then repeat the same preset/admin/source arguments with --confirm BEFORE rebooting.\n'
