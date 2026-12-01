#!/usr/bin/env bash
# Back up only managed system configuration. Password hashes are never copied.

# Reuse the selection recorded by an unfinished apply, otherwise by the latest
# completed one. Only root can read this state. Sets saved_selection_source and
# the saved_* values, or leaves saved_selection_source empty when none exists.
load_saved_selection() {
  local directory=$state record name
  saved_selection_source=
  saved_admin=
  saved_ssh_source=
  saved_presets=()
  [[ -d $state && ! -L $state ]] || return 0
  [[ -r $state && -x $state ]] ||
    die 'A saved setup exists but only root can read it; rerun with sudo, or select --desktop/--preset explicitly'
  saved_selection_source='latest completed apply'
  for record in confirming pending; do
    [[ -f $state/$record ]] || continue
    directory=$(cat "$state/$record")
    [[ $directory == "$state"/backups/apply.* && -d $directory && ! -L $directory ]] || die 'Invalid pending transaction'
    saved_selection_source='unfinished apply'
    break
  done
  if [[ ! -f $directory/admin || ! -f $directory/presets ]]; then
    saved_selection_source=
    return 0
  fi
  for name in admin presets ssh-source; do
    [[ ! -L $directory/$name ]] || die "Refusing symlinked saved selection: $name"
  done
  read -r saved_admin < "$directory/admin" || true
  mapfile -t saved_presets < "$directory/presets"
  if [[ -f $directory/ssh-source ]]; then read -r saved_ssh_source < "$directory/ssh-source" || true; fi
  [[ $saved_admin =~ ^[a-z_][a-z0-9_-]{0,30}$ ]] || die 'Saved primary user is invalid; pass the selection explicitly'
  ((${#saved_presets[@]})) || die 'Saved preset list is empty; pass the selection explicitly'
  for name in "${saved_presets[@]}"; do
    [[ $name =~ ^[a-z][a-z0-9-]*$ ]] || die 'Saved preset list is invalid; pass the selection explicitly'
  done
}

save_file() {
  local relative=$1
  [[ ! -L /$relative ]] || die "Refusing managed symlink: /$relative"
  if [[ -e /$relative ]]; then
    [[ -f /$relative ]] || die "Expected regular file: /$relative"
    mkdir -p "$transaction/files/$(dirname "$relative")"
    cp -a "/$relative" "$transaction/files/$relative"
    printf '%s\n' "$relative" >> "$transaction/existing"
  else
    printf '%s\n' "$relative" >> "$transaction/absent"
  fi
}

save_service() {
  save_unit "$1.service"
}

# With unchanged daemon configuration, callers can use 'start' to restore
# activity without restarting an already running unit or its dependants.
save_unit() {
  local unit=$1 properties key value loaded= enabled= active=
  # Rollback rebuilds the unit name from these suffixes only.
  case $unit in
    *.service|*.socket|*.timer) ;;
    *) die "Cannot back up $unit: rollback restores only service, socket and timer units" ;;
  esac
  properties=$(systemctl show --property=LoadState,UnitFileState,ActiveState "$unit") ||
    die "Cannot read systemd state for $unit; aborting before configuration"
  while IFS='=' read -r key value; do
    case $key in
      LoadState) loaded=$value ;;
      UnitFileState) enabled=$value ;;
      ActiveState) active=$value ;;
    esac
  done <<< "$properties"
  [[ $loaded == loaded ]] || die "Cannot back up $unit with load state '$loaded'"
  case $enabled in
    enabled|enabled-runtime|disabled|indirect|static) ;;
    *) die "Cannot restore enablement '$enabled' for $unit; review before applying" ;;
  esac
  case $active in
    active|inactive) ;;
    *) die "Cannot restore activity '$active' for $unit; review before applying" ;;
  esac
  printf '%s %s %s%s\n' "${unit%.service}" "$enabled" "$active" "${2:+ $2}" >> "$transaction/services"
}

save_recovery() {
  local phase=$1 handler=$2
  case $phase in before-files|after-files|before-service) ;; *) die "Unknown recovery phase: $phase" ;; esac
  [[ $handler =~ ^module_[a-z0-9_]+$ ]] && declare -F "$handler" >/dev/null || die "Invalid recovery handler: $handler"
  mkdir -p "$transaction/recovery"
  {
    printf '#!/usr/bin/env bash\nset -euo pipefail\n'
    declare -f "$handler"
    printf '%s "$@"\n' "$handler"
  } > "$transaction/recovery/$handler.sh"
  chmod 0700 "$transaction/recovery/$handler.sh"
  printf '%s\n' "$handler" >> "$transaction/recovery/$phase"
}

