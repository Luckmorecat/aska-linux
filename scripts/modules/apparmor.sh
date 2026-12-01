#!/usr/bin/env bash
source "$project_dir/scripts/lib/boot-entries.sh"

# Security modules active in the running kernel, comma separated.
module_apparmor_running() {
  cat /sys/kernel/security/lsm
}

module_apparmor_kernel_support() {
  [[ -d /sys/module/apparmor ]]
}

module_apparmor_active() {
  local list
  list=$(module_apparmor_running 2>/dev/null) || return 1
  [[ ,$list, == *,apparmor,* ]]
}

# The lsm= parameter: the running kernel's modules plus apparmor. Building it
# from the running list keeps the kernel's own defaults when they change.
# capability is built in and never named; apparmor goes before bpf.
module_apparmor_lsm_token() {
  local list name placed=0
  local -a names=() result=()
  list=$(module_apparmor_running) || return 1
  [[ $list =~ ^[a-z0-9_]+(,[a-z0-9_]+)*$ ]] || return 1
  IFS=, read -ra names <<< "$list"
  for name in "${names[@]}"; do
    [[ $name != capability ]] || continue
    if [[ $name == apparmor ]]; then
      placed=1
    elif [[ $name == bpf && $placed == 0 ]]; then
      result+=(apparmor)
      placed=1
    fi
    result+=("$name")
  done
  ((placed)) || result+=(apparmor)
  (IFS=,; printf 'lsm=%s\n' "${result[*]}")
}

