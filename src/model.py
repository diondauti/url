"""The final model as one scikit-learn Pipeline, and the code that train.py, app.py and src/export_site.py share.

The pipeline takes URL strings and returns P(phishing):

    URL text  ->  features (src/features.py)  ->  log(1 + x) and standardise  ->  logistic regression

The data loading, the splits and the model settings repeat the notebook (sections 2, 3, 4, 6.1, 8.3 and 11), so
a model built here is a model of the notebook. train.py prints its test scores; they must equal sections 8.5
and 11.7. After a notebook run that selects another model or other settings, change the SETTINGS block to match.

Two models share this code. The first model is trained on PhiUSIIL alone and reads the 15 host features
(sections 1 to 10). The model that ships is the same pipeline trained on PhiUSIIL and on a second dataset, and
it reads 14 of them: section 11.5 shows why has_port had to go.

Everything is text work. No URL is requested, opened or resolved. Label convention: 1 = phishing, 0 = legitimate.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

from src.features import (
    BINARY_FEATURES, FEATURE_NAMES, HOST_FEATURES, extract_features, feature_frame, normalise_url, parse_url, registered_domain,
)

# ---- SETTINGS: keep these equal to the notebook (settings cell of section 1, result of section 8.3) ----
RANDOM_STATE = 42
SAMPLE_SIZE = 50_000
TEST_FOLDS = 5
LOGREG_ALPHA = 0.001          # "Parameters: {'alpha': 0.001}" in section 8.3
THRESHOLD = 0.5
BOOTSTRAP_ROUNDS = 1000       # resampled test sets behind every "give or take"
# ---------------------------------------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[1]
RAW_CSV = ROOT / "data" / "raw" / "phiusiil.csv.gz"                    # the first dataset (section 2)
SECOND_CSV = ROOT / "data" / "raw" / "commoncrawl_phishtank.csv.gz"    # the second dataset, also trained on (section 11)
OUTSIDE_CSV = ROOT / "data" / "raw" / "web_page_phishing.csv.gz"       # the outside set: no model is trained on it (section 11)
FRESH_CSV = ROOT / "data" / "processed" / "fresh_urls.csv"

# The model that ships does not read has_port. In the second dataset a port is written almost only in legitimate
# URLs, so a model trained on it lets a link pass as soon as ":443" is written after the host (section 11.5).
SHIPPED_FEATURES = [name for name in HOST_FEATURES if name != "has_port"]

FIRST_NAME, RETRAINED_NAME = "First model (PhiUSIIL only)", "Retrained model (two datasets)"
MAIN_NAME, ALL_NAME = "Main model (host features)", "All-features model"       # the names of sections 5 to 10
# "main" is the model that ships (section 11), "first" the main model of sections 6 to 10, "all" the warning example.
FEATURE_SETS = {"main": SHIPPED_FEATURES, "first": HOST_FEATURES, "all": FEATURE_NAMES}


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

def _usable_rows(urls, labels) -> pd.DataFrame:
    """Two columns, url_raw and label (1 = phishing): rows without a URL or a label are dropped, repeated URLs kept once."""
    data = pd.DataFrame({"url_raw": urls, "label": labels}).dropna(subset=["url_raw", "label"])
    data["url_raw"] = data["url_raw"].astype(str).str.strip()
    data = data[data["url_raw"] != ""]
    data["label"] = data["label"].astype(int)
    return data.drop_duplicates(subset="url_raw")


def _working_set(data: pd.DataFrame, sample_size) -> pd.DataFrame:
    """Sections 2.3 and 3.3 of the notebook: a sample that keeps the class balance, then normalised URLs,
    no URL twice, no URL with two labels, and the registered domain of every URL."""
    if sample_size is not None and sample_size < len(data):
        data = data.groupby("label", group_keys=False).sample(frac=sample_size / len(data), random_state=RANDOM_STATE)
    data = data.sample(frac=1.0, random_state=RANDOM_STATE).reset_index(drop=True)

    data["url"] = data["url_raw"].map(normalise_url)
    data = data[data["url"] != ""]
    labels_per_url = data.groupby("url")["label"].transform("nunique")
    data = data[labels_per_url == 1].drop_duplicates(subset="url").reset_index(drop=True)
    data["host"] = data["url"].map(lambda u: parse_url(u)["host"])
    data["domain"] = data["host"].map(registered_domain)
    data["domain"] = data["domain"].where(data["domain"] != "", data["url"])
    return data


def load_working_set() -> pd.DataFrame:
    """The notebook's working set of PhiUSIIL: sections 2.1 to 2.3 and the cleaning of section 3."""
    raw = pd.read_csv(RAW_CSV, low_memory=False)
    raw.columns = [str(col).strip().lstrip("\ufeff") for col in raw.columns]
    usable = raw.dropna(subset=["URL", "label"])
    return _working_set(_usable_rows(usable["URL"], 1 - usable["label"].astype(int)), SAMPLE_SIZE)     # PhiUSIIL 1 = legitimate  ->  ours 1 = phishing


