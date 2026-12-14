"""Regression tests for responsive rendering, redraws and idle session discovery."""
import base64
import json
import os
import pty
import select
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

if __package__:
    from .rex_test_utils import BIN, load_rex_preview
else:
    from rex_test_utils import BIN, load_rex_preview


class RenderQueueTests(unittest.TestCase):
    def setUp(self):
        self.rp = load_rex_preview()

    def test_selected_item_replaces_pending_work_and_only_latest_notifies(self):
        started, release = threading.Event(), threading.Event()
        rendered = []

        def render(kind, value, directory, cached_only=False):
            if cached_only:
                return None, None
            rendered.append(value)
            if value == "first":
                started.set()
                release.wait(5)
                return "stale.png", None
            raise OSError("bad image")

        queue = self.rp.Prefetcher(render)
        self.addCleanup(queue.stop)
        self.addCleanup(release.set)
        self.assertEqual(queue.request("image", "first", "."), (None, None))
        self.assertTrue(started.wait(2))
        for name in ("skipped", "last", "last"):
            self.assertEqual(queue.request("image", name, "."), (None, None))
        release.set()
        self.assertTrue(select.select([queue.read_fd], [], [], 2)[0])
        self.assertEqual(os.read(queue.read_fd, 32), b"R")
        self.assertEqual(queue.request("image", "last", "."), (None, "bad image"))
        self.assertEqual(rendered, ["first", "last"])

    def test_selection_reuses_in_flight_prefetch(self):
        started, release = threading.Event(), threading.Event()
        rendered = []

        def render(kind, value, directory, cached_only=False):
            if cached_only:
                return None, None
            rendered.append(value)
            started.set()
            release.wait(5)
            return "ready.png", None

        queue = self.rp.Prefetcher(render)
        self.addCleanup(queue.stop)
        self.addCleanup(release.set)
        items = [self.rp.SessionItem("assistant", 1, 1, i, 2, "image", str(i)) for i in (1, 2)]
        queue.schedule(items, 0, ".")
        self.assertTrue(started.wait(2))
        self.assertEqual(queue.request("image", "2", "."), (None, None))
        release.set()
        self.assertTrue(select.select([queue.read_fd], [], [], 2)[0])
        self.assertEqual(queue.request("image", "2", "."), ("ready.png", None))
        self.assertEqual(rendered, ["2"])

    def test_replaced_source_cannot_reuse_an_old_render(self):
        started, release = threading.Event(), threading.Event()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(tmp.name) / "diagram.svg"
        source.write_text("old")

        def render(kind, value, directory, cached_only=False):
            if cached_only:
                return None, None
            name = value.read_text()
            started.set()
            release.wait(5)
            return name + ".png", None

        queue = self.rp.Prefetcher(render)
        self.addCleanup(queue.stop)
        self.addCleanup(release.set)
        key = ("image", source, tmp.name)
        old_path = self.rp.image_png_path(source, tmp.name)
        self.assertEqual(queue.request(*key), (None, None))
        self.assertTrue(started.wait(2))
        replacement = source.with_suffix(".new")
        replacement.write_text("new")
        os.utime(replacement, ns=(source.stat().st_atime_ns, source.stat().st_mtime_ns))
        replacement.replace(source)
        self.assertNotEqual(self.rp.image_png_path(source, tmp.name), old_path)
        self.assertEqual(queue.request(*key), (None, None))
        release.set()
        self.assertTrue(select.select([queue.read_fd], [], [], 2)[0])
        self.assertEqual(queue.request(*key), ("new.png", None))


