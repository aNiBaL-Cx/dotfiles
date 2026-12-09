# Project memory skill

A local implementation of the [project memory protocol](references/protocol.md): curated, shared Markdown knowledge that independent agents read and contribute to under the owner's control. It adds to each client's native memory and does not change it. Agents that cannot run this skill, such as one reaching the vault through a repository connector, follow the protocol directly under the same rules. There is no dependency on a particular model, Git host, vault layout or Obsidian.

## Install and distribution

`./install.sh` links `agents/skills/project-memory` into `~/.claude/skills/` and `~/.agents/skills/`, like every skill in `agents/skills/`.

Per-project targets in `agents/skills-copy.local` only get skills they already have. `SKILLS_COPY_ADD=1 ./install.sh` adds every missing repo skill to every listed target, this one included; there is no per-skill selection.

For other clients, copy or link the whole skill directory into that client's skills directory. Do not copy only SKILL.md: it references bundled files. Discovery has not been verified in any client; check it in each one.

Requires Python 3.9+ on macOS or Linux, with no external packages. Other versions and platforms exit with a clear error. Inside a Git checkout the helper also needs `git`; outside Git it does not.

## Configure each project separately

1. Exclude the filename from Git first: add `memory.config.local.json` to the project's `.gitignore` or `.git/info/exclude`. Do this before creating the file.
2. At the project root, copy [examples/memory.config.example.json](examples/memory.config.example.json) to `memory.config.local.json`.
3. Set `root` and the exact allowed Markdown `entries`.
4. Verify: `git check-ignore -v memory.config.local.json` prints the rule, and `python3 <skill-dir>/scripts/memory.py --project <project-root> list` prints the entries.

Fields:

- `root` is a path relative to the project root or an absolute path. External roots outside the project and a deliberately configured symlink root (for example to a separately mounted vault) are allowed. Hidden directories are not allowed as roots, unless the hidden folder also contains the project. Descendants must not be symlinks. `$` and spaces are literal: no environment variable or tilde expansion; a leading `~` is rejected.
- `entries` is an exact allowlist of relative Markdown filenames, not directories or glob patterns. Hidden, `.local.md`, control, invisible and bidirectional characters are rejected. A missing file can appear in the list, but cannot be read. An empty list authorizes no reads.

Exact allowlists suit a small collection of curated notes, such as a few dozen. For hundreds of memories, consolidate them into fewer notes; there are no globs, recursive discovery or indexing.

The owner controls configuration; an agent must not create it or extend it just to satisfy a request. A committed template is not an active config. There is no shared or global memory fallback.

### Configuration-file protection and its limits

In a Git checkout the helper refuses a config that is tracked or not ignored (`git check-ignore`). Outside Git there is no check. The check does not stop a later `git add -f`, other version control, file sync or backup tools, or an agent reading the file with other tools. Config and memory files must not be symlinks or hard links.

### Worktrees

The helper never falls back to the main checkout. Choose one option per project.

**Shared configuration source** (no per-worktree copy): when `root` is absolute, the owner may approve the main checkout's config as the configuration source for that project's worktrees, for example in a standing instruction. The agent then passes the main checkout as `--project` explicitly while working in the worktree. The worktree and the configuration source stay distinct; the agent never searches for the source.

**Per-worktree config**:

1. Confirm the exclusion applies in the new worktree: `git -C <worktree> check-ignore -v memory.config.local.json`. `.git/info/exclude` is shared by all worktrees of a repository; a `.gitignore` rule applies only on branches that contain it.
2. Copy the config: `cp <main-checkout>/memory.config.local.json <worktree>/`.
3. Check `root`. A relative root resolves against the worktree, so it points at that worktree's copy of the notes. To share one external vault, use the same absolute path in each config.
4. Run `list` with `--project <worktree>` to verify.

## Isolation

The helper enforces an allowlist relative to an owner-selected root. It is not a security boundary between projects: two configs may name the same root, absolute and external roots are allowed, and an agent with general file access can read whatever its environment permits. Actual isolation depends on OS permissions, sandboxing and authorized configuration.

Example: project A can point at its own approved memory and project B at a different one. Multiple agents in A can read the same approved files, if their provider and execution environment are permitted.

Authorization, privacy and professional use are defined once, in the [protocol](references/protocol.md#authorization).

## Use

Invoke an operation explicitly, for example `project-memory checkpoint` or `project-memory restore`; these are conceptual requests, not verified client syntax. Nothing runs at session start or end. The helper:

- `list`: prints allowed entry names as JSON.
- `read <entry> --json`: prints `{"entry", "sha256", "content"}`. `content` is the exact file text, JSON-escaped (ASCII only, so terminal-safe); `sha256` is computed from the same raw bytes. Use this for anything that may lead to a proposal.
- `read <entry>`: prints one allowed file for display. Terminal control characters (C0/C1, DEL, a CR outside CRLF) are shown as `\xNN` and bidirectional controls as `\uXXXX` escapes, so this output may differ from the raw bytes; do not hash it.
- `hash <entry>`: prints the SHA-256 of the raw bytes, or `absent` when an allowlisted entry does not exist. Never prints content.
- `absent <entry>`: prints `absent` if an owner-authorized new target does not exist, otherwise fails. Needs no allowlist entry and reads no content; path rules still apply.

Files are limited to 128 KiB.

It does not write memory, search broadly, make network calls, parse note instructions or contact a model API. Its only Git use is the read-only `check-ignore` above. Errors are one specific line, such as `no memory.config.local.json in the project root` or `configuration is not valid JSON: ... at line 3, column 5`, without paths or tracebacks.

Proposal preconditions (`sha256`, `blob`, `commit` or `absent`) and how to recheck them before applying are in the [protocol](references/protocol.md#proposals-approval-and-persistence).

## Tests

Synthetic fixtures only. From this skill directory:

```sh
python3 -m unittest discover -s tests -v
```

Every helper run uses a temporary `HOME` and global Git config, no system config and no inherited `GIT_*` variables. Non-Git tests ignore the config through that temporary global excludes file, so a `TMPDIR` inside another Git checkout does not change results; `OuterRepositoryTests` checks this. In that case the one test needing a Git-free location is skipped.

`MemoryTests.test_checkpoint_restore_workflow` in `tests/test_memory.py` simulates agents as separate helper processes and the owner's apply step as test code. It does not run any model or agent client.

## Limitations

- A portable workflow plus a read-only guard, not an access-control system. Broader filesystem tools bypass it.
- It assumes a trusted owner-provided config and a stable filesystem. `O_NOFOLLOW` guards only the final path component: an ancestor directory swapped for a symlink between the check and the open can redirect a read. There is no defence against such concurrent changes.
- It does not detect secrets in otherwise allowed notes. Do not use this general-purpose skill for sensitive personal data.
- No provider-native memory is read or changed.
