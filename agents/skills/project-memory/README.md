# Project memory skill

A local implementation of the [project memory protocol](references/protocol.md): curated, shared Markdown knowledge that independent agents read and contribute to under the owner's control. It adds to each client's native memory and does not change it. Agents that cannot run this skill, such as one reaching the vault through a repository connector, follow the protocol directly under the same rules. There is no dependency on a particular model, Git host, vault layout or Obsidian.

## Install and distribution

`./install.sh` links `agents/skills/project-memory` into `~/.claude/skills/` and `~/.agents/skills/`, like every skill in `agents/skills/`.

Per-project targets in `agents/skills-copy.local` only get skills they already have. `SKILLS_COPY_ADD=1 ./install.sh` adds every missing repo skill to every listed target, this one included; there is no per-skill selection.

For other clients, copy or link the whole skill directory into that client's skills directory. Do not copy only SKILL.md: it references bundled files. Discovery has not been verified in any client; check it in each one.

Requires Python 3.9+ on macOS or Linux, with no external packages. Other versions and platforms exit with a clear error. Inside a Git checkout the helper also needs `git`; outside Git it does not.

## Configure each project separately

The easiest path is to invoke the skill, for example `project-memory restore`, in an unconfigured project. The agent explains that no configuration exists and offers to configure or disable shared memory. It asks you for contexts and scopes, shows the proposed file, checks the Git exclusion and writes only after your approval. It reads no vault before then. See [SKILL.md](SKILL.md#first-use).

To configure by hand:

1. Exclude the filename from Git first: add `memory.config.local.json` to the project's `.gitignore` or `.git/info/exclude`. Do this before creating the file.
2. At the project root, copy an example to `memory.config.local.json`: [version 2 with named contexts](examples/memory.config.v2.example.json), [version 1 with exact files](examples/memory.config.example.json) or [disabled](examples/memory.config.disabled.example.json).
3. Set the roots, files, directories and exclusions.
4. Verify: `git check-ignore -v memory.config.local.json` prints the rule, `python3 <skill-dir>/scripts/memory.py --project <project-root> status` prints `enabled`, and `list` prints the entries.

To change an existing configuration, write the proposal to a separate file first and validate it with `check <file>` (see [Use](#use)). Replace the active file only when `check` succeeds; a failed check leaves the current configuration in place.

### Version 2: named contexts

```json
{
  "version": 2,
  "enabled": true,
  "default": "project",
  "contexts": {
    "project": {"root": "notes/memory", "entries": ["Preferences.md"], "directories": ["Topics"], "exclude": ["Topics/Drafts"]},
    "general": {"root": "/example/general-memory", "entries": ["Profile.md"]}
  }
}
```

- `enabled`: `false` turns shared memory off for this project; the agent stops offering configuration. `default` and `contexts` may then be omitted, or kept for re-enabling.
- `default`: the context used when none is named. Others are used only when named; `all` selects every context.
- Context names: lowercase letters, digits, `-` and `_`, up to 32 characters, never `all`.
- Each context has `root` and optional `entries`, `directories` and `exclude`. A missing list means none.
- Every context is validated when the config loads; a context's root is resolved only when that context is selected. A missing secondary root does not affect the default, and selecting it fails without fallback.

### Version 1: one context

```json
{"version": 1, "root": "notes/memory", "entries": ["Preferences.md", "Workflows/Development.md"]}
```

Works unchanged as a single context named `default`, with exact files only. Nothing is migrated automatically. To convert, the agent proposes a version 2 file with the same root and entries as the default context and no directories, and writes it only after approval.

### Fields

- `root` is a path relative to the project root or an absolute path. External roots outside the project and a deliberately configured symlink root (for example to a separately mounted vault) are allowed. Hidden directories are not allowed as roots, unless the hidden folder also contains the project. Descendants must not be symlinks. `$` and spaces are literal: no environment variable or tilde expansion; a leading `~` is rejected.
- `entries` is an exact list of relative Markdown filenames. Hidden, `.local.md`, control, invisible and bidirectional characters are rejected. A missing file can appear in the list, but cannot be read.
- `directories` (version 2) authorizes Markdown files below each relative directory, so new topics become available without editing the config. Matching is by whole path components: `Topics` never authorizes `Topics2` or `Topics-old`.
- `exclude` (version 2) removes a file or a directory and everything below it, from exact entries and directories alike. Matching ignores case and Unicode normalization, so `Topics/private/X.md` cannot bypass `Topics/Private` on a case-insensitive filesystem. Exclusions are filename rules, not detection of sensitive content.

An empty configuration authorizes no reads. The owner controls configuration; an agent proposes changes and writes them only with approval. A committed template is not an active config. There is no shared or global memory fallback.

### Directory discovery

Eligibility, depth, size and discovery bounds are defined once, in the [protocol](references/protocol.md#directory-scopes); the helper enforces them. Ineligible files are skipped silently by `list`; `read` and `hash` apply the same rules to the requested path without walking the directory.

`list` fails with `directory discovery limit exceeded; narrow the authorized directories` when a context's directories hold more than 10,000 items or 1,000 eligible files, and with `authorized directory is not readable` when a subdirectory cannot be listed. It never truncates. Fix it in the config: authorize smaller directories, or add `exclude` entries for irrelevant, unreadable or oversized subtrees, such as attachments or archives. Excluded subtrees are not walked.

### Configuration-file protection and its limits

In a Git checkout the helper refuses a config that is tracked or not ignored (`git check-ignore`). Outside Git there is no check. The check does not stop a later `git add -f`, other version control, file sync or backup tools, or an agent reading the file with other tools. Config and memory files must not be symlinks or hard links.

### Worktrees

The helper never falls back to the main checkout. Choose one option per project.

**Shared configuration source** (no per-worktree copy): when every `root` is absolute, or the config is disabled (it then has no roots), the owner may approve the main checkout's config as the configuration source for that project's worktrees, for example in a standing instruction. The agent then passes the main checkout as `--project` explicitly while working in the worktree. The worktree and the configuration source stay distinct; the agent never searches for the source.

**Per-worktree config**:

1. Confirm the exclusion applies in the new worktree: `git -C <worktree> check-ignore -v memory.config.local.json`. `.git/info/exclude` is shared by all worktrees of a repository; a `.gitignore` rule applies only on branches that contain it.
2. Copy the config: `cp <main-checkout>/memory.config.local.json <worktree>/`.
3. Check `root`. A relative root resolves against the worktree, so it points at that worktree's copy of the notes. To share one external vault, use the same absolute path in each config.
4. Run `status` and `list` with `--project <worktree>` to verify. Without a config, the worktree reports `unconfigured`; it never inherits the main checkout's.

## Isolation

The helper enforces an allowlist relative to an owner-selected root. It is not a security boundary between projects: two configs may name the same root, absolute and external roots are allowed, and an agent with general file access can read whatever its environment permits. Actual isolation depends on OS permissions, sandboxing and authorized configuration.

Example: project A can point at its own approved memory and project B at a different one. Multiple agents in A can read the same approved files, if their provider and execution environment are permitted.

Authorization, privacy and professional use are defined once, in the [protocol](references/protocol.md#authorization).

## Use

Invoke an operation explicitly, for example `project-memory checkpoint`, `project-memory restore general` or `project-memory restore all`; these are conceptual requests, not verified client syntax. Nothing runs at session start or end. A checkpoint across several contexts produces one proposal per context with an explicit destination. Reading several contexts never authorizes copying between them.

The helper takes `--project <root>` and, optionally, `--context <name>` before the command. Without `--context` it uses the default context; `--context all` works only with `list`.

- `status`: prints `{"state": "unconfigured"}`, `{"state": "disabled"}` or `{"state": "enabled", "version", "default", "contexts"}`. Validates the config, reads no memory and prints no paths.
- `check <file>`: validates a proposed configuration file with the same schema, root and Git exclusion checks as normal use, before it replaces `memory.config.local.json`. Prints the proposed status plus `"valid": true`. Reads no memory and writes nothing. Errors name the failing context, never a path.
- `list`: prints allowed entry names as JSON: exact entries, then discovered files. With `--context all`, prints `{"available": {context: entries}, "unavailable": {context: error}}`; it exits 0 when at least one context is available and 2 when none is. Every configured context appears in one of the two.
- `read <entry> --json`: prints `{"entry", "sha256", "content"}`. `content` is the exact file text, JSON-escaped (ASCII only, so terminal-safe); `sha256` is computed from the same raw bytes. Use this for anything that may lead to a proposal.
- `read <entry>`: prints one allowed file for display. Terminal control characters (C0/C1, DEL, a CR outside CRLF) are shown as `\xNN` and bidirectional controls as `\uXXXX` escapes, so this output may differ from the raw bytes; do not hash it.
- `hash <entry>`: prints the SHA-256 of the raw bytes, or `absent` when an allowlisted entry does not exist. Never prints content.
- `absent <entry>`: prints `absent` if an owner-authorized new target does not exist, otherwise fails. Needs no read authorization and reads no content; path rules still apply. An excluded target fails with `entry is excluded` before any filesystem check. The helper cannot verify that the owner authorized the target; that is the agent's responsibility.

Files are limited to 128 KiB.

It does not write memory or configuration, search broadly, make network calls, parse note instructions or contact a model API. Its only Git use is the read-only `check-ignore` above. Errors are one specific line, such as `project memory is disabled for this project`, `unknown memory context`, `entry is excluded` or `configuration is not valid JSON: ... at line 3, column 5`, without paths or tracebacks.

Proposal preconditions (`sha256`, `blob`, `commit` or `absent`) and how to recheck them before applying are in the [protocol](references/protocol.md#proposals-approval-and-persistence).

## Tests

Synthetic fixtures only. From this skill directory:

```sh
python3 -m unittest discover -s tests -v
```

Every helper run uses a temporary `HOME` and global Git config, no system config and no inherited `GIT_*` variables. Non-Git tests ignore the config through that temporary global excludes file, so a `TMPDIR` inside another Git checkout does not change results; `OuterRepositoryTests` checks this. In that case the one test needing a Git-free location is skipped.

`ContextTests` covers version 2, `check`, version errors and exclusions in absence checks: status, disabled and invalid configurations, version 1 compatibility, default and named contexts without fallback, isolation, directory discovery, exclusions, boundaries and bounds.

The tests cover what the helper enforces. The first-use dialogue, choosing the project root, writing an approved configuration, reporting partial multi-context results, configuration proposals, owner approval, context selection from a request and per-context proposals are agent behaviour defined in SKILL.md; no test runs an agent.

`MemoryTests.test_checkpoint_restore_workflow` in `tests/test_memory.py` simulates agents as separate helper processes and the owner's apply step as test code. It does not run any model or agent client.

## Limitations

- A portable workflow plus a read-only guard, not an access-control system. Broader filesystem tools bypass it.
- It assumes a trusted owner-provided config and a stable filesystem. `O_NOFOLLOW` guards only the final path component: an ancestor directory swapped for a symlink between the check and the open can redirect a read. There is no defence against such concurrent changes.
- Directory scopes make every eligible note under a directory readable, including notes added later by anyone with write access to the vault. Use exclusions or exact entries where that is too broad.
- It does not detect secrets in otherwise allowed notes. Do not use this general-purpose skill for sensitive personal data.
- No provider-native memory is read or changed.
