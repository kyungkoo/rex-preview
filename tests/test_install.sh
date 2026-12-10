#!/bin/sh
set -eu

REPO="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT HUP INT TERM

# 1. POSIX sh syntax check
sh -n "$REPO/install.sh"

run_uninstall() {
  home="$1"
  HOME="$home" XDG_DATA_HOME="$home/.local/share" XDG_CONFIG_HOME="$home/.config" \
    TMPDIR="$TMP/t" PATH="/usr/bin:/bin" sh "$REPO/install.sh" --uninstall >/dev/null
}

# 2. Offline legacy mmd preservation and cleanup
H1="$TMP/home1"
mkdir -p "$H1/.local/bin" "$H1/.config/rex"
printf '#!/bin/sh\necho multimarkdown\n' > "$H1/.local/bin/mmd"
run_uninstall "$H1"
[ -f "$H1/.local/bin/mmd" ] || { echo "FAIL: unrelated mmd binary was removed"; exit 1; }

H2="$TMP/home2"
mkdir -p "$H2/.local/bin" "$H2/.config/rex"
printf '#!/usr/bin/env python3\n# legacy mermaid viewer\n' > "$H2/.local/bin/mmd"
run_uninstall "$H2"
[ ! -e "$H2/.local/bin/mmd" ] || { echo "FAIL: legacy mermaid mmd script was not removed"; exit 1; }

# 3. Local clone install via POSIX sh
H3="$TMP/home3"
mkdir -p "$H3"
HOME="$H3" XDG_DATA_HOME="$H3/.local/share" XDG_CONFIG_HOME="$H3/.config" \
  TMPDIR="$TMP/t" PATH="/usr/bin:/bin" REX_PREVIEW_SKIP_MERMAID=1 \
  sh "$REPO/install.sh" >/dev/null
VER="$("$H3/.local/bin/rex-preview" --version)"
[ "$VER" = "local" ] || { echo "FAIL: expected version 'local', got '$VER'"; exit 1; }
[ -f "$H3/.config/rex/rex-preview.lua" ] || { echo "FAIL: rex-preview.lua missing"; exit 1; }
grep -qxF 'require("rex-preview")' "$H3/.config/rex/init.lua" || { echo "FAIL: require line missing"; exit 1; }

# 4. Piped stdin install & uninstall from inside repo cwd (must NOT misdetect as local)
H4="$TMP/home4"
mkdir -p "$H4"
python3 - "$REPO" "$H4" "$TMP/t" <<'PYEOF'
import hashlib, http.server, os, socketserver, subprocess, sys, threading

repo, home, tmpdir = sys.argv[1], sys.argv[2], sys.argv[3]
with open(os.path.join(repo, "rex-preview"), "rb") as f:
    bin_bytes = f.read()
with open(os.path.join(repo, "rex-preview.lua"), "rb") as f:
    lua_bytes = f.read()
checksums = (
    f"{hashlib.sha256(bin_bytes).hexdigest()}  rex-preview\n"
    f"{hashlib.sha256(lua_bytes).hexdigest()}  rex-preview.lua\n"
).encode()

routes = {
    "/releases/tag/v0.9.0": (200, b"ok"),
    "/releases/download/v0.9.0/rex-preview": (200, bin_bytes),
    "/releases/download/v0.9.0/rex-preview.lua": (200, lua_bytes),
    "/releases/download/v0.9.0/checksums.txt": (200, checksums),
}

class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/releases/latest":
            self.send_response(302)
            self.send_header("Location", "/releases/tag/v0.9.0")
            self.end_headers()
            return
        if self.path in routes:
            code, body = routes[self.path]
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()
    def log_message(self, *a):
        pass

httpd = socketserver.TCPServer(("127.0.0.1", 0), H)
port = httpd.server_address[1]
t = threading.Thread(target=httpd.serve_forever, daemon=True)
t.start()
try:
    env = {
        "HOME": home,
        "XDG_DATA_HOME": os.path.join(home, ".local", "share"),
        "XDG_CONFIG_HOME": os.path.join(home, ".config"),
        "TMPDIR": tmpdir,
        "PATH": "/usr/bin:/bin",
        "REX_PREVIEW_SKIP_MERMAID": "1",
        "REX_PREVIEW_GITHUB_BASE": f"http://127.0.0.1:{port}",
        "REX_PREVIEW_RAW_BASE": f"http://127.0.0.1:{port}/raw",
    }
    with open(os.path.join(repo, "install.sh"), "rb") as f:
        script_bytes = f.read()

    # Pipe install while cwd is repo root
    r = subprocess.run(["sh"], input=script_bytes, cwd=repo, env=env, capture_output=True)
    assert r.returncode == 0, r.stderr.decode()
    ver = subprocess.check_output(
        [os.path.join(home, ".local", "bin", "rex-preview"), "--version"], env=env, text=True
    ).strip()
    assert ver == "v0.9.0", f"expected v0.9.0 from piped release install, got {ver!r}"

    # Pipe uninstall
    ru = subprocess.run(["sh", "-s", "--", "--uninstall"], input=script_bytes, cwd=repo, env=env, capture_output=True)
    assert ru.returncode == 0, ru.stderr.decode()
    assert not os.path.lexists(os.path.join(home, ".local", "bin", "rex-preview"))
    assert not os.path.exists(os.path.join(home, ".local", "share", "rex-preview"))
finally:
    httpd.shutdown()
    httpd.server_close()
PYEOF

echo "PASS: test_install.sh"
