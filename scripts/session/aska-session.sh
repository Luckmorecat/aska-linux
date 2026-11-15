#!/usr/bin/env bash
# Sourced by a compositor launcher running as the logging-in user.
aska_seed_config() {
  local defaults=$1 config=${XDG_CONFIG_HOME:-$HOME/.config}
  local sources source relative target
  umask 077
  sources=$(find "$defaults" -type f -print) || return 1
  [[ -n $sources ]] || { printf 'Desktop starter files are missing.\n' >&2; return 1; }
  while IFS= read -r source; do
    relative=${source#"$defaults/"}
    target=$config/$relative
    if declare -F aska_seed_skip >/dev/null && aska_seed_skip "$relative" "$config"; then
      continue
    fi
    [[ ! -e $target && ! -L $target ]] || continue
    mkdir -p -- "$(dirname -- "$target")"
    cp --no-clobber -- "$source" "$target"
    if declare -F aska_seeded >/dev/null; then aska_seeded "$relative" "$config" "$target"; fi
  done <<< "$sources"
}

aska_session_before_start() {
  local hook=/etc/aska/session-before-start
  if [[ -e $hook || -L $hook ]]; then
    [[ ! -L $hook && -x $hook ]] || { printf 'Invalid managed session hook: %s\n' "$hook" >&2; return 1; }
    "$hook"
  fi
}
