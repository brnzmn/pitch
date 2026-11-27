#!/usr/bin/env bash
# Smoke test: synthesize speech with macOS `say`, align it, check the words and
# their times. Optional extra args: real WAVs to run and time (no assertions).
#   bash align/tests/smoke_test.sh [more.wav ...]
set -euo pipefail
B="${PITCH_ALIGN_BIN:-$HOME/Library/Application Support/Pitch/align/bin/pitch-align}"
T="$(mktemp -d /tmp/pitch-align-smoke.XXXXXX)"
TEXT="The quick brown fox jumps over the lazy dog."
say -o "$T/say.aiff" "$TEXT"
afconvert -f WAVE -d LEI16@16000 -c 1 "$T/say.aiff" "$T/say.wav"

run() {  # file -> json on stdout, wall seconds on fd 3
  local s e
  s=$(python3 -c 'import time;print(time.time())')
  "$B" "$1" >"$T/out.json"
  e=$(python3 -c 'import time;print(time.time())')
  python3 -c "print(f'{$e-$s:.2f}')" >&3
}

exec 3>"$T/time"
run "$T/say.wav"
python3 - "$T/out.json" "$T/say.wav" "$TEXT" "$(cat "$T/time")" <<'PY'
import json, sys, wave
out, wav, text, secs = sys.argv[1:5]
words = json.load(open(out))["words"]
dur = wave.open(wav).getnframes() / 16000
want = [w.strip(".,").lower() for w in text.split()]
got = [w["word"] for w in words]
print(f"say clip {dur:.2f}s  wall {secs}s  -> {' '.join(got)}")
for w in words:
    print(f"  {w['start']:6.2f} {w['end']:6.2f}  {w['word']}")
assert all(set(w) == {"word", "start", "end"} for w in words), "schema"
hits = sum(a == b for a, b in zip(got, want))
assert hits >= len(want) - 1, f"word mismatch: {got} vs {want}"
prev = 0.0
for w in words:
    assert 0 <= w["start"] < w["end"] <= dur + 0.05, w
    assert w["start"] >= prev - 1e-6, f"non-monotonic {w}"
    prev = w["end"]
assert words[0]["start"] > 0.0 or dur < 1, "first word starts at 0: suspicious"
print("PASS")
PY

for f in "$@"; do
  run "$f"
  python3 -c "import json,sys;w=json.load(open(sys.argv[1]))['words'];print(f'{sys.argv[2]}  wall {sys.argv[3]}s  words {len(w)}  last_end {w[-1][\"end\"] if w else 0}s');print('  '+' '.join(x['word'] for x in w)[:160])" "$T/out.json" "$(basename "$f")" "$(tail -1 "$T/time")"
done
rm -rf "$T"
