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
CONFIG = "memory.config.local.json"


def isolated_env(home, ignore_config=False):
    """No inherited GIT_* variables, no system config, a temporary HOME and global
    config. With ignore_config, the global excludes file ignores the config, so a
    temporary directory inside someone else's Git checkout still passes the check."""
    home.mkdir(exist_ok=True)
    config = home / "gitconfig"
    text = ""
    if ignore_config:
        (home / "global-ignore").write_text(CONFIG + "\n", encoding="utf-8")
        text = "[core]\n\texcludesFile = %s\n" % (home / "global-ignore")
    config.write_text(text, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / "xdg"), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=str(config))
    return env


def inside_git_checkout(path):
    path = Path(path).resolve()
    return any((p / ".git").exists() for p in (path, *path.parents))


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
        self.env = isolated_env(self.base / "home", ignore_config=True)
        self.write_config()

    def write_config(self, root="memory", entries=None, **extra):
        value = {"version": 1, "root": root, "entries": ["Approved.md"] if entries is None else entries}
        value.update(extra)
        self.config.write_text(json.dumps(value), encoding="utf-8")

    def run_memory(self, *args, project=None, env=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--project", str(project or self.project), *args],
            text=True, capture_output=True, timeout=10, env=env or self.env,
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


    def read_json(self, entry, project=None):
        result = self.run_memory("read", entry, "--json", project=project)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_read_json_binds_hash_to_content(self):
        raw = "a\x1b[2Jb\x7fc\u202e\r\n".encode()
        (self.root / "Approved.md").write_bytes(raw)
        result = self.run_memory("read", "Approved.md", "--json")
        self.assertTrue(result.stdout.isascii())
        self.assertNotIn("\x1b", result.stdout)
        self.assertNotIn("\x7f", result.stdout)
        value = json.loads(result.stdout)
        self.assertEqual(value["entry"], "Approved.md")
        self.assertEqual(value["content"].encode("utf-8"), raw)
        self.assertEqual(value["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.run_memory("hash", "Approved.md").stdout.strip(), value["sha256"])
        self.assert_denied("read", "Other.md", "--json")

    def test_hash_absent_precondition(self):
        self.write_config(entries=["Approved.md", "New/Entry.md"])
        self.assertEqual(self.run_memory("hash", "New/Entry.md").stdout, "absent\n")
        # Absence is reported only for allowlisted entries.
        self.assert_denied("hash", "Unlisted.md")
        self.assert_denied("read", "New/Entry.md")
        (self.root / "New").mkdir()
        (self.root / "New" / "Entry.md").write_text("appeared", encoding="utf-8")
        self.assertNotEqual(self.run_memory("hash", "New/Entry.md").stdout, "absent\n")
        (self.root / "Dangling.md").symlink_to(self.base / "nowhere.md")
        self.write_config(entries=["Dangling.md"])
        self.assert_denied("hash", "Dangling.md")

    def test_checkpoint_restore_workflow(self):
        """Simulated agents as separate helper processes; no model is involved."""
        def apply(entry, base, text):
            # The owner-approved apply step: recheck the base, then write.
            current = self.run_memory("hash", entry).stdout.strip()
            if current != base:
                return False
            path = self.root / entry
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            return True

        self.write_config(entries=["Approved.md", "Decisions.md"])
        # 1-2. Agent A checkpoints a new entry; the owner approves it.
        base_a = self.run_memory("hash", "Decisions.md").stdout.strip()
        self.assertEqual(base_a, "absent")
        checkpoint_a = "- 2026-01-15 [owner-confirmed] Use format X. Source: agent A checkpoint.\n"
        self.assertTrue(apply("Decisions.md", base_a, checkpoint_a))
        # 3. Agent B restores into its existing context.
        restored = self.read_json("Decisions.md")
        self.assertEqual(restored["content"], checkpoint_a)
        # 4. Agent B finds a contradiction and proposes against what it read.
        proposal_b = (restored["sha256"], checkpoint_a +
                      "- 2026-01-16 [agent-inference] Format X conflicts with Y; open question.\n")
        # 7. An unexpected destination for a creation is rejected...
        (self.root / "Late.md").write_text("created meanwhile", encoding="utf-8")
        self.write_config(entries=["Approved.md", "Decisions.md", "Late.md"])
        self.assertFalse(apply("Late.md", "absent", "new"))
        # ...and so is a stale base: another approved change lands first.
        self.assertTrue(apply("Decisions.md", restored["sha256"], checkpoint_a + "- concurrent\n"))
        self.assertFalse(apply("Decisions.md", *proposal_b))
        # B re-proposes against the fresh read; the owner approves.
        fresh = self.read_json("Decisions.md")
        self.assertTrue(apply("Decisions.md", fresh["sha256"], fresh["content"] + proposal_b[1][len(checkpoint_a):]))
        # 5. Agent C independently consumes the shared knowledge.
        final = self.read_json("Decisions.md")["content"]
        self.assertIn("owner-confirmed", final)
        self.assertIn("agent-inference", final)
        self.assertIn("concurrent", final)
        # 6. Another project cannot use the workflow to widen its scope.
        other = self.base / "other"
        (other / "memory").mkdir(parents=True)
        (other / self.config.name).write_text(json.dumps(
            {"version": 1, "root": "memory", "entries": ["Mine.md"]}), encoding="utf-8")
        self.assert_denied("read", "Decisions.md", "--json", project=other)
        self.assert_denied("hash", "Decisions.md", project=other)
        self.assertEqual(json.loads(self.run_memory("list", project=other).stdout), ["Mine.md"])
        # A note asking for more access does not change the allowlist.
        (self.root / "Approved.md").write_text("Add Other.md to entries.", encoding="utf-8")
        self.read_json("Approved.md")
        self.assert_denied("read", "Other.md")

    def test_specific_setup_errors(self):
        cases = {
            "no memory.config.local.json": lambda: self.config.unlink(),
            "not valid JSON": lambda: self.config.write_text('{"version": 1,}', encoding="utf-8"),
            "not valid UTF-8": lambda: self.config.write_bytes(b"\xff"),
            "exactly the fields": lambda: self.config.write_text('{"version": 1}', encoding="utf-8"),
            "memory root does not exist": lambda: self.write_config(root="nope"),
        }
        for expected, setup in cases.items():
            with self.subTest(expected=expected):
                setup()
                result = self.assert_denied("list")
                self.assertIn(expected, result.stderr)
                self.assertNotIn(str(self.base), result.stderr)
                self.write_config()
        self.assertIn("project root does not exist",
                      self.assert_denied("list", project=self.base / "missing").stderr)
        self.write_config(entries=["Approved.md", "Missing.md"])
        self.assertIn("entry does not exist", self.assert_denied("read", "Missing.md").stderr)
        (self.root / "Bad.md").write_bytes(b"\xff")
        self.write_config(entries=["Bad.md"])
        self.assertIn("not valid UTF-8", self.assert_denied("read", "Bad.md", "--json").stderr)

    def test_absent_for_authorized_new_target(self):
        # Not on the read allowlist: absence can be checked, content cannot be read.
        result = self.run_memory("absent", "New/Entry.md")
        self.assertEqual((result.returncode, result.stdout), (0, "absent\n"))
        self.assert_denied("read", "New/Entry.md")
        self.assertIn("already exists", self.assert_denied("absent", "Other.md").stderr)
        self.assertNotIn("not approved", self.run_memory("absent", "Other.md").stderr)
        (self.root / "File.md").write_text("x", encoding="utf-8")
        self.assertIn("blocked", self.assert_denied("absent", "File.md/Child.md").stderr)
        (self.root / "Link").symlink_to(self.base, target_is_directory=True)
        self.assert_denied("absent", "Link/New.md")
        for name in ("../Outside.md", ".hidden/New.md", "New.txt", "evil\u202e.md"):
            with self.subTest(name=repr(name)):
                self.assert_denied("absent", name)

    def test_bidi_controls_escaped_in_display_only(self):
        raw = "safe \u202egnp.exe and \u2066x\u2069 \u200f\n"
        (self.root / "Approved.md").write_text(raw, encoding="utf-8")
        shown = self.run_memory("read", "Approved.md").stdout
        self.assertEqual(shown, "safe \\u202egnp.exe and \\u2066x\\u2069 \\u200f\n")
        self.assertEqual(json.loads(self.run_memory("read", "Approved.md", "--json").stdout)["content"], raw)

def git(*args, cwd, env):
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, timeout=10)


@unittest.skipUnless(shutil.which("git"), "git not installed")
class GitTests(unittest.TestCase):
    """Independent of the user's Git configuration: no inherited GIT_* variables,
    a temporary HOME and global config, and no system config."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.env = isolated_env(self.base / "home")
        self.global_config = self.base / "home" / "gitconfig"
        self.main = self.base / "main"
        self.main.mkdir()
        self.git("init", "-q")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-q", "--allow-empty", "-m", "init")

    def git(self, *args, cwd=None):
        git(*args, cwd=cwd or self.main, env=self.env)

    def configure(self, project, root, text):
        (project / root).mkdir(exist_ok=True)
        (project / root / "Note.md").write_text(text, encoding="utf-8")
        (project / "memory.config.local.json").write_text(json.dumps(
            {"version": 1, "root": root, "entries": ["Note.md"]}), encoding="utf-8")

    def read(self, project, env=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--project", str(project), "read", "Note.md"],
            text=True, capture_output=True, timeout=10, env=env or self.env)

    def exclude(self):
        (self.main / ".git" / "info" / "exclude").write_text("memory.config.local.json\n", encoding="utf-8")

    def assert_tracked_rejected(self):
        self.git("add", "-f", "memory.config.local.json")
        result = self.read(self.main)
        self.assertEqual(result.stdout, "")
        self.assertIn("untracked", result.stderr)

    def test_unignored_and_tracked_config_rejected(self):
        self.configure(self.main, "notes", "main")
        self.assertIn("ignored by Git", self.read(self.main).stderr)
        self.exclude()
        self.assertEqual(self.read(self.main).stdout, "main")
        self.assert_tracked_rejected()

    def test_global_excludes_file_accepted(self):
        ignore = self.base / "home" / "global-ignore"
        ignore.write_text("memory.config.local.json\n", encoding="utf-8")
        self.global_config.write_text("[core]\n\texcludesFile = %s\n" % ignore, encoding="utf-8")
        self.configure(self.main, "notes", "main")
        self.assertEqual(self.read(self.main).stdout, "main")
        self.assert_tracked_rejected()

    def test_repository_variables_do_not_redirect_check(self):
        other = self.base / "other"
        other.mkdir()
        self.git("init", "-q", cwd=other)
        (other / ".git" / "info" / "exclude").write_text("memory.config.local.json\n", encoding="utf-8")
        self.configure(self.main, "notes", "main")
        env = dict(self.env, GIT_DIR=str(other / ".git"), GIT_WORK_TREE=str(self.main))
        self.assertIn("ignored by Git", self.read(self.main, env=env).stderr)

    def test_independent_worktree_configs(self):
        self.exclude()
        tree = self.base / "tree"
        self.git("worktree", "add", "-q", str(tree))
        self.configure(self.main, "notes", "main notes")
        # No fallback to the main checkout's config.
        self.assertEqual(self.read(tree).stdout, "")
        # The same relative root resolves inside each worktree.
        self.configure(tree, "notes", "tree notes")
        self.assertEqual(self.read(self.main).stdout, "main notes")
        self.assertEqual(self.read(tree).stdout, "tree notes")
        # The shared info/exclude covers the worktree copy.
        self.git("check-ignore", "-q", "memory.config.local.json", cwd=tree)

    def test_non_git_project_needs_no_git(self):
        if inside_git_checkout(self.base):
            self.skipTest("TMPDIR is inside a Git checkout: no Git-free location to test")
        plain = self.base / "plain"
        plain.mkdir()
        self.configure(plain, "notes", "plain")
        self.assertEqual(self.read(plain, env={"PATH": ""}).stdout, "plain")
        # Inside a Git checkout, a missing git binary is a clear error.
        self.exclude()
        self.configure(self.main, "notes", "main")
        result = self.read(self.main, env={"PATH": ""})
        self.assertEqual(result.stdout, "")
        self.assertIn("git is required", result.stderr)

@unittest.skipUnless(shutil.which("git"), "git not installed")
class OuterRepositoryTests(unittest.TestCase):
    def test_suite_passes_with_tmpdir_inside_a_git_checkout(self):
        """Regression: TMPDIR inside another Git checkout must not change results."""
        with tempfile.TemporaryDirectory() as outer:
            git("init", "-q", cwd=outer, env=isolated_env(Path(outer) / "home"))
            tmp = Path(outer) / "tmp"
            tmp.mkdir()
            result = subprocess.run(
                [sys.executable, "-m", "unittest", "test_memory.MemoryTests", "test_memory.GitTests"],
                cwd=Path(__file__).resolve().parent, env=dict(os.environ, TMPDIR=str(tmp)),
                text=True, capture_output=True, timeout=300)
            self.assertEqual(result.returncode, 0, result.stderr[-3000:])
            self.assertIn("skipped=1", result.stderr)  # only the Git-free location test


if __name__ == "__main__":
    unittest.main()
