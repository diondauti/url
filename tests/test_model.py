"""Tests for src/model.py, train.py's output and the saved model. Nothing touches the network.

Run from the repository root:  pytest
"""

import json
import math
import re
import sys
from pathlib import Path

import joblib
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))     # so that "src" can be imported

from src.features import FEATURE_NAMES, HOST_FEATURES  # noqa: E402
from src.model import (  # noqa: E402
    MAX_URL_LENGTH, SCORE_BAND_EDGES, check_url, confusion_counts, explain, give_or_take, make_url_pipeline, resampled_scores,
    score_bands, scores_from_counts,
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


@pytest.mark.parametrize("which, columns", [("main", HOST_FEATURES), ("all", FEATURE_NAMES)])
def test_pipeline_reads_the_right_features(which, columns):
    model = make_url_pipeline(which).fit(URLS, LABELS)
    assert sorted(model.named_steps["prep"].get_feature_names_out()) == sorted(columns)


def test_main_model_ignores_scheme_www_and_path(small_model):
    ways = ["https://www.zulu.com", "http://www.zulu.com", "https://zulu.com", "https://www.zulu.com/about/contact.html", "ZULU.com"]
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
    assert sorted(reasons["feature"]) == sorted(HOST_FEATURES)
    assert list(reasons["push"].abs()) == sorted(reasons["push"].abs(), reverse=True)        # strongest first
    total = float(small_model.named_steps["model"].intercept_[0]) + float(reasons["push"].sum())
    probability = float(small_model.predict_proba([url])[0, 1])
    assert math.isclose(1 / (1 + math.exp(-total)), probability, rel_tol=1e-9)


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
saved = pytest.mark.skipif(not (MODEL_FILE.exists() and INFO_FILE.exists()), reason="run `python train.py` first")


@saved
def test_saved_model_is_one_pipeline_from_text_to_probability():
    model = joblib.load(MODEL_FILE)
    assert [name for name, _ in model.steps] == ["features", "prep", "model"]
    proba = model.predict_proba(["https://www.example.com", "example.com/login"])[:, 1]
    assert ((proba > 0) & (proba < 1)).all()


@saved
def test_saved_model_is_the_model_of_the_website():
    """app.py (model.joblib) and the website (site/model.js) must give the same score for the same link."""
    text = (ROOT / "site" / "model.js").read_text(encoding="utf-8")
    numbers = json.loads(re.search(r"window\.PHISH_MODEL = (\{.*\});", text, re.S).group(1))["main"]
    model = joblib.load(MODEL_FILE)
    logreg = model.named_steps["model"]
    weights = dict(zip(model.named_steps["prep"].get_feature_names_out(), logreg.coef_[0]))
    assert float(logreg.intercept_[0]) == pytest.approx(numbers["intercept"], abs=1e-9)
    assert {entry["name"] for entry in numbers["features"]} == set(weights)
    for entry in numbers["features"]:
        assert weights[entry["name"]] == pytest.approx(entry["weight"], abs=1e-9)


@saved
def test_saved_scores_are_consistent():
    info = json.loads(INFO_FILE.read_text(encoding="utf-8"))
    for key in ("baseline_majority", "baseline_one_rule", "main", "all"):
        s = info["test"][key]
        assert s["TP"] + s["FP"] + s["FN"] + s["TN"] == info["test_urls"]
        assert s["f1"] == pytest.approx(scores_from_counts(s["TP"], s["FP"], s["FN"], s["TN"])["f1"], abs=1e-6)
        assert s["f1_give_or_take"] >= 0
    assert info["test"]["baseline_majority"]["TP"] == 0                    # it never says "phishing"
    assert info["test"]["main_minus_one_rule_f1"] == pytest.approx(info["test"]["main"]["f1"] - info["test"]["baseline_one_rule"]["f1"], abs=1e-6)
    assert sum(band["urls"] for band in info["score_bands"]) == info["test_urls"]
    recalls = [row["recall"] for row in info["thresholds"]]
    assert recalls == sorted(recalls, reverse=True)                        # a higher threshold never catches more
    at_half = min(info["thresholds"], key=lambda row: abs(row["threshold"] - info["threshold"]))
    assert at_half["recall"] == pytest.approx(info["test"]["main"]["recall"], abs=1e-4)
