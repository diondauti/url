// Written by src/export_site.py. Do not edit by hand.
// How the model of the page ("main" in model.js) scored the links we collected ourselves (section 10 of the
// notebook). The scale from 0 to 1 is cut into steps of 0.02. For each step: how many legitimate and how many
// phishing links scored from its lower end up to, but not including, its upper end. The last step also holds
// a score of exactly 1. An alarm level of k x 0.02 flags the links of step k and of every step above it.
window.PHISH_SCORES = {
 "step": 0.02,
 "legitimate": [0, 0, 3, 7, 20, 21, 101, 159, 296, 149, 135, 81, 35, 27, 37, 32, 54, 33, 48, 25, 42, 19, 6, 18, 12, 15, 2, 6, 11, 7, 3, 1, 10, 4, 10, 11, 18, 7, 3, 0, 0, 1, 1, 3, 3, 0, 0, 0, 0, 0],
 "phishing": [0, 0, 0, 0, 0, 2, 9, 33, 93, 88, 88, 71, 55, 66, 42, 51, 48, 31, 50, 43, 51, 38, 52, 48, 30, 50, 36, 57, 37, 41, 37, 30, 31, 34, 39, 58, 63, 91, 81, 88, 99, 74, 83, 101, 61, 89, 96, 219, 247, 723]
};
