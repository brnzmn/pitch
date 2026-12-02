# Pitch

Pitch lets a Codex reply take account of how you said something in Wispr Flow. It uses the recording Flow already made on your Mac. Keep using the same dictation shortcut.

Try the audio demo or launch the installed Mac app at [pitch.prtkl.co](https://pitch.prtkl.co/) or [pitch.prtkl.ai](https://pitch.prtkl.ai/).

**Pitch v2 Preview** is installed alongside Pitch on Baran’s Mac. Use **Open v2 on Mac** on the landing page or open it from Spotlight. Select a Wispr recording and use **Copy prompt** to take the short delivery note into a chat. **Open waveform** plays the exact passage. Anyone can listen to the “sheesh” clip and compare the two replies in a browser. Everyday Codex chats use the 0.3.1 hook during the blind comparison. [Try the comparison](https://pitch.prtkl.co/#v2) · [Build, results and trial](docs/team/2026-12-02-pitch-v2.md)

## Use it

1. Focus the **Codex** message box. On Baran’s Mac, hold **left Control + left Command**, speak, release both keys and send the pasted text within 90 seconds of finishing. This is the configured Wispr push-to-talk shortcut. The Codex microphone button uses a separate dictation path. You can join consecutive Wispr dictations. If you edit the words, or two recordings could match, Pitch leaves the chat alone.
2. Open **Pitch** from your Applications folder to inspect a take. Select a dictation to see whether Pitch matched it on Send and whether the submission included voice notes. Choose **Open waveform** to listen to a detected passage. **Copy prompt** puts the transcript and its visible voice notes on your clipboard.
3. If a reading misses the point, **What I meant** records your own interpretation for that passage or for the whole take. The label applies when you revisit that recording. You can change or remove it. The app never submits a message for you.

A laugh after “sheesh” can change how to take the following compliment. A laugh alone leaves several readings open. The receiving assistant gets the location of a cue and the dialogue it already has. Your own explanation takes precedence.

## What runs on the Mac

```text
Wispr Flow audio + pasted text ──► matching take in local history
                                          │
                                local acoustic analysis
                                word times and contours
                                optional speaker labels
                                     │           │
                               Codex hook     Pitch.app
                               on Send        replay / copy
```

The hook passes cue types, positions and bounded model estimates to the Codex chat. Audio processing uses local models. The files underpinning the original recordings stay in Wispr history. An exported waveform HTML contains its selected audio and transcript and opens offline.

The English word aligner has 315 million parameters. A separate 90-million-parameter detector looks for laughter; a 14.2 MB quantized voice reader estimates delivery on short sections. Accuracy depends on which sound you are asking about. A laugh between words and a word said *through* a laugh are different tests.

## Rebuild the preview on this Mac

```sh
python3 "/Users/baranozmen/Documents/ChatGPT/pitch/mac/install.py" --preview
```

The preview includes its own analysis code and uses the existing local model installations. Its app state is separate from the everyday Pitch installation.

## Install this checkout as the everyday version

This command replaces the everyday app, worker and plugin with the revision in this checkout. Running it during the comparison would switch the everyday version to v2.

```sh
bash "/Users/baranozmen/Documents/ChatGPT/pitch/scripts/install.sh"
```

This installs the local application, pinned models, a background worker and the Pitch plugin for the desktop-bundled Codex runtime. The first install downloads model weights. Codex shows the named **Checking dictated delivery** command under **UserPromptSubmit** in the hooks screen. It can be disabled there. The regular dictation and the standalone replay app work when the hook is disabled.

## Publish the demo

The public demo lives in `landing/` and runs on the `brnzmn/pitch-landing` Vercel project. After verifying a new staging build, use `vercel alias set` with `--scope brnzmn` to point `pitch-landing-brnzmn.vercel.app`, `pitch.prtkl.co`, and `pitch.prtkl.ai` at that deployment. Check both custom domains over HTTPS after moving the aliases.

## Evidence and team

- [Acoustic tests](docs/team/independent-qa.md) include ordinary/shouted pairs and gain-only controls. [Laughed speech](qa/laughed-words/report.md) compares laughter during and between words against transcripts annotated by listeners.
- [Real Codex replies](docs/team/host-eval.md) include correctly placed and deliberately misplaced laughter, as well as transcripts with no cue.
- [Acting on deliberate stress](qa/focus-workflow/report.md) tested unseen recordings where a collaborator had asked which word to check. [Ordinary dialogue](docs/team/dialogue-qa.md) tested how the assistant responded without being prompted to explain the delivery.
- [The broader voice benchmark](docs/team/meaning-eval.md) records 400 blinded receiving-model decisions on contrastive stress and sitcom sarcasm. [Installed hook receipts](qa/host/evidence/installed-031.json) show what the real desktop runtime received in three controlled sends.
- [Native app acceptance](docs/team/native-qa.md) and [simulated sessions](docs/team/simulations.md) cover different parts of the user experience.
- [Product and team research](docs/team/research.md), [the run journal](docs/team/journal.md) and [the reusable team playbook](docs/team/playbook.md) record who owned a decision, who tested it, and what the team changed after a failure.
