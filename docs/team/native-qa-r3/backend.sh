cd /tmp/pitchqa/v3
RT="$HOME/Library/Application Support/Pitch/runtime"
export PITCH_FEEDBACK_DB=/tmp/pitchqa/v3/fixture-feedback.sqlite
P=/usr/bin/python3
echo "== production label DB present? $(ls "$HOME/Library/Application Support/Pitch/feedback.sqlite" 2>/dev/null || echo no)"
$P fixture/library.py detail fx-1 > d0.json
$P "$RT/feedback/tool.py" set fx-1 playful --kind emphasis --start 1.20 --end 1.48 > set.json; echo "set rc=$? $(cat set.json)"
$P fixture/library.py detail fx-1 > d1.json
$P "$RT/feedback/tool.py" set fx-1 question > set2.json; echo "set recording rc=$? $(cat set2.json | head -c 300)"
$P fixture/library.py detail fx-1 > d2.json
$P "$RT/feedback/tool.py" clear fx-1 --kind emphasis --start 1.20 --end 1.48 > c1.json; echo "clear event rc=$?"
$P "$RT/feedback/tool.py" clear fx-1 > c2.json; echo "clear recording rc=$? $(cat c2.json)"
$P fixture/library.py detail fx-1 > d3.json
$P - <<'PY'
import json
d=[json.load(open(f"d{i}.json")) for i in range(4)]
for i,x in enumerate(d):
    c=x["context"]; print(f"d{i}: context_len={len(c)} speaker_confirmed={c.count('speaker_confirmed')} intents={[k for k in ('playful','question') if k in c]}")
print("prompt after clear == prompt before set:", d3==d0)
PY
echo "== real library (read-only): phrase estimates on first 3 recordings"
$P "$RT/scripts/library.py" list > real-list.json
for id in $($P -c 'import json;print(" ".join(r["id"] for r in json.load(open("real-list.json"))[:3]))'); do
  $P "$RT/scripts/library.py" detail "$id" | $P -c 'import json,sys,collections;d=json.load(sys.stdin);print(collections.Counter(c["kind"] for c in d["cues"]), [ (c.get("deliveryTone"),c.get("phraseEnding"),c.get("syllablesPerSecond")) for c in d["cues"] if c["kind"]=="voice_reading"][:3], "ctx_has_voice_reading=", "voice_reading" in d["context"])'
done
ls -la "$HOME/Library/Application Support/Pitch/feedback.sqlite" 2>/dev/null || echo "production label DB still absent"
