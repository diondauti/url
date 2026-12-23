// What the extension adds to the link checker of the project website: where the link comes from.
//
// The popup is that checker. model.js, suffixes.js, features.js, checker.js and style.css are copies of
// the files in site/, and tests/test_extension.py checks that they are the same files. This script only
// fills in the field: with the address of the tab the popup was opened on, or with the link that the
// right-click menu handed over (background.js). An address is read as text. Nothing here requests,
// opens or resolves a link, nothing is sent anywhere, and the only thing that is kept is the language
// the reader chose.
//
// The page can be asked two things in the part of its own address after the "#":
//   window      it is shown in a window of its own, not in the popup of the toolbar button
//   link=...    check this link (percent-encoded) instead of the address of the tab

(function () {
  "use strict";

  var PAGES = { en: "popup.html", sq: "popup-sq.html" };
  var MENU_ID = "check-link";                  // the menu item that background.js creates
  var root = document.documentElement;
  var language = root.lang === "sq" ? "sq" : "en";

  function readHash() {
    var asked = { inWindow: false, link: "" };
    window.location.hash.slice(1).split("&").forEach(function (piece) {
      if (piece === "window") asked.inWindow = true;
      if (piece.slice(0, 5) === "link=") {
        try { asked.link = decodeURIComponent(piece.slice(5)); } catch (error) { asked.link = ""; }
      }
    });
    return asked;
  }

  function writeHash(inWindow, link) {
    var pieces = [];
    if (inWindow) pieces.push("window");
    if (link) pieces.push("link=" + encodeURIComponent(link));
    return pieces.length ? "#" + pieces.join("&") : "";
  }

  // The language is the one thing this extension remembers, and it stays in this browser.
  function remembered() {
    try { return window.localStorage.getItem("language"); } catch (error) { return null; }
  }
  function remember(choice) {
    try { window.localStorage.setItem("language", choice); } catch (error) { /* then it lasts until the popup closes */ }
  }

  var asked = readHash();
  var wanted = remembered() || (/^sq\b/i.test(window.navigator.language || "") ? "sq" : "en");
  if (PAGES[wanted] && wanted !== language) {
    window.location.replace(PAGES[wanted] + window.location.hash);       // the same page in the other language
    return;
  }
  if (asked.inWindow) root.classList.add("in-window");
  root.classList.add("waiting");               // until it is known where the link comes from

  function fillIn(pattern, values) {
    return pattern.replace(/\{(\w+)\}/g, function (whole, name) { return values[name]; });
  }
  function grouped(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ","); }
  function points(share) { return (share * 100).toFixed(1); }

  document.addEventListener("DOMContentLoaded", function () {
    var wordsBlock = document.getElementById("popup-text");
    var input = document.getElementById("link");
    var label = document.querySelector("[data-label]");
    var clearButton = document.querySelector(".clear");
    var testedBox = document.querySelector("[data-tested]");
    var otherLanguage = document.querySelector(".language");
    if (!wordsBlock || !input || !label) return;

    var TEXT = JSON.parse(wordsBlock.textContent);
    var fromTab = "";                          // the address read from the tab, to tell it from what was typed

    function relabel() {
      label.textContent = fromTab && input.value === fromTab ? TEXT.labelTab : TEXT.labelLink;
    }

    function show(link, isTab) {
      input.value = link;
      fromTab = isTab ? link : "";
      relabel();
      // checker.js listens for "input". Said to be a paste, so that it answers at once.
      input.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertFromPaste" }));
    }

    function settled() { root.classList.remove("waiting"); }

    input.addEventListener("input", relabel);
    if (clearButton) clearButton.addEventListener("click", relabel);

    // How the model did on the links we collected ourselves: the numbers are in tested.js.
    var tested = window.PHISH_TESTED;
    if (testedBox && tested) {
      testedBox.textContent = fillIn(TEXT.tested, {
        urls: grouped(tested.urls),
        caught: points(tested.caught) + "%",
        caughtRange: points(tested.caughtGiveOrTake),
        flagged: points(tested.flagged) + "%",
        flaggedRange: points(tested.flaggedGiveOrTake),
      });
    }

    // The other language: remember the choice, and take along a link that was typed.
    if (otherLanguage) {
      otherLanguage.addEventListener("click", function (event) {
        event.preventDefault();
        var typed = input.value !== fromTab ? input.value : "";
        remember(otherLanguage.getAttribute("lang"));
        window.location.replace(otherLanguage.getAttribute("href") + writeHash(asked.inWindow, typed));
      });
    }

    // A window of its own closes with Escape, as the popup does.
    if (asked.inWindow) {
      document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && !event.defaultPrevented) window.close();
      });
    }

    var extension = window.chrome && window.chrome.runtime && window.chrome.runtime.id ? window.chrome : null;

    // The right-click menu speaks the language of the popup.
    if (extension && extension.contextMenus) {
      extension.contextMenus.update(MENU_ID, { title: TEXT.menu }, function () { void extension.runtime.lastError; });
    }

    // Where the link comes from.
    if (asked.link) {
      show(asked.link, false);
      settled();
    } else if (extension && extension.tabs && !asked.inWindow) {
      extension.tabs.query({ active: true, currentWindow: true }, function (tabs) {
        var failed = extension.runtime.lastError;
        var address = !failed && tabs && tabs[0] && tabs[0].url;
        if (address && /^https?:\/\//i.test(address) && !input.value) {
          show(address, true);
        } else if (!input.value) {
          input.focus();                       // a new tab, a settings page: nothing to check until a link is typed
        }
        settled();
      });
    } else {
      settled();
      input.focus();
    }
  });
})();
