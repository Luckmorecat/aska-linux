#!/usr/bin/env bash
# Compatibility entry point. Copy the whole repository, including setup.sh and scripts/lib/.
set -euo pipefail
project_dir=$(cd -- "$(dirname -- "$0")/.." && pwd)
exec /bin/bash "$project_dir/setup.sh" --preset security --preset ssh "$@"
