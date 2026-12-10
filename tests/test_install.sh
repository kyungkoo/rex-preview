#!/bin/bash
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

run_uninstall() {
  local home="$1"
  HOME="$home" XDG_DATA_HOME="$home/.local/share" XDG_CONFIG_HOME="$home/.config" \
    PATH="/usr/bin:/bin" "$REPO/install.sh" --uninstall >/dev/null
}

H1="$TMP/home1"
mkdir -p "$H1/.local/bin" "$H1/.config/rex"
printf '#!/bin/sh\necho multimarkdown\n' > "$H1/.local/bin/mmd"
run_uninstall "$H1"
[ -f "$H1/.local/bin/mmd" ] || { echo "FAIL: unrelated mmd binary was removed"; exit 1; }

H2="$TMP/home2"
mkdir -p "$H2/.local/bin" "$H2/.config/rex"
printf '#!/usr/bin/env python3\n# legacy mermaid viewer\n' > "$H2/.local/bin/mmd"
run_uninstall "$H2"
[ ! -e "$H2/.local/bin/mmd" ] || { echo "FAIL: legacy mermaid mmd script was not removed"; exit 1; }

echo "PASS: test_install.sh"
