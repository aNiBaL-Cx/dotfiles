#!/usr/bin/env python3
"""Merge dotfiles' global Git exclusions without changing Git configuration."""
import os
from pathlib import Path
import stat
import subprocess
import tempfile

BEGIN = b"# BEGIN dotfiles global git ignore\n"
END = b"# END dotfiles global git ignore\n"


def configured_path(scope):
    result = subprocess.run(
        ["git", "config", scope, "--includes", "--path", "--get", "core.excludesFile"],
        cwd=Path.home(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if result.returncode == 1 and not result.stdout and not result.stderr:
        return None
    if result.returncode or not result.stdout.endswith(b"\n"):
        raise ValueError("cannot determine Git exclusions path")
    value = os.fsdecode(result.stdout[:-1])
    if not value or "\n" in value or "\r" in value:
        raise ValueError("empty or multiline core.excludesFile; configure manually")
    return Path(value)


def target_path():
    target = configured_path("--global")
    if target is None:
        if configured_path("--system") is not None:
            raise ValueError("system core.excludesFile is set; configure a user file manually")
        target = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "git" / "ignore"
    if not target.is_absolute():
        raise ValueError("relative exclusions path; configure an absolute user path first")
    return target


def merge(existing, rules):
    if BEGIN in existing or END in existing:
        if not existing.startswith(BEGIN) or existing.count(BEGIN) != 1 or existing.count(END) != 1:
            raise ValueError("unexpected managed block; resolve manually")
        _, local = existing.split(END, 1)
    else:
        local = existing
    local_lines = set(local.splitlines())
    additions = []
    for line in rules.splitlines():
        if line and not line.startswith(b"#") and line not in local_lines and line not in additions:
            additions.append(line)
    # Local rules come last so explicit local negations can override defaults.
    return BEGIN + b"".join(line + b"\n" for line in additions) + END + local


def fingerprint(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def install():
    target = target_path()
    rules = Path(__file__).with_name("ignore").read_bytes()
    try:
        info = target.lstat()
    except FileNotFoundError:
        info = None
    if info is not None and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
        raise ValueError("exclusions file is not a standalone regular file; merge manually")
    existing = target.read_bytes() if info is not None else b""
    merged = merge(existing, rules)
    if merged == existing:
        print("global Git exclusions already up to date")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".dotfiles-ignore-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(merged)
            os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode) if info else 0o600)
        # Avoid replacing a file changed while preparing the update.
        if info is None:
            if os.path.lexists(target):
                raise ValueError("exclusions file appeared during update; retry")
        elif fingerprint(target.lstat()) != fingerprint(info) or target.read_bytes() != existing:
            raise ValueError("exclusions file changed during update; retry")
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    print("updated global Git exclusions")


if __name__ == "__main__":
    try:
        install()
    except (OSError, ValueError) as exc:
        raise SystemExit("Git exclusions not installed: " + str(exc))
