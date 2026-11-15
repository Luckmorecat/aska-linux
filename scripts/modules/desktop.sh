#!/usr/bin/env bash

module_desktop_plan() {
  printf '  - Install Hyprland and greetd/tuigreet password login on tty1; enable graphical boot.\n'
  if ! pacman -Q google-chrome >/dev/null 2>&1; then
    printf '  - Download Chrome from Google; verify Google-signed metadata and the package SHA256.\n'
    printf '  - Repackage as a temporary unprivileged user and install with pacman -U.\n'
    printf '  - Install build/verification tools and Chrome dependencies from official Arch repositories.\n'
  fi
  printf '  - Default new desktop profiles to Google Chrome for web links and HTML.\n'
  printf '  - Seed missing desktop files as each user logs in; retain personal configuration.\n'
  printf '  - Use %s as the graphical administrator; no automatic login.\n' "$admin_user"
}

module_desktop_install() {
  if ! pacman -Q google-chrome >/dev/null 2>&1; then
    bash "$project_dir/scripts/install-google-chrome.sh"
  fi
}

# Validate complete owner-declared inputs, then check enumeration separately so a
# failed producer can never look like an empty successful lifecycle operation.
module_desktop_require_source() {
  [[ -f $1 && -r $1 && ! -L $1 ]] || die "Missing, unreadable or symlinked desktop source: $1"
}

module_desktop_source_files() {
  local directory=$1 required files file
  shift
  for required in "$@"; do module_desktop_require_source "$directory/$required"; done
  files=$(find "$directory" -type f -print) || die "Cannot enumerate desktop sources: $directory"
  [[ -n $files ]] || die "Empty desktop sources: $directory"
  files=$(LC_ALL=C sort <<< "$files") || die "Cannot sort desktop sources: $directory"
  # Required-file checks follow ancestor symlinks, but find omits symlinked
  # subdirectories. Every mandatory input must reach the lifecycle resource set.
  for required in "$@"; do
    [[ $'\n'"$files"$'\n' == *$'\n'"$directory/$required"$'\n'* ]] || die "Required desktop source was not enumerated: $directory/$required"
  done
  while IFS= read -r file; do module_desktop_require_source "$file"; done <<< "$files"
  printf '%s\n' "$files"
}

module_desktop_sources() {
  module_desktop_require_source "$project_dir/scripts/session/aska-hyprland"
  module_desktop_source_files "$project_dir/config/desktop" \
    hypr/hyprland.lua mimeapps.list xdg-desktop-portal/hyprland-portals.conf
}

module_desktop_files() {
  local file files
  files=$(module_desktop_sources) || return 1
  printf '%s\n' etc/greetd/config.toml usr/local/bin/aska-hyprland \
    etc/polkit-1/rules.d/40-aska-admin.rules
  while IFS= read -r file; do
    printf 'etc/aska/desktop/%s\n' "${file#"$project_dir/config/desktop/"}"
  done <<< "$files"
}

module_desktop_check_files() {
  local file parent
  while IFS= read -r file; do
    parent=/$file
    while [[ $parent != / ]]; do
      [[ ! -L $parent ]] || die "Refusing symlinked desktop path: $parent"
      parent=$(dirname "$parent")
    done
    [[ ! -e /$file || -f /$file ]] || die "Expected regular desktop file: /$file"
  done <<< "$1"
}

module_desktop_greetd_config() {
  cat <<'CONFIG'
# Managed by Aska: password login, no initial_session/autologin.
[terminal]
vt = 1
[default_session]
command = "tuigreet --time --remember --cmd /usr/local/bin/aska-hyprland"
user = "greeter"
CONFIG
}

module_desktop_polkit_config() {
  cat <<RULES
// Managed by Aska: identify the password-authenticated administrator.
polkit.addAdminRule(function(action, subject) {
    return ["unix-user:$admin_user"];
});
RULES
}

