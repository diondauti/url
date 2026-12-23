"""The web app: type a link, see how likely the model thinks it is phishing, and why.

    streamlit run app.py

The app loads the model that train.py saved (model.joblib): the retrained model of notebook section 11.
It never trains anything. If the file is missing, it says so and stops. Two more saved models are shown
for comparison when their files exist: the first model (one dataset) and the all-features model.

The model reads the text of the link and nothing else. The app does not open, request or look up the link.
Links are shown as plain text, never as something that can be clicked.
"""

import json
import sys
from pathlib import Path

import altair as alt
import joblib
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))            # the saved model refers to functions in src/

from src.features import BINARY_FEATURES, parse_url  # noqa: E402
from src.model import check_url, explain  # noqa: E402

MODEL_FILE = ROOT / "model.joblib"
FIRST_FILE = ROOT / "model_first.joblib"
ALL_FEATURES_FILE = ROOT / "model_all_features.joblib"
INFO_FILE = ROOT / "model_info.json"

C_PHISH, C_LEGIT = "#f47230", "#257de0"          # the two class colours of the notebook
SHOWN_REASONS = 6
EXAMPLES = [
    "https://www.python.org",
    "https://docs.python.org/3/",
    "http://secure-login.account-update.example.com/verify",
]
PLAIN_NAMES = {
    "host_length": "Length of the site name",
    "domain_length": "Length of the name before the ending",
    "tld_length": "Length of the ending, such as com or co.uk",
    "n_subdomains": "Subdomains",
    "longest_host_label": "Longest part between two dots",
    "n_hyphens_host": "Hyphens",
    "n_digits_host": "Digits",
    "digit_ratio_host": "Share of digits",
    "host_entropy": "How mixed the characters are (entropy)",
    "n_suspicious_words_host": "Words such as login or secure",
    "host_is_ip": "The site name is an IP address",
    "has_port": "A port number is written",
    "has_punycode": "Punycode (xn--)",
    "tld_is_legacy": "Old ending, such as .com or .org",
    "tld_is_country": "The ending is a country code",
}


@st.cache_resource
def load_models():
    """The saved models and what train.py wrote about them. Loaded once; nothing is trained here."""
    main = joblib.load(MODEL_FILE)
    info = json.loads(INFO_FILE.read_text(encoding="utf-8"))
    first = joblib.load(FIRST_FILE) if FIRST_FILE.exists() else None
    comparison = joblib.load(ALL_FEATURES_FILE) if ALL_FEATURES_FILE.exists() else None
    return main, first, comparison, info


def percent(share: float) -> str:
    if share < 0.001:
        return "less than 0.1%"
    if share > 0.999:
        return "more than 99.9%"
    return f"{share:.1%}"


def shown_value(name: str, value: float) -> str:
    if name in BINARY_FEATURES:
        return "yes" if value else "no"
    return f"{value:g}" if float(value).is_integer() else f"{value:.2f}"


def reasons_chart(reasons: pd.DataFrame) -> alt.Chart:
    """The features that moved the score most, as bars to the left (legitimate) and to the right (phishing)."""
    table = reasons.head(SHOWN_REASONS).copy()
    table["what"] = [f"{PLAIN_NAMES.get(name, name)}: {shown_value(name, value)}" for name, value in zip(table["feature"], table["value"])]
    table["direction"] = table["push"].map(lambda push: "towards phishing" if push > 0 else "towards legitimate")
    reach = max(4.0, float(table["push"].abs().max()))
    bars = alt.Chart(table).mark_bar(cornerRadiusEnd=4, height=18).encode(
        x=alt.X("push:Q", title="push on the score", scale=alt.Scale(domain=[-reach, reach])),
        y=alt.Y("what:N", sort=None, title=None, axis=alt.Axis(labelLimit=330)),
        color=alt.Color("direction:N", title=None, legend=alt.Legend(orient="top"),
                        scale=alt.Scale(domain=["towards legitimate", "towards phishing"], range=[C_LEGIT, C_PHISH])),
        tooltip=[alt.Tooltip("what:N", title="feature"), alt.Tooltip("push:Q", title="push", format="+.2f")],
    )
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="#586273").encode(x="x:Q")
    return (bars + zero).properties(height=34 * len(table) + 20)


