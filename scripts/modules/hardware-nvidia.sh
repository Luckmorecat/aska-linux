#!/usr/bin/env bash

module_hardware_nvidia_plan() {
  printf '  - Install NVIDIA open modules for the installed Arch linux kernel (Turing+ GPUs).\n'
  printf '  - Install matching 64/32-bit NVIDIA OpenGL and Vulkan userspace.\n'
  printf '  - Use Arch package defaults/hooks for NVIDIA; confirm console access before rebooting.\n'
  if ! has_step hardware-amd; then
    printf '  - Reboot after confirmation, then validate GPU rendering; package checks do not test hardware.\n'
  fi
}

module_hardware_nvidia_preflight() {
  [[ $1 == unprivileged ]] || return 0
  # nvidia-open depends on linux. Refuse to introduce a new kernel implicitly.
  pacman -Q linux >/dev/null 2>&1 || die 'hardware-nvidia requires the installed Arch linux kernel; LTS/custom kernels need a matching NVIDIA driver outside this preset'
}
