#!/usr/bin/env python3
"""Performance regression tests for rex-preview startup and WebKit rendering."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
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

    @unittest.skipUnless(sys.platform == "darwin", "macOS WebKit only")
    def test_webkit_worker_renders_valid_png(self):
        """WebKit worker renders a valid PNG using the CGImage path."""
        mermaid_js = self.rp.MERMAID_JS
        if not os.path.exists(mermaid_js):
            self.skipTest("mermaid.min.js not installed locally")
        self.rp._stop_worker_daemon()
        import time
        deadline = time.monotonic() + 2.0
        while os.path.exists(self.rp.WORKER_SOCK) and time.monotonic() < deadline:
            time.sleep(0.02)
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


if __name__ == "__main__":
    unittest.main()
