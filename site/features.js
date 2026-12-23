// The feature code of the project, written again for the browser.
//
// This file does in JavaScript what src/features.py does in Python: it splits a link into its parts
// and turns it into the 35 numbers that the models read. tests/test_site.py checks that both give
// the same numbers. The link is handled as text only. Nothing here requests, opens or resolves it.
//
// Needs model.js (window.PHISH_MODEL) and suffixes.js (window.PUBLIC_SUFFIXES) to be loaded first.

(function () {
  "use strict";

  var MODEL = window.PHISH_MODEL;
  var SUSPICIOUS_WORDS = MODEL.suspiciousWords;
  var LEGACY_TLDS = MODEL.legacyTlds;

  // ---------- small helpers that behave like their Python counterparts ----------

  // Python counts characters, JavaScript counts UTF-16 units. chars() gives Python's view of a string.
  function chars(text) { return Array.from(text); }
  function length(text) { return chars(text).length; }

  // str.isdigit(): decimal digits of any script, plus a few others such as superscript digits.
  var DIGIT = /[\p{Nd}\u{B2}\u{B3}\u{B9}\u{1369}-\u{1371}\u{19DA}\u{2070}\u{2074}-\u{2079}\u{2080}-\u{2089}\u{2460}-\u{2468}\u{2474}-\u{247C}\u{2488}-\u{2490}\u{24EA}\u{24F5}-\u{24FD}\u{24FF}\u{2776}-\u{277E}\u{2780}-\u{2788}\u{278A}-\u{2792}\u{10A40}-\u{10A43}\u{10E60}-\u{10E68}\u{11052}-\u{1105A}\u{1F100}-\u{1F10A}]/gu;
  var LETTER = /\p{L}/gu;                                   // str.isalpha()
  var ONLY_LETTERS = /^\p{L}+$/u;
  var PY_SPACE = "\\t\\n\\v\\f\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
  var PY_STRIP = new RegExp("^[" + PY_SPACE + "]+|[" + PY_SPACE + "]+$", "g");   // str.strip()

  function count(text, pattern) { var found = text.match(pattern); return found ? found.length : 0; }
  function countText(text, piece) { return text.split(piece).length - 1; }       // str.count(piece)
  function ratio(part, whole) { return whole ? part / whole : 0; }

  // text.partition(sep) and text.rpartition(sep): [before, sep, after]
  function partition(text, sep) {
    var at = text.indexOf(sep);
    return at === -1 ? [text, "", ""] : [text.slice(0, at), sep, text.slice(at + sep.length)];
  }
  function rpartition(text, sep) {
    var at = text.lastIndexOf(sep);
    return at === -1 ? ["", "", text] : [text.slice(0, at), sep, text.slice(at + sep.length)];
  }

  // Shannon entropy of the characters of a string, in bits.
  function entropy(text) {
    var all = chars(text);
    if (!all.length) return 0;
    var counts = new Map();
    all.forEach(function (ch) { counts.set(ch, (counts.get(ch) || 0) + 1); });
    var sum = 0;
    counts.forEach(function (n) { sum += n / all.length * Math.log2(n / all.length); });
    return -sum;
  }

  function countWords(text) {
    return SUSPICIOUS_WORDS.reduce(function (total, word) { return total + countText(text, word); }, 0);
  }

  // ---------- parsing ----------

  var SCHEME = /^[a-z][a-z0-9+.\-]*:\/\//i;

  // Where the host part stops: the first "/", "\", "?" or "#".
  function authorityEnd(rest) {
    var at = rest.search(/[\/\\?#]/);
    return at === -1 ? rest.length : at;
  }

  // Clean a link so that it can be parsed: trim it, undo defanging (hxxp://, [.]), add "http://"
  // when no scheme is written, lower-case the scheme and the host.
  function normaliseUrl(url) {
    if (typeof url !== "string") return "";
    var text = url.replace(/^[\u0000-\u0020\u007f]+|[\u0000-\u0020\u007f]+$/g, "").replace(/[\t\n\r]/g, "");
    if (!text) return "";
    text = text.replace(/^hxxp/i, "http").split("[.]").join(".");
    if (text.startsWith("//")) text = "http:" + text;
    else if (!SCHEME.test(text)) text = "http://" + text;
    var split = partition(text, "://"), scheme = split[0], rest = split[2];
    var cut = authorityEnd(rest);
    var authority = rpartition(rest.slice(0, cut), "@");
    return scheme.toLowerCase() + "://" + authority[0] + authority[1] + authority[2].toLowerCase() + rest.slice(cut);
  }

  // Split a link into scheme, userinfo, host, port, path, query and fragment, with string operations only.
  function parseUrl(url) {
    var text = normaliseUrl(url);
    var parts = { url: text, scheme: "", userinfo: "", host: "", port: null, portValid: true, path: "", query: "", fragment: "" };
    if (!text) return parts;
    var split = partition(text, "://"), rest = split[2];
    var byFragment = partition(rest, "#");
    var byQuery = partition(byFragment[0], "?");
    rest = byQuery[0];
    var cut = authorityEnd(rest);
    var hostport = rpartition(rest.slice(0, cut), "@");
    var host, portText;
    if (hostport[2].startsWith("[")) {                       // IPv6 literal such as [2001:db8::1]:8080
      var bracket = partition(hostport[2].slice(1), "]");
      host = bracket[0];
      portText = bracket[2].startsWith(":") ? bracket[2].slice(1) : bracket[2];
    } else {
      var colon = partition(hostport[2], ":");
      host = colon[0];
      portText = colon[2];
    }
    if (portText) {
      if (/^[0-9]{1,5}$/.test(portText) && Number(portText) <= 65535) parts.port = Number(portText);
      else parts.portValid = false;
    }
    parts.scheme = split[0];
    parts.userinfo = hostport[0];
    parts.host = host.replace(/^\.+|\.+$/g, "");
    parts.path = rest.slice(cut);
    parts.query = byQuery[2];
    parts.fragment = byFragment[2];
    return parts;
  }

  // ---------- IP addresses ----------

  var NUMERIC_HOST = /^(0x[0-9a-f]+|\p{Nd}+)(\.(0x[0-9a-f]+|\p{Nd}+)){0,3}$/iu;

  function isIPv4(text) {
    var octets = text.split(".");
    return octets.length === 4 && octets.every(function (octet) {
      return /^[0-9]{1,3}$/.test(octet) && (octet === "0" || octet[0] !== "0") && Number(octet) <= 255;
    });
  }

  // The rules of Python's ipaddress.IPv6Address.
  function isIPv6(text) {
    var scope = partition(text, "%");
    if (scope[1] && (!scope[2] || scope[2].includes("%"))) return false;
    var address = scope[0];
    if (!address || address.includes("/")) return false;
    var parts = address.split(":");
    if (parts.length < 3) return false;
    if (parts[parts.length - 1].includes(".")) {
      if (!isIPv4(parts.pop())) return false;
      parts.push("0", "0");
    }
    if (parts.length > 9) return false;
    var skip = null;
    for (var i = 1; i < parts.length - 1; i++) {
      if (!parts[i]) {
        if (skip !== null) return false;
        skip = i;
      }
    }
    var high, low;
    if (skip !== null) {
      high = skip;
      low = parts.length - skip - 1;
      if (!parts[0] && --high) return false;
      if (!parts[parts.length - 1] && --low) return false;
      if (8 - (high + low) < 1) return false;
    } else {
      if (parts.length !== 8 || !parts[0] || !parts[7]) return false;
      high = 8;
      low = 0;
    }
    var hextet = /^[0-9a-f]{1,4}$/i;
    return parts.slice(0, high).every(function (p) { return hextet.test(p); }) &&
           parts.slice(parts.length - low).every(function (p) { return hextet.test(p); });
  }

  // True for IPv4 and IPv6 addresses and for all-number hosts such as "3232235777" or "0xC0A80101".
  function isIpHost(host) {
    if (!host) return false;
    return isIPv4(host) || isIPv6(host) || NUMERIC_HOST.test(host);
  }

  // ---------- registered domain, from the public suffix list ----------

  // The rules as a tree, read from the last label of a host name to the first.
  var SUFFIX_TREE = { next: new Map(), end: false };
  window.PUBLIC_SUFFIXES.forEach(function (rule) {
    var node = SUFFIX_TREE;
    rule.split(".").reverse().forEach(function (label) {
      if (!node.next.has(label)) node.next.set(label, { next: new Map(), end: false });
      node = node.next.get(label);
    });
    node.end = true;
  });

  // Index of the first label of the public suffix, or -1 when the host does not end in one.
  // The same steps as tldextract takes, including "*" rules and their "!" exceptions.
  function suffixIndex(labels) {
    var node = SUFFIX_TREE, found = labels.length, at = labels.length;
    for (var i = labels.length - 1; i >= 0; i--) {
      var label = labels[i].toLowerCase();
      if (node.next.has(label)) {
        at -= 1;
        node = node.next.get(label);
        if (node.end) found = at;
        continue;
      }
      if (node.next.has("*")) return node.next.has("!" + label) ? at : at - 1;
      break;
    }
    return found === labels.length ? -1 : found;
  }

  // [subdomain, domain, public suffix] of a host name: "login.shop.example.co.uk" -> ["login.shop", "example", "co.uk"]
  function splitHost(host) {
    var netloc = rpartition(host, "@")[2];
    var closing = netloc.indexOf("]");
    if (netloc[0] === "[" && closing !== -1) {
      netloc = netloc.slice(0, closing + 1);
    } else {
      netloc = partition(netloc, ":")[0].replace(PY_STRIP, "").replace(/[.\u3002\uff0e\uff61]+$/, "");
    }
    netloc = netloc.replace(/[\u3002\uff0e\uff61]/g, ".");
    if (length(netloc) >= 4 && netloc[0] === "[" && netloc.endsWith("]") && isIPv6(netloc.slice(1, -1))) return ["", netloc, ""];
    var labels = netloc.split(".");
    var index = suffixIndex(labels);
    if (index === -1) return [labels.slice(0, -1).join("."), labels[labels.length - 1], ""];
    return [
      index >= 2 ? labels.slice(0, index - 1).join(".") : "",
      index > 0 ? labels[index - 1] : "",
      labels.slice(index).join("."),
    ];
  }

  // ---------- features ----------

  // A normalised link without its scheme, without a leading "www." and without a lone trailing "/".
  function urlCore(text) {
    if (!text) return "";
    var rest = partition(text, "://")[2];
    var cut = authorityEnd(rest);
    var authority = rpartition(rest.slice(0, cut), "@");
    var hostport = authority[2].startsWith("www.") ? authority[2].slice(4) : authority[2];
    var tail = rest.slice(cut);
    if (tail.startsWith("/") && (tail.length === 1 || tail[1] === "?" || tail[1] === "#")) tail = tail.slice(1);
    return authority[0] + authority[1] + hostport + tail;
  }

  // The normalised link cut into the four pieces that the page shows: scheme, "www.", host name, the rest.
  function pieces(text) {
    if (!text) return { scheme: "", www: "", host: "", rest: "" };
    var split = partition(text, "://"), rest = split[2];
    var cut = authorityEnd(rest);
    var authority = rpartition(rest.slice(0, cut), "@");
    var hostport = authority[2];
    var bracketed = hostport.startsWith("[");                  // an address in brackets ends at its "]", as in parseUrl
    var www = hostport.startsWith("www.") ? "www." : "";
    hostport = hostport.slice(www.length);
    var hostEnd;
    if (bracketed) {
      var closing = hostport.indexOf("]");
      hostEnd = closing === -1 ? hostport.length : closing + 1;
    } else {
      hostEnd = authorityEnd(hostport.replace(":", "/"));      // a host name ends at the first ":"
    }
    return {
      scheme: split[0] + "://" + authority[0] + authority[1],
      www: www,
      host: hostport.slice(0, hostEnd),
      rest: hostport.slice(hostEnd) + rest.slice(cut),
    };
  }

  // The normalised link cut into the segments that the page draws, in the order they are written.
  // Put together they are the link again. Each one is { kind, text }:
  //   "scheme"     https://                      "userinfo"   whatever is written before an "@"
  //   "www"        written in front of the host and not read: "www.", or the "[" of an address in brackets
  //   "subdomain"  everything in front of the registered name
  //   "domain"     the registered name           "suffix"     the ending, such as .com or .co.uk
  //   "ip"         a host that is an IP address  "port"       :8080
  //   "dots"       written after the host and not read: stray dots, the "]" of an address, a ":" with no port
  //   "rest"       path, query and fragment
  // The host is cut the way the features see it: "subdomain", "domain" and "suffix" (or "ip") together are
  // the text that host_length counts, and they are what n_subdomains, domain_length and tld_length measure.
  // A "port" segment exists exactly when has_port is 1. The model of the page does not read that
  // feature (see readsPort below), so the page draws a port as a part that is not read.
  function segments(url) {
    var p = parseUrl(url);
    if (!p.url) return [];
    var four = pieces(p.url);
    var out = [];
    function add(kind, text) {
      if (!text) return;
      var last = out[out.length - 1];
      if (last && last.kind === kind) last.text += text;      // "]" and ":" after an address are one piece
      else out.push({ kind: kind, text: text });
    }

    var cut = four.scheme.indexOf("://") + 3;
    add("scheme", four.scheme.slice(0, cut));
    add("userinfo", four.scheme.slice(cut));

    var written = four.www + four.host;                       // the host as it is written
    var bare = p.host.startsWith("www.") ? p.host.slice(4) : p.host;   // the host as the features read it
    var at = bare ? written.lastIndexOf(bare) : -1;
    if (at === -1) {                                          // nothing in it that the features read
      add("dots", written);
    } else {
      add("www", written.slice(0, at));                       // "www.", and the "[" of an address in brackets
      if (isIpHost(bare)) {
        add("ip", bare);
      } else {
        var split = splitHost(bare), subLength = split[0] ? split[0].length + 1 : 0;
        var joined = split.filter(Boolean).join(".");
        if (joined.length !== bare.length) {                    // cannot happen for a host that checkUrl accepts
          add("domain", bare);
        } else {
          add("subdomain", bare.slice(0, subLength));
          add("domain", bare.slice(subLength, subLength + split[1].length));
          add("suffix", bare.slice(subLength + split[1].length));
        }
      }
      add("dots", written.slice(at + bare.length));           // dots at the end, and the "]" of an address
    }

    var after = four.rest.slice(0, authorityEnd(four.rest));  // what follows the host: ":8080", or a ":" alone
    var portText = after.startsWith(":") ? after.slice(1) : after;
    add(portText ? "port" : "dots", after);                   // has_port is 1 exactly when a port segment exists
    add("rest", four.rest.slice(after.length));
    return out;
  }

  function longest(pieces) {
    return pieces.reduce(function (most, piece) { return Math.max(most, length(piece)); }, 0);
  }

  // Turn one link into numbers. Returns the 35 features by name, the parts of the link, and its four pieces.
  function extractFeatures(url) {
    var p = parseUrl(url);
    var hasWww = p.host.startsWith("www.");
    var bareHost = hasWww ? p.host.slice(4) : p.host;         // host features never see the "www."
    var isIp = isIpHost(bareHost);
    var split = isIp ? ["", bareHost, ""] : splitHost(bareHost);
    var subdomain = split[0], domain = split[1], suffix = split[2];
    var hostLabels = isIp ? [bareHost] : bareHost.split(".").filter(Boolean);
    var lastLabel = suffix.split(".").pop();
    var digitsHost = count(bareHost, DIGIT);

    var pathClean = p.path === "/" ? "" : p.path;             // "example.com/" has no path
    var afterHost = pathClean + (p.query ? "?" + p.query : "");
    var digitsAfter = count(afterHost, DIGIT);

    var core = urlCore(p.url);                                // no scheme, no "www.", no lone trailing "/"
    var coreLength = length(core);
    var digitsUrl = count(core, DIGIT);
    var lettersUrl = count(core, LETTER);

    var features = {
      // format
      is_https: Number(p.scheme === "https"),
      has_www: Number(hasWww),
      // host
      host_length: length(bareHost),
      domain_length: length(domain),
      tld_length: length(suffix),
      n_subdomains: subdomain.split(".").filter(Boolean).length,
      longest_host_label: longest(hostLabels),
      n_hyphens_host: countText(bareHost, "-"),
      n_digits_host: digitsHost,
      digit_ratio_host: ratio(digitsHost, length(bareHost)),
      host_entropy: entropy(bareHost),
      n_suspicious_words_host: countWords(bareHost),
      host_is_ip: Number(isIp),
      has_port: Number(p.port !== null || !p.portValid),
      has_punycode: Number(bareHost.split(".").some(function (label) { return label.startsWith("xn--"); })),
      tld_is_legacy: Number(LEGACY_TLDS.includes(lastLabel)),
      tld_is_country: Number(length(lastLabel) === 2 && ONLY_LETTERS.test(lastLabel)),
      // path
      has_path: Number(Boolean(pathClean)),
      path_length: length(pathClean),
      n_path_segments: pathClean.split(/[\/\\]/).filter(Boolean).length,
      longest_path_token: longest(afterHost.match(/[A-Za-z0-9]+/g) || []),
      digit_ratio_path: ratio(digitsAfter, length(afterHost)),
      has_query: Number(Boolean(p.query)),
      query_length: length(p.query),
      n_query_params: p.query.split("&").filter(Boolean).length,
      n_percent_encoded: count(afterHost, /%[0-9a-fA-F]{2}/g),
      n_suspicious_words_path: countWords(afterHost.toLowerCase()),
      has_double_slash_path: Number(p.path.includes("//")),
      has_fragment: Number(Boolean(p.fragment)),
      // whole link, read without scheme and "www."
      url_length: coreLength,
      n_dots_url: countText(core, "."),
      digit_ratio_url: ratio(digitsUrl, coreLength),
      special_ratio_url: ratio(coreLength - digitsUrl - lettersUrl, coreLength),
      url_entropy: entropy(core),
      has_at_symbol: Number(core.includes("@")),
    };
    return { features: features, parts: p, pieces: pieces(p.url) };
  }

  // ---------- where in the host name the counted things are ----------

  var ONE_DIGIT = new RegExp("^(?:" + DIGIT.source + ")$", "u");

  // What the host features counted, as places in the host name. The page uses them to show a
  // measurement on the letters of the link. Every place is counted in characters of the host as the
  // features read it (lower case, without "www."), from 0; a pair is [first, one past the last].
  //   digits, hyphens   the place of every digit and of every hyphen
  //   words             a pair for every word of the list that occurs, such as "login"
  //   longest           the longest part between two dots (the first one, when several are as long)
  //   punycode          a pair for every "xn--" at the start of a part
  //   subdomains        a pair for every part in front of the registered name
  //   domain, suffix    the registered name, and the ending without its first dot
  //   lastLabel         the last part of the ending: what tld_is_legacy and tld_is_country look at
  // tests/test_site.py checks that every one of them is as long, or as many, as its feature says.
  function hostMarks(url) {
    var p = parseUrl(url);
    var bare = p.host.startsWith("www.") ? p.host.slice(4) : p.host;
    var all = chars(bare);
    var marks = { host: bare, length: all.length, digits: [], hyphens: [], words: [], longest: null, punycode: [],
                  subdomains: [], domain: null, suffix: null, lastLabel: null, isIp: isIpHost(bare) };

    // JavaScript finds text by UTF-16 unit; the page counts characters.
    var characterAt = [], unit = 0;
    all.forEach(function (ch, index) {
      for (var k = 0; k < ch.length; k++) characterAt[unit + k] = index;
      unit += ch.length;
    });
    characterAt[unit] = all.length;
    function pair(from, to) { return [characterAt[from], characterAt[to]]; }

    all.forEach(function (ch, index) {
      if (ONE_DIGIT.test(ch)) marks.digits.push(index);
      if (ch === "-") marks.hyphens.push(index);
    });
    SUSPICIOUS_WORDS.forEach(function (word) {                 // found the way str.count() counts: left to right, no overlap
      for (var at = bare.indexOf(word); at !== -1; at = bare.indexOf(word, at + word.length)) marks.words.push(pair(at, at + word.length));
    });
    marks.words.sort(function (a, b) { return a[0] - b[0]; });

    var most = 0, from = 0;
    (marks.isIp ? [bare] : bare.split(".")).forEach(function (label) {
      if (length(label) > most) {
        most = length(label);
        marks.longest = pair(from, from + label.length);
      }
      if (!marks.isIp && label.startsWith("xn--")) marks.punycode.push(pair(from, from + 4));
      from += label.length + 1;
    });

    if (marks.isIp) {
      marks.domain = [0, all.length];                          // domain_length of an address is its whole length
      return marks;
    }
    var split = splitHost(bare), subdomain = split[0], domain = split[1], suffix = split[2];
    if (split.filter(Boolean).join(".").length !== bare.length) {      // cannot happen for a host that checkUrl accepts
      marks.domain = [0, all.length];
      return marks;
    }
    from = 0;
    subdomain.split(".").forEach(function (label) {
      if (label) marks.subdomains.push(pair(from, from + label.length));
      from += label.length + 1;
    });
    var domainFrom = subdomain ? subdomain.length + 1 : 0;
    marks.domain = pair(domainFrom, domainFrom + domain.length);
    if (suffix) {
      marks.suffix = pair(bare.length - suffix.length, bare.length);
      var last = suffix.split(".").pop();
      marks.lastLabel = pair(bare.length - last.length, bare.length);
    }
    return marks;
  }

  // ---------- is this a link at all? ----------

  var TYPED_SCHEME = /^([a-z][a-z0-9+.\-]*):\/\//i;
  var WEB_SCHEMES = ["http", "https", "hxxp", "hxxps"];        // hxxp is how a defanged link is written
  var OTHER_KIND = /^(mailto|javascript|data|tel|sms|file):/i;
  var PY_SPACE_INSIDE = new RegExp("[" + PY_SPACE + "]");
  var ONLY_DIGITS = new RegExp("^(?:" + DIGIT.source + ")+$", "u");     // str.isdigit()

  // The same check as check_url() in src/model.py. The model would give a number for any text at all,
  // so the page refuses text that is not a web link. Returns { url, problem, detail }: the normalised
  // link and an empty problem, or an empty link and one of these words:
  //   "empty"  "long"  "spaces"  "scheme" (detail: the scheme)  "kind"  "nohost"  "number"  "nolink"
  function checkUrl(typed) {
    function refuse(problem, detail) { return { url: "", problem: problem, detail: detail || "" }; }
    var text = String(typed).replace(PY_STRIP, "");
    if (!text) return refuse("empty");
    if (length(text) > MODEL.maxUrlLength) return refuse("long");
    if (PY_SPACE_INSIDE.test(text)) return refuse("spaces");
    var scheme = TYPED_SCHEME.exec(text);
    if (scheme && WEB_SCHEMES.indexOf(scheme[1].toLowerCase()) === -1) return refuse("scheme", scheme[1].toLowerCase());
    if (OTHER_KIND.test(text)) return refuse("kind");
    var url = normaliseUrl(text);
    var host = parseUrl(url).host;
    var bare = host.startsWith("www.") ? host.slice(4) : host;
    if (!bare) return refuse("nohost");
    if (isIpHost(bare)) {
      if (ONLY_DIGITS.test(bare) && !scheme) return refuse("number");      // "42" would be read as an IP address
    } else {
      var labels = bare.split(".");
      var ending = labels[labels.length - 1];
      var endingIsFine = ending.startsWith("xn--") || (length(ending) >= 2 && ONLY_LETTERS.test(ending));
      if (labels.length < 2 || !labels.every(Boolean) || !endingIsFine) return refuse("nolink");
    }
    return { url: url, problem: "", detail: "" };
  }

  // ---------- the models ----------

  // P(phishing) from one of the models in model.js ("main", "first" or "all"), and what each feature added.
  // Counts, lengths and ratios are prepared as in the notebook: log(1 + value), then standardised.
  function score(modelName, features) {
    var model = MODEL[modelName];
    var total = model.intercept;
    var pushes = model.features.map(function (feature) {
      var value = features[feature.name];
      var prepared = feature.flag ? value : (Math.log1p(value) - feature.mean) / feature.scale;
      total += feature.weight * prepared;
      return { name: feature.name, flag: feature.flag, value: value, push: feature.weight * prepared };
    });
    return { probability: 1 / (1 + Math.exp(-total)), pushes: pushes };
  }

  window.PhishFeatures = {
    normaliseUrl: normaliseUrl,
    parseUrl: parseUrl,
    extractFeatures: extractFeatures,
    segments: segments,
    hostMarks: hostMarks,
    checkUrl: checkUrl,
    score: score,
    threshold: MODEL.threshold,
    scoreBands: MODEL.scoreBands,
    // Does the model of the page read whether a port is written? The first model did; the retrained one does not.
    readsPort: MODEL.main.features.some(function (feature) { return feature.name === "has_port"; }),
  };
})();
