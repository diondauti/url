// The motion of the website, and the parts of the answer that are drawn around the checker.
//
// checker.js does the work: it reads the field, scores the link with the model and fills in the
// estimate, the drawing and the measurements. This file only watches what checker.js has shown and
// draws it again: the radar, the line from the radar to the field, the ring with the estimate, the
// colour of the answer, the advice under it, and the sections that appear as the page is scrolled.
// It computes nothing that checker.js does not: the estimate in the ring is the same call to the same
// model (PhishFeatures.score), so the two can never disagree.
//
// Like checker.js it requests nothing, opens nothing and keeps nothing. The typed link is only ever
// shown as text. The extension does not load this file.

(function () {
  "use strict";

  var P = window.PhishFeatures;
  var MODEL = window.PHISH_MODEL;
  var root = document.documentElement;
  root.classList.add("js");

  var calm = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  function still() { return calm.matches; }

  // ---------- sections that appear as they scroll into view ----------

  var revealed = document.querySelectorAll(".reveal");
  if (!still() && "IntersectionObserver" in window) {
    var revealer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("in");
        countUp(entry.target);
        revealer.unobserve(entry.target);
      });
    }, { rootMargin: "0px 0px -12% 0px", threshold: 0.08 });
    revealed.forEach(function (section) { revealer.observe(section); });
  } else {
    revealed.forEach(function (section) { section.classList.add("in"); });
  }

  // A number in the page counts up to itself when its section appears. The number written in the
  // page is the real one; the count only starts from zero and ends on that same text.
  function countUp(section) {
    section.querySelectorAll("[data-count]").forEach(function (box) {
      var final = box.textContent;
      var match = final.match(/^([^\d]*)([\d,]+(?:\.\d+)?)(.*)$/);
      if (!match) return;
      var target = Number(match[2].replace(/,/g, ""));
      var decimals = (match[2].split(".")[1] || "").length;
      var grouped = match[2].indexOf(",") !== -1;
      var start = null;
      function step(now) {
        if (start === null) start = now;
        var t = Math.min(1, (now - start) / 1100);
        var eased = 1 - Math.pow(1 - t, 3);
        var value = (target * eased).toFixed(decimals);
        if (grouped) value = value.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
        box.textContent = t < 1 ? match[1] + value + match[3] : final;
        if (t < 1) window.requestAnimationFrame(step);
      }
      window.requestAnimationFrame(step);
    });
  }

  // ---------- the section the reader is in, marked in the navigation ----------

  // The link of the last section whose top has passed the upper third of the window. "#top" is the
  // checker at the top of the page.
  var navLinks = Array.prototype.slice.call(document.querySelectorAll(".top nav a[href^='#']"));
  var marked = navLinks.map(function (link) {
    var id = link.getAttribute("href").slice(1);
    return { link: link, section: id === "top" ? document.querySelector(".check") : document.getElementById(id) };
  }).filter(function (entry) { return entry.section; });
  var spying = 0;
  function markSection() {
    spying = 0;
    var line = window.innerHeight / 3;
    var current = marked[0];
    marked.forEach(function (entry) { if (entry.section.getBoundingClientRect().top <= line) current = entry; });
    marked.forEach(function (entry) {
      if (entry === current) entry.link.setAttribute("aria-current", "true");
      else entry.link.removeAttribute("aria-current");
    });
  }
  if (marked.length) {
    window.addEventListener("scroll", function () { if (!spying) spying = window.requestAnimationFrame(markSection); }, { passive: true });
    window.addEventListener("resize", markSection);
    markSection();
  }

  // ---------- the answer ----------

  var form = document.querySelector(".ask");
  var input = document.getElementById("link");
  var result = document.querySelector(".result");
  var check = document.querySelector(".check");
  var ring = document.querySelector("[data-ring]");
  if (!P || !MODEL || !form || !input || !result || !ring) return;

  var ringFill = ring.querySelector(".ring-fill");
  var ringValue = ring.querySelector("[data-ring-value]");
  var ringWord = ring.querySelector("[data-ring-word]");
  var valueBox = result.querySelector("[data-value]");
  var endingNote = result.querySelector("[data-ending-note]");
  var circuit = document.querySelector(".circuit");

  function weight(name) {
    var found = MODEL.main.features.filter(function (feature) { return feature.name === name; })[0];
    return found ? found.weight : 0;
  }
  function signed(number) { return (number < 0 ? "\u2212" : "+") + Math.abs(number).toFixed(2); }

  // The estimate as a whole number. The answer itself (flag or not) is decided on the exact estimate,
  // so a link just under 50% is never shown as 50%.
  function rounded(probability) {
    var value = probability * 100;
    if (value < 1) return "<1%";
    if (value > 99) return ">99%";
    if (probability < P.threshold && Math.round(value) >= 50) return (Math.floor(value * 10) / 10).toFixed(1) + "%";
    return Math.round(value) + "%";
  }

  // What checker.js has just shown: the link, its measurements and the estimate of the model.
  function currentAnswer() {
    var checked = P.checkUrl(input.value);
    if (checked.problem) return null;
    var features = P.extractFeatures(checked.url).features;
    return { url: checked.url, features: features, probability: P.score("main", features).probability };
  }

  var shownProbability = 0;
  var tween = 0;

  function drawRing(probability) {
    ringFill.style.strokeDashoffset = String(100 - probability * 100);
    ringValue.textContent = rounded(probability);
  }

  // The ring moves from what it shows now to the new estimate. fromZero: it fills from empty, after "Check link".
  function moveRing(target, fromZero) {
    if (!fromZero && target === shownProbability) return;      // the same estimate again: let a running fill finish
    window.cancelAnimationFrame(tween);
    var from = fromZero ? 0 : shownProbability;
    shownProbability = target;
    if (still()) { drawRing(target); return; }
    var start = null;
    var duration = fromZero ? 900 : 420;
    function step(now) {
      if (start === null) start = now;
      var t = Math.min(1, (now - start) / duration);
      var eased = 1 - Math.pow(1 - t, 3);
      drawRing(from + (target - from) * eased);
      if (t < 1) tween = window.requestAnimationFrame(step);
      else drawRing(target);
    }
    tween = window.requestAnimationFrame(step);
  }

  // A newer ending gets neither of the two strongest pushes towards legitimate. The list of
  // measurements shows such a measurement as "no push", so it is said here in words, with the two weights.
  function showEnding(answer) {
    if (!endingNote) return;
    var f = answer.features;
    var suffix = P.segments(answer.url).filter(function (segment) { return segment.kind === "suffix"; })
      .map(function (segment) { return segment.text; }).join("");
    endingNote.hidden = Boolean(f.host_is_ip || f.tld_is_legacy || f.tld_is_country || !suffix);
    if (endingNote.hidden) return;
    endingNote.textContent = endingNote.getAttribute("data-template")
      .replace("{suffix}", suffix)
      .replace("{legacy}", signed(weight("tld_is_legacy")))
      .replace("{country}", signed(weight("tld_is_country")));
  }

  var fillFromZero = true;          // the first answer of the page, and every answer after "Check link"

  function update() {
    var answer = currentAnswer();
    if (!answer) return;
    var flagged = answer.probability >= P.threshold;
    result.classList.toggle("is-flag", flagged);
    result.classList.toggle("is-pass", !flagged);
    check.classList.toggle("is-flag", flagged);
    check.classList.toggle("is-pass", !flagged);
    ringWord.textContent = ring.getAttribute(flagged ? "data-flag" : "data-pass");
    moveRing(answer.probability, fillFromZero);
    fillFromZero = false;
    showEnding(answer);
  }

  // checker.js writes the estimate into [data-value]: that is the moment to draw it again.
  new MutationObserver(update).observe(valueBox, { childList: true, characterData: true, subtree: true });

  // ---------- the signature: the radar scans, a pulse runs down the line, the ring fills ----------

  var scanning = 0;
  function scan() {
    fillFromZero = true;
    if (still()) return;
    check.classList.remove("scanning");
    if (circuit) circuit.classList.remove("pulse");
    void check.offsetWidth;                      // starts the animations again if they are still running
    check.classList.add("scanning");
    if (circuit) circuit.classList.add("pulse");
    clearTimeout(scanning);
    scanning = setTimeout(function () {
      check.classList.remove("scanning");
      if (circuit) circuit.classList.remove("pulse");
    }, 1400);
  }

  // These listeners run after the ones of checker.js, which was loaded first: the estimate is already
  // there, and update() has already been called by the observer. scan() only makes the ring fill again.
  form.addEventListener("submit", function () { scan(); update(); });
  document.querySelectorAll("button[data-url]").forEach(function (button) {
    button.addEventListener("click", function () { scan(); update(); });
  });

  scan();
  update();
})();
