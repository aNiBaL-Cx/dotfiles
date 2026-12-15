---
name: six-hats
description: "Six Thinking Hats panel for one decision that has options: go/no-go on a spec, choosing between approaches, build or not. The blue hat (you) frames the decision, runs the white hat, then the other hats in parallel, and writes one recommendation. Use when: six-hats, /six-hats, six hats, run the panel, hats on this spec. Not for code review (use critique / mrv or the project's review skill), debugging or implementation."
metadata:
  short-description: Decision panel with independent hats and one synthesis
---

# Six hats

You are the BLUE HAT. You frame the decision, run the hats and own the synthesis. You do not do a hat's work yourself.

**Announce at start:** "I'm using the six-hats skill."

```text
/six-hats <decision: spec path, ticket id, branch or question> [--hats white,black,...]
```

`--hats` limits the panel. White always runs first, listed or not. Default: white, black, yellow, green, red.

## Gate

The panel takes one decision with options: go or no-go on a spec, a choice between approaches, build or not build.

- Code review: refuse and point to `critique` / `mrv` or the project's review skill.
- Debugging or implementation: refuse and name the skill that does it.
- No decision in the request: ask what the options are. Do not invent them.

## 1. Frame

Before reading the topic in depth:

1. Read the repo's `CLAUDE.md` / `AGENTS.md`, and the ticket index when the topic is a ticket (`notes` skill). Only you and the white hat read the index.
2. Write the **focus question** in one sentence.
3. Write the **options** in neutral words: what each one does, never how the author would build it.
4. Write the **constraints**: appetite (how much time this is worth), what can't change, non-goals. A constraint the sources do not give: ask the user, or write `unknown` and let the white hat report it.
5. State the **decision rules**, applied in this order:
   1. A showstopper outweighs any amount of value.
   2. An option that can be undone beats one that can't.
   3. Harm to a customer (a tenant, in a multi-tenant product) outweighs convenience for engineering.

Every hat gets the focus question, the options and the constraints.

## 2. Run the hats

Levels come from `../references/model-levels.md`: black runs at senior, the other hats at mid. You run on the session's model.

- **Claude:** start the `hat-<colour>` subagents by name. Their files set the model.
- **Other kinds:** start one fresh agent per hat at its level, with the body of `~/.claude/agents/hat-<colour>.md` as its instructions. Never a fork of your own session.

**White first.** Give it the topic, how to find it (paths, branch, diff command), the focus question, the options and the constraints. Wait for it.

**Then the rest in parallel**, started together. Each gets the topic and how to find it, the focus question, the options, the constraints and white's report whole: no cut, no rewording, no fact added by you.

Independence, same rule as the `notes` skill's review agent:

- Black, yellow, green and red read nothing in the ticket's note folder, nor `.handoff/`. Do not paste or paraphrase either into a prompt.
- No hat sees another hat's output, except white's.
- A hat's `For other hats:` line goes to you. Route the point to the hat it names, as a question, in the follow-up round or a rerun. A line that names no hat: ignore it.

**Second opinion for black, optional, only when the user asks:** one more black hat on codex at senior (`../references/model-levels.md`, Main pick, codex senior row), fresh, same inputs. Treat it as a second black report.

**Follow-up, at most one round:** when green's best option conflicts with black's main risk, send only that option to black and ask whether the risk still holds. Then decide.

## 3. Synthesis

Rules:

- Introduce no fact and no risk of your own. If you need one, rerun the hat that missed it.
- In `Must address`, `Worth considering`, `Strongest unresolved tension` and `Open questions`, end every line with the hat it came from, as `(black)`. A line there with no hat is yours: delete it. The other sections are yours to write.
- Drop any point that contradicts white's facts or carries no evidence.
- Keep a green option only when it addresses a black risk or a white unknown. The rest go on one line, `Parked ideas`.
- Apply the decision rules in order. Say which rule decided when they conflict.
- When every hat leans the same way, flag possible anchoring and lower your confidence one step.
- A recommendation no hat saw whole (a green option, or a mix of hats' points): lower your confidence one step, or run it through the panel first.
- Name the strongest unresolved tension. Do not smooth it over.
- Under one screen in your reply. The recorded note follows the vault's style and may run longer. Do not start implementing anything.

Format, in the language of the request:

```markdown
## Focus question
One line.

## Constraints
Appetite, what can't change, non-goals. One line each.

## Recommendation
Go / Go with changes / Rethink / No-go / Need info, and why in 2-3 lines.
Confidence: low / med / high. Anchoring: yes or no.
What would change this recommendation: one line.

## Must address before proceeding
Up to 5, from black's showstoppers and high risks, each with the mitigation chosen (possibly a green option).

## Worth considering
Up to 3 green options or yellow points that change the plan.
Parked ideas: one line.

## Strongest unresolved tension
One or two lines: which hats, about what, and why it stays open.

## Open questions
Up to 5, from white's unknowns and red's reactions, each with who can answer.

## Next moves
Go deeper on one hat, run green's best option through the whole panel, get the answer that blocks the decision, or stop.
```

## 4. Record

Only when the project has a notes vault (`notes/` at the project root). Follow the `notes` skill.

- **On a ticket:** write the synthesis to the sub-note `<ID>/<ID>-six-hats.md`, with an empty `## Outcome` section at the end. Add one line under `Decisions` in the index (the recommendation and the rejected alternative, linking the sub-note) and one line under `Sub-notes`. Hat outputs are not kept.
- **No ticket:** place the note where `notes/README.md` says (`notes` skill, Find or place a note). Say where and why before creating it.
- No write tool in your session (the `coordinator` agent): delegate this step to a subagent, with the synthesis verbatim.
- `## Outcome` is filled when the decision is taken: what was decided and, later, what happened. The vault's close-out process treats it as a `Promote` candidate.
