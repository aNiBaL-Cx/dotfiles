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
# Directory scopes: files at most MAX_DEPTH components below an authorized
# directory; listing fails rather than truncating when a budget is exceeded.
MAX_DEPTH = 8
MAX_SCANNED = 10000
MAX_LISTED = 1000
CONTEXT_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}\Z")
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


def safe_parts(value, message):
    """Explicit relative path: no empty, hidden, traversal, padded or unsafe parts."""
    if not isinstance(value, str) or not value:
        raise MemoryAccessError(message)
    parts = value.split("/")
    if (
        any(not p or p.startswith(".") or p != p.strip() or any(unsafe_char(c) for c in p) for p in parts)
        or any(c in value for c in ("\\", "*", "?", "[", "]", ":"))
    ):
        raise MemoryAccessError(message)
    return tuple(parts)


def entry_path(value):
    message = "entry must be an explicit, non-hidden Markdown path"
    if not isinstance(value, str) or not value:
        raise MemoryAccessError("entry must be a nonempty string")
    parts = safe_parts(value, message)
    if not value.lower().endswith(".md") or value.lower().endswith(".local.md"):
        raise MemoryAccessError(message)
    return PurePosixPath(*parts)


def folded(parts):
    # Exclusions match case- and normalization-insensitively, so a differently
    # spelled request on a case-insensitive filesystem cannot slip past one.
    return tuple(unicodedata.normalize("NFC", p).casefold() for p in parts)


def require_git_ignored(project):
    # Only inside a Git checkout: projects outside Git need no Git binary.
    # check-ignore works on a name, so this also runs before the file exists.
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


def project_root(project):
    try:
        project = Path(project).resolve(strict=True)
    except FileNotFoundError:
        raise MemoryAccessError("project root does not exist") from None
    if not project.is_dir():
        raise MemoryAccessError("project root must be a directory")
    return project


def load_config(project):
    """Return (project, config), config None when there is no configuration file.
    Validates every field but does not touch any memory root."""
    project = project_root(project)
    try:
        raw = read_bytes(project / CONFIG)
    except FileNotFoundError:
        return project, None
    except PermissionError:
        raise MemoryAccessError("configuration is not readable") from None
    require_git_ignored(project)
    return project, parse_config(raw)


def parse_config(raw):
    # Specific, path-free messages for common setup failures.
    try:
        config = json.loads(raw.decode("utf-8"), object_pairs_hook=strict_object)
    except UnicodeDecodeError:
        raise MemoryAccessError("configuration is not valid UTF-8") from None
    except json.JSONDecodeError as error:
        raise MemoryAccessError("configuration is not valid JSON: %s at line %d, column %d"
                                % (error.msg, error.lineno, error.colno)) from None
    if not isinstance(config, dict):
        raise MemoryAccessError("configuration must be a JSON object")
    if "version" not in config:
        raise MemoryAccessError("configuration must have a version")
    if type(config["version"]) is not int:
        raise MemoryAccessError("version must be the integer 1 or 2")
    if config["version"] == 2:
        return parse_v2(config)
    if config["version"] != 1:
        raise MemoryAccessError("unsupported config version; supported versions are 1 and 2")
    if set(config) != {"version", "root", "entries"}:
        raise MemoryAccessError("configuration must have exactly the fields version, root and entries")
    # Version 1: one context, exact files only, unchanged permissions.
    context = parse_context({"root": config["root"], "entries": config["entries"]})
    return {"version": 1, "enabled": True, "default": "default", "contexts": {"default": context}}


def check_candidate(project, candidate):
    """Validate a proposed configuration file with the same rules as normal use,
    before it replaces the active one: schema, every enabled context's root and
    the Git exclusion of the target name. Reads no memory and writes nothing."""
    project = project_root(project)
    try:
        raw = read_bytes(Path(candidate))
    except FileNotFoundError:
        raise MemoryAccessError("proposed configuration does not exist") from None
    except PermissionError:
        raise MemoryAccessError("proposed configuration is not readable") from None
    require_git_ignored(project)
    config = parse_config(raw)
    if config["enabled"]:
        for name, context in sorted(config["contexts"].items()):
            try:
                resolve_root(project, context["root"])
            except MemoryAccessError as error:
                raise MemoryAccessError('context "%s": %s' % (name, error)) from None
    return config


