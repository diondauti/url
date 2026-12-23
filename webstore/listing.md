# Chrome Web Store: what to enter where

Everything the developer dashboard asks for when the extension is submitted, ready to copy. The steps themselves are in [EXTENSION.md](../EXTENSION.md). Google renames fields from time to time, so one of them may be called slightly differently.

Three answers below are statements that the publisher makes to Google in their own name: the data-use answer, the three certifications and the trader question. Read them before you tick them. They are true for version 1.0.0 as it is in this repository.

## The package

Upload `webstore/gone-phishing-1.0.0.zip`. [src/build_extension.py](../src/build_extension.py) makes it from [extension/](../extension/), and the tests check that it holds exactly those files.

## Store listing

| Field | What to enter |
|---|---|
| Name | Taken from the package: **Gone Phishing: link checker** |
| Summary | Taken from the package: "Estimates whether a link looks like phishing from its text alone. The link is never opened and nothing is sent. A course project." |
| Description | The text under "Description" below |
| Category | **Tools**. The store's own words for "Privacy & Security" include phishing deterrence, so the subject would fit there. But that shelf promises protection, and the popup itself says that this is not a security tool. |
| Language | English. Albanian is not among the languages that Chrome supports for extensions, so the dashboard will most likely not offer it. The description therefore ends with three sentences in Albanian. |
| Store icon | `extension/icons/icon-128.png` |
| Screenshots | `screenshot-1.png`, `screenshot-2.png`, `screenshot-3.png`, `screenshot-4.png` and `screenshot-5.png` from this folder, in that order (1280 x 800 pixels) |
| Small promo tile | `promo-small.png` from this folder (440 x 280 pixels) |
| Marquee promo tile | Leave empty |
| Homepage URL | https://diondauti.github.io/url/site/ |
| Support URL | https://github.com/diondauti/url/issues |
| Mature content | No |

### Description

```text
Gone Phishing estimates whether a link looks like phishing from the text of the link alone.

Press its button and it scores the address of the tab you are on. Or right-click any link and choose "Check this link without opening it". You can also type or paste a link.

What you see
- The model's estimate of the chance that the link is phishing, and whether it would flag it. It flags at 50% or more.
- Which part of the link the model read, the host name, and which parts it did not read: the scheme, "www.", the path and the port.
- The measurements of the host name that moved the estimate, the strongest first.
- How often test links with a similar score really were phishing.

What it does not do
- It does not open, request or look up a link. It makes no network request at all.
- It does not read what is on a page, and it does not watch your browsing. It reads an address when you ask, and only then.
- It keeps nothing except the language you chose, English or Albanian.

How far to trust it
This is the final project of a machine learning course, not a security product. The model is a logistic regression on 14 measurements of the host name, such as its length, its hyphens and digits, and its ending. On 5,030 links we collected ourselves it caught 72.2% of the phishing links, give or take 1.8 points, and flagged 7.9% of the legitimate ones, give or take 2.3. It misses phishing links on ordinary-looking host names, and it is too suspicious of subdomains and of newer endings such as .dev or .app. A link it flags deserves a closer look. A link it does not flag is not cleared.

How it works and where it goes wrong: https://diondauti.github.io/url/site/
Code, data and the full analysis: https://github.com/diondauti/url

Në shqip: shtesa vlerëson nëse një URL duket si phishing, vetëm nga teksti i saj. URL-ja nuk hapet kurrë dhe asgjë nuk dërgohet. Për shqip, shtypni "Shqip" lart djathtas në dritaren e shtesës.
```

## Privacy

| Field | What to enter |
|---|---|
| Single purpose | Estimate, from the text of a link alone, whether the link looks like phishing, and show what the estimate rests on. |
| Why `activeTab` | When the user presses the toolbar button, the extension reads the address of the current tab so that it can score it. The address is processed inside the popup. It is not stored and not transmitted. |
| Why `contextMenus` | It adds one item to the right-click menu of links, "Check this link without opening it". Choosing it hands the address of the link, as text, to the extension's own page, which scores it. The link is not opened. |
| Host permissions | None are requested, so nothing has to be justified. |
| Remote code | No. Every script is in the package, and the policy in manifest.json forbids the pages to load or run anything else. |
| Data usage | Tick none of the categories. See the note below. |
| Certifications | Tick all three: no selling or transferring of user data, no use for purposes unrelated to the single purpose, no use for creditworthiness or lending. |
| Privacy policy URL | https://diondauti.github.io/url/site/privacy.html |

**About the data-use answer.** The form asks which user data the extension collects. It collects none: an address is read inside the browser when the user asks, it is never stored, and the extension cannot send anything. That is why no category is ticked. Google's own guidance counts data that is only processed on the device as "handled" all the same, and asks that this is disclosed and covered by a privacy policy. The privacy policy above does that: it says exactly which addresses are read and when. If a reviewer asks for a category after all, the closest one is "Web history", because the address of the current tab is read.

## Distribution

| Field | What to enter |
|---|---|
| Payments | Free of charge |
| Visibility | Public. Choose "Unlisted" instead if only people who have the link should be able to install it. |
| Regions | All regions |
| Trader | The dashboard may ask whether the publisher is a trader under the consumer law of the European Union. That is the publisher's own statement. A free student project that sells nothing is normally not a trader. |

## Before pressing "Submit for review"

1. The privacy page has to be online: push the repository first, then open https://diondauti.github.io/url/site/privacy.html and see that it loads.
2. Load the extension once from `extension/` and try it, as [EXTENSION.md](../EXTENSION.md) describes.
3. Check that the pictures still show today's model. After a retraining, `node tests/extension_in_chrome.js --store` makes them again, and the numbers in the description above have to be changed to the new ones. A test fails until they are.
