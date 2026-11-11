#!/usr/bin/env bash
# Run on the host, outside restricted sandboxes. Makes no system changes.
set -euo pipefail

printf '\nOperating system\n'
cat /etc/os-release
uname -r

printf '\nCPU and memory\n'
lscpu | awk '/Architecture:|Model name:|^CPU\(s\):|Virtualization:/'
free -h

printf '\nKVM\n'
if [[ -c /dev/kvm && -r /dev/kvm && -w /dev/kvm ]]; then
  printf '/dev/kvm is accessible\n'
else
  printf '/dev/kvm is absent or inaccessible in this environment\n'
fi

printf '\nStorage\n'
lsblk -o NAME,MODEL,SIZE,FSTYPE,LABEL,MOUNTPOINTS,TRAN
findmnt --real -o SOURCE,TARGET,FSTYPE

printf '\nVirtualization packages\n'
for package in qemu-desktop libvirt virt-manager virt-install edk2-ovmf dnsmasq; do
  if ! pacman -Q "$package"; then
    printf 'Not installed: %s\n' "$package"
  fi
done
