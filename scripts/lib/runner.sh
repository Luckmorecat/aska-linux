#!/usr/bin/env bash
# Shared lifecycle. Feature behavior belongs in selected modules.
source "$project_dir/scripts/lib/presets.sh"
source "$project_dir/scripts/lib/bootstrap.sh"
source "$project_dir/scripts/lib/transaction.sh"
source "$project_dir/scripts/lib/plan.sh"

die() {
  if [[ ${plan_active:-false} == true ]]; then plan_fail "$@"; fi
  printf 'Error: %s\n' "$*" >&2; exit 1
}
usage() {
  printf 'Usage: %s [--plan|--apply|--confirm|--verify|--rollback]\n' "${setup_command:-./setup.sh}"
  cat <<USAGE
                  [--preset NAME [NAME...]]... [--user NAME]
                  [--desktop NAME]
                  [--require-confirmation]
                  [--ssh-key /path/to/public-key.pub] [--ssh-from IPV4]
       ${setup_command:-./setup.sh} --list-presets
       ${setup_command:-./setup.sh} --list-desktops
       ${setup_command:-./setup.sh} --plan [--json|--explain] [--check-installed] [selection options]
       ${setup_command:-./setup.sh} --catalog --json

Default: read-only plan, registered default desktop, current user (sudo caller).
After an apply, omit --desktop, --preset and --ssh-from to reuse the saved
selection and user: sudo ${setup_command:-./setup.sh} --verify, --confirm, --plan or --apply.
--desktop selects a registered desktop by name or alias. Explicit presets
remain opt-in; --preset base alone installs no desktop.
--preset accepts one or more names up to the next option and may be repeated.
Choose your primary account with --user NAME; --admin is a compatibility alias.
Without either option, use SUDO_USER when nonempty, otherwise id -un.
Direct root sessions must select a regular account with --user NAME.
Additional users are created and managed manually, outside this bootstrap.
Optional presets include base automatically. SSH requires --preset ssh.
security + ssh requires --ssh-from; security alone opens no inbound ports.
Use root/sudo for apply, confirm, verify, and rollback. Apply retains pacman's
transaction confirmation and prompts interactively if admin needs a password.
Apply finishes after verification; --rollback restores the latest apply even
after completion or reboot, retaining the primary user's sudo access.
Use --require-confirmation with --apply (or --plan) for a 10-minute rollback
timer. Test a NEW login and sudo, then run --confirm before the deadline and
before rebooting; it reuses the pending selection unless one is given.
No passwords are accepted as command-line options or saved by the runner.
--json and --explain report selection data without loading feature modules or
running host/account preflight. --check-installed additionally reads pacman -Q.
--catalog --json exports the registered preset/module/package definitions.
These reports do not resolve versions or prove the target is ready for apply.
USAGE
  printf '\nDesktops:\n'
  list_desktops
  printf '\nPresets:\n'
  list_presets
}

