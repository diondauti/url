// Written by src/export_site.py. Do not edit by hand.
// Three logistic regressions of the notebook as plain numbers. For each feature: its weight and, for counts,
// lengths and ratios, the mean and scale of log(1 + value) in the training set. Flags (0 or 1) are used as they are.
// P(phishing) = 1 / (1 + exp(-(intercept + sum of weight * prepared value))). 1 = phishing, 0 = legitimate.
// main: the model the page uses (section 11 of the notebook: 14 features of the host name, two datasets).
// first: the first model (15 features of the host name, PhiUSIIL only). all: 35 features, PhiUSIIL only.
// scoreBands: of the held-out test links whose main-model score fell in a band, the share that was phishing.
// maxUrlLength: the longest text the page accepts as one link, as in src/model.py.
window.PHISH_MODEL = {
 "threshold": 0.5,
 "trainedOn": "78,678 URLs: 40,000 of PhiUSIIL and 38,678 of the second dataset",
 "maxUrlLength": 2000,
 "scoreBands": [
  {
   "from": 0.0,
   "to": 0.2,
   "urls": 5313,
   "phishingShare": 0.1007
  },
  {
   "from": 0.2,
   "to": 0.4,
   "urls": 6011,
   "phishingShare": 0.2793
  },
  {
   "from": 0.4,
   "to": 0.6,
   "urls": 2573,
   "phishingShare": 0.4594
  },
  {
   "from": 0.6,
   "to": 0.8,
   "urls": 2827,
   "phishingShare": 0.7333
  },
  {
   "from": 0.8,
   "to": 1.0,
   "urls": 4257,
   "phishingShare": 0.9446
  }
 ],
 "suspiciousWords": [
  "login",
  "signin",
  "verify",
  "secure",
  "account",
  "update",
  "confirm",
  "password",
  "bank",
  "wallet",
  "payment",
  "billing",
  "support",
  "recover",
  "unlock",
  "webscr"
 ],
 "legacyTlds": [
  "com",
  "edu",
  "gov",
  "int",
  "mil",
  "net",
  "org"
 ],
 "main": {
  "intercept": 2.1187484869854205,
  "features": [
   {
    "name": "host_length",
    "weight": 1.3127181370801133,
    "flag": false,
    "mean": 2.8455389417883126,
    "scale": 0.4729965292965888
   },
   {
    "name": "domain_length",
    "weight": -0.02342709319501141,
    "flag": false,
    "mean": 2.1821078921692014,
    "scale": 0.47162553848337657
   },
   {
    "name": "tld_length",
    "weight": -0.48355565898855235,
    "flag": false,
    "mean": 1.3777998712510173,
    "scale": 0.21287061463221124
   },
   {
    "name": "n_subdomains",
    "weight": 0.0027593895492816645,
    "flag": false,
    "mean": 0.2854425816826479,
    "scale": 0.40442221602989276
   },
   {
    "name": "longest_host_label",
    "weight": -0.8305225608569246,
    "flag": false,
    "mean": 2.3562183970516983,
    "scale": 0.509278405575382
   },
   {
    "name": "n_hyphens_host",
    "weight": 0.30820181122910123,
    "flag": false,
    "mean": 0.1672644263786415,
    "scale": 0.3640288845382827
   },
   {
    "name": "n_digits_host",
    "weight": -0.6779275304589887,
    "flag": false,
    "mean": 0.32074305120149194,
    "scale": 0.7323535308125714
   },
   {
    "name": "digit_ratio_host",
    "weight": 0.9164126693506074,
    "flag": false,
    "mean": 0.03462502053741876,
    "scale": 0.08920098448344843
   },
   {
    "name": "host_entropy",
    "weight": 0.2542327068242111,
    "flag": false,
    "mean": 1.473741463116619,
    "scale": 0.11115800246894428
   },
   {
    "name": "n_suspicious_words_host",
    "weight": 0.045615878738904415,
    "flag": false,
    "mean": 0.016966212929859097,
    "scale": 0.1103359913817118
   },
   {
    "name": "host_is_ip",
    "weight": 0.2420593562683812,
    "flag": true
   },
   {
    "name": "has_punycode",
    "weight": 5.163178870893176,
    "flag": true
   },
   {
    "name": "tld_is_legacy",
    "weight": -2.85273186765531,
    "flag": true
   },
   {
    "name": "tld_is_country",
    "weight": -2.1508307392145425,
    "flag": true
   }
  ]
 },
 "first": {
  "intercept": 2.5376978777448462,
  "features": [
   {
    "name": "host_length",
    "weight": 0.1516901524051147,
    "flag": false,
    "mean": 2.8723915501916832,
    "scale": 0.42729769163313197
   },
   {
    "name": "domain_length",
    "weight": 0.07999878350564102,
    "flag": false,
    "mean": 2.3139681264351806,
    "scale": 0.4545192962719066
   },
   {
    "name": "tld_length",
    "weight": -0.45792559956416334,
    "flag": false,
    "mean": 1.3784929981979235,
    "scale": 0.22881348087772674
   },
   {
    "name": "n_subdomains",
    "weight": 1.4767359030564169,
    "flag": false,
    "mean": 0.19845431721177587,
    "scale": 0.36296510093649414
   },
   {
    "name": "longest_host_label",
    "weight": -0.16491818525192742,
    "flag": false,
    "mean": 2.45162975219443,
    "scale": 0.477484668270425
   },
   {
    "name": "n_hyphens_host",
    "weight": 0.41195958306771036,
    "flag": false,
    "mean": 0.15664699004848834,
    "scale": 0.36457452393298057
   },
   {
    "name": "n_digits_host",
    "weight": 0.9256363092139945,
    "flag": false,
    "mean": 0.2651631674073588,
    "scale": 0.6578960367224569
   },
   {
    "name": "digit_ratio_host",
    "weight": 0.05372596686141836,
    "flag": false,
    "mean": 0.029007931466351715,
    "scale": 0.08209548696468232
   },
   {
    "name": "host_entropy",
    "weight": -0.05508405894040847,
    "flag": false,
    "mean": 1.4815613745430427,
    "scale": 0.09855968098058161
   },
   {
    "name": "n_suspicious_words_host",
    "weight": 0.24520974397730072,
    "flag": false,
    "mean": 0.014735718365854095,
    "scale": 0.1034548835894027
   },
   {
    "name": "host_is_ip",
    "weight": 0.013976938908112134,
    "flag": true
   },
   {
    "name": "has_port",
    "weight": 0.03151870032936989,
    "flag": true
   },
   {
    "name": "has_punycode",
    "weight": 0.06756173240195834,
    "flag": true
   },
   {
    "name": "tld_is_legacy",
    "weight": -2.611476526857329,
    "flag": true
   },
   {
    "name": "tld_is_country",
    "weight": -2.419828340532748,
    "flag": true
   }
  ]
 },
 "all": {
  "intercept": 31.464498743588827,
  "features": [
   {
    "name": "is_https",
    "weight": -15.719284404732262,
    "flag": true
   },
   {
    "name": "has_www",
    "weight": -14.529615096539223,
    "flag": true
   },
   {
    "name": "host_length",
    "weight": -0.9765118077636429,
    "flag": false,
    "mean": 2.8723915501916832,
    "scale": 0.42729769163313197
   },
   {
    "name": "domain_length",
    "weight": 0.26173797341011634,
    "flag": false,
    "mean": 2.3139681264351806,
    "scale": 0.4545192962719066
   },
   {
    "name": "tld_length",
    "weight": -0.9288863377630555,
    "flag": false,
    "mean": 1.3784929981979235,
    "scale": 0.22881348087772674
   },
   {
    "name": "n_subdomains",
    "weight": -0.2882861852083161,
    "flag": false,
    "mean": 0.19845431721177587,
    "scale": 0.36296510093649414
   },
   {
    "name": "longest_host_label",
    "weight": 0.007867560305340082,
    "flag": false,
    "mean": 2.45162975219443,
    "scale": 0.477484668270425
   },
   {
    "name": "n_hyphens_host",
    "weight": 1.2030757799920926,
    "flag": false,
    "mean": 0.15664699004848834,
    "scale": 0.36457452393298057
   },
   {
    "name": "n_digits_host",
    "weight": -0.18159726600162313,
    "flag": false,
    "mean": 0.2651631674073588,
    "scale": 0.6578960367224569
   },
   {
    "name": "digit_ratio_host",
    "weight": 0.559516964132216,
    "flag": false,
    "mean": 0.029007931466351715,
    "scale": 0.08209548696468232
   },
   {
    "name": "host_entropy",
    "weight": -1.1259067200790294,
    "flag": false,
    "mean": 1.4815613745430427,
    "scale": 0.09855968098058161
   },
   {
    "name": "n_suspicious_words_host",
    "weight": 0.35730061496728516,
    "flag": false,
    "mean": 0.014735718365854095,
    "scale": 0.1034548835894027
   },
   {
    "name": "host_is_ip",
    "weight": 0.5012428683263098,
    "flag": true
   },
   {
    "name": "has_port",
    "weight": 0.0014827710098990375,
    "flag": true
   },
   {
    "name": "has_punycode",
    "weight": 1.5110848014288285,
    "flag": true
   },
   {
    "name": "tld_is_legacy",
    "weight": -3.659051723751005,
    "flag": true
   },
   {
    "name": "tld_is_country",
    "weight": -4.862045812800893,
    "flag": true
   },
   {
    "name": "has_path",
    "weight": 5.356021988651808,
    "flag": true
   },
   {
    "name": "path_length",
    "weight": 0.8500748726778462,
    "flag": false,
    "mean": 0.373696813525867,
    "scale": 1.0546103583006712
   },
   {
    "name": "n_path_segments",
    "weight": 1.338851392823344,
    "flag": false,
    "mean": 0.12801975875410412,
    "scale": 0.3716961544259629
   },
   {
    "name": "longest_path_token",
    "weight": 1.8098341401952067,
    "flag": false,
    "mean": 0.3244892196801635,
    "scale": 0.9226851224386733
   },
   {
    "name": "digit_ratio_path",
    "weight": -1.4997526157799987,
    "flag": false,
    "mean": 0.01286658643295211,
    "scale": 0.05605203152731467
   },
   {
    "name": "has_query",
    "weight": 1.1644199258926349,
    "flag": true
   },
   {
    "name": "query_length",
    "weight": 0.46396587722072546,
    "flag": false,
    "mean": 0.09831631190857974,
    "scale": 0.6272378659358078
   },
   {
    "name": "n_query_params",
    "weight": 0.2481005994479062,
    "flag": false,
    "mean": 0.0274479569031251,
    "scale": 0.18362497228511684
   },
   {
    "name": "n_percent_encoded",
    "weight": -0.5288162753905993,
    "flag": false,
    "mean": 0.006082185911995379,
    "scale": 0.10926658633977841
   },
   {
    "name": "n_suspicious_words_path",
    "weight": -0.6745314997429367,
    "flag": false,
    "mean": 0.015569495202338657,
    "scale": 0.12059569139357558
   },
   {
    "name": "has_double_slash_path",
    "weight": 0.012973858503435357,
    "flag": true
   },
   {
    "name": "has_fragment",
    "weight": 2.0961187148470484,
    "flag": true
   },
   {
    "name": "url_length",
    "weight": 0.7566802692787331,
    "flag": false,
    "mean": 2.9993629045403227,
    "scale": 0.5893980784159037
   },
   {
    "name": "n_dots_url",
    "weight": 2.7607625797366317,
    "flag": false,
    "mean": 0.8733198726662349,
    "scale": 0.2776559843117512
   },
   {
    "name": "digit_ratio_url",
    "weight": 0.6130523174588224,
    "flag": false,
    "mean": 0.03379848697788185,
    "scale": 0.08049991051585717
   },
   {
    "name": "special_ratio_url",
    "weight": -0.914305802449938,
    "flag": false,
    "mean": 0.09151742323151027,
    "scale": 0.037134847033511796
   },
   {
    "name": "url_entropy",
    "weight": 1.1787629532385129,
    "flag": false,
    "mean": 1.5031945137587104,
    "scale": 0.11213538004434467
   },
   {
    "name": "has_at_symbol",
    "weight": 0.16693930254816658,
    "flag": true
   }
  ]
 }
};
