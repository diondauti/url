"""Rebuild the final model from data/raw and save it for the app.

    python train.py

Writes four files in the repository root:

    model.joblib                the final model: one scikit-learn Pipeline, URL text in, P(phishing) out
    model_first.joblib          the first model (PhiUSIIL only), kept so the app can show what the second dataset changed
    model_all_features.joblib   the all-features model, kept only as the warning example the app can show
    model_info.json             what the app says about the model: test scores with their ranges, the scores
                                at other thresholds, and how often each band of scores was phishing

The final model is the retrained model of notebook section 11: the logistic regression that section 8.3 selects
(see the SETTINGS block of src/model.py), on the 14 host features of section 11.5, trained on the combined training
set of section 11.2 (PhiUSIIL and the second dataset). The same URLs, the same splits grouped by domain and the same
preprocessing as in the notebook. The scores printed here must equal sections 8.5, 9, 10 and 11.7 of the notebook.
Nothing is tuned here and no test set is used to choose anything.

Everything is text work. No URL is requested, opened or resolved. 1 = phishing, 0 = legitimate.
"""

import json
import sys
from datetime import date
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.tree import DecisionTreeClassifier

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.features import HOST_FEATURES  # noqa: E402
from src.model import (  # noqa: E402
    ALL_NAME, FIRST_NAME, OUTSIDE_CSV, RANDOM_STATE, RAW_CSV, RETRAINED_NAME, SECOND_CSV, SHIPPED_FEATURES, THRESHOLD,
    confusion_counts, give_or_take, host_features, load_fresh, load_outside_set, load_parts, make_url_pipeline,
    resampled_scores, score_bands, scores_from_counts,
)

MODEL_FILE = ROOT / "model.joblib"
FIRST_FILE = ROOT / "model_first.joblib"
ALL_FEATURES_FILE = ROOT / "model_all_features.joblib"
INFO_FILE = ROOT / "model_info.json"
BASELINE_NAME, RULE_NAME = "Baseline (majority class)", "Baseline (one rule)"
SET_NAMES = {          # key in model_info.json -> (name in the printout, where the notebook has the same numbers)
    "test": ("PhiUSIIL test set", "sections 8.5, 9 and 11.7"),
    "second_test": ("Second dataset, test part", "section 11.7"),
    "fresh": ("Fresh set", "sections 10 and 11.7"),
    "outside": ("Outside set (used for choosing)", "section 11.7"),
}


def scored(labels, predicted, domains) -> dict:
    """Scores at one threshold, each with its range (whole domains resampled), and the four counts."""
    counts = confusion_counts(labels, predicted)
    point = scores_from_counts(*(counts[key] for key in ("TP", "FP", "FN", "TN")))
    resampled = resampled_scores(labels, predicted, domains)
    point["balanced accuracy"] = (point["recall"] + 1 - point["false positive rate"]) / 2
    resampled["balanced accuracy"] = (resampled["recall"] + 1 - resampled["false positive rate"]) / 2
    result = {}
    for name, value in point.items():
        key = name.replace(" ", "_")
        result[key] = round(float(value), 6)
        result[f"{key}_give_or_take"] = round(give_or_take(resampled[name]), 6)
    return result | counts


def show(name: str, s: dict) -> None:
    print(f"  {name:<32} false alarms {s['false_positive_rate']:.1%}   caught {s['recall']:.1%}   balanced accuracy {s['balanced_accuracy']:.3f}   "
          f"F1 {s['f1']:.3f} give or take {s['f1_give_or_take']:.3f}   TP {s['TP']:,}  FP {s['FP']:,}  FN {s['FN']:,}  TN {s['TN']:,}")