class ViewInputTests(unittest.TestCase):
    IMAGE_SETUP = """
rp.term_geometry = lambda: (80, 42, 0.5, 10)
rp.png_size = lambda path: (800, 800)
rp.item_png = lambda *args, **kwargs: (sys.argv[2], None)
"""

    def run_view(self, setup, steps):
        # Run the real input loop on a PTY with two diagrams and a controlled renderer.
        script = """
import importlib.machinery, importlib.util, os, sys, threading, types
loader = importlib.machinery.SourceFileLoader('rp', sys.argv[1])
rp = importlib.util.module_from_spec(importlib.util.spec_from_loader('rp', loader))
loader.exec_module(rp)
""" + setup + """
rp.warm_worker_daemon = lambda: None
rp.cmd_view(types.SimpleNamespace(session=sys.argv[2]))
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.jsonl"
            text = "```mermaid\nA-->B\n```\n```mermaid\nB-->C\n```"
            path.write_text(json.dumps({"type": "assistant", "message": {"content": text}}) + "\n")
            master, slave = pty.openpty()
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, slave)
            with subprocess.Popen([sys.executable, "-c", script, BIN, str(path)], stdin=slave,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  env=dict(os.environ, TMPDIR=tmp)) as proc:
                def expect(marker):
                    deadline = time.monotonic() + 3
                    buf = b""
                    while marker not in buf:
                        left = deadline - time.monotonic()
                        if left <= 0 or not select.select([proc.stdout], [], [], left)[0]:
                            self.fail(f"timeout waiting for {marker}: {buf!r}")
                        chunk = os.read(proc.stdout.fileno(), 4096)
                        self.assertTrue(chunk, repr(buf))
                        buf += chunk
                    return buf
                try:
                    steps(master, expect)
                    os.write(master, b"q")
                    expect(b"\x1b[?1002l\x1b[?1006l")
                    self.assertEqual(proc.wait(timeout=3), 0)
                finally:
                    if proc.poll() is None:
                        proc.kill()

    def test_view_accepts_navigation_and_quit_during_blocked_render(self):
        setup = """
def blocked(*args, **kwargs):
    os.write(1, b'worker-started')
    threading.Event().wait(30)
rp.render_png = blocked
"""
        def steps(master, expect):
            expect(b"worker-started")
            os.write(master, b"l")
            expect(b"2/2")

        self.run_view(setup, steps)

    def test_zoom_centres_and_persists_across_pictures(self):
        def steps(master, expect):
            expect(b"c=80,r=40")
            os.write(master, b"-")
            frame = expect(b"c=72,r=36")
            self.assertIn(b"90%", frame)
            self.assertIn(b"\x1b[4;5H\x1b_G", frame)
            os.write(master, b"l")
            frame = expect(b"c=72,r=36")
            self.assertIn(b"2/2", frame)
            self.assertIn(b"90%", frame)
            os.write(master, b"\x1b[45u")
            expect(b"c=64,r=32")
            os.write(master, b"\x1b[61:43;2u")
            expect(b"c=72,r=36")
            os.write(master, b"0")
            expect(b"c=80,r=40")

        self.run_view(self.IMAGE_SETUP, steps)

    def test_drag_moves_visible_crop_and_resets_on_navigation_and_fit(self):
        def steps(master, expect):
            size = b"c=80,r=40"
            self.assertIn(b"\x1b_Ga=T", expect(size))

            def move(keys, crop):
                os.write(master, keys)
                frame = expect(size + crop)
                self.assertIn(b"\x1b_Ga=p", frame)
                self.assertNotIn(b"\x1b_Ga=T", frame)
                self.assertNotIn(b"\x1b[2J", frame)  # Rex drops image data on a full clear.
                return frame

            centre = b",x=200,y=200,w=400,h=400"
            self.assertIn(b"200%", move(b"+" * 10, centre))
            move(b"\x1b[<0;40;20M\x1b[<32;50;15M", b",x=150,y=250,w=400,h=400")
            # Motion after release must not shift the next drag's starting point.
            move(b"\x1b[<0;50;15m\x1b[<32;40;20M\x1b[<0;60;15M\x1b[<32;58;17M",
                 b",x=160,y=230,w=400,h=400")
            move(b"\x1b[<32;1;41M\x1b[<0;1;41m", b",x=400,y=0,w=400,h=400")

            os.write(master, b"l")
            frame = expect(size + centre)
            self.assertIn(b"2/2", frame)
            self.assertIn(b"200%", frame)
            move(b"\x1b[<0;1;41M\x1b[<32;80;2M\x1b[<0;80;2m", b",x=0,y=400,w=400,h=400")
            # Fit and zoom can be batched, with no intermediate frame at 100%.
            move(b"0+", b",x=36,y=36,w=727,h=727")
            frame = move(b"0", b"")
            self.assertIn(b"100%", frame)
            self.assertNotIn(b",x=", frame)
            move(b"+" * 10, centre)
            self.assertIn(b"400%", move(b"+" * 21, b",x=300,y=300,w=200,h=200"))

        self.run_view(self.IMAGE_SETUP, steps)

    def test_paste_is_ignored_and_batched_open_targets_new_selection(self):
        setup = self.IMAGE_SETUP + """
