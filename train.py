"""Rebuild the final model from data/raw and save it for the app.

    python train.py

Writes three files in the repository root:

    model.joblib                the final model: one scikit-learn Pipeline, URL text in, P(phishing) out
    model_all_features.joblib   the all-features model, kept only as the warning example the app can show
    model_info.json             what the app says about the model: test scores with their ranges, the scores
                                at other thresholds, and how often each band of scores was phishing

The model is the one the notebook selects in section 8.3 (see the SETTINGS block of src/model.py): the same
50,000 URLs, the same split grouped by domain, the same preprocessing. The scores printed here must equal
section 8.5 of the notebook. Nothing is tuned here and the test set is not used to choose anything.

Everything is text work. No URL is requested, opened or resolved. 1 = phishing, 0 = legitimate.
"""

import json
import sys
from datetime import date
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.tree import DecisionTreeClassifier

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.features import HOST_FEATURES  # noqa: E402
from src.model import (  # noqa: E402
    ALL_NAME, MAIN_NAME, RANDOM_STATE, RAW_CSV, THRESHOLD,
    confusion_counts, give_or_take, host_features, load_fresh, load_working_set, make_url_pipeline,
    resampled_scores, scores_from_counts, split_by_domain,
)

MODEL_FILE = ROOT / "model.joblib"
ALL_FEATURES_FILE = ROOT / "model_all_features.joblib"
INFO_FILE = ROOT / "model_info.json"
BASELINE_NAME, RULE_NAME = "Baseline (majority class)", "Baseline (one rule)"


def scored(labels, predicted, domains) -> dict:
    """Scores at one threshold, each with its range (whole domains resampled), and the four counts."""
    counts = confusion_counts(labels, predicted)
    point = scores_from_counts(*(counts[key] for key in ("TP", "FP", "FN", "TN")))
    resampled = resampled_scores(labels, predicted, domains)
    result = {}
    for name, value in point.items():
        key = name.replace(" ", "_")
        result[key] = round(float(value), 6)
        result[f"{key}_give_or_take"] = round(give_or_take(resampled[name]), 6)
    return result | counts


def show(name: str, s: dict) -> None:
    print(f"  {name:<28} F1 {s['f1']:.3f} give or take {s['f1_give_or_take']:.3f}   "
          f"caught {s['recall']:.1%}   false alarms {s['false_positive_rate']:.1%}   "
          f"TP {s['TP']:,}  FP {s['FP']:,}  FN {s['FN']:,}  TN {s['TN']:,}")


