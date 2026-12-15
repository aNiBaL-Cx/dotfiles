---
name: dev-team
description: >
  Use when the user says dev-team, /dev-team, cheap-dev-team, /cheap-dev-team, "use the herdr panes", or asks
  to delegate a task across Herdr worker agents in the current workspace, open or not, at a cheap, standard or
  premium profile. Requires HERDR_ENV=1. One task split across role panes; for a list of tasks use multi-task
  (parallel, unmerged) or pingpong (sequential, merged).
metadata:
  short-description: Delegate to Herdr worker panes at a cost profile
---

# Dev team

```
/dev-team [cheap|standard|premium] <task>
```

Profile default `standard`. `cheap-dev-team` means `cheap`.

Coordinator stays in the current pane and keeps its context small. Workers are agents in sibling panes: reuse the ones already running, start the ones the task needs. Do not open workspaces or internal subagents, and do not change a running worker's model. The profile only sets the level of panes you start.

**REQUIRED BACKGROUND:** `herdr --skill`. Read it if not already in context. It defines `HERDR_ENV`, agent states, prompt gating, and safety rules. This skill does not repeat them.

## Find or create the panes

```bash
test "${HERDR_ENV:-}" = 1 || { echo "not inside Herdr"; exit 1; }
herdr pane list --workspace "$HERDR_WORKSPACE_ID"
herdr agent list
```

A worker is a pane whose `label` equals a role, or a role plus `-N` (`ui`, `dev-2`). Fall back to the agent name. Skip `$HERDR_PANE_ID`. Agent name must equal the label: an adopted pane whose agent carries an auto name (`opus2`, from the pane-name hook) gets `herdr agent rename <pane_id> <label>` first. From then on target workers by name, never by sidebar position.

| Label    | Default ownership                                                                                            |
| -------- | ------------------------------------------------------------------------------------------------------------ |
| `ui`     | Stylesheets, visible copy, static assets                                                                     |
| `dev`    | Behavior, data wiring, small pure helpers                                                                    |
| `test`   | Test files                                                                                                   |
| `review` | None. Read-only notes on the current diff, when the coordinator asks for a second opinion before integrating |
| `po`     | The task note's `Scope` and `Acceptance criteria` sections only. Read-only on code                           |

A `-N` suffix shares the parent role. No sixth role unless the user names it.

Defaults are a starting point. The prompt names the exact files each pane owns. A component file that mixes markup and behavior goes to one pane. Leave `blocked` or `working` panes alone; a blocked approval is the user's.

Start only the roles this task needs. Missing role: take a free shell pane, or split one from the coordinator; same kind as the coordinator, model by role below.

```bash
herdr agent get "$HERDR_PANE_ID"                      # coordinator kind
herdr pane split --current --direction right --cwd "$PWD" --no-focus   # down when the pane is tall; id in .result.pane.pane_id
herdr pane rename <pane_id> dev
herdr agent start dev --kind <kind> --pane <pane_id> -- <model-args>   # agent name = label
```

Level by role and profile:

| Role         | cheap                 | standard                                                   | premium |
| ------------ | --------------------- | ---------------------------------------------------------- | ------- |
| `ui`, `test` | junior                | junior; mid for complex layout, integration or concurrency | mid     |
| `dev`        | junior; mid for state | mid; junior for a mechanical edit; senior for state        | senior  |
| `review`     | mid                   | senior                                                     | staff   |
| `po`         | mid                   | mid                                                        | senior  |

"State" means the task touches state, concurrency, or data contracts. Staff starts only under `premium` or when the user names it.

Args after `--` for each level, the rules, and the alternatives: `../references/model-levels.md`. Read it before starting a pane.

Agent name = label; names are unique among live agents, so a second `dev` is `dev-2`. Leave started panes open for the next task; close them only when the user asks.

## One task at a time

Task note: the file the user points at, or the repo's task folder (`docs/tasks/` in repos that have one). Read it, the acceptance criteria, and `git status`. Preserve unrelated dirty files.

### Shape first, when criteria are missing

The task note has no acceptance criteria, they are ambiguous, or the user asks for a PO: prompt `po` before any other pane starts. It decides what is built; it writes nothing but the note's `Scope` and `Acceptance criteria` sections. When the project defines its own PO skill or agent, its prompt says to follow that one for research and format.

```text
Objective: write the scope and acceptance criteria for this task.
Context: task note path. The user's request, verbatim.
Ownership: the task note's Scope and Acceptance criteria sections. Code is read-only.
Out of bounds: architecture, file layout, contracts, trackers (Linear, Jira, GitHub). Draft only; publish nothing.
Format: in scope, out of scope, then one scenario per criterion with how to verify it. Open questions listed, never guessed.
Stop: do not implement, commit, or start another task.
Delivery: the sections written, open questions.
```

**Gate:** show the user the criteria and open questions, and wait. Optional, on the user's request: run the `six-hats` skill on the drafted criteria first and show its recommendation with them. Workers that implement against criteria nobody approved validate against the PO's guess. Start `ui`, `dev` or `test` only after the user approves; record the approval in the note. Criteria already in the note when the task arrived count as approved. No user to wait for (invoked inside `pingpong` or another unattended loop): do not start `po`; stop with `blocked: no approved acceptance criteria` and let the loop report it.

### Build

The approved note owns scope. Coordinator decides architecture, contracts, and file ownership. One writer per file. Parallel prompts only when file sets do not overlap. Record a decision in the task note before any pane implements on top of it. A test that needs a production export: coordinator assigns that edit to the production owner, or transfers the file to `test` after the owner reports done.

Write each prompt to a temp file outside the repo, then send its contents inline:

```bash
herdr agent prompt dev "$(cat /abs/tmp/prompt-dev.md)" --wait --timeout 900000
```

`--wait` already gates on observed `working` and returns on the first settled `idle`, `done`, or `blocked`. Check the returned state. On `blocked`, stop and tell the user. On `agent_prompt_stalled` or `timeout`, run `herdr agent get` and `herdr agent read --source recent-unwrapped` before resending.

Prompt shape:

```text
Objective:
Context: task note path and the decided contract. No chat history.
Ownership: files you may edit.
Out of bounds: files and behaviors to leave alone. Scope comes from the approved task note; architecture and contract choices are the coordinator's. On an unresolved one, pause that part and report evidence.
Acceptance: command you must run.
Stop: do not commit, push, or start another task.
Delivery: changed files, checks with results, unresolved issues. Keep your context until the coordinator confirms integration.
```

## Integrate

Review the diff yourself. Fix a small integration bug in place when explaining it costs more than the edit. Run the repo test and build once on the integrated tree. Write the real result in the task note.

When `po` shaped the task, send it the integrated result for an acceptance pass: per criterion, met or not, with the evidence it read. Read-only; it reports, the coordinator fixes or reports to the user.

Commit only when the user asked. Stage only this task's files. Commit on the branch the user named. Push only when asked.

When the user says they will review the UI, skip visual verification and say so in the report.

After integration, or when the task is explicitly stopped: copy delivery reports and open issues into the task note, then send each worker that ran its kind's compact command (`../references/model-levels.md`, kind from `herdr agent list`) and nothing else: `herdr agent prompt <role> "<compact>" --wait --timeout 120000`. Compact keeps a summary for the next task; use the clear command only when the user asks for a cold start.

## Report

Which pane did which task, commits, checks run, what still needs the user. No worker transcripts.
