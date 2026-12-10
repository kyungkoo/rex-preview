#!/usr/bin/env python3
"""Performance regression tests for rex-preview startup and WebKit rendering."""
import importlib.machinery
import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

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


class ImageHeaderSizeTest(unittest.TestCase):
    def setUp(self):
        self.rp = load_rex_preview()
        self.tmp = tempfile.TemporaryDirectory(prefix="rex-img-hdr-")

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, data):
        p = os.path.join(self.tmp.name, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def test_parses_major_formats_without_spawning_sips(self):
        png = self._write("a.png", b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 2800, 1600) + b"\x00" * 5)
        gif87 = self._write("b.gif", b"GIF87a" + struct.pack("<HH", 320, 240))
        gif89 = self._write("c.gif", b"GIF89a" + struct.pack("<HH", 1920, 1080))
        bmp_v3 = self._write("d.bmp", b"BM" + b"\x00" * 12 + struct.pack("<Iii", 40, 2800, 1600) + b"\x00" * 4)
        bmp_top = self._write("e.bmp", b"BM" + b"\x00" * 12 + struct.pack("<Iii", 40, 1024, -768) + b"\x00" * 4)
        bmp_core = self._write("f.bmp", b"BM" + b"\x00" * 12 + struct.pack("<IHH", 12, 640, 480) + b"\x00" * 4)
        webp_vp8 = self._write(
            "g.webp",
            b"RIFF\x00\x00\x00\x00WEBPVP8 " + struct.pack("<I", 20) + b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", 800, 600),
        )
        bits_vp8l = (1280 - 1) | ((720 - 1) << 14)
        webp_vp8l = self._write(
            "h.webp",
            b"RIFF\x00\x00\x00\x00WEBPVP8L" + struct.pack("<I", 5) + b"\x2f" + struct.pack("<I", bits_vp8l),
        )
        webp_vp8x = self._write(
            "i.webp",
            b"RIFF\x00\x00\x00\x00WEBPVP8X" + struct.pack("<I", 10) + b"\x00\x00\x00\x00"
            + (3000 - 1).to_bytes(3, "little") + (2000 - 1).to_bytes(3, "little"),
        )
        jpeg_sof0 = self._write(
            "j.jpg",
            b"\xff\xd8\xff\xe0\x00\x06JFIF" + b"\xff\xc0\x00\x0b\x08" + struct.pack(">HH", 900, 1440) + b"\x03\x00",
        )
        jpeg_sof2 = self._write(
            "k.jpeg",
            b"\xff\xd8\xff\xe1\x00\x04Ex" + b"\xff\xff\xc2\x00\x0b\x08" + struct.pack(">HH", 1440, 2560) + b"\x03\x00",
        )

        cases = [
            (png, (2800, 1600)),
            (gif87, (320, 240)),
            (gif89, (1920, 1080)),
            (bmp_v3, (2800, 1600)),
            (bmp_top, (1024, 768)),
            (bmp_core, (640, 480)),
            (webp_vp8, (800, 600)),
            (webp_vp8l, (1280, 720)),
            (webp_vp8x, (3000, 2000)),
            (jpeg_sof0, (1440, 900)),
            (jpeg_sof2, (2560, 1440)),
        ]
        with mock.patch.object(self.rp.subprocess, "run", side_effect=AssertionError("sips should not run")):
            for path, expected in cases:
                with self.subTest(path=os.path.basename(path)):
                    self.assertEqual(self.rp.image_size(path), expected)

    def test_falls_back_to_sips_for_unsupported_format(self):
        tiff = self._write("x.tiff", b"II*\x00\x08\x00\x00\x00")
        fake_res = mock.Mock(stdout="  pixelWidth: 400\n  pixelHeight: 300\n", returncode=0)
        with mock.patch.object(self.rp.subprocess, "run", return_value=fake_res) as run_mock:
            self.assertEqual(self.rp.image_size(tiff), (400, 300))
        run_mock.assert_called_once()
        self.assertEqual(run_mock.call_args[0][0][:5], ["sips", "-g", "pixelWidth", "-g", "pixelHeight"])


