#!/usr/bin/env bash
# Registry data is safe to load while parsing presets. Module code is loaded
# separately, only after all selected presets have been validated.
declare -A module_files=(
  [admin]=admin.sh
  [ssh]=ssh.sh
  [firewall]=firewall.sh
  [guest-agent]=guest-agent.sh
  [desktop]=desktop.sh
  [hardware-amd]=hardware-amd.sh
  [hardware-nvidia]=hardware-nvidia.sh
)
declare -A module_phases=(
  [admin]='plan preflight backup configure verify'
  [ssh]='plan preflight backup configure verify'
  [firewall]='plan preflight backup configure verify'
  [guest-agent]='plan preflight configure verify'
  [desktop]='plan preflight install backup configure verify'
  [hardware-amd]='plan'
  [hardware-nvidia]='plan preflight'
)
# Files this feature retains on confirmation, including older pending backups.
declare -A module_state_files=([firewall]='ssh-source')
declare -A module_loaded=() module_file_loaded=()

module_known() {
  [[ $1 =~ ^[a-z][a-z0-9-]*$ && ${module_files[$1]+registered} ]]
}

modules_load_selected() {
  local module file phase hook
  for module in "${steps[@]}"; do
    module_known "$module" || die "Unknown module: $module"
    [[ ! ${module_loaded[$module]+loaded} ]] || continue
    file=$project_dir/scripts/modules/${module_files[$module]}
    if [[ ! ${module_file_loaded[$file]+loaded} ]]; then
      [[ -f $file && ! -L $file ]] || die "Missing or symlinked module: $module"
      source "$file"
      module_file_loaded[$file]=1
    fi
    for phase in ${module_phases[$module]}; do
      hook=module_${module//-/_}_$phase
      declare -F "$hook" >/dev/null || die "Missing module hook: $hook"
    done
    module_loaded[$module]=1
  done
}

modules_run() {
  local phase=$1 module hook
  shift
  case $phase in
    plan|preflight|install|backup|configure|verify) ;;
    *) die "Unknown module phase: $phase" ;;
  esac
  for module in "${steps[@]}"; do
    module_known "$module" || die "Unknown module: $module"
    [[ ${module_loaded[$module]+loaded} ]] || die "Module is not loaded: $module"
    if [[ " ${module_phases[$module]} " == *" $phase "* ]]; then
      hook=module_${module//-/_}_$phase
      # Invoke directly: an if/! /|| wrapper would disable errexit inside hooks.
      "$hook" "$@"
    fi
  done
}

modules_confirm_state() {
  local module file
  for module in "${steps[@]}"; do
    for file in ${module_state_files[$module]:-}; do
      cp "$transaction/$file" "$state/$file"
    done
  done
}
