#!/usr/bin/env bash

module_lucid_plan() {
  printf '  - Select Lucid v1.21 (pinned commit and SHA256); package it without running its installer.\n'
  printf '  - Let Lucid own the bar, notifications, launcher, lock and authentication agent.\n'
  printf '  - Keep greetd, audio and portal configuration; seed private Lucid files at first login.\n'
  printf '  - Enable the BlueZ backend, loading Bluetooth support even without an adapter.\n'
  printf '  - Reject competing desktop packages; no automatic removal or desktop migration.\n'
}
module_lucid_preflight() {
  case $1 in
    unprivileged) modules_check_package_conflicts lucid ;;
    privileged)
      module_desktop_shell_preflight lucid
      local status
      status=$(systemctl is-enabled bluetooth.service 2>/dev/null || true)
      [[ $status != masked && $status != masked-runtime ]] || die 'Review masked Bluetooth service before selecting Lucid'
      if [[ ! -f /etc/aska/desktop-shell ]]; then
        [[ ! -e $admin_home/.config/quickshell && ! -L $admin_home/.config/quickshell ]] || die 'Existing Quickshell configuration needs manual review before selecting Lucid'
        [[ ! -e $admin_home/.config/hypr/hyprland.lua && ! -L $admin_home/.config/hypr/hyprland.lua && ! -e $admin_home/.config/hypr/hyprland.conf && ! -L $admin_home/.config/hypr/hyprland.conf ]] || die 'Existing personal Hyprland configuration needs manual review before selecting Lucid'
      fi
      ;;
  esac
}
module_lucid_install() {
  if ! pacman -Q aska-lucid >/dev/null 2>&1; then
    bash "$project_dir/scripts/install-lucid.sh"
  fi
}
module_lucid_backup() {
  module_desktop_shell_backup lucid
  save_service bluetooth
  save_recovery before-service module_lucid_restore_units
}
module_lucid_restore_units() {
  if [[ $2 == greetd ]]; then systemctl daemon-reload; fi
}
module_lucid_configure() {
  install -m 0755 "$project_dir/scripts/session/aska-lucid" /usr/local/bin/aska-lucid
  install -d -m 0755 /etc/modules-load.d
  printf 'bluetooth\n' > /etc/modules-load.d/aska-lucid.conf
  chown root:root /etc/modules-load.d/aska-lucid.conf
  chmod 0644 /etc/modules-load.d/aska-lucid.conf
  install -D -m 0644 "$project_dir/config/systemd/greetd-lucid.conf" \
    /etc/systemd/system/greetd.service.d/50-aska-lucid.conf
  systemctl daemon-reload
  # Without the core module, BlueZ's unit is skipped in VMs with no adapter,
  # leaving upstream bluetoothctl polling processes waiting indefinitely.
  modprobe bluetooth
  systemctl enable --now bluetooth.service
  module_desktop_shell_configure lucid
}
module_lucid_verify() {
  module_desktop_shell_verify lucid
  [[ $(pacman -Q aska-lucid) == 'aska-lucid 1.21-1' ]] || die 'The pinned Lucid package version differs'
  [[ $(cat /usr/share/aska/lucid/ASKA_COMMIT) == d1bcf8a69ddf76e8ed4be6bd4fc351b67ace3e00 ]] || die 'Lucid source revision differs'
  cmp -s "$project_dir/scripts/session/aska-lucid" /usr/local/bin/aska-lucid || die 'Lucid launcher differs'
  [[ ! -L /usr/local/bin/aska-lucid && $(stat -c '%u:%a' /usr/local/bin/aska-lucid) == 0:755 ]] || die 'Lucid launcher permissions differ'
  [[ ! -L /etc/modules-load.d/aska-lucid.conf && $(stat -c '%u:%a' /etc/modules-load.d/aska-lucid.conf) == 0:644 && $(cat /etc/modules-load.d/aska-lucid.conf) == bluetooth ]] || die 'Lucid Bluetooth module configuration differs'
  [[ ! -L /etc/systemd/system/greetd.service.d/50-aska-lucid.conf && $(stat -c '%u:%a' /etc/systemd/system/greetd.service.d/50-aska-lucid.conf) == 0:644 ]] || die 'Lucid login dependency permissions differ'
  cmp -s "$project_dir/config/systemd/greetd-lucid.conf" /etc/systemd/system/greetd.service.d/50-aska-lucid.conf || die 'Lucid login dependency differs'
  systemctl is-enabled bluetooth.service
  systemctl is-active bluetooth.service
  pacman -Qkk aska-lucid
}