module_desktop_preflight() {
  local files
  if [[ $1 == unprivileged ]]; then
    files=$(module_desktop_sources) || return 1
  fi
  [[ $1 == privileged ]] || return 0
  local service status target console
  # sudo may allocate a PTY; SUDO_TTY retains the calling login console.
  console=${SUDO_TTY:-$(tty 2>/dev/null || true)}
  if [[ $mode == apply && $console == /dev/tty1 ]] && ! systemctl is-active --quiet greetd.service; then
    die 'Use a separate console (Ctrl+Alt+F2) for the first desktop apply; greetd takes over tty1'
  fi
  files=$(module_desktop_files) || return 1
  # System files must never traverse a symlink supplied by another user.
  module_desktop_check_files "$files"
  for service in greetd; do
    status=$(systemctl is-enabled "$service.service" 2>/dev/null || true)
    [[ $status != masked && $status != masked-runtime ]] || die "Review masked $service before installing the desktop"
  done
  if [[ -e /etc/systemd/system/display-manager.service || -L /etc/systemd/system/display-manager.service ]]; then
    target=$(readlink -f /etc/systemd/system/display-manager.service)
    [[ $target == /usr/lib/systemd/system/greetd.service ]] || die 'Another display manager is enabled; review it before replacing login'
  fi
  for service in sddm gdm lightdm ly; do
    if systemctl is-active --quiet "$service.service"; then die "Another login service is running: $service"; fi
  done
  if systemctl is-active --quiet greetd.service && ! cmp -s <(module_desktop_greetd_config) /etc/greetd/config.toml; then
    die 'Stop greetd from a separate console or SSH session before replacing its login settings'
  fi
  if [[ -f /etc/greetd/config.toml ]] && ! grep -qx '# Managed by Aska: password login, no initial_session/autologin.' /etc/greetd/config.toml; then
    # Accept the package's unmodified factory file only.
    pacman -Qii greetd 2>/dev/null | grep -Eq '(^|[[:space:]])/etc/greetd/config.toml[[:space:]]+\[unmodified\]$' || die 'Existing custom greetd configuration needs manual review'
  fi
  if [[ ! -d /etc/aska/desktop ]]; then
    [[ ! -e /usr/local/bin/aska-hyprland && ! -e /etc/polkit-1/rules.d/40-aska-admin.rules ]] || die 'Unmanaged Aska desktop paths already exist'
  fi
}

module_desktop_backup() {
  local file service files
  files=$(module_desktop_files) || return 1
  while IFS= read -r file; do save_file "$file"; done <<< "$files"
  systemctl get-default > "$transaction/default-target"
  for service in greetd getty@tty1; do save_service "$service"; done
  save_recovery before-files module_desktop_restore_before_files
}

module_desktop_restore_before_files() {
  local failed=0 target
  systemctl stop greetd.service || failed=1
  if target=$(cat "$1/default-target"); then
    systemctl set-default "$target" || failed=1
  else
    failed=1
  fi
  return "$failed"
}

