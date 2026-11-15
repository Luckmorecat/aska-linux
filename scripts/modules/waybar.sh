#!/usr/bin/env bash

module_waybar_plan() {
  printf '  - Select the compact Waybar desktop: Mako, Fuzzel, Hyprlock and Mate Polkit.\n'
}
module_waybar_sources() {
  module_desktop_source_files "$project_dir/config/waybar-desktop" \
    hypr/aska-shell.lua hypr/hypridle.conf hypr/hyprlock.conf \
    systemd/user/aska-polkit-agent.service waybar/config.jsonc waybar/style.css
}
module_waybar_preflight() {
  local files
  case $1 in
    unprivileged)
      files=$(module_waybar_sources) || return 1
      modules_check_package_conflicts waybar
      ;;
    privileged) module_desktop_shell_preflight waybar ;;
  esac
}
module_waybar_backup() { module_desktop_shell_backup waybar; }
module_waybar_configure() { module_desktop_shell_configure waybar; }
module_waybar_verify() { module_desktop_shell_verify waybar; }
