cd /tmp/pitchqa/v3
before=$(pgrep -f 'Pitch.app/Contents/MacOS/Pitch' | sort)
open -n -g --env PITCH_LIBRARY_HELPER=/tmp/pitchqa/v3/fixture/library.py \
  --env PITCH_FEEDBACK_DB=/tmp/pitchqa/v3/fixture-feedback.sqlite "$HOME/Applications/Pitch.app"
sleep 4
after=$(pgrep -f 'Pitch.app/Contents/MacOS/Pitch' | sort)
NEW=$(comm -13 <(echo "$before") <(echo "$after"))
echo "fixture pid=$NEW (pre-existing: $(echo $before))"
echo "$NEW" > fixture.pid
ps -o pid,lstart,command -p "$NEW"
ps eww -p "$NEW" | tr ' ' '\n' | grep -E '^PITCH_'
/tmp/pitchqa/ax "$NEW" | sed -n 2,60p | cut -c1-190
