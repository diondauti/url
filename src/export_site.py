"""Write the three data files that the project website reads.

    site/model.js      three logistic regressions of the notebook, as plain numbers, and how often each band
                       of main-model scores was phishing on the held-out test parts of the two datasets
    site/suffixes.js   the public suffix list bundled with tldextract
    site/scores.js     how the main model scored the links we collected ourselves: how many legitimate and how
                       many phishing links landed on each step of the scale (the figure with the alarm level)

The website scores a link in the browser with its own copy of the feature code (site/features.js).
For that it needs the weights of the models and the list that says where a registered domain ends.

    main    the model that ships: the retrained model of section 11 (14 host features, two datasets)
    first   the first model of sections 6 to 10 (15 host features, PhiUSIIL only), kept for the comparison
    all     the all-features model (35 features, PhiUSIIL only), kept as the warning example

The models are fitted here again with the code that train.py uses (src/model.py), which repeats the notebook:
the same URLs, the same splits grouped by domain, the same preprocessing, and the settings that section 8.3
selected. The script prints the scores on every test set, so that they can be compared with sections 8.5, 9, 10
and 11.7 of the notebook. They must be the same.

Everything is text work. No URL is requested, opened or resolved.

Run from the repository root:
    python src/export_site.py
"""

import json
import sys
from pathlib import Path

import idna
import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))                      # so that "python src/export_site.py" can import src.features

from src.features import (  # noqa: E402
    _SUFFIX_LIST, BINARY_FEATURES, LEGACY_TLDS, SUSPICIOUS_WORDS, feature_frame,
)
from src.model import (  # noqa: E402
    FEATURE_SETS, LOGREG_ALPHA, MAX_URL_LENGTH, OUTSIDE_CSV, RAW_CSV, SECOND_CSV, THRESHOLD, load_fresh, load_outside_set, load_parts,
    make_classifier, score_bands,
)

SITE_DIR = ROOT / "site"
MODELS = FEATURE_SETS                               # "main", "first" and "all": see the top of this file
TRAINED_ON = {"main": "train", "first": "first_train", "all": "first_train"}      # the part of load_parts() each one is fitted on
SCORE_STEPS = 50                                    # the figure with the alarm level cuts the scale into steps of two points


def as_numbers(model: Pipeline, columns: list) -> dict:
    """The fitted model as numbers that a few lines of JavaScript can apply."""
    prep, logreg = model.named_steps["prep"], model.named_steps["model"]
    scaler = prep.named_transformers_["numeric"].named_steps["scale"]
    numeric = [col for col in columns if col not in BINARY_FEATURES]
    flags = [col for col in columns if col in BINARY_FEATURES]
    weight = dict(zip(numeric + flags, logreg.coef_[0]))            # the preprocessor puts the numeric columns first
    mean, scale = dict(zip(numeric, scaler.mean_)), dict(zip(numeric, scaler.scale_))
    features = []
    for col in columns:
        entry = {"name": col, "weight": float(weight[col]), "flag": col in BINARY_FEATURES}
        if col in numeric:
            entry.update(mean=float(mean[col]), scale=float(scale[col]))
        features.append(entry)
    return {"intercept": float(logreg.intercept_[0]), "features": features}


def apply_numbers(numbers: dict, frame: pd.DataFrame) -> np.ndarray:
    """P(phishing) from the exported numbers alone. Used to check that nothing was lost in the export."""
    score = np.full(len(frame), numbers["intercept"])
    for entry in numbers["features"]:
        values = frame[entry["name"]].to_numpy()
        if not entry["flag"]:
            values = (np.log1p(values) - entry["mean"]) / entry["scale"]
        score += entry["weight"] * values
    return 1 / (1 + np.exp(-score))


