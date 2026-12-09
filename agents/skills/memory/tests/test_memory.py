"""Synthetic fixtures only: never access a real project or memory."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "memory.py"


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.project = self.base / "project"
        self.project.mkdir()
        self.root = self.project / "memory"
        self.root.mkdir()
        (self.root / "Approved.md").write_text("approved context\n", encoding="utf-8")
        (self.root / "Other.md").write_text("not approved", encoding="utf-8")
        self.config = self.project / "memory.config.local.json"
        self.write_config()

    def write_config(self, root="memory", entries=None, **extra):
        value = {"version": 1, "root": root, "entries": ["Approved.md"] if entries is None else entries}
        value.update(extra)
        self.config.write_text(json.dumps(value), encoding="utf-8")

    def run_memory(self, *args, project=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--project", str(project or self.project), *args],
            text=True, capture_output=True, timeout=5,
        )

    def assert_denied(self, *args, project=None):
        result = self.run_memory(*args, project=project)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_list_and_read(self):
        result = self.run_memory("list")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), ["Approved.md"])
        result = self.run_memory("read", "Approved.md")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "approved context\n")

    def test_unlisted_and_missing(self):
        self.assert_denied("read", "Other.md")
        self.write_config(entries=["Missing.md"])
        self.assert_denied("read", "Missing.md")

    def test_empty_allowlist(self):
        self.write_config(entries=[])
        self.assertEqual(json.loads(self.run_memory("list").stdout), [])
        self.assert_denied("read", "Approved.md")

    def test_no_parent_or_other_project_fallback(self):
        nested = self.project / "nested"
        nested.mkdir()
        self.assert_denied("list", project=nested)
        other = self.base / "other"
        other.mkdir()
        self.assert_denied("read", "Approved.md", project=other)
        self.config.unlink()
        self.assert_denied("list")

    def test_independent_project(self):
        other = self.base / "other"
        other.mkdir()
        (other / "Approved.md").write_text("other scope", encoding="utf-8")
        (other / self.config.name).write_text(json.dumps({
            "version": 1, "root": ".", "entries": ["Approved.md"]
        }), encoding="utf-8")
        self.assertEqual(self.run_memory("read", "Approved.md", project=other).stdout, "other scope")
        self.assertEqual(self.run_memory("read", "Approved.md").stdout, "approved context\n")

    def test_reject_unsafe_paths(self):
        for name in ("../Outside.md", "/tmp/file.md", ".private/Health.md", ".git/config.md",
                     "a/../b.md", "a//b.md", "*.md", "a\\b.md", "Private.local.md", "file.txt"):
            with self.subTest(name=name):
                self.assert_denied("read", name)
                self.write_config(entries=[name])
                self.assert_denied("list")
                self.write_config()

    def test_symlink_descendants(self):
        outside = self.base / "Outside.md"
        outside.write_text("outside", encoding="utf-8")
        (self.root / "Link.md").symlink_to(outside)
        (self.root / "Nested").symlink_to(self.base, target_is_directory=True)
        self.write_config(entries=["Link.md", "Nested/Outside.md"])
        self.assert_denied("read", "Link.md")
        self.assert_denied("read", "Nested/Outside.md")

    def test_explicit_symlink_root_and_private_root(self):
        link = self.project / "linked"
        link.symlink_to(self.root, target_is_directory=True)
        self.write_config(root="linked")
        self.assertEqual(self.run_memory("read", "Approved.md").stdout, "approved context\n")
        private = self.base / ".private"
        private.mkdir()
        link.unlink()
        link.symlink_to(private, target_is_directory=True)
        self.assert_denied("list")

    def test_symlink_config(self):
        real = self.base / "real.json"
        self.config.rename(real)
        self.config.symlink_to(real)
        self.assert_denied("list")

    def test_malformed_or_ambiguous_config(self):
        for payload in ("not json", '{"version":1,"version":1,"root":"memory","entries":[]}',
                        '{"version":true,"root":"memory","entries":[]}',
                        '{"version":1,"root":"memory","entries":[],"extra":true}'):
            with self.subTest(payload=payload):
                self.config.write_text(payload, encoding="utf-8")
                self.assert_denied("list")
        self.write_config(entries=["Approved.md", "Approved.md"])
        self.assert_denied("list")

    def test_bounded_and_regular_file(self):
        import os
        (self.root / "Large.md").write_bytes(b"x" * (128 * 1024 + 1))
        os.mkfifo(self.root / "Pipe.md")
        (self.root / "Invalid.md").write_bytes(b"\xff")
        self.write_config(entries=["Large.md", "Pipe.md", "Invalid.md"])
        for name in ("Large.md", "Pipe.md", "Invalid.md"):
            self.assert_denied("read", name)

    def test_no_mutating_commands(self):
        before = (self.root / "Approved.md").read_bytes()
        self.assert_denied("write", "Approved.md")
        self.assert_denied("sync")
        self.assertEqual((self.root / "Approved.md").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
