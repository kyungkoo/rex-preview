#!/usr/bin/env python3
"""Regression tests for reading agy's WAL-mode conversation_summaries.db."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sqlite3
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_rex_preview():
    loader = importlib.machinery.SourceFileLoader("rex_preview", os.path.join(REPO, "rex-preview"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def init_wal_db(db_path, rows):
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(
        "CREATE TABLE conversation_summaries ("
        "conversation_id TEXT, workspace_uris TEXT, parent_conversation_id TEXT, last_modified_time INTEGER)"
    )
    con.executemany("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?)", rows)
    con.commit()
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.close()
    for suffix in ("-wal", "-shm"):
        p = db_path + suffix
        if os.path.exists(p):
            os.remove(p)


class AgySummariesWalTest(unittest.TestCase):
    def setUp(self):
        self.rp = load_rex_preview()
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "conversation_summaries.db")
        self.rp.AGY_DB = self.db
        self.rp._AGY_DB_CACHE = {"key": None, "rows": []}

    def tearDown(self):
        self.tmp.cleanup()

    def test_reads_checkpointed_wal_db_without_shm(self):
        """Idle agy WAL DB (no -wal/-shm files) must still be readable."""
        uris = json.dumps(["file:///Users/test/repo"])
        init_wal_db(self.db, [("conv-idle", uris, "", 100)])
        self.assertFalse(os.path.exists(self.db + "-wal"))
        self.assertFalse(os.path.exists(self.db + "-shm"))

        rows = self.rp._agy_summaries()
        self.assertEqual(rows, [("conv-idle", ["/Users/test/repo"])])

    def test_reads_active_wal_db_with_uncheckpointed_rows(self):
        """Active agy WAL DB with uncheckpointed rows in -wal must return latest rows."""
        uris1 = json.dumps(["file:///Users/test/repo"])
        init_wal_db(self.db, [("conv-old", uris1, "", 100)])

        writer = sqlite3.connect(self.db)
        try:
            writer.execute("PRAGMA wal_autocheckpoint=0")
            uris2 = json.dumps(["file:///Users/test/repo2"])
            writer.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?)", ("conv-new", uris2, "", 200))
            writer.commit()
            self.assertTrue(os.path.exists(self.db + "-wal"))

            rows = self.rp._agy_summaries()
            self.assertEqual(
                rows,
                [("conv-new", ["/Users/test/repo2"]), ("conv-old", ["/Users/test/repo"])],
            )
        finally:
            writer.close()

    def test_reads_wal_db_when_wal_exists_without_shm(self):
        """WAL DB with -wal present but -shm missing must still read WAL rows."""
        uris1 = json.dumps(["file:///Users/test/repo"])
        init_wal_db(self.db, [("conv-old", uris1, "", 100)])

        writer = sqlite3.connect(self.db)
        writer.execute("PRAGMA wal_autocheckpoint=0")
        uris2 = json.dumps(["file:///Users/test/repo2"])
        writer.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?)", ("conv-wal", uris2, "", 200))
        writer.commit()
        # Snapshot DB + -wal (without -shm) into a separate path to simulate missing -shm
        snap = os.path.join(self.tmp.name, "snap.db")
        shutil.copy2(self.db, snap)
        shutil.copy2(self.db + "-wal", snap + "-wal")
        writer.close()

        self.rp.AGY_DB = snap
        self.rp._AGY_DB_CACHE = {"key": None, "rows": []}
        self.assertTrue(os.path.exists(snap + "-wal"))
        self.assertFalse(os.path.exists(snap + "-shm"))

        rows = self.rp._agy_summaries()
        self.assertEqual(
            rows,
            [("conv-wal", ["/Users/test/repo2"]), ("conv-old", ["/Users/test/repo"])],
        )


if __name__ == "__main__":
    unittest.main()
