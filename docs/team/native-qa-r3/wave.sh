cd /tmp/pitchqa/v3
RT="$HOME/Library/Application Support/Pitch/runtime"; P=/usr/bin/python3
cmp d0.json d3.json && echo "PROMPT_AFTER_CLEAR_IDENTICAL_TO_BEFORE"
for id in $($P -c 'import json;print(" ".join(r["id"] for r in json.load(open("real-list.json"))[:3]))'); do
  $P "$RT/scripts/library.py" detail "$id" | $P -c 'import json,sys;d=json.load(sys.stdin);print("ctx_len",len(d["context"]),"cues",len(d["cues"]))'
done
ID=$($P -c 'import json;print(json.load(open("real-list.json"))[0]["id"])')
touch mark
HTML=$($P "$RT/scripts/library.py" review "$ID"); echo "review rc=$? -> $(basename "$HTML")"
$P -I /tmp/pitchqa/html.py "$HTML"
afinfo /tmp/pitchqa/review-audio.bin | grep -E 'File type|duration|format'
$P - "$HTML" <<'PY'
import sys,re
h=open(sys.argv[1]).read()
print("bytes",len(h),"external",len(re.findall(r'(?:src|href)=["\']https?:',h)),"phrase/voice_reading mentions",h.count("voice_reading"),h.count("Phrase delivery"))
PY
kill "$(cat fixture.pid)"; sleep 1; pgrep -lf 'Pitch.app/Contents/MacOS/Pitch'
