#!/usr/bin/env bash
# Build only Aska's reviewed package recipe, as a temporary unprivileged user.
set -euo pipefail
export LC_ALL=C
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
(( EUID == 0 )) || die 'Run through setup.sh with sudo on the target Arch system'
[[ -f /etc/arch-release && $(uname -m) == x86_64 ]] || die 'Requires x86-64 Arch Linux'
[[ -t 0 && -t 1 ]] || die 'Run in a terminal to review the package transaction'
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$project_dir/scripts/lib/config-files.sh"
module_config_require_source "$project_dir/packages/lucid/PKGBUILD"
build_dir=$(mktemp -d /var/tmp/aska-lucid.XXXXXXXX)
build_user=aska-lucid-$$
created_user=false
cleanup() {
  if [[ $created_user == true ]]; then
    pkill -KILL -u "$build_user" 2>/dev/null || true
    userdel "$build_user"
  fi
  rm -rf -- "$build_dir"
}
trap cleanup EXIT
useradd --system --user-group --no-create-home --home-dir "$build_dir" --shell /usr/bin/nologin "$build_user"
created_user=true
chmod 0711 "$build_dir"
install -d -m 0700 "$build_dir/source"
install -m 0644 "$project_dir/packages/lucid/PKGBUILD" "$build_dir/source/PKGBUILD"
chown -R "$build_user:$build_user" "$build_dir/source"
runuser -u "$build_user" -- env -i HOME="$build_dir/source" PATH=/usr/bin LC_ALL=C \
  bash -c 'cd -- "$1"; exec makepkg --cleanbuild --clean' bash "$build_dir/source"
shopt -s nullglob
artifacts=("$build_dir"/source/aska-lucid-*.pkg.tar.zst)
((${#artifacts[@]} == 1)) || die 'Expected exactly one Lucid package'
[[ $(pacman -Qp -- "${artifacts[0]}") == 'aska-lucid 1.21-1' ]] || die 'Unexpected Lucid package metadata'
pacman -U -- "${artifacts[0]}"
