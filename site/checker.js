// The link checker at the top of the page. It reads what is typed, checks that it is a web link,
// measures it (features.js) and shows what the model (model.js) says: the estimate on a scale, the
// link drawn with its parts, and what moved the estimate. Everything happens on this page: nothing
// is requested, nothing is sent, and the typed link is only ever shown as text, never as a link.
// All words shown to the reader come from the page itself (the #checker-text block), so the same
// script serves both languages, and the browser extension, which is this checker in a popup.
//
// What can be done with the answer:
//   point at a measurement (or move to it with Tab)   the letters it counted are marked in the link
//   click it                                          the marks stay while the link changes
//   "change one thing" (website only)                 the link is rewritten, and the page shows what
//                                                     that did next to how the link scored before
// After every answer the page is told, with an event named "checker:answer" on the document, so
// that other parts of the page (page.js) can follow the link without reading it a second time.

(function () {
  "use strict";

  var P = window.PhishFeatures;
  var wordsBlock = document.getElementById("checker-text");
  var form = document.querySelector(".ask");
  var result = document.querySelector(".result");
  if (!P || !wordsBlock || !form || !result) return;

  var TEXT = JSON.parse(wordsBlock.textContent);
  var input = form.querySelector("#link");
  var clearButton = form.querySelector(".clear");
  var note = document.querySelector(".problem");
  var scale = result.querySelector(".scale");
  var scaleAxis = result.querySelector(".scale-axis");
  var valueBox = result.querySelector("[data-value]");
  var verdictBox = result.querySelector("[data-verdict]");
  var announceBox = result.querySelector("[data-announce]");
  var plate = result.querySelector(".plate");
  var drawing = result.querySelector("[data-drawing]");
  var partList = result.querySelector("[data-parts]");
  var litNote = result.querySelector("[data-lit-note]");
  var echo = result.querySelector("[data-echo]");      // the host name once more, next to the measurements (website only)
  var pushList = result.querySelector("[data-pushes]");
  var moreButton = result.querySelector("[data-more]");
  var bandBox = result.querySelector("[data-band]");
  var waysBox = document.querySelector("[data-ways-box]");
  var beforeBox = document.querySelector("[data-before-box]");
  var lab = document.querySelector("[data-lab]");

  var TYPED_SCHEME = /^[a-z][a-z0-9+.\-]*:\/\//i;
  var HOST_KINDS = ["subdomain", "domain", "suffix", "ip"];   // what "host name, N characters" spans
  var SHOWN_PUSHES = 6;
  var DRAWN_REST = 30;      // characters of the path that the drawing shows
  var LISTED_REST = 60;     // and that the list shows
  var WIDE = 560;           // the plate is at least this wide, in pixels, when the link is drawn on one line
  var LABEL_GAP = 10;       // pixels between two labels on the same row
  // The drawing is sized with the cqi unit. A browser from before 2023 does not know it and gets the list.
  var CAN_DRAW = Boolean(window.CSS && window.CSS.supports && window.CSS.supports("width", "1cqi"));
  var WAYS = [
    function (host) { return "https://www." + host; },
    function (host) { return "http://www." + host; },
    function (host) { return "https://" + host; },
    function (host) { return "https://www." + host + "/about/contact.html"; },
  ];
  // The reading (see below), in thousandths of a second at full length. style.css has the same two numbers.
  var ESTIMATE_AFTER = 950;
  var ESTIMATE_TAKES = 650;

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

  // "{n} subdomains" with { n: 2 } -> "2 subdomains"
  function fillIn(pattern, values) {
    return pattern.replace(/\{(\w+)\}/g, function (whole, name) { return values[name]; });
  }

  // forms: [the words for one, the words for any other number]
  function counted(forms, n) { return fillIn(n === 1 ? forms[0] : forms[1], { n: n }); }

  function grouped(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ","); }

  function percent(probability) {
    var value = probability * 100;
    if (value < 0.1) return "<0.1%";
    if (value > 99.9) return ">99.9%";
    return value.toFixed(1) + "%";
  }

  function shorten(text, most) {
    var all = Array.from(text);
    return all.length > most ? all.slice(0, most - 1).join("") + "\u2026" : text;
  }

  // ---------- the reading ----------

  // When a whole link arrives at once (pasted, chosen from the examples, or the one the page starts
  // with), the answer is played as a short sequence: the letters of the link, the host name being
  // read, the parts and their labels, and then the estimate moving to its place. style.css holds
  // the sequence. This only starts it and says how fast it goes: --k is 1 for the first link of a
  // page and shorter after that. Nothing is played while someone types: every letter changes the
  // answer at once. Nothing is played either for a reader who asked for less motion.
  var readings = 0;
  var readingEnds = null;

  function stopReading() {
    clearTimeout(readingEnds);
    result.classList.remove("reading", "first");
  }

  // Returns the speed of the sequence, 0 when none is played.
  function startReading() {
    stopReading();
    if (still()) return 0;
    void result.offsetWidth;                            // so that the sequence starts again if it was still running
    readings += 1;
    result.style.setProperty("--k", readings === 1 ? "1" : "0.4");
    result.classList.add("reading");
    if (readings === 1) result.classList.add("first");
    var k = parseFloat(window.getComputedStyle(result).getPropertyValue("--k")) || 1;      // a page may set its own speed
    readingEnds = setTimeout(stopReading, 2400 * k + 300);
    return k;
  }

  // ---------- the estimate ----------

  var announcing = null;
  var displayed = null;        // the estimate that the number shows at this moment
  var counting = 0;
  var countingSoon = null;

  // The number runs from what it shows to the new estimate while its mark slides along the scale.
  function count(to, wait, takes) {
    window.cancelAnimationFrame(counting);
    clearTimeout(countingSoon);
    var from = displayed === null ? P.threshold : displayed;       // the first number of a page starts in the middle of the scale
    if (!takes || from === to) {
      displayed = to;
      valueBox.textContent = percent(to);
      return;
    }
    displayed = from;
    valueBox.textContent = percent(from);
    countingSoon = setTimeout(function () {
      var start = null;
      function step(now) {
        if (start === null) start = now;
        var t = Math.min(1, (now - start) / takes);
        displayed = t < 1 ? from + (to - from) * (1 - Math.pow(1 - t, 3)) : to;
        valueBox.textContent = percent(displayed);
        if (t < 1) counting = window.requestAnimationFrame(step);
      }
      counting = window.requestAnimationFrame(step);
    }, wait);
  }

  // k: the speed of the reading that is being played, 0 when the answer simply changes.
  function showEstimate(probability, k) {
    var flagged = probability >= P.threshold;
    var sentence = flagged ? TEXT.verdict.flag : TEXT.verdict.pass;
    scale.style.setProperty("--p", (probability * 100).toFixed(2));
    result.setAttribute("data-answer", flagged ? "flag" : "pass");       // style.css shows the advice that fits
    count(probability, ESTIMATE_AFTER * k, ESTIMATE_TAKES * k);
    verdictBox.textContent = "";
    verdictBox.className = "verdict " + (flagged ? "flag" : "pass");
    verdictBox.appendChild(mark());
    verdictBox.appendChild(el("span", "", sentence));
    // Screen readers hear the result once the typing has stopped, not at every letter.
    clearTimeout(announcing);
    announcing = setTimeout(function () {
      announceBox.textContent = fillIn(TEXT.announce, { value: percent(probability), verdict: sentence });
    }, 900);
    return sentence;
  }

  // How often the test links with a score like this one really were phishing.
  function showBand(probability) {
    var band = null;
    P.scoreBands.forEach(function (candidate) {
      if (probability >= candidate.from && (probability < candidate.to || candidate.to === 1)) band = candidate;
    });
    bandBox.hidden = !band || band.phishingShare === null;
    if (bandBox.hidden) return;
    bandBox.textContent = fillIn(TEXT.band, {
      urls: grouped(band.urls),
      from: Math.round(band.from * 100),
      to: Math.round(band.to * 100),
      share: (band.phishingShare * 100).toFixed(1) + "%",
    });
  }

  // ---------- the link, drawn with its parts ----------

  // The model reads the host name. A port is read only by a model that has the has_port feature.
  function isRead(kind) { return HOST_KINDS.indexOf(kind) !== -1 || (kind === "port" && P.readsPort); }

  // The short label under a part of the drawing. Some parts have none.
  function drawnLabel(segment, features, schemeTyped) {
    var kind = segment.kind;
    if (kind === "scheme") return schemeTyped ? TEXT.labels.scheme : TEXT.labels.schemeAdded;
    if (kind === "subdomain") return counted(TEXT.labels.subdomain, features.n_subdomains);
    if (kind === "rest") return segment.text === "/" ? "" : TEXT.labels.rest;      // a lone "/" is not a path
    return TEXT.labels[kind] || "";
  }

  // The longer label of the same part in the list.
  function listedLabel(segment, features, schemeTyped) {
    var kind = segment.kind;
    if (kind === "scheme") return schemeTyped ? TEXT.parts.scheme : TEXT.parts.schemeAdded;
    if (kind === "subdomain") return counted(TEXT.parts.subdomain, features.n_subdomains);
    if (kind === "rest" && segment.text === "/") return TEXT.parts.slash;
    return TEXT.parts[kind] || "";
  }

  // For every character of the host name, what was counted there (P.hostMarks), as class names.
  // style.css marks the letters of the measurement that the reader points at.
  function hostClasses(marks) {
    var classes = [];
    for (var at = 0; at < marks.length; at++) classes.push(["in-host"]);
    function single(places, name) { places.forEach(function (place) { classes[place].push(name); }); }
    function span(pair, name) { if (pair) for (var i = pair[0]; i < pair[1]; i++) classes[i].push(name); }
    single(marks.digits, "m-digit");
    single(marks.hyphens, "m-hyphen");
    marks.words.forEach(function (pair) { span(pair, "m-word"); });
    marks.punycode.forEach(function (pair) { span(pair, "m-puny"); });
    marks.subdomains.forEach(function (pair) { span(pair, "m-sub"); });
    span(marks.longest, "m-long");
    span(marks.domain, "m-name");
    span(marks.suffix, "m-ending");
    span(marks.lastLabel, "m-last");
    return classes;
  }

  // The characters of one part of the link, each in an element of its own. place counts them along
  // the link (i) and along the host name (j), which is also the order in which the reading shows them.
  function letters(target, text, inHost, classes, place) {
    Array.from(text).forEach(function (character) {
      var letter = el("span", "ch", character);
      letter.style.setProperty("--i", String(place.i++));
      if (inHost) {
        letter.className = "ch " + (classes[place.j] || ["in-host"]).join(" ");
        letter.style.setProperty("--j", String(place.j++));
      }
      target.appendChild(letter);
    });
    return target;
  }

  function showDrawing(url, segments, features, schemeTyped) {
    drawing.textContent = "";
    partList.textContent = "";
    var classes = hostClasses(P.hostMarks(url));
    var drawn = { i: 0, j: 0 }, listed = { i: 0, j: 0 };
    var hostParts = null;
    var hostListed = false;

    function closeHostInList() {
      if (hostListed) partList.appendChild(el("li", "host-sum", counted(TEXT.parts.host, features.host_length)));
      hostListed = false;
    }

    segments.forEach(function (segment) {
      var kind = segment.kind;
      var inHost = HOST_KINDS.indexOf(kind) !== -1;
      var text = segment.text;
      if (kind === "rest") text = shorten(text, DRAWN_REST);
      if (kind === "userinfo") text = shorten(text.slice(0, -1), DRAWN_REST - 1) + "@";

      // the drawing
      var part = el("span", "seg k-" + kind + (isRead(kind) ? " read" : " unread"));
      part.appendChild(letters(el("span", "seg-text"), text, inHost, classes, drawn));
      part.appendChild(el("span", "seg-bracket"));
      var label = drawnLabel(segment, features, schemeTyped);
      if (label) part.appendChild(el("span", "seg-label", label));
      if (inHost) {
        if (!hostParts) {
          var host = el("span", "host");
          var dimension = el("span", "host-dim");
          dimension.appendChild(el("span", "host-dim-label", counted(TEXT.labels.host, features.host_length)));
          host.appendChild(dimension);
          hostParts = el("span", "host-parts");
          host.appendChild(hostParts);
          drawing.appendChild(host);
        }
        hostParts.appendChild(part);
      } else {
        drawing.appendChild(part);
      }

      // the list
      if (!inHost) closeHostInList();
      var row = el("li", (isRead(kind) ? "read" : "unread") + (inHost ? " in-host" : ""));
      row.appendChild(letters(el("span", "part-text"), kind === "rest" ? shorten(segment.text, LISTED_REST) : segment.text, inHost, classes, listed));
      row.appendChild(el("span", "part-what", listedLabel(segment, features, schemeTyped)));
      partList.appendChild(row);
      hostListed = hostListed || inHost;
    });
    closeHostInList();

    // The host name again in small, where the measurements are: what one of them counted is marked
    // there too, for a reader who has scrolled past the drawing.
    if (echo) {
      echo.textContent = "";
      var echoed = { i: 0, j: 0 };
      segments.forEach(function (segment) {
        if (HOST_KINDS.indexOf(segment.kind) !== -1) letters(echo, segment.text, true, classes, echoed);
      });
    }

    // how many characters the link and its host name have: for the size of the drawing, and for the reading
    plate.style.setProperty("--n", String(drawn.i));
    plate.style.setProperty("--h", String(Math.max(1, drawn.j)));
    layout();
  }

  // Decide whether the link fits on one line, and keep the labels under it from running into each other.
  function layout() {
    var box = drawing.parentNode;
    var width = box.clientWidth;
    if (!width || !drawing.firstChild) return;
    var style = window.getComputedStyle(drawing);
    var smallest = parseFloat(style.getPropertyValue("--min")) || 17;
    var advance = parseFloat(style.getPropertyValue("--advance")) || 0.56;
    var characters = Number(plate.style.getPropertyValue("--n")) || 1;

    var stacked = !CAN_DRAW || width < WIDE || width / (characters * advance) < smallest;
    plate.classList.toggle("stacked", stacked);
    if (stacked) return;
    if (drawing.scrollWidth > width + 1) {         // characters that the mono font does not hold are wider
      plate.classList.add("stacked");
      return;
    }

    var labels = Array.prototype.slice.call(drawing.querySelectorAll(".seg-label"));
    var dimension = drawing.querySelector(".host-dim-label");
    labels.concat(dimension ? [dimension] : []).forEach(function (label) {
      label.style.removeProperty("--row");
      label.style.removeProperty("--shift");
    });

    // read every position first, then move what has to move
    var bounds = box.getBoundingClientRect();
    var places = labels.map(function (label) { return label.getBoundingClientRect(); });
    var dimensionPlace = dimension ? dimension.getBoundingClientRect() : null;
    function intoThePlate(place) {
      return Math.max(0, bounds.left - place.left) - Math.max(0, place.right - bounds.right);
    }

    var rowEnds = [];          // where the last label of each row ends
    var rows = 0;
    places.forEach(function (place, i) {
      var shift = intoThePlate(place);
      var row = 0;
      while (rowEnds[row] !== undefined && place.left + shift < rowEnds[row] + LABEL_GAP) row += 1;
      rowEnds[row] = place.right + shift;
      if (shift) labels[i].style.setProperty("--shift", shift.toFixed(1) + "px");
      if (row) labels[i].style.setProperty("--row", String(row));
      rows = Math.max(rows, row);
    });
    drawing.style.setProperty("--rows", String(rows));
    if (dimensionPlace && intoThePlate(dimensionPlace)) {
      dimension.style.setProperty("--shift", intoThePlate(dimensionPlace).toFixed(1) + "px");
    }
  }

  // ---------- what moved the estimate ----------

  var showAll = false;         // all measurements, or the strongest ones only
  var answer = null;           // what the page shows now: { url, features, probability, pushes }
  var rows = {};               // one row for each measurement, by its name, made once and then kept
  var pinned = null;           // the measurement that a click holds
  var pointed = null;          // the one under the pointer or with the keyboard focus

  function shownValue(push, value) {
    if (value === undefined) value = push.value;
    if (push.flag) return value ? TEXT.yes : TEXT.no;
    return Number.isInteger(value) ? String(value) : value.toFixed(2);
  }

  function directionOf(push) { return push.push > 0.005 ? "up" : push.push < -0.005 ? "down" : "flat"; }

  function pushWords(direction) {
    return direction === "up" ? TEXT.push.phishing : direction === "down" ? TEXT.push.legitimate : TEXT.push.none;
  }

  // Mark, on the letters of the link, what the chosen measurement counted, and say it in a line under the link.
  function showLit() {
    var name = pointed || pinned;
    var push = null;
    if (name && answer) answer.pushes.forEach(function (candidate) { if (candidate.name === name) push = candidate; });
    Object.keys(rows).forEach(function (other) {
      rows[other].row.classList.toggle("lit", other === name);
      rows[other].button.setAttribute("aria-pressed", String(other === pinned));
    });
    if (!push) {
      result.removeAttribute("data-lit");
      result.removeAttribute("data-lit-dir");
      litNote.hidden = true;
      return;
    }
    var direction = directionOf(push);
    result.setAttribute("data-lit", name);
    result.setAttribute("data-lit-dir", direction);
    litNote.textContent = fillIn(TEXT.lit, { name: TEXT.features[name], value: shownValue(push), push: pushWords(direction) });
    litNote.hidden = false;
  }

  function rowFor(name) {
    if (rows[name]) return rows[name];
    var row = el("li");
    var button = el("button", "push-name", TEXT.features[name]);
    button.type = "button";
    button.setAttribute("aria-pressed", "false");
    var was = el("s", "push-was");
    var value = el("span", "push-now");
    var values = el("span", "push-value");
    values.appendChild(was);
    values.appendChild(value);
    var track = el("span", "push-track");
    track.setAttribute("aria-hidden", "true");
    var bar = el("span", "push-fill");
    track.appendChild(bar);
    var words = el("span", "sr-only");
    row.appendChild(button);
    row.appendChild(values);
    row.appendChild(track);
    row.appendChild(words);

    row.addEventListener("pointerenter", function (event) {
      if (event.pointerType === "touch") return;       // a finger has no "pointing at": it taps, and the tap holds the mark
      pointed = name;
      showLit();
    });
    row.addEventListener("pointerleave", function () {
      if (pointed === name) pointed = null;
      showLit();
    });
    button.addEventListener("focus", function () { pointed = name; showLit(); });
    button.addEventListener("blur", function () { if (pointed === name) pointed = null; showLit(); });
    row.addEventListener("click", function () {
      pinned = pinned === name ? null : name;
      showLit();
    });

    rows[name] = { row: row, button: button, was: was, value: value, bar: bar, words: words, made: true };
    return rows[name];
  }

  // One row for each measurement: its name, its value, and a bar to the right (towards phishing)
  // or to the left (towards legitimate). The bars share one scale, so they can be compared.
  // glide: the rows move to their new places instead of jumping there.
  function showPushes(glide) {
    var sorted = answer.pushes.slice().sort(function (a, b) { return Math.abs(b.push) - Math.abs(a.push); });
    var longest = Math.max(4, Math.abs(sorted[0].push));
    var before = {};
    if (glide) Object.keys(rows).forEach(function (name) {
      if (!rows[name].row.hidden && rows[name].row.parentNode) before[name] = rows[name].row.getBoundingClientRect().top;
    });

    sorted.forEach(function (push, rank) {
      var kept = rowFor(push.name);
      var direction = directionOf(push);
      var changed = Boolean(compared && compared.features[push.name] !== push.value);
      kept.row.className = direction + (changed ? " changed" : "");
      kept.row.hidden = !(showAll || rank < SHOWN_PUSHES || changed);
      kept.row.style.setProperty("--r", String(rank));
      kept.was.textContent = changed ? shownValue(push, compared.features[push.name]) : "";
      kept.was.hidden = !changed;
      kept.value.textContent = shownValue(push);
      kept.words.textContent = pushWords(direction);
      pushList.appendChild(kept.row);                  // puts the row at its new place
      if (kept.made) {                                 // a new bar grows from nothing
        kept.made = false;
        void kept.row.offsetWidth;
      }
      kept.bar.style.setProperty("--w", (Math.abs(push.push) / longest * 100).toFixed(1));
    });

    if (glide && !still() && pushList.animate) sorted.forEach(function (push) {
      var row = rows[push.name].row;
      if (row.hidden) return;
      if (before[push.name] === undefined) {
        row.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 260, easing: "ease-out" });
        return;
      }
      var moved = before[push.name] - row.getBoundingClientRect().top;
      if (Math.abs(moved) > 1) row.animate([{ transform: "translateY(" + moved + "px)" }, { transform: "none" }], { duration: 380, easing: "cubic-bezier(0.2, 0.7, 0.2, 1)" });
    });

    // With every measurement on show already there is nothing more to show.
    moreButton.hidden = !showAll && !sorted.some(function (push) { return rows[push.name].row.hidden; });
    moreButton.textContent = fillIn(TEXT.more[showAll ? 1 : 0], { n: showAll ? SHOWN_PUSHES : sorted.length });
    moreButton.setAttribute("aria-expanded", String(showAll));
    showLit();
  }

  // ---------- the same site written four ways (further down the page) ----------

  // Writes a link into a cell so that a long one wraps after a "/" of its path, not in the middle of a word.
  function wrappable(cell, link) {
    var start = link.indexOf("://") + 3;
    link.slice(start).split("/").forEach(function (piece, index, all) {
      var last = index === all.length - 1;
      cell.appendChild(document.createTextNode((index === 0 ? link.slice(0, start) : "") + piece + (last ? "" : "/")));
      if (!last) cell.appendChild(document.createElement("wbr"));
    });
    return cell;
  }

  // The host as the model reads it.
  function readHost(segments) {
    return segments.filter(function (segment) { return isRead(segment.kind); })
      .map(function (segment) { return segment.text; }).join("");
  }

  function showWays(segments, hostIsIp) {
    if (!waysBox) return;
    // Everything but the host is rewritten below, so the model of the page gives all four links
    // the estimate shown at the top.
    var host = readHost(segments);
    waysBox.hidden = !host || hostIsIp;                 // "www." in front of an IP address makes no sense
    if (waysBox.hidden) return;
    waysBox.querySelector("[data-ways-title]").textContent = fillIn(TEXT.ways, { host: host });
    var body = waysBox.querySelector("[data-ways]");
    var columns = Array.prototype.map.call(waysBox.querySelectorAll("thead [data-short]"), function (heading) {
      return heading.getAttribute("data-short");
    });
    body.textContent = "";
    WAYS.forEach(function (write) {
      var written = write(host);
      var features = P.extractFeatures(written).features;
      var row = el("tr");
      var head = wrappable(el("th"), written);
      head.setAttribute("scope", "row");
      head.setAttribute("role", "rowheader");      // the roles are spelled out because a narrow page
      row.setAttribute("role", "row");             // shows this table as blocks, which hides them otherwise
      row.appendChild(head);
      ["main", "all"].forEach(function (model, column) {
        var probability = P.score(model, features).probability;
        var flagged = probability >= P.threshold;
        var cell = el("td", "n");
        cell.setAttribute("role", "cell");
        cell.setAttribute("data-label", columns[column] || "");
        cell.appendChild(el("span", "", percent(probability)));
        var tag = el("span", "tag " + (flagged ? "flag" : "pass"));
        tag.appendChild(mark());
        tag.appendChild(document.createTextNode(flagged ? TEXT.flagged : TEXT.notFlagged));
        cell.appendChild(tag);
        row.appendChild(cell);
      });
      body.appendChild(row);
    });
  }

  // ---------- the same link, before and after the second dataset (further down the page) ----------

  function showBefore(segments, features, now) {
    if (!beforeBox) return;
    var host = readHost(segments);
    beforeBox.hidden = !host;
    if (!host) return;
    var before = P.score("first", features).probability;
    beforeBox.querySelector("[data-before]").textContent = fillIn(TEXT.before, {
      host: host,
      before: percent(before),
      beforeVerdict: before >= P.threshold ? TEXT.flagged : TEXT.notFlagged,
      now: percent(now),
      nowVerdict: now >= P.threshold ? TEXT.flagged : TEXT.notFlagged,
    });
  }

  // ---------- change one thing (website only) ----------

  // Each button rewrites the host name of the link in one way, and the page answers for the new
  // link. The link as the reader gave it is kept: a dashed line stays on the scale where it scored,
  // every measurement that changed shows its earlier value, a line says what the changes did to the
  // estimate, and one button brings the link back.
  // The rewritten links are made up on this page. Like every link here they are text only.
  var given = null;            // the reader's own link, as typed, once a change was made
  var compared = null;         // and what the model said about it: { features, probability }
  var changesMade = 0;
  var ghost = null;
  var SWAPS = { o: "0", i: "1", l: "1", e: "3", a: "4", s: "5", t: "7", b: "8", g: "9", z: "2" };
  var FRONTS = ["shop", "my", "app", "mail", "go"];
  var TAILS = ["online", "center", "portal", "global"];

  // parts: the host name as { subdomain: "a.b.", domain: "example", suffix: ".com" }, as the drawing cuts it.
  var EDITS = {
    subdomain: function (parts) {
      var taken = parts.subdomain.split(".");
      var front = FRONTS.filter(function (word) { return taken.indexOf(word) === -1; })[0] || FRONTS[0];
      parts.subdomain = front + "." + parts.subdomain;
    },
    hyphen: function (parts) {
      var all = Array.from(parts.domain);
      var at = Math.floor(all.length / 2);
      while (at > 0 && at < all.length && (all[at] === "-" || all[at - 1] === "-")) at += 1;
      if (at < 1 || at >= all.length) parts.domain += "-x";
      else parts.domain = all.slice(0, at).join("") + "-" + all.slice(at).join("");
    },
    digit: function (parts) {
      var all = Array.from(parts.domain);
      for (var at = 0; at < all.length; at++) {
        if (SWAPS[all[at]]) {
          all[at] = SWAPS[all[at]];
          parts.domain = all.join("");
          return;
        }
      }
      parts.domain += "1";
    },
    word: function (parts) { parts.domain += "-login"; },
    longer: function (parts) {
      var tail = TAILS.filter(function (word) { return parts.domain.indexOf(word) === -1; })[0] || TAILS[0];
      parts.domain += tail;
    },
    com: function (parts) { parts.suffix = ".com"; },
    country: function (parts) { parts.suffix = ".al"; },
    newer: function (parts) { parts.suffix = ".dev"; },
    ip: function (parts) { parts.ip = "192.0.2.10"; },         // an address set aside for examples (RFC 5737)
  };

  // The link with its host name rewritten by one of the edits, or "" when the edit changes nothing.
  function edited(url, name) {
    var front = "", back = "", seen = false;
    var parts = { subdomain: "", domain: "", suffix: "", ip: "" };
    P.segments(url).forEach(function (segment) {
      if (HOST_KINDS.indexOf(segment.kind) !== -1) {
        parts[segment.kind] += segment.text;
        seen = true;
      } else if (seen) {
        back += segment.text;
      } else if (name !== "ip" || segment.kind !== "www") {    // "www." in front of an address makes no sense
        front += segment.text;
      }
    });
    if (!seen || (parts.ip && name !== "ip")) return "";       // an address has no name and no ending to change
    var old = parts.subdomain + parts.domain + parts.suffix + parts.ip;
    EDITS[name](parts);
    if (name === "ip") parts.subdomain = parts.domain = parts.suffix = "";
    var host = parts.ip || parts.subdomain + parts.domain + parts.suffix;
    if (host === old) return "";
    var link = front + host + back;
    return P.checkUrl(link).problem ? "" : link;
  }

  function forgetChanges() {
    given = null;
    compared = null;
    changesMade = 0;
  }

  function showLab(url, probability) {
    if (ghost) ghost.hidden = !compared;
    if (compared) scale.style.setProperty("--g", (compared.probability * 100).toFixed(2));
    if (!lab) return;
    lab.querySelectorAll("[data-edit]").forEach(function (button) {
      button.disabled = !edited(url, button.getAttribute("data-edit"));
    });
    // Once a change was made, the line that says what the changes did takes the place of the introduction.
    lab.querySelector("[data-trail]").hidden = !compared;
    lab.querySelector("[data-lab-sub]").hidden = Boolean(compared);
    if (!compared) return;
    lab.querySelector("[data-trail-text]").textContent = fillIn(TEXT.trail[changesMade === 1 ? 0 : 1], {
      n: changesMade, was: percent(compared.probability), now: percent(probability),
    });
  }

  if (lab) {
    ghost = el("span", "scale-ghost");
    ghost.hidden = true;
    scaleAxis.insertBefore(ghost, scaleAxis.querySelector(".scale-mark"));

    lab.querySelectorAll("[data-edit]").forEach(function (button) {
      button.addEventListener("click", function () {
        var checked = P.checkUrl(input.value);
        var link = checked.problem ? "" : edited(checked.url, button.getAttribute("data-edit"));
        if (!link) return;
        if (!given) {
          var features = P.extractFeatures(checked.url).features;
          given = input.value;
          compared = { features: features, probability: P.score("main", features).probability };
        }
        changesMade += 1;
        // A scheme that the reader did not type is not put into the field either.
        input.value = TYPED_SCHEME.test(given.trim()) ? link : link.replace(/^http:\/\//, "");
        clearTimeout(typing);
        var place = button.getBoundingClientRect().top;
        render(false);
        // Where the link is shown as a list, a change can make the list longer or shorter. The page
        // is moved by as much, so that the button stays under the finger for the next change.
        var moved = button.getBoundingClientRect().top - place;
        if (Math.abs(moved) > 1) {
          try { window.scrollBy({ top: moved, behavior: "instant" }); }
          catch (error) { window.scrollBy(0, moved); }          // a browser from before "instant" was a word it knew
        }
      });
    });
    lab.querySelector("[data-undo]").addEventListener("click", function () {
      if (given === null) return;
      input.value = given;
      forgetChanges();
      clearTimeout(typing);
      render(false);
      var first = lab.querySelector("[data-edit]:not(:disabled)");
      if (first) first.focus();                        // the button that was pressed is gone with the line it stood in
    });
  }

  // ---------- reading the field ----------

  var problemSoon = null;
  var typing = null;

  function tell(detail) {
    if (typeof window.CustomEvent !== "function") return;
    document.dispatchEvent(new window.CustomEvent("checker:answer", { detail: detail }));
  }

  // The remark under the field, and whether the text in the field is one the checker cannot read.
  function remark(message, wrong) {
    note.textContent = message;
    if (wrong) input.setAttribute("aria-invalid", "true");
    else input.removeAttribute("aria-invalid");
  }

  // patient: the reader is still typing, so a remark about the text waits until they pause, and
  // the answer changes without the reading being played.
  function render(patient) {
    var typed = input.value;
    clearButton.hidden = !typed;
    clearTimeout(problemSoon);

    var checked = P.checkUrl(typed);
    if (checked.problem) {
      var message = fillIn(TEXT.problems[checked.problem], { max: grouped(window.PHISH_MODEL.maxUrlLength), scheme: checked.detail });
      result.classList.add("stale");
      result.inert = true;
      stopReading();
      clearTimeout(announcing);
      var wrong = checked.problem !== "empty";         // an empty field is no mistake
      if (patient && wrong) {
        remark("", false);
        problemSoon = setTimeout(function () { remark(message, true); }, 700);
      } else {
        remark(message, wrong);
      }
      tell({ ok: false, problem: checked.problem });
      return;
    }

    remark("", false);
    var read = P.extractFeatures(checked.url);
    var main = P.score("main", read.features);
    var segments = P.segments(checked.url);
    var host = readHost(segments);
    var glide = !patient && !result.hidden && !result.classList.contains("stale");
    result.hidden = false;
    result.inert = false;
    result.classList.remove("stale");
    var k = 0;
    if (patient) stopReading();
    else k = startReading();
    answer = { url: checked.url, features: read.features, probability: main.probability, pushes: main.pushes };
    var sentence = showEstimate(main.probability, k);
    showBand(main.probability);
    showDrawing(checked.url, segments, read.features, TYPED_SCHEME.test(typed.trim()));
    showPushes(glide);
    showWays(segments, Boolean(read.features.host_is_ip));
    showBefore(segments, read.features, main.probability);
    showLab(checked.url, main.probability);
    var flagged = main.probability >= P.threshold;
    tell({
      ok: true, url: checked.url, host: host, probability: main.probability, flagged: flagged, whole: !patient,
      value: percent(main.probability), verdict: sentence, short: flagged ? TEXT.flagged : TEXT.notFlagged,
    });
  }

  input.addEventListener("input", function (event) {
    var pasted = event.inputType === "insertFromPaste" || event.inputType === "insertFromDrop";
    forgetChanges();                                    // the reader's own text again
    clearTimeout(typing);
    typing = setTimeout(function () { render(!pasted); }, pasted ? 0 : 90);
  });

  // The sample link gives way to the reader's own: the first visit to the field selects all of it.
  var untouched = true;
  input.addEventListener("focus", function () {
    if (!untouched) return;
    untouched = false;
    setTimeout(function () { input.select(); }, 0);
  });

  form.addEventListener("submit", function (event) {
    event.preventDefault();                           // the form goes nowhere: Enter only means "I am done typing"
    clearTimeout(typing);
    render(false);
    if (window.matchMedia && window.matchMedia("(pointer: coarse)").matches) input.blur();    // puts the on-screen keyboard away
  });

  clearButton.addEventListener("click", function () {
    input.value = "";
    untouched = false;
    forgetChanges();
    clearTimeout(typing);
    render(false);
    input.focus();
  });

  document.querySelectorAll("button[data-url]").forEach(function (button) {
    button.addEventListener("click", function () {
      input.value = button.getAttribute("data-url");
      forgetChanges();
      clearTimeout(typing);
      render(false);
      // A button further down the page: where the field does not follow the reader, go back up to the answer.
      var box = form.getBoundingClientRect();
      if (box.bottom <= 0 || box.top >= window.innerHeight) form.scrollIntoView({ block: "start" });
    });
  });

  moreButton.addEventListener("click", function () {
    showAll = !showAll;
    if (answer) showPushes(true);
  });

  // The drawing is laid out again when its box changes size and when the fonts have arrived.
  var frame = 0;
  function layoutSoon() {
    window.cancelAnimationFrame(frame);
    frame = window.requestAnimationFrame(layout);
  }
  if (window.ResizeObserver) new window.ResizeObserver(layoutSoon).observe(drawing.parentNode);
  else window.addEventListener("resize", layoutSoon);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(layoutSoon);

  render(false);
})();
