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
  local service relative enabled active
  transaction=$(mktemp -d "$state/backups/apply.XXXXXXXX")
  : > "$transaction/existing"
  : > "$transaction/absent"
  : > "$transaction/services"
  save_file "etc/sudoers.d/10-$admin_user"
  if has_step ssh; then
    for relative in etc/ssh/sshd_config etc/ssh/sshd_config.d/00-aska-base.conf; do
      save_file "$relative"
    done
    for service in sshd; do
      enabled=$(systemctl is-enabled "$service.service" 2>/dev/null || true)
      active=$(systemctl is-active "$service.service" 2>/dev/null || true)
      printf '%s %s %s\n' "$service" "$enabled" "$active" >> "$transaction/services"
    done
  fi
  if has_step firewall; then
    for relative in etc/default/ufw etc/ufw/ufw.conf etc/ufw/user.rules etc/ufw/user6.rules; do
      save_file "$relative"
    done
    enabled=$(systemctl is-enabled ufw.service 2>/dev/null || true)
    active=$(systemctl is-active ufw.service 2>/dev/null || true)
    printf 'ufw %s %s\n' "$enabled" "$active" >> "$transaction/services"
  fi
  if has_step desktop; then backup_desktop; fi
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
if [[ -f $transaction/default-target ]]; then
  systemctl stop greetd.service || restore_failed=1
  systemctl set-default "$(cat "$transaction/default-target")" || restore_failed=1
fi
if grep -q '^ufw ' "$transaction/services"; then
  # A broken firewall must not prevent restoration of SSH and sudo access.
  ufw --force disable || restore_failed=1
  systemctl stop ufw.service || restore_failed=1
fi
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
  if [[ $service == ufw ]] && grep -qx 'ENABLED=yes' /etc/ufw/ufw.conf; then
    ufw --force enable || restore_failed=1
  fi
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
  [[ -f $state/pending ]] || die 'No pending bootstrap to confirm'
  transaction=$(cat "$state/pending")
  [[ $transaction == "$state"/backups/apply.* && -d $transaction ]] || die 'Invalid pending transaction'
  [[ $(cat "$transaction/admin") == "$admin_user" ]] || die 'Admin does not match pending setup'
  [[ $(cat "$transaction/ssh-source") == "$ssh_source" ]] || die 'SSH source does not match pending setup'
  [[ $(printf '%s\n' "${selected_presets[@]}" | sort) == "$(sort "$transaction/presets")" ]] || die 'Presets do not match pending setup'
  systemctl is-active --quiet aska-bootstrap-rollback.timer || die 'Rollback timer expired; rerun apply'
  verify_setup
  # The root-only state lock serializes confirmation with the timer's rollback.
  passwd -l root
  cp "$transaction/admin" "$state/admin"
  if has_step firewall; then cp "$transaction/ssh-source" "$state/ssh-source"; fi
  cp "$transaction/presets" "$state/presets"
  # Retire metadata from the removed fixed-role preset only after new access
  # is confirmed. Rollback before confirmation retains the previous metadata.
  rm -f "$state/accounts"
  rm "$state/pending"
  systemctl stop aska-bootstrap-rollback.timer
  printf 'Access confirmed; rollback cancelled and root password locked.\n'
}
