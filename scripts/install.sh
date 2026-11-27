#!/bin/bash
# Install a user-local Codex plugin and its acoustic precomputation worker.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd)
support="$HOME/Library/Application Support/Pitch"
market="$support/marketplace"
codex_bin="${PITCH_CODEX:-/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex}"
if [[ ! -x "$codex_bin" ]]; then codex_bin=$(command -v codex); fi
mkdir -p "$market/.agents/plugins" "$market/plugin/.codex-plugin" "$market/plugin/hooks" "$market/plugin/bin" "$root/plugin/bin" "$support/logs"
swiftc -O "$root/Sources/PitchAnalyze.swift" -o "$root/plugin/bin/pitch-analyze"
install -m 700 "$root/plugin/bin/pitch-analyze" "$market/plugin/bin/pitch-analyze"
install -m 600 "$root/plugin/.codex-plugin/plugin.json" "$market/plugin/.codex-plugin/plugin.json"
install -m 600 "$root/plugin/hooks/hooks.json" "$market/plugin/hooks/hooks.json"
install -m 600 "$root/plugin/pitch.py" "$root/plugin/personal_reference.py" "$market/plugin/"
install -m 600 "$root/.agents/plugins/marketplace.json" "$market/.agents/plugins/marketplace.json"
"$codex_bin" plugin marketplace add "$market"
"$codex_bin" plugin add pitch@pitch-local --json
# The warmer and hook use the exact same analyzer path/cache identity.
python3 "$root/scripts/install_worker.py" "$support" "$market"