class PrefetchAndAtomicWriteTest(unittest.TestCase):
    def setUp(self):
        self.rp = load_rex_preview()
        self.tmp = tempfile.TemporaryDirectory(prefix="rex-prefetch-")

    def tearDown(self):
        self.tmp.cleanup()

    def _items(self, count):
        return [
            self.rp.SessionItem("assistant", i + 1, count, i, 0, "mermaid", f"graph LR\nN{i}-->M{i}\n")
            for i in range(count)
        ]

    def test_prefetcher_renders_adjacent_items_and_skips_cached(self):
        items = self._items(4)
        cache_dir = os.path.join(self.tmp.name, "cache")
        os.makedirs(cache_dir, exist_ok=True)
        # Pre-cache item 0
        p0 = self.rp.png_path(items[0].value, cache_dir)
        with open(p0, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")

        rendered = []
        done = threading.Event()

        def fake_item_png(kind, value, cdir, cached_only=False):
            p = self.rp.png_path(value, cdir)
            if os.path.exists(p):
                return p, None
            if cached_only:
                return None, None
            rendered.append(value)
            with open(p, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\n")
            done.set()
            return p, None

        prefetcher = self.rp.Prefetcher(render_fn=fake_item_png)
        try:
            prefetcher.schedule(items, 1, cache_dir)
            self.assertTrue(done.wait(2.0), "prefetcher did not render adjacent item")
            time.sleep(0.05)
        finally:
            prefetcher.stop()

        self.assertEqual(rendered, [items[2].value])

    def test_prefetcher_replaces_stale_queue_on_navigation(self):
        items = self._items(5)
        cache_dir = os.path.join(self.tmp.name, "cache")
        os.makedirs(cache_dir, exist_ok=True)
        started_first = threading.Event()
        release_first = threading.Event()
        rendered = []
        all_done = threading.Event()

        def fake_item_png(kind, value, cdir, cached_only=False):
            p = self.rp.png_path(value, cdir)
            if os.path.exists(p):
                return p, None
            if cached_only:
                return None, None
            rendered.append(value)
            if len(rendered) == 1:
                started_first.set()
                release_first.wait(2.0)
            with open(p, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\n")
            if len(rendered) >= 3:
                all_done.set()
            return p, None

        prefetcher = self.rp.Prefetcher(render_fn=fake_item_png)
        try:
            prefetcher.schedule(items, 1, cache_dir)  # queues [2, 0]
            self.assertTrue(started_first.wait(2.0))
            prefetcher.schedule(items, 3, cache_dir)  # replaces pending [0] with [4, 2] (2 already done/in-flight)
            release_first.set()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and items[4].value not in rendered:
                time.sleep(0.01)
        finally:
            prefetcher.stop()

        self.assertIn(items[2].value, rendered)
        self.assertIn(items[4].value, rendered)
        self.assertNotIn(items[0].value, rendered)

    def test_convert_sips_writes_atomically(self):
        bmp = os.path.join(self.tmp.name, "in.bmp")
        with open(bmp, "wb") as f:
            f.write(b"BM" + b"\x00" * 12 + struct.pack("<Iii", 40, 100, 100) + b"\x00" * 4)
        dest = os.path.join(self.tmp.name, "out.png")
        seen_out = []

        def fake_run(cmd, capture_output=True, text=True):
            out_idx = cmd.index("--out") + 1
            out_path = cmd[out_idx]
            seen_out.append(out_path)
            with open(out_path, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\n")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(self.rp.subprocess, "run", side_effect=fake_run):
            err = self.rp.convert_sips(bmp, dest)

        self.assertIsNone(err)
        self.assertTrue(os.path.exists(dest))
        self.assertEqual(len(seen_out), 1)
        self.assertNotEqual(seen_out[0], dest)
        self.assertEqual(os.path.dirname(seen_out[0]), os.path.dirname(dest))
        self.assertFalse(os.path.exists(seen_out[0]))

    def test_b64_image_png_direct_png_writes_atomically(self):
        import base64
        raw_png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 10, 10) + b"\x00" * 5
        uri = "data:image/png;base64," + base64.b64encode(raw_png).decode()
        cache_dir = os.path.join(self.tmp.name, "cache")
        with mock.patch.object(self.rp.os, "replace", wraps=self.rp.os.replace) as rep_mock:
            dest, err = self.rp.b64_image_png(uri, cache_dir)
        self.assertIsNone(err)
        self.assertTrue(os.path.exists(dest))
        rep_mock.assert_called_once()
        self.assertEqual(os.listdir(cache_dir), [os.path.basename(dest)])


if __name__ == "__main__":
    unittest.main()
