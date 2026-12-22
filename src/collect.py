"""Collect fresh URLs for the test set. Each run adds dated files to data/feeds/.

Phishing URLs
    Downloaded as plain text lists from public feeds (OpenPhish community feed and the
    Phishing.Database NEW-today and ACTIVE link lists). The URLs in those lists are stored
    as text and are NEVER requested, opened or resolved.

Legitimate URLs
    A random sample of domains from the Tranco top 10,000. For each one this script fetches
    the homepage only, respects robots.txt, waits between requests, and keeps the homepage
    URL plus a few links that point to the same site. The links themselves are not fetched.

Files written (one URL per line, label and source and date in the name):
    data/feeds/phishing__openphish__YYYY-MM-DD.txt
    data/feeds/phishing__phishingdb_new__YYYY-MM-DD.txt
    data/feeds/phishing__phishingdb_active__YYYY-MM-DD.txt
    data/feeds/legit__tranco__YYYY-MM-DD.txt
    data/feeds/collection_log.csv          one row per source per run

Run from the repository root:
    python src/collect.py                  everything (about 30 minutes)
    python src/collect.py --phishing-only  feeds only (a few seconds)
    python src/collect.py --legit-only --sample 50

A failed source is reported and skipped; the run carries on with the others.
"""

import argparse
import csv
import datetime as dt
import random
import signal
import sys
import time
from pathlib import Path
from urllib import robotparser
from urllib.parse import urldefrag, urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))                      # so that "python src/collect.py" can import src.features

from src.features import normalise_url, parse_url, registered_domain  # noqa: E402

FEEDS_DIR = ROOT / "data" / "feeds"
TRANCO_CACHE = ROOT / "data" / "raw" / "tranco"    # not committed
LOG_NAME = "collection_log.csv"
LOG_COLUMNS = ["date", "time_utc", "label", "source", "origin", "status", "urls_in_file", "new_urls", "note"]

# Lists of phishing URLs. These addresses serve text files; the URLs inside them are never visited.
# Phishing.Database (MIT licence): its README names phish.co.za/latest/ as the official source of the
# list files. The README's github.com links to the NEW-today file returned 404 when this was written
# (2026-12-22), while the same file name under phish.co.za/latest/ works.
PHISHING_FEEDS = {
    "openphish": "https://openphish.com/feed.txt",
    "phishingdb_new": "https://phish.co.za/latest/phishing-links-NEW-today.txt",
    "phishingdb_active": "https://phish.co.za/latest/phishing-links-ACTIVE.txt",
}

USER_AGENT = "url-research-collector/1.0 (student machine learning project; homepages only; respects robots.txt)"
MAX_FEED_BYTES = 200 * 1024 * 1024
MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_PAGE_SECONDS = 20
MAX_REDIRECTS = 5
REDIRECT_CODES = {301, 302, 303, 307, 308}
RETRY_CODES = {429, 500, 502, 503, 504}
# Links to files are not pages; they are left out of the legitimate sample.
ASSET_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico", ".css", ".js", ".json", ".xml", ".rss",
    ".pdf", ".zip", ".gz", ".rar", ".7z", ".exe", ".dmg", ".apk", ".mp3", ".mp4", ".avi", ".mov",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".woff", ".woff2", ".ttf",
)


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

def feed_path(out_dir: Path, label: str, source: str, date: dt.date) -> Path:
    """data/feeds/<label>__<source>__<date>.txt, for example phishing__openphish__2026-12-22.txt."""
    return Path(out_dir) / f"{label}__{source}__{date.isoformat()}.txt"


