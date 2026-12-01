#!/usr/bin/env bash
# CPU microcode is loaded early by the initramfs. This module only installs the
# vendor package. It never edits mkinitcpio.conf or boot loader entries.

# Set microcode_package (empty when nothing applies) and microcode_reason.
module_microcode_detect() {
  local vendor
  microcode_package=
  if systemd-detect-virt --vm >/dev/null 2>&1; then
    microcode_reason='this is a virtual machine, where the host applies CPU microcode'
    return 0
  fi
  vendor=$(awk -F ': *' '$1 ~ /^vendor_id/ { print $2; exit }' /proc/cpuinfo 2>/dev/null) || vendor=
  case $vendor in
    GenuineIntel) microcode_package=intel-ucode; microcode_reason='Intel CPU' ;;
    AuthenticAMD) microcode_package=amd-ucode; microcode_reason='AMD CPU' ;;
    *) microcode_reason="the CPU vendor '${vendor:-unknown}' is not Intel or AMD" ;;
  esac
}

# Report whether mkinitcpio will embed the microcode. Only warns; never fails.
module_microcode_check_loader() {
  local prefix=${1:-} file line hook
  local -a hooks=() added=()
  if ! command -v mkinitcpio >/dev/null; then
    printf '%sWarning: mkinitcpio is not installed, so Aska cannot check that microcode is loaded at boot.\n' "$prefix"
    printf '%sMake sure your initramfs generator or boot loader loads %s early, then regenerate the initramfs.\n' "$prefix" "$microcode_package"
    return 0
  fi
  # mkinitcpio reads its main file, then drop-ins in name order.
  for file in /etc/mkinitcpio.conf /etc/mkinitcpio.conf.d/*.conf; do
    [[ -f $file ]] || continue
    while IFS= read -r line || [[ -n $line ]]; do
      if [[ $line =~ ^[[:space:]]*HOOKS=\((.*)\) ]]; then
        read -ra hooks <<< "${BASH_REMATCH[1]}"
      elif [[ $line =~ ^[[:space:]]*HOOKS\+=\((.*)\) ]]; then
        read -ra added <<< "${BASH_REMATCH[1]}"
        hooks+=("${added[@]}")
      fi
    done < "$file"
  done
  for hook in "${hooks[@]}"; do
    if [[ $hook == microcode ]]; then
      printf '%smkinitcpio HOOKS include microcode; the initramfs embeds %s when it is rebuilt.\n' "$prefix" "$microcode_package"
      return 0
    fi
  done
  printf '%sWarning: Aska could not find the microcode hook in the mkinitcpio HOOKS.\n' "$prefix"
  printf '%sAdd microcode after autodetect in HOOKS in /etc/mkinitcpio.conf and run sudo mkinitcpio -P,\n' "$prefix"
  printf '%sunless your boot loader already loads /boot/%s.img as the first initrd.\n' "$prefix" "$microcode_package"
}

module_microcode_plan() {
  module_microcode_detect
  if [[ -z $microcode_package ]]; then
    printf '  - Skip CPU microcode: %s.\n' "$microcode_reason"
    return 0
  fi
  if pacman -Q "$microcode_package" >/dev/null 2>&1; then
    printf '  - Keep the installed %s for this %s.\n' "$microcode_package" "$microcode_reason"
  else
    printf '  - Install %s for this %s after the package upgrade; it takes effect at the next boot.\n' \
      "$microcode_package" "$microcode_reason"
  fi
  printf '  - Leave mkinitcpio.conf and boot loader entries unchanged; the mkinitcpio pacman hook rebuilds the initramfs.\n'
  module_microcode_check_loader '    '
}

module_microcode_install() {
  module_microcode_detect
  if [[ -z $microcode_package ]]; then
    printf 'No CPU microcode package installed: %s.\n' "$microcode_reason"
    return 0
  fi
  if ! pacman -Q "$microcode_package" >/dev/null 2>&1; then
    # The package upgrade just refreshed the databases. The package adds files
    # under /usr/lib/firmware, which runs mkinitcpio's pacman hook.
    pacman -S --needed "$microcode_package"
  fi
  module_microcode_check_loader
}

module_microcode_verify() {
  local revision
  module_microcode_detect
  if [[ -z $microcode_package ]]; then
    printf 'No CPU microcode package needed: %s.\n' "$microcode_reason"
    return 0
  fi
  pacman -Q "$microcode_package" || die "$microcode_package is not installed for this $microcode_reason"
  module_microcode_check_loader
  revision=$(awk -F ': *' '$1 ~ /^microcode/ { print $2; exit }' /proc/cpuinfo 2>/dev/null) || revision=
  if [[ -n $revision ]]; then
    printf 'Running CPU microcode revision %s; any newer revision in the package applies at the next boot.\n' "$revision"
  fi
}
