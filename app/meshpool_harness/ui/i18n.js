/* Strings: T(key, vars) looks the key up in the chosen language, then in English, then returns the key. {name} in a
   string is replaced from vars. The server puts window.MP_STRINGS = {lang, en, cur} in front of this file, so the
   strings are there before any other script runs. T is the name used at call sites because many scripts use t as a
   local variable. */
(function () {
  const S = window.MP_STRINGS || {lang: "en", en: {}, cur: {}};
  const lang = S.lang === "ar" ? "ar" : "en";
  function t(key, vars) {
    let s = S.cur && S.cur[key];
    if (typeof s !== "string") s = S.en && S.en[key];
    if (typeof s !== "string") s = key;
    if (vars) s = s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
    return s;
  }
  window.t = t; window.T = t; window.MP_LANG = lang;
  const de = document.documentElement;
  de.lang = lang; de.dir = lang === "ar" ? "rtl" : "ltr";
})();