def read_urls(path: Path) -> list:
    if not Path(path).exists():
        return []
    return [line.strip() for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def save_urls(path: Path, urls) -> tuple:
    """Write one URL per line. A second run on the same day adds to the file instead of replacing it.

    Returns (number of new URLs, number of URLs now in the file).
    """
    existing = read_urls(path)
    seen = set(existing)
    added = []
    for url in urls:
        if url and url not in seen:
            seen.add(url)
            added.append(url)
    if added or not Path(path).exists():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text("".join(f"{url}\n" for url in existing + added), encoding="utf-8")
    return len(added), len(existing) + len(added)


def append_log(out_dir: Path, date: dt.date, label: str, source: str, origin: str, status: str,
               urls_in_file: int = 0, new_urls: int = 0, note: str = "") -> None:
    """One row per source per run, so that collection dates and failures can be looked up later."""
    path = Path(out_dir) / LOG_NAME
    is_new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if is_new:
            writer.writerow(LOG_COLUMNS)
        writer.writerow([date.isoformat(), dt.datetime.now(dt.timezone.utc).strftime("%H:%M:%S"), label, source,
                         origin, status, urls_in_file, new_urls, note])


# ---------------------------------------------------------------------------
# Phishing feeds (text files only)
# ---------------------------------------------------------------------------

def download_text(url: str, session, timeout: float = 30.0, retries: int = 3, sleep=time.sleep):
    """Download a text file. Returns (text, note); text is None when the download failed.

    Rate limits (429) and server errors are retried with a growing pause, honouring Retry-After.
    Never raises for network problems.
    """
    note = ""
    for attempt in range(1, retries + 1):
        try:
            response = session.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, stream=True)
        except requests.RequestException as err:
            note = f"{type(err).__name__}"
        else:
            with response:
                if response.status_code == 200:
                    chunks, size = [], 0
                    try:
                        for chunk in response.iter_content(1 << 16):
                            chunks.append(chunk)
                            size += len(chunk)
                            if size > MAX_FEED_BYTES:
                                return None, f"file larger than {MAX_FEED_BYTES} bytes"
                    except requests.RequestException as err:
                        note = f"{type(err).__name__} while reading"
                    else:
                        return b"".join(chunks).decode("utf-8", errors="replace"), f"{size} bytes"
                else:
                    note = f"HTTP {response.status_code}"
                    if response.status_code not in RETRY_CODES:
                        return None, note                    # 403, 404, ...: trying again will not help
                    retry_after = response.headers.get("Retry-After", "")
                    if retry_after.isdigit() and attempt < retries:
                        sleep(min(int(retry_after), 60))
                        continue
        if attempt < retries:
            sleep(5 * attempt)
    return None, f"{note} after {retries} attempts"


def parse_feed(text: str) -> list:
    """URLs from a feed file: one per line, http(s) only, duplicates removed, order kept. Text work only."""
    urls, seen = [], set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or not line.lower().startswith(("http://", "https://")):
            continue
        if any(ch.isspace() for ch in line) or len(line) > 2000:
            continue
        if line not in seen:
            seen.add(line)
            urls.append(line)
    return urls


def collect_phishing(out_dir: Path, date: dt.date, max_per_feed: int, rng: random.Random,
                     session=None, feeds=None, sleep=time.sleep) -> dict:
    """Download every phishing feed and save the URLs as text. Returns {source: number of URLs in today's file}."""
    session = session or requests.Session()
    saved = {}
    for source, url in (feeds or PHISHING_FEEDS).items():
        text, note = download_text(url, session, sleep=sleep)
        if text is None:
            print(f"  {source}: FAILED ({note}); skipped")
            append_log(out_dir, date, "phishing", source, url, "failed", note=note)
            continue
        urls = parse_feed(text)
        listed = len(urls)
        if max_per_feed and listed > max_per_feed:
            urls = rng.sample(urls, max_per_feed)            # a random sample keeps the repository small
        new, total = save_urls(feed_path(out_dir, "phishing", source, date), urls)
        saved[source] = total
        kept = f"{listed} listed, random {max_per_feed} kept" if listed > len(urls) else f"{listed} listed"
        print(f"  {source}: {kept}; {new} new, {total} in today's file")
        append_log(out_dir, date, "phishing", source, url, "ok", total, new, kept)
    return saved


def phishing_hosts(out_dir: Path) -> set:
    """Host names that appear in any collected phishing file. Used to keep them out of the homepage visits."""
    hosts = set()
    for path in Path(out_dir).glob("phishing__*.txt"):
        for url in read_urls(path):
            host = parse_url(url)["host"]
            if host:
                hosts.add(host[4:] if host.startswith("www.") else host)
    return hosts