def main() -> int:
    for path in (RAW_CSV, SECOND_CSV, OUTSIDE_CSV):
        if not path.exists():
            print(f"{path.relative_to(ROOT)} not found. It is part of the repository; restore it, or run the notebook, which downloads it.")
            return 1

    parts = load_parts()
    train, first_train = parts["train"], parts["first_train"]
    print(f"Combined training set: {len(train):,} URLs ({len(first_train):,} from PhiUSIIL, {len(parts['second_train']):,} from the second dataset)")

    # Each model as one Pipeline that starts from the URL text.
    main_model = make_url_pipeline("main").fit(train["url"], train["label"].astype(int))                    # the model that ships
    first_model = make_url_pipeline("first").fit(first_train["url"], first_train["label"].astype(int))      # sections 6 to 10
    all_model = make_url_pipeline("all").fit(first_train["url"], first_train["label"].astype(int))          # the warning example
    models = {"main": main_model, "first": first_model, "all": all_model}

    # The one-rule baseline of the notebook (11.7): the best single question about the host, asked of the combined training set.
    rule = DecisionTreeClassifier(max_depth=1, random_state=RANDOM_STATE).fit(host_features(train["url"]), train["label"].astype(int))
    rule_feature, rule_cut = HOST_FEATURES[rule.tree_.feature[0]], float(rule.tree_.threshold[0])
    below, above = (rule.tree_.value[node][0][1] for node in (rule.tree_.children_left[0], rule.tree_.children_right[0]))
    rule_text = f"phishing when {rule_feature} {'>' if above > below else '<='} {rule_cut:g}"

    tables = {"test": parts["first_test"], "second_test": parts["second_test"]}
    fresh = load_fresh()
    if fresh is not None:
        tables["fresh"] = fresh
    tables["outside"] = load_outside_set(train["domain"])

    info = {
        "trained_on": date.today().isoformat(),
        "scikit_learn": sklearn.__version__,
        "training_urls": int(len(train)),
        "training_urls_by_dataset": {"phiusiil": int(len(first_train)), "second": int(len(parts["second_train"]))},
        "features": list(SHIPPED_FEATURES),
        "threshold": THRESHOLD,
        "range": "give or take = half the width of the middle 95% of 1,000 resampled test sets, whole domains drawn together",
    }
    for key, table in tables.items():
        labels, domains = table["label"].astype(int), table["domain"]
        entry = {"urls": int(len(table)), "phishing": int(labels.sum()), "legitimate": int((labels == 0).sum())}
        rule_predicted = rule.predict(host_features(table["url"]))
        entry["baseline_one_rule"] = scored(labels, rule_predicted, domains) | {"rule": rule_text}
        if key == "test":
            entry["baseline_majority"] = scored(labels, np.zeros(len(labels), dtype=int), domains)
        for name in ("main", "first") + (("all",) if key in ("test", "fresh") else ()):
            entry[name] = scored(labels, (models[name].predict_proba(table["url"])[:, 1] >= THRESHOLD).astype(int), domains)
        main_predicted = (main_model.predict_proba(table["url"])[:, 1] >= THRESHOLD).astype(int)
        gain = resampled_scores(labels, main_predicted, domains)["f1"] - resampled_scores(labels, rule_predicted, domains)["f1"]
        entry["main_minus_one_rule_f1"] = round(entry["main"]["f1"] - entry["baseline_one_rule"]["f1"], 6)
        entry["main_minus_one_rule_f1_give_or_take"] = round(give_or_take(gain), 6)
        info[key] = entry

        title, where = SET_NAMES[key]
        print(f"{title}: {entry['urls']:,} URLs (compare with {where} of the notebook)")
        if key == "test":
            show(BASELINE_NAME, entry["baseline_majority"])
        show(RULE_NAME, entry["baseline_one_rule"])
        show(FIRST_NAME, entry["first"])
        show(RETRAINED_NAME, entry["main"])
        if "all" in entry:
            show(ALL_NAME, entry["all"])
    print(f"  One-rule baseline: {rule_text}. On the PhiUSIIL test set the retrained model beats it by "
          f"{info['test']['main_minus_one_rule_f1']:.3f} F1, give or take {info['test']['main_minus_one_rule_f1_give_or_take']:.3f}")

    # For the app: what other thresholds would catch and flag, and how often each band of scores was phishing.
    # Both are counted on the two held-out test parts together: URLs of the two datasets that no model was trained on.
    held_out = pd.concat([parts["first_test"], parts["second_test"]], ignore_index=True)
    labels = held_out["label"].astype(int).to_numpy()
    proba = main_model.predict_proba(held_out["url"])[:, 1]
    info["held_out_urls"] = int(len(held_out))
    info["thresholds"] = [
        {"threshold": round(float(cut), 2),
         "recall": round(float((proba[labels == 1] >= cut).mean()), 4),
         "false_positive_rate": round(float((proba[labels == 0] >= cut).mean()), 4)}
        for cut in np.arange(0.05, 0.96, 0.05)
    ]
    info["score_bands"] = score_bands(labels, proba)

    joblib.dump(main_model, MODEL_FILE)
    joblib.dump(first_model, FIRST_FILE)
    joblib.dump(all_model, ALL_FEATURES_FILE)
    INFO_FILE.write_text(json.dumps(info, indent=1) + "\n", encoding="utf-8")
    for path in (MODEL_FILE, FIRST_FILE, ALL_FEATURES_FILE, INFO_FILE):
        print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.0f} kB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
