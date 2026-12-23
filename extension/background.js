// The right-click menu of the extension: "Check this link without opening it".
//
// The address of the link that was clicked on is handed to the extension's own page as text, in the
// part of that page's address after the "#". The link itself is never requested, opened or resolved,
// and nothing is stored or sent anywhere. The page (popup.html) shows what the model says about it.

"use strict";

var MENU_ID = "check-link";
// The same words as "menu" in the popup-text block of popup.html and popup-sq.html. The popup sets the
// title again in the language that the reader chose there.
var MENU_TITLES = {
  en: "Check this link without opening it",
  sq: "Kontrollo këtë URL pa e hapur",
};

chrome.runtime.onInstalled.addListener(function () {
  var language = /^sq\b/i.test(self.navigator.language || "") ? "sq" : "en";
  chrome.contextMenus.removeAll(function () {
    chrome.contextMenus.create({ id: MENU_ID, title: MENU_TITLES[language], contexts: ["link"] });
  });
});

chrome.contextMenus.onClicked.addListener(function (info) {
  if (info.menuItemId !== MENU_ID || !info.linkUrl) return;
  chrome.windows.create({
    url: "popup.html#window&link=" + encodeURIComponent(info.linkUrl),      // a page of this extension, never the link
    type: "popup",
    width: 480,
    height: 660,                 // fits on a small laptop screen; the page scrolls
    focused: true,
  });
});
