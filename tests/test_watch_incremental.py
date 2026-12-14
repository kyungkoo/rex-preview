"""Watch mode should match a full transcript parse while only parsing new lines."""
import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

if __package__:
    from .rex_test_utils import load_rex_preview
else:
    from rex_test_utils import load_rex_preview


def message(*diagrams, role="assistant"):
    text = "\n".join(f"```mermaid\ngraph LR\n{d}\n```" for d in diagrams) or "no diagrams"
    return (json.dumps({"type": role, "message": {"content": text}}, ensure_ascii=False) + "\n").encode()


class WatchBlocksTest(unittest.TestCase):
    def setUp(self):
        self.rp = load_rex_preview()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "session.jsonl"
        self.readers = [self.rp._WatchBlocks(all_blocks) for all_blocks in (False, True)]

    def append(self, data):
        with self.path.open("ab") as f:
            f.write(data)

    def check_full_parse(self, path=None):
        path = path or self.path
        for reader in self.readers:
            with self.subTest(all_blocks=reader.all_blocks):
                actual = reader.read(path, path.stat())
                self.assertEqual(list(actual), self.rp.blocks_from_session(path, reader.all_blocks))

    def test_latest_group_and_all_ignore_non_diagram_messages(self):
        self.path.write_bytes(message("A-->B"))
        self.check_full_parse()
        self.append(message("B-->C", "C-->D") + message() + message("D-->E", role="user"))
        self.check_full_parse()
        self.append(b"not json\n" + message())
        self.check_full_parse()

    def test_only_appended_records_are_parsed(self):
        self.path.write_bytes(message("A-->B") * 100)
        reader = self.readers[1]
        first = reader.read(self.path, self.path.stat())
        with mock.patch.object(self.rp, "_extract_message", wraps=self.rp._extract_message) as parse:
            self.assertIs(reader.read(self.path, self.path.stat()), first)
            parse.assert_not_called()
            new_line = message("B-->C")
            self.append(new_line)
            self.assertEqual(len(reader.read(self.path, self.path.stat())), 101)
            parse.assert_called_once_with(new_line.decode())

    def test_split_utf8_and_provisional_final_line(self):
        self.path.write_bytes(message("A-->B"))
        line = message("시작-->끝")
        split = line.index("시".encode()) + 1
        for chunk in (line[:split], line[split:-1], b"\n", message("C-->D")[:-1], b"invalid\n"):
            self.append(chunk)
            self.check_full_parse()
            self.check_full_parse()

    def test_reset_after_rewrite_truncate_or_replace(self):
        self.path.write_bytes(message("A-->B"))
        self.check_full_parse()
        old = self.path.stat()
        self.path.write_bytes(message("C-->D"))
        os.utime(self.path, ns=(old.st_atime_ns, old.st_mtime_ns + 1_000_000_000))
        self.check_full_parse()
        self.path.write_bytes(message("E-->F") + message("G-->H"))
        self.check_full_parse()
        self.path.write_bytes(message("I-->J"))
        self.check_full_parse()
        old = self.path.stat()
        replacement = self.path.with_suffix(".new")
        replacement.write_bytes(message("K-->L"))
        os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
        replacement.replace(self.path)
        self.check_full_parse()
        self.path.write_bytes(b"")
        self.check_full_parse()

    def test_switch_sessions_and_return(self):
        other = self.path.with_name("other.jsonl")
        self.path.write_bytes(message("A-->B"))
        other.write_bytes(message("C-->D"))
        self.check_full_parse()
        self.check_full_parse(other)
        self.append(message("E-->F"))
        self.check_full_parse()

    def test_rewrite_can_preserve_the_previous_tail_and_grow(self):
        padding = message() * 80
        self.path.write_bytes(message("A-->B") + padding)
        self.check_full_parse()
        self.path.write_bytes(message("A-->C") + padding + message())
        self.check_full_parse()

    def test_watch_renders_only_changes_and_never_reparses_history(self):
        self.path.write_bytes(message("A-->B"))
        updates = iter([message(), message("B-->C")])

        def tick(_):
            chunk = next(updates, None)
            if chunk is None:
                raise KeyboardInterrupt
            self.append(chunk)

        with ExitStack() as stack:
            for target in ("http.server.ThreadingHTTPServer", "threading.Thread", "builtins.print"):
                stack.enter_context(mock.patch(target))
            for name in ("ensure_mermaid", "open_target"):
                stack.enter_context(mock.patch.object(self.rp, name))
            stack.enter_context(mock.patch.object(self.rp.time, "sleep", side_effect=tick))
            parse = stack.enter_context(mock.patch.object(self.rp, "_extract_message", wraps=self.rp._extract_message))
            render = stack.enter_context(mock.patch.object(self.rp, "render"))
            self.rp.cmd_watch(SimpleNamespace(session=str(self.path), port=0, all=True))
        self.assertEqual(parse.call_count, 3)
        self.assertEqual([(len(c.args[0]), c.args[2]) for c in render.call_args_list], [(0, 0), (1, 1), (2, 2)])


if __name__ == "__main__":
    unittest.main()
