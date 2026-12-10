import hashlib
import http.server
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REX_PREVIEW = os.path.join(REPO, "rex-preview")
REX_LUA = os.path.join(REPO, "rex-preview.lua")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class MockGitHubServer:
    """Local HTTP server simulating GitHub releases/latest redirects and raw files."""

    def __init__(self, routes, redirects=None):
        self.routes = routes
        self.redirects = redirects or {}
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path in parent.redirects:
                    code, loc = parent.redirects[self.path]
                    self.send_response(code)
                    self.send_header("Location", loc)
                    self.end_headers()
                    return
                if self.path in parent.routes:
                    code, body = parent.routes[self.path]
                    self.send_response(code)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()

            def log_message(self, fmt, *args):
                pass

        self.httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rex-preview-test-")
        self.home = os.path.join(self.tmp, "home")
        self.xdg_data = os.path.join(self.home, ".local", "share")
        self.xdg_config = os.path.join(self.home, ".config")
        self.tmpdir = os.path.join(self.tmp, "tmp")
        os.makedirs(self.home)
        os.makedirs(self.tmpdir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_env(self, extra=None, bin_dir=None):
        path = "/usr/bin:/bin"
        if bin_dir:
            path = f"{bin_dir}:{path}"
        env = {
            "HOME": self.home,
            "XDG_DATA_HOME": self.xdg_data,
            "XDG_CONFIG_HOME": self.xdg_config,
            "TMPDIR": self.tmpdir,
            "PATH": path,
            "REX_PREVIEW_SKIP_MERMAID": "1",
        }
        if extra:
            env.update(extra)
        return env

    def make_fake_rex(self, check_rc=0, reload_rc=0):
        fake_bin = os.path.join(self.tmp, f"fakebin-{check_rc}-{reload_rc}")
        os.makedirs(fake_bin, exist_ok=True)
        rex_path = os.path.join(fake_bin, "rex")
        script = f"""#!/bin/sh
if [ "$1" = "config" ] && [ "$2" = "check" ]; then
  if [ {check_rc} -ne 0 ]; then
    echo "simulated config check error" >&2
  fi
  exit {check_rc}
fi
if [ "$1" = "config" ] && [ "$2" = "reload" ]; then
  exit {reload_rc}
fi
exit 0
"""
        with open(rex_path, "w") as f:
            f.write(script)
        os.chmod(rex_path, 0o755)
        return fake_bin

    def run_cli(self, *args, script=REX_PREVIEW, env=None):
        return subprocess.run(
            [sys.executable, script, *args],
            env=env or self.make_env(),
            capture_output=True,
            text=True,
        )

    def test_install_from_local_source_and_version_isolation(self):
        env = self.make_env()
        r = self.run_cli("install", "--source", REPO, "--install-version", "v0.1.0", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)

        app_bin = os.path.join(self.xdg_data, "rex-preview", "rex-preview")
        app_ver = os.path.join(self.xdg_data, "rex-preview", "APP_VERSION")
        bin_link = os.path.join(self.home, ".local", "bin", "rex-preview")
        lua_dest = os.path.join(self.xdg_config, "rex", "rex-preview.lua")
        init_lua = os.path.join(self.xdg_config, "rex", "init.lua")

        self.assertTrue(os.path.isfile(app_bin))
        self.assertTrue(os.path.islink(bin_link))
        self.assertEqual(os.path.realpath(bin_link), os.path.realpath(app_bin))
        self.assertTrue(os.path.isfile(lua_dest))
        with open(init_lua) as f:
            self.assertIn('require("rex-preview")', f.read())
        with open(app_ver) as f:
            self.assertEqual(f.read().strip(), "v0.1.0")

        # Write a mermaid VERSION file and ensure --version stays isolated
        mermaid_ver = os.path.join(self.xdg_data, "rex-preview", "VERSION")
        with open(mermaid_ver, "w") as f:
            f.write("11.4.0\n")

        rv_installed = self.run_cli("--version", script=app_bin, env=env)
        self.assertEqual(rv_installed.returncode, 0)
        self.assertEqual(rv_installed.stdout.strip(), "v0.1.0")

        # Running from repo checkout must report "local", not installed v0.1.0
        rv_local = self.run_cli("--version", script=REX_PREVIEW, env=env)
        self.assertEqual(rv_local.returncode, 0)
        self.assertEqual(rv_local.stdout.strip(), "local")

        with open(mermaid_ver) as f:
            self.assertEqual(f.read().strip(), "11.4.0")

    def test_update_from_release_with_checksum_verification(self):
        env = self.make_env()
        r = self.run_cli("install", "--source", REPO, "--install-version", "v0.1.0", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)

        with open(REX_PREVIEW, "rb") as f:
            new_bin = f.read() + b"\n# release v0.2.0\n"
        with open(REX_LUA, "rb") as f:
            new_lua = f.read() + b"\n-- release v0.2.0\n"
        checksums = (
            f"{sha256_bytes(new_bin)}  rex-preview\n"
            f"{sha256_bytes(new_lua)}  rex-preview.lua\n"
        ).encode()

        srv = MockGitHubServer(
            routes={
                "/releases/tag/v0.2.0": (200, b"ok"),
                "/releases/download/v0.2.0/rex-preview": (200, new_bin),
                "/releases/download/v0.2.0/rex-preview.lua": (200, new_lua),
                "/releases/download/v0.2.0/checksums.txt": (200, checksums),
            },
            redirects={"/releases/latest": (302, "/releases/tag/v0.2.0")},
        )
        try:
            app_bin = os.path.join(self.xdg_data, "rex-preview", "rex-preview")
            upd_env = self.make_env({
                "REX_PREVIEW_GITHUB_BASE": srv.base_url,
                "REX_PREVIEW_RAW_BASE": srv.base_url + "/raw",
            })
            ru = self.run_cli("update", script=app_bin, env=upd_env)
            self.assertEqual(ru.returncode, 0, ru.stderr)
            rv = self.run_cli("--version", script=app_bin, env=upd_env)
            self.assertEqual(rv.stdout.strip(), "v0.2.0")
            with open(app_bin, "rb") as f:
                self.assertIn(b"# release v0.2.0", f.read())

            # Second update when already at v0.2.0 is a fast no-op
            ru2 = self.run_cli("update", script=app_bin, env=upd_env)
            self.assertEqual(ru2.returncode, 0, ru2.stderr)
            self.assertIn("already the latest", ru2.stdout)
        finally:
            srv.close()

    def test_update_falls_back_to_main_only_when_no_release(self):
        env = self.make_env()
        r = self.run_cli("install", "--source", REPO, "--install-version", "local", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)

        with open(REX_PREVIEW, "rb") as f:
            main_bin = f.read() + b"\n# from main\n"
        with open(REX_LUA, "rb") as f:
            main_lua = f.read() + b"\n-- from main\n"

        srv = MockGitHubServer(
            routes={
                "/releases": (200, b"no releases"),
                "/raw/main/rex-preview": (200, main_bin),
                "/raw/main/rex-preview.lua": (200, main_lua),
            },
            redirects={"/releases/latest": (302, "/releases")},
        )
        try:
            app_bin = os.path.join(self.xdg_data, "rex-preview", "rex-preview")
            upd_env = self.make_env({
                "REX_PREVIEW_GITHUB_BASE": srv.base_url,
                "REX_PREVIEW_RAW_BASE": srv.base_url + "/raw",
            })
            ru = self.run_cli("update", script=app_bin, env=upd_env)
            self.assertEqual(ru.returncode, 0, ru.stderr)
            self.assertIn("main", (ru.stdout + ru.stderr).lower())
            rv = self.run_cli("--version", script=app_bin, env=upd_env)
            self.assertEqual(rv.stdout.strip(), "main")
        finally:
            srv.close()

    def test_update_aborts_on_checksum_mismatch_or_http_error(self):
        env = self.make_env()
        r = self.run_cli("install", "--source", REPO, "--install-version", "v0.1.0", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        app_bin = os.path.join(self.xdg_data, "rex-preview", "rex-preview")
        with open(app_bin, "rb") as f:
            orig_bin = f.read()

        # Case 1: checksum mismatch
        srv_bad = MockGitHubServer(
            routes={
                "/releases/tag/v0.2.0": (200, b"ok"),
                "/releases/download/v0.2.0/rex-preview": (200, b"#!/usr/bin/env python3\ntampered"),
                "/releases/download/v0.2.0/rex-preview.lua": (200, b"rex.action{}"),
                "/releases/download/v0.2.0/checksums.txt": (200, b"0" * 64 + b"  rex-preview\n"),
            },
            redirects={"/releases/latest": (302, "/releases/tag/v0.2.0")},
        )
        try:
            upd_env = self.make_env({
                "REX_PREVIEW_GITHUB_BASE": srv_bad.base_url,
                "REX_PREVIEW_RAW_BASE": srv_bad.base_url + "/raw",
            })
            ru = self.run_cli("update", script=app_bin, env=upd_env)
            self.assertNotEqual(ru.returncode, 0)
            with open(app_bin, "rb") as f:
                self.assertEqual(f.read(), orig_bin)
            rv = self.run_cli("--version", script=app_bin, env=upd_env)
            self.assertEqual(rv.stdout.strip(), "v0.1.0")
        finally:
            srv_bad.close()

        # Case 2: HTTP 403 must NOT fall back to main
        srv_403 = MockGitHubServer(
            routes={
                "/releases/latest": (403, b"rate limited"),
                "/raw/main/rex-preview": (200, orig_bin + b"\n# should not use\n"),
                "/raw/main/rex-preview.lua": (200, b"rex.action{}"),
            },
        )
        try:
            upd_env = self.make_env({
                "REX_PREVIEW_GITHUB_BASE": srv_403.base_url,
                "REX_PREVIEW_RAW_BASE": srv_403.base_url + "/raw",
            })
            ru = self.run_cli("update", script=app_bin, env=upd_env)
            self.assertNotEqual(ru.returncode, 0)
            rv = self.run_cli("--version", script=app_bin, env=upd_env)
            self.assertEqual(rv.stdout.strip(), "v0.1.0")
        finally:
            srv_403.close()

    def test_rollback_on_rex_config_check_failure_and_nonfatal_reload(self):
        # Fresh install with failing rex config check leaves nothing behind
        bad_rex = self.make_fake_rex(check_rc=1, reload_rc=0)
        env_bad = self.make_env(bin_dir=bad_rex)
        r = self.run_cli("install", "--source", REPO, "--install-version", "v0.1.0", env=env_bad)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.xdg_config, "rex", "init.lua")))
        self.assertFalse(os.path.exists(os.path.join(self.xdg_config, "rex", "rex-preview.lua")))
        self.assertFalse(os.path.exists(os.path.join(self.xdg_data, "rex-preview", "rex-preview")))
        self.assertFalse(os.path.exists(os.path.join(self.xdg_data, "rex-preview", "APP_VERSION")))
        self.assertFalse(os.path.lexists(os.path.join(self.home, ".local", "bin", "rex-preview")))

        # Valid install with check=0, reload=1 (Rex not running) must succeed without rollback
        reload_fail_rex = self.make_fake_rex(check_rc=0, reload_rc=1)
        env_ok = self.make_env(bin_dir=reload_fail_rex)
        r2 = self.run_cli("install", "--source", REPO, "--install-version", "v0.1.0", env=env_ok)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        app_bin = os.path.join(self.xdg_data, "rex-preview", "rex-preview")
        lua_dest = os.path.join(self.xdg_config, "rex", "rex-preview.lua")
        init_lua = os.path.join(self.xdg_config, "rex", "init.lua")
        self.assertTrue(os.path.isfile(app_bin))

        # Update with failing rex config check restores all 4 files to v0.1.0
        with open(app_bin, "rb") as f:
            orig_bin = f.read()
        with open(lua_dest, "rb") as f:
            orig_lua = f.read()
        with open(init_lua, "rb") as f:
            orig_init = f.read()
        src_v2 = os.path.join(self.tmp, "src_v2")
        os.makedirs(src_v2)
        with open(os.path.join(src_v2, "rex-preview"), "wb") as f:
            f.write(orig_bin + b"\n# broken v2\n")
        with open(os.path.join(src_v2, "rex-preview.lua"), "w") as f:
            f.write("broken lua syntax (\n")

        r3 = self.run_cli("update", "--source", src_v2, script=app_bin, env=env_bad)
        self.assertNotEqual(r3.returncode, 0)
        with open(app_bin, "rb") as f:
            self.assertEqual(f.read(), orig_bin)
        with open(lua_dest, "rb") as f:
            self.assertEqual(f.read(), orig_lua)
        with open(init_lua, "rb") as f:
            self.assertEqual(f.read(), orig_init)
        rv = self.run_cli("--version", script=app_bin, env=env_bad)
        self.assertEqual(rv.stdout.strip(), "v0.1.0")

    def test_update_ref_and_mutually_exclusive_flags(self):
        env = self.make_env()
        r = self.run_cli("install", "--source", REPO, "--install-version", "v0.1.0", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        app_bin = os.path.join(self.xdg_data, "rex-preview", "rex-preview")

        # Mutually exclusive flags must fail
        r_bad = self.run_cli("update", "--mermaid-only", "--ref", "main", script=app_bin, env=env)
        self.assertNotEqual(r_bad.returncode, 0)

        # Explicit --ref updates from raw/<ref>
        with open(REX_PREVIEW, "rb") as f:
            branch_bin = f.read() + b"\n# branch dev\n"
        with open(REX_LUA, "rb") as f:
            branch_lua = f.read()
        srv = MockGitHubServer(
            routes={
                "/raw/feat-test/rex-preview": (200, branch_bin),
                "/raw/feat-test/rex-preview.lua": (200, branch_lua),
            }
        )
        try:
            upd_env = self.make_env({"REX_PREVIEW_RAW_BASE": srv.base_url + "/raw"})
            ru = self.run_cli("update", "--ref", "feat-test", script=app_bin, env=upd_env)
            self.assertEqual(ru.returncode, 0, ru.stderr)
            rv = self.run_cli("--version", script=app_bin, env=upd_env)
            self.assertEqual(rv.stdout.strip(), "ref:feat-test")
        finally:
            srv.close()

    def test_uninstall_cleans_everything_and_preserves_unrelated_mmd(self):
        custom_conf = os.path.join(self.tmp, "custom-rex", "init.lua")
        custom_data = os.path.join(self.tmp, "custom-data")
        os.makedirs(os.path.dirname(custom_conf), exist_ok=True)
        with open(custom_conf, "w") as f:
            f.write('rex.bind("cmd+k", "clear")\n')

        env = self.make_env({
            "REX_CONFIG": custom_conf,
            "XDG_DATA_HOME": custom_data,
        })
        r = self.run_cli("install", "--source", REPO, "--install-version", "v0.1.0", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)

        # Add unrelated mmd binary and temp render cache
        mmd_path = os.path.join(self.home, ".local", "bin", "mmd")
        with open(mmd_path, "w") as f:
            f.write("#!/bin/sh\necho multimarkdown\n")
        cache_dir = os.path.join(self.tmpdir, "rex-preview", "sess1")
        os.makedirs(cache_dir, exist_ok=True)
        with open(os.path.join(cache_dir, "mmd-abc.png"), "wb") as f:
            f.write(b"png")

        app_bin = os.path.join(custom_data, "rex-preview", "rex-preview")
        ru = self.run_cli("uninstall", script=app_bin, env=env)
        self.assertEqual(ru.returncode, 0, ru.stderr)

        self.assertFalse(os.path.lexists(os.path.join(self.home, ".local", "bin", "rex-preview")))
        self.assertFalse(os.path.exists(os.path.join(custom_data, "rex-preview")))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(custom_conf), "rex-preview.lua")))
        self.assertFalse(os.path.exists(os.path.join(self.tmpdir, "rex-preview")))
        self.assertTrue(os.path.isfile(mmd_path))
        with open(custom_conf) as f:
            content = f.read()
        self.assertNotIn('require("rex-preview")', content)
        self.assertIn('rex.bind("cmd+k", "clear")', content)

        # Idempotent second uninstall
        ru2 = self.run_cli("uninstall", script=REX_PREVIEW, env=env)
        self.assertEqual(ru2.returncode, 0, ru2.stderr)


if __name__ == "__main__":
    unittest.main()
