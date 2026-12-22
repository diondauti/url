"""Tests for src/features.py.

Every URL here uses a name or address reserved for documentation (example.com,
192.0.2.0/24, 2001:db8::/32). Nothing is requested: the functions only read text.

Run from the repository root:  pytest
"""

import importlib
import math
import socket
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # so that "src" can be imported

from src import features  # noqa: E402
from src.features import (  # noqa: E402
    BINARY_FEATURES,
    CONTINUOUS_FEATURES,
    FEATURE_GROUP,
    FEATURE_NAMES,
    FORMAT_FEATURES,
    HOST_FEATURES,
    PATH_FEATURES,
    SHORTCUT_CANDIDATES,
    WHOLE_URL_FEATURES,
    defang,
    extract_features,
    feature_frame,
    normalise_url,
    parse_url,
    registered_domain,
)


# --- 1. IP host -------------------------------------------------------------

def test_ipv4_host():
    url = "http://192.0.2.10:8080/update/index.php"
    parts = parse_url(url)
    assert parts["host"] == "192.0.2.10"
    assert parts["port"] == 8080 and parts["port_valid"] is True
    assert parts["path"] == "/update/index.php"
    assert registered_domain(url) == "192.0.2.10"          # an IP has no registered domain; it is its own group

    feats = extract_features(url)
    assert feats["host_is_ip"] == 1
    assert feats["has_port"] == 1
    assert feats["n_subdomains"] == 0                      # the dots of an IP are not subdomains
    assert feats["tld_length"] == 0
    assert feats["tld_is_legacy"] == 0 and feats["tld_is_country"] == 0
    assert feats["host_length"] == len("192.0.2.10")
    assert feats["n_digits_host"] == 7


def test_ipv6_host_in_brackets():
    parts = parse_url("http://[2001:db8::1]:8080/a")
    assert parts["host"] == "2001:db8::1"
    assert parts["port"] == 8080
    assert parts["path"] == "/a"
    assert extract_features("http://[2001:db8::1]/")["host_is_ip"] == 1
    assert registered_domain("http://[2001:db8::1]/") == "2001:db8::1"


@pytest.mark.parametrize("url", ["http://3232235777/", "http://0xC0000201/login"])
def test_all_number_hosts_count_as_ip(url):
    assert extract_features(url)["host_is_ip"] == 1


def test_ordinary_host_is_not_ip():
    assert extract_features("https://example.com/")["host_is_ip"] == 0
    assert extract_features("https://1example.com/")["host_is_ip"] == 0


# --- 2. URL with no scheme ---------------------------------------------------

def test_url_without_scheme_gets_http():
    assert normalise_url("example.org/login") == "http://example.org/login"
    parts = parse_url("example.org/login")
    assert parts["scheme"] == "http"
    assert parts["host"] == "example.org"
    assert parts["path"] == "/login"
    assert extract_features("example.org/login")["is_https"] == 0


def test_no_scheme_with_port_is_not_mistaken_for_a_scheme():
    parts = parse_url("example.org:8443/a")
    assert parts["scheme"] == "http"
    assert parts["host"] == "example.org"
    assert parts["port"] == 8443


def test_protocol_relative_url():
    assert parse_url("//example.org/a")["host"] == "example.org"


def test_same_features_with_and_without_explicit_http():
    assert extract_features("example.org/login") == extract_features("http://example.org/login")


# --- 3. Invalid port --------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://example.com:99999/",        # above 65535
    "http://example.com:abc/",          # not a number
    "http://example.com:80a/x",
    "http://example.com:-1/",
])
def test_invalid_port_does_not_raise(url):
    parts = parse_url(url)
    assert parts["host"] == "example.com"
    assert parts["port"] is None
    assert parts["port_valid"] is False
    assert extract_features(url)["has_port"] == 1          # a port was written, even though it is not usable
    assert registered_domain(url) == "example.com"


def test_valid_and_missing_port():
    assert parse_url("https://example.com:443/")["port"] == 443
    assert parse_url("https://example.com:65535/")["port"] == 65535
    plain = parse_url("https://example.com/")
    assert plain["port"] is None and plain["port_valid"] is True
    assert extract_features("https://example.com/")["has_port"] == 0
    empty = parse_url("https://example.com:/")             # a colon with nothing after it is "no port"
    assert empty["port"] is None and empty["port_valid"] is True


# --- 4. Punycode host -------------------------------------------------------

def test_punycode_subdomain():
    url = "http://xn--bcher-kva.example.net/"
    assert parse_url(url)["host"] == "xn--bcher-kva.example.net"
    assert registered_domain(url) == "example.net"
    feats = extract_features(url)
    assert feats["has_punycode"] == 1
    assert feats["n_subdomains"] == 1


def test_punycode_registered_domain():
    url = "https://xn--mnchen-3ya.de/"
    assert registered_domain(url) == "xn--mnchen-3ya.de"
    feats = extract_features(url)
    assert feats["has_punycode"] == 1
    assert feats["tld_is_country"] == 1


def test_no_punycode_in_ordinary_host():
    assert extract_features("https://xnexample.com/")["has_punycode"] == 0


