#!/usr/bin/env bash
# Token-level edits of systemd-boot Type 1 entries, shared by the modules that
# need a kernel parameter. Recovery handlers cannot use these helpers: a saved
# handler must stay self-contained, so each module keeps its own.

boot_entries_path() {
  bootctl --print-boot-path 2>/dev/null
}

boot_entries_root_token() {
  tr ' ' '\n' < /proc/cmdline | grep -m1 '^root='
}

# Type 1 entries that boot this root filesystem.
boot_entries_for_root() {
  local boot root entry
  boot=$(boot_entries_path) || return 1
  root=$(boot_entries_root_token) || return 1
  for entry in "$boot"/loader/entries/*.conf; do
    [[ -f $entry && ! -L $entry ]] || continue
    awk -v root="$root" '$1 == "options" { for (i = 2; i <= NF; i++) if ($i == root) found = 1 }
      END { exit !found }' "$entry" && printf '%s\n' "$entry"
  done
  return 0
}

# Prints the entry's option tokens matching the extended regular expression.
boot_entries_tokens() {
  awk -v pattern="$2" '$1 == "options" { for (i = 2; i <= NF; i++) if ($i ~ pattern) found = found (found == "" ? "" : " ") $i }
    END { print found }' "$1"
}

boot_entries_append() {
  local entry=$1 tokens=$2 temporary=$1.aska-new
  # Append to the last options line; systemd-boot joins repeated lines.
  awk -v tokens="$tokens" '
    { lines[NR] = $0; if ($1 == "options") last = NR }
    END { for (i = 1; i <= NR; i++) print (i == last ? lines[i] " " tokens : lines[i]) }' "$entry" > "$temporary" ||
    { rm -f -- "$temporary"; return 1; }
  # Best effort: FAT has no per-file mode or owner to copy.
  chmod --reference="$entry" "$temporary" 2>/dev/null || true
  chown --reference="$entry" "$temporary" 2>/dev/null || true
  sync "$temporary" && mv -T -- "$temporary" "$entry" || { rm -f -- "$temporary"; return 1; }
}
