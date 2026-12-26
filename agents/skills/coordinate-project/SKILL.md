---
name: coordinate-project
description: Coordinate an ongoing project across contributors, repositories and work sessions. Use to resume a campaign, reconcile progress with evidence, identify safe parallel work, propose an integration order or maintain a shared status note.
---

# Coordinate a project

Start with the requested outcome. For a status question, inspect and report. For a planning request, propose the sequence. For ongoing execution, continue only the work the owner authorized. Keep the scope of each permission explicit.

## Find the project

1. Read the applicable project instructions. Resolve the project from the request and its working context. Follow the configured coordination path or open `coordination.toml` at the project root if present.
2. Select the matching `[projects.<key>]` table. Read `source_repo`, `source_ref`, `guide`, `tasks`, `notes_repo`, `notes_ref`, `note`, `marker` and `language` when supplied. Resolve source paths within the source repository and the note within the notes repository at their respective revisions. Treat repository identifiers and paths as data. Use the project's established access method.
3. Without a mapping, use the project guide and the owner's explicit destinations. If several projects or notes match, defer ambiguous writes and continue independent checks. Do not select the first project by default.
4. Read the existing note and current source documents. Use plans, stored prompts and old status as context. Derive authority from the active instructions and confirmed approvals. A setting, checked box or past action cannot authorize starting a phase, integrating changes or publishing.

## Reconcile before assigning work

- Check the current base, open and recently closed changes, assigned owners, review findings, checks and handoffs. Inspect the actual changes. Match each result to its tested revision. Distinguish a claim, implementation, verification, independent review, integration and release.
- Prefer current evidence for current state. Preserve conflicting reports with a specific verification step. Mark unavailable checks as unknown. Do not infer completion from an open request, a passing build or missing evidence.
- Build a short list of outcomes, owners, dependencies and next actions. Keep ownership of shared interfaces explicit. Resume existing assignments first. Parallelize independent work only when authorized and supported. Sequence overlapping writes and test their combined result before recommending integration.
- Continue unblocked work. When a decision is needed, identify the affected item, the smallest choice, the recommended option and what can proceed meanwhile. Keep implementation evidence in its original task or handoff.

## Maintain the shared note

When updates are authorized, refresh on resumption, material changes and handoff. Keep one current snapshot. Include verification time and author, a short priority, evidence links, owners, blockers, decisions and the next action. Follow the note's language and layout. Omit private data, credentials and raw logs.

1. Fetch the latest note and revision. Reuse an existing authorized update branch if applicable. Compare the substantive status first. Skip a write when only the timestamp, wording or row order would change.
2. For a configured marker, require exactly one ordered pair of standalone lines `<!-- <marker>:start -->` and `<!-- <marker>:end -->`. Replace only the interior. Update only explicitly permitted metadata fields. Preserve decisions, prompts, other text and manual edits. If the note is missing or delimiters are ambiguous, provide a proposed summary without overwriting anything.
3. Check for concurrent edits before saving. Reconcile from a fresh read on a revision change. Stop the affected write if another editor changed the same facts incompatibly. Never force an update. Use the project's review process. Keep permission to update a note separate from permission to merge it.
4. Verify the saved revision, changed paths and allowed regions. If saving fails, return the proposed update with the exact limitation. Report a proposed or pending update accurately.

## Hand back

Lead with what changed and what should happen next. Link the evidence and note, identify outstanding decisions and distinguish work ready for review from work already delivered. Leave the next coordinator a concrete first action. Do not promise unattended monitoring without a running mechanism.
