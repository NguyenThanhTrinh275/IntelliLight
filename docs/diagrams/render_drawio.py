# ruff: noqa: E501  (draw.io style strings and Vietnamese labels are long by nature)
"""Render a .drawio file to PNG with headless Chrome and the official diagrams.net viewer.

The viewer script is downloaded from viewer.diagrams.net; the diagram itself is drawn in the local
browser and is not sent anywhere. Run: python3 docs/diagrams/render_drawio.py <file.drawio> <out.png>
"""

from __future__ import annotations

import html
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main(src: str, out: str, width: int = 1760, height: int = 1240) -> None:
    xml = Path(src).read_text(encoding="utf-8")
    config = json.dumps(
        {
            "xml": xml,
            "highlight": "none",
            "nav": False,
            "resize": False,
            "toolbar": "",
            "lightbox": False,
        }
    )
    page = (
        "<!doctype html><html><head><meta charset='utf-8'><style>body{margin:0;background:#fff}</style></head><body>"
        f"<div class='mxgraph' style='max-width:100%' data-mxgraph=\"{html.escape(config, quote=True)}\"></div>"
        "<script src='https://viewer.diagrams.net/js/viewer-static.min.js'></script></body></html>"
    )
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if chrome is None:
        sys.exit("google-chrome not found")
    with tempfile.TemporaryDirectory() as tmp:
        page_path = Path(tmp) / "page.html"
        page_path.write_text(page, encoding="utf-8")
        subprocess.run(
            [
                chrome,
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                "--hide-scrollbars",
                f"--window-size={width},{height}",
                "--virtual-time-budget=20000",
                f"--screenshot={Path(out).resolve()}",
                page_path.as_uri(),
            ],
            check=True,
            capture_output=True,
        )
    print(f"wrote {out}")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 5):
        sys.exit("usage: render_drawio.py <file.drawio> <out.png> [width height]")
    main(sys.argv[1], sys.argv[2], *(int(v) for v in sys.argv[3:5]))
