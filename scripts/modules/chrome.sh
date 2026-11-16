#!/usr/bin/env bash
source "$project_dir/scripts/lib/config-files.sh"

module_chrome_plan() {
  if ! pacman -Q google-chrome >/dev/null 2>&1; then
    printf '  - Download Chrome from Google; verify Google-signed metadata and the package SHA256.\n'
    printf '  - Repackage as a temporary unprivileged user and install with pacman -U.\n'
    printf '  - Install build/verification tools and Chrome dependencies from official Arch repositories.\n'
  fi
  printf '  - Provide Google Chrome as the system fallback for web links and HTML; retain personal defaults.\n'
}
module_chrome_sources() {
  local resource
  for resource in scripts/install-google-chrome.sh scripts/lib/chrome_download.py \
      packages/google-chrome.txt packages/google-chrome/PKGBUILD.in; do
    module_config_require_source "$project_dir/$resource"
  done
  module_config_source_files "$project_dir/config/chrome" mimeapps.list
}
module_chrome_preflight() {
  local files
  case $1 in
    unprivileged) files=$(module_chrome_sources) || return 1 ;;
    privileged)
      module_config_check_files etc/xdg/mimeapps.list
      # A system default file may contain unrelated administrator associations.
      # Adopt only our exact content rather than silently discarding any of it.
      if [[ -e /etc/xdg/mimeapps.list ]]; then
        cmp -s "$project_dir/config/chrome/mimeapps.list" /etc/xdg/mimeapps.list || die 'Existing system MIME defaults need manual review before selecting Chrome'
      fi
      ;;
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
  save_file etc/xdg/mimeapps.list
}
module_chrome_configure() {
  local files
  files=$(module_chrome_sources) || return 1
  install -D -m 0644 "$project_dir/config/chrome/mimeapps.list" /etc/xdg/mimeapps.list
}
module_chrome_verify() {
  local files
  files=$(module_chrome_sources) || return 1
  pacman -Q google-chrome || die 'Google Chrome is not installed'
  [[ ! -L /etc/xdg/mimeapps.list && $(stat -c '%u:%a' /etc/xdg/mimeapps.list) == 0:644 ]] || die 'Browser defaults permissions differ'
  cmp -s "$project_dir/config/chrome/mimeapps.list" /etc/xdg/mimeapps.list || die 'Browser defaults differ'
}
