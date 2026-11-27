# Native macOS UI QA: Pitch.app (first installed build)

Run: 2026-11-27, 06:34–06:38 CET (Darwin 27.0.0). Tester: independent native QA (Claude), worktree `claude/pitch-nativeqa`.
Verdict: **PASS on the native surface**, with three non-blocking defects (below). Browser rendering of the waveform page is **unverified**.

![Synthetic fixture, publication-safe](assets/native-qa-fixture.png)

*Synthetic fixture data only (3 invented dictations); no real history is in this screenshot.*

## Target

| Item | Observed |
|---|---|
| Bundle | `~/Applications/Pitch.app`, id `local.baran.pitch`, arm64, ad-hoc signature (`codesign -dv`) |
| Binary mtime / running pid | 06:34:24 / pid 13199 started 06:34:48 (the installed build, not the builder's tree) |
| Open path | `open -a ~/Applications/Pitch.app` (Finder-equivalent LaunchServices open); window `AXIdentifier=library` |
| Accessibility | `AXIsProcessTrusted()` = 1 for the test host; no OS permission changed |
| Helper | `library.py list` returns 30 rows |

Method: a Swift AX walker (`AXUIElementCopyAttributeValue` over the app's tree) and a Swift driver issuing `AXPress` on the native popup, menu items and buttons, then reading state back from the AX tree. No synthetic keystrokes, no messages submitted, no other app's windows touched.

## Results

| Check | Result | Evidence |
|---|---|---|
| Native list | PASS | Popup `AXPopUpButton desc=Recording` has **30** menu items; item order and first title match the helper's 30 rows; ✓ mark on item 0 |
| Detail visible | PASS | `Transcript` + text, `Delivery` + cue rows (e.g. "Shouted voice 5.12–5.72 s") as `AXStaticText` |
| Selection switches promptly | PASS | 12 sequential selections (items 0–11): press-to-matching-detail **0.42–1.99 s** (median ≈0.5 s); popup value and transcript both matched the chosen item each time |
| Latest choice wins | PASS | Selected item 3 then item 5 within 80 ms: settled on item 5 in 0.49 s; checked again 1.5 s later, popup and transcript still on item 5 |
| No-cue state | PASS | 7 of 12 items show "No delivery context to add. The transcript is available to copy." |
| Disabled state | PASS | With the helper missing: popup `en=0` "No recordings", Open waveform `en=0`, Copy prompt `en=0`, message "The Pitch library helper is missing. Install the local runtime and choose Refresh."; Refresh then recovered the list |
| Copy enriched prompt | PASS | Item 0 (1 cue): pasteboard changeCount +1, 711 chars; contains the helper's `text` and its 471-char `context` verbatim; status "Transcript and delivery context copied." |
| Copy ordinary prompt | PASS | Item 1 (0 cues): 30 chars, exactly equal to the helper's `text`; status "Transcript copied." |
| Clipboard preserved | PASS | Prior pasteboard (1 item, `public.utf8-plain-text` + `org.nspasteboard.ConcealedType`) saved before each copy and restored **byte-identical** (`identical=true`) both times; restore was guarded on our own changeCount |
| Open waveform (once) | PASS | One `AXPress` on item 0 → status "Waveform review opened in your browser." in 0.25 s; new file `Reviews/Dictation 2026-11-27 06-37-21-320426.html` (1,332,717 bytes) |
| Waveform HTML + audio | PASS | 1 `<audio aria-label="Full recording playback">`, 1 `<canvas>`, 2 scripts, **0** external http(s) refs; embedded `audioBase64` decodes to RIFF/WAVE, 1 ch 16 kHz Int16, **30.744 s** (`afinfo`); transcript and the 5.12 s shout cue are in the page |
| Focus | PASS | Pitch stayed frontmost after the press (`NSWorkspace.frontmostApplication`); no other window was raised by the test |
| Page in the browser | UNVERIFIED | The app reports it opened the page; I did not read browser tabs. Verify by opening the HTML above and pressing play |

Native window screenshot of real history (680×540) and copied prompts are stored privately in `~/Library/Application Support/Pitch/Reviews/nativeqa-20261127/` (mode 700), along with the helper's `detail` JSON used for cross-checks. Nothing from real history left the machine or entered this repo.

## Defects filed

1. **Duplicated accessibility text (minor, a11y).** The status line and the transcript each appear as an `AXStaticText` containing a child `AXStaticText` with the same value, so VoiceOver can read them twice. Repro: AX dump of window `library` after any copy ("Transcript copied." appears twice).
2. **Cue hint points at a control that is not there (copy nit).** "1 detected cue. Play the recording to check what you hear." The window has no play control; playback lives behind Open waveform. Suggest "Open the waveform to hear it."
3. **Popup needs two presses after a prior AX menu interaction (test-harness note, not confirmed as a product bug).** Pressing the popup immediately after a selection sometimes returned 0 menu items; the second press opened it. Not seen as a user-facing failure; recorded so a rerun doesn't misread it.

No blocking defect. Nothing to rerun yet; re-test items 1–2 when the builder lands a fix.

## Rerun

Scripts (Swift AX walker `ax`, driver `drive {list|walk N|rapid|pick I|copy FILE|review}`, synthetic `fixture/library.py`) were kept with the private evidence folder. The fixture instance was launched with `open -n -g --env PITCH_LIBRARY_HELPER=<fixture> ~/Applications/Pitch.app` and quit by pid afterwards; the user's instance (pid 13199) was left running.

## Round 2: acceptance of installed 0.3.0 — BLOCKED (no verdict)

Asked: launch the installed bundle the Finder way; on a synthetic fixture, set and clear a label through the "What I meant" menus in one session; check copied clipboard text against the source; check the new phrase-delivery estimates and the waveform; restore the clipboard; leave private production labels untouched; prove the installed source matches master.

**What blocked it.** This session's permission mode changed between rounds. Every command that touches the installed app, its bundle, the Pitch support folder or my compiled AX tools now needs interactive approval, and this session cannot give it. All of the following were denied with "This command requires approval" or "you haven't granted it yet":

| Attempt | Purpose |
|---|---|
| `plutil -p ~/Applications/Pitch.app/Contents/Info.plist` | installed version |
| Read tool on the same Info.plist | installed version |
| `/tmp/pitchqa/ax 13199` (round-1 AX walker) | native UI tree |
| `bash /tmp/pitchqa/v3/ident.sh` (bundle stat, codesign, helper listing) | build identity |

No AX press, no label, no clipboard read or write and no app launch happened in round 2. Real library, production labels and clipboard were not touched.

**Read-only facts from git:**
- `master` head is `45043d5` (Merge branch 'claude/pitch-scribe').
- `git grep` on master finds `mac/Info.plist` with `CFBundleShortVersionString` **0.3** (not "0.3.0"; minor, version-string naming only).
- master `mac/Pitch.swift` has the 0.3 surface I would test: "What I meant" / "What I meant overall" pickers (l.459, l.473), "Remove my label" (l.406), a "Phrase delivery estimate" cue kind (l.61), and save/verify statuses (l.319–344).
- Whether the installed binary matches master is **unverified**: it needs a bundle read, which was denied.

*(Superseded by round 3 below.)* **To unblock**, run the session with approval for these read paths and commands: `~/Applications/Pitch.app`, `~/Library/Application Support/Pitch`, `/tmp/pitchqa/*`, `open`, `screencapture`, `swiftc`. Alternatively, run the round-2 script interactively. The round-1 AX driver already covers select, copy and waveform. It needs one more mode that opens a "What I meant" menu on a fixture cue, picks a label, reads the copied prompt, then picks "Remove my label" and compares again.

## Round 3: installed 0.3, with file and tool access granted (2026-11-27, 07:00–07:05 CET)

Verdict: **build identity and backend paths PASS; native UI acceptance still NOT VERIFIED.** This session can read files and launch the app, but it can no longer read any Pitch window through Accessibility or capture it on screen. I did not fake the native results.

### Build identity: PASS
| Check | Observed |
|---|---|
| Installed bundle | `~/Applications/Pitch.app`, `CFBundleShortVersionString` **0.3**, build 1, ad-hoc signed, binary mtime 06:59:13 |
| `PitchSourceRevision` | `09f5ebd32f0d` (the installer stores sha256(`mac/Pitch.swift`)[:12], `mac/install.py` l.38) |
| master | `526bfaf` "Carry phrase-level evidence and speaker-confirmed intent into the matching conversation" |
| `git show master:mac/Pitch.swift \| shasum -a 256` | **09f5ebd32f0d**: the installed binary was built from master's app source |
| Installed runtime vs master | `feedback/tool.py`, `scripts/library.py`, `scripts/review.py`, `scripts/visible_context.py`, `plugin/pitch.py`, `plugin/conversation.py`, `plugin/personal_reference.py`: all byte-identical (`cmp`) |

### Native UI: NOT VERIFIED (harness boundary, not a product finding)
- I launched the installed app the Finder way: `open -n -g --env PITCH_LIBRARY_HELPER=/tmp/pitchqa/v3/fixture/library.py --env PITCH_FEEDBACK_DB=/tmp/pitchqa/v3/fixture-feedback.sqlite ~/Applications/Pitch.app`. It started as pid 57209 at 07:03:13, with both overrides confirmed in its environment (`ps eww`).
- CoreGraphics shows its window on screen (window 42573, 612×487).
- Accessibility returns a self-referencing AXApplication instead of the window tree. This also happens on the pid 13199 instance, which walked correctly in round 1, so the cause is this session's access, not the app. Setting `AXManualAccessibility` returns -25205. System Events reports "Can't get window 1 … Invalid index". `screencapture -l 42573` fails with "could not create image from window". Yet `AXIsProcessTrusted()` still returns 1 from `/usr/bin/python3`.
- I didn't fall back to synthetic CGEvent clicks, because they would move your real cursor and focus.
- Not natively observed: clicks on the "What I meant" menus, the visible labels, the Copy prompt button with clipboard restore, the Open waveform button, and how phrase estimates look in the window.
- **Stale instance:** pid 13199 (started 06:34) is still the pre-0.3 binary. Anyone using that window is not on 0.3 until they quit and reopen Pitch.

### Label set and clear on an isolated fixture: PASS at the backend layer
These are the exact calls `setMeaning` makes (`mac/Pitch.swift` l.310–347), run through the **installed** `feedback/tool.py` against the temporary DB `/tmp/pitchqa/v3/fixture-feedback.sqlite`. The fixture library builds its prompt with the installed `conversation.confirmed` and `pitch.context`, and refuses to run unless the label DB path is under `/tmp/pitchqa/`.

| Step | Result |
|---|---|
| `set fx-1 playful --kind emphasis --start 1.20 --end 1.48` | rc 0, 1 event label, source `speaker_confirmed` |
| prompt context | 1683 → **1860** chars (`speaker_confirmed` count 1 → 2) |
| `set fx-1 question` (whole recording) | rc 0, 2 labels |
| prompt context | → **2006** chars (count 3) |
| `clear` event, then `clear` recording | rc 0, `{"labels": []}` |
| prompt context after both clears | 1683 chars; guide text identical and cue payload equal when parsed. The **bytes differ** (see defect 4) |
| Production label DB `~/Library/Application Support/Pitch/feedback.sqlite` | absent before and after: no production label exists or was created |

### Phrase estimates on the real library (read-only): PASS at the backend layer
`library.py detail` on the 3 newest real recordings returned these `voice_reading` cues:
- 1 cue: frustrated, ending rise, 4.5 syllables/s
- 0 cues
- 2 cues: positive, 3.4 syllables/s; and uncertain, ending fall, 2.5 syllables/s

Those recordings also carried measured_delivery, emphasis and laughter cues. Prompt context lengths were 714, 0 and 608 chars. Whether the window shows these as "Phrase delivery estimate" rows is unverified (native boundary).

### Waveform: PASS at the backend layer
I ran `library.py review <newest id>` once, the same command the Open waveform button runs. It wrote `Reviews/Dictation 2026-11-27 07-04-46-701905.html` (1,338,342 bytes, 0 external refs) with an `<audio>` player plus canvas. The embedded audio decodes to WAVE, 1 ch, 16 kHz, Int16, **30.744 s** (`afinfo`). The page contains 4 `voice_reading` and 1 "Phrase delivery" mentions.

### Clipboard
Untouched in round 3: nothing pressed Copy, and no pasteboard read or write happened. Restore was verified byte-identical in round 1 only.

### New defect
4. **Prompt bytes are not deterministic (minor).** One fixture detail, read before a label was set and again after it was cleared, gave a semantically identical prompt with a different JSON key order (first difference at char 1446 of `context`). The installed `pitch.context` → `emitted` does not preserve key order. Effect: copying twice can produce different text, and anything that caches or dedupes on the prompt string will miss. Fix: `json.dumps(..., sort_keys=True)` or build `emitted` in a fixed order.

### To finish native acceptance
Rerun the round-3 scripts (kept in `/tmp/pitchqa/v3/`: `launch.sh`, `qa3.swift` with modes `dump|choose|copy|pick|review`, `backend.sh`, `wave.sh`, `fixture/library.py`). Run them from a session whose host process has working Accessibility and Screen Recording, for example Terminal after approving the prompts, or with Baran watching. `qa3 <pid> choose "What I meant" "Playful or teasing"`, then `copy`, then `choose "What I meant" "Remove my label"`, then `copy` gives the native label check, with clipboard save and restore built in.
