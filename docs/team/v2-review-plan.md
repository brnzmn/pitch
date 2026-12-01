# Pitch v2 · Part two · Review and research plan

The [team charter](v2-team-charter.md) assigns the nine seats and their models. Mira will use this plan to establish where the **current installed Pitch** helps someone dictate to Codex, where it loses useful information, and what remains unknown. Review outputs are evidence and recommendations for a subsequent build decision.

## What the team will follow

```text
Wispr audio → raw and cleaned words → submitted Codex message
                                         ↓
                               match to the recording
                                         ↓
              local measurements + alignment → hook receipt → actual Codex context → reply
                         ↓                                                            ↓
               Mac replay and feedback                                    did it serve the speaker?
```

Sam will record each boundary for the same take. The worker can prepare measurements before Send. Jo will inspect the context Codex actually received as well as the receipt. The two public sites and their Open Pitch link provide a separate entry to the installed Mac library. Everyday dictation can run with the library window closed.

## Order of work

Mira coordinates throughout. Each row has up to three active specialists. The next group receives a written handoff. A checker can work in a later group.

| Pass | Active specialists | Work and handoff |
|---|---|---|
| 1 · Establish the baseline | Sam, Rae, Nadia | Sam records installed versions, configuration, local model identities, and the receiving Codex model. Rae inventories prior results and their source recordings. Nadia defines eligible cases, holdout boundaries, and outcomes before any new results are opened. Deliver a baseline manifest and study protocol. |
| 2 · Research the sound and its meaning | Ivo, Leila, Rae | Ivo reviews acoustic evidence. Leila reviews listener interpretation, speaker intent, and the desired response. Rae checks primary sources, recording conditions, and whether later claims apply to spontaneous dictation. Deliver two briefs keyed to the same cases, with disagreements visible. |
| 3 · Trace the installed product | Sam, Dev, Jo | Sam traces capture, matching, context, UI, and both launchers. Dev profiles cold and warm execution, short and long takes, memory and time to Send. Jo independently reproduces representative successes, misses, and fallbacks from the user’s entry points. Deliver case traces with the first failed or unobserved boundary marked. |
| 4 · Run the blinded reply comparison | Nadia, Jo, Leila | Nadia prepares the conditions and holds the key. Jo verifies the actual model inputs against the protocol. Leila collects neutral, randomized A/B judgments using opaque reply IDs. Baran’s pre-recorded intent stays outside respondent inputs. Deliver locked judgments and raw replies before Nadia reveals the assignments. |
| 5 · Audit and decide | Eli, Jo, Rae | Eli independently recomputes headline results, checks duplicated grades and tests a competing explanation. Jo reproduces any disputed system behavior. Rae traces each headline to its evidence. Mira presents supported findings, failures, open questions, and research priorities for Baran’s next decision. |

## Research owners and independent checks

| Owner | Question and deliverable | Who checks it |
|---|---|---|
| **Mira · Director** | Which findings change a product decision, and how widely do they apply? Produce a ranked decision memo with a reproducer or a stated evidence gap for each consequential claim. | **Eli** challenges the inference behind each headline. **Baran** sets the product priority. |
| **Ivo · Acoustics** | Which sounds can be located reliably in ordinary speech? Compare within-speaker pitch and stress, rhythm, pauses, vocal effort, laughter between words and speech through laughter. Include mic gain, noise, and background voices as alternative explanations. Produce timestamped reference examples with uncertainty. | **Jo** reproduces measurements and checks sampled spans against independent listening annotations. **Rae** verifies what the cited studies measured. |
| **Leila · Pragmatics** | When could the same sound mean admiration, impatience, doubt, quoting someone, or several things together? Document competing readings, the speaker’s own explanation, and the response they wanted. Include cases where the same reply suits both deliveries. | **Baran** confirms his own intended meaning. **Nadia** checks question neutrality, collection order, and separation of reference answers from model inputs. |
| **Rae · Research and records** | Which prior claims rest on acted speech, natural conversation, synthetic demos, or real product use? Maintain a claim-to-source table with speaker population, labels, condition, provenance, and limits. | **Eli** spot-checks original sources and all sources used to justify a headline. |
| **Dev · On-device ML** | Which components run locally, and what do they cost on the target Mac? Compare the 300–400M target with the actual component inventory, peak memory, cold/warm latency, and timeout behavior. Relate published benchmarks to observed dictation lengths. | **Jo** repeats representative measurements on the same installed build and hardware. **Ivo** checks that the measured output corresponds to the claimed acoustic cue. |
| **Sam · Systems** | Where can data change between Wispr, Send, and Codex? Produce a take-by-take map of raw words, cleaned words, submitted text, recording match, cue span, receipt, delivered context, and reply. Cover hook trust, worker availability, replay, feedback, and the browser-to-app handoff. | **Jo** independently traces an ordinary send and a miss, checks which app bundle opens, and distinguishes replay evidence from evidence of delivery on Send. |
| **Nadia · Evaluation** | Does correct delivery context make a fresh reply advance the intended task? Own the protocol, control conditions, answer key, outcome definitions, and paired counts with uncertainty. | **Jo** verifies which payloads actually reached each respondent. **Eli** audits case selection, scorer consistency, and the calculations from raw outputs. |
| **Jo · End-to-end QA** | Can a person reproduce the experience on the actual Mac? Deliver receipts and visible outcomes for the selected cases, including partial failures and controls. | **Eli** independently retraces a reported success and failure from original artifacts. **Rae** checks that each reported result identifies its build, surface, and source. |
| **Eli · Independent review** | Would the conclusion survive rescoring identical replies consistently, retaining misses, and removing private backstory? Deliver a claim-by-claim verdict and the strongest remaining objection. | **Rae** verifies the references. **Mira** checks Eli’s reasoning against the underlying cases and records how each objection changes the decision. |

