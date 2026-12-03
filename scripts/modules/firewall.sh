#!/usr/bin/env bash

module_firewall_plan() {
  printf '  - Enable UFW IPv4/IPv6: deny incoming/routed, allow outgoing.\n'
  if has_step ssh; then printf '  - Allow incoming TCP/22 from %s only.\n' "$ssh_source"; fi
}

module_firewall_preflight() {
  local status
  case $1 in
    options)
      if has_step ssh; then
        [[ -n $ssh_source ]] || die 'security with ssh requires --ssh-from IPV4'
      fi
      ;;
    privileged)
      status=$(systemctl is-enabled ufw.service 2>/dev/null || true)
      [[ $status != masked && $status != masked-runtime ]] || die 'Unmask ufw only after reviewing why it was masked'
      module_firewall_check_policy
      ;;
  esac
}

module_firewall_backup() {
  local relative
  for relative in etc/default/ufw etc/ufw/ufw.conf etc/ufw/user.rules etc/ufw/user6.rules; do save_file "$relative"; done
  save_service ufw
  save_recovery before-files module_firewall_restore_before_files
  save_recovery before-service module_firewall_restore_before_service
}

# Captured recovery functions accept transaction path, then optional service.
# They must use only their arguments, saved files, and installed system commands.
module_firewall_restore_before_files() {
  local failed=0
  # A broken firewall must not prevent restoring SSH and sudo access.
  ufw --force disable || failed=1
  systemctl stop ufw.service || failed=1
  return "$failed"
}

module_firewall_restore_before_service() {
  if [[ $2 == ufw ]] && grep -qx 'ENABLED=yes' /etc/ufw/ufw.conf; then
    ufw --force enable
  fi
}

module_firewall_check_policy() {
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

module_firewall_configure() {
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

module_firewall_verify() {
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
  module_unit_report ufw.service enabled
  module_unit_report ufw.service active
}
