#!/usr/bin/env bash

module_multilib_plan() {
  printf '  - Use the enabled Arch multilib repository for 32-bit packages; retain pacman configuration.\n'
}

module_multilib_check() {
  local repositories
  command -v pacman-conf >/dev/null || die 'pacman-conf is required to inspect multilib; repair the pacman installation first'
  repositories=$(pacman-conf --repo-list) || die 'Cannot read pacman repository configuration'
  grep -qx multilib <<< "$repositories" || die 'This selection requires [multilib]; enable its repository and mirrorlist Include in /etc/pacman.conf before retrying (see docs/gaming.md)'
}

module_multilib_preflight() {
  case $1 in
    unprivileged|privileged) module_multilib_check ;;
  esac
}

module_multilib_verify() {
  module_multilib_check
}
