#!/usr/bin/env bash
source "$project_dir/scripts/lib/config-files.sh"
source "$project_dir/scripts/lib/boot-entries.sh"
# Uses swap-file helpers; module_requires places swap-file first.

module_hibernate_dropin=etc/mkinitcpio.conf.d/90-aska-resume.conf

module_hibernate_sources() {
  module_config_require_source "$project_dir/config/hibernate/mkinitcpio-resume.conf"
}

# Effective mkinitcpio HOOKS without Aska's drop-in, sourced as mkinitcpio does.
module_hibernate_hooks() {
  bash -c 'set -e
    source /etc/mkinitcpio.conf
    for file in /etc/mkinitcpio.conf.d/*.conf; do
      [[ -f $file && $file != /etc/mkinitcpio.conf.d/90-aska-resume.conf ]] || continue
      source "$file"
    done
    printf "%s\n" "${HOOKS[@]}"'
}

# systemd: the initramfs resumes natively from the HibernateLocation EFI
# variable, so boot entries stay untouched. udev: busybox images need the
# resume hook plus resume= and resume_offset= on the kernel command line.
module_hibernate_kind() {
  local hooks
  hooks=$(module_hibernate_hooks) || return 1
  if grep -qx systemd <<< "$hooks"; then
    printf 'systemd\n'
  elif grep -qx udev <<< "$hooks" && grep -qx filesystems <<< "$hooks"; then
    printf 'udev\n'
  else
    return 1
  fi
}

module_hibernate_tokens() {
  local path uuid offset
  path=$(module_swap_file_path) || return 1
  [[ -f $path ]] || return 1
  uuid=$(findmnt -no UUID -T "$path") || return 1
  offset=$(module_swap_file_resume_offset "$path") || return 1
  [[ -n $uuid && $offset =~ ^[0-9]+$ ]] || return 1
  printf 'resume=UUID=%s resume_offset=%s\n' "$uuid" "$offset"
}

# Prints the entry's resume tokens, if any.
module_hibernate_entry_tokens() {
  boot_entries_tokens "$1" '^resume(_offset)?='
}

# "kernel<TAB>image<TAB>type" per mkinitcpio preset, from its default build,
# wherever the images live (/boot, /efi or a unified kernel image).
module_hibernate_presets() {
  local preset
  for preset in /etc/mkinitcpio.d/*.preset; do
    [[ -f $preset ]] || continue
    bash -c 'source "$1"
      if [[ -n ${default_uki:-} ]]; then type=uki image=$default_uki; else type=image image=${default_image:-}; fi
      [[ -n ${ALL_kver:-} && -n $image ]] && printf "%s\t%s\t%s\n" "$ALL_kver" "$image" "$type"' _ "$preset"
  done
}

module_hibernate_images() {
  module_hibernate_presets | cut -f2
}

# Refuse before any change when nothing could be verified afterwards.
module_hibernate_check_images() {
  local kernel image type found=0
  while IFS=$'\t' read -r kernel image type; do
    [[ -f $image ]] || die "mkinitcpio preset image is missing: $image"
    [[ $1 != udev || $type != uki ]] ||
      die 'Unified kernel images embed their command line; add resume= to /etc/kernel/cmdline manually instead'
    found=1
  done < <(module_hibernate_presets)
  ((found)) || die 'No mkinitcpio preset in /etc/mkinitcpio.d names an image to verify'
}

module_hibernate_plan() {
  local kind
  printf '  - Hibernation (suspend-to-disk) into the swap file.\n'
  if ! kind=$(module_hibernate_kind 2>/dev/null); then
    printf '  - BLOCKER: cannot read a supported mkinitcpio HOOKS configuration.\n'
    return 0
  fi
  if [[ $kind == systemd ]]; then
    printf '  - The systemd initramfs resumes through UEFI; boot entries and images stay unchanged.\n'
  else
    printf '  - Add the resume hook through %s and rebuild initramfs images.\n' "/$module_hibernate_dropin"
    printf '  - Add resume= and resume_offset= to systemd-boot entries for this root; reboot before hibernating.\n'
  fi
  printf '  - The hibernation image holds RAM contents, including unlocked secrets, unencrypted on disk.\n'
}

module_hibernate_preflight() {
  local kind version files entry tokens current images image needed free boot generator loader
  case $1 in
    unprivileged)
      files=$(module_hibernate_sources) || return 1
      [[ -d /sys/firmware/efi ]] || die 'hibernate requires UEFI boot'
      grep -qw disk /sys/power/state || die 'This kernel does not offer suspend-to-disk'
      if [[ -r /sys/kernel/security/lockdown ]] && ! grep -q '\[none\]' /sys/kernel/security/lockdown; then
        die 'Kernel lockdown is active (Secure Boot); it blocks hibernation'
      fi
      if has_step hardware-nvidia || pacman -Q nvidia-utils >/dev/null 2>&1; then
        die 'hibernate is not yet supported with NVIDIA drivers (video memory preservation is unvalidated)'
      fi
      ;;
    privileged)
      files=$(module_hibernate_sources) || return 1
      module_config_check_files "$module_hibernate_dropin"
      [[ ! -e /$module_hibernate_dropin ]] ||
        cmp -s "$project_dir/config/hibernate/mkinitcpio-resume.conf" "/$module_hibernate_dropin" ||
        die "Existing /$module_hibernate_dropin needs review before hibernate"
      for generator in dracut booster; do
        ! pacman -Q "$generator" >/dev/null 2>&1 || die "hibernate supports mkinitcpio only; $generator is installed"
      done
      [[ -f /etc/mkinitcpio.conf ]] || die 'hibernate requires mkinitcpio (/etc/mkinitcpio.conf is missing)'
      kind=$(module_hibernate_kind) ||
        die 'mkinitcpio HOOKS need systemd, or udev with filesystems, for hibernation'
      module_hibernate_check_images "$kind"
      if [[ $kind == systemd ]]; then
        version=$(systemctl --version | awk 'NR == 1 { print $2 }')
        [[ $version =~ ^[0-9]+$ ]] && ((version >= 255)) ||
          die 'Native resume through UEFI needs systemd 255 or newer'
        return 0
      fi
      loader=/sys/firmware/efi/efivars/LoaderInfo-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f
      [[ -r $loader ]] && tr -d '\0' < "$loader" | grep -q 'systemd-boot' ||
        die 'udev-based initramfs hibernation requires booting with systemd-boot'
      [[ ! -e /etc/kernel/cmdline ]] ||
        die 'Boot entries are generated from /etc/kernel/cmdline; add resume= there manually instead'
      boot=$(boot_entries_path) || die 'Cannot locate the systemd-boot boot path'
      entry=$(boot_entries_for_root) || true
      [[ -n $entry ]] || die "No systemd-boot entry in $boot/loader/entries boots this root"
      tokens=$(module_hibernate_tokens 2>/dev/null) || tokens=
      while IFS= read -r entry; do
        current=$(module_hibernate_entry_tokens "$entry") || die "Cannot read boot entry $entry"
        # An appended parameter after a CRLF line end would not reach the kernel.
        ! grep -q $'\r' "$entry" || die "CRLF line ends in $entry need review before hibernate"
        [[ -z $current || $current == "$tokens" ]] ||
          die "Existing resume parameters in $entry need review before hibernate"
      done < <(boot_entries_for_root)
      # mkinitcpio -P rewrites the default and fallback image of every preset.
      images=$(module_hibernate_images | xargs -d '\n' stat -c %s | awk '{ s += 2 * $1 } END { print s + 0 }')
      image=$(module_hibernate_images | head -n 1)
      needed=$((images + 67108864))
      free=$(df -B1 --output=avail "${image%/*}" | tail -n 1 | tr -d ' ')
      ((free >= needed)) ||
        die "Rebuilding initramfs images needs $((needed / 1048576)) MiB free in ${image%/*}; $((free / 1048576)) MiB is available"
      ;;
  esac
}

module_hibernate_backup() {
  local kind rebuild=no
  kind=$(module_hibernate_kind)
  save_file "$module_hibernate_dropin"
  [[ $kind != udev || -e /$module_hibernate_dropin ]] || rebuild=yes
  printf 'kind=%s\nrebuild=%s\n' "$kind" "$rebuild" > "$transaction/hibernate-state"
  : > "$transaction/hibernate-entries"
  save_recovery before-files module_hibernate_restore_entries
  save_recovery after-files module_hibernate_restore_images
}

# Remove only the exact tokens this transaction appended, each with the one
# separator before it. Everything else in the entry stays byte for byte.
module_hibernate_restore_entries() {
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
  done < "$transaction/hibernate-entries"
  return "$failed"
}

module_hibernate_restore_images() {
  local transaction=$1
  grep -qx 'rebuild=yes' "$transaction/hibernate-state" || return 0
  # The drop-in was restored as absent before this phase.
  mkinitcpio -P
}

module_hibernate_configure() {
  local files kind kernel image type test_dir tokens entry
  files=$(module_hibernate_sources) || return 1
  kind=$(module_hibernate_kind)
  install -D -m 0644 "$project_dir/config/hibernate/mkinitcpio-resume.conf" "/$module_hibernate_dropin"
  [[ $kind == udev ]] || return 0
  if grep -qx 'rebuild=yes' "$transaction/hibernate-state"; then
    # Build every kernel's image outside the boot partition first, so a broken
    # configuration fails before the installed images are replaced.
    test_dir=$(mktemp -d /var/tmp/aska-initramfs.XXXXXXXX)
    while IFS=$'\t' read -r kernel image type; do
      mkinitcpio -k "$kernel" -g "$test_dir/test.img" || { rm -rf -- "$test_dir"; die "Test initramfs build failed for $kernel"; }
    done < <(module_hibernate_presets)
    rm -rf -- "$test_dir"
    mkinitcpio -P
  fi
  tokens=$(module_hibernate_tokens) || die 'Cannot determine the swap file resume location'
  while IFS= read -r entry; do
    [[ -z $(module_hibernate_entry_tokens "$entry") ]] || continue
    # Record first: stripping tokens that were never written leaves the entry as it is.
    printf '%s\t%s\n' "$entry" "$tokens" >> "$transaction/hibernate-entries"
    boot_entries_append "$entry" "$tokens"
  done < <(boot_entries_for_root)
}

module_hibernate_verify() {
  local files kind image tokens entry found=0 can
  files=$(module_hibernate_sources) || return 1
  cmp -s "$project_dir/config/hibernate/mkinitcpio-resume.conf" "/$module_hibernate_dropin" ||
    die "Hibernate initramfs drop-in differs: /$module_hibernate_dropin"
  [[ $(stat -c '%u:%a' "/$module_hibernate_dropin") == 0:644 ]] || die 'Hibernate drop-in ownership or permissions differ'
  grep -qw disk /sys/power/state || die 'This kernel does not offer suspend-to-disk'
  kind=$(module_hibernate_kind) || die 'mkinitcpio HOOKS no longer support hibernation'
  while IFS= read -r image; do
    found=1
    if [[ $kind == systemd ]]; then
      lsinitcpio "$image" | grep -q 'systemd-hibernate-resume' ||
        die "Initramfs lacks systemd hibernation resume: $image"
    else
      lsinitcpio "$image" | grep -qx 'hooks/resume' || die "Initramfs lacks the resume hook: $image"
    fi
  done < <(module_hibernate_images)
  ((found)) || die 'No initramfs images found to verify'
  if [[ $kind == udev ]]; then
    # A swap file moved by Btrfs balance or recreation needs a new offset.
    tokens=$(module_hibernate_tokens) || die 'Cannot determine the swap file resume location'
    while IFS= read -r entry; do
      [[ $(module_hibernate_entry_tokens "$entry") == "$tokens" ]] ||
        die "Boot entry resume parameters are stale or missing: $entry (expected $tokens)"
    done < <(boot_entries_for_root)
    if [[ " $(cat /proc/cmdline) " != *" ${tokens% *} "* || " $(cat /proc/cmdline) " != *" ${tokens#* } "* ]]; then
      printf 'Hibernation configured; reboot before the first hibernation.\n'
    fi
  fi
  # Informational: logind answers no while used memory exceeds free swap.
  can=$(busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager CanHibernate 2>/dev/null) || can=unknown
  printf 'logind CanHibernate: %s\n' "${can#s }"
}
