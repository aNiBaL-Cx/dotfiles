"""Synthetic fixtures only: never access a real project or memory."""
import hashlib
import json
import os
from pathlib import Path
import shutil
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

    def run_memory(self, *args, project=None, env=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--project", str(project or self.project), *args],
            text=True, capture_output=True, timeout=10, env=env,
        )

    def assert_denied(self, *args, project=None):
        result = self.run_memory(*args, project=project)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        return result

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
        link.unlink()
        external = self.base / "external vault"
        external.mkdir()
        (external / "Approved.md").write_text("external", encoding="utf-8")
        link.symlink_to(external, target_is_directory=True)
        self.assertEqual(self.run_memory("read", "Approved.md").stdout, "external")
        self.write_config(root=str(external))
        self.assertEqual(self.run_memory("read", "Approved.md").stdout, "external")
        self.write_config(root="../external vault")
        self.assertEqual(self.run_memory("read", "Approved.md").stdout, "external")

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

    def test_hidden_roots(self):
        hidden = self.project / ".memory"
        hidden.mkdir()
        (hidden / "Approved.md").write_text("hidden", encoding="utf-8")
        for root in (".memory", "memory/../.memory", str(hidden), ".git"):
            with self.subTest(root=root):
                self.write_config(root=root)
                self.assert_denied("list")
        # A hidden ancestor shared with the project is allowed.
        inside = self.base / ".hidden" / "project"
        inside.mkdir(parents=True)
        (inside / "memory").mkdir()
        (inside / "memory" / "Approved.md").write_text("inside", encoding="utf-8")
        (inside / self.config.name).write_text(json.dumps(
            {"version": 1, "root": "memory", "entries": ["Approved.md"]}), encoding="utf-8")
        self.assertEqual(self.run_memory("read", "Approved.md", project=inside).stdout, "inside")

    def test_hard_links(self):
        os.link(self.root / "Approved.md", self.base / "Copy.md")
        self.assert_denied("read", "Approved.md")
        self.assert_denied("hash", "Approved.md")
        (self.base / "Copy.md").unlink()
        os.link(self.config, self.base / "config.json")
        self.assert_denied("list")

    def test_literal_dollar_and_spaces(self):
        root = self.project / "my $HOME notes"
        (root / "Folder with space").mkdir(parents=True)
        (root / "Folder with space" / "Cost $5.md").write_text("literal", encoding="utf-8")
        self.write_config(root="my $HOME notes", entries=["Folder with space/Cost $5.md"])
        self.assertEqual(self.run_memory("read", "Folder with space/Cost $5.md").stdout, "literal")
        self.write_config(root="$HOME")
        self.assert_denied("list")

    def test_control_characters(self):
        (self.root / "Ctrl.md").write_bytes("a\x1b]0;title\x07b\x1b[2Jc\x9bd\rline\r\nok\tx\n".encode())
        self.write_config(entries=["Ctrl.md"])
        result = self.run_memory("read", "Ctrl.md")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "a\\x1b]0;title\\x07b\\x1b[2Jc\\x9bd\\x0dline\nok\tx\n")
        for name in ("Bell\x07.md", "Esc\x1b[31m.md", "evil\u202egnp.md", "zero\u200bwidth.md",
                     "bom\ufeff.md", "nb\u00a0space.md", " Leading.md", "Trailing /Note.md"):
            with self.subTest(name=repr(name)):
                self.write_config(entries=[name])
                self.assert_denied("list")
                self.write_config()
                self.assert_denied("read", name)

    def test_content_hash(self):
        result = self.run_memory("hash", "Approved.md")
        self.assertEqual(result.returncode, 0)
        digest = hashlib.sha256(b"approved context\n").hexdigest()
        self.assertEqual(result.stdout, digest + "\n")
        self.assertNotIn("approved context", result.stdout + result.stderr)
        (self.root / "Approved.md").write_text("changed\n", encoding="utf-8")
        self.assertNotEqual(self.run_memory("hash", "Approved.md").stdout, digest + "\n")
        self.assert_denied("hash", "Other.md")

    def test_markdown_named_directory(self):
        (self.root / "Dir.md").mkdir()
        self.write_config(entries=["Dir.md"])
        self.assert_denied("read", "Dir.md")
        self.assert_denied("hash", "Dir.md")

    def test_errors_hide_paths_and_tracebacks(self):
        secret = self.base / "secret-name"
        secret.mkdir()
        cases = [
            ("list", secret),
            ("read", self.base / "does-not-exist"),
        ]
        self.config.write_text('{"version":1,"root":"secret-name-missing","entries":[]}', encoding="utf-8")
        cases.append(("list", self.project))
        self.config.write_text("{" * 100000, encoding="utf-8")
        cases.append(("list", self.project))
        for command, project in cases:
            with self.subTest(command=command, project=project.name):
                args = (command, "Approved.md") if command == "read" else (command,)
                result = self.assert_denied(*args, project=project)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn(str(self.base), result.stderr)
                self.assertNotIn("secret-name", result.stderr)
                self.assertEqual(len(result.stderr.splitlines()), 1)


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, timeout=10)


