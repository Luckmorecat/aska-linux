#!/usr/bin/env bash

module_ssh_plan() {
  if [[ -n $key_file ]]; then
    printf '  - Add public key from %s; retain existing authorized keys.\n' "$key_file"
  else
    printf '  - Retain existing admin authorized_keys.\n'
  fi
  printf '  - Enable SSH on port 22; only %s may log in, using public keys.\n' "$admin_user"
}

module_ssh_preflight() {
  local config status ports
  case $1 in
    options)
      if [[ -n $ssh_source ]]; then
        module_ssh_validate_ipv4 "$ssh_source" || die 'Supply one IPv4 SSH client address without a subnet mask'
        has_step firewall || die '--ssh-from requires --preset security'
      fi
      ;;
    account) module_ssh_read_key ;;
    privileged)
      [[ ! -L /etc/ssh && ! -L /etc/ssh/sshd_config.d ]] || die 'Refusing symlinked SSH configuration directories'
      for config in /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf; do
        [[ -f $config ]] || continue
        if grep -Eiq '^[[:space:]]*Match[[:space:]]' "$config"; then
          die "Custom SSH Match blocks require review before bootstrap: $config"
        fi
      done
      status=$(systemctl is-enabled sshd.service 2>/dev/null || true)
      [[ $status != masked && $status != masked-runtime ]] || die 'Unmask sshd only after reviewing why it was masked'
      if command -v sshd >/dev/null && compgen -G '/etc/ssh/ssh_host_*_key' >/dev/null; then
        ports=$(sshd -T 2>/dev/null | awk 'tolower($1)=="port" {print $2}') || die 'Repair the existing sshd configuration before bootstrap'
        [[ $ports == 22 ]] || die 'This preset supports SSH on port 22; review a custom-port migration separately'
      fi
      ;;
  esac
}

module_ssh_backup() {
  local relative
  for relative in etc/ssh/sshd_config etc/ssh/sshd_config.d/00-aska-base.conf; do save_file "$relative"; done
  save_service sshd
}

module_ssh_read_key() {
  [[ ! -L $admin_home/.ssh && ! -L $admin_home/.ssh/authorized_keys ]] || die 'Refusing symlinked admin home or SSH files'
  if [[ -n $key_file ]]; then
    [[ -f $key_file && -r $key_file ]] || die 'Public SSH key file is not readable'
    local -a lines
    mapfile -t lines < <(sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' "$key_file")
    ((${#lines[@]} == 1)) || die 'Supply exactly one public SSH key'
    [[ ${lines[0]} =~ ^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521))[[:space:]][A-Za-z0-9+/=]+([[:space:]].*)?$ ]] || die 'Expected a public SSH key, not a private key or authorized_keys options'
    public_key=${lines[0]}
    if command -v ssh-keygen >/dev/null; then
      ssh-keygen -lf "$key_file" >/dev/null || die 'Invalid public SSH key'
    fi
  elif [[ -r $admin_home/.ssh/authorized_keys && -s $admin_home/.ssh/authorized_keys ]]; then
    command -v ssh-keygen >/dev/null || die 'Supply --ssh-key until OpenSSH is installed'
    ssh-keygen -lf "$admin_home/.ssh/authorized_keys" >/dev/null || die 'Existing admin authorized_keys contains no usable public key'
  else
    die 'Supply --ssh-key /path/to/public-key.pub (or run preview as the existing admin who owns its keys)'
  fi
}

module_ssh_configure() {
  [[ ! -L $admin_home/.ssh && ! -L $admin_home/.ssh/authorized_keys ]] || die 'Refusing symlinked admin SSH files'
  install -d -o "$admin_user" -g "$(id -gn "$admin_user")" -m 0700 "$admin_home/.ssh"
  if [[ -n $key_file ]]; then
    ssh-keygen -lf "$key_file" >/dev/null || die 'Invalid public key'
    if [[ ! -f $admin_home/.ssh/authorized_keys ]] || ! grep -Fxq -- "$public_key" "$admin_home/.ssh/authorized_keys"; then
      # Ensure a missing final newline in an existing file cannot join two keys.
      printf '\n%s\n' "$public_key" >> "$admin_home/.ssh/authorized_keys"
    fi
  fi
  chown "$admin_user:$(id -gn "$admin_user")" "$admin_home/.ssh/authorized_keys"
  chmod 0600 "$admin_home/.ssh/authorized_keys"
  install -d -m 0755 /etc/ssh/sshd_config.d
  cat > /etc/ssh/sshd_config.d/00-aska-base.conf <<SSH
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AuthorizedKeysFile .ssh/authorized_keys
AllowUsers $admin_user
SSH
  # Stock Arch includes this directory already. Do not include the same file
  # twice: AllowUsers is additive, unlike most first-value-wins SSH options.
  local include='Include /etc/ssh/sshd_config.d/00-aska-base.conf' temporary
  if ! grep -Eiq '^[[:space:]]*Include[[:space:]]+/etc/ssh/sshd_config.d/(\*\.conf|00-aska-base\.conf)([[:space:]]|$)' /etc/ssh/sshd_config; then
    temporary=$(mktemp /etc/ssh/sshd_config.aska.XXXXXXXX)
    { printf '%s\n' "$include"; cat /etc/ssh/sshd_config; } > "$temporary"
    chmod --reference=/etc/ssh/sshd_config "$temporary"
    chown --reference=/etc/ssh/sshd_config "$temporary"
    mv "$temporary" /etc/ssh/sshd_config
  fi
  ssh-keygen -A
  module_admin_verify
  module_ssh_verify_access
  systemctl enable --now sshd.service
  systemctl reload sshd.service
}

module_ssh_verify_policy() {
  local output setting context
  sshd -t
  for context in "$admin_user" root; do
    output=$(sshd -T -C "user=$context,addr=${ssh_source:-127.0.0.1},host=$(uname -n)" | awk '{ $1=tolower($1); print }')
    for setting in 'permitrootlogin no' 'passwordauthentication no' \
      'kbdinteractiveauthentication no' 'pubkeyauthentication yes' \
      'authorizedkeysfile .ssh/authorized_keys' "allowusers $admin_user" 'port 22'; do
      grep -qxF "$setting" <<< "$output" || die "Effective SSH policy differs for $context: $setting"
    done
    [[ $(awk '$1=="allowusers" {for (i=2;i<=NF;i++) print $i}' <<< "$output") == "$admin_user" ]] || die 'Unexpected extra SSH login users'
    [[ $(grep -c '^port ' <<< "$output") == 1 ]] || die 'Unexpected extra SSH listening port'
  done
}

module_ssh_verify_access() {
  module_ssh_verify_policy
  ssh-keygen -lf "$admin_home/.ssh/authorized_keys" >/dev/null || die 'No valid admin public key'
  [[ $(stat -c '%U:%a' "$admin_home/.ssh") == "$admin_user:700" ]] || die 'Admin SSH directory permissions differ'
  [[ $(stat -c '%U:%a' "$admin_home/.ssh/authorized_keys") == "$admin_user:600" ]] || die 'Admin key permissions differ'
}

module_ssh_verify() {
  module_ssh_verify_access
  module_unit_report sshd.service enabled
  module_unit_report sshd.service active
}

module_ssh_validate_ipv4() {
  local address=$1 octet
  local -a octets
  [[ $address =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || return 1
  IFS=. read -r -a octets <<< "$address"
  for octet in "${octets[@]}"; do
    [[ $octet == 0 || $octet != 0* ]] || return 1
    ((10#$octet <= 255)) || return 1
  done
}
