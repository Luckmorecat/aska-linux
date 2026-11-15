#!/usr/bin/env bash

module_noctalia_plan() {
  printf '  - Select native Noctalia: bar, launcher, notifications, locking, idle and authentication.\n'
}
module_noctalia_sources() {
  module_config_source_files "$project_dir/config/noctalia-desktop" \
    niri/aska-shell.kdl noctalia/config.toml
}
module_noctalia_preflight() {
  local files
  case $1 in
    unprivileged)
      files=$(module_noctalia_sources) || return 1
      modules_check_package_conflicts noctalia
      ;;
    privileged) module_desktop_shell_preflight noctalia ;;
  esac
}
module_noctalia_backup() { module_desktop_shell_backup noctalia; }
module_noctalia_configure() { module_desktop_shell_configure noctalia; }
module_noctalia_verify() { module_desktop_shell_verify noctalia; }
