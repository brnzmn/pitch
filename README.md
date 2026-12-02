# Pitch v2 Preview

Pitch adds a short delivery note when it can locate a change in how you said a word or passage. In the demo, Baran uses “fuck” three ways in one dictation. He praises someone, quotes an insult, and gives an example of sexual desire. Play the excerpts to hear what the word is doing in each sentence. [Listen to the three clips](https://pitch.prtkl.co/) · [Download the repository ZIP](https://pitch.prtkl.co/downloads/pitch-source.zip)

The [Mac app](mac/), [Swift audio analyzer](Sources/PitchAnalyze.swift), and [Codex plugin](plugin/) are in this repository. The plugin matches a submitted dictation to the recording in Wispr Flow and supplies any delivery note for that passage.

## Build and open the Mac preview

Download the ZIP and double-click it in Finder. The extracted folder is named `pitch-v2`. The ZIP contains the source for the Mac app, Codex plugin, models’ setup scripts, tests, and website. The large model weights download during setup.

You need macOS 14 or later, Python 3, Apple's Command Line Tools for Xcode, and `uv`. To review your own dictations, enable local history and audio retention in Wispr Flow and dictate into Codex using your usual Flow shortcut. [Get uv](https://docs.astral.sh/uv/getting-started/installation/) · [Wispr Flow history settings](https://docs.wisprflow.ai/articles/4465314211-Delete-transcripts-and-history-in-Wispr-Flow)

If you do not have the Apple developer tools, run `xcode-select --install` and finish the installer. With the extracted folder in Downloads, run this in Terminal. If you already have the Pitch models installed, you can start at `python3 mac/install.py --preview` from that folder.

```sh
cd "$HOME/Downloads/pitch-v2" &&
bash align/setup.sh &&
python3 effort/setup.py &&
python3 laugh/setup.py &&
python3 meaning/setup.py &&
python3 mac/install.py --preview &&
open "$HOME/Applications/Pitch v2 Preview.app"
```

Select a completed Wispr dictation. **What Pitch understood** pairs each quoted passage with a reading. Colored regions mark passages whose boundary words Pitch could locate in the audio. The details below show what came from your words, a voice estimate, or a label you confirmed. **Copy prompt** (⇧⌘C) copies that recording’s transcript with short voice notes when measurements are available. Each tone estimate is tied to its passage. Paste the prompt into Codex, review it and send. **Open waveform** lets you listen to the passage. Use **What I meant** to add your own interpretation. Once you have built the preview, **Open v2 on Mac** on the website opens it directly.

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

## Install the automatic Codex hook

For automatic notes on Send, install or update the everyday Pitch app, pinned models, background worker, and Codex plugin with the command below. This installation uses the desktop-bundled Codex CLI, or `codex` on your PATH. You can set `PITCH_CODEX` to its executable path. The preview has its own app bundle and state.

```sh
cd "$HOME/Downloads/pitch-v2" && bash scripts/install.sh
```

In Codex, open **Settings → Hooks** and review **Checking dictated delivery** under **UserPromptSubmit**. Dictate using Wispr Flow and send the pasted text within 90 seconds of finishing. When the submitted text matches the recording and Pitch detects a cue, Codex receives the short note automatically. The Codex microphone button uses a separate dictation path. [How the hook matches a recording](docs/integration.md)

## Package the website from Git

The production site lives in `landing/`. From the Git checkout, stage the v2 site and repository ZIP together in a fresh directory. Both come from the same commit.

```sh
stage=$(mktemp -d) && python3 scripts/package_source.py --revision HEAD --stage-site "$stage"
```

The command prints the commit and staging directory. The archive at `downloads/pitch-source.zip` contains every tracked file in that revision, with executable permissions and the commit ID stored in the ZIP comment. Git history, local installations and untracked files stay on the publishing machine. The Vercel project `brnzmn/pitch-landing` serves the staged directory on [pitch.prtkl.co](https://pitch.prtkl.co/) and [pitch.prtkl.ai](https://pitch.prtkl.ai/).

## Evidence and team

- [Acoustic tests](docs/team/independent-qa.md) include ordinary/shouted pairs and gain-only controls. [Laughed speech](qa/laughed-words/report.md) compares laughter during and between words against transcripts annotated by listeners.
- [Real Codex replies](docs/team/host-eval.md) include correctly placed and deliberately misplaced laughter, as well as transcripts with no cue.
- [Acting on deliberate stress](qa/focus-workflow/report.md) tested unseen recordings where a collaborator had asked which word to check. [Ordinary dialogue](docs/team/dialogue-qa.md) tested how the assistant responded without being prompted to explain the delivery.
- [The broader voice benchmark](docs/team/meaning-eval.md) records 400 blinded receiving-model decisions on contrastive stress and sitcom sarcasm. [Installed hook receipts](qa/host/evidence/installed-031.json) show what the real desktop runtime received in three controlled sends.
- [Native app acceptance](docs/team/native-qa.md) and [simulated sessions](docs/team/simulations.md) cover different parts of the user experience.
- [Product and team research](docs/team/research.md), [the run journal](docs/team/journal.md) and [the reusable team playbook](docs/team/playbook.md) record who owned a decision, who tested it, and what the team changed after a failure.
