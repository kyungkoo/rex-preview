#!/usr/bin/env python3
"""Performance regression tests for rex-preview startup and WebKit rendering."""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(REPO, "rex-preview")


def load_rex_preview():
    loader = importlib.machinery.SourceFileLoader("rex_preview", BIN)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class StartupImportTest(unittest.TestCase):
    def test_http_server_is_lazy_imported(self):
        """Importing rex-preview must not eagerly import http.server (only used by cmd_watch)."""
        code = (
            "import importlib.machinery, importlib.util, sys\n"
            f"loader = importlib.machinery.SourceFileLoader('rp', {BIN!r})\n"
            "spec = importlib.util.spec_from_loader('rp', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "assert 'http.server' not in sys.modules, 'http.server was eagerly imported'\n"
            "assert 'socketserver' not in sys.modules, 'socketserver was eagerly imported'\n"
        )
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class WebKitJxaPerfTest(unittest.TestCase):
    def setUp(self):
        self.rp = load_rex_preview()

    def test_jxa_polling_and_cgimage_encoding(self):
        """JXA wait loops must not use 15ms polling and must encode PNG via CGImage."""
        self.assertNotIn("spin(0.015)", self.rp._JXA_WINDOW_SETUP)
        self.assertNotIn("spin(0.015)", self.rp.WEBKIT_WORKER_JS)
        self.assertIn("CGImageForProposedRectContextHints", self.rp._JXA_WINDOW_SETUP)
        self.assertIn("initWithCGImage", self.rp._JXA_WINDOW_SETUP)

    def _reset_worker_daemon(self):
        if not os.path.exists(self.rp.MERMAID_JS):
            self.skipTest("mermaid.min.js not installed locally")
        self.rp._stop_worker_daemon()
        deadline = time.monotonic() + 2.0
        while (os.path.exists(self.rp.WORKER_SOCK) or self.rp._worker_lock_held()) and time.monotonic() < deadline:
            time.sleep(0.02)

    @unittest.skipUnless(sys.platform == "darwin", "macOS WebKit only")
    def test_webkit_worker_renders_valid_png(self):
        """WebKit worker renders a valid PNG using the CGImage path."""
        self._reset_worker_daemon()
        with tempfile.TemporaryDirectory(prefix="rex-perf-test-") as tmp:
            out_png = os.path.join(tmp, "out.png")
            status, err = self.rp.render_via_daemon("graph LR\n  A[Start] --> B[Done]\n", out_png)
            self.assertEqual(status, "ok", f"render failed: {err}")
            self.assertTrue(os.path.exists(out_png))
            w, h = self.rp.png_size(out_png)
            self.assertGreater(w, 0)
            self.assertGreater(h, 0)
            with open(out_png, "rb") as f:
                self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")

    @unittest.skipUnless(sys.platform == "darwin", "macOS WebKit only")
    def test_warm_worker_daemon_prewarms_webkit(self):
        self._reset_worker_daemon()
        self.rp.warm_worker_daemon()
        deadline = time.monotonic() + 10.0
        ping_ok = False
        while time.monotonic() < deadline:
            try:
                if self.rp._daemon_request(b'{"cmd":"ping"}\n', timeout=5.0) == "OK":
                    ping_ok = True
                    break
            except OSError:
                time.sleep(0.05)
        self.assertTrue(ping_ok, "warmed daemon did not become ready")
        with tempfile.TemporaryDirectory(prefix="rex-warm-test-") as tmp:
            out_png = os.path.join(tmp, "warm.png")
            t0 = time.perf_counter()
            status, err = self.rp.render_via_daemon("graph LR\n  X --> Y\n", out_png)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            self.assertEqual(status, "ok", f"render failed: {err}")
            self.assertLess(elapsed_ms, 500.0, f"first render after warm was still cold: {elapsed_ms:.1f}ms")


