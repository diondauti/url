"""Offline tests for src/collect.py. No test here touches the network: requests go to a fake session.

Run from the repository root:  pytest
"""

import datetime as dt
import random
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # so that "src" can be imported

from src import collect  # noqa: E402
from src.collect import PoliteFetcher, Skip, extract_links, feed_path, parse_feed, read_urls, save_urls  # noqa: E402

DAY = dt.date(2026, 12, 22)


class FakeResponse:
    def __init__(self, status=200, body=b"", headers=None):
        self.status_code = status
        self._body = body if isinstance(body, bytes) else body.encode()
        self.headers = {"Content-Type": "text/html"} | (headers or {})

    def iter_content(self, chunk_size):
        yield self._body

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSession:
    """Answers from a dict {url: FakeResponse, list of responses, or Exception}; records what was asked for."""

    def __init__(self, pages):
        self.pages, self.requested = pages, []

    def get(self, url, **kwargs):
        self.requested.append(url)
        answer = self.pages.get(url, FakeResponse(404))
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class FakeClock:
    """A clock that only moves when someone sleeps, so pauses can be measured without waiting."""

    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def make_fetcher(pages, allowed=("example.com", "example.org")):
    clock, session = FakeClock(), FakeSession(pages)
    return PoliteFetcher(allowed, delay=1.0, timeout=10.0, session=session, sleep=clock.sleep, clock=clock), session, clock


# --- feed files ------------------------------------------------------------------

def test_parse_feed_keeps_only_clean_http_lines():
    text = "\n".join([
        "# comment", "", "http://a.example.com/login", "https://b.example.com/x?y=1", "http://a.example.com/login",
        "ftp://c.example.com/", "not a url", "http://has space.example.com/", "  https://d.example.com/  ",
    ])
    assert parse_feed(text) == ["http://a.example.com/login", "https://b.example.com/x?y=1", "https://d.example.com/"]
    assert parse_feed("") == []


def test_feed_path_has_label_source_and_date():
    assert feed_path(Path("feeds"), "phishing", "openphish", DAY) == Path("feeds/phishing__openphish__2026-12-22.txt")


def test_save_urls_adds_to_an_existing_file(tmp_path):
    path = tmp_path / "legit__tranco__2026-12-22.txt"
    assert save_urls(path, ["https://a.example.com/", "https://b.example.com/", "https://a.example.com/"]) == (2, 2)
    assert save_urls(path, ["https://b.example.com/", "https://c.example.com/"]) == (1, 3)
    assert read_urls(path) == ["https://a.example.com/", "https://b.example.com/", "https://c.example.com/"]
    assert save_urls(path, []) == (0, 3)


def test_download_text_retries_after_rate_limit():
    session = FakeSession({"https://feeds.example.com/list.txt": [
        FakeResponse(429, headers={"Retry-After": "7"}), FakeResponse(503), FakeResponse(200, b"http://a.example.com/\n"),
    ]})
    pauses = []
    text, note = collect.download_text("https://feeds.example.com/list.txt", session, sleep=pauses.append)
    assert text == "http://a.example.com/\n"
    assert pauses == [7, 10]                                   # Retry-After first, then the growing pause
    assert len(session.requested) == 3


def test_download_text_gives_up_without_raising():
    blocked = FakeSession({"https://feeds.example.com/list.txt": FakeResponse(403)})
    assert collect.download_text("https://feeds.example.com/list.txt", blocked, sleep=lambda s: None) == (None, "HTTP 403")
    assert len(blocked.requested) == 1                         # 403 is not retried

    down = FakeSession({"https://feeds.example.com/list.txt": requests.ConnectionError("no route")})
    down.pages["https://feeds.example.com/list.txt"] = [requests.ConnectionError("x")] * 3
    text, note = collect.download_text("https://feeds.example.com/list.txt", down, sleep=lambda s: None)
    assert text is None and "ConnectionError" in note and len(down.requested) == 3


