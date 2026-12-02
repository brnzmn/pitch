"""Build and install the local macOS Pitch recording library."""
import argparse
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import platform
import plistlib
import subprocess
import tempfile
import sys

SOURCE = Path(__file__).resolve().parent
BUNDLE_ID = "local.baran.pitch"


def run(*args):
    subprocess.run([str(arg) for arg in args], check=True)


def build(target, preview=False):
    bundle_id = BUNDLE_ID + ".preview" if preview else BUNDLE_ID
    target = target.expanduser().absolute()
    if target.suffix != ".app":
        raise ValueError("Choose a .app destination")
    if target.exists():
        with (target / "Contents/Info.plist").open("rb") as stream:
            installed = plistlib.load(stream)
        if installed.get("CFBundleIdentifier") != bundle_id:
            raise ValueError(f"A different application already occupies {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".pitch-build-", dir=target.parent) as directory:
        stage = Path(directory)
        bundle = stage / "Pitch.app"
        contents = bundle / "Contents"
        binary = contents / "MacOS/Pitch"
        binary.parent.mkdir(parents=True)
        resources = contents / "Resources"
        resources.mkdir()
        plist = plistlib.loads((SOURCE / "Info.plist").read_bytes())
        version = hashlib.sha256((SOURCE / "Pitch.swift").read_bytes()).hexdigest()[:12]
        plist["PitchSourceRevision"] = version
        if preview:
            sys.path.insert(0, str(SOURCE.parent / "scripts"))
            from install_runtime import copy_runtime
            analyzer = stage / "pitch-analyze"
            run("xcrun", "swiftc", "-O", SOURCE.parent / "Sources/PitchAnalyze.swift", "-o", analyzer)
            copy_runtime(resources / "runtime", analyzer)
            plist["CFBundleIdentifier"] = bundle_id
            plist["CFBundleDisplayName"] = plist["CFBundleName"] = "Pitch v2 Preview"
            plist["CFBundleURLTypes"] = [{
                "CFBundleURLName": bundle_id + ".library",
                "CFBundleTypeRole": "Viewer",
                "CFBundleURLSchemes": ["pitch-v2-preview"],
            }]
        (contents / "Info.plist").write_bytes(plistlib.dumps(plist))
        run("xcrun", "swiftc", "-parse-as-library", "-O", "-target",
            f"{platform.machine()}-apple-macos14.0", SOURCE / "Pitch.swift", "-o", binary)
        iconset = stage / "Pitch.iconset"
        iconset.mkdir()
        run("xcrun", "swift", SOURCE / "Icon.swift", iconset)
        run("iconutil", "-c", "icns", iconset, "-o", resources / "Pitch.icns")
        run("codesign", "--force", "--sign", "-", "--timestamp=none", bundle)
        run("codesign", "--verify", "--strict", bundle)
        archive = None
        if target.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            archive = target.parent / "_archive" / f"Pitch-{stamp}.bundle-backup"
            archive.parent.mkdir(exist_ok=True)
            target.rename(archive)
        try:
            bundle.rename(target)
        except OSError:
            if archive:
                archive.rename(target)
            raise
    print(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Build a separate app with its own runtime and state.")
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    try:
        name = "Pitch v2 Preview.app" if args.preview else "Pitch.app"
        build(args.destination or Path.home() / "Applications" / name, args.preview)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Pitch installation failed: {error}\n")