@unittest.skipUnless(sys.platform == "darwin", "macOS WebKit only")
class WorkerDaemonLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="rex-life-")
        self.old_tmpdir = os.environ.get("TMPDIR")
        os.environ["TMPDIR"] = self.tmp.name
        self.rp = load_rex_preview()
        if not os.path.exists(self.rp.MERMAID_JS):
            self.skipTest("mermaid.min.js not installed locally")

    def tearDown(self):
        self._stop_and_wait()
        if self.old_tmpdir is None:
            os.environ.pop("TMPDIR", None)
        else:
            os.environ["TMPDIR"] = self.old_tmpdir
        self.tmp.cleanup()

    def _wait(self, cond, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if cond():
                return True
            time.sleep(0.02)
        return cond()

    def _stop_and_wait(self):
        self.rp._stop_worker_daemon()
        self._wait(lambda: not self.rp._worker_lock_held(), 5.0)

    def test_stop_during_warmup_terminates_worker(self):
        self.rp.warm_worker_daemon()
        self.assertTrue(self._wait(self.rp._worker_lock_held, 3.0), "worker never took the lock")
        self.assertFalse(os.path.exists(self.rp.WORKER_SOCK))
        self.rp._stop_worker_daemon()
        self.assertTrue(self._wait(lambda: not self.rp._worker_lock_held(), 5.0),
                        "stop sent during warm-up was lost; worker kept running")

    def test_render_succeeds_through_stale_socket_left_by_crash(self):
        import socket
        os.makedirs(self.rp.OUT_DIR, exist_ok=True)
        stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stale.bind(self.rp.WORKER_SOCK)
        stale.close()
        self.assertTrue(os.path.exists(self.rp.WORKER_SOCK))
        self.rp.warm_worker_daemon()
        self._wait(self.rp._worker_lock_held, 3.0)
        out_png = os.path.join(self.tmp.name, "stale.png")
        status, err = self.rp.render_via_daemon("graph LR\n  S --> T\n", out_png)
        self.assertEqual(status, "ok", f"render during warm-up with stale socket failed: {err}")


class IncrementalSessionItemsTest(unittest.TestCase):
    def setUp(self):
        self.rp = load_rex_preview()
        self.tmp = tempfile.TemporaryDirectory(prefix="rex-inc-test-")

    def tearDown(self):
        self.tmp.cleanup()

    def _msg_line(self, text, role="assistant"):
        return json.dumps({
            "type": role,
            "cwd": self.tmp.name,
            "message": {"content": [{"type": "text", "text": text}]},
        })

    def test_append_matches_full_parse_and_reuses_cache(self):
        path = os.path.join(self.tmp.name, "sess.jsonl")
        with open(path, "w") as f:
            f.write(self._msg_line("```mermaid\ngraph LR\nA-->B\n```") + "\n")

        first = self.rp.session_items(path)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].kind, "mermaid")

        with open(path, "a") as f:
            f.write(self._msg_line("```mermaid\ngraph TD\nC-->D\n```") + "\n")

        second = self.rp.session_items(path)
        fresh = load_rex_preview().session_items(path)
        self.assertEqual(second, fresh)
        self.assertEqual([x.value for x in second], ["graph LR\nA-->B\n", "graph TD\nC-->D\n"])
        self.assertEqual([(x.answer, x.answers) for x in second], [(1, 2), (2, 2)])

    def test_handles_incomplete_trailing_line_and_no_trailing_newline(self):
        path = os.path.join(self.tmp.name, "partial.jsonl")
        line1 = self._msg_line("```mermaid\ngraph LR\nA-->B\n```")
        line2 = self._msg_line("```mermaid\ngraph TD\nC-->D\n```")

        with open(path, "w") as f:
            f.write(line1)
        items_a = self.rp.session_items(path)
        items_b = self.rp.session_items(path)
        self.assertEqual(len(items_a), 1)
        self.assertEqual(items_a, items_b)

        with open(path, "a") as f:
            f.write("\n" + line2[:20])
        items_c = self.rp.session_items(path)
        self.assertEqual(len(items_c), 1)

        with open(path, "a") as f:
            f.write(line2[20:] + "\n")
        items_d = self.rp.session_items(path)
        self.assertEqual(len(items_d), 2)
        self.assertEqual([x.value for x in items_d], ["graph LR\nA-->B\n", "graph TD\nC-->D\n"])

    def test_image_ref_resolves_once_file_appears_and_drops_when_deleted(self):
        path = os.path.join(self.tmp.name, "img.jsonl")
        with open(path, "w") as f:
            f.write(self._msg_line("saved chart to ./later.png") + "\n")
        self.assertEqual(self.rp.session_items(path), [])

        png = os.path.join(self.tmp.name, "later.png")
        with open(png, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")
        items = self.rp.session_items(path)
        self.assertEqual([(x.kind, x.value) for x in items], [("image", png)])

        os.remove(png)
        self.assertEqual(self.rp.session_items(path), [])

    def test_relative_ref_before_cwd_line_matches_full_parse(self):
        path = os.path.join(self.tmp.name, "late-cwd.jsonl")
        png = os.path.join(self.tmp.name, "early.png")
        with open(png, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")
        with open(path, "w") as f:
            f.write(json.dumps({"type": "assistant",
                                "message": {"content": [{"type": "text", "text": "see ./early.png"}]}}) + "\n")
        self.rp.session_items(path)
        with open(path, "a") as f:
            f.write(self._msg_line("no refs here") + "\n")
        items = self.rp.session_items(path)
        self.assertEqual(items, load_rex_preview().session_items(path))
        self.assertEqual([(x.kind, x.value) for x in items], [("image", png)])

    def test_resets_on_truncate_and_inode_replace(self):
        path = os.path.join(self.tmp.name, "reset.jsonl")
        with open(path, "w") as f:
            f.write(self._msg_line("```mermaid\ngraph LR\nA-->B\n```") + "\n")
            f.write(self._msg_line("```mermaid\ngraph LR\nB-->C\n```") + "\n")
        self.assertEqual(len(self.rp.session_items(path)), 2)

        with open(path, "w") as f:
            f.write(self._msg_line("```mermaid\ngraph LR\nX-->Y\n```") + "\n")
        after_trunc = self.rp.session_items(path)
        self.assertEqual(len(after_trunc), 1)
        self.assertEqual(after_trunc[0].value, "graph LR\nX-->Y\n")

        tmp_new = path + ".new"
        with open(tmp_new, "w") as f:
            f.write(self._msg_line("```mermaid\ngraph LR\nP-->Q\n```") + "\n")
            f.write(self._msg_line("```mermaid\ngraph LR\nQ-->R\n```") + "\n")
        os.replace(tmp_new, path)
        after_replace = self.rp.session_items(path)
        self.assertEqual([x.value for x in after_replace], ["graph LR\nP-->Q\n", "graph LR\nQ-->R\n"])


if __name__ == "__main__":
    unittest.main()
