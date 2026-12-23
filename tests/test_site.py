"""Tests for the link checker of the website (site/*.js and the two pages). Nothing touches the network.

The website has its own copy of the feature code and of the input check, written in JavaScript
(site/features.js). These tests check that it gives the same answers as src/features.py and
src/model.py, that the data files written by src/export_site.py still belong to the current code,
and that the pages load nothing from anywhere else. The comparison runs the JavaScript with
Node.js and is skipped on a computer that does not have it.

Run from the repository root:  pytest
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))     # so that "src" can be imported

from src import export_site  # noqa: E402
from src.features import (  # noqa: E402
    BINARY_FEATURES, FEATURE_NAMES, HOST_FEATURES, LEGACY_TLDS, SUSPICIOUS_WORDS, extract_features, feature_frame, normalise_url,
)
from src.model import FEATURE_SETS, MAX_URL_LENGTH, SHIPPED_FEATURES, check_url  # noqa: E402

SITE = ROOT / "site"
PAGES = ["index.html", "index-sq.html"]
SCRIPTS = ["model.js", "suffixes.js", "features.js", "checker.js", "effects.js"]      # in the order the pages load them

# Made-up links that cover the branches of the feature code. None of them is a real phishing link.
URLS = [
    "", "   ", "example.com", "EXAMPLE.com/Path", "www.example.com", "hxxps://www[.]example[.]com/a", "//example.com/x",
    "https://www.example.com", "https://www.example.com/", "https://example.com/#", "https://example.com/?", "https://www.example.com/?a",
    "http://user:pw@www.example.co.uk:8080/a//b?x=1&y=2#frag", "http://user@example.com", "http://a@b@example.com/", "http://@example.com/",
    "http://secure-login.account-update.example.com/verify/password", "http://EXAMPLE.COM/LOGIN?next=%2Fhome%20page&bad=%zz",
    "http://a.b.c.d.e.example.com.br/", "http://example.com\\path\\x", "http://example.com/a?b#c?d#e", "\thttp://exam\nple.com/ ",
    "http://1.2.3.4/login", "http://3232235777/", "http://0xC0A80101/a", "http://192.168.1.1:99999/", "http://example.com:abc/",
    "http://example.com:/a", "http://example.com:80:90/", "example.com:8080", "http://192.0.2.10:8080/login", "http://192.0.2.10/login",
    "http://www.1.2.3.4/", "http://1.2.3/", "http://1.2.3.4.5/", "http://0x1.0x2.0x3.0x4/", "http://256.1.1.1/", "http://01.02.03.04/",
    "http://[2001:db8::1]:8080/x", "http://[::1]/", "http://[::ffff:1.2.3.4]/", "http://[1:2:3]/", "http://[fe80::1%eth0]/", "http://[::1", "http://[abc]def/",
    "http://[::1]def/", "http://[::1]:/", "http://www.[::1]:80/", "http://[www.example.com]/", "http://[a.com", "www.[a.com", "www.[a.com:80", "http://[]/",
    "http://foo.ck/", "http://www.ck/", "http://a.www.ck/", "http://city.kawasaki.jp/", "http://a.b.kawasaki.jp/", "http://a.b.c.sch.uk/", "http://x.sch.uk/",
    "http://xn--p1ai/", "http://пример.рф/путь?q=1", "http://a.xn--p1ai/", "http://xn--80akhbyknj4f.xn--p1ai/", "https://xn--bcher-kva.example/",
    "http://例え.jp/", "http://例え。jp/", "http://٣٤٥.example.com/١٢٣", "http://example.com/²³①", "http://İstanbul.example.com/",
    "http://localhost/", "http://a.b.notatld/", "http://www..example.com/", "http://example.com./", "http://.example.com/", "http://exa mple.com/",
    "http://www./", "http://www.com/", "http:///path", "http://./", "ftp://example.com/a", "mailto:someone@example.com",
]

# Text as someone might type it into the page. The page and the app have to agree on what a link is.
TYPED = URLS + [
    "hello", "hello world", "-5", "42", "42.5", "3232235777", "٣٤٥", "http://٣٤٥/", "two words.com", "line\nbreak.com",
    "exam\u2003ple.com", "\u00a0example.com\u3000", "\x1cexample.com", "\ufeffexample.com", "example.com\x00",
    "javascript:alert(1)", "MAILTO:someone@example.com", "tel:+123", "sms:123", "data:text/html,x", "file:///etc/hosts",
    "ssh://example.com", "HTTPS://Example.COM/A", "  https://docs.python.org/3/  ", "example.com:8080/x", "someone@example.com",
    "localhost", "localhost:3000", "example.c0m", "a.b", "a.bc", "a..com", ".com", "example.com.", "xn--p1ai",
    "http://", "https://", "//", "://", "http://@", "http://:80",
    "x" * (MAX_URL_LENGTH - 4) + ".com", "x" * (MAX_URL_LENGTH + 1),
    "example.com/" + "\U0001F600" * (MAX_URL_LENGTH - 12), "example.com/" + "\U0001F600" * (MAX_URL_LENGTH - 11),
]

# How each remark of check_url() in src/model.py begins, and the name the page has for it.
REMARKS = [
    ("Type a link first.", "empty"),
    ("This is longer than", "long"),
    ("A link has no spaces", "spaces"),
    ("Only web links (http:// or https://) can be scored, not ", "scheme"),
    ("Only web links (http:// or https://) can be scored.", "kind"),
    ("There is no site name", "nohost"),
    ("A number alone", "number"),
    ("This does not look like a link.", "nolink"),
]

# The kinds of segment that site/features.js cuts a link into.
SEGMENT_KINDS = {"scheme", "userinfo", "www", "subdomain", "domain", "suffix", "ip", "port", "dots", "rest"}

# Loads the site's scripts the way a page does and prints what the page would compute:
# for every link the features, the scores and the segments, and for every typed text the verdict of the input check.
NODE_SCRIPT = """
const fs = require("fs"), path = require("path"), vm = require("vm");
globalThis.window = globalThis;
for (const name of ["model.js", "suffixes.js", "features.js"]) {
  vm.runInThisContext(fs.readFileSync(path.join(process.argv[2], name), "utf8"), { filename: name });
}
const page = window.PhishFeatures;
const names = window.PHISH_MODEL.all.features.map(feature => feature.name);
const given = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const links = given.urls.map(url => {
  const read = page.extractFeatures(url);
  return {
    url: read.parts.url,
    features: names.map(name => read.features[name]),
    pieces: read.pieces,
    segments: page.segments(url),
    main: page.score("main", read.features).probability,
    first: page.score("first", read.features).probability,
    all: page.score("all", read.features).probability,
  };
});
const checks = given.typed.map(text => page.checkUrl(text));
process.stdout.write(JSON.stringify({ links: links, checks: checks, threshold: page.threshold, bands: page.scoreBands, readsPort: page.readsPort }));
"""


def js_value(name: str, text: str) -> str:
    """The text between 'window.<name> = ' and the final ';' of a file written by src/export_site.py."""
    return re.search(rf"window\.{name} = (.*);\s*$", text, re.S).group(1)


def page_text(page: str) -> str:
    return (SITE / page).read_text(encoding="utf-8")


def checker_words(html: str) -> dict:
    """The sentences that site/checker.js shows, which each page carries in its own language."""
    return json.loads(re.search(r'(?s)<script type="application/json" id="checker-text">(.*?)</script>', html).group(1))


def shape(value):
    """A block of page text without its words: what is left has to be the same in both languages."""
    if isinstance(value, dict):
        return {key: shape(inner) for key, inner in value.items()}
    if isinstance(value, list):
        return [shape(inner) for inner in value]
    return "text"


def remark_name(problem: str) -> str:
    """The page's name for a remark of check_url(), "" for no remark."""
    return next((name for start, name in REMARKS if problem.startswith(start)), "")


