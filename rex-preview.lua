local LABELS = { preview = true, mermaid = true }
local AGENT_FLAGS = {
  { "claude", "--claude" },
  { "codex", "--codex" },
  { "agy", "--agy" },
  { "antigravity", "--agy" },
}

local function detect_agent(api, sid, bid)
  if not bid then return nil, nil, nil end
  local ok, proc = pcall(api.block.call, "com.superlogical.terminal", "process", { session_id = sid, block_id = bid })
  if not ok or not proc then return nil, nil, nil end
  local home = (proc.home and proc.home ~= "") and proc.home or nil
  local fg = proc.foreground
  if not fg then return nil, home, nil end
  local cwd = (fg.cwd and fg.cwd ~= "") and fg.cwd or nil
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

    local cwd, home, flag = detect_agent(api, sid, bid)

    local env_home = os and os.getenv and os.getenv("HOME")
    local local_home = (env_home and env_home ~= "") and env_home or home

    local argv
    if not ctx.server then
      if local_home then
        argv = { "/usr/bin/env", "python3", local_home .. "/.local/bin/rex-preview", "view" }
      else
        argv = { "/usr/bin/env", "rex-preview", "view" }
      end
    elseif home then
      argv = { "/usr/bin/env", "python3", home .. "/.local/bin/rex-preview", "view" }
    else
      argv = { "/usr/bin/env", "rex-preview", "view" }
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
