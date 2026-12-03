#!/usr/bin/env bash
source "$project_dir/scripts/lib/config-files.sh"

module_keyring_plan() {
  printf '  - Provide GNOME Keyring and libsecret to every desktop.\n'
  printf '  - Unlock through greetd PAM; synchronize normal password changes.\n'
  printf '  - Enable the packaged user socket; preserve existing keyrings and providers for review.\n'
}

module_keyring_sources() {
  module_config_require_source "$project_dir/scripts/session/aska-keyring-check"
  module_config_source_files "$project_dir/config/keyring" greetd.pam passwd.pam
}

module_keyring_files() {
  printf '%s\n' etc/pam.d/greetd etc/pam.d/passwd usr/local/bin/aska-keyring-check
}

module_keyring_normalize() {
  awk '!/^[[:space:]]*#/ && NF { $1=$1; print }' "$1"
}

module_keyring_check_pam() {
  local service=$1 actual expected stock
  [[ -f /etc/pam.d/$service ]] || {
    [[ $service == greetd ]] && ! pacman -Q greetd >/dev/null 2>&1 && return 0
    die "Missing PAM configuration: $service"
  }
  actual=$(module_keyring_normalize "/etc/pam.d/$service")
  expected=$(module_keyring_normalize "$project_dir/config/keyring/$service.pam")
  # Accept only the known Arch stack or this exact integration. Never append
  # hooks to an unknown stack where PAM control flow might bypass them.
  stock=$(sed '/pam_gnome_keyring\.so/d' <<< "$expected")
  [[ $actual == "$stock" || $actual == "$expected" ]] || die "Custom PAM configuration needs review before keyring integration: $service"
}

module_keyring_preflight() {
  local files service status provider
  case $1 in
    unprivileged) files=$(module_keyring_sources) || return 1 ;;
    privileged)
      files=$(module_keyring_sources) || return 1
      module_config_check_files "$(module_keyring_files)"
      for service in greetd passwd; do module_keyring_check_pam "$service"; done
      for service in gnome-keyring-daemon.socket gnome-keyring-daemon.service; do
        status=$(systemctl --global is-enabled "$service" 2>/dev/null || true)
        [[ $status != masked && $status != masked-runtime ]] || die "Review masked user unit before keyring integration: $service"
      done
      # These override the packaged D-Bus activation file. Do not replace a
      # user's chosen provider or inspect their encrypted credential files.
      for provider in /usr/local/share/dbus-1/services/org.freedesktop.secrets.service \
        "$admin_home/.local/share/dbus-1/services/org.freedesktop.secrets.service"; do
        [[ ! -e $provider && ! -L $provider ]] || die "Custom Secret Service activation needs review: $provider"
      done
      ;;
  esac
}

module_keyring_backup() {
  local file status
  while IFS= read -r file; do save_file "$file"; done < <(module_keyring_files)
  status=$(systemctl --global is-enabled gnome-keyring-daemon.socket 2>/dev/null || true)
  [[ $status == enabled || $status == disabled ]] || die 'Unexpected global keyring socket enablement; review before setup'
  printf '%s\n' "$status" > "$transaction/keyring-socket"
  save_recovery before-files module_keyring_restore_socket
}

module_keyring_restore_socket() {
  case $(cat "$1/keyring-socket") in
    enabled) systemctl --global enable gnome-keyring-daemon.socket ;;
    disabled) systemctl --global disable gnome-keyring-daemon.socket ;;
    *) return 1 ;;
  esac
}

module_keyring_configure() {
  local files service
  files=$(module_keyring_sources) || return 1
  for service in greetd passwd; do
    module_keyring_check_pam "$service"
    install -m 0644 "$project_dir/config/keyring/$service.pam" "/etc/pam.d/$service"
  done
  install -D -m 0755 "$project_dir/scripts/session/aska-keyring-check" /usr/local/bin/aska-keyring-check
  systemctl --global enable gnome-keyring-daemon.socket
}

module_keyring_verify() {
  local files service file mode
  files=$(module_keyring_sources) || return 1
  for service in greetd passwd; do
    cmp -s "$project_dir/config/keyring/$service.pam" "/etc/pam.d/$service" || die "Keyring PAM configuration differs: $service"
  done
  cmp -s "$project_dir/scripts/session/aska-keyring-check" /usr/local/bin/aska-keyring-check || die 'Keyring session check differs'
  while IFS= read -r file; do
    mode=644
    [[ $file != usr/local/bin/aska-keyring-check ]] || mode=755
    [[ ! -L /$file && $(stat -c '%u:%a' "/$file") == "0:$mode" ]] || die "Keyring file ownership or permissions differ: $file"
  done < <(module_keyring_files)
  [[ -f /usr/lib/security/pam_gnome_keyring.so ]] || die 'GNOME Keyring PAM module is missing'
  module_unit_report gnome-keyring-daemon.socket enabled --global
  printf 'Keyring system configuration passed; run aska-keyring-check inside a new password-authenticated desktop session.\n'
}
