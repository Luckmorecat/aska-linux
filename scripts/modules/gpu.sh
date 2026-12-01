#!/usr/bin/env bash
# Pick GPU driver packages from the display devices on the PCI bus. This module
# only installs packages. It never writes driver, initramfs or boot configuration.

# NVIDIA device IDs from Turing (GTX 16, RTX 20) onward start here. Older
# generations (Pascal 0x1b00-0x1d7f, Volta 0x1d81-0x1dff) need a legacy driver.
gpu_nvidia_open_first_id=0x1e00

module_gpu_multilib() {
  local repositories
  repositories=$(pacman-conf --repo-list 2>/dev/null) || return 1
  grep -qx multilib <<< "$repositories"
}

module_gpu_add() {
  local package
  for package; do
    [[ " ${gpu_packages[*]} " == *" $package "* ]] || gpu_packages+=("$package")
  done
}

# Set gpu_packages, gpu_found (one line per device), gpu_notes and gpu_reason.
module_gpu_detect() {
  local device class vendor id driver lib32=false
  gpu_packages=() gpu_found=() gpu_notes=()
  gpu_reason=
  if systemd-detect-virt --vm >/dev/null 2>&1; then
    gpu_reason='this is a virtual machine; select the vm preset for guest integration'
    return 0
  fi
  if module_gpu_multilib; then lib32=true; fi
  for device in /sys/bus/pci/devices/*; do
    [[ -r $device/class && -r $device/vendor ]] || continue
    class=$(< "$device/class")
    # PCI class 0x03: VGA, 3D and other display controllers.
    [[ $class == 0x03* ]] || continue
    vendor=$(< "$device/vendor")
    id=$(cat "$device/device" 2>/dev/null) || id=
    driver=
    if [[ -L $device/driver ]]; then
      driver=$(readlink "$device/driver")
      driver=${driver##*/}
    fi
    case $vendor in
      0x1002)
        if [[ $driver == radeon ]]; then
          gpu_found+=("AMD GPU ${device##*/} on the older radeon driver")
          module_gpu_add linux-firmware-radeon mesa
        else
          gpu_found+=("AMD GPU ${device##*/}")
          module_gpu_add linux-firmware-amdgpu mesa vulkan-radeon
          [[ $lib32 == false ]] || module_gpu_add lib32-vulkan-radeon
        fi
        [[ $lib32 == false ]] || module_gpu_add lib32-mesa
        ;;
      0x8086)
        gpu_found+=("Intel GPU ${device##*/}")
        module_gpu_add mesa vulkan-intel intel-media-driver
        [[ $lib32 == false ]] || module_gpu_add lib32-mesa lib32-vulkan-intel
        ;;
      0x10de)
        if [[ ! $id =~ ^0x[0-9a-f]{4}$ ]] || (( id < gpu_nvidia_open_first_id )); then
          gpu_found+=("NVIDIA GPU ${device##*/} (device ${id:-unknown}), older than Turing")
          gpu_notes+=("No NVIDIA driver chosen for ${device##*/}: nvidia-open supports GTX 16 and RTX 20 series or newer. Keep nouveau or install a legacy driver yourself.")
        elif ! pacman -Q linux >/dev/null 2>&1; then
          gpu_found+=("NVIDIA GPU ${device##*/} (device $id)")
          gpu_notes+=("No NVIDIA driver chosen for ${device##*/}: nvidia-open needs the Arch linux kernel. For linux-lts or a custom kernel install nvidia-open-lts or nvidia-open-dkms yourself.")
        else
          gpu_found+=("NVIDIA GPU ${device##*/} (device $id, Turing or newer)")
          module_gpu_add nvidia-open nvidia-utils
          [[ $lib32 == false ]] || module_gpu_add lib32-nvidia-utils
        fi
        ;;
      *)
        gpu_found+=("display device ${device##*/} from unknown vendor $vendor")
        ;;
    esac
  done
  if (( ${#gpu_found[@]} == 0 )); then
    gpu_reason='no display device was found on the PCI bus'
  elif (( ${#gpu_packages[@]} == 0 )); then
    gpu_reason='no detected display device has a driver set Aska chooses automatically'
  elif [[ $lib32 == false ]]; then
    gpu_notes+=('32-bit GPU libraries are left out because [multilib] is not enabled; Steam and Wine need them (see docs/gaming.md).')
  fi
}

module_gpu_missing() {
  local package
  gpu_missing=()
  for package in "${gpu_packages[@]}"; do
    pacman -Q "$package" >/dev/null 2>&1 || gpu_missing+=("$package")
  done
}

module_gpu_report() {
  local prefix=$1 line
  for line in "${gpu_found[@]}"; do printf '%sFound %s.\n' "$prefix" "$line"; done
  for line in "${gpu_notes[@]}"; do printf '%sNote: %s\n' "$prefix" "$line"; done
}

module_gpu_plan() {
  module_gpu_detect
  if (( ${#gpu_packages[@]} == 0 )); then
    printf '  - Skip GPU drivers: %s.\n' "$gpu_reason"
    module_gpu_report '    '
    return 0
  fi
  module_gpu_missing
  if (( ${#gpu_missing[@]} == 0 )); then
    printf '  - Keep the installed GPU drivers: %s.\n' "${gpu_packages[*]}"
  else
    printf '  - Install GPU drivers after the package upgrade: %s.\n' "${gpu_missing[*]}"
    printf '  - Reboot afterwards, then check rendering; package checks do not test hardware.\n'
  fi
  module_gpu_report '    '
}

module_gpu_install() {
  module_gpu_detect
  if (( ${#gpu_packages[@]} == 0 )); then
    printf 'No GPU driver packages installed: %s.\n' "$gpu_reason"
    module_gpu_report ''
    return 0
  fi
  module_gpu_report ''
  module_gpu_missing
  if (( ${#gpu_missing[@]} > 0 )); then
    # The package upgrade just refreshed the databases.
    pacman -S --needed "${gpu_missing[@]}"
  fi
}

module_gpu_verify() {
  module_gpu_detect
  if (( ${#gpu_packages[@]} == 0 )); then
    printf 'No GPU driver packages needed: %s.\n' "$gpu_reason"
    module_gpu_report ''
    return 0
  fi
  module_gpu_missing
  (( ${#gpu_missing[@]} == 0 )) || die "GPU driver packages are not installed: ${gpu_missing[*]}"
  printf 'GPU driver packages are installed: %s.\n' "${gpu_packages[*]}"
  module_gpu_report ''
}
