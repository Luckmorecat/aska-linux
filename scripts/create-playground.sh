#!/usr/bin/env bash
# Create the installer VM after the host and external storage are ready.
set -euo pipefail

if [[ $# -ne 2 ]]; then
  printf 'Usage: %s EXTERNAL_MOUNT VERIFIED_ARCH_ISO\n' "$0" >&2
  exit 1
fi

mount_dir=$(realpath -- "$1")
iso=$(realpath -- "$2")
vm_dir=$mount_dir/aska-linux
name=aska-playground

# Require an actual USB-backed mount, never an empty directory on the host disk.
source=$(findmnt --noheadings --output SOURCE --mountpoint "$mount_dir")
lsblk -s --noheadings --output TRAN "$source" | awk '
  $1 == "usb" { found=1 }
  END { exit !found }
' || { printf 'Storage must be a mounted USB drive.\n' >&2; exit 1; }
[[ -c /dev/kvm && -r /dev/kvm && -w /dev/kvm ]]
[[ -d $vm_dir && -w $vm_dir && -r $iso && -s $iso ]]
[[ $iso == "$vm_dir/"* ]] || { echo 'Keep the ISO on the external VM storage.' >&2; exit 1; }
[[ ! -e $vm_dir/$name.qcow2 ]]

# Arch's libvirt service uses a separate account from standalone QEMU.
# Override QEMU_USER only if /etc/libvirt/qemu.conf selects another account.
if [[ $EUID -eq 0 ]]; then
  qemu_user=${QEMU_USER:-libvirt-qemu}
  if ! runuser -u "$qemu_user" -- test -x "$vm_dir" ||
     ! runuser -u "$qemu_user" -- test -r "$iso"; then
    printf 'Grant %s access to the VM directory and ISO before creating the VM.\n' "$qemu_user" >&2
    exit 1
  fi
fi

if virsh -c qemu:///system dominfo "$name" >/dev/null 2>&1; then
  printf 'VM %s already exists.\n' "$name" >&2
  exit 1
fi
virsh -c qemu:///system list --all >/dev/null
virsh -c qemu:///system net-list --name | awk '
  $1 == "default" { found=1 }
  END { exit !found }
' || { echo 'The default NAT network must be running.' >&2; exit 1; }

virt-install \
  --connect qemu:///system \
  --name "$name" \
  --description 'Aska Linux: incremental Arch playground on external SSD' \
  --virt-type kvm \
  --machine q35 \
  --cpu host-passthrough \
  --vcpus 4 \
  --memory 8192 \
  --boot uefi,firmware.feature0.name=secure-boot,firmware.feature0.enabled=no \
  --disk "path=$vm_dir/$name.qcow2,size=80,format=qcow2,bus=virtio,discard=unmap" \
  --cdrom "$iso" \
  --os-variant archlinux \
  --network network=default,model=virtio \
  --graphics spice,listen=127.0.0.1 \
  --video virtio \
  --channel unix,target.type=virtio,target.name=org.qemu.guest_agent.0 \
  --noautoconsole

printf 'Created %s. Open it with: virt-manager --connect qemu:///system --show-domain-console %s\n' "$name" "$name"
