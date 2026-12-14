<p align="center">
  <img src="assets/icon.png" alt="Rex Preview" width="160" />
</p>

# Rex Preview

**English** | [한국어](README.ko.md)

An unofficial tool that shows the mermaid diagrams and image files in Claude Code, Codex, or agy answers as pictures, in a pane beside them in [Rex](https://www.superlogical.com/rex).

```mermaid
graph LR
  A["Claude / Codex / agy transcript"] -->|polled every second| M["rex-preview view"]
  M -->|macOS WebKit| P[PNG]
  P -->|kitty graphics| R["Rex pane on the right"]
```

![rex-preview in Rex](assets/preview.png)

## Requirements

- macOS and Rex for Mac
- `python3` (if missing: `xcode-select --install`)

No browser or Node is needed. Rendering uses the WebKit that ships with macOS, and mermaid.js is downloaded once at install time.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/kyungkoo/rex-preview/main/install.sh | sh
```

Installs the latest GitHub Release (verified with SHA-256 checksums, falling back to `main` if no release is published yet). To install from a local clone instead:

```sh
git clone https://github.com/kyungkoo/rex-preview.git && cd rex-preview
./install.sh
```

| What | Where |
|---|---|
| Program and mermaid.js | `~/.local/share/rex-preview/` |
| Command (link) | `~/.local/bin/rex-preview` |
| `⇧⌘M` key binding (Rex action) | `~/.config/rex/rex-preview.lua` |
| Loading the action | one `require("rex-preview")` line in `~/.config/rex/init.lua` |

Running it again is safe, verifies Rex config with `rex config check` (rolling back on failure), and cleans up installs of earlier versions (`mmd`, or a block pasted into `init.lua`).

### Update & Uninstall

```sh
rex-preview update                 # update rex-preview, rex-preview.lua, and mermaid.js
rex-preview update --mermaid-only  # update mermaid.js only
rex-preview --version              # show installed version
rex-preview uninstall              # remove rex-preview, Rex config, and cache
```

If `rex-preview` is not on `PATH`, you can also uninstall via one-liner:

```sh
curl -fsSL https://raw.githubusercontent.com/kyungkoo/rex-preview/main/install.sh | sh -s -- --uninstall
```

## Usage

In a Rex pane running Claude Code, Codex, or agy, press `⇧⌘M` to open the preview pane on the right; press it again to close it. The preview follows the agent and working folder of that pane to pick the conversation. It shows one picture at a time, fitted to the pane and centred, and jumps to the first picture of each new answer that has one.

| What it shows | When |
|---|---|
| mermaid diagrams | ```` ```mermaid ```` blocks in an answer |
| Image files (PNG, JPG, GIF, WebP, HEIC, TIFF, BMP, SVG) | when a path in the answer (markdown link, backticks, or a bare path) is an existing file; relative paths are resolved against the conversation's folder |

Large images are scaled down to 2400 px, and `o` opens the original file.

Click the controls in the top right of the preview with a mouse or trackpad. Use `[-]` and `[+]` to adjust zoom, or click the percentage to fit the picture to the pane. In Rex, click `[⛶]` to maximize the preview pane and click it again to restore the split.

| Preview key | Action |
|---|---|
| `←` `→` (or `h` `l`) | previous / next picture, across answers |
| `-` / `+` (or `=`) | decrease / increase zoom by 10% of the fitted size (10–400%) |
| `0` | reset to fit the pane |
| `o` | open the current picture in its default app |
| `q` | close the pane |

When the picture extends beyond the pane, click and drag it with a mouse or trackpad to pan. Click the percentage or press `0` to fit and center the picture. Zoom persists across pictures and pane resizes. Each new picture starts centered. Reopening the pane resets zoom to 100%.

| Command | Action |
|---|---|
| `rex-preview update` | update rex-preview, rex-preview.lua, and mermaid.js (use `--mermaid-only` for mermaid.js only, `--ref <ref>` for testing) |
| `rex-preview --version` | print the installed version |
| `rex-preview uninstall` | remove rex-preview, its Rex config, and cached renders |
| `rex-preview` | open the latest answer's diagrams in a browser |
| `rex-preview watch` | live browser view |
| `rex-preview notes.md` | render the mermaid blocks of a markdown file |

`view` and `watch` check the active transcript once a second and process new lines incrementally. When no session is available, the interval between searches increases to a maximum of five seconds.

In `view`, you can navigate or press `q` to quit while rendering is in progress. Zooming and panning change the visible region of the same PNG without creating copies at different scales. For redraws on resize, the pane caches up to 16 MiB of encoded data for one image. Larger transfers bypass the cache and stream from the file in 3 KiB chunks. The 16 MiB limit applies only to the transfer cache.

Rendered diagrams (`mmd-<hash>.png`) and converted images (`img-<hash>.png`) are cached per session in `$TMPDIR/rex-preview/<session-id>/`. macOS removes them with its other old temporary files.

## Platforms

Rendering and image conversion use the tools that come with each platform. Only macOS (WebKit, `sips`) is supported for now; Windows and Linux support is under review.
