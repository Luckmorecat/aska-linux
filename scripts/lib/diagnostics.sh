#!/usr/bin/env bash
# Selection diagnostics are data; ordinary setup still stops at the first error.
declare -a diagnostic_codes=() diagnostic_messages=() diagnostic_modules=()
declare -a diagnostic_related=() diagnostic_packages=() diagnostic_capabilities=()
declare -a diagnostic_severities=()

selection_diagnostic() {
  local code=$1 message=$2 module=${3:-} related=${4:-} package=${5:-} capability=${6:-}
  if [[ ${collect_diagnostics:-false} != true ]]; then die "$message"; fi
  diagnostic_codes+=("$code")
  diagnostic_messages+=("$message")
  diagnostic_modules+=("$module")
  diagnostic_related+=("$related")
  diagnostic_packages+=("$package")
  diagnostic_capabilities+=("$capability")
  diagnostic_severities+=(error)
}
