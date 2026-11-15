#!/usr/bin/env bash
# Presets and manifests are data, never sourced or evaluated.
source "${BASH_SOURCE[0]%/*}/modules.sh"
source "${BASH_SOURCE[0]%/*}/desktops.sh"

list_presets() {
  local path name line description
  for path in "$project_dir"/presets/*.preset; do
    [[ -e $path || -L $path ]] || continue
    name=${path##*/}; name=${name%.preset}
    [[ $name =~ ^[a-z][a-z0-9-]*$ && -f $path && ! -L $path ]] || die "Invalid preset file: $path"
    description=
    while IFS= read -r line || [[ -n $line ]]; do
      if [[ $line == '# Description: '* ]]; then
        description=${line#\# Description: }
        break
      fi
    done < "$path"
    printf '  %-17s %s\n' "$name" "$description"
  done
}

load_packages() {
  local relative=$1 path line
  [[ $relative =~ ^[a-z0-9][a-z0-9/_.-]*\.txt$ && /$relative/ != */../* ]] || die "Invalid manifest path: $relative"
  path=$project_dir/packages/$relative
  [[ -f $path && ! -L $path ]] || die "Missing or symlinked manifest: $relative"
  while IFS= read -r line || [[ -n $line ]]; do
    line=${line%%#*}
    read -r line <<< "$line"
    [[ -n $line ]] || continue
    [[ $line =~ ^[a-z0-9][a-z0-9@._+-]*$ ]] || die "Invalid package in $relative: $line"
    if [[ ! ${package_seen[$line]+yes} ]]; then
      package_seen[$line]=1
      packages+=("$line")
    fi
  done < "$path"
}

load_preset() {
  local name=$1 directive value extra path line
  local dependency manifest task
  local -a dependencies=() manifests=() tasks=()
  [[ $name =~ ^[a-z][a-z0-9-]*$ ]] || die "Invalid preset name: $name"
  [[ ${preset_seen[$name]:-} != visiting ]] || die "Preset dependency cycle at $name"
  [[ ${preset_seen[$name]:-} != done ]] || return 0
  path=$project_dir/presets/$name.preset
  [[ -f $path && ! -L $path ]] || die "Unknown preset: $name"
  preset_seen[$name]=visiting
  while IFS= read -r line || [[ -n $line ]]; do
    line=${line%%#*}
    read -r directive value extra <<< "$line"
    [[ -n $directive ]] || continue
    [[ -n $value && -z $extra ]] || die "Invalid directive in $name: $line"
    case $directive in
      requires) dependencies+=("$value") ;;
      packages) manifests+=("$value") ;;
      desktop|desktop-alias|desktop-default)
        desktop_validate_metadata "$directive" "$value" "$extra" "$name" ;;
      step)
        module_known "$value" || die "Unknown step: $value"
        tasks+=("$value") ;;
      *) die "Unknown directive in $name: $directive" ;;
    esac
  done < "$path"
  # Resolve prerequisites first even if a requires line appears after a step.
  for dependency in "${dependencies[@]}"; do load_preset "$dependency"; done
  for manifest in "${manifests[@]}"; do load_packages "$manifest"; done
  for task in "${tasks[@]}"; do
    if [[ ! ${step_seen[$task]+yes} ]]; then
      step_seen[$task]=1
      steps+=("$task")
    fi
  done
  preset_seen[$name]=done
  selected_presets+=("$name")
}

has_step() { [[ ${step_seen[$1]+yes} ]]; }

resolve_presets() {
  local preset
  desktops_resolve_request "$1"
  for preset in "${requested_presets[@]}"; do load_preset "$preset"; done
  modules_validate_selection
  desktops_validate_selection
}