def score_counts(labels, proba) -> dict:
    """How many legitimate and how many phishing links scored on each step of the scale.

    Step k holds the scores from k/50 up to, but not including, (k + 1)/50, and the last step also holds a score
    of exactly 1. So an alarm level of k/50 flags exactly the links of step k and of every step above it. At
    25/50, the level of the model, those are the true and the false positives of the notebook. The highest
    level, 50/50, has no step above it: the figure shows it as flagging nothing, which is right as long as no
    link scored exactly 1 (main() checks that).
    """
    labels = np.asarray(labels).astype(int)
    edges = np.arange(SCORE_STEPS + 1) / SCORE_STEPS
    step = np.clip(np.searchsorted(edges, np.asarray(proba, dtype=float), side="right") - 1, 0, SCORE_STEPS - 1)
    return {
        "legitimate": np.bincount(step[labels == 0], minlength=SCORE_STEPS).tolist(),
        "phishing": np.bincount(step[labels == 1], minlength=SCORE_STEPS).tolist(),
    }


def describe(name: str, labels, proba) -> None:
    tn, fp, fn, tp = confusion_matrix(labels, (proba >= THRESHOLD).astype(int), labels=[0, 1]).ravel()
    print(f"  {name:<5} TP {tp:>6,}  FP {fp:>6,}  FN {fn:>6,}  TN {tn:>6,}   recall {tp / (tp + fn):.1%}   false alarms {fp / (fp + tn):.1%}")


def suffix_rules() -> list:
    """The suffix rules that src/features.py uses, each also in its ASCII ("xn--") spelling."""
    rules = set(_SUFFIX_LIST._get_tld_extractor().tlds_excl_private)
    for rule in list(rules):
        if not rule.isascii():
            labels = [label if label.isascii() else idna.encode(label).decode("ascii") for label in rule.split(".")]
            rules.add(".".join(labels))
    return sorted(rules)


def write_js(path: Path, comment: str, name: str, value) -> None:
    body = json.dumps(value, ensure_ascii=False, indent=1) if isinstance(value, dict) else value
    path.write_text(f"{comment}\nwindow.{name} = {body};\n", encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.0f} kB)")


