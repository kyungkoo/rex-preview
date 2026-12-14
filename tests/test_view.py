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

    def test_view_accepts_navigation_and_quit_during_blocked_render(self):
        # Run the real input loop on a PTY. The worker never finishes before exit.
        script = """
import importlib.machinery, importlib.util, os, sys, threading, types
loader = importlib.machinery.SourceFileLoader('rp', sys.argv[1])
rp = importlib.util.module_from_spec(importlib.util.spec_from_loader('rp', loader))
loader.exec_module(rp)
def blocked(*args, **kwargs):
    os.write(1, b'worker-started')
    threading.Event().wait(30)
rp.render_png = blocked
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
                try:
                    expect(b"worker-started")
                    os.write(master, b"l")
                    expect(b"2/2")
                    os.write(master, b"q")
                    self.assertEqual(proc.wait(timeout=3), 0)
                finally:
                    if proc.poll() is None:
                        proc.kill()


class RedrawTests(unittest.TestCase):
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
