"""Install the per-user Pitch precomputation LaunchAgent against the plugin Codex loaded."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys

support, market = map(Path, sys.argv[1:3])
cache = Path.home() / ".codex/plugins/cache/pitch-local/pitch"
versions = sorted((v for v in cache.glob("*") if (v / "pitch.py").exists()),
                  key=lambda v: v.stat().st_mtime, reverse=True)
if not versions:
    raise SystemExit("Cannot locate the installed Pitch plugin cache.")
plugin = versions[0]
label = "local.pitch.flow-warmer"
agent = Path.home() / "Library/LaunchAgents" / (label + ".plist")
agent.parent.mkdir(exist_ok=True)
spec = {
    "Label": label, "RunAtLoad": True, "KeepAlive": True, "ProcessType": "Background",
    "ProgramArguments": ["/usr/bin/python3", str(plugin / "pitch.py"), "warm", "--watch"],
    "WorkingDirectory": str(support), "StandardErrorPath": str(support / "logs/warmer.err"),
    "EnvironmentVariables": {"PYTHONDONTWRITEBYTECODE": "1"}, "ThrottleInterval": 10
}
content = plistlib.dumps(spec)
if agent.exists():
    with agent.open("rb") as file:
        old = plistlib.load(file)
    if old.get("Label") != label or old["ProgramArguments"][1].split("/")[-1] != "pitch.py":
        raise SystemExit("A different LaunchAgent owns this label.")
if not agent.exists() or agent.read_bytes() != content:
    tmp = agent.with_suffix(".plist.new")
    tmp.write_bytes(content)
    os.replace(tmp, agent)
domain = f"gui/{os.getuid()}"
target = f"{domain}/{label}"
registered = subprocess.run(["launchctl", "print", target], capture_output=True).returncode == 0
if registered:
    # Refresh this installation's worker if the plugin path or code changed.
    subprocess.run(["launchctl", "bootout", target], check=True)
subprocess.run(["launchctl", "bootstrap", domain, str(agent)], check=True)
print(f"Started {label} using {plugin}.")
