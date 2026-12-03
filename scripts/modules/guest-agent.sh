#!/usr/bin/env bash

module_guest_agent_plan() {
  printf '  - Install the QEMU agent; start it if its virtio channel exists.\n'
}

module_guest_agent_preflight() {
  [[ $1 == unprivileged ]] || return 0
  case $(systemd-detect-virt --vm 2>/dev/null || true) in
    kvm|qemu) ;;
    *) die 'The vm preset requires QEMU/KVM' ;;
  esac
}

module_guest_agent_configure() {
  if [[ -e /dev/virtio-ports/org.qemu.guest_agent.0 ]]; then
    systemctl start qemu-guest-agent.service
  else
    printf 'Guest agent installed; it will activate when the hypervisor supplies its virtio channel.\n'
  fi
}

module_guest_agent_verify() {
  if [[ -e /dev/virtio-ports/org.qemu.guest_agent.0 ]]; then
    module_unit_report qemu-guest-agent.service active
  fi
}
