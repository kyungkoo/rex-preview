#!/bin/sh
set -eu

NAME="rex-preview"
GITHUB_BASE="${REX_PREVIEW_GITHUB_BASE:-https://github.com/kyungkoo/rex-preview}"
RAW_BASE="${REX_PREVIEW_RAW_BASE:-https://raw.githubusercontent.com/kyungkoo/rex-preview}"
UNINSTALL=0
REF="${REX_PREVIEW_REF:-}"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --uninstall)
      UNINSTALL=1
      shift
      ;;
    --ref)
      [ "$#" -ge 2 ] || { echo "$NAME: --ref requires a value" >&2; exit 2; }
      REF="$2"
      shift 2
      ;;
    --ref=*)
      REF="${1#--ref=}"
      shift
      ;;
    *)
      echo "$NAME: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

command -v python3 >/dev/null 2>&1 || {
  echo "python3 is required (macOS: xcode-select --install)" >&2
  exit 1
}

# Detect local checkout execution only when $0 is an actual script file,
# not when piped via stdin (e.g. `curl ... | sh` while cwd happens to be the repo).
LOCAL_DIR=""
case "$0" in
  sh|*/sh|bash|*/bash|zsh|*/zsh|dash|*/dash|-*) ;;
  *)
    if [ -f "$0" ]; then
      cand="$(cd "$(dirname "$0")" 2>/dev/null && pwd || true)"
      if [ -n "$cand" ] && [ -f "$cand/$NAME" ] && [ -f "$cand/$NAME.lua" ]; then
        LOCAL_DIR="$cand"
      fi
    fi
    ;;
esac

if [ -n "$LOCAL_DIR" ] && [ -z "$REF" ]; then
  if [ "$UNINSTALL" -eq 1 ]; then
    exec python3 "$LOCAL_DIR/$NAME" uninstall
  fi
  exec python3 "$LOCAL_DIR/$NAME" install --source "$LOCAL_DIR" --install-version local
fi

command -v curl >/dev/null 2>&1 || {
  echo "curl is required for one-liner install" >&2
  exit 1
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT HUP INT TERM

validate_downloads() {
  python3 - "$TMP/$NAME" "$TMP/$NAME.lua" <<'PYEOF'
import os, sys

for path in sys.argv[1:]:
    name = os.path.basename(path)
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 20:
        sys.exit(f"rex-preview: downloaded {name} is unexpectedly empty or truncated")
    head = data[:512].lstrip().lower()
    if head.startswith(b"<!doctype") or head.startswith(b"<html"):
        sys.exit(f"rex-preview: downloaded {name} looks like an HTML error page")
    if name == "rex-preview":
        first = data.splitlines()[0] if data.splitlines() else b""
        if not (first.startswith(b"#!") and b"python" in first):
            sys.exit(f"rex-preview: downloaded {name} is missing a Python shebang")
    elif name == "rex-preview.lua":
        if b"rex.action" not in data:
            sys.exit(f"rex-preview: downloaded {name} does not look like a Rex Lua module")
PYEOF
}

download_ref() {
  ref="$1"
  curl -fsSL "$RAW_BASE/$ref/$NAME" -o "$TMP/$NAME"
  curl -fsSL "$RAW_BASE/$ref/$NAME.lua" -o "$TMP/$NAME.lua"
  validate_downloads
}

verify_checksums() {
  python3 - "$TMP/checksums.txt" "$TMP/$NAME" "$TMP/$NAME.lua" <<'PYEOF'
import hashlib, os, re, sys

cs_path = sys.argv[1]
files = sys.argv[2:]
table = {}
with open(cs_path, "r", encoding="utf-8", errors="replace") as f:
    for line in f:
        parts = line.strip().split()
        if len(parts) >= 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            table[parts[-1].lstrip("*")] = parts[0].lower()

for path in files:
    name = os.path.basename(path)
    expected = table.get(name)
    if not expected:
        sys.exit(f"rex-preview: checksums.txt is missing entry for {name}")
    with open(path, "rb") as f:
        actual = hashlib.sha256(f.read()).hexdigest()
    if actual != expected:
        sys.exit(f"rex-preview: checksum mismatch for {name}")
PYEOF
}

if [ -n "$REF" ]; then
  download_ref "$REF"
  INSTALL_VER="ref:$REF"
else
  META="$(curl -sSL -o /dev/null -w '%{http_code} %{url_effective}' "$GITHUB_BASE/releases/latest")"
  HTTP_CODE="${META%% *}"
  FINAL_URL="${META#* }"
  FINAL_URL="${FINAL_URL%/}"

  case "$HTTP_CODE:$FINAL_URL" in
    200:*/releases/tag/*)
      TAG="${FINAL_URL##*/releases/tag/}"
      curl -fsSL "$GITHUB_BASE/releases/download/$TAG/checksums.txt" -o "$TMP/checksums.txt"
      curl -fsSL "$GITHUB_BASE/releases/download/$TAG/$NAME" -o "$TMP/$NAME"
      curl -fsSL "$GITHUB_BASE/releases/download/$TAG/$NAME.lua" -o "$TMP/$NAME.lua"
      verify_checksums
      INSTALL_VER="$TAG"
      ;;
    404:*|200:*/releases)
      echo "$NAME: no GitHub release found; falling back to 'main' branch."
      download_ref main
      INSTALL_VER="main"
      ;;
    *)
      echo "$NAME: failed to resolve latest release (HTTP $HTTP_CODE from $FINAL_URL)" >&2
      exit 1
      ;;
  esac
fi

if [ "$UNINSTALL" -eq 1 ]; then
  python3 "$TMP/$NAME" uninstall
else
  python3 "$TMP/$NAME" install --source "$TMP" --install-version "$INSTALL_VER"
fi