st.set_page_config(page_title="Is this link phishing?", layout="centered")
st.title("Is this link phishing?")
st.write(
    "Type or paste a link. A small model reads the **text of the link** and says how likely it is to be phishing. "
    "The link is never opened or looked up."
)

if not MODEL_FILE.exists() or not INFO_FILE.exists():
    st.error("The saved model was not found (model.joblib and model_info.json). Run `python train.py` in the project folder, then reload this page.")
    st.stop()
try:
    model, first_model, comparison, info = load_models()
except Exception as err:        # for example a file saved by another version of scikit-learn
    st.error(f"The saved model could not be loaded ({type(err).__name__}). Run `python train.py` in the project folder, then reload this page.")
    st.stop()

# ---------------------------------------------------------------- input
if "link" not in st.session_state:
    st.session_state["link"] = EXAMPLES[0]


def use_example(example: str) -> None:
    st.session_state["link"] = example


typed = st.text_input("Link", key="link", max_chars=2100, placeholder="example.com/page")
st.caption("Or try one of these:")
for column, example in zip(st.columns(len(EXAMPLES)), EXAMPLES):
    column.button(example.split("://", 1)[1], on_click=use_example, args=(example,), width="stretch")

with st.sidebar:
    st.header("Alarm threshold")
    threshold = st.slider("Flag a link as phishing when its score is at least", 0.05, 0.95, float(info["threshold"]), 0.05, format="%.2f")
    at = min(info["thresholds"], key=lambda row: abs(row["threshold"] - threshold))
    st.write(
        f"On the {info['held_out_urls']:,} test links of the two datasets, this threshold catches **{at['recall']:.1%}** of the phishing links "
        f"and flags **{at['false_positive_rate']:.1%}** of the legitimate ones."
    )
    st.caption("A lower threshold catches more phishing and raises more false alarms. The model was tested at 0.50.")

url, problem = check_url(typed)
if problem:
    if typed.strip():
        st.warning(problem)
    else:
        st.info(problem)
    st.stop()

# ---------------------------------------------------------------- the score
parts = parse_url(url)
host = parts["host"]
probability = float(model.predict_proba([url])[0, 1])
flagged = probability >= threshold

st.subheader("What the model says")
st.caption("The link as it was read. Only the site name is used.")
st.code(url, language=None)
left, right = st.columns(2)
left.metric("Chance that this is phishing", percent(probability))
right.metric("Site name the model read", host[4:] if host.startswith("www.") else host)
if flagged:
    st.error(f"**Flagged as phishing** (score at or above {threshold:.2f}).")
else:
    st.success(f"**Not flagged** (score below {threshold:.2f}). This is not a promise that the link is safe.")

# ---------------------------------------------------------------- how sure
st.subheader("How much to trust this number")
band = next(row for row in info["score_bands"] if row["from"] <= probability < row["to"] or row["to"] == 1.0 and probability >= row["from"])
fresh = info.get("fresh", {}).get("main")
if band["urls"]:
    st.write(
        f"On the test links of the two datasets, {band['urls']:,} got a score between {band['from']:.0%} and {band['to']:.0%}. "
        f"**{band['phishing_share']:.0%} of them really were phishing.**"
    )


def tested(scores: dict) -> str:
    """One result with its ranges: what the model caught and what it flagged by mistake."""
    return (
        f"it caught **{scores['recall']:.1%}** of the phishing links (give or take {100 * scores['recall_give_or_take']:.0f} points) "
        f"and flagged **{scores['false_positive_rate']:.1%}** of the legitimate ones (give or take {100 * scores['false_positive_rate_give_or_take']:.0f})"
    )


lines = []
if fresh:
    lines.append(f"- On {info['fresh']['urls']:,} links we collected ourselves, {tested(fresh)}. Of the links we have, these are the closest to everyday use.")
lines += [
    f"- On {info['test']['urls']:,} test links of the first dataset, from websites the model had never seen, {tested(info['test']['main'])}.",
    f"- On {info['second_test']['urls']:,} test links of the second dataset, {tested(info['second_test']['main'])}.",
    "- It reads the site name only. A phishing page on an ordinary-looking site name gets a low score. "
    "A legitimate site with a subdomain, or with a newer ending such as .app or .dev, can still get a high one.",
]
st.markdown("\n".join(lines))

