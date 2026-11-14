#!/usr/bin/env bash
# Fixed role accounts. Local passwords and private SSH keys are never stored here.

require_accounts_selection() {
  if [[ -f $state/accounts ]] && ! has_step accounts; then
    die 'Accounts are already managed; include --preset accounts to preserve their access policy'
  fi
}

check_role_identity() {
  local user=$1 record name password uid gid gecos home shell group members other other_uid other_gid
  record=$(getent passwd "$user") || die "Missing account: $user"
  IFS=: read -r name password uid gid gecos home shell <<< "$record"
  ((uid >= 1000 && uid != 65534)) || die "Role is not a regular account: $user"
  [[ $home == /home/"$user" && ( $shell == /bin/bash || $shell == /usr/bin/bash ) ]] || die "Conflicting home or shell for $user"
  [[ $(id -gn "$user") == "$user" && $(id -G "$user") == "$gid" ]] || die "Unexpected group memberships for $user; review before applying"
  group=$(getent group "$gid") || die "Missing primary group for $user"
  IFS=: read -r name password gid members <<< "$group"
  [[ -z $members || $members == "$user" ]] || die "Shared primary group for $user"
  while IFS=: read -r other password other_uid other_gid gecos home shell; do
    [[ $other == "$user" || $other_uid != "$uid" ]] || die "UID for $user is shared by $other"
    [[ $other == "$user" || $other_gid != "$gid" ]] || die "Primary group for $user is shared by $other"
  done < <(getent passwd)
  [[ -d /home/$user && $(stat -c %U "/home/$user") == "$user" ]] || die "Unexpected home owner for $user"
}

check_role_paths() {
  local user=$1 path
  for path in "/home/$user" "/home/$user/.ssh" "/home/$user/.ssh/authorized_keys"; do
    [[ ! -L $path ]] || die "Refusing symlinked role path: $path"
    if [[ -e $path ]]; then
      [[ $(stat -c %U "$path") == "$user" ]] || die "Unexpected owner: $path"
      if [[ $path == */authorized_keys ]]; then
        [[ -f $path && $(stat -c %h "$path") == 1 ]] || die "Expected unshared regular key file: $path"
      else
        [[ -d $path ]] || die "Expected directory: $path"
      fi
    fi
  done
}

read_role_key() {
  local user=$1 file=$2
  local -a lines
  if [[ -n $file ]]; then
    [[ -f $file && -r $file ]] || die "Unreadable public key for $user"
    mapfile -t lines < <(sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' "$file")
    ((${#lines[@]} == 1)) || die "Supply exactly one public SSH key for $user"
    [[ ${lines[0]} =~ ^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521))[[:space:]][A-Za-z0-9+/=]+([[:space:]].*)?$ ]] || die "Expected a public SSH key for $user without authorized_keys options"
    if command -v ssh-keygen >/dev/null; then ssh-keygen -lf "$file" >/dev/null || die "Invalid public key for $user"; fi
    account_keys[$user]=${lines[0]}
  else
    file=/home/$user/.ssh/authorized_keys
    [[ -r $file && -s $file ]] || die "Supply --$user-key /path/to/public-key.pub (or use sudo to read existing keys)"
    ssh-keygen -lf "$file" >/dev/null || die "No valid public key for $user"
  fi
}

read_accounts() {
  local user
  [[ $admin_user != worker && $admin_user != hobby && $admin_user != gamer ]] || die 'Admin name conflicts with a role account'
  for user in worker hobby gamer; do
    if getent passwd "$user" >/dev/null; then
      check_role_paths "$user"
      check_role_identity "$user"
    else
      [[ ! -e /home/$user && ! -L /home/$user ]] || die "Unowned existing home for $user; review before applying"
      ! getent group "$user" >/dev/null || die "Existing group conflicts with new account $user"
    fi
  done
  read_role_key worker "$worker_key_file"
  read_role_key hobby "$hobby_key_file"
}

assert_no_sudo() {
  local user=$1 policy
  policy=$(sudo -n -l -U "$user" 2>&1) || die "Cannot inspect sudo policy for $user: $policy"
  # sudo -l may exit zero even when permission is denied. Fail closed on any
  # grants (including group/alias rules) or unexpected diagnostic output.
  [[ $policy == "User $user is not allowed to run sudo on "*. && $policy != *$'\n'* ]] || die "Unexpected sudo access for $user; review existing sudoers policy"
}

verify_admin_only_sudo() {
  local user password uid rest
  while IFS=: read -r user password uid rest; do
    if ((uid >= 1000 && uid != 65534)) && [[ $user != "$admin_user" ]]; then
      assert_no_sudo "$user"
    fi
  done < <(getent passwd)
}

accounts_preflight() {
  local user
  # Run again under the lock and after the package transaction.
  read_accounts
  if command -v sudo >/dev/null; then verify_admin_only_sudo; fi
  for user in worker hobby gamer; do
    if ! getent passwd "$user" >/dev/null || [[ $(passwd -S "$user" | awk '{print $2}') != P ]]; then
      if [[ $mode == apply ]]; then
        [[ -t 0 && -t 1 ]] || die "Run apply in a terminal to set the local password for $user"
      else
        printf 'Local password for %s will be set interactively during apply.\n' "$user"
      fi
    fi
  done
}

configure_accounts() {
  local user home key
  for user in worker hobby gamer; do
    if ! getent passwd "$user" >/dev/null; then
      useradd --create-home --user-group --shell /bin/bash "$user"
    fi
    # Refuse inherited grants before enabling a new account with a password/key.
    assert_no_sudo "$user"
    home=/home/$user
    check_role_paths "$user"
    check_role_identity "$user"
    chmod 0700 "$home"
    if [[ $user != gamer ]]; then
      install -d -o "$user" -g "$user" -m 0700 "$home/.ssh"
      key=${account_keys[$user]:-}
      if [[ -n $key ]]; then
        if [[ ! -f $home/.ssh/authorized_keys ]] || ! grep -Fxq -- "$key" "$home/.ssh/authorized_keys"; then
          printf '\n%s\n' "$key" >> "$home/.ssh/authorized_keys"
        fi
      fi
      chown "$user:$user" "$home/.ssh/authorized_keys"
      chmod 0600 "$home/.ssh/authorized_keys"
    fi
    if [[ $(passwd -S "$user" | awk '{print $2}') != P ]]; then
      printf 'Set the local password for %s:\n' "$user"
      passwd "$user"
    fi
  done
  verify_accounts
}

verify_accounts() {
  local user home
  for user in worker hobby gamer; do
    home=/home/$user
    check_role_paths "$user"
    check_role_identity "$user"
    [[ $(stat -c '%U:%a' "$home") == "$user:700" ]] || die "Home is not private for $user"
    [[ $(passwd -S "$user" | awk '{print $2}') == P ]] || die "No usable local password for $user"
    if [[ $user != gamer ]]; then
      [[ $(stat -c '%U:%a' "$home/.ssh") == "$user:700" ]] || die "SSH directory permissions differ for $user"
      [[ $(stat -c '%U:%a' "$home/.ssh/authorized_keys") == "$user:600" ]] || die "SSH key permissions differ for $user"
      ssh-keygen -lf "$home/.ssh/authorized_keys" >/dev/null || die "No valid key for $user"
    fi
  done
  verify_admin_only_sudo
}
