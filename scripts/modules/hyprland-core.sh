#!/usr/bin/env bash
# The compositor implementation is shared by every Hyprland shell profile.
module_hyprland_core_plan() {
  printf '  - Install Hyprland, its portal and Lua starter configuration (Hyprland >= 0.57).\n'
}
module_hyprland_core_launcher() { printf '/usr/local/bin/aska-hyprland\n'; }
module_hyprland_core_sources() {
  module_config_require_source "$project_dir/scripts/session/aska-hyprland"
  module_config_source_files "$project_dir/config/hyprland-core" \
    hypr/hyprland.lua xdg-desktop-portal/hyprland-portals.conf
}
module_hyprland_core_files() {
  module_desktop_compositor_files hyprland-core
}
module_hyprland_core_preflight() {
  local files
  case $1 in
    unprivileged) files=$(module_hyprland_core_sources) || return 1 ;;
    privileged)
      files=$(module_hyprland_core_files) || return 1
      module_config_check_files "$files"
      ;;
  esac
}
module_hyprland_core_backup() {
  module_desktop_compositor_backup hyprland-core
}
module_hyprland_core_configure() {
  local files version
  files=$(module_hyprland_core_sources) || return 1
  version=$(pacman -Q hyprland | awk '{print $2}')
  (( $(vercmp "$version" 0.57) >= 0 )) || die 'Aska desktop requires Hyprland 0.57 or newer (Lua configuration)'
  module_desktop_compositor_configure hyprland-core
}
module_hyprland_core_verify() {
  module_desktop_compositor_verify hyprland-core
}