# ---------------------------------------------------------------------------
# Legitimate homepages (polite visits)
# ---------------------------------------------------------------------------

class Skip(Exception):
    """A site that is left out, with the reason as the message."""


class PoliteFetcher:
    """Fetches pages slowly and only where robots.txt allows it.

    - waits `delay` seconds between any two requests it makes
    - reads robots.txt once per host and obeys it
    - follows at most MAX_REDIRECTS redirects, and only to domains in `allowed_domains`
    - gives up on a request after `timeout` seconds
    """

    def __init__(self, allowed_domains, delay: float = 1.0, timeout: float = 10.0, user_agent: str = USER_AGENT,
                 session=None, sleep=time.sleep, clock=time.monotonic):
        self.allowed_domains = set(allowed_domains)
        self.delay, self.timeout, self.user_agent = delay, timeout, user_agent
        self.session = session or requests.Session()
        self.sleep, self.clock = sleep, clock
        self._last_request = None
        self._robots = {}
        self.n_requests = 0

    def _allowed_domain(self, url: str) -> bool:
        host = parse_url(url)["host"]
        bare = host[4:] if host.startswith("www.") else host
        return bool(host) and (bare in self.allowed_domains or registered_domain(host) in self.allowed_domains)

    def _wait(self) -> None:
        if self._last_request is not None:
            remaining = self.delay - (self.clock() - self._last_request)
            if remaining > 0:
                self.sleep(remaining)

    def _get(self, url: str, check_robots: bool):
        """GET with redirects followed by hand, so that every hop is checked and paced. Returns (final_url, response)."""
        for _ in range(MAX_REDIRECTS + 1):
            if parse_url(url)["scheme"] not in ("http", "https"):
                raise Skip("redirect to something that is not a web page")
            if not self._allowed_domain(url):
                raise Skip("redirects to a domain outside the Tranco list")
            if check_robots:
                verdict = self.robots_verdict(url)
                if verdict == "unreachable":
                    raise Skip("request failed (robots.txt could not be read)")
                if verdict == "disallowed":
                    raise Skip("not allowed by robots.txt")
            self._wait()
            try:
                response = self.session.get(url, headers={"User-Agent": self.user_agent, "Accept": "text/html,*/*;q=0.5"},
                                            timeout=self.timeout, allow_redirects=False, stream=True)
            except requests.RequestException as err:
                raise Skip(f"request failed ({type(err).__name__})") from None
            finally:
                self._last_request = self.clock()
                self.n_requests += 1
            location = response.headers.get("Location")
            if response.status_code in REDIRECT_CODES and location:
                response.close()
                try:
                    url = urljoin(url, location)
                except ValueError:
                    raise Skip("redirect to an unreadable address") from None
                continue
            return url, response
        raise Skip("too many redirects")

    def _read(self, response) -> bytes:
        """Body of a response, cut off at MAX_PAGE_BYTES or MAX_PAGE_SECONDS."""
        chunks, size, start = [], 0, self.clock()
        try:
            for chunk in response.iter_content(1 << 16):
                chunks.append(chunk)
                size += len(chunk)
                if size >= MAX_PAGE_BYTES or self.clock() - start > MAX_PAGE_SECONDS:
                    break
        except requests.RequestException as err:
            raise Skip(f"reading failed ({type(err).__name__})") from None
        finally:
            response.close()
        return b"".join(chunks)[:MAX_PAGE_BYTES]

    def robots_verdict(self, url: str) -> str:
        """What the robots.txt of the URL's host says about fetching it: "allowed", "disallowed" or "unreachable".

        robots.txt is read once per host. If it cannot be read, the page is not fetched either.
        """
        parts = parse_url(url)
        port = f":{parts['port']}" if parts["port"] is not None else ""
        origin = f"{parts['scheme']}://{parts['host']}{port}"
        if origin not in self._robots:
            self._robots[origin] = self._load_robots(origin)
        rules = self._robots[origin]
        if rules is None:
            return "unreachable"
        return "allowed" if rules.can_fetch(self.user_agent, url) else "disallowed"

    def _load_robots(self, origin: str):
        try:
            _, response = self._get(origin + "/robots.txt", check_robots=False)
            status = response.status_code
            body = self._read(response) if status == 200 else b""
            response.close()
        except Skip:
            return None                                        # unreachable robots.txt: stay away
        rules = robotparser.RobotFileParser()
        if status == 200:
            rules.parse(body.decode("utf-8", errors="replace").splitlines())
        elif status in (401, 403):
            rules.parse(["User-agent: *", "Disallow: /"])      # access denied: treat as "keep out"
        elif 400 <= status < 500:
            rules.parse([])                                    # no robots.txt: nothing is disallowed
        else:
            return None                                        # server error: stay away
        return rules

    def fetch_page(self, url: str) -> tuple:
        """(final URL, HTML bytes) of a page, or raises Skip with the reason."""
        final_url, response = self._get(url, check_robots=True)
        if response.status_code != 200:
            response.close()
            raise Skip(f"HTTP {response.status_code}")
        content_type = response.headers.get("Content-Type", "")
        if content_type and "html" not in content_type.lower():
            response.close()
            raise Skip("not an HTML page")
        return final_url, self._read(response)


