"""Tests for the "Try a link" box of the website (site/*.js). Nothing touches the network.

The website has its own copy of the feature code, written in JavaScript (site/features.js). These
tests check that it gives the same numbers as src/features.py, and that the data files written by
src/export_site.py still belong to the current feature code. The comparison runs the JavaScript
with Node.js and is skipped on a computer that does not have it.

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

SITE = ROOT / "site"
SCRIPTS = ["model.js", "suffixes.js", "features.js", "try.js"]      # in the order the pages load them

# Made-up links that cover the branches of the feature code. None of them is a real phishing link.
URLS = [
    "", "   ", "example.com", "EXAMPLE.com/Path", "www.example.com", "hxxps://www[.]example[.]com/a", "//example.com/x",
    "https://www.example.com", "https://www.example.com/", "https://example.com/#", "https://example.com/?", "https://www.example.com/?a",
    "http://user:pw@www.example.co.uk:8080/a//b?x=1&y=2#frag", "http://user@example.com", "http://a@b@example.com/",
    "http://secure-login.account-update.example.com/verify/password", "http://EXAMPLE.COM/LOGIN?next=%2Fhome%20page&bad=%zz",
    "http://a.b.c.d.e.example.com.br/", "http://example.com\\path\\x", "http://example.com/a?b#c?d#e", "\thttp://exam\nple.com/ ",
    "http://1.2.3.4/login", "http://3232235777/", "http://0xC0A80101/a", "http://192.168.1.1:99999/", "http://example.com:abc/",
    "http://www.1.2.3.4/", "http://1.2.3/", "http://1.2.3.4.5/", "http://0x1.0x2.0x3.0x4/", "http://256.1.1.1/", "http://01.02.03.04/",
    "http://[2001:db8::1]:8080/x", "http://[::1]/", "http://[::ffff:1.2.3.4]/", "http://[1:2:3]/", "http://[fe80::1%eth0]/", "http://[::1", "http://[abc]def/",
    "http://foo.ck/", "http://www.ck/", "http://a.www.ck/", "http://city.kawasaki.jp/", "http://a.b.kawasaki.jp/", "http://a.b.c.sch.uk/", "http://x.sch.uk/",
    "http://xn--p1ai/", "http://пример.рф/путь?q=1", "http://a.xn--p1ai/", "http://xn--80akhbyknj4f.xn--p1ai/", "https://xn--bcher-kva.example/",
    "http://例え.jp/", "http://例え。jp/", "http://٣٤٥.example.com/١٢٣", "http://example.com/²³①", "http://İstanbul.example.com/",
    "http://localhost/", "http://a.b.notatld/", "http://www..example.com/", "http://example.com./", "http://.example.com/", "http://exa mple.com/",
    "http://www./", "http://www.com/", "ftp://example.com/a", "mailto:someone@example.com",
]

# Loads the site's scripts the way a page does and prints, for every link, what the page would compute.
NODE_SCRIPT = """
const fs = require("fs"), path = require("path"), vm = require("vm");
globalThis.window = globalThis;
for (const name of ["model.js", "suffixes.js", "features.js"]) {
  vm.runInThisContext(fs.readFileSync(path.join(process.argv[2], name), "utf8"), { filename: name });
}
const names = window.PHISH_MODEL.all.features.map(feature => feature.name);
const rows = JSON.parse(fs.readFileSync(process.argv[3], "utf8")).map(url => {
  const read = window.PhishFeatures.extractFeatures(url);
  return {
    url: read.parts.url,
    features: names.map(name => read.features[name]),
    pieces: read.pieces,
    main: window.PhishFeatures.score("main", read.features).probability,
    all: window.PhishFeatures.score("all", read.features).probability,
  };
});
process.stdout.write(JSON.stringify(rows));
"""


def js_value(name: str, text: str) -> str:
    """The text between 'window.<name> = ' and the final ';' of a file written by src/export_site.py."""
    return re.search(rf"window\.{name} = (.*);\s*$", text, re.S).group(1)


@pytest.fixture(scope="module")
def model() -> dict:
    return json.loads(js_value("PHISH_MODEL", (SITE / "model.js").read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def browser_rows(tmp_path_factory) -> list:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed, so the JavaScript cannot be run here")
    folder = tmp_path_factory.mktemp("site")
    (folder / "run.js").write_text(NODE_SCRIPT, encoding="utf-8")
    (folder / "urls.json").write_text(json.dumps(URLS), encoding="utf-8")
    done = subprocess.run([node, str(folder / "run.js"), str(SITE), str(folder / "urls.json")],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_model_file_belongs_to_the_current_feature_code(model):
    assert [entry["name"] for entry in model["main"]["features"]] == HOST_FEATURES
    assert [entry["name"] for entry in model["all"]["features"]] == FEATURE_NAMES
    assert model["suspiciousWords"] == list(SUSPICIOUS_WORDS)
    assert model["legacyTlds"] == sorted(LEGACY_TLDS)
    assert model["threshold"] == 0.5
    for entry in model["main"]["features"] + model["all"]["features"]:
        assert entry["flag"] == (entry["name"] in BINARY_FEATURES)
        assert np.isfinite(entry["weight"])
        if not entry["flag"]:
            assert entry["scale"] > 0 and np.isfinite(entry["mean"])


def test_suffix_file_holds_the_rules_of_the_feature_code():
    text = js_value("PUBLIC_SUFFIXES", (SITE / "suffixes.js").read_text(encoding="utf-8"))
    rules = " ".join(json.loads(line.rstrip(" +")) for line in text.splitlines() if line.startswith('"')).split()
    assert rules == export_site.suffix_rules()
    assert {"com", "co.uk", "*.ck", "!www.ck", "рф", "xn--p1ai"} <= set(rules)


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
    for key in ("main", "all"):
        expected = export_site.apply_numbers(model[key], frame)
        assert [row[key] for row in browser_rows] == pytest.approx(list(expected), abs=1e-9)


def test_the_four_pieces_put_together_are_the_normalised_link(browser_rows):
    for url, row in zip(URLS, browser_rows):
        pieces = row["pieces"]
        if normalise_url(url):
            assert pieces["scheme"] + pieces["www"] + pieces["host"] + pieces["rest"] == normalise_url(url), url
        else:
            assert pieces == {"scheme": "", "www": "", "host": "", "rest": ""}


@pytest.mark.parametrize("page", ["index.html", "index-sq.html"])
def test_pages_load_the_scripts_and_name_every_host_feature(page):
    html = (SITE / page).read_text(encoding="utf-8")
    assert re.findall(r'<script defer src="([^"]+)"></script>', html) == SCRIPTS
    words = json.loads(re.search(r'(?s)<script type="application/json" id="try-text">(.*?)</script>', html).group(1))
    assert set(words["features"]) == set(HOST_FEATURES)
    assert all(words[key] for key in ("phishing", "legitimate", "yes", "no", "scheme", "schemeAdded"))


@pytest.mark.parametrize("script", ["features.js", "try.js"])
def test_scripts_never_request_or_open_anything(script):
    """The safety rule of the project holds on the website too: a typed link is text only."""
    code = (SITE / script).read_text(encoding="utf-8")
    for forbidden in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource", "window.open", "location.", ".href", ".src", "innerHTML", "import("):
        assert forbidden not in code, forbidden
