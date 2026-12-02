"""Copy only named runtime files into the user's stable, local Pitch app support directory."""
from pathlib import Path
import shutil
import os
import tempfile

root = Path(__file__).resolve().parents[1]
support = Path.home() / "Library/Application Support/Pitch/runtime"
files = ("plugin/pitch.py", "plugin/personal_reference.py", "plugin/conversation.py", "plugin/focus.py", "plugin/voice_notes.py", "plugin/isolated_word.py", "feedback/tool.py", "plugin/bin/pitch-analyze", "scripts/library.py", "scripts/review.py", "scripts/visible_context.py",
         "scripts/passages.py", "scripts/recording_view.py",
         "ux/package_review.py", "ux/index.html", "ux/inspector.css", "ux/inspector.js")


def copy_runtime(destination, analyzer=None):
    for name in files:
        source = analyzer if analyzer and name == "plugin/bin/pitch-analyze" else root / name
        dest = destination / name
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as staging:
            ready = Path(staging.name)
            try:
                with source.open("rb") as inp:
                    shutil.copyfileobj(inp, staging)
                staging.flush()
                os.chmod(ready, source.stat().st_mode & 0o700)
                os.replace(ready, dest)
            finally:
                ready.unlink(missing_ok=True)


if __name__ == "__main__":
    copy_runtime(support)
    print(support / "scripts/library.py")