module_desktop_configure() {
  local file relative files
  files=$(module_desktop_sources) || return 1
  local version
  version=$(pacman -Q hyprland | awk '{print $2}')
  (( $(vercmp "$version" 0.57) >= 0 )) || die 'Aska desktop requires Hyprland 0.57 or newer (Lua configuration)'
  install -d -m 0755 /etc/aska/desktop /etc/greetd /usr/local/bin
  while IFS= read -r file; do
    relative=${file#"$project_dir/config/desktop/"}
    install -D -m 0644 "$file" "/etc/aska/desktop/$relative"
  done <<< "$files"
  install -m 0755 "$project_dir/scripts/session/aska-hyprland" /usr/local/bin/aska-hyprland
  module_desktop_greetd_config > /etc/greetd/config.toml
  chown root:root /etc/greetd/config.toml
  chmod 0644 /etc/greetd/config.toml
  install -d -m 0755 /etc/polkit-1/rules.d
  module_desktop_polkit_config > /etc/polkit-1/rules.d/40-aska-admin.rules
  chown root:root /etc/polkit-1/rules.d/40-aska-admin.rules
  chmod 0644 /etc/polkit-1/rules.d/40-aska-admin.rules
  systemctl set-default graphical.target
  # The selected shell starts login after its own starter files are in place.
}

# Both shell modules use the same file lifecycle; their selections remain
# exclusive and each owns its own overlay and package checks.
module_desktop_shell_files() {
  local shell=$1 file files
  files=$("module_${shell//-/_}_sources") || return 1
  printf '%s\n' etc/aska/desktop-shell
  while IFS= read -r file; do
    printf 'etc/aska/desktop/%s\n' "${file#"$project_dir/config/$shell-desktop/"}"
  done <<< "$files"
}

module_desktop_shell_preflight() {
  local shell=$1 files
  files=$(module_desktop_shell_files "$shell") || return 1
  modules_check_package_conflicts "$shell"
  if [[ -f /etc/aska/desktop-shell ]]; then
    [[ $(cat /etc/aska/desktop-shell) == "$shell" ]] || die 'A different Aska desktop is configured; automatic desktop migration is not supported'
  fi
  module_desktop_check_files "$files"
}

module_desktop_shell_backup() {
  local file files
  files=$(module_desktop_shell_files "$1") || return 1
  while IFS= read -r file; do save_file "$file"; done <<< "$files"
}

module_desktop_shell_configure() {
  local shell=$1 file relative files
  files=$("module_${shell//-/_}_sources") || return 1
  while IFS= read -r file; do
    relative=${file#"$project_dir/config/$shell-desktop/"}
    install -D -m 0644 "$file" "/etc/aska/desktop/$relative"
  done <<< "$files"
  printf '%s\n' "$shell" > /etc/aska/desktop-shell
  chown root:root /etc/aska/desktop-shell
  chmod 0644 /etc/aska/desktop-shell
  # enable --now does not restart an existing session on reapply.
  systemctl enable --now greetd.service
}

module_desktop_shell_verify() {
  local shell=$1 file relative files
  files=$("module_${shell//-/_}_sources") || return 1
  modules_check_package_conflicts "$shell"
  [[ ! -L /etc/aska/desktop-shell && $(stat -c '%u:%a' /etc/aska/desktop-shell) == 0:644 && $(cat /etc/aska/desktop-shell) == "$shell" ]] || die 'Desktop selection differs'
  while IFS= read -r file; do
    relative=${file#"$project_dir/config/$shell-desktop/"}
    [[ ! -L /etc/aska/desktop/$relative && $(stat -c '%u:%a' "/etc/aska/desktop/$relative") == 0:644 ]] || die "Desktop file permissions differ: $relative"
    cmp -s "$file" "/etc/aska/desktop/$relative" || die "Desktop starter file differs: $relative"
  done <<< "$files"
}

module_desktop_verify() {
  local files sources
  files=$(module_desktop_files) || return 1
  sources=$(module_desktop_sources) || return 1
  pacman -Q google-chrome || die 'Google Chrome is not installed'
  cmp -s <(module_desktop_greetd_config) /etc/greetd/config.toml || die 'Managed password-login configuration differs'
  cmp -s <(module_desktop_polkit_config) /etc/polkit-1/rules.d/40-aska-admin.rules || die 'Graphical administrator identity differs'
  cmp -s "$project_dir/scripts/session/aska-hyprland" /usr/local/bin/aska-hyprland || die 'Desktop session launcher differs'
  local file relative expected_mode
  while IFS= read -r file; do
    expected_mode=644
    [[ $file != usr/local/bin/aska-hyprland ]] || expected_mode=755
    [[ ! -L /$file && $(stat -c '%u:%a' "/$file") == "0:$expected_mode" ]] || die "Desktop file ownership or permissions differ: /$file"
  done <<< "$files"
  while IFS= read -r file; do
    relative=${file#"$project_dir/config/desktop/"}
    cmp -s "$file" "/etc/aska/desktop/$relative" || die "Desktop starter file differs: $relative"
  done <<< "$sources"
  [[ $(systemctl get-default) == graphical.target ]] || die 'Graphical boot target is not selected'
  systemctl is-enabled greetd.service
  systemctl is-active greetd.service
  printf 'Desktop configuration checks passed; verify password login and graphics at the console.\n'
}
