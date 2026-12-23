# The five questions of presentation day

**Draft for the team to check.** Every number below is copied from the saved outputs of [notebook.ipynb](notebook.ipynb); the section is named each time. Read it, check it against the notebook, and say it in your own words on the day.

"Give or take" always means half the width of the middle 95% of 1,000 resampled test sets, with whole websites drawn together (section 8.5).

Two models are named below. The **first model** learned from one dataset, PhiUSIIL (sections 1 to 10). The **final model** is the same kind of model, trained again on two datasets (section 11). It is the one in the app, on the website and on the poster.

## 1. What was your baseline, and how much did you beat it by, give or take?

We have two baselines. Both are scored exactly like the models: the same test sets and the same resampling (8.5 and 11.7).

- Always answer "legitimate": F1 0.000. It catches nothing.
- One rule: "phishing when the host name has a subdomain". This one is hard to beat.

| Final model against the one rule | F1 of the model | F1 of the rule | Lead (middle 95% of the resampled test sets) |
|---|---|---|---|
| 5,030 links we collected ourselves | 0.823 give or take 0.012 | 0.553 give or take 0.020 | +0.269 (+0.249 to +0.289) |
| 10,981 held-out links of the second dataset | 0.802 give or take 0.133 | 0.737 give or take 0.173 | +0.065 (+0.029 to +0.141) |
| 10,000 held-out links of PhiUSIIL | 0.717 give or take 0.144 | 0.708 give or take 0.164 | +0.009 (−0.007 to +0.050) |

- On the links we collected the model catches 72.2% of the phishing links (give or take 1.8 points) and flags 7.9% of the legitimate ones (give or take 2.3). The rule catches 39.7% and flags 8.9%.
- On PhiUSIIL's own test links the lead is +0.009 and its range includes 0. The model is ahead in 86.0% of the resampled test sets. There we cannot tell it apart from the one-line rule.
- The first model, for comparison, was ahead of the rule on PhiUSIIL by 0.050, between +0.021 and +0.115, in all 1,000 resampled test sets (8.5).

So the honest answer: on links collected in another way than the training data, the model is a large step above a one-line rule. On PhiUSIIL's own test links it is not.

## 2. Why should we trust your data?

What speaks for it:

- The three datasets are public and documented, each under a CC BY 4.0 licence: PhiUSIIL on the UCI repository, with a published paper, and two datasets on Mendeley Data. The data contract at the top of the notebook lists every column we use, its type, unit, source and known gaps.
- No URL and no label is missing. Repeated rows are removed: 425 in PhiUSIIL and 19,950 in the second dataset (sections 2 and 11.1). The label flip of PhiUSIIL is checked against the class sizes on the UCI page.
- Every feature is computed by our own code from the URL text, with tests. Nothing is looked up, so the same features exist when somebody types a new link.
- The splits are grouped by registered domain: 0 domains are shared between training and test, also after the two datasets are put together (sections 4 and 11.2).
- The model is also tested on 5,030 links we collected ourselves, and scored on 9,128 older links of a third dataset that no model learned from. That third dataset was used to choose between candidate models (section 11.3), so its score is not a clean test.

Where it should not be trusted, and what we did about it:

- Every legitimate URL in PhiUSIIL is written as `https://www.` plus a host name with nothing after it: 100.0% of them (5.6). This is why the model reads only the host name.
- The second dataset has a shortcut of its own. In its training part 307 legitimate URLs are written with a port number, and only 10 phishing URLs (11.5). So the final model does not read the port either.
- The legitimate URLs of the second dataset come from few websites: 528 registered domains for 28,863 URLs (11.1). A model that reads the path can learn the paths of those websites by heart.
- The page of the second dataset does not say how its URLs were chosen. The labels of all three datasets are their authors'. We did not check them one by one.
- Our own 5,030 URLs come from one day (2026-12-22), from popular websites and from public phishing lists. A list can contain a harmless URL, and a popular site can host a harmful page.

## 3. Show us one case where your work fails. Why does it fail there?

Type `web.dev` into the app. It is a website that Google runs for web developers. The model says about 71% phishing and flags it.

Why: a host name with one of the seven old endings (`.com`, `.org`, `.net`, `.edu`, `.gov`, `.mil`, `.int`) gets a strong push towards legitimate (weight −2.85), and so does one with a country code (−2.15). A name with any other ending gets neither push, and the score starts high (the intercept is +2.12).

It is a rule, not one accident (section 11.8):

