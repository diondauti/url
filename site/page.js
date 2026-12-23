// The parts of the website around the link checker. checker.js answers for the link in the field
// and tells the page with an event. This script shows that answer in three more places, draws the
// figure with the alarm level, and lets the charts draw themselves when they scroll into view:
//
//   the field stays at the top of the window, and when the full answer is out of sight the field
//     carries the estimate in short
//   a "Check ..." button further down the page gets the answer written next to it
//   the figure with the alarm level marks where the link in the field scored
//
// Like the checker, this script requests nothing and sends nothing. The figure is drawn from
// scores.js, a file of this folder that src/export_site.py writes. The words shown to the reader
// come from the page itself (the #page-text block), so the same script serves both languages.
// The pages load it before checker.js, so that it also hears the answer for the link a page starts with.

(function () {
  "use strict";

  var wordsBlock = document.getElementById("page-text");
  if (!wordsBlock) return;
  var TEXT = JSON.parse(wordsBlock.textContent);

  var calm = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  function still() { return Boolean(calm && calm.matches); }

  // ---------- small helpers ----------

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  // A decoration that readers of the text do not need.
  function mark() {
    var node = el("i");
    node.setAttribute("aria-hidden", "true");
    return node;
  }

  function each(list, work) { Array.prototype.forEach.call(list, work); }

  // "{n} of {all}" with { n: 2, all: 5 } -> "2 of 5"
  function fillIn(pattern, values) {
    return pattern.replace(/\{(\w+)\}/g, function (whole, name) { return values[name]; });
  }

  function grouped(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ","); }

  function sum(numbers) { return numbers.reduce(function (total, n) { return total + n; }, 0); }

  function share(n, all) { return (all ? n / all * 100 : 0).toFixed(1) + "%"; }

  // ---------- the answer in short, in the field ----------

  var last = null;             // what the checker said last: the detail of its "checker:answer" event
  var form = document.querySelector("main > .ask");
  var chip = document.querySelector("[data-chip]");
  var barStart = document.querySelector("[data-bar-start]");
  var scaleAxis = document.querySelector(".scale-axis");
  var scaleInView = true;

  // The short answer is shown whenever the scale is not on the screen: further down the page, and
  // on a small screen also at the top, where the scale lies below what the window shows.
  function showChip() {
    if (!chip) return;
    var answered = Boolean(last && last.ok);
    chip.hidden = !answered || scaleInView;
    if (!answered) return;
    chip.classList.toggle("flag", last.flagged);
    chip.querySelector("[data-chip-value]").textContent = last.value;
    chip.querySelector("[data-chip-words]").textContent = last.short;
  }

  if (form && chip && barStart && scaleAxis && window.IntersectionObserver) {
    // the field has left its place and lies along the top of the window
    new window.IntersectionObserver(function (entries) {
      var entry = entries[entries.length - 1];
      form.classList.toggle("stuck", !entry.isIntersecting && entry.boundingClientRect.top < 0);
    }).observe(barStart);
    // the scale counts as out of sight when it is under the field
    new window.IntersectionObserver(function (entries) {
      scaleInView = entries[entries.length - 1].isIntersecting;
      showChip();
    }, { rootMargin: "-" + Math.round(form.offsetHeight || 76) + "px 0px 0px 0px" }).observe(scaleAxis);
    chip.addEventListener("click", function () {
      var title = document.getElementById("estimate-title");
      if (title) title.scrollIntoView({ block: "start" });
    });
  }

  // ---------- an answer next to the button that asked for it ----------

  // The buttons under the field need no such answer: the full one is right below them.
  var asked = null;
  each(document.querySelectorAll("button[data-url]"), function (button) {
    if (button.closest(".check")) return;
    button.addEventListener("click", function () { asked = button; });      // the checker answers right after this
  });

  function showInline() {
    var button = asked;
    asked = null;
    if (!button || !last || !last.ok) return;
    var next = button.nextElementSibling;
    var box = next && next.classList.contains("inline-answer") ? next : null;
    if (!box) {
      box = el("span");
      button.parentNode.insertBefore(box, button.nextSibling);
    }
    box.className = "inline-answer " + (last.flagged ? "flag" : "pass");
    box.textContent = "";
    box.appendChild(mark());
    box.appendChild(document.createTextNode(fillIn(TEXT.inline, { host: last.host, value: last.value, short: last.short })));
    if (!still() && box.animate) box.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 220, easing: "ease-out" });
  }

  // ---------- where the collected links land, and the alarm level ----------

  // One column for every step of the scale: the share of the legitimate links that scored there
  // upwards, the share of the phishing links downwards. The level is an ordinary slider that lies
  // over the figure without being seen, so it works with a mouse, a finger and the keyboard, and
  // a screen reader hears what each level would catch.
  function drawLevels(figure, scores) {
    var stage = figure.querySelector(".levels-stage");
    var plot = figure.querySelector("[data-levels-plot]");
    var slider = figure.querySelector("[data-level]");
    var levelBox = figure.querySelector("[data-level-value]");
    var reset = figure.querySelector("[data-level-reset]");
    var caughtBox = figure.querySelector("[data-caught]");
    var caughtOf = figure.querySelector("[data-caught-of]");
    var flaggedBox = figure.querySelector("[data-flagged]");
    var flaggedOf = figure.querySelector("[data-flagged-of]");
    var steps = scores.legitimate.length;
    var all = { legitimate: sum(scores.legitimate), phishing: sum(scores.phishing) };
    if (!steps || scores.phishing.length !== steps || !all.legitimate || !all.phishing) return null;
    var width = 100 / steps;                               // points of the scale in one step
    var home = Number(slider.getAttribute("value"));       // the level of the model

    // Both kinds are drawn on one scale: the tallest column of the two fills its half of the figure.
    var tallest = 0;
    for (var k = 0; k < steps; k++) {
      tallest = Math.max(tallest, scores.legitimate[k] / all.legitimate, scores.phishing[k] / all.phishing);
    }
    var bins = [];
    function column(className, name, count, total) {
      var bar = el("i", className);
      bar.style.setProperty(name, (count / total / tallest * 100).toFixed(2));
      bar.hidden = !count;
      return bar;
    }
    for (k = 0; k < steps; k++) {
      var bin = el("span", "bin");
      bin.style.setProperty("--b", String(k));
      bin.appendChild(column("up", "--u", scores.legitimate[k], all.legitimate));
      bin.appendChild(column("down", "--d", scores.phishing[k], all.phishing));
      plot.appendChild(bin);
      bins.push(bin);
    }
    var here = el("span", "levels-here");                  // where the link in the field scored
    var hereWords = el("span");
    here.appendChild(hereWords);
    here.hidden = true;
    var line = el("span", "levels-line");
    line.setAttribute("aria-hidden", "true");
    stage.insertBefore(here, slider);
    stage.insertBefore(line, slider);

    // A level flags every link of its own step and of the steps above it (see scores.js).
    function at(level) {
      var first = Math.round(level / width);
      return { first: first, caught: sum(scores.phishing.slice(first)), flagged: sum(scores.legitimate.slice(first)) };
    }

    function show() {
      var level = Number(slider.value);
      var now = at(level);
      stage.style.setProperty("--t", String(level));
      bins.forEach(function (bin, index) { bin.classList.toggle("on", index >= now.first); });
      levelBox.textContent = level + "%";
      caughtBox.textContent = share(now.caught, all.phishing);
      caughtOf.textContent = fillIn(TEXT.of, { n: grouped(now.caught), all: grouped(all.phishing) });
      flaggedBox.textContent = share(now.flagged, all.legitimate);
      flaggedOf.textContent = fillIn(TEXT.of, { n: grouped(now.flagged), all: grouped(all.legitimate) });
      reset.hidden = level === home;
      slider.setAttribute("aria-valuetext", fillIn(TEXT.level, {
        level: level, caught: caughtBox.textContent, flagged: flaggedBox.textContent,
      }));
    }

    // Back to the level of the model, through the levels in between.
    var gliding = 0;
    function glideHome() {
      window.cancelAnimationFrame(gliding);
      var from = Number(slider.value);
      if (still() || from === home) {
        slider.value = String(home);
        show();
        return;
      }
      var start = null;
      function step(now) {
        if (start === null) start = now;
        var t = Math.min(1, (now - start) / 340);
        var level = from + (home - from) * (1 - Math.pow(1 - t, 3));
        slider.value = String(t < 1 ? Math.round(level / width) * width : home);
        show();
        if (t < 1) gliding = window.requestAnimationFrame(step);
      }
      gliding = window.requestAnimationFrame(step);
    }

    slider.addEventListener("input", function () {
      window.cancelAnimationFrame(gliding);
      show();
    });
    reset.addEventListener("click", function () {
      slider.focus();                                      // the button is gone once the level is back
      glideHome();
    });
    // The slider itself cannot be seen, so the handle that is drawn shows where the keyboard is.
    function ring() {
      var byKeyboard = true;
      try { byKeyboard = slider.matches(":focus-visible"); } catch (error) { byKeyboard = true; }
      stage.classList.toggle("focused", byKeyboard);
    }
    slider.addEventListener("focus", ring);
    slider.addEventListener("keydown", ring);
    slider.addEventListener("blur", function () { stage.classList.remove("focused"); });

    // The same numbers as a table, for every ten points.
    var body = figure.querySelector("[data-levels-table]");
    for (var level = 10; level <= 90; level += 10) {
      var now = at(level);
      var row = el("tr", level === home ? "chosen" : "");
      var head = el("th", "", level + "%");
      head.setAttribute("scope", "row");
      row.appendChild(head);
      row.appendChild(el("td", "n", share(now.caught, all.phishing) + " (" + grouped(now.caught) + ")"));
      row.appendChild(el("td", "n", share(now.flagged, all.legitimate) + " (" + grouped(now.flagged) + ")"));
      body.appendChild(row);
    }

    show();
    figure.hidden = false;                                 // the page keeps the figure out of sight until it is drawn
    return function (answer) {
      here.hidden = !(answer && answer.ok);
      if (here.hidden) return;
      var x = answer.probability * 100;
      here.style.setProperty("--x", x.toFixed(2));
      here.classList.toggle("right", x > 50);              // the words go to the side that has room for them
      hereWords.textContent = fillIn(TEXT.here, { value: answer.value });
    };
  }

  var levels = document.querySelector("[data-levels]");
  var showHere = levels && window.PHISH_SCORES ? drawLevels(levels, window.PHISH_SCORES) : null;

  // ---------- the checker has answered ----------

  document.addEventListener("checker:answer", function (event) {
    last = event.detail;
    showChip();
    showInline();
    if (showHere) showHere(last);
  });

  // ---------- charts draw themselves when they come into view ----------

  // style.css holds the drawing. The page is only marked as "moving" once it is certain that every
  // chart will be told when it is seen, so a chart can never stay empty.
  if (window.IntersectionObserver && !still()) {
    var watcher = new window.IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("seen");
        watcher.unobserve(entry.target);
      });
    }, { rootMargin: "0px 0px -10% 0px", threshold: 0.15 });
    document.documentElement.classList.add("moving");
    each(document.querySelectorAll(".chart, .levels"), function (chart) { watcher.observe(chart); });
  }
})();
