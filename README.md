# Phishing URL detection

Final project for the machine learning course, by Dion, Isela and Klei.

**Project website:** <https://diondauti.github.io/url/site/> (English) and <https://diondauti.github.io/url/site/index-sq.html> (Albanian). It opens with a link checker: type or paste any link, and the page shows the model's estimate, which part of the link the model read, what moved the estimate, and what to do next. The link can then be changed one step at a time to watch the estimate follow. Below the checker the project is explained in plain words.

**Browser extension:** the same link checker as a button in Google Chrome, in [extension/](extension/). Press the button and it scores the address of the tab you are on. Right-click a link and it scores the link without opening it. [EXTENSION.md](EXTENSION.md) says how to try it and how to publish it on the Chrome Web Store.

**Course track:** A, *Ship a model*, of the [final project](https://evisp.github.io/ml-handbook/projects/final-project/). Team name: Gone Phishing.

## Where to find what the course asks for

| What | Where |
|---|---|
| Proposal (team, track, question, data, target, baseline, demo, biggest risk) | [PROPOSAL.md](PROPOSAL.md) |
| Data contract | top of [notebook.ipynb](notebook.ipynb), before section 1 |
| Cached data | three public datasets in [data/raw/](data/raw/) and the links we collected in [data/processed/fresh_urls.csv](data/processed/fresh_urls.csv); everything runs with the network off |
| Baseline | two of them, scored like the models: sections 7.1, 7.2 and 8.5 of the notebook, and section 11.7 for the final model |
| At least two models, tuned with cross-validation | sections 7 and 8.3: six models, grouped 5-fold cross-validation; sections 11.4 and 11.6 compare them again on two datasets |
| Test set once, with a range | section 8.5 for the first model, section 10 for the links we collected ourselves. Section 11.7 scores the final model on the same test sets a second time, and says so |
| Where it fails | sections 8.5 and 11.8 (failure cases with the reasons), sections 9 and 10 |
| Final model as one saved pipeline | [train.py](train.py) writes [model.joblib](model.joblib) |
| The app | [app.py](app.py) (Streamlit) |
| Poster | [poster/poster.pdf](poster/poster.pdf) (English), [poster/poster-sq.pdf](poster/poster-sq.pdf) (Albanian) |
| Answers to the five questions of presentation day | [QUESTIONS.md](QUESTIONS.md) |

## Result

**The final model** is a logistic regression that reads 14 measurements of the host name of a link. It learned from 78,678 links of two public datasets and is tested on links from websites it never saw. "Give or take" is half the width of the middle 95% of 1,000 resampled test sets, with whole websites drawn together (notebook, sections 8.5 and 11.7).

It has to beat two simple guesses. Always answering "legitimate" catches nothing (F1 0.000). One rule, "phishing when the host name has a subdomain", is harder to beat:

| Test set | | F1 | Phishing caught | Legitimate links flagged |
|---|---|---|---|---|
| 5,030 links we collected ourselves | Baseline: one rule | 0.553 give or take 0.020 | 39.7% | 8.9% |
| | **Final model** | **0.823 give or take 0.012** | 72.2% | 7.9% |
| 10,981 held-out links of the second dataset | Baseline: one rule | 0.737 give or take 0.173 | 80.0% | 33.6% |
| | **Final model** | **0.802 give or take 0.133** | 82.3% | 20.6% |
| 10,000 held-out links of the first dataset, PhiUSIIL | Baseline: one rule | 0.708 give or take 0.164 | 56.8% | 2.8% |
| | **Final model** | **0.717 give or take 0.144** | 60.9% | 6.7% |

How sure is each lead over the rule? Compared test set by test set, the middle 95% of the lead in F1 runs from +0.249 to +0.289 on the links we collected and from +0.029 to +0.141 on the second dataset. On PhiUSIIL it runs from −0.007 to +0.050: there the final model cannot be told apart from the one-line rule.

**What the second dataset changed.** The first version of the model learned from PhiUSIIL alone. We added a second dataset to make it stronger, and the honest result is that it became more careful, not more accurate:

| On the 5,030 links we collected | Phishing caught | Legitimate links flagged | Balanced accuracy |
|---|---|---|---|
| First model (one dataset, 15 host features) | 79.0% give or take 1.6 points | 14.3% give or take 2.6 | 0.823 |
| Final model (two datasets, 14 host features) | 72.2% give or take 1.8 points | 7.9% give or take 2.3 | 0.822 |

The final model raises about half as many false alarms and catches fewer phishing links. On PhiUSIIL's own test links it is a little worse than the first model (F1 0.717 against 0.758), and on the test links of the second dataset it is better (F1 0.802 against 0.759). What the second dataset did fix: the first model flagged every legitimate link with a subdomain, and the final model flags 37.9% of the 132 among the links we collected.

Models that also read the path of a link score higher on nearly every test set, and we did not keep them. Each of those that scores higher fails a simple check: one ordinary path such as `/login`, added to 1,913 legitimate homepages, moves the share it flags by 31 to 89 points (sections 11.5 and 11.6). The model that reads all 35 features scores F1 0.996 on PhiUSIIL and flags 91.1% of the legitimate links we collected.

Two things to know before trusting the numbers of the final model. The PhiUSIIL test set and the links we collected had already been used once, to test the first model. And the choice between candidate models in section 11 was made after test scores had been seen. The notebook says so at the start of section 11 and lists every model we rejected with its scores.

## Run the app

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python train.py            # about a minute and a half: rebuilds model.joblib from data/raw
.venv/bin/streamlit run app.py
```

The app opens in the browser. Type a link and it shows the chance that the link is phishing, how far to trust that number, and which facts about the site name pushed the score up or down. A slider moves the alarm threshold and shows what it would catch and flag on the test links of the two datasets. Two folded parts compare the model with its first version, which learned from one dataset, and with the model that reads the whole link. The app loads the saved model and never trains. It reads the text of the link only: it does not open, request or look up the link.

`model.joblib` is committed, so the app also starts without the `train.py` step. Run that step anyway after installing: a model saved by one version of scikit-learn may not load in another, and `train.py` writes a file that fits the installed version.

## Project question

**Can a model tell a phishing URL from a legitimate one by reading only the text of the URL?**

**For whom:** someone who receives a suspicious link by e-mail or text message and wants to check it before clicking, without opening it.

The model never sees the page behind the URL, its DNS records or its age. It gets one string, such as `https://www.example.com/login`, and predicts `1` (phishing) or `0` (legitimate).

Three follow-up questions shape the notebook:

1. Does the model learn something about phishing, or only how the dataset happens to write its URLs? Section 9 of the notebook (the shortcut audit) tests this.
2. Does it still work on URLs collected today from other sources? Section 10 tests this on a fresh test set that we collect ourselves.
3. Is the model better when it learns from two datasets instead of one? Section 11 adds a second dataset that was collected in another way, and tests this.

**Three models.** In PhiUSIIL every legitimate URL is written the same way: `https://www.` plus a host name, with nothing after it. A model that may read the scheme, the `www.` or the path can therefore separate the classes without learning anything about phishing. So the notebook compares these models throughout:

- the **first model** reads only the host name (15 features) and learns from PhiUSIIL alone. Sections 5 to 10 call it the main model;
- the **all-features model** reads all 35 features and is kept as a warning example of the shortcut;
- the **final model** (section 11) is the first model trained again on two datasets. It reads 14 host features: whether a port number is written is left out, because the second dataset writes a port almost only in legitimate URLs (section 11.5). This is the model in `model.joblib`, in the app and on the website.

**Label convention: `1` = phishing, `0` = legitimate**, everywhere in this repository. The PhiUSIIL dataset uses the opposite; the notebook flips it once in section 2 and checks the flip.

**Methods.** Only methods from the course: pandas, plotting, probability, web scraping, APIs, data preparation, classic, linear and tree-based models, bias/variance and tuning, clustering and PCA. No deep learning, no pretrained models, no text embeddings.

**Safety rule: phishing URLs are text only.** Nothing in this repository requests, opens or resolves a phishing URL. Wherever the notebook prints one, it is defanged (`hxxps://example[.]com`). The three datasets are saved in the repository, so the notebook, `train.py` and the app need no network. The only network calls are in `src/collect.py`: downloading the phishing list files, downloading the Tranco list, and polite visits to the homepages of well-known legitimate sites. (If one of the three dataset files in `data/raw/` is deleted, the notebook downloads that dataset again from where it is published.)

## What is in the repository

```
notebook.ipynb                 the data contract and the analysis, sections 1 to 12, saved with its outputs
train.py                       rebuilds the final model from data/raw and saves it
model.joblib                   the final model: one scikit-learn Pipeline, URL text in, P(phishing) out
model_first.joblib             the first model (one dataset), which the app shows for comparison
model_all_features.joblib      the all-features model, which the app shows as a warning example
model_info.json                the test scores with their ranges, as the app shows them; written by train.py
app.py                         the web app (Streamlit)
.streamlit/config.toml         app settings: light theme, usage statistics off
src/features.py                URL parsing and the 35 features computed from the URL text (2 format, 15 host, 12 path, 6 whole-URL)
src/model.py                   the model pipeline, the data loading and split, and the scores with a range; shared by train.py, app.py and src/export_site.py
src/collect.py                 daily collection of fresh phishing and legitimate URLs
src/build_fresh.py             merges the collected files into the fresh test set
src/export_site.py             writes the three models as plain numbers, and how the final model scored our collected links, for the website
src/build_extension.py         puts the browser extension together from site/ and model_info.json, and packs it for the Chrome Web Store
tests/                         pytest tests for the modules, the saved model, the app, the website's scripts and the browser extension (no network needed)
tests/extension_in_chrome.js   checks the browser extension in a real Chrome; run by hand, not by pytest
data/raw/phiusiil.csv.gz       the first dataset, PhiUSIIL, as UCI serves it, compressed (16 MB)
data/raw/commoncrawl_phishtank.csv.gz   the second dataset as Mendeley Data serves it, compressed (5 MB); also trained on
data/raw/web_page_phishing.csv.gz       a third dataset as Mendeley Data serves it, compressed (1 MB); no model is trained on it
data/feeds/                    collected URL lists, one file per source per day
data/processed/fresh_urls.csv  the fresh test set read by sections 10 and 11
requirements.txt               Python packages
site/                          the project website (online at the address above); to view it locally, open site/index.html (English) or site/index-sq.html (Albanian) in a browser
extension/                     the link checker as a Chrome extension; load this folder in chrome://extensions to try it
webstore/                      what goes to the Chrome Web Store: the package, the pictures and the text of the listing
EXTENSION.md                   how to try the extension, how it is checked and how to publish it
poster/                        the poster, one A1 landscape page: poster.pdf (English) and poster-sq.pdf (Albanian) to print, the two .html files to edit
PROPOSAL.md                    the one-page proposal
QUESTIONS.md                   the five questions of presentation day, with our answers
```

The website and the poster show the numbers of the notebook run of 2026-12-23. They are not updated automatically: after a new run with different results, edit the numbers in those files by hand. To make a poster PDF again, open `poster/poster.html` or `poster/poster-sq.html` in a browser and print it to PDF with paper size A1, landscape, no margins and background graphics on. The poster follows the layout the course gives for Project 4: the finding as the title, then question, data and approach on the left, the main result with its range and the baseline in the centre, one key figure on the right, and where it fails, what did not work and the takeaway at the bottom.

The website is an extra next to the app: the same model on a page that needs no Python. It opens with the link checker. Type or paste any link, and while you type the page shows:

- the model's estimate of the chance that the link is phishing, on a scale from 0% to 100%, and whether the model would flag it (50% or more);
- the link drawn with its parts named: dark text is what the model reads (the host name), grey text is what it does not read (the scheme, a `www.`, a port, the path);
- the measurements that moved the estimate most, and in which direction. Point at one, or move to it with the Tab key, and the letters it counted are marked in the link; a click keeps the marks;
- "change one thing": nine ways to rewrite the host name by one step (add a subdomain, a hyphen or the word login, swap a letter for a digit, make the name longer, change the ending to .com, .al or .dev, use an IP address). The page answers for the new link, keeps a dashed line on the scale where the link scored as it was given, and one button brings that link back. The rewritten links are made up on the page and, like every link there, never opened;
- what to do now: three pieces of advice, which depend on whether the model would flag the link;
- how often test links with a similar score really were phishing.

The field stays at the top of the window while the page is read, and carries the estimate in short whenever the full answer is out of sight.

Below the checker the page explains how the model works, how good it is next to the one-rule baseline, the shortcut in the first dataset, what the second dataset changed, where the model goes wrong, and what the browser extension is. One figure there can be moved: it shows where the 5,030 links we collected land on the scale, legitimate links above the line and phishing links below it, and dragging the alarm level away from 50% shows what another level would catch and what it would flag by mistake. Three things in that part follow the link in the checker: the figure marks where it scored, a table shows the same host written four ways, scored by our model and by the model that reads the whole link, and a sentence gives the first model's estimate for it next to the final model's.

The page moves only when the reader did something or when the answer changed: a link that arrives whole is "read" once, letter by letter, before the estimate takes its place, and a chart draws itself when it first comes into view. A reader who asked the browser for less motion gets every answer at once. Without JavaScript the checker and the movable figure are left out, and the text and the other charts stay.

The page is plain HTML, CSS and JavaScript, without a framework and without a build step. It follows the safety rule of the project: the typed link is handled as text, it is never opened, and nothing is sent anywhere. The page loads only its own files, fonts included, and a content security policy written into the page forbids every other request. Text that is not a web link is refused by the same rules as in the app (`check_url` in `src/model.py`). The files behind it:

```
site/index.html      the page in English
site/index-sq.html   the page in Albanian
site/privacy.html    what the browser extension reads and keeps: the privacy policy that the Chrome Web Store asks for
site/privacy-sq.html the same page in Albanian
site/style.css       the layout, the charts and the motion; shared with the browser extension
site/checker.js      reads the input field, draws the result and rewrites the link for "change one thing"; shared with the browser extension
site/page.js         what the page does around the checker: the short answer in the field, the figure with the alarm level, charts that draw when they come into view
site/features.js     the feature code of src/features.py and the input check of src/model.py, written again in JavaScript
site/model.js        the weights of the three logistic regressions and the score bands; written by src/export_site.py
site/suffixes.js     the public suffix list that tldextract uses; written by src/export_site.py
site/scores.js       how the final model scored the links we collected, counted in steps of two points; written by src/export_site.py
site/fonts/          Ubuntu Sans and Ubuntu Sans Mono, cut down to the characters the page needs, with LICENCE.txt
```

`src/export_site.py` fits the three models again with the code that `train.py` uses and prints their scores on every test set, which match sections 8.5, 9, 10 and 11.7 (for example, on the PhiUSIIL test set, 2,600 phishing URLs caught and 382 false alarms for the final model, and 2,879 and 451 for the first model). `tests/test_site.py` checks that the JavaScript gives the same features, the same probabilities and the same answer to "is this a link?" as the Python code, that the parts the page draws are the parts the features measure, that the letters it marks for a measurement are the ones the feature counted, that the figure with the alarm level holds the scores of the saved model, and that the pages load nothing from another site; the comparison needs Node.js and is skipped without it. `tests/test_model.py` checks that the weights in `site/model.js` are the weights of the three saved models, so the website and the app give the same score for the same link. We also compared the two on every URL of the three datasets and of our collected files (380,623 different strings): the features, the probabilities of the three models and the answer of the input check were the same for all of them. Run `.venv/bin/python src/export_site.py` again after a notebook run that changes the selected model. `site/suffixes.js` holds the [Public Suffix List](https://publicsuffix.org), which is under the Mozilla Public License 2.0. The fonts in `site/fonts/` are changed copies of Ubuntu Sans and Ubuntu Sans Mono, under the Ubuntu Font Licence 1.0; `site/fonts/LICENCE.txt` says what was changed.

**The browser extension** is that same checker as a Chrome extension. It has no model and no feature code of its own: `src/build_extension.py` copies `model.js`, `suffixes.js`, `features.js`, `checker.js` and the stylesheet from `site/`, writes the two scores that the popup quotes from `model_info.json`, and packs `extension/` into one zip file in `webstore/`. Only the part around the checker is new. The popup fills the field with the address of the tab when its button is pressed, and a right-click item hands a link over as text. The extension asks Chrome for two permissions, `activeTab` and `contextMenus`, and neither makes Chrome show a warning at installation. It follows the safety rule of the project: it makes no network request, the policy in its manifest forbids its pages every connection, and it keeps nothing but the language that was chosen. `tests/test_extension.py` checks this without a browser, and `tests/extension_in_chrome.js` checks it in a real Chrome. The extension is not in the Chrome Web Store yet: publishing needs a developer account, and [EXTENSION.md](EXTENSION.md) lists the steps. After the model is trained again, run `python src/export_site.py` and then `python src/build_extension.py`.

Notebook sections: the data contract, then 1 Setup, 2 Data, 3 Features from the URL text, 4 Train/test split grouped by domain, 5 Exploratory analysis and probability, 6 PCA and clustering, 7 Models, 8 Bias/variance, tuning and the held-out test, 9 Shortcut audit, 10 Fresh test set, 11 A second dataset, 12 Conclusions.

## Data sources

| Source | Used for | Licence or terms | Collected |
|---|---|---|---|
| [PhiUSIIL Phishing URL Dataset](https://archive.ics.uci.edu/dataset/967), UCI Machine Learning Repository, id 967 | the first dataset: training, cross-validation and the held-out test (sections 2 to 9 and 11) | Creative Commons Attribution 4.0 (CC BY 4.0), as stated on the UCI page | Donated to UCI on 2024-03-03. Downloaded for this project on 2026-12-22 and saved in the repository as `data/raw/phiusiil.csv.gz`. |
| [Phishing URL dataset](https://doi.org/10.17632/3jddhy2f6s.1), Tandin Wangchuk, Mendeley Data, version 1 | the second dataset: its training part is added to the training data, its test part is held out (section 11) | CC BY 4.0, as stated on the Mendeley Data page | Published on 2026-01-09. Downloaded on 2026-12-23 and saved as `data/raw/commoncrawl_phishtank.csv.gz`. |
| [Web page phishing detection](https://doi.org/10.17632/c2gw7fy2j4.3), Abdelhakim Hannousse and Salima Yahiouche, Mendeley Data, version 3 | a third dataset, called the outside set in the notebook: choosing between candidate models. No model is trained on it (section 11.3) | CC BY 4.0, as stated on the Mendeley Data page | Collected in 2020. Downloaded on 2026-12-23 and saved as `data/raw/web_page_phishing.csv.gz`. |
| [OpenPhish](https://openphish.com) community feed, `https://openphish.com/feed.txt` | phishing URLs in the fresh test set | [OpenPhish Terms of Use](https://openphish.com/terms.html): personal, academic or independent research only, no commercial use, and the information may not be passed on to third parties without written permission | 2026-12-22: 300 URLs |
| [Phishing.Database](https://github.com/Phishing-Database/Phishing.Database), lists `phishing-links-NEW-today.txt` and `phishing-links-ACTIVE.txt` from `https://phish.co.za/latest/` | phishing URLs in the fresh test set | MIT licence (LICENSE file of the project) | 2026-12-22: 24 URLs (new today) and a random 5,000 of the 60,665 listed as active |
| [Tranco](https://tranco-list.eu) list of popular domains, list id `79Z6X`, top 10,000 | choosing well-known sites at random (300 per run by default); their homepage URLs and same-site links are the legitimate URLs in the fresh test set | The Tranco site states no single licence for the list. It is built from provider lists with their own terms (Majestic CC BY 3.0, Chrome UX Report CC BY-SA 4.0, Cloudflare Radar CC BY-NC 4.0, Cisco Umbrella free of charge, Farsight), so we treat it as research use only and cite the paper. | List generated 2026-12-21. Homepages visited 2026-12-22 in two runs (300 and 700 randomly chosen sites): 155 and 395 homepages could be read, 2,913 URLs from 532 registered domains kept. |

Notes on the sources:

- **PhiUSIIL** has 235,795 URLs: 134,850 legitimate and 100,945 phishing. We use only the URL and the label, not the ready-made features that come with it. Cite as: Prasad, A. and Chandra, S. (2024), "PhiUSIIL: A diverse security profile empowered phishing URL detection framework based on similarity index and incremental learning", Computers & Security 136, 103545, <https://doi.org/10.1016/j.cose.2023.103545>.
- **The second dataset** has 149,726 URLs: 94,919 legitimate ones taken from the Common Crawl web archive and 54,807 phishing ones taken from PhishTank. Its file has two columns, the URL and the label. 19,950 rows repeat a URL and are removed. Its page does not say how the URLs were chosen, and its legitimate URLs come from few websites: 528 registered domains in our sample of 50,000 (section 11.1). Cite as: Wangchuk, T. (2026), "Phishing URL dataset", Mendeley Data, V1, <https://doi.org/10.17632/3jddhy2f6s.1>.
- **The third dataset** has 11,430 URLs, half of them phishing, and 89 columns, of which we read the URL and the label. According to its paper the phishing URLs come from PhishTank and OpenPhish and the legitimate ones from Alexa's list of popular sites and from Yandex. We use the 9,128 URLs that are not on a domain of our training data. Cite as: Hannousse, A. and Yahiouche, S. (2021), "Web page phishing detection", Mendeley Data, V3, <https://doi.org/10.17632/c2gw7fy2j4.3>, and the paper "Towards benchmark datasets for machine learning based website phishing detection: An experimental study", Engineering Applications of Artificial Intelligence, 2021, <https://doi.org/10.1016/j.engappai.2021.104347>.
- **Passing the two Mendeley datasets on.** Both are published under CC BY 4.0, and we pass their files on unchanged, only compressed, with the credit above. Their phishing URLs were taken from PhishTank and OpenPhish by the datasets' authors. We rely on the licence that the authors published.
- **Checksums** (SHA-256) of the three files in `data/raw/`, to check that a copy is the one we used: `phiusiil.csv.gz` `240978aa66041d72ce5c22493ebf86587fa67fdcb18ab9bdf65a3d0864437b31`, `commoncrawl_phishtank.csv.gz` `542046f33dc45aaa83323bc80d540eb71a4a225a556be00c22e3f4932083154c`, `web_page_phishing.csv.gz` `93edae8a941557b624c55a994189480753535ecd9055d684e56ff9de84ad7678`.
- **OpenPhish.** Because of the terms above, check them before this repository leaves the team (for example before making it public): the OpenPhish feed file in `data/feeds/` and the OpenPhish rows of `data/processed/fresh_urls.csv` are covered by them.
- **Tranco.** Cite as: Le Pochat, V., Van Goethem, T., Tajalizadehkhoob, S., Korczyński, M. and Joosen, W. (2019), "Tranco: A Research-Oriented Top Sites Ranking Hardened Against Manipulation", NDSS 2019. The list used is permanently available at <https://tranco-list.eu/list/79Z6X>.
- **The legitimate pages themselves.** Only the homepage of each sampled site was requested, once, after its `robots.txt` allowed it. We keep URLs (the homepage and up to 5 links to the same site), never page content.
- Every collection run is recorded in `data/feeds/collection_log.csv` (date, source, number of URLs, and the reason for anything skipped).
- The fresh test set built from these files has 5,030 URLs: 3,554 phishing and 1,476 legitimate, all collected on 2026-12-22. It grows with every extra day of collection.

## How to reproduce

Tested with Python 3.12 on Linux. All commands run from the repository root.

**1. Install.**

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

On Windows, use `.venv\Scripts\` in place of `.venv/bin/`.

**2. Run the tests** (about half a minute, no network).

```bash
.venv/bin/python -m pytest
```

**3. Run the notebook.**

```bash
.venv/bin/jupyter nbconvert --to notebook --execute --inplace notebook.ipynb --ExecutePreprocessor.timeout=7200
```

- The notebook reads the three datasets from `data/raw/` and needs no network. After the committed run we ran it once more with the network blocked: every output was the same, apart from the fit times in the model table of section 7. Only if one of the three files is missing does the notebook download it again: PhiUSIIL through the `ucimlrepo` API, the other two from Mendeley Data.
- The notebook must be started from the repository root, because it reads `data/` and imports `src/` relative to the current folder. In JupyterLab or VS Code, open the repository folder first.
- Runtime: about 14 minutes with the default `SAMPLE_SIZE = 50_000` on a 16-core machine. Most of that is cross-validation and tuning, which use all cores, so expect it to take longer on a laptop with fewer cores.
- `SAMPLE_SIZE` in the settings cell of section 1 sets how many URLs of each training dataset are used (50,000 by default, `None` for all of them). The learning curves in section 8.2 are flat well before 50,000. Before section 11 existed we ran the notebook once with `SAMPLE_SIZE = None` (235,370 PhiUSIIL URLs after cleaning) to check: it took about 72 minutes on the same machine, at most (other jobs were running at the same time), selected the same first model, and its scores stayed within one fold standard deviation of the 50,000-URL run (cross-validated F1 0.743 against 0.746, test F1 0.771 against 0.758, false alarms on the fresh test set 14.3% in both). So more URLs of the same dataset add runtime and do not change the conclusions of sections 1 to 10. Section 11 has not been run that way. `RANDOM_STATE = 42` fixes every random choice, so a rerun on the same data gives the same numbers.
- `USE_GRADIENT_BOOSTING` in the same cell leaves gradient boosting out of the model comparison when set to `False`.
- Sections 10 and 11 read the committed `data/processed/fresh_urls.csv`. Without that file the fresh test set cannot be scored.

**4. Rebuild the saved models and start the app.** See [Run the app](#run-the-app) above. `train.py` prints the test scores of the models it saves; they are the scores of sections 8.5, 10 and 11.7 (for the final model on the PhiUSIIL test set: 2,600 phishing URLs caught and 382 false alarms).

**5. Optional: collect more fresh URLs and rebuild the fresh test set.** See the next two sections. The collected lists change every day, so a new collection will not reproduce the committed fresh test set; it extends it.

```bash
.venv/bin/python src/collect.py       # about 30 minutes
.venv/bin/python src/build_fresh.py
```

Package versions of the committed run: pandas 3.1.2, numpy 2.5.5, scikit-learn 1.10.0, matplotlib 3.11.2, seaborn 0.13.2, tldextract 5.4.0, tranco 0.8.1, ucimlrepo 0.0.7, joblib 1.6.0, streamlit 1.69.0.

## Work split

Three roles, one per team member. Each person is responsible for the code, the notebook sections and the "Team:" cells of their part. Under every "Team:" cell there is a cell that starts with "Draft for the team to check". It is written from the saved outputs only, and it stays a draft until the person responsible has checked it against the outputs and put it in their own words.

| Role | Team member | Notebook sections | Code |
|---|---|---|---|
| Data | Isela | 2 Data: PhiUSIIL; 10 Fresh test set (collection and description of the data) | `src/collect.py`, `src/build_fresh.py`, their tests, `data/feeds/`, the data sources table above |
| Features and unsupervised | Klei | 3 Features from the URL text; 5 Exploratory analysis and probability; 6 PCA and clustering | `src/features.py`, `tests/test_features.py` |
| Models and evaluation | Dion | 4 Train/test split grouped by domain; 7 Models; 8 Bias/variance, tuning and the held-out test; 9 Shortcut audit; 10 Fresh test set (scoring) | the modelling cells of the notebook, `src/model.py`, `train.py`, `app.py` and their tests |

Section 12 (Conclusions) and this README are written together. Section 11 (A second dataset) was added last, and who is responsible for it is not written down yet: the team fills this in.

## Collecting fresh URLs

`src/collect.py` gathers new URLs for the fresh test set. Every run adds dated files to `data/feeds/`.

**Safety rule: phishing URLs are text only.** The script downloads lists of phishing URLs as text files and stores the lines. It never requests, opens or resolves a URL from those lists. The only websites it visits are homepages of well-known legitimate sites.

| What | Where it comes from | How |
|---|---|---|
| Phishing URLs | OpenPhish community feed (`https://openphish.com/feed.txt`) | one text file download |
| Phishing URLs | Phishing.Database `phishing-links-NEW-today.txt` and `phishing-links-ACTIVE.txt` (`https://phish.co.za/latest/`) | two text file downloads; at most 5,000 randomly chosen URLs are kept per list per day |
| Legitimate URLs | 300 random domains from the [Tranco](https://tranco-list.eu) top 10,000 | homepage only, `robots.txt` respected, 1 second between requests, 10 second timeout; the homepage URL and up to 5 links to the same site are kept (the links are not fetched) |

Run it from the repository root:

```bash
.venv/bin/python src/collect.py                  # everything, about 30 minutes
.venv/bin/python src/collect.py --phishing-only  # the feed files only, a few seconds
.venv/bin/python src/collect.py --legit-only     # the homepage visits only
.venv/bin/python src/collect.py --help           # all options
```

Files written:

```
data/feeds/phishing__openphish__YYYY-MM-DD.txt
data/feeds/phishing__phishingdb_new__YYYY-MM-DD.txt
data/feeds/phishing__phishingdb_active__YYYY-MM-DD.txt
data/feeds/legit__tranco__YYYY-MM-DD.txt
data/feeds/collection_log.csv
```

Each `.txt` file has one URL per line. `collection_log.csv` gets one row per source per run: the date, where the data came from (including the id of the Tranco list), how many URLs were saved, and the reason for anything that was skipped or failed.

Things to know:

- A source that fails (rate limit, timeout, site down) is reported and skipped. The run carries on with the others.
- Running it twice on the same day adds new URLs to that day's files. Nothing is overwritten or duplicated.
- A domain is not visited if its host name appears in any collected phishing list.
- A homepage that redirects to a domain outside the Tranco top 10,000 is not followed.
- The Tranco list itself is cached in `data/raw/tranco/`, which is not committed.

### Running it every day

The feeds change daily, so the fresh test set grows if the script runs once a day. With cron (Linux, macOS), run `crontab -e` and add one line, with the path changed to where the repository is on your machine:

```cron
# every day at 06:15: collect fresh URLs, keep the output in a log file that is not committed
15 6 * * * cd /path/to/phishing-url-detection && .venv/bin/python src/collect.py >> data/raw/collect_cron.log 2>&1
```

Cron only runs while the computer is on. If a day is missed, run the script by hand. After collecting, the new files in `data/feeds/` need to reach the whole team. Read the OpenPhish terms under [Data sources](#data-sources) before sharing them outside the team.

### Building the fresh test set

`src/build_fresh.py` merges everything in `data/feeds/` into `data/processed/fresh_urls.csv` with the columns `url`, `label` (1 = phishing, 0 = legitimate), `source` and `date_collected`.

```bash
.venv/bin/python src/build_fresh.py
```

It normalises the URLs, removes duplicates (a URL collected on several days is kept once, with its first date), drops any URL that is listed as both phishing and legitimate, keeps at most 3 URLs per registered domain (chosen at random with a fixed seed, so the result is repeatable), and prints the class balance. Run it again after every collection. Section 10 of the notebook reads the file.
