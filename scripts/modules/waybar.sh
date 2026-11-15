#!/usr/bin/env bash

module_waybar_plan() {
  printf '  - Select the compact Waybar desktop: Mako, Fuzzel, Hyprlock and Mate Polkit.\n'
}
module_waybar_preflight() {
  case $1 in
    unprivileged) modules_check_package_conflicts waybar ;;
    privileged) module_desktop_shell_preflight waybar ;;
  esac
}
module_waybar_backup() { module_desktop_shell_backup waybar; }
module_waybar_configure() { module_desktop_shell_configure waybar; }
module_waybar_verify() { module_desktop_shell_verify waybar; }
