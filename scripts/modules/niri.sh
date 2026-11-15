#!/usr/bin/env bash

module_niri_plan() {
  printf '  - Select minimal Niri: Kitty, Swaylock, Swayidle and Mate Polkit, without a desktop shell.\n'
}
module_niri_sources() {
  module_config_source_files "$project_dir/config/niri-desktop" \
    niri/aska-shell.kdl swaylock/config swayidle/config \
    systemd/user/aska-niri-idle.service systemd/user/aska-polkit-agent.service
}
module_niri_preflight() {
  local files
  case $1 in
    unprivileged)
      files=$(module_niri_sources) || return 1
      modules_check_package_conflicts niri
      ;;
    privileged) module_desktop_shell_preflight niri ;;
  esac
}
module_niri_backup() { module_desktop_shell_backup niri; }
module_niri_configure() { module_desktop_shell_configure niri; }
module_niri_verify() { module_desktop_shell_verify niri; }