arm_rollback() {
  local boot_seconds deadline
  # Perl is already required by Git. Use the same clock as systemd's timer;
  # /proc/uptime includes suspended time and can produce a later deadline.
  boot_seconds=$(perl -MTime::HiRes=clock_gettime,CLOCK_MONOTONIC \
    -e 'print int(clock_gettime(CLOCK_MONOTONIC))')
  deadline=$((boot_seconds + 600))
  # OnActiveSec can be recalculated when transient units are reloaded. Anchor
  # the deadline to boot so unrelated systemctl operations cannot postpone it.
  systemd-run --collect --unit=aska-bootstrap-rollback --on-boot="${deadline}s" \
    --timer-property=AccuracySec=1s /bin/bash "$transaction/rollback.sh"
}

begin_transaction() {
  local module file
  local -A state_files=([admin]=1 [presets]=1 [accounts]=1)
  transaction=$(mktemp -d "$state/backups/apply.XXXXXXXX")
  : > "$transaction/existing"
  : > "$transaction/absent"
  : > "$transaction/services"
  printf '2\n' > "$transaction/rollback-version"
  if [[ ${require_confirmation:-false} == true ]]; then
    printf 'timed\n' > "$transaction/confirmation-mode"
  else
    printf 'automatic\n' > "$transaction/confirmation-mode"
  fi
  for module in "${steps[@]}"; do
    for file in ${module_state_files[$module]:-}; do state_files[$file]=1; done
  done
  for file in "${!state_files[@]}"; do save_file "${state#/}/$file"; done
  modules_run backup
  printf '%s\n' "$admin_user" > "$transaction/admin"
  printf '%s\n' "$ssh_source" > "$transaction/ssh-source"
  printf '%s\n' "${selected_presets[@]}" > "$transaction/presets"
  cat > "$transaction/rollback.sh" <<'ROLLBACK'
#!/usr/bin/env bash
set -euo pipefail
state=/var/lib/aska
transaction=$(cd -- "$(dirname -- "$0")" && pwd)
exec 9> "$state/lock"
flock 9
restore_mode=pending
if [[ -f $state/pending && $(cat "$state/pending") == "$transaction" && ! -e $state/confirming ]]; then
  :
elif [[ ${1:-} == --manual && ! -e $state/pending && ! -e $state/confirming &&
        -f $state/last-apply && $(cat "$state/last-apply") == "$transaction" ]]; then
  restore_mode=completed
elif [[ ${1:-} == --manual ]]; then
  printf 'This backup is not the current rollback target; finish any interrupted completion first.\n' >&2
  exit 1
else
  exit 0
fi
restore_failed=0
run_recovery() {
  local phase=$1 handler
  shift
  [[ -f $transaction/recovery/$phase ]] || return 0
  while IFS= read -r handler; do
    /bin/bash "$transaction/recovery/$handler.sh" "$transaction" "$@" || restore_failed=1
  done < "$transaction/recovery/$phase"
}
retain_file() {
  [[ $restore_mode == completed && -f $transaction/retain-on-rollback ]] &&
    grep -Fxq -- "$1" "$transaction/retain-on-rollback"
}
run_recovery before-files
while IFS= read -r relative; do
  if retain_file "$relative"; then continue; fi
  cp -a "$transaction/files/$relative" "/$relative" || restore_failed=1
done < "$transaction/existing"
while IFS= read -r relative; do
  if retain_file "$relative"; then continue; fi
  rm -f -- "/$relative" || restore_failed=1
done < "$transaction/absent"
run_recovery after-files "$restore_mode" "$state"
while read -r service enabled active action; do
  unit=$service
  [[ $unit == *.socket || $unit == *.timer ]] || unit+=.service
  action=${action:-restart}
  if [[ ( $active != active && $active != inactive ) || ( $action != restart && $action != start ) ]]; then
    printf 'Invalid saved activity for %s; skipping unit restoration.\n' "$unit" >&2
    restore_failed=1
    continue
  fi
  case $enabled in
    enabled) systemctl enable "$unit" ;;
    enabled-runtime)
      # A runtime link cannot override the persistent link created by apply.
      systemctl disable "$unit" && systemctl enable --runtime "$unit" ;;
    disabled|indirect|static) systemctl disable "$unit" ;;
    *)
      printf 'Invalid saved enablement for %s; skipping unit restoration.\n' "$unit" >&2
      restore_failed=1
      continue ;;
  esac || restore_failed=1
  run_recovery before-service "$service"
  if [[ $active == active ]]; then
    systemctl "$action" "$unit" || restore_failed=1
  else
    systemctl stop "$unit" || restore_failed=1
  fi
