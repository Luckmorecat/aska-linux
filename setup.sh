#!/usr/bin/env bash
# Entry point for a booted Arch installation. Preview is the default.
set -euo pipefail
export LC_ALL=C
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$project_dir/scripts/lib/runner.sh"
setup_main "$@"
