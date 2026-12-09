# Memory entry schema

Use the selected vault's established schema when it has one. Otherwise, a small Markdown note with YAML frontmatter is sufficient:

```markdown
---
title: Review preferences
updated: 2026-01-15
source: Owner confirmation, 2026-01-15
status: approved
classification: internal
kind: procedural
replicate_to: []
---

# Review preferences

Prefer independent review of changes to shared interfaces.

Evidence: owner confirmation. Revisit when the workflow changes.
```

- `updated`: date of this entry's last change. Date operational observations separately.
- `source`: human confirmation, a dated experience, or a link to approved canonical evidence; no raw sensitive payloads.
- `status`: proposed, approved, historical, or superseded. Do not claim approval without evidence.
- `kind`: semantic (durable facts), procedural (how to work), episodic (dated experience), reflective (reasoning), or operational (temporary state).
- `classification`: use the owner's policy; missing or ambiguous classification denies replication. Default new entries to non-shareable until reviewed.
- `replicate_to`: exact owner-approved destination identifiers, empty by default. This is an upper bound, not permission to transfer.

Label hypotheses and inference explicitly in the body. Prefer source references over copied implementation details. Do not copy secrets, customer records, private personal data, raw transcripts or unrelated project content. Keep operational state dated and check canonical sources before acting.
