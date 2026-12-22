"""URL-text features for phishing detection.

Everything here works on the URL as a string. Nothing is requested, opened or resolved:
phishing URLs are text only. The public suffix list comes bundled with tldextract, so
finding the registered domain does not use the network either.

Used by the notebook (notebook.ipynb), by src/model.py and by src/build_fresh.py, so that
there is one copy of the feature code.

Label convention in this project: 1 = phishing, 0 = legitimate.
"""

import functools
import ipaddress
import math
import re
from collections import Counter

import pandas as pd
import tldextract

__all__ = [
    "normalise_url", "parse_url", "registered_domain", "defang", "extract_features", "feature_frame",
    "FORMAT_FEATURES", "HOST_FEATURES", "PATH_FEATURES", "WHOLE_URL_FEATURES", "FEATURE_NAMES",
    "BINARY_FEATURES", "CONTINUOUS_FEATURES", "FEATURE_GROUP", "SHORTCUT_CANDIDATES",
    "SUSPICIOUS_WORDS", "LEGACY_TLDS",
]

# ---------------------------------------------------------------------------
# Feature-name lists, grouped by the part of the URL that each feature reads
# ---------------------------------------------------------------------------

FORMAT_FEATURES = ["is_https", "has_www"]
HOST_FEATURES = [
    "host_length", "domain_length", "tld_length", "n_subdomains", "longest_host_label",
    "n_hyphens_host", "n_digits_host", "digit_ratio_host", "host_entropy", "n_suspicious_words_host",
    "host_is_ip", "has_port", "has_punycode", "tld_is_legacy", "tld_is_country",
]
PATH_FEATURES = [
    "has_path", "path_length", "n_path_segments", "longest_path_token", "digit_ratio_path",
    "has_query", "query_length", "n_query_params", "n_percent_encoded", "n_suspicious_words_path",
    "has_double_slash_path", "has_fragment",
]
# Whole-URL features read the URL without its scheme, without a leading "www." and without a
# lone trailing "/" (see _url_core). How a URL was written down is the job of FORMAT_FEATURES only.
WHOLE_URL_FEATURES = ["url_length", "n_dots_url", "digit_ratio_url", "special_ratio_url", "url_entropy", "has_at_symbol"]
FEATURE_NAMES = FORMAT_FEATURES + HOST_FEATURES + PATH_FEATURES + WHOLE_URL_FEATURES

BINARY_FEATURES = [
    "is_https", "has_www", "host_is_ip", "has_port", "has_punycode", "tld_is_legacy", "tld_is_country",
    "has_path", "has_query", "has_double_slash_path", "has_fragment", "has_at_symbol",
]
CONTINUOUS_FEATURES = [name for name in FEATURE_NAMES if name not in BINARY_FEATURES]
FEATURE_GROUP = {
    **{name: "format" for name in FORMAT_FEATURES},
    **{name: "host" for name in HOST_FEATURES},
    **{name: "path" for name in PATH_FEATURES},
    **{name: "whole URL" for name in WHOLE_URL_FEATURES},
}
# Features that could separate the classes because of how the data was collected
# (tested in section 9 of the notebook).
SHORTCUT_CANDIDATES = ["is_https", "has_www", "has_path"]

# Generic words that phishing pages put in a URL to look official. Brand names are left
# out on purpose, so a model cannot simply learn a list of brands.
SUSPICIOUS_WORDS = (
    "login", "signin", "verify", "secure", "account", "update", "confirm", "password",
    "bank", "wallet", "payment", "billing", "support", "recover", "unlock", "webscr",
)
LEGACY_TLDS = frozenset({"com", "org", "net", "edu", "gov", "mil", "int"})

# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

_STRIP_CHARS = "".join(chr(code) for code in range(0x21)) + "\x7f"     # spaces and control characters
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.\-]*://", re.IGNORECASE)
_NUMERIC_HOST_RE = re.compile(r"^(0x[0-9a-f]+|\d+)(\.(0x[0-9a-f]+|\d+)){0,3}$", re.IGNORECASE)
_PERCENT_RE = re.compile(r"%[0-9a-fA-F]{2}")
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")

# suffix_list_urls=() means "use the list bundled with the package"; cache_dir=None means
# nothing is written to disk. No network request is ever made for the suffix list.
_SUFFIX_LIST = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)


def _authority_end(rest: str) -> int:
    """Where the host part stops: the first '/', '\\', '?' or '#'."""
    positions = [pos for pos in (rest.find(ch) for ch in "/\\?#") if pos != -1]
    return min(positions) if positions else len(rest)


