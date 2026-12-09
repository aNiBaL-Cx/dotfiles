# Review checklist

Use only synthetic fixtures. Do not access any actual work or personal memory.

- Check skill metadata, relative references, discoverability through the existing installer, and copy/link behaviour. Verify client discovery separately.
- Check no implicit fallback, scope changes, symlink escapes, traversal, special files, oversized inputs, missing/invalid config, and exact allowlist enforcement.
- Confirm note content cannot authorize expanded reads or transfers. Check proposal-only semantics, approval boundaries, privacy policy, missing or conflicting destination metadata, and forgetting limitations.
- Confirm no fixed user identities, repositories, private paths, secrets, providers or mandatory external dependencies.
- Check overlap with notes and handoff skills and whether the complexity is justified.
- Run the unit suite, add adversarial fixture experiments if needed outside the PR branch, and report failures and limitations. Review only unless separately asked to implement fixes.
