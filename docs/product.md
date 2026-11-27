# Pitch product brief

## First use

Keep the Wispr Flow gesture. Baran dictates into Codex, reads or edits the text and submits it as usual. A delivery cue belongs to the part of the recording where it occurred. A model receiving “sheesh” with a laugh can use the rest of the conversation to decide how to respond. Pitch does not decide whether Baran meant praise or ridicule.

Give the team two separate outcomes to verify. For the acoustic check, record the same words spoken normally and shouted. For the product check, hold the transcript and chat history fixed and compare answers with and without the cue from a laughing take. Record whether the assistant interpreted the remark appropriately and still handled any serious request that followed.

## Review surface

The inspector is an optional local replay tool. Everyday dictation must work with it closed. A reviewer opens a WAV, types or pastes its transcript, then opens analysis JSON from the same take. They can hear the full recording, replay an isolated cue, add up to two seconds of surrounding audio on each side and compare the plain transcript with a preview that includes the detected spans. A time span is the strongest anchor this inspector can claim. Word-level correspondence requires separate alignment evidence.

An empty cue list means the analyzer returned no cues. A missing analysis, invalid analysis or recording mismatch gets a separate status. Loading another recording clears the previous transcript and cues. No audio, text or reports need to leave the browser.

## Independent task cards

Give the tasks individually. Let the tester find the controls. Record the first attempted action, the observed result, the exact fixture and the browser. Use genuine recordings for acoustic accuracy. Synthetic inputs can establish playback, timing and interface behavior.

| Task for the participant | Evidence for the observer |
| --- | --- |
| Someone says the same words twice. Find the louder delivery and replay the exact marked passage. | Input WAV and analysis, accessible control name, playback position before and after selection. The audio tester separately checks whether the detected cue was deserved. |
| A speaker laughs near “sheesh,” then gives a serious instruction. Compare the transcript with the delivery preview. What could the assistant confidently know? | Plain words remain intact. The cue has a bounded time range. No speaker intent or exact word assignment appears without evidence. |
| Review a neutral take for which the analyzer returned an empty list. Then repeat with the analysis missing. | The two states can be distinguished and both preserve the transcript. |
| Replace the recording while its cue plays, then try loading an analysis from a recording of a different duration. | Old audio, transcript and markers do not survive as evidence for the new take. The reviewer sees how to recover. |
| Without a pointer, open a WAV, enter a transcript, load a report and listen to one cue. Repeat with a narrow window. | Keyboard focus remains visible, playback is usable, and every action still fits within the viewport. |

To test whether answers improve, keep input text identical across conditions. Include ordinary speech, uncertain delivery, a quotation and a cue followed by a separate instruction. Generate answers independently, shuffle their order and keep condition labels from the scorer. Report observations per case. Baran’s judgement of his original meaning remains a separate outcome from simulated preference.

## Run a local review

Open `ux/index.html` in a desktop browser and choose **Open review bundle**, or choose a WAV, paste its transcript and open the analyzer JSON. The inspector shows the time reference from the start of the WAV. A model score is the value supplied by the analyzer. Matching durations are a consistency check and cannot prove two separately selected files came from the same take.

A `.pitch.json` bundle contains `transcript` as a string, `audioBase64` as Base64 WAV bytes and `analysis` as the analyzer’s JSON object. Load fails atomically if any part is unreadable. To share a self-contained review locally, run `python3 ux/package_review.py INPUT.pitch.json OUTPUT.html` from the checkout. The output must be a new file. Opening it loads the transcript, recorded waveform and delivery preview together. It contains the audio and transcript in full.

## Use Pitch on the Mac

Open **Pitch** in the Applications folder in your home directory. It selects the most recent retained Wispr Flow dictation into Codex. Use the Recording picker to choose an earlier take or **Refresh** after dictating again. Delivery shows detected moments with their offsets in the selected audio. **Open waveform** opens the playable review. **Copy prompt** places the transcript and available delivery context on the clipboard for you to paste.

Build and install the native front end from the checkout with `python3 mac/install.py`. The full product installer supplies the compatible Python helper and audio runtime. The app uses `~/Library/Application Support/Pitch/runtime/scripts/library.py`. For a development or isolated QA launch, set `PITCH_LIBRARY_HELPER` to the alternate helper’s absolute path in the app process environment.

For a repeated word such as “this,” the review labels each measured take in order and preserves its time range. When the aligner supplies word indices, it shows the exact excerpt. Pitch, level and duration are relative to the other measured takes of that word. The change from early to late and the pitch range describe the individual take. If the audio recognizer and written transcript disagree on the number of repetitions, the review shows both counts.

A **Phrase delivery estimate** refers to its marked passage. It shows the model’s reading of tone, pitch at the end of the phrase, and available pace or irony estimates. An uncertain tone can coexist with a measurable rise in pitch. Play the marked span in the waveform, then use **What I meant** on that cue in the Mac app to record your own reading.