@unittest.skipUnless(shutil.which("git"), "git not installed")
class GitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.main = self.base / "main"
        self.main.mkdir()
        git("init", "-q", cwd=self.main)
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-q", "--allow-empty", "-m", "init", cwd=self.main)

    def configure(self, project, root, text):
        (project / root).mkdir(exist_ok=True)
        (project / root / "Note.md").write_text(text, encoding="utf-8")
        (project / "memory.config.local.json").write_text(json.dumps(
            {"version": 1, "root": root, "entries": ["Note.md"]}), encoding="utf-8")

    def read(self, project):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--project", str(project), "read", "Note.md"],
            text=True, capture_output=True, timeout=10)

    def exclude(self):
        (self.main / ".git" / "info" / "exclude").write_text("memory.config.local.json\n", encoding="utf-8")

    def test_unignored_and_tracked_config_rejected(self):
        self.configure(self.main, "notes", "main")
        self.assertIn("ignored by Git", self.read(self.main).stderr)
        self.exclude()
        self.assertEqual(self.read(self.main).stdout, "main")
        git("add", "-f", "memory.config.local.json", cwd=self.main)
        result = self.read(self.main)
        self.assertEqual(result.stdout, "")
        self.assertIn("untracked", result.stderr)

    def test_independent_worktree_configs(self):
        self.exclude()
        tree = self.base / "tree"
        git("worktree", "add", "-q", str(tree), cwd=self.main)
        self.configure(self.main, "notes", "main notes")
        # No fallback to the main checkout's config.
        self.assertEqual(self.read(tree).stdout, "")
        # The same relative root resolves inside each worktree.
        self.configure(tree, "notes", "tree notes")
        self.assertEqual(self.read(self.main).stdout, "main notes")
        self.assertEqual(self.read(tree).stdout, "tree notes")
        # The shared info/exclude covers the worktree copy.
        git("check-ignore", "-q", "memory.config.local.json", cwd=tree)

    def test_non_git_project_needs_no_git(self):
        plain = self.base / "plain"
        plain.mkdir()
        self.configure(plain, "notes", "plain")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--project", str(plain), "read", "Note.md"],
            text=True, capture_output=True, timeout=10, env={"PATH": ""})
        self.assertEqual(result.stdout, "plain")
        # Inside a Git checkout, a missing git binary is a clear error.
        self.exclude()
        self.configure(self.main, "notes", "main")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--project", str(self.main), "read", "Note.md"],
            text=True, capture_output=True, timeout=10, env={"PATH": ""})
        self.assertEqual(result.stdout, "")
        self.assertIn("git is required", result.stderr)


if __name__ == "__main__":
    unittest.main()
