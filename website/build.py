"""Build the bilingual documentation website.

French sources: website/      -> site root
English sources: website-en/  -> /en/

Usage (from the repository root):
    python website/build.py            # render both languages into website/_site
    python website/build.py --docs     # ...and copy the result into docs/

Requires Quarto on the PATH.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FR = ROOT / "website"
EN = ROOT / "website-en"
SITE = FR / "_site"
DOCS = ROOT / "docs"
BASE = "https://mr-kam.github.io/cartograpy/"
KEEP_IN_DOCS = {"svg", "design"}  # folders of docs/ that are not part of the website


def render(project: Path) -> None:
    subprocess.run(["quarto", "render", str(project)], check=True)


def sync_shared_files() -> None:
    """The English project reuses the images and the theme of the French one."""
    shutil.rmtree(EN / "assets", ignore_errors=True)
    shutil.copytree(FR / "assets", EN / "assets")
    shutil.copy2(FR / "style.scss", EN / "style.scss")


def page_paths() -> list[str]:
    """Pages present in both languages, as paths relative to the site root."""
    pages = []
    for qmd in sorted(FR.rglob("*.qmd")):
        rel = qmd.relative_to(FR)
        if rel.parts[0].startswith("_"):
            continue
        if (EN / rel).exists():
            pages.append(rel.with_suffix(".html").as_posix())
    return pages


def add_hreflang(pages: list[str]) -> None:
    """Link each French page and its English version for search engines."""
    for rel in pages:
        fr_url, en_url = BASE + rel, BASE + "en/" + rel
        tags = (
            f'<link rel="alternate" hreflang="fr" href="{fr_url}">\n'
            f'<link rel="alternate" hreflang="en" href="{en_url}">\n'
            f'<link rel="alternate" hreflang="x-default" href="{fr_url}">\n'
        )
        # the language link of the navbar points to the same page in the other language
        switch = {SITE / rel: (f'href="{BASE}en/"', f'href="{en_url}"'),
                  SITE / "en" / rel: (f'href="{BASE}"', f'href="{fr_url}"')}
        for html, (old, new) in switch.items():
            text = html.read_text(encoding="utf-8")
            if 'hreflang="en"' not in text:
                text = text.replace("</head>", tags + "</head>", 1)
            text = text.replace(old, new)
            html.write_text(text, encoding="utf-8")


def merge_sitemaps() -> None:
    """One sitemap at the root, listing both languages."""
    fr_map = (SITE / "sitemap.xml").read_text(encoding="utf-8")
    en_map = (SITE / "en" / "sitemap.xml").read_text(encoding="utf-8")
    en_urls = re.findall(r"<url>.*?</url>", en_map, flags=re.S)
    merged = fr_map.replace("</urlset>", "\n".join(en_urls) + "\n</urlset>")
    (SITE / "sitemap.xml").write_text(merged, encoding="utf-8")


def copy_to_docs() -> None:
    for item in DOCS.iterdir():
        if item.name in KEEP_IN_DOCS:
            continue
        shutil.rmtree(item) if item.is_dir() else item.unlink()
    for item in SITE.iterdir():
        dest = DOCS / item.name
        shutil.copytree(item, dest) if item.is_dir() else shutil.copy2(item, dest)
    (DOCS / ".nojekyll").touch()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--docs", action="store_true", help="copy the built site into docs/")
    args = parser.parse_args()

    render(FR)
    sync_shared_files()
    render(EN)
    shutil.rmtree(SITE / "en", ignore_errors=True)
    shutil.copytree(EN / "_site", SITE / "en")
    add_hreflang(page_paths())
    merge_sitemaps()
    if args.docs:
        copy_to_docs()
    print(f"Website built in {SITE}" + (f" and copied to {DOCS}" if args.docs else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
