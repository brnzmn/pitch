# Product team operations playbook (product-agnostic)

Draft v0.1, 2026-11-27T05:20:12Z (UTC, from `date -u`). Distilled from the Pitch run; contains no product-specific data.
Fill `<…>` fields per product. Sources listed at the end.

## 1. Run order
1. **Frame.** One-line target: product, user, done-state, deploy surface, deadline.
2. **Research before staffing.** Read primary sources on agent orchestration, evals, usability testing, synthetic-user limits and blameless postmortems. Record what each source changes in the plan.
3. **Independent plan review.** A reviewer outside the planning lane critiques the eval design. The PM adopts or rejects each point in the journal.
4. **Check assumptions against artifacts.** Before building, check every "we need to build X" against what already exists on disk or in the platform. Record retired hypotheses with the evidence that retired them.
5. **Staff roles.** One worktree and branch per lane. The scribe records the lane map from `git worktree list`.
6. **Build → verify → feedback → retest** loop (section 3).
7. **Truthful release** (section 4), then a postmortem.

## 2. Role briefs (fill in)

Every brief contains: **Goal · Scope (in/out) · Inputs · Deliverable + path · Evidence required · Verifier · Deadline · Escalation.**

**PM**
- Goal: `<outcome the user gets>`.
- Owns the decision log, priority calls and release go/no-go.
- Must name an owner and a verifier for every work item, and adopt or reject review findings in writing.
- Out of scope: implementing, and verifying their own calls.

**UX researcher**
- Goal: tasks and success criteria a real user can attempt, written as `<task>`, `<success signal>`, `<failure signal>`.
- Method: moderated sessions with think-aloud, neutral prompts and no leading questions.
- Simulated users are allowed only for piloting scripts and widening coverage. They must be labelled simulated and never reported as user evidence.

**UI designer**
- Goal: the interface states for `<flows>`: empty, loading, error, success and permission-denied.
- Deliverable: specs or mockups at `<path>`.
- Evidence: a screenshot of each state in the real surface.

**Engineer (one per lane: `<capture | integration | alignment | …>`)**
- Goal: `<interface contract>`.
- Must ship tests for behaviour that matters, a reproducible run command, and a recorded result.
- Labels every claim as implemented, tested or hypothesis.

**Independent QA / verifier**
- Must not have built the unit.
- Runs the repo's checks plus the real user-facing path, and returns PASS, FAIL or UNVERIFIED with commands and outputs.
- For model or ML quality, runs blind controls: correct input, shuffled input and absent input. Uses paired samples (same content, different condition) and compares raw output against formatted output.

**Simulated users**
- Each persona is a declared assumption (`<persona>`, `<goal>`, `<constraints>`), and every output is tagged `SIMULATED`.
- Use them to find script bugs and obvious failures. LLM-generated data can look plausible while missing real variance (Hämäläinen et al., CHI 2023).
- They never count toward a release claim of user validation.

**Scribe**
- Owns the journal and playbook only. Stamps every entry with `date -u` run just before writing.
- Separates observed from reported, and implementations, tests and hypotheses from one another.
- Records no private content or ids. Never edits other lanes.

## 3. Follow-through loop (per work item)

| Field | Content |
|---|---|
| Item | `<what>` |
| Owner | one named lane |
| Evidence | command + output, artifact path, or screenshot |
| Verifier | a different lane from the owner |
| Verdict | PASS / FAIL / UNVERIFIED + timestamp |
| Feedback | findings returned to owner |
| Retest | same verifier, same check, new verdict |

An item is done only when the verifier's verdict is PASS on the current commit. "Reported done" stays reported until the verifier confirms it.

Preregister before measuring: cases, rubric, held-out cohorts and runner are committed before any model call or run, so results cannot reshape the test.

## 4. Truthful release
- The release note lists each capability as **verified** (with its check), **implemented-unverified**, or **not built**.
- It states which evidence came from real users and which from simulated ones; if no humans were tested, it says so.
- Known failures and limits come first, not in a footnote.
- After release, write a blameless postmortem covering timeline, impact, root causes, what went well, and action items with owners. It covers process misses as well as outages.

## 5. Anti-patterns seen
- Planning new infrastructure before checking existing artifacts (Pitch: a capture path was planned while recordings already existed locally).
- Eval designs with no negative controls, which cannot show whether the extra context is actually used.
- Treating an ambiguous real sample's model label as ground truth. If the person who produced it describes it differently, record the label as unknown.
- Reporting development-set scores as generalization. Seal a held-out set before the first run and retest on it.
- Treating "installed" as "active". Verify activation, trust and version on the exact surface the user uses, since different runtimes of one tool can differ.
- Closing a UI bug on the fixer's word. The tester who found it retests it.

## Sources (primary)
- Anthropic, "How we built our multi-agent research system" (2025).
- Anthropic, "Demystifying evals for AI agents".
- GOV.UK Service Manual, "Using moderated usability testing".
- Hämäläinen, Tavast, Kunnari, "Evaluating Large Language Models in Generating Synthetic HCI Research Data", CHI 2023.
- Google SRE Book, ch. 15 "Postmortem Culture: Learning from Failure".
