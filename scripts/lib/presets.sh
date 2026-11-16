#!/usr/bin/env bash
# Presets and manifests are data, never sourced or evaluated.
source "${BASH_SOURCE[0]%/*}/modules.sh"
source "${BASH_SOURCE[0]%/*}/desktops.sh"
declare -a package_origin_names=() package_origin_presets=() package_origin_manifests=() package_origin_lines=()
declare -A package_origin_indices=() manifest_presets=() manifest_seen=()
declare -a selected_manifests=()
declare -A preset_dependencies=() preset_manifests=() preset_modules=() preset_descriptions=() module_presets=()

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
  local relative=$1 preset=${2:-} path line number=0 index
  [[ $relative =~ ^[a-z0-9][a-z0-9/_.-]*\.txt$ && /$relative/ != */../* ]] || die "Invalid manifest path: $relative"
  path=$project_dir/packages/$relative
  [[ -f $path && ! -L $path ]] || die "Missing or symlinked manifest: $relative"
  if [[ ! ${manifest_seen[$relative]+seen} ]]; then
    selected_manifests+=("$relative")
    manifest_seen[$relative]=1
  fi
  if [[ -n $preset && " ${manifest_presets[$relative]:-} " != *" $preset "* ]]; then
    manifest_presets[$relative]+=" $preset"
  fi
  while IFS= read -r line || [[ -n $line ]]; do
    number=$((number + 1))
    line=${line%%#*}
    read -r line <<< "$line"
    [[ -n $line ]] || continue
    [[ $line =~ ^[a-z0-9][a-z0-9@._+-]*$ ]] || die "Invalid package in $relative: $line"
    index=${#package_origin_names[@]}
    package_origin_names+=("$line")
    package_origin_presets+=("$preset")
    package_origin_manifests+=("$relative")
    package_origin_lines+=("$number")
    package_origin_indices[$line]+=" $index"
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
    if [[ ! ${preset_descriptions[$name]+set} && $line == '# Description: '* ]]; then
      preset_descriptions[$name]=${line#\# Description: }
    fi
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
  preset_dependencies[$name]=${dependencies[*]}
  preset_manifests[$name]=${manifests[*]}
  preset_modules[$name]=${tasks[*]}
  # Resolve prerequisites first even if a requires line appears after a step.
  for dependency in "${dependencies[@]}"; do load_preset "$dependency"; done
  for manifest in "${manifests[@]}"; do load_packages "$manifest" "$name"; done
  for task in "${tasks[@]}"; do
    if [[ " ${module_presets[$task]:-} " != *" $name "* ]]; then module_presets[$task]+=" $name"; fi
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
  local preset module
  desktops_resolve_request "$1"
  for preset in "${requested_presets[@]}"; do load_preset "$preset"; done
  modules_validate_selection
  desktops_validate_selection
  for module in "${steps[@]}"; do modules_check_selected_package_conflicts "$module"; done
}
