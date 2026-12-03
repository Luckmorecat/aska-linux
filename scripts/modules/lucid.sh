#!/usr/bin/env bash

module_lucid_plan() {
  local version=
  # A checkout on base Arch can preview the selection before pacman installs Python.
  if command -v python >/dev/null; then
    version=$(python -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$project_dir/packages/lucid/release.json")
  fi
  printf '  - Select Lucid%s (pinned commit and SHA256); package it without running its installer.\n' "${version:+ v$version}"
  printf '  - Let Lucid own the bar, notifications, launcher, lock and authentication agent.\n'
  printf '  - Keep greetd, audio and portal configuration; seed private Lucid files at first login.\n'
  printf '  - Start the shared BlueZ backend even without an adapter for Lucid device queries.\n'
  printf '  - Reject competing desktop packages; no automatic removal or desktop migration.\n'
}
module_lucid_sources() {
  module_config_require_source "$project_dir/scripts/install-lucid.sh"
  module_config_require_source "$project_dir/packages/lucid/PKGBUILD"
  module_config_require_source "$project_dir/packages/lucid/release.json"
  module_config_require_source "$project_dir/config/update/lucid-baselines.json"
  module_config_require_source "$project_dir/scripts/lib/lucid_profile.py"
  module_config_require_source "$project_dir/scripts/lib/lucid_release.py"
  module_config_require_source "$project_dir/scripts/session/aska-lucid"
  module_config_require_source "$project_dir/scripts/session/aska-lucid-before-start"
  module_config_require_source "$project_dir/config/systemd/greetd-lucid.conf"
  module_config_source_files "$project_dir/config/lucid-desktop" \
    hypr/aska-shell.lua lucid/aska-prefs.json matugen/config.toml \
    systemd/user/aska-lucid.service
}
module_lucid_extra_files() {
  printf '%s\n' usr/local/bin/aska-lucid etc/aska/session-before-start \
    etc/modules-load.d/aska-lucid.conf etc/systemd/system/greetd.service.d/50-aska-lucid.conf
}
module_lucid_retained_profile() {
  local config=$admin_home/.config
  [[ ! -L $config && ! -L $config/hypr && ! -L $config/quickshell ]] || die 'Symlinked Lucid profile needs manual review'
  if [[ -e $config/quickshell || -e $config/hypr/hyprland.lua || -L $config/hypr/hyprland.lua || -e $config/hypr/hyprland.conf || -L $config/hypr/hyprland.conf ]]; then
    [[ -f $config/hypr/.aska-profile && ! -L $config/hypr/.aska-profile && $(cat "$config/hypr/.aska-profile") == lucid && -f $config/hypr/hyprland.lua && ! -L $config/hypr/hyprland.lua && ! -e $config/hypr/hyprland.conf && ! -L $config/hypr/hyprland.conf ]] || die 'Existing personal Hyprland configuration needs manual review before selecting Lucid'
    if [[ -e $config/quickshell ]]; then
      local uid
      uid=$(id -u "$admin_user")
      runuser -u "$admin_user" -- env -i HOME="$admin_home" PATH=/usr/bin LC_ALL=C \
        python -I "$project_dir/scripts/lib/lucid_profile.py" inspect \
        --home "$admin_home" --uid "$uid" >/dev/null || die 'Existing Quickshell configuration needs manual review before selecting Lucid'
    fi
  fi
}
module_lucid_preflight() {
  local files
  case $1 in
    unprivileged)
      files=$(module_lucid_sources) || return 1
      modules_check_package_conflicts lucid
      ;;
    privileged)
      module_desktop_shell_preflight lucid
      files=$(module_lucid_extra_files)
      module_config_check_files "$files"
      if [[ ! -f /etc/aska/desktop-shell ]]; then
        module_lucid_retained_profile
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
  local file files
  module_desktop_shell_backup lucid
  files=$(module_lucid_extra_files)
  while IFS= read -r file; do save_file "$file"; done <<< "$files"
  save_recovery before-service module_lucid_restore_units
}
module_lucid_restore_units() {
  if [[ $2 == greetd ]]; then systemctl daemon-reload; fi
}
module_lucid_configure() {
  local files
  files=$(module_lucid_sources) || return 1
  install -m 0755 "$project_dir/scripts/session/aska-lucid" /usr/local/bin/aska-lucid
  install -m 0755 "$project_dir/scripts/session/aska-lucid-before-start" /etc/aska/session-before-start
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
  systemctl start bluetooth.service
  module_desktop_shell_configure lucid
}
module_lucid_verify() {
  module_desktop_shell_verify lucid
  local target version commit
  target=$(python -I "$project_dir/scripts/lib/lucid_release.py" show)
  version=$(python -I -c 'import json,sys; print(json.loads(sys.argv[1])["package_version"])' "$target")
  commit=$(python -I -c 'import json,sys; print(json.loads(sys.argv[1])["commit"])' "$target")
  [[ $(pacman -Q aska-lucid) == "aska-lucid $version" ]] || die 'The pinned Lucid package version differs'
  [[ $(cat /usr/share/aska/lucid/ASKA_COMMIT) == "$commit" ]] || die 'Lucid source revision differs'
  cmp -s "$project_dir/scripts/session/aska-lucid" /usr/local/bin/aska-lucid || die 'Lucid launcher differs'
  [[ ! -L /usr/local/bin/aska-lucid && $(stat -c '%u:%a' /usr/local/bin/aska-lucid) == 0:755 ]] || die 'Lucid launcher permissions differ'
  cmp -s "$project_dir/scripts/session/aska-lucid-before-start" /etc/aska/session-before-start || die 'Lucid session hook differs'
  [[ ! -L /etc/aska/session-before-start && $(stat -c '%u:%a' /etc/aska/session-before-start) == 0:755 ]] || die 'Lucid session hook permissions differ'
  [[ ! -L /etc/modules-load.d/aska-lucid.conf && $(stat -c '%u:%a' /etc/modules-load.d/aska-lucid.conf) == 0:644 && $(cat /etc/modules-load.d/aska-lucid.conf) == bluetooth ]] || die 'Lucid Bluetooth module configuration differs'
  [[ ! -L /etc/systemd/system/greetd.service.d/50-aska-lucid.conf && $(stat -c '%u:%a' /etc/systemd/system/greetd.service.d/50-aska-lucid.conf) == 0:644 ]] || die 'Lucid login dependency permissions differ'
  cmp -s "$project_dir/config/systemd/greetd-lucid.conf" /etc/systemd/system/greetd.service.d/50-aska-lucid.conf || die 'Lucid login dependency differs'
  module_unit_report bluetooth.service active
  pacman -Qkk aska-lucid
}