def extract_links(html, base_url: str, max_links: int, rng: random.Random) -> list:
    """Up to max_links links from a page that point to another page of the same registered domain.

    The links are returned as text. They are not fetched.
    """
    base_domain = registered_domain(base_url)
    soup = BeautifulSoup(html, "html.parser")
    links, seen = [], set()
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if not href or href.startswith("#") or href.lower().startswith(("mailto:", "javascript:", "tel:", "data:")):
            continue
        try:
            absolute = urldefrag(urljoin(base_url, href)).url
        except ValueError:
            continue
        parts = parse_url(absolute)
        if parts["scheme"] not in ("http", "https") or not parts["host"] or not parts["port_valid"]:
            continue
        if registered_domain(absolute) != base_domain:
            continue
        if parts["path"] in ("", "/") and not parts["query"]:
            continue                                           # the homepage itself
        if parts["path"].lower().endswith(ASSET_EXTENSIONS) or len(absolute) > 2000:
            continue
        if any(ch.isspace() for ch in absolute) or "\ufffd" in absolute:
            continue                                           # spaces, or characters the page's encoding garbled
        url = normalise_url(absolute)
        if url not in seen:
            seen.add(url)
            links.append(url)
    if len(links) > max_links:
        chosen = set(rng.sample(range(len(links)), max_links))
        links = [link for position, link in enumerate(links) if position in chosen]
    return links


def load_tranco(top: int) -> tuple:
    """(domains, list id, list date) for the latest Tranco list, cut to the first `top` domains."""
    from tranco import Tranco

    TRANCO_CACHE.parent.mkdir(parents=True, exist_ok=True)
    ranking = Tranco(cache_dir=str(TRANCO_CACHE)).list()
    return ranking.top(top), ranking.list_id, ranking.date