def test_collect_phishing_survives_a_failed_feed(tmp_path):
    feeds = {"good": "https://feeds.example.com/good.txt", "bad": "https://feeds.example.com/bad.txt"}
    lines = "".join(f"http://p{i}.example.com/login\n" for i in range(10))
    session = FakeSession({feeds["good"]: FakeResponse(200, lines), feeds["bad"]: FakeResponse(404)})
    saved = collect.collect_phishing(tmp_path, DAY, 4, random.Random(1), session=session, feeds=feeds, sleep=lambda s: None)
    assert saved == {"good": 4}                                # capped at max_per_feed; the bad feed is skipped
    assert len(read_urls(tmp_path / "phishing__good__2026-12-22.txt")) == 4
    assert not (tmp_path / "phishing__bad__2026-12-22.txt").exists()
    log = (tmp_path / collect.LOG_NAME).read_text().splitlines()
    assert log[0].split(",") == collect.LOG_COLUMNS and len(log) == 3
    assert ",ok," in log[1] and ",failed," in log[2]
    assert session.requested == list(feeds.values())           # only the feed files; no URL from inside them


def test_phishing_hosts_reads_collected_files(tmp_path):
    save_urls(tmp_path / "phishing__x__2026-12-22.txt", ["http://www.bad.example.com/a", "https://evil.example.org:8080/b"])
    save_urls(tmp_path / "legit__tranco__2026-12-22.txt", ["https://good.example.net/"])
    assert collect.phishing_hosts(tmp_path) == {"bad.example.com", "evil.example.org"}


# --- link extraction ---------------------------------------------------------------

HOMEPAGE = b"""<html><body>
<a href="/about">About</a> <a href="/about#team">Team</a> <a href="products/item?id=3">Item</a>
<a href="https://shop.example.com/cart">Shop subdomain</a> <a href="https://www.example.com/">Home</a>
<a href="https://other.example.org/page">Other site</a> <a href="mailto:someone@example.com">Mail</a>
<a href="javascript:void(0)">Script</a> <a href="#top">Top</a> <a href="/files/report.pdf">PDF</a>
<a href="/logo.PNG">Image</a> <a href="">Empty</a> <a>No href</a> <a href="/about">About again</a>
</body></html>"""


def test_extract_links_keeps_same_site_pages_only():
    links = extract_links(HOMEPAGE, "https://www.example.com/", 10, random.Random(0))
    assert links == [
        "https://www.example.com/about",
        "https://www.example.com/products/item?id=3",
        "https://shop.example.com/cart",
    ]


def test_extract_links_respects_the_limit_and_keeps_page_order():
    html = "".join(f'<a href="/page{i}">x</a>' for i in range(30))
    links = extract_links(html, "https://example.com/", 5, random.Random(0))
    assert len(links) == 5 and len(set(links)) == 5
    numbers = [int(link.rsplit("page", 1)[1]) for link in links]
    assert numbers == sorted(numbers)
    assert extract_links("<html></html>", "https://example.com/", 5, random.Random(0)) == []
    assert extract_links(b"\xff\xfe not html at all", "https://example.com/", 5, random.Random(0)) == []


# --- polite fetching -----------------------------------------------------------------

def test_fetch_page_reads_robots_first_and_waits_between_requests():
    fetcher, session, clock = make_fetcher({
        "https://example.com/robots.txt": FakeResponse(200, "User-agent: *\nDisallow: /private/\n"),
        "https://example.com/": FakeResponse(200, HOMEPAGE),
    })
    final_url, html = fetcher.fetch_page("https://example.com/")
    assert final_url == "https://example.com/" and html == HOMEPAGE
    assert session.requested == ["https://example.com/robots.txt", "https://example.com/"]
    assert clock.sleeps == [1.0]                               # one pause between the two requests
    assert fetcher.n_requests == 2


def test_robots_disallow_is_obeyed():
    fetcher, session, _ = make_fetcher({"https://example.com/robots.txt": FakeResponse(200, "User-agent: *\nDisallow: /\n")})
    with pytest.raises(Skip, match="not allowed by robots.txt"):
        fetcher.fetch_page("https://example.com/")
    assert session.requested == ["https://example.com/robots.txt"]       # the homepage was never requested


@pytest.mark.parametrize("status, expected", [(404, "allowed"), (403, "disallowed"), (401, "disallowed"), (500, "unreachable")])
def test_robots_status_codes(status, expected):
    fetcher, _, _ = make_fetcher({"https://example.com/robots.txt": FakeResponse(status)})
    assert fetcher.robots_verdict("https://example.com/") == expected


