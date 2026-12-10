#!/bin/bash
set -euo pipefail

NAME="rex-preview"
SRC="$(cd "$(dirname "$0")" && pwd)/$NAME"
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
-- Written by rex-preview's install.sh; loaded from init.lua with $REQUIRE.
local LABELS = { preview = true, mermaid = true }
local AGENT_FLAGS = {
  { "claude", "--claude" },
  { "codex", "--codex" },
  { "agy", "--agy" },
  { "antigravity", "--agy" },
}

local function detect_agent(api, sid, bid, is_remote)
  local fallback_home = not is_remote and os.getenv("HOME") or nil
  if not bid then return fallback_home, fallback_home, nil end
  local ok, proc = pcall(api.block.call, "com.superlogical.terminal", "process", { session_id = sid, block_id = bid })
  local home = (ok and proc and proc.home and proc.home ~= "") and proc.home or fallback_home
  local fg = ok and proc and proc.foreground
  if not fg then return home, home, nil end
  local cwd = (fg.cwd and fg.cwd ~= "") and fg.cwd or home
  local name = ((fg.argv0 or "") .. " " .. (fg.invoked_path or "")):lower()
  for _, pair in ipairs(AGENT_FLAGS) do
    if name:find(pair[1], 1, true) then return cwd, home, pair[2] end
  end
  return cwd, home, nil
end

rex.action{
  name     = "rex_preview_pane",
  title    = "Preview: Toggle Pane",
  category = "Preview",
  keywords = "preview mermaid diagram image",
  run      = function(ctx)
    local api = ctx.server and rex.server(ctx.server) or rex
    local sid = ctx.session_id
    local bid = ctx.block_id
    if not sid and not bid then return end

    local function find_mine(s)
      if not s then return nil, {} end
      local ok, res = pcall(api.session.list_blocks, { session_id = s })
      local blocks = (ok and res and res.blocks) or {}
      for _, b in ipairs(blocks) do
        if b.block_id == bid then return b, blocks end
      end
      return nil, blocks
    end

    local mine, blocks = find_mine(sid)
    if bid and not mine then
      local ok, r = pcall(api.call, "target.resolve", { queries = { bid }, kinds = { "block" } })
      local target = ok and r and r.results and r.results[1] and r.results[1].target
      if target and target.session_id then
        sid = target.session_id
        mine, blocks = find_mine(sid)
      end
    end
    if not sid then return end
    if bid and not mine then bid = nil end

    if mine and LABELS[mine.label] then
      api.call("block.close", { session_id = sid, block_id = bid })
      return
    end
    if mine then
      local closed = false
      for _, b in ipairs(blocks) do
        if LABELS[b.label] and b.window_id == mine.window_id then
          api.call("block.close", { session_id = sid, block_id = b.block_id })
          closed = true
        end
      end
      if closed then return end
    end

    local is_remote = ctx.server ~= nil
    local cwd, home, flag = detect_agent(api, sid, bid, is_remote)

    local argv
    if not is_remote then
      argv = { "/usr/bin/env", "python3", "$APP/$NAME", "view" }
    elseif home then
      argv = { "/usr/bin/env", "python3", home .. "/.local/bin/$NAME", "view" }
    else
      argv = { "/usr/bin/env", "$NAME", "view" }
    end
    if flag then argv[#argv + 1] = flag end

    api.session.new_split({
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
