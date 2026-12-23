"""Put the browser extension together and pack it for the Chrome Web Store.

    extension/                              the extension, ready to be loaded in Chrome ("Load unpacked")
    webstore/gone-phishing-<version>.zip    the same files as one package, for the Chrome Web Store

The extension is the link checker of the project website in the popup of a toolbar button. It has no
model and no feature code of its own: this script copies them from site/, where src/export_site.py and
the tests keep them equal to the Python code. Three things are written here:

    copies      model.js, suffixes.js, features.js, checker.js, style.css and the fonts, from site/
    tested.js   how the model did on the links we collected ourselves, from model_info.json
    the words   the "checker-text" block of popup.html and popup-sq.html, from the two pages of the website

Everything else in extension/ is written by hand: manifest.json, popup.html, popup-sq.html, popup.js,
popup.css, background.js and the icons.

Nothing here touches the network, and no link is requested, opened or resolved.

Run from the repository root, after src/export_site.py:
    python src/build_extension.py            copy, write and pack
    python src/build_extension.py --icons    draw the icons again as well (needs the package Pillow)
"""

import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = ROOT / "site"
EXTENSION_DIR = ROOT / "extension"
STORE_DIR = ROOT / "webstore"
INFO_FILE = ROOT / "model_info.json"

# Files of the website that the extension uses unchanged.
SHARED = [
    "model.js", "suffixes.js", "features.js", "checker.js", "style.css",
    "fonts/LICENCE.txt", "fonts/ubuntu-sans-web-subset.woff", "fonts/ubuntu-sans-mono-web-subset.woff",
]
# The popup in each language, and the page of the website whose checker words it shows.
PAGES = {"popup.html": "index.html", "popup-sq.html": "index-sq.html"}
WORDS_BLOCK = re.compile(r'(?s)(<script type="application/json" id="checker-text">)(.*?)(</script>)')
ICON_SIZES = (16, 32, 48, 128)
PACKED_AT = (2027, 1, 1, 0, 0, 0)          # one fixed date for every file in the package, so that packing twice gives the same package


def shown(path: Path) -> str:
    """A path as it is printed: from the repository root when it lies inside the repository."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def manifest() -> dict:
    return json.loads((EXTENSION_DIR / "manifest.json").read_text(encoding="utf-8"))


def package_path() -> Path:
    return STORE_DIR / f"gone-phishing-{manifest()['version']}.zip"


def checker_words(html: str) -> str:
    """The block of words that checker.js shows, exactly as a page carries it."""
    return WORDS_BLOCK.search(html).group(2)


def tested_numbers() -> dict:
    """What the popup says about the links we collected ourselves (notebook section 11.7), as train.py saved it."""
    info = json.loads(INFO_FILE.read_text(encoding="utf-8"))
    fresh = info["fresh"]
    return {
        "urls": fresh["urls"],
        "caught": fresh["main"]["recall"],
        "caughtGiveOrTake": fresh["main"]["recall_give_or_take"],
        "flagged": fresh["main"]["false_positive_rate"],
        "flaggedGiveOrTake": fresh["main"]["false_positive_rate_give_or_take"],
    }


def tested_js() -> str:
    return (
        "// Written by src/build_extension.py from model_info.json. Do not edit by hand.\n"
        "// How the model did on the links we collected ourselves (notebook, section 11.7): the share of the phishing\n"
        "// links it caught and the share of the legitimate links it flagged, each with its \"give or take\".\n"
        f"window.PHISH_TESTED = {json.dumps(tested_numbers(), indent=1)};\n"
    )


def packed_files() -> list:
    """Every file of the extension, as a path inside the package."""
    return sorted(str(path.relative_to(EXTENSION_DIR).as_posix()) for path in EXTENSION_DIR.rglob("*") if path.is_file())


def draw_icons() -> None:
    """The mark of the website (two uprights and the line between them, a measured length) on a dark square.

    It is drawn on a grid of 16 squares, so every edge falls on a whole pixel at every size. The 128-pixel
    icon keeps 16 clear pixels on each side, as the Chrome Web Store asks: the drawing is 96 pixels wide.
    """
    from PIL import Image, ImageDraw

    fine = 8                                                 # drawn 8 times larger, then reduced: smooth corners
    for size in ICON_SIZES:
        margin = 16 if size == 128 else 0
        drawn = size - 2 * margin                            # the drawing without its clear margin
        cell = drawn / 16 * fine                             # one square of the grid

        def box(left, top, right, bottom):
            return [left * cell, top * cell, right * cell - 1, bottom * cell - 1]

        large = Image.new("RGBA", (drawn * fine, drawn * fine), (0, 0, 0, 0))
        draw = ImageDraw.Draw(large)
        draw.rounded_rectangle(box(0, 0, 16, 16), radius=3 * cell, fill="#161b26")
        for left in (2, 12):
            draw.rectangle(box(left, 5, left + 2, 12), fill="#ffffff")      # the two uprights
        draw.rectangle(box(2, 8, 14, 9), fill="#ffffff")                    # the thin line between them
        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        # Reduced by averaging whole squares of 8 x 8, so an edge on the grid stays sharp, and reduced before
        # it is placed, so nothing runs into the margin.
        image.paste(large.resize((drawn, drawn), Image.BOX), (margin, margin))
        path = EXTENSION_DIR / "icons" / f"icon-{size}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path, optimize=True)
        print(f"drew {shown(path)}")


def main() -> int:
    if not INFO_FILE.exists():
        print("model_info.json not found. Run `python train.py` first.")
        return 1
    if "--icons" in sys.argv:
        draw_icons()

    for name in SHARED:
        target = EXTENSION_DIR / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SITE_DIR / name, target)
    print(f"copied {len(SHARED)} files from site/")

    (EXTENSION_DIR / "tested.js").write_text(tested_js(), encoding="utf-8")
    print("wrote extension/tested.js")

    for popup, page in PAGES.items():
        words = checker_words((SITE_DIR / page).read_text(encoding="utf-8"))
        path = EXTENSION_DIR / popup
        html = path.read_text(encoding="utf-8")
        assert len(WORDS_BLOCK.findall(html)) == 1, f"{popup} must hold one checker-text block"
        path.write_text(WORDS_BLOCK.sub(lambda found: found.group(1) + words + found.group(3), html), encoding="utf-8")
    print(f"copied the words of the checker into {' and '.join(PAGES)}")

    STORE_DIR.mkdir(exist_ok=True)
    package = package_path()
    for old in STORE_DIR.glob("gone-phishing-*.zip"):      # one package: the one of the version in the manifest
        old.unlink()
    with zipfile.ZipFile(package, "w") as archive:
        for name in packed_files():
            entry = zipfile.ZipInfo(name, date_time=PACKED_AT)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, (EXTENSION_DIR / name).read_bytes(), compresslevel=9)
    print(f"packed {len(packed_files())} files into {shown(package)} ({package.stat().st_size / 1024:.0f} kB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
