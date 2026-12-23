// Loads the browser extension in a real Google Chrome and checks what it shows.
// Run by hand: pytest does not run this file (tests/test_extension.py holds the checks that need no browser).
//
//   node tests/extension_in_chrome.js                      check, and print what was found
//   node tests/extension_in_chrome.js --pictures FOLDER    also save pictures of the popup into FOLDER
//   node tests/extension_in_chrome.js --store              also make the pictures for the Chrome Web Store, in webstore/
//
// What it does. Chrome is started without a window and with a new, empty profile, which is deleted at
// the end. The extension is loaded from extension/. The script opens tabs, presses the toolbar button,
// chooses the right-click item, and compares what the popup shows with what the model in
// extension/model.js gives when it is run here, outside the browser.
//
// Nothing outside this computer is contacted. Every host name is pointed at a small server inside this
// script, so the tabs show a page of that server under made-up addresses (example.com and the like).
// The server writes down every request it gets, and the check fails if a link that was only handed
// over as text was ever requested. To be certain that nothing can leave, run it without a network (Linux):
//
//   unshare -rn bash -c 'ip link set lo up && node tests/extension_in_chrome.js'
//
// Needs Node.js 18 or newer and a recent Google Chrome or Chromium (written with Chrome 159), on Linux
// or macOS. Set CHROME to the program if it is not found.

"use strict";

const fs = require("fs"), os = require("os"), path = require("path"), http = require("http"), vm = require("vm");
const { spawn, spawnSync } = require("child_process");

const ROOT = path.resolve(__dirname, "..");
const EXTENSION = path.join(ROOT, "extension");
const STORE = path.join(ROOT, "webstore");

const given = process.argv.slice(2);
const FOR_STORE = given.includes("--store");
const PICTURES = given.includes("--pictures") ? given[given.indexOf("--pictures") + 1] : null;
if (given.includes("--pictures") && (!PICTURES || PICTURES.startsWith("--"))) {
  console.error("--pictures needs a folder, as in: node tests/extension_in_chrome.js --pictures pictures");
  process.exit(2);
}

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

// ---------------------------------------------------------------- what the model says, computed here

globalThis.window = globalThis;
for (const name of ["model.js", "suffixes.js", "features.js"]) {
  vm.runInThisContext(fs.readFileSync(path.join(EXTENSION, name), "utf8"), { filename: name });
}
const model = globalThis.PhishFeatures;

function expected(link) {
  const probability = model.score("main", model.extractFeatures(link).features).probability;
  const value = probability * 100;                         // written the way checker.js writes it
  return { value: value < 0.1 ? "<0.1%" : value > 99.9 ? ">99.9%" : value.toFixed(1) + "%", flagged: probability >= model.threshold };
}

// The words of the two popup pages, to compare with what is shown.
function wordsOf(page) {
  const html = fs.readFileSync(path.join(EXTENSION, page), "utf8");
  const block = id => JSON.parse(new RegExp('<script type="application/json" id="' + id + '">([\\s\\S]*?)</script>').exec(html)[1]);
  return { checker: block("checker-text"), popup: block("popup-text") };
}
const WORDS = { en: wordsOf("popup.html"), sq: wordsOf("popup-sq.html") };

// ---------------------------------------------------------------- the made-up addresses

// Tabs: these are opened, and the small server of this script answers for them.
const TABS = [
  "http://secure-login.account-update.example.com/verify",
  "http://docs.example.org/3/library/",
  "http://www.example.com/",
];
// Links that are only handed over or typed as text. The server must never be asked for these hosts.
const MENU_LINK = "http://login.account-check.example.net/login?next=home";
const TYPED_LINK = "typed-by-hand.example.org/page";
const LONG_LINK = "https://long.example.org/" + "a".repeat(300) + "?next=%2Fhome&x=<script>alert(1)</script>";
const MAIL_LINK = "mailto:someone@example.com";
const REFUSED_HOST = "not-to-be-requested.example.com";
const TEXT_ONLY_HOSTS = ["login.account-check.example.net", "typed-by-hand.example.org", "long.example.org", REFUSED_HOST];
const STAGE_HOST = "stage.test";                           // the pages on which the store pictures are put together

