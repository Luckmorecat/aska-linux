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
for file in packages/lucid/PKGBUILD packages/lucid/release.json config/update/lucid-baselines.json scripts/lib/lucid_release.py scripts/lib/lucid_profile.py; do
  module_config_require_source "$project_dir/$file"
done
target=$(python -I "$project_dir/scripts/lib/lucid_release.py" show)
target_version=$(python -I -c 'import json,sys; print(json.loads(sys.argv[1])["package_version"])' "$target")
if installed=$(pacman -Q aska-lucid 2>/dev/null); then
  if (( $(vercmp "${installed#aska-lucid }" "$target_version") >= 0 )); then
    printf 'Lucid package %s is current or newer than reviewed target %s; skipping.\n' "${installed#aska-lucid }" "$target_version"
    exit 0
  fi
fi
# Internal update invocation: the outer updater already owns the global lock
# and has performed the full pacman upgrade. This installer never runs -Sy.
# A supplied archive is useful for offline/repeated validation; its full digest
# is checked before exposing any bytes to the unprivileged builder.
archive=
while (( $# )); do
  case $1 in
    --after-system-upgrade) shift ;;
    --source-archive) (( $# >= 2 )) || die '--source-archive needs a path'; archive=$2; shift 2 ;;
    *) die 'Unexpected installer argument' ;;
  esac
done
if [[ -n $archive ]]; then
  [[ -f $archive && ! -L $archive ]] || die 'Source archive must be a regular file'
  expected=$(python -I -c 'import json,sys; print(json.loads(sys.argv[1])["archive_sha256"])' "$target")
  [[ $(sha256sum -- "$archive" | cut -d ' ' -f 1) == "$expected" ]] || die 'Source archive checksum differs from reviewed release'
fi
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
install -m 0644 "$project_dir/packages/lucid/release.json" "$build_dir/source/release.json"
for file in packages/lucid/release.json config/update/lucid-baselines.json scripts/lib/lucid_release.py scripts/lib/lucid_profile.py; do
  install -D -m 0644 "$project_dir/$file" "$build_dir/source/bundle/$file"
done
if [[ -n $archive ]]; then
  install -m 0644 -- "$archive" "$build_dir/source/lucid.tar.gz"
fi
chown -R "$build_user:$build_user" "$build_dir/source"
runuser -u "$build_user" -- env -i HOME="$build_dir/source" PATH=/usr/bin LC_ALL=C \
  bash -c 'cd -- "$1"; exec makepkg --cleanbuild --clean' bash "$build_dir/source"
shopt -s nullglob
# Honor makepkg's configured compression, including an uncompressed archive.
# Detached signatures do not count as packages; verify package metadata below.
artifacts=()
for artifact in "$build_dir"/source/aska-lucid-*.pkg.tar "$build_dir"/source/aska-lucid-*.pkg.tar.*; do
  [[ $artifact != *.sig ]] || continue
  [[ -f $artifact && ! -L $artifact ]] || die 'Unsafe built Lucid artifact'
  artifacts+=("$artifact")
done
((${#artifacts[@]} == 1)) || die 'Expected exactly one Lucid package'
[[ $(pacman -Qp -- "${artifacts[0]}") == "aska-lucid $target_version" ]] || die 'Unexpected Lucid package metadata'
[[ $(bsdtar -xOf "${artifacts[0]}" .PKGINFO | sed -n 's/^arch = //p') == any ]] || die 'Unexpected Lucid package architecture'
pacman -U -- "${artifacts[0]}"
