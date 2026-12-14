"""Regression tests for filesystem work during session discovery and refresh."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

if __package__:
    from .rex_test_utils import load_rex_preview
else:
    from rex_test_utils import load_rex_preview


class SessionCostTest(unittest.TestCase):
    def setUp(self):
        self.rp = load_rex_preview()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rp.HOME = tmp.name
        self.path = str(self.root / "session.jsonl")

    def append(self, text, inline=None, newline=True):
        content = [{"type": "output_text", "text": text}]
        if inline:
            content.append({"type": "input_image", "image_url": inline})
        payload = {"type": "message", "role": "assistant", "cwd": str(self.root), "content": content}
        with open(self.path, "a") as f:
            f.write(json.dumps({"type": "response_item", "payload": payload}))
            if newline:
                f.write("\n")

    def test_normalized_path_checked_once_including_inline_and_unterminated_tail(self):
        png = self.root / "chart.png"
        self.append("![a](chart.png) ./chart.png", png.as_uri())
        self.append(str(png))
        self.append("./chart.png", newline=False)
        for exists in (False, True, False):
            if exists:
                png.touch()
            elif png.exists():
                png.unlink()
            with mock.patch.object(os.path, "isfile", wraps=os.path.isfile) as check:
                items = self.rp.session_items(self.path)
            check.assert_called_once_with(str(png))
            # Text aliases collapse in one answer, but inline images remain separate.
            self.assertEqual([(x.answer, x.index) for x in items],
                             [(1, 1), (1, 2), (2, 1), (3, 1)] if exists else [])

    def test_append_only_resolves_new_groups_and_reuses_poll_stat(self):
        diagram = "```mermaid\ngraph LR\nA-->B\n```"
        self.append(diagram)
        self.append("./pending.png")
        original = self.rp.session_items(self.path)
        self.append("no new references")
        st = os.stat(self.path)
        with mock.patch.object(self.rp, "_resolve_raw_group", wraps=self.rp._resolve_raw_group) as resolve:
            with mock.patch.object(os, "stat", wraps=os.stat) as stat:
                self.assertIs(self.rp.session_items(self.path, st), original)
            self.assertNotIn(mock.call(self.path), stat.call_args_list)
            resolve.assert_not_called()
            self.append(diagram)
            items = self.rp.session_items(self.path)
            self.assertEqual(resolve.call_count, 1)
        self.assertEqual([(x.answer, x.answers) for x in items], [(1, 2), (2, 2)])

    def test_agy_cwd_change_replaces_relative_path_checks(self):
        logs = self.root / "cid/.system_generated/logs"
        logs.mkdir(parents=True)
        self.path = str(logs / "transcript.jsonl")
        self.append("./chart.png")
        first, second = self.root / "chart.png", logs / "chart.png"
        first.touch()
        second.touch()
        with mock.patch.object(self.rp, "_agy_summaries") as summaries:
            summaries.return_value = [("cid", [str(self.root)])]
            self.assertEqual(self.rp.session_items(self.path)[0].value, str(first))
            summaries.return_value = [("cid", [str(logs)])]
            with mock.patch.object(os.path, "isfile", wraps=os.path.isfile) as check:
                self.assertEqual(self.rp.session_items(self.path)[0].value, str(second))
            check.assert_called_once_with(str(second))

    def test_codex_discovery_reuses_directory_entry_stats_and_respects_cwd(self):
        folder = self.root / ".codex/sessions/2026/12/14"
        folder.mkdir(parents=True)
        args = SimpleNamespace(session=None, claude=False, codex=True, agy=False)
        for i, cwd in enumerate((os.getcwd(), os.getcwd(), "/elsewhere")):
            path = folder / f"{i}.jsonl"
            path.write_text(json.dumps({"type": "session_meta", "payload": {"cwd": cwd}}) + "\n"
                            + json.dumps({"type": "assistant" if i != 1 else "user",
                                          "message": {"content": "hello"}}) + "\n")
            os.utime(path, (100 + i, 100 + i))
        with mock.patch.object(os, "stat", wraps=os.stat) as stat:
            self.assertEqual(self.rp.pick_session(args), str(folder / "0.jsonl"))
        for i in range(3):
            self.assertNotIn(mock.call(str(folder / f"{i}.jsonl")), stat.call_args_list)
        with (folder / "1.jsonl").open("a") as f:
            f.write(json.dumps({"type": "assistant", "message": {"content": "new"}}) + "\n")
        self.assertEqual(self.rp.pick_session(args), str(folder / "1.jsonl"))

    def test_codex_discovery_limits_results_across_days(self):
        root = self.root / ".codex/sessions/2026/12"
        for day, times in (("14", (1, 2)), ("13", (3, 5, 4))):
            (root / day).mkdir(parents=True)
            for stamp in times:
                path = root / day / f"{stamp}.jsonl"
                path.touch()
                os.utime(path, (stamp, stamp))
        stats = {}
        selected = self.rp.codex_recent_files(3, stats)
        self.assertEqual([Path(p).stem for p in selected], ["2", "1", "5"])
        self.assertEqual(set(stats), set(selected))

    def test_agy_local_scan_skips_unrelated_transcripts_and_reuses_stat(self):
        self.rp.AGY_DIR = str(self.root)
        logs = self.root / "brain/local/.system_generated/logs"
        logs.mkdir(parents=True)
        transcript = logs / "transcript_full.jsonl"
        transcript.write_text(json.dumps({"type": "PLANNER_RESPONSE", "content": "hello"}))
        args = SimpleNamespace(session=None, claude=False, codex=False, agy=True)
        rows = [("other", ["/elsewhere"]), ("local", [os.getcwd()])]
        with mock.patch.object(self.rp, "_agy_summaries", return_value=rows), \
                mock.patch.object(os, "stat", wraps=os.stat) as stat:
            self.assertEqual(self.rp.pick_session(args, allow_fallback=False), str(transcript))
        stat.assert_called_once_with(str(transcript))
