// The link checker at the top of the page. It reads what is typed, checks that it is a web link,
// measures it (features.js) and shows what the model (model.js) says: the estimate on a ruler, the
// link drawn with its parts, and what moved the estimate. Everything happens on this page: nothing
// is requested, nothing is sent, and the typed link is only ever shown as text, never as a link.
// All words shown to the reader come from the page itself (the #checker-text block), so the same
// script serves both languages.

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
  var note = form.querySelector(".problem");
  var scale = result.querySelector(".scale");
  var valueBox = result.querySelector("[data-value]");
  var verdictBox = result.querySelector("[data-verdict]");
  var announceBox = result.querySelector("[data-announce]");
  var estimateTitle = result.querySelector(".estimate h2");
  var plate = result.querySelector(".plate");
  var drawing = result.querySelector("[data-drawing]");
  var partList = result.querySelector("[data-parts]");
  var pushList = result.querySelector("[data-pushes]");
  var moreButton = result.querySelector("[data-more]");
  var bandBox = result.querySelector("[data-band]");
  var waysBox = document.querySelector("[data-ways-box]");
  var beforeBox = document.querySelector("[data-before-box]");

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

  var showAll = false;      // all measurements, or the strongest ones only
  var lastPushes = null;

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

  // ---------- the estimate ----------

  var announcing = null;

  function showEstimate(probability) {
    var flagged = probability >= P.threshold;
    var sentence = flagged ? TEXT.verdict.flag : TEXT.verdict.pass;
    scale.style.setProperty("--p", (probability * 100).toFixed(2));
    valueBox.textContent = percent(probability);
    verdictBox.textContent = "";
    verdictBox.className = "verdict " + (flagged ? "flag" : "pass");
    verdictBox.appendChild(mark());
    verdictBox.appendChild(el("span", "", sentence));
    // Screen readers hear the result once the typing has stopped, not at every letter.
    clearTimeout(announcing);
    announcing = setTimeout(function () {
      announceBox.textContent = fillIn(TEXT.announce, { value: percent(probability), verdict: sentence });
    }, 900);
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

  function showDrawing(segments, features, schemeTyped) {
    drawing.textContent = "";
    partList.textContent = "";
    var characters = 0;
    var hostParts = null;
    var hostListed = false;

    function closeHostInList() {
      if (hostListed) partList.appendChild(el("li", "host-sum", counted(TEXT.parts.host, features.host_length)));
      hostListed = false;
    }

    segments.forEach(function (segment) {
      var kind = segment.kind;
      var inHost = HOST_KINDS.indexOf(kind) !== -1;
      var drawn = segment.text;
      if (kind === "rest") drawn = shorten(drawn, DRAWN_REST);
      if (kind === "userinfo") drawn = shorten(drawn.slice(0, -1), DRAWN_REST - 1) + "@";
      characters += Array.from(drawn).length;

      // the drawing
      var part = el("span", "seg " + (isRead(kind) ? "read" : "unread"));
      part.appendChild(el("span", "seg-text", drawn));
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
      row.appendChild(el("span", "part-text", kind === "rest" ? shorten(segment.text, LISTED_REST) : segment.text));
      row.appendChild(el("span", "part-what", listedLabel(segment, features, schemeTyped)));
      partList.appendChild(row);
      hostListed = hostListed || inHost;
    });
    closeHostInList();

    drawing.style.setProperty("--n", String(characters));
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
    var characters = Number(drawing.style.getPropertyValue("--n")) || 1;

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

  function shownValue(push) {
    if (push.flag) return push.value ? TEXT.yes : TEXT.no;
    return Number.isInteger(push.value) ? String(push.value) : push.value.toFixed(2);
  }

  // One row for each measurement: its name, its value, and a bar to the right (towards phishing)
  // or to the left (towards legitimate). The bars share one scale, so they can be compared.
  function showPushes(pushes) {
    lastPushes = pushes;
    var sorted = pushes.slice().sort(function (a, b) { return Math.abs(b.push) - Math.abs(a.push); });
    var shown = showAll ? sorted : sorted.slice(0, SHOWN_PUSHES);
    var longest = Math.max(4, Math.abs(sorted[0].push));
    pushList.textContent = "";
    shown.forEach(function (push) {
      var direction = push.push > 0.005 ? "up" : push.push < -0.005 ? "down" : "flat";
      var row = el("li", direction);
      row.appendChild(el("span", "push-name", TEXT.features[push.name]));
      row.appendChild(el("span", "push-value", shownValue(push)));
      var track = el("span", "push-track");
      track.setAttribute("aria-hidden", "true");
      var bar = el("span", "push-fill");
      bar.style.setProperty("--w", (Math.abs(push.push) / longest * 100).toFixed(1));
      track.appendChild(bar);
      row.appendChild(track);
      row.appendChild(el("span", "sr-only", direction === "up" ? TEXT.push.phishing : direction === "down" ? TEXT.push.legitimate : TEXT.push.none));
      pushList.appendChild(row);
    });
    moreButton.textContent = fillIn(TEXT.more[showAll ? 1 : 0], { n: showAll ? SHOWN_PUSHES : sorted.length });
    moreButton.setAttribute("aria-expanded", String(showAll));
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

  // ---------- reading the field ----------

  var problemSoon = null;

  // patient: the reader is still typing, so a remark about the text waits until they pause.
  function render(patient) {
    var typed = input.value;
    clearButton.hidden = !typed;
    clearTimeout(problemSoon);

    var checked = P.checkUrl(typed);
    if (checked.problem) {
      var message = fillIn(TEXT.problems[checked.problem], { max: grouped(window.PHISH_MODEL.maxUrlLength), scheme: checked.detail });
      result.classList.add("stale");
      result.inert = true;
      clearTimeout(announcing);
      if (patient && checked.problem !== "empty") {
        note.textContent = "";
        problemSoon = setTimeout(function () { note.textContent = message; }, 700);
      } else {
        note.textContent = message;
      }
      return;
    }

    note.textContent = "";
    var read = P.extractFeatures(checked.url);
    var main = P.score("main", read.features);
    result.hidden = false;
    result.inert = false;
    result.classList.remove("stale");
    showEstimate(main.probability);
    showBand(main.probability);
    var segments = P.segments(checked.url);
    showDrawing(segments, read.features, TYPED_SCHEME.test(typed.trim()));
    showPushes(main.pushes);
    showWays(segments, Boolean(read.features.host_is_ip));
    showBefore(segments, read.features, main.probability);
  }

  var typing = null;
  input.addEventListener("input", function (event) {
    var pasted = event.inputType === "insertFromPaste" || event.inputType === "insertFromDrop";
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
    clearTimeout(typing);
    render(false);
    input.focus();
  });

  document.querySelectorAll("button[data-url]").forEach(function (button) {
    button.addEventListener("click", function () {
      input.value = button.getAttribute("data-url");
      clearTimeout(typing);
      render(false);
      if (form.contains(button)) return;
      form.scrollIntoView({ block: "start" });        // a button further down the page: go back up to the answer
      estimateTitle.focus({ preventScroll: true });
    });
  });

  moreButton.addEventListener("click", function () {
    showAll = !showAll;
    if (lastPushes) showPushes(lastPushes);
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

  estimateTitle.setAttribute("tabindex", "-1");
  render(false);
})();
