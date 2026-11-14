#!/usr/bin/env bash

check_platform() {
  [[ -f /etc/arch-release && ! -d /run/archiso ]] || die 'Use a booted, installed Arch system, not the live ISO'
  [[ $(awk -F= '$1=="ID" {gsub(/"/, "", $2); print $2}' /etc/os-release) == arch ]] || die 'This bootstrap targets Arch Linux, not a derivative distribution'
  [[ $(uname -m) == x86_64 ]] || die 'This first bootstrap supports x86_64 Arch'
  [[ -d /run/systemd/system ]] || die 'Boot the installed system with systemd before applying Aska'
  command -v pacman >/dev/null || die 'pacman is required'
}

root_preflight() {
  [[ ! -d /usr/share/omarchy ]] || die 'Apply targets fresh Arch; refusing to reconfigure an Omarchy installation'
  if [[ $mode == apply ]]; then
    [[ -d /usr/lib/modules/$(uname -r) ]] || die 'Running kernel modules are unavailable. Reboot into the installed kernel, then rerun preview and apply; no access policy changes were made'
  fi
  [[ ! -L $state ]] || die 'Refusing symlinked managed configuration directories'
  modules_run preflight privileged
}

verify_setup() {
  local package
  for package in "${packages[@]}"; do pacman -Q "$package"; done
  modules_run verify
  printf 'Bootstrap checks passed.\n'
  printf 'Only the selected primary user is managed; other accounts and sudo grants were preserved.\n'
}
