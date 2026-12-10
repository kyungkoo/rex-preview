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
BEGIN="-- >>> $NAME >>>"
END="-- <<< $NAME <<<"

strip_block() {  # $1 $2: begin and end markers
  [ -f "$CONF" ] || return 0
  /usr/bin/awk -v b="$1" -v e="$2" '$0==b{skip=1} !skip{print} $0==e{skip=0}' "$CONF" > "$CONF.$NAME.tmp"
  mv "$CONF.$NAME.tmp" "$CONF"
}

remove_old_mmd() {  # the earlier version was called mmd
  if [ -f "$BIN/mmd" ] && grep -q "mermaid" "$BIN/mmd" 2>/dev/null; then
    rm -f "$BIN/mmd"   # only ours, not MultiMarkdown's mmd
  fi
  rm -rf "${XDG_DATA_HOME:-$HOME/.local/share}/mmd"
  strip_block "-- >>> mmd (mermaid pane) >>>" "-- <<< mmd (mermaid pane) <<<"
}

reload_rex() {
  if command -v rex >/dev/null 2>&1; then
    rex config reload && echo "Rex config reloaded."
  else
    echo "Run 'rex config reload' (or restart Rex) to apply the key binding."
  fi
}

if [ "${1:-}" = "--uninstall" ]; then
  rm -f "$BIN/$NAME"
  rm -rf "$APP"
  strip_block "$BEGIN" "$END"
  remove_old_mmd
  reload_rex
  echo "Removed $NAME."
  exit 0
fi

command -v python3 >/dev/null || { echo "python3 is required (xcode-select --install)"; exit 1; }

remove_old_mmd
mkdir -p "$APP" "$BIN" "$(dirname "$CONF")"
install -m 755 "$SRC" "$APP/$NAME"
ln -sf "$APP/$NAME" "$BIN/$NAME"
echo "Installed $APP/$NAME (command: $BIN/$NAME)"

strip_block "$BEGIN" "$END"
cat >> "$CONF" <<EOF
$BEGIN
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
$END
EOF
echo "Added Option+Cmd+M to $CONF"

"$APP/$NAME" update
reload_rex
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to PATH to run '$NAME' from a shell." ;; esac
