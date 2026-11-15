#!/usr/bin/env bash
# Shared lifecycle. Feature behavior belongs in selected modules.
source "$project_dir/scripts/lib/presets.sh"
source "$project_dir/scripts/lib/bootstrap.sh"
source "$project_dir/scripts/lib/transaction.sh"

die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
usage() {
  cat <<'USAGE'
Usage: ./setup.sh [--plan|--apply|--confirm|--verify|--rollback]
                  [--preset NAME]... [--user NAME]
                  [--lucid-desktop]
                  [--ssh-key /path/to/public-key.pub] [--ssh-from IPV4]
       ./setup.sh --list-presets

Default: read-only plan, Hyprland/Waybar desktop, one sudo user named admin.
--lucid-desktop selects Lucid instead of the Waybar desktop. Explicit presets
remain opt-in; --preset base alone installs no desktop.
Choose your primary account with --user NAME; --admin is a compatibility alias.
Additional users are created and managed manually, outside this bootstrap.
Optional presets include base automatically. SSH requires --preset ssh.
security + ssh requires --ssh-from; security alone opens no inbound ports.
Use root/sudo for apply, confirm, verify, and rollback. Apply retains pacman's
transaction confirmation and prompts interactively if admin needs a password.
After apply: test a NEW local password login (or SSH when selected) and sudo,
then repeat the same preset,
admin and SSH-source arguments with --confirm within 10 minutes, before reboot.
No passwords are accepted as command-line options or saved by the runner.
USAGE
  printf '\nPresets:\n'
  list_presets
}

setup_main() {
  local preset package version
  mode=plan
  mode_set=false
  admin_user=admin
  user_selected=false
  lucid_desktop=false
  key_file=
  public_key=
  ssh_source=
  state=/var/lib/aska
  transaction=
  declare -ga requested_presets=() selected_presets=() packages=() steps=()
  declare -gA preset_seen=() package_seen=() step_seen=()
  while (($#)); do
    case $1 in
      --help|-h) usage; exit 0 ;;
      --list-presets) list_presets; exit 0 ;;
      --lucid-desktop) lucid_desktop=true; shift ;;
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
  ((${#requested_presets[@]})) || requested_presets=(desktop-hyprland)
  if [[ $lucid_desktop == true ]]; then
    # A desktop selector also works alongside the existing desktop preset.
    for preset in "${!requested_presets[@]}"; do
      if [[ ${requested_presets[$preset]} == desktop-hyprland ]]; then
        requested_presets[$preset]=lucid
      fi
    done
    requested_presets+=(lucid)
  fi
  for preset in "${requested_presets[@]}"; do load_preset "$preset"; done
  has_step admin || die 'Presets must include the base admin step'
  modules_validate_selection
  modules_load_selected
  modules_run preflight options
  check_platform
  modules_run preflight unprivileged
  modules_run preflight account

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
    modules_run plan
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
  modules_run install
  # Recheck package-dependent conflicts after the transaction, before policy changes.
  root_preflight
  begin_transaction
  modules_run configure
  verify_setup
  trap - EXIT
  printf '\nApply completed. Backup: %s\n' "$transaction"
  printf 'Within 10 minutes, test a NEW login as %s (SSH when selected, otherwise local) and password-protected sudo.\n' "$admin_user"
  printf 'Then repeat the same preset/admin/source arguments with --confirm BEFORE rebooting.\n'
}