setup_main() {
  local package version argument
  mode=plan
  mode_set=false
  require_confirmation=false
  admin_user=
  user_selected=false
  desktop_choice=
  key_file=
  public_key=
  ssh_source=
  state=/var/lib/aska
  transaction=
  declare -ga requested_presets=() selected_presets=() packages=() steps=()
  declare -gA preset_seen=() package_seen=() step_seen=()
  declare -ga plan_requested=()
  declare -gA plan_installed_versions=()
  plan_active=false
  plan_output=text
  plan_catalog=false
  plan_check_host=false
  plan_selection_check=not_checked
  plan_installed_check=not_checked
  plan_scope=selection
  # Know the output format before parsing errors, regardless of flag order.
  for argument in "$@"; do
    case $argument in
      --json) plan_active=true; plan_output=json; collect_diagnostics=true ;;
      --explain) plan_active=true; collect_diagnostics=true ;;
    esac
  done
  while (($#)); do
    case $1 in
      --help|-h) usage; exit 0 ;;
      --list-presets) list_presets; exit 0 ;;
      --list-desktops) list_desktops; exit 0 ;;
      --json|--explain) shift ;;
      --catalog) plan_catalog=true; shift ;;
      --check-installed) plan_check_host=true; shift ;;
      --require-confirmation)
        [[ $require_confirmation == false ]] || die 'Select --require-confirmation only once'
        require_confirmation=true; shift ;;
      --plan|--apply|--confirm|--verify|--rollback)
        [[ $mode_set == false ]] || die 'Select exactly one operation'
        mode=${1#--}; mode_set=true; shift ;;
      --preset)
        shift
        (($#)) && [[ $1 != -* ]] || die 'Missing value for --preset'
        while (($#)) && [[ $1 != -* ]]; do
          requested_presets+=("$1")
          shift
        done ;;
      --desktop|--user|--admin|--ssh-key|--ssh-from)
        (($# >= 2)) || die "Missing value for $1"
        case $1 in
          --desktop)
            [[ -z $desktop_choice ]] || die 'Select --desktop only once'
            [[ -n $2 ]] || die 'Missing desktop name'
            desktop_choice=$2 ;;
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
  if [[ $require_confirmation == true ]]; then
    [[ ( $mode == plan || $mode == apply ) && $plan_active == false ]] || die '--require-confirmation is only supported with ordinary --plan or --apply'
  fi
  if [[ $plan_active == true ]]; then
    [[ $mode == plan ]] || die '--json and --explain are only supported with --plan'
    [[ $plan_catalog == false || $plan_output == json ]] || die '--catalog requires --json'
    [[ $plan_catalog == false || ( ${#requested_presets[@]} == 0 && -z $desktop_choice && $plan_check_host == false ) ]] || die '--catalog does not accept selection or installed-package options'
    plan_run
    return
  fi
  [[ $plan_catalog == false && $plan_check_host == false ]] || die '--catalog requires --json; --check-installed requires --json or --explain'
  # Recovery does not depend on the currently broken account, key, or preset data.
  if [[ $mode == rollback ]]; then
    ((EUID == 0)) || die 'Run rollback through sudo or a root console'
    check_platform
    [[ ! -e $state/confirming ]] || die 'Completion is unfinished; run --confirm before rollback'
    if [[ -f $state/pending ]]; then
      transaction=$(cat "$state/pending")
    elif [[ -f $state/last-apply ]]; then
      transaction=$(cat "$state/last-apply")
    else
      die 'No pending or completed apply to restore'
    fi
    [[ $transaction == "$state"/backups/apply.* && -f $transaction/rollback.sh ]] || die 'Invalid rollback transaction'
    /bin/bash "$transaction/rollback.sh" --manual
    # A retained transaction may be recovered after reboot, when the transient
    # timer no longer exists. The restored transaction no longer needs a watchdog.
    systemctl stop aska-bootstrap-rollback.timer 2>/dev/null || true
    printf 'Previous managed configuration restored.\n'
    exit 0
  fi
  # With no selection options, repeat what the unfinished or latest completed
  # apply recorded. Any explicit selection is used exactly as given instead.
  if [[ ${#requested_presets[@]} == 0 && -z $desktop_choice && -z $ssh_source ]]; then
    load_saved_selection
    if [[ -n $saved_selection_source ]]; then
      [[ $user_selected == false || $admin_user == "$saved_admin" ]] ||
        die "--user $admin_user differs from the saved primary user $saved_admin"
      admin_user=$saved_admin
      user_selected=true
      ssh_source=$saved_ssh_source
      requested_presets=("${saved_presets[@]}")
      printf 'Using the saved selection from the %s: user %s; presets %s%s\n' \
        "$saved_selection_source" "$admin_user" "${saved_presets[*]}" "${ssh_source:+; SSH source $ssh_source}"
    fi
  fi
  if [[ $user_selected == false ]]; then
    admin_user=${SUDO_USER:-$(id -un)}
  fi
  resolve_presets "$desktop_choice"
  has_step admin || die 'Presets must include the base admin step'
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
    printf '  - Back up managed configuration; retain the latest apply for manual rollback.\n'
    if [[ $require_confirmation == true ]]; then
      printf '  - Arm a 10-minute rollback; lock the root password after --confirm.\n'
    else
      printf '  - Finish after verification and lock the root password; no confirmation timer.\n'
    fi
    printf '  - Leave other users, homes, passwords, and sudo grants untouched.\n'
    if [[ -f $state/accounts ]]; then
      printf '  - Retire the earlier accounts-preset marker on completion.\n'
    fi
    if has_step hibernate && has_step apparmor; then
      printf '\nThe disk layout, kernel and network manager remain in place; hibernate and apparmor may add kernel parameters to boot entries.\n'
    elif has_step apparmor; then
      printf '\nThe disk layout, kernel and network manager remain in place; apparmor may add an lsm= parameter to boot entries.\n'
    elif has_step hibernate; then
      printf '\nThe disk layout, kernel and network manager remain in place; hibernate may add resume parameters to boot entries.\n'
    else
      printf '\nThe installed disk layout, bootloader, kernel and network manager remain in place.\n'
    fi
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
      [[ ! -e $state/pending && ! -e $state/confirming ]] || die 'Setup is unfinished; complete or roll back the pending apply'
      [[ $(passwd -S root | awk '{print $2}') == L ]] || die 'Root password is not locked; complete setup first'
      exit 0 ;;
  esac
  [[ ! -e $state/confirming ]] || die 'Confirmation is unfinished; run --confirm before applying again'
  [[ ! -e $state/pending ]] || die 'An apply is pending; finish it with --confirm or run --rollback'
  root_preflight
  pacman -Syu --needed "${packages[@]}"
  # Download/verification/packaging can take longer than the access rollback window.
  modules_run install
  # Recheck package-dependent conflicts after the transaction, before policy changes.
  root_preflight
  begin_transaction
  modules_run configure
  verify_setup
  # Still inside the transaction: a login service that cannot start rolls back.
  modules_run activate
  if [[ $require_confirmation == false ]]; then
    finish_transaction
  fi
  trap - EXIT
  printf '\nApply completed. Backup: %s\n' "$transaction"
  if [[ $require_confirmation == true ]]; then
    printf 'Within 10 minutes, test a NEW login as %s (SSH when selected, otherwise local) and password-protected sudo.\n' "$admin_user"
    printf 'Then run %s --confirm through sudo BEFORE rebooting; it reuses this selection.\n' "${setup_command:-./setup.sh}"
  else
    printf 'Installation complete. No confirmation is needed. Use --rollback to restore the previous managed configuration.\n'
  fi
}
