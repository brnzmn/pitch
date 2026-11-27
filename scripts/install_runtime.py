"""Copy only named runtime files into the user's stable, local Pitch app support directory."""
from pathlib import Path
import shutil
import os
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
support = Path.home() / "Library/Application Support/Pitch/runtime"
files = ("plugin/pitch.py", "plugin/personal_reference.py", "plugin/bin/pitch-analyze", "scripts/library.py", "scripts/review.py", "scripts/visible_context.py",
         "ux/package_review.py", "ux/index.html", "ux/inspector.css", "ux/inspector.js")
for name in files:
    source, dest = root / name, support / name
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent) as staging:
        with source.open("rb") as inp:
            shutil.copyfileobj(inp, staging)
        staging.flush()
        os.chmod(staging.name, source.stat().st_mode & 0o700)
        # os.link is used here to keep NamedTemporaryFile's own cleanup valid.
        ready = Path(staging.name + ".ready")
        os.link(staging.name, ready)
        os.replace(ready, dest)
print(support / "scripts/library.py")