# --- 5. Leading "www." ------------------------------------------------------

def test_leading_www_sets_flag_only():
    with_www = extract_features("https://www.example.com/")
    without = extract_features("https://example.com/")
    assert with_www["has_www"] == 1 and without["has_www"] == 0
    for name in FEATURE_NAMES:                              # no other feature sees the "www."
        if name != "has_www":
            assert with_www[name] == without[name], name
    assert with_www["n_subdomains"] == 0
    assert with_www["host_length"] == len("example.com")


def test_www_does_not_change_registered_domain():
    assert registered_domain("https://www.example.com/") == "example.com"
    assert registered_domain("www.example.co.uk") == "example.co.uk"


@pytest.mark.parametrize("url", ["https://www2.example.com/", "https://wwwexample.com/", "https://shop.www.example.com/"])
def test_only_an_exact_leading_www_counts(url):
    assert extract_features(url)["has_www"] == 0


# --- 6. Empty string --------------------------------------------------------

@pytest.mark.parametrize("value", ["", "   ", "\t\n", None, float("nan"), pd.NA, 12345])
def test_empty_or_missing_input_gives_zeros(value):
    assert normalise_url(value) == ""
    parts = parse_url(value)
    assert parts["host"] == "" and parts["port"] is None and parts["port_valid"] is True
    assert registered_domain(value) == ""
    feats = extract_features(value)
    assert list(feats) == FEATURE_NAMES
    assert all(v == 0 for v in feats.values())


def test_defang_of_empty_and_missing():
    assert defang("") == ""
    assert defang(None) == ""


# --- 7. URL with query parameters --------------------------------------------

def test_query_parameters():
    url = "https://example.com/search?q=a&page=2&next=%2Fhome#top"
    parts = parse_url(url)
    assert parts["path"] == "/search"
    assert parts["query"] == "q=a&page=2&next=%2Fhome"
    assert parts["fragment"] == "top"

    feats = extract_features(url)
    assert feats["has_query"] == 1
    assert feats["n_query_params"] == 3
    assert feats["query_length"] == len("q=a&page=2&next=%2Fhome")
    assert feats["n_percent_encoded"] == 1
    assert feats["has_fragment"] == 1
    assert feats["has_path"] == 1 and feats["n_path_segments"] == 1


def test_query_directly_after_host():
    parts = parse_url("http://example.com?user=a@b.example")
    assert parts["host"] == "example.com"                  # the "@" belongs to the query, not to the host
    assert parts["path"] == ""
    assert parts["query"] == "user=a@b.example"
    feats = extract_features("http://example.com?user=a")
    assert feats["has_query"] == 1 and feats["has_path"] == 0


def test_no_query():
    feats = extract_features("https://example.com/a/b")
    assert feats["has_query"] == 0 and feats["n_query_params"] == 0 and feats["query_length"] == 0


def test_suspicious_words_are_counted_in_path_and_query():
    feats = extract_features("https://example.com/Login/verify?account=1")
    assert feats["n_suspicious_words_path"] == 3            # login, verify, account (case does not matter)
    assert feats["n_suspicious_words_host"] == 0
    assert extract_features("https://secure-login.example.com/")["n_suspicious_words_host"] == 2


# --- Normalising, defanging, registered domain -------------------------------

def test_normalise_lowercases_scheme_and_host_only():
    assert normalise_url("  HTTPS://WWW.Example.COM/Path?Q=A  ") == "https://www.example.com/Path?Q=A"


def test_normalise_is_idempotent():
    for url in ["Example.ORG/Login", "hxxp://a[.]example[.]com/x", "https://example.com:99999/", "//example.org"]:
        once = normalise_url(url)
        assert normalise_url(once) == once


def test_defang_and_back():
    url = "https://secure-login.shop.example.co.uk/verify.php"
    safe = defang(url)
    assert safe == "hxxps://secure-login[.]shop[.]example[.]co[.]uk/verify[.]php"
    assert "http" not in safe and "." not in safe.replace("[.]", "")
    assert defang(safe) == safe                             # defanging twice changes nothing
    assert normalise_url(safe) == url
    assert extract_features(safe) == extract_features(url)


def test_registered_domain_uses_public_suffixes():
    assert registered_domain("https://login.shop.example.co.uk/x") == "example.co.uk"
    assert registered_domain("a.b.example.com") == "example.com"
    assert registered_domain("https://example.com.") == "example.com"      # trailing dot
    assert registered_domain("http://localhost/") == "localhost"           # no public suffix: unchanged


def test_userinfo_trick_does_not_fool_the_host():
    parts = parse_url("http://example.com@evil.example.net/login")
    assert parts["host"] == "evil.example.net"
    assert parts["userinfo"] == "example.com"
    assert registered_domain("http://example.com@evil.example.net/login") == "example.net"
    assert extract_features("http://example.com@evil.example.net/login")["has_at_symbol"] == 1


def test_trailing_slash_is_not_a_path():
    with_slash = extract_features("https://example.com/")
    without = extract_features("https://example.com")
    assert with_slash["has_path"] == 0 and with_slash["path_length"] == 0 and with_slash["n_path_segments"] == 0
    assert with_slash == without                             # no feature sees the lone "/"
    assert extract_features("https://example.com/?a=1") == extract_features("https://example.com?a=1")