// ---------------------------------------------------------------- the checks

const failed = [];
function check(what, passed, found) {
  console.log((passed ? "  ok      " : "  FAILED  ") + what);
  if (!passed) {
    failed.push(what);
    if (found !== undefined) console.log("          found: " + (typeof found === "string" ? found : JSON.stringify(found)));
  }
}

function findChrome() {
  const candidates = [process.env.CHROME, "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].filter(Boolean);
  for (const program of candidates) {
    const tried = spawnSync(program, ["--version"], { encoding: "utf8" });
    if (tried.status === 0) return { program, version: tried.stdout.trim() };
  }
  return null;
}

// What a page of the extension shows, as plain values.
const READ = `(() => {
  const text = selector => { const node = document.querySelector(selector); return node ? node.textContent.trim() : null; };
  const verdict = document.querySelector("[data-verdict]");
  return {
    language: document.documentElement.lang,
    inWindow: document.documentElement.classList.contains("in-window"),
    label: text("[data-label]"),
    field: document.getElementById("link").value,
    remark: text(".problem"),
    answered: !document.querySelector(".result").hidden,
    value: text("[data-value]"),
    verdict: text("[data-verdict]"),
    measurements: document.querySelectorAll("[data-pushes] li").length,
    band: text("[data-band]"),
    tested: text("[data-tested]"),
    width: window.innerWidth,
    height: window.innerHeight,
    pageWidth: document.documentElement.scrollWidth,
    verdictBottom: verdict ? Math.round(verdict.getBoundingClientRect().bottom) : null,
    fonts: Array.from(document.fonts).filter(font => font.status === "loaded").length,
    focused: document.activeElement ? (document.activeElement.id || document.activeElement.tagName) : "",
    scriptsMadeFromTheLink: document.querySelectorAll("main script").length,
    kept: Object.keys(window.localStorage).sort(),
    cookies: document.cookie,
  };
})()`;
// A page is ready when its fonts are there, it knows where its link comes from, and the short sequence in
// which an answer is played is over: while it runs, the number is still on its way to the estimate.
const SETTLED = `document.readyState === "complete" && !document.documentElement.classList.contains("waiting") && document.fonts.status === "loaded" && !document.querySelector(".result.reading")`;
const TYPE = link => `(() => {
  const input = document.getElementById("link");
  input.value = ${JSON.stringify(link)};
  input.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertFromPaste" }));
})()`;

async function main() {
  const chrome = findChrome();
  if (!chrome) {
    console.error("Google Chrome was not found. Set CHROME to the program, as in: CHROME=/path/to/chrome node tests/extension_in_chrome.js");
    return 2;
  }
  if (PICTURES) fs.mkdirSync(PICTURES, { recursive: true });

  // ---- the small server that stands in for every website
  const requests = [];                                     // [host, path] of every request it got
  const pictures = new Map();                              // pictures taken on the way, by name
  const stagePages = new Map();
  const server = http.createServer((request, response) => {
    const host = String(request.headers.host || "").replace(/:\d+$/, "");
    requests.push([host, request.url]);
    if (host === STAGE_HOST) {
      const name = decodeURIComponent(request.url.slice(1));
      if (stagePages.has(name)) {
        response.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
        return response.end(stagePages.get(name));
      }
      if (pictures.has(name)) {
        response.writeHead(200, { "Content-Type": "image/png" });
        return response.end(pictures.get(name));
      }
      if (/^fonts\/[a-z-]+\.woff$/.test(name)) {
        response.writeHead(200, { "Content-Type": "font/woff" });
        return response.end(fs.readFileSync(path.join(EXTENSION, name)));
      }
      response.writeHead(404);
      return response.end();
    }
    response.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
    response.end("<!DOCTYPE html><html lang=\"en\"><meta charset=\"utf-8\"><title>A page of the local test server</title>" +
      "<p>This page comes from tests/extension_in_chrome.js. The address above it is made up.</p>");
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const port = server.address().port;

  // ---- Chrome, without a window, with an empty profile
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "extension-in-chrome-"));
  const flags = [
    "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
    "--disable-background-networking", "--disable-component-update", "--disable-sync", "--metrics-recording-only",
    "--user-data-dir=" + profile, "--remote-debugging-pipe", "--enable-unsafe-extension-debugging",
    "--host-resolver-rules=MAP * 127.0.0.1:" + port,                    // every host name is this script's server
    "--disable-features=HttpsUpgrades,HttpsFirstBalancedModeAutoEnable,NetworkTimeServiceQuerying",      // plain http for the made-up addresses; Chrome does not ask for the time
    "--window-size=1280,900", "--screen-info={1920x1080}", "--lang=en-US", "about:blank",
  ];
  if (process.getuid && process.getuid() === 0) flags.push("--no-sandbox");      // Chrome refuses to run as root otherwise (the case inside "unshare -r")
  const browser = spawn(chrome.program, flags, { stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"], env: Object.assign({}, process.env, { LANGUAGE: "en-US" }) });
  const gone = new Promise(resolve => browser.on("exit", resolve));

  // ---- the DevTools protocol, over the two pipes
  const toChrome = browser.stdio[3], fromChrome = browser.stdio[4];
  let nextId = 1, buffered = "";
  const waiting = new Map(), events = [];
  fromChrome.on("data", chunk => {
    buffered += chunk.toString("utf8");
    let end;
    while ((end = buffered.indexOf("\0")) !== -1) {
      const message = JSON.parse(buffered.slice(0, end));
      buffered = buffered.slice(end + 1);
      if (message.id && waiting.has(message.id)) {
        const answer = waiting.get(message.id);
        waiting.delete(message.id);
        if (message.error) answer.reject(new Error(answer.method + ": " + message.error.message + (message.error.data ? " " + message.error.data : "")));
        else answer.resolve(message.result);
      } else {
        events.push(message);
      }
    }
  });
  toChrome.on("error", () => {});
  function send(method, params, sessionId) {
    const id = nextId++;
    return new Promise((resolve, reject) => {
      waiting.set(id, { resolve, reject, method });
      toChrome.write(JSON.stringify({ id, method, params: params || {}, sessionId }) + "\0");
    });
  }
  async function attach(targetId) { return (await send("Target.attachToTarget", { targetId, flatten: true })).sessionId; }
  async function evaluate(sessionId, expression) {
    const got = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, sessionId);
    if (got.exceptionDetails) throw new Error("in the page: " + JSON.stringify(got.exceptionDetails).slice(0, 600));
    return got.result.value;
  }
  async function targets() { return (await send("Target.getTargets")).targetInfos; }
  async function waitForTarget(test, what) {
    for (let round = 0; round < 80; round++) {
      const found = (await targets()).find(test);
      if (found) return found;
      await sleep(100);
    }
    throw new Error("did not appear: " + what);
  }
  async function waitFor(sessionId, expression, what) {
    for (let round = 0; round < 80; round++) {
      if (await evaluate(sessionId, expression).catch(() => false)) return;      // a page that is just being replaced cannot answer
      await sleep(100);
    }
    throw new Error("did not happen: " + what);
  }

  // Errors and warnings that the pages of the extension write to the console, a refused request included.
  const watched = new Map();
  async function watch(sessionId, name) {
    watched.set(sessionId, name);
    await send("Log.enable", {}, sessionId);
    await send("Runtime.enable", {}, sessionId);
  }
  function complaints() {
    const found = [];
    for (const event of events) {
      if (!watched.has(event.sessionId)) continue;
      const where = watched.get(event.sessionId) + ": ";
      if (event.method === "Log.entryAdded" && ["error", "warning"].includes(event.params.entry.level)) found.push(where + event.params.entry.text);
      if (event.method === "Runtime.exceptionThrown") {
        const thrown = event.params.exceptionDetails;
        found.push(where + ((thrown.exception && thrown.exception.description) || thrown.text));
      }
      if (event.method === "Runtime.consoleAPICalled" && ["error", "warning", "assert"].includes(event.params.type)) {
        found.push(where + event.params.args.map(arg => arg.value || arg.description || "").join(" "));
      }
    }
    return found;
  }

  async function picture(sessionId, name, wholePage) {
    const shot = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: Boolean(wholePage) }, sessionId);
    const bytes = Buffer.from(shot.data, "base64");
    pictures.set(name + ".png", bytes);
    if (PICTURES) fs.writeFileSync(path.join(PICTURES, name + ".png"), bytes);
  }

  let outcome = 1;
  try {
    console.log(chrome.version + "\n");

    // ---- the extension loads
    let id;
    try {
      id = (await send("Extensions.loadUnpacked", { path: EXTENSION })).id;
    } catch (error) {
      console.error("This Chrome cannot load an extension for a check like this one (" + error.message + "). A newer Google Chrome is needed.");
      return 2;
    }
    const base = "chrome-extension://" + id + "/";
    const worker = await waitForTarget(target => target.type === "service_worker" && target.url.startsWith(base), "the background script");
    const workerSession = await attach(worker.targetId);
    await watch(workerSession, "background.js");
    await sleep(400);                                      // the menu item is made when the extension is installed
    const manifest = JSON.parse(fs.readFileSync(path.join(EXTENSION, "manifest.json"), "utf8"));
    const loaded = await evaluate(workerSession, "chrome.runtime.getManifest()");
    console.log("The extension");
    check("Chrome loads it, with the name, version and permissions of manifest.json",
      loaded.name === manifest.name && loaded.version === manifest.version && JSON.stringify(loaded.permissions) === JSON.stringify(manifest.permissions), loaded);
    check("Chrome accepts the policy that lets its pages load nothing from outside",
      loaded.content_security_policy.extension_pages === manifest.content_security_policy.extension_pages, loaded.content_security_policy);
    const menu = await evaluate(workerSession, `new Promise(resolve => chrome.contextMenus.update("check-link", {}, () => resolve(chrome.runtime.lastError ? chrome.runtime.lastError.message : "there")))`);
    check("the right-click item for links exists", menu === "there", menu);

    // ---- the toolbar button
    async function openTab(address) {
      const before = new Set((await targets()).map(target => target.targetId));
      const tab = await send("Target.createTarget", { url: address, forTab: true });
      const page = await waitForTarget(target => !before.has(target.targetId) && target.type === "page", "the page of a new tab");
      const session = await attach(page.targetId);
      // A new tab starts as an empty page. The button is pressed only once the address has arrived: Chrome takes
      // back the permission to read a tab's address as soon as the tab moves on to another site.
      await waitFor(session, `location.href === ${JSON.stringify(address)} && document.readyState === "complete"`, "the tab to load " + address);
      await send("Target.activateTarget", { targetId: page.targetId });
      return { tabId: tab.targetId, pageId: page.targetId, session };
    }
    async function pressButton(tab) {
      const before = new Set((await targets()).map(target => target.targetId));
      await send("Extensions.triggerAction", { id, targetId: tab.tabId });
      const popup = await waitForTarget(target => !before.has(target.targetId) && target.url.startsWith(base + "popup"), "the popup of the toolbar button");
      const session = await attach(popup.targetId);
      await watch(session, "the popup");
      await waitFor(session, SETTLED, "the popup to be ready");
      return { targetId: popup.targetId, session };
    }
    async function close(...ids) {
      for (const targetId of ids) await send("Target.closeTarget", { targetId }).catch(() => {});
    }
    function answers(shown, link, language) {
      const want = expected(link);
      return shown.answered && shown.value === want.value && shown.verdict === WORDS[language].checker.verdict[want.flagged ? "flag" : "pass"];
    }

    console.log("\nThe toolbar button");
    for (const address of TABS) {
      const tab = await openTab(address);
      const popup = await pressButton(tab);
      const shown = await evaluate(popup.session, READ);
      const opened = await evaluate(tab.session, "location.href");
      console.log("  on a tab at " + address);
      check("the popup holds the address of the tab", opened === address && shown.field === address && shown.label === WORDS.en.popup.labelTab, shown);
      check(`it gives the estimate of the model, ${expected(address).value}`, answers(shown, address, "en"), shown);
      check("it fits: no wider than its page, the answer in view without scrolling, both fonts loaded",
        shown.width <= 800 && shown.height <= 600 && shown.pageWidth <= shown.width && shown.verdictBottom <= shown.height && shown.fonts === 2, shown);

      if (address === TABS[0]) {
        await picture(popup.session, "popup-flagged");
        const places = {
          "popup-flagged-read": `document.querySelector(".plate").getBoundingClientRect().top + window.scrollY - 16`,
          "popup-flagged-moved": `document.querySelector(".pushes").getBoundingClientRect().top + window.scrollY - 16`,
          "popup-flagged-trust": `document.documentElement.scrollHeight`,
        };
        for (const [name, place] of Object.entries(places)) {
          await evaluate(popup.session, `window.scrollTo(0, ${place})`);
          await sleep(200);
          await picture(popup.session, name);
        }
        await evaluate(popup.session, "window.scrollTo(0, 0)");
      }

      if (address === TABS[1]) {
        await picture(popup.session, "popup-not-flagged");
        // The other language, chosen in the popup. The address of the tab is read again there.
        await evaluate(popup.session, `document.querySelector(".language").click()`);
        await waitFor(popup.session, `document.documentElement.lang === "sq" && ${SETTLED}`, "the Albanian popup");
        const albanian = await evaluate(popup.session, READ);
        check("in Albanian it holds the same address and gives the same estimate",
          albanian.field === address && albanian.label === WORDS.sq.popup.labelTab && answers(albanian, address, "sq"), albanian);
        await picture(popup.session, "popup-albanian");

        // A link typed over it is taken along when the language is changed again.
        await evaluate(popup.session, TYPE(TYPED_LINK));
        await evaluate(popup.session, `document.querySelector(".language").click()`);
        await waitFor(popup.session, `document.documentElement.lang === "en" && ${SETTLED}`, "the English popup");
        const typed = await evaluate(popup.session, READ);
        check("a link typed into the field is kept when the language is changed, and is scored",
          typed.field === TYPED_LINK && typed.label === WORDS.en.popup.labelLink && answers(typed, TYPED_LINK, "en"), typed);
        check("the only thing the extension keeps is the language that was chosen", JSON.stringify(typed.kept) === '["language"]' && typed.cookies === "", typed);
      }
      await close(popup.targetId, tab.pageId);
    }

    // A tab without a web address: nothing to check until a link is typed.
    const empty = await openTab("about:blank");
    const emptyPopup = await pressButton(empty);
    const nothing = await evaluate(emptyPopup.session, READ);
    console.log("  on a tab without a web address");
    check("the field is empty and ready for typing",
      nothing.field === "" && !nothing.answered && nothing.focused === "link" && nothing.label === WORDS.en.popup.labelLink && nothing.remark === WORDS.en.checker.problems.empty, nothing);
    await picture(emptyPopup.session, "popup-empty");
    await close(emptyPopup.targetId, empty.pageId);

    // ---- the right-click item
    console.log("\nThe right-click item");
    const beforeMenu = new Set((await targets()).map(target => target.targetId));
    await evaluate(workerSession, `chrome.contextMenus.onClicked.dispatch({ menuItemId: "check-link", linkUrl: ${JSON.stringify(MENU_LINK)} })`);
    const menuWindow = await waitForTarget(target => !beforeMenu.has(target.targetId) && target.url.startsWith(base + "popup"), "the window that the menu item opens");
    const menuSession = await attach(menuWindow.targetId);
    await watch(menuSession, "the window");
    await waitFor(menuSession, SETTLED, "the window to be ready");
    const handed = await evaluate(menuSession, READ);
    check("choosing it opens a page of the extension itself, with the link handed over as text",
      menuWindow.url === base + "popup.html#window&link=" + encodeURIComponent(MENU_LINK) && handed.inWindow && handed.field === MENU_LINK && handed.label === WORDS.en.popup.labelLink, [menuWindow.url, handed]);
    check(`and that page gives the estimate of the model, ${expected(MENU_LINK).value}`, answers(handed, MENU_LINK, "en"), handed);
    await close(menuWindow.targetId);

    async function openWindow(link, width, height) {
      const page = await send("Target.createTarget", { url: base + "popup.html#window&link=" + encodeURIComponent(link), newWindow: true });
      const session = await attach(page.targetId);
      await watch(session, "the window");
      await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false }, session);
      await waitFor(session, SETTLED, "the window to be ready");
      return { targetId: page.targetId, session };
    }
    const mail = await openWindow(MAIL_LINK, 464, 620);
    const refusedMail = await evaluate(mail.session, READ);
    check("a link that is not a web link is refused in words", !refusedMail.answered && refusedMail.remark === WORDS.en.checker.problems.kind, refusedMail);
    await close(mail.targetId);

    const long = await openWindow(LONG_LINK, 464, 620);
    const longShown = await evaluate(long.session, READ);
    check("a very long link with code in it is shown as text, scored, and does not widen the page",
      longShown.field === LONG_LINK && answers(longShown, LONG_LINK, "en") && longShown.scriptsMadeFromTheLink === 0 && longShown.pageWidth <= longShown.width, longShown);
    await close(long.targetId);

    const own = await openWindow(TABS[1], 464, 620);
    await picture(own.session, "window-not-flagged");
    await picture(own.session, "window-not-flagged-whole", true);
    await evaluate(own.session, `document.querySelector(".language").click()`);
    await waitFor(own.session, `document.documentElement.lang === "sq" && ${SETTLED}`, "the Albanian window");
    const albanianWindow = await evaluate(own.session, READ);
    check("the window changes language and keeps its link", albanianWindow.inWindow && albanianWindow.field === TABS[1] && answers(albanianWindow, TABS[1], "sq"), albanianWindow);
    await picture(own.session, "window-albanian-whole", true);
    await evaluate(own.session, `document.querySelector(".language").click()`);
    await waitFor(own.session, `document.documentElement.lang === "en" && ${SETTLED}`, "the English window");

    // ---- nothing leaves
    console.log("\nNothing leaves the browser");
    const said = complaints();
    check("the pages of the extension and its background script write no error or warning", said.length === 0, said);
    // Now on purpose: a request and a picture from elsewhere, from the page and from the background script.
    const elsewhere = "http://" + REFUSED_HOST + "/";
    const tried = [
      await evaluate(own.session, `fetch(${JSON.stringify(elsewhere + "from-the-page")}).then(() => "went out", () => "refused")`),
      await evaluate(own.session, `new Promise(resolve => { const image = new Image(); image.onload = () => resolve("went out"); image.onerror = () => resolve("refused"); image.src = ${JSON.stringify(elsewhere + "picture.png")}; })`),
      await evaluate(workerSession, `fetch(${JSON.stringify(elsewhere + "from-the-background-script")}).then(() => "went out", () => "refused")`),
    ];
    await close(own.targetId);
    await sleep(300);
    const asked = Array.from(new Set(requests.map(([host]) => host))).sort();
    check("a request made on purpose from a page or from the background script is refused", tried.every(result => result === "refused"), tried);
    check("no link that was handed over or typed as text was ever requested", TEXT_ONLY_HOSTS.every(host => !asked.includes(host)), asked);
    const tabHosts = TABS.map(address => new URL(address).host);
    const byChrome = requests.filter(([host]) => !tabHosts.includes(host) && !TEXT_ONLY_HOSTS.includes(host)).map(([host, asked]) => host + asked.split("?")[0]);
    console.log("          The server of this script was asked for the " + tabHosts.length + " tabs that were opened" +
      (byChrome.length ? ", and by Chrome itself for: " + Array.from(new Set(byChrome)).join(", ") : ", and for nothing else") + ".");

    if (FOR_STORE) await storePictures();
    if (PICTURES) console.log("\nPictures: " + path.resolve(PICTURES));

    // ---- the pictures for the Chrome Web Store: real pictures of the popup, each next to one sentence
    async function storePictures() {
      const scenes = [
        ["screenshot-1", "popup-flagged.png", "en", "Is this link phishing?",
          "Press the button and a small model scores the address of the tab. The address is read as text: nothing is opened and nothing is sent."],
        ["screenshot-2", "popup-flagged-read.png", "en", "What the model read",
          "It reads the host name only. The popup shows which part that is, and which part it did not read."],
        ["screenshot-3", "popup-flagged-moved.png", "en", "What moved the estimate",
          "The measurements of the host name that pushed the answer hardest, towards phishing or towards legitimate."],
        ["screenshot-4", "window-not-flagged.png", "en", "Right-click a link",
          "\u201cCheck this link without opening it\u201d scores a link on any page before you follow it."],
        ["screenshot-5", "popup-albanian.png", "en", "Also in Albanian",
          "The same popup in Albanian: press \u201cShqip\u201d at the top right. The choice is remembered."],
      ];
      const face = `@font-face { font-family: "Stage"; src: url("/fonts/ubuntu-sans-web-subset.woff") format("woff"); font-weight: 300 700; }`;
      const mark = `display: inline-block; width: 15px; height: 10px; margin-right: 8px; border-inline: 2px solid currentColor;
        background: linear-gradient(currentColor, currentColor) center / 100% 2px no-repeat;`;
      for (const [name, shot, language, heading, sentence] of scenes) {
        stagePages.set(name, `<!DOCTYPE html><html lang="${language}"><meta charset="utf-8"><title>${name}</title><style>
          ${face}
          * { box-sizing: border-box; margin: 0; }
          body { width: 1280px; height: 800px; display: grid; grid-template-columns: 1fr auto; align-items: center; column-gap: 72px;
                 padding: 0 104px; background: #f4f6f9; color: #161b26; font: 400 22px/1.5 "Stage", sans-serif; }
          .name { font-weight: 600; font-size: 18px; }
          .name::before { content: ""; ${mark} }
          h1 { margin-top: 28px; font-weight: 300; font-size: 60px; line-height: 1.05; letter-spacing: -0.02em; }
          p.says { margin-top: 24px; max-width: 24em; color: #566070; }
          img { display: block; border: 1px solid #dfe3ea; border-radius: 10px; box-shadow: 0 18px 40px -18px rgba(22, 27, 38, 0.35); }
        </style><div><p class="name">Gone Phishing</p><h1>${heading}</h1><p class="says">${sentence}</p></div><img src="/${shot}" alt="">`);
      }
      stagePages.set("promo-small", `<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>promo</title><style>
        ${face}
        * { box-sizing: border-box; margin: 0; }
        body { width: 440px; height: 280px; display: grid; align-content: center; justify-items: center; background: #161b26; color: #ffffff; font: 400 17px/1.4 "Stage", sans-serif; }
        .sign { width: 84px; height: 49px; border-inline: 14px solid currentColor; background: linear-gradient(currentColor, currentColor) center / 100% 7px no-repeat; }
        h1 { margin-top: 26px; font-weight: 600; font-size: 34px; line-height: 1.1; letter-spacing: -0.01em; }
        p { margin-top: 8px; color: #c5ccd6; }
      </style><div class="sign"></div><h1>Gone Phishing</h1><p>Checks a link without opening it</p>`);

      fs.mkdirSync(STORE, { recursive: true });
      console.log("\nPictures for the Chrome Web Store");
      for (const name of stagePages.keys()) {
        const [width, height] = name === "promo-small" ? [440, 280] : [1280, 800];
        const page = await send("Target.createTarget", { url: "http://" + STAGE_HOST + "/" + name });
        const session = await attach(page.targetId);
        await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false }, session);
        await waitFor(session, `document.readyState === "complete" && document.fonts.status === "loaded" && Array.from(document.images).every(image => image.complete && image.naturalWidth > 0)`, "the picture " + name);
        await sleep(150);
        const shot = await send("Page.captureScreenshot", { format: "png", clip: { x: 0, y: 0, width, height, scale: 1 } }, session);
        fs.writeFileSync(path.join(STORE, name + ".png"), Buffer.from(shot.data, "base64"));
        console.log("  wrote webstore/" + name + ".png (" + width + " x " + height + ")");
        await close(page.targetId);
      }
    }

    console.log(failed.length ? "\n" + failed.length + " check(s) FAILED." : "\nEvery check passed.");
    outcome = failed.length ? 1 : 0;
  } catch (error) {
    console.error("\nThe check stopped: " + (error && error.stack || error));
    const said = complaints();
    if (said.length) console.error("The pages said:\n  " + said.join("\n  "));
  } finally {
    await send("Browser.close").catch(() => {});
    await Promise.race([gone, sleep(3000)]);
    browser.kill();
    server.close();
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  }
  return outcome;
}

main().then(code => process.exit(code), error => { console.error(error); process.exit(1); });
