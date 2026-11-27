# How to run the Pitch team

## Decision before staffing

Put one product lead in charge of the ordinary user journey. Give separate specialists the acoustic detector, word timing, host integration and inspection UI. Give evidence collection and release testing to people outside those implementation assignments. A scribe follows the decisions from kickoff through retest. The user sets creative direction and defines what a useful response sounds like.

The work splits naturally at a WAV file, timed observations, a submitted message and the answer the assistant gives. Those boundaries let people work independently and expose failures a single end-to-end demo can hide. Anthropic's research team found parallel work most useful when the lead could give independently scoped assignments and integrate their results. [Multi-agent research system](https://www.anthropic.com/research/multi-agent-research-system)

## What would change the product decision?

| Question | Test | Who calls it |
| --- | --- | --- |
| Can we keep the current gesture? | Dictate through Flow, look for the original waveform and its corresponding final text, then observe what Codex receives. | Integration engineer, independently replayed by QA |
| Is the cue audible? | Compare shouted and ordinary recordings with the same words. Include amplified neutral speech, silence and laughter. Reserve material before tuning. | Speech QA |
| Can someone tell exactly where a cue applied? | Start with a long utterance, find and listen to one cue, compare the plain and enriched versions, then switch files. Exercise the interface in a browser. | UX researcher and UI tester |
| Does the cue improve the answer? | Hold transcript and conversation constant. Compare real, absent and shuffled cues. Blind the grader to condition; reward preserving the actual task and penalize incorrect readings. | Simulation facilitator and independent grader |
| Can another team repeat the process? | Give someone outside the build the playbook, artifacts and an unfamiliar project brief. Observe omissions. | Scribe, audited by lead |

Use both the model answer and its trace as evidence. A correct answer can come from guessing. Retain negative controls and include failures in the report. [Agent evaluations](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)

Give test participants a goal and watch their actions. Simulations can uncover friction and support rehearsal. Their preferences do not establish how Baran or another person experienced Pitch. [GOV.UK moderated usability testing](https://www.gov.uk/service-manual/user-research/using-moderated-usability-testing) · [CHI study of synthetic HCI participants](https://doi.org/10.1145/3544548.3580688)

Record the discovery that changed the decision, the supporting artifact, and the person responsible for the next action. Revisit it after the fix. [Google SRE postmortems](https://sre.google/sre-book/postmortem-culture/)

## Technical choices

Wispr documents local retention of dictations and an audio extraction feature. On this Mac its History table contains WAV bytes and identifies the receiving application. Use a read-only adapter, verify the schema, and abstain when the submitted prompt cannot be bound to a recording. This is an internal Flow storage format and can change. Codex's UserPromptSubmit hook can supply observations on the corresponding turn. Desktop dictation inside Codex itself still needs an independently verified audio interface before it can be offered as an input. [Wispr history](https://docs.wisprflow.ai/articles/4283510616-Auto-Cleanup%3A-control-how-much-Flow-edits-your-dictation) · [Codex hooks](https://developers.openai.com/codex/hooks)

Measure vocal effort, pitch contour, timing and laughter as local events. Apple ships a sound-event classifier. Its parameter count is unpublished. A separate English CTC model can anchor events to the words that survived Flow cleanup. Verify the alignment on short and long recordings and retain time-only evidence when matching is ambiguous. The receiving model already knows the conversation. Describing laughter on a phrase gives it better evidence than asserting the speaker's intent. [Apple Sound Analysis](https://developer.apple.com/documentation/soundanalysis) · [Shouted speech study](https://www.isca-archive.org/interspeech_2013/raitio13_interspeech.pdf) · [English CTC model card](https://huggingface.co/facebook/wav2vec2-large-960h-lv60-self)

## Independent design review

Before implementation results arrived, the second reviewer identified a confound. A longer prompt might change an answer even if the vocal information is wrong. The product lead added the shuffled-cue condition, protected same-text pairs, and kept word-alignment accuracy separate from answer quality. The live dictation lookup also uncovered that one submitted message may combine several Flow bursts. Integration now has an explicit multi-burst assignment.

A direct comparator emerged during the build. Pipecat's Voice Reader already sends tone and laughter readings to an LLM. Its tiny quantized variant is 14.2 MB. The publisher reports that short turns and quiet laughs remain difficult. Pitch's test is whether preserving delivery at the right words works inside everyday Wispr dictation, and whether that changes the answer. Whole-turn classification alone cannot establish either result. [Pipecat Voice Reader model card](https://huggingface.co/pipecat-ai/voice-reader)
