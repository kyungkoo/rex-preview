#!/bin/bash
# Install rex-preview and bind Shift+Cmd+M in Rex to toggle the preview pane.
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
-- rex-preview: Shift+Cmd+M toggles the preview pane beside the focused pane.
-- Written by rex-preview's install.sh; loaded from init.lua with $REQUIRE.
local LABELS = { preview = true, mermaid = true }

rex.action{
  name     = "rex_preview_pane",
  title    = "Preview: Toggle Pane",
  category = "Preview",
  keywords = "preview mermaid diagram image",
  run      = function(ctx)
    local sid = ctx.session_id
    local bid = ctx.block_id
    if not sid then return end

    local blocks = rex.session.list_blocks({ session_id = sid }).blocks or {}
    local mine
    for _, b in ipairs(blocks) do
      if b.block_id == bid then mine = b; break end
    end

    if mine and LABELS[mine.label] then
      rex.call("block.close", { session_id = sid, block_id = bid })
      return
    end
    if mine then
      local closed = false
      for _, b in ipairs(blocks) do
        if LABELS[b.label] and b.window_id == mine.window_id then
          rex.call("block.close", { session_id = sid, block_id = b.block_id })
          closed = true
        end
      end
      if closed then return end
    end

    local cwd = os.getenv("HOME") or "/"
    local flag
    if bid then
      local ok, proc = pcall(rex.block.call, "com.superlogical.terminal", "process", { session_id = sid, block_id = bid })
      if ok and proc and proc.foreground then
        local fg = proc.foreground
        if fg.cwd and fg.cwd ~= "" then cwd = fg.cwd end
        local name = ((fg.argv0 or "") .. " " .. (fg.invoked_path or "")):lower()
        if name:find("claude", 1, true) then flag = "--claude"
        elseif name:find("codex", 1, true) then flag = "--codex"
        elseif name:find("agy", 1, true) or name:find("antigravity", 1, true) then flag = "--agy"
        end
      end
    end

    local argv = { "/usr/bin/env", "python3", "$APP/$NAME", "view" }
    if flag then argv[#argv + 1] = flag end

    rex.session.new_split({
      session_id = sid,
      anchor_id  = bid,
      direction  = "horizontal",
      side       = "after",
      ratio      = 0.6,
      focus      = false,
      layout     = {
        block = {
          flavor  = "com.superlogical.terminal.shell",
          label   = "preview",
          options = {
            command = argv,
            shell   = "none",
            cwd     = cwd,
          },
        },
      },
    })
  end,
}

rex.bind("shift+cmd+m", "rex_preview_pane")
EOF
touch "$CONF"
grep -qxF "$REQUIRE" "$CONF" || printf '%s\n' "$REQUIRE" >> "$CONF"
echo "Wrote $LUA and added $REQUIRE to $CONF"

"$APP/$NAME" update
reload_rex
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to PATH to run '$NAME' from a shell." ;; esac
