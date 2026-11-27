"""Package a local Pitch review and the offline inspector in one HTML file."""
import argparse
import base64
import hashlib
import json
from pathlib import Path


def csp_hash(code):
    digest = hashlib.sha256(code.encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(digest).decode("ascii") + "'"


def package(bundle_path, output):
    root = Path(__file__).resolve().parent
    with bundle_path.open(encoding="utf-8") as source:
        bundle = json.load(source)
    if not isinstance(bundle, dict) or not {"transcript", "audioBase64", "analysis"} <= bundle.keys():
        raise ValueError("Expected a Pitch review bundle with transcript, audioBase64 and analysis")
    data = json.dumps(bundle, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    css = (root / "inspector.css").read_text(encoding="utf-8")
    js = (root / "inspector.js").read_text(encoding="utf-8")
    html = (root / "index.html").read_text(encoding="utf-8")
    html = html.replace("style-src 'self'", "style-src " + csp_hash(css))
    html = html.replace("script-src 'self'", "script-src " + csp_hash(js))
    html = html.replace('<link rel="stylesheet" href="inspector.css">', "<style>" + css + "</style>")
    html = html.replace('<script src="inspector.js" defer></script>', "")
    html = html.replace("</body>", '<script type="application/json" id="pitch-review-data">' + data +
                        "</script>\n<script>" + js + "</script>\n</body>")
    with output.open("x", encoding="utf-8") as target:
        target.write(html)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path, help="New .html file")
    args = parser.parse_args()
    try:
        package(args.bundle, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Could not package the review: {error}\n")