def main() -> int:
    for path in (RAW_CSV, SECOND_CSV, OUTSIDE_CSV):
        if not path.exists():
            print(f"{path.relative_to(ROOT)} not found. It is part of the repository; restore it, or run the notebook, which downloads it.")
            return 1
    parts = load_parts()
    train = parts["train"]
    print(f"Combined training set: {len(train):,} URLs ({len(parts['first_train']):,} from PhiUSIIL, {len(parts['second_train']):,} from the second dataset)")

    # Every set a model is scored on: (title, where the notebook has the same numbers, table with url and label)
    tests = [
        ("PhiUSIIL test set", "sections 8.5, 9 and 11.7", parts["first_test"]),
        ("Second dataset, test part", "section 11.7", parts["second_test"]),
    ]
    fresh = load_fresh()
    if fresh is not None:
        tests.append(("Fresh set", "sections 10 and 11.7", fresh))
    tests.append(("Outside set (used for choosing)", "section 11.7", load_outside_set(train["domain"])))
    frames = [(title, where, feature_frame(table["url"]), table["label"].astype(int)) for title, where, table in tests]

    exported = {}
    for key, columns in MODELS.items():
        fitted_on = parts[TRAINED_ON[key]]
        model = make_classifier(LOGREG_ALPHA).fit(feature_frame(fitted_on["url"])[columns], fitted_on["label"].astype(int))
        exported[key] = as_numbers(model, columns)
        for _title, _where, frame, _labels in frames:
            assert np.allclose(apply_numbers(exported[key], frame), model.predict_proba(frame[columns])[:, 1], atol=1e-9), \
                "the exported numbers do not reproduce the fitted model"

    for title, where, frame, labels in frames:
        print(f"{title} (compare with {where} of the notebook):")
        for key in MODELS:
            describe(key, labels, apply_numbers(exported[key], frame))

    # How often each band of main-model scores was phishing, counted on the two held-out test parts together:
    # URLs of the two datasets that no model was trained on. train.py writes the same numbers to model_info.json.
    held_out = pd.concat([parts["first_test"], parts["second_test"]], ignore_index=True)
    bands = score_bands(held_out["label"].astype(int), apply_numbers(exported["main"], feature_frame(held_out["url"])))

    SITE_DIR.mkdir(exist_ok=True)
    write_js(
        SITE_DIR / "model.js",
        "// Written by src/export_site.py. Do not edit by hand.\n"
        "// Three logistic regressions of the notebook as plain numbers. For each feature: its weight and, for counts,\n"
        "// lengths and ratios, the mean and scale of log(1 + value) in the training set. Flags (0 or 1) are used as they are.\n"
        "// P(phishing) = 1 / (1 + exp(-(intercept + sum of weight * prepared value))). 1 = phishing, 0 = legitimate.\n"
        "// main: the model the page uses (section 11 of the notebook: 14 features of the host name, two datasets).\n"
        "// first: the first model (15 features of the host name, PhiUSIIL only). all: 35 features, PhiUSIIL only.\n"
        "// scoreBands: of the held-out test links whose main-model score fell in a band, the share that was phishing.\n"
        "// maxUrlLength: the longest text the page accepts as one link, as in src/model.py.",
        "PHISH_MODEL",
        {
            "threshold": THRESHOLD,
            "trainedOn": f"{len(train):,} URLs: {len(parts['first_train']):,} of PhiUSIIL and {len(parts['second_train']):,} of the second dataset",
            "maxUrlLength": MAX_URL_LENGTH,
            "scoreBands": [
                {"from": band["from"], "to": band["to"], "urls": band["urls"], "phishingShare": band["phishing_share"]}
                for band in bands
            ],
            "suspiciousWords": list(SUSPICIOUS_WORDS),
            "legacyTlds": sorted(LEGACY_TLDS),
            "main": exported["main"],
            "first": exported["first"],
            "all": exported["all"],
        },
    )
    rules = suffix_rules()
    lines, line = [], ""
    for rule in rules:                                     # a long list, wrapped so that the file stays readable
        if line and len(line) + len(rule) + 1 > 150:
            lines.append(line)
            line = ""
        line = f"{line} {rule}" if line else rule
    lines.append(line)
    write_js(
        SITE_DIR / "suffixes.js",
        "// Written by src/export_site.py. Do not edit by hand.\n"
        "// The Public Suffix List (ICANN section) as bundled with the Python package tldextract, the copy that\n"
        "// src/features.py uses. Rules with letters outside ASCII are also listed in their \"xn--\" spelling.\n"
        "// Source: https://publicsuffix.org. The list is subject to the terms of the Mozilla Public License, v. 2.0:\n"
        "// https://mozilla.org/MPL/2.0/",
        "PUBLIC_SUFFIXES",
        "(\n" + " +\n".join(json.dumps(text + " ", ensure_ascii=False) for text in lines) + "\n).trim().split(\" \")",
    )

    if fresh is None:
        print("data/processed/fresh_urls.csv not found, so site/scores.js was not written.")
        return 0
    fresh_frame, fresh_labels = next((frame, labels.to_numpy()) for title, _where, frame, labels in frames if title == "Fresh set")
    proba = apply_numbers(exported["main"], fresh_frame)
    counts = score_counts(fresh_labels, proba)
    level = round(THRESHOLD * SCORE_STEPS)                 # the step where the model starts to answer "phishing"
    assert sum(counts["phishing"][level:]) == int(((proba >= THRESHOLD) & (fresh_labels == 1)).sum())
    assert sum(counts["legitimate"][level:]) == int(((proba >= THRESHOLD) & (fresh_labels == 0)).sum())
    assert sum(counts["phishing"]) + sum(counts["legitimate"]) == len(fresh_labels)
    assert proba.max() < 1, "a link scored exactly 1: the figure would not count it at the alarm level of 100%"
    scores = {"step": 1 / SCORE_STEPS, **counts}
    write_js(
        SITE_DIR / "scores.js",
        "// Written by src/export_site.py. Do not edit by hand.\n"
        "// How the model of the page (\"main\" in model.js) scored the links we collected ourselves (section 10 of the\n"
        "// notebook). The scale from 0 to 1 is cut into steps of 0.02. For each step: how many legitimate and how many\n"
        "// phishing links scored from its lower end up to, but not including, its upper end. The last step also holds\n"
        "// a score of exactly 1. An alarm level of k x 0.02 flags the links of step k and of every step above it.",
        "PHISH_SCORES",
        "{\n" + ",\n".join(f" {json.dumps(key)}: {json.dumps(value)}" for key, value in scores.items()) + "\n}",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
