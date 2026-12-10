#!/bin/bash
set -euo pipefail

NAME="rex-preview"
DIR="$(cd "$(dirname "$0")" && pwd)"
SRC="$DIR/$NAME"
LUA_SRC="$DIR/$NAME.lua"
APP="${XDG_DATA_HOME:-$HOME/.local/share}/$NAME"
BIN="$HOME/.local/bin"
CONF="${REX_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/rex/init.lua}"
LUA="$(dirname "$CONF")/$NAME.lua"
REQUIRE="require(\"$NAME\")"

edit_conf() {
  [ -f "$CONF" ] || return 0
  /usr/bin/awk "$1" "$CONF" > "$CONF.$NAME.tmp" && mv "$CONF.$NAME.tmp" "$CONF"
}

remove_old() {
  if [ -f "$BIN/mmd" ] && grep -q "mermaid" "$BIN/mmd" 2>/dev/null; then
    rm -f "$BIN/mmd"
  fi
  rm -rf "${XDG_DATA_HOME:-$HOME/.local/share}/mmd"
  edit_conf '/^-- >>> (mmd \(mermaid pane\)|rex-preview) >>>$/{skip=1} !skip{print} /^-- <<< (mmd \(mermaid pane\)|rex-preview) <<<$/{skip=0}'
}

reload_rex() {
  if command -v rex >/dev/null 2>&1; then
    rex config reload && echo "Rex config reloaded."
  else
    echo "Run 'rex config reload' (or restart Rex) to apply the key binding."
  fi
}

if [ "${1:-}" = "--uninstall" ]; then
  remove_old
  if [ -f "$CONF" ]; then
    grep -vxF "$REQUIRE" "$CONF" > "$CONF.$NAME.tmp" || true
    mv "$CONF.$NAME.tmp" "$CONF"
  fi
  rm -f "$BIN/$NAME" "$LUA"
  rm -rf "$APP"
  reload_rex
  echo "Removed $NAME."
  exit 0
fi

command -v python3 >/dev/null || { echo "python3 is required (xcode-select --install)"; exit 1; }

remove_old
mkdir -p "$APP" "$BIN" "$(dirname "$CONF")"
install -m 755 "$SRC" "$APP/$NAME"
ln -sf "$APP/$NAME" "$BIN/$NAME"
echo "Installed $APP/$NAME (command: $BIN/$NAME)"

python3 -c 'import sys; s = open(sys.argv[1]).read(); open(sys.argv[2], "w").write(s.replace("@APP@", sys.argv[3]).replace("@NAME@", sys.argv[4]))' "$LUA_SRC" "$LUA" "$APP" "$NAME"
touch "$CONF"
grep -qxF "$REQUIRE" "$CONF" || printf '%s\n' "$REQUIRE" >> "$CONF"
echo "Wrote $LUA and added $REQUIRE to $CONF"

"$APP/$NAME" update
reload_rex
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to PATH to run '$NAME' from a shell." ;; esac
