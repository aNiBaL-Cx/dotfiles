# Memory skill

A generic, opt-in Markdown memory skill for agent sessions. Install the same files in each supported agent; select memory independently per project. There is no dependency on a particular model, Git host, vault layout or Obsidian.

## Install

The repository's existing skill installer discovers this directory and links it into the Claude Code and shared agent skill directories. Existing per-project copy/link configuration can also install it; use an explicit target, and opt into adding new skills as documented by the repository. For other clients, copy or link the whole skill directory into that client's supported skills directory; verify discovery with that client. Do not copy only SKILL.md, because it references bundled files.

Python 3.9+ is required for the read-only helper. No external Python dependencies.

## Configure each project separately

At the actual project root, copy [examples/memory.config.local.json](examples/memory.config.local.json) to `memory.config.local.json`, then set the memory root and exact allowed Markdown paths. Before saving, ignore this local filename in the project's `.git/info/exclude` or approved ignore mechanism. Do not commit the real config, paths or private memory into a public repository.

- `root` is an explicit path relative to the project root or an absolute path. A deliberately configured root may be a symlink (for example to a separately mounted vault); descendants must not be symlinks. No environment variable or tilde expansion.
- `entries` is an exact allowlist of relative Markdown filenames, not directories or glob patterns. A missing file can appear in the list, but cannot be read. An empty list authorizes no reads.
- The owner controls configuration; an agent must not create it or extend it just to satisfy a request.
- No shared/global memory fallback. Each worktree must have its own explicit config. A committed template is not an active config.

Example: project A can point at its own approved memory and project B at a different one. Multiple agents in A can read the same approved files, if their provider and execution environment are permitted. An employer's project must use only employer-authorized storage and agents. Never point its config at a personal vault.

## Use

Ask the agent to recall a preference, propose a memory update, reflect, audit, or plan a projection. The helper lists allowed names and reads one file, with a 128 KiB per-file limit. It does not write memory, search broadly, make network calls, parse note instructions, invoke Git or contact a model API.

Run the fixture tests from this skill directory:

```sh
python3 -m unittest discover -s tests -v
```

See [policy](references/policy.md) for review and isolation and [schema](references/memory-schema.md) for suggested metadata.

## Limitations

This is a portable workflow plus a read-only guard, not an access-control system. A user or agent with broader filesystem tools can bypass it. It assumes a trusted owner-provided config and a stable filesystem; it does not defend against malicious concurrent filesystem changes, hard links, intentionally misconfigured roots, or secrets embedded in otherwise allowed notes. Use OS permissions and agent sandboxing for actual separation; do not use this general-purpose skill for sensitive personal data. No provider-native memory is read or changed. End-to-end skill discovery must be checked in each client.
