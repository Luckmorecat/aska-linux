#!/usr/bin/env bash

module_niri_core_plan() {
  printf '  - Install Niri session, GNOME screencasting, GTK file dialogs and Xwayland satellite.\n'
}
module_niri_core_launcher() { printf '/usr/local/bin/aska-niri\n'; }
module_niri_core_sources() {
  module_config_require_source "$project_dir/scripts/session/aska-niri"
  module_config_source_files "$project_dir/config/niri-core" \
    niri/config.kdl xdg-desktop-portal/niri-portals.conf
}
module_niri_core_files() { module_desktop_compositor_files niri-core; }
module_niri_core_preflight() {
  local files
  case $1 in
    unprivileged)
      files=$(module_niri_core_sources) || return 1
      modules_check_package_conflicts niri-core
      ;;
    privileged)
      files=$(module_niri_core_files) || return 1
      module_config_check_files "$files"
      modules_check_package_conflicts niri-core
      ;;
  esac
}
module_niri_core_backup() { module_desktop_compositor_backup niri-core; }
module_niri_core_configure() {
  local files version
  files=$(module_niri_core_sources) || return 1
  # Includes require Niri 25.11; automatic satellite integration needs >=0.7.
  version=$(pacman -Q niri | awk '{print $2}')
  (( $(vercmp "$version" 25.11) >= 0 )) || die 'Aska requires Niri 25.11 or newer (configuration includes)'
  version=$(pacman -Q xwayland-satellite | awk '{print $2}')
  (( $(vercmp "$version" 0.7) >= 0 )) || die 'Aska requires xwayland-satellite 0.7 or newer'
  module_desktop_compositor_configure niri-core
}
module_niri_core_verify() {
  modules_check_package_conflicts niri-core
  module_desktop_compositor_verify niri-core
}
