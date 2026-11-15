#!/usr/bin/env bash

module_chrome_plan() {
  if ! pacman -Q google-chrome >/dev/null 2>&1; then
    printf '  - Download Chrome from Google; verify Google-signed metadata and the package SHA256.\n'
    printf '  - Repackage as a temporary unprivileged user and install with pacman -U.\n'
    printf '  - Install build/verification tools and Chrome dependencies from official Arch repositories.\n'
  fi
  printf '  - Default new desktop profiles to Google Chrome for web links and HTML.\n'
}
module_chrome_sources() {
  module_desktop_source_files "$project_dir/config/chrome" mimeapps.list
}
module_chrome_preflight() {
  local files
  case $1 in
    unprivileged) files=$(module_chrome_sources) || return 1 ;;
    privileged) module_desktop_check_files etc/aska/desktop/mimeapps.list ;;
  esac
}
module_chrome_install() {
  if ! pacman -Q google-chrome >/dev/null 2>&1; then
    bash "$project_dir/scripts/install-google-chrome.sh"
  fi
}
module_chrome_backup() {
  local files
  files=$(module_chrome_sources) || return 1
  save_file etc/aska/desktop/mimeapps.list
}
module_chrome_configure() {
  local files
  files=$(module_chrome_sources) || return 1
  install -D -m 0644 "$project_dir/config/chrome/mimeapps.list" /etc/aska/desktop/mimeapps.list
}
module_chrome_verify() {
  local files
  files=$(module_chrome_sources) || return 1
  pacman -Q google-chrome || die 'Google Chrome is not installed'
  [[ ! -L /etc/aska/desktop/mimeapps.list && $(stat -c '%u:%a' /etc/aska/desktop/mimeapps.list) == 0:644 ]] || die 'Browser defaults permissions differ'
  cmp -s "$project_dir/config/chrome/mimeapps.list" /etc/aska/desktop/mimeapps.list || die 'Browser defaults differ'
}