second = sys.argv[2] + ".second"
with open(second, "wb") as f:
    f.write(b"second")
rp.item_png = lambda kind, value, *args, **kw: (second if "B-->C" in value else sys.argv[2], None)
rp.open_target = lambda path: os.write(1, b"opened-second" if path == second else b"opened-first")
"""
        def steps(master, expect):
            self.assertIn(b"\x1b[?2004h", expect(b"c=80,r=40"))
            os.write(master, b"\x1b[200~foo+")
            os.write(master, b"q\x1b[201~lo")
            buf = expect(b"opened-second")
            self.assertNotIn(b"opened-first", buf)
            self.assertIn(b"2/2", buf)
            self.assertIn(b"100%", buf)

        self.run_view(setup, steps)

    def test_click_toolbar_in_rex(self):
        setup = self.IMAGE_SETUP + """
os.environ["REX_BLOCK"] = "test-preview"
rp.find_rex_bin = lambda: "test-rex"
rp.subprocess.run = lambda argv, **kwargs: os.write(1, " ".join(argv).encode())
"""
        def steps(master, expect):
            frame = expect(b"c=80,r=40")
            self.assertIn(b"\x1b[?1006h\x1b[?1002h", frame)
            self.assertIn(b"\x1b[1;65H[-] 100%", frame)
            # Release, wheel, right click, a different row and a gap must not zoom.
            os.write(master, b"\x1b[<0;66;1m\x1b[<64;66;1M\x1b[<2;66;1M\x1b[<0;66;2M\x1b[<0;68;1M")
            os.write(master, b"\x1b[<0;66;1M\x1b[<0;66;1m")
            self.assertIn(b"[-]  90% [+]", expect(b"c=72,r=36"))
            os.write(master, b"\x1b[<0;75;1M")
            expect(b"c=80,r=40")
            os.write(master, b"\x1b[<0;75;1M")
            self.assertIn(b"110%", expect(b"c=80,r=40,x="))
            os.write(master, b"0")
            expect(b"c=80,r=40")
            os.write(master, b"--")
            expect(b"c=64,r=32")
            os.write(master, b"\x1b[<0;71;1M")
            expect(b"c=80,r=40")
            os.write(master, b"\x1b[<0;79;1M")
            expect(b"test-rex zoom -b test-preview")

        self.run_view(setup, steps)

    def test_split_and_combined_input_reports(self):
        rp = load_rex_preview()
        events = ["\x1b[<0;66;10M", "\x1b[<32;60;11M", "\x1b[<0;60;11m", "\x1b[61:43;2u", "\x1b[D", "q"]
        data = "".join(events).encode()
        for i in range(len(data)):
            before, tail = rp.split_input(data[:i])
            after, tail = rp.split_input(tail + data[i:])
            self.assertEqual(before + after, events)
            self.assertFalse(tail)

    def test_toolbar_handles_resize_limits_and_wide_filenames(self):
        rp = load_rex_preview()
        for cols in (16, 40, 120):
            start, _, targets = rp.zoom_toolbar(cols, 400, True)
            self.assertEqual(targets[start], "zoom_out")
            self.assertEqual(targets[cols], "maximize")
            self.assertNotIn("zoom_in", targets.values())
            self.assertIn("zoom_in", rp.zoom_toolbar(cols, 390, True)[2].values())
        _, _, targets = rp.zoom_toolbar(12, 10, False)
        self.assertNotIn("zoom_out", targets.values())
        self.assertNotIn("maximize", targets.values())
        self.assertEqual(targets[12], "zoom_in")
        self.assertEqual(rp.zoom_toolbar(11, 90, True)[2], {})
        self.assertEqual(rp.clip_header("화면.png", 3), "화")

    def test_zoom_keys_and_modifiers(self):
        rp = load_rex_preview()
        for key in ("+", "=", "\x1b[43u", "\x1b[61u"):
            self.assertEqual(rp.parse_key(key), "zoom_in")
        self.assertEqual(rp.parse_key("\x1b[48u"), "fit")
        self.assertIsNone(rp.parse_key("\x1b[45;1:3u"))  # release
        self.assertIsNone(rp.parse_key("\x1b[45;5u"))    # Ctrl+-

    def test_zoom_scales_after_pixel_cap_and_keeps_at_least_one_cell(self):
        rp = load_rex_preview()
        self.assertEqual(rp.fit((100, 100), 80, 40, 0.5, 10, 50), (10, 5))
        self.assertEqual(rp.fit((100, 100), 1, 1, 0.5, 10, 10), (1, 1))

    def test_pan_only_overflowing_axes_and_preserve_focus_on_resize(self):
        rp = load_rex_preview()
        view = rp.Viewport((1600, 400), 80, 40, 0.5, 10, 200)
        self.assertEqual((view.left, view.top, view.cols, view.rows), (1, 12, 80, 20))
        self.assertFalse(view.contains(1, 11))
        self.assertFalse(view.move(0, 10))
        view.move(20, 0)
        self.assertEqual(view.crop(), "x=200,y=0,w=800,h=400,")
        resized = rp.Viewport(view.size, 120, 40, 0.5, 10, 200, view.center())
        self.assertEqual(resized.crop(), view.crop())
        fitted = rp.Viewport(view.size, 120, 40, 0.5, 10, 100, view.center())
        self.assertEqual(fitted.center(), (0.5, 0.5))
        self.assertFalse(fitted.can_pan)
        self.assertEqual(fitted.crop(), "")


class RedrawTests(unittest.TestCase):
    def test_large_image_streams_in_bounded_chunks_without_retaining_payload(self):
        rp = load_rex_preview()
        image = rp.KittyImage()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.png"
            path.write_bytes(b"small")
            list(image.parts(path, 20, 10))
            self.assertIsNotNone(image.payload)
            with path.open("wb") as f:
                f.truncate(13 * 1024 * 1024)  # Base64 alone would exceed 16 MiB.
            parts = image.parts(path, 20, 10)
            self.assertIn(b"m=1;", next(parts))
            total = 0
            for chunk in parts:
                self.assertLessEqual(len(chunk), 4096 + 16)
                total += len(chunk)
            self.assertGreater(total, image.MAX_CACHED_BYTES)
            self.assertIsNone(image.payload)
            self.assertIsNone(image.key)

    def test_kitty_chunks_and_cache_invalidation(self):
        rp = load_rex_preview()
        image = rp.KittyImage()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(image, "_encode", wraps=image._encode) as encode:
            path = Path(d) / "test.png"
            for count, size in enumerate((1, 3072, 3073, 6144, 8192), 1):
                path.write_bytes(bytes(size))
                data = base64.b64encode(bytes(size))
                for cols in (20, 40):
                    expected = []
                    for i in range(0, len(data), 4096):
                        ctrl = f"a=T,f=100,q=2,i=1,p=1,C=1,c={cols},r=10," if not i else ""
                        more = int(i + 4096 < len(data))
                        expected.append(f"\x1b_G{ctrl}m={more};".encode() + data[i:i+4096] + b"\x1b\\")
                    self.assertEqual(b"".join(image.parts(path, cols, 10)), b"".join(expected))
                self.assertEqual(encode.call_count, count)
            image.MAX_CACHED_BYTES = 10
            new = Path(d) / "new.png"
            new.write_bytes(b"x" * size)
            new.replace(path)
            image.parts(path, 20, 10)
            self.assertIsNone(image.payload)
            image.parts(path, 20, 10)
            self.assertEqual(encode.call_count, count + 2)

    def test_discovery_backoff_resets_and_active_file_is_polled(self):
        rp = load_rex_preview()
        poller = rp.SessionPoller(None, False)
        with mock.patch.object(rp, "pick_session", side_effect=[None, None, None, None, BIN, BIN]) as pick:
            for t in range(12):
                self.assertEqual(poller.poll(t), (None, None))
            self.assertEqual(pick.call_count, 4)
            for t in range(12, 17):
                self.assertEqual(poller.poll(t), (BIN, os.stat(BIN)))
            self.assertEqual(pick.call_count, 5)
            self.assertEqual(poller.retry, 1)
            poller.poll(17)
            self.assertEqual(pick.call_count, 6)
