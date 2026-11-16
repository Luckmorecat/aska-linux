#!/usr/bin/env bash
# Read-only selection reports. No feature module is loaded by this path.
plan_json_string() {
  local value=$1 character number index
  case $value in
    *[\\\"$'\001'-$'\037']*)
      printf '"'
      for ((index=0; index<${#value}; index++)); do
        character=${value:index:1}
        case $character in
          '"'|'\') printf '\\%s' "$character" ;;
          $'\n') printf '\\n' ;;
          $'\r') printf '\\r' ;;
          $'\t') printf '\\t' ;;
          *)
            printf -v number '%d' "'$character"
            if ((number < 32)); then printf '\\u%04x' "$number"; else printf '%s' "$character"; fi ;;
        esac
      done
      printf '"' ;;
    *) printf '"%s"' "$value" ;;
  esac
}

plan_json_array() {
  local value separator=
  printf '['
  for value in "$@"; do
    printf '%s' "$separator"; plan_json_string "$value"; separator=,
  done
  printf ']'
}

plan_json_words() {
  local -a values=()
  read -r -a values <<< "$1"
  plan_json_array "${values[@]}"
}

plan_has_errors() {
  local severity
  for severity in "${diagnostic_severities[@]}"; do
    [[ $severity != error ]] || return 0
  done
  return 1
}

plan_json_diagnostics() {
  local index separator=
  printf '['
  for index in "${!diagnostic_codes[@]}"; do
    printf '%s{"code":' "$separator"; plan_json_string "${diagnostic_codes[$index]}"
    printf ',"severity":'; plan_json_string "${diagnostic_severities[$index]}"
    printf ',"message":'; plan_json_string "${diagnostic_messages[$index]}"
    printf ',"module":'; plan_json_string "${diagnostic_modules[$index]}"
    printf ',"related_module":'; plan_json_string "${diagnostic_related[$index]}"
    printf ',"package":'; plan_json_string "${diagnostic_packages[$index]}"
    printf ',"capability":'; plan_json_string "${diagnostic_capabilities[$index]}"
    printf '}'; separator=,
  done
  printf ']'
}

plan_json_modules() {
  local module separator=
  printf '['
  for module in "$@"; do
    printf '%s{"id":' "$separator"; plan_json_string "$module"
    printf ',"file":'; plan_json_string "scripts/modules/${module_files[$module]}"
    printf ',"phases":'; plan_json_words "${module_phases[$module]}"
    printf ',"requires":'; plan_json_words "${module_requires[$module]:-}"
    printf ',"provides":'; plan_json_words "${module_exclusive[$module]:-}"
    printf ',"package_conflicts":'; plan_json_words "${module_package_conflicts[$module]:-}"
    printf ',"selected_by":'; plan_json_words "${module_presets[$module]:-}"
    printf '}'; separator=,
  done
  printf ']'
}

plan_json_packages() {
  local package index separator= origin_separator
  printf '['
  for package in "${packages[@]}"; do
    printf '%s{"name":' "$separator"; plan_json_string "$package"
    printf ',"installed_version":'
    if [[ ${plan_installed_versions[$package]+installed} ]]; then
      plan_json_string "${plan_installed_versions[$package]}"
    else printf 'null'; fi
    printf ',"origins":['; origin_separator=
    for index in ${package_origin_indices[$package]:-}; do
      printf '%s{"preset":' "$origin_separator"; plan_json_string "${package_origin_presets[$index]}"
      printf ',"manifest":'; plan_json_string "packages/${package_origin_manifests[$index]}"
      printf ',"line":%s}' "${package_origin_lines[$index]}"
      origin_separator=,
    done
    printf ']}'; separator=,
  done
  printf ']'
}

plan_json_manifests() {
  local manifest separator=
  printf '['
  for manifest in "${selected_manifests[@]}"; do
    printf '%s{"path":' "$separator"; plan_json_string "packages/$manifest"
    printf ',"presets":'; plan_json_words "${manifest_presets[$manifest]:-}"
    printf '}'; separator=,
  done
  printf ']'
}

plan_emit_json() {
  local valid=true
  if plan_has_errors; then valid=false; fi
  printf '{"schema_version":1,"kind":"selection","scope":'
  plan_json_string "${plan_scope:-selection}"
  printf ',"valid":%s,"request":{"presets":' "$valid"; plan_json_array "${plan_requested[@]}"
  printf ',"desktop":'; plan_json_string "$desktop_choice"
  printf '},"selection":{"requested_presets":'; plan_json_array "${requested_presets[@]}"
  printf ',"presets":'; plan_json_array "${selected_presets[@]}"
  printf ',"modules":'; plan_json_modules "${steps[@]}"
  printf '},"packages":'; plan_json_packages
  printf ',"manifests":'; plan_json_manifests
  printf ',"diagnostics":'; plan_json_diagnostics
  printf ',"checks":{"selection":'; plan_json_string "${plan_selection_check:-not_checked}"
  printf ',"installed_packages":'; plan_json_string "${plan_installed_check:-not_checked}"
  printf ',"versions":"not_checked","platform":"not_checked","accounts":"not_checked","module_preflight":"not_checked","runtime":"not_checked"}}\n'
}

