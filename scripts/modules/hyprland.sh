#!/usr/bin/env bash

module_hyprland_plan() {
  printf '  - Select minimal Hyprland: terminal, audio, portals, Hyprlock, Hypridle and Mate Polkit.\n'
}
module_hyprland_sources() {
  module_desktop_source_files "$project_dir/config/hyprland-desktop" \
    hypr/aska-shell.lua hypr/hypridle.conf hypr/hyprlock.conf \
    systemd/user/aska-polkit-agent.service
}
module_hyprland_preflight() {
  local files
  case $1 in
    unprivileged)
      files=$(module_hyprland_sources) || return 1
      modules_check_package_conflicts hyprland
      ;;
    privileged) module_desktop_shell_preflight hyprland ;;
  esac
}
module_hyprland_backup() { module_desktop_shell_backup hyprland; }
module_hyprland_configure() { module_desktop_shell_configure hyprland; }
module_hyprland_verify() { module_desktop_shell_verify hyprland; }