## Cases, comparisons, and decision rules

**Keep three groups distinct.** Use known examples such as *kids / France* to reproduce prior conclusions. Use controlled same-word pairs such as *review / first* to isolate delivery. Reserve fresh ordinary dictations from separate conversations or sessions for the personal evaluation. Include calm, unremarkable speech, quoted speech, mixed delivery, and longer requests in which a cue applies to only one passage. Record whether each example is original, reconstructed, acted, or synthetic. Leila can use the “sheesh” story to ask a question. Any new performance of it gets its own identity.

**Start the literature review with traceable comparisons.** Ivo and Rae will trace the Buckeye laughter results back to the annotated conversation clips. Nadia and Rae will inspect what the same-word StressTest pairs and the MUStARD sitcom labels can establish. Leila will look for primary studies that collected both speaker intent and listener interpretation on spontaneous speech. Dev will check model cards and on-device benchmarks for the audio lengths and hardware actually tested. Each brief will identify one result that transfers to Pitch, or explain why transfer remains an open question. [Laughter study](../../qa/laughed-words/report.md) · [Earlier meaning benchmark](meaning-eval.md)

**Trace failures as carefully as successes.** Count completed captures, eligible intended sends, matched recordings, unique matched submissions, submissions with cues, and submissions where cues reached Codex. Joined takes can map to one submission. Log a legitimate plain-text fallback, a missed eligible send, an uncertain cue, a timeout, and a wrong-recording attachment separately. Test edited text, file mentions, joined takes, no cue, and retries. The current matcher requires the entire submitted text to match. For an identical typed copy of one fresh, unclaimed take, record the documented ambiguity. The November usage check’s unexplained verbatim miss is a case to investigate. Its cause is still open. [Matching contract](../integration.md)

**Protect the comparison.** Collect intended meaning and desired response before revealing Pitch’s prediction or the candidate replies. Mark earlier retrospective accounts as such. Independent audio annotators receive no model predictions or intent labels. Use identical prior dialogue, submitted words, and receiver settings across fresh sessions. Compare transcript only, transcript plus the correct take’s cues, and, for compatible same-word pairs, transcript plus the other take’s cues. Check that donor words, invalid time anchors, the live hook, or saved speaker labels cannot reveal the condition or contaminate the control. Keep the condition key hidden from listeners and reply judges until scoring is locked. [Prior dialogue study](dialogue-qa.md)

**Score four questions separately.** Did the signal occur at the claimed place? Did the right context arrive? Did the reply advance the speaker’s stated task? Which reply did the speaker prefer? Report event hits, misses, false alarms, and word or passage alignment for the first question. For the last two, report the correct-cue and text-only outcomes for the same turns, both sides of each controlled pair, and preference wins, losses, ties, and neither. Show all eligible sends and the subset that received useful cues. Retain the actual plain-text reply for a fallback. Mark an unavailable observation as missing. Nadia will set the minimum useful improvement, precision needed, and case-count rationale before opening held-out results. Smaller samples can support individual case findings while broader claims stay open.

**What Baran will receive.** A one-page summary, a small set of inspectable examples showing where the chain held or broke, and a decision beside each major claim: supported for this use, contradicted by the evidence, or still uncertain. A correct cue followed by an unhelpful reply earns separate acoustic and conversational verdicts. A disagreement that survives independent checking stays visible in the decision memo.
