"""Build the fresh test set from everything collected in data/feeds/.

Reads every file named <label>__<source>__<date>.txt (written by src/collect.py) and writes
data/processed/fresh_urls.csv with the columns

    url, label, source, date_collected

Label convention: 1 = phishing, 0 = legitimate (the same as in the notebook).

Steps:
    1. normalise every URL (src/features.normalise_url) and drop lines that are not URLs
       (no host, a host without a dot, or spaces inside)
    2. remove duplicates: a URL that was collected several times is kept once, with its first date
    3. drop URLs that appear in both a phishing file and a legitimate file
    4. keep at most 3 URLs per registered domain, chosen at random with a fixed seed
    5. print the class balance

Everything is text work. No URL is requested, opened or resolved.

Run from the repository root:
    python src/build_fresh.py
"""

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))                      # so that "python src/build_fresh.py" can import src.features

from src.features import normalise_url, parse_url, registered_domain  # noqa: E402

FEEDS_DIR = ROOT / "data" / "feeds"
OUT_CSV = ROOT / "data" / "processed" / "fresh_urls.csv"
COLUMNS = ["url", "label", "source", "date_collected"]
LABELS = {"phishing": 1, "legit": 0}
CLASS_NAMES = {1: "phishing", 0: "legitimate"}
FILE_NAME_RE = re.compile(r"^(?P<label>[a-z]+)__(?P<source>[A-Za-z0-9_\-]+)__(?P<date>\d{4}-\d{2}-\d{2})\.txt$")


def read_feeds(feeds_dir: Path) -> pd.DataFrame:
    """All collected lines as a table: url (as written), label, source, date_collected."""
    rows, skipped = [], []
    for path in sorted(Path(feeds_dir).glob("*.txt")):
        match = FILE_NAME_RE.match(path.name)
        if not match or match["label"] not in LABELS:
            skipped.append(path.name)
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                rows.append((line.strip(), LABELS[match["label"]], match["source"], match["date"]))
    if skipped:
        print(f"Skipped files with an unexpected name: {', '.join(skipped)}")
    return pd.DataFrame(rows, columns=COLUMNS)


def is_usable(url: str) -> bool:
    """A normalised URL that can go into the test set: no spaces, and a host that is a name with a dot or an IP."""
    host = parse_url(url)["host"]
    readable = "\ufffd" not in url and not any(ch.isspace() for ch in url)      # U+FFFD marks a garbled character
    return bool(host) and ("." in host or ":" in host) and readable


def build_fresh(collected: pd.DataFrame, max_per_domain: int = 3, seed: int = 42) -> tuple:
    """Clean the collected lines. Returns (fresh table, dict of counts for the report)."""
    counts = {"lines read": len(collected)}
    table = collected.copy()
    table["url"] = [normalise_url(url) for url in table["url"].astype(object)]
    table["domain"] = [registered_domain(url) for url in table["url"]]
    table = table[pd.Series([is_usable(url) for url in table["url"]], index=table.index, dtype=bool)]
    counts["usable URLs"] = len(table)

    # A URL collected on several days or from several feeds is kept once, with its first date.
    table = table.sort_values(["date_collected", "source", "url"], kind="stable")
    labels_per_url = table.groupby("url")["label"].transform("nunique")
    counts["URLs listed as both phishing and legitimate (dropped)"] = int(table.loc[labels_per_url > 1, "url"].nunique())
    table = table[labels_per_url == 1].drop_duplicates(subset="url", keep="first")
    counts["after removing duplicates"] = len(table)

    # At most max_per_domain URLs per registered domain, so that no single site dominates the test.
    # The choice is random but repeatable: sort, shuffle with a fixed seed, keep the first few per domain.
    counts["registered domains"] = int(table["domain"].nunique())
    counts["domains with both labels"] = int((table.groupby("domain")["label"].nunique() > 1).sum())
    shuffled = table.sort_values("url", kind="stable").sample(frac=1.0, random_state=seed)
    table = shuffled.groupby("domain", sort=False).head(max_per_domain)
    counts[f"after keeping at most {max_per_domain} per domain"] = len(table)

    table = table.sort_values(["date_collected", "label", "source", "url"], kind="stable").reset_index(drop=True)
    return table[COLUMNS], counts


def report(fresh: pd.DataFrame, counts: dict) -> None:
    for name, value in counts.items():
        print(f"  {name}: {value:,}")
    if fresh.empty:
        print("No URLs. Run src/collect.py first.")
        return
    print(f"\nCollected from {fresh['date_collected'].min()} to {fresh['date_collected'].max()}")
    print("\nClass balance:")
    balance = fresh["label"].map(CLASS_NAMES).value_counts().rename_axis("class").to_frame("URLs")
    balance["share"] = (balance["URLs"] / balance["URLs"].sum()).map("{:.1%}".format)
    print(balance.to_string())
    print("\nBy source:")
    by_source = fresh.assign(label=fresh["label"].map(CLASS_NAMES)).groupby(["label", "source"]).size().to_frame("URLs")
    print(by_source.to_string())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Merge data/feeds/ into data/processed/fresh_urls.csv.")
    parser.add_argument("--feeds", type=Path, default=FEEDS_DIR, help="folder with the collected files (default data/feeds)")
    parser.add_argument("--out", type=Path, default=OUT_CSV, help="output file (default data/processed/fresh_urls.csv)")
    parser.add_argument("--max-per-domain", type=int, default=3, help="URLs kept per registered domain (default 3)")
    parser.add_argument("--seed", type=int, default=42, help="seed for choosing which URLs of a domain are kept (default 42)")
    args = parser.parse_args(argv)

    collected = read_feeds(args.feeds)
    print(f"Read {collected['source'].nunique() if len(collected) else 0} sources from {args.feeds}")
    fresh, counts = build_fresh(collected, args.max_per_domain, args.seed)
    report(fresh, counts)
    if fresh.empty:
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    fresh.to_csv(args.out, index=False)
    print(f"\nWrote {len(fresh):,} URLs to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
