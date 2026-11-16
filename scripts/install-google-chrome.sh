#!/usr/bin/env bash
# Install/update Google's authenticated binary as an unprivileged builder.
set -euo pipefail
export LC_ALL=C
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
(( EUID == 0 )) || die 'Run with sudo on the target Arch system'
[[ -f /etc/arch-release && $(uname -m) == x86_64 ]] || die 'Requires x86-64 Arch Linux'
[[ -t 0 && -t 1 ]] || die 'Run in a terminal to review package transactions'
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
after_upgrade=false
verified_source=
while (($#)); do
  case $1 in
    --after-system-upgrade) after_upgrade=true; shift ;;
    --verified-source) (($# >= 2)) || die '--verified-source needs a path'; verified_source=$2; shift 2 ;;
    *) die 'Unexpected installer argument' ;;
  esac
done
source "$project_dir/scripts/lib/config-files.sh"
module_config_require_source "$project_dir/scripts/lib/chrome_download.py"
module_config_require_source "$project_dir/packages/google-chrome/PKGBUILD.in"
if [[ $after_upgrade == false ]]; then
  source "$project_dir/scripts/lib/presets.sh"
  declare -a packages=()
  declare -A package_seen=()
  load_packages google-chrome.txt
  pacman -Syu --needed "${packages[@]}"
fi
build_dir=$(mktemp -d /var/tmp/aska-chrome.XXXXXXXX)
build_user=aska-chrome-$$
created_user=false
cleanup() {
  if [[ $created_user == true ]]; then
    pkill -KILL -u "$build_user" 2>/dev/null || true
    userdel "$build_user"
  fi
  rm -rf -- "$build_dir"
}
trap cleanup EXIT
if [[ -n $verified_source ]]; then
  # Reauthenticate saved metadata, never accept a caller's generated recipe.
  install -d -m 0700 "$build_dir/verified"
  for file in google.pub Release Release.gpg Packages chrome.deb; do
    [[ $file != chrome.deb || -e $verified_source/$file ]] || continue
    [[ -f $verified_source/$file && ! -L $verified_source/$file ]] || die "Unsafe verified source: $file"
    install -m 0600 -- "$verified_source/$file" "$build_dir/verified/$file"
  done
  target=$(python -I "$project_dir/scripts/lib/chrome_download.py" "$build_dir/verified" --saved-metadata)
else
  target=$(python -I "$project_dir/scripts/lib/chrome_download.py" "$build_dir/verified" --metadata-only)
fi
target_version=$(python -I -c 'import json,sys; print(json.loads(sys.argv[1])["package_version"])' "$target")
if installed=$(pacman -Q google-chrome 2>/dev/null); then
  if (( $(vercmp "${installed#google-chrome }" "$target_version") >= 0 )); then
    printf 'Chrome package %s is current or newer than authenticated target %s; skipping.\n' "${installed#google-chrome }" "$target_version"
    exit 0
  fi
fi
python -I "$project_dir/scripts/lib/chrome_download.py" "$build_dir/verified" --payload
# The locked identity has no sudo access or personal home to expose.
useradd --system --user-group --no-create-home --home-dir "$build_dir" --shell /usr/bin/nologin "$build_user"
created_user=true
chmod 0711 "$build_dir"
install -d -m 0700 "$build_dir/source"
cp "$build_dir/verified/"{chrome.deb,PKGBUILD,aska-source.json} "$build_dir/source/"
chown -R "$build_user:$build_user" "$build_dir/source"
runuser -u "$build_user" -- env -i HOME="$build_dir/source" PATH=/usr/bin LC_ALL=C \
  bash -c 'cd -- "$1"; exec makepkg --cleanbuild --clean' bash "$build_dir/source"
shopt -s nullglob
# Honor makepkg's configured compression, including an uncompressed archive.
# Signatures are sidecars, not a second package; metadata below is authoritative.
artifacts=()
for artifact in "$build_dir"/source/google-chrome-*.pkg.tar "$build_dir"/source/google-chrome-*.pkg.tar.*; do
  [[ $artifact != *.sig ]] || continue
  [[ -f $artifact && ! -L $artifact ]] || die 'Unsafe built Google Chrome artifact'
  artifacts+=("$artifact")
done
((${#artifacts[@]} == 1)) || die 'Expected exactly one built Google Chrome package'
[[ $(pacman -Qp -- "${artifacts[0]}") == "google-chrome $target_version" ]] || die 'Unexpected Chrome package name/version'
[[ $(bsdtar -xOf "${artifacts[0]}" .PKGINFO | sed -n 's/^arch = //p') == x86_64 ]] || die 'Unexpected Chrome package architecture'
pacman -U -- "${artifacts[0]}"
pacman -Q google-chrome