plan_emit_text() {
  local package index label count severity
  printf 'Selection report (read-only; no feature code or host preflight)\n'
  printf 'Presets: %s\nModules: %s\n\nPackages and origins:\n' "${selected_presets[*]}" "${steps[*]}"
  for package in "${packages[@]}"; do
    count=0
    for index in ${package_origin_indices[$package]:-}; do count=$((count + 1)); done
    label=PACKAGE
    ((count < 2)) || label=SHARED
    printf '  %-7s %s' "$label" "$package"
    if [[ ${plan_installed_versions[$package]+installed} ]]; then printf ' (installed %s)' "${plan_installed_versions[$package]}"; fi
    printf '\n'
    for index in ${package_origin_indices[$package]:-}; do
      printf '    %s -> packages/%s:%s\n' "${package_origin_presets[$index]:-(standalone manifest)}" "${package_origin_manifests[$index]}" "${package_origin_lines[$index]}"
    done
  done
  printf '\nDiagnostics:\n'
  for index in "${!diagnostic_codes[@]}"; do
    severity=${diagnostic_severities[$index]}
    printf '  %s [%s] %s\n' "${severity^^}" "${diagnostic_codes[$index]}" "${diagnostic_messages[$index]}"
  done
  if ((${#diagnostic_codes[@]} == 0)); then printf '  No declared selection conflicts.\n'; fi
  printf '\nInstalled package checks: %s\n' "${plan_installed_check:-not_checked}"
  printf 'Versions, platform, accounts, module preflight and runtime: not checked.\n'
}

plan_check_installed() {
  local inventory package version module
  plan_scope=installed
  plan_installed_check=unavailable
  if ! command -v pacman >/dev/null || ! inventory=$(pacman -Q 2>/dev/null); then
    selection_diagnostic installed_query_failed 'Cannot read installed packages with pacman -Q; installed conflicts were not checked'
    return 0
  fi
  while read -r package version; do
    [[ -n $package && -n $version ]] || continue
    plan_installed_versions[$package]=$version
  done <<< "$inventory"
  plan_installed_check=passed
  for module in "${steps[@]}"; do
    for package in ${module_package_conflicts[$module]:-}; do
      if [[ ${plan_installed_versions[$package]+installed} ]]; then
        selection_diagnostic installed_package_conflict "$module conflicts with installed package $package; Aska does not remove conflicting packages" "$module" '' "$package"
        plan_installed_check=failed
      fi
    done
  done
}

plan_emit_catalog() {
  local preset name separator= module
  local -a all_modules=("${!module_files[@]}")
  desktops_load_registry
  for preset in "$project_dir"/presets/*.preset; do
    name=${preset##*/}; name=${name%.preset}; load_preset "$name"
  done
  printf '{"schema_version":1,"kind":"catalog","presets":['
  for preset in "${selected_presets[@]}"; do
    printf '%s{"name":' "$separator"; plan_json_string "$preset"
    printf ',"description":'; plan_json_string "${preset_descriptions[$preset]:-}"
    printf ',"requires":'; plan_json_words "${preset_dependencies[$preset]}"
    printf ',"manifests":'; plan_json_words "${preset_manifests[$preset]}"
    printf ',"modules":'; plan_json_words "${preset_modules[$preset]}"
    printf '}'; separator=,
  done
  printf '],"modules":'; plan_json_modules "${all_modules[@]}"
  printf ',"packages":'; plan_json_packages
  printf ',"manifests":'; plan_json_manifests
  printf ',"desktops":{"default":'; plan_json_string "$desktop_default"
  printf ',"entries":['; separator=
  for name in "${desktop_names[@]}"; do
    printf '%s{"name":' "$separator"; plan_json_string "$name"
    printf ',"preset":'; plan_json_string "${desktop_presets[$name]}"
    printf ',"aliases":'; plan_json_words "${desktop_alias_names[$name]}"
    printf '}'; separator=,
  done
  printf ']}}\n'
}

plan_fail() {
  plan_selection_check=failed
  selection_diagnostic invalid_input "$*"
  if [[ $plan_output == json ]]; then plan_emit_json; else plan_emit_text; fi
  exit 1
}

plan_run() {
  local status=0
  collect_diagnostics=true
  plan_requested=("${requested_presets[@]}")
  if [[ $plan_catalog == true ]]; then plan_emit_catalog; return; fi
  resolve_presets "$desktop_choice"
  has_step admin || selection_diagnostic missing_admin 'Presets must include the base admin step' admin
  plan_selection_check=passed
  if plan_has_errors; then plan_selection_check=failed; fi
  if [[ $plan_check_host == true ]]; then plan_check_installed; fi
  if [[ $plan_output == json ]]; then plan_emit_json; else plan_emit_text; fi
  if plan_has_errors; then status=1; fi
  return "$status"
}