def parse_v2(config):
    enabled = config.get("enabled")
    if type(enabled) is not bool:
        raise MemoryAccessError("enabled must be true or false")
    fields = {"version", "enabled", "default", "contexts"}
    keys = set(config)
    # A disabled configuration may omit default and contexts, or keep both.
    if not keys <= fields or (enabled and keys != fields) or (("default" in keys) != ("contexts" in keys)):
        raise MemoryAccessError("version 2 configuration has the fields version, enabled, default and contexts")
    if "contexts" not in config:
        return {"version": 2, "enabled": False, "default": None, "contexts": {}}
    raw = config["contexts"]
    if not isinstance(raw, dict) or not raw:
        raise MemoryAccessError("contexts must be a nonempty object")
    contexts = {}
    for name, value in raw.items():
        if name == "all" or not CONTEXT_NAME.match(name):
            raise MemoryAccessError('context names use lowercase letters, digits, "-" and "_", and cannot be "all"')
        contexts[name] = parse_context(value)
    if not isinstance(config["default"], str) or config["default"] not in contexts:
        raise MemoryAccessError("default must name a configured context")
    return {"version": 2, "enabled": enabled, "default": config["default"], "contexts": contexts}


def unique(values, convert, field, item):
    if not isinstance(values, list):
        raise MemoryAccessError(field + " must be a list")
    result = [convert(value) for value in values]
    if len(set(result)) != len(result):
        raise MemoryAccessError("duplicate " + item)
    return result


def parse_context(value):
    if not isinstance(value, dict) or "root" not in value or not set(value) <= {"root", "entries", "directories", "exclude"}:
        raise MemoryAccessError("a context has a root and optional entries, directories and exclude")
    root_value = value["root"]
    # "$" is literal: no environment or tilde expansion.
    if not isinstance(root_value, str) or not root_value.strip() or root_value.startswith("~"):
        raise MemoryAccessError("root must be an explicit path")
    if hidden(PurePath(root_value).parts):
        raise MemoryAccessError("hidden root is not allowed")
    paths = "directories and exclude must be explicit, non-hidden relative paths"
    exclude = unique(value.get("exclude", []), lambda v: safe_parts(v, paths), "exclude", "exclusion")
    return {
        "root": root_value,
        "entries": unique(value.get("entries", []), lambda v: str(entry_path(v)), "entries", "entry"),
        "directories": unique(value.get("directories", []), lambda v: safe_parts(v, paths), "directories", "directory"),
        "exclude": [folded(parts) for parts in exclude],
    }


def resolve_root(project, root_value):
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
    return root


def excluded(context, parts):
    key = folded(parts)
    return any(key[:len(ex)] == ex for ex in context["exclude"])


def authorization(context, entry):
    """'exact' or 'directory', or raise. Directory matches are whole components,
    so Topics never authorizes Topics2 or Topics-old."""
    parts = entry_path(entry).parts
    if excluded(context, parts):
        raise MemoryAccessError("entry is excluded")
    if entry in context["entries"]:
        return "exact"
    for directory in context["directories"]:
        n = len(directory)
        if parts[:n] == directory and n < len(parts) <= n + MAX_DEPTH:
            return "directory"
    raise MemoryAccessError("entry is not allowlisted")


