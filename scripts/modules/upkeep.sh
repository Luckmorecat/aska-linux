#!/usr/bin/env bash
# Routine upkeep for any Arch machine. Leaves pacman.conf, microcode, the
# initramfs and the boot loader unchanged.

# Time daemons register here so timedatectl can manage them; systemd's own
# entry is systemd-timesync.
module_upkeep_ntp_dirs='/usr/lib/systemd/ntp-units.d /etc/systemd/ntp-units.d'
# Places where journald reads SystemMaxUse, other than Aska's drop-in.
module_upkeep_journal_sources='/etc/systemd/journald.conf /etc/systemd/journald.conf.d /run/systemd/journald.conf.d /usr/lib/systemd/journald.conf.d'

# Print the first other time daemon that is installed or running, if any.
# Enabling systemd-timesyncd beside one would stop it through Conflicts=.
module_upkeep_time_daemon() {
  local name directory list
  for name in chrony ntp openntpd ntpd-rs ntpsec; do
    if pacman -Q "$name" >/dev/null 2>&1; then printf '%s\n' "$name"; return 0; fi
  done
  for name in chronyd ntpd openntpd ntpd-rs; do
    if systemctl is-active --quiet "$name.service"; then printf '%s\n' "$name"; return 0; fi
  done
  for directory in $module_upkeep_ntp_dirs; do
    for list in "$directory"/*.list; do
      [[ -f $list && $list != *systemd-timesync* ]] || continue
      name=${list##*/}
      printf '%s\n' "${name%.list}"
      return 0
    done
  done
  return 0
}

# Print the first other file that already sets a journal size cap, if any.
# Aska's drop-in would silently override it, and a lower cap deletes logs.
module_upkeep_journal_other() {
  local source file
  for source in $module_upkeep_journal_sources; do
    for file in "$source" "$source"/*.conf; do
      [[ -f $file && ${file##*/} != 50-aska-upkeep.conf ]] || continue
      if grep -Eqs '^[[:space:]]*SystemMaxUse[[:space:]]*=' "$file"; then printf '%s\n' "$file"; return 0; fi
    done
  done
  return 0
}

# Units this module enables, in rollback order. Disabling the oomd service also
# disables its socket (Also=), so the socket's own state is restored after it.
module_upkeep_units() {
  local other
  other=$(module_upkeep_time_daemon)
  printf '%s\n' fstrim.timer paccache.timer systemd-oomd.service systemd-oomd.socket
  if [[ -z $other ]]; then printf 'systemd-timesyncd.service\n'; fi
}

module_upkeep_plan() {
  local other journal
  other=$(module_upkeep_time_daemon)
  journal=$(module_upkeep_journal_other)
  printf '  - Enable weekly SSD trim (fstrim.timer) and package cache cleanup (paccache.timer).\n'
  if [[ -n $other ]]; then
    printf '  - Leave clock sync to %s; do not enable systemd-timesyncd.\n' "$other"
  else
    printf '  - Enable systemd-timesyncd for clock sync.\n'
  fi
  printf '  - Enable systemd-oomd; it acts only on units given an OOM policy and works best with swap.\n'
  if [[ -n $journal ]]; then
    printf '  - Leave the journal size to the existing SystemMaxUse in %s.\n' "$journal"
  else
    printf '  - Cap the system journal at 200 MB from the next boot; journald is not restarted.\n'
  fi
}

module_upkeep_check_journal() {
  local file=/etc/systemd/journald.conf.d/50-aska-upkeep.conf
  [[ ! -L /etc/systemd/journald.conf.d && ! -L $file ]] || die 'Refusing symlinked journald configuration'
  if [[ -e $file ]]; then
    cmp -s "$project_dir/config/systemd/journald-upkeep.conf" "$file" ||
      die "Existing $file differs from the upkeep journal cap; review or remove it before applying"
  fi
}

module_upkeep_preflight() {
  [[ $1 == privileged ]] || return 0
  local units unit status
  # paccache.timer is not installed yet on the first check; it is rechecked
  # after the package transaction.
  units=$(module_upkeep_units)
  for unit in $units; do
    status=$(systemctl is-enabled "$unit" 2>/dev/null || true)
    [[ $status != masked && $status != masked-runtime ]] || die "Review masked $unit before enabling upkeep"
  done
  module_upkeep_check_journal
}

module_upkeep_backup() {
  local units unit
  units=$(module_upkeep_units)
  save_file etc/systemd/journald.conf.d/50-aska-upkeep.conf
  # The configuration of these units is unchanged, so rollback only starts
  # units that were active and never restarts them.
  for unit in $units; do save_unit "$unit" start; done
}

module_upkeep_configure() {
  local units journal
  units=$(module_upkeep_units)
  journal=$(module_upkeep_journal_other)
  if [[ -z $journal ]]; then
    install -d -m 0755 /etc/systemd/journald.conf.d
    install -m 0644 "$project_dir/config/systemd/journald-upkeep.conf" /etc/systemd/journald.conf.d/50-aska-upkeep.conf
  fi
  # shellcheck disable=SC2086
  systemctl enable --now $units
}

module_upkeep_verify() {
  local units unit enabled other journal file=/etc/systemd/journald.conf.d/50-aska-upkeep.conf
  units=$(module_upkeep_units)
  for unit in $units; do
    enabled=$(systemctl is-enabled "$unit") && [[ $enabled == enabled ]] ||
      die "$unit must be persistently enabled"
    if [[ $unit == systemd-oomd.* && ! ( -e /proc/pressure/cpu && -e /proc/pressure/io && -e /proc/pressure/memory ) ]]; then
      # systemd-oomd's start conditions require pressure stall information.
      if systemctl is-failed --quiet "$unit"; then die "$unit failed"; fi
      printf '%s is enabled but inactive: this kernel has no pressure stall information.\n' "$unit"
      continue
    fi
    systemctl is-active --quiet "$unit" || die "$unit is not active"
  done
  other=$(module_upkeep_time_daemon)
  if [[ -n $other ]]; then printf 'Clock sync is left to %s.\n' "$other"; fi
  journal=$(module_upkeep_journal_other)
  if [[ -n $journal ]]; then
    printf 'Journal size is left to SystemMaxUse in %s.\n' "$journal"
    return 0
  fi
  [[ ! -L $file && -f $file && $(stat -c '%u:%a' "$file") == 0:644 ]] ||
    die 'Journal size cap ownership or permissions differ'
  cmp -s "$project_dir/config/systemd/journald-upkeep.conf" "$file" || die 'Journal size cap differs'
}
