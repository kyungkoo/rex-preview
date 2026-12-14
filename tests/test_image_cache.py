import gc
import hashlib
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

if __package__:
    from .rex_test_utils import load_rex_preview
else:
    from rex_test_utils import load_rex_preview


class ImageCacheTest(unittest.TestCase):
    def setUp(self):
        self.rp = load_rex_preview()

    def test_inline_hash_is_lazy_reused_and_compatible_with_plain_str(self):
        rp = self.rp
        uri = "data:image/png;base64,YWJj"
        digest = hashlib.sha1(f"{uri}\n{rp.MAX_IMAGE_PX}".encode()).hexdigest()[:16]
        with tempfile.TemporaryDirectory() as cache:
            dest = Path(cache) / f"usr-{digest}.png"
            with mock.patch.object(rp, "_b64_cache_hash", wraps=rp._b64_cache_hash) as compute:
                raw = rp._extract_raw_refs("user", "", [("b64image", uri)])
                _, items = rp._resolve_raw_group(raw, cache)
                kind, value = items[0]
                self.assertEqual(kind, "b64image")
                self.assertIsInstance(value, rp.Base64Image)
                compute.assert_not_called()
                self.assertEqual(rp.item_png("b64image", value, cache, True), (None, None))
                dest.touch()
                self.assertEqual(rp.item_png("b64image", value, cache), (str(dest), None))
                self.assertEqual(rp.item_png("b64image", value, cache, True), (str(dest), None))
                compute.assert_called_once_with(value)
            self.assertEqual(rp.b64_image_png(uri, cache), (str(dest), None))

    def test_concurrent_callers_share_lock_and_release_it_after_use(self):
        rp = self.rp
        barrier = threading.Barrier(8, timeout=5)

        def get_lock(_):
            barrier.wait()
            lock = rp._item_lock(("mermaid", "source", "cache"))
            barrier.wait()
            return id(lock)

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(len(set(pool.map(get_lock, range(8)))), 1)
        gc.collect()
        self.assertEqual(len(rp._ITEM_LOCKS), 0)

    def test_failed_inline_render_does_not_keep_uri_in_lock_table(self):
        rp = self.rp
        value = rp.Base64Image("data:image/png;base64,YWJj")

        def fail(*args):
            self.assertEqual(list(rp._ITEM_LOCKS), [("b64image", value.cache_hash, "cache")])
            raise OSError("failed")

        with mock.patch.object(rp, "_item_png_uncached", fail), self.assertRaises(OSError):
            rp.item_png("b64image", value, "cache")
        gc.collect()
        self.assertEqual(len(rp._ITEM_LOCKS), 0)
