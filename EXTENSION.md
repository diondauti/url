# Gone Phishing as a Chrome extension

The link checker of [the project website](https://diondauti.github.io/url/site/) as a button in Google Chrome. It uses the same model and the same code as the website. The extension is in [extension/](extension/), and everything for the Chrome Web Store is in [webstore/](webstore/).

## What it does

- **Press the button** and it scores the address of the tab you are on.
- **Right-click a link** and choose "Check this link without opening it". A small window shows the score of that link. The link is handed over as text and is not opened.
- **Type or paste** any link into the field.

It shows what the checker of the website shows: the model's estimate, which part of the link the model read, which measurements moved the estimate, and how far to trust it. Point at a measurement and the letters it counted are marked in the link. "Shqip" at the top right changes the popup to Albanian, and the choice is remembered.

## What it does not do

- It never opens, requests or looks up a link. It makes no network request at all, and a rule in its manifest forbids its pages to connect to anything.
- It does not read what is on a page, and it does not check pages by itself. It reads an address only when you press the button or choose the right-click item.
- It keeps nothing except the language you chose.
- It is a course project, not a security tool. A link it does not flag is not cleared.

Checking every page automatically was left out on purpose. Chrome would then warn at installation that the extension can read the browsing history, and a model that flags about 1 legitimate link in 13 would raise false alarms all day.

## Try it

This takes two minutes, and it is also the way to show the extension at the presentation. It needs no account and no network.

1. Open `chrome://extensions` in Google Chrome.
2. Switch on **Developer mode** at the top right.
3. Press **Load unpacked** and choose the folder `extension/` of this repository.
4. Press the puzzle piece next to the address bar and pin **Gone Phishing: link checker**.
5. Open any website and press the button. Then right-click any link and choose **Check this link without opening it**.

[QUESTIONS.md](QUESTIONS.md) lists links that show the model at its best and at its worst. Do not open a real phishing page to show the extension: type a made-up address such as `secure-login.account-update.example.com` into the field instead.

After a change to the files, press the round arrow on the extension's card in `chrome://extensions` to load it again.

## What is in the folder

| File | Where it comes from |
|---|---|
| `manifest.json` | Written by hand: the name, the two permissions, and the rule that the pages may load only their own files. |
| `popup.html`, `popup-sq.html` | Written by hand: the popup in English and in Albanian. The words of the checker in them are copied from the website. |
| `popup.js` | Written by hand: fills the field with the address of the tab or with the link that was handed over, and remembers the language. |
| `background.js` | Written by hand: the right-click item. |
| `popup.css` | Written by hand: makes the checker fit a narrow popup. |
| `model.js`, `suffixes.js`, `features.js`, `checker.js`, `style.css`, `fonts/` | Copies of the files in [site/](site/). The model and the feature code are not written a second time. |
| `tested.js` | Written by [src/build_extension.py](src/build_extension.py) from `model_info.json`: how the model did on the links we collected. |
| `icons/` | Drawn by `src/build_extension.py --icons`. |

The two permissions are `activeTab`, to read the address of the current tab at the moment the button is pressed, and `contextMenus`, for the right-click item. Neither makes Chrome show a warning at installation.

## Check it

```bash
.venv/bin/python -m pytest tests/test_extension.py
```

These tests need no browser. They check that the checker files are the files of the website, that the popup shows the words and the numbers of the website, that the manifest asks for the two permissions and nothing else, that the two scripts of the extension never request, open or keep a link, and that the package holds exactly the files of `extension/`. The two scripts are also run with Node.js against a stand-in for Chrome.

```bash
node tests/extension_in_chrome.js
```

This loads the extension in a real Chrome without a window, presses the button on three tabs, chooses the right-click item, and compares what the popup shows with what the model gives. It also checks that no link which was only handed over as text is ever requested. Every host name is pointed at a small server inside the script, so no website is contacted. On Linux it can be run with the network switched off altogether:

```bash
unshare -rn bash -c 'ip link set lo up && node tests/extension_in_chrome.js'
```

We ran it that way on 23 December 2026 with Google Chrome 159, and every check passed. It needs Node.js 18 or newer and a recent Chrome, on Linux or macOS.

## After the model is trained again

```bash
.venv/bin/python train.py
.venv/bin/python src/export_site.py
.venv/bin/python src/build_extension.py
.venv/bin/python -m pytest
node tests/extension_in_chrome.js --store
```

The third line copies the new model into `extension/` and packs `webstore/gone-phishing-<version>.zip` again. The last line is optional: it makes the pictures for the store again, with the new numbers in them. The description in [webstore/listing.md](webstore/listing.md) quotes two numbers of the model, and a test fails until they are changed too.

Before an update is uploaded to the store, raise `"version"` in `extension/manifest.json` and build again. The store refuses a package whose version is not higher than the published one.

## Publish it on the Chrome Web Store

Only a person can do this part: it needs a Google account, a small payment and a few statements made in your own name. Everything to type is in [webstore/listing.md](webstore/listing.md).

1. **Choose the Google account** that will publish it. Its e-mail address belongs to the developer account from then on, so a shared team account may be better than a private one.
2. **Switch on 2-Step Verification** for that account. Google requires it for publishing.
3. **Register as a developer** in the [developer dashboard](https://chrome.google.com/webstore/devconsole) and pay the registration fee. It is paid once. As far as we know it is 5 US dollars; the sign-up page shows the amount.
4. **Push this repository**, so that the privacy page is online at https://diondauti.github.io/url/site/privacy.html. The store asks for its address.
5. In the dashboard, press **Add new item** and upload the zip file from `webstore/`.
6. **Fill in the three tabs** (store listing, privacy, distribution) from `webstore/listing.md`, and upload the pictures from `webstore/`.
7. Press **Submit for review**. Google says that most reviews take a few days and that some take a few weeks, more often for a new developer and a new extension. The extension may therefore not be in the store by 5 January. "Load unpacked" above works without the store.
8. When it is published, add the link to its store page to the README and to the website.

## What we checked, and what we could not

- Checked in a real Chrome (version 159, Linux, without a window): the extension loads with its strict policy, the popup shows the address of the tab and the same estimate as the model, both languages work, the right-click item opens the extension's own page with the link as text, and a request made on purpose from the extension is refused.
- Not checked by a program: the right-click menu itself, because a program cannot click in Chrome's own menus. The script calls what the menu item calls. Try the real menu once by hand (step 5 of "Try it").
- Not checked: other browsers. Microsoft Edge, Brave and Opera can load Chrome extensions, and nothing in this one is special to Chrome, but we did not try them.
- Not known: what the store's reviewers will say. The listing describes the extension as a course project and promises no protection, which is what the store's rules ask of an extension like this.
