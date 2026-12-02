#!/bin/bash
# Install the complete local Pitch app, models, Codex plugin and precomputation worker.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd)
support="$HOME/Library/Application Support/Pitch"
market="$support/marketplace"
codex_bin="${PITCH_CODEX:-/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex}"
if [[ ! -x "$codex_bin" ]]; then codex_bin=$(command -v codex); fi
bash "$root/align/setup.sh"
python3 "$root/effort/setup.py"
python3 "$root/laugh/setup.py"
python3 "$root/meaning/setup.py"
# A new or empty Flow installation can still use the relative, in-take detector.
"$support/align/venv/bin/python" "$root/scripts/calibrate.py" || echo "Personal reference unavailable; using within-recording evidence." >&2
mkdir -p "$market/.agents/plugins" "$market/plugin/.codex-plugin" "$market/plugin/hooks" "$market/plugin/bin" "$root/plugin/bin" "$support/logs"
swiftc -O "$root/Sources/PitchAnalyze.swift" -o "$root/plugin/bin/pitch-analyze"
install -m 700 "$root/plugin/bin/pitch-analyze" "$market/plugin/bin/pitch-analyze"
install -m 600 "$root/plugin/.codex-plugin/plugin.json" "$market/plugin/.codex-plugin/plugin.json"
install -m 600 "$root/plugin/hooks/hooks.json" "$market/plugin/hooks/hooks.json"
install -m 600 "$root/plugin/pitch.py" "$root/plugin/personal_reference.py" "$root/plugin/conversation.py" "$root/plugin/focus.py" "$root/plugin/voice_notes.py" "$root/plugin/isolated_word.py" "$market/plugin/"
install -m 600 "$root/.agents/plugins/marketplace.json" "$market/.agents/plugins/marketplace.json"
"$codex_bin" plugin marketplace add "$market"
installed_json=$("$codex_bin" plugin add pitch@pitch-local --json)
plugin_path=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["installedPath"])' <<< "$installed_json")
# Stop on a stale plugin cache, even if Codex reported installation success.
for name in pitch.py personal_reference.py conversation.py focus.py voice_notes.py isolated_word.py hooks/hooks.json bin/pitch-analyze; do
    cmp "$market/plugin/$name" "$plugin_path/$name"
done
python3 "$root/scripts/install_runtime.py"
python3 "$root/mac/install.py"
python3 "$root/scripts/install_worker.py" "$support" "$plugin_path"
echo "Installed Pitch in $HOME/Applications and its Codex hook in $plugin_path."
