#!/bin/bash
# Install mmd and bind Option+Cmd+M in Rex to toggle the mermaid pane.
#   ./install.sh            install (or update) on this Mac
#   ./install.sh --uninstall
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)/mmd"
BIN="$HOME/.local/bin"
CONF="${REX_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/rex/init.lua}"
BEGIN="-- >>> mmd (mermaid pane) >>>"
END="-- <<< mmd (mermaid pane) <<<"

strip_block() {
  [ -f "$CONF" ] || return 0
  /usr/bin/awk -v b="$BEGIN" -v e="$END" '$0==b{skip=1} !skip{print} $0==e{skip=0}' "$CONF" > "$CONF.mmd.tmp"
  mv "$CONF.mmd.tmp" "$CONF"
}

reload_rex() {
  if command -v rex >/dev/null 2>&1; then
    rex config reload && echo "Rex config reloaded."
  else
    echo "Run 'rex config reload' (or restart Rex) to apply the key binding."
  fi
}

if [ "${1:-}" = "--uninstall" ]; then
  rm -f "$BIN/mmd"
  strip_block
  reload_rex
  echo "Removed mmd. (Downloaded mermaid.js is in ~/.local/share/mmd; delete it if you like.)"
  exit 0
fi

command -v python3 >/dev/null || { echo "python3 is required (xcode-select --install)"; exit 1; }

mkdir -p "$BIN" "$(dirname "$CONF")"
install -m 755 "$SRC" "$BIN/mmd"
echo "Installed $BIN/mmd"

strip_block
cat >> "$CONF" <<EOF
$BEGIN
rex.action{
  name     = "mermaid_pane",
  title    = "Mermaid: Toggle Diagram Pane",
  category = "Mermaid",
  keywords = "mermaid diagram mmd",
  run      = function(ctx)
    local home = os.getenv("HOME") or ""
    local r, err = rex.exec({ "/usr/bin/env", "python3", home .. "/.local/bin/mmd", "pane" }, {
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
rex.bind("alt+cmd+m", "mermaid_pane")
$END
EOF
echo "Added Option+Cmd+M to $CONF"

"$BIN/mmd" update
reload_rex
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to PATH to run 'mmd' from a shell." ;; esac