def normalise_url(url) -> str:
    """Clean a URL string so that it can be parsed. Text only: nothing is requested.

    - anything that is not a string (None, NaN) becomes ""
    - surrounding whitespace and control characters are removed
    - a defanged URL (hxxp://, [.]) is turned back into its plain form
    - a URL without a scheme gets "http://"
    - scheme and host are lower-cased; path, query and fragment keep their case
    """
    if not isinstance(url, str):
        return ""
    text = re.sub(r"[\t\n\r]", "", url.strip(_STRIP_CHARS))
    if not text:
        return ""
    text = re.sub(r"^hxxp", "http", text, flags=re.IGNORECASE).replace("[.]", ".")
    if text.startswith("//"):
        text = "http:" + text
    elif not _SCHEME_RE.match(text):
        text = "http://" + text
    scheme, rest = text.split("://", 1)
    cut = _authority_end(rest)
    userinfo, at, hostport = rest[:cut].rpartition("@")
    return f"{scheme.lower()}://{userinfo}{at}{hostport.lower()}{rest[cut:]}"


def parse_url(url) -> dict:
    """Split a URL into its parts with string operations only. Never raises, never touches the network.

    Keys: url (normalised), scheme, userinfo, host, port (int or None), port_valid (False when a port
    is written but is not a number from 0 to 65535), path, query, fragment.
    """
    text = normalise_url(url)
    parts = {"url": text, "scheme": "", "userinfo": "", "host": "", "port": None,
             "port_valid": True, "path": "", "query": "", "fragment": ""}
    if not text:
        return parts
    scheme, rest = text.split("://", 1)
    rest, _, fragment = rest.partition("#")
    rest, _, query = rest.partition("?")
    cut = _authority_end(rest)
    authority, path = rest[:cut], rest[cut:]
    userinfo, _, hostport = authority.rpartition("@")
    if hostport.startswith("["):                       # IPv6 literal such as [2001:db8::1]:8080
        host, _, after = hostport[1:].partition("]")
        port_text = after[1:] if after.startswith(":") else after
    else:
        host, _, port_text = hostport.partition(":")
    port, port_valid = None, True
    if port_text:
        if port_text.isascii() and port_text.isdigit() and len(port_text) <= 5 and int(port_text) <= 65535:
            port = int(port_text)
        else:
            port_valid = False
    parts.update(scheme=scheme, userinfo=userinfo, host=host.strip("."), port=port,
                 port_valid=port_valid, path=path, query=query, fragment=fragment)
    return parts


def _is_ip_host(host: str) -> bool:
    """True for IPv4 and IPv6 addresses and for all-number hosts such as '3232235777' or '0xC0A80101'."""
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return bool(_NUMERIC_HOST_RE.match(host))


@functools.lru_cache(maxsize=200_000)
def _split_host(host: str) -> tuple:
    """(subdomain, domain, public suffix) of a host name, from the bundled public suffix list."""
    result = _SUFFIX_LIST(host)
    return result.subdomain, result.domain, result.suffix


def registered_domain(url_or_host) -> str:
    """The registered domain of a URL or host: 'login.shop.example.co.uk' -> 'example.co.uk'.

    Found with the public suffix list bundled with tldextract (no download). IP addresses, and
    hosts whose ending is not a known public suffix, are returned unchanged. Used to group
    URLs so that one domain never lands on both sides of a train/test split.
    """
    host = parse_url(url_or_host)["host"]
    if not host or _is_ip_host(host):
        return host
    _, domain, suffix = _split_host(host)
    return f"{domain}.{suffix}" if domain and suffix else host


def defang(url) -> str:
    """Rewrite a URL so that it is safe to print: 'http://a.b/c' -> 'hxxp://a[.]b/c'. For display only."""
    if not isinstance(url, str):
        return ""
    text = re.sub(r"^http", "hxxp", url.strip().replace("[.]", "."), flags=re.IGNORECASE)
    return text.replace(".", "[.]")


# ---------------------------------------------------------------------------
# Features
# ---------------------------------------------------------------------------

def _entropy(text: str) -> float:
    """Shannon entropy of the characters of a string, in bits."""
    if not text:
        return 0.0
    total = len(text)
    return -sum(count / total * math.log2(count / total) for count in Counter(text).values())


