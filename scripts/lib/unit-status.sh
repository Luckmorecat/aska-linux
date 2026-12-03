#!/usr/bin/env bash
# Loaded with the module registry for every module that verifies systemd units;
# defines functions only.

# systemctl is-enabled/is-active print one bare word. Name the unit beside it
# so a verification report reads without knowing the order of the checks.
module_unit_report() {
  local unit=$1 query=$2 status
  shift 2
  status=$(systemctl "$@" "is-$query" "$unit") || die "$unit is not $query${status:+ ($status)}"
  printf '%s: %s\n' "$unit" "$status"
}