def load_second_set() -> pd.DataFrame:
    """The working set of the second dataset, made with the same steps (section 11.1). Its file already uses 1 = phishing."""
    raw = pd.read_csv(SECOND_CSV, low_memory=False)
    return _working_set(_usable_rows(raw["URL"], raw["Label"]), SAMPLE_SIZE)


def load_outside_set(training_domains=None) -> pd.DataFrame:
    """The outside set, cleaned the same way and used whole (section 11.3). No model is trained on it.

    With `training_domains`, the URLs on one of those registered domains are left out, as the notebook does.
    """
    raw = pd.read_csv(OUTSIDE_CSV, low_memory=False)
    status = raw["status"].astype(str).str.strip().str.lower()
    known = status.isin(["phishing", "legitimate"])
    outside = _working_set(_usable_rows(raw.loc[known, "url"], (status[known] == "phishing").astype(int)), None)
    if training_domains is not None:
        outside = outside[~outside["domain"].isin(set(training_domains))].reset_index(drop=True)
    return outside


def split_by_domain(data: pd.DataFrame) -> tuple:
    """Row numbers of the training set and of the held-out test set (section 4): no domain is on both sides."""
    outer = StratifiedGroupKFold(n_splits=TEST_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    return next(outer.split(data["url"], data["label"].astype(int), data["domain"]))


def split_with_sides(data: pd.DataFrame, train_domains, test_domains) -> tuple:
    """Training rows and test rows of another dataset (section 11.2).

    A registered domain that an earlier split already put on one side stays on that side, so that no domain
    is on both sides once the datasets are put together. The other domains are split as in section 4.
    """
    domains = data["domain"]
    known_train, known_test = domains.isin(set(train_domains)).to_numpy(), domains.isin(set(test_domains)).to_numpy()
    free = np.flatnonzero(~known_train & ~known_test)
    outer = StratifiedGroupKFold(n_splits=TEST_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    free_train, free_test = next(outer.split(data["url"].iloc[free], data["label"].iloc[free].astype(int), domains.iloc[free]))
    train_idx = np.sort(np.concatenate([np.flatnonzero(known_train), free[free_train]]))
    test_idx = np.sort(np.concatenate([np.flatnonzero(known_test), free[free_test]]))
    return train_idx, test_idx


def load_parts() -> dict:
    """Both working sets cut into their training and test parts, as sections 4 and 11.2 of the notebook cut them.

    A URL that the PhiUSIIL working set already holds is taken out of the second one, so no URL is counted twice.
    "train" is the combined training set of section 11.2: the two training parts, one after the other.
    """
    first = load_working_set()
    first_train, first_test = split_by_domain(first)
    second = load_second_set()
    second = second[~second["url"].isin(set(first["url"]))].reset_index(drop=True)
    second_train, second_test = split_with_sides(second, first["domain"].iloc[first_train], first["domain"].iloc[first_test])
    parts = {
        "first_train": first.iloc[first_train], "first_test": first.iloc[first_test],
        "second_train": second.iloc[second_train], "second_test": second.iloc[second_test],
    }
    parts["train"] = pd.concat([parts["first_train"], parts["second_train"]], ignore_index=True)
    return parts


def load_fresh():
    """The fresh test set of section 10, or None when data/processed/fresh_urls.csv does not exist."""
    if not FRESH_CSV.exists():
        return None
    fresh = pd.read_csv(FRESH_CSV, dtype={"url": "string"}).dropna(subset=["url", "label"])
    fresh["url"] = fresh["url"].astype(object).map(normalise_url)
    fresh = fresh[fresh["url"] != ""].drop_duplicates(subset="url").reset_index(drop=True)
    fresh["label"] = fresh["label"].astype(int)
    fresh["domain"] = fresh["url"].map(registered_domain)
    fresh["domain"] = fresh["domain"].where(fresh["domain"] != "", fresh["url"])
    return fresh


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

def continuous_columns(frame) -> list:
    """Columns of a feature table that hold counts, lengths and ratios."""
    return [col for col in frame.columns if col not in BINARY_FEATURES]


def binary_columns(frame) -> list:
    """Columns of a feature table that hold yes/no flags."""
    return [col for col in frame.columns if col in BINARY_FEATURES]


def make_preprocessor() -> ColumnTransformer:
    """log(1 + x) and standardise the counts, lengths and ratios; pass the yes/no flags through."""
    numeric = Pipeline([
        ("log", FunctionTransformer(np.log1p, feature_names_out="one-to-one")),
        ("scale", StandardScaler()),
    ])
    return ColumnTransformer(
        [("numeric", numeric, continuous_columns), ("flags", "passthrough", binary_columns)],
        verbose_feature_names_out=False,
    )


def make_classifier(alpha: float = LOGREG_ALPHA) -> Pipeline:
    """Preprocessing and logistic regression, for a table of features."""
    strength = "alpha" if "alpha" in LogisticRegression().get_params() else "C"     # scikit-learn 1.10 renamed C to alpha = 1 / C
    value = alpha if strength == "alpha" else 1 / alpha
    return Pipeline([("prep", make_preprocessor()), ("model", LogisticRegression(max_iter=2000, **{strength: value}))])


def shipped_features(urls) -> pd.DataFrame:
    """URL strings -> the 14 host features of the model that ships (no has_port). Its first step."""
    return feature_frame([normalise_url(url) for url in urls])[SHIPPED_FEATURES]


def host_features(urls) -> pd.DataFrame:
    """URL strings -> the 15 host features. The first step of the first model."""
    return feature_frame([normalise_url(url) for url in urls])[HOST_FEATURES]


def all_features(urls) -> pd.DataFrame:
    """URL strings -> all 35 features. The first step of the all-features model."""
    return feature_frame([normalise_url(url) for url in urls])[FEATURE_NAMES]


def make_url_pipeline(which: str = "main", alpha: float = LOGREG_ALPHA) -> Pipeline:
    """The whole model as one Pipeline: URL text in, P(phishing) out. `which` is "main", "first" or "all" (see FEATURE_SETS)."""
    to_features = {"main": shipped_features, "first": host_features, "all": all_features}[which]
    classifier = make_classifier(alpha)
    return Pipeline([("features", FunctionTransformer(to_features)), *classifier.steps])


def explain(pipeline: Pipeline, url: str) -> pd.DataFrame:
    """Why the model gives this URL its score.

    A logistic regression adds one amount per feature: weight x prepared value. A positive amount pushes the
    score towards phishing, a negative one towards legitimate. The table has one row per feature with its
    value and its push, strongest first. The intercept is in pipeline.named_steps["model"].intercept_.
    """
    features = pipeline.named_steps["features"].transform([url])
    prep, logreg = pipeline.named_steps["prep"], pipeline.named_steps["model"]
    prepared = np.asarray(prep.transform(features))[0]
    table = pd.DataFrame({
        "feature": list(prep.get_feature_names_out()),
        "push": prepared * logreg.coef_[0],
    })
    table["value"] = table["feature"].map(features.iloc[0])
    order = table["push"].abs().sort_values(ascending=False).index
    return table.loc[order, ["feature", "value", "push"]].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Scores with a range
# ---------------------------------------------------------------------------

def confusion_counts(labels, predicted) -> dict:
    labels, predicted = np.asarray(labels), np.asarray(predicted)
    return {
        "TP": int(((labels == 1) & (predicted == 1)).sum()), "FP": int(((labels == 0) & (predicted == 1)).sum()),
        "FN": int(((labels == 1) & (predicted == 0)).sum()), "TN": int(((labels == 0) & (predicted == 0)).sum()),
    }


def scores_from_counts(tp, fp, fn, tn) -> dict:
    """F1, recall and false positive rate from confusion counts (numbers or arrays)."""
    return {
        "f1": 2 * tp / np.maximum(2 * tp + fp + fn, 1),
        "recall": tp / np.maximum(tp + fn, 1),
        "false positive rate": fp / np.maximum(fp + tn, 1),
    }


def resampled_scores(labels, predicted, domains, rounds: int = BOOTSTRAP_ROUNDS, seed: int = RANDOM_STATE) -> pd.DataFrame:
    """F1, recall and false positive rate on `rounds` resampled copies of a test set (bootstrap).

    Each copy draws whole domains with replacement, as many as the test set has. The URLs of one domain stay
    together for the same reason as in the split: they are near-copies of each other. The same seed gives the
    same draws, so two sets of predictions for the same URLs can be compared copy by copy.
    """
    labels, predicted = np.asarray(labels), np.asarray(predicted)
    counts = pd.DataFrame({
        "TP": (labels == 1) & (predicted == 1), "FP": (labels == 0) & (predicted == 1),
        "FN": (labels == 1) & (predicted == 0), "TN": (labels == 0) & (predicted == 0),
    }).groupby(np.asarray(domains)).sum().to_numpy()             # one row of counts per domain
    rng = np.random.default_rng(seed)
    totals = np.array([counts[rng.integers(0, len(counts), len(counts))].sum(axis=0) for _ in range(rounds)])
    tp, fp, fn, tn = totals.T.astype(float)
    return pd.DataFrame(scores_from_counts(tp, fp, fn, tn))


def give_or_take(scores) -> float:
    """Half the width of the middle 95% of the resampled scores."""
    low, high = np.percentile(scores, [2.5, 97.5])
    return float((high - low) / 2)


SCORE_BAND_EDGES = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)


def score_bands(labels, proba) -> list:
    """How often each band of scores was phishing: the scores are cut at SCORE_BAND_EDGES, 1.0 belongs to the last band."""
    labels, proba = np.asarray(labels), np.asarray(proba)
    bands = []
    for low, high in zip(SCORE_BAND_EDGES[:-1], SCORE_BAND_EDGES[1:]):
        inside = (proba >= low) & ((proba < high) | (high == 1.0))
        bands.append({
            "from": low, "to": high, "urls": int(inside.sum()),
            "phishing_share": round(float(labels[inside].mean()), 4) if inside.any() else None,
        })
    return bands


# ---------------------------------------------------------------------------
# Input check for the app
# ---------------------------------------------------------------------------

MAX_URL_LENGTH = 2000
_TYPED_SCHEME = re.compile(r"^([a-z][a-z0-9+.\-]*)://", re.IGNORECASE)
_WEB_SCHEMES = {"http", "https", "hxxp", "hxxps"}       # hxxp is how a defanged link is written
_OTHER_KIND = re.compile(r"^(mailto|javascript|data|tel|sms|file):", re.IGNORECASE)


def check_url(text) -> tuple:
    """Is this something the model can score? Returns (normalised URL, "") or ("", what is wrong with it).

    The model was trained on web links. It would return a number for any text at all, so the app refuses
    text that is not a link instead of showing a score that means nothing.
    """
    text = str(text).strip()
    if not text:
        return "", "Type a link first."
    if len(text) > MAX_URL_LENGTH:
        return "", f"This is longer than {MAX_URL_LENGTH:,} characters. Paste one link only."
    if any(ch.isspace() for ch in text):
        return "", "A link has no spaces or line breaks in it. Paste one link only."
    scheme = _TYPED_SCHEME.match(text)
    if scheme and scheme.group(1).lower() not in _WEB_SCHEMES:
        return "", f"Only web links (http:// or https://) can be scored, not {scheme.group(1).lower()}://."
    if _OTHER_KIND.match(text):
        return "", "Only web links (http:// or https://) can be scored."
    url = normalise_url(text)
    host = parse_url(url)["host"]
    bare = host[4:] if host.startswith("www.") else host
    if not bare:
        return "", "There is no site name in this, such as example.com."
    if extract_features(url)["host_is_ip"]:
        if bare.isdigit() and not scheme:        # "42" would be read as an IP address written as one number
            return "", "A number alone is not a link."
    else:
        labels = bare.split(".")
        ending = labels[-1]
        if len(labels) < 2 or not all(labels) or not (ending.startswith("xn--") or (len(ending) >= 2 and ending.isalpha())):
            return "", "This does not look like a link. A site name has at least one dot and an ending, as in example.com."
    return url, ""
