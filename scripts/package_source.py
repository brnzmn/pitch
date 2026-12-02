"""Package a committed Pitch revision, optionally alongside its public website."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
PREFIX = "pitch-v2/"
DOWNLOAD = "downloads/pitch-source.zip"
SITE_FILES = (
    "index.html", "style.css", "demo.js", "favicon.svg", "vercel.json",
    "assets/fuck-praise.m4a", "assets/fuck-insult.m4a", "assets/fuck-desire.m4a",
    "assets/sans.woff2", "assets/serif.woff2",
    "assets/serif-italic.woff2", "assets/dm-sans-license.txt",
    "assets/instrument-serif-license.txt",
)


def build_zip(commit, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        ready = Path(work) / "source.zip"
        subprocess.run(["git", "archive", "--format=zip", "-9", f"--prefix={PREFIX}",
                        "--output", str(ready.resolve()), commit],
                       cwd=ROOT, env={**os.environ, "TZ": "UTC"}, check=True)
        ready.replace(output)


def stage_site(commit, target):
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError(f"Choose an empty staging directory: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        stage = Path(work) / "site"
        build_zip(commit, stage / DOWNLOAD)
        with ZipFile(stage / DOWNLOAD) as archive:
            for name in SITE_FILES:
                dest = stage / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(PREFIX + "landing/" + name) as src, dest.open("wb") as out:
                    shutil.copyfileobj(src, out)
        stage.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="HEAD", help="Git commit, branch or tag (default HEAD)")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="write the complete repository ZIP")
    action.add_argument("--stage-site", type=Path, help="write the site and ZIP to an empty directory")
    args = parser.parse_args()
    try:
        commit = subprocess.check_output(["git", "rev-parse", "--verify", "--end-of-options",
                                          args.revision + "^{commit}"], cwd=ROOT, text=True).strip()
        if args.stage_site:
            stage_site(commit, args.stage_site)
        else:
            build_zip(commit, args.output)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Could not package Pitch: {error}\n")
    print(f"{commit}  {args.stage_site or args.output}")


if __name__ == "__main__":
    main()
