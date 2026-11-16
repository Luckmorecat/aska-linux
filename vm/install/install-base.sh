#!/usr/bin/env bash
# Run in the live guest after partition-vm.sh; never repartitions anything.
set -euo pipefail
manifest=arch-base.txt
preset=
ssh_key=
primary_user=
user_selected=false
while (($#)); do
  case $1 in
    --preset)
      [[ $# -ge 2 && $2 == vm && -z $preset ]] || { echo 'Expected --preset vm once' >&2; exit 2; }
      preset=$2; shift 2 ;;
    --ssh-key)
      [[ $# -ge 2 && -z $ssh_key ]] || { echo 'Expected --ssh-key PUBLIC_KEY once' >&2; exit 2; }
      ssh_key=$2; shift 2 ;;
    --user)
      [[ $# -ge 2 && $user_selected == false ]] || { echo 'Expected --user NAME once' >&2; exit 2; }
      primary_user=$2; user_selected=true; shift 2 ;;
    --help|-h)
      echo 'Usage: install-base.sh [--preset vm] [--user NAME] [--ssh-key PUBLIC_KEY]'
      echo 'User defaults to the sudo caller or current user; root must supply --user NAME.'
      exit 0 ;;
    *) echo 'Usage: install-base.sh [--preset vm] [--user NAME] [--ssh-key PUBLIC_KEY]' >&2; exit 2 ;;
  esac
done
if [[ $user_selected == false ]]; then
  primary_user=${SUDO_USER:-$(id -un)}
fi
[[ $primary_user =~ ^[a-z_][a-z0-9_-]{0,30}$ && $primary_user != root ]] || { echo 'Choose a regular primary user with --user NAME (root is not allowed)' >&2; exit 2; }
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
if [[ -n $ssh_key ]]; then
  [[ -f $ssh_key && -r $ssh_key ]]
  [[ $(sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' "$ssh_key" | wc -l) == 1 ]]
  grep -Eq '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)) ' "$ssh_key"
  ssh-keygen -lf "$ssh_key" >/dev/null
  manifests+=("$source_dir/packages/presets/ssh.txt")
fi
for path in "${manifests[@]}"; do [[ -s $path ]]; done
mapfile -t packages < <(sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' "${manifests[@]}" | sort -u)
[[ ${#packages[@]} -gt 0 ]]
pacstrap -K /mnt "${packages[@]}"
genfstab -U /mnt > /mnt/etc/fstab
printf 'aska-vm\n' > /mnt/etc/aska-install-target
printf '%s\n' "$primary_user" > /mnt/etc/aska-install-user
if [[ -n $ssh_key ]]; then
  install -m 0600 "$ssh_key" /mnt/root/aska-admin.pub
fi
install -m 0700 "$source_dir/vm/install/configure-base.sh" /mnt/root/aska-configure.sh
echo 'Base packages installed. Review fstab, then run the configuration step.'
cat /mnt/etc/fstab
