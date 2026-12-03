#!/usr/bin/env bash
# Registry data is safe to load while parsing presets. Module code is loaded
# separately, only after all selected presets have been validated.
source "${BASH_SOURCE[0]%/*}/diagnostics.sh"
source "${BASH_SOURCE[0]%/*}/unit-status.sh"
declare -A module_files=(
  [admin]=admin.sh
  [ssh]=ssh.sh
  [firewall]=firewall.sh
  [guest-agent]=guest-agent.sh
  [docker]=docker.sh
  [swap-zram]=swap-zram.sh
  [swap-file]=swap-file.sh
  [hibernate]=hibernate.sh
  [apparmor]=apparmor.sh
  [upkeep]=upkeep.sh
  [microcode]=microcode.sh
  [gpu]=gpu.sh
  [desktop]=desktop.sh
  [bluetooth]=bluetooth.sh
  [keyring]=keyring.sh
  [chrome]=chrome.sh
  [hyprland-core]=hyprland-core.sh
  [hyprland]=hyprland.sh
  [waybar]=waybar.sh
  [lucid]=lucid.sh
  [niri-core]=niri-core.sh
  [niri]=niri.sh
  [noctalia]=noctalia.sh
  [multilib]=multilib.sh
  [hardware-amd]=hardware-amd.sh
  [hardware-nvidia]=hardware-nvidia.sh
)
declare -A module_phases=(
  [admin]='plan preflight backup configure verify'
  [ssh]='plan preflight backup configure verify'
  [firewall]='plan preflight backup configure verify'
  [guest-agent]='plan preflight configure verify'
  [docker]='plan preflight backup configure verify'
  [swap-zram]='plan preflight backup configure verify'
  [swap-file]='plan preflight backup configure verify'
  [hibernate]='plan preflight backup configure verify'
  [apparmor]='plan preflight backup configure verify'
  [upkeep]='plan preflight backup configure verify'
  [microcode]='plan install verify'
  [gpu]='plan install verify'
  [desktop]='plan preflight backup configure verify activate'
  [bluetooth]='plan preflight backup configure verify'
  [keyring]='plan preflight backup configure verify'
  [chrome]='plan preflight install backup configure verify'
  [hyprland-core]='plan preflight backup configure verify'
  [hyprland]='plan preflight backup configure verify'
  [waybar]='plan preflight backup configure verify'
  [lucid]='plan preflight install backup configure verify'
  [niri-core]='plan preflight backup configure verify'
  [niri]='plan preflight backup configure verify'
  [noctalia]='plan preflight backup configure verify'
  [multilib]='plan preflight verify'
  [hardware-amd]='plan'
  [hardware-nvidia]='plan preflight'
)
# Files this feature retains on confirmation, including older pending backups.
declare -A module_state_files=([firewall]='ssh-source')
declare -A module_loaded=() module_file_loaded=()
# Exactly one provider may own an exclusive capability in a selection.
declare -A module_exclusive=(
  [hyprland-core]=desktop-compositor [niri-core]=desktop-compositor
  [hyprland]=desktop-shell [waybar]=desktop-shell [lucid]=desktop-shell
  [niri]=desktop-shell [noctalia]=desktop-shell
)
# Implementation/context prerequisites must already precede their consumers.
# A desktop-shell provider need not use the shipped Hyprland desktop core.
declare -A module_requires=(
  [hibernate]=swap-file
  [ssh]=admin
  [desktop]=admin
  [keyring]='admin desktop'
  [hyprland-core]=desktop
  [hyprland]='desktop hyprland-core'
  [waybar]='desktop hyprland-core'
  [lucid]='admin desktop hyprland-core bluetooth'
  [niri-core]=desktop
  [niri]='desktop niri-core'
  [noctalia]='desktop niri-core'
)
# Runtime backends (polkitd, hypridle, PipeWire, portals) are shared dependencies.
declare -A module_package_conflicts=(
  [hyprland]='aska-lucid waybar mako dunst swaync fuzzel swayidle niri noctalia'
  [waybar]='aska-lucid dunst swaync swayidle niri noctalia'
  [lucid]='waybar mako dunst swaync fuzzel mate-polkit hyprlock swayidle niri noctalia'
  [niri-core]='hyprland xdg-desktop-portal-hyprland'
  [niri]='aska-lucid waybar mako dunst swaync fuzzel hypridle hyprlock noctalia'
  [noctalia]='aska-lucid waybar mako dunst swaync fuzzel hypridle hyprlock swayidle swaylock mate-polkit'
)

modules_validate_selection() {
  local module prerequisite capability previous
  local -A providers=() earlier=()
  for module in "${steps[@]}"; do
    for prerequisite in ${module_requires[$module]:-}; do
      if ! has_step "$prerequisite"; then
        selection_diagnostic module_prerequisite "Module $module requires module $prerequisite" "$module" "$prerequisite"
      elif [[ ! ${earlier[$prerequisite]+selected} ]]; then
        selection_diagnostic module_order "Module $prerequisite must precede module $module" "$module" "$prerequisite"
      fi
    done
    earlier[$module]=1
    for capability in ${module_exclusive[$module]:-}; do
      previous=${providers[$capability]:-}
      if [[ -n $previous && $previous != "$module" ]]; then
        selection_diagnostic exclusive_capability "Conflicting modules: $previous and $module both provide $capability; select one desktop" "$module" "$previous" '' "$capability"
      else
        providers[$capability]=$module
      fi
    done
  done
  if has_step desktop; then
    [[ ${providers[desktop-compositor]+selected} ]] || selection_diagnostic missing_capability 'Desktop core requires a desktop compositor; select a complete desktop preset' desktop '' '' desktop-compositor
    [[ ${providers[desktop-shell]+selected} ]] || selection_diagnostic missing_capability 'Desktop core requires a desktop shell; select --desktop NAME or a complete desktop preset' desktop '' '' desktop-shell
  fi
}

modules_check_selected_package_conflicts() {
  local module=$1 package
  for package in ${module_package_conflicts[$module]:-}; do
    if [[ ${package_seen[$package]+selected} ]]; then
      selection_diagnostic selected_package_conflict "$module conflicts with selected package $package" "$module" '' "$package"
    fi
  done
}

modules_check_package_conflicts() {
  local module=$1 package
  modules_check_selected_package_conflicts "$module"
  for package in ${module_package_conflicts[$module]:-}; do
    if pacman -Q "$package" >/dev/null 2>&1; then
      die "$module conflicts with installed package $package; use a fresh installation or review a manual desktop migration first (Aska does not remove conflicting packages)"
    fi
  done
}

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
    plan|preflight|install|backup|configure|verify|activate) ;;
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
  local destination=${1:-$state} module file
  for module in "${steps[@]}"; do
    for file in ${module_state_files[$module]:-}; do
      cp "$transaction/$file" "$destination/$file"
    done
  done
}
