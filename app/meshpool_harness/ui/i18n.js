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
  const and = s => s.replace(/(\.\w{1,5}) and (?=\d+ |[^.]*\.\w{1,5}(?:$|[\s,]))/g, "$1 " + t("say.and") + " ").replace(/ and more$/, " " + t("say.and_more"));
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
  /* SAY(parts): a text Python made, as meshpool_harness/said.py sends it, in the chosen language. A part is a text as it is
     (what a file says), or [key, values]: a number is 1,234, a text a name that keeps its order, a list names with commas,
     {say} a sentence or a counted word inside this one. A key with .one, .two, .few, .many and .other is chosen by n.
     In Arabic a part starts with a right-to-left mark, so its line runs that way below a line of English from the file.
     SAID(o): o with each field that came with its parts ("note" with "note_say") in the chosen language. */
  const form = new Intl.PluralRules(lang), has = k => k in (S.cur || {}) || k in (S.en || {});
  const value = x => typeof x === "number" ? x.toLocaleString("en-US") : Array.isArray(x) ? x.map(y => typeof y === "string" && lang === "ar" ? "\u2068" + y + "\u2069" : value(y)).join(t("say.list"))
    : x && x.say ? say(x.say) : ltr(x);
  const say = (parts, mark = "") => parts.map(p => {
    if (typeof p === "string") return p;
    const [k, v] = p, one = `${k}.${form.select(v.n)}`, key = has(one) ? one : has(k + ".other") ? k + ".other" : k;
    return mark + t(key, Object.fromEntries(Object.entries(v).map(([n, x]) => [n, value(x)])));
  }).join("");
  const said = o => { for (const k in o) if (k.endsWith("_say") && Array.isArray(o[k])) o[k.slice(0, -4)] = SAY(o[k]); return o; };
  window.SAY = parts => say(parts, lang === "ar" ? "\u200f" : ""); window.SAID = said;
  window.t = t; window.T = t; window.TW = tw; window.ltr = ltr; window.MP_LANG = lang;
  const de = document.documentElement;
  de.lang = lang; de.dir = lang === "ar" ? "rtl" : "ltr";
})();