- Among the links we collected, 53 legitimate ones have another ending. The model flagged all 53. Of the 835 phishing links with another ending it caught 99.9%. For this model a newer ending is nearly the same as "phishing".
- Subdomains are the second weak spot. `accounts.google.com` gets 50.4% and is flagged. The model flags 37.9% of the 132 legitimate links with a subdomain that we collected. The first model flagged all of them, so this got better, and it is not solved.
- The other way round: of the 989 phishing links it missed, 72.8% have one of the old endings and 82.3% have no subdomain. An example is `amznn[.]net` at 12.5%: a short, ordinary-looking name. If anything gives such a link away it is the path, and the model does not read the path.

One thing the second dataset fixed, to show next to it: `docs.python.org` got 80.0% from the first model and gets 39.4% from the final one.

## 4. What did you try that did not work, and what did it teach you?

- **A second dataset, to make the model stronger.** It made the model more careful, not more accurate. On our own links the false alarms fell from 14.3% to 7.9%, and the phishing caught fell from 79.0% to 72.2%. Balanced accuracy stayed where it was: 0.822 against 0.823. With the alarm level moved until both models flag the same share of legitimate links, the final model catches 78.1% and the first one 79.0% (11.7). It taught us that one number, such as false alarms, can improve while the model does not.
- **Reading the path, a second time.** The second dataset has legitimate links with a path, so we tried again. Path-reading models scored higher in 19 of 20 comparisons on the test sets, and each of them fails the rewrite check. With `/login` added to 1,913 legitimate homepages, a logistic regression on host and path flags 41.2% of them instead of 10.1% (11.5). It taught us to test a model by rewriting its inputs in ways that should not matter.
- **Reading the port.** In the second dataset a port is written almost only in legitimate links (307 against 10). The model that read it missed nearly every phishing link once `:443` was written after the host: it caught 2.3% instead of 37.1% (11.5). We found it by reading the model's most confident mistakes. It taught us that every new dataset brings its own shortcut.
- **Our own order of work.** The rewrite check became a rule only after a first comparison had picked a path-reading model, and after we had seen test scores (start of section 11). It taught us to fix the checks before looking at the test sets.
- **Using all 35 features.** F1 0.996 on PhiUSIIL. On our own URLs that model flags 91.1% of the legitimate ones (section 10). Changing only how a legitimate test URL is written (removing `www.`, or `http://` for `https://`, or adding a path) makes it flag 100.0% of them (9.4). It taught us that a near-perfect score is a warning, and to test on data collected in another way.
- **Adding the path to the host features, the first time.** Better on PhiUSIIL (F1 0.817 against 0.758) and far worse outside it: 85.0% of our legitimate URLs flagged (9.3 and 10). PhiUSIIL has no legitimate URL with a path, so a model cannot learn what a normal path looks like.
- **Bigger models and tuning.** After tuning, the five models score between 0.743 and 0.753 in cross-validation (8.3). The spread between folds is 0.023, so they cannot be told apart, and we kept the simplest one, logistic regression. With two datasets it is the same: reading the host name, five kinds of model reach a balanced accuracy between 0.625 and 0.636 on the third dataset (11.6).
- **Tuning the decision threshold.** The best threshold on the training folds was 0.432. On the test set it gives the first model F1 0.761 instead of 0.758 (8.4 and 8.5). Not worth a non-standard threshold, so we kept 0.5.
- **The usual bootstrap.** Resampling single URLs gives the first model F1 0.758 give or take 0.010. Resampling whole domains gives give or take 0.119, because five hosting services hold 35.2% of the phishing URLs in the test set (8.5). It taught us that the range depends on what is treated as independent.

## 5. If someone used this tomorrow, what should worry them?

- **False alarms.** On links from everyday use, expect about 1 legitimate link in 13 to be flagged (7.9%). It is much worse for two kinds of legitimate link: those with a newer ending such as `.dev` or `.app` (all 53 that we collected were flagged), and those with a subdomain (37.9% flagged).
- **Misses.** It misses more than 1 phishing link in 4 on our own URLs (27.8%) and about 4 in 10 on PhiUSIIL's test links (39.1%). A phishing page on an ordinary-looking host name gets a low score.
- **Older links.** On 9,128 links collected in 2020 it caught only 37.8% of the phishing links (11.7). These links were used to choose the model, so on older links it has not seen the figure may be lower still.
- **It is easy to get around.** It reads the host name only. Someone who knows that can put a phishing page on a plain-looking domain.
- **One weight rests on 41 links.** A host name in punycode (`xn--`) is flagged almost always. All 41 such links in the training data were phishing, so a legitimate website with such a name is flagged too.
- **The results move from source to source.** It flagged 6.7%, 7.9% and 20.6% of the legitimate links in three test sets. We cannot promise a number for links from somewhere else.
- **"Not flagged" is not "safe".** The app says so next to every result. It is a quick first filter, not protection on its own.
