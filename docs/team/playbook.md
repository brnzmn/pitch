# Product team operations playbook (product-agnostic)

Final v1.0. v0.1 2026-11-27T05:20:12Z; v0.2 2026-11-27T05:57:52Z; v1.0 2026-11-27T06:25:35Z (UTC, from `date -u`). Distilled from the Pitch run; contains no product-specific data.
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
- Goal: the interface states for `<flows>`: empty, loading, error, success and permission-denied. For a CLI or API, the states are its output, error stream, exit codes and messages.
- Deliverable: specs or mockups at `<path>`.
- Evidence: a screenshot of each state in the real surface.

**Engineer (one per lane: `<one lane per independent component of your product>`)**
- Goal: `<interface contract>`.
- Must ship tests for behaviour that matters, a reproducible run command, and a recorded result.
- Labels every claim as implemented, tested or hypothesis.

**Independent QA / verifier**
- Must not have built the unit.
- Runs the repo's checks plus the real user-facing path, and returns PASS, FAIL or UNVERIFIED with commands and outputs.
- For anything whose output comes from a model or heuristic (classifier, OCR, ranking, LLM), runs blind controls: correct input, shuffled input and absent input. Uses paired samples (same content, different condition) and compares raw output against formatted output.

**Simulated users**
- Each persona is a declared assumption (`<persona>`, `<goal>`, `<constraints>`), and every output is tagged `SIMULATED`.
- If no humans can be recruited, say so at kickoff. Name the one person whose judgement counts (often the requester) and give them the smallest possible blind A/B. Never let simulation fill that slot.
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

## 5. Evidence ladder (weakest → strongest)
1. Simulated participants and model scorers: they find broken scripts and easy cases. Two model scorers can disagree, so record both.
2. Public labelled corpora on a preregistered, sealed held-out set.
3. Real-host receipts: the actual downstream system's response, including shuffled and absent controls.
4. Native-surface QA through the normal interface.
5. The intended user's own blind judgement, and their own confirmed labels of what they meant.

Only level 5 answers "is it wanted?". State the highest level reached in every release note.

## 6. Context that a downstream model will trust
- A model that receives added context (cues, metadata, retrieved facts) usually believes it. Test with shuffled context: if replies follow the wrong context as confidently as the right one, a wrong cue is worse than no cue.
- Word context as measurements, not motives. Keep inferred values and user-confirmed values visibly separate.
- Same words can carry different meanings. Only the producer of the input can confirm which. Store confirmations as exact-match labels, never generalized to similar inputs, and never fed into automatic training without an explicit decision.

## 7. Anti-patterns seen
- Planning new infrastructure before checking existing artifacts (Pitch: a capture path was planned while recordings already existed locally).
- Eval designs with no negative controls, which cannot show whether the extra context is actually used.
- Treating an ambiguous real sample's model label as ground truth. If the person who produced it describes it differently, record the label as unknown.
- Reporting development-set scores as generalization. Seal a held-out set before the first run and retest on it.
- Treating "installed" as "active". Verify activation, trust and version on the exact surface the user uses, since different runtimes of one tool can differ.
- Closing a UI bug on the fixer's word. The tester who found it retests it.

- Reporting merge or activation as done when a permission layer blocked it. Record the blocker and the exact remaining step instead.
- Activating on a shared runtime before the owner gives an informed yes. Explain the trust step, then wait.

## 8. Role roster (fill in at kickoff; check at close)

| Role | Builds | Independent sign-off by | Never does |
|---|---|---|---|
| PM | decision log, release go/no-go | the owner's explicit, informed consent for production | grants their own consent |
| UX/UI | flows, states, copy | UI tester + native-surface QA | closes their own bugs |
| Input/integration engineers | capture, platform hooks, alignment | QA lane + real-host receipt | counts installation as activation |
| Interpretation/readout engineers | models or rules that turn signals into meaning | frozen-holdout eval lane | tunes on the holdout |
| Independent QA/eval | preregistered cases, controls, scorers | evaluator review (section 9) | tests what they built |
| Simulated users | script piloting, coverage | labelled SIMULATED | stands in for the owner's judgement |
| Scribe | journal, playbook | reader of the receipts | edits other lanes |

At close, list every lane that is not merged into the main branch, and every claim whose only source is such a lane. Tag those claims as reported.

## 9. Transferable takeaways
1. **Check what already exists first.** It can remove whole workstreams; in this run it removed a capture path.
2. **Add new signal only for tasks that ask for it.** Added context changed nothing in a natural reply. It helped in an explicit, scoped check where abstention was allowed. Design the task so that the signal is needed.
3. **Run shuffled, absent and correct controls on the same input text.** They are the cheapest test of whether a downstream model really uses the signal or simply believes it.
4. **Allow and count abstention.** "Don't know" from a model is better than a confident wrong answer. Report it as its own column.
5. **Review the evaluator.** Look for scoring leaks (hidden facts the scorer can see) and judge inconsistency (identical answers scored differently) before trusting a null or a win.
6. **Treat each of these as its own gate:**
   - installed;
   - trusted or activated;
   - a real end-to-end receipt;
   - the owner's live check;
   - the owner's preference.

   A pass at one gate is not a pass at the next. A live check with no input record is not a pass.
7. **Use the user's own configuration as ground truth** for shortcuts and settings; don't assume platform defaults.
8. **Synthetic evidence finds bugs; human evidence decides value.** If the human test hasn't run, the release note says so in its first lines.

## Sources (primary)
- Pitch run records (worked example): [journal](journal.md), [independent QA](independent-qa.md), [host eval](host-eval.md), [native QA](native-qa.md), [simulations](simulations.md), [research](research.md).
- Anthropic, "How we built our multi-agent research system" (2025).
- Anthropic, "Demystifying evals for AI agents".
- GOV.UK Service Manual, "Using moderated usability testing".
- Hämäläinen, Tavast, Kunnari, "Evaluating Large Language Models in Generating Synthetic HCI Research Data", CHI 2023.
- Google SRE Book, ch. 15 "Postmortem Culture: Learning from Failure".
