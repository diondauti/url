"""Tests for the browser extension (extension/) and for what goes to the Chrome Web Store (webstore/).

The extension is the link checker of the website in the popup of a toolbar button. These tests check
that it really is the same checker (the same files, the same words, the same numbers), that it asks
Chrome for no more than it needs, that its own two scripts never request, open or keep a link, and
that the package holds exactly the files of extension/. The two scripts are run with Node.js against
a stand-in for the browser; those tests are skipped on a computer that does not have Node.js.
Nothing touches the network.

tests/extension_in_chrome.js checks the same extension in a real Chrome. It is run by hand.

Run from the repository root:  pytest
"""

import html as html_text
import json
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path
from urllib.parse import quote

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))     # so that "src" can be imported

from src import build_extension  # noqa: E402
from src.model import SHIPPED_FEATURES  # noqa: E402

EXTENSION = ROOT / "extension"
SITE = ROOT / "site"
STORE = ROOT / "webstore"
WEBSITE = "https://diondauti.github.io/url/site/"

# Each popup page: its language, the page of the website whose checker it is, and the popup in the other language.
POPUPS = {"popup.html": ("en", "index.html", "popup-sq.html"), "popup-sq.html": ("sq", "index-sq.html", "popup.html")}
CHECKER_SCRIPTS = ["model.js", "suffixes.js", "features.js", "tested.js", "checker.js"]     # in the order the popup loads them
OWN_SCRIPTS = ["popup.js", "background.js"]                                                 # written for the extension
ICON_SIZES = (16, 32, 48, 128)
# Every file of the extension. A file that is not listed here would be packed and sent to the store unnoticed.
FILES = sorted(build_extension.SHARED + OWN_SCRIPTS + ["manifest.json", "popup.css", "popup.html", "popup-sq.html", "tested.js"]
               + [f"icons/icon-{size}.png" for size in ICON_SIZES])
# Parts of the website's page that the popup leaves out: the example links, the two boxes further down the
# page, and "change one thing". checker.js looks for them and goes on without them.
SITE_ONLY_HOOKS = {"data-url", "data-ways-box", "data-ways-title", "data-ways", "data-short", "data-before-box", "data-before",
                   "data-lab", "data-lab-sub", "data-edit", "data-trail", "data-trail-text", "data-undo"}

MENU_ID = "check-link"
TAB_ADDRESS = "https://docs.example.org/3/library/"
HANDED_LINK = "http://login.account-check.example.net/login?next=home&x=<b>"
TYPED_LINK = "typed-by-hand.example.org/page"


def manifest() -> dict:
    return json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))


def read(name: str) -> str:
    return (EXTENSION / name).read_text(encoding="utf-8")


def block(html: str, block_id: str) -> str:
    """The text of one JSON block of a page, exactly as the page carries it."""
    return re.search(rf'(?s)<script type="application/json" id="{block_id}">(.*?)</script>', html).group(1)


def popup_words(page: str) -> dict:
    return json.loads(block(read(page), "popup-text"))


def in_address(text: str) -> str:
    """Text as encodeURIComponent() of JavaScript writes it into an address."""
    return quote(text, safe="-_.!~*'()")


def fetched_by(html: str) -> list:
    """Every address that a browser asks for by itself when it shows the page."""
    found = []
    for tag, attributes in re.findall(r"<(script|img|iframe|source|video|audio|embed|object|link|form)\b([^>]*)>", html):
        named = dict(re.findall(r'([a-z-]+)="([^"]*)"', attributes))
        if tag == "link":
            if named.get("rel") != "alternate":             # the other language is a link, not a download
                found.append(named["href"])
        else:
            found += [named[name] for name in ("src", "srcset", "data", "poster", "action") if name in named]
    return found


