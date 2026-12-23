"""Tests for the web app (app.py), run without a browser through Streamlit's own test tool.

Skipped when Streamlit is not installed or the saved model is missing. Nothing touches the network.

Run from the repository root:  pytest
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app.py"

testing = pytest.importorskip("streamlit.testing.v1")
pytestmark = pytest.mark.skipif(not (ROOT / "model.joblib").exists(), reason="run `python train.py` first")


def open_app():
    app = testing.AppTest.from_file(str(APP), default_timeout=60).run()
    assert not app.exception
    return app


def typed(app, text):
    app.text_input[0].set_value(text).run()
    assert not app.exception
    return app


def test_app_opens_with_an_example_already_scored():
    app = open_app()
    labels = [metric.label for metric in app.metric]
    assert labels == ["Chance that this is phishing", "Site name the model read"]
    assert app.metric[0].value.endswith("%")
    assert [heading.value for heading in app.subheader] == ["What the model says", "How much to trust this number", "Why this score"]


def test_app_shows_a_range_and_not_a_bare_number():
    text = " ".join(block.value for block in open_app().markdown)
    assert "give or take" in text
    assert "really were phishing" in text


def test_site_name_decides_and_the_path_does_not():
    app = open_app()
    first = typed(app, "https://docs.python.org/3/").metric[0].value
    second = typed(app, "http://docs.python.org/a/very/long/path?with=query").metric[0].value
    assert first == second
    assert app.metric[1].value == "docs.python.org"


@pytest.mark.parametrize("text", ["hello", "-5", "two words.com", "ftp://example.com/file", "mailto:someone@example.com", "x" * 2050])
def test_app_refuses_text_that_is_not_a_link(text):
    app = typed(open_app(), text)
    assert len(app.warning) == 1
    assert not app.metric                       # no score for something that is not a link


def test_empty_box_asks_for_a_link():
    app = typed(open_app(), "")
    assert len(app.info) == 1 and not app.metric


def test_threshold_slider_changes_the_verdict_and_not_the_score():
    app = typed(open_app(), "http://secure-login.account-update.example.com/verify")       # a made-up link
    score = app.metric[0].value
    assert len(app.error) == 1                  # flagged at the default threshold
    app.slider[0].set_value(0.95).run()
    assert not app.exception
    assert app.metric[0].value == score
    assert len(app.error) == 0 and len(app.success) == 1


def test_app_compares_with_the_first_model_and_names_both_datasets():
    app = typed(open_app(), "https://docs.python.org/3/")
    labels = [expander.label for expander in app.expander]
    assert labels == ["All 14 facts the model read", "What the second dataset changed", "The model that looked perfect, and why we do not use it"]
    text = " ".join(block.value for block in app.markdown) + " ".join(block.value for block in app.caption)
    assert "the first model says" in text and "two public datasets" in text
    assert len(app.success) == 1 and len(app.error) == 0        # the retrained model does not flag this link; the first model did


def test_a_written_port_does_not_change_the_score():
    app = open_app()
    plain = typed(app, "https://docs.python.org/3/").metric[0].value
    assert typed(app, "https://docs.python.org:443/3/").metric[0].value == plain
    assert typed(app, "docs.python.org:8080").metric[0].value == plain


def test_app_never_trains_and_never_touches_the_network():
    source = APP.read_text(encoding="utf-8")
    for forbidden in (".fit(", "requests", "urllib", "socket", "webbrowser", "link_button", "st.html", "unsafe_allow_html", "http.client"):
        assert forbidden not in source, forbidden
    assert "joblib.load(MODEL_FILE)" in source
