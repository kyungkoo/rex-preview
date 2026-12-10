#!/bin/bash
# Install rex-preview and bind Option+Cmd+M in Rex to toggle the preview pane.
#   ./install.sh            install (or update) on this Mac
#   ./install.sh --uninstall
set -euo pipefail

NAME="rex-preview"
SRC="$(cd "$(dirname "$0")" && pwd)/$NAME"
APP="${XDG_DATA_HOME:-$HOME/.local/share}/$NAME"   # program and mermaid.js
BIN="$HOME/.local/bin"                             # command link
CONF="${REX_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/rex/init.lua}"
LUA="$(dirname "$CONF")/$NAME.lua"                 # the Rex action, loaded by init.lua
REQUIRE="require(\"$NAME\")"

edit_conf() {  # $1: awk program run over init.lua in place
  [ -f "$CONF" ] || return 0
  /usr/bin/awk "$1" "$CONF" > "$CONF.$NAME.tmp" && mv "$CONF.$NAME.tmp" "$CONF"
}

remove_old() {  # earlier versions: mmd, and blocks pasted into init.lua
  if [ -f "$BIN/mmd" ] && grep -q "mermaid" "$BIN/mmd" 2>/dev/null; then
    rm -f "$BIN/mmd"   # only ours, not MultiMarkdown's mmd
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

cat > "$LUA" <<EOF
-- rex-preview: Option+Cmd+M toggles the preview pane beside the focused pane.
-- Written by rex-preview's install.sh; loaded from init.lua with $REQUIRE.
rex.action{
  name     = "rex_preview_pane",
  title    = "Preview: Toggle Pane",
  category = "Preview",
  keywords = "preview mermaid diagram image",
  run      = function(ctx)
    local home = os.getenv("HOME") or ""
    local r, err = rex.exec({ "/usr/bin/env", "python3", "$APP/$NAME", "pane" }, {
      env = {
        REX_BLOCK = ctx.block_id or "",
        HOME      = home,
        TMPDIR    = os.getenv("TMPDIR") or "/tmp",
        PATH      = home .. "/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
      },
      timeout = 25,
    })
    if r == nil then error(err, 0) end
    if not r.ok then error(r.stderr ~= "" and r.stderr or r.stdout, 0) end
  end,
}

rex.bind("alt+cmd+m", "rex_preview_pane")
EOF
touch "$CONF"
grep -qxF "$REQUIRE" "$CONF" || printf '%s\n' "$REQUIRE" >> "$CONF"
echo "Wrote $LUA and added $REQUIRE to $CONF"

"$APP/$NAME" update
reload_rex
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to PATH to run '$NAME' from a shell." ;; esac