# missing: no security parameter; present: one lsm= that names apparmor;
# review: anything else, which Aska leaves to the user.
module_apparmor_entry_state() {
  local tokens
  # An unreadable entry, or CRLF line ends that would detach an appended token.
  if ! tokens=$(boot_entries_tokens "$1" '^(lsm|security|apparmor)=') || grep -q $'\r' "$1"; then
    printf 'review\n'
  elif [[ -z $tokens ]]; then
    printf 'missing\n'
  elif [[ $tokens =~ ^lsm=[a-z0-9_,]+$ && ,${tokens#lsm=}, == *,apparmor,* ]]; then
    printf 'present\n'
  else
    printf 'review\n'
  fi
}

# The entry systemd-boot started, without the EFI variable's attribute bytes.
module_apparmor_booted_entry() {
  tr -d '\0-\037' < /sys/firmware/efi/efivars/LoaderEntrySelected-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f
}

module_apparmor_booted_with_systemd_boot() {
  local variable=/sys/firmware/efi/efivars/LoaderInfo-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f
  [[ -r $variable ]] || return 1
  tr -d '\0' < "$variable" | grep -q 'systemd-boot'
}

module_apparmor_generated_cmdline() {
  [[ -e /etc/kernel/cmdline ]]
}

module_apparmor_cmdline() {
  cat /proc/cmdline
}

# Succeeds when the running kernel was started with apparmor named in lsm=.
module_apparmor_cmdline_names_apparmor() {
  local word
  for word in $(module_apparmor_cmdline); do
    [[ $word != lsm=* || ,${word#lsm=}, != *,apparmor,* ]] || return 0
  done
  return 1
}

# Root-only; the readable bit alone does not mean the read succeeds.
module_apparmor_profile_count() {
  wc -l 2>/dev/null < /sys/kernel/security/apparmor/profiles
}

# SELinux and Smack are exclusive with AppArmor: the first one listed wins.
module_apparmor_exclusive_other() {
  local list name
  list=$(module_apparmor_running 2>/dev/null) || return 1
  for name in selinux smack; do
    [[ ,$list, != *,$name,* ]] || { printf '%s\n' "$name"; return 0; }
  done
  return 1
}

module_apparmor_plan() {
  local token
  printf '  - Install AppArmor and enable apparmor.service; only programs that have a profile are confined.\n'
  if module_apparmor_active; then
    printf '  - AppArmor is already active in this kernel; boot entries stay unchanged.\n'
  elif token=$(module_apparmor_lsm_token 2>/dev/null); then
    printf '  - Add %s to systemd-boot entries for this root; AppArmor starts after a reboot.\n' "$token"
    printf '  - The rollback timer cannot test this change, because it takes effect only after that reboot.\n'
  else
    printf '  - BLOCKER: cannot read the active security modules from /sys/kernel/security/lsm.\n'
  fi
  if has_step docker; then
    printf '  - Docker applies its docker-default profile to containers once AppArmor is active.\n'
  fi
}

module_apparmor_preflight() {
  local status result=0 boot booted entry found=0 other
  case $1 in
    unprivileged)
      module_apparmor_kernel_support || die 'This kernel was built without AppArmor'
      ! other=$(module_apparmor_exclusive_other) ||
        die "The $other security module is active; it and AppArmor cannot run together"
      module_apparmor_active || module_apparmor_lsm_token >/dev/null 2>&1 ||
        die 'Cannot read the active security modules from /sys/kernel/security/lsm'
      ;;
    privileged)
      status=$(systemctl is-enabled apparmor.service 2>/dev/null) || result=$?
      case "$result:$status" in
        *:masked|*:masked-runtime) die 'Review masked apparmor.service before enabling AppArmor' ;;
      esac
      ! module_apparmor_active || return 0
      module_apparmor_booted_with_systemd_boot ||
        die 'apparmor can add its kernel parameter only when booted with systemd-boot; add lsm= to your boot loader manually instead'
      ! module_apparmor_generated_cmdline ||
        die 'Boot entries are generated from /etc/kernel/cmdline; add lsm= there manually instead'
      booted=$(module_apparmor_booted_entry 2>/dev/null) || booted=
      [[ -z $booted || $booted == *.conf ]] ||
        die "This system booted $booted, which is not an editable boot entry; add lsm= to its command line manually instead"
      boot=$(boot_entries_path) || die 'Cannot locate the systemd-boot boot path'
      while IFS= read -r entry; do
        found=1
        [[ $(module_apparmor_entry_state "$entry") != review ]] ||
          die "Unreadable entry, CRLF line ends, or existing lsm=, security= or apparmor= parameters in $entry need review before apparmor"
      done < <(boot_entries_for_root)
      ((found)) || die "No systemd-boot entry in $boot/loader/entries boots this root"
      ;;
  esac
}

module_apparmor_backup() {
  save_unit apparmor.service start
  : > "$transaction/apparmor-entries"
  save_recovery before-files module_apparmor_restore_entries
}

# Remove only the exact token this transaction appended, with the one
# separator before it. Everything else in the entry stays byte for byte.
module_apparmor_restore_entries() {
  local transaction=$1 entry tokens failed=0 temporary
  while IFS=$'\t' read -r entry tokens; do
    [[ -f $entry && ! -L $entry && -n $tokens ]] || continue
    temporary=$entry.aska-restore
    if awk -v tokens="$tokens" '
        function strip(line, token,    out, position, size, before, after) {
          out = ""; size = length(token)
          while ((position = index(line, token)) > 0) {
            before = substr(line, position - 1, 1); after = substr(line, position + size, 1)
            if (position > 1 && before ~ /[ \t]/ && (after == "" || after ~ /[ \t]/))
              out = out substr(line, 1, position - 2)
            else
              out = out substr(line, 1, position + size - 1)
            line = substr(line, position + size)
          }
          return out line
        }
        BEGIN { count = split(tokens, drop, " ") }
        $1 == "options" { line = $0; for (i = 1; i <= count; i++) line = strip(line, drop[i]); print line; next }
        { print }' "$entry" > "$temporary"; then
      # Best effort: FAT has no per-file mode or owner to copy.
      chmod --reference="$entry" "$temporary" 2>/dev/null || true
      chown --reference="$entry" "$temporary" 2>/dev/null || true
      sync "$temporary" && mv -T -- "$temporary" "$entry" || failed=1
    else
      rm -f -- "$temporary"
      failed=1
    fi
  done < "$transaction/apparmor-entries"
  return "$failed"
}

module_apparmor_configure() {
  local token entry state
  if module_apparmor_active; then
    systemctl enable --now apparmor.service
    return 0
  fi
  token=$(module_apparmor_lsm_token) || die 'Cannot read the active security modules from /sys/kernel/security/lsm'
  while IFS= read -r entry; do
    state=$(module_apparmor_entry_state "$entry")
    [[ $state != review ]] || die "Existing security parameters in $entry need review before apparmor"
    [[ $state == missing ]] || continue
    # Record first: stripping a token that was never written leaves the entry as it is.
    printf '%s\t%s\n' "$entry" "$token" >> "$transaction/apparmor-entries"
    boot_entries_append "$entry" "$token"
  done < <(boot_entries_for_root)
  # The unit's ConditionSecurity=apparmor holds only after the reboot.
  systemctl enable apparmor.service
}

module_apparmor_verify() {
  local enabled entry found=0 profiles
  enabled=$(systemctl is-enabled apparmor.service) && [[ $enabled == enabled ]] ||
    die 'apparmor.service must be persistently enabled'
  if module_apparmor_active; then
    systemctl is-active --quiet apparmor.service || die 'apparmor.service is not active'
    if profiles=$(module_apparmor_profile_count); then
      ((profiles > 0)) || die 'AppArmor is active but no profiles are loaded'
      printf 'AppArmor is active with %s profiles loaded.\n' "$profiles"
    else
      printf 'AppArmor is active.\n'
    fi
    return 0
  fi
  ! module_apparmor_cmdline_names_apparmor ||
    die 'The kernel was booted with apparmor in lsm= but AppArmor is not active'
  while IFS= read -r entry; do
    found=1
    [[ $(module_apparmor_entry_state "$entry") == present ]] ||
      die "Boot entry lacks an lsm= parameter that names apparmor: $entry"
  done < <(boot_entries_for_root)
  ((found)) || die 'No systemd-boot entry boots this root'
  printf 'AppArmor configured; reboot to activate it.\n'
}