def discover(root, context):
    """Eligible Markdown files under the authorized directories, from metadata
    only: no file content is read. Ineligible items are skipped silently."""
    found, scanned = set(), 0
    for directory in context["directories"]:
        if excluded(context, directory):
            continue
        base = root
        for part in directory:
            base = base / part
            try:
                mode = base.lstat().st_mode
            except FileNotFoundError:
                break
            if not stat.S_ISDIR(mode):  # symlinks and files authorize nothing
                break
        else:
            stack = [(base, directory)]
            while stack:
                path, parts = stack.pop()
                try:
                    items = list(os.scandir(path))
                except PermissionError:
                    raise MemoryAccessError("authorized directory is not readable") from None
                for item in items:
                    scanned += 1
                    if scanned > MAX_SCANNED:
                        raise MemoryAccessError("directory discovery limit exceeded; narrow the authorized directories")
                    child = parts + (item.name,)
                    if item.name.startswith(".") or excluded(context, child):
                        continue
                    info = item.stat(follow_symlinks=False)
                    if stat.S_ISDIR(info.st_mode):
                        if len(child) - len(directory) < MAX_DEPTH:
                            stack.append((Path(item.path), child))
                    elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= MAX_BYTES:
                        try:
                            found.add(str(entry_path("/".join(child))))
                        except MemoryAccessError:
                            continue
                        if len(found) > MAX_LISTED:
                            raise MemoryAccessError("directory discovery limit exceeded; narrow the authorized directories")
    return found


def list_context(project, context):
    root = resolve_root(project, context["root"])
    exact = [e for e in context["entries"] if not excluded(context, entry_path(e).parts)]
    return exact + sorted(discover(root, context) - set(exact))


def select_contexts(config, name):
    """No fallback: unspecified means the default; 'all' means every configured context."""
    if name is None:
        return [config["default"]]
    if name == "all":
        return sorted(config["contexts"])
    if name not in config["contexts"]:
        raise MemoryAccessError("unknown memory context")
    return [name]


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


def status(config):
    if config is None:
        return {"state": "unconfigured"}
    if not config["enabled"]:
        return {"state": "disabled"}
    return {"state": "enabled", "version": config["version"], "default": config["default"],
            "contexts": sorted(config["contexts"])}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="explicit active project root")
    parser.add_argument("--context", help='memory context; default: the configured default; "all" only with list')
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="print unconfigured, disabled or enabled with context names; reads no memory")
    commands.add_parser(
        "check", help="validate a proposed configuration file before it replaces the active one; writes nothing",
    ).add_argument("candidate")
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
        if args.command == "check":
            print(json.dumps(dict(status(check_candidate(args.project, args.candidate)), valid=True)))
            return 0
        project, config = load_config(args.project)
        if args.command == "status":
            print(json.dumps(status(config)))
            return 0
        if config is None:
            raise MemoryAccessError("no %s in the project root; see the skill README" % CONFIG)
        if not config["enabled"]:
            raise MemoryAccessError("project memory is disabled for this project")
        names = select_contexts(config, args.context)
        if args.command == "list" and args.context == "all":
            # Report every context: none is skipped silently or replaced by another.
            available, unavailable = {}, {}
            for name in names:
                try:
                    available[name] = list_context(project, config["contexts"][name])
                except MemoryAccessError as error:
                    unavailable[name] = str(error)
            print(json.dumps({"available": available, "unavailable": unavailable}, ensure_ascii=True))
            return 0 if available else 2
        if args.command == "list":
            print(json.dumps(list_context(project, config["contexts"][names[0]]), ensure_ascii=True))
            return 0
        if args.context == "all":
            raise MemoryAccessError("select one context for this command")
        context = config["contexts"][names[0]]
        root = resolve_root(project, context["root"])
        entry = str(entry_path(args.entry))
        if args.command == "absent":
            # Exclusions win before any filesystem check, so existence of an
            # excluded path is never revealed. Owner approval of the target is
            # the agent's responsibility; the helper cannot verify it.
            if excluded(context, entry_path(entry).parts):
                raise MemoryAccessError("entry is excluded")
            check_absent(root, entry)
            print("absent")
            return 0
        authorization(context, entry)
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
