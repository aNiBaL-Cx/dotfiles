"""Read-only, explicit project memory access. No discovery or fallback."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePath, PurePosixPath
import re
import stat
import subprocess
import sys
import unicodedata

if sys.version_info < (3, 9) or os.name != "posix":
    sys.exit("project-memory: requires Python 3.9 or newer on macOS or Linux")

CONFIG = "memory.config.local.json"
REPO_ENV = {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"}
MAX_BYTES = 128 * 1024
# C0/C1 controls (escape sequences, bells, backspace), a CR not part of CRLF,
# and bidirectional controls that reorder displayed text.
TERMINAL_UNSAFE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]|\r(?!\n)")


class MemoryAccessError(ValueError):
    pass


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise MemoryAccessError("duplicate config key")
        result[key] = value
    return result


def read_bytes(path):
    # Reject symlinks, hard links and special files. O_NOFOLLOW guards only the
    # final component: no guarantee against concurrent ancestor swaps.
    # NONBLOCK avoids a replaced FIFO hanging.
    if not stat.S_ISREG(path.lstat().st_mode):
        raise MemoryAccessError("not a regular file")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise MemoryAccessError("not a regular file")
        if info.st_nlink != 1:
            raise MemoryAccessError("hard-linked file is not allowed")
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise MemoryAccessError("file exceeds size limit")
    return data


def decode_entry(data):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise MemoryAccessError("entry is not valid UTF-8") from None


def display_escape(match):
    code = ord(match.group())
    return "\\x%02x" % code if code <= 0xFF else "\\u%04x" % code


def hidden(parts):
    return any(p.startswith(".") and p not in (".", "..") for p in parts)


def unsafe_char(c):
    # Controls, format characters (bidi overrides, zero-width), unassigned,
    # private use and non-ASCII spaces or separators.
    return c != " " and unicodedata.category(c)[0] in "CZ"


def entry_path(value):
    if not isinstance(value, str) or not value:
        raise MemoryAccessError("entry must be a nonempty string")
    parts = value.split("/")
    if (
        any(not p or p.startswith(".") or p != p.strip() or any(unsafe_char(c) for c in p) for p in parts)
        or any(c in value for c in ("\\", "*", "?", "[", "]", ":"))
        or not value.lower().endswith(".md")
        or value.lower().endswith(".local.md")
    ):
        raise MemoryAccessError("entry must be an explicit, non-hidden Markdown path")
    return PurePosixPath(value)


def require_git_ignored(project):
    # Only inside a Git checkout: projects outside Git need no Git binary.
    if not any((p / ".git").exists() for p in (project, *project.parents)):
        return
    # Drop variables that redirect Git to another repository or index; keep the
    # user's configuration, including global excludes.
    env = {k: v for k, v in os.environ.items() if k not in REPO_ENV}
    try:
        # Exit 0 only when ignored and untracked; tracked files never match.
        result = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", str(project), "check-ignore", "-q", "--", CONFIG],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
        )
    except OSError:
        raise MemoryAccessError("git is required to verify the configuration in a Git checkout") from None
    if result.returncode == 1:
        raise MemoryAccessError("configuration must be untracked and ignored by Git")
    if result.returncode != 0:
        raise MemoryAccessError("could not verify the configuration with Git")


def load_config(project):
    # Specific, path-free messages for common setup failures.
    try:
        project = Path(project).resolve(strict=True)
    except FileNotFoundError:
        raise MemoryAccessError("project root does not exist") from None
    if not project.is_dir():
        raise MemoryAccessError("project root must be a directory")
    try:
        raw = read_bytes(project / CONFIG)
    except FileNotFoundError:
        raise MemoryAccessError("no %s in the project root; see the skill README" % CONFIG) from None
    except PermissionError:
        raise MemoryAccessError("configuration is not readable") from None
    require_git_ignored(project)
    try:
        config = json.loads(raw.decode("utf-8"), object_pairs_hook=strict_object)
    except UnicodeDecodeError:
        raise MemoryAccessError("configuration is not valid UTF-8") from None
    except json.JSONDecodeError as error:
        raise MemoryAccessError("configuration is not valid JSON: %s at line %d, column %d"
                                % (error.msg, error.lineno, error.colno)) from None
    if not isinstance(config, dict) or set(config) != {"version", "root", "entries"}:
        raise MemoryAccessError("configuration must have exactly the fields version, root and entries")
    if type(config["version"]) is not int or config["version"] != 1:
        raise MemoryAccessError("unsupported config version")
    root_value = config["root"]
    # "$" is literal: no environment or tilde expansion.
    if not isinstance(root_value, str) or not root_value.strip() or root_value.startswith("~"):
        raise MemoryAccessError("root must be an explicit path")
    if hidden(PurePath(root_value).parts):
        raise MemoryAccessError("hidden root is not allowed")
    try:
        root = (project / root_value).resolve(strict=True)
    except FileNotFoundError:
        raise MemoryAccessError("memory root does not exist") from None
    if not root.is_dir():
        raise MemoryAccessError("memory root must be a directory")
    # A symlinked or external root must not land in a hidden directory. Hidden
    # ancestors shared with the project (a worktree in a hidden folder) are fine.
    if hidden(root.relative_to(os.path.commonpath([root, project])).parts):
        raise MemoryAccessError("hidden root is not allowed")
    if not isinstance(config["entries"], list):
        raise MemoryAccessError("entries must be a list")
    entries = [str(entry_path(value)) for value in config["entries"]]
    if len(set(entries)) != len(entries):
        raise MemoryAccessError("duplicate entry")
    return root, entries


def resolve_entry(root, entry):
    candidate = root
    for part in entry_path(entry).parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise MemoryAccessError("symlinked entry or ancestor is not allowed")
    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(root):
        raise MemoryAccessError("entry escapes memory root")
    return resolved


def check_absent(root, entry):
    """Expected-absence check for an authorized new target: no content is read."""
    parts = entry_path(entry).parts
    candidate = root
    for index, part in enumerate(parts):
        candidate = candidate / part
        try:
            mode = candidate.lstat().st_mode
        except FileNotFoundError:
            return
        if stat.S_ISLNK(mode):
            raise MemoryAccessError("symlinked entry or ancestor is not allowed")
        if index < len(parts) - 1 and not stat.S_ISDIR(mode):
            raise MemoryAccessError("target path is blocked by a file")
    raise MemoryAccessError("target already exists")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="explicit active project root")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list allowed entry names, not content")
    read = commands.add_parser("read", help="read one allowed entry; control characters are escaped")
    read.add_argument("entry")
    read.add_argument("--json", action="store_true",
                      help='print {"entry", "sha256", "content"}: exact text and the digest of the same raw bytes')
    commands.add_parser(
        "hash", help="print the SHA-256 of one allowed entry's raw bytes, or 'absent' if it does not exist",
    ).add_argument("entry")
    commands.add_parser(
        "absent", help="print 'absent' if an authorized new target does not exist; needs no allowlist entry",
    ).add_argument("entry")
    args = parser.parse_args(argv)
    try:
        root, entries = load_config(args.project)
        if args.command == "list":
            print(json.dumps(entries, ensure_ascii=True))
            return 0
        entry = str(entry_path(args.entry))
        if args.command == "absent":
            check_absent(root, entry)
            print("absent")
            return 0
        if entry not in entries:
            raise MemoryAccessError("entry is not allowlisted")
        if args.command == "hash":
            try:
                data = read_bytes(resolve_entry(root, entry))
            except FileNotFoundError:
                print("absent")  # precondition for a new-entry proposal
                return 0
            print(hashlib.sha256(data).hexdigest())
            return 0
        try:
            data = read_bytes(resolve_entry(root, entry))
        except FileNotFoundError:
            raise MemoryAccessError("entry does not exist") from None
        except PermissionError:
            raise MemoryAccessError("entry is not readable") from None
        if args.json:
            # Lossless JSON: the digest matches content.encode("utf-8"). ASCII-only
            # output with escaped controls, DEL included, is terminal-safe.
            out = json.dumps({"entry": entry, "sha256": hashlib.sha256(data).hexdigest(),
                              "content": decode_entry(data)}, ensure_ascii=True)
            print(out.replace("\x7f", "\\u007f"))
        else:
            sys.stdout.write(TERMINAL_UNSAFE.sub(display_escape, decode_entry(data)))
    except MemoryAccessError as error:
        print("project-memory: " + str(error), file=sys.stderr)
        return 2
    except Exception:
        # No traceback: it could reveal private paths or note contents.
        print("project-memory: missing, invalid or inaccessible memory configuration or entry", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