done < "$transaction/services"
if ((restore_failed)); then
  printf 'Restoration incomplete; rollback backup retained. Repair the reported errors and rerun --rollback from a console.\n' >&2
  exit 1
fi
if [[ $restore_mode == completed ]]; then
  rm -f "$state/last-apply"
else
  rm -f "$state/pending"
fi
logger -t aska 'Restored previous managed system configuration'
ROLLBACK
  chmod 0700 "$transaction/rollback.sh"
  printf '%s\n' "$transaction" > "$state/pending"
  trap 'apply_exit $?' EXIT
  if [[ ${require_confirmation:-false} == true ]]; then arm_rollback; fi
}

apply_exit() {
  local result=$1
  if ((result != 0)) && [[ -n ${transaction:-} ]]; then
    if [[ -f ${state:-/var/lib/aska}/confirming && $(cat "${state:-/var/lib/aska}/confirming") == "$transaction" ]]; then
      printf 'Completion interrupted; administrator access retained. Run --confirm to finish.\n' >&2
      return
    fi
    printf 'Apply failed; restoring managed configuration.\n' >&2
    flock -u 9
    if /bin/bash "$transaction/rollback.sh"; then
      systemctl stop aska-bootstrap-rollback.timer || true
    else
      printf 'Automatic restore incomplete; rollback backup and any active watchdog retained. Use --rollback from a console after repairing the reported errors.\n' >&2
    fi
  fi
}

confirm_transaction() {
  local receipt=$state/confirming file
  if [[ -f $receipt ]]; then
    [[ ! -e $state/pending ]] || die 'Conflicting confirmation and pending records; review the saved transaction'
    transaction=$(cat "$receipt")
  else
    [[ -f $state/pending ]] || die 'No pending bootstrap to confirm'
    transaction=$(cat "$state/pending")
  fi
  [[ $transaction == "$state"/backups/apply.* && -d $transaction ]] || die 'Invalid pending transaction'
  [[ $(cat "$transaction/admin") == "$admin_user" ]] || die 'Admin does not match pending setup'
  [[ $(cat "$transaction/ssh-source") == "$ssh_source" ]] || die 'SSH source does not match pending setup'
  [[ $(printf '%s\n' "${selected_presets[@]}" | sort) == "$(sort "$transaction/presets")" ]] || die 'Presets do not match pending setup'
  if [[ ! -f $receipt && ( ! -f $transaction/confirmation-mode || $(cat "$transaction/confirmation-mode") == timed ) ]]; then
    systemctl is-active --quiet aska-bootstrap-rollback.timer || die 'Rollback timer expired; rerun apply'
  fi
  verify_setup
  finish_transaction
}

# Called only after verification, with the state lock held. Both normal apply
# and optional access confirmation use this resumable completion boundary.
finish_transaction() {
  local receipt=$state/confirming file
  if [[ ! -f $receipt ]]; then
    # Prepare every metadata write while rollback remains authorized and root's
    # password is unchanged. Old backups already contain these feature inputs.
    mkdir -p "$transaction/confirmation"
    cp "$transaction/admin" "$transaction/confirmation/admin"
    modules_confirm_state "$transaction/confirmation"
    cp "$transaction/presets" "$transaction/confirmation/presets"
    # Same-directory rename is the commit boundary. The state lock serializes
    # it with even historical rollback scripts, which require matching pending.
    # Never recreate pending after this point: root may already have been locked
    # by an interrupted attempt. The receipt permits safe completion on retry.
    mv -T -- "$state/pending" "$receipt"
  fi
  for file in "$transaction/confirmation/"*; do
    cp "$file" "$state/${file##*/}"
  done
  # Retire metadata from the removed fixed-role preset only after new access
  # is confirmed. Rollback before confirmation retains the previous metadata.
  rm -f "$state/accounts"
  # A retry may run after reboot or transient-unit collection. Only an active
  # watchdog needs stopping; its genuine stop failure still leaves the receipt.
  if systemctl is-active --quiet aska-bootstrap-rollback.timer; then
    systemctl stop aska-bootstrap-rollback.timer
  fi
  passwd -l root
  if [[ -f $transaction/rollback-version ]]; then
    printf '%s\n' "$transaction" > "$state/last-apply.new"
    mv -T -- "$state/last-apply.new" "$state/last-apply"
  fi
  rm "$receipt"
  printf 'Setup finalized; root password locked.\n'
}