def _ratio(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def _count_words(text: str) -> int:
    return sum(text.count(word) for word in SUSPICIOUS_WORDS)


def _url_core(text: str) -> str:
    """A normalised URL without its scheme, without a leading "www." and without a lone trailing "/".

    'https://www.example.com/' and 'http://example.com' both give 'example.com'. The whole-URL
    features are computed on this string. If they read the full text, url_length would be 12
    characters longer for every URL written as 'https://www.', and a model could tell how a URL
    was written down from its length alone.
    """
    if not text:
        return ""
    rest = text.split("://", 1)[1]
    cut = _authority_end(rest)
    userinfo, at, hostport = rest[:cut].rpartition("@")
    if hostport.startswith("www."):
        hostport = hostport[4:]
    tail = rest[cut:]
    if tail.startswith("/") and (len(tail) == 1 or tail[1] in "?#"):
        tail = tail[1:]                                    # "example.com/" has no path
    return f"{userinfo}{at}{hostport}{tail}"


def extract_features(url) -> dict:
    """Turn one URL string into numbers. Reads the text only; nothing is requested.

    Returns a dict with the keys of FEATURE_NAMES, in that order. Works for any input,
    including "" (all zeros), so it can be applied to a whole column.

    Only is_https and has_www depend on the scheme and on a leading "www.". Every other
    feature has the same value for 'https://www.example.com/a' and 'http://example.com/a'.
    """
    p = parse_url(url)
    text, host, path, query = p["url"], p["host"], p["path"], p["query"]

    has_www = host.startswith("www.")
    bare_host = host[4:] if has_www else host              # host features never see the "www."
    is_ip = _is_ip_host(bare_host)
    subdomain, domain, suffix = ("", bare_host, "") if is_ip else _split_host(bare_host)
    host_labels = [bare_host] if is_ip else [part for part in bare_host.split(".") if part]
    last_label = suffix.rsplit(".", 1)[-1]
    digits_host = sum(ch.isdigit() for ch in bare_host)

    path_clean = "" if path == "/" else path               # "example.com/" has no path
    after_host = path_clean + ("?" + query if query else "")
    tokens = _TOKEN_RE.findall(after_host)
    digits_after = sum(ch.isdigit() for ch in after_host)

    core = _url_core(text)                                 # no scheme, no "www.", no lone trailing "/"
    digits_url = sum(ch.isdigit() for ch in core)
    letters_url = sum(ch.isalpha() for ch in core)

    return {
        # format
        "is_https": int(p["scheme"] == "https"),
        "has_www": int(has_www),
        # host
        "host_length": len(bare_host),
        "domain_length": len(domain),
        "tld_length": len(suffix),
        "n_subdomains": len([part for part in subdomain.split(".") if part]),
        "longest_host_label": max((len(part) for part in host_labels), default=0),
        "n_hyphens_host": bare_host.count("-"),
        "n_digits_host": digits_host,
        "digit_ratio_host": _ratio(digits_host, len(bare_host)),
        "host_entropy": _entropy(bare_host),
        "n_suspicious_words_host": _count_words(bare_host),
        "host_is_ip": int(is_ip),
        "has_port": int(p["port"] is not None or not p["port_valid"]),
        "has_punycode": int(any(part.startswith("xn--") for part in bare_host.split("."))),
        "tld_is_legacy": int(last_label in LEGACY_TLDS),
        "tld_is_country": int(len(last_label) == 2 and last_label.isalpha()),
        # path
        "has_path": int(bool(path_clean)),
        "path_length": len(path_clean),
        "n_path_segments": len([seg for seg in re.split(r"[/\\]", path_clean) if seg]),
        "longest_path_token": max((len(tok) for tok in tokens), default=0),
        "digit_ratio_path": _ratio(digits_after, len(after_host)),
        "has_query": int(bool(query)),
        "query_length": len(query),
        "n_query_params": len([part for part in query.split("&") if part]),
        "n_percent_encoded": len(_PERCENT_RE.findall(after_host)),
        "n_suspicious_words_path": _count_words(after_host.lower()),
        "has_double_slash_path": int("//" in path),
        "has_fragment": int(bool(p["fragment"])),
        # whole URL, read without scheme and "www."
        "url_length": len(core),
        "n_dots_url": core.count("."),
        "digit_ratio_url": _ratio(digits_url, len(core)),
        "special_ratio_url": _ratio(len(core) - digits_url - letters_url, len(core)),
        "url_entropy": _entropy(core),
        "has_at_symbol": int("@" in core),
    }


def feature_frame(urls) -> pd.DataFrame:
    """Feature table for a list or Series of URL strings: one row per URL, columns in FEATURE_NAMES order."""
    rows = [extract_features(url) for url in urls]
    index = urls.index if isinstance(urls, pd.Series) else None
    return pd.DataFrame(rows, columns=FEATURE_NAMES, index=index).astype(float)
