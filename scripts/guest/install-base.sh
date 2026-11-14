#!/usr/bin/env bash
# Run in the live guest after partition-vm.sh; never repartitions anything.
set -euo pipefail
manifest=arch-base.txt
preset=
case "${*}" in
  '') ;;
  '--preset vm') preset=vm ;;
  *) echo 'Usage: install-base.sh [--preset vm]' >&2; exit 2 ;;
esac
[[ $EUID -eq 0 && -d /run/archiso && -f /etc/arch-release ]]
[[ $(systemd-detect-virt) == kvm ]]
[[ $(findmnt -nro UUID --mountpoint /mnt) == "$(blkid -s UUID -o value /dev/vda2)" ]]
[[ $(findmnt -nro FSROOT --mountpoint /mnt) == /@ ]]
[[ $(findmnt -nro UUID --mountpoint /mnt/boot) == "$(blkid -s UUID -o value /dev/vda1)" ]]
[[ $(findmnt -nro FSTYPE --mountpoint /mnt/boot) == vfat ]]
source_dir=$(cd -- "$(dirname -- "$0")/../.." && pwd)
manifests=("$source_dir/packages/$manifest")
if [[ $preset == vm ]]; then
  manifests+=("$source_dir/packages/presets/vm.txt")
fi
for path in "${manifests[@]}"; do [[ -s $path ]]; done
mapfile -t packages < <(sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' "${manifests[@]}" | sort -u)
[[ ${#packages[@]} -gt 0 ]]
pacstrap -K /mnt "${packages[@]}"
genfstab -U /mnt > /mnt/etc/fstab
printf 'aska-vm\n' > /mnt/etc/aska-install-target
install -m 0600 /root/.ssh/authorized_keys /mnt/root/aska-admin.pub
install -m 0700 "$source_dir/scripts/guest/configure-base.sh" /mnt/root/aska-configure.sh
echo 'Base packages installed. Review fstab, then run the configuration step.'
cat /mnt/etc/fstab