def test_unreachable_robots_means_no_fetch():
    fetcher, session, _ = make_fetcher({"https://example.com/robots.txt": requests.ConnectionError("down")})
    with pytest.raises(Skip, match="request failed"):
        fetcher.fetch_page("https://example.com/")
    assert session.requested == ["https://example.com/robots.txt"]


def test_robots_is_read_once_per_host():
    fetcher, session, _ = make_fetcher({"https://example.com/robots.txt": FakeResponse(404),
                                        "https://example.com/": FakeResponse(200, b"<html></html>")})
    fetcher.fetch_page("https://example.com/")
    fetcher.fetch_page("https://example.com/")
    assert session.requested.count("https://example.com/robots.txt") == 1


def test_redirect_to_www_is_followed_with_its_own_robots_check():
    fetcher, session, clock = make_fetcher({
        "https://example.com/robots.txt": FakeResponse(404),
        "https://example.com/": FakeResponse(301, headers={"Location": "https://www.example.com/"}),
        "https://www.example.com/robots.txt": FakeResponse(404),
        "https://www.example.com/": FakeResponse(200, HOMEPAGE),
    })
    final_url, _ = fetcher.fetch_page("https://example.com/")
    assert final_url == "https://www.example.com/"
    assert session.requested == ["https://example.com/robots.txt", "https://example.com/",
                                 "https://www.example.com/robots.txt", "https://www.example.com/"]
    assert clock.sleeps == [1.0, 1.0, 1.0]


def test_redirect_outside_the_list_is_not_followed():
    fetcher, session, _ = make_fetcher({
        "https://example.com/robots.txt": FakeResponse(404),
        "https://example.com/": FakeResponse(302, headers={"Location": "https://elsewhere.example.net/landing"}),
    })
    with pytest.raises(Skip, match="outside the Tranco list"):
        fetcher.fetch_page("https://example.com/")
    assert not any("elsewhere" in url for url in session.requested)


def test_non_html_and_error_pages_are_skipped():
    fetcher, _, _ = make_fetcher({
        "https://example.com/robots.txt": FakeResponse(404),
        "https://example.com/": FakeResponse(200, b"%PDF", headers={"Content-Type": "application/pdf"}),
        "https://example.org/robots.txt": FakeResponse(404),
        "https://example.org/": FakeResponse(503),
    })
    with pytest.raises(Skip, match="not an HTML page"):
        fetcher.fetch_page("https://example.com/")
    with pytest.raises(Skip, match="HTTP 503"):
        fetcher.fetch_page("https://example.org/")


# --- the whole legitimate run, offline -----------------------------------------------

def test_collect_legit_end_to_end_offline(tmp_path):
    save_urls(tmp_path / "phishing__x__2026-12-22.txt", ["http://flagged.example/login"])
    domains = ["example.com", "example.org", "flagged.example", "down.example"]
    pages = {
        "https://example.com/robots.txt": FakeResponse(404),
        "https://example.com/": FakeResponse(200, HOMEPAGE),
        "https://example.org/robots.txt": FakeResponse(200, "User-agent: *\nDisallow: /\n"),
        "https://down.example/robots.txt": requests.ConnectionError("down"),
        "https://www.down.example/robots.txt": requests.ConnectionError("down"),
    }
    clock, session = FakeClock(), FakeSession(pages)
    fetcher = PoliteFetcher(domains, session=session, sleep=clock.sleep, clock=clock)
    total = collect.collect_legit(tmp_path, DAY, random.Random(3), sample=4, max_links=2,
                                  tranco=(domains, "TEST1", "2026-12-21"), fetcher=fetcher)
    saved = read_urls(tmp_path / "legit__tranco__2026-12-22.txt")
    assert total == len(saved) == 3
    assert saved[0] == "https://example.com/" and all("example.com" in url for url in saved)
    assert not any("flagged.example" in url for url in session.requested)      # never visited
    assert not any(url == "https://example.org/" for url in session.requested)  # robots said no
    log_row = (tmp_path / collect.LOG_NAME).read_text().splitlines()[-1]
    assert "1 of 4 homepages read" in log_row and "TEST1" in log_row
