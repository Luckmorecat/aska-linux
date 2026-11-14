#!/usr/bin/env bash

check_platform() {
  [[ -f /etc/arch-release && ! -d /run/archiso ]] || die 'Use a booted, installed Arch system, not the live ISO'
  [[ $(awk -F= '$1=="ID" {gsub(/"/, "", $2); print $2}' /etc/os-release) == arch ]] || die 'This bootstrap targets Arch Linux, not a derivative distribution'
  [[ $(uname -m) == x86_64 ]] || die 'This first bootstrap supports x86_64 Arch'
  [[ -d /run/systemd/system ]] || die 'Boot the installed system with systemd before applying Aska'
  command -v pacman >/dev/null || die 'pacman is required'
}

hardware_preflight() {
  # nvidia-open depends on linux. Refuse to introduce a new kernel implicitly.
  if [[ ${preset_seen[hardware-nvidia]:-} == done ]]; then
    pacman -Q linux >/dev/null 2>&1 || die 'hardware-nvidia requires the installed Arch linux kernel; LTS/custom kernels need a matching NVIDIA driver outside this preset'
  fi
}

read_admin() {
  local record name password uid gid gecos shell
  admin_home=/home/$admin_user
  if record=$(getent passwd "$admin_user"); then
    IFS=: read -r name password uid gid gecos admin_home shell <<< "$record"
    ((uid >= 1000 && uid != 65534)) || die 'Choose a regular administrator account, not a system account'
    [[ $admin_home == /home/"$admin_user" && $shell != */nologin && $shell != */false ]] || die 'Existing admin needs a standard /home directory and login shell'
    admin_exists=true
  else
    admin_exists=false
  fi
  [[ ! -L $admin_home ]] || die 'Refusing symlinked admin home'
  if ! has_step ssh; then return 0; fi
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

firewall_preflight() {
  local service count4 count6 status expected=0 previous_source
  if has_step ssh; then expected=1; fi
  if ! has_step ssh && [[ -n ${SSH_CONNECTION:-} ]]; then
    die 'Apply local-only security from a local console, not SSH'
  fi
  [[ ! -e /var/lib/aska-security/pending ]] || die 'Finish or roll back the earlier VM firewall setup before using the reusable runner'
  for service in nftables firewalld; do
    if systemctl is-active --quiet "$service.service" || systemctl is-enabled --quiet "$service.service" 2>/dev/null; then
      die "Conflicting firewall service: $service"
    fi
  done
  if [[ -f $state/ssh-source ]]; then
    previous_source=$(cat "$state/ssh-source")
    if [[ $previous_source != "$ssh_source" ]]; then
      # Adding the first SSH exception is opt-in. Changing/removing an existing
      # remote access source remains a separate, reviewed migration.
      [[ -z $previous_source ]] && has_step ssh || die 'Changing a managed firewall SSH source requires a reviewed migration'
      expected=0
    fi
  fi
  if command -v ufw >/dev/null; then
    status=$(ufw status) || die 'Cannot inspect UFW; repair the firewall or reboot into the installed kernel before applying'
    count4=$(grep -c '^### tuple ###' /etc/ufw/user.rules 2>/dev/null || true)
    count6=$(grep -c '^### tuple ###' /etc/ufw/user6.rules 2>/dev/null || true)
    if [[ ${count4:-0} != 0 || ${count6:-0} != 0 ]] || grep -qx 'Status: active' <<< "$status"; then
      # Adopt only our earlier VM firewall or a previously confirmed runner policy.
      if [[ ! -f $state/ssh-source ]]; then
        [[ -f /var/lib/aska-security/ssh-source && $(cat /var/lib/aska-security/ssh-source) == "$ssh_source" ]] || die 'Existing unmanaged UFW policy; review it rather than overwriting it'
      fi
      [[ $count4 == "$expected" && ${count6:-0} == 0 ]] || die 'Additional firewall rules need manual review'
      if ((expected)); then
        ufw show added | grep -Fq "from $ssh_source to any port 22" || die 'Existing firewall rule differs from this preset'
      fi
    fi
  fi
}

root_preflight() {
  [[ ! -d /usr/share/omarchy ]] || die 'Apply targets fresh Arch; refusing to reconfigure an Omarchy installation'
  if [[ $mode == apply ]]; then
    [[ -d /usr/lib/modules/$(uname -r) ]] || die 'Running kernel modules are unavailable. Reboot into the installed kernel, then rerun preview and apply; no access policy changes were made'
  fi
  [[ ! -L $state && ! -L /etc/sudoers.d ]] || die 'Refusing symlinked managed configuration directories'
  if [[ -f $state/admin ]]; then
    [[ $(cat "$state/admin") == "$admin_user" ]] || die 'Changing the managed admin requires a reviewed access migration'
  fi
  local service status config
  if has_step ssh; then
    [[ ! -L /etc/ssh && ! -L /etc/ssh/sshd_config.d ]] || die 'Refusing symlinked SSH configuration directories'
    for config in /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf; do
      [[ -f $config ]] || continue
      if grep -Eiq '^[[:space:]]*Match[[:space:]]' "$config"; then
        die "Custom SSH Match blocks require review before bootstrap: $config"
      fi
    done
  fi
  for service in sshd ufw; do
    if [[ $service == sshd ]] && ! has_step ssh; then continue; fi
    if [[ $service == ufw ]] && ! has_step firewall; then continue; fi
    status=$(systemctl is-enabled "$service.service" 2>/dev/null || true)
    [[ $status != masked && $status != masked-runtime ]] || die "Unmask $service only after reviewing why it was masked"
  done
  if [[ $admin_exists == false || $(passwd -S "$admin_user" | awk '{print $2}') != P ]]; then
    if [[ $mode == apply ]]; then
      [[ -t 0 && -t 1 ]] || die 'Set the admin password interactively first, or run apply in a terminal; no password CLI option is accepted'
    else
      printf 'Admin password will need to be set interactively during apply.\n'
    fi
  fi
  if command -v visudo >/dev/null; then visudo -cf /etc/sudoers; fi
  if has_step ssh && command -v sshd >/dev/null && compgen -G '/etc/ssh/ssh_host_*_key' >/dev/null; then
    local ports
    ports=$(sshd -T 2>/dev/null | awk 'tolower($1)=="port" {print $2}') || die 'Repair the existing sshd configuration before bootstrap'
    [[ $ports == 22 ]] || die 'This preset supports SSH on port 22; review a custom-port migration separately'
  fi
  if has_step firewall; then firewall_preflight; fi
  if has_step desktop; then desktop_preflight; fi
}

configure_admin() {
  if [[ $admin_exists == false ]]; then
    useradd --create-home --user-group --shell /bin/bash "$admin_user"
  fi
  [[ ! -L $admin_home ]] || die 'Refusing symlinked admin home'
  [[ $(stat -c %U "$admin_home") == "$admin_user" ]] || die 'Admin home has an unexpected owner'
  chmod 0700 "$admin_home"
  if has_step ssh; then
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
  fi
  if [[ $(passwd -S "$admin_user" | awk '{print $2}') != P ]]; then
    passwd "$admin_user"
  fi
  [[ $(passwd -S "$admin_user" | awk '{print $2}') == P ]] || die 'Admin needs a usable login and sudo password'
  install -d -m 0750 /etc/sudoers.d
  printf '%s ALL=(ALL:ALL) ALL\n' "$admin_user" > "/etc/sudoers.d/10-$admin_user"
  chmod 0440 "/etc/sudoers.d/10-$admin_user"
  visudo -cf /etc/sudoers
  sudo -l -U "$admin_user" >/dev/null || die 'Sudo policy does not include the admin rule; check sudoers includes'
}

configure_ssh() {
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
  verify_access
  systemctl enable --now sshd.service
  systemctl reload sshd.service
}

configure_firewall() {
  if has_step ssh; then
    ufw allow in proto tcp from "$ssh_source" to any port 22 comment 'Aska admin SSH'
  fi
  sed -i 's/^IPV6=.*/IPV6=yes/' /etc/default/ufw
  ufw default deny incoming
  ufw default allow outgoing
  ufw default deny routed
  ufw logging low
  ufw --force enable
  systemctl enable --now ufw.service
}

configure_guest_agent() {
  if [[ -e /dev/virtio-ports/org.qemu.guest_agent.0 ]]; then
    systemctl start qemu-guest-agent.service
  else
    printf 'Guest agent installed; it will activate when the hypervisor supplies its virtio channel.\n'
  fi
}

verify_ssh_policy() {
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

verify_access() {
  local sudo_policy
  if has_step ssh; then verify_ssh_policy; fi
  [[ $(passwd -S "$admin_user" | awk '{print $2}') == P ]] || die 'Admin password is not usable'
  [[ $(stat -c '%U:%a' "$admin_home") == "$admin_user:700" ]] || die 'Admin home permissions differ'
  if has_step ssh; then
    ssh-keygen -lf "$admin_home/.ssh/authorized_keys" >/dev/null || die 'No valid admin public key'
    [[ $(stat -c '%U:%a' "$admin_home/.ssh") == "$admin_user:700" ]] || die 'Admin SSH directory permissions differ'
    [[ $(stat -c '%U:%a' "$admin_home/.ssh/authorized_keys") == "$admin_user:600" ]] || die 'Admin key permissions differ'
  fi
  [[ $(cat "/etc/sudoers.d/10-$admin_user") == "$admin_user ALL=(ALL:ALL) ALL" ]] || die 'Admin sudo rule differs'
  [[ $(stat -c %a "/etc/sudoers.d/10-$admin_user") == 440 ]] || die 'Admin sudo permissions differ'
  visudo -cf /etc/sudoers
  sudo_policy=$(sudo -l -U "$admin_user")
  [[ $sudo_policy != *NOPASSWD:* ]] || die 'Existing NOPASSWD sudo grants for the admin need manual review'
}

verify_firewall() {
  local status tool expected=0
  if has_step ssh; then expected=1; fi
  status=$(ufw status verbose)
  printf '%s\n' "$status"
  grep -qx 'Status: active' <<< "$status" || die 'UFW is inactive'
  grep -qx 'IPV6=yes' /etc/default/ufw || die 'UFW IPv6 filtering is disabled'
  grep -qx 'DEFAULT_FORWARD_POLICY="DROP"' /etc/default/ufw || die 'Routed default differs'
  grep -Eq 'Default: deny \(incoming\), allow \(outgoing\), (deny|disabled) \(routed\)' <<< "$status" || die 'Firewall defaults differ'
  [[ $(grep -c '^### tuple ###' /etc/ufw/user.rules || true) == "$expected" ]] || die 'Unexpected IPv4 user rules'
  [[ $(grep -c '^### tuple ###' /etc/ufw/user6.rules || true) == 0 ]] || die 'Unexpected IPv6 user rules'
  if has_step ssh; then
    ufw show added | grep -Fq "from $ssh_source to any port 22" || die 'Admin SSH exception differs'
  fi
  for tool in iptables ip6tables; do
    "$tool" -S INPUT | grep -qx -- '-P INPUT DROP'
    "$tool" -S FORWARD | grep -qx -- '-P FORWARD DROP'
    "$tool" -S OUTPUT | grep -qx -- '-P OUTPUT ACCEPT'
  done
  systemctl is-enabled ufw.service
  systemctl is-active ufw.service
}

verify_setup() {
  local package
  for package in "${packages[@]}"; do pacman -Q "$package"; done
  verify_access
  if has_step ssh; then
    systemctl is-enabled sshd.service
    systemctl is-active sshd.service
  fi
  if has_step firewall; then verify_firewall; fi
  if has_step guest-agent && [[ -e /dev/virtio-ports/org.qemu.guest_agent.0 ]]; then
    systemctl is-active qemu-guest-agent.service
  fi
  if has_step desktop; then verify_desktop; fi
  printf 'Bootstrap checks passed.\n'
  printf 'Only the selected primary user is managed; other accounts and sudo grants were preserved.\n'
}
