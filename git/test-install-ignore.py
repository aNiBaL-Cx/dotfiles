import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("install-ignore.py")


class GlobalIgnoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.env = {**os.environ, "HOME": str(self.home), "XDG_CONFIG_HOME": str(self.home / "xdg"),
                    "GIT_CONFIG_GLOBAL": str(self.home / ".gitconfig"), "GIT_CONFIG_NOSYSTEM": "1"}
        self.env.pop("GIT_CONFIG_COUNT", None)
        self.env.pop("GIT_CONFIG_PARAMETERS", None)
        self.repo = self.home / "repo"
        self.repo.mkdir()
        self.git("init", "-q")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True)

    def run_install(self, ok=True):
        result = subprocess.run([sys.executable, str(SCRIPT)], env=self.env, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr)

    def test_default_and_idempotence(self):
        target = self.home / "xdg/git/ignore"
        self.run_install()
        first = target.read_bytes()
        self.run_install()
        self.assertEqual(target.read_bytes(), first)
        for name in ("memory.config.local.json", ".DS_Store", ".claude/settings.local.json"):
            self.assertEqual(self.git("check-ignore", name).returncode, 0)
        self.assertEqual(self.git("check-ignore", ".env.example").returncode, 1)
        self.assertFalse((self.home / ".gitconfig").exists())

    def test_custom_preserves_local_rules_and_config(self):
        target = self.home / "custom ignore"
        local = b"# personal\n.DS_Store\n!memory.config.local.json\nlocal.txt"
        target.write_bytes(local)
        target.chmod(0o640)
        self.assertEqual(self.git("config", "--global", "core.excludesFile", str(target)).returncode, 0)
        config = (self.home / ".gitconfig").read_bytes()
        self.run_install()
        first = target.read_bytes()
        self.assertTrue(first.endswith(local))
        self.assertEqual(first.count(b".DS_Store"), 1)
        self.assertEqual(target.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.git("check-ignore", "memory.config.local.json").returncode, 1)
        self.assertEqual(self.git("check-ignore", "local.txt").returncode, 0)
        self.run_install()
        self.assertEqual(target.read_bytes(), first)
        self.assertEqual((self.home / ".gitconfig").read_bytes(), config)

    def test_symlink_skipped(self):
        target = self.home / "actual"
        target.write_text("personal\n")
        link = self.home / "link"
        link.symlink_to(target)
        self.git("config", "--global", "core.excludesFile", str(link))
        self.run_install(ok=False)
        self.assertTrue(link.is_symlink())
        self.assertEqual(target.read_text(), "personal\n")

    def test_relative_path_skipped(self):
        self.git("config", "--global", "core.excludesFile", "relative")
        self.run_install(ok=False)
        self.assertFalse((self.home / "relative").exists())

    def test_malformed_block_skipped(self):
        target = self.home / "xdg/git/ignore"
        target.parent.mkdir(parents=True)
        original = b"# BEGIN dotfiles global git ignore\npersonal\n"
        target.write_bytes(original)
        self.run_install(ok=False)
        self.assertEqual(target.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
