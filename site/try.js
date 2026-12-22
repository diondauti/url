// The "Try a link" box. Reads what is typed, computes the features (features.js) and shows what the
// two models (model.js) say. Everything happens on this page: no request is made and the link is
// never opened. All words shown to the reader come from the page itself (the #try-text block).

(function () {
  "use strict";

  var tool = document.querySelector(".try-tool");
  var words = document.getElementById("try-text");
  if (!tool || !words || !window.PhishFeatures) return;

  var P = window.PhishFeatures;
  var TEXT = JSON.parse(words.textContent);
  var input = tool.querySelector("#try-url");
  var result = tool.querySelector(".try-result");
  var hint = tool.querySelector(".try-hint");
  var TYPED_SCHEME = /^[a-z][a-z0-9+.\-]*:\/\//i;
  var SHOWN_PUSHES = 6;
  var WAYS = [
    function (host) { return "https://www." + host; },
    function (host) { return "http://www." + host; },
    function (host) { return "https://" + host; },
    function (host) { return "https://www." + host + "/about/contact.html"; },
  ];

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function percent(probability) {
    var value = probability * 100;
    if (value < 0.1) return "<0.1%";
    if (value > 99.9) return ">99.9%";
    return value.toFixed(1) + "%";
  }

  // "phishing" or "legitimate", with a small square in the colour of that class.
  function verdict(node, probability) {
    var flagged = probability >= P.threshold;
    node.textContent = "";
    node.className = "verdict " + (flagged ? "c-phish" : "c-legit");
    node.appendChild(el("i"));
    node.appendChild(document.createTextNode(flagged ? TEXT.phishing : TEXT.legitimate));
  }

  function shownValue(push) {
    if (push.flag) return push.value ? TEXT.yes : TEXT.no;
    return Number.isInteger(push.value) ? String(push.value) : push.value.toFixed(2);
  }

  function showAnatomy(pieces, typedScheme) {
    Object.keys(pieces).forEach(function (name) {
      var piece = tool.querySelector('[data-piece="' + name + '"]');
      piece.textContent = pieces[name];
      piece.parentNode.hidden = !pieces[name];
    });
    tool.querySelector("[data-scheme-name]").textContent = typedScheme ? TEXT.scheme : TEXT.schemeAdded;
  }

  function showScores(scores) {
    Object.keys(scores).forEach(function (name) {
      var probability = scores[name].probability;
      tool.querySelector('[data-bar="' + name + '"]').style.setProperty("--v", (probability * 100).toFixed(1));
      tool.querySelector('[data-value="' + name + '"]').textContent = percent(probability);
      verdict(tool.querySelector('[data-verdict="' + name + '"]'), probability);
    });
  }

  // The features that moved the main model's score the most, as bars to the left or to the right.
  function showPushes(pushes) {
    var list = tool.querySelector("[data-pushes]");
    var top = pushes.slice().sort(function (a, b) { return Math.abs(b.push) - Math.abs(a.push); }).slice(0, SHOWN_PUSHES);
    var scale = Math.max(4, Math.abs(top[0].push));
    list.textContent = "";
    top.forEach(function (push) {
      var row = el("li", push.push >= 0 ? "up" : "down");
      row.appendChild(el("span", "label", TEXT.features[push.name]));
      row.appendChild(el("span", "value", shownValue(push)));
      var track = el("span", "track");
      var fill = el("span", "fill");
      fill.style.setProperty("--v", (Math.abs(push.push) / scale * 100).toFixed(1));
      track.appendChild(fill);
      row.appendChild(track);
      list.appendChild(row);
    });
  }

  // The same host written four ways, scored by both models.
  function showWays(host) {
    var body = tool.querySelector("[data-ways]");
    body.textContent = "";
    WAYS.forEach(function (write) {
      var url = write(host);
      var features = P.extractFeatures(url).features;
      var row = el("tr");
      row.appendChild(el("td", "mono", url));
      ["main", "all"].forEach(function (name) {
        var probability = P.score(name, features).probability;
        var cell = el("td", "n", percent(probability) + " ");
        var word = el("span");
        verdict(word, probability);
        cell.appendChild(word);
        row.appendChild(cell);
      });
      body.appendChild(row);
    });
  }

  function update() {
    var typed = input.value;
    var read = P.extractFeatures(typed);
    var hasHost = Boolean(read.pieces.host);
    result.hidden = !hasHost;
    hint.hidden = hasHost;
    if (!hasHost) return;
    var main = P.score("main", read.features);
    showAnatomy(read.pieces, TYPED_SCHEME.test(typed.trim().replace(/^hxxp/i, "http")));
    showScores({ main: main, all: P.score("all", read.features) });
    showPushes(main.pushes);
    showWays(read.pieces.host);
  }

  var waiting = null;
  input.addEventListener("input", function () {
    clearTimeout(waiting);
    waiting = setTimeout(update, 120);
  });
  tool.querySelectorAll("[data-url]").forEach(function (button) {
    button.addEventListener("click", function () {
      input.value = button.getAttribute("data-url");
      update();
      input.focus();
    });
  });

  tool.hidden = false;
  update();
})();
