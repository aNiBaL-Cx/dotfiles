"""Read-only, explicit project memory access. No discovery or fallback."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys

CONFIG = "memory.config.local.json"
MAX_BYTES = 128 * 1024


class MemoryError(ValueError):
    pass


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise MemoryError("duplicate config key")
        result[key] = value
    return result


def read_text(path):
    # Reject symlinks and special files before opening; no hostile concurrent
    # filesystem mutation guarantee. NONBLOCK avoids a replaced FIFO hanging.
    if not stat.S_ISREG(path.lstat().st_mode):
        raise MemoryError("not a regular file")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise MemoryError("not a regular file")
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise MemoryError("file exceeds size limit")
    return data.decode("utf-8")


def entry_path(value):
    if not isinstance(value, str) or not value:
        raise MemoryError("entry must be a nonempty string")
    parts = value.split("/")
    if (
        any(not p or p.startswith(".") or any(ord(c) < 32 or ord(c) == 127 for c in p) for p in parts)
        or any(c in value for c in ("\\", "*", "?", "[", "]", ":"))
        or not value.lower().endswith(".md")
        or value.lower().endswith(".local.md")
    ):
        raise MemoryError("entry must be an explicit, non-hidden Markdown path")
    return PurePosixPath(value)


def private_root(path):
    return any(part.lower() in {".git", ".private"} for part in path.parts)


def load_config(project):
    project = Path(project).resolve(strict=True)
    if not project.is_dir():
        raise MemoryError("project root must be a directory")
    config = json.loads(read_text(project / CONFIG), object_pairs_hook=strict_object)
    if not isinstance(config, dict) or set(config) != {"version", "root", "entries"}:
        raise MemoryError("invalid config fields")
    if type(config["version"]) is not int or config["version"] != 1:
        raise MemoryError("unsupported config version")
    root_value = config["root"]
    if not isinstance(root_value, str) or not root_value.strip() or root_value.startswith("~") or "$" in root_value:
        raise MemoryError("root must be an explicit path")
    raw_root = project / root_value
    if private_root(raw_root):
        raise MemoryError("private root is not allowed")
    root = raw_root.resolve(strict=True)
    if not root.is_dir() or private_root(root):
        raise MemoryError("memory root must be a permitted directory")
    if not isinstance(config["entries"], list):
        raise MemoryError("entries must be a list")
    entries = [str(entry_path(value)) for value in config["entries"]]
    if len(set(entries)) != len(entries):
        raise MemoryError("duplicate entry")
    return root, entries


def resolve_entry(root, entry):
    candidate = root
    for part in entry_path(entry).parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise MemoryError("symlinked entry or ancestor is not allowed")
    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(root):
        raise MemoryError("entry escapes memory root")
    return resolved


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="explicit active project root")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list allowed entry names, not content")
    read = commands.add_parser("read", help="read one explicitly allowed entry")
    read.add_argument("entry")
    args = parser.parse_args(argv)
    try:
        root, entries = load_config(args.project)
        if args.command == "list":
            print(json.dumps(entries, ensure_ascii=True))
        else:
            entry = str(entry_path(args.entry))
            if entry not in entries:
                raise MemoryError("entry is not allowlisted")
            sys.stdout.write(read_text(resolve_entry(root, entry)))
    except (OSError, ValueError, UnicodeError, RuntimeError) as error:
        # Do not echo arbitrary filenames or contents from a failing config.
        message = str(error) if isinstance(error, MemoryError) else "missing, invalid or inaccessible memory configuration or entry"
        print("memory: " + message, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
