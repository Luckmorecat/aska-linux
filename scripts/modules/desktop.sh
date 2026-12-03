#!/usr/bin/env bash
source "$project_dir/scripts/lib/config-files.sh"

module_desktop_plan() {
  printf '  - Install greetd/tuigreet password login on tty1; enable graphical boot.\n'
  printf '  - Start the login screen, unless it is already running, as the last apply step; it takes over the display, so switch back to this console for the result.\n'
  printf '  - Seed missing desktop files as each user logs in; retain personal configuration.\n'
  printf '  - Use %s as the graphical administrator; no automatic login.\n' "$admin_user"
}

# The compositor provider owns its launcher; the shared lifecycle only consumes it.
module_desktop_launcher() {
  local module
  for module in "${steps[@]}"; do
    if [[ " ${module_exclusive[$module]:-} " == *' desktop-compositor '* ]]; then
      module_desktop_compositor_launcher "$module"
      return
    fi
  done
  die 'No desktop compositor supplies a login launcher'
}

module_desktop_compositor_launcher() {
  local launcher
  launcher=$("module_${1//-/_}_launcher") || return 1
  [[ $launcher =~ ^/usr/local/bin/[a-zA-Z0-9_-]+$ ]] || die 'Invalid desktop session launcher'
  printf '%s\n' "$launcher"
}

# A compositor owns config/<module>/, its sources hook and its launcher basename
# under scripts/session/. These helpers share only the managed-file lifecycle.
module_desktop_compositor_files() {
  local compositor=$1 files file launcher
  files=$("module_${compositor//-/_}_sources") || return 1
  launcher=$(module_desktop_compositor_launcher "$compositor") || return 1
  printf 'usr/local/bin/%s\n' "${launcher##*/}"
  while IFS= read -r file; do
    printf 'etc/aska/desktop/%s\n' "${file#"$project_dir/config/$compositor/"}"
  done <<< "$files"
}
module_desktop_compositor_backup() {
  local files file
  files=$(module_desktop_compositor_files "$1") || return 1
  while IFS= read -r file; do save_file "$file"; done <<< "$files"
}
module_desktop_compositor_configure() {
  local compositor=$1 files file relative launcher
  files=$("module_${compositor//-/_}_sources") || return 1
  launcher=$(module_desktop_compositor_launcher "$compositor") || return 1
  while IFS= read -r file; do
    relative=${file#"$project_dir/config/$compositor/"}
    install -D -m 0644 "$file" "/etc/aska/desktop/$relative"
  done <<< "$files"
  install -D -m 0755 "$project_dir/scripts/session/${launcher##*/}" "$launcher"
}
module_desktop_compositor_verify() {
  local compositor=$1 files sources file relative expected_mode launcher
  files=$(module_desktop_compositor_files "$compositor") || return 1
  sources=$("module_${compositor//-/_}_sources") || return 1
  launcher=$(module_desktop_compositor_launcher "$compositor") || return 1
  cmp -s "$project_dir/scripts/session/${launcher##*/}" "$launcher" || die 'Desktop session launcher differs'
  while IFS= read -r file; do
    expected_mode=644
    [[ /$file != "$launcher" ]] || expected_mode=755
    [[ ! -L /$file && $(stat -c '%u:%a' "/$file") == "0:$expected_mode" ]] || die "Desktop file ownership or permissions differ: /$file"
  done <<< "$files"
  while IFS= read -r file; do
    relative=${file#"$project_dir/config/$compositor/"}
    cmp -s "$file" "/etc/aska/desktop/$relative" || die "Desktop starter file differs: $relative"
  done <<< "$sources"
}

module_desktop_sources() {
  module_config_require_source "$project_dir/scripts/session/aska-session.sh"
  printf '%s\n' "$project_dir/scripts/session/aska-session.sh"
}

module_desktop_files() {
  local sources
  sources=$(module_desktop_sources) || return 1
  printf '%s\n' etc/greetd/config.toml usr/local/lib/aska/session.sh \
    etc/polkit-1/rules.d/40-aska-admin.rules
}

module_desktop_greetd_config() {
  local launcher
  launcher=$(module_desktop_launcher) || return 1
  cat <<CONFIG
# Managed by Aska: password login, no initial_session/autologin.
[terminal]
vt = 1
[default_session]
command = "tuigreet --time --remember --cmd $launcher"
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
    module_desktop_launcher >/dev/null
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
  module_config_check_files "$files"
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
  local launcher
  launcher=$(module_desktop_launcher) || return 1
  if [[ ! -d /etc/aska/desktop ]]; then
    [[ ! -e $launcher && ! -L $launcher && ! -e /usr/local/lib/aska/session.sh && ! -e /etc/polkit-1/rules.d/40-aska-admin.rules ]] || die 'Unmanaged Aska desktop paths already exist'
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
  local sources
  sources=$(module_desktop_sources) || return 1
  install -d -m 0755 /etc/aska/desktop /etc/greetd
  install -D -m 0644 "$project_dir/scripts/session/aska-session.sh" /usr/local/lib/aska/session.sh
  module_desktop_greetd_config > /etc/greetd/config.toml
  chown root:root /etc/greetd/config.toml
  chmod 0644 /etc/greetd/config.toml
  install -d -m 0755 /etc/polkit-1/rules.d
  module_desktop_polkit_config > /etc/polkit-1/rules.d/40-aska-admin.rules
  chown root:root /etc/polkit-1/rules.d/40-aska-admin.rules
  chmod 0644 /etc/polkit-1/rules.d/40-aska-admin.rules
  systemctl set-default graphical.target
  # The selected shell enables login after its own starter files are in place.
}

# Shell modules use the same file lifecycle; their selections remain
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
  module_config_check_files "$files"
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
  # module_desktop_activate starts it once the whole selection has verified.
  systemctl enable greetd.service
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
  local files
  files=$(module_desktop_files) || return 1
  cmp -s <(module_desktop_greetd_config) /etc/greetd/config.toml || die 'Managed password-login configuration differs'
  cmp -s <(module_desktop_polkit_config) /etc/polkit-1/rules.d/40-aska-admin.rules || die 'Graphical administrator identity differs'
  cmp -s "$project_dir/scripts/session/aska-session.sh" /usr/local/lib/aska/session.sh || die 'Desktop seeding helper differs'
  local file
  while IFS= read -r file; do
    [[ ! -L /$file && $(stat -c '%u:%a' "/$file") == 0:644 ]] || die "Desktop file ownership or permissions differ: /$file"
  done <<< "$files"
  [[ $(systemctl get-default) == graphical.target ]] || die 'Graphical boot target is not selected'
  module_unit_report greetd.service enabled
  # A first apply verifies before login starts; activation checks it then.
  [[ ${mode:-} == apply ]] || module_unit_report greetd.service active
  printf 'Desktop configuration checks passed; verify password login and graphics at the console.\n'
}

# greetd takes over the display, hiding the console that runs apply. Starting
# it after verification keeps the checks readable and makes the login screen
# mean that verification passed. start leaves a running session alone on reapply.
module_desktop_activate() {
  systemctl start greetd.service
  # start returns once greetd is launched; one that cannot run its greeter exits
  # a moment later, so let it settle before checking.
  sleep 2
  module_unit_report greetd.service active
}