def main() -> int:
    if not RAW_CSV.exists():
        print(f"{RAW_CSV.relative_to(ROOT)} not found. It is part of the repository; restore it, or run the notebook, which downloads it.")
        return 1

    data = load_working_set()
    train_idx, test_idx = split_by_domain(data)
    urls_train, y_train = data["url"].iloc[train_idx], data["label"].iloc[train_idx].astype(int)
    urls_test, y_test = data["url"].iloc[test_idx], data["label"].iloc[test_idx].astype(int)
    domains_test = data["domain"].iloc[test_idx]
    print(f"Working set: {len(data):,} URLs, {len(train_idx):,} for training and {len(test_idx):,} held out")

    # The two models, each as one Pipeline that starts from the URL text.
    main_model = make_url_pipeline("main").fit(urls_train, y_train)
    all_model = make_url_pipeline("all").fit(urls_train, y_train)
    main_proba = main_model.predict_proba(urls_test)[:, 1]
    all_proba = all_model.predict_proba(urls_test)[:, 1]

    # The two baselines of the notebook, scored on the same test set in the same way.
    rule = DecisionTreeClassifier(max_depth=1, random_state=RANDOM_STATE).fit(host_features(urls_train), y_train)
    rule_feature, rule_cut = HOST_FEATURES[rule.tree_.feature[0]], float(rule.tree_.threshold[0])
    below, above = (rule.tree_.value[node][0][1] for node in (rule.tree_.children_left[0], rule.tree_.children_right[0]))
    rule_text = f"phishing when {rule_feature} {'>' if above > below else '<='} {rule_cut:g}"

    test = {
        "baseline_majority": scored(y_test, np.zeros(len(y_test), dtype=int), domains_test),
        "baseline_one_rule": scored(y_test, rule.predict(host_features(urls_test)), domains_test) | {"rule": rule_text},
        "main": scored(y_test, (main_proba >= THRESHOLD).astype(int), domains_test),
        "all": scored(y_test, (all_proba >= THRESHOLD).astype(int), domains_test),
    }
    gain = (resampled_scores(y_test, (main_proba >= THRESHOLD).astype(int), domains_test)["f1"]
            - resampled_scores(y_test, rule.predict(host_features(urls_test)), domains_test)["f1"])
    test["main_minus_one_rule_f1"] = round(test["main"]["f1"] - test["baseline_one_rule"]["f1"], 6)
    test["main_minus_one_rule_f1_give_or_take"] = round(give_or_take(gain), 6)

    print("Held-out test set (compare with section 8.5 of the notebook):")
    show(BASELINE_NAME, test["baseline_majority"])
    show(RULE_NAME, test["baseline_one_rule"])
    show(MAIN_NAME, test["main"])
    show(ALL_NAME, test["all"])
    print(f"  The main model beats the one-rule baseline ({rule_text}) by {test['main_minus_one_rule_f1']:.3f} F1, "
          f"give or take {test['main_minus_one_rule_f1_give_or_take']:.3f}")

    info = {
        "trained_on": date.today().isoformat(),
        "scikit_learn": sklearn.__version__,
        "training_urls": int(len(train_idx)),
        "test_urls": int(len(test_idx)),
        "threshold": THRESHOLD,
        "range": "give or take = half the width of the middle 95% of 1,000 resampled test sets, whole domains drawn together",
        "test": test,
    }

    fresh = load_fresh()
    if fresh is not None:
        info["fresh"] = {
            "urls": int(len(fresh)), "phishing": int(fresh["label"].sum()), "legitimate": int((fresh["label"] == 0).sum()),
            "main": scored(fresh["label"], (main_model.predict_proba(fresh["url"])[:, 1] >= THRESHOLD).astype(int), fresh["domain"]),
            "all": scored(fresh["label"], (all_model.predict_proba(fresh["url"])[:, 1] >= THRESHOLD).astype(int), fresh["domain"]),
        }
        print("Fresh test set (compare with section 10 of the notebook):")
        show(MAIN_NAME, info["fresh"]["main"])
        show(ALL_NAME, info["fresh"]["all"])

    # For the app: what other thresholds would catch and flag, and how often each band of scores was phishing.
    labels = y_test.to_numpy()
    info["thresholds"] = [
        {"threshold": round(float(cut), 2),
         "recall": round(float((main_proba[labels == 1] >= cut).mean()), 4),
         "false_positive_rate": round(float((main_proba[labels == 0] >= cut).mean()), 4)}
        for cut in np.arange(0.05, 0.96, 0.05)
    ]
    edges = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    info["score_bands"] = []
    for low, high in zip(edges[:-1], edges[1:]):
        inside = (main_proba >= low) & ((main_proba < high) | (high == 1.0))
        info["score_bands"].append({
            "from": low, "to": high, "urls": int(inside.sum()),
            "phishing_share": round(float(labels[inside].mean()), 4) if inside.any() else None,
        })

    joblib.dump(main_model, MODEL_FILE)
    joblib.dump(all_model, ALL_FEATURES_FILE)
    INFO_FILE.write_text(json.dumps(info, indent=1) + "\n", encoding="utf-8")
    for path in (MODEL_FILE, ALL_FEATURES_FILE, INFO_FILE):
        print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.0f} kB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
