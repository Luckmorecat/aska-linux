#!/usr/bin/env bash
# Install/update Google's verified binary before the access rollback starts.
set -euo pipefail
export LC_ALL=C
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
(( EUID == 0 )) || die 'Run with sudo on the target Arch system'
[[ -f /etc/arch-release && $(uname -m) == x86_64 ]] || die 'Requires x86-64 Arch Linux'
[[ -t 0 && -t 1 ]] || die 'Run in a terminal to review package transactions'
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)

source "$project_dir/scripts/lib/config-files.sh"
module_config_require_source "$project_dir/scripts/lib/chrome_download.py"
module_config_require_source "$project_dir/packages/google-chrome/PKGBUILD.in"
source "$project_dir/scripts/lib/presets.sh"
declare -a packages=()
declare -A package_seen=()
load_packages google-chrome.txt
pacman -Syu --needed "${packages[@]}"
build_dir=$(mktemp -d /var/tmp/aska-chrome.XXXXXXXX)
build_user=aska-chrome-$$
created_user=false
cleanup() {
  if [[ $created_user == true ]]; then
    # Stop any build descendants before removing the temporary identity.
    pkill -KILL -u "$build_user" 2>/dev/null || true
    userdel "$build_user"
  fi
  rm -rf -- "$build_dir"
}
trap cleanup EXIT
python "$project_dir/scripts/lib/chrome_download.py" "$build_dir/verified"

# A new, locked system identity has no sudo access or personal home to expose.
useradd --system --user-group --no-create-home --home-dir "$build_dir" --shell /usr/bin/nologin "$build_user"
created_user=true
chmod 0711 "$build_dir"
install -d -m 0700 "$build_dir/source"
cp "$build_dir/verified/"{chrome.deb,PKGBUILD,aska-source.json} "$build_dir/source/"
chown -R "$build_user:$build_user" "$build_dir/source"
runuser -u "$build_user" -- env -i HOME="$build_dir/source" PATH=/usr/bin LC_ALL=C \
  bash -c 'cd -- "$1"; exec makepkg --cleanbuild --clean' bash "$build_dir/source"

shopt -s nullglob
artifacts=("$build_dir"/source/google-chrome-*.pkg.tar.*)
packages=()
for artifact in "${artifacts[@]}"; do
  [[ $artifact != *.sig ]] || continue
  metadata=$(pacman -Qp -- "$artifact")
  [[ ${metadata%% *} == google-chrome ]] || continue
  packages+=("$artifact")
done
((${#packages[@]} == 1)) || die 'Expected exactly one built Google Chrome package'
pacman -U -- "${packages[0]}"
pacman -Q google-chrome
