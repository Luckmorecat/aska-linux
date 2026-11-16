#!/bin/bash
# Isolate Python from caller imports, startup hooks and bytecode writes.
aska_update() {
  [[ -f $project_dir/scripts/lib/update.py && ! -L $project_dir/scripts/lib/update.py ]] || {
    printf 'Error: incomplete Aska bundle: scripts/lib/update.py\n' >&2
    return 1
  }
  /usr/bin/python -I -B "$project_dir/scripts/lib/update.py" "$@"
}
