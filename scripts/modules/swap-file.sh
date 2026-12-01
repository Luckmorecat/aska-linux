#!/usr/bin/env bash
# A RAM-sized swap file on the root filesystem, activated by an Aska-owned swap
# unit rather than an fstab line, so recovery never rewrites a shared file.

module_swap_file_fstype() {
  findmnt -no FSTYPE /
}

module_swap_file_path() {
  case $(module_swap_file_fstype) in
    btrfs) printf '/swap/swapfile\n' ;;
    ext4) printf '/swapfile\n' ;;
    *) return 1 ;;
  esac
}

# systemd-escape --path --suffix=swap of the path above.
module_swap_file_unit() {
  case $(module_swap_file_fstype) in
    btrfs) printf 'swap-swapfile.swap\n' ;;
    ext4) printf 'swapfile.swap\n' ;;
    *) return 1 ;;
  esac
}

module_swap_file_unit_content() {
  printf '# Managed by Aska swap-file.\n[Unit]\nDescription=Aska swap file\n\n'
  printf '[Swap]\nWhat=%s\nPriority=10\n\n[Install]\nWantedBy=swap.target\n' "$1"
}

module_swap_file_owned() {
  local path unit
  path=$(module_swap_file_path) && unit=$(module_swap_file_unit) || return 1
  [[ -f /etc/systemd/system/$unit && ! -L /etc/systemd/system/$unit ]] &&
    cmp -s <(module_swap_file_unit_content "$path") "/etc/systemd/system/$unit"
}

# Whole GiB, rounded up, so the file can hold a hibernation image of all RAM.
module_swap_file_gib() {
  awk '$1 == "MemTotal:" { print int(($2 + 1048575) / 1048576) }' /proc/meminfo
}

module_swap_file_free_bytes() {
  if [[ $(module_swap_file_fstype) == btrfs ]]; then
    btrfs filesystem usage -b / | awk '/Free \(estimated\):/ { print $3; exit }'
  else
    df -B1 --output=avail / | tail -n 1 | tr -d ' '
  fi
}

# Physical offset of the file's first page, in PAGE_SIZE units, for resume_offset.
module_swap_file_resume_offset() {
  local path=$1 block page physical
  if [[ $(module_swap_file_fstype) == btrfs ]]; then
    btrfs inspect-internal map-swapfile -r "$path"
    return
  fi
  block=$(stat -f -c %S "$path")
  page=$(getconf PAGESIZE)
  physical=$(filefrag -v "$path" | awk '$1 == "0:" { sub(/\.\./, "", $4); print $4; exit }')
  [[ $physical =~ ^[0-9]+$ ]] || return 1
  printf '%s\n' $((physical * block / page))
}