def png_header(path: Path) -> tuple:
    """Width, height, bits for each colour and colour type of a PNG file (colour type 2 is colour without transparency)."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR", path.name
    return struct.unpack(">IIBB", data[16:26])


def sentence_about_our_links(language: str) -> str:
    """What the popup says about the links we collected, with the numbers of tested.js filled in the way popup.js does it."""
    numbers = json.loads(re.search(r"window\.PHISH_TESTED = (.*);\s*$", read("tested.js"), re.S).group(1))
    page = next(page for page, (code, _, _) in POPUPS.items() if code == language)
    return popup_words(page)["tested"].format(
        urls=f"{numbers['urls']:,}", caught=f"{numbers['caught'] * 100:.1f}%", caughtRange=f"{numbers['caughtGiveOrTake'] * 100:.1f}",
        flagged=f"{numbers['flagged'] * 100:.1f}%", flaggedRange=f"{numbers['flaggedGiveOrTake'] * 100:.1f}")


# ----------------------------------------------------------------------------- what the extension asks Chrome for

def test_manifest_asks_for_two_permissions_and_nothing_else():
    """activeTab: the address of the tab, at the moment the button is pressed. contextMenus: the right-click item.
    Neither makes Chrome warn at installation. No access to websites, no script inside pages, nothing optional."""
    data = manifest()
    assert data["manifest_version"] == 3
    assert data["permissions"] == ["activeTab", "contextMenus"]
    assert set(data) == {"manifest_version", "name", "version", "description", "homepage_url", "icons", "action", "background",
                         "permissions", "content_security_policy"}, "a new key in manifest.json: does the extension ask for more now?"
    assert data["background"] == {"service_worker": "background.js"}
    assert data["action"]["default_popup"] == "popup.html"
    assert set(data["action"]) == {"default_title", "default_popup", "default_icon"}


def test_manifest_fits_the_limits_of_the_chrome_web_store():
    data = manifest()
    assert 0 < len(data["name"]) <= 75
    assert 0 < len(data["description"]) <= 132
    numbers = data["version"].split(".")
    assert 1 <= len(numbers) <= 4 and all(number.isdigit() and str(int(number)) == number and int(number) <= 65535 for number in numbers)
    assert any(int(number) for number in numbers)
    assert data["homepage_url"] == WEBSITE


def test_manifest_lets_the_pages_load_their_own_files_and_nothing_else():
    policy = manifest()["content_security_policy"]
    assert set(policy) == {"extension_pages"}
    rules = dict(rule.strip().split(" ", 1) for rule in policy["extension_pages"].split(";"))
    assert rules == {"default-src": "'none'", "script-src": "'self'", "style-src": "'self'", "font-src": "'self'", "img-src": "'self'",
                     "connect-src": "'none'", "object-src": "'none'", "form-action": "'none'", "base-uri": "'none'"}


def test_icons_are_pictures_of_the_sizes_the_manifest_names():
    Image = pytest.importorskip("PIL.Image")
    data = manifest()
    assert data["icons"] == {str(size): f"icons/icon-{size}.png" for size in ICON_SIZES}
    assert set(data["action"]["default_icon"].items()) <= set(data["icons"].items())
    for size in ICON_SIZES:
        with Image.open(EXTENSION / data["icons"][str(size)]) as icon:
            assert icon.format == "PNG" and icon.size == (size, size), size
            drawn = icon.convert("RGBA").getchannel("A").getbbox()
        # The store asks for 96 x 96 pixels of drawing inside the 128-pixel icon, with 16 clear pixels on each side.
        assert drawn == ((16, 16, 112, 112) if size == 128 else (0, 0, size, size)), size


# ----------------------------------------------------------------------------- the same checker as the website

def test_extension_holds_the_listed_files_and_no_other():
    assert build_extension.packed_files() == FILES


@pytest.mark.parametrize("name", build_extension.SHARED)
def test_checker_files_are_the_files_of_the_website(name):
    assert (EXTENSION / name).read_bytes() == (SITE / name).read_bytes(), f"{name} differs from site/{name}: run `python src/build_extension.py`"


def test_building_again_changes_nothing(tmp_path, monkeypatch):
    """extension/ and the package are what src/build_extension.py makes today from site/ and model_info.json."""
    if not (ROOT / "model_info.json").exists():
        pytest.skip("train.py has not been run")
    copy = tmp_path / "extension"
    shutil.copytree(EXTENSION, copy)
    monkeypatch.setattr(build_extension, "EXTENSION_DIR", copy)
    monkeypatch.setattr(build_extension, "STORE_DIR", tmp_path / "webstore")
    monkeypatch.setattr(sys, "argv", ["build_extension.py"])
    assert build_extension.main() == 0

    assert build_extension.packed_files() == FILES
    for name in FILES:
        assert (copy / name).read_bytes() == (EXTENSION / name).read_bytes(), f"{name} is out of date: run `python src/build_extension.py`"
    with zipfile.ZipFile(build_extension.package_path()) as built, zipfile.ZipFile(STORE / build_extension.package_path().name) as kept:
        assert built.namelist() == kept.namelist()
        assert all(built.read(name) == kept.read(name) for name in built.namelist())


def test_numbers_file_holds_the_scores_of_the_saved_model():
    info_file = ROOT / "model_info.json"
    if not info_file.exists():
        pytest.skip("train.py has not been run")
    assert read("tested.js") == build_extension.tested_js()
    numbers = json.loads(re.search(r"window\.PHISH_TESTED = (.*);\s*$", read("tested.js"), re.S).group(1))
    fresh = json.loads(info_file.read_text(encoding="utf-8"))["fresh"]
    assert numbers == {"urls": fresh["urls"], "caught": fresh["main"]["recall"], "caughtGiveOrTake": fresh["main"]["recall_give_or_take"],
                       "flagged": fresh["main"]["false_positive_rate"], "flaggedGiveOrTake": fresh["main"]["false_positive_rate_give_or_take"]}
    assert 0 < numbers["flagged"] < numbers["caught"] < 1 and numbers["urls"] > 1000


@pytest.mark.parametrize("page", POPUPS)
def test_popup_says_about_our_own_links_what_the_website_says(page):
    """The sentence is put together in the popup from model_info.json. The website has it from the notebook run."""
    language, site_page, _ = POPUPS[page]
    assert sentence_about_our_links(language) in (SITE / site_page).read_text(encoding="utf-8")


# ----------------------------------------------------------------------------- the two popup pages

@pytest.mark.parametrize("page", POPUPS)
def test_popup_pages_load_the_checker_and_nothing_from_outside(page):
    html = read(page)
    language, site_page, other = POPUPS[page]
    assert f'<html lang="{language}">' in html
    assert re.findall(r'<script src="([^"]+)"></script>', html) == ["popup.js"]                  # at once: it picks the language before anything is drawn
    assert re.findall(r'<script defer src="([^"]+)"></script>', html) == CHECKER_SCRIPTS
    assert html.index('<script src="popup.js">') < html.index("<script defer")

    # The policy of the manifest refuses anything written into the page itself, so there must be none.
    assert not re.search(r"<script(?![^>]*\bsrc=)(?![^>]*application/json)", html)
    assert "<style" not in html and not re.search(r"<[^>]*\sstyle\s*=", html) and not re.search(r"<[^>]*\son[a-z]+\s*=", html)

    addresses = fetched_by(html)
    assert set(CHECKER_SCRIPTS) | {"popup.js", "style.css", "popup.css"} <= set(addresses)
    for address in addresses:
        assert not re.match(r"[a-z][a-z0-9+.\-]*:|//", address, re.I), address
        assert (EXTENSION / address).is_file(), address

    # One link leads out of the extension, and only when it is pressed: the project website in this language, in a new tab.
    website = WEBSITE if site_page == "index.html" else WEBSITE + site_page
    assert re.findall(r'href="([a-z][a-z0-9+.\-]*:[^"]*)"', html, re.I) == [website]
    assert f'<a href="{website}" target="_blank" rel="noopener noreferrer">' in html
    assert (SITE / site_page).is_file() and manifest()["homepage_url"] == WEBSITE
    other_language = POPUPS[other][0]
    assert f'<a class="language" href="{other}" lang="{other_language}" hreflang="{other_language}">' in html


@pytest.mark.parametrize("page", POPUPS)
def test_popup_pages_hold_the_words_and_the_places_the_checker_needs(page):
    html = read(page)
    _, site_page, _ = POPUPS[page]
    assert block(html, "checker-text") == block((SITE / site_page).read_text(encoding="utf-8"), "checker-text")

    code = read("checker.js")
    hooks = set(re.findall(r"\[(data-[a-z-]+)\]", code))
    assert SITE_ONLY_HOOKS <= hooks
    for hook in hooks - SITE_ONLY_HOOKS:                      # every element the checker looks up and cannot do without
        assert f" {hook}" in html, hook
    for skipped in ("if (!waysBox) return;", "if (!beforeBox) return;", "if (!lab) return;", "if (lab) {"):      # and it goes on without the parts left out
        assert skipped in code, skipped
    for needed in ('class="ask"', 'class="field"', 'id="link"', 'class="clear"', 'class="problem"', 'class="result" hidden',
                   'class="estimate"', 'class="scale"', 'class="plate"', 'class="pushes"', 'class="trust"'):
        assert needed in html, needed
    for needed in ('id="popup-text"', " data-label", " data-tested", 'class="language"'):       # what popup.js looks up
        assert needed in html, needed
    assert '<input id="link" name="link" type="text"' in html and ' value=""' in html             # no link is filled in beforehand
    label = re.search(r'<label for="link" data-label>([^<]*)</label>', html).group(1)             # what the field is called before popup.js has run
    assert html_text.unescape(label) == popup_words(page)["labelLink"]


def test_popup_is_the_same_page_in_two_languages():
    english, albanian = (read(page) for page in POPUPS)
    for same in (r'\bid="([^"]+)"', r'class="([^"]+)"', r"\s(data-[a-z-]+)", r'<script[^>]*src="([^"]+)"', r'<link rel="stylesheet" href="([^"]+)"'):
        assert re.findall(same, english) and re.findall(same, english) == re.findall(same, albanian), same
    words = [popup_words(page) for page in POPUPS]
    assert set(words[0]) == set(words[1]) == {"labelTab", "labelLink", "tested", "menu"}
    for language_words in words:
        assert all(isinstance(text, str) and text.strip() for text in language_words.values())
        assert set(re.findall(r"\{(\w+)\}", language_words["tested"])) == {"urls", "caught", "caughtRange", "flagged", "flaggedRange"}
    assert words[0] != words[1]


def test_popup_stylesheet_loads_nothing():
    css = read("popup.css")
    assert "@import" not in css and "url(" not in css


# ----------------------------------------------------------------------------- the two scripts of the extension, read

@pytest.mark.parametrize("script", OWN_SCRIPTS)
def test_own_scripts_never_request_or_open_anything(script):
    """The safety rule of the project holds in the extension too: an address is text only."""
    code = read(script)
    for forbidden in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource", "window.open", ".href", ".src",
                      "innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "import(", "importScripts", "eval(", "new Function",
                      "new Image", "sessionStorage", "document.cookie", "indexedDB", "postMessage", "sendMessage", "executeScript",
                      "tabs.create", "tabs.update", "chrome.storage", "chrome.scripting", "chrome.cookies", "chrome.history", "chrome.webRequest"):
        assert forbidden not in code, forbidden


def test_own_scripts_use_the_parts_of_chrome_that_the_manifest_covers():
    used = {script: set(re.findall(r"\b(?:chrome|extension)\.(\w+)\.(\w+)", read(script))) for script in OWN_SCRIPTS}
    assert used["background.js"] == {("runtime", "onInstalled"), ("contextMenus", "removeAll"), ("contextMenus", "create"),
                                     ("contextMenus", "onClicked"), ("windows", "create")}
    assert used["popup.js"] == {("runtime", "id"), ("runtime", "lastError"), ("contextMenus", "update"), ("tabs", "query")}


def test_popup_script_keeps_the_language_and_nothing_else():
    code = read("popup.js")
    assert re.findall(r"localStorage\.(\w+)\(([^)]*)\)", code) == [("getItem", '"language"'), ("setItem", '"language", choice')]
    assert code.count("localStorage") == 2
    assert "localStorage" not in read("background.js")
    # The page changes its own address in two places only: to its other language.
    assert re.findall(r"location\.(\w+)", code).count("replace") == 2 and set(re.findall(r"location\.(\w+)", code)) == {"hash", "replace"}
    assert re.search(r'var PAGES = \{ en: "popup\.html", sq: "popup-sq\.html" \};', code)


def test_menu_item_is_named_in_the_words_of_the_popup():
    code = read("background.js")
    assert f'var MENU_ID = "{MENU_ID}";' in code and f'var MENU_ID = "{MENU_ID}";' in read("popup.js")
    titles = dict(re.findall(r'^\s*(en|sq): "([^"]+)",$', code, re.M))
    assert titles == {"en": popup_words("popup.html")["menu"], "sq": popup_words("popup-sq.html")["menu"]}


# ----------------------------------------------------------------------------- the two scripts of the extension, run

# Runs background.js against a stand-in for Chrome and prints what it asked Chrome to do.
BACKGROUND_SCRIPT = """
const fs = require("fs"), path = require("path"), vm = require("vm");
const code = fs.readFileSync(path.join(process.argv[2], "background.js"), "utf8");
const cases = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const results = cases.map(given => {
  const calls = [], listeners = {};
  const chrome = {
    runtime: { onInstalled: { addListener: listener => { listeners.installed = listener; } } },
    contextMenus: {
      removeAll: done => { calls.push(["removeAll"]); done(); },
      create: item => { calls.push(["create", item]); },
      onClicked: { addListener: listener => { listeners.clicked = listener; } },
    },
    windows: { create: asked => { calls.push(["window", asked]); } },
  };
  vm.runInNewContext(code, { chrome: chrome, self: { navigator: { language: given.browserLanguage } } }, { filename: "background.js" });
  if (given.install) listeners.installed({ reason: "install" });
  (given.clicks || []).forEach(click => listeners.clicked(click, { id: 1 }));
  return calls;
});
process.stdout.write(JSON.stringify(results));
"""

# Runs popup.js against a stand-in for the page and for Chrome, and prints what the page then shows and what was asked of Chrome.
POPUP_SCRIPT = """
const fs = require("fs"), path = require("path"), vm = require("vm");
const folder = process.argv[2];
const code = fs.readFileSync(path.join(folder, "popup.js"), "utf8");
const cases = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));

