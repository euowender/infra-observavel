"""Build the static GitHub Pages demonstration into docs/.

Copies the dependency-free dashboard (web/index.html, web/app.js,
web/styles.css) into docs/, which GitHub Pages serves from the main
branch. With no live exporter reachable, the dashboard runs in its
clearly labelled demo mode.

Usage: python scripts/build_pages.py
"""

from __future__ import annotations

import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(ROOT, "web")
DOCS_DIR = os.path.join(ROOT, "docs")
FILES = ("index.html", "app.js", "styles.css")


def build(web_dir: str = WEB_DIR, docs_dir: str = DOCS_DIR) -> list:
    os.makedirs(docs_dir, exist_ok=True)
    copied = []
    for name in FILES:
        source = os.path.join(web_dir, name)
        if not os.path.isfile(source):
            raise FileNotFoundError(f"missing dashboard file: {source}")
        target = os.path.join(docs_dir, name)
        shutil.copyfile(source, target)
        copied.append(target)
    # GitHub Pages serves docs/ as-is; .nojekyll avoids Jekyll processing.
    nojekyll = os.path.join(docs_dir, ".nojekyll")
    with open(nojekyll, "w", encoding="utf-8") as handle:
        handle.write("")
    copied.append(nojekyll)
    return copied


def main() -> int:
    try:
        copied = build()
    except FileNotFoundError as error:
        print(f"build failed: {error}", file=sys.stderr)
        return 1
    for path in copied:
        print(f"wrote {os.path.relpath(path, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
