#!/usr/bin/env bash
# Back up only managed system configuration. Password hashes are never copied.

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
  local service=$1 enabled active
  enabled=$(systemctl is-enabled "$service.service" 2>/dev/null || true)
  active=$(systemctl is-active "$service.service" 2>/dev/null || true)
  printf '%s %s %s\n' "$service" "$enabled" "$active" >> "$transaction/services"
}

save_recovery() {
  local phase=$1 handler=$2
  case $phase in before-files|before-service) ;; *) die "Unknown recovery phase: $phase" ;; esac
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
  transaction=$(mktemp -d "$state/backups/apply.XXXXXXXX")
  : > "$transaction/existing"
  : > "$transaction/absent"
  : > "$transaction/services"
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
[[ -f $state/pending && $(cat "$state/pending") == "$transaction" ]] || exit 0
restore_failed=0
run_recovery() {
  local phase=$1 handler
  shift
  [[ -f $transaction/recovery/$phase ]] || return 0
  while IFS= read -r handler; do
    /bin/bash "$transaction/recovery/$handler.sh" "$transaction" "$@" || restore_failed=1
  done < "$transaction/recovery/$phase"
}
run_recovery before-files
while IFS= read -r relative; do
  cp -a "$transaction/files/$relative" "/$relative" || restore_failed=1
done < "$transaction/existing"
while IFS= read -r relative; do rm -f -- "/$relative" || restore_failed=1; done < "$transaction/absent"
while read -r service enabled active; do
  case $enabled in
    enabled) systemctl enable "$service.service" ;;
    enabled-runtime) systemctl enable --runtime "$service.service" ;;
    *) systemctl disable "$service.service" ;;
  esac || restore_failed=1
  run_recovery before-service "$service"
  if [[ $active == active ]]; then
    systemctl restart "$service.service" || restore_failed=1
  else
    systemctl stop "$service.service" || restore_failed=1
  fi
done < "$transaction/services"
if ((restore_failed)); then
  printf 'Restoration incomplete; pending backup retained. Repair the reported errors and rerun --rollback from a console.\n' >&2
  exit 1
fi
rm -f "$state/pending"
logger -t aska 'Restored system configuration after an unconfirmed bootstrap'
ROLLBACK
  chmod 0700 "$transaction/rollback.sh"
  printf '%s\n' "$transaction" > "$state/pending"
  trap 'apply_exit $?' EXIT
  arm_rollback
}

apply_exit() {
  local result=$1
  if ((result != 0)) && [[ -n ${transaction:-} ]]; then
    printf 'Apply failed; restoring managed configuration.\n' >&2
    flock -u 9
    if /bin/bash "$transaction/rollback.sh"; then
      systemctl stop aska-bootstrap-rollback.timer || true
    else
      printf 'Automatic restore incomplete; backup and watchdog retained. Use --rollback from a console after repairing the reported errors.\n' >&2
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
  if [[ ! -f $receipt ]]; then
    systemctl is-active --quiet aska-bootstrap-rollback.timer || die 'Rollback timer expired; rerun apply'
  fi
  verify_setup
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
  rm "$receipt"
  printf 'Access confirmed; rollback cancelled and root password locked.\n'
}