function element(given) {
  const listeners = {}, classes = new Set();
  return Object.assign({
    textContent: "", value: "", focused: 0, events: [], attributes: {}, classes: classes,
    classList: { add: name => classes.add(name), remove: name => classes.delete(name), contains: name => classes.has(name) },
    getAttribute(name) { return this.attributes[name]; },
    addEventListener(type, listener) { (listeners[type] = listeners[type] || []).push(listener); },
    dispatchEvent(event) { this.events.push({ type: event.type, inputType: event.inputType }); this.fire(event.type, event); return true; },
    focus() { this.focused += 1; },
    fire(type, event) { (listeners[type] || []).forEach(listener => listener(event)); },
  }, given);
}

const results = cases.map(given => {
  const html = fs.readFileSync(path.join(folder, given.page), "utf8");
  const albanian = given.page === "popup-sq.html";
  const root = element({ lang: albanian ? "sq" : "en" });
  const input = element({}), clear = element({}), tested = element({});
  const label = element({ textContent: /<label for="link" data-label>([^<]*)<\\/label>/.exec(html)[1] });
  const other = element({ attributes: albanian ? { lang: "en", href: "popup.html" } : { lang: "sq", href: "popup-sq.html" } });
  const byId = { "popup-text": element({ textContent: /<script type="application\\/json" id="popup-text">([\\s\\S]*?)<\\/script>/.exec(html)[1] }), link: input };
  const bySelector = { "[data-label]": label, ".clear": clear, "[data-tested]": tested, ".language": other };
  const onDocument = {}, kept = Object.assign({}, given.kept);
  const calls = { replaced: [], menu: [], asked: [], closed: 0 };
  const window = {
    location: { hash: given.hash || "", replace: address => { calls.replaced.push(address); } },
    navigator: { language: given.browserLanguage || "en-US" },
    localStorage: { getItem: key => (key in kept ? kept[key] : null), setItem: (key, value) => { kept[key] = String(value); } },
    PHISH_TESTED: given.tested,
    close: () => { calls.closed += 1; },
  };
  if (!given.outsideChrome) {
    window.chrome = {
      runtime: { id: "abcdefghijklmnopabcdefghijklmnop", lastError: undefined },
      contextMenus: { update: (id, change, done) => { calls.menu.push([id, change]); if (done) done(); } },
      tabs: {
        query: (wanted, done) => {
          calls.asked.push(wanted);
          if (given.tabError) window.chrome.runtime.lastError = { message: given.tabError };
          done(given.tabError ? undefined : given.tabs);
          window.chrome.runtime.lastError = undefined;
        },
      },
    };
  }
  const document = {
    documentElement: root,
    getElementById: id => byId[id] || null,
    querySelector: selector => bySelector[selector] || null,
    addEventListener: (type, listener) => { (onDocument[type] = onDocument[type] || []).push(listener); },
  };
  class InputEvent { constructor(type, more) { this.type = type; Object.assign(this, more); } }
  vm.runInNewContext(code, { window: window, document: document, InputEvent: InputEvent }, { filename: "popup.js" });
  (onDocument.DOMContentLoaded || []).forEach(listener => listener({}));
  (given.then || []).forEach(step => {
    if ("type" in step) { input.value = step.type; input.fire("input", { type: "input" }); }
    if (step.clear) { input.value = ""; clear.fire("click", {}); }
    if (step.otherLanguage) other.fire("click", { preventDefault() {} });
    if (step.key) (onDocument.keydown || []).forEach(listener => listener({ key: step.key, defaultPrevented: false }));
  });
  return { field: input.value, label: label.textContent, tested: tested.textContent, classes: Array.from(root.classes).sort(), focused: input.focused,
           events: input.events, replaced: calls.replaced, menu: calls.menu, asked: calls.asked, closed: calls.closed, kept: kept };
});
process.stdout.write(JSON.stringify(results));
"""


def run_with_node(tmp_path_factory, script: str, cases: dict) -> dict:
    """The results of the cases, by name. Skips the test on a computer without Node.js."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed, so the JavaScript cannot be run here")
    folder = tmp_path_factory.mktemp("extension")
    (folder / "run.js").write_text(script, encoding="utf-8")
    (folder / "cases.json").write_text(json.dumps(list(cases.values())), encoding="utf-8")
    done = subprocess.run([node, str(folder / "run.js"), str(EXTENSION), str(folder / "cases.json")],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    return dict(zip(cases, json.loads(done.stdout)))


@pytest.fixture(scope="module")
def menu(tmp_path_factory) -> dict:
    return run_with_node(tmp_path_factory, BACKGROUND_SCRIPT, {
        "installed": {"browserLanguage": "en-US", "install": True},
        "installed in Albanian": {"browserLanguage": "sq-AL", "install": True},
        "link chosen": {"browserLanguage": "en-US", "clicks": [{"menuItemId": MENU_ID, "linkUrl": HANDED_LINK, "pageUrl": "https://www.example.com/"}]},
        "something else chosen": {"browserLanguage": "en-US", "clicks": [{"menuItemId": "another-item", "linkUrl": HANDED_LINK}, {"menuItemId": MENU_ID}]},
    })


@pytest.fixture(scope="module")
def popup(tmp_path_factory) -> dict:
    tab = [{"id": 7, "url": TAB_ADDRESS}]
    handed = "#window&link=" + in_address(HANDED_LINK)
    numbers = json.loads(re.search(r"window\.PHISH_TESTED = (.*);\s*$", read("tested.js"), re.S).group(1))
    return run_with_node(tmp_path_factory, POPUP_SCRIPT, {
        "on a tab": {"page": "popup.html", "tabs": tab, "tested": numbers},
        "on a tab, Albanian page": {"page": "popup-sq.html", "kept": {"language": "sq"}, "tabs": tab, "tested": numbers},
        "browser in Albanian": {"page": "popup.html", "browserLanguage": "sq-AL", "tabs": tab},
        "browser in Albanian, link handed over": {"page": "popup.html", "browserLanguage": "sq", "hash": handed, "tabs": tab},
        "English chosen before": {"page": "popup.html", "browserLanguage": "sq-AL", "kept": {"language": "en"}, "tabs": tab},
        "English chosen before, Albanian page": {"page": "popup-sq.html", "kept": {"language": "en"}, "tabs": tab},
        "link handed over": {"page": "popup.html", "hash": handed, "tabs": tab, "then": [{"key": "Escape"}]},
        "window without a link": {"page": "popup.html", "hash": "#window", "tabs": tab},
        "damaged address": {"page": "popup.html", "hash": "#link=%E0%A4%A", "tabs": tab},
        "settings page": {"page": "popup.html", "tabs": [{"id": 7, "url": "chrome://extensions/"}]},
        "file on the computer": {"page": "popup.html", "tabs": [{"id": 7, "url": "file:///home/someone/notes.html"}]},
        "address not given": {"page": "popup.html", "tabs": [{"id": 7}]},
        "no tab": {"page": "popup.html", "tabs": []},
        "Chrome refuses": {"page": "popup.html", "tabError": "No current window"},
        "not in Chrome": {"page": "popup.html", "outsideChrome": True},
        "typed over": {"page": "popup.html", "tabs": tab, "then": [{"type": TYPED_LINK}]},
        "typed over and back": {"page": "popup.html", "tabs": tab, "then": [{"type": TYPED_LINK}, {"type": TAB_ADDRESS}, {"key": "Escape"}]},
        "cleared": {"page": "popup.html", "tabs": tab, "then": [{"clear": True}]},
        "other language": {"page": "popup.html", "tabs": tab, "then": [{"otherLanguage": True}]},
        "other language, typed link": {"page": "popup.html", "tabs": tab, "then": [{"type": TYPED_LINK}, {"otherLanguage": True}]},
        "other language, in a window": {"page": "popup-sq.html", "kept": {"language": "sq"}, "hash": handed, "then": [{"otherLanguage": True}]},
    })


def test_menu_item_is_made_once_for_links_only(menu):
    for case, language in (("installed", "en"), ("installed in Albanian", "sq")):
        title = popup_words("popup.html" if language == "en" else "popup-sq.html")["menu"]
        assert menu[case] == [["removeAll"], ["create", {"id": MENU_ID, "title": title, "contexts": ["link"]}]]


def test_menu_item_opens_a_page_of_the_extension_and_never_the_link(menu):
    (kind, asked), = menu["link chosen"]
    assert kind == "window"
    assert asked["url"] == "popup.html#window&link=" + in_address(HANDED_LINK)      # the link is text behind the "#" of the extension's own page
    assert asked["type"] == "popup" and 320 <= asked["width"] <= 800 and 400 <= asked["height"] <= 900
    assert set(asked) == {"url", "type", "width", "height", "focused"}
    assert menu["something else chosen"] == []                                      # another item, or no link: nothing happens


def test_popup_shows_the_address_of_the_tab_it_was_opened_on(popup):
    for case, page in (("on a tab", "popup.html"), ("on a tab, Albanian page", "popup-sq.html")):
        seen, words = popup[case], popup_words(page)
        assert seen["field"] == TAB_ADDRESS and seen["label"] == words["labelTab"]
        assert seen["events"] == [{"type": "input", "inputType": "insertFromPaste"}]       # the checker is told, and answers at once
        assert seen["asked"] == [{"active": True, "currentWindow": True}]
        assert seen["classes"] == [] and seen["replaced"] == [] and seen["focused"] == 0 and seen["closed"] == 0
        assert seen["menu"] == [[MENU_ID, {"title": words["menu"]}]]                      # the right-click item speaks the language of the popup
        assert seen["tested"] == sentence_about_our_links(POPUPS[page][0])
    assert popup["on a tab"]["kept"] == {}                                               # nothing is kept unless a language is chosen


def test_popup_opens_in_the_language_of_the_browser_until_one_is_chosen(popup):
    handed = "#window&link=" + in_address(HANDED_LINK)
    assert popup["browser in Albanian"]["replaced"] == ["popup-sq.html"]
    assert popup["browser in Albanian, link handed over"]["replaced"] == ["popup-sq.html" + handed]      # the link goes along
    assert popup["English chosen before, Albanian page"]["replaced"] == ["popup.html"]
    for case in ("browser in Albanian", "browser in Albanian, link handed over", "English chosen before, Albanian page"):
        seen = popup[case]                                   # the page is about to be replaced: it does nothing else
        assert seen["field"] == "" and seen["asked"] == [] and seen["menu"] == [] and seen["classes"] == []
    stays = popup["English chosen before"]
    assert stays["replaced"] == [] and stays["field"] == TAB_ADDRESS


def test_popup_shows_a_link_that_was_handed_over_without_asking_for_the_tab(popup):
    seen = popup["link handed over"]
    assert seen["field"] == HANDED_LINK and seen["label"] == popup_words("popup.html")["labelLink"]
    assert seen["events"] == [{"type": "input", "inputType": "insertFromPaste"}]
    assert seen["asked"] == [] and seen["classes"] == ["in-window"]
    assert seen["closed"] == 1                               # Escape closes a window of its own
    empty = popup["window without a link"]
    assert empty["field"] == "" and empty["asked"] == [] and empty["focused"] == 1 and empty["classes"] == ["in-window"]
    damaged = popup["damaged address"]                       # an address that cannot be decoded is not a link: the tab is used
    assert damaged["field"] == TAB_ADDRESS and damaged["classes"] == []


def test_popup_fills_in_web_addresses_only(popup):
    link_label = popup_words("popup.html")["labelLink"]
    for case in ("settings page", "file on the computer", "address not given", "no tab", "Chrome refuses", "not in Chrome"):
        seen = popup[case]
        assert seen["field"] == "" and seen["events"] == [], case
        assert seen["focused"] == 1 and seen["label"] == link_label and seen["classes"] == [], case       # ready for a link to be typed
    assert popup["not in Chrome"]["asked"] == [] and popup["not in Chrome"]["menu"] == []


def test_popup_label_says_whether_the_field_holds_the_address_of_the_tab(popup):
    words = popup_words("popup.html")
    assert popup["typed over"]["label"] == words["labelLink"] and popup["typed over"]["field"] == TYPED_LINK
    assert popup["typed over and back"]["label"] == words["labelTab"]
    assert popup["typed over and back"]["closed"] == 0       # Escape is left to Chrome in the popup of the button
    assert popup["cleared"]["label"] == words["labelLink"] and popup["cleared"]["field"] == ""


def test_choosing_the_other_language_keeps_the_choice_and_a_typed_link(popup):
    plain = popup["other language"]
    assert plain["kept"] == {"language": "sq"}
    assert plain["replaced"] == ["popup-sq.html"]            # the address of the tab is read again there
    typed = popup["other language, typed link"]
    assert typed["kept"] == {"language": "sq"} and typed["replaced"] == ["popup-sq.html#link=" + in_address(TYPED_LINK)]
    window = popup["other language, in a window"]
    assert window["kept"] == {"language": "en"} and window["replaced"] == ["popup.html#window&link=" + in_address(HANDED_LINK)]
    for seen in popup.values():                              # the page only ever moves to one of its own two pages
        assert all(re.fullmatch(r"popup(-sq)?\.html(#.*)?", address) for address in seen["replaced"])
        assert set(seen["kept"]) <= {"language"}


@pytest.mark.parametrize("script", OWN_SCRIPTS + ["../tests/extension_in_chrome.js"])
def test_scripts_are_valid_javascript(script):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed, so the JavaScript cannot be checked here")
    done = subprocess.run([node, "--check", str((EXTENSION / script).resolve())], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


# ----------------------------------------------------------------------------- what goes to the Chrome Web Store

def test_package_holds_the_files_of_the_extension_and_nothing_else():
    packages = sorted(path.name for path in STORE.glob("*.zip"))
    assert packages == [f"gone-phishing-{manifest()['version']}.zip"], "run `python src/build_extension.py`"
    with zipfile.ZipFile(STORE / packages[0]) as archive:
        assert archive.testzip() is None
        assert archive.namelist() == FILES                   # manifest.json at the top, where the store looks for it
        for name in FILES:
            assert archive.read(name) == (EXTENSION / name).read_bytes(), f"{name}: run `python src/build_extension.py`"


def test_store_pictures_have_the_sizes_the_store_asks_for():
    shots = sorted(STORE.glob("screenshot-*.png"))
    assert 1 <= len(shots) <= 5
    for shot in shots:
        assert png_header(shot) == (1280, 800, 8, 2), shot.name          # 24-bit colour, no transparency
    assert png_header(STORE / "promo-small.png") == (440, 280, 8, 2)


def test_listing_text_agrees_with_the_extension():
    listing = (STORE / "listing.md").read_text(encoding="utf-8")
    data = manifest()
    assert data["name"] in listing and data["description"] in listing
    assert f"gone-phishing-{data['version']}.zip" in listing
    assert WEBSITE in listing and WEBSITE + "privacy.html" in listing
    for permission in data["permissions"]:
        assert f"`{permission}`" in listing, permission
    assert sentence_about_our_links("en") in listing                  # the numbers in the description are the ones the popup shows
    assert f"{len(SHIPPED_FEATURES)} measurements" in listing
    for shot in sorted(STORE.glob("*.png")):
        assert shot.name in listing, shot.name


@pytest.mark.parametrize("page,other", [("privacy.html", "privacy-sq.html"), ("privacy-sq.html", "privacy.html")])
def test_privacy_page_names_every_permission_and_loads_only_the_stylesheet(page, other):
    html = (SITE / page).read_text(encoding="utf-8")
    permissions = manifest()["permissions"]
    assert re.findall(r"<dt><code>(\w+)</code></dt>", html) == permissions        # a permission added later has to be explained here first
    assert "<script" not in html and not re.search(r"<[^>]*\son[a-z]+\s*=", html)
    policy = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', html).group(1)
    rules = dict(rule.strip().split(" ", 1) for rule in policy.split(";"))
    assert rules["default-src"] == "'none'" and "script-src" not in rules and "connect-src" not in rules
    assert rules["style-src"] == "'self'" and rules["font-src"] == "'self'" and rules["form-action"] == "'none'"
    assert [address for address in fetched_by(html) if not address.startswith("data:")] == ["style.css"]
    assert f'<a class="language" href="{other}"' in html and f'<link rel="alternate" hreflang="{"sq" if page == "privacy.html" else "en"}" href="{other}">' in html
