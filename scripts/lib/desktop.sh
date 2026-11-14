#!/usr/bin/env bash

desktop_files() {
  printf '%s\n' etc/greetd/config.toml usr/local/bin/aska-hyprland \
    etc/polkit-1/rules.d/40-aska-admin.rules
  local file
  while IFS= read -r -d '' file; do
    printf 'etc/aska/desktop/%s\n' "${file#"$project_dir/config/desktop/"}"
  done < <(find "$project_dir/config/desktop" -type f -print0 | sort -z)
}

desktop_greetd_config() {
  cat <<'CONFIG'
# Managed by Aska: password login, no initial_session/autologin.
[terminal]
vt = 1
[default_session]
command = "tuigreet --time --remember --cmd /usr/local/bin/aska-hyprland"
user = "greeter"
CONFIG
}

desktop_polkit_config() {
  cat <<RULES
// Managed by Aska: identify the password-authenticated administrator.
polkit.addAdminRule(function(action, subject) {
    return ["unix-user:$admin_user"];
});
RULES
}

desktop_preflight() {
  local file parent service status target console
  # sudo may allocate a PTY; SUDO_TTY retains the calling login console.
  console=${SUDO_TTY:-$(tty 2>/dev/null || true)}
  if [[ $mode == apply && $console == /dev/tty1 ]] && ! systemctl is-active --quiet greetd.service; then
    die 'Use a separate console (Ctrl+Alt+F2) for the first desktop apply; greetd takes over tty1'
  fi
  # System files must never traverse a symlink supplied by another user.
  while IFS= read -r file; do
    parent=/$file
    while [[ $parent != / ]]; do
      [[ ! -L $parent ]] || die "Refusing symlinked desktop path: $parent"
      parent=$(dirname "$parent")
    done
    [[ ! -e /$file || -f /$file ]] || die "Expected regular desktop file: /$file"
  done < <(desktop_files)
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
  if systemctl is-active --quiet greetd.service && ! cmp -s <(desktop_greetd_config) /etc/greetd/config.toml; then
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

backup_desktop() {
  local file service enabled active
  while IFS= read -r file; do save_file "$file"; done < <(desktop_files)
  systemctl get-default > "$transaction/default-target"
  for service in greetd getty@tty1; do
    enabled=$(systemctl is-enabled "$service.service" 2>/dev/null || true)
    active=$(systemctl is-active "$service.service" 2>/dev/null || true)
    printf '%s %s %s\n' "$service" "$enabled" "$active" >> "$transaction/services"
  done
}

configure_desktop() {
  local file relative
  local version
  version=$(pacman -Q hyprland | awk '{print $2}')
  (( $(vercmp "$version" 0.57) >= 0 )) || die 'Aska desktop requires Hyprland 0.57 or newer (Lua configuration)'
  install -d -m 0755 /etc/aska/desktop /etc/greetd /usr/local/bin
  while IFS= read -r -d '' file; do
    relative=${file#"$project_dir/config/desktop/"}
    install -D -m 0644 "$file" "/etc/aska/desktop/$relative"
  done < <(find "$project_dir/config/desktop" -type f -print0)
  install -m 0755 "$project_dir/scripts/session/aska-hyprland" /usr/local/bin/aska-hyprland
  desktop_greetd_config > /etc/greetd/config.toml
  chown root:root /etc/greetd/config.toml
  chmod 0644 /etc/greetd/config.toml
  install -d -m 0755 /etc/polkit-1/rules.d
  desktop_polkit_config > /etc/polkit-1/rules.d/40-aska-admin.rules
  chown root:root /etc/polkit-1/rules.d/40-aska-admin.rules
  chmod 0644 /etc/polkit-1/rules.d/40-aska-admin.rules
  systemctl set-default graphical.target
  # enable --now does not restart an already running desktop on reapply.
  systemctl enable --now greetd.service
}

verify_desktop() {
  pacman -Q google-chrome || die 'Google Chrome is not installed'
  cmp -s <(desktop_greetd_config) /etc/greetd/config.toml || die 'Managed password-login configuration differs'
  cmp -s <(desktop_polkit_config) /etc/polkit-1/rules.d/40-aska-admin.rules || die 'Graphical administrator identity differs'
  cmp -s "$project_dir/scripts/session/aska-hyprland" /usr/local/bin/aska-hyprland || die 'Desktop session launcher differs'
  local file relative expected_mode
  while IFS= read -r file; do
    expected_mode=644
    [[ $file != usr/local/bin/aska-hyprland ]] || expected_mode=755
    [[ ! -L /$file && $(stat -c '%u:%a' "/$file") == "0:$expected_mode" ]] || die "Desktop file ownership or permissions differ: /$file"
  done < <(desktop_files)
  while IFS= read -r -d '' file; do
    relative=${file#"$project_dir/config/desktop/"}
    cmp -s "$file" "/etc/aska/desktop/$relative" || die "Desktop starter file differs: $relative"
  done < <(find "$project_dir/config/desktop" -type f -print0)
  [[ $(systemctl get-default) == graphical.target ]] || die 'Graphical boot target is not selected'
  systemctl is-enabled greetd.service
  systemctl is-active greetd.service
  printf 'Desktop configuration checks passed; verify password login and graphics at the console.\n'
}
