#!/bin/sh
set -eu

REPO="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT HUP INT TERM
mkdir -p "$TMP/t"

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
VER="$(HOME="$H3" XDG_DATA_HOME="$H3/.local/share" "$H3/.local/bin/rex-preview" --version)"
[ "$VER" = "local" ] || { echo "FAIL: expected version 'local', got '$VER'"; exit 1; }
[ "$(cat "$H3/.local/share/rex-preview/APP_VERSION")" = "local" ] || { echo "FAIL: APP_VERSION mismatch"; exit 1; }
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

    # Pipe install with --ref override
    routes["/raw/dev-branch/rex-preview"] = (200, bin_bytes)
    routes["/raw/dev-branch/rex-preview.lua"] = (200, lua_bytes)
    rr = subprocess.run(["sh", "-s", "--", "--ref", "dev-branch"], input=script_bytes, cwd=repo, env=env, capture_output=True)
    assert rr.returncode == 0, rr.stderr.decode()
    ver_ref = subprocess.check_output(
        [os.path.join(home, ".local", "bin", "rex-preview"), "--version"], env=env, text=True
    ).strip()
    assert ver_ref == "ref:dev-branch", f"expected ref:dev-branch, got {ver_ref!r}"

    # Checksum mismatch must fail without modifying installed version
    routes["/releases/download/v0.9.0/checksums.txt"] = (200, b"0" * 64 + b"  rex-preview\n")
    rb = subprocess.run(["sh"], input=script_bytes, cwd=repo, env=env, capture_output=True)
    assert rb.returncode != 0, "expected checksum mismatch failure"
    ver_after = subprocess.check_output(
        [os.path.join(home, ".local", "bin", "rex-preview"), "--version"], env=env, text=True
    ).strip()
    assert ver_after == "ref:dev-branch", f"version mutated after failed checksum: {ver_after!r}"
finally:
    httpd.shutdown()
    httpd.server_close()

# 5. Piped main fallback when no release exists (HTTP 404) and abort on HTTP 403
class FallbackH(http.server.BaseHTTPRequestHandler):
    mode = "404"
    def do_GET(self):
        if self.path == "/releases/latest":
            self.send_response(404 if self.mode == "404" else 403)
            self.end_headers()
            return
        if self.path == "/raw/main/rex-preview":
            self.send_response(200)
            self.send_header("Content-Length", str(len(bin_bytes)))
            self.end_headers()
            self.wfile.write(bin_bytes)
            return
        if self.path == "/raw/main/rex-preview.lua":
            self.send_response(200)
            self.send_header("Content-Length", str(len(lua_bytes)))
            self.end_headers()
            self.wfile.write(lua_bytes)
            return
        self.send_response(404)
        self.end_headers()
    def log_message(self, *a):
        pass

httpd2 = socketserver.TCPServer(("127.0.0.1", 0), FallbackH)
port2 = httpd2.server_address[1]
t2 = threading.Thread(target=httpd2.serve_forever, daemon=True)
t2.start()
try:
    h5 = home + "_fb"
    os.makedirs(h5, exist_ok=True)
    env2 = dict(env, HOME=h5, XDG_DATA_HOME=os.path.join(h5, ".local", "share"),
                XDG_CONFIG_HOME=os.path.join(h5, ".config"),
                REX_PREVIEW_GITHUB_BASE=f"http://127.0.0.1:{port2}",
                REX_PREVIEW_RAW_BASE=f"http://127.0.0.1:{port2}/raw")
    FallbackH.mode = "403"
    r403 = subprocess.run(["sh"], input=script_bytes, cwd=repo, env=env2, capture_output=True)
    assert r403.returncode != 0, "HTTP 403 must not fall back to main"

    FallbackH.mode = "404"
    r404 = subprocess.run(["sh"], input=script_bytes, cwd=repo, env=env2, capture_output=True)
    assert r404.returncode == 0, r404.stderr.decode()
    assert "main" in (r404.stdout.decode() + r404.stderr.decode()).lower()
    ver_main = subprocess.check_output(
        [os.path.join(h5, ".local", "bin", "rex-preview"), "--version"], env=env2, text=True
    ).strip()
    assert ver_main == "main", f"expected main, got {ver_main!r}"
finally:
    httpd2.shutdown()
    httpd2.server_close()
PYEOF

echo "PASS: test_install.sh"