# --- Only the format features see how the URL was written -------------------

@pytest.mark.parametrize("plain", [
    "http://example.com/login/index.php?user=a&next=%2Fhome#top",
    "http://shop.example.co.uk",
    "http://192.0.2.10:8080/update",
    "http://xn--bcher-kva.example.net/a.b/c@d",
])
def test_scheme_and_www_change_the_format_features_only(plain):
    rewritten = "https://www." + plain[len("http://"):]
    before, after = extract_features(plain), extract_features(rewritten)
    assert (before["is_https"], after["is_https"]) == (0, 1)
    for name in FEATURE_NAMES:
        if name not in FORMAT_FEATURES:
            assert before[name] == after[name], name


def test_whole_url_features_leave_out_scheme_and_www():
    feats = extract_features("https://www.example.com/a/b.html?x=12")
    core = "example.com/a/b.html?x=12"
    assert feats["url_length"] == len(core)
    assert feats["n_dots_url"] == core.count(".") == 2
    assert feats["digit_ratio_url"] == pytest.approx(2 / len(core))
    assert feats["special_ratio_url"] == pytest.approx(6 / len(core))      # . / / . ? =
    assert extract_features("http://example.com")["url_length"] == extract_features("http://example.com")["host_length"]


@pytest.mark.parametrize("junk", [
    "http://", "://", "http:///path", "http://[::1", "http://exa mple.com/", "mailto:someone@example.com",
    "javascript:alert(1)", "http://example.com:" + "9" * 5000 + "/", "\\\\example.com\\share", "?", "#", "@", "%",
])
def test_junk_never_raises(junk):
    parts = parse_url(junk)
    assert isinstance(parts["host"], str)
    feats = extract_features(junk)
    assert list(feats) == FEATURE_NAMES
    assert all(isinstance(v, (int, float)) and math.isfinite(v) for v in feats.values())
    assert isinstance(registered_domain(junk), str)
    assert isinstance(defang(junk), str)


# --- Feature lists and feature table -----------------------------------------

def test_feature_lists_are_consistent():
    assert FEATURE_NAMES == FORMAT_FEATURES + HOST_FEATURES + PATH_FEATURES + WHOLE_URL_FEATURES
    assert len(FEATURE_NAMES) == len(set(FEATURE_NAMES)) == 35
    assert set(BINARY_FEATURES) | set(CONTINUOUS_FEATURES) == set(FEATURE_NAMES)
    assert not set(BINARY_FEATURES) & set(CONTINUOUS_FEATURES)
    assert set(FEATURE_GROUP) == set(FEATURE_NAMES)
    assert set(SHORTCUT_CANDIDATES) <= set(FEATURE_NAMES)
    assert list(extract_features("https://www.example.com/a?b=1")) == FEATURE_NAMES


def test_binary_features_are_zero_or_one():
    urls = ["https://www.example.com/", "http://192.0.2.10:8080/a//b?x=1#f", "example.org", "http://u@xn--bcher-kva.example.de:99999/"]
    for url in urls:
        feats = extract_features(url)
        for name in BINARY_FEATURES:
            assert feats[name] in (0, 1), (url, name)


def test_feature_values_on_a_known_url():
    feats = extract_features("https://www.example.com/")
    assert feats["is_https"] == 1 and feats["has_www"] == 1
    assert feats["host_length"] == 11 and feats["domain_length"] == 7 and feats["tld_length"] == 3
    assert feats["tld_is_legacy"] == 1 and feats["tld_is_country"] == 0
    assert feats["url_length"] == len("example.com")        # scheme, "www." and the lone "/" are not counted
    assert feats["n_dots_url"] == 1
    assert feats["host_entropy"] == pytest.approx(3.0958, abs=1e-3)
    assert extract_features("http://aaaa/")["host_entropy"] == 0.0


def test_feature_frame():
    urls = pd.Series(["https://www.example.com/", "", "example.org/login?x=1"], index=[10, 11, 12])
    frame = feature_frame(urls)
    assert list(frame.columns) == FEATURE_NAMES
    assert list(frame.index) == [10, 11, 12]
    assert frame.shape == (3, 35)
    assert frame.notna().all().all()
    assert (frame.loc[11] == 0).all()
    assert feature_frame(["https://example.com/"]).shape == (1, 35)


# --- No network ---------------------------------------------------------------

def test_registered_domain_works_with_the_network_switched_off(monkeypatch):
    """The public suffix list must come from the copy bundled with tldextract, never from a download."""
    def no_network(*args, **kwargs):
        raise AssertionError("src/features.py tried to open a network connection")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    fresh = importlib.reload(features)                      # start again with nothing cached
    try:
        assert fresh.registered_domain("https://login.shop.example.co.uk/") == "example.co.uk"
        assert fresh.extract_features("https://www.example.com/a?b=1")["tld_is_legacy"] == 1
    finally:
        monkeypatch.undo()
        importlib.reload(features)
