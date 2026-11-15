#!/usr/bin/env bash

module_hardware_amd_plan() {
  printf '  - Install AMD GPU firmware and 64/32-bit Mesa and Vulkan; use the kernel amdgpu driver.\n'
  printf '  - Reboot after confirmation, then validate GPU rendering; package checks do not test hardware.\n'
}
