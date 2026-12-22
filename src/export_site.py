"""Write the two data files that the "Try a link" box of the project website reads.

    site/model.js      the two logistic regressions of the notebook, as plain numbers
    site/suffixes.js   the public suffix list bundled with tldextract

The website scores a link in the browser with its own copy of the feature code (site/features.js).
For that it needs the weights of the models and the list that says where a registered domain ends.

The models are fitted here again, in the same way as in the notebook: the same 50,000 URLs, the same
split grouped by domain, the same preprocessing, and the settings that section 8.3 selected. The
script prints the scores on the held-out test set and on the fresh test set, so that they can be
compared with sections 8.4, 9.1 and 10 of the notebook. They must be the same. After a notebook
run that selects another model or other settings, change the SETTINGS block below to match it.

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
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))                      # so that "python src/export_site.py" can import src.features

from src.features import (  # noqa: E402
    _SUFFIX_LIST, BINARY_FEATURES, FEATURE_NAMES, HOST_FEATURES, LEGACY_TLDS, SUSPICIOUS_WORDS,
    feature_frame, normalise_url, parse_url, registered_domain,
)

# ---- SETTINGS: keep these equal to the notebook (settings cell of section 1, result of section 8.3) ----
RANDOM_STATE = 42
SAMPLE_SIZE = 50_000
TEST_FOLDS = 5
LOGREG_ALPHA = 0.001          # "Parameters: {'alpha': 0.001}" in section 8.3
THRESHOLD = 0.5
# ---------------------------------------------------------------------------------------------------------

RAW_CSV = ROOT / "data" / "raw" / "phiusiil.csv"
FRESH_CSV = ROOT / "data" / "processed" / "fresh_urls.csv"
SITE_DIR = ROOT / "site"
MODELS = {"main": HOST_FEATURES, "all": FEATURE_NAMES}     # Main model (host features), All-features model


def load_working_set() -> pd.DataFrame:
    """The notebook's working set: sections 2.1 to 2.3 and the cleaning of section 3."""
    raw = pd.read_csv(RAW_CSV, low_memory=False)
    raw.columns = [str(col).strip().lstrip("\ufeff") for col in raw.columns]
    data = raw[["URL", "label"]].rename(columns={"URL": "url_raw", "label": "label_phiusiil"})
    data = data.dropna(subset=["url_raw", "label_phiusiil"])
    data["url_raw"] = data["url_raw"].astype(str).str.strip()
    data = data[data["url_raw"] != ""]
    data["label"] = 1 - data["label_phiusiil"].astype(int)          # PhiUSIIL 1 = legitimate  ->  ours 1 = phishing
    data = data.drop_duplicates(subset="url_raw")
    if SAMPLE_SIZE is not None and SAMPLE_SIZE < len(data):
        data = data.groupby("label", group_keys=False).sample(frac=SAMPLE_SIZE / len(data), random_state=RANDOM_STATE)
    data = data.sample(frac=1.0, random_state=RANDOM_STATE).reset_index(drop=True)

    data["url"] = data["url_raw"].map(normalise_url)
    data = data[data["url"] != ""]
    labels_per_url = data.groupby("url")["label"].transform("nunique")
    data = data[labels_per_url == 1].drop_duplicates(subset="url").reset_index(drop=True)
    data["host"] = data["url"].map(lambda u: parse_url(u)["host"])
    data["domain"] = data["host"].map(registered_domain)
    data["domain"] = data["domain"].where(data["domain"] != "", data["url"])
    return data


def make_model(alpha: float) -> Pipeline:
    """log(1 + x) and standardise the counts, lengths and ratios; pass the yes/no flags through; logistic regression."""
    numeric = Pipeline([("log", FunctionTransformer(np.log1p)), ("scale", StandardScaler())])
    prep = ColumnTransformer([
        ("numeric", numeric, lambda frame: [col for col in frame.columns if col not in BINARY_FEATURES]),
        ("flags", "passthrough", lambda frame: [col for col in frame.columns if col in BINARY_FEATURES]),
    ])
    strength = "alpha" if "alpha" in LogisticRegression().get_params() else "C"     # scikit-learn 1.10 renamed C to alpha = 1 / C
    return Pipeline([("prep", prep), ("model", LogisticRegression(max_iter=2000, **{strength: alpha if strength == "alpha" else 1 / alpha}))])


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
    if not RAW_CSV.exists():
        print(f"{RAW_CSV.relative_to(ROOT)} not found. Run the notebook once; it downloads the dataset.")
        return 1
    data = load_working_set()
    X, y, groups = feature_frame(data["url"]), data["label"].astype(int), data["domain"]
    outer = StratifiedGroupKFold(n_splits=TEST_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    train_idx, test_idx = next(outer.split(X, y, groups))
    X_train, X_test, y_train, y_test = X.iloc[train_idx], X.iloc[test_idx], y.iloc[train_idx], y.iloc[test_idx]
    print(f"Working set: {len(data):,} URLs, {len(train_idx):,} for training and {len(test_idx):,} held out")

    fresh = None
    if FRESH_CSV.exists():
        fresh = pd.read_csv(FRESH_CSV, dtype={"url": "string"}).dropna(subset=["url", "label"])
        fresh["url"] = fresh["url"].astype(object).map(normalise_url)
        fresh = fresh[fresh["url"] != ""].drop_duplicates(subset="url").reset_index(drop=True)
        X_fresh, y_fresh = feature_frame(fresh["url"]), fresh["label"].astype(int)

    exported = {}
    for key, columns in MODELS.items():
        model = make_model(LOGREG_ALPHA).fit(X_train[columns], y_train)
        exported[key] = as_numbers(model, columns)
        for frame in (X_test, X_fresh) if fresh is not None else (X_test,):
            assert np.allclose(apply_numbers(exported[key], frame), model.predict_proba(frame[columns])[:, 1], atol=1e-9), \
                "the exported numbers do not reproduce the fitted model"

    print("Held-out test set (compare with sections 8.4 and 9.1 of the notebook):")
    for key in MODELS:
        describe(key, y_test, apply_numbers(exported[key], X_test))
    if fresh is not None:
        print("Fresh test set (compare with section 10 of the notebook):")
        for key in MODELS:
            describe(key, y_fresh, apply_numbers(exported[key], X_fresh))

    SITE_DIR.mkdir(exist_ok=True)
    write_js(
        SITE_DIR / "model.js",
        "// Written by src/export_site.py. Do not edit by hand.\n"
        "// The two logistic regressions of the notebook as plain numbers. For each feature: its weight and, for counts,\n"
        "// lengths and ratios, the mean and scale of log(1 + value) in the training set. Flags (0 or 1) are used as they are.\n"
        "// P(phishing) = 1 / (1 + exp(-(intercept + sum of weight * prepared value))). 1 = phishing, 0 = legitimate.",
        "PHISH_MODEL",
        {
            "threshold": THRESHOLD,
            "trainedOn": f"{len(train_idx):,} PhiUSIIL URLs",
            "suspiciousWords": list(SUSPICIOUS_WORDS),
            "legacyTlds": sorted(LEGACY_TLDS),
            "main": exported["main"],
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
