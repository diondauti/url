# Final project proposal

One page, following the template of the [final project](https://evisp.github.io/ml-handbook/projects/final-project/).

| | |
|---|---|
| **Team** | Gone Phishing: Dion, Isela and Klei |
| **Track** | A, *Ship a model* |
| **Question** | Can a model tell a phishing URL from a legitimate one by reading only the text of the URL, without opening it, so that someone who receives a suspicious link by e-mail or text message can check it before clicking? |
| **Data** | [PhiUSIIL Phishing URL Dataset](https://archive.ics.uci.edu/dataset/967), UCI Machine Learning Repository. Licence: CC BY 4.0. 235,795 rows. One row is one URL with its label and 54 ready-made columns that we do not use. A set of 5,030 URLs that we collected ourselves from public phishing feeds and well-known websites is used for testing only. Added after the proposal: a second public dataset to learn from ([Phishing URL dataset](https://doi.org/10.17632/3jddhy2f6s.1), Mendeley Data, CC BY 4.0, 149,726 rows) and a third one that is used only to compare models ([Web page phishing detection](https://doi.org/10.17632/c2gw7fy2j4.3), Mendeley Data, CC BY 4.0, 11,430 rows). |
| **Target** | `label`: is the URL phishing? We use `1` = phishing, `0` = legitimate. The dataset has it the other way round and we flip it once. |
| **Baseline** | Two simple guesses, scored like every model. Always answer "legitimate": right 57% of the time, catches no phishing, F1 0. One rule, "phishing when the host name has a subdomain": F1 0.71 on the test set. |
| **Demo** | A web app. Somebody types a link; the app shows the chance that it is phishing, how far to trust that number, and which facts about the link pushed the score up or down. The link is read as text and never opened. |
| **Biggest risk** | The dataset writes every legitimate URL in one way: `https://www.` plus a host name, with nothing after it. A model can score almost perfectly by learning that way of writing instead of anything about phishing, and then fail on real links. Our plan: the final model reads only the host name, where that shortcut does not exist, and every model is also tested on the URLs we collected ourselves. |

**Rules we set ourselves.** Phishing URLs are handled as text only: nothing in the project opens, requests or looks up one. Only methods from the course are used.

**What happened to the risk.** It was real. The model that reads the whole URL scores F1 0.996 on the dataset and flags 91.1% of the legitimate URLs we collected. The host-name model scores F1 0.758 (give or take 0.119) on the dataset and flags 14.3% of them. The notebook, sections 9 and 10, has the details.

**What happened after the proposal.** We added a second dataset, collected in another way, to make the model stronger (notebook, section 11). The model trained on both flags 7.9% of the legitimate URLs we collected instead of 14.3%, and it catches 72.2% of the phishing URLs instead of 79.0%: more careful, not more accurate. The same risk came back in a new form. The second dataset writes a port number almost only in legitimate URLs, and a model that reads the port stops catching phishing URLs as soon as `:443` is written after the host. A check that rewrites links in harmless ways caught it, and the final model reads 14 facts about the host name and nothing else.
