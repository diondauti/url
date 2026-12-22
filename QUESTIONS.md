# The five questions of presentation day

**Draft for the team to check.** Every number below is copied from the saved outputs of [notebook.ipynb](notebook.ipynb); the section is named each time. Read it, check it against the notebook, and say it in your own words on the day.

"Give or take" always means half the width of the middle 95% of 1,000 resampled test sets, with whole websites drawn together (section 8.5).

## 1. What was your baseline, and how much did you beat it by, give or take?

We have two baselines. Both are scored exactly like the models: the same cross-validation folds (7.2), the same test set and the same resampling (8.5).

| Held-out test set, 10,000 URLs | F1 | Phishing caught | Legitimate URLs flagged |
|---|---|---|---|
| Always answer "legitimate" | 0.000 | 0.0% | 0.0% |
| One rule: "phishing when the host name has a subdomain" | 0.708 give or take 0.164 | 56.8% | 2.8% |
| Our model: logistic regression on 15 host features | 0.758 give or take 0.119 | 67.4% | 7.9% |

- Against "always legitimate" the gain is the whole 0.758.
- Against the one rule the gain is **0.050 F1, give or take 0.047**. The two ranges overlap when read one by one. Compared test set by test set, the model is ahead in all 1,000 resampled test sets, by 0.021 to 0.115 in the middle 95% of them.
- On the 5,030 URLs we collected ourselves (section 10) the gap is much larger. The rule catches 39.7% of phishing URLs and flags 8.9% of legitimate ones. The model catches 79.0% (give or take 1.6 points) and flags 14.3% (give or take 2.6 points).

So the honest answer: on the dataset our model is a small but consistent step above a one-line rule, and on outside data it is a large step.

## 2. Why should we trust your data?

What speaks for it:

- PhiUSIIL is a public, documented dataset on the UCI repository with a CC BY 4.0 licence and a published paper. The data contract at the top of the notebook lists every column we use, its type, unit, source and known gaps.
- No URL and no label is missing. We removed 425 repeated rows and checked the label flip against the class sizes on the UCI page (section 2).
- Every feature is computed by our own code from the URL text, with tests. Nothing is looked up, so the same features exist when somebody types a new link.
- The split is grouped by registered domain: 0 domains are shared between training and test (section 4).

Where it should not be trusted, and what we did about it:

- Every legitimate URL in the dataset is written as `https://www.` plus a host name with nothing after it: 100.0% of them (5.6). Real legitimate links do not look like that. This is why the final model reads only the host name and why we collected a second test set ourselves.
- The labels are the dataset authors'. We did not check them one by one.
- Our own 5,030 URLs come from one day (2026-12-22), from popular websites and from public phishing lists. A list can contain a harmless URL, and a popular site can host a harmful page.

## 3. Show us one case where your work fails. Why does it fail there?

Type `docs.python.org` into the app. The model says about 80% phishing and flags it.

Why: the host name has a subdomain (`docs`). In the training data almost no legitimate URL has a subdomain other than `www` (2.7%), and more than half of the phishing URLs do (54.0%; section 9.1). So a subdomain adds +2.01 to the score, more than the `.org` ending takes away.

It is a rule, not one accident (section 8.5):

- 35.3% of the 451 legitimate test URLs the model flagged have a subdomain. Of the 5,278 legitimate test URLs it let through, 0.0% do. The model flagged every legitimate test URL that has a subdomain. Three of them are listed in the notebook, for example `www[.]rideshare[.]511[.]org` at 96%.
- The other way round: 99.9% of the 1,392 phishing URLs it missed have no subdomain. An example is `www[.]cmicapui[.]ce[.]gov[.]br` at 4.5%: a phishing page on an ordinary-looking site with a country ending. What gives such a URL away is in the path, and the model does not read the path.

## 4. What did you try that did not work, and what did it teach you?

- **Using all 35 features.** F1 0.996 on the dataset. On our own URLs that model flags 91.1% of the legitimate ones (section 10). Changing only how a legitimate test URL is written (removing `www.`, or `http://` for `https://`, or adding a path) makes it flag 100.0% of them (9.4). It taught us that a near-perfect score is a warning, and to test on data collected in another way.
- **Adding the path to the host features.** Better on the dataset (F1 0.817 against 0.758) and far worse outside it: 85.0% of our legitimate URLs flagged (9.3 and 10). The dataset has no legitimate URL with a path, so a model cannot learn what a normal path looks like.
- **Bigger models and tuning.** After tuning, the five models score between 0.743 and 0.753 in cross-validation (8.3). The spread between folds is 0.023, so they cannot be told apart, and we kept the simplest one, logistic regression.
- **Tuning the decision threshold.** The best threshold on the training folds was 0.432. On the test set it gives F1 0.761 instead of 0.758 (8.4 and 8.5). Not worth a non-standard threshold, so we kept 0.5.
- **Using all 235,370 URLs instead of 50,000.** About 72 minutes instead of 10, and the same conclusions (README, "How to reproduce").
- **The usual bootstrap.** Resampling single URLs gives F1 0.758 give or take 0.010. Resampling whole domains gives give or take 0.119, because five hosting services hold 35.2% of the phishing URLs in the test set (8.5). It taught us that the range depends on what is treated as independent.

## 5. If someone used this tomorrow, what should worry them?

- **False alarms.** On links from everyday use, expect about 1 legitimate link in 7 to be flagged (14.3%), and nearly every legitimate site with a subdomain.
- **Misses.** It misses about 1 phishing link in 5 on our own URLs (21.0%) and 1 in 3 on the dataset. A phishing page on an ordinary-looking host name gets a low score.
- **It is easy to get around.** It reads the host name only. Someone who knows that can put a phishing page on a plain-looking domain.
- **The data is old and narrow.** The training set was published in 2024 and our own test set covers one day. What phishing URLs look like changes.
- **"Not flagged" is not "safe".** The app says so next to every result. It is a quick first filter, not protection on its own.
