"""Tests for src/build_fresh.py. Text files in a temporary folder; nothing touches the network.

Run from the repository root:  pytest
"""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # so that "src" can be imported

from src import build_fresh  # noqa: E402
from src.features import registered_domain  # noqa: E402


def write(folder: Path, name: str, urls) -> None:
    (folder / name).write_text("".join(f"{url}\n" for url in urls), encoding="utf-8")


def make_feeds(folder: Path) -> None:
    write(folder, "phishing__openphish__2026-12-21.txt", [
        "http://a.example.com/login", "http://b.example.com/x", "http://c.example.com/y", "http://d.example.com/z",
        "http://evil.example.net/verify", "http://both.example.org/page",
    ])
    write(folder, "phishing__openphish__2026-12-22.txt", [
        "http://evil.example.net/verify",              # seen again a day later
        "HTTP://Evil.Example.NET/verify",              # the same URL, written differently
        "http://192.0.2.7/pay", "not a url at all", "", "   ",
    ])
    write(folder, "legit__tranco__2026-12-22.txt", [
        "https://www.example.de/", "https://www.example.de/about", "https://shop.example.de/cart",
        "https://www.example.de/contact", "https://www.example.de/jobs",
        "http://both.example.org/page",                # also listed as phishing: must be dropped
    ])
    write(folder, "notes.txt", ["https://ignored.example.com/"])            # unexpected file name
    (folder / "collection_log.csv").write_text("date,source\n2026-12-22,x\n", encoding="utf-8")


def test_read_feeds_takes_label_source_and_date_from_the_file_name(tmp_path):
    make_feeds(tmp_path)
    collected = build_fresh.read_feeds(tmp_path)
    assert list(collected.columns) == ["url", "label", "source", "date_collected"]
    assert set(collected["source"]) == {"openphish", "tranco"}
    assert set(collected["label"]) == {0, 1}
    assert collected.loc[collected["source"] == "tranco", "label"].eq(0).all()        # legit = 0
    assert collected.loc[collected["source"] == "openphish", "label"].eq(1).all()     # phishing = 1
    assert not collected["url"].str.contains("ignored").any()


def test_build_fresh_cleans_dedupes_and_caps(tmp_path):
    make_feeds(tmp_path)
    fresh, counts = build_fresh.build_fresh(build_fresh.read_feeds(tmp_path), max_per_domain=3, seed=42)

    assert list(fresh.columns) == ["url", "label", "source", "date_collected"]
    assert fresh["url"].is_unique
    assert set(fresh["label"]) == {0, 1}

    # duplicates: the URL seen on two days is kept once, with the first date
    evil = fresh[fresh["url"] == "http://evil.example.net/verify"]
    assert len(evil) == 1 and evil["date_collected"].item() == "2026-12-21"

    # a URL listed with both labels is dropped altogether
    assert "http://both.example.org/page" not in set(fresh["url"])
    assert counts["URLs listed as both phishing and legitimate (dropped)"] == 1

    # at most 3 URLs per registered domain (example.com had 4, example.de had 5)
    per_domain = fresh["url"].map(registered_domain).value_counts()
    assert per_domain.max() == 3
    assert per_domain["example.com"] == 3 and per_domain["example.de"] == 3
    assert per_domain["192.0.2.7"] == 1

    # junk lines are gone and the counts add up
    assert not fresh["url"].str.contains("not a url").any()
    assert counts["after keeping at most 3 per domain"] == len(fresh) == 8


def test_build_is_repeatable_and_independent_of_file_order(tmp_path):
    make_feeds(tmp_path)
    collected = build_fresh.read_feeds(tmp_path)
    first, _ = build_fresh.build_fresh(collected, seed=42)
    second, _ = build_fresh.build_fresh(collected.sample(frac=1.0, random_state=7), seed=42)
    pd.testing.assert_frame_equal(first, second)


def test_main_writes_the_csv_and_reports_balance(tmp_path, capsys):
    feeds, out = tmp_path / "feeds", tmp_path / "processed" / "fresh_urls.csv"
    feeds.mkdir()
    make_feeds(feeds)
    assert build_fresh.main(["--feeds", str(feeds), "--out", str(out)]) == 0
    written = pd.read_csv(out)
    assert list(written.columns) == ["url", "label", "source", "date_collected"]
    assert len(written) == 8
    printed = capsys.readouterr().out
    assert "Class balance" in printed and "phishing" in printed and "legitimate" in printed


def test_main_with_no_feeds_writes_nothing(tmp_path):
    out = tmp_path / "fresh_urls.csv"
    assert build_fresh.main(["--feeds", str(tmp_path), "--out", str(out)]) == 1
    assert not out.exists()
