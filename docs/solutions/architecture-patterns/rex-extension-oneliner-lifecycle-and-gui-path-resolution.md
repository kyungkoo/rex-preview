---
title: "Rex Extension One-Liner Lifecycle and GUI Path Resolution"
date: 2026-12-10
category: architecture-patterns
module: installer-and-cli
problem_type: architecture_pattern
component: tooling
severity: medium
applies_when:
  - "Updating or porting rex-preview install, update, or uninstall flows (including future Linux/Windows support)"
  - "Modifying rex-preview.lua path resolution or Rex config check/reload handling"
  - "Writing cross-platform shell tests that run on both macOS and Ubuntu GitHub Actions"
tags:
  - rex
  - installer
  - one-liner
  - lua
  - rollback
  - github-releases
  - cross-platform
---

# Rex Extension One-Liner Lifecycle and GUI Path Resolution

## Context

In PR #6, `rex-preview` moved from a clone-dependent bash `install.sh` (with install-time `@APP@`/`@NAME@` string substitution into `rex-preview.lua`) to a thin POSIX `sh` one-liner bootstrapper delegating lifecycle operations (`install`, `update`, `uninstall`, `--version`) to the Python CLI. Implementing and reviewing this lifecycle surfaced four non-obvious constraints specific to Rex on macOS, GitHub Releases, and macOS-vs-Ubuntu shell behavior that are easy to regress when adding Windows (`install.ps1`) or Linux support.

## Guidance

### 1. Resolve `rex-preview.lua` via the user bin symlink, not `XDG_DATA_HOME`
- macOS Rex is launched via LaunchServices and typically lacks shell-exported `XDG_DATA_HOME` and `~/.local/bin` on `PATH`.
- Because `_apply_install` in `rex-preview` always symlinks `~/.local/bin/rex-preview` to `DATA_DIR/rex-preview`, `rex-preview.lua` can execute `<home>/.local/bin/rex-preview` without install-time path substitution and still honor custom `XDG_DATA_HOME` installations as well as remote SSH servers (`ctx.server`).
- In Lua, the empty string `""` is truthy. Always guard `os.getenv("HOME")` with a non-empty check before falling back to `proc.home` (returned by `detect_agent` in `rex-preview.lua`):
  ```lua
  local env_home = os and os.getenv and os.getenv("HOME")
  local local_home = (env_home and env_home ~= "") and env_home or home
  ```

### 2. Separate `rex config check` (rollback gate) from `rex config reload` (non-fatal)
- `rex config check` honors the `REX_CONFIG` environment variable and validates `init.lua` and `rex-preview.lua` syntax/loading without requiring a running Rex GUI.
- `rex config reload` fails whenever the Rex server is not currently running (a normal state during offline or headless setup).
- Snapshot all four targets (`DATA_DIR/rex-preview`, `DATA_DIR/APP_VERSION`, `rex-preview.lua`, and `init.lua`) before staging writes in `_apply_install` (`rex-preview`). Roll back all four on `rex config check` failure to prevent split-brain upgrades.
- Defer `~/.local/bin/rex-preview` symlink creation and `_remove_legacy_mmd` cleanup until **after** `rex config check` passes so a failed check never leaves a dangling symlink or irreversibly deletes legacy files. Treat `rex config reload` failure in `_reload_rex` as a non-fatal warning.

### 3. Discover releases via `releases/latest` HTTP redirect, not `api.github.com`
- Unauthenticated `api.github.com/repos/.../releases/latest` is capped at 60 requests/hour per IP (frequently hit on shared NATs and CI) and requires JSON parsing in POSIX `sh`.
- Both `_resolve_latest_release_tag` in `rex-preview` and `install.sh` resolve `https://github.com/kyungkoo/rex-preview/releases/latest` and parse `/releases/tag/<tag>` from the final redirect URL.
- Fall back to `main` **only** when no release exists (redirect to `/releases` or HTTP `404`). Never fall back to `main` on HTTP `403`/`429`/`5xx`, network errors, missing `checksums.txt`, or checksum mismatches.
- Keep app version metadata in `DATA_DIR/APP_VERSION` (`APP_VERSION_FILE` in `rex-preview`) rather than `DATA_DIR/VERSION`, which `mermaid_version()` reads and hashes into rendered PNG cache keys.

### 4. Guard piped `install.sh` detection and pre-create custom `TMPDIR` for GNU `mktemp`
- When piped (`curl ... | sh`), `$0` is `sh` and `dirname "$0"` is `.`. Checking `[ -f "$DIR/rex-preview" ]` without verifying that `$0` is a real script file misdetects a piped install as a local checkout install whenever `cwd` is the repository.
- In `install.sh`, only enter local mode when `$0` is not a shell name (`sh`, `bash`, `zsh`, `dash`, `-*`) and `[ -f "$0" ]` holds. Keep local `./install.sh --uninstall` strictly offline so isolated tests (`PATH="/usr/bin:/bin"`) pass without network access.
- When tests override `TMPDIR` (as in `tests/test_install.sh`), always `mkdir -p "$TMPDIR"` first: BSD `mktemp` on macOS may tolerate or mask a missing parent, whereas GNU `mktemp` on `ubuntu-latest` CI fails immediately.

## Why This Matters

- Ignoring LaunchServices environment differences breaks `⇧⌘M` in Rex GUI for any user with a custom `XDG_DATA_HOME`.
- Rolling back on `rex config reload` failure makes installation impossible whenever Rex is closed, while partial rollback leaves mismatched binary and Lua files or dangling symlinks.
- Falling back to `main` on HTTP `403` silently bypasses SHA-256 verification under rate limiting.
- Omitting `mkdir -p` on a test `TMPDIR` passes locally on macOS and fails only when a release tag triggers `.github/workflows/release.yml` on Ubuntu.

## When to Apply

- When adding Windows `install.ps1` or Linux installer/rendering support to `rex-preview`.
- When modifying `rex-preview.lua` execution paths, `_apply_install` / `cmd_uninstall` in `rex-preview`, `install.sh`, or `.github/workflows/release.yml`.
- When adding shell tests under `tests/` that run in both local macOS and Ubuntu GitHub Actions environments.

## Examples

- **Rollback ordering (`rex-preview`, `_apply_install`):** stage `APP`, `APP_VERSION`, `rex-preview.lua`, and `init.lua` -> run `rex config check` (restore all 4 on failure) -> create `BIN/rex-preview` symlink and run `_remove_legacy_mmd` -> run non-fatal `_reload_rex`.
- **Offline test isolation (`tests/test_install.sh`):** create `TMPDIR` (`mkdir -p "$TMP/t"`) and pass `REX_PREVIEW_SKIP_MERMAID=1` so install tests do not hit `registry.npmjs.org` or `cdn.jsdelivr.net`.

## Related

- Implementation plan: `docs/plans/2026-12-10-1614-feat-oneliner-lifecycle-plan.md`
- Shipped in: PR #6 (`feat: one-liner install, unified update, and clone-free uninstall lifecycle`)
