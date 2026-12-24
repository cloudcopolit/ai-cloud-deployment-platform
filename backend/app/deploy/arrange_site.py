"""Sorts the files of a static site for publishing. Runs with plain Python inside the customer's
build, which gets this file as text (see BUILDSPEC): standard library only.

    python3 arrange_site.py <site> <release>   ->  prints the name of the release's folder
"""

import hashlib
import json
import pathlib
import re
import shutil
import sys

# index-4f2a1b3c.js, main.9a8b7c6d5e.chunk.css: a changed file gets another name, so browsers may
# keep it. The hash needs a digit and a letter: hero-background.png must not be kept for a year.
HASHED = re.compile(
    r"[.-](?=[^./]*\d)(?=[^./]*[A-Za-z])[0-9A-Za-z_-]{8,}(\.chunk|\.min)?"
    r"\.(js|mjs|css|map|wasm|woff2?|ttf|png|jpe?g|gif|svg|webp|avif|ico|mp4|webm)$"
)
NOT_FOUND = (
    '<!doctype html><html lang="en"><meta charset="utf-8"><title>Page not found</title>'
    '<meta name="viewport" content="width=device-width"><h1>Page not found</h1>'
    '<p><a href="/">Go to the home page</a></p></html>\n'
)
# Not a page that somebody visits: messages of errors, proofs for search engines, and what a library
# opens in a hidden frame. The image of nginx has a 50x.html next to every application.
SPECIAL = re.compile(
    r"^(index|200|offline|[45]\d[\dx]|google[0-9a-f]{8,}|yandex_[0-9a-f]+|silent-[\w-]+)\.html$"
)


def _public(path: pathlib.Path, site: pathlib.Path) -> bool:
    hidden = (p for p in path.relative_to(site).parts if p.startswith(".") and p != ".well-known")
    return not path.is_symlink() and not any(hidden)


def arrange(site: pathlib.Path, release: pathlib.Path) -> dict:
    files = sorted(p for p in site.rglob("*") if p.is_file() and _public(p, site))
    digest = hashlib.sha256()
    pages = 0
    for path in files:
        name = path.relative_to(site).as_posix()
        digest.update(f"{name}\0{path.stat().st_size}\0".encode())
        digest.update(path.read_bytes())
        target = release / ("hashed" if HASHED.search(name) else "named") / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        if name.endswith(".html") and not SPECIAL.search(name):
            pages += 1
            folder_page = site / name[: -len(".html")] / "index.html"
            if path.name != "index.html" and not folder_page.exists():  # /about for about.html
                copy = release / "named" / folder_page.relative_to(site)
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, copy)
    for name in ("hashed", "named"):
        (release / name).mkdir(parents=True, exist_ok=True)
    if not (site / "404.html").exists():
        (release / "named" / "404.html").write_text(NOT_FOUND, encoding="utf-8")
    return {
        "folder": digest.hexdigest()[:32],
        "files": len(files),
        "bytes": sum(p.stat().st_size for p in files),
        # one page whose code reads the address, or a page for every address
        "spa": pages == 0,
    }


if __name__ == "__main__":
    source, destination = map(pathlib.Path, sys.argv[1:3])
    if not (source / "index.html").is_file():
        sys.exit("The build made no index.html, so there is nothing to show at the home page.")
    manifest = arrange(source, destination)
    (destination / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    print(manifest["folder"])
