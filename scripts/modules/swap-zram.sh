#!/usr/bin/env bash
source "$project_dir/scripts/lib/config-files.sh"

# Installed path, then source name under config/swap-zram.
module_swap_zram_managed() {
  printf '%s %s\n' \
    etc/systemd/zram-generator.conf zram-generator.conf \
    etc/sysctl.d/99-aska-zram.conf zram-sysctl.conf \
    etc/tmpfiles.d/aska-zswap.conf zswap-tmpfiles.conf
}

module_swap_zram_sources() {
  module_config_source_files "$project_dir/config/swap-zram" \
    zram-generator.conf zram-sysctl.conf zswap-tmpfiles.conf
}

module_swap_zram_plan() {
  printf '  - Swap on zram: compressed RAM swap of half the RAM (at most 8 GiB), priority 100.\n'
  printf '  - Tune swappiness for zram and turn zswap off; disk swap stays as overflow.\n'
}

module_swap_zram_configured() {
  cmp -s "$project_dir/config/swap-zram/zram-generator.conf" /etc/systemd/zram-generator.conf
}

module_swap_zram_preflight() {
  local files installed source
  case $1 in
    unprivileged) files=$(module_swap_zram_sources) || return 1 ;;
    privileged)
      files=$(module_swap_zram_sources) || return 1
      module_config_check_files "$(module_swap_zram_managed | cut -d' ' -f1)"
      while read -r installed source; do
        [[ ! -e /$installed ]] || cmp -s "$project_dir/config/swap-zram/$source" "/$installed" ||
          die "Existing /$installed needs review before swap-zram; Aska does not merge zram or sysctl settings"
      done < <(module_swap_zram_managed)
      if [[ -d /etc/systemd/zram-generator.conf.d ]] &&
        find /etc/systemd/zram-generator.conf.d -mindepth 1 -print -quit | grep -q .; then
        die 'Existing /etc/systemd/zram-generator.conf.d needs review before swap-zram'
      fi
      if ! module_swap_zram_configured && awk '$1 ~ /^\/dev\/zram/ { found = 1 } END { exit !found }' /proc/swaps; then
        die 'A zram swap device is already active outside Aska; review it before swap-zram'
      fi
      ;;
  esac
}

module_swap_zram_backup() {
  local installed source key
  while read -r installed source; do save_file "$installed"; done < <(module_swap_zram_managed)
  if module_swap_zram_configured; then
    printf 'present\n' > "$transaction/swap-zram-prior"
  else
    printf 'absent\n' > "$transaction/swap-zram-prior"
  fi
  # Runtime values are restored on rollback; files only take effect at boot.
  for key in vm.swappiness vm.watermark_boost_factor vm.watermark_scale_factor vm.page-cluster; do
    printf '%s=%s\n' "$key" "$(sysctl -n "$key")"
  done > "$transaction/swap-zram-sysctl"
  if [[ -r /sys/module/zswap/parameters/enabled ]]; then
    cat /sys/module/zswap/parameters/enabled > "$transaction/swap-zram-zswap"
  fi
  save_recovery before-files module_swap_zram_restore_device
  save_recovery after-files module_swap_zram_restore_runtime
}

# Recovery handlers are captured standalone: arguments and installed commands only.
module_swap_zram_restore_device() {
  local transaction=$1 used available
  [[ $(cat "$transaction/swap-zram-prior") == absent ]] || return 0
  if awk '$1 == "/dev/zram0" { found = 1 } END { exit !found }' /proc/swaps; then
    used=$(awk '$1 == "/dev/zram0" { print $4 }' /proc/swaps)
    available=$(awk '$1 == "MemAvailable:" { print $2 }' /proc/meminfo)
    if ((used > available)); then
      printf 'zram holds %s KiB of swapped pages but only %s KiB of RAM is available; free memory, then rerun rollback.\n' "$used" "$available" >&2
      return 1
    fi
    systemctl stop dev-zram0.swap || return 1
  fi
  systemctl stop systemd-zram-setup@zram0.service
}

module_swap_zram_restore_runtime() {
  local transaction=$1 failed=0 line
  systemctl daemon-reload || failed=1
  while IFS= read -r line; do
    sysctl -q -w "$line" || failed=1
  done < "$transaction/swap-zram-sysctl"
  if [[ -f $transaction/swap-zram-zswap && -w /sys/module/zswap/parameters/enabled ]]; then
    cat "$transaction/swap-zram-zswap" > /sys/module/zswap/parameters/enabled || failed=1
  fi
  return "$failed"
}

module_swap_zram_configure() {
  local files installed source
  files=$(module_swap_zram_sources) || return 1
  while read -r installed source; do
    install -D -m 0644 "$project_dir/config/swap-zram/$source" "/$installed"
  done < <(module_swap_zram_managed)
  systemctl daemon-reload
  # The generator's setup service only formats the device; the swap unit
  # activates it.
  systemctl start dev-zram0.swap
  sysctl -q -p /etc/sysctl.d/99-aska-zram.conf
  systemd-tmpfiles --create /etc/tmpfiles.d/aska-zswap.conf
}

module_swap_zram_verify() {
  local files installed source priority
  files=$(module_swap_zram_sources) || return 1
  while read -r installed source; do
    cmp -s "$project_dir/config/swap-zram/$source" "/$installed" || die "swap-zram configuration differs: /$installed"
    [[ ! -L /$installed && $(stat -c '%u:%a' "/$installed") == 0:644 ]] ||
      die "swap-zram file ownership or permissions differ: /$installed"
  done < <(module_swap_zram_managed)
  priority=$(awk '$1 == "/dev/zram0" { print $5 }' /proc/swaps)
  [[ $priority == 100 ]] || die 'zram swap is not active at priority 100'
  [[ $(sysctl -n vm.swappiness) == 180 ]] || die 'vm.swappiness is not tuned for zram'
  if [[ -r /sys/module/zswap/parameters/enabled ]]; then
    [[ $(cat /sys/module/zswap/parameters/enabled) == N ]] || die 'zswap is still enabled in front of zram'
  fi
}