# ---------------------------------------------------------------- why
st.subheader("Why this score")
reasons = explain(model, url)
st.write(
    "Each fact about the site name pushes the score towards phishing or towards legitimate. "
    f"These are the {min(SHOWN_REASONS, len(reasons))} that pushed hardest for this link."
)
st.altair_chart(reasons_chart(reasons), width="stretch", height=34 * min(SHOWN_REASONS, len(reasons)) + 90)
with st.expander(f"All {len(reasons)} facts the model read"):
    everything = reasons.assign(
        fact=reasons["feature"].map(lambda name: PLAIN_NAMES.get(name, name)),
        value=[shown_value(name, value) for name, value in zip(reasons["feature"], reasons["value"])],
        push=reasons["push"].map(lambda push: f"{push:+.2f}"),
    )[["fact", "value", "push"]]
    st.dataframe(everything, hide_index=True, width="stretch")
    st.caption(
        f"The score starts at {float(model.named_steps['model'].intercept_[0]):+.2f} and every push is added to it. "
        "A total above 0 is a chance above 50%."
    )

# ---------------------------------------------------------------- the first model
SET_NAMES = {"fresh": "Links we collected ourselves", "test": "Test links of the first dataset", "second_test": "Test links of the second dataset",
             "outside": "Older links from a third source"}
if first_model is not None:
    with st.expander("What the second dataset changed"):
        before = float(first_model.predict_proba([url])[0, 1])
        st.write(
            f"The first version of this model learned from one dataset: {info['training_urls_by_dataset']['phiusiil']:,} links of PhiUSIIL. "
            f"This version learned from {info['training_urls']:,} links of two datasets. "
            f"For the link above, the first model says **{percent(before)}** and this one says **{percent(probability)}**."
        )
        rows = []
        for key, name in SET_NAMES.items():
            if key in info:
                old, new = info[key]["first"], info[key]["main"]
                rows.append({
                    "tested on": name, "links": f"{info[key]['urls']:,}",
                    "phishing caught: first model": f"{old['recall']:.1%}", "this model": f"{new['recall']:.1%}",
                    "legitimate flagged: first model": f"{old['false_positive_rate']:.1%}", "this model ": f"{new['false_positive_rate']:.1%}",
                })
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(
            "Both models at a threshold of 0.50. The second dataset made the model more careful, not more accurate: "
            "it flags fewer legitimate links on every set, and it catches fewer phishing links. "
            "In the first dataset almost no legitimate link has a subdomain, so the first model flagged nearly every legitimate link that has one. "
            "The second dataset has many such links. The older links helped us choose between candidate models, so they are not a clean test."
        )

# ---------------------------------------------------------------- the warning example
if comparison is not None:
    with st.expander("The model that looked perfect, and why we do not use it"):
        st.write(
            f"Another model reads the whole link: 35 features instead of {len(reasons)}. On the test links of the first dataset it catches "
            f"{info['test']['all']['recall']:.1%} of phishing links with {info['test']['all']['false_positive_rate']:.1%} false alarms. "
            + (f"On the links we collected ourselves it flags **{info['fresh']['all']['false_positive_rate']:.1%} of the legitimate links**. " if fresh else "")
            + "In that dataset every legitimate link is written as https://www. plus a site name with nothing after it, "
            "and that model learned the way of writing instead of anything about phishing. "
            "The table writes the same site in four ways. The main model gives one answer; the other one changes its mind."
        )
        site = host[4:] if host.startswith("www.") else host
        ways = [f"https://www.{site}", f"http://www.{site}", f"https://{site}", f"https://www.{site}/about/contact.html"]
        st.dataframe(pd.DataFrame({
            "the same site, written as": ways,
            "main model": [percent(float(p)) for p in model.predict_proba(ways)[:, 1]],
            "all-features model": [percent(float(p)) for p in comparison.predict_proba(ways)[:, 1]],
        }), hide_index=True, width="stretch")

st.caption(
    f"Logistic regression on {len(info['features'])} features of the site name, trained on {info['training_urls']:,} links of two public datasets: "
    "PhiUSIIL (Prasad and Chandra, UCI Machine Learning Repository) and Phishing URL dataset (Wangchuk, Mendeley Data), both CC BY 4.0. "
    f"Model saved on {info['trained_on']}. "
    "A course project by Dion, Isela and Klei: do not rely on it to decide whether a link is safe."
)
