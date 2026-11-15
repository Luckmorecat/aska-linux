#!/usr/bin/env bash
# Shared by independently selected features; no desktop module is required.

# Validate complete owner-declared inputs, then check enumeration separately so a
# failed producer can never look like an empty successful lifecycle operation.
module_config_require_source() {
  [[ -f $1 && -r $1 && ! -L $1 ]] || die "Missing, unreadable or symlinked configuration source: $1"
}

module_config_source_files() {
  local directory=$1 required files file
  shift
  for required in "$@"; do module_config_require_source "$directory/$required"; done
  files=$(find "$directory" -type f -print) || die "Cannot enumerate configuration sources: $directory"
  [[ -n $files ]] || die "Empty configuration sources: $directory"
  files=$(LC_ALL=C sort <<< "$files") || die "Cannot sort configuration sources: $directory"
  # find omits symlinked subdirectories, even when the required-file check passes.
  for required in "$@"; do
    [[ $'\n'"$files"$'\n' == *$'\n'"$directory/$required"$'\n'* ]] || die "Required configuration source was not enumerated: $directory/$required"
  done
  while IFS= read -r file; do module_config_require_source "$file"; done <<< "$files"
  printf '%s\n' "$files"
}

module_config_check_files() {
  local file parent
  while IFS= read -r file; do
    parent=/$file
    while [[ $parent != / ]]; do
      [[ ! -L $parent ]] || die "Refusing symlinked managed path: $parent"
      parent=$(dirname "$parent")
    done
    [[ ! -e /$file || -f /$file ]] || die "Expected regular managed file: /$file"
  done <<< "$1"
}
