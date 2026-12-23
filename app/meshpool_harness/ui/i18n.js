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
  // ltr: a file name, path, command or cost inside a sentence keeps its own left to right order (Unicode isolates, so it
  // works in plain text and in HTML). English needs none.
  const ltr = s => lang === "ar" && s !== "" && s != null ? "\u2066" + String(s).replace(/[\u202a-\u202e\u2066-\u2069]/g, "") + "\u2069" : String(s ?? "");
  /* TW(prefix, text): a sentence the server or an agent wrote (an approval title, an error), in the chosen language. The
     English strings under `prefix` are the patterns and their order in en.json is the order they are tried; {name} is a
     part that changes and is kept as it is, left to right. {say..} is itself a sentence with a string: without one the
     pattern does not count, so a title is never half understood. {may..} is one or more parts, translated where they can be, and {num..} is a number, a date or a time.
     No pattern: null, and the caller says so. In English the text itself comes back. */
  const books = {};
  const book = p => books[p] ||= Object.keys(S.en || {}).filter(k => k.startsWith(p)).map(k => {
    const names = [];
    const rx = S.en[k].split(/\{(\w+)\}/).map((x, i) => i % 2 ? (names.push(x), x.startsWith("num") ? "([\\d.:-]+)" : "(.+?)") : x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("");
    return [k, new RegExp("^" + rx + "$", "s"), names];
  });
  const and = s => s.replace(/(\.\w{1,5}) and (?=\S)/g, "$1 " + t("say.and") + " ").replace(/ and more$/, " " + t("say.and_more"));
  function tw(p, text) {
    const s = String(text ?? "");
    if (lang === "en") return s;
    for (const [k, rx, names] of book(p)) {
      const m = rx.exec(s); if (!m) continue;
      const v = {};
      if (names.every((n, i) => {
        const x = m[i + 1];
        v[n] = n.startsWith("say") ? tw(p, x) ?? tw(p, x[0].toUpperCase() + x.slice(1)) : n.startsWith("may") ? may(p, x) : ltr(and(x));
        return v[n] !== null;
      })) return t(k, v);
    }
    return null;
  }
  const may = (p, x) => tw(p, x) ?? (/; |, (?=\d+ \w+$)/.test(x) ? x.split(/; |, (?=\d+ \w+$)/).map(y => tw(p, y) ?? ltr(y)).join("\u060c ") : ltr(x));
  window.t = t; window.T = t; window.TW = tw; window.ltr = ltr; window.MP_LANG = lang;
  const de = document.documentElement;
  de.lang = lang; de.dir = lang === "ar" ? "rtl" : "ltr";
})();
