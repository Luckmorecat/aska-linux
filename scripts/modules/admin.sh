#!/usr/bin/env bash

module_admin_plan() {
  printf '  - Create or reuse %s; private home and password-protected sudo.\n' "$admin_user"
  if ! has_step ssh; then
    printf '  - Leave SSH packages, keys, configuration and services unmanaged.\n'
  fi
}

module_admin_preflight() {
  case $1 in
    options)
      [[ $admin_user =~ ^[a-z_][a-z0-9_-]{0,30}$ && $admin_user != root ]] || die 'Choose a regular primary user with --user NAME (root is not allowed)'
      # Admin is mandatory, so it can reject SSH options when SSH is unselected
      # without loading or inspecting the unselected SSH feature.
      if ! has_step ssh; then
        [[ -z $key_file && -z $ssh_source ]] || die 'SSH options require --preset ssh'
      fi
      ;;
    account) module_admin_read ;;
    privileged)
      [[ ! -L /etc/sudoers.d ]] || die 'Refusing symlinked managed configuration directories'
      if [[ -f $state/admin ]]; then
        [[ $(cat "$state/admin") == "$admin_user" ]] || die 'Changing the managed admin requires a reviewed access migration'
      fi
      if [[ $admin_exists == false || $(passwd -S "$admin_user" | awk '{print $2}') != P ]]; then
        if [[ $mode == apply ]]; then
          [[ -t 0 && -t 1 ]] || die 'Set the admin password interactively first, or run apply in a terminal; no password CLI option is accepted'
        else
          printf 'Admin password will need to be set interactively during apply.\n'
        fi
      fi
      if command -v visudo >/dev/null; then visudo -cf /etc/sudoers; fi
      ;;
  esac
}

module_admin_backup() {
  save_file "etc/sudoers.d/10-$admin_user"
  printf '%s\n' "etc/sudoers.d/10-$admin_user" "${state#/}/admin" >> "$transaction/retain-on-rollback"
  save_recovery after-files module_admin_restore_access
}

# A completed install has locked root. Keep its verified local administration
# route when manually restoring other configuration, including on first install.
module_admin_restore_access() {
  [[ $2 == completed ]] || return 0
  local user
  user=$(cat "$1/admin") || return 1
  [[ $user =~ ^[a-z_][a-z0-9_-]{0,30}$ && $user != root ]] || return 1
  [[ ! -L /etc/sudoers.d && ! -L /etc/sudoers.d/10-$user ]] || return 1
  install -d -m 0750 /etc/sudoers.d || return 1
  printf '%s ALL=(ALL:ALL) ALL\n' "$user" | install -m 0440 /dev/stdin "/etc/sudoers.d/10-$user" || return 1
  visudo -cf /etc/sudoers || return 1
  sudo -l -U "$user" >/dev/null || return 1
  printf '%s\n' "$user" > "$3/admin"
}

module_admin_read() {
  local record name password uid gid gecos shell
  admin_home=/home/$admin_user
  if record=$(getent passwd "$admin_user"); then
    IFS=: read -r name password uid gid gecos admin_home shell <<< "$record"
    ((uid >= 1000 && uid != 65534)) || die 'Choose a regular administrator account, not a system account'
    [[ $admin_home == /home/"$admin_user" ]] || die 'Existing admin needs a standard /home directory'
    [[ $shell == /* && -f $shell && -x $shell && $shell != */nologin && $shell != */false ]] &&
      grep -Fxq -- "$shell" /etc/shells || die "Admin needs an executable login shell listed in /etc/shells: $shell"
    if ((EUID == 0)); then
      setpriv --reuid="$uid" --regid="$gid" --init-groups -- /usr/bin/test -x "$shell" ||
        die "Admin cannot execute the configured login shell: $shell"
    fi
    admin_exists=true
  else
    admin_exists=false
  fi
  [[ ! -L $admin_home ]] || die 'Refusing symlinked admin home'
}

module_admin_configure() {
  if [[ $admin_exists == false ]]; then
    useradd --create-home --user-group --shell /bin/bash "$admin_user"
  fi
  [[ ! -L $admin_home ]] || die 'Refusing symlinked admin home'
  [[ $(stat -c %U "$admin_home") == "$admin_user" ]] || die 'Admin home has an unexpected owner'
  chmod 0700 "$admin_home"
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

module_admin_verify() {
  local sudo_policy
  # Package upgrades or account changes since preflight may invalidate the shell.
  module_admin_read
  [[ $admin_exists == true ]] || die 'Primary administrator account is missing'
  [[ $(passwd -S "$admin_user" | awk '{print $2}') == P ]] || die 'Admin password is not usable'
  [[ $(stat -c '%U:%a' "$admin_home") == "$admin_user:700" ]] || die 'Admin home permissions differ'
  [[ $(cat "/etc/sudoers.d/10-$admin_user") == "$admin_user ALL=(ALL:ALL) ALL" ]] || die 'Admin sudo rule differs'
  [[ $(stat -c %a "/etc/sudoers.d/10-$admin_user") == 440 ]] || die 'Admin sudo permissions differ'
  visudo -cf /etc/sudoers
  sudo_policy=$(sudo -l -U "$admin_user")
  [[ $sudo_policy != *NOPASSWD:* ]] || die 'Existing NOPASSWD sudo grants for the admin need manual review'
}