def collect_legit(out_dir: Path, date: dt.date, rng: random.Random, sample: int = 300, top: int = 10_000,
                  max_links: int = 5, delay: float = 1.0, timeout: float = 10.0, tranco=None, fetcher=None) -> int:
    """Visit the homepages of a random sample of Tranco domains and save homepage and same-site links.

    Returns the number of URLs in today's file.
    """
    try:
        domains, list_id, list_date = tranco or load_tranco(top)
    except Exception as err:      # the tranco package raises several kinds of error when the list is unavailable
        note = f"{type(err).__name__}: {err}"[:200]
        print(f"  tranco: FAILED to load the list ({note}); skipped")
        append_log(out_dir, date, "legit", "tranco", "https://tranco-list.eu", "failed", note=note)
        return 0

    origin = f"https://tranco-list.eu/list/{list_id}/ (list of {list_date}, top {top})"
    flagged = phishing_hosts(out_dir)
    chosen = rng.sample(domains, min(sample, len(domains)))
    fetcher = fetcher or PoliteFetcher(domains, delay=delay, timeout=timeout)
    print(f"  tranco list {list_id} ({list_date}): visiting {len(chosen)} of the top {len(domains)} homepages, "
          f"{delay:g} s between requests")

    urls, reasons, visited = [], {}, 0
    try:
        for number, domain in enumerate(chosen, start=1):
            try:
                if domain in flagged:
                    raise Skip("host appears in a phishing feed")
                try:
                    final_url, html = fetcher.fetch_page(f"https://{domain}/")
                except Skip as first:
                    if not str(first).startswith("request failed"):
                        raise
                    final_url, html = fetcher.fetch_page(f"https://www.{domain}/")    # many sites only answer on www.
                visited += 1
                urls.append(normalise_url(final_url))
                urls.extend(extract_links(html, final_url, max_links, rng))
            except Skip as skipped:
                reasons[str(skipped)] = reasons.get(str(skipped), 0) + 1
            if number % 25 == 0:
                print(f"    {number}/{len(chosen)} domains, {visited} homepages read, {len(urls)} URLs so far", flush=True)
    except KeyboardInterrupt:
        print("  interrupted; saving what was collected so far")
    finally:
        new, total = save_urls(feed_path(out_dir, "legit", "tranco", date), urls)
        skipped_text = "; ".join(f"{count} x {reason}" for reason, count in sorted(reasons.items(), key=lambda kv: -kv[1]))
        note = f"{visited} of {len(chosen)} homepages read, {fetcher.n_requests} requests"
        append_log(out_dir, date, "legit", "tranco", origin, "ok" if visited else "failed", total, new,
                   f"{note}. Skipped: {skipped_text}" if skipped_text else note)
        print(f"  tranco: {note}; {new} new URLs, {total} in today's file")
        if skipped_text:
            print(f"  skipped: {skipped_text}")
    return total


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Collect fresh phishing and legitimate URLs into data/feeds/.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--phishing-only", action="store_true", help="download the phishing feed files only")
    group.add_argument("--legit-only", action="store_true", help="visit the legitimate homepages only")
    parser.add_argument("--sample", type=int, default=300, help="number of Tranco domains to visit (default 300)")
    parser.add_argument("--top", type=int, default=10_000, help="sample from the top N of the Tranco list (default 10000)")
    parser.add_argument("--links", type=int, default=5, help="same-site links kept per homepage (default 5)")
    parser.add_argument("--delay", type=float, default=1.0, help="seconds between requests to websites (default 1)")
    parser.add_argument("--timeout", type=float, default=10.0, help="seconds before a request is given up (default 10)")
    parser.add_argument("--max-per-feed", type=int, default=5000,
                        help="keep at most this many URLs per phishing feed per day, chosen at random (default 5000, 0 = all)")
    parser.add_argument("--seed", type=int, default=None, help="random seed (default: today's date as YYYYMMDD)")
    parser.add_argument("--out", type=Path, default=FEEDS_DIR, help="output folder (default data/feeds)")
    args = parser.parse_args(argv)

    # A "kill" from cron or the system is treated like Ctrl+C, so that what was collected so far is still saved.
    signal.signal(signal.SIGTERM, signal.default_int_handler)

    date = dt.date.today()
    rng = random.Random(args.seed if args.seed is not None else int(date.strftime("%Y%m%d")))
    args.out.mkdir(parents=True, exist_ok=True)
    print(f"Collecting for {date.isoformat()} into {args.out}")

    collected = 0
    if not args.legit_only:
        print("Phishing feeds (text files; the URLs in them are never opened):")
        collected += sum(collect_phishing(args.out, date, args.max_per_feed, rng).values())
    if not args.phishing_only:
        print("Legitimate homepages:")
        collected += collect_legit(args.out, date, rng, sample=args.sample, top=args.top, max_links=args.links,
                                   delay=args.delay, timeout=args.timeout)
    print(f"Done. Log: {args.out / LOG_NAME}")
    return 0 if collected else 1


if __name__ == "__main__":
    sys.exit(main())
