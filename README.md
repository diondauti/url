# Phishing URL detection

Final project for the machine learning course. Full README is written in step 7.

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

Cron only runs while the computer is on. If a day is missed, run the script by hand. After collecting, commit the new files in `data/feeds/` so that the whole team has them.

### Building the fresh test set

`src/build_fresh.py` merges everything in `data/feeds/` into `data/processed/fresh_urls.csv` with the columns `url`, `label` (1 = phishing, 0 = legitimate), `source` and `date_collected`.

```bash
.venv/bin/python src/build_fresh.py
```

It normalises the URLs, removes duplicates (a URL collected on several days is kept once, with its first date), drops any URL that is listed as both phishing and legitimate, keeps at most 3 URLs per registered domain (chosen at random with a fixed seed, so the result is repeatable), and prints the class balance. Run it again after every collection. Section 10 of the notebook reads the file.