@pytest.fixture(scope="module")
def model() -> dict:
    return json.loads(js_value("PHISH_MODEL", (SITE / "model.js").read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def browser(tmp_path_factory) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed, so the JavaScript cannot be run here")
    folder = tmp_path_factory.mktemp("site")
    (folder / "run.js").write_text(NODE_SCRIPT, encoding="utf-8")
    (folder / "given.json").write_text(json.dumps({"urls": URLS, "typed": TYPED}), encoding="utf-8")
    done = subprocess.run([node, str(folder / "run.js"), str(SITE), str(folder / "given.json")],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def browser_rows(browser) -> list:
    return browser["links"]


# ----------------------------------------------------------------------------- the data files

def test_model_file_belongs_to_the_current_feature_code(model):
    for key, columns in FEATURE_SETS.items():           # "main" is the model the page uses, "first" and "all" are shown for comparison
        assert [entry["name"] for entry in model[key]["features"]] == columns, key
    assert [entry["name"] for entry in model["main"]["features"]] == [name for name in HOST_FEATURES if name != "has_port"]
    assert model["suspiciousWords"] == list(SUSPICIOUS_WORDS)
    assert model["legacyTlds"] == sorted(LEGACY_TLDS)
    assert model["threshold"] == 0.5
    assert model["maxUrlLength"] == MAX_URL_LENGTH
    for entry in model["main"]["features"] + model["first"]["features"] + model["all"]["features"]:
        assert entry["flag"] == (entry["name"] in BINARY_FEATURES)
        assert np.isfinite(entry["weight"])
        if not entry["flag"]:
            assert entry["scale"] > 0 and np.isfinite(entry["mean"])


def test_model_file_holds_the_score_bands_of_the_saved_model(model):
    """The sentence "of the test links that scored like this one, so many were phishing" uses these."""
    info_file = ROOT / "model_info.json"
    if not info_file.exists():
        pytest.skip("train.py has not been run")
    saved = json.loads(info_file.read_text(encoding="utf-8"))["score_bands"]
    assert model["scoreBands"] == [
        {"from": band["from"], "to": band["to"], "urls": band["urls"], "phishingShare": band["phishing_share"]} for band in saved
    ]
    assert model["scoreBands"][0]["from"] == 0 and model["scoreBands"][-1]["to"] == 1      # every score falls in a band
    for lower, upper in zip(model["scoreBands"], model["scoreBands"][1:]):
        assert lower["to"] == upper["from"]


def test_suffix_file_holds_the_rules_of_the_feature_code():
    text = js_value("PUBLIC_SUFFIXES", (SITE / "suffixes.js").read_text(encoding="utf-8"))
    rules = " ".join(json.loads(line.rstrip(" +")) for line in text.splitlines() if line.startswith('"')).split()
    assert rules == export_site.suffix_rules()
    assert {"com", "co.uk", "*.ck", "!www.ck", "рф", "xn--p1ai"} <= set(rules)


# ----------------------------------------------------------------------------- the feature code in the browser

def test_browser_code_normalises_links_like_python(browser_rows):
    for url, row in zip(URLS, browser_rows):
        assert row["url"] == normalise_url(url), url


def test_browser_code_computes_the_same_features_as_python(browser_rows):
    for url, row in zip(URLS, browser_rows):
        expected = extract_features(url)
        for name, value in zip(FEATURE_NAMES, row["features"]):
            assert value == pytest.approx(expected[name], abs=1e-9), (url, name)


def test_browser_code_gives_the_same_probabilities_as_the_exported_models(browser_rows, model):
    frame = feature_frame(URLS)
    for key in ("main", "first", "all"):
        expected = export_site.apply_numbers(model[key], frame)
        assert [row[key] for row in browser_rows] == pytest.approx(list(expected), abs=1e-9)


def test_the_model_of_the_page_gives_one_answer_however_the_address_is_written(browser, browser_rows):
    """Scheme, "www.", path and port are not read by the model of the page (notebook section 11.5). The first model read the port."""
    assert browser["readsPort"] is False
    scores = {url: row for url, row in zip(URLS, browser_rows)}
    same_site = ["example.com", "www.example.com", "https://www.example.com", "https://www.example.com/", "https://example.com/#", "example.com:8080",
                 "http://example.com:/a", "http://user@example.com", "EXAMPLE.com/Path"]
    assert all(scores[url]["main"] == pytest.approx(scores["example.com"]["main"], abs=1e-12) for url in same_site)
    assert scores["example.com:8080"]["first"] != pytest.approx(scores["example.com"]["first"], abs=1e-6)
    assert scores["http://192.0.2.10:8080/login"]["main"] == pytest.approx(scores["http://192.0.2.10/login"]["main"], abs=1e-12)


def test_browser_code_hands_on_the_threshold_and_the_bands_of_the_model_file(browser, model):
    assert browser["threshold"] == model["threshold"]
    assert browser["bands"] == model["scoreBands"]


def test_browser_code_accepts_and_refuses_the_same_text_as_the_app(browser):
    """The page and the app (check_url in src/model.py) refuse the same text, for the same reason."""
    accepted = 0
    for text, got in zip(TYPED, browser["checks"]):
        url, problem = check_url(text)
        assert got["url"] == url, text
        assert got["problem"] == remark_name(problem), text
        assert bool(got["url"]) != bool(got["problem"]), text          # a link or a remark, never both
        if got["problem"] == "scheme":
            assert f"not {got['detail']}://." in problem, text
        accepted += bool(url)
    assert {got["problem"] for got in browser["checks"]} == {name for _, name in REMARKS} | {""}    # every remark was met
    assert accepted >= 40


# ----------------------------------------------------------------------------- the link, cut into parts

def test_the_four_pieces_put_together_are_the_normalised_link(browser_rows):
    for url, row in zip(URLS, browser_rows):
        pieces = row["pieces"]
        if normalise_url(url):
            assert pieces["scheme"] + pieces["www"] + pieces["host"] + pieces["rest"] == normalise_url(url), url
        else:
            assert pieces == {"scheme": "", "www": "", "host": "", "rest": ""}


def test_the_segments_put_together_are_the_normalised_link(browser_rows):
    for url, row in zip(URLS, browser_rows):
        assert "".join(segment["text"] for segment in row["segments"]) == normalise_url(url), url
        assert all(segment["text"] and segment["kind"] in SEGMENT_KINDS for segment in row["segments"]), url
        kinds = [segment["kind"] for segment in row["segments"]]
        assert all(first != second for first, second in zip(kinds, kinds[1:])), url        # neighbours are different parts


def test_the_segments_are_the_parts_that_the_host_features_measure(browser_rows):
    """The page draws a link cut into segments and marks the ones the model reads. That is only true if
    the segments are cut where the features cut. Checked for every link that the page accepts."""
    checked = 0
    for url, row in zip(URLS, browser_rows):
        if not check_url(url)[0]:
            continue
        checked += 1
        features = extract_features(url)
        text = dict.fromkeys(SEGMENT_KINDS, "")
        for segment in row["segments"]:
            text[segment["kind"]] += segment["text"]
        assert len(text["subdomain"] + text["domain"] + text["suffix"] + text["ip"]) == features["host_length"], url
        assert bool(text["ip"]) == bool(features["host_is_ip"]), url
        assert bool(text["port"]) == bool(features["has_port"]), url
        assert text["scheme"].endswith("://") and (text["www"] != "") >= bool(features["has_www"]), url
        if features["host_is_ip"]:
            assert not text["subdomain"] + text["domain"] + text["suffix"], url
        else:
            assert len(text["domain"]) == features["domain_length"], url
            assert len(text["suffix"].removeprefix(".")) == features["tld_length"], url
            assert len([label for label in text["subdomain"].split(".") if label]) == features["n_subdomains"], url
    assert checked >= 40


# ----------------------------------------------------------------------------- the two pages

@pytest.mark.parametrize("page", PAGES)
def test_pages_load_the_scripts_and_hold_every_text_the_checker_shows(page):
    html = page_text(page)
    code = (SITE / "checker.js").read_text(encoding="utf-8")
    assert re.findall(r'<script defer src="([^"]+)"></script>', html) == SCRIPTS
    assert "{{" not in html                                               # no number was left unfilled
    words = checker_words(html)

    assert set(words["features"]) == set(SHIPPED_FEATURES)              # a name for every measurement the page can show
    assert set(words["problems"]) == {name for _, name in REMARKS}
    assert SEGMENT_KINDS | {"schemeAdded", "slash", "host"} <= set(words["parts"])
    for group, key in re.findall(r"TEXT\.(\w+)(?:\.(\w+))?", code):      # every sentence the script asks for by name
        assert group in words, group
        if key:
            assert key in words[group], (group, key)
    for hook in set(re.findall(r"\[(data-[a-z-]+)\]", code)):            # and every element it looks up
        assert f" {hook}" in html, hook

    # the blanks that the script fills in
    assert "{max}" in words["problems"]["long"] and "{scheme}" in words["problems"]["scheme"]
    assert all(blank in words["band"] for blank in ("{urls}", "{from}", "{to}", "{share}"))
    assert "{value}" in words["announce"] and "{verdict}" in words["announce"] and "{host}" in words["ways"]
    assert all(blank in words["before"] for blank in ("{host}", "{before}", "{beforeVerdict}", "{now}", "{nowVerdict}"))
    assert "not read" in words["parts"]["port"] or "nuk lexohet" in words["parts"]["port"]      # the page does not claim that the port is read
    counted = words["more"] + words["labels"]["subdomain"] + words["labels"]["host"] + words["parts"]["subdomain"] + words["parts"]["host"]
    assert len(counted) == 10 and all("{n}" in sentence for sentence in counted)


def test_both_pages_are_the_same_page_in_two_languages():
    english, albanian = (page_text(page) for page in PAGES)
    assert 'lang="en"' in english and 'lang="sq"' in albanian
    assert 'href="index-sq.html"' in english and 'href="index.html"' in albanian         # each one links to the other
    assert shape(checker_words(english)) == shape(checker_words(albanian))
    for same in (r'\bid="([^"]+)"', r'data-url="([^"]+)"', r'<input id="link"[^>]*\bvalue="([^"]+)"', r'style="(--v:[^"]+)"',
                 r'http-equiv="Content-Security-Policy" content="([^"]+)"'):
        assert re.findall(same, english) and re.findall(same, english) == re.findall(same, albanian), same


@pytest.mark.parametrize("page", PAGES)
def test_links_offered_by_the_pages_are_links_the_checker_accepts(page):
    html = page_text(page)
    offered = re.findall(r'data-url="([^"]+)"', html) + re.findall(r'<input id="link"[^>]*\bvalue="([^"]+)"', html)
    assert len(offered) >= 6
    for link in offered:
        assert check_url(link) == (link, ""), link          # and they are written the way the page shows them


# ----------------------------------------------------------------------------- nothing leaves the page

def fetched_by(html: str) -> list:
    """Every address that a browser asks for by itself when it shows the page."""
    found = []
    for tag, attributes in re.findall(r"<(script|img|iframe|source|video|audio|embed|object|link|form)\b([^>]*)>", html):
        given = dict(re.findall(r'([a-z-]+)="([^"]*)"', attributes))
        if tag == "link":
            if given.get("rel") != "alternate":             # the other language is a link, not a download
                found.append(given["href"])
        else:
            found += [given[name] for name in ("src", "srcset", "data", "poster", "action") if name in given]
    return found


@pytest.mark.parametrize("page", PAGES)
def test_pages_load_their_own_files_and_nothing_else(page):
    html = page_text(page)
    policy = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', html).group(1)
    rules = dict(rule.strip().split(" ", 1) for rule in policy.split(";"))
    assert rules["default-src"] == "'none'" and rules["connect-src"] == "'none'" and rules["form-action"] == "'none'"
    assert rules["script-src"] == "'self'" and rules["font-src"] == "'self'" and rules["base-uri"] == "'none'"

    addresses = fetched_by(html)
    assert set(SCRIPTS) | {"style.css"} <= set(addresses)
    for address in addresses:
        if address.startswith("data:"):                     # the little picture in the browser tab is written into the page
            continue
        assert not re.match(r"[a-z][a-z0-9+.\-]*:|//", address, re.I), address
        assert (SITE / address).is_file(), address
    assert not re.search(r"<script(?![^>]*\bsrc=)(?![^>]*application/json)", html)      # no script written into the page


def test_stylesheet_loads_only_the_fonts_of_this_folder():
    css = (SITE / "style.css").read_text(encoding="utf-8")
    assert "@import" not in css
    addresses = re.findall(r"url\(\s*[\"']?([^\"')]+)", css)
    assert len(addresses) == 2
    for address in addresses:
        assert (SITE / address).is_file(), address
    assert (SITE / "fonts" / "LICENCE.txt").is_file()       # the fonts are passed on together with their licence


@pytest.mark.parametrize("script", ["features.js", "checker.js", "effects.js"])
def test_scripts_never_request_or_open_anything(script):
    """The safety rule of the project holds on the website too: a typed link is text only."""
    code = (SITE / script).read_text(encoding="utf-8")
    for forbidden in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource", "window.open", "location.", ".href", ".src",
                      "innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "import(", "eval(", "new Function", "new Image",
                      "localStorage", "sessionStorage", "document.cookie", "indexedDB", "serviceWorker", "postMessage"):
        assert forbidden not in code, forbidden
