#!/usr/bin/env bash

module_bluetooth_plan() {
  printf '  - Install BlueZ and bluetoothctl; enable the Bluetooth service for all desktops.\n'
  printf '  - Allow BlueZ to remain inactive when the kernel Bluetooth subsystem is absent.\n'
}

module_bluetooth_preflight() {
  [[ $1 == privileged ]] || return 0
  local status
  status=$(systemctl is-enabled bluetooth.service 2>/dev/null || true)
  [[ $status != masked && $status != masked-runtime ]] || die 'Review masked Bluetooth service before enabling Bluetooth'
}

module_bluetooth_backup() {
  save_service bluetooth
}

module_bluetooth_configure() {
  # BlueZ's ConditionPathIsDirectory skips startup without the kernel subsystem.
  # Hardware activation can start the enabled service later.
  systemctl enable --now bluetooth.service
}

module_bluetooth_verify() {
  module_unit_report bluetooth.service enabled
  if systemctl is-failed --quiet bluetooth.service; then
    die 'Bluetooth service failed'
  fi
  if [[ -d /sys/class/bluetooth ]]; then
    module_unit_report bluetooth.service active
  fi
}
