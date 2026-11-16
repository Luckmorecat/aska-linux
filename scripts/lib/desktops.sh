#!/usr/bin/env bash
# Desktop names, aliases and the default are registered by data-only presets.
declare -A desktop_presets=() desktop_by_preset=() desktop_aliases=()
declare -A desktop_descriptions=() desktop_alias_names=()
declare -a desktop_names=()
desktop_default=
desktop_registry_loaded=false

desktop_validate_metadata() {
  local directive=$1 value=$2 extra=$3 preset=$4
  [[ -n $value && -z $extra ]] || die "Invalid $directive directive in $preset"
  case $directive in
    desktop|desktop-alias)
      [[ $value =~ ^[a-z][a-z0-9-]*$ && $value != default ]] || die "Invalid or reserved desktop name in $preset: $value" ;;
    desktop-default)
      [[ $value == yes || $value == no ]] || die "Expected desktop-default yes or no in $preset" ;;
  esac
}

desktop_register_alias() {
  local alias=$1 name=$2
  [[ ! ${desktop_aliases[$alias]+registered} ]] || die "Duplicate desktop name or alias: $alias"
  desktop_aliases[$alias]=$name
}

desktops_load_registry() {
  [[ $desktop_registry_loaded == false ]] || return 0
  local path preset line directive value extra name description default_seen is_default alias
  local -a aliases=()
  for path in "$project_dir"/presets/*.preset; do
    [[ -e $path || -L $path ]] || continue
    preset=${path##*/}; preset=${preset%.preset}
    [[ $preset =~ ^[a-z][a-z0-9-]*$ && -f $path && ! -L $path ]] || die "Invalid preset file: $path"
    name= description= default_seen=false is_default=false
    aliases=()
    while IFS= read -r line || [[ -n $line ]]; do
      if [[ -z $description && $line == '# Description: '* ]]; then description=${line#\# Description: }; fi
      line=${line%%#*}
      read -r directive value extra <<< "$line"
      case $directive in
        desktop|desktop-alias|desktop-default)
          desktop_validate_metadata "$directive" "$value" "$extra" "$preset"
          case $directive in
            desktop)
              [[ -z $name ]] || die "Multiple desktop declarations in $preset"
              name=$value ;;
            desktop-alias) aliases+=("$value") ;;
            desktop-default)
              [[ $default_seen == false ]] || die "Multiple desktop-default declarations in $preset"
              default_seen=true
              [[ $value != yes ]] || is_default=true ;;
          esac ;;
      esac
    done < "$path"
    if [[ -z $name ]]; then
      [[ ${#aliases[@]} == 0 && $default_seen == false ]] || die "Desktop metadata in $preset requires a desktop declaration"
      continue
    fi
    desktop_register_alias "$name" "$name"
    for alias in "${aliases[@]}"; do desktop_register_alias "$alias" "$name"; done
    desktop_names+=("$name")
    desktop_presets[$name]=$preset
    desktop_by_preset[$preset]=$name
    desktop_descriptions[$name]=$description
    desktop_alias_names[$name]=${aliases[*]}
    if [[ $is_default == true ]]; then
      [[ -z $desktop_default ]] || die "Multiple default desktops: $desktop_default and $name"
      desktop_default=$name
    fi
  done
  [[ -n $desktop_default ]] || die 'Register exactly one default desktop with desktop-default yes'
  desktop_aliases[default]=$desktop_default
  desktop_registry_loaded=true
}

list_desktops() {
  desktops_load_registry
  local name label
  for name in "${desktop_names[@]}"; do
    label=$name
    [[ $name != "$desktop_default" ]] || label+=' (default)'
    printf '  %-19s %s' "$label" "${desktop_descriptions[$name]}"
    [[ -z ${desktop_alias_names[$name]} ]] || printf ' [aliases: %s]' "${desktop_alias_names[$name]}"
    printf '\n'
  done
}

desktops_resolve_request() {
  local choice=$1 name preset added=false
  local -a normalized=()
  desktops_load_registry
  if [[ -n $choice ]]; then
    [[ $choice =~ ^[a-z][a-z0-9-]*$ && ${desktop_aliases[$choice]+registered} ]] || die "Unknown desktop: $choice (use --list-desktops)"
    name=${desktop_aliases[$choice]}
    # Replace directly requested desktop presets in place. Dependency presets
    # retain their own requirements; incompatible dependencies still conflict.
    for preset in "${requested_presets[@]}"; do
      [[ $preset =~ ^[a-z][a-z0-9-]*$ ]] || die "Invalid preset name: $preset"
      if [[ ${desktop_by_preset[$preset]+registered} ]]; then
        if [[ $added == false ]]; then normalized+=("${desktop_presets[$name]}"); added=true; fi
      else
        normalized+=("$preset")
      fi
    done
    [[ $added == true ]] || normalized+=("${desktop_presets[$name]}")
    requested_presets=("${normalized[@]}")
  elif ((${#requested_presets[@]} == 0)); then
    requested_presets=("${desktop_presets[$desktop_default]}")
  fi
}

desktops_validate_selection() {
  local preset module capability selected=
  for preset in "${selected_presets[@]}"; do
    if [[ ${desktop_by_preset[$preset]+registered} ]]; then
      if [[ -n $selected ]]; then
        selection_diagnostic desktop_selection "Conflicting desktop selections: $selected and ${desktop_by_preset[$preset]}"
      else
        selected=${desktop_by_preset[$preset]}
      fi
    fi
  done
  [[ -n $selected ]] || return 0
  for module in "${steps[@]}"; do
    for capability in ${module_exclusive[$module]:-}; do
      if [[ $capability == desktop-shell ]]; then return 0; fi
    done
  done
  selection_diagnostic missing_capability 'A registered desktop must select a module providing desktop-shell' '' '' '' desktop-shell
}