# Root preflight runs before packages are installed; btrfs-progs is not in the
# manifest so ext4 roots stay lean, and every Btrfs root needs it anyway.
module_swap_file_require_tools() {
  if [[ $1 == /swap/* ]]; then
    command -v btrfs >/dev/null ||
      die 'A Btrfs root needs btrfs-progs for its swap file; install it with pacman -S btrfs-progs, then rerun'
  fi
}

module_swap_file_plan() {
  local path size
  if ! path=$(module_swap_file_path); then
    printf '  - Swap file: unsupported root filesystem %s (Btrfs or ext4 required).\n' "$(module_swap_file_fstype)"
    return 0
  fi
  if [[ -f $path ]] && module_swap_file_owned; then
    size=$(($(stat -c %s "$path") / 1073741824))
    printf '  - Keep the existing %s GiB Aska swap file at %s (priority 10).\n' "$size" "$path"
    if ((size < $(module_swap_file_gib))); then
      printf '    It is smaller than RAM now; hibernation can fail. See docs/swap.md to recreate it.\n'
    fi
  elif [[ -e $path || -L $path ]]; then
    printf '  - BLOCKER: existing %s is not managed by Aska; review or remove it first.\n' "$path"
  else
    printf '  - Create a %s GiB swap file at %s and activate it at priority 10.\n' "$(module_swap_file_gib)" "$path"
    [[ $path != /swap/* ]] || printf '    It lives in a /swap Btrfs subvolume, so snapshots of / exclude it.\n'
  fi
}

module_swap_file_preflight() {
  local path unit needed free devices
  case $1 in
    unprivileged)
      path=$(module_swap_file_path) ||
        die "swap-file supports Btrfs or ext4 root filesystems, not $(module_swap_file_fstype)"
      module_swap_file_require_tools "$path"
      ;;
    privileged)
      path=$(module_swap_file_path) ||
        die "swap-file supports Btrfs or ext4 root filesystems, not $(module_swap_file_fstype)"
      module_swap_file_require_tools "$path"
      unit=$(module_swap_file_unit)
      [[ ! -L /etc/systemd/system/$unit ]] || die "Refusing symlinked swap unit: /etc/systemd/system/$unit"
      if [[ -e /etc/systemd/system/$unit ]] && ! module_swap_file_owned; then
        die "Existing /etc/systemd/system/$unit needs review before swap-file"
      fi
      if awk -v path="$path" '$1 !~ /^#/ && $1 == path { found = 1 } END { exit !found }' /etc/fstab; then
        die "$path is already listed in /etc/fstab; remove that line or skip swap-file"
      fi
      if module_swap_file_owned && [[ -f $path && ! -L $path ]]; then
        return 0
      fi
      [[ ! -e $path && ! -L $path ]] || die "Existing $path is not managed by Aska; review it before swap-file"
      if [[ $path == /swap/* ]]; then
        [[ ! -e /swap && ! -L /swap ]] || die 'Existing /swap is not managed by Aska; review it before swap-file'
        # Btrfs swap files require a single device and the single data profile.
        devices=$(btrfs filesystem show / | grep -c 'devid') || true
        [[ $devices == 1 ]] || die 'swap-file requires a single-device Btrfs root filesystem'
        btrfs filesystem df -b / | grep -q '^Data, single:' ||
          die 'swap-file requires the single Btrfs data profile'
      fi
      needed=$(($(module_swap_file_gib) * 1073741824 * 11 / 10))
      free=$(module_swap_file_free_bytes)
      [[ $free =~ ^[0-9]+$ ]] || die 'Cannot determine free space on the root filesystem'
      ((free >= needed)) ||
        die "swap-file needs $((needed / 1048576)) MiB free on / for a RAM-sized file; $((free / 1048576)) MiB is available"
      ;;
  esac
}

module_swap_file_backup() {
  local path unit created=no subvolume=
  path=$(module_swap_file_path)
  unit=$(module_swap_file_unit)
  save_file "etc/systemd/system/$unit"
  if [[ ! -e $path ]]; then
    created=yes
    [[ $path != /swap/* || -e /swap ]] || subvolume=/swap
  fi
  printf 'unit=%s\npath=%s\ncreated=%s\nsubvolume=%s\n' "$unit" "$path" "$created" "$subvolume" \
    > "$transaction/swap-file-state"
  save_recovery before-files module_swap_file_restore
  save_recovery after-files module_swap_file_reload
}

# Removes only a file and subvolume this transaction created; a file kept from
# an earlier apply stays active. Recovery must not depend on the checkout.
module_swap_file_restore() {
  local transaction=$1 key value unit= path= created= subvolume= used available
  while IFS='=' read -r key value; do
    case $key in
      unit) unit=$value ;;
      path) path=$value ;;
      created) created=$value ;;
      subvolume) subvolume=$value ;;
    esac
  done < "$transaction/swap-file-state"
  [[ $created == yes && $path == /* && $unit == *.swap ]] || return 0
  if awk -v path="$path" '$1 == path { found = 1 } END { exit !found }' /proc/swaps; then
    used=$(awk -v path="$path" '$1 == path { print $4 }' /proc/swaps)
    available=$(awk '$1 == "MemAvailable:" { print $2 }' /proc/meminfo)
    if ((used > available)); then
      printf '%s holds %s KiB of swapped pages but only %s KiB of RAM is available; free memory, then rerun rollback.\n' "$path" "$used" "$available" >&2
      return 1
    fi
  fi
  if [[ -f /etc/systemd/system/$unit ]]; then
    systemctl disable --now "$unit" || return 1
  fi
  if awk -v path="$path" '$1 == path { found = 1 } END { exit !found }' /proc/swaps; then
    swapoff "$path" || return 1
  fi
  rm -f -- "$path" || return 1
  if [[ -n $subvolume && -d $subvolume ]]; then
    btrfs subvolume delete "$subvolume" || return 1
  fi
}

module_swap_file_reload() {
  systemctl daemon-reload
}

module_swap_file_configure() {
  local path unit
  path=$(module_swap_file_path)
  unit=$(module_swap_file_unit)
  if [[ ! -e $path ]]; then
    if [[ $path == /swap/* ]]; then
      [[ -e /swap ]] || btrfs subvolume create /swap
      # mkswapfile sets NOCOW, disables compression and preallocates.
      btrfs filesystem mkswapfile --size "$(module_swap_file_gib)g" --uuid clear "$path"
    else
      mkswap --file "$path" --size "$(module_swap_file_gib)G" --uuid clear
    fi
  fi
  chown root:root "$path"
  chmod 0600 "$path"
  module_swap_file_unit_content "$path" > "/etc/systemd/system/$unit.aska-new"
  chmod 0644 "/etc/systemd/system/$unit.aska-new"
  mv -T -- "/etc/systemd/system/$unit.aska-new" "/etc/systemd/system/$unit"
  systemctl daemon-reload
  systemctl enable --now "$unit"
}

module_swap_file_verify() {
  local path unit priority
  path=$(module_swap_file_path) || die 'swap-file requires a Btrfs or ext4 root filesystem'
  unit=$(module_swap_file_unit)
  module_swap_file_owned || die "Swap unit differs: /etc/systemd/system/$unit"
  [[ $(stat -c '%u:%a' "/etc/systemd/system/$unit") == 0:644 ]] || die "Swap unit ownership or permissions differ: $unit"
  [[ -f $path && ! -L $path && $(stat -c '%u:%a' "$path") == 0:600 ]] ||
    die "Swap file must be a regular root-owned 0600 file: $path"
  if [[ $path == /swap/* ]]; then
    [[ $(lsattr "$path" | cut -d' ' -f1) == *C* ]] || die "Btrfs swap file must be NOCOW: $path"
  fi
  [[ $(systemctl is-enabled "$unit") == enabled ]] || die "$unit must be persistently enabled"
  priority=$(awk -v path="$path" '$1 == path { print $5 }' /proc/swaps)
  [[ $priority == 10 ]] || die "Swap file is not active at priority 10: $path"
}
