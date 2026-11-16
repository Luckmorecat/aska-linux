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
