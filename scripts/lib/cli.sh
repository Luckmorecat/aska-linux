#!/bin/bash
# Dispatch only. Selection and lifecycle behavior remain in the shared runner.
aska_usage() {
  cat <<'USAGE'
Usage: aska --help
       aska --version
       aska setup [setup options]
       aska verify [selection options]
       aska update [--plan [--json]]

setup   Preview by default; use --apply to install and configure.
verify  Alias for setup --verify; checks the saved selection unless one is given.
update  Update installed components; --plan is read-only, apply needs sudo and a terminal.

Run aska setup --help for desktops, presets, reports and recovery options.
Apply normally finishes after verification. Use --require-confirmation with
--apply to opt into the 10-minute access-confirmation window.
Aska CLI releases are downloaded from GitHub releases and installed with pacman -U.
Update uses the reviewed Lucid target shipped by that CLI bundle.
USAGE
}

aska_main() {
  local command=${1:---help} version library
  if (($#)); then shift; fi
  case $command in
    --help|-h|--version)
      if (($#)); then printf 'Error: %s accepts no arguments\n' "$command" >&2; return 1; fi
      if [[ $command == --version ]]; then
        [[ -f $project_dir/VERSION ]] || { printf 'Error: missing Aska VERSION resource\n' >&2; return 1; }
        read -r version < "$project_dir/VERSION"
        [[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { printf 'Error: invalid Aska VERSION resource\n' >&2; return 1; }
        printf 'aska %s\n' "$version"
      else
        aska_usage
      fi
      ;;
    update)
      [[ -f $project_dir/scripts/lib/update.sh && ! -L $project_dir/scripts/lib/update.sh ]] || {
        printf 'Error: incomplete Aska bundle: scripts/lib/update.sh\n' >&2
        return 1
      }
      source "$project_dir/scripts/lib/update.sh"
      aska_update "$@"
      ;;
    setup|verify)
      for library in runner presets desktops modules diagnostics bootstrap transaction plan; do
        [[ -f $project_dir/scripts/lib/$library.sh && ! -L $project_dir/scripts/lib/$library.sh ]] || {
          printf 'Error: incomplete Aska bundle: scripts/lib/%s.sh\n' "$library" >&2
          return 1
        }
      done
      source "$project_dir/scripts/lib/runner.sh"
      setup_command='aska setup'
      # Direct calls preserve errexit within lifecycle hooks.
      if [[ $command == verify ]]; then
        setup_main --verify "$@"
      else
        setup_main "$@"
      fi
      ;;
    *) printf 'Error: unknown command: %s (use aska --help)\n' "$command" >&2; return 1 ;;
  esac
}
