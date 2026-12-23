"""Tests for src/model.py, train.py's output and the saved model. Nothing touches the network.

Run from the repository root:  pytest
"""

import hashlib
import json
import math
import re
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))     # so that "src" can be imported

from src.features import FEATURE_NAMES, HOST_FEATURES  # noqa: E402
from src.model import (  # noqa: E402
    FEATURE_SETS, MAX_URL_LENGTH, OUTSIDE_CSV, RAW_CSV, SCORE_BAND_EDGES, SECOND_CSV, SHIPPED_FEATURES, check_url, confusion_counts,
    explain, give_or_take, load_outside_set, load_parts, make_url_pipeline, resampled_scores, score_bands, scores_from_counts,
    split_with_sides,
)

# Made-up links. None of them is a real phishing link.
LEGITIMATE = [f"https://www.{name}.com" for name in ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel")]
PHISHING = [f"http://secure-login.{name}-update.example.xyz/verify?id={n}" for n, name in enumerate(("india", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa"))]
URLS, LABELS = LEGITIMATE + PHISHING, [0] * len(LEGITIMATE) + [1] * len(PHISHING)


@pytest.fixture(scope="module")
def small_model():
    return make_url_pipeline("main").fit(URLS, LABELS)


# ----------------------------------------------------------------------------- the pipeline

def test_pipeline_goes_from_url_text_to_a_probability(small_model):
    proba = small_model.predict_proba(["https://www.zulu.com", "http://secure-login.yankee-update.example.xyz/verify"])[:, 1]
    assert proba.shape == (2,)
    assert 0 <= proba[0] < 0.5 < proba[1] <= 1


def test_the_model_that_ships_reads_the_host_without_the_port():
    assert SHIPPED_FEATURES == [name for name in HOST_FEATURES if name != "has_port"]
    assert len(SHIPPED_FEATURES) == 14 and len(HOST_FEATURES) == 15
    assert FEATURE_SETS == {"main": SHIPPED_FEATURES, "first": HOST_FEATURES, "all": FEATURE_NAMES}


@pytest.mark.parametrize("which, columns", [("main", SHIPPED_FEATURES), ("first", HOST_FEATURES), ("all", FEATURE_NAMES)])
def test_pipeline_reads_the_right_features(which, columns):
    model = make_url_pipeline(which).fit(URLS, LABELS)
    assert sorted(model.named_steps["prep"].get_feature_names_out()) == sorted(columns)


def test_main_model_ignores_scheme_www_and_path(small_model):
    ways = ["https://www.zulu.com", "http://www.zulu.com", "https://zulu.com", "https://www.zulu.com/about/contact.html", "ZULU.com"]
    proba = small_model.predict_proba(ways)[:, 1]
    assert np.allclose(proba, proba[0])


def test_main_model_ignores_a_written_port(small_model):
    # ":443" after https and ":80" after http are the same address as no port at all (notebook section 11.5).
    ways = ["https://www.zulu.com", "https://www.zulu.com:443", "http://zulu.com:80/verify", "https://zulu.com:8443"]
    proba = small_model.predict_proba(ways)[:, 1]
    assert np.allclose(proba, proba[0])


def test_saved_and_loaded_pipeline_gives_the_same_answers(small_model, tmp_path):
    path = tmp_path / "model.joblib"
    joblib.dump(small_model, path)
    loaded = joblib.load(path)
    assert np.array_equal(loaded.predict_proba(URLS), small_model.predict_proba(URLS))


def test_explain_adds_up_to_the_score(small_model):
    url = "http://secure-login.yankee-update.example.xyz/verify"
    reasons = explain(small_model, url)
    assert list(reasons.columns) == ["feature", "value", "push"]
    assert sorted(reasons["feature"]) == sorted(SHIPPED_FEATURES)
    assert list(reasons["push"].abs()) == sorted(reasons["push"].abs(), reverse=True)        # strongest first
    total = float(small_model.named_steps["model"].intercept_[0]) + float(reasons["push"].sum())
    probability = float(small_model.predict_proba([url])[0, 1])
    assert math.isclose(1 / (1 + math.exp(-total)), probability, rel_tol=1e-9)


# ----------------------------------------------------------------------------- the split of a second dataset

def test_split_with_sides_keeps_a_placed_domain_on_its_side():
    rows = []
    for d in range(60):                                        # 60 made-up domains with 4 URLs each, half of them phishing
        rows += [{"url": f"http://site{d}.example/{n}", "label": d % 2, "domain": f"site{d}.example"} for n in range(4)]
    data = pd.DataFrame(rows)
    placed_train, placed_test = {f"site{d}.example" for d in range(0, 10)}, {f"site{d}.example" for d in range(10, 16)}
    train_idx, test_idx = split_with_sides(data, placed_train, placed_test)

    assert sorted(np.concatenate([train_idx, test_idx])) == list(range(len(data)))        # every row on exactly one side
    train_domains, test_domains = set(data["domain"].iloc[train_idx]), set(data["domain"].iloc[test_idx])
    assert not train_domains & test_domains                                               # no domain on both sides
    assert placed_train <= train_domains and placed_test <= test_domains                  # a placed domain keeps its side
    free_in_test = test_domains - placed_test
    assert 0 < len(free_in_test) < 44 / 2                      # the other 44 domains are split too, most of them for training
    again = split_with_sides(data, placed_train, placed_test)
    assert np.array_equal(train_idx, again[0]) and np.array_equal(test_idx, again[1])     # the same split every time


# ----------------------------------------------------------------------------- the three dataset files

# sha256 of the files in data/raw, as the README lists them. They are the published files, compressed and otherwise unchanged.
DATASETS = {
    RAW_CSV: "240978aa66041d72ce5c22493ebf86587fa67fdcb18ab9bdf65a3d0864437b31",
    SECOND_CSV: "542046f33dc45aaa83323bc80d540eb71a4a225a556be00c22e3f4932083154c",
    OUTSIDE_CSV: "93edae8a941557b624c55a994189480753535ecd9055d684e56ff9de84ad7678",
}
with_data = pytest.mark.skipif(not all(path.exists() for path in DATASETS), reason="the dataset files of data/raw are missing")


@with_data
@pytest.mark.parametrize("path", list(DATASETS), ids=lambda path: path.name)
def test_dataset_file_is_the_one_the_readme_describes(path):
    assert hashlib.sha256(path.read_bytes()).hexdigest() == DATASETS[path]


@pytest.fixture(scope="module")
def parts():
    return load_parts()


@with_data
def test_parts_have_the_sizes_of_the_notebook(parts):
    sizes = {name: len(table) for name, table in parts.items()}
    assert sizes == {"first_train": 40_000, "first_test": 10_000, "second_train": 38_678, "second_test": 10_981, "train": 78_678}
    for table in parts.values():
        assert set(table["label"].unique()) == {0, 1}          # 1 = phishing, 0 = legitimate, both in every part


@with_data
def test_no_url_and_no_domain_is_on_both_sides(parts):
    train, tests = parts["train"], pd.concat([parts["first_test"], parts["second_test"]])
    assert not train["url"].duplicated().any()                 # a URL of both datasets is counted once
    assert not tests["url"].duplicated().any()
    assert not set(train["url"]) & set(tests["url"])
    assert not set(train["domain"]) & set(tests["domain"])


@with_data
def test_outside_set_shares_no_domain_with_the_training_set(parts):
    outside = load_outside_set(parts["train"]["domain"])
    assert len(outside) == 9_128 and int(outside["label"].sum()) == 4_394
    assert not set(outside["domain"]) & set(parts["train"]["domain"])
    assert len(load_outside_set()) > len(outside)              # without the argument, nothing is left out


# ----------------------------------------------------------------------------- scores with a range

def test_scores_from_counts():
    scores = scores_from_counts(tp=6, fp=2, fn=4, tn=8)
    assert scores["recall"] == pytest.approx(0.6)
    assert scores["false positive rate"] == pytest.approx(0.2)
    assert scores["f1"] == pytest.approx(12 / 18)
    assert scores_from_counts(0, 0, 0, 0) == {"f1": 0, "recall": 0, "false positive rate": 0}      # nothing to score, no division by zero


def test_confusion_counts():
    assert confusion_counts([1, 1, 0, 0, 1], [1, 0, 0, 1, 1]) == {"TP": 2, "FP": 1, "FN": 1, "TN": 1}


def test_resampling_is_repeatable_and_stays_in_range():
    rng = np.random.default_rng(0)
    labels, predicted = rng.integers(0, 2, 300), rng.integers(0, 2, 300)
    domains = [f"site{n % 60}.example" for n in range(300)]
    first = resampled_scores(labels, predicted, domains, rounds=200)
    again = resampled_scores(labels, predicted, domains, rounds=200)
    assert first.equals(again)
    assert first.shape == (200, 3) and list(first.columns) == ["f1", "recall", "false positive rate"]
    assert ((first >= 0) & (first <= 1)).all().all()
    assert not first.equals(resampled_scores(labels, predicted, domains, rounds=200, seed=7))


def test_a_perfect_prediction_has_no_range():
    labels = [0, 1] * 50
    scores = resampled_scores(labels, labels, [f"site{n}.example" for n in range(100)], rounds=100)
    assert (scores["recall"] == 1).all() and (scores["false positive rate"] == 0).all()
    assert give_or_take(scores["f1"]) == 0


def test_urls_of_one_domain_are_drawn_together():
    # 10 domains with 20 URLs each. The predictions are wrong on every URL of two domains and right elsewhere,
    # so a resampled copy contains those mistakes in blocks of 20: its recall is always a multiple of 0.1.
    labels = [1] * 200
    domains = [f"site{n // 20}.example" for n in range(200)]
    predicted = [0 if n // 20 < 2 else 1 for n in range(200)]
    together = resampled_scores(labels, predicted, domains, rounds=300)["recall"]
    assert np.allclose(together * 10, np.round(together * 10))
    one_by_one = resampled_scores(labels, predicted, list(range(200)), rounds=300)["recall"]      # every URL its own group
    assert give_or_take(together) > 2 * give_or_take(one_by_one)


def test_give_or_take_is_half_the_middle_95_percent():
    assert give_or_take(np.arange(0, 1001)) == pytest.approx(475.0)


def test_score_bands_count_every_score_once():
    labels = [0, 0, 1, 0, 1, 1, 1]
    proba = [0.0, 0.19, 0.2, 0.5, 0.5, 0.8, 1.0]              # an edge belongs to the band above it, 1.0 to the last band
    bands = score_bands(labels, proba)
    assert [(band["from"], band["to"]) for band in bands] == list(zip(SCORE_BAND_EDGES[:-1], SCORE_BAND_EDGES[1:]))
    assert [band["urls"] for band in bands] == [2, 1, 2, 0, 2]
    assert [band["phishing_share"] for band in bands] == [0.0, 1.0, 0.5, None, 1.0]      # an empty band has no share


# ----------------------------------------------------------------------------- input check of the app

@pytest.mark.parametrize("text, url", [
    ("example.com", "http://example.com"),
    ("  https://docs.python.org/3/  ", "https://docs.python.org/3/"),
    ("hxxps://www[.]example[.]com/a", "https://www.example.com/a"),
    ("http://192.0.2.10/login", "http://192.0.2.10/login"),
    ("example.com:8080/x", "http://example.com:8080/x"),
])
def test_check_url_accepts_links(text, url):
    assert check_url(text) == (url, "")


@pytest.mark.parametrize("text", [
    "", "   ", "hello", "-5", "42", "two words.com", "line\nbreak.com", "ftp://example.com/a", "mailto:someone@example.com",
    "javascript:alert(1)", "http://localhost/", "http://www./", "example.c0m", "x" * (MAX_URL_LENGTH + 1),
])
def test_check_url_refuses_what_is_not_a_link(text):
    url, problem = check_url(text)
    assert url == "" and problem


# ----------------------------------------------------------------------------- the files train.py wrote

MODEL_FILE, INFO_FILE = ROOT / "model.joblib", ROOT / "model_info.json"
SAVED_MODELS = {"main": MODEL_FILE, "first": ROOT / "model_first.joblib", "all": ROOT / "model_all_features.joblib"}
saved = pytest.mark.skipif(
    not (INFO_FILE.exists() and all(path.exists() for path in SAVED_MODELS.values())), reason="run `python train.py` first",
)


@saved
def test_saved_model_is_one_pipeline_from_text_to_probability():
    model = joblib.load(MODEL_FILE)
    assert [name for name, _ in model.steps] == ["features", "prep", "model"]
    proba = model.predict_proba(["https://www.example.com", "example.com/login"])[:, 1]
    assert ((proba > 0) & (proba < 1)).all()


@saved
@pytest.mark.parametrize("which", list(SAVED_MODELS))
def test_saved_model_reads_its_features(which):
    model = joblib.load(SAVED_MODELS[which])
    assert sorted(model.named_steps["prep"].get_feature_names_out()) == sorted(FEATURE_SETS[which])


@saved
def test_saved_model_gives_one_answer_however_the_address_is_written():
    """The rewrite check of notebook section 11.5, on the model that ships: the scheme, "www.", the path and a
    written port do not change its answer. The first model reads the port, so the same check is not asked of it."""
    model = joblib.load(MODEL_FILE)
    for host in ("example.com", "docs.example.org", "secure-login.example-update.xyz", "192.0.2.10"):
        ways = [f"https://{host}", f"http://{host}", f"https://{host}:443", f"http://{host}:80", f"https://{host}:8443/login",
                f"https://{host}/about/contact.html", f"https://{host}/login?next=/account#top"]
        if host[0].isalpha():
            ways.append(f"https://www.{host}")
        proba = model.predict_proba(ways)[:, 1]
        assert np.allclose(proba, proba[0]), host


@saved
@pytest.mark.parametrize("which", list(SAVED_MODELS))
def test_saved_model_is_the_model_of_the_website(which):
    """app.py (the .joblib files) and the website (site/model.js) must give the same score for the same link."""
    text = (ROOT / "site" / "model.js").read_text(encoding="utf-8")
    numbers = json.loads(re.search(r"window\.PHISH_MODEL = (\{.*\});", text, re.S).group(1))[which]
    model = joblib.load(SAVED_MODELS[which])
    logreg = model.named_steps["model"]
    weights = dict(zip(model.named_steps["prep"].get_feature_names_out(), logreg.coef_[0]))
    assert float(logreg.intercept_[0]) == pytest.approx(numbers["intercept"], abs=1e-9)
    assert {entry["name"] for entry in numbers["features"]} == set(weights)
    for entry in numbers["features"]:
        assert weights[entry["name"]] == pytest.approx(entry["weight"], abs=1e-9)


@saved
def test_saved_scores_are_consistent():
    info = json.loads(INFO_FILE.read_text(encoding="utf-8"))
    assert info["features"] == SHIPPED_FEATURES
    assert info["training_urls"] == sum(info["training_urls_by_dataset"].values())
    for name in ("test", "second_test", "fresh", "outside"):
        if name not in info:                                               # no fresh set was collected
            assert name == "fresh"
            continue
        part = info[name]
        assert part["phishing"] + part["legitimate"] == part["urls"]
        for key in ("baseline_majority", "baseline_one_rule", "main", "first", "all"):
            if key not in part:
                continue
            s = part[key]
            assert s["TP"] + s["FP"] + s["FN"] + s["TN"] == part["urls"]
            assert s["TP"] + s["FN"] == part["phishing"]
            assert s["f1"] == pytest.approx(scores_from_counts(s["TP"], s["FP"], s["FN"], s["TN"])["f1"], abs=1e-6)
            assert s["balanced_accuracy"] == pytest.approx((s["recall"] + 1 - s["false_positive_rate"]) / 2, abs=1e-6)
            assert s["f1_give_or_take"] >= 0
        assert {"main", "first", "baseline_one_rule"} <= set(part)
        assert part["main_minus_one_rule_f1"] == pytest.approx(part["main"]["f1"] - part["baseline_one_rule"]["f1"], abs=1e-6)
    assert info["test"]["baseline_majority"]["TP"] == 0                    # it never says "phishing"

    # The bands and the thresholds are counted on the two held-out test parts together.
    held_out = [info["test"], info["second_test"]]
    assert info["held_out_urls"] == sum(part["urls"] for part in held_out)
    assert sum(band["urls"] for band in info["score_bands"]) == info["held_out_urls"]
    recalls = [row["recall"] for row in info["thresholds"]]
    assert recalls == sorted(recalls, reverse=True)                        # a higher threshold never catches more
    at_half = min(info["thresholds"], key=lambda row: abs(row["threshold"] - info["threshold"]))
    caught, phishing = sum(part["main"]["TP"] for part in held_out), sum(part["phishing"] for part in held_out)
    assert at_half["recall"] == pytest.approx(caught / phishing, abs=1e-4)
