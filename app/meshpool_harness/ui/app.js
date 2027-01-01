/* Meshpool desktop UI. Plain JS, no build step. Talks to the local server (server.py) with the per-launch token. */
"use strict";
const MP = window.MP || {token: "", desktop: false};
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
// The one escaping helper for text put into HTML: every page and module uses it (window.meshEsc for the modules).
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
window.meshEsc = esc;
const fmt = n => Number(n || 0).toLocaleString("en-US");
const isMac = /Mac/i.test(navigator.platform || navigator.userAgent);
const MOD = isMac ? "⌘" : "Ctrl+";
// The route chip's menu: pick the harness for this chat (applies from the next message).
const ROUTES = [["chat", "Chat", "Quick answers, rewrites, questions"], ["research", "Research", "Sourced answers from the web"],
  ["data", "Data", "Analyse files and numbers"], ["docs", "Documents", "Word, Excel, PowerPoint, PDF"],
  ["code.debug", "Debug", "Find and fix what is broken"], ["code.build", "Build", "Write new code"],
  ["code.review", "Review", "Review changes, no edits"], ["code.refactor", "Refactor", "Restructure without changing behaviour"],
  ["code.test", "Tests", "Write and run tests"], ["code.terminal", "Terminal", "Install, configure, deploy"],
  ["browser", "Browser", "Websites, forms, sign-ins"], ["automation", "Automation", "Scheduled and repeating work"]];
function routeMenu(anchor) {
  { const old = document.querySelector(".routemenu"); if (old) { if (old._close) old._close(); else old.remove(); } }   // its listener goes too
  const m = document.createElement("div"); m.className = "routemenu"; m.setAttribute("role", "menu");
  m.innerHTML = ROUTES.map(([id, name, d]) => `<button role="menuitem" data-spec="${id}"><b>${name}</b><small>${d}</small></button>`).join("");
  anchor.appendChild(m);
  const shut = () => { m.remove(); document.removeEventListener("mousedown", close); };
  const close = e => { if (!m.contains(e.target)) shut(); };
  m._close = shut;
  setTimeout(() => { if (m.isConnected) document.addEventListener("mousedown", close); }, 0);
  m.addEventListener("keydown", e => { if (e.key === "Escape") shut(); });
  m.addEventListener("mousemove", e => { const b = e.target.closest("button"); if (b && document.activeElement !== b) b.focus({preventScroll: true}); });
  m.querySelectorAll("button").forEach(b => b.onclick = async () => {
    shut();
    const c = S.cur; if (!c) return;
    try { await post(`/api/agent/${c.id}/route`, {spec: b.dataset.spec, since: 1e9}); clearTimeout(c.pollT); poll(); }
    catch (e) { toast(e.message); }
  });
  m.querySelector("button")?.focus();
}
// One cost format (below). One duration format: "<1 s",
// "42 s", "3 min 45 s", "1 h 5 min" (receipts.py writes the same).
// "Summarized 12 earlier messages so the task can keep going." (agent/core.py) in the words of the chat.
// A note's details hold nothing technical: a line that names a folder of saved copies (a checkpoint path) is left out.
const plainDetail = t => String(t || "").split("\n").filter(l => !/[\/\\]checkpoints[\/\\]/.test(l)).join("\n").trim();
const plainStatus = t => /^Making .{1,20} for about \$/.test(t) ? TW("pic.", t) ?? t : String(t || "").replace(/^Summarized \d+ earlier messages so the task can keep going( \(from the log only\))?\.$/, "Made room to keep going: the earlier steps are now a short summary.").replace(/^Noted for next time:/, T("note.noted")).replace(/^Waiting: the model is busy with other requests right now\. Yours starts as soon as there is room\.$/, T("wait.gate"));
// Every account and billing link goes to the meshpool account sign-in (U-S1); a new user's "No key yet?" goes
// to sign-up (MP_SIGNUP, U-OB1). Never to the chat site.
const ACCOUNT_URL = "https://meshpool.ai/auth/signin";
// One money format (core/usage.py fmt_usd, receipts.py fmt_cost): two decimals from one cent up, and under a cent
// enough digits to read the amount back ("$0.0021"), never "$0.00" for a real amount. USD. Six decimals first, as a
// cost is recorded: a reply's recorded cost and the chat's plain sum of the same calls then read the same.
function fmtCost(x) {
  x = Number(x) || 0; const sign = x < 0 ? "-" : "", v = Number(Math.abs(x).toFixed(6)) || Math.abs(x);
  if (!(v > 0)) return "$0.00";
  if (v >= 0.01) return sign + "$" + v.toFixed(2).replace(/\B(?=(\d{3})+\.)/g, ",");
  const dec = Math.min(8, Math.max(4, 1 - Math.floor(Math.log10(v))));
  let t = v.toFixed(dec).replace(/0+$/, ""); const frac = t.split(".")[1] || "";
  if (frac.length < 2) t += "0".repeat(2 - frac.length);
  return sign + "$" + t;
}
// Copy works where the system clipboard is refused too (an app window without that permission): "Could not copy." under a
// plain answer looked like a broken button. The old way copies a selected, hidden text.
(() => {
  const byHand = t => new Promise((ok, no) => {
    const at = document.activeElement, x = document.createElement("textarea");
    x.value = String(t); x.style.cssText = "position:fixed;opacity:0;inset:0 auto auto 0"; document.body.append(x); x.select();
    let done = false; try { done = document.execCommand("copy"); } catch (e) { done = false; }
    x.remove(); at?.focus?.({preventScroll: true}); done ? ok() : no(new Error("copy"));
  });
  const c = navigator.clipboard, real = c?.writeText?.bind(c);
  try { if (c) c.writeText = t => real(t).catch(() => byHand(t)); else Object.defineProperty(navigator, "clipboard", {value: {writeText: byHand}, configurable: true}); } catch (e) { /* the browser's own stays */ }
})();
function fmtDur(s) {
  s = Number(s); if (!(s >= 0)) return ""; if (s < 1) return "<" + T("busy.sec", {n: 1});
  s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), sec = s % 60, S_ = () => T("busy.sec", {n: sec}), M_ = () => T("busy.min", {n: m});
  return s < 60 ? S_() : h ? `${T("dur.h", {n: h})} ${M_()}` : M_() + (sec ? " " + S_() : "");
}
function ago(t) {
  if (typeof t === "string") t = isNaN(Number(t)) ? Date.parse(t) / 1000 : Number(t);   // ISO or numeric text
  if (!t || isNaN(t)) return "";
  if (t > 1e12) t = t / 1000;                                                           // milliseconds
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 60) return "now"; if (s < 3600) return Math.floor(s / 60) + "m"; if (s < 86400) return Math.floor(s / 3600) + "h";
  if (s < 86400 * 7) return Math.floor(s / 86400) + "d"; return new Date(t * 1000).toLocaleDateString(undefined, {month: "short", day: "numeric"});
}
// Paths as people read them: ~/Documents/report instead of /Users/name/Documents/report.
// Paths inside the project become buttons that open the file in Meshpool.
// A picture a reply names that is not there shows nothing: its button goes. An "error" event does not bubble, so
// this listens in the capture phase (no inline onerror: the page allows no inline script).
// The address of a picture that did not load is remembered (REPLY_IMG_BAD): a reply that streams is drawn again every
// frame, and a picture removed on its error came back at the next frame, asked for the file again and flickered.
// A Markdown picture that did not load says its name in words instead of a broken-image icon.
const REPLY_IMG_BAD = new Set();
document.addEventListener("error", e => {
  const t = e.target; if (!t || !t.classList || !(t.classList.contains("rimg") || t.classList.contains("mdimg"))) return;
  REPLY_IMG_BAD.add(t.getAttribute("src"));
  if (t.classList.contains("rimg")) { t.parentNode?.remove(); return; }
  const s = document.createElement("span"); s.className = "mdimgx"; s.textContent = t.alt || t.dataset.p || ""; t.replaceWith(s);
}, true);
const IMG_EXT_RX = /\.(png|jpe?g|gif|webp|svg)$/i;
const unesc = s => String(s ?? "").replace(/&(amp|lt|gt|quot|#39);/g, (m, k) => ({amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'"}[k]));
// The address of a picture in the chat's folder, through the token-checked /raw route. v= is the turn: a chart the
// agent saved again under the same name showed the old picture in the new reply (the browser keeps a picture it has
// drawn by its address, whatever the server says about caching).
function rawImgSrc(root, rel) {
  const v = typeof S !== "undefined" && S.cur ? Number(S.cur.turn) || 0 : 0;
  return `/raw?t=${encodeURIComponent((window.MP && MP.token) || "")}&root=${encodeURIComponent(root)}&path=${encodeURIComponent(rel)}&v=${v}`;
}
function linkFiles(html) {
  const root = String(curRoot() || "").replace(/[\\/]+$/, ""); if (!root) return html;
  // Either separator matches the folder's own: on Windows a reply writes C:/Users/... as often as C:\Users\...
  const rootRx = esc(root).split(/[\\/]/).map(x => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[\\\\/]");
  const rx = new RegExp(rootRx + "[\\\\/]([^\\n<\"'`)]+?\\.(?:docx|doc|xlsx|xls|pptx|ppt|odt|odp|ods|pdf|csv|tsv|md|html|htm|txt|png|jpe?g|gif|webp|svg|py|js|ts|json)(?![\\w]))", "g");
  const tok = (window.MP && MP.token) || "";
  // The button is the file's name (a person does not need "Meshpool outputs/2026/q3/..."): the whole path is its tooltip.
  // rel is HTML text here: it is unescaped for the address (a name with "&" or an apostrophe) and kept as is in attributes.
  const link = (m, rel) => { rel = rel.replace(/\\/g, "/"); const src = rawImgSrc(root, unesc(rel));
    return `<button class="flink" data-open="${rel}" title="Preview ${rel}">${ICON.files}${rel.split("/").pop()}</button>` +
    (IMG_EXT_RX.test(rel) && tok && !REPLY_IMG_BAD.has(src) ? `<button class="flink rimgb" data-open="${rel}" title="Open ${rel}"><img class="rimg" loading="lazy" alt="${rel}" src="${esc(src)}"></button>` : ""); };   // a picture the reply names is shown in the reply
  // Only in text between tags, and not in a link's text: a path inside an attribute (a link's address, a diagram's
  // source in data-mermaid) got a button's markup put into it, which cut the attribute short and spilled the rest of
  // the tag onto the page as text.
  let inA = 0;
  return html.split(/(<[^>]*>)/).map((part, i) => {
    if (i % 2) { if (/^<(?:a|button)[\s>]/i.test(part)) inA++; else if (/^<\/(?:a|button)>/i.test(part)) inA = Math.max(0, inA - 1); return part; }
    if (inA) return part;
    // a file in some other temporary folder: its name, and a click opens it from there
    return part.replace(rx, link).replace(TEMP_PATH_RX, (m, a, b) => { const name = a || b; if (!/\.\w{1,6}$/.test(name)) return m; const dir = m.slice(0, m.length - name.length).replace(/[\\/]+$/, ""); return `<button class="flink" data-open="${name}" data-root="${dir}" title="Preview ${name}">${ICON.files}${name}</button>`; });
  }).join("");
}
// Windows: PowerShell, Command Prompt or Git Bash for commands you type; Mac and Linux: your login shell.
function termShellPicker() {
  const sh = S.settings?.shells; if (!sh || Object.keys(sh.shells || {}).length < 2) return `<span style="color:var(--ink-3);font-family:var(--mono)">$</span>`;
  const cur = store("term_shell") || sh.default;
  return `<select id="tshell" aria-label="Shell">${Object.entries(sh.shells).map(([k, v]) => `<option value="${esc(k)}" ${k === cur ? "selected" : ""}>${esc(v)}</option>`).join("")}</select>`;
}
// "deepseek-v4.1-flash" reads as "DeepSeek V4.1 Flash"; unknown ids are tidied the same way.
// A model id carries its provider (providers.py): "chatgpt:gpt-6.1-sol", or no prefix for the key endpoint.
const PROV_PREFIX = ["chatgpt"];
function provOf(id) { const [h, ...r] = String(id || "").split(":"); return r.length && PROV_PREFIX.includes(h) ? h : "key"; }
function bareModel(id) { const p = provOf(id); return p === "key" ? String(id || "") : String(id).slice(p.length + 1); }
// Where a model comes from, in words: "Anthropic" for "anthropic/claude-haiku-4.5", "ChatGPT" for a ChatGPT model.
function modelSource(id, list) {
  if (provOf(id) === "chatgpt") return "ChatGPT";
  const m = (list || []).find(x => (x.id || x) === id) || {}, b = bareModel(id), head = b.includes("/") ? b.split("/")[0] : "";
  return m.provider || (head ? modelName(head) : "your endpoint");
}
function modelLabel(id, list) {                 // the pretty name; where it comes from only when another model shares it
  // F-20: the same model name from two providers or endpoints also shows where it comes from. U-S4: never the raw id
  // ("anthropic/claude-haiku-4.5"), always the pretty name and the source in words.
  const n = modelName(id), same = (list || []).filter(m => modelName(m.id || m) === n);
  if (same.length < 2) return n;
  const label = `${n} · ${modelSource(id, list)}`;
  const twins = same.filter(m => `${modelName(m.id || m)} · ${modelSource(m.id || m, list)}` === label);
  return twins.length > 1 ? `${label} ${twins.findIndex(m => (m.id || m) === id) + 1}` : label;
}
function modelName(id) {
  // N3: the name the server's table gives the model ("meshpool fast", "GPT 6.1 Terra"), else one made from the id
  let row = null; try { row = ((S.models && S.models.models) || []).find(m => m.id === id || m.id === bareModel(id)); } catch (_) { /* before the state exists */ }
  if (row && row.display) return row.display;
  const b = bareModel(id).split("/").pop();
  if (/^meshpool[-_ ]/i.test(b)) return b.toLowerCase().replace(/[-_ ]+/g, " ");     // meshpool's own routers: lowercase
  const known = {deepseek: "DeepSeek", gpt: "GPT", qwen: "Qwen", glm: "GLM", kimi: "Kimi", llama: "Llama", mistral: "Mistral", grok: "Grok", openai: "OpenAI", minimax: "MiniMax", oss: "OSS"};
  return bareModel(id).split("/").pop().split(/[-_ ]+/).map(w => known[w.toLowerCase()] || (/^v?\d/.test(w) ? w.toUpperCase() : w.charAt(0).toUpperCase() + w.slice(1))).join(" ").replace(/(\d) (?=\d)/g, "$1.");
}
// The check's own sentence (settings_api / core/endpoint.explain) already names the cause, the service's words and what
// to do: it is shown as it is. Only a raw network error text, which says nothing to a person, is put in plain words.
function connMsg(d) {
  d = String(d || "").trim();
  if (!d) return "The connection test didn't work, and no reason came back. Check the address and the key, then try again.";
  if (/read operation timed out/i.test(d) && !/urlopen error|refused|resolve|getaddrinfo|ssl|certificate/i.test(d)) return "The endpoint took the connection but didn't answer in time: the gateway is up but isn't serving this key right now. Running tasks wait for it and carry on by themselves. Try the test again in a minute.";
  if (/^HTTP 0\b|urlopen error|\[Errno|getaddrinfo|Name or service not known/i.test(d)) return "Can't reach that address. Check the base URL and your internet connection.";
  return d.length > 400 ? d.slice(0, 399) + "…" : d;
}
function get0(k) { return ((S.settings?.fields || []).find(x => x.key === k) || {}).value; }
function shortPath(p) {
  p = String(p || ""); const h = S.settings?.user_home;
  if (h && (p === h || p.startsWith(h + "/") || p.startsWith(h + "\\"))) p = "~" + p.slice(h.length);
  const parts = p.split(/[\\/]/);
  return p.length > 48 && parts.length > 3 ? "…/" + parts.slice(-2).join("/") : p;
}
// A folder as people read it: the home folder is "Home" and a folder inside it is "Home/Documents/Maya's Flowers"; a path
// outside Home stays whole. No system path pieces ("/Users/maya") in front.
function homePath(p) {
  p = String(p || ""); const h = String(S.settings?.user_home || "").replace(/[\\/]+$/, "");
  if (!h) return p;
  if (p.replace(/[\\/]+$/, "") === h) return "Home";
  return p.startsWith(h + "/") || p.startsWith(h + "\\") ? "Home" + p.slice(h.length).replace(/\\/g, "/") : p;
}
const RES = id => document.getElementById(id) || {className: "", textContent: "", innerHTML: ""};   // results outlive a re-render
// A folder is a non-empty path string. Anything else (an event a handler passed in, or {"isTrusted":true} that an
// earlier version saved when New chat was clicked) means no folder, so a saved bad value cannot break the app again.
const folderOrNone = v => typeof v === "string" ? v : "";
function store(k, v) { try { if (v === undefined) return JSON.parse(localStorage.getItem("mp_" + k)); localStorage.setItem("mp_" + k, JSON.stringify(v)); } catch (e) { return null; } }

/* meshpool was started again while this page stayed open (0.0.52): the page still sent the old key, every request came
   back "forbidden", and "Reconnecting" never did. The page asks for the new key, as a reload would, and goes on: what is
   written in the box and the place in the chat stay. */
let keyAsk = null;
function newKey() {
  return keyAsk || (keyAsk = (async () => {
    try { const m = /window\.MP = \{token: "([^"]+)"/.exec(await (await fetch("/", {cache: "no-store"})).text()); if (!m || m[1] === MP.token) return false; MP.token = m[1]; return true; }
    catch (e) { return false; }
    finally { setTimeout(() => { keyAsk = null; }, 1000); }
  })());
}
async function api(path, opts = {}, again) {
  let r;
  // x-meshpool-chat: the chat on screen. Files dropped into a chat (runs/_uploads/chat-<id>) open only from that chat.
  const chat = (typeof S !== "undefined" && S.cur && S.cur.id) ? {"x-meshpool-chat": String(S.cur.id)} : {};
  try { r = await fetch(path, {...opts, headers: {"X-Meshpool-Token": MP.token, ...chat, ...(opts.body ? {"Content-Type": "application/json"} : {}), ...(opts.headers || {})}}); }
  catch (e) { const er = new Error(T('net.no_answer')); er.down = true; throw er; }
  let j = null, unread = false; try { const t = await r.text(); if (t) j = SAID(JSON.parse(t)); else unread = r.status !== 204; } catch (e) { unread = true; }   /* not JSON */
  if (j && j.inapp && r.ok && typeof showSignIn === "function") { try { showSignIn(j.connectors?.find(c => c.id === (j.id || JSON.parse(opts.body).id))); } catch (e) { /* the page still opened */ } }   // a sign-in page opened inside Meshpool
  if (!r.ok) {
    if (r.status === 403 && (!j || j.error === "forbidden")) { if (!again && await newKey()) return api(path, opts, true); throw new Error(T('net.lost')); }
    if (j && typeof j.error === "string" && j.error.trim()) { const er = new Error(j.error); er.status = r.status; er.data = j; if (typeof j.detail === "string" && j.detail.trim()) er.detail = j.detail; throw er; }   // the server's own plain words; its technical text for a Details toggle
    if (r.status === 404) throw new Error(T('net.unknown_request'));
    throw new Error(T('net.failed', {status: r.status}));
  }
  if (unread) throw new Error(T('net.unreadable'));
  return j;
}
const post = (path, body) => api(path, {method: "POST", body: JSON.stringify(body || {})});
// An error for the page: its plain words, and the technical text (exception, file, module) folded under "Details"
// when the server sent one (errors.friendly_error). Python's own words are never the sentence a person reads.
/* An error line is one sentence and what to do. The server's text also carries where it happened and the service's
   own words, "(HTTP 502 bad gateway from host, model m; the service said: ...)", and a request id, for the terminal
   and for support: in the app those go under Details (polish brief, Phase 4: F10). */
// A failure in the chosen language: strings/en.json holds the server's sentences under err.*; one it does not have stays as written.
// What follows an error for support, "(HTTP 429 at ...)" and the request id, stays as it is after the translated sentence.
const errTail = s => { const all = TW("err.", s); if (all !== null) return all;
  const m = /^(.+?[.])( \(.+\)\.?)?( Request id: \S+)?$/s.exec(s), head = m && (m[2] || m[3]) ? TW("err.", m[1]) : null;
  return head === null ? s : head + [m[2], m[3]].filter(Boolean).map(x => " " + ltr(x.trim())).join(""); };
const errWords = s => errTail(String(s ?? "")).replace(MP_STRINGS.en["signin.ended"], T("signin.ended"));
function splitErrText(t) {
  let s = String(t || ""), more = [];
  const rid = /\s*Request id: ([^\s]+?)\.?\s*$/.exec(s);
  if (rid) { more.push("Request id: " + rid[1]); s = s.slice(0, rid.index); }
  const m = /\s\(((?:HTTP \d{3}|an error event in the reply|[^()]*\banswered without a model reply|[^()]*, model [^()]*:)[^]*)\)\s*$/.exec(s);
  if (m && m.index > 20) { more.unshift(m[1]); s = s.slice(0, m.index); }
  return [s.trim(), more.join("\n")];
}
function errHtml(e, detail) {
  const msg = typeof e === "string" ? e : (e && e.message) || "";
  const more = detail !== undefined ? detail : (e && e.detail) || "";
  return esc(msg) + (more ? ` <details class="notedet"><summary>${T("chat.details")}</summary><div>${esc(more).replace(/\n/g, "<br>")}</div></details>` : "");
}
// "1 skill could not be read: name", with why under Details. Skills, and the Plugins page's skills tab (B2).
// N8: a skill that is used although its front matter is not valid YAML (read line by line) is named too.
function skillProblemsHtml(list) {
  const all = list || [], pb = all.filter(p => !p.loaded), lb = all.filter(p => p.loaded);
  if (!all.length) return "";
  const s = n => n > 1 ? "s" : "";
  const head = [pb.length ? `${pb.length} skill${s(pb.length)} could not be read: ${pb.map(p => p.name).join(", ")}. Chats work without ${pb.length > 1 ? "them" : "it"}. Fix or remove ${pb.length > 1 ? "their" : "its"} SKILL.md.` : "",
    lb.length ? `${lb.length} skill${s(lb.length)} ${lb.length > 1 ? "have" : "has"} front matter that is not valid YAML: ${lb.map(p => p.name).join(", ")}. meshpool read ${lb.length > 1 ? "them" : "it"} line by line. Fix ${lb.length > 1 ? "their" : "its"} SKILL.md.` : ""].filter(Boolean).join(" ");
  return errHtml(head, all.map(p => `${p.path}: ${p.reason}${p.detail ? " (" + p.detail + ")" : ""}`).join("\n"));
}
// Shorten at a word boundary with an ellipsis (the full text stays in the tooltip).
function clip(s, n) { if (s.length <= n) return s; const c = s.slice(0, n); const i = c.lastIndexOf(" "); return (i > n * 0.6 ? c.slice(0, i) : c).replace(/[,;:.]$/, "") + "…"; }

// group: toasts of one cause (one Undo) share a single toast, one line each, so two never stack and cover the page.
// A full temp-folder path in a message is shown as the file's name (plainTemp).
function toast(text, ms = 5000, action, group) {
  text = plainTemp(text);
  let box = $("#toasts"); if (!box) { box = document.createElement("div"); box.id = "toasts"; box.className = "toasts"; box.setAttribute("role", "status"); document.body.appendChild(box);
    if ($("#main")) new ResizeObserver(() => box.childElementCount && placeToasts(box)).observe($("#main")); }      // a panel that opens takes the toast's place: it moves with the chat
  placeToasts(box);
  if (group) {
    const g = [...box.children].find(x => x.dataset.g === group && !x.classList.contains("out"));
    if (g) { const l = document.createElement("div"); l.textContent = text; $(".tl", g).appendChild(l); clearTimeout(g._gone); if (g._gone2) g._gone2(ms); return g; }
  }
  if ([...box.children].some(x => x.firstChild?.nodeValue === text && !x.classList.contains("out"))) return;
  const t = document.createElement("div"); t.className = "toast";
  if (group) { t.dataset.g = group; t.innerHTML = `<div class="tl"><div></div></div>`; $(".tl div", t).textContent = text; } else t.textContent = text;
  box.appendChild(t); t._at = Date.now(); if (action) t.dataset.act = "1";
  { const on = [...box.children].filter(x => !x.classList.contains("out")); if (on.length > 2) dropToast(on.find(x => !x.dataset.act) || on[0]); }
  if (action) { const b = document.createElement("button"); b.className = "tact"; b.textContent = action.label; b.onclick = () => { t.remove(); action.fn(); }; t.appendChild(b); ms = Math.max(ms, 6000); }
  placeToasts(box);
  const gone = () => { t.classList.add("out"); setTimeout(() => t.remove(), 160); };
  t._gone2 = m => { t._gone = setTimeout(gone, Math.max(m, 4000)); };
  if (store("popups") === "keep") { const x = document.createElement("button"); x.className = "tact tx"; x.setAttribute("aria-label", "Dismiss"); x.innerHTML = ICON.x; x.onclick = gone; t.appendChild(x); }
  else t._gone = setTimeout(gone, ms);
  return t;
}
// In the middle of the column, above the message box (0.0.52). In the corner they lay on the Export menu and the preview's bar.
function placeToasts(box) {
  const main = $("#main"), comp = $(".composer-wrap"), modal = $("dialog[open], .modal:not([hidden]), .scrim:not([hidden])");
  const r = main && !modal ? {left: main.offsetLeft, width: main.offsetWidth} : {left: 0, width: innerWidth}, c = comp && !modal && !$("#app.homeview") ? comp.getBoundingClientRect() : null;
  const jump = $(".jumpdown:not([hidden])");
  box.style.left = Math.round(r.left + r.width / 2) + "px"; box.style.maxWidth = Math.min(560, r.width - 32) + "px";      // never wider than the chat it stands in
  box.style.bottom = (c && c.height ? Math.round(innerHeight - c.top) + 12 + (jump && jump.offsetHeight ? 44 : 0) : 24) + "px";
  // the buttons under a reply stay free: a note that would lie on them stands above them
  if (!box.childElementCount) return;
  const b = box.getBoundingClientRect(), hit = $$(".racts010").map(e => e.getBoundingClientRect()).filter(q => q.height && q.top < b.bottom && q.bottom > b.top && q.left < b.right && q.right > b.left);
  const up = hit.length ? b.bottom - Math.min(...hit.map(q => q.top)) + 8 : 0;
  if (up && b.top - up > 56) box.style.bottom = parseFloat(box.style.bottom) + Math.round(up) + "px";
}
function dropToast(t) { if (!t || t.classList.contains("out")) return; clearTimeout(t._gone); t.classList.add("out"); setTimeout(() => t.remove(), 160); }
// A note about the chat being left does not follow into the next one; one with Undo stays its time.
function leaveToasts() { for (const t of $$("#toasts .toast")) if (!t.dataset.act && Date.now() - (t._at || 0) > 1000) dropToast(t); }
// "/tmp/x7f3/Budget.xlsx" reads as "Budget.xlsx": a person does not need the temporary folder in a message.
const TEMP_PATH_RX = /(?:\/private)?\/(?:tmp|var\/tmp|var\/folders)\/(?:[^\s"'`<>()]*\/)?([^\s"'`<>()\/]+)|[A-Za-z]:\\(?:[^\s"'`<>()\\]+\\)*?Temp\\(?:[^\s"'`<>()\\]+\\)*([^\s"'`<>()\\]+)/g;
const plainTemp = s => typeof s === "string" ? s.replace(TEMP_PATH_RX, (m, a, b) => a || b) : s;


/* In-app confirm and prompt: native webviews do not always show window.confirm or window.prompt. */
// Grow the message box with its text. Reading scrollHeight forces a layout of the whole page, so a single short line
// (the common keystroke) skips it, and the rest is done at most once per frame.
let fitRaf = 0;
let fitW = 0;
// Back to its resting size: after a send, on a chat switch, or whenever the text was set without typing.
function resetInput(inp) {
  if (!inp) return;
  if (fitRaf) { cancelAnimationFrame(fitRaf); fitRaf = 0; }
  inp.dataset.hold = ""; inp.dataset.fit = ""; inp.style.height = "";
  fitInput(inp); sendNowOnOff(inp);
}
/* Send now is on only when there is something to send. renderBar leaves the button alone when its own text has not changed. */
function sendNowOnOff(inp) { const ib = $("#intrBtn"); if (ib && !S.stopping) ib.disabled = !inp.value.trim() && !S.attachments.length; }
function fitInput(inp) {
  const v = inp.value;
  if (!fitW && window.ResizeObserver) {                    // the box gets narrower when a side panel opens: refit then too
    fitW = inp.clientWidth || 1;
    new ResizeObserver(() => { const w = inp.clientWidth; if (w && Math.abs(w - fitW) > 2) { fitW = w; inp.dataset.fit = ""; fitInput(inp); } }).observe(inp);
  }
  if (inp.dataset.hold) { inp.dataset.hold = ""; inp.dataset.fit = ""; inp.style.height = "auto"; }     // typing again lets go of the height a sent message held
  if (v.length < 40 && v.indexOf("\n") < 0) { if (inp.dataset.fit !== "1") { inp.dataset.fit = "1"; inp.style.height = ""; } return; }
  inp.dataset.fit = "";
  if (fitRaf) return;
  fitRaf = requestAnimationFrame(() => {
    fitRaf = 0;
    if (!inp.isConnected || !inp.offsetParent) { inp.style.height = ""; return; }   // hidden: measuring now gives a wrong size
    inp.style.height = "auto"; inp.style.height = Math.min(260, Math.max(52, inp.scrollHeight)) + "px";
  });
}
// list: names shown as a short list under the text (the files an Undo will change), each once, at most 8.
function askList(list) {
  const seen = [...new Set((list || []).map(String).filter(Boolean))];
  if (!seen.length) return "";
  return `<ul class="asklist" aria-label="Files">${seen.slice(0, 8).map(x => `<li>${esc(x)}</li>`).join("")}${seen.length > 8 ? `<li class="more">and ${seen.length - 8} more</li>` : ""}</ul>`;
}
function ask({title, text = "", value, ok = "OK", cancel = "Cancel", danger = false, allowEmpty = false, check = "", list = [], required = "", draw, onCancel}) {       // draw(el) fills the text's place; onCancel: only the button itself, not Esc or a click outside
  return new Promise(res => {
    const sc = document.createElement("div"); sc.className = "scrim dlg-scrim";
    const input = value !== undefined;
    sc.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-label="${esc(title)}"><h3>${esc(title)}</h3>${draw ? `<div class="msg-ai" dir="auto"></div>` : text ? `<p>${esc(text)}</p>` : ""}${askList(list)}${input ? `<input id="dlgIn" value="${esc(value)}" spellcheck="false">` : ""}${check ? `<label class="dlgck"><input type="checkbox" id="dlgCk" checked> ${esc(check)}</label>` : ""}<div class="row"><button class="btn" data-a="0">${esc(cancel)}</button><button class="btn ${danger ? "danger" : "primary"}" data-a="1">${esc(ok)}</button></div></div>`;
    document.body.appendChild(sc); draw?.($(".msg-ai", sc));
    const done = v => { sc.remove(); document.removeEventListener("keydown", key, true); res(v); };
    const val = () => check ? {checked: $("#dlgCk", sc).checked} : input ? ($("#dlgIn", sc).value.trim() || (allowEmpty ? "" : null)) : true;
    // required: an empty box says what is missing, inside the dialog, and the dialog stays (qa1-002)
    const submit = () => {
      const v = val();
      if (required && input && !v) {
        let er = $(".dlgerr", sc); if (!er) { er = document.createElement("p"); er.className = "dlgerr"; er.setAttribute("role", "alert"); $("#dlgIn", sc).after(er); }
        er.textContent = required; $("#dlgIn", sc).setAttribute("aria-invalid", "true"); $("#dlgIn", sc).focus(); return;
      }
      done(v);
    };
    const key = e => { if (e.key === "Escape") { e.stopPropagation(); done(input ? null : false); } if (e.key === "Enter") { e.preventDefault(); if (document.activeElement?.dataset?.a === "0") document.activeElement.click(); else submit(); } };
    document.addEventListener("keydown", key, true);
    sc.addEventListener("mousedown", e => { if (e.target === sc) done(input ? null : false); });
    $$("[data-a]", sc).forEach(b => b.onclick = () => { if (b.dataset.a === "1") submit(); else { onCancel?.(); done(input ? null : false); } });
    const f = input ? $("#dlgIn", sc) : $("[data-a='1']", sc); f.focus(); if (input) f.select();
  });
}
/* The diagnostics report (diagnostics.py): made on this computer, shown in full, copied only when the person asks.
   Nothing is sent anywhere. */
async function showDiagnostics() {
  let text;
  try { text = (await api("/api/diagnostics")).text; } catch (e) { toast("Could not make the report. " + e.message); return; }
  $("#diagDlg")?.remove();
  const sc = document.createElement("div"); sc.className = "scrim dlg-scrim"; sc.id = "diagDlg";
  sc.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-labelledby="diagH"><h3 id="diagH">Diagnostics</h3>
    <p class="lead">Made on this computer, with keys and your home folder hidden. No chat content. Nothing is sent: paste it where you choose.</p>
    <pre class="lic" tabindex="0" style="max-height:44vh">${esc(text)}</pre>
    <div class="row"><button class="btn" id="diagClose">Close</button><button class="btn primary" id="diagCopy">Copy</button></div></div>`;
  document.body.appendChild(sc);
  const close = () => sc.remove();
  sc.addEventListener("click", e => { if (e.target === sc) close(); });
  sc.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); close(); } });
  $("#diagClose", sc).onclick = close;
  $("#diagCopy", sc).onclick = async () => {
    try { await navigator.clipboard.writeText(text); $("#diagCopy", sc).textContent = "Copied"; } catch (e) { toast("Could not copy. Select the text and copy it instead."); }
  };
  $("#diagCopy", sc).focus();
}
// A link that is not a web address never opens, whatever put it on the page. The page's Content-Security-Policy
// refuses such addresses too; this keeps the click from doing anything at all.
document.addEventListener("click", e => { const a = e.target.closest?.("a[href]"); if (a && /^\s*(javascript|data|vbscript):/i.test(a.getAttribute("href") || "")) { e.preventDefault(); e.stopPropagation(); } }, true);
// A web link the user clicks opens in the computer's default browser (0.0.35): in the Chromium app window (the Linux
// download, older Macs) a target=_blank link would otherwise open in meshpool's own Chromium, which is the agent's.
document.addEventListener("click", e => {
  if (e.defaultPrevented || e.button !== 0) return;
  const a = e.target.closest?.("a[href]");
  if (!a || a.hasAttribute("download") || a.dataset.inapp !== undefined) return;
  let u;
  try { u = new URL(a.getAttribute("href"), location.href); } catch { return; }
  if (!/^https?:$/.test(u.protocol) || u.origin === location.origin) return;
  e.preventDefault(); e.stopPropagation();
  openExternal(u.href);
}, true);
function openExternal(url) { post("/api/open-url", {url}).catch(() => { if (/^https?:\/\//i.test(url)) window.open(url, "_blank", "noopener"); }); }
/* An Office panel asking to connect (ui/office_pair.py). The panel shows a code; the user allows the request with the
   same code here. Only this window can answer (its launch key), so a process that fetched the panel page gets nothing
   the user did not allow. Checked when this window comes forward, and every 4 s while the Office listener runs. */
let opKey = "", opBusy = false;
async function officePairs() {
  if (opBusy || document.hidden) return;
  opBusy = true;
  let r;
  try { r = await api("/api/office/pairs"); } catch (e) { r = null; } finally { opBusy = false; }
  if (!r) return;
  S.officeOn = !!r.running;
  const list = r.pending || [], key = list.map(x => x.code).join(",");
  if (key === opKey) return;
  opKey = key;
  $("#opDlg")?.remove();
  if (!list.length) return;
  const sc = document.createElement("div"); sc.className = "scrim dlg-scrim"; sc.id = "opDlg";
  const many = list.length > 1;
  sc.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-label="Connect an Office panel"><h3>Connect ${many ? "Office panels" : "the Office panel"}?</h3>
    <p>${many ? "More than one request is waiting. Allow only the one whose code your meshpool panel in Office shows, and deny the rest." : "Allow it only if the meshpool panel in Office shows this same code. If you did not just open the panel, deny it."} A connected panel can start Work chats and answer their approvals.</p>
    ${list.map(x => `<div class="row" style="justify-content:space-between;margin-bottom:8px"><span><b style="font:500 20px/1 var(--mono);letter-spacing:.08em">${esc(x.code)}</b> <span style="color:var(--ink-2)">${esc(x.host)}</span></span><span style="display:flex;gap:8px"><button class="btn" data-c="${esc(x.code)}" data-a="deny">Deny</button><button class="btn primary" data-c="${esc(x.code)}" data-a="allow">Allow</button></span></div>`).join("")}
    <div class="row"><button class="btn" data-a="later">Decide later</button></div></div>`;
  document.body.appendChild(sc);
  $$("[data-a]", sc).forEach(b => b.onclick = async () => {
    if (b.dataset.a === "later") { sc.remove(); return; }
    b.disabled = true;
    try {
      const res = await post("/api/office/pairs", {action: b.dataset.a, code: b.dataset.c});
      toast(b.dataset.a === "allow" ? "The Office panel is connected." : "The request was denied.");
      opKey = ""; sc.remove();
      if ((res.pending || []).length) officePairs();
    } catch (e) { toast(e.message); opKey = ""; sc.remove(); officePairs(); }
  });
}

/* ================================== state ================================== */
const QUICK = document.documentElement.dataset.quick !== undefined;      // this page is the small window (quick.js): it leaves what the main one remembers alone
const S = {
  settings: null, models: null, projects: [], pj: [], threads: [], skills: [], harnesses: [], defaults: {},
  cur: null,                         // the open chat: {id, total, view, epoch, ...}
  view: "chat",                      // "chat" (a chat or the new-chat home), "project" (a project's page) or "page" (a gallery)
  pjId: "",                          // the project page that is open
  mode: !QUICK && store("appmode") === "code" ? "code" : "chat",   // the sidebar mode: Chat or Code
  page: "",                          // the open gallery page when view is "page" (projects, artifacts, scheduled, plugins)
  // draft: what the next new chat will use. project is a folder the user picked for this chat (usually none: a chat
  // gets its own private folder), pid a Meshpool project, harness "meshpool-auto" (Meshpool picks the agent).
  draft: {project: "", pid: "", harness: "meshpool-auto", model: store("model") || "", mode: "", plan: false, style: ""},
  panel: store("panel") || null, steps: store("steps") ?? false, attachments: [], showArchived: false,
  collapsed: new Set(store("collapsed") || []),
};
// What a chat may do without asking. The keys are what the server stores; the words are for people.
const MODES = Object.fromEntries(ACCESS.map(k => [k, [T("access." + k), T(`access.${k}_desc`)]]));   // config.py MODE_INFO has the terminal's words
// Earlier spellings of the three levels still read as these three.
const MODE_ALIAS = {manual: "ask", supervised: "ask", ask: "ask", edits: "edits", "accept edits": "edits", "accept-edits": "edits", "auto-accept edits": "edits", full: "auto", "full access": "auto", "full-access": "auto", auto: "auto", skip: "skip", "skip permissions": "skip", "skip-permissions": "skip", "skip_permissions": "skip", bypass: "bypass", "bypass permissions": "bypass", "bypass-permissions": "bypass", "bypass_permissions": "bypass"};
function normMode(v) { return MODE_ALIAS[String(v || "").trim().toLowerCase()] || "ask"; }
// New chats start from the saved setting (Settings, Features). Changing the access for one chat never changes it.
// The server says which it is: with nothing saved the field is empty, the page read that as "ask" and sent it with every
// new chat, so a new installation never started in the mode it ships with. What the page read may be old by now (a terminal,
// another window, the file by hand), so a new chat names a mode only when it was picked for that chat: otherwise the server
// decides, never looser than what the button showed (config.py, new_chat_mode).
function defaultMode() { return normMode(S.settings?.new_chat_mode || get0("MH_AGENT_PERMISSIONS")); }

function isDark() { const t = store("theme") || "system"; return t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches); }
function logoSrc() { return isDark() ? "/brand/logo-dark.png" : "/brand/logo-light.png"; }
try { matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => applyAppearance()); } catch (e) { /* old webviews */ }
function applyAppearance() {
  const w = store("width") || "narrow", d = store("density") || "comfortable";
  document.documentElement.style.setProperty("--colw", {narrow: "656px", normal: "760px", wide: "960px"}[w] || "656px");
  if (d === "compact") document.documentElement.dataset.density = "compact"; else document.documentElement.removeAttribute("data-density");
  document.querySelectorAll(".mlogo").forEach(i => i.src = logoSrc());
  const R = document.documentElement, rf = store("rfont") || "match";
  R.style.setProperty("--resp", rf === "serif" ? 'Georgia,"Times New Roman",serif' : rf === "system" ? 'system-ui,-apple-system,"Segoe UI",sans-serif' : "inherit");
  if (store("codefont")) R.style.setProperty("--mono", `${store("codefont")},"IBM Plex Mono",ui-monospace,Consolas,monospace`); else R.style.removeProperty("--mono");
  R.style.setProperty("--code-fs", (store("codesize") || 13) + "px");
  for (const [k, a, d] of [["motion", "motion", "system"], ["contrast", "contrast", "system"], ["thinking", "thinking", "show"], ["codecolor", "codecolor", "on"]]) { const v = store(k) || d; if (v === "system") R.removeAttribute("data-" + a); else R.dataset[a] = v; }
  const t = store("theme") || "system", z = store("size") || "normal";
  if (t === "system") document.documentElement.removeAttribute("data-theme"); else document.documentElement.dataset.theme = t;
  if (z === "normal") document.documentElement.removeAttribute("data-size"); else document.documentElement.dataset.size = z;
}
applyAppearance();

/* ---------- tooltips: a name and its shortcut, after a short pause; never while the pointer is moving through ---------- */
function initTips() {
  let tip = null, timer = null, on = null, used = null;       // used: the one just pressed; it stays quiet until the pointer has left it
  const hide = () => { clearTimeout(timer); timer = null; on = null; if (tip) { tip.remove(); tip = null; } };
  const show = el => {
    const text = el.dataset.tip, r = el.getBoundingClientRect(); if (!text || !el.isConnected || !r.width || !r.height) return;
    hide(); on = el;
    tip = document.createElement("div"); tip.className = "tip"; tip.setAttribute("role", "tooltip");
    tip.innerHTML = esc(text) + (el.dataset.kbd ? `<kbd>${esc(el.dataset.kbd)}</kbd>` : "");
    document.body.appendChild(tip);
    const w = tip.offsetWidth, h = tip.offsetHeight;
    const below = r.top < h + 16 || el.dataset.tipPos === "below";
    tip.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + "px";
    tip.style.top = (below ? Math.min(innerHeight - h - 8, r.bottom + 6) : r.top - h - 6) + "px";
    requestAnimationFrame(() => tip && tip.classList.add("on"));
  };
  document.addEventListener("mouseover", e => { const el = e.target.closest?.("[data-tip]"); if (el !== used) used = null; if (el === on || el && el === used) return; hide(); if (el) timer = setTimeout(() => show(el), 450); });
  document.addEventListener("focusin", e => { const el = e.target.closest?.("[data-tip]"); if (el && el.matches(":focus-visible")) show(el); });
  for (const t of ["focusout", "mousedown", "click", "keydown", "scroll", "wheel"]) document.addEventListener(t, hide, true);
  document.addEventListener("mousedown", e => { used = e.target.closest?.("[data-tip]") || null; }, true);
}
initTips();

/* ---------- keys: what menus, lists and tabs share ---------- */
// The letter or sign a key stands for in a shortcut. An Arabic keyboard sends its own letter (Ctrl+K arrives as "\u0646"), so
// there the place of the key counts. With Alt the key writes a character of its own (AltGr+E on a Polish keyboard).
function keyOf(e) {
  const k = String(e.key || ""), own = /[^\x00-\x7f]/.test(k);
  if (e.altKey || !(own || (k.length === 1 && !/[a-z0-9,./]/i.test(k)))) return k.toLowerCase();
  const m = /^Key([A-Z])$/.exec(e.code || "") || (own && /^Digit(\d)$/.exec(e.code || ""));
  return m ? m[1].toLowerCase() : (own && {Comma: ",", Period: ".", Slash: "/"}[e.code]) || k.toLowerCase();
}
const rtl = () => document.documentElement.dir === "rtl";
// A list worked from a text box (Search, the / and @ lists): the focus stays in the box, and the box says which row is
// marked, so a screen reader reads it. No list: the box is a plain text box again.
function comboList(inp, list, rows = [], act = 0, name = "") {
  if (!inp) return;
  if (!list) { for (const a of ["role", "aria-autocomplete", "aria-expanded", "aria-controls", "aria-activedescendant"]) inp.removeAttribute(a); return; }
  list.id ||= "popList"; list.setAttribute("role", "listbox"); if (name) list.setAttribute("aria-label", name);
  rows.forEach((r, i) => { r.id = list.id + i; r.setAttribute("role", "option"); r.setAttribute("aria-selected", String(i === act)); });
  for (const [a, v] of [["role", "combobox"], ["aria-autocomplete", "list"], ["aria-expanded", String(!!rows.length)], ["aria-controls", list.id]]) inp.setAttribute(a, v);
  if (rows[act]) inp.setAttribute("aria-activedescendant", rows[act].id); else inp.removeAttribute("aria-activedescendant");
}
// Tabs and one-of-many choices: the arrow keys go to the next one and choose it. A choice of what meshpool may open
// (.scope) is only gone to: Space or Enter chooses it. A question in a chat has its own keys (qKeys).
document.addEventListener("keydown", e => {
  const it = e.target.closest?.("[role=tab], [role=radio]"), box = it?.closest("[role=tablist], [role=radiogroup]");
  if (!box || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || box.closest(".qcard")) return;
  const role = it.getAttribute("role"), side = {ArrowRight: 1, ArrowLeft: -1}[e.key], d = side ? (rtl() ? -side : side) : role === "radio" ? {ArrowDown: 1, ArrowUp: -1}[e.key] : 0;
  if (!d) return;
  e.preventDefault();
  const all = $$(`[role=${role}]`, box).filter(x => !x.disabled && x.getClientRects().length), n = all[(all.indexOf(it) + d + all.length) % all.length];
  n.focus();
  if (n === it || box.matches(".scope")) return;
  // Choosing may draw the row again: the same tab in the new row takes the focus, unless the person has gone elsewhere.
  const sign = x => x.id + JSON.stringify(x.dataset) + x.textContent, was = sign(n);
  const stay = first => { const a = document.activeElement; if (!first && a && a !== document.body) return; const t = n.isConnected ? n : $$(`[role=${role}]`).find(x => sign(x) === was); if (t && t !== a) t.focus({preventScroll: true}); };
  n.click(); stay(true); for (const ms of [30, 150, 500]) setTimeout(stay, ms);
});

/* ---------- menus: one component for every "more options" button and right-click ---------- */
// items: {label, icon, kbd, danger, checked, sub: [items], fn} or {sep: true}. Arrow keys move, Enter picks, Right opens a
// submenu and Left goes back to its row (the other way round in Arabic), Esc closes, Tab goes on from what opened the menu.
function ctxMenu(e, items, opts = {}) {
  closeCtx();
  const m = document.createElement("div"); m.className = "ctx" + (opts.cls ? " " + opts.cls : ""); m.id = "ctx"; m.setAttribute("role", "menu");
  document.body.appendChild(m);
  const point = e.type === "contextmenu" ? {x: e.clientX, y: e.clientY} : null;
  const anchor = (e.currentTarget && e.currentTarget.getBoundingClientRect) ? e.currentTarget : e.target;
  m._opener = document.activeElement && document.activeElement !== document.body ? document.activeElement : anchor;      // Safari: a clicked button has no focus
  // The first list decides where the menu stands: under the button, or over it when there is more room. A sub-menu keeps
  // that place, no taller than the first list (or 280px), and scrolls.
  let at = null;
  const place = () => {
    m.style.maxHeight = ""; m.scrollTop = 0;
    const h = m.offsetHeight;
    if (!at) {
      const r = anchor?.getBoundingClientRect?.() || {left: e.clientX || 0, bottom: e.clientY || 0, top: e.clientY || 0};
      const up = !point && r.bottom + 4 + h > innerHeight - 8 && r.top > innerHeight - r.bottom;
      at = {up, x: point ? point.x : r.left, y: point ? point.y : up ? r.top - 4 : r.bottom + 4, h: Math.max(h, 280)};
    }
    const max = Math.min(h, at.h, point ? innerHeight - 16 : at.up ? at.y - 8 : innerHeight - 8 - at.y);
    m.style.maxHeight = max + "px";
    m.style.left = Math.max(8, Math.min(innerWidth - m.offsetWidth - 8, at.x)) + "px";
    m.style.top = (at.up ? at.y - max : Math.max(8, Math.min(innerHeight - max - 8, at.y))) + "px";
  };
  const stack = []; let curList = items;
  const draw = (list, title) => {
    curList = list;
    m.innerHTML = (title ? `<button class="mi" role="menuitem" tabindex="-1" data-back="1"><span class="mi-i">${ICON.chev}</span><span class="ml">${esc(title)}</span></button><div class="msep" role="separator"></div>` : "")
      + list.map((it, i) => it.sep ? `<div class="msep" role="separator"></div>` : it.head ? `<div class="mhead">${it.html ? it.head : esc(it.head)}</div>` : `<button class="mi ${it.danger ? "danger" : ""} ${it.checked ? "sel" : ""}" role="${it.checked !== undefined ? "menuitemcheckbox" : "menuitem"}" ${it.checked !== undefined ? `aria-checked="${!!it.checked}"` : ""} tabindex="-1" data-i="${i}"><span class="mi-i">${it.icon || ""}</span><span class="ml">${esc(it.label)}${it.desc ? `<small>${esc(it.desc)}</small>` : ""}</span>${it.note ? `<span class="mnote">${esc(it.note)}</span>` : ""}${it.kbd ? `<kbd>${esc(it.kbd)}</kbd>` : ""}${it.checked ? `<span class="mi-c">${ICON.check}</span>` : ""}${it.sub || it.more ? `<span class="mi-s">${ICON.chevR}</span>` : ""}</button>`).join("");
    place();
    $$(".mi", m).forEach(b => {
      b.onclick = () => {
        if (b.dataset.back) { const prev = stack.pop(); draw(prev.list, prev.title); $(`.mi[data-i="${prev.i}"]`, m)?.focus(); return; }
        const it = list[+b.dataset.i];
        if (it.sub) { stack.push({list, title, i: b.dataset.i}); draw(it.sub, it.label); $(".mi:not([data-back])", m)?.focus(); return; }
        closeCtx(); it.fn?.();
      };
      b.onmousemove = () => { if (document.activeElement !== b) b.focus({preventScroll: true}); };
    });
  };
  draw(items);
  m.addEventListener("keydown", ev => {
    const bs = $$(".mi", m), i = bs.indexOf(document.activeElement), into = rtl() ? "ArrowLeft" : "ArrowRight", back = rtl() ? "ArrowRight" : "ArrowLeft";
    if (ev.key === "ArrowDown") { ev.preventDefault(); bs[(i + 1) % bs.length].focus(); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); bs[(i - 1 + bs.length) % bs.length].focus(); }
    else if (ev.key === "Home") { ev.preventDefault(); bs[0].focus(); }
    else if (ev.key === "End") { ev.preventDefault(); bs[bs.length - 1].focus(); }
    else if (ev.key === into) { const b = bs[i]; if (b && b.querySelector(".mi-s")) { ev.preventDefault(); b.click(); } }
    else if (ev.key === back || ev.key === "Backspace") { if (stack.length) { ev.preventDefault(); $("[data-back]", m)?.click(); } else if (ev.key === back) closeCtx(); }
    else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); closeCtx(); }
    else if (!ev.metaKey && !ev.ctrlKey && !ev.altKey) {          // a single letter picks the item that names it (P, R, A, D; 1 to 4)
      const k = keyOf(ev), hit = k.length === 1 && bs.find(b => curList[+b.dataset.i]?.key === k);
      if (hit) { ev.preventDefault(); hit.click(); }
    }
  });
  m.querySelector(".mi")?.focus({preventScroll: true});
  setTimeout(() => document.addEventListener("mousedown", ctxAway), 0);
  window.addEventListener("blur", closeCtx, {once: true});
}
function ctxAway(e) { if (!e.target.closest("#ctx")) closeCtx(); }
// A menu that closes gives the keyboard back to what opened it. After a choice (_chosen) in a list beside the
// message box, a project for one, it goes to the box: that is part of writing the message. Closed with Esc it is the button,
// so that the next Esc closes the next thing and does not stop the job; typing there goes into the box (globalKeys).
function shutMenu(m) { if (!m) return; const o = m.contains(document.activeElement) && m._opener; m.remove(); if (m._chosen && o?.closest?.("#composer")) toBox(); else if (o && o.isConnected) o.focus?.({preventScroll: true}); }
function closeCtx() { shutMenu($("#ctx")); document.removeEventListener("mousedown", ctxAway); }
function threadMenu(e, id) {
  const t = S.threads.find(x => x.id === id) || (S.cur?.id === id ? {id, ...S.cur.view} : {});
  const inPj = t.project_id && S.pj.find(p => p.id === t.project_id);
  const projects = [
    ...S.pj.map(p => ({label: p.name, icon: ICON.projects, checked: p.id === t.project_id && t.project_linked !== false ? true : undefined, fn: () => (p.id === t.project_id && t.project_linked !== false) || moveChat(id, p.id)})),
    ...(S.pj.length ? [{sep: true}] : []),
    {label: T("shell.new_project_dots"), icon: ICON.plus, fn: async () => { const pid = await newProjectFlow({stay: true}); if (pid) moveChat(id, pid); }},
    ...(inPj ? [{label: T("shell.remove_from_project"), icon: ICON.x, fn: () => moveChat(id, "")}] : []),
  ];
  ctxMenu(e, [
    {label: T("shell.rename"), icon: ICON.rename, key: "r", kbd: "R", fn: () => startRename(id)},      // the same order and keys as the menu behind the chat's name (shell.js chatMenu); F2 on a row renames too
    {label: T(t.pinned ? "shell.unpin" : "shell.pin"), icon: ICON.pin, key: "p", kbd: "P", fn: () => threadAct(id, t.pinned ? "unpin" : "pin")},
    {label: T(inPj ? "shell.move_to_project" : "shell.add_to_project"), icon: ICON.move, sub: projects},
    {sep: true},
    {label: T(t.archived ? "shell.restore" : "shell.archive"), icon: ICON.archive, key: "a", kbd: "A", fn: () => threadAct(id, t.archived ? "unarchive" : "archive")},
    {label: T("shell.delete"), icon: ICON.trash, danger: true, key: "d", kbd: "D", fn: () => confirmDelete(id)},
  ]);
}
// What goes with the chat comes from the server at that moment: a chat with its own private folder takes its files with it,
// one that works in a real folder leaves them there (UXSIDEBAR 1: the files went without a word).
async function confirmDelete(id) {
  const t = S.threads.find(x => x.id === id) || {}, w = await post(`/api/threads/${id}`, {action: "files"}).catch(() => ({names: []}));
  const n = w.names.length, some = nameList(w.names.slice(0, 3)), names = n > 3 ? T("shell.delete_names_more", {names: some, n: n - 3}) : some;
  const files = !n ? "" : !w.own ? T("shell.delete_folder", {folder: ltr(w.folder)}) : T(n === 1 ? "shell.delete_file" : "shell.delete_files", {n, names});
  if (await ask({title: T("shell.delete_title"), text: [T("shell.delete_text", {title: clip(t.title || T("shell.new_chat"), 60)}), files].filter(Boolean).join(" "), ok: T("shell.delete_ok"), cancel: T("shell.delete_keep"), danger: true})) threadAct(id, "delete", w.own ? n : 0);
}
async function moveChat(id, pid) {
  const t = S.threads.find(x => x.id === id), prev = t?.project_id || "";
  try { await post(`/api/threads/${id}`, {action: "move", project_id: pid}); } catch (e) { return toast(e.message); }
  if (t) { t.project_id = pid; t.project_linked = !!pid; }
  if (S.cur?.id === id && S.cur.view) S.cur.view.project_id = pid;
  await loadThreads(); await loadPj(); renderTop();
  const name = S.pj.find(p => p.id === pid)?.name;
  toast(pid ? `Moved to ${name || "the project"}` : "Removed from the project", 6000, {label: "Undo", fn: () => moveChat(id, prev)});
}
function projMenu(e, pid) {
  const p = S.pj.find(x => x.id === pid); if (!p) return;
  ctxMenu(e, [
    {label: "New chat in project", icon: ICON.plus, fn: () => openProject(pid, {focus: true})},
    {label: "Open project", icon: ICON.stack, fn: () => openProject(pid)},
    {label: p.pinned ? "Unpin from the sidebar" : "Pin to the sidebar", icon: ICON.pin, fn: async () => { try { await post(`/api/pj/${pid}`, {action: "update", pinned: !p.pinned}); await loadPj(); renderSide(); if (S.view === "page" && S.page === "projects") pageProjects(); } catch (e) { toast(e.message); } }},
    {label: "Rename", icon: ICON.pencil, fn: () => renameProject(pid)},
    {sep: true},
    {label: "Delete project", icon: ICON.trash, danger: true, fn: () => deleteProject(pid)},
  ]);
}
async function threadAct(id, action, files = 0) {          // files: how many go with a deleted chat
  if (action === "delete") {                         // the server does the delete (and its grace period) itself
    S.pendingDelete = new Set([...(S.pendingDelete || []), id]);
    try { await post(`/api/threads/${id}`, {action: "delete"}); }
    catch (e) { S.pendingDelete.delete(id); renderSide(); return toast(e.message); }
    if (S.cur?.id === id) newThread();
    renderSide();
    const arts = () => { if (S.view === "page" && S.page === "artifacts") pageArtifacts(); };      // its files leave the page with it
    arts();
    toast(T(files ? files === 1 ? "shell.deleted_file" : "shell.deleted_files" : "shell.deleted", {n: files}), 6000, {label: T("chat.undo"), fn: async () => {
      try { await post(`/api/threads/${id}`, {action: "undelete"}); S.pendingDelete.delete(id); await loadThreads(); arts(); toast(T("shell.restored")); }
      catch (e) { toast(e.message); }
    }});
    return;
  }
  try { await post(`/api/threads/${id}`, {action}); } catch (e) { return toast(e.message); }
  await loadThreads(); renderTop();
  if (action === "archive") toast("Chat archived", 6000, {label: "Undo", fn: () => threadAct(id, "unarchive")});
  else if (action === "unarchive") toast("Chat restored");
  else if (action === "pin") toast("Pinned to the top of the sidebar");
}
// A chat's name as it is kept: up to 120 characters (agent_api.py thread_action). A longer one says that its end is gone.
function chatName(s) {
  const all = [...String(s || "").trim()], n = all.slice(0, 120).join("").trim();
  if (all.length > 120) toast(T("shell.name_too_long"), 8000);
  return n;
}
// Rename in place: the row's title becomes a text box. Enter saves, Esc cancels, clicking away saves.
function startRename(id) {
  const t = S.threads.find(x => x.id === id);
  const li = $(`#sideList .th[data-id="${CSS.escape(id)}"]`);
  if (!li || !t) { if (S.cur?.id === id) renameTop(); return; }
  if ($("#app").classList.contains("noside") || (narrow() && !$("#app").classList.contains("sideopen"))) return renameTop();
  closeCtx();
  const tt = $(".tt", li); S.renaming = id;
  tt.innerHTML = `<input class="rn" value="${esc(t.title)}" aria-label="Chat name" spellcheck="false" autocomplete="off">`;
  const inp = $(".rn", tt); inp.focus(); inp.select();
  let done = false;
  const finish = async save => {
    if (done) return; done = true;
    const v = save ? chatName(inp.value) : ""; S.renaming = null;
    const el = $("#sideList"); if (el) el._html = el._shape = "";
    if (save && v && v !== t.title) {
      try { await post(`/api/threads/${id}`, {action: "rename", title: v}); t.title = v; if (S.cur?.id === id && S.cur.view) { S.cur.view.title = v; renderTop(); } } catch (err) { toast(err.message); }
    }
    renderSide(); $(`#sideList .th[data-id="${CSS.escape(id)}"]`)?.focus({preventScroll: true}); loadThreads();
  };
  inp.onkeydown = ev => { ev.stopPropagation(); if (ev.key === "Enter") { ev.preventDefault(); finish(true); } else if (ev.key === "Escape") { ev.preventDefault(); finish(false); } };
  inp.onblur = () => finish(true);
}
async function renameThread(id) { startRename(id); }

// opts.noHome: "Folders I choose" in onboarding. The whole home folder is a separate choice there, so it is never the
// button's default: the button names the folder the person clicked or opened, and waits for one.
function browseFolder(start, opts = {}) {
  return new Promise(resolve => {
    const sc = document.createElement("div"); sc.className = "scrim dlg-scrim";
    sc.innerHTML = `<div class="dlg fb" role="dialog" aria-modal="true" aria-labelledby="fbH"><h3 id="fbH">${T("composer.choose_a_folder")}</h3>
      <div class="fbcrumbs" id="fbCrumbs"></div>
      <input id="fbIn" spellcheck="false" aria-label="${T("folder.path")}" placeholder="${T("folder.type_path")}">
      <p class="fbgone" id="fbGone" role="alert" hidden></p>
      <ul class="fblist" id="fbList" role="listbox" aria-label="${T("folder.list")}" tabindex="0"></ul>
      <div class="row"><button class="btn" id="fbNew">${T("folder.new")}</button><span class="fbsel" id="fbSel"></span><input id="fbNewIn" placeholder="${T("folder.name")}" aria-label="${T("folder.new_name")}" spellcheck="false" autocomplete="off" hidden><button class="btn" data-a="0">${T("common.cancel")}</button><button class="btn primary" data-a="1">${T("folder.use_this")}</button></div></div>`;
    document.body.appendChild(sc);
    let cur = "", home = "", chosen = "";
    const done = v => { sc.remove(); document.removeEventListener("keydown", key, true); if (v) store("fb_last", v); resolve(v); };
    const items = () => $$("#fbList [data-p]", sc);
    // The folder the button uses: the one marked in the list, else the folder shown.
    const target = () => chosen || cur;
    const label = () => {
      const t = target(), isHome = t === home, nm = isHome ? T("folder.home_name") : (t.split(/[\\/]/).filter(Boolean).pop() || t);
      const b = $("[data-a='1']", sc), off = !!opts.noHome && isHome;
      $("#fbSel", sc).textContent = off ? T("folder.click_one") : T("folder.selected", {name: isHome ? nm : ltr(nm)});
      b.disabled = off; b.textContent = off ? T("composer.choose_a_folder") : isHome ? T("folder.use_home") : T("folder.use", {name: ltr(nm)});
    };
    // One place in the list: the row with the focus is the one marked, the one the button names and the one Enter opens.
    const mark = b => { chosen = b.dataset.up ? "" : b.dataset.p; items().forEach(x => { x.classList.toggle("act", x === b); x.setAttribute("aria-selected", String(x === b)); x.tabIndex = x === b ? 0 : -1; }); $("#fbList", sc).tabIndex = -1; label(); };
    $("#fbList", sc).addEventListener("focusin", e => { const b = e.target.closest("[data-p]"); if (b) mark(b); });
    // New folder: the name is typed in the row at the bottom (same size as before, so the dialog does not change shape);
    // Enter makes the folder in the folder shown and goes into it, Esc puts the row back.
    const newMode = on => { $("#fbNewIn", sc).hidden = !on; $("#fbSel", sc).hidden = on; $("[data-a='1']", sc).hidden = on; $("#fbNew", sc).textContent = on ? T("folder.create") : T("folder.new"); if (on) { $("#fbNewIn", sc).value = ""; $("#fbNewIn", sc).focus(); } else inList(); };
    const inList = () => ($("#fbList .act", sc) || $("#fbList", sc)).focus();
    const make = async () => {
      const name = $("#fbNewIn", sc).value.trim(); if (!name) { $("#fbNewIn", sc).focus(); return; }
      try { const r = await post("/api/projects", {action: "mkdir", path: cur, name}); newMode(false); await go(r.path); }
      catch (err) { toast(err.message); }
    };
    $("#fbNew", sc).onclick = () => { if ($("#fbNewIn", sc).hidden) newMode(true); else make(); };
    const key = e => {
      if (e.key === "Escape") { e.stopPropagation(); if (e.target.id === "fbNewIn") { newMode(false); return; } done(""); return; }
      if (e.target.id === "fbNewIn") { if (e.key === "Enter") { e.preventDefault(); make(); } return; }
      if (e.target.id === "fbIn") { if (e.key === "Enter") { e.preventDefault(); go(e.target.value.trim()); } return; }
      // Enter on Cancel or "Use this folder" is that button's own click; the list's keys work only in the list.
      if (!e.target.closest?.("#fbList")) return;
      const it = items(), i = it.indexOf(document.activeElement), to = {ArrowDown: Math.min(it.length - 1, i + 1), ArrowUp: Math.max(0, i - 1), Home: 0, End: it.length - 1}[e.key];
      if (to !== undefined) { e.preventDefault(); it[to]?.focus(); }
      else if (e.key === "Enter") { e.preventDefault(); if (i >= 0) go(it[i].dataset.p); }
      else if (e.key === "Backspace") { e.preventDefault(); const up = $("#fbList [data-up]", sc); if (up) go(up.dataset.p); }
    };
    document.addEventListener("keydown", key, true);
    const go = async path => {
      try {
        const r = await post("/api/projects", {action: "dirs", path});
        cur = r.path; home = r.home; chosen = "";
        $("#fbGone", sc).hidden = !r.missing; $("#fbGone", sc).textContent = r.missing ? T("folder.gone") : "";
        const sep = r.path.includes("\\") ? "\\" : "/";
        const parts = r.path.split(/[\\/]/).filter(Boolean);
        let acc = r.path.startsWith("/") ? "" : "";
        let crumbs = parts.map((p, k) => {
          acc = (k === 0 && !r.path.startsWith("/")) ? p + sep : acc + (acc.endsWith(sep) || acc === "" ? "" : sep) + p;
          const full = r.path.startsWith("/") ? "/" + parts.slice(0, k + 1).join("/") : acc;
          return {full, label: full === home ? T("folder.home") : p, here: k === parts.length - 1};
        });
        const hi = crumbs.findIndex(c => c.full === home);
        if (hi > 0) crumbs = crumbs.slice(hi);          // inside Home the trail starts at Home: no system folders before it
        // a long path shows its last three parts, with an ellipsis that goes up to the part before them
        const shownC = crumbs.length > 3 ? crumbs.slice(-3) : crumbs, up = crumbs.length > 3 ? crumbs[crumbs.length - 4] : null;
        $("#fbCrumbs", sc).innerHTML = (up ? `<button data-c="${esc(up.full)}" class="more" title="${esc(up.full)}" aria-label="${esc(T("folder.up_to", {name: ltr(up.label)}))}">…</button><span class="sep">›</span>` : r.path.startsWith("/") && hi <= 0 ? `<button data-c="/">/</button>` : "")
          + shownC.map(c => `<button data-c="${esc(c.full)}" class="${c.here ? "here" : ""}">${esc(c.label)}</button>`).join(`<span class="sep">›</span>`);
        $$("#fbCrumbs [data-c]", sc).forEach(b => b.onclick = () => go(b.dataset.c));
        $("#fbCrumbs", sc).scrollLeft = $("#fbCrumbs", sc).scrollWidth;       // one row: a long path scrolls, it does not wrap
        $("#fbIn", sc).value = "";
        const row = (p, name, up) => `<li role="presentation"><button role="option" aria-selected="false" tabindex="-1" data-p="${esc(p)}" ${up ? `data-up="1"` : ""}>${up ? ICON.chev : ICON.dir}<span>${esc(name)}</span></button></li>`;
        $("#fbList", sc).innerHTML = (r.parent ? row(r.parent, T("folder.up"), true) : "") +
          (r.dirs.length ? r.dirs.map(d => row(r.path.replace(/[\\/]$/, "") + sep + d, d)).join("") : `<li class="pnote" role="presentation">${T("folder.none")}</li>`);
        items().forEach(b => { b.onclick = () => b.focus(); b.ondblclick = () => go(b.dataset.p); });
        label();
        $("#fbList", sc).tabIndex = 0; $("#fbList", sc).focus();
      } catch (e) { toast(e.message); }
    };
    $$("[data-a]", sc).forEach(b => b.onclick = () => done(b.dataset.a === "1" ? target() : ""));
    sc.addEventListener("mousedown", e => { if (e.target === sc) done(""); });
    go(start || store("fb_last") || "");
  });
}
/* ================================== composer ================================== */
function setupComposer() {
  const inp = $("#input");
  inp.addEventListener("input", () => { try { sessionStorage.setItem(draftKey(), inp.value); } catch (e) {} });
  inp.addEventListener("input", () => { clearTimeout(S.suggT); S.suggT = setTimeout(suggestNow, 450); });
  inp.addEventListener("input", () => { fitInput(inp); menuFromInput(); sendNowOnOff(inp); });
  inp.addEventListener("keydown", e => {
    const pop = $("#pop.inline");
    if (pop && ["ArrowDown", "ArrowUp", "Enter", "Tab"].includes(e.key)) { e.preventDefault(); popKey(e.key); return; }
    if ((e.key === "ArrowUp" || e.key === "ArrowDown") && !e.shiftKey && !e.altKey && !e.metaKey && !e.ctrlKey &&
        !inp.value.slice(0, inp.selectionStart).includes("\n") && recallSent(inp, e.key === "ArrowUp" ? -1 : 1)) { e.preventDefault(); return; }
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendNow((isMac ? e.metaKey : e.ctrlKey) && cfg().busy); }
  });
  inp.addEventListener("paste", e => {
    const files = [...(e.clipboardData?.files || [])]; if (files.length) { e.preventDefault(); addAttachments(files); return; }
    const t = e.clipboardData?.getData("text") || "", lines = t.split("\n").length;
    if (t.length > 3000 || lines > 60) {                // a long paste: a chip that goes with the message, not a wall of text
      e.preventDefault();
      const n = S.attachments.filter(a => a.pasted).length + 1;
      S.attachments.push({name: `Pasted text ${n} (${lines} line${lines === 1 ? "" : "s"})`, pasted: true, text: t});
      renderAttach();
    }
  });
  const c = $("#composer");
  c.addEventListener("dragover", e => { e.preventDefault(); c.classList.add("drag"); });
  c.addEventListener("dragleave", () => c.classList.remove("drag"));
  c.addEventListener("drop", e => { e.preventDefault(); c.classList.remove("drag");
    const files = [...e.dataTransfer.files], text = files.length ? "" : e.dataTransfer.getData("text/plain");
    if (!text) return addAttachments(files);
    const at = inp.selectionEnd, gap = at && !/\s$/.test(inp.value.slice(0, at)) ? " " : "";     // words dragged from another app: into the box, at the cursor
    inp.setRangeText(gap + text, at, at, "end"); inp.focus({preventScroll: true}); inp.dispatchEvent(new Event("input"));
  });
  // The whole chat pane takes a dropped file the way the box does (same highlight, same chip). Elsewhere a dropped file
  // is ignored: the browser used to open it in place of the app. A project page has its own drop (projects.js).
  const pane = $("#conv"), hasFiles = e => [...(e.dataTransfer?.types || [])].includes("Files");
  const paneOn = on => { c.classList.toggle("drag", on); $("#col")?.classList.toggle("drag", on); };
  pane.addEventListener("dragover", e => { if (!hasFiles(e) || S.view !== "chat") return; e.preventDefault(); paneOn(true); });
  pane.addEventListener("dragleave", e => { if (!pane.contains(e.relatedTarget)) paneOn(false); });
  pane.addEventListener("drop", e => { if (!hasFiles(e) || S.view !== "chat") return; e.preventDefault(); paneOn(false); addAttachments([...e.dataTransfer.files]); });
  document.addEventListener("dragover", e => { if (hasFiles(e)) e.preventDefault(); });
  document.addEventListener("drop", e => { if (hasFiles(e)) e.preventDefault(); });
  $("#fileIn").onchange = () => { addAttachments([...$("#fileIn").files]); $("#fileIn").value = ""; };
  renderBar();
}
// "Skip in every chat" counts over the mode of a new chat, also in what the page shows. Of an open chat the server says it.
const runsIn = m => m && S.settings?.every_chat && !["skip", "bypass"].includes(m) ? S.settings.every_chat : m;
function cfg() { // the settings that apply to the next message: the open thread's, or the draft's
  const v = S.cur?.view;
  if (v) return {harness: v.harness?.id, model: v.model, mode: v.mode, plan: v.plan, style: v.style, effort: v.effort, busy: ["working", "waiting"].includes(v.state), starting: v.state === "starting"};
  return {harness: S.draft.harness, model: S.draft.model || S.models?.default, mode: runsIn(S.draft.mode || defaultMode()), plan: S.draft.plan, style: S.draft.style, effort: S.draft.effort || "", busy: false};
}
// S4: the whole home folder as a chat's folder together with Full access lets meshpool change or delete any of the
// user's files without asking. Both together get a warning: next to the message box and in Settings, Permissions.
const HOME_FULL_WARN = "meshpool is set to work on its own in your whole home folder: it can change or delete any of your files without asking.";
const samePath = (a, b) => !!a && !!b && String(a).replace(/[\\/]+$/, "").toLowerCase() === String(b).replace(/[\\/]+$/, "").toLowerCase();
// homeScoped(root): that folder is the home folder. homeScoped(): the home folder is one of the folders meshpool works in.
function homeScoped(root) { const h = S.settings?.user_home; return root === undefined ? (S.projects || []).some(p => samePath(p.path, h)) : samePath(root, h); }
function homeFullRisk() { return ["auto", "skip", "bypass"].includes(cfg().mode) && homeScoped(curRoot()); }
async function chooseDraftFolder() {
  const path = await browseFolder(S.draft.project || "");
  if (!path) return;
  S.draft.project = path; renderTop(); renderBar(); if (!S.cur && S.view === "chat") renderHero();
  toBox();
}
async function setPlan(on) {
  if (S.cur) { try { S.cur.view = Object.assign(S.cur.view, await post(`/api/agent/${S.cur.id}/plan`, {on, since: 1e9})); } catch (e) { return toast(e.message); } }
  else S.draft.plan = on;
  renderBar(); toBox();
}
async function setEffort(e) {
  if (S.cur) { try { S.cur.view = Object.assign(S.cur.view, await post(`/api/agent/${S.cur.id}/effort`, {effort: e, since: 1e9})); } catch (err) { return toast(err.message); } }
  else S.draft.effort = e;
  renderBar();
}
const SKIP_ASK = {title: "Turn on Skip permissions?", text: "meshpool will run commands, edit and delete files, install software, use the internet and work outside the folder without asking. It still asks once before deleting a database, rm -rf outside the folder, a force push to a shared branch, losing uncommitted work, formatting a disk or deleting cloud resources, and before a file or something private it read goes to another computer. Use it only on a computer or folder you can restore.", ok: "Skip permissions", danger: true};
// Bypass permissions: nothing asks, ever. Two confirmations, the second naming what can be lost.
const BYPASS_ASK = {title: "Turn on Bypass permissions?", text: "This is extremely dangerous. meshpool will never ask for permission: not before running commands, editing or deleting files, installing software, using the internet or working outside the folder, and not even before deleting a database, rm -rf anywhere on this computer, a force push to main, losing uncommitted work, formatting a disk or deleting cloud resources. A wrong step by the model can destroy files, repositories, databases or cloud accounts with no way back. Only your never-allow rules still stop it. Use it only on a computer, folder and accounts you can afford to lose or fully restore.", ok: "I understand, continue", danger: true};
const BYPASS_ASK2 = {title: "Last check: bypass every permission?", text: "Nothing will stop for your yes until you switch back. New chats will also start in Bypass permissions. You can switch back any time from the access menu next to the send button.", ok: "Bypass permissions", danger: true};
async function setMode(m) {
  // Skip permissions is picked once and then stays: it becomes the mode new chats start in (MH_AGENT_PERMISSIONS),
  // so a new chat does not fall back to asking. Picking another mode while it is the default puts that one back.
  const wasDefault = defaultMode();
  if (m === "skip" && cfg().mode !== "skip" && !await ask(SKIP_ASK)) return;
  if (m === "bypass" && cfg().mode !== "bypass" && !(await ask(BYPASS_ASK) && await ask(BYPASS_ASK2))) return;
  if (S.cur) { try { const cur = S.cur; cur.view.mode = (await post(`/api/agent/${cur.id}/mode`, {mode: m, since: 1e9})).mode || m; cur.resets = (cur.resets || 0) + 1; } catch (e) { return toast(e.message); } }
  else S.draft.mode = m;                       // this draft only: the default for later chats is the saved setting
  if (["skip", "bypass"].includes(m) || ["skip", "bypass"].includes(wasDefault)) {
    try { await post("/api/settings", {values: {MH_AGENT_PERMISSIONS: m}}); await loadSettings(); }
    catch (e) { toast(e.message, 5000); }
  }
  renderBar();
  if (runsIn(m) !== m) toast(T("set.skip_every_chat"), 7000, {label: T("set.mode_changed_open"), fn: () => openSettings("permissions")});
  if (["auto", "skip", "bypass"].includes(m) && homeScoped(curRoot())) toast(HOME_FULL_WARN, 7000);
}
async function setModel(id) {
  if (S.cur) { try { await post(`/api/agent/${S.cur.id}/model`, {model: id, since: 1e9}); S.cur.view.model = id; } catch (e) { return toast(e.message); } }
  else { S.draft.model = id; store("model", id); }
  renderBar();
}
// pywebview sends the real paths of files dropped on the window (desktop.py _drop_paths), before or after the drop
// handler below reads them: each path joins the attachment of the same name.
window.mhDropPaths = paths => {
  S.dropPaths ||= {};
  for (const p of paths || []) { const n = String(p).split(/[\\/]/).pop(); S.dropPaths[n] = p; const a = (S.attachments || []).find(x => x.name === n && !x.orig); if (a) a.orig = p; }
};
/* ---------- files on their way to meshpool ----------
   A file goes to /api/upload as it is the moment it is attached, three at a time, and the message names it by the reference
   that comes back. Read into the page and sent as text inside the message, two files of 100 MB were refused and the page
   stood still. On S.attachments: busy (on its way), again (meshpool did not take it; Send tries again), upload (the
   reference). A file that can't be read is named and left out, and the others go on. A picture of ordinary size is still read
   into the page: it is shown, cut and sent from there. */
const UP = {now: 0, line: [], of: new WeakMap(), bad: {}};      // of: attachment -> {file, off, stop, done}
const UP_MAX = 150 * 1048576, UP_PIC = 8 * 1048576;
const upErr = (why, text) => Object.assign(new Error(text || why), {why, text});
// Calls late() after UPLOAD_STALL_MS without a beat. It counts its own steps, so the hours a laptop slept are not a wait.
function upWatch(late) {
  const all = window.UPLOAD_STALL_MS || 60000, step = all / 30; let left = all;
  const t = setInterval(() => { left -= step; if (left <= 0) { clearInterval(t); late(); } }, step);
  return {beat: () => { left = all; }, end: () => clearInterval(t)};
}
// A file as base64, for the places that send it inside the request.
function readB64(f) {
  return new Promise((ok, no) => {
    const r = new FileReader(), w = upWatch(() => { no(upErr("late")); r.abort(); }); r.onerror = r.onabort = () => { w.end(); no(upErr("unread")); };
    r.onprogress = w.beat; r.onload = () => { w.end(); ok(String(r.result).split(",")[1] || ""); };
    r.readAsDataURL(f);
  });
}
async function upCanRead(f) {
  if (!f.size) return true;
  const wait = Math.min(5000, window.UPLOAD_STALL_MS || 5000);
  return Promise.race([f.slice(0, 1).arrayBuffer().then(() => true, () => false), new Promise(r => setTimeout(r, wait, false))]);
}
function upOnce(f, u, moved) {
  return new Promise((ok, no) => {
    const x = new XMLHttpRequest(), end = (fn, v) => { w.end(); fn(v); }, w = upWatch(() => { no(upErr("late")); x.abort(); });
    u.stop = () => { end(no, upErr("off")); x.abort(); };
    x.open("POST", `/api/upload?for=chat&name=${encodeURIComponent(f.name)}`);
    x.setRequestHeader("X-Meshpool-Token", MP.token); x.setRequestHeader("Content-Type", "application/octet-stream");
    x.upload.onprogress = e => { w.beat(); moved?.(e.loaded / (e.total || 1)); };
    x.onerror = x.onabort = () => end(no, upErr("cut"));
    x.onload = () => {
      let j = null; try { j = SAID(JSON.parse(x.responseText)); } catch (e) { /* not JSON */ }
      if (x.status === 200 && j?.path) return end(ok, j.path);
      end(no, x.status === 403 ? upErr("key") : upErr("said", j?.error || T("net.failed", {status: x.status})));
    };
    x.send(f);
  });
}
// The file in meshpool's uploads: its reference, or an error whose why is unread, late, down (meshpool does not answer), said
// (its own sentence) or off (taken back). A connection that was cut is tried once more, a new key is asked for once.
async function upSend(f, u = {}, moved) {
  if (UP.now >= 3) await new Promise(r => UP.line.push(r)); else UP.now++;
  try {
    for (let n = 0; ; n++) {
      if (u.off) throw upErr("off");
      try {
        const was = f.slice(0, f.size), path = await upOnce(f, u, moved);      // a slice can be read only while its file is the one it was cut from
        if (await upCanRead(was)) return path;
        upDrop({upload: path}); throw upErr("cut");             // saved again on its way: this is half of each
      }
      catch (e) {
        if (u.off) throw upErr("off");
        if (e.why === "key" && !n && await newKey()) continue;
        if (e.why === "key") throw upErr("said", T("net.lost"));
        if (e.why !== "cut") throw e;
        if (!await upCanRead(f)) throw upErr("unread");
        try { await post("/api/ping"); } catch (e2) { throw upErr("down"); }
        if (n) throw upErr("unread");             // it starts well and breaks off again: the rest of it can't be read
      }
    }
  } finally { const next = UP.line.shift(); if (next) next(); else UP.now--; }
}
// What went wrong, once for all the files it went wrong with at about the same time. Ends when it was said.
function upSay(why, name, text) {
  if (why === "said") return toast(text, 12000);
  const b = UP.bad[why] ||= {names: [], told: new Promise(r => setTimeout(r, 250)).then(() => { delete UP.bad[why]; toast(upWords(why, b.names), 12000); })};
  b.names.push(name); return b.told;
}
const upWords = (why, names) => T(`attach.${why}${names.length === 1 ? "_one" : ""}`, {names: nameList(names)});
function upStart(a, f) {
  const u = {file: f}; UP.of.set(a, u); a.busy = true; delete a.again;
  u.done = (async () => {
    try {
      if (a.small) { a.data = await readB64(f); a.image = true; }
      else a.upload = await upSend(f, u, k => { a.pct = Math.round(k * 100); upBar(a); });
      if (u.off && a.upload) upDrop(a);
    } catch (e) {
      if (!u.off) await upSay(e.why, a.name, e.text);          // until it is said the file is not settled, and Send still waits
      if (["down", "said"].includes(e.why)) a.again = true; else a.failed = true;      // a good file meshpool could not take stays
    }
    delete a.busy; delete a.pct; delete a.small;
    renderAttach();
  })();
  return u.done;
}
const upDrop = a => post(`/api/upload?drop=${encodeURIComponent(a.upload)}`).catch(() => {});      // it was never sent: no copy stays
function upOff(a) { const u = UP.of.get(a); if (u) u.off = true; if (a.busy) u?.stop?.(); else if (a.upload) upDrop(a); if (a.url) URL.revokeObjectURL(a.url); }
// A new chat, a page or a project was opened with files still in the box: they stop on their way, no copy stays, and it is said.
function attachLeft(how = "left") {
  const left = S.attachments.filter(a => !a.ref && !a.pasted); left.forEach(upOff);
  if (S.upWait) { S.upWait = null; toast(T("attach.wait_left"), 9000); }
  else if (left.length) toast(T(`attach.${how}${left.length === 1 ? "_one" : ""}`, {names: nameList(left.map(a => a.name))}), 9000);
}
function upBar(a) {
  const el = $$("#attachRow .att-up")[S.attachments.filter(x => x.busy).indexOf(a)]; if (!el) return;
  el.style.width = `${a.pct}%`; el.setAttribute("aria-valuenow", a.pct);
}
// Send was pressed before the files were in: the message stays in the box and goes by itself, once, when they are. "Don't
// send yet" takes that back. A file that can't be read by then is left out; one meshpool did not take keeps the message here.
async function sendWhenUp(interrupt) {
  if (S.upWait) return upHint();
  const me = S.upWait = {}, key = draftKey(), inp = $("#input"), mine = new Set();
  try { sessionStorage.setItem(key, inp.value); } catch (e) {}
  for (const a of S.attachments.filter(x => x.again)) upStart(a, UP.of.get(a).file);
  renderAttach();
  for (let l; S.upWait === me && (l = S.attachments.filter(a => a.busy)).length;) { l.forEach(a => mine.add(a)); await Promise.all(l.map(a => UP.of.get(a).done)); }
  if (S.upWait !== me) return;
  S.upWait = null; renderAttach();
  const good = [...mine].filter(a => !a.failed && !UP.of.get(a)?.off);
  if (draftKey() !== key || good.some(a => !S.attachments.includes(a))) return toast(T("attach.wait_left"), 9000);
  if (S.attachments.length && !S.attachments.some(a => a.again)) return sendNow(interrupt);
}
// How a file goes with the message: by its reference, or (a picture as a file of its own) by its bytes.
const upPart = a => ({name: a.name, ...(a.upload ? {upload: a.upload} : {data: a.data}), ...(a.orig ? {orig: a.orig} : {})});
// The lines that name files already with the chat, as ui/message_files.py note_lines writes them: a name that would read as
// one with the next ("Makefile, b.pdf") gets a line of its own.
function attLines(refs) {
  const by = new Map();
  for (const a of refs) {
    const w = a.where || "in this chat's folder", l = by.get(w) || by.set(w, []).get(w), row = [...(l.at(-1) || []), a.path];
    if (l.length && attNames(row.join(", ")).join("\n") === row.join("\n")) l[l.length - 1] = row; else l.push([a.path]);
  }
  return [...by].flatMap(([w, l]) => l.map(row => `\n\nAttached files (${w}): ${row.join(", ")}`)).join("");
}
// A message that did not go comes back whole, before what was typed or attached since.
function sendBack(typed, atts, gap = "\n\n") {
  const inp = $("#input"), now = inp.value.trim();
  if (now !== typed) { inp.value = [typed, now].filter(Boolean).join(gap); inp.dispatchEvent(new Event("input")); }
  S.attachments = [...atts, ...S.attachments.filter(a => !atts.includes(a))]; renderAttach();
  return {text: inp.value, atts: S.attachments};
}
async function addAttachments(files) {
  const all = []; let pics = S.attachments.reduce((n, a) => n + (a.image || a.small ? a.size || 0 : 0), 0);
  for (const f of files) {
    if (f.size > UP_MAX) { toast(T("attach.too_big", {name: ltr(f.name)})); continue; }
    // Any file goes (the Hermes way, see attach_notes.py): pictures as pictures, everything else saved for the agent
    // with a note saying what it is; a video shows its first frame here.
    const video = /^video\//.test(f.type) || /\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(f.name), audio = /^audio\//.test(f.type), pic = /^image\/(png|jpe?g|gif|webp)$/.test(f.type);
    const small = pic && f.size <= UP_PIC && (pics += f.size) <= 8 * UP_PIC;       // the others go as files, and the model is shown them all the same
    const a = {name: f.name, orig: (S.dropPaths || {})[f.name] || "", mime: f.type || "application/octet-stream", size: f.size, video, audio, image: false,
      url: video || pic && !small ? URL.createObjectURL(f) : "", ...(small ? {small} : pic ? {pic} : {})};
    S.attachments.push(a); all.push(upStart(a, f));
  }
  renderAttach();
  $("#input")?.focus({preventScroll: true});      // typing goes on in the message box, not nowhere
  await Promise.all(all);
}
function renderAttach() {
  const lost = S.attachments.filter(a => (a.busy || a.again) && !UP.of.has(a)); lost.forEach(a => { a.failed = true; upSay("cutoff", a.name); });      // the page was loaded again meanwhile
  if (S.attachments.some(a => a.failed)) S.attachments = S.attachments.filter(a => !a.failed);
  if (S.upWait) upHint(); else if (S.attachments.length || $("#attachHint")?.dataset.up) clearFileHint();
  $("#attachRow").innerHTML = S.attachments.map((a, i) => `<span class="att-chip"${a.pasted ? ` title="${esc(a.text.slice(0, 600))}" data-paste="${i}"` : ""}>${a.image ? `<img src="data:${esc(a.mime)};base64,${esc(a.data)}" alt="">` : a.pic && a.url ? `<img src="${esc(a.url)}" alt="">` : a.video && a.url ? `<video src="${esc(a.url)}#t=0.1" muted preload="metadata" aria-hidden="true"></video>` : a.audio ? ICON.audio : a.video ? ICON.film : ICON.file}<span title="${esc(a.name)}${a.size ? ` (${a.size >= 1048576 ? (a.size / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(a.size / 1024)) + " KB"})` : ""}">${esc(a.name)}</span>${a.again ? `<button class="linkbtn" data-up="${i}">${T("attach.try_again")}</button>` : ""}<button data-i="${i}" aria-label="${esc(T("attach.remove", {name: ltr(a.name)}))}">×</button>${a.busy ? `<i class="att-up" role="progressbar" aria-label="${esc(T("attach.adding", {name: ltr(a.name)}))}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${a.pct || 0}" style="width:${a.pct || 0}%"></i>` : ""}</span>`).join("");
  $$("#attachRow [data-up]").forEach(b => b.onclick = () => { const a = S.attachments[+b.dataset.up]; upStart(a, UP.of.get(a).file); renderAttach(); });
  $$("#attachRow [data-paste] > span").forEach(x => x.onclick = () => {     // put a pasted block back in the box
    const i = +x.parentElement.dataset.paste, a = S.attachments[i], inp = $("#input");
    S.attachments.splice(i, 1); inp.value += (inp.value ? "\n" : "") + a.text; inp.dispatchEvent(new Event("input")); renderAttach();
  });
  $$("#attachRow button[data-i]").forEach(b => b.onclick = () => { const [a] = S.attachments.splice(+b.dataset.i, 1); if (a) upOff(a); renderAttach(); });
}
function upHint() {
  let h = $("#attachHint"); if (h?.dataset.up) return;
  clearFileHint(); h = document.createElement("div"); h.id = "attachHint"; h.className = "attach-hint"; h.dataset.up = "1"; h.setAttribute("role", "status"); $("#attachRow").before(h);
  h.innerHTML = `<span>${esc(T("attach.wait"))}</span> <button class="linkbtn">${esc(T("attach.wait_stop"))}</button>`;
  $("button", h).onclick = () => { S.upWait = null; clearFileHint(); $("#input").focus(); };
}
// The files now kept with this chat. One that was already in the folder needs no word: it is on the message like the others.
function attachNote(list) {
  const kept = (list || []).filter(a => a.attached).map(a => ltr(a.name));
  if (kept.length) toast(T("attach.added", {names: kept.join(T("common.comma"))}), 4000);
}
async function stopNow() {
  if (!S.cur || S.stopping) return;
  S.stopping = true; renderBar();
  const cur = S.cur, t0 = Date.now();
  try { await post(`/api/agent/${cur.id}/stop`); } catch (e) { toast(e.message); }
  if (S.cur !== cur) { S.stopping = false; renderBar(); return; }
  $$(".dacts").forEach(a => a.hidden = true);   // a stopped turn has nothing to retry: no live "Retry now" / "Stop" left on the outage line
  $$(".dn").forEach(d => { d.textContent = String(d.textContent || "").replace(/\s*Trying again in \d+ s\.?/, "").replace(/\s*Checking now\.?/, ""); });
  clearTimeout(cur.pollT); poll();
  const wait = () => { if (S.cur !== cur || !["working", "waiting"].includes(cur.view?.state) || Date.now() - t0 > 20000) { S.stopping = false; renderBar(); if (Date.now() - t0 > 20000 && ["working", "waiting"].includes(cur.view?.state)) toast("Stopping… finishing the current step."); return; } setTimeout(wait, 300); };
  wait();
}
async function sendNow(interrupt) {
  if (!S.booted) { S.sendEarly = true; return; }          // still starting: sent as soon as that is over
  if (S.unsent) await S.unsent;                           // did the last one go after all? Else it would go twice
  try { sessionStorage.removeItem(draftKey()); } catch (e) {}
  const inp = $("#input"); let text = inp.value.trim(); const typed = text;
  if (!text && !S.attachments.length) return;
  if (missingFile(text)) { fileHint(text); $("#attachHintBtn")?.focus(); return; }   // M31: nothing is attached yet, so nothing is sent
  clearFileHint();
  S.recall = null; rememberSent(typed);
  const busy = cfg().busy;
  if (text.startsWith("/") && await runSlash(text)) { inp.value = ""; inp.dispatchEvent(new Event("input")); return; }
  if (/^#\s+\S/.test(text) && !text.includes("\n") && !S.attachments.length) {   // "# a fact": saved to memory, not sent
    try { const r = await post("/api/memory", {action: "add", text: text.replace(/^#\s+/, "")}); inp.value = ""; inp.dispatchEvent(new Event("input")); toast(r.created ? "Saved to memory." : "Already in memory.", 3000, {label: "Memory", fn: () => goPage("memory")}); }
    catch (e) { toast(e.message, 5000); }
    return;
  }
  if (!S.settings?.ready) { S.pendingGoal = null; showOnboarding(); return; }
  if (S.attachments.some(a => a.busy || a.again)) return sendWhenUp(interrupt);
  const atts = S.attachments; S.attachments = []; renderAttach();
  clearTimeout(S.suggT); if ($("#sugg")) $("#sugg").hidden = true;
  // A long message leaves the box as tall as it was until the next key: the box shrinking by 27 px at the press of Send
  // moved the composer and everything above it. (fitInput lets go on the first key.)
  inp.value = ""; resetInput(inp);                         // an empty box never stays tall after a send
  // Doherty threshold: answer the press at once, before the server does
  S.sendHold = Date.now() + 2500; setWorking("Sending"); scrollConv(S.cur, true);
  let created = null; const draft0 = {project: S.draft.project, pid: S.draft.pid, incognito: !!S.draft.incognito};
  try {
    if (!S.cur) {
      const v = created = await post("/api/agent", {workdir: S.draft.project || (S.mode === "code" ? S.settings.default_project || "" : ""), project_id: S.draft.pid || "", harness: S.draft.harness || "meshpool-auto", ...(S.mode === "code" ? {kind: "code"} : {}), model: S.draft.model, ...(S.draft.mode ? {mode: S.draft.mode} : {mode_shown: S.barMode}), plan: S.draft.plan, style: styleId(), task: text, incognito: !!S.draft.incognito, no_internet: !!S.draft.noNet, memory_exclude: S.draft.exclude || [], ...(S.draft.effort ? {effort: S.draft.effort} : {}), ...(S.mode === "code" && S.draft.worktree ? {worktree: true} : {})});
      S.draft.style = ""; S.draft.incognito = false; S.draft.noNet = false; S.draft.worktree = false; S.draft.exclude = []; S.draft.plan = !!capOn("plan_first"); S.draft.pid = "";
      if (!draft0.incognito) rememberWhere(draft0);      // the next new chat starts where this one did
      openThread(v.id, true);
      if (v.mode && S.cur?.id === v.id) { S.cur.view.mode = v.mode; renderBar(); }      // the mode it did start in
      // the message shows at once where it will stay: the new chat was blank for about 0.4 s until the first poll
      // brought it back (motion audit, 6 Dec 2026). The first poll's list replaces this one in place.
      { const col = $("#col"); if (col && S.cur?.id === v.id && S.cur.stage) { const n = document.createElement("div"); n.className = "msg-user"; n.innerHTML = `<div class="b">${userBody(text)}</div>`; col.replaceChildren(n); col.classList.remove("loading"); } }
    }
    const cur = S.cur;                              // before any wait: the user may open another chat meanwhile
    for (const a of atts.filter(a => a.pasted)) text += `\n\n[${a.name}]\n\`\`\`\n${a.text}\n\`\`\``;   // a long paste
    const refs = atts.filter(a => a.ref);         // files already in the folder (a message put back by Undo): named as before
    if (refs.length) text = text ? text + attLines(refs) : attLines(refs).slice(2);
    const files = atts.filter(a => !a.image && !a.pasted && !a.ref).map(upPart);   // saved by the server, in the chat's own folder
    const images = atts.filter(a => a.image).map(a => ({name: a.name, mime: a.mime, data: a.data}));
    const wasStopping = S.stopping;               // Stop is still finishing: stopNow's wait loop owns the flag
    if (interrupt) { S.stopping = true; renderBar(); }
    if (S.pendingGoal) {                          // /goal in a new chat: the chat is made, the goal set; its first turn
      const g = S.pendingGoal; S.pendingGoal = null;    // starts by itself once the rubric is frozen
      await setGoal(g, cur);
      if (interrupt && !wasStopping) S.stopping = false;
      S.sendHold = 0; setWorking(null); renderBar();
      clearTimeout(cur.pollT); poll(); setTimeout(loadThreads, 500);
      return;
    }
    const r = await post(`/api/agent/${cur.id}/send`, {text, images, files, since: 1e9, interrupt: !!interrupt});
    attachNote(r.attached);
    if (interrupt && !wasStopping) S.stopping = false;
    if (S.cur !== cur) { setTimeout(loadThreads, 500); return; }        // the user moved on: the sent chat keeps running
    if (!interrupt && (r.sent?.after_stop || wasStopping)) toast("Sent. It runs as soon as the current request stops.");
    else if (busy && !interrupt && r.sent?.queued) toast(`${harness(cfg().harness).name} gets this when the current step finishes.`);
    if (cur.view) cur.view.state = "working";
    renderBar();
    clearTimeout(cur.pollT); poll(); setTimeout(loadThreads, 500);
  } catch (e) {
    S.pendingGoal = null;
    if (interrupt) S.stopping = false; S.sendHold = 0; setWorking(null); renderBar();
    const back = sendBack(typed, atts);
    if (created) {                                  // a brand-new chat whose first message failed: no empty chat is left behind
      S.attachments = [];                                 // back.atts holds them: they are not left behind
      if (S.cur?.id === created.id) newThread();         // no wait before the message is back: an Enter or a word typed in it was lost
      S.draft.project = draft0.project; S.draft.pid = draft0.pid;
      const i2 = $("#input"); if (i2) { i2.value = back.text; i2.dispatchEvent(new Event("input")); }
      S.attachments = back.atts; renderAttach();
      const home = S.cur, asked = post(`/api/threads/${created.id}`, {action: "discard"}).then(() => 0, x => x.status).then(async kept => {
        await loadThreads();
        // The chat stays when it has the message: only the answer to the page was lost. It is shown, and not sent again.
        if (!kept || S.cur !== home || S.view !== "chat" || !S.threads.some(t => t.id === created.id)) return;
        const i3 = $("#input"), more = i3.value === back.text ? "" : i3.value;
        S.attachments = S.attachments.filter(a => !atts.includes(a)); renderAttach();
        const put = v => { i3.value = v; i3.dispatchEvent(new Event("input")); };
        put(""); try { sessionStorage.removeItem("mp_draft_" + created.id); } catch (e) {}      // kept there while it came back to the box
        if (!home) openThread(created.id); if (more) put(more); toast(T("attach.went"), 9000);
      }).catch(() => {});
      S.unsent = Promise.race([asked, new Promise(r => setTimeout(r, 8000))]).then(() => { S.unsent = null; });
    }
    // meshpool's own service is gone: the message stays up longer, with Reload, so it is not missed (UI audit, Dec 2026)
    toast(e.message, e.down ? 15000 : Math.max(4000, e.message.length * 70), e.down ? {label: "Reload", fn: () => location.reload()} : undefined);
  }
}

/* ---------- slash commands and $skills ---------- */
const SLASH = [
  ["/new", "Start a new chat", () => newThread()],
  ["/model", "Choose the model", () => modelPop($("#mPill"))],
  ["/agent", "Choose the agent", () => harnessPop($("#mPill"))],
  ["/plan", "Turn plan mode on or off", () => setPlan(!cfg().plan)],
  ["/goal", "Set a goal: meshpool keeps going until an independent check says it is met (/goal clear ends it)", arg => goalCmd(arg)],
  ["/usage", "Usage, by model and by chat", () => openSettings("usage")],
  ["/review", "Review this branch's changes for bugs (/review quick or deep, --max N, what to focus on)", arg => sendCmd(reviewPrompt(arg))],
  ["/simplify", "Make the changed code simpler without changing what it does (/simplify what)", arg => sendCmd(simplifyPrompt(arg))],
  ["/qa", "Click through your app and report UI and UX problems (/qa address)", arg => sendCmd(qaPrompt(arg))],
  ["/add-dir", "Let the agent read and edit in another folder too (/add-dir path)", async arg => {
    if (!S.cur) return toast("Open a chat first.");
    if (!arg) return toast("Type the folder's path after /add-dir.");
    try { const r = await post(`/api/agent/${S.cur.id}/add_dir`, {path: arg}); toast(`The agent may now work in ${r.folder} too.`, 5000); } catch (e) { toast(e.message, 6000); }
  }],
  ["/btw", "A quick side question about this chat; the answer is not added to it (/btw your question)", async arg => {
    if (!S.cur) return toast("Open a chat first.");
    if (!arg) return toast("Type your question after /btw.");
    toast("Asking on the side…", 2500);
    try { const r = await post(`/api/agent/${S.cur.id}/btw`, {question: arg}); let el; await ask({title: "By the way", draw: x => { el = x; mdRender(x, r.answer); }, ok: "Close", cancel: T("chat.copy"), onCancel: () => copyReply(el)}); }
    catch (e) { toast(e.message, 6000); }
  }],
  ["/compact", "Summarize the earlier steps to free up room (/compact what to keep in full)", async arg => {
    if (!S.cur) return toast("Open a chat first.");
    try { const r = await post(`/api/agent/${S.cur.id}/compact`, {focus: arg || ""}); toast(r.compacted ? `Summarized ${r.compacted.removed} earlier messages.` : "Nothing to summarize yet."); } catch (e) { toast(e.message); }
  }],
  ["/log", "Save the full log of this chat (every step, its time, tokens and cost, each check and why each turn ended) as Markdown", async () => {
    if (!S.cur) return toast("Open a chat first.");
    try { const r = await post(`/api/agent/${S.cur.id}/run_log`, {}); const a = Object.assign(document.createElement("a"), {href: "data:text/markdown;charset=utf-8," + encodeURIComponent(r.log.text), download: r.log.name}); document.body.appendChild(a); a.click(); a.remove(); toast("Saved the chat log. Check your downloads."); } catch (e) { toast(e.message, 6000); }
  }],
  ["/diff", "Show what changed", () => togglePanel("diff", true)],
  ["/files", "Browse the project's files", () => togglePanel("files", true)],
  ["/terminal", "Open the terminal", () => togglePanel("term", true)],
  ["/git", "Branch, commit, push and pull request", () => togglePanel("git", true)],
  ["/prs", "Pull requests: what each changes, its checks (CI) and deployments (CD)", () => openPRView()],
  ["/skills", "Manage skills", () => openSettings("skills")],
  ["/connectors", "Connect GitHub, Jira, Notion, Apollo and more", () => openSettings("connectors")],
  ["/schedule", "Scheduled tasks", () => goPage("scheduled")],
  ["/memory", "What meshpool knows: every memory, where it came from and where it was used", () => goPage("memory")],
  ["/instructions", "Instructions for every chat", () => openSettings("personal")],
  ["/steps", "Show or fold every step", () => toggleSteps()],
  ["/settings", "Open settings", () => openSettings()],
];
// The menus of a chat show what a chat needs. The commands for a project's code still work when they are typed.
const CODE_CMDS = new Set(["/agent", "/review", "/simplify", "/qa", "/add-dir", "/log", "/diff", "/terminal", "/git", "/prs", "/steps"]);
const plainChatNow = () => (S.cur ? chatMode() : S.mode !== "code") && !devOn();
const slashShown = () => plainChatNow() ? SLASH.filter(s => !CODE_CMDS.has(s[0])) : SLASH;
const NOT_FOR_CHAT = /^anthropic-/;      // the general skills, listed by kind of file in a chat
const skillsShown = () => (S.skills || []).filter(s => s.enabled && !(plainChatNow() && (NOT_FOR_CHAT.test(s.name) || skillKind(s) === "dev")));
// "analyse-data" is "Analyse data" in a chat; the word that goes into the box stays $analyse-data
const skillLabel = s => plainChatNow() ? s.name.charAt(0).toUpperCase() + s.name.slice(1).replace(/[-_]+/g, " ") : "$" + s.name;
const ARG_CMDS = new Set(["/goal", "/qa"]);         // these need words after them; /review works on its own
async function runSlash(text) {
  const cmd = text.split(/\s/)[0].toLowerCase(); const hit = SLASH.find(s => s[0] === cmd);
  if (!hit) return false; hit[2](text.slice(cmd.length).trim()); return true;
}
const REVIEW_PROMPT = "Review the changes on this branch against the branch it merges into: find the base with git, read `git diff <base>...HEAD` and the changed files in full. Look for correctness bugs, security problems, missing tests and anything that would break on Mac or Windows. Report findings most severe first, each with file:line, what goes wrong and the fix. Do not change any files.";
const REVIEW_LEVELS = {quick: [5, "Look at the changed lines and the lines right around them. Report only findings you are sure of."],
  standard: [10, ""], deep: [25, "Also read the code that calls what changed and its tests, run the tests if there is an obvious command, and think through empty, large and failing inputs and concurrent use."]};
function reviewPrompt(arg) {                              // /review [quick|deep] [--max N] [focus], like the terminal's
  const w = String(arg || "").split(/\s+/).filter(Boolean);
  const level = REVIEW_LEVELS[(w[0] || "").toLowerCase()] ? w.shift().toLowerCase() : "standard";
  let cap = REVIEW_LEVELS[level][0];
  const i = w.indexOf("--max");
  if (i >= 0) { const n = parseInt(w[i + 1], 10); if (n > 0) { cap = Math.min(100, n); w.splice(i, 2); } else w.splice(i, 1); }
  const focus = w.join(" ");
  return REVIEW_PROMPT + (REVIEW_LEVELS[level][1] ? " " + REVIEW_LEVELS[level][1] : "") + ` At most ${cap} findings.` + (focus ? ` Focus on: ${focus}.` : "");
}
function simplifyPrompt(what) {
  return `Look at ${what || "the current changes (git diff and git diff --staged)"}. Make the changed code simpler without changing what it does: reuse helpers the project already has instead of new copies, remove dead code and needless layers, and fix plain inefficiencies. Leave public names and formats as they are. Do not hunt for bugs. Make the edits, run the tests if there is an obvious command, and list what you changed.`;
}
function qaPrompt(where) {
  return `Do a UI and UX pass of ${where || "the app in this project"}. If it is not running, start it the way its README or package.json says. Open it with the browser tools and click through every page and control at desktop width (1280x800) and phone width (390x844), in light and dark mode if it has both. Take a screenshot of each problem. Report issues most severe first: what you saw, the screenshot, the likely cause (file:line) and the fix. Look for broken flows, console errors, overlapping or cut-off elements, poor contrast, small tap targets, missing empty, loading and error states, and unclear wording. Do not change any files.`;
}
function sendCmd(prompt) { const inp = $("#input"); inp.value = prompt; sendNow(false); }
/* Suggestions while typing: the connector, skill, agent or command that fits the message (suggest.py). */
async function suggestNow() {
  const box = $("#sugg"); if (!box) return;
  const text = $("#input").value.trim();
  if (text.length < 12 || /^[\/$]/.test(text) || text === S.suggSkip) { box.hidden = true; return; }   // suggSkip: text the app put back
  let r; try { r = await post("/api/suggest", {text, harness: cfg().harness, kind: curMode(), new: !S.cur}); } catch (e) { return; }
  if ($("#input").value.trim() !== text) return;                 // typed on meanwhile: the next pause asks again
  S.suggOff = S.suggOff || new Set();
  // In Chat the app picks the skill and the agent by itself: "Use $excel-model" above the box meant nothing to a client
  const items = (r.suggestions || []).filter(x => !S.suggOff.has(x.type + ":" + x.id) && !(chatMode() && (x.type === "skill" || x.type === "agent")));
  box.hidden = !items.length; if (!items.length) return;
  const ic = {connect: ICON.plug, enable: ICON.plug, skill: ICON.skill, agent: ICON.cpu, command: ICON.terminal};
  box.innerHTML = items.map((x, i) => `<button class="schip" data-i="${i}" title="${esc(x.why || "")}">${ic[x.type] || ""}<span>${esc(x.label)}</span></button>`).join("")
    + `<button class="iconbtn sx" id="suggX" title="Hide suggestions" aria-label="Hide suggestions">${ICON.x}</button>`;
  $$(".schip", box).forEach(b => b.onclick = () => useSuggestion(items[+b.dataset.i]));
  $("#suggX").onclick = () => { items.forEach(x => S.suggOff.add(x.type + ":" + x.id)); box.hidden = true; };
}
async function useSuggestion(x) {
  const inp = $("#input"); const box = $("#sugg");
  S.suggOff.add(x.type + ":" + x.id); box.hidden = true;
  if (x.type === "connect") openSettings("connectors");
  else if (x.type === "enable") { try { await post("/api/connectors", {action: "enable", id: x.id, on: true}); toast(`${x.label.replace(/^Turn on /, "")} is on for your chats.`); } catch (e) { toast(e.message, 4000); } }
  else if (x.type === "skill") { if (!inp.value.includes("$" + x.name)) inp.value = `$${x.name} ${inp.value}`; }
  else if (x.type === "agent") { S.draft.harness = x.id; renderBar(); toast(`${x.label.replace(/^Use /, "")} will do this one.`); }
  else if (x.type === "command") { const t = inp.value.trim(); inp.value = x.id === "/goal" ? `/goal ${t}` : x.id; }
  inp.focus(); inp.dispatchEvent(new Event("input"));
}
/* /goal: goal mode. A rubric is written first and shown on the goal card for edits; when it freezes (Start, or after a
   minute) meshpool works turn after turn until an independent check says the bar is met, a budget runs out, it is stuck
   or it needs you. "/goal start" starts now, "/goal resume" carries a paused goal on, "/goal clear" ends it. */
async function goalCmd(arg) {
  const cur = S.cur?.view?.goal || "";
  if (!arg) { toast(cur ? `Goal: ${cur}. Type /goal clear to end it.` : "Type /goal and what should be done, e.g. /goal make every test pass", 5000); return; }
  if (/^(clear|off|stop|none|end)$/i.test(arg)) { if (S.cur) await setGoal(""); else toast("No goal is set."); return; }
  if (/^(start|resume)$/i.test(arg)) { if (S.cur) await goalOp(arg.toLowerCase()); else toast("No goal is set."); return; }
  if (S.cur) { await setGoal(arg); return; }                  // this chat: the rubric comes first, then the work
  S.pendingGoal = arg;
  const inp = $("#input"); inp.value = arg; sendNow(false);     // a new chat is made for it; the goal is not sent as a message
}
async function goalOp(op, cur = S.cur) {
  if (!cur) return;
  try { const v = await post(`/api/agent/${cur.id}/goal`, {op, since: 1e9}); if (cur.view) { cur.view.goal = v.goal; cur.view.goal_state = v.goal_state; } window.renderGoal010?.(cur); renderBar(); }
  catch (e) { toast(e.message, 4000); }
}
async function setGoal(text, cur = S.cur) {
  if (!cur) return;
  try { const v = await post(`/api/agent/${cur.id}/goal`, {text, since: 1e9}); if (cur.view) { cur.view.goal = v.goal; cur.view.goal_state = v.goal_state; } window.renderGoal010?.(cur); renderBar(); }
  catch (e) { toast(e.message, 4000); }
}
/* Frequency of use: the commands and skills you use most come first in their menus. */
const USE = (() => { try { return JSON.parse(localStorage.getItem("mp_use") || "{}"); } catch (e) { return {}; } })();
function used(key) { USE[key] = (USE[key] || 0) + 1; try { localStorage.setItem("mp_use", JSON.stringify(USE)); } catch (e) {} }
const byUse = items => items.map((x, i) => [x, i]).sort((a, b) => (USE[b[0].k || b[0].label] || 0) - (USE[a[0].k || a[0].label] || 0) || a[1] - b[1]).map(x => x[0]);
function menuFromInput() {
  const inp = $("#input"); const v = inp.value; const pos = inp.selectionStart;
  const before = v.slice(0, pos);
  const slash = /^\/(\w*)$/.exec(before);
  const skill = /(^|\s)\$([\w-]*)$/.exec(before);
  const at = /(^|\s)@([\w./-]*)$/.exec(before);
  if (at && !slash && !skill) return mentionPop(inp, v, pos, at[2]);
  if (slash) {
    const q = slash[1].toLowerCase();
    const items = byUse(slashShown().filter(s => s[0].slice(1).startsWith(q)).map(s => ({label: s[0], desc: s[1], fn: () => { used(s[0]); if (ARG_CMDS.has(s[0])) { inp.value = s[0] + " "; inp.focus(); inp.dispatchEvent(new Event("input")); return; } inp.value = ""; s[2](); }})));
    const sk = byUse(skillsShown().filter(s => s.name.toLowerCase().startsWith(q)).map(s => ({label: skillLabel(s), k: "$" + s.name, desc: s.description, fn: () => { used("$" + s.name); inp.value = "$" + s.name + " "; inp.focus(); inp.dispatchEvent(new Event("input")); }}))).slice(0, 5);
    return items.length || sk.length ? inlinePop([...items, ...sk]) : closePop();
  }
  if (skill) {
    const q = skill[2].toLowerCase();
    const items = byUse(skillsShown().filter(s => s.name.toLowerCase().includes(q)).map(s => ({label: skillLabel(s), k: "$" + s.name, desc: s.description, fn: () => {
      used("$" + s.name); const start = pos - skill[2].length - 1; inp.value = v.slice(0, start) + "$" + s.name + " " + v.slice(pos); inp.focus();
    }})));
    return items.length ? inlinePop(items.slice(0, 7)) : closePop();      // Miller: a short list to scan
  }
  if ($("#pop.inline")) closePop();
}

/* @ in the composer: pick a file in this chat's folder; it is attached when the message is sent (@path). */
let MENTION_T = null, MENTION_Q = null;
function mentionPop(inp, v, pos, q) {
  const root = S.cur?.view?.workdir || S.draft.project || (S.draft.pid && (S.pj || []).find(p => p.id === S.draft.pid)?.link?.path) || "";   // a new chat in a project: the project's folder
  if (!root) { if ($("#pop.inline")) closePop(); return; }
  clearTimeout(MENTION_T); MENTION_Q = q;
  MENTION_T = setTimeout(async () => {
    const sym = (q || "").length >= 2 ? api(`/api/fs/symbols?root=${encodeURIComponent(root)}&q=${encodeURIComponent(q)}`).catch(() => ({results: []})) : Promise.resolve({results: []});
    let r, s; try { [r, s] = await Promise.all([api(`/api/fs/search?root=${encodeURIComponent(root)}&q=${encodeURIComponent(q || ".")}`), sym]); } catch (e) { return; }
    if (MENTION_Q !== q || $("#input") !== inp) return;
    const put = text => {
      const cur = inp.value, p2 = inp.selectionStart, start = cur.lastIndexOf("@", p2 - 1);
      inp.value = cur.slice(0, start) + text + " " + cur.slice(p2); inp.focus();
      const c = start + text.length + 1; inp.setSelectionRange(c, c); inp.dispatchEvent(new Event("input"));
    };
    const hits = (r.results || []).sort((a, b) => a.path.length - b.path.length).slice(0, (s.results || []).length ? 5 : 8);
    const syms = (s.results || []).slice(0, 5);          // functions and classes: @path:line (name)
    if (!hits.length && !syms.length) { if ($("#pop.inline")) closePop(); return; }
    inlinePop([...hits.map(h => ({label: "@" + h.path, desc: h.dir ? "folder" : "", fn: () => put("@" + h.path)})),
      ...syms.map(x => ({label: `${x.name}`, desc: `${x.kind} · ${x.path}:${x.line}`, fn: () => put(`@${x.path}:${x.line} (${x.kind} ${x.name})`)}))], T("composer.files_list"));
  }, 120);
}
/* Up and Down in an empty composer walk back through the messages you sent (newest first), as in a terminal. */
const SENT_KEY = "mp_sent";
function sentList() { try { return JSON.parse(localStorage.getItem(SENT_KEY) || "[]"); } catch (e) { return []; } }
function rememberSent(text) {
  if (!text || S.cur?.view?.incognito || S.draft.incognito) return;          // incognito chats leave nothing behind
  const l = sentList().filter(x => x !== text); l.push(text);
  try { localStorage.setItem(SENT_KEY, JSON.stringify(l.slice(-100))); } catch (e) {}
}
function recallSent(inp, dir) {
  const l = sentList(); if (!l.length) return false;
  if (S.recall == null) { if (inp.value.trim()) return false; S.recall = l.length; }
  else if (inp.value !== l[S.recall]) { S.recall = null; return false; }      // edited: stop walking history
  const n = S.recall + dir;
  if (n < 0) return true;
  if (n >= l.length) { S.recall = null; inp.value = ""; inp.dispatchEvent(new Event("input")); return true; }
  S.recall = n; inp.value = l[n]; inp.dispatchEvent(new Event("input")); inp.setSelectionRange(inp.value.length, inp.value.length);
  return true;
}
/* ================================== popovers ================================== */
function closePop() { const p = $("#pop"); if (p?.classList.contains("inline")) comboList($("#input"), null); shutMenu(p); document.removeEventListener("mousedown", popAway); }
// Esc closes one thing, the top-most: a menu, search, a window, a sidebar over the chat, then the side panel.
function escClose() {
  if ($("#ctx")) return closeCtx(), true;
  if ($("#pop")) return closePop(), true;
  if ($("#srch")) return closeSearch(), true;
  const sc = $(".scrim:not(.dlg-scrim)");
  if ($("#onb:not([hidden]), .dlg-scrim")) return true;      // these close with keys of their own
  if (sc) return byeScrim(sc), true;
  const mp = $(".mem-pop, .routemenu");                      // what a chat remembers, where a memory comes from, the kind of task
  if (mp) return mp.close ? mp.close(true) : mp._close(), true;
  if (narrow() && $("#app").classList.contains("sideopen")) return toggleSide(), true;
  if (S.panel && !$("#panel").hidden && !$("#app").classList.contains("pvopen")) return togglePanel(S.panel), true;
  return false;
}
function popAway(e) { if (!e.target.closest("#pop") && !e.target.closest(".pill") && !e.target.closest(".chip")) closePop(); }
function openPop(anchor, html, {above = true, width} = {}) {
  closePop();
  const p = document.createElement("div"); p.className = "pop"; p.id = "pop"; p._opener = anchor; p.innerHTML = html; if (width) p.style.width = Math.min(width, innerWidth - 16) + "px";
  document.body.appendChild(p);
  // One highlighted row: the pointer moves the same .act the arrow keys move, so a hovered row and a keyboard row are
  // never shaded together.
  p.addEventListener("mousemove", e => {
    const b = e.target.closest(".opt"); if (!b || b.classList.contains("act") || b.disabled) return;
    $$(".opt.act", p).forEach(x => x.classList.toggle("act", false)); b.classList.add("act");
    if (p.classList.contains("inline")) { S.popAct = $$(".opt", p).indexOf(b); comboList($("#input"), $(".pl", p), $$(".opt", p), S.popAct); }
  });
  // Over or under the anchor, never on it: the side it is on while it fits there, else the one with more room, and there it
  // scrolls. The / and @ lists keep off the line being typed when a small window has no room beside the whole box.
  p._place = () => {
    p.style.maxHeight = "";
    let r = anchor.getBoundingClientRect(); const h = p.offsetHeight, x = r.left;
    if (p.classList.contains("inline") && Math.max(r.top, innerHeight - r.bottom) < 174) r = $("#input").getBoundingClientRect();
    const room = up => (up ? r.top : innerHeight - r.bottom) - 14;
    if (p._up === undefined || h > room(p._up)) p._up = h <= room(above) ? above : h <= room(!above) ? !above : room(true) >= room(false);
    const max = Math.max(72, Math.min(h, room(p._up)));
    p.style.maxHeight = max + "px";
    p.style.left = Math.max(8, Math.min(innerWidth - p.offsetWidth - 8, x)) + "px";
    p.style.top = Math.max(8, p._up ? r.top - max - 6 : r.bottom + 6) + "px";
  };
  p._place();
  setTimeout(() => document.addEventListener("mousedown", popAway), 0);
  return p;
}
function inlinePop(items, name = T("composer.commands_list")) {
  const rows = items.map((it, i) => `<button class="opt ${i === 0 ? "act" : ""}" data-i="${i}" tabindex="-1"><span class="ol"><b>${esc(it.label)}</b><span class="od">${esc(it.desc || "")}</span></span></button>`).join("");
  let p = $("#pop.inline");      // while you type the open list only changes its rows
  if (p) $(".pl", p).innerHTML = rows; else { p = openPop($("#composer"), `<div class="pl">${rows}</div>`, {width: 420}); p.classList.add("inline"); }
  $(".pl", p).scrollTop = 0; p._place();
  S.popItems = items; S.popAct = 0;
  comboList($("#input"), $(".pl", p), $$(".opt", p), 0, name);
  $$(".opt", p).forEach(b => b.onmousedown = e => { e.preventDefault(); closePop(); items[+b.dataset.i].fn(); });
}
function popKey(k) {
  const p = $("#pop.inline"); const opts = $$(".opt", p);
  if (k === "ArrowDown") S.popAct = (S.popAct + 1) % opts.length; else if (k === "ArrowUp") S.popAct = (S.popAct - 1 + opts.length) % opts.length;
  else { const it = S.popItems[S.popAct]; closePop(); it.fn(); return; }
  opts.forEach((o, i) => o.classList.toggle("act", i === S.popAct)); opts[S.popAct].scrollIntoView({block: "nearest"});
  comboList($("#input"), $(".pl", p), opts, S.popAct);
}
// The Claude Code agent may run on the user's own Claude plan (docs/PROVIDERS.md). Said wherever that sign-in is offered.
const CLAUDE_TERMS = "Only the Claude Code agent uses this sign-in, on this computer, for you alone. meshpool never reads it. Your own agreement with Anthropic applies to this usage; meshpool does not check it, and Anthropic has not confirmed that a Claude plan may be used this way and can limit an account. An Anthropic API key is the recommended way.";
function claudeSigninLine(s) {   // the running Claude sign-in: Anthropic's link when no browser opened, or why it failed
  if (!s) return "";
  if (s.failed) return `<small class="bad">${esc(s.message || "Claude Code could not save your login.")}</small>`;
  if (s.url) return `<small>Sign-in open. If no browser opened: <a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">open Anthropic's sign-in page</a>.</small>`;
  return s.running ? `<small>Sign-in open in your browser.</small>` : "";
}
function harnessPop(anchor) {
  const cur = cfg().harness;
  const groups = [["any", "Automatic"], ["cowork", "For documents and research"], ["code", "For code"]];
  const html = `<div class="pl">${groups.map(([m, lb]) => {
    const hs = S.harnesses.filter(h => !h.error && !h.hidden && h.available !== false && h.mode === m); if (!hs.length) return "";
    return `<div class="grp">${lb}</div>` + hs.map(h => `<button class="opt" data-id="${esc(h.id)}" title="${esc(h.description || "")}" ${h.ready === false ? "style='opacity:.6'" : ""}><span class="ol">${esc(h.name)}${h.ready === false ? " · needs setup" : ""}<span class="od">${esc(h.ready === false ? (h.setup || "") : h.id === "claude-agent" && h.runs_on ? "On " + h.runs_on : (h.tagline || h.description || ""))}</span></span>${h.id === cur ? `<span class="on">${ICON.check}</span>` : ""}</button>`).join("");
  }).join("")}</div><div class="pf"><button class="opt" id="hManage">${ICON.plus}<span class="ol">Add or manage agents</span></button></div>`;
  const p = openPop(anchor, html, {width: 380});
  $$(".opt[data-id]", p).forEach(b => b.onclick = async () => {
    closePop(); const id = b.dataset.id;
    if (harness(id).ready === false) { openSettings(harness(id).login ? "harnesses" : "general"); return; }
    if (S.cur) {                                   // the chat continues on the new agent, with what was said so far
      if (id === S.cur.view.harness.id) return;
      try { const v = await post(`/api/agent/${S.cur.id}/harness`, {harness: id, since: 1e9}); S.cur.view.harness = v.harness || harness(id); }
      catch (e) { return toast(e.message); }
      renderBar(); return;
    }
    S.draft.harness = id; renderBar(); renderHero();
  });
  $("#hManage").onclick = () => { closePop(); openSettings("harnesses"); };
}
function agentFor(prov) {   // the agent to switch to for a model the current agent cannot run
  const mine = curMode() === "code" ? "meshpool-code" : "meshpool-work";
  return harness(mine).providers?.includes(prov) ? mine : (S.harnesses.find(h => h.providers?.includes(prov) && h.available !== false) || {}).id;
}
async function connectProvider(g) {   // a provider that is not set up yet: sign in, or add its key in Settings
  closePop();
  if (g.id === "chatgpt") {
    try { const r = await post("/api/harness-login", {id: g.id}); toast(r.message); } catch (e) { return toast(e.message); }
    const t0 = Date.now(); const tick = async () => { await loadModels(true); const ok = (S.models.groups || []).find(x => x.id === g.id)?.ready; if (ok) { await loadHarnesses(); await loadSettings(); renderBar(); toast(g.name + " is connected."); } else if (Date.now() - t0 < 600000) setTimeout(tick, 4000); };
    setTimeout(tick, 4000); return;
  }
  openSettings("general");
}
async function pickModel(id) {
  const c = cfg(); const h = harness(c.harness); const prov = provOf(id);
  const auto = h.type === "auto" || !S.cur;
  if (h.providers && !h.providers.includes(prov) && !auto) {
    const to = agentFor(prov); if (!to) return toast("None of your agents can run that model.");
    const why = `${h.name} can’t run ${(S.models.groups || []).find(g => g.id === prov)?.name || "these"} models`;
    toast(`${why}, so this opened a new chat with ${harness(to).name}.`); newThread();
    S.draft.harness = to; S.draft.model = id; store("model", id); renderBar(); renderHero(); return;
  }
  if (!S.cur) { S.draft.model = id; store("model", id); renderBar(); return; }
  if (S.cur && h.type === "acp" && S.cur.view?.harness?.provider && prov !== S.cur.view.harness.provider) {
    toast(`This chat runs ${h.name} on ${S.cur.view.harness.runs_on}, so this opened a new chat for that model.`);
    newThread(); S.draft.harness = h.id; S.draft.model = id; store("model", id); renderBar(); renderHero(); return;
  }
  setModel(id);
}
/* "$0.27 in, $1.08 out per 1M tokens": the price models() found for the model on this endpoint, or "" when unknown. */
function priceLine(p) {
  if (!p || p.in == null || p.out == null) return "";
  const f = v => "$" + (v < 0.1 ? Number(v).toFixed(3) : Number(v).toFixed(2)).replace(/(\.\d\d)0$/, "$1");
  return `${f(p.in)} in, ${f(p.out)} out per 1M tokens`;
}
function modelPop(anchor) {
  const c = cfg(); const h = harness(c.harness);
  const M = S.models || {models: [], favorites: [], groups: []};
  const own = S.cur && h.models !== "meshpool" ? (S.cur.view?.harness_models || []) : [];   // models a running agent offers itself
  // First choose where the model runs (a tab per provider), then the model.
  const keyName = (M.groups || []).find(g => g.id === "key")?.name || "meshpool";
  const TABS = [["key", keyName, ["key"]]];        // 0.0.47: models run on your meshpool account only
  let tab = (TABS.find(t => t[2].includes(provOf(c.model))) || TABS[0])[0];
  const tabBtn = ([id, name, gs]) => { const on = (M.groups || []).some(g => gs.includes(g.id) && g.ready); return `<button type="button" role="tab" data-tab="${id}" aria-selected="${id === tab}" style="flex:1;padding:8px 4px;border-radius:var(--r-s);border:1px solid ${id === tab ? "var(--pool)" : "var(--line)"};background:${id === tab ? "var(--pool-soft)" : "transparent"};color:var(--ink);font:inherit;font-size:13px;cursor:pointer">${esc(name)}${on ? "" : ` <span style="color:var(--ink-3)">· set up</span>`}</button>`; };
  const p = openPop(anchor, `<div class="ph"><div role="tablist" aria-label="Where the model runs" id="mtabs" style="display:flex;gap:4px;margin-bottom:4px"></div><input id="mq" placeholder="Search models" aria-label="Search models"></div><div class="pl" id="ml"></div>
    <div class="pf" style="display:flex;gap:4px"><button class="opt" id="mRefresh" style="flex:1">${ICON.refresh}<span class="ol">Refresh</span></button><button class="opt" id="mManage" style="flex:1">${ICON.gear}<span class="ol">meshpool account</span></button></div>`, {width: 440});
  const draw = () => {
    $("#mtabs").innerHTML = TABS.length > 1 ? TABS.map(tabBtn).join("") : "";
    $$("#mtabs [data-tab]").forEach(x => x.onclick = () => { tab = x.dataset.tab; draw(); $("#mq").focus(); });
    const shown = (TABS.find(t => t[0] === tab) || TABS[0])[2];
    const q = $("#mq").value.trim().toLowerCase();
    const hit = m => !q || m.id.toLowerCase().includes(q) || modelName(m.id).toLowerCase().includes(q) || (m.provider || "").toLowerCase().includes(q);
    const sub = (m, note) => note || [m.good_for, priceLine(m.price)].filter(Boolean).join(" · ");
    const row = (m, note) => `<button class="opt" data-id="${esc(m.id)}" ${note ? "style='opacity:.7'" : ""}><span class="ol">${esc(modelLabel(m.id, M.models))}${m.id === M.default ? ` <span class="cap">recommended</span>` : ""}${sub(m, note) ? `<span class="od">${esc(sub(m, note))}</span>` : ""}</span>${m.id === c.model ? `<span class="on">${ICON.check}</span>` : ""}${provOf(m.id) === "key" ? `<span class="star ${M.favorites.includes(m.id) ? "f" : ""}" data-star="${esc(m.id)}" title="Favorite">${ICON.star}</span>` : ""}</button>`;
    let html = "";
    if (own.length) html += `<div class="grp">${esc(h.name)} on ${esc(h.runs_on || "its account")}</div>` + own.filter(m => !q || (m.name || m.id).toLowerCase().includes(q)).map(m => `<button class="opt" data-own="${esc(m.id)}"><span class="ol">${esc(m.name)}</span>${m.id === c.model || bareModel(c.model) === m.id ? `<span class="on">${ICON.check}</span>` : ""}</button>`).join("");
    const favs = M.models.filter(m => M.favorites.includes(m.id) && hit(m) && shown.includes(provOf(m.id)));
    if (favs.length && !own.length) html += `<div class="grp">Favorites</div>` + favs.map(m => row(m)).join("");
    for (const g of (M.groups || []).filter(g => shown.includes(g.id))) {
      const can = !h.providers || h.providers.includes(g.id);
      const note = can ? "" : `Runs in ${harness(agentFor(g.id) || "").name || "another agent"}`;
      html += `<div class="grp">${esc(g.name)}</div>`;
      if (!g.ready) { if (g.id === "chatgpt" && chatgptSignInGone()) continue; if (!q) html += `<button class="opt" data-connect="${esc(g.id)}"><span class="ol">${T('signin.button')}<span class="od">${T('signin.models_text')}</span></span></button>`; continue; }
      const rows = g.models.filter(hit);
      if (g.error && !q) html += `<div class="pe">${esc(g.error)}</div>`;
      // one heading per maker when the list has more than one (meshpool, DeepSeek, OpenAI...)
      const makers = new Set(rows.map(m => m.provider || ""));
      let last = null;
      html += rows.map(m => { const head = makers.size > 1 && m.provider !== last ? `<div class="grp sub">${esc(m.provider || "Other")}</div>` : ""; last = m.provider; return head + row(m, note); }).join("");
    }
    if (!html) html = `<div class="pe">No models match.</div>`;
    $("#ml").innerHTML = html; p._place();
    $$("#ml .opt[data-id]").forEach(b => b.onclick = async e => {
      const st = e.target.closest("[data-star]");
      if (st) { e.stopPropagation(); const on = !M.favorites.includes(st.dataset.star); try { S.models = await post("/api/models/favorite", {id: st.dataset.star, on}); Object.assign(M, S.models); draw(); } catch (err) { toast(err.message); } return; }
      closePop(); pickModel(b.dataset.id);
    });
    $$("#ml .opt[data-own]").forEach(b => b.onclick = () => { closePop(); setModel(b.dataset.own); });
    $$("#ml .opt[data-connect]").forEach(b => b.onclick = () => connectProvider((M.groups || []).find(g => g.id === b.dataset.connect)));
  };
  $("#mq").oninput = draw; draw(); $("#mq").focus();
  $("#mq").onkeydown = e => { if (e.key === "Enter") { const first = $("#ml .opt"); if (first) first.click(); } };
  $("#mRefresh").onclick = async () => { await refreshModels(); Object.assign(M, S.models); draw(); };
  $("#mManage").onclick = () => { closePop(); openSettings("general"); };
}
/* ================================== threads ================================== */
// One key per place the box belongs to: a chat, a project's page, or the new-chat home. Saving and restoring used two
// different rules, so a draft typed on a project's page was saved as the new-chat draft: it showed up in New chat and
// was gone from the project.
function draftKey() { return "mp_draft_" + (S.cur?.id || (S.view === "project" && S.pjId ? "pj_" + S.pjId : "new")); }
function restoreDraft() {
  let v = ""; try { v = sessionStorage.getItem(draftKey()) || ""; } catch (e) {}
  const inp = $("#input"); if (inp && v && !inp.value) { inp.value = v; inp.dispatchEvent(new Event("input")); }
}
// A new chat. Without an argument: a plain chat that needs no folder. With a folder path (old scripts): a chat in that
// folder. With {pid}: a chat in that project (its page, with the message box at the bottom). From an open chat, New stays
// where that chat is: its project, or none. With none open, or {last: true} (a folder was just added): the last one used.
function newThread(opt) {
  if (opt && typeof opt === "object" && opt.pid) return openProject(opt.pid, {focus: true});
  const from = S.view === "chat" && S.mode !== "code" && !opt?.last && S.cur?.view, inPj = from && S.pj.find(p => p.id === from.project_id && !p.link?.missing);
  const where = opt !== undefined && !opt?.last ? {project: "", pid: ""} : from ? {project: "", pid: inPj?.id || ""} : lastWhere();
  clearColHandlers(); window.navPush?.("new:");
  if (S.cur || S.view !== "chat") leavePreview();      // (not at start-up, when nothing was open before this)
  leaveChat(S.cur);
  S.view = "chat"; S.pjId = ""; if (S.mode !== "code") panelAway();      // a new chat has nothing to show in it yet
  S.draft.project = typeof opt === "string" ? opt : where.project;
  S.draft.pid = where.pid; S.draft.incognito = false; S.draft.exclude = [];
  { const i = $("#input"); if (i && !(opt && typeof opt === "object")) { i.value = ""; i.style.height = "auto"; } }
  attachLeft(); S.cur = null; S.attachments = []; renderAttach(); setWorking(null); $("#col").classList.remove("loading"); arrived();
  window.renderGoal010?.(null);                        // a new chat has no goal card
  S.draft.harness = modeHarness(); S.draft.mode = "";
  renderTop(); renderBar(); renderHero(); renderSide(); renderPanel();
  restoreDraft(); $("#input").focus();
  if (S.booted) loadSettings().catch(() => {});        // the mode by Send, if it was saved elsewhere meanwhile
}
const STARTERS = [       // what a banker or analyst does first: four buttons, each fills the message box (strings/*.json: starter.*)
  ...["deck", "spread", "dcf", "summary"].map(k => [T("starter." + k), T("starter." + k + "_prompt")]),
];
/* ---------- opening a chat, live delivery, scrolling ----------
   A chat is built off-screen (cur.stage) and swapped in whole, so switching never shows a blank or half-built list.
   Live events arrive over a Server-Sent Events stream (polling stays as the fallback and as a slow safety net) and are
   queued; one requestAnimationFrame loop applies them, a few characters per frame, so text flows instead of arriving
   in lumps. The reply is rendered as Markdown while it streams, into the same node it ends in. */
const CACHE = new Map();                         // chat id -> {log, total, next, epoch, view}: reopening replays it, then fetches only what is new
const colEl = () => S.cur?.stage || $("#col");
function stashChat(cur) {
  if (!cur || cur.stage || !cur.log || !cur.log.length || cur.log.length > 12000) return;
  try { flushQ(cur); } catch (e) { return; }
  const view = Object.assign({}, cur.view); delete view.events; delete view.prefill;
  CACHE.delete(cur.id); CACHE.set(cur.id, {log: cur.log.slice(), total: cur.total, next: cur.next || 0, epoch: cur.epoch, view, turn: cur.turn});
  while (CACHE.size > 6) CACHE.delete(CACHE.keys().next().value);
}
/* The reader's place in a chat, kept while the app is open (0.0.52): leaving a chat remembers what was at the top of the
   view, and opening it again puts that back. Held as an item (the user's Nth message, then the Kth item after it) and how
   far into it, never as pixels: older items are guesses until they are near the screen, and a chat may have grown while
   nobody looked. A reader at the end has no place to keep: that chat opens at the latest message, as one never opened. */
const PLACE = new Map(), isItem = n => n.nodeType === 1 && n.matches(".msg-user, .msg-ai, details.work");
// The window loaded again (an update, a page that had to start over) comes back to the line being read; the app opened anew starts at the latest message.
try { const p = JSON.parse(sessionStorage.getItem("mp_place") || "null"); if (p) PLACE.set(p.id, p.at); } catch (e) { /* no storage */ }
window.addEventListener("pagehide", () => { try { const c = S.cur; if (c && S.view === "chat") keepPlace(c); const at = c && PLACE.get(c.id); if (at) sessionStorage.setItem("mp_place", JSON.stringify({id: c.id, at})); else sessionStorage.removeItem("mp_place"); } catch (e) { /* leaving goes on */ } });
function chatItems(box, out = []) {              // every item in order, those in parked blocks too
  for (const n of PARKED.get(box)?.kids || box.childNodes) { if (n.classList?.contains("hist")) chatItems(n, out); else if (isItem(n)) out.push(n); }
  return out;
}
function keepPlace(cur) {
  const conv = $("#conv"), col = $("#col"); if (cur.stage || !conv || !col) return;      // still being drawn: the place it has stands
  const gap = conv.scrollHeight - conv.scrollTop - conv.clientHeight;
  // the scroll event comes a frame later: a move up just made counts, text that just grew under a reader at the end does not
  if (gap < 8 || S.pinned && !(gap >= 80 && conv.scrollTop < S.convTop - 2 && !S.drew && convLen(conv) === S.convLen)) { PLACE.set(cur.id, null); return; }
  const box = conv.getBoundingClientRect(), top = box.top;
  // What is drawn at the top edge, asked first: after a long drag of the scroll bar WebKit's layout can be some screens
  // away from what it shows. The layout answers when nothing is drawn there yet, or a dialog covers the chat.
  let at = null;
  for (let y = 1; y < conv.clientHeight && !at; y += 8) {
    const under = document.elementsFromPoint(box.left + box.width / 2, top + y); if (under.some(n => PARKED.has(n))) break;
    at = under.find(n => isItem(n) && (n.parentElement === col || n.parentElement.classList.contains("hist")));
  }
  if (!at) for (at = col; at === col || at?.classList.contains("hist");) {
    unparkBlock(at);                               // a jump lands on a parked block before its elements are back
    const ns = [...at.children].filter(n => n.classList.contains("hist") || isItem(n));
    at = ns.find(n => n.getBoundingClientRect().bottom > top) || ns[ns.length - 1];
  }
  if (!at) return;
  const items = chatItems(col), i = items.indexOf(at), us = items.slice(0, i + 1).filter(n => n.classList.contains("msg-user"));
  PLACE.set(cur.id, {u: us.length, k: us.length ? i - items.indexOf(us[us.length - 1]) : i, off: top - at.getBoundingClientRect().top});
}
let nearIO = null;
// Puts the kept place at the top of the view. Answers with the function that does it, to be called again as the sizes
// near it turn real, or null when there is no place (or no such item any more).
function toPlace(cur) {
  const p = cur.place, conv = $("#conv"), col = $("#col"); if (!p) return null;
  const items = chatItems(col), us = items.filter(n => n.classList.contains("msg-user")); if (us.length < p.u) return null;
  const from = p.u ? items.indexOf(us[p.u - 1]) : 0, end = us[p.u] ? items.indexOf(us[p.u]) : items.length;
  const i = Math.min(from + p.k, end - 1), el = items[i]; if (!el) return null;
  // WebKit (the macOS window) keeps a block inside a skipped block at a stale size, some 1000 px for 13,800, until its
  // height is asked for: the column came out a sixth as long and the place was cut off at its end.
  const real = () => { for (const h of $$(".hist", col)) void h.offsetHeight; }; real();
  // What is about to be on screen gets its real size before the first paint, as the newest items do (.settle in app.css).
  // It keeps it until it is well off screen: given back to content-visibility two frames later, the outer block, the
  // block and the item each waited for the browser to find them near the screen again, and the chat was painted empty.
  nearIO?.disconnect();
  nearIO = new IntersectionObserver(es => { for (const e of es) if (!e.isIntersecting) { e.target.classList.remove("near"); nearIO.unobserve(e.target); } }, {root: conv, rootMargin: "1000px 0px"});
  const near = new Set();
  for (const n of items.slice(Math.max(0, i - 6), i + 12 + Math.ceil(conv.clientHeight / 40))) for (let x = n; x && x !== col; x = x.parentElement) near.add(x);
  near.forEach(n => { n.classList.add("near"); nearIO.observe(n); });
  const go = () => { real(); conv.scrollTop += el.getBoundingClientRect().top - conv.getBoundingClientRect().top + Math.min(p.off, el.offsetHeight); S.convTop = conv.scrollTop; };
  S.pinned = false; S.userScrollAt = 0; go();
  if ($(".appr:not(.done), .qcard:not(.done)", col)) answerWaiting();
  return go;
}
function leaveChat(cur) {
  arrived(); leaveToasts();
  if (!cur) return;
  keepPlace(cur);
  clearTimeout(cur.pollT); stopStream(cur); clearTimeout(cur.sseT);
  stashChat(cur); EASE.clear(); if (typeof closePreview === "function") closePreview(true);
}
/* From a page, a project or the start screen to a chat that takes a moment to draw (0.0.52): what is being left stays as it
   was, whole, and the chat replaces it in one step. Its header and message box used to come first, around the old page.
   A chat that takes longer (a slow computer) shows its frame and its shape in grey rather than hold the page being left. */
let arriveMs = 4000, arriveT = 0;
function arrive(cur, from) {
  cur.arriving = true;
  if (from === "chat") {                         // the other chat, dimmed, for a moment; then this one's own empty page
    clearTimeout(arriveT);
    arriveT = setTimeout(() => waitCol(cur), 700);
    return;
  }
  if (from === "home") { $("#col")?.replaceChildren(); clearTimeout(arriveT); arriveT = setTimeout(() => waitCol(cur), 250); return; }
  $("#app").classList.add("arriving"); clearTimeout(arriveT);
  arriveT = setTimeout(() => { waitCol(cur); arrived(); }, arriveMs);
}
// A chat that is not there yet: its shape in grey, so a wait of a second never looks like an empty chat.
function waitCol(cur) {
  if (S.cur !== cur || !cur.stage) return;
  emptyCol(`<div class="note opening" role="status"><span class="sr">${T("chat.opening")}</span>${[42, 0, 96, 88, 93, 60, 0, 90, 74].map((w, i) => `<i class="sk-bar ${i ? "" : "mine"}" style="width:${w}%"></i>`).join("")}</div>`);
}
function emptyCol(html) { const c = $("#col"); if (!c) return; c.classList.remove("loading"); c.innerHTML = html || ""; }
function arrived() { clearTimeout(arriveT); $("#app")?.classList.remove("arriving"); }
function beginStage(cur) {                       // the next events build a detached list; commitStage swaps it in
  cur.stage = document.createElement("div"); cur.group = null; cur.live = null; cur.liveText = ""; cur.held = null; cur.thought = null; cur.plan = null; cur.planEv = null; cur.mcpNote = null; cur.route = null; cur.subs = null; cur.tools = {}; cur.q = []; cur.ready = false;
  $("#col")?.classList.add("loading");
}
function commitStage(cur) {
  const st = cur.stage; if (!st) return;
  cur.stage = null; cur.arriving = false; EASE.clear(); arrived();
  const col = $("#col"); col.replaceChildren(...st.childNodes); col.classList.remove("loading");
  for (const n of col.children) n.classList.remove("enter");
  for (const w of $$(".hist[data-unwatched]", col)) { delete w.dataset.unwatched; parkWatch(w); }      // folded before it was shown (foldStage)
  foldHistory(col);
  // Items are drawn only near the screen (content-visibility), and until then count as 96 px guesses: the column was
  // scrolled to the end of the guesses, painted its top or middle for a frame, then jumped down. The scroll event of
  // that jump arrived after the real heights, read as the reader scrolling up and unpinned the chat, so about one open
  // in six stayed at the top (UX audit 0.0.18). The newest items get their real size before the first paint (.settle
  // in app.css), and scroll events until the second frame never unpin.
  col.classList.add("settle"); const mine = S.settling = {};         // the chat drawn after this one has its own
  const find = cur.find; cur.find = "";
  const place = find ? null : toPlace(cur), still = () => { if (place && onScreen(cur) && !S.pinned && !S.userScrollAt) place(); };
  S.placing = still;                              // sizes that turn real within a frame are answered before it is painted (setupScroll)
  if (!place) scrollConv(cur, true);
  if (cur.live) easeStart(cur.live);
  requestAnimationFrame(() => { still(); requestAnimationFrame(() => {
    if (S.settling && S.settling !== mine) return;
    still(); col.classList.remove("settle"); still(); S.settling = false; if (S.placing === still) S.placing = null;
    if (find && onScreen(cur)) findInChat(find); else if (S.pinned) scrollConv(cur);
  }); });
}
// Coming from a search: scroll to the first message that holds the words and mark the match for a moment.
function findInChat(q) {
  const col = $("#col"), conv = $("#conv"), cur = S.cur, moved = S.userScrollAt; if (!col || !conv) return false;
  const again = go => setTimeout(() => { if (onScreen(cur) && S.userScrollAt === moved) go(); }, 250);      // once more when the heights are real, unless the person has moved
  unparkAll();                                       // the search reads every message
  const words = String(q || "").toLowerCase().split(/\s+/).filter(Boolean); if (!words.length) return false;
  const phrase = words.join(" "), msgs = $$(".msg-user .b, .msg-ai", col);
  const text = el => (el.textContent || "").replace(/\s+/g, " ").toLowerCase();
  const el = msgs.find(m => text(m).includes(phrase)) || msgs.find(m => words.every(w => text(m).includes(w)));
  if (!el) { S.pinned = true; scrollConv(cur, true); return false; }
  const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let hit = null;
  for (const w of [phrase, ...words]) { tw.currentNode = el; for (let t; (t = tw.nextNode());) { const i = t.data.toLowerCase().indexOf(w); if (i >= 0) { hit = [t, i, w.length]; break; } } if (hit) break; }
  if (words.length > 3 && !(hit && hit[2] === phrase.length)) {      // a passage with bold words or links in it: its paragraph is marked, not its first "the"
    const box = $$("p, li, td, tr, h1, h2, h3, h4, blockquote", el).filter(n => text(n).includes(phrase)).pop();
    if (box) {
      const go = () => { const b = box.getBoundingClientRect(), cb = conv.getBoundingClientRect(); conv.scrollTop += b.top - cb.top - cb.height / 3; };
      S.pinned = false; box.classList.add("findline"); go(); again(go);
      setTimeout(() => box.classList.remove("findline"), 3500);
      return true;
    }
  }
  S.pinned = false;
  let mk = null;
  if (hit) { const r = document.createRange(); r.setStart(hit[0], hit[1]); r.setEnd(hit[0], hit[1] + hit[2]); mk = document.createElement("mark"); mk.className = "findhit"; r.surroundContents(mk); }
  const go = () => { const box = (mk || el).getBoundingClientRect(), cb = conv.getBoundingClientRect(); conv.scrollTop += box.top - cb.top - cb.height / 3; };
  go(); again(go);
  setTimeout(() => { if (mk && mk.isConnected) { mk.replaceWith(document.createTextNode(mk.textContent)); el.normalize(); } }, 3500);
  return true;
}
/* Long chats: with thousands of items directly in #col, every frame of a streaming reply laid out, hit-tested and
   paint-walked all of them, even though each skips its own content (content-visibility): a 3000-event chat used a
   whole core while a reply streamed (CPU audit). Older items are moved, in order, into blocks of about FOLD_SIZE, and
   the blocks into one outer block; the browser skips each block as a unit while it is off screen (.hist in app.css),
   so at the end of the chat the whole history costs one skipped box, and scrolling up opens only the blocks in view.
   (Blocks straight under #col, once drawn, still cost ~30 us each per layout; under one outer block they cost nothing.)
   A block ends before a message of the user where it can, so the space between items stays what it was. The newest
   FOLD_KEEP items always stay where they are. */
const FOLD_AT = 160, FOLD_KEEP = 40, FOLD_SIZE = 100;
/* Part two: a block far from the screen (PARK_MARGIN px) gives up its elements, which wait in memory without a render
   tree, and gets them back before it comes near. Measured on the owner's longest chat (859 messages, 938 tool rows,
   24,000 elements): the page process held 665 MB after scrolling through it, content-visibility notwithstanding
   (testkit/wk_longchat.py). The block keeps its height while parked, and the scroll position is corrected when a block
   above the screen comes back with another height (WKWebView does not anchor the scroll itself). */
const PARK_MARGIN = 3000, PARKED = new WeakMap();
let parkIO = null;
const realH = el => el.getBoundingClientRect().height;      // with its fraction: a rounded height moves everything under it
function parkWatch(w) {
  if (!window.IntersectionObserver || (typeof matchMedia === "function" && matchMedia("print").matches)) return;
  const root = $("#conv");
  if (parkIO && parkIO.root !== root) { parkIO.disconnect(); parkIO = null; }   // the chat view was drawn again
  parkIO ||= new IntersectionObserver(es => { for (const e of es) { if (e.isIntersecting) unparkBlock(e.target); else parkBlock(e.target); } },
    {root, rootMargin: `${PARK_MARGIN}px 0px`});
  parkIO.observe(w);
}
function parkBlock(w) {
  if (PARKED.has(w) || !w.isConnected || !w.childNodes.length) return;
  const sel = getSelection(); if (sel && sel.rangeCount && !sel.isCollapsed && sel.containsNode(w, true)) return;   // a selection in it stays
  if (w.contains(document.activeElement) && document.activeElement !== document.body) return;
  const h = realH(w); if (!h) return;
  PARKED.set(w, {kids: [...w.childNodes], h});
  w.style.height = h + "px"; w.replaceChildren(); w.dataset.parked = "1";
}
function unparkBlock(w) {
  const p = PARKED.get(w); if (!p) return;
  PARKED.delete(w); delete w.dataset.parked;
  const conv = $("#conv"), above = conv && w.isConnected && w.getBoundingClientRect().bottom < conv.getBoundingClientRect().top;
  w.replaceChildren(...p.kids); w.style.height = "";
  if (above) { const d = realH(w) - p.h; if (Math.abs(d) >= .5) conv.scrollTop += d; }
}
// every block is looked at again (an observer tells only of changes, so blocks opened by hand would stay open)
function parkSweep() { if (!parkIO) return; for (const w of document.querySelectorAll("#col .hist > .hist")) { parkIO.unobserve(w); parkIO.observe(w); } }
function unparkAll() {
  for (const w of document.querySelectorAll("#col .hist[data-parked]")) unparkBlock(w);
  clearTimeout(unparkAll.t); unparkAll.t = setTimeout(parkSweep, 8000);      // a search, then a rest: the far blocks close again
}
function foldSpans(kids) {                       // where the blocks begin and end
  const limit = kids.length - FOLD_KEEP, spans = [];
  for (let a = 0, i = 1; i <= limit; i++) {
    const n = i - a;
    if ((n >= FOLD_SIZE && kids[i].classList.contains("msg-user")) || n >= FOLD_SIZE * 3) { spans.push([a, i]); a = i; }
  }
  return spans;
}
const unfolded = col => [...col.children].filter(n => !n.classList.contains("hist") && n.id !== "trustBar");
function foldBlock(nodes) {
  const w = document.createElement("div"); w.className = "hist"; w.style.cssText = "content-visibility:visible;contain:layout";
  for (const n of nodes) { n.classList.remove("enter"); w.appendChild(n); }
  return w;
}
/* The same for a chat that is not shown yet (0.0.52): each block is laid out by itself in a hidden box as wide as the
   column, with room for clicks between them. The whole history measured at once held the window for most of a second. */
async function foldStage(st, live) {
  const col = $("#col"), conv = $("#conv"), kids = unfolded(st); if (!col || !conv || kids.length < FOLD_AT) return;
  const cs = getComputedStyle(col), host = document.createElement("div"), made = []; let h = 0;
  host.className = "col"; host.setAttribute("aria-hidden", "true"); host.inert = true;
  host.style.cssText = `position:absolute;visibility:hidden;top:0;height:0;overflow:hidden;box-sizing:content-box;padding:0;margin:0;max-width:none;width:${col.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)}px`;
  conv.appendChild(host);
  try {
    for (const [a, b] of foldSpans(kids)) {
      const w = foldBlock(kids.slice(a, b)); host.appendChild(w);
      const x = realH(w); h += x; w.style.cssText = `contain-intrinsic-size:auto ${x}px`; w.dataset.unwatched = "1"; made.push(w);
      await breathe(); if (!live()) return;
    }
    if (!made.length) return;
    const outer = document.createElement("div"); outer.className = "hist histo"; outer.dataset.h = String(h); outer.style.cssText = `contain-intrinsic-size:auto ${h}px`;
    outer.append(...made); st.prepend(outer);
  } finally { host.remove(); }
}
// The window got another width: every block has another height. Each is measured again, a block at a time, before it is
// scrolled to; one above the screen moves the scroll by the difference.
let foldW = 0, foldT = 0;
function foldResized(conv) {
  const w = conv.clientWidth; if (!w || w === foldW) return;
  const first = !foldW; foldW = w; if (first) return;
  clearTimeout(foldT); foldT = setTimeout(async () => {
    const outer = $("#col > .histo"); if (!outer) return;
    outer.style.contain = "layout"; outer.style.contentVisibility = "visible";
    for (const b of [...outer.children].reverse()) {
      if (foldW !== w || !b.isConnected) return;
      const top = conv.getBoundingClientRect().top, was = realH(b), above = b.getBoundingClientRect().bottom <= top;
      const p = PARKED.get(b); if (p) { PARKED.delete(b); delete b.dataset.parked; b.replaceChildren(...p.kids); b.style.height = ""; }
      b.style.contain = "layout"; b.style.contentVisibility = "visible"; const d = realH(b) - was;
      if (above && Math.abs(d) >= .5) { conv.scrollTop += d; S.convTop = conv.scrollTop; }
      await new Promise(f => requestAnimationFrame(() => f())); await breathe();        // painted once at this size: the browser keeps it
      b.style.contentVisibility = b.style.contain = "";
    }
    outer.style.contentVisibility = outer.style.contain = ""; parkSweep();
  }, 250);
}
function foldHistory(col) {
  if (!col || col.childElementCount < FOLD_AT) return 0;
  const kids = unfolded(col);
  if (kids.length < FOLD_AT) return 0;
  const spans = foldSpans(kids);
  if (!spans.length) return 0;
  const conv = $("#conv"), fromEnd = conv ? conv.scrollHeight - conv.scrollTop : 0, made = [];
  for (const [a, b] of spans) {
    const at = document.createComment(""); kids[a].before(at);
    const w = foldBlock(kids.slice(a, b)); at.replaceWith(w); made.push(w);
  }
  const hs = made.map(realH);       // one layout: the size each block keeps while it is skipped
  made.forEach((w, k) => { w.style.cssText = `contain-intrinsic-size:auto ${hs[k]}px`; parkWatch(w); });
  let outer = col.querySelector(":scope > .hist.histo");
  if (!outer) { outer = document.createElement("div"); outer.className = "hist histo"; outer.dataset.h = "0"; col.insertBefore(outer, made[0]); }
  const h = Number(outer.dataset.h || 0) + hs.reduce((x, y) => x + y, 0);
  for (const w of made) outer.appendChild(w);
  outer.dataset.h = String(h); outer.style.cssText = `contain-intrinsic-size:auto ${h}px`;
  if (conv) conv.scrollTop = S.pinned ? conv.scrollHeight : conv.scrollHeight - fromEnd;
  return made.length;
}
// Another or a new chat starts without the file preview of the last one beside it.
function leavePreview() { if (typeof PVX !== "undefined" && PVX.open) closePreview(true); }
function openThread(id, fresh, find) {
  clearColHandlers(); window.navPush?.("chat:" + id);
  if (!(S.cur && S.cur.id === id && !fresh)) leavePreview();      // a file open beside another chat is not carried into this one
  const from = S.view !== "chat" ? "page" : S.cur ? "chat" : "home";
  const seen = S.threads.find(t => t.id === id);
  if (seen?.unread) { seen.unread = false; post(`/api/threads/${id}`, {action: "seen"}).catch(() => {}); }
  if (!QUICK) store("last_chat", id);
  S.view = "chat"; S.pjId = ""; S.draft.pid = "";
  $("#app").classList.remove("sideopen");
  leaveChat(S.cur);
  const back = !S.panel && S.panelWas; if (back) S.panel = back; S.panelWas = null;      // shut by a page or a project (panelAway)
  const known = S.threads.find(t => t.id === id);
  if (known) { const m = isCodeThread(known) ? "code" : "chat"; if (S.mode !== m) { S.mode = m; if (!QUICK) store("appmode", m); syncMode(); } }
  const hit = !fresh && CACHE.get(id);
  S.cur = {id, total: 0, view: fresh ? {id, state: "starting", harness: {id: S.draft.harness}, model: S.draft.model || S.models?.default, mode: S.draft.mode || defaultMode(), events: []} : null, epoch: -1, groups: null, live: null, tools: {}, pollT: null, turn: 0, log: [], q: [], find: find || ""};
  if (!fresh && known) S.cur.view = {id, title: known.title, state: known.state, kind: known.kind, workdir: known.workdir, scratch: known.scratch, project_id: known.project_id || "", pinned: known.pinned, harness: harness(known.harness), events: [], prefill: true};
  const cur = S.cur; cur.place = !fresh && PLACE.get(id) || null;
  S.pinned = true; setWorking(null);
  window.renderGoal010?.(cur);                         // the other chat's goal card goes; this one's comes with its view
  closePop();
  beginStage(cur); arrive(cur, from);
  if (hit && hit.log.length > SLICE * 2) { cur.view = Object.assign(cur.view || {}, hit.view, {events: []}); replaySlices(cur, hit); }
  else if (hit) {                                // replay what we already had, off-screen, then ask only for the rest
    cur.view = Object.assign(cur.view || {}, hit.view, {events: []}); cur.total = hit.total; cur.next = hit.next; cur.epoch = hit.epoch; cur.turn = 0;
    for (const ev of hit.log) { cur.log.push(ev); applyEv(ev); }
    cur.turn = hit.turn || cur.turn; flushLive(cur); commitStage(cur); cur.cached = true;
  }
  renderSide(); if (cur.view) { renderTop(); renderBar(); } $("#input").value = ""; restoreDraft(); resetInput($("#input")); if (back) renderPanel(); toBox(); poll();
}
// A command's approval card for a person who does not read shell: one plain line, the file it writes shown under its name,
// and the exact command (scratch paths and all) folded under "Details".
// release review, 0.0.18: "in <folder>" only for a file that goes there; a temporary or outside place is named as such
function apWhere(f, folder) { return f.where === "outside" ? ` outside this folder (${f.path})` : f.where === "temp" ? " in a temporary folder" : ` in ${folder}`; }
// The words of a card, in the chosen language. The server writes titles in English (agent/core.py); strings/en.json holds
// each under ap.*. A title it does not know (an outside agent's own words) is asked about as it is, never guessed at.
const apTitle = s => TW("ap.", s) ?? TW("ap.", String(s).replace(/\)\?$/, ")")) ?? T("approval.other", {what: ltr(s)});
const apLine = s => TW("ap.", s) ?? s;
const apPlain = s => { const x = TW("ap.", String(s).replace(/\?$/, "") + "?") ?? TW("ap.", s); return x === null || MP_LANG === "en" ? String(s) : x.replace(/[?\u061f]$/, ""); };   // the same words, not asked
function plainApproval(ev, folder) {   // the plain line, never the title twice
  const f = ev.file, line = f ? `Save ${f.name}${apWhere(f, folder)}${f.run ? " and run it" : ""}` : String(ev.sum || "");
  return `${!f && line.replace(/\?$/, "") === String(ev.title || "").replace(/\?$/, "") ? "" : `<p class="apone">${esc(apPlain(line))}</p>`}${f ? `<div class="apfile"><span class="apfn">${esc(f.name)}</span><pre>${esc(f.text)}</pre></div>` : ""}<details class="apdet"><summary>${T("file.details")}</summary><pre>${esc(ev.detail)}</pre></details>`;
}
function resetChat(cur) {                        // the history changed under us (undo, rewind): rebuild from the start
  stopStream(cur); cur.total = 0; cur.next = 0; cur.log = []; cur.epoch = -2; cur.turn = 0; cur.resets = (cur.resets || 0) + 1; beginStage(cur);
}
async function poll() {
  const cur = S.cur; if (!cur || cur.slicing) return;        // its history is being drawn: that ends in a poll of its own
  clearTimeout(cur.pollT);
  let v; const resets = cur.resets;
  try { v = await api(`/api/agent/${cur.id}?since=${cur.total}`); }
  catch (e) {
    if (S.cur !== cur) return;
    if (/not found/i.test(e.message)) { colEl().insertAdjacentHTML("beforeend", `<div class="note bad">This chat is gone.</div>`); commitStage(cur); return; }
    cur.fails = (cur.fails || 0) + 1;            // keep trying: one dropped request must not freeze a running chat
    if (cur.arriving && cur.stage && !$("#col > .noopen")) {      // the chat that was open stayed on screen under this one's name
      arrived(); emptyCol(`<div class="note noopen">${T("chat.not_opened")} <button class="linkbtn" type="button">${T("chat.try_again")}</button></div>`);
      $("#col > .noopen button").onclick = () => { if (S.cur === cur) { cur.fails = 0; poll(); } };
    }
    let n = $("#pollErr"); if (!n && cur.fails > 1) { ($("#col") || colEl()).insertAdjacentHTML("beforeend", `<div class="note bad" id="pollErr"></div>`); n = $("#pollErr"); }
    // One state, said once (F13): the line says it is reconnecting and the footer says the same, not "Writing".
    if (n) { n.textContent = "meshpool lost touch with this chat. Reconnecting. If it does not come back, reload the window. "; if (!$("button", n)) { const b = document.createElement("button"); b.className = "linkbtn"; b.textContent = "Reload"; b.onclick = () => location.reload(); n.appendChild(b); } }
    if (cur.fails > 1 && S.stopping) { S.stopping = false; renderBar(); }
    cur.pollT = setTimeout(poll, Math.min(15000, 500 * 2 ** cur.fails));
    return;
  }
  if (S.cur !== cur || cur.slicing) return;         // an answer that crossed another one: the first is being drawn
  if (cur.resets !== resets) return poll();         // asked before an undo or rewind: only the end of the chat, never its start. Or before a mode was picked: the old one
  if (cur.fails) { cur.fails = 0; $("#pollErr")?.remove(); }
  if (cur.stage && !cur.total && (v.events || []).length > SLICE * 2) {
    const st = cur.stage; cur.slicing = true;
    try { await drawSlices(cur, v, st); } finally { cur.slicing = false; }
    if (S.cur !== cur) return;
    if (cur.stage !== st) return poll();         // undone or rewound meanwhile: a new list was begun
  }
  const before = cur.total;
  const again = ingest(cur, v);
  if (again) return poll();
  const busy = ["starting", "working", "waiting"].includes(v.state);
  if (busy) startStream(cur);
  // A chat that is not running changes only when someone else touches it: look rarely, and less often the longer it stays quiet.
  cur.quiet = busy || cur.total !== before ? 0 : (cur.quiet || 0) + 1;
  const delay = busy ? (document.hidden ? 2000 : (cur.es && cur.es.readyState === 1) || cur.relay ? 4000 : 400)
    : document.hidden ? 60000 : Math.min(30000, 5000 * (1 + cur.quiet));
  cur.pollT = setTimeout(poll, delay);
}
// A long history is drawn a slice at a time, off screen, with room for clicks and keys between the slices: 3,000 items in
// one go held the window for 0.6 s, and for over 2 s on a slow computer. The last item is left to ingest, which shows the
// chat: with a whole slice left, ingest folded a second part of the history as the chat appeared.
const SLICE = 150, breathe = () => new Promise(done => { const ch = new MessageChannel(); ch.port1.onmessage = done; ch.port2.postMessage(0); });
async function drawSlices(cur, v, st) {
  const evs = v.events, was = cur.view, live = () => S.cur === cur && cur.stage === st;
  cur.view = Object.assign({}, was, v, {events: []});        // the events ask the chat for its folder, model and totals
  try {
    while (evs.length > 1 && live()) { takeEvents(cur, evs.splice(0, Math.min(SLICE, evs.length - 1))); drainQ(cur, true); await breathe(); }
    if (live()) await foldStage(st, live);
  } finally { if (cur.stage === st) cur.view = was; }
}
// The same for a chat that was open before: what the page already had, then the server is asked for the rest.
async function replaySlices(cur, hit) {
  const st = cur.stage, live = () => S.cur === cur && cur.stage === st;
  cur.slicing = true;
  try {
    for (let i = 0; i < hit.log.length && live(); i += SLICE) { for (const ev of hit.log.slice(i, i + SLICE)) { cur.log.push(ev); applyEv(ev); } await breathe(); }
    if (live()) await foldStage(st, live);
    if (live()) { cur.total = hit.total; cur.next = hit.next; cur.epoch = hit.epoch; cur.turn = hit.turn || cur.turn; flushLive(cur); commitStage(cur); cur.cached = true; }
  } finally { cur.slicing = false; }
  if (S.cur === cur) poll();
}
function takeEvents(cur, evs) {
  let got = 0;
  for (const ev of evs) {
    if (typeof ev.i === "number") { if (ev.i < (cur.next || 0)) continue; cur.next = ev.i + 1; }   // the stream and a poll can overlap
    if (ev.type === "tool_start") { const raw = ev.name || ""; const nm = ev.mcp ? raw.split("__").slice(2).join("__") : raw; ev.label = TOOL_LABEL[nm] || plainTool(nm, ev.mcp, "run"); }
    cur.q.push(ev); got++;
  }
  return got;
}
// Take one view of the chat (from a poll or the stream): queue its new events and update the chrome around them.
function ingest(cur, v) {
  if (S.cur !== cur) return;
  if (v.epoch !== cur.epoch && cur.epoch !== -1 && cur.total) { resetChat(cur); cur.epoch = v.epoch; return true; }
  const first = !cur.view || cur.view.prefill || cur.view.state === "starting" && !cur.total;
  cur.epoch = v.epoch; cur.total = Math.max(cur.total || 0, v.total || 0);
  const prevState = cur.view?.state, prevGoal = cur.view?.goal, prevMode = cur.view?.mode;
  const evs = v.events || []; v = Object.assign({}, v); delete v.events;
  const lt = S.threads.find(x => x.id === cur.id)?.title || "";     // the list calls a second "Plan" "Plan (2)": keep that one name
  if (v.title && lt.startsWith(v.title) && /^ \(\d+\)$/.test(lt.slice(v.title.length))) v.title = lt;
  cur.view = Object.assign(cur.view || {}, v); delete cur.view.prefill;
  if (v.rate_wait) cur.rateAt = Date.now();                   // its seconds count from this moment
  const inpEl = $("#input"); if (inpEl) { inpEl.disabled = !!v.readonly; if (v.readonly) inpEl.placeholder = "This chat's folder is gone, so it can't continue. Start a new chat."; }
  const got = takeEvents(cur, evs);
  if (got) { wakeFrame(); cur.lastEvAt = Date.now(); cur.stalled = false; $("#waitNote")?.remove(); }
  if (cur.stage || document.hidden) { flushQ(cur); }          // history, or a hidden tab (no animation frames): apply at once
  if (cur.stage) commitStage(cur);
  else if (got) foldHistory($("#col"));                       // a long run keeps its column short too (cheap until FOLD_AT)
  if (!cur.q.length) reconcileOpen(cur, v);
  if (got || prevState !== v.state) progressSoon();
  const busy = ["starting", "working", "waiting"].includes(v.state);
  cur.busy = busy; cur.working = v.state === "working";
  if (v.state === "working") { if (!cur.since) cur.since = v.turn_started ? v.turn_started * 1000 : Date.now(); } else cur.since = null;
  // A stream frame of only text carries no goal or title (server.py _event_stream): it must not redraw the header, which
  // asked the server for git status on every frame of a code chat (CPU audit: ~80 /api/git requests a second while streaming).
  if (first || prevState !== v.state || ("mode" in v && prevMode !== v.mode) || ("goal" in v && prevGoal !== v.goal) || (v.title && v.title !== cur.shownTitle)) { cur.shownTitle = v.title; renderTop(); renderBar(); }
  if ("book" in v) figSync(cur);                              // figures that lead to their cell (figure.js)
  if ("job" in v) jobSync(cur);                               // the job sheet: lengths and limits on the cards (job.js)
  if ("goal_state" in v) window.renderGoal010?.(cur);   // goal mode: the card above the thread (goal.js)
  renderTrust(cur);
  if (first && S.panel) panelAgain();
  if (first && S.pinned) scrollConv(cur, true);
  if (!cur.stage) cur.place = null;                          // used: a chat rebuilt later (undo, rewind) opens at its end
  if (!cur.ready) setTimeout(() => { if (S.cur === cur && !cur.stage) cur.ready = true; }, 50);
  if (prevState && prevState !== v.state && S.panel === "session") S.spTick?.();     // 4 s while it works, 15 s while idle
  if (prevState && prevState !== v.state && !busy) { loadThreads(); renderBranch(true); panelFresh(); }
  return false;
}
/* Folder trust: a project's own hooks and allow rules are ignored until the user trusts the folder (trust.py). */
function renderTrust(cur) {
  const col = $("#col"), t = cur.view?.trust, have = $("#trustBar");
  if (!col || !t || cur.trustHidden) { have?.remove(); return; }
  if (have) return;
  const d = document.createElement("div"); d.id = "trustBar"; d.className = "note warn trustbar"; d.setAttribute("role", "status");
  d.innerHTML = `${esc(t.text)} <button class="linkbtn" id="trustYes">Trust this folder</button> <button class="linkbtn" id="trustNo">Not now</button>`;
  col.prepend(d);
  $("#trustYes", d).onclick = async () => {
    if (!await ask({title: "Trust this folder?", text: `Its ${t.files.join(" and ")} will run commands and skip approval questions in every chat in ${cur.view.workdir}. Only trust folders you made or know.`, ok: "Trust"})) return;
    try { await post("/api/trust", {root: cur.view.workdir, action: "trust"}); cur.view.trust = null; d.remove(); toast("Folder trusted. New messages use its hooks and rules."); } catch (e) { toast(e.message); }
  };
  $("#trustNo", d).onclick = () => { cur.trustHidden = true; d.remove(); };
}
// What the server says it still waits on is the truth: a card, step or spinner it no longer waits on is closed here (a reopened chat, an old transcript).
function reconcileOpen(cur, v) {
  try {
    const total = v.total || 0, fresh = total >= (cur.next || 0);      // an older poll must not close what a newer event showed
    const seen = d => { const n = d.dataset.i === undefined ? NaN : Number(d.dataset.i); return !isNaN(n) && n >= total; };
    const op = v.open;
    if (op) {
      const ids = new Set((op.approvals || []).map(i => "appr-" + i));
      for (const d of $$(".appr:not(.done)", colEl())) if (!ids.has(d.id) && !seen(d)) applyEv({type: "approval_done", id: d.id.slice(5), decision: "stopped", closed: true});
      const qid = op.question == null ? null : qId({id: op.question});
      for (const d of $$(".qcard:not(.done)", colEl())) if (d.id !== qid && !seen(d)) questionDone({id: d.id.slice(2), source: "stopped", answers: [], text: ""});
    }
    if (fresh && !["starting", "working", "waiting"].includes(v.state)) {
      settleSteps("");
      for (const g of $$(".work:not([data-done])", colEl())) bumpGroup(g, true);
      cur.group = null;
    }
  } catch (e) { console.error(e); }
}
// ---- Server-Sent Events: the open chat's events pushed as they happen
// P-11: browsers allow six connections per site, and every tab used to hold its own stream: twenty tabs on a running chat
// starved each other. One tab per chat (the one that holds a Web Lock) keeps the EventSource and relays what arrives to the
// other tabs over a BroadcastChannel; when it closes, the next tab takes over. An idle tab holds no stream at all.
function startStream(cur) {
  if (cur.es || cur.relay || cur.sseOff || !window.EventSource || S.cur !== cur) return;
  if (!(window.BroadcastChannel && navigator.locks)) return openStream(cur);
  const name = "mp-sse-" + cur.id;
  let ch, ac;
  try { ch = new BroadcastChannel(name); ac = new AbortController(); } catch (e) { return openStream(cur); }
  const r = cur.relay = {ch, ac, leader: false, release: null};
  ch.onmessage = e => {                              // a follower: what the leader's stream delivered
    if (r.leader || cur.relay !== r || S.cur !== cur) return;
    const d = e.data || {};
    if (d.end) { poll(); return; }
    let v; try { v = JSON.parse(d.data); } catch (err) { return; }
    const first = (v.events || []).find(x => typeof x.i === "number");
    if (first && first.i > (cur.next || 0)) { poll(); return; }     // a gap (this tab joined late): fetch what it missed
    if (ingest(cur, v)) poll();
  };
  navigator.locks.request(name, {signal: ac.signal}, () => new Promise(done => {
    if (cur.relay !== r || S.cur !== cur) return done();
    r.leader = true; r.release = done; openStream(cur);
  })).catch(() => {});
}
function openStream(cur) {
  let es; try { es = new EventSource(`/api/agent/${cur.id}/events?since=${cur.total}&t=${encodeURIComponent(MP.token)}`); } catch (e) { cur.sseOff = true; stopStream(cur); return; }
  cur.es = es;
  es.onmessage = m => { let v; try { v = JSON.parse(m.data); } catch (e) { return; } cur.esFails = 0; try { cur.relay?.ch.postMessage({data: m.data}); } catch (e) { /* closed */ } if (S.cur === cur && ingest(cur, v)) { stopStream(cur); poll(); } };
  es.addEventListener("end", () => { try { cur.relay?.ch.postMessage({end: true}); } catch (e) { /* closed */ } stopStream(cur); if (S.cur === cur) poll(); });
  es.onerror = () => {                           // fall back to polling; try the stream again a few times
    stopStream(cur); cur.esFails = (cur.esFails || 0) + 1;
    if (cur.esFails >= 4) { cur.sseOff = true; return; }
    cur.sseT = setTimeout(() => { if (S.cur === cur && cur.busy) startStream(cur); }, 600 * cur.esFails);
    if (S.cur === cur) { clearTimeout(cur.pollT); cur.pollT = setTimeout(poll, 100); }
  };
}
function stopStream(cur) {
  if (cur?.es) { try { cur.es.close(); } catch (e) {} cur.es = null; }
  const r = cur?.relay; if (r) { cur.relay = null; try { r.release?.(); r.ac.abort(); r.ch.close(); } catch (e) { /* already gone */ } }
}
// ---- the paced drain: events leave the queue in order; text goes a few characters per frame
function drainQ(cur, all) {
  const q = cur.q; if (!q || !q.length) return;
  let backlog = 0; if (!all) for (const e of q) if (e.type === "text_delta") backlog += e.text.length;
  let budget = all ? Infinity : Math.max(8, Math.ceil(backlog / 8)), evs = 0;
  while (q.length && (all || evs < 3)) {
    const ev = q[0];
    if (ev.type === "text_delta") {
      if (budget <= 0) break;
      if (ev.text.length > budget) { const head = ev.text.slice(0, budget); ev.text = ev.text.slice(budget); const part = {type: "text_delta", text: head}; cur.log.push(part); applyEv(part); break; }
      q.shift(); budget -= ev.text.length;
    } else { q.shift(); if (!(ev.type === "thought" && ev.delta)) evs++; }   // reasoning pieces are text: they use up no step
    logEv(cur, ev); applyEv(ev);
  }
}
// A line meant to end the reply ("Checked: ...", agent/look.py) joins the reply's own log entry, as it does in the
// saved history, so the reply reads the same live, after a reload, in a copy and in an export.
function logEv(cur, ev) {
  if (ev.type === "review_round") {                  // the reply above was a first answer: not the one to copy or join
    for (let i = cur.log.length - 1; i >= 0; i--) {
      const e = cur.log[i];
      if (e.type === "user" && !e.steer) break;
      if (e.type === "assistant" && (e.text || "").trim()) { e.folded = true; break; }
    }
  }
  if (ev.type === "assistant" && ev.append) {
    for (let i = cur.log.length - 1; i >= 0; i--) {
      const e = cur.log[i];
      if (e.type === "user" && !e.steer) break;
      if (e.type === "assistant" && !e.folded && (e.text || "").trim()) { e.text = e.text.replace(/\s+$/, "") + "\n\n" + ev.text; ev.merged = true; break; }
    }
  }
  if (ev.type === "assistant" && ev.whole) { const e = lastAnswer(cur); if (e) e.folded = true; }      // the same answer with its rest
  if (!ev.merged) cur.log.push(ev);
}
function flushLive(cur) {
  if (!(cur.live && cur.liveDirty)) return;
  cur.liveDirty = false;                          // cleared first: a reply that cannot be drawn must not be retried every frame
  // After a failed call the next attempt writes from the start: what was already shown stays until the new text is as
  // long, so a retry never erases a reply and types it again (motion audit, 6 Dec 2026)
  if (cur.held != null) { if (cur.liveText.length < cur.held.length) return; cur.held = null; cur.live.classList.remove("held"); clearRetry(); unmarkStopped(cur); }
  try { mdRender(cur.live, mdLive(hideCtx(cur.liveText)), true); }
  catch (e) { console.warn("meshpool: could not draw the reply", e); try { cur.live.textContent = cur.liveText; } catch (_) {} }
}
function flushThought(cur) { const td = cur.thoughtScroll; if (td) { cur.thoughtScroll = null; if (td.isConnected) td.scrollTop = td.scrollHeight; } }
function flushQ(cur) { drainQ(cur, true); flushLive(cur); flushThought(cur); }
// The frame loop only runs at display rate while there is something to animate (queued events, a reply easing open).
// Otherwise it ticks slowly (the elapsed-time label needs about once a second), and not at all while the tab is hidden.
let frameR = 0, frameT = 0;
function wakeFrame() { if (frameT) { clearTimeout(frameT); frameT = 0; } if (!frameR) frameR = requestAnimationFrame(frame); }
function frame() {
  frameR = 0; frameT = 0;
  const cur = S.cur;
  // Never let one bad event or reply stop the loop: the live reply, the easing and the timer all run from here.
  try { if (cur && !cur.stage) { if (cur.q.length) drainQ(cur); flushLive(cur); flushThought(cur); } } catch (e) { console.warn("meshpool: frame", e); }
  try { easeAll(); workTick(cur); } catch (e) { console.warn("meshpool: frame", e); }
  const active = !document.hidden && cur && !cur.stage && (cur.q.length || cur.liveDirty) || EASE.size;
  if (active && !document.hidden) frameR = requestAnimationFrame(frame);
  else frameT = setTimeout(frame, document.hidden ? 2000 : cur?.working || S.sendHold > Date.now() ? 250 : 1000);
}
// The reply grows by easing its box open to the height of its text (a line is revealed in a few frames), so the page
// scrolls with it smoothly instead of stepping a whole line at a time.
const EASE = new Set();
// With reduced motion asked for, the reply simply grows: no eased height, and no frames spent easing it (UX audit 0.0.18).
const lessMotion = () => document.documentElement.dataset.motion === "reduce" || !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
function easeStart(node) { wakeFrame(); if (!node || EASE.has(node) || lessMotion()) return; node.classList.add("rv"); if (!node.style.height) node.style.height = Math.round($(":scope > .mdh", node)?.offsetHeight || 0) + "px"; EASE.add(node); }
function easeEnd(node) { if (node) node.dataset.done = "1"; }
// With room under the last line (setupScroll) the reply opens downwards, and what stands under it went down with it, 8 px in three steps: there it is open at once.
function easeNow() { for (const n of EASE) if (n.dataset.done === "1") { n.style.height = ""; n.classList.remove("rv"); EASE.delete(n); } }
function easeAll() {
  for (const n of EASE) {
    if (!n.isConnected) { EASE.delete(n); n.style.height = ""; n.classList.remove("rv"); continue; }
    const inner = $(":scope > .mdh", n), target = inner ? inner.offsetHeight : 0, h = parseFloat(n.style.height) || 0, done = n.dataset.done === "1";
    if (target > h + 0.5) n.style.height = Math.min(target, h + Math.max(1, (target - h) * (target - h > 70 ? 0.25 : 0.11))).toFixed(1) + "px";
    else if (done) { n.style.height = ""; n.classList.remove("rv"); EASE.delete(n); }
  }
}
// ---- the "working" status: one line at the top of the reply being built (owner, 15 Dec 2026: "up top ... more of a
// moving part, not just a pulsating circle"), right under this turn's message: a small turning mark and the step in
// words with a soft shimmer. The words follow the step the engine reports (statusWords); "Thinking" only when no step
// is known. Gone on finish, Stop and error (workTick clears it when the chat stops working). Reduced motion: still.
function setWorking(text, secs) {
  const col = colEl(); if (!col) return;
  let wk = document.getElementById("working");
  if (text == null) {                          // gone at once; its room only when no text on the screen moves with it
    if (wk && unseen(wk)) { const next = wk.nextElementSibling, was = next?.getBoundingClientRect().top, h = col.offsetHeight; holdLine(() => wk.remove()); if (next) addRoom(col.offsetHeight - h || next.getBoundingClientRect().top - was); }
    else if (wk) { wk.removeAttribute("id"); wk.setAttribute("aria-hidden", "true"); wk.style.visibility = "hidden"; whenUnseen(wk, () => wk.remove()); }
    return;
  }
  const top = [...col.querySelectorAll(":scope > .msg-user")].pop();
  if (!wk && !unseen(top?.nextElementSibling?.matches(".jobat") ? top.nextElementSibling : top, true)) return;
  if (!wk) { wk = document.createElement("div"); wk.id = "working"; wk.className = "working wtop"; wk.setAttribute("role", "status"); wk.setAttribute("aria-live", "polite"); wk.innerHTML = `<span class="wk-mark" aria-hidden="true"><i></i><i></i><i></i></span><span class="wt"></span><span class="el" aria-hidden="true"></span>`; }
  const mu = [...col.querySelectorAll(":scope > .msg-user")].pop(); let next = null, was = 0;       // the top of this turn's reply; what the line moves
  const at = mu?.nextElementSibling?.matches(".jobat") ? mu.nextElementSibling : mu;      // under what it will make (job.js)
  if (mu) { if (wk.previousElementSibling !== at || wk.parentNode !== col) { next = at.nextElementSibling; was = next?.getBoundingClientRect().top; at.after(wk); if (next === wk) next = null; } }
  else if (wk.parentNode !== col) col.prepend(wk);
  text = WK(text);
  const wt = $(".wt", wk), el = $(".el", wk);
  if (wt.textContent !== text) wt.textContent = text;
  const e = secs == null ? "" : fmtDur(secs); if (el.textContent !== e) el.textContent = e;
  if (next) addRoom(next.getBoundingClientRect().top - was);       // with its words in it: the empty line is lower
}
// What the engine is doing, in a client's words. Each entry is a step the engine reports (a tool by name, a deck
// stage line); a step not listed keeps its own label; nothing known is "Thinking".
// WK: a step or status in the chosen language. The words come from Python and from the lists below in English; the
// strings under "work." are their patterns.
const WK = s => TW("work.", s) ?? s;
// chkSay: the line on a file's checks (checks.py puts it together from whole phrases), phrase by phrase in the chosen language.
const CHK_KEYS = Object.keys(window.MP_STRINGS?.en || {}).filter(k => k.startsWith("chk.")).sort((a, b) => MP_STRINGS.en[b].length - MP_STRINGS.en[a].length);
const chkSay = s => MP_LANG === "en" || !s ? s : CHK_KEYS.reduce((x, k) => x.split(MP_STRINGS.en[k]).join(T(k)), String(s)).replace(/, and (?=[\u0600-\u06ff])/g, "، و").replace(/, (?=[\u0600-\u06ff])/g, "، ").replace(/; /g, "؛ ").replace(/(\d) and (\d)/g, "$1 و$2");
const STATUS_TOOL = [
  [/^(read_document|read_file|read_financials|excel_map|read_pdf|read_spreadsheet|docread|view_output|read_range)$/, "Reading your file"],
  [/^(web_search|search_web)$|web_search$/, "Searching the web"], [/(^|_)(web_fetch|fetch_url|browser_open)$/, "Reading a page"],
  [/^(web_research)$|web_research$/, "Researching"], [/^make_image$/, T("pic.making")],
  [/^(fetch_financials|research_pack|market_data|peers|get_quote)$/, "Pulling company data"],
  [/^(recalc_and_read|excel_audit|check_workbook|excel_whatif|excel_diff)$/, "Checking the numbers"],
  [/^(check_deck|deck_check)$/, "Checking the slides"], [/^(check_document)$/, "Checking the document"],
  [/^(make_deck)$/, "Drafting slides"], [/^(add_slides|revise_slides)$/, "Updating the slides"], [/^find_icon$/, "Choosing icons"],
  [/^(make_pdf)$/, "Making the PDF"], [/^(make_document|word_edit)$/, "Writing the document"],
  [/^mcp_find_tools$/, T("step.tool_find")], [/^(use_skill|skill_view)$/, "Getting ready"], [/^(todo_write)$/, "Planning the work"], [/^(delegate_task)$/, "Handing off to sub-agents"]];
const STATUS_DECK = [[/research/i, "Researching"], [/what the facts mean/i, "Working out the story"], [/storyline|planning/i, "Planning the story"],
  [/writing (\d+) slides?/i, m => `Drafting ${m[1]} slide${m[1] === "1" ? "" : "s"}`], [/writing the deck/i, "Drafting slides"],
  [/drawing|laying|overlap|labels and lines/i, "Laying out the slides"], [/fitting the text/i, "Fitting the text"],
  [/fixing (\d+) flagged/i, m => `Fixing ${m[1]} slide${m[1] === "1" ? "" : "s"}`], [/revising (\d+)/i, m => `Revising ${m[1]} slide${m[1] === "1" ? "" : "s"}`],
  [/review|reads clearly|how the slides are laid out/i, "Checking every slide"], [/rendering|render/i, "Rendering the deck"]];
// 0.0.37 (owner, Dec 2026): "that weird UI where it keeps telling what stage it's at". A long engine job keeps ONE
// line with its elapsed time ("Making your deck", 4:10); the engine's stages (research, storyline, drawing, fixing N
// slides) are never shown. STATUS_DECK stays for old callers but the working line no longer reads it.
function jobWords(cur) {
  const raw = String(cur.jobStageRaw || cur.jobStage || ""), t = String(cur.activityTool || "");
  if (t === "make_image") return /^Making picture \d/.test(raw) && TW("pic.", raw) || T("pic.making");           // "Making picture 2 of 4"
  if (/(^|_)(add_slides|revise_slides)$/.test(t)) return "Updating your deck";
  if (/^deck\b|slide|storyline/i.test(raw) || /(^|_)make_deck$/.test(t)) return "Making your deck";
  if (/^(report|document)\b/i.test(raw) || /(^|_)(make_document|make_pdf)$/.test(t)) return "Writing the document";
  if (/^(workbook|model|excel)\b/i.test(raw)) return "Building the model";
  for (const [rx, w] of STATUS_TOOL) if (t && rx.test(t)) return w;
  return "Working";
}
function statusWords(cur) {
  const js = String(cur.jobStage || "");
  if (js) return jobWords(cur);   // 0.0.37 (owner): one steady line for a long job, never its stages
  const t = String(cur.activityTool || ""), a = String(cur.activity || "");
  if (t && cur.activity && cur.activity !== "Thinking") {
    if (/^(bash|bash_many|python|run_python|terminal|execute_code|exec_command|shell)$/.test(t) && /\.meshpool\/build|\.xlsx\b|openpyxl/i.test(a)) return "Building the model";
    for (const [rx, w] of STATUS_TOOL) if (rx.test(t)) return w;
  }
  return a ? workWords(a) : "Thinking";
}
// The working line names the current step in full: the tool's label and the start of what it works on, cut at a word
// with an ellipsis, never at three words ("Working on the" for 31 minutes, Edita, 0.0.29).
function workWords(a, max = 64) {
  const t = String(a || "Working").replace(/\s+/g, " ").trim().replace(/[:,]$/, "") || "Working";
  if (t.length <= max) return t;
  const cut = t.slice(0, max), sp = cut.lastIndexOf(" ");
  return (sp > max / 2 ? cut.slice(0, sp) : cut).replace(/[\s:,;-]+$/, "") + "\u2026";
}
function workTick(cur) {
  if (!cur) return;
  // The reply is over and the server is still putting things away: that is not work the reader waits for. Anything new
  // (applyEvRaw) or 3 s of it is, and the line comes back.
  const job = jobProgress(cur);                    // a job of several files has its own card in the line's place (job.js)
  if (job || cur.overAt && Date.now() - cur.overAt < 3000) setWorking(null);
  if (!job && cur.overAt && Date.now() - cur.overAt < 3000) return;
  const waiting = cur.view?.state === "waiting";   // the server says what it waits on; a stale card in the column must not hide Working
  const pd = cur.working ? planData() : null;
  if (job) { /* said there */ }
  else if (cur.working && !waiting && cur.deckBuilding && !cur.down) setWorking(cur.jobStage ? statusWords(cur) : "Drafting slides");   // the deck card keeps its own time
  else if (cur.working && !waiting) setWorking((cur.fails || 0) > 1 ? "Reconnecting" : cur.down ? "Waiting for the AI service" : cur.view?.rate_wait ? T("busy.footer") : cur.jobStage && !cur.live ? statusWords(cur) : pd ? planLine(pd) : cur.live ? "Writing the answer" : statusWords(cur), Math.round((Date.now() - (cur.since || Date.now())) / 1000));
  else if (cur.view?.state !== "starting" && Date.now() > (S.sendHold || 0)) setWorking(null);
  // A long wait on the model (no reply text, no step running) gets a line in the chat after 20 s, with Stop. It is
  // drawn by this same tick, so it costs no timer of its own.
  const steps = Object.values(cur.tools || {}).some(d => !d.dataset.done);
  const still = cur.working && !waiting && !cur.stage && !steps ? Math.round((Date.now() - Math.max(cur.since || 0, cur.lastEvAt || 0)) / 1000) : 0, quiet = cur.live ? 0 : still;
  // The server says whether a model request is in flight (view.model_inflight). None in flight and 60 s of quiet means
  // the turn is stuck, not slow: say so and offer Try again. A request with nothing back offers it after 90 s.
  const stuck = quiet >= 60 && cur.view?.model_inflight === false && !cur.gateEl && !cur.down;
  if (cur.working) busyTick(cur);
  if (cur.live && still >= 30 && !cur.retrying) waitNote(still, false, true, T("wait.dry", {time: fmtDur(still - still % 10)}));      // it began to answer and went silent
  else if (!cur.stalled) waitNote(quiet >= 20 && !cur.down && !cur.view?.rate_wait && !cur.retrying && !(cur.deckBuilding && !stuck) ? quiet : 0, stuck, quiet >= 90);   // a deck build has its own progress card; the service-down line already says what it waits for
}
// The model service answers "too many requests" to every try: what is happening, when the next try is and when meshpool
// gives up. The server's view says both (rate_wait, seconds from now), so the time left only ever goes down, however
// many tries there are, and a reloaded page shows the same.
function busyWords(cur) {
  const w = cur.view?.rate_wait; if (!w) return T("busy.short");
  const gone = (Date.now() - (cur.rateAt || Date.now())) / 1000, next = Math.round(w.next - gone), left = w.left - gone;
  const dur = n => n < 90 ? T("busy.sec", {n}) : T("busy.min", {n: Math.round(n / 60)}), wait = {next: dur(next), left: T("busy.min", {n: Math.max(1, Math.round(left / 60))})};
  if (w.why === "usage") return T("busy.usage", wait);
  return w.left - w.next < 2 ? T(next > 0 ? "busy.last" : "busy.last_now", wait) : T(next > 0 ? "busy.wait" : "busy.now", wait);
}
function busyTick(cur) { const el = cur.retryEl; if (el?.dataset.busy && el.isConnected) setTxt($(".dn", el), busyWords(cur)); }
// The service-down line in plain words: no "model endpoint", no error name, no attempt count. It names the endpoint's
// host when the server sends it ("Can't reach llm.meshpool.ai."), so the user knows which service is out (B5).
function downWords(ev) {
  const t = String(ev.text || ""), h = /^(\d{1,3}\.){3}\d{1,3}(:\d+)?$|^localhost\b|^\[|:\d+$/i.test(String(ev.host || "").trim()) ? "" : String(ev.host || "").trim();   // an address and port mean nothing to the reader (qa1-013)
  if (ev.down === false) return h ? `${h} is answering again. Picking up where it left off.` : t.replace(/^The model endpoint\b/, "The AI service");
  const lead = h ? `Can't reach ${h}.` : "The AI service is not answering.";
  const m = t.match(/Checking again in (\d+) s/);
  if (m) return `${lead} Check your internet connection. Trying again in ${m[1]} s.`;   // whose fault it is (F11)
  if (/Another chat/.test(t)) return `${lead} Another chat is already checking it; this one carries on when it is back.`;
  return t.replace(/The model endpoint isn't answering[^.]*\./, lead).replace(/\bmodel endpoint\b/g, "model service");
}
// The outage line's actions: Retry now (check the service at once, not after the wait), Stop, and Open Settings to
// switch to another provider.
const DOWN_ACTS = `<span class="dacts"> <button class="linkbtn" type="button" data-dretry="1">Retry now</button> <button class="linkbtn" type="button" data-dstop="1">Stop</button> <button class="linkbtn" type="button" data-dset="1">Open Settings</button></span>`;
function bindDownActs(cur, el) {
  $("[data-dstop]", el)?.addEventListener("click", () => stopNow());
  $("[data-dset]", el)?.addEventListener("click", () => openSettings("general"));
  $("[data-dretry]", el)?.addEventListener("click", async () => {
    const dn = $(".dn", el); if (dn) setTxt(dn, String(dn.textContent || "").replace(/ Trying again in \d+ s\.$/, "") + " Checking now.");
    try { await post(`/api/agent/${cur.id}/probe`, {since: 1e9}); } catch (e) { toast(e.message, 5000); }
  });
}
// Try again: the server stops the turn, waits for it to end, and runs the last message again in place of that
// attempt, so the message shows once and no "Stopped." line is left (it was a stop, then a second send).
async function retryLast() {
  const cur = S.cur; if (!cur || cur.retrying) return;
  cur.retrying = true; waitNote(0); setWorking("Trying again", 0);
  try { await post(`/api/agent/${cur.id}/retry`, {since: 1e9}); }
  catch (e) { toast(e.message, 5000); }
  finally { cur.retrying = false; }
  if (S.cur !== cur) return;
  cur.since = Date.now(); cur.lastEvAt = 0; if (cur.view) cur.view.state = "working";
  renderBar(); clearTimeout(cur.pollT); poll();
}
function waitNote(secs, stuck, again, text) {
  let n = $("#waitNote");
  if (!secs) { n?.remove(); return; }
  const t = fmtDur(secs < 60 ? secs : secs - secs % 60);   // whole minutes once past one: the line changes once a minute
  if (!n) {
    const col = $("#col"); if (!col) return;
    n = document.createElement("div"); n.id = "waitNote"; n.className = "note waitnote"; n.setAttribute("role", "status");
    n.innerHTML = `<span class="dot run"></span><span class="wn"></span><button class="linkbtn" data-retry type="button" hidden>${T("chat.try_again")}</button><button class="linkbtn" data-stop type="button">${T("composer.stop")}</button>`;
    $("[data-stop]", n).onclick = () => stopNow();
    $("[data-retry]", n).onclick = () => retryLast();
    col.appendChild(n); scrollConv(S.cur);
  }
  // The last step in plain words, so a long wait says where the work stands ("Last step: converted. Still
  // working."), not only that it waits (Sara, round 3).
  // Never a script's name or a list of files: "Last step: made build_budget.py, Kit budget.xlsx" told a client nothing.
  const said = String(S.cur?.lastStep || "").trim().replace(/\.$/, ""), ls = /\.[a-z][a-z0-9]{1,5}\b/i.test(said) ? "" : said, lw = ls ? T("wait.last", {step: MP_LANG === "en" ? ls.charAt(0).toLowerCase() + ls.slice(1) : ls}) + " " : "";
  setTxt($(".wn", n), text ? text : stuck ? lw + T("wait.stuck") : lw ? lw + T("wait.next", {time: t}) : T("wait.still", {time: t}));
  const rb = $("[data-retry]", n); if (rb) rb.hidden = !(stuck || again);
}
// ---- scrolling: follow the end while the reader is at the end; never pull them back once they scroll up
// How far the chat can scroll. A move up that comes with another length, or right after the column was changed
// (S.drew), is the page drawing again: shorter for a moment, then taller, at times to the very same length. It is not
// somebody going up. Code that brings an earlier line into view says so: S.pinned = false.
const convLen = c => c.scrollHeight - c.clientHeight;
function bringUp(el) { const c = $("#conv"), was = c?.scrollTop; el?.scrollIntoView({block: "nearest"}); if (c && c.scrollTop < was - 2) S.pinned = false; }
// The same box holds the pages: a chat at work behind an open page moves nothing in it.
// Every move of the box #conv that is made later belongs to one chat. Pages and the other chats use the same box, and a move for a chat that was
// left threw them to their end (gate 13): asked is the chat that wants it, and without it nothing moves.
const onScreen = cur => S.view === "chat" && !!cur && S.cur === cur;
function scrollConv(asked, force) { const c = $("#conv"); if (!c || !onScreen(asked)) return; if (force) { S.pinned = true; S.userScrollAt = 0; } if (S.pinned) { c.scrollTop = c.scrollHeight; S.convTop = c.scrollTop; S.convLen = convLen(c); $(".jumpdown")?.setAttribute("hidden", ""); } }
// A card that needs an answer (an approval, a question): brought into view only for a reader at the end. Someone who
// scrolled up to read is not pulled down (owner, Dec 2026: "I need to be able to swipe away without it constantly
// bringing me back"); the pill says an answer is waiting instead.
function answerWaiting() {
  if (S.pinned) return scrollConv(S.cur, true);
  const jd = $(".jumpdown"); if (!jd) return;
  jd.textContent = "A question is waiting"; jd.hidden = false;
}
function setupScroll() {
  const conv = $("#conv"), col = $("#col");
  const jd = Object.assign(document.createElement("button"), {className: "jumpdown", hidden: true, textContent: T("chat.jump_latest"), type: "button"});
  // Just above the composer (its wrapper is the anchor), so it never sits on the model name or the composer's buttons.
  const jwrap = $(".composer-wrap") || conv.parentElement; jwrap.appendChild(jd);
  // N6: the band behind the pill shows with it, wherever it is shown or hidden from
  if (window.MutationObserver) new MutationObserver(() => jwrap.classList.toggle("jd-on", !jd.hidden)).observe(jd, {attributes: true, attributeFilter: ["hidden"]});
  jd.onclick = () => { S.pinned = true; S.userScrollAt = 0; conv.scrollTop = conv.scrollHeight; S.convTop = conv.scrollTop; jd.hidden = true; jd.textContent = T("chat.jump_latest"); $("#input")?.focus({preventScroll: true}); };
  // The reader moving up lets go of the end at once, by any amount: a trackpad swipe comes in small steps, and with the
  // old rule (pinned while less than 80 px from the end) each streamed line snapped it back before it got that far.
  // A scroll the reader made is told from one the page made (new text growing under a reader who follows the end):
  // a wheel, a touch, a key or a press on the scroll bar marks the next second as the reader's.
  const mine = () => { S.userScrollAt = Date.now(); };
  const away = () => { if (S.view === "chat" && S.cur && conv.scrollHeight > conv.clientHeight + 1) S.pinned = false; };
  conv.addEventListener("wheel", e => { mine(); if (e.deltaY < 0) away(); }, {passive: true});
  let touchY = null;
  conv.addEventListener("touchstart", e => { mine(); touchY = e.touches[0]?.clientY ?? null; }, {passive: true});
  conv.addEventListener("touchmove", e => { mine(); const y = e.touches[0]?.clientY; if (touchY !== null && y > touchY + 2) away(); }, {passive: true});
  conv.addEventListener("keydown", e => { if (["PageUp", "ArrowUp", "Home", "PageDown", "ArrowDown", "End", " "].includes(e.key)) mine(); if (["PageUp", "ArrowUp", "Home"].includes(e.key) || (e.key === " " && e.shiftKey)) away(); });
  let held = false;                                                              // the scroll bar, for as long as it is held
  conv.addEventListener("mousedown", e => { if (e.target === conv) { mine(); held = true; } });
  for (const t of ["mouseup", "mousemove"]) document.addEventListener(t, e => { if (held && !(e.buttons & 1)) { held = false; mine(); } }, {passive: true, capture: true});
  if (window.MutationObserver) {
    let n = 0;
    new MutationObserver(() => { const k = ++n; S.drew = true; requestAnimationFrame(() => setTimeout(() => { if (k === n) S.drew = false; }, 100)); }).observe(col, {childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["class", "style", "hidden", "open"]});
  }
  conv.addEventListener("scroll", () => {
    // Following the end is for an open chat alone. A page (Plugins, Memory, Recap) scrolls in the same box: "pinned" was
    // left on by the last chat, or came on at the page's end, and the next turn of the wheel down threw the page to its
    // last line (0.0.54).
    if (S.view !== "chat" || !S.cur) { S.convTop = conv.scrollTop; jd.hidden = true; return; }
    const gap = conv.scrollHeight - conv.scrollTop - conv.clientHeight;
    if (S.settling && S.pinned) { if (gap > 1) conv.scrollTop = conv.scrollHeight; S.convTop = conv.scrollTop; S.convLen = convLen(conv); return; }   // a chat being drawn, not the reader
    const reader = held || Date.now() - (S.userScrollAt || 0) < 1000;
    const up = S.convTop !== undefined && conv.scrollTop < S.convTop - 2;
    // moved up: by the reader, any amount lets go; by the page (find, a card brought into view, a resize keeping the
    // line being read), when that leaves it far from the end, as before
    const drawn = S.view === "chat" && !!S.cur && (S.drew || convLen(conv) !== S.convLen);
    if (up && gap > 2 && (reader || gap >= 80 && !drawn)) away();
    if (gap < 8 && !$(".msg-user.editing")) S.pinned = true;      // at the very end: follow it, unless a message is being changed
    else if (S.pinned && (!up || drawn)) conv.scrollTop = conv.scrollHeight;   // new text grew under a reader who follows the end
    S.convTop = conv.scrollTop; S.convLen = convLen(conv);
    const g = conv.scrollHeight - conv.scrollTop - conv.clientHeight;
    if (S.pinned || g < 160) jd.textContent = T("chat.jump_latest");
    jd.hidden = g < 160 || S.view !== "chat" || !S.cur; giveBack(); }, {passive: true});
  // The column growing, and the pane shrinking (a card or chips taking room above the composer), both keep a pinned
  // reader at the end.
  // The column never gets shorter under a reader at the end: a card that closes, the working line that gives way to the reply, a file card that goes
  // after the turn all pulled the text down, by up to 374 px (polish F19, gate 13). The room stays, empty, below the last line. New content fills it;
  // what of it has left the screen of a reader who goes up is given back then, because nothing on the screen moves by that. It goes at once with another
  // chat or another width, and it never fills the window: a chat that lost most of its text is not shown as an empty page.
  const hold = {h: 0, w: 0, cur: null};
  const natural = seen => {                      // seen: to the end of the last line alone
    let last = col.lastElementChild; while (last && !last.getClientRects().length) last = last.previousElementSibling;
    return last ? last.getBoundingClientRect().bottom - col.getBoundingClientRect().top + (seen ? 0 : parseFloat(getComputedStyle(last).marginBottom) + parseFloat(getComputedStyle(col).paddingBottom)) : 0; };
  const room = h => { hold.h = h; col.style.minHeight = h + "px"; easeNow(); };
  const release = () => { col.style.minHeight = ""; hold.h = col.offsetHeight; };
  S.roomNow = () => { const h = hold.h, m = col.style.minHeight; return () => { hold.h = h; col.style.minHeight = m; }; };      // the room as it is now, and the way back to it
  const keep = () => {
    const h = col.offsetHeight, w = col.offsetWidth;
    if (hold.cur !== S.cur || hold.w !== w || S.settling) { release(); hold.cur = S.cur; hold.w = w; return; }
    const now = col.style.minHeight ? natural() : h;
    if (now >= hold.h - 1) return release();
    // the text stands where it stood above the card that went; if none of it was in the window, its last line comes into view (24 px)
    const most = Math.min(hold.h, natural(true) + Math.max(0, conv.clientHeight - 24)), short = S.convTop - conv.scrollTop;
    if (S.pinned || col.style.minHeight) room(most);
    else if (short > 1 && convLen(conv) - conv.scrollTop < 2) { room(Math.min(most, now + short)); conv.scrollTop = S.convTop; }      // near the end, and what is left no longer reaches the bottom of the window
    else hold.h = h;
  };
  addRoom = px => {                              // px: by how much a line above the text has just moved it
    if (!px || !S.pinned || S.settling || hold.cur !== S.cur) return;
    if (!col.style.minHeight && col.offsetHeight - px >= hold.h - 1) { hold.h += px; return; }      // no room and none coming: the end alone keeps the text
    room(hold.h + px); conv.scrollTop = conv.scrollHeight;
  };
  const giveBack = () => {                       // the reader went up
    if (!col.style.minHeight || S.pinned) return;
    const seen = hold.h - (conv.scrollHeight - conv.scrollTop - conv.clientHeight), now = natural();
    if (seen <= now) release(); else if (seen < hold.h) room(seen);
  };
  if (window.ResizeObserver) { const ro = new ResizeObserver(() => { if (S.view !== "chat" || !S.cur) { jd.hidden = true; return; } keep(); if (S.pinned) { conv.scrollTop = conv.scrollHeight; S.convTop = conv.scrollTop; S.convLen = convLen(conv); } else { S.placing?.(); const gap = conv.scrollHeight - conv.scrollTop - conv.clientHeight; jd.hidden = gap < 160; } }); ro.observe(col); ro.observe(conv); }
  steadyHistory(conv, col);
  if (window.ResizeObserver) { foldW = 0; new ResizeObserver(() => foldResized(conv)).observe(conv); }
  wakeFrame();
}
/* A card that comes, goes or folds by itself above the line being read: the scroll moves by as much, in the same step, so the line stays. One that
   is on the screen of somebody who is not at the end does not change its height at all: the caller asks unseen() first and tries again later. */
// The scroll stands on whole points and heights do not: what one correction is short of goes into the next, so many small ones do not add up.
let shortOf = 0;
function nudge(conv, d) {
  const was = conv.scrollTop; conv.scrollTop = was + d + shortOf; shortOf += d - (conv.scrollTop - was); if (Math.abs(shortOf) > 1) shortOf = 0; S.convTop = conv.scrollTop;
}
const boxH = n => n.isConnected ? n.getBoundingClientRect().height : 0;
const ITEM_H = new WeakMap();                  // the height each item of the column was last seen with
function holdLine(change, own) {              // own: the card itself, whose new height steadyHistory must not count again
  const conv = $("#conv"), col = $("#col");
  if (S.view !== "chat" || S.pinned || S.settling || !conv || !col) return change();
  const top = conv.getBoundingClientRect().top, el = [...col.children].find(n => { const r = n.getBoundingClientRect(); return r.height && r.bottom > top + 1; }), was = el?.getBoundingClientRect().top;
  const r = change(), d = el?.isConnected ? el.getBoundingClientRect().top - was : 0;
  if (d) nudge(conv, d);
  if (own) ITEM_H.set(own, boxH(own));
  return r;
}
const unseen = (el, foot) => {              // out of sight, or the reader follows the end; foot: only its lower edge counts, for what comes after it
  const c = $("#conv"); if (S.view !== "chat" || S.pinned || !c || !el?.isConnected || c.scrollHeight <= c.clientHeight + 1) return true;
  const r = el.getBoundingClientRect(), v = c.getBoundingClientRect(); return r.bottom <= v.top + 1 || (foot ? r.bottom : r.top) >= v.bottom - 1;
};
const whenUnseen = (el, change, foot) => { if (unseen(el, foot)) holdLine(change); else setTimeout(() => whenUnseen(el, change, foot), 700); };
/* Steady history (0.0.43): an item above the screen that changes height moves the scroll by as much, so the line being
   read stays where it is. Items off screen are laid out as 96 px guesses (content-visibility) and get their real height
   only as they come near, so on the way up a chat the content jumped 35-120 px at nearly every message (scroll probe:
   a 96 px guess became 37 px for a short question, 175 px for a code reply). WKWebView, the macOS window, never anchors
   the scroll, and Chromium did not here either, so the page corrects it; the browser's own anchoring is off (.conv in
   app.css) so the two never both correct one change. An item first seen, put away (a parked block's elements) or
   brought back is only recorded: unparkBlock corrects for a whole block. A reader who follows the end is kept there by
   the column's own observer instead.
   Items no longer have guesses since 0.0.52 (app.css): this is for a picture that arrives or a step that is opened. */
let addRoom = () => {};                       // a line put in above the text, with room under it: the page goes up by as much, so the text stays
let watchPics = () => {};                     // the pictures of a reply (mdRender): one that arrives grows inside its message
function steadyHistory(conv, col) {
  if (!window.ResizeObserver || !window.MutationObserver || !conv || !col) return;
  const seen = ITEM_H;
  const ro = new ResizeObserver(es => {
    if (S.view !== "chat" || S.pinned || S.settling) { for (const e of es) seen.set(e.target, boxH(e.target)); return; }
    const box = conv.getBoundingClientRect(), top = box.top, ch = [], pics = [];
    for (const e of es) {
      const n = e.target, h = boxH(n), was = seen.get(n);
      seen.set(n, h);
      if (n.nodeName === "IMG") { if (was !== undefined && h !== was) pics.push([n, was, h]); }
      else if (was && h && h !== was) ch.push([n.getBoundingClientRect().top, was, h, n]);
    }
    // in page order: an item's top already holds the change of each one above it, which the scroll does not yet
    ch.sort((a, b) => a[0] - b[0]);
    let d = 0;
    const above = new Set();
    for (const [t, was, h, n] of ch) if (t - d + was <= top + 0.5) { d += h - was; above.add(n); }
    // A picture that arrives in the message that is being read: what is under it stays, unless it stands in the lower half of the window.
    for (const [n, was, h] of pics) if (![...above].some(a => a.contains(n)) && n.getBoundingClientRect().top - d + was <= top + box.height / 2) d += h - was;
    if (d) nudge(conv, d);
  });
  const watch = n => { if (n.nodeType === 1 && !n.classList.contains("hist") && n.id !== "trustBar") ro.observe(n); };
  for (const n of col.children) watch(n);
  const known = new WeakSet(); watchPics = el => { for (const i of el.getElementsByTagName("img")) if (!known.has(i)) { known.add(i); ro.observe(i); } };
  new MutationObserver(rs => { for (const r of rs) r.addedNodes.forEach(watch); }).observe(col, {childList: true});
}

document.addEventListener("click", async e => {              // Take back: a message sent while the agent worked
  const b = e.target.closest?.("[data-takeback]"); if (!b || !S.cur) return;
  b.disabled = true;
  try {
    const r = await post(`/api/agent/${S.cur.id}/take_back`, {since: 1e9});
    const t = r.taken?.text;
    if (t == null) { toast("The agent has already read it."); b.remove(); return; }
    const m = splitAtt(t);                      // its files as chips again, not as a line with their paths
    sendBack(m.text, m.files.map((f, i) => ({name: baseName(f), path: f, ref: true, where: m.wheres[i]})), "\n"); $("#input").focus();
    clearTimeout(S.cur.pollT); poll();
  } catch (err) { toast(err.message); b.disabled = false; }
});
function diffLines(d) { return String(d || "").split("\n").map(l => { const c = l.startsWith("+++") || l.startsWith("---") ? "d-hunk" : l.startsWith("+") ? "d-add" : l.startsWith("-") ? "d-del" : l.startsWith("@@") ? "d-hunk" : ""; return c ? `<span class="${c}">${esc(l)}</span>` : esc(l); }).join("\n"); }

/* ---------- events ---------- */
const TOOL_ICON = n => /bash|run|exec|command|terminal/.test(n) ? ICON.run : /edit|write|patch/.test(n) ? ICON.edit : /read|grep|glob|search|fetch|snapshot|list/.test(n) ? ICON.read : /skill/.test(n) ? ICON.skill : ICON.tool;
const TOOL_RUN = {delegate_task: "Handing off to sub-agents", bash: "Running", bash_many: "Running", read_file: "Reading", write_file: "Writing", edit: "Editing", grep: "Searching", glob: "Listing", fetch_url: "Reading a page", web_search: "Searching the web", web_research: "Researching", mcp__meshpool_web__web_search: "Searching the web", mcp__meshpool_web__web_fetch: "Reading a page", mcp__meshpool_web__web_research: "Researching", todo_write: "Updating the plan", use_skill: "Loading a skill", office_task: "Working on the file", make_document: "Making a Word document", make_pdf: "Making a PDF", make_spreadsheet: "Building a spreadsheet", make_deck: "Making a deck", analyze_data: "Analysing data", convert_document: "Converting", read_document: "Reading a document"};
const TOOL_BASE = {bash: "Run", bash_many: "Run", write_file: "Write", edit: "Edit", make_document: "Make a Word document", make_pdf: "Make a PDF", make_spreadsheet: "Build a spreadsheet", make_deck: "Make a deck"};
const TOOL_DONE = {make_document: "Made a Word document", make_pdf: "Made a PDF", make_spreadsheet: "Built a spreadsheet", make_deck: "Made a deck", analyze_data: "Analysed data", convert_document: "Converted", read_document: "Read a document", fetch_url: "Read a page", mcp__meshpool_web__web_fetch: "Read a page"};
// What a step is about, in words: a file name, a query or a command; never raw JSON.
function stepSummary(name, ev) {
  const s = String(ev.summary || "");
  if (!s.trim().startsWith("{")) return s;
  try { const a = JSON.parse(s); return String(a.filename || a.path || a.query || a.question || a.url || a.title || a.request || a.expression || "").split("\n")[0].slice(0, 120); }
  catch (e) { return ""; }
}
const TOOL_LABEL = {bash: "Ran", read_file: "Read", write_file: "Wrote", edit: "Edited", grep: "Searched", glob: "Listed", fetch_url: "Fetched", web_search: "Searched the web", web_research: "Researched", mcp__meshpool_web__web_search: "Searched the web", mcp__meshpool_web__web_fetch: "Read", mcp__meshpool_web__web_research: "Researched", mcp__meshpool_assistant__memory_save: "Saved to memory", mcp__meshpool_assistant__run_subtasks: "Ran sub-agents", run_subtasks: "Ran sub-agents", delegate_task: "Handed off to sub-agents", mcp__meshpool_assistant__schedule_task: "Scheduled", todo_write: "Updated the plan", use_skill: "Loaded skill", office_task: "Office"};
// The command tools of Code chats (Codex-style) by what they do, not by their names ("exec_command", "apply_patch").
Object.assign(TOOL_RUN, {exec_command: "Running a command", shell: "Running a command", terminal: "Running a command", apply_patch: "Editing files", write: "Writing", read: "Reading", write_stdin: "Answering a command", view_image: "Looking at an image"});
Object.assign(TOOL_LABEL, {exec_command: "Ran a command", shell: "Ran a command", terminal: "Ran a command", apply_patch: "Edited files", write: "Wrote", read: "Read", write_stdin: "Answered a command", view_image: "Looked at an image"});
Object.assign(TOOL_BASE, {exec_command: "Run a command", shell: "Run a command", terminal: "Run a command", apply_patch: "Edit files"});
for (const [t, k] of [[TOOL_RUN, "step.tool_find"], [TOOL_LABEL, "step.tool_found"], [TOOL_BASE, "step.tool_find"]]) t.mcp_find_tools = T(k);   // agent/toolset.py
if (MP_LANG !== "en") for (const m of [TOOL_RUN, TOOL_BASE, TOOL_DONE, TOOL_LABEL]) for (const k in m) m[k] = WK(m[k]);
// A tool no table above knows is not named by its internal name ("Using ui smoke"): a connector's tool is "a connector",
// and the name stays in the step's tooltip.
function plainTool(nm, mcp, st) {
  if (mcp) return WK(st === "done" ? "Used a connector" : st === "base" ? "Connector step" : "Using a connector");
  return String(nm || "").replace(/_/g, " ");
}
// What a command step shows in its header: its first line, short. The whole script goes in the body under it.
function stepTitle(sm) {
  const s = String(sm || "").trim(), lines = s.split("\n").map(x => x.trim()).filter(Boolean);
  const first = (lines.find(x => !x.startsWith("#")) || lines[0] || "").replace(/\s+/g, " ");
  if (lines.length < 2 && first.length <= 90) return {title: first, full: ""};
  return {title: (first.length > 70 ? first.slice(0, 70).trimEnd() : first) + " ...", full: s};
}
// The lines of a command's result that are for the model (Chunk ID, Wall time, Original token count, Output:) are not
// shown: the person sees what the command printed. A non-zero exit stays, in words.
function cleanToolOut(out) {
  let s = String(out ?? "");
  if (!/^Chunk ID: /.test(s)) return s;
  const m = s.match(/^Chunk ID: [^\n]*\nWall time: [^\n]*\n(?:Process exited with code (-?\d+)\n)?(?:Original token count: \d+\n)?(?:Output:\n?)?/);
  if (!m) return s.replace(/^(Chunk ID|Wall time|Original token count): [^\n]*\n/gm, "").replace(/^Output:\n/m, "");
  const body = s.slice(m[0].length);
  return m[1] && m[1] !== "0" ? `Exited with code ${m[1]}\n${body}` : body;
}
// A reopened chat is built in a detached column (cur.stage), where isConnected is false for every node: a check on it
// started a new "1 step" group for each step and left each group spinning. inCol asks the column being built instead.
const inCol = n => !!n && (n.isConnected || !!S.cur?.stage?.contains(n));
function workGroup() {
  const cur = S.cur;
  if (cur.group && cur.group === colEl().lastElementChild) return cur.group;
  if (inCol(cur.group)) bumpGroup(cur.group, true);    // work goes on below another line: the steps above it are over
  const d = document.createElement("details"); d.className = "work"; d.open = !!S.steps; d.dataset.n = "0";
  d.innerHTML = `<summary><span class="chev">${ICON.chevR}</span><span class="gdots" aria-hidden="true"><i></i><i></i><i></i></span><span class="wl">Working</span></summary><div class="rows"></div>`;
  colEl().appendChild(d); cur.group = d; return d;
}
// A step that failed and then worked when the agent tried the same thing again is "retried", not a problem to count.
function markRetried(d) {
  const g = d.closest(".work"); if (!g) return;
  const key = o => (o.dataset.name || "") + "\u0000" + ($(".ts", o)?.textContent || "");
  const k = key(d);
  for (const o of $$(".tool", g)) {
    if (o === d) break;
    const st = $(".st.bad", o);
    if (st && key(o) === k) { st.className = "st"; st.textContent = T("work.retried"); o.classList.add("retried"); }
  }
}
// A failed step is a problem only when the turn ended with it, or when the reply says so. A find that found nothing, or a
// check that was run again, is a normal part of the work and is not counted (round 2: "3 steps, 1 had a problem").
const PROBLEM_RX = /\b(could not|couldn't|can't|cannot|unable|didn't work|did not work|not able to|wasn't able|failed|went wrong|problem|error)\b/i;
function groupFails(g) {
  const bad = $$(".tool", g).map(t => !!$(".st.bad", t));
  let tail = 0; for (let i = bad.length - 1; i >= 0 && bad[i]; i--) tail++;
  if (tail || !g.dataset.done) return tail;       // the step the work ends on failed: it is counted at once
  let reply = "", n = g.nextElementSibling;
  while (n && !n.classList.contains("work") && !n.classList.contains("msg-user")) { if (n.classList.contains("msg-ai")) reply += " " + n.textContent; n = n.nextElementSibling; }
  return PROBLEM_RX.test(reply) ? bad.filter(Boolean).length : 0;
}
function bumpGroup(g, done) {
  if (done) g.dataset.done = "1";
  const n = $$(".tool", g).length; const fails = groupFails(g);
  // U2: when every step failed, the warning on the answer says so once; the open steps show each failure
  const steps = T(n === 1 ? "chat.step_one" : "chat.steps", {n}); $(".wl", g).textContent = fails && !g.dataset.allbad ? T("chat.steps_problem", {steps, n: fails}) : steps;
  g.classList.toggle("empty", !n && !!(done || g.dataset.done));    // a finished group with no steps ("0 steps") is not shown
  if (done) { g.dataset.done = "1"; g.open = !!S.steps || !!g.dataset.allbad || !!$(".appr:not(.done)", g); $(".gdots", g)?.remove(); }
}
// B9: every step of the turn failed. The answer gets a warning above it ("None of the steps worked") and the turn's
// steps open, so a confident "I created hello.py" over failed steps never reads as success.
function stepsFailed(cur, ev) {
  const col = colEl();
  for (let n = col.lastElementChild; n; n = n.previousElementSibling) {
    if (n.classList.contains("msg-user") && !n.classList.contains("steer")) break;
    if (n.classList.contains("work")) { n.dataset.allbad = "1"; whenUnseen(n, () => bumpGroup(n, true)); }
    if (n.classList.contains("msg-ai") && !n.previousElementSibling?.classList.contains("stepwarn")) {
      const w = document.createElement("div"); w.className = "stepwarn"; w.setAttribute("role", "note");
      w.innerHTML = `${ICON.warn}<span>${esc(!ev.text || ev.text === MP_STRINGS.en["chat.none_worked"] ? T("chat.none_worked") : ev.text)}</span>`;
      if (ev.why) { const y = document.createElement("small"); y.dir = "auto"; y.textContent = plainStatus(ev.why); w.append(y); }      // why the last one did not work
      if (ev.summary) w.title = ev.summary;
      n.classList.add("allbad"); whenUnseen(n.previousElementSibling, () => { if (!n.previousElementSibling?.classList.contains("stepwarn")) n.before(w); }, true);
    }
  }
}
function closeGroup() { const g = S.cur.group; if (inCol(g)) { bumpGroup(g, true); joinSteps(); } S.cur.group = null; }
// Finished steps with nothing between them are one line, not "2 steps" three times: what stood between (a line about a
// check, a draft that was replaced) is gone. Steps that all failed keep their own line, which is open.
function joinSteps() {
  for (let g = colEl().lastElementChild; g; ) {
    const up = g.previousElementSibling;
    if (g.classList.contains("msg-user") && !g.classList.contains("steer")) break;
    const both = up && [up, g].every(x => x.matches(".work[data-done]:not([data-allbad])") && !$(".appr:not(.done)", x));
    if (both && unseen(g)) holdLine(() => { const to = $(".rows", up); [...$(".rows", g).childNodes].forEach(n => to.appendChild(n)); up.open = up.open || g.open; g.remove(); bumpGroup(up); });
    g = up;
  }
}
const GOAL_NEXT = "Continue working toward the goal.";
const RESUME_NEXT = "Continue where you left off.";
// U-C4: the hidden context a message carries after a zero-width space ("Today is ...", the rules) is never shown,
// even when a model echoes it into its reply (the server strips it from the saved reply too: assistant.strip_hidden).
// N5: a meshpool note the model quoted back ("[meshpool] Every tool call in this turn failed ...") is not shown: the
// paragraph from a line that starts with it, outside code blocks (assistant.strip_notes on the server does the same)
function stripNotes(t) {
  t = String(t || ""); if (!/eshpool\]/.test(t)) return t;
  let fence = false, skip = false, cut = false; const out = [];
  for (const line of t.split("\n")) {
    if (/^\s*(```|~~~)/.test(line)) { fence = !fence; skip = false; }
    else if (!fence && /^[ \t>*_"'\u201c\u2018\u200b]*\[[Mm]eshpool\]/.test(line)) { skip = cut = true; continue; }
    else if (skip) { skip = !!line.trim(); continue; }
    out.push(line);
  }
  return cut ? out.join("\n").replace(/\n{3,}/g, "\n\n").trim() : t;
}
const hideCtx = t => stripNotes(String(t || "").replace(/\n*\u200b(?:Today is |\[[Mm]eshpool\]|\[Session start hook\]|\(From the connected app)[\s\S]*$/, "").replace(/\n\n\u200b[\s\S]*$/, ""));
const stripGoal = t => hideCtx(t).replace(/\n*^\W*GOAL:\s*(DONE|CONTINUE|READY|NEEDS YOU|BLOCKED)\b.*$/gim, "").trimEnd();
const RETRY_RX = /Trying again \(\d+ of \d+\)|^Rate limited by the endpoint|^The model is busy \(rate limited\)\. |^Trying again without streaming/;   // old transcripts have no retry flag
// M43: a reply that was cut off while the engine retries must not read as a finished paragraph.
function retryLine(el, text, ev) {
  if (ev.busy) {
    if (!el.dataset.busy) { el.dataset.busy = "1"; el.innerHTML = `<span class="dn"></span><span class="dacts"> <button class="linkbtn" type="button" data-dstop="1">${T("busy.stop")}</button></span>`; bindDownActs(S.cur, el); }
    $(".dn", el).textContent = busyWords(S.cur); return;
  }
  delete el.dataset.busy;
  el.textContent = document.body.classList.contains("calm") ? T("calm.retrying") : text;
}
function markStopped(cur) {
  const el = cur.live && inCol(cur.live) ? cur.live : cur.lastAi && inCol(cur.lastAi) ? cur.lastAi : null;
  if (!el || !(cur.liveText || cur.held || el.textContent.trim()) || el.querySelector(":scope > .stopmark")) return;
  const m = document.createElement("div"); m.className = "stopmark"; m.textContent = T("retry.stopped"); el.appendChild(m); cur.stopEl = m;
}
const unmarkStopped = cur => { cur.stopEl?.remove(); cur.stopEl = null; };      // the new try came: the answer did not stop there
const clearBusy = () => $$(".note.retry[data-busy]", colEl()).forEach(n => n.remove());   // the turn ended: its error line says it was busy
// The call went through: the "trying again" notes are history. Looked for only when one was made: every message asks, and
// a search through a long chat for each took a tenth of the time it needs to open.
const clearRetry = () => { const cur = S.cur; if (!cur?.retried) return; cur.retried = false; $$(".note.retry", colEl()).forEach(n => n.remove()); };
// OSS-12: one event that cannot be drawn must not break the page or the rest of a saved chat.
function safe(fn) { try { return fn(); } catch (e) { try { console.warn("meshpool: could not draw part of this chat", e); } catch (_) {} } }
const CUT_LINE = /\(This reply was cut off[^)]*\)\s*$/;                       // the line that says a piece was cut off is not part of the answer
// The words of an answer, to tell a repeat from a new one.
const wordsOf = t => new Set(String(t || "").replace(CUT_LINE, "").toLowerCase().replace(/[^\p{L}\p{N}.%$]+/gu, " ").split(" ").filter(w => w.length > 1));
function sharedWords(a, b) { let n = 0; for (const w of a) if (b.has(w)) n++; return n; }
// Is every sentence of t in other too, word for word? Only then can t go and nothing is lost: a share of the words is
// not enough, a warning or a "not" is a few words in a long answer. Marks, bullets and capitals do not count; a sign or a
// currency does. piece: t may stop in the middle of a word.
function saidIn(t, other, piece) {
  const plain = x => " " + x.toLowerCase().replace(/(?<![\p{L}\p{N}])[-−–](?=\p{N})/gu, "−").replace(/(?<=\p{N})[.,:/٫٬](?=\p{N})/gu, "¦").replace(/[^\p{L}\p{M}\p{N}\p{S}%]+|[|`^~]+/gu, " ").trim() + " ";
  const lines = x => String(x || "").replace(CUT_LINE, "").replace(/^\s*(?:>\s*)*(?:[-*+•]|\d{1,2}[.)])\s+/gm, "").trim();
  const all = plain(lines(other)), parts = lines(t).split(/[.!?؟…]+(?=\s|$)|[。！？]|\n/);
  return parts.every((x, i) => { const p = plain(x); return !p.trim() || all.includes(piece && i === parts.length - 1 ? p.trimEnd() : p); });
}
const LONG_ANSWER = 80;
// The next answer is in: does it stand in for the one before it? It does when that one was sent back to be written again
// or says the same (qa1-006). A long answer is never swapped for a line: it stays one click away. An answer that was only
// asked to go on stays as it is, with the rest under it, unless the new one says all of it.
function dropRepeatedFold(cur, finalText) {
  const d = cur.foldEl, first = cur.foldText, how = cur.foldHow, e = cur.foldLog; cur.foldEl = null;
  if (!inCol(d)) return;
  const a = wordsOf(first), b = wordsOf(finalText), same = sharedWords(a, b);
  const repeat = how === "more" ? saidIn(first, finalText) : a.size && b.size && (same / a.size >= 0.8 || same / Math.min(a.size, b.size) >= 0.7 && same / Math.max(a.size, b.size) >= 0.5);
  const seen = beingRead(cur, d), up = seen && !S.pinned;
  if (repeat || how === "again" && !askedAfter(d) && (first.length < LONG_ANSWER || finalText.length * 2 >= first.length)) { takePlace(cur, d, finalText, seen); if (e) e.folded = true; }
  else if (how === "more" || askedAfter(d)) { if (e) { e.kept = true; e.folded = false; } }
  else holdLine(() => { const f = foldUp(d, how || up ? "keep" : ""); if (how) cur.kept = f; f.open = up; }, d);      // open for somebody who went up to read it
}
// A message the person added after this answer: the next one is about that, so the answer stands unless the next one says it again.
function askedAfter(d) { for (let n = d.nextElementSibling; n; n = n.nextElementSibling) if (n.matches(".msg-user.steer")) return true; return false; }
// Is some of it on the screen?
function beingRead(cur, d) {
  const c = $("#conv"); if (cur.stage || S.view !== "chat" || !c) return false;
  const a = d.getBoundingClientRect(), b = c.getBoundingClientRect(); return a.bottom > b.top + 1 && a.top < b.bottom - 1;
}
// The whole new answer takes the place of the old one in one step: in the same bubble when that is on the screen, so the words that are the same do not move.
function takePlace(cur, d, text, seen) {
  const el = cur.lastAi, top = n => n.getBoundingClientRect().top;
  if (!seen || !inCol(el) || el === d || S.pinned && !el.hidden) {      // or both can be read already and the reader is at the new one
    if (el) el.hidden = false;
    const was = el && top(el); holdLine(() => dropReply(d)); if (el && !cur.stage) addRoom(top(el) - was); return; }
  holdLine(() => {
    const w = d.previousElementSibling; if (w?.classList.contains("stepwarn")) w.remove();
    // The steps between them stand above the answer, as in a chat opened again; with its top in view they would push it down, and stay under it.
    if (top(d) < top($("#conv"))) { const was = top(d); while (d.nextElementSibling && d.nextElementSibling !== el) { const n = d.nextElementSibling; n.classList.remove("enter"); d.before(n); } addRoom(top(d) - was); }
    EASE.delete(el); el.remove(); mdRender(d, text);
  }, d);
  cur.lastAi = d;
}
/* A reply that is being checked or was sent back stays on the screen, readable, until the next one is there in full (gate 13). It went when the
   first words of the next step came, even when they only answered a question that was added: two people lost the list they were reading.
   The next one is written out of view meanwhile (waits).
   how: "again" (to be written again), "more" (it stands, more was asked for) or "" (a look at the result is running). */
function foldDraft(cur) {
  const w = cur.draft; cur.draft = null; if (!w || !inCol(w.el)) return;
  cur.foldAi = cur.foldEl = w.el; cur.foldText = w.text; cur.foldHow = w.how; cur.foldLog = w.e;
}
const waits = cur => inCol(cur.foldEl) && cur.foldHow !== "more" && !askedAfter(cur.foldEl);
function showReply(el) { if (el?.hidden) { el.hidden = false; el.style.height = ""; } }
function foldUp(el, cls) {                       // under "Draft before meshpool checked it", with the warning it had. keep: in Chat mode too
  const d = document.createElement("details"), warn = el.previousElementSibling; d.className = "notedet fold" + (cls ? " " + cls : "");
  d.innerHTML = `<summary>${esc(T("chat.draft"))}</summary>`; el.replaceWith(d);
  if (warn?.classList.contains("stepwarn")) d.appendChild(warn);
  d.appendChild(el); return d;
}
// The warning above an answer ("None of the steps worked") belongs to it: both go.
function dropReply(el) { const w = el.previousElementSibling; if (w?.classList.contains("stepwarn")) w.remove(); el.remove(); }
function keepDraft(cur) {                        // the turn is over, or its reply is being corrected: the draft is the answer
  const d = cur.foldEl, w = cur.draft || (inCol(d) && cur.foldAi ? {el: cur.foldAi, text: cur.foldText, e: cur.foldLog} : null);
  cur.draft = cur.foldEl = cur.foldAi = null; if (!w || !inCol(w.el)) return;
  cur.lastAi = w.el; cur.lastText = w.text; if (w.e) w.e.folded = false;
}
// The new try stopped half way (Stop, a lost connection): a piece never takes the place of a finished answer. That one
// comes back, and the piece stays under it when it says something of its own.
function pieceEnds(cur, el, txt, e) {
  if (!inCol(cur.foldEl) || cur.draft) return;
  const first = cur.foldLog; keepDraft(cur);
  if (saidIn(txt, cur.lastText, true)) { el.remove(); if (e) e.folded = true; return; }
  showReply(el); cur.lastAi = el; cur.lastText = txt; if (first) first.kept = true;
}
// What Copy takes: the last answer, after the ones of this turn that stand above it.
function answerText(cur) {
  const out = [cur.lastText || ""];
  for (let i = cur.log.length - 1; i >= 0; i--) { const e = cur.log[i]; if (e.type === "user" && !e.steer) break; if (e.kept && !e.folded) out.unshift(stripGoal(e.text)); }
  return out.filter(Boolean).join("\n\n");
}
function applyEv(ev) {
  try { return applyEvRaw(ev); }
  catch (e) {
    try { console.warn("meshpool: could not show an item", ev && ev.type, e); const d = document.createElement("div"); d.className = "note"; d.textContent = "Could not show this item."; colEl().appendChild(d); } catch (_) {}
  }
}
// "Looking at the result..." must not stay in the thread when no Checked line follows (an error, a stop, a turn that ends)
function endLook(cur, why) {
  const n = cur.lookEl; cur.lookEl = null;
  colEl().querySelectorAll(".note[data-look]").forEach(x => { if (x !== n) x.remove(); });   // an earlier round's line that lost its handle
  cur.officeEl?.remove(); cur.officeEl = null;      // "Starting the office tools..." is a wait, not history
  if (!n) return;
  if (why) { n.textContent = "Could not finish the check: " + why; n.removeAttribute("data-look"); } else n.remove();   // settled: it stays as history
}
/* ---------- the reply of a turn: one function for each event that writes, replaces or ends it (called by applyEvRaw) ---------- */
const saidOf = said => (said || []).map(x => `<span class="att" data-said dir="${document.documentElement.dir}">${esc(x.text_say ? SAY(x.text_say) : x.text)}</span>`).join("");
function evFilesSaid(ev, col) {                              // what turned out about the files of the last message while it was answered
  const b = [...col.querySelectorAll(".msg-user:not(.taken) .att")].pop()?.parentElement; if (!b) return;
  for (const x of b.querySelectorAll("[data-said]")) x.remove();
  b.insertAdjacentHTML("beforeend", saidOf(ev.files_said));
}
function evUnsteer(col) {                                    // a message added while working, taken back before it was read
  const b = [...col.querySelectorAll(".msg-user.steer:not(.taken)")].pop();
  if (b) { b.classList.add("taken"); const t = b.querySelector(".tag"); if (t) t.textContent = "Taken back"; b.querySelector("[data-takeback]")?.remove(); }
}
// A screen reader jumps from message to message by these headings. The words come from the stylesheet (attr), so they
// are never part of what is copied, searched or read back from the page.
function whoSaid(cls) {
  const h = document.createElement("div"); h.className = "sr who"; h.setAttribute("role", "heading"); h.setAttribute("aria-level", "2");
  h.dataset.who = T(cls.startsWith("msg-user") ? "chat.you_said" : "chat.meshpool_said"); return h;
}
// The answer that was being written ends here. What is on the screen stays, and nothing that comes later is written
// into it: after a Stop the next answer landed in the stopped one, and its own question stood there with none.
function settleLive(cur) {
  const el = cur.live, held = cur.held || "", now = cur.liveText || "";
  cur.live = null; cur.liveText = ""; cur.held = cur.join = null; cur.liveDirty = false;
  if (!el) return;
  const txt = stripGoal(now.length >= held.length ? now : held);
  if (!txt.trim()) { el.remove(); return; }
  el.classList.remove("held"); mdRender(el, txt); easeEnd(el); cur.lastAi = el; cur.lastText = txt; pieceEnds(cur, el, txt);
}
// The answer was cut at the model's output limit and goes on: the rest is written into the same bubble.
function evReplyContinues(ev, cur) {
  settleLive(cur);
  const el = cur.lastAi; if (!inCol(el) || !cur.lastText) return;
  cur.live = el; cur.liveText = cur.join = cur.lastText; delete el.dataset.done; if (!cur.stage) easeStart(el);
}
// The same rule as agent/sendback.glue: the space a model leaves out when it goes on after a cut.
const cutGap = (a, b) => /(?:[\p{L},;:!?،؛؟]|(?:^|[^\p{N}])\.)$/u.test(a) && /^\p{L}/u.test(b) && b[0] < "\u0e00" && !/[\u0e00-\uffff]$/.test(a) && a.split("```").length % 2 ? " " : "";
// Continue, Put it back and Try again belong to the turn that stopped: pressed once, or once another message is sent, they go.
const dropStopLinks = col => col.querySelectorAll(".note [data-cont], .note [data-resend], .note [data-again], .note [data-conthint]").forEach(x => x.remove());
function evUser(ev, cur, add) {
  const col = colEl();
  if (ev.own && ev.steer) return;                       // a line of the job sheet changed on the screen: the agent reads it, the turn goes on
  if (ev.own || String(ev.text).startsWith("Go ahead, do not wait for me. This chat is in Bypass")) { closeGroup(); cur.plan = null; cur.turn += 1; cur.activity = "Thinking"; cur.activityTool = ""; return; }   // the app's own next step: never shown as the person's words, nor as a second "Thinking"
  if (!ev.steer) {
    settleLive(cur); keepDraft(cur); dropStopLinks(col); cur.kept = null; cur.askT = ev.t || 0;
    if (cur.stopped && String(ev.text).trim() === RESUME_NEXT && cur.jobTurn === cur.turn) cur.jobTurn += 1;     // Go on: the same job
    cur.stopped = "";
    for (const x of col.querySelectorAll(".after010 .chips010")) x.remove();      // next steps are for the last answer only
  }
  if (!ev.steer) { cur.turnPlan = !!ev.plan; for (const x of col.querySelectorAll(".buildplan")) x.remove(); }   // the card belongs to a turn sent in plan mode
  if (String(ev.text).trim() === RESUME_NEXT) { closeGroup(); cur.thought = null; cur.plan = null; cur.turn += 1; cur.activity = "Thinking"; cur.activityTool = ""; add(`${ICON.bolt}<span>Picking up where it left off</span>`, "goalturn"); return; }
  if (String(ev.text).trim() === GOAL_NEXT) { closeGroup(); cur.thought = null; cur.plan = null; cur.turn += 1; cur.activity = "Thinking"; cur.activityTool = ""; add(`${ICON.bolt}<span>Continuing toward the goal</span>`, "goalturn"); return; }
  if (ev.steer) { closeGroup(); add(`<div class="b"><span class="tag">Added while working</span> <button class="linkbtn" data-takeback title="Take it back before the agent reads it">Take back</button><br><span class="stx">${userBody(ev.text, ev.files_said)}</span></div>`, "msg-user steer"); $("#queuedChip")?.remove(); return; }
  cur.officeEl?.remove(); cur.officeEl = null; cur.foldEl = cur.draft = null;   // "Starting the office tools..." was the wait before this message
  closeGroup(); cur.thought = null; cur.plan = null; cur.turn += 1; cur.activity = "Thinking"; cur.activityTool = ""; cur.tpaths = []; cur.named = null; cur.xmade = []; cur.read = []; cur.lost = []; cur.ask = String(ev.text || ""); cur.lastAi = null; cur.lastText = ""; cur.down = false; cur.downEl = null;
  { const mu = add(`<div class="macts" aria-hidden="false"><span class="mts">${cur.ready ? T("chat.just_now") : ""}</span><button class="iconbtn" data-ma="edit" data-tip="${T("chat.edit_resend")}" data-tip-pos="below" aria-label="${T("chat.edit_resend")}">${ICON.pencil}</button><button class="iconbtn" data-ma="copy" data-tip="${T("chat.copy")}" data-tip-pos="below" aria-label="${T("chat.copy")}">${ICON.copy}</button><button class="iconbtn" data-ma="rewind" data-tip="${T("chat.rewind")}" data-tip-pos="below" aria-label="${T("chat.rewind")}">${ICON.undo}</button><button class="iconbtn" data-ma="fork" data-tip="${T("chat.fork")}" data-tip-pos="below" aria-label="${T("chat.fork")}">${ICON.branch}</button></div><div class="b">${ev.plan ? `<span class="tag">Plan mode</span><br>` : ""}${userBody(ev.text, ev.files_said)}${ev.images && ev.images.length ? `<span class="att">${ICON.clip} ${ev.images.map(esc).join(", ")}</span>` : ""}</div>`, "msg-user"); mu.dataset.ei = ev.i; mu._text = String(ev.text ?? ""); cur.turnEi = ev.i; cur.lastFoot = null; cur.lastStep = ""; }
}
function evTextDelta(ev, cur, add) {
  if (!cur.live) { foldDraft(cur); closeGroup(); cur.live = add("", "msg-ai"); cur.liveText = ""; mdRoot(cur.live); cur.live.hidden = !!waits(cur); if (!cur.stage && !cur.live.hidden) easeStart(cur.live); }
  if (cur.join != null && cur.liveText === cur.join) cur.liveText += cutGap(cur.join, ev.text);
  cur.liveText += ev.text; cur.liveDirty = true; cur.activity = "Writing"; cur.activityTool = "";
}
function evStreamReset(cur) { if (cur.live) { if (cur.held == null || cur.liveText.length > cur.held.length) cur.held = cur.liveText; cur.liveText = cur.join || ""; cur.liveDirty = false; cur.live.classList.add("held"); } }
function evAssistant(ev, cur, add) {
  if (ev.look) endLook(cur, "");                  // the line under the reply says what the look saw: the wait is over
  if (ev.append && cur.draft) { keepDraft(cur); ev.merged = true; }      // a line for the reply that was being checked
  if (ev.append && ev.merged && cur.lastAi && inCol(cur.lastAi) && cur.lastText) {
    const full = cur.lastText.replace(/\s+$/, "") + "\n\n" + stripGoal(ev.text); mdRender(cur.lastAi, full); cur.lastText = full;
    cur.lookEl?.remove(); cur.lookEl = null;       // "Looking at the result..." is over: the line under the reply says what it saw
    return; }
  if (cur.join != null && !ev.whole) { const t = cur.join; cur.liveText = t; cur.held = null; settleLive(cur); cur.lastText = t; }   // not the rest after all: a new answer
  cur.join = null;
  { const txt = stripGoal(ev.text); if (txt) { clearRetry(); if (!ev.partial) unmarkStopped(cur); foldDraft(cur); }
  S.sendHold = 0;
  if (cur.live) { cur.live.classList.remove("held"); if (txt) { mdRender(cur.live, txt); easeEnd(cur.live); cur.lastAi = cur.live; } else if (cur.held) { cur.lastAi = cur.live; } else cur.live.remove(); cur.live = null; cur.liveDirty = false; cur.held = null; }
  else if (txt) { closeGroup(); cur.lastAi = add("", "msg-ai"); mdRender(cur.lastAi, txt); } }
  cur.lastText = stripGoal(ev.text || "") || cur.lastText;
  if (stripGoal(ev.text || "")) cur.lastTools = !!ev.has_tools;
  if (cur.foldEl && !ev.append && !ev.has_tools && stripGoal(ev.text || "")) { if (ev.partial) pieceEnds(cur, cur.lastAi, stripGoal(ev.text), ev); else dropRepeatedFold(cur, stripGoal(ev.text)); }
  showReply(cur.lastAi);                          // words beside a step, or an answer of its own
}
function evReviewRound(ev, cur) {                               // the reply above was written before the check: fold it away
  endLook(cur, "");                                  // this look is over: a second round writes its own line
  const el = cur.lastAi;
  if (ev.malformed) { if (el && el.isConnected) el.remove(); cur.lastAi = null; cur.lastText = ""; return; }   // a command, not an answer: it goes
  if (el && inCol(el) && !el.closest("details")) { foldDraft(cur); cur.draft = {el, text: cur.lastText || el.textContent || "", how: "", e: lastAnswer(cur, true)}; }
  cur.lastAi = null; cur.lastText = "";
}
// The answer above did not end the turn. kind "again": the next one takes its place. "more": it stands, and more was asked
// for (so in chats saved before the kind was). Until the next one begins it stays on the screen, and when no other comes
// it is the answer (keepDraft).
function evReplySuperseded(ev, cur) {
  settleLive(cur);
  if (cur.draft) { cur.draft.how = ev.kind || ""; return; }
  const el = cur.lastAi; if (!inCol(el) || cur.lastTools || el.closest("details")) return;
  foldDraft(cur);
  const e = lastAnswer(cur), how = ev.kind === "again" ? "again" : "more"; if (e && how === "again") e.folded = true;      // Copy and Export read the one that stays
  cur.draft = {el, text: cur.lastText || "", how, e}; cur.lastAi = null; cur.lastText = "";
}
// The answer as it reads now (a line added, a promise taken out): the same bubble with the corrected words.
function evReplyTrim(ev, cur) {
  settleLive(cur);
  const el = cur.draft ? cur.draft.el : cur.lastAi, txt = stripGoal(ev.text || ""); if (!txt || !inCol(el)) return;
  mdRender(el, txt); if (cur.draft) cur.draft.text = txt; else cur.lastText = txt;
  if (ev.settled && inCol(cur.kept)) cur.kept.remove();      // the draft's own words are the answer again (filereply.settle)
  const e = lastAnswer(cur); if (e) e.text = txt;
}
function lastAnswer(cur, any) {                     // this turn's last answer in the log (any: words beside a step too)
  for (let i = cur.log.length - 1; i >= 0; i--) {
    const e = cur.log[i]; if (e.type === "user" && !e.steer) return null;
    if (e.type === "assistant" && (any || !e.has_tools) && (e.text || "").trim()) return e;
  }
  return null;
}
function evInterrupted(ev, cur, add) {
  settleLive(cur); clearBusy(); clearRetry(); endLook(cur, "it was stopped");
  cur.gateEl?.remove(); cur.gateEl = null; cur.down = false; cur.downEl = null;
  settleSteps("stopped"); closeGroup(); keepDraft(cur);
  if (inCol(cur.lastAi)) cur.lastAi.querySelector(":scope > .stopmark")?.remove();      // "Stopped." under it says it
  const raw = String(ev.text || ""), next = /^Stopped the previous request/.test(raw), added = /What you added/.test(raw);
  const words = /^Stopped(?: before it started)?\. (?:Send a message to continue\.|Your message is kept)/.test(raw) ? T("chat.stopped") : errWords(raw);
  const closed = `${esc(T("chat.closed_working"))} ${/reply so far/.test(raw) ? esc(T("chat.reply_above")) + " " : ""}<span data-conthint>${esc(T("chat.closed_next"))}</span>`;
  const btn = (k, t) => ` <button class="linkbtn" data-${k}="1">${T(t)}</button>`;
  const n = add((ev.restarted ? closed : esc(words))
    + (ev.restarted ? btn("cont", "chat.continue") : "") + (ev.resend ? btn("resend", "chat.put_back") : "")
    + (ev.restarted || ev.resend || next || added ? "" : btn("again", "chat.try_again")), "note warn");
  n.dataset.stopped = "1"; cur.stopped = ev.restarted ? "closed" : "stopped"; cur.stopTook = cur.askT && ev.t && !ev.restarted ? Math.round(ev.t - cur.askT) : 0;
  const on = (k, fn) => $(`[data-${k}]`, n)?.addEventListener("click", e => { if (!e.currentTarget.isConnected || k !== "resend" && cfg().busy) return; dropStopLinks(n); fn(); });
  const fill = t => { const inp = $("#input"); inp.value = t; inp.dispatchEvent(new Event("input")); return inp; };
  on("cont", () => { fill(RESUME_NEXT); sendNow(false); });
  on("resend", () => fill(ev.resend).focus());
  on("again", () => retryLast());
}
function evTurnEnd(ev, cur, add) {
  const col = colEl();
  S.sendHold = 0;                                 // the turn is over: "Writing" must not outlast the reply (motion audit)
  endLook(cur, "");
  if (/^Checking it as\b/i.test(String(cur.activity || ""))) cur.activity = ""; cur.activityTool = "";      // the check is over: the status line does not keep its words
  cur.gateEl?.remove(); cur.gateEl = null; cur.jobStage = ""; cur.jobStageRaw = ""; cur.down = false; cur.downEl = null;
  settleSteps(""); settleLive(cur); if (col.style.minHeight) easeNow();
  closeGroup(); keepDraft(cur); joinSteps();
  // the reply is in: count the problems it reports, in the steps of this turn (all of the chat's, at every turn, was
  // most of the time a long chat took to open)
  for (let g = col.lastElementChild; g && !(g.classList.contains("msg-user") && !g.classList.contains("steer")); g = g.previousElementSibling) if (g.matches(".work[data-done]")) bumpGroup(g);
  if (ev.synthetic) return;                  // a turn that never ran (or one cut short by a restart): no footer, no Build this plan
  if (ev.session && cur.view) cur.view.usage = ev.session;          // the chat's running total (U-C3)
  loadToday();
  const u = ev.turn || {};
  const foot = add("", "turnfoot"); if (u.calls) foot.title = `${u.calls} model call${u.calls === 1 ? "" : "s"} · ${fmt(u.in)} tokens in · ${fmt(u.out)} out`;
  cur.lastFoot = foot; foot.dataset.ask = cur.askT || ""; foot.dataset.turn = cur.turn;
  safe(() => pvTurnCards(cur, foot, 0));                     // the files it changed arrive with its checkpoint event
  if (cur.turnPlan && cur.lastText) {
    const b = add(`<button class="btn primary">${T("chat.build_plan")}</button><button class="btn">${T("chat.keep_planning")}</button>`, "buildplan");
    $$("button", b)[0].onclick = async () => { b.remove(); await setPlan(false); $("#input").value = "Go ahead and implement the plan above."; sendNow(); };
    $$("button", b)[1].onclick = () => { b.remove(); $("#input").focus(); };
  }
}
function applyEvRaw(ev) {
  const cur = S.cur, col = colEl();
  const add = (html, cls) => { const d = document.createElement("div"); if (cls) d.className = cls; if (cls === "msg-ai" || cls === "msg-user") d.dir = "auto"; d.innerHTML = html; if (/^msg-(ai|user)\b/.test(cls || "")) d.prepend(whoSaid(cls)); col.appendChild(d); return d; };
  if (ev.type === "turn_end") cur.overAt = Date.now(); else if (/^(user|text_delta|assistant|tool_start|thought|review_round|approval)$/.test(ev.type)) cur.overAt = 0;
  if (questionEv(ev, add)) return;
  switch (ev.type) {
    case "queued": {
      const box = $("#attachRow"); $("#queuedChip")?.remove();
      if (ev.n) box.insertAdjacentHTML("afterbegin", `<span class="att-chip" id="queuedChip">${ICON.list}<span>${ev.after_stop ? "Runs after the stop: " : "Queued: "}${esc(ev.text.slice(0, 60))}${ev.n > 1 ? ` and ${ev.n - 1} more` : ""}</span><button class="linkbtn" data-takeback title="Put it back in the message box">Take back</button></span>`);
      break; }
    case "unsteer": evUnsteer(col); break;
    case "files_said": evFilesSaid(ev, col); break;
    case "steer_read": { col.querySelectorAll(".msg-user.steer [data-takeback]").forEach(x => x.remove()); break; }
    case "user": cur.errEl?.querySelector("[data-again]")?.remove(); cur.errEl = null; evUser(ev, cur, add); break;      // Try again is about the last message
    case "text_delta": evTextDelta(ev, cur, add); break;
      // The half reply of a call that failed stays on screen, dimmed, while the next attempt catches up with it.
    case "stream_reset": evStreamReset(cur); break;
    case "retry_ok": if (cur.held == null) clearRetry(); break;   // a held reply keeps the line until the new attempt catches up: no jump between attempts
    case "offer": {                                   // a reply that offers a folder: the action is under it
      closeGroup();
      const n = add(`<button class="btn" data-addfolder="1">${esc(ev.label || "Add a folder")}</button>`, "note");
      $("[data-addfolder]", n)?.addEventListener("click", () => { if (typeof addFolderProject === "function") addFolderProject(); });
      break; }
    case "assistant": evAssistant(ev, cur, add); break;
    case "review_round": evReviewRound(ev, cur); break;
    case "reply_superseded": evReplySuperseded(ev, cur); break;
    case "reply_continues": evReplyContinues(ev, cur); break;
    case "reply_trim": evReplyTrim(ev, cur); break;
    case "review_start": window.checkStart010?.(ev.ask); break;       // "Check this" is running (chat.js)
    case "tool_start": {
      clearRetry();
      const g = workGroup();
      const raw = ev.name || "";
      const name = ev.mcp ? raw.split("__").slice(2).join("__") : raw;
      const pl = chatMode() && ev.plain ? ev.plain : null;      // Chat mode: the server's plain title; the raw command stays in the details
      const label = pl ? pl.run : TOOL_RUN[name] || TOOL_LABEL[name] || plainTool(name, ev.mcp, "run");
      const d = document.createElement("details"); d.className = "tool"; d.id = "tool-" + ev.id; d.dataset.name = name; if (ev.mcp) d.dataset.mcp = "1";
      if (pl) { d.dataset.pdone = WK(pl.done); d.dataset.pbase = WK(pl.base); d.dataset.prun = WK(pl.run); }
      const st0 = pl ? {title: "", full: pl.done === "Used a connector" ? "" : stepSummary(name, ev).trim()} : stepTitle(stepSummary(name, ev));     // a long script is a short title; the whole script is in the body
      d.innerHTML = `<summary><span class="ic">${TOOL_ICON(name)}</span><span class="tn"${ev.mcp ? ` title="${esc(name.replace(/_/g, " "))}"` : ""}>${esc(label)}</span><span class="ts">${esc(st0.title)}</span><span class="st run"></span></summary>${st0.full ? `<pre class="script">${esc(st0.full)}</pre>` : ""}${ev.diff ? `<pre>${diffLines(ev.diff)}</pre>` : ""}`;
      $(".rows", g).appendChild(d); cur.tools[ev.id] = d; bumpGroup(g);
      if (/(^|__|[.:])browser_open$/.test(raw) && cur.ready && typeof browserAutoOpen === "function") browserAutoOpen(cur);
      { const sm = pl ? "" : stepSummary(name, ev); cur.activity = `${label}${sm ? " " + sm : ""}`; cur.activityTool = name; } break; }
    case "tool_output": {                               // a command's output while it runs (live only, not saved)
      const d = cur.tools[ev.id] || document.getElementById("tool-" + ev.id); if (!d || d.dataset.done) break;
      let pre = $("pre.live", d);
      if (!pre) { pre = document.createElement("pre"); pre.className = "live"; d.appendChild(pre); if (!d.open) { d.open = true; d.dataset.autoOpen = "1"; } }
      const lines = (pre.textContent + ev.text).split("\n"); pre.textContent = lines.slice(-30).join("\n");
      pre.scrollTop = pre.scrollHeight;
      break; }
    case "tool_end": {
      cur.jobStage = ""; cur.jobStageRaw = "";           // the engine job (if any) has answered
      const d = cur.tools[ev.id] || document.getElementById("tool-" + ev.id); if (!d) break;
      d.dataset.done = "1"; $("pre.live", d)?.remove(); if (d.dataset.autoOpen) { d.open = false; delete d.dataset.autoOpen; }
      // A step the user stopped, or one Plan mode blocked, did not fail: label it for what happened.
      const out = String(ev.output || ""), stopped = ev.stopped || /not run: stopped by the user|^\[exit 130\]|stopped by the user|sub-agents were stopped by stop/i.test(out);
      // The agent closes a step it never finished when the turn ends (a Stop, or a harness that did not report the end):
      // that step did not fail, and must not count as failed in the group's "1 failed".
      const unfinished = !ev.ok && /^Not finished: the turn ended\.?$/.test(out.trim());
      const planned = !ev.ok && (/plan mode/i.test(out) || (cur.view?.plan && ["write", "edit", "write_file", "bash", "bash_many", "delete", "move"].includes(d.dataset.name)));
      const st = $(".st", d); st.className = "st " + (ev.ok || stopped || unfinished || planned || ev.denied ? "" : "bad");
      st.textContent = ev.denied ? "not run" : ev.ok ? "" : stopped ? "stopped" : unfinished ? "not finished" : planned ? "not allowed in Plan mode" : "failed";
      const nm = d.dataset.name || "";
      if (d.dataset.pdone) $(".tn", d).textContent = ev.ok ? d.dataset.pdone : d.dataset.pbase;
      else $(".tn", d).textContent = ev.ok ? (TOOL_DONE[nm] || TOOL_LABEL[nm] || plainTool(nm, d.dataset.mcp, "done")) : (TOOL_BASE[nm] || TOOL_LABEL[nm] || plainTool(nm, d.dataset.mcp, "base"));
      cur.lastStep = ev.ok ? $(".tn", d).textContent : "";    // the long-wait line says it (waitNote)
      const shown = cleanToolOut(ev.output);
      if (shown && !$("pre:not(.script)", d)) d.insertAdjacentHTML("beforeend", `<pre class="out">${esc(shown)}</pre>`);
      if (ev.ok) markRetried(d);
      const g = d.closest(".work"); if (g) bumpGroup(g);
      break; }
    case "approval": {
      const gKeep = cur.group && cur.group === col.lastElementChild ? cur.group : null;
      for (const t of Object.values(cur.tools || {})) { const st = $(".st.run", t); if (st) { st.textContent = T("approval.needs_you"); st.dataset.ask = "1"; const nm = t.dataset.name || ""; $(".tn", t).textContent = apPlain(t.dataset.pbase || TOOL_BASE[nm] || TOOL_LABEL[nm] || nm); } }
      closeGroup();
      const OPT = {allow_once: T("approval.allow_once"), allow_always: T("approval.allow_chat"), reject_once: T("approval.deny"), reject_always: T("approval.deny_always")};
      // 0.0.19 wording, the same on every card: each answer says what it covers (the chat grant's reach is in its tip)
      const fname = ev.folder === false || cur.view?.scratch ? T("approval.chat_folder")       // a no-folder chat: never its scratch id
        : ltr(ev.folder_name || String(cur.view?.workdir || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop()) || T("approval.this_folder");
      const named = (rx, d) => { const o = (ev.options || []).find(o => rx.test(o.kind)); return o ? OPT[o.kind] || o.label : d; };       // the buttons, by the names they carry
      const opts = ev.options && ev.options.length ? ev.options.map(o => `<button class="btn ${o.kind === "allow_once" ? "primary" : String(o.kind).startsWith("reject") ? "danger" : ""}" data-d="${esc(o.id)}">${esc(OPT[o.kind] || o.label)}</button>`).join("")
        : `<button class="btn primary" data-d="yes">${T("approval.allow_once")}</button>${ev.scope === "once" ? "" : `<button class="btn" data-d="always" title="${esc(T("approval.chat_tip", {scope: apLine(ev.scope || (ev.kind === "edit" ? "edits in this folder" : ev.kind === "bash" ? "commands like this one" : "this tool"))}))}">${T("approval.allow_chat")}</button>`}${ev.scope !== "once" && ev.save !== false && ev.folder !== false && ["edit", "bash", "mcp"].includes(ev.kind) ? `<button class="btn" data-d="save" title="${esc(T("approval.folder_tip"))}">${esc(T("approval.allow_folder", {folder: fname}))}</button>` : ""}<button class="btn danger" data-d="no">${T("approval.deny")}</button><input class="apnote" placeholder="${T('approval.note_ph')}" aria-label="${T('approval.note_label')}">`;
      const title = String(ev.title || "").replace(/^(run a command|execute terminal|terminal)\s*:.*$/is, "Run this command?").replace(/^Approve edit:\s*(.+)$/i, "Change $1?");
      const g0 = gKeep;
      // Work: the plain line is the question ("Read a.csv and calculate the margins?"), not the program's name and its
      // step count ("Run a Python step on a.csv (2 steps: python3, python)?"): F2. The command stays under Details.
      const plainHead = chatMode() && ev.kind === "bash" && ev.sum && !ev.file && ev.detail ? String(ev.sum).replace(/[.?]\s*$/, "") + "?" : "";
      // An office card: plain lines of what will change, and the exact call folded under "Details" (0.0.19: the cards
      // showed edit_office_file's raw JSON and the model's own brief).
      const [plain, more] = String(ev.detail || "").split("\n\nDetails:\n");
      const body = more !== undefined ? `${plain ? `<ul class="apsum">${plain.split("\n").filter(Boolean).map(l => `<li>${esc(apLine(l))}</li>`).join("")}</ul>` : ""}<details class="apdet"><summary>${T("file.details")}</summary><pre>${esc(more)}</pre></details>`
        : chatMode() && ev.kind === "bash" && (ev.sum || ev.file) && ev.detail ? plainApproval(plainHead ? {...ev, title: plainHead} : ev, fname)
        : ev.detail ? (ev.kind === "doc" ? `<div class="docprev md">${md(ev.detail)}</div>` : `<pre>${ev.kind === "edit" ? diffLines(ev.detail) : esc(ev.kind === "mcp" && /^Name: /.test(ev.detail) ? ev.detail.split("\n").map(apLine).join("\n") : ev.detail)}</pre>`) : "";
      const d = add(`<b>${esc(apTitle(plainHead || title))}</b>${body}<p class="apwhy">${esc(T("approval.why", {folder: fname, allow: named(/^allow/, T("approval.allow_once")), deny: named(/^reject/, T("approval.deny"))}))}</p><div class="acts">${opts}</div>`, "appr");
      if (g0) { $(".rows", g0).appendChild(d); cur.group = g0; bumpGroup(g0); g0.open = true; }   // the Allow buttons must stay visible
      d.id = "appr-" + ev.id; if (typeof ev.i === "number") d.dataset.i = ev.i;
      $$("button", d).forEach(b => b.onclick = async () => {
        d.dataset.note = $("input", d)?.value || "";
        $$("button", d).forEach(x => x.disabled = true);
        try { await post(`/api/agent/${cur.id}/answer`, {id: ev.id, decision: b.dataset.d, note: $("input", d)?.value || ""}); clearTimeout(cur.pollT); poll(); }
        catch (e) { $$("button", d).forEach(x => x.disabled = false); toast(e.message); }
      });
      answerWaiting(); break; }
    case "approval_done": { for (const t of Object.values(cur.tools || {})) { const st = $(".st.run", t); if (st && st.dataset.ask) { st.textContent = ""; delete st.dataset.ask; const nm = t.dataset.name || ""; $(".tn", t).textContent = t.dataset.prun || TOOL_RUN[nm] || TOOL_LABEL[nm] || nm; } }
      const d = cardEl("appr-" + ev.id); if (d) { d.classList.add("done"); const a = $(".acts", d); $("pre", d)?.remove(); $(".docprev", d)?.remove(); $(".apdet", d)?.remove(); $(".apwhy", d)?.remove(); $(".apsum", d)?.remove(); $(".apone", d)?.remove(); $(".apfile", d)?.remove(); { const bt = $("b", d); if (bt) bt.textContent = bt.textContent.replace(/[?\u061f]$/, ""); } if (a) a.outerHTML = `<div class="note">${esc(T(ev.closed ? "approval.done_restart" : ev.decision === "stopped" ? "approval.done_stopped" : ev.decision === "timeout" ? "approval.done_timeout" : ev.reason ? "approval.reason" : ev.decision === "no" || /deny|reject/.test(ev.decision) ? (d.dataset.note ? "approval.note_shown" : "approval.done_no") : ev.decision === "save" ? "approval.done_folder" : ev.decision === "always" || /always|session/.test(ev.decision) ? "approval.done_chat" : "approval.done_yes", {reason: apLine(ev.reason), note: d.dataset.note}))}</div>`;
        const g = d.previousElementSibling; if (g?.classList.contains("work") && d === col.lastElementChild) { $(".rows", g).appendChild(d); cur.group = g; } } break; }
    case "thought": {
      if (ev.final && cur.thoughtLive) {      // the saved copy of what streamed live: add only what this page missed
        const seen = cur.thoughtSeen || ""; cur.thoughtLive = false; cur.thoughtSeen = "";   // (FL-R6a: the server drops
        const rest = ev.text.startsWith(seen) ? ev.text.slice(seen.length) : "";             // the pieces once it is here)
        if (rest && cur.thought && inCol(cur.thought)) { const tdr = $("div", cur.thought); tdr.textContent += rest; }
        break; }
      if (ev.delta) { cur.thoughtLive = true; cur.thoughtSeen = (cur.thoughtSeen || "") + ev.text; }
      if (!cur.thought || !inCol(cur.thought)) { closeGroup(); cur.thought = add(`<details ${S.steps ? "open" : ""}><summary>${T("chat.reasoning")}</summary><div></div></details>`, "think"); }
      // Appended, not rewritten, and scrolled once per frame (frame()): reading scrollHeight here forced a layout of the
      // whole chat for every streamed piece of reasoning.
      const td = $("div", cur.thought), tn = td.lastChild;
      if (tn && tn.nodeType === 3) tn.appendData(ev.text); else td.appendChild(document.createTextNode(ev.text));
      cur.thoughtScroll = td; cur.activity = "Thinking"; cur.activityTool = ""; break; }
    case "plan": { cur.planEv = ev; planSoon(); break; }       // shown in the Session panel and as one line above the composer
    case "subagent": {      // delegate_task progress: one row per sub-agent, live (agent/delegate.py)
      cur.subs = cur.subs || {};
      let box = cur.subs[ev.delegation];
      if (!inCol(box)) box = cardEl("sub-" + ev.delegation);
      if (!box) { closeGroup(); box = add(`<b>Sub-agents</b><ol></ol>`, "planbox"); box.id = "sub-" + ev.delegation; }   // the chat's Stop stops them
      cur.subs[ev.delegation] = box;
      let li = box.querySelector(`[data-sid="${CSS.escape(String(ev.sid || ""))}"]`);
      if (!li) { li = document.createElement("li"); li.dataset.sid = ev.sid || ""; li.innerHTML = `<span class="sg"></span> <small class="sn"></small>`; $("ol", box).appendChild(li); $(".sg", li).textContent = ev.title || ""; li.className = "in_progress"; }
      const tl = ev.tool ? (TOOL_RUN[ev.tool] || TOOL_LABEL[ev.tool] || String(ev.tool).replace(/_/g, " ")) : "";
      if (ev.kind === "tool") $(".sn", li).textContent = "· " + tl + (ev.text ? " " + ev.text : "");
      if (ev.kind === "done") { $(".sn", li).textContent = "· " + (ev.text || ev.status || ""); li.className = ev.status === "completed" ? "completed" : (ev.status === "interrupted" || ev.status === "skipped") ? "stopped" : "failed"; }
      cur.activity = "Sub-agents working"; cur.activityTool = "";
      break; }
    case "stall": { cur.stalled = true; const idle = Math.max(60, +ev.idle || 180); waitNote(idle, true, true, String(ev.text || "No activity for a while. Stop it, or try again.")); break; }   // the server's watchdog: no activity for 3 min, naming the step
    case "context": if (cur.view) cur.view.context = {used: ev.used, size: ev.size}; break;
    case "job_stage": cur.jobStageRaw = String(ev.text || "").slice(0, 120); cur.jobStage = (typeof deckPlain010 === "function" ? deckPlain010(ev.text) : String(ev.text || "")).slice(0, 90); break;   // a long engine job's stage: the working line
    case "review": { closeGroup(); window.reviewCard010?.(ev, add); break; }   // the independent check (chat.js)
    case "goal": { if (cur.view && !cur.stage) { cur.view.goal_state = ev.state; window.renderGoal010?.(cur); } break; }   // live: the goal card (goal.js)
    case "goal_check": { closeGroup(); window.goalCheckLine010?.(ev, add); break; }   // one line per goal check; the card has the detail
    case "goal_rubric": break;                           // the card shows the rubric for edits
    case "receipt": { closeGroup(); const t = String(ev.text || ""), first = t.split("\n").map(x => x.replace(/^[#*\s-]+|[*]+/g, "").trim()).find(Boolean) || "Reviewed";
      add(`<details><summary>${ICON.check2}<span>${esc(clip(first.replace(/:$/, ""), 80))}</span></summary><div class="rcbody md">${md(t)}</div></details>`, "note receipt"); sessionSoon(); break; }   // details: here when opened, and in the Session panel
    case "status": {
      if (ev.text === "Thinking\u2026") { cur.activity = "Thinking"; cur.activityTool = ""; break; }   // each call of a thinking model: the working line says it, a line per call split the steps
      if (ev.goal) break;                                // goal set, frozen, paused, resuming: the goal card says it (the terminal prints them)
      if (/^Searched the web: |^Reading \d+ sources?/.test(ev.text || "")) { searchTrail(cur, ev, add, closeGroup); cur.activity = ev.text.startsWith("Reading") ? "Reading sources" : "Searching the web"; break; }   // research: one collapsible trail, a row per search
      if (ev.using) { cur.using = ev.text; if (ev.auto) cur.auto = ev.auto;
        // Auto's reason is the router's own note ("Best benchmark quality for a data task (csv)"): it stays out of the
        // transcript, on the line's tooltip and in the Session panel's Agent section.
        const why = ev.auto && ev.auto.reason ? String(ev.auto.reason) : "";
        if (/^Using meshpool\b/i.test(ev.text || "") && !ev.back && !ev.handoff) { sessionSoon(); break; }   // meshpool's own agent: nothing to announce
        if (chatMode()) { sessionSoon(); break; }        // Chat mode: no engine names in the thread ("Using Codex", "Use meshpool code instead")
        const un = add(`<span${why ? ` title="${esc(why)}"` : ""}>${esc(lowBrand(ev.text))}</span>` + (ev.back ? ` <button class="linkbtn" data-back="1">Use ${esc(lowBrand(ev.back.name))} instead</button>` : ""), "note using");
        $("[data-back]", un)?.addEventListener("click", async () => {   // one click back to the mode's own agent, history kept
          try { const v = await post(`/api/agent/${cur.id}/harness`, {harness: ev.back.harness, since: 1e9}); cur.view.harness = v.harness || harness(ev.back.harness); $("[data-back]", un)?.remove(); renderBar();
            // the switch alone left the request unanswered: send the last message again, now to the new agent
            const last = [...(cur.log || [])].reverse().find(x => x.type === "user" && !x.steer && String(x.text || "").trim())?.text
              || userText([...$$(".msg-user", colEl())].pop());
            if (last && S.cur === cur && !cfg().busy) {
              const inp = $("#input"), draft = inp.value; inp.value = last; inp.dispatchEvent(new Event("input"));
              await sendNow(false);
              if (draft && !inp.value.trim()) { inp.value = draft; inp.dispatchEvent(new Event("input")); }
            } }
          catch (e) { toast(e.message); } });
        sessionSoon(); break; }   // one short line; the reason also stays in the Session panel
      // Housekeeping stays out of the transcript: which agent was picked and why, connector start-up, "ready". It is in the Session panel.
      if (ev.route) { cur.route = {label: String(ev.text || "").replace(/^(Harness|Working as): /, "").replace(/ \(.*$/, "").replace(/\.$/, ""), why: ""}; sessionSoon(); break; }
      if (/^Starting MCP|^MCP:|^MCP did not start|^No MCP servers/.test(ev.text || "")) { cur.mcpNote = ev.text; sessionSoon(); break; }
      // "context 1,049k (from the model table); older steps are summarized above 120k tokens" is a model detail: it stays out of the chat (priya018).
      if (/^context [\d,]+k? \([^)]*\); older steps are summarized above/.test(ev.text || "")) { cur.ctxNote = ev.text; break; }
      if (/ is ready\. ?/.test(ev.text || "") && !cur.turn) break;
      if (ev.down !== undefined) {                     // the model service is down: one line, updated at each check
        if (cur.downEl && !inCol(cur.downEl)) cur.downEl = null;
        if (!ev.down && !cur.downEl) break;              // "answering again" belongs to the chat that showed it was down
        if (ev.down) $("#waitNote")?.remove();
        const dw = downWords(ev);                         // one plain line, updated in place, with Stop while it is down
        if (cur.downEl) { setTxt($(".dn", cur.downEl), dw); if (!ev.down) { $(".dacts", cur.downEl)?.remove(); cur.downEl.className = cur.downEl.className.replace(" retry", ""); } }
        else { cur.downEl = add(`<span class="dn">${esc(dw)}</span>${ev.down ? DOWN_ACTS : ""}`, ev.down ? "note retry" : "note"); if (ev.down) cur.retried = true; bindDownActs(cur, cur.downEl); }
        cur.down = !!ev.down; if (!ev.down) cur.downEl = null;
        break; }
      if (/^Waiting: the model is busy with other requests/.test(ev.text || "")) break;      // the "gate" event says it, and takes it away when the wait is over
      if (/^Kept only the files you asked for/.test(ev.text || "")) break;      // its own scratch files put away: housekeeping, not news (it stays in the record)
      if (ev.look) cur.activity = String(ev.text || "").replace(/\.+$/, "");   // the footer names the wait (agent/look.py)
      if (ev.look && ev.persona && cur.lookEl && inCol(cur.lookEl)) { cur.lookEl.textContent = ev.text; break; }   // the same note says who is checking it
      // A model call that is being tried again is one line, updated in place at each attempt (it stacked a new line per
      // attempt, five deep, while the footer still said "Writing"). The line goes once the call goes through.
      if (ev.retry || RETRY_RX.test(ev.text || "")) {
        cur.activity = ev.busy ? T("busy.footer") : "Reconnecting"; cur.activityTool = "";
        const rl = cur.retryEl && inCol(cur.retryEl) ? cur.retryEl : null;
        if (rl) { retryLine(rl, plainStatus(ev.text), ev); colEl().appendChild(rl); markStopped(cur); break; }
      }
      { const nn = add(esc(plainStatus(ev.text)) + (plainDetail(ev.detail) ? ` <details class="notedet"><summary>${T("chat.details")}</summary><div>${esc(plainDetail(ev.detail)).replace(/\n/g, "<br>")}</div></details>` : ""), ev.retry || RETRY_RX.test(ev.text || "") ? "note retry" : "note");
        if (ev.copies) { const c = document.createElement("button"); c.className = "linkbtn"; c.textContent = T("undo.show_copies"); c.onclick = () => post("/api/fs/reveal", {abs: ev.copies}).catch(e => toast(e.message)); nn.append(" ", c); }
        if (ev.retry || RETRY_RX.test(ev.text || "")) { cur.retried = true; cur.retryEl = nn; retryLine(nn, plainStatus(ev.text), ev); markStopped(cur); } if (ev.undo && ev.undo.ids && ev.undo.ids.length) nn.dataset.undo = JSON.stringify(ev.undo.ids); if (ev.look) { endLook(cur, ""); cur.lookEl = nn; nn.dataset.look = "1"; } else if (/^Starting the office tools/.test(ev.text || "")) { cur.officeEl?.remove(); cur.officeEl = nn; } } break; }
    case "gate": {                                      // all model slots busy: say so while it waits, drop the line once it runs
      if (cur.gateEl && !inCol(cur.gateEl)) { cur.gateEl.remove(); cur.gateEl = null; }
      if (ev.state === "waiting") {
        const t = ev.reason ? T("wait.gate_reason", {reason: ev.reason}) : T("wait.gate");
        if (cur.gateEl) cur.gateEl.innerHTML = esc(t); else cur.gateEl = add(esc(t), "note gate");
      } else if (cur.gateEl) { cur.gateEl.remove(); cur.gateEl = null; }
      break; }
    case "error": evError(ev, cur, add, closeGroup); break;
    case "interrupted": evInterrupted(ev, cur, add); break;
    case "files": {                                      // the server checked these on disk (core/deliver.py): each gets a card
      for (const f of ev.files || []) { if (f.inside) { (cur.sent ||= new Set()).add(String(f.path).replace(/\\/g, "/")); if (f.image) (cur.pics ||= {})[f.path] = f.image; else if (cur.pics && f.new !== false) delete cur.pics[f.path]; if (!(cur.tpaths ||= []).includes(f.path)) cur.tpaths.push(f.path); if (f.named) (cur.named ||= new Set()).add(f.path); if (f.new === false) (cur.read ||= []).push(f.path); } else { (cur.xfiles ||= []).push(f); if (f.new !== false) (cur.xmade ||= []).push(String(f.name || "")); } }
      cur.lost = [...(ev.broken || []).map(b => String(b.path)), ...(ev.missing || []).map(String)];
      const last = p => String(p).split(/[\\/]/).pop(), here = new Set((ev.files || []).map(f => last(f.path || f.name || "")));
      if (cur.lostNote && cur.lostNote.names.every(n => here.has(n))) { cur.lostNote.el.remove(); cur.lostNote = null; }      // the agent went back and saved it
      const none = "it does not exist", bad = (ev.broken || []).filter(b => b.why !== none).map(b => `${last(b.path)} (${b.why})`);
      const lost = [...(ev.broken || []).filter(b => b.why === none).map(b => last(b.path)), ...(ev.missing || []).map(last)].filter(n => !/^out_\d{3,}_[\w.-]+\.txt$/i.test(n));   // the app's own saved tool results are never a file to deliver
      if (bad.length) add(esc(`This did not come out right: ${bad.join(", ")}.`), "note warn");
      if (lost.length) {                                 // the owner, 0.0.55: the old line told the person to ask for it again
        const el = add(esc(`The answer names ${lost.map(n => `"${n}"`).join(", ")}, but no such file was saved.`), "note warn"), b = document.createElement("button");
        b.className = "linkbtn"; b.textContent = lost.length === 1 ? "Make it now" : "Make them now";
        b.onclick = () => { if ($("#input").value.trim()) { toast("Send or clear the message you are writing first."); return; } sendCmd(`Make ${lost.join(", ")} now and save ${lost.length === 1 ? "it" : "them"} in this chat's folder.`); };
        el.append(" ", b); cur.lostNote = {el, names: lost};
      }
      safe(() => bdEvent(cur, ev, add));
      if (cur.xfiles?.length) safe(() => pvExternalCards(add, cur.xfiles.splice(0)));
      break; }
    case "checkpoint": evCheckpoint(ev, cur); break;
    case "steps_retried": {                              // the server found failed steps that a later step redid: not problems
      for (const id of ev.ids || []) {
        const d = cur.tools?.[id] || document.getElementById("tool-" + id); if (!d) continue;
        const st = $(".st.bad", d); if (st) { st.className = "st"; st.textContent = T("work.retried"); d.classList.add("retried"); }
      }
      $$(".work", col).forEach(g => bumpGroup(g));
      break; }
    case "steps_failed": { stepsFailed(cur, ev); break; }
    case "turn_end": evTurnEnd(ev, cur, add); setTimeout(pvFreshThumbs, 2500); break;
    case "changed": figChanged(cur, ev, add); break;           // what the turn changed in the figures, before and now (figure.js)
    case "job": jobPlace(cur, ev); break;                      // the sheet of this turn's job was read: its card stands here
  }
}
// "1 file made", "2 files changed", "1 made, 2 deleted": what the reply did to the files, in its button.
function changeWords(rows) {
  const n = {made: 0, changed: 0, deleted: 0};
  for (const c of rows) n[c.status === "added" ? "made" : c.status === "deleted" ? "deleted" : "changed"]++;
  const ks = Object.keys(n).filter(k => n[k]), T1 = (k, one) => T(`chat.${n[k] === 1 && one ? "file" : one ? "files" : "n"}_${k}`, {n: n[k]});
  return ks.length === 1 ? T1(ks[0], true) : ks.map(k => T1(k)).join(T("common.comma"));
}
// A turn's files are known: its cards, and the row that shows what changed and takes it back.
function evCheckpoint(ev, cur) {
  const t = (ev.turns || [])[0];
  if (t && cur.lastFoot) cur.lastFoot._cp = t;                 // this reply's own record, for its "Download all" (bundle.js)
  // files the turn saved and then deleted (a preview PDF): no card, no entry in the outputs list (Daniel, 0.0.18)
  if (ev.removed_files?.length) { const g = new Set(ev.removed_files); ev.removed_files.forEach(p => (cur.gone ||= new Set()).add(p)); cur.tpaths = (cur.tpaths || []).filter(p => !g.has(p)); if (cur.lastFoot) safe(() => pvTurnCards(cur, cur.lastFoot, t ? t.n : 0)); }
  // the count is of the user's files: an engine's build and check files (qa.json, slides.json...) are not counted
  const mine = (t?.changed || []).filter(c => !pvBuildFile(c.path) && !pvScratch(cur, c.path)), nf = t && t.changed ? (mine.length || (t.changed.some(c => !pvScratch(cur, c.path)) ? t.changed.length : 0)) : 0;
  if (t && cur.lastFoot && nf && !t.n) safe(() => pvTurnCards(cur, cur.lastFoot, 0));      // copied from another chat: its files, and no changes to show or undo
  else if (t && cur.lastFoot && nf && !$("[data-diff]", cur.lastFoot)) { cur.lastFoot.dataset.turn = t.n; safe(() => pvTurnCards(cur, cur.lastFoot, t.n)); cur.lastFoot.insertAdjacentHTML("beforeend", `<button data-diff="${t.n}">${ICON.diff} ${changeWords(mine.length ? mine : t.changed)}</button><button data-undo="${t.n}">${ICON.undo} ${T("chat.undo")}</button>`); bindFoot(cur.lastFoot); }
  if (t && t.changed && typeof pvRefresh === "function") safe(() => pvRefresh(curRoot(), t.changed.map(c => c.path)));   // an open preview of a changed file
  panelFresh();
}
// A turn that failed: the reason, and what helps, on the line itself. Try again is on every one of them (it sends the same
// message once more, or goes on from what was done), except where it would only fail the same way: a spending limit.
// ev.detail: the technical text (errors.friendly_error, errtext.outside), folded under Details, never the sentence.
function evError(ev, cur, add, closeGroup) {
  clearBusy(); endLook(cur, String(ev.text || "").split("\n")[0].slice(0, 120)); closeGroup();
  const raw = String(ev.text || ""), limit = raw.startsWith("Spending limit reached"), [errSay, errMore] = splitErrText(raw), errDet = [plainDetail(ev.detail), errMore].filter(Boolean).join("\n");
  const btn = (k, words) => ` <button class="linkbtn" data-${k}="1" type="button">${words}</button>`;
  const n = add(esc(errWords(errSay)) + (limit ? "" : btn("again", T("chat.try_again")))
    + (/another (model|one)/i.test(raw) ? btn("pick", T("chat.pick_model")) : "")
    + (ev.signin ? btn("signin", T("signin.again")) : ev.settings || /settings/i.test(raw) ? btn("os", T(limit ? "chat.change_limit" : "chat.open_settings")) : "") + errHtml("", errDet), "note bad");
  const on = (k, f) => $(`[data-${k}]`, n)?.addEventListener("click", f);
  cur.errEl = n;
  on("os", () => openSettings(ev.quota || limit ? "billing" : "general"));
  on("pick", () => modelMenu($("#mPill") || n));
  on("again", () => { if (S.cur?.busy) return toast(T("chat.again_busy")); retryLast(); });
  on("signin", async e => { const b = e.currentTarget; b.disabled = true; const ok = await mpSignIn((t, bad) => t && toast(t, bad ? 8000 : 4000), n); b.disabled = false; if (ok) { await mpSignedIn(); b.textContent = T("signin.state_in"); b.disabled = true; } });
  if (cur.ready && !cur.stage) announce(errWords(errSay), true);
}
/* ---------- ask_user: questions with options ---------- */
// The agent asks 1-4 questions; each has 2-5 options (the recommended one is preselected) and a free-text "Other".
// Answers go to POST /api/agent/<id>/reply {question_id, answers: [{selected: [labels], other: text}]}.
function questionEv(ev, add) {
  if ((ev.type === "tool_start" || ev.type === "tool_end") && ev.name === "ask_user") return true;   // the card shows it
  if (ev.type === "question") { closeGroup(); questionCard(ev, add); S.cur.activity = "Waiting for your answer"; S.cur.activityTool = ""; return true; }
  if (ev.type === "question_done") { questionDone(ev); return true; }
  return false;
}
// The card sits in the transcript like any message. Rows are full width; 1-9 pick a row, arrows move, Enter on a chosen row
// sends. Answered, it folds into one line (its height eases down, so nothing jumps).
const qId = ev => "q-" + String(ev.id).replace(/[^\w-]/g, "");
// The choice mark on the left of a row: a radio (one answer) or a checkbox (any number); its tick shows when chosen.
const QIND = `<span class="qind" aria-hidden="true">${ICON.done}</span>`;
const QCHECK = `<span class="qck">${ICON.done}</span>`;
function questionCard(ev, add) {
  const qs = ev.questions || [], cid = qId(ev), many = qs.length > 1;
  const html = qs.map((q, i) => {
    const multi = !!q.multi, opts = q.options || [], role = multi ? "checkbox" : "radio";
    return `<fieldset class="qq" data-i="${i}" data-multi="${multi ? 1 : 0}">
      <legend>${q.header || many ? `<span class="qchip">${esc(q.header || "")}${many ? `<span class="qof">${T("ask.of", {i: i + 1, n: qs.length})}</span>` : ""}</span>` : ""}<span class="qtext">${esc(q.question)}</span>${multi ? `<span class="qhint">${T("ask.all_that_apply")}</span>` : ""}</legend>
      <div class="qopts" role="${multi ? "group" : "radiogroup"}" aria-label="${esc(q.question)}">${opts.map((o, k) => `<button type="button" class="qopt" role="${role}" aria-checked="${o.recommended ? "true" : "false"}" data-l="${esc(o.label)}">${QIND}<span class="qbody"><span class="ql">${esc(o.label)}${o.recommended ? `<span class="qrec">${T("ask.recommended")}</span>` : ""}</span>${o.description ? `<span class="qd">${esc(o.description)}</span>` : ""}</span><kbd class="qk">${k + 1}</kbd></button>`).join("")}
        <label class="qopt qother" data-other="1">${QIND}<span class="qbody"><input type="text" placeholder="${T("ask.something_else")}" aria-label="${esc(T("ask.own_answer", {q: q.question}))}" autocomplete="off"></span><kbd class="qk">${opts.length + 1}</kbd></label>
      </div></fieldset>`;
  }).join("");
  const d = add(`<div class="qin">${html}<div class="qfoot"><span class="qnote">${ev.timeout_s ? T("ask.or_reply") : ""}</span>${many ? `<button type="button" class="linkbtn qback" hidden>${T("ask.back")}</button>` : ""}<button type="button" class="btn primary qsend">${T(many ? "ask.next" : "ask.continue")}</button></div></div>`, "qcard");
  d.id = cid; if (typeof ev.i === "number") d.dataset.i = ev.i; d.setAttribute("role", "group"); d.setAttribute("aria-label", T("ask.label")); d.dataset.n = qs.length;
  // several questions come one at a time: the next shows when this one is answered, and the last one sends (owner: simple)
  let step = 0;
  const fss = $$(".qq", d);
  const show = n => {
    step = Math.max(0, Math.min(fss.length - 1, n));
    if (many) { fss.forEach((fs, i) => { fs.hidden = i !== step; }); $(".qback", d).hidden = step === 0; $(".qsend", d).textContent = T(step === fss.length - 1 ? "ask.send" : "ask.next"); }
  };
  const sync = () => {
    $$(".qq", d).forEach(fs => { const inp = $("input", fs), oth = $(".qother", fs); oth.setAttribute("aria-checked", inp.value.trim() ? "true" : "false"); });
    const ok = (many ? [fss[step]] : fss).every(fs => $$(".qopt[aria-checked=true]", fs).length) && (!many || step < fss.length - 1 || fss.every(fs => $$(".qopt[aria-checked=true]", fs).length));
    $(".qsend", d).disabled = !ok || d.classList.contains("sent");
  };
  const pick = (fs, row) => {
    const multi = fs.dataset.multi === "1", inp = $("input", fs), rows = $$(".qopt[data-l]", fs);
    if (row.dataset.other) { inp.focus(); return; }
    const on = multi ? row.getAttribute("aria-checked") !== "true" : true;
    if (!multi) { rows.forEach(x => x.setAttribute("aria-checked", "false")); inp.value = ""; }
    row.setAttribute("aria-checked", on ? "true" : "false"); sync();
    if (many && !multi && step < fss.length - 1) setTimeout(() => { if (!d.classList.contains("sent")) { show(step + 1); sync(); } }, 180);   // one click answers and moves on
  };
  const submit = async () => {
    if ($(".qsend", d).disabled) return;
    if (many && step < fss.length - 1) { show(step + 1); sync(); return; }
    const answers = $$(".qq", d).map(fs => ({selected: $$(".qopt[data-l][aria-checked=true]", fs).map(b => b.dataset.l), other: $("input", fs).value.trim()}));
    d.classList.add("sent"); $$("button, input", d).forEach(x => x.disabled = true);
    try { await post(`/api/agent/${S.cur.id}/reply`, {question_id: ev.id, answers}); clearTimeout(S.cur.pollT); poll(); $("#input")?.focus({preventScroll: true}); }
    catch (e) { d.classList.remove("sent"); $$("button, input", d).forEach(x => x.disabled = false); sync(); toast(e.message); }
  };
  d._submit = submit; d._pick = pick;
  $$(".qq", d).forEach(fs => {
    const multi = fs.dataset.multi === "1", inp = $("input", fs);
    $$(".qopt[data-l]", fs).forEach(b => b.onclick = () => pick(fs, b));
    $(".qother", fs).onclick = e => { if (e.target !== inp) inp.focus(); };
    inp.oninput = () => { if (!multi && inp.value.trim()) $$(".qopt[data-l]", fs).forEach(x => x.setAttribute("aria-checked", "false")); sync(); };
  });
  $(".qsend", d).onclick = submit;
  if (many) $(".qback", d).onclick = () => { show(step - 1); sync(); };
  d._step = () => step;
  show(0);
  d.addEventListener("keydown", e => qKeys(e, d));
  sync();
  if (!ev.timeout_s) $$("button, input", d).forEach(x => x.disabled = true);   // answered at once (no one to ask)
  answerWaiting();
  if (ev.timeout_s && document.activeElement === document.body) $(".qopt[aria-checked=true], .qopt", d)?.focus({preventScroll: true});
}
// Keys for the open question: inside the card, and from an empty message box so the reader never has to reach for the mouse.
function qKeys(e, d) {
  if (d.classList.contains("done") || d.classList.contains("sent") || e.isComposing || e.altKey) return;
  const inInput = e.target.tagName === "INPUT", fs = e.target.closest?.(".qq") || $(".qq:not([hidden])", d) || $(".qq", d);
  const rows = $$(".qopt[data-l], .qother input", fs), k = e.key;
  if (k === "ArrowDown" || k === "ArrowUp") { e.preventDefault(); const i = rows.indexOf(e.target.closest(".qopt")?.matches(".qother") ? $("input", e.target.closest(".qopt")) : e.target); rows[(i < 0 ? (k === "ArrowDown" ? 0 : rows.length - 1) : (i + (k === "ArrowDown" ? 1 : -1) + rows.length) % rows.length)]?.focus(); return; }
  if (/^[1-9]$/.test(k) && !inInput && !e.metaKey && !e.ctrlKey) { const r = rows[+k - 1]; if (r) { e.preventDefault(); if (r.tagName === "INPUT") r.focus(); else { d._pick(fs, r); r.focus(); } } return; }
  if (k === "Enter" && !e.shiftKey) {
    const onRow = e.target.classList?.contains("qopt");
    if (onRow && e.target.getAttribute("aria-checked") !== "true" && !(e.metaKey || e.ctrlKey)) return;     // the first Enter chooses (native click)
    if (e.target.classList?.contains("qsend")) return;
    e.preventDefault(); d._submit();
  }
}
document.addEventListener("keydown", e => {            // from an empty message box
  if (e.target !== $("#input") || $("#input").value || e.metaKey || e.ctrlKey) return;
  const d = [...document.querySelectorAll(".qcard:not(.done):not(.sent)")].pop(); if (!d || d.dataset.n === undefined || $(".qsend", d)?.disabled && !/^[1-9]$|Arrow/.test(e.key)) return;
  if (!(/^[1-9]$/.test(e.key) || e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Enter")) return;
  if (e.key === "Enter") { if ($(".qsend", d).disabled) return; e.preventDefault(); e.stopPropagation(); d._submit(); return; }
  qKeys(e, d);
}, true);
// A card by id in the chat column, also while a reopened chat's history is replayed into the off-screen column
// (document.getElementById cannot see it there, so a closing event left the card live).
function cardEl(id) { const c = colEl(); return (c && c.querySelector("#" + CSS.escape(String(id)))) || document.getElementById(id); }
function questionDone(ev) {
  const d = cardEl(qId(ev)); if (!d || d.classList.contains("done")) return;
  const src = ev.source, ans = ev.answers || [], typed = src === "user" && /^You replied/.test(ev.text || "");
  const qs = $$(".qq", d).map(fs => $(".qtext", fs)?.textContent || "");
  const how = src === "stopped" ? "Stopped" : src === "timeout" ? "No answer in time, went with" : src === "user" || src === "replay" ? "" : "Went with";
  const line = (q, val) => `<div class="qa">${QCHECK}<span class="qtext">${esc(q)}</span><b>${esc(val || "No answer")}</b></div>`;
  const rows = typed ? line("You replied", String(ev.text).replace(/^You replied:?\s*/, "")) : ans.length ? qs.map((q, i) => { const a = ans[i] || {}; const v = [...(a.selected || []), ...(a.other ? [`“${a.other}”`] : [])].join(", "); return line(q, (how ? how + " " : "") + v); }).join("") : line(qs[0] || "Question", (how || "") + (ev.text ? " " + ev.text : ""));
  // The card takes its answered size at once and its answer fades in (.qin in app.css). Easing its height laid out the
  // chat below it on every frame for 180 ms, a run of layout shifts (UX audit 0.0.18).
  d.classList.add("done"); d.innerHTML = `<div class="qin">${rows}</div>`;
}
// A step whose end never arrived (stopped, or a harness that does not report it) must not say "running" forever.
function settleSteps(label) {
  for (const d of Object.values(S.cur?.tools || {})) {
    const st = $(".st.run", d); if (!st) continue;
    const nm = d.dataset.name || "";
    st.className = "st"; st.textContent = label === "stopped" ? "not run" : "";
    if (d.dataset.pdone) { $(".tn", d).textContent = label === "stopped" ? d.dataset.pbase : d.dataset.pdone; continue; }
    $(".tn", d).textContent = label === "stopped" ? (TOOL_BASE[nm] || TOOL_LABEL[nm] || plainTool(nm, d.dataset.mcp, "base")) : (TOOL_DONE[nm] || TOOL_LABEL[nm] || plainTool(nm, d.dataset.mcp, "done"));
  }
}
function bindFoot(foot) {
  $$("[data-diff]", foot).forEach(b => b.onclick = () => { S.diffTurn = +b.dataset.diff; S.diffUndone = null; togglePanel(curMode() === "cowork" ? "outputs" : "diff", true); });
  $$("[data-undo]", foot).forEach(b => b.onclick = () => undoTurn(+b.dataset.undo));
}
/* Settings, Permissions: every saved rule, with Remove, and a way to add one. */
async function drawRules(box, r) {
  try { r = r || await api("/api/rules"); } catch (e) { box.innerHTML = `<div class="res bad">${esc(e.message)}</div>`; return; }
  const NAMES = {allow: ["Always allowed", "Runs without asking."], ask: ["Always asks", "Asks first, even with full access or an allow rule."], deny: ["Never allowed", "Refused, whatever the mode."]};
  // A command in the words of a person ("Run git status"); the rule as it is written is the row's tip.
  const say = rule => rule.startsWith("bash:") ? `Run <code>${esc(rule.slice(5).replace(/\s*\*$/, "") || "any command")}</code>` : /^(edit|write_file)$/.test(rule) ? "Change files" : `<code>${esc(rule)}</code>`;
  const row = (lst, rule, folder) => `<li><span class="tg" title="${esc(rule)}">${say(rule)}</span><button class="iconbtn" data-rrm="${esc(lst)}" data-rule="${esc(rule)}" ${folder ? `data-folder="${esc(folder)}"` : ""} aria-label="Remove ${esc(rule)}">${ICON.x}</button></li>`;
  // What is saved is in sight; only the way to write a rule by hand is folded away.
  const kept = Object.entries(NAMES).filter(([k]) => r[k]?.length).map(([k, [h, d]]) => `<h4 style="margin:12px 0 4px">${h}</h4><small class="pnote">${d}</small><ul class="rows2">${r[k].map(x => row(k, x)).join("")}</ul>`).join("")
    + (r.folders.length ? `<h4 style="margin:12px 0 4px">Allowed in one folder</h4>${r.folders.map(f => `<small class="pnote" title="${esc(f.folder)}">${esc(homePath(f.folder))}</small><ul class="rows2">${f.allow.map(x => row("allow", x, f.folder)).join("")}</ul>`).join("")}` : "");
  box.innerHTML = `<h3 style="font-size:16px;margin:16px 0 4px">Saved rules</h3><p class="pnote plain-rules">These are the things you told meshpool to always allow, always ask about, or never do. Most people never need to change them.</p>
    ${kept || `<p class="pnote">Nothing saved yet.</p>`}
    <details class="advrules"><summary>Advanced rules</summary><p class="pnote adv-rules">For people who want the exact syntax: a rule is a tool name (<code>edit</code>), or <code>bash:</code> and a command with * for any text (<code>bash:git push*</code>). Saved in ${esc(r.path)}.</p>
    <div class="srow" style="margin-top:8px"><select id="ruleList" aria-label="Kind of rule"><option value="ask">Always ask</option><option value="deny">Never allow</option><option value="allow">Always allow</option></select><input id="ruleText" placeholder="bash:git push*" spellcheck="false"><button class="btn" id="ruleAdd">Add rule</button></div><div class="res" id="ruleRes"></div></details>`;
  const act = async body => { try { drawRules(box, await post("/api/rules", body)); } catch (e) { const x = $("#ruleRes", box); x.className = "res bad"; x.textContent = e.message; } };
  $$("[data-rrm]", box).forEach(x => x.onclick = () => act({action: "remove", list: x.dataset.rrm, rule: x.dataset.rule, folder: x.dataset.folder || ""}));
  $("#ruleAdd", box).onclick = () => act({action: "add", list: $("#ruleList", box).value, rule: $("#ruleText", box).value});
}
// Put a message back into the box (Undo, Rewind, Edit) without losing what is typed there: a draft stays first, the
// message goes after it, unless the draft already is that message.
// The text of one of your messages as you sent it. The bubble's text also holds the "Plan mode" tag and the names of
// the pictures sent with it, so Copy and Edit put "describe this photo.png" in place of "describe this".
function userText(mu) {
  if (!mu) return "";
  if (typeof mu._text === "string") return mu._text.trim();
  const b = $(".b", mu); if (!b) return "";
  const c = b.cloneNode(true); c.querySelectorAll(".att, .tag").forEach(x => x.remove());
  return (c.textContent || "").trim();
}
// A message put back in the box (Undo, Rewind, Edit). The line the server adds for files sent with it ("Attached files
// (in this chat's folder): a.xlsx") is not the user's words: it is taken out and the files come back as chips, named
// again in the same words when the message is sent (they are still in the folder). A box that holds only what the last
// fill put there is replaced, not added to: undoing two replies in a row ran both messages together.
// A message can carry two such lines (files used where they are, and files kept with the chat): all of them go.
const ATT_LINE = /\n*Attached files \((in [^)\n]*)\): ([^\n]*)/g;
// A name may hold a comma ("report v1.2, final.pdf"): it ends at a file ending, or where the next full path starts. The
// same rule and the same endings as ui/message_files.py, which writes the line (tests/test_bring_list.py compares them).
const ATT_ENDS = new Set(`pdf doc docx docm dot dotx dotm rtf odt ott pages epub xls xlsx xlsm xlsb xltx xltm ods ots numbers csv tsv ppt pptx pptm pps
ppsx pot potx potm odp key msg eml ics vcf pbix pbit zip rar 7z tar gz tgz bz2 xz png jpg jpeg jfif gif webp bmp tif tiff heic heif avif ico svg psd
mp3 wav m4a aac flac ogg oga opus wma aif aiff amr mid midi mp4 mov m4v mkv avi webm wmv flv mpeg mpg 3gp mts m2ts txt md markdown
json jsonl yaml yml toml ini cfg conf xml html htm css log sql db sqlite parquet py ipynb js mjs ts tsx jsx java c h cpp hpp cs go rs rb php swift kt sh bat
ps1 r rmd tex bib srt vtt env example gitignore dockerfile`.split(/\s+/));
const attFull = x => /^\s*(?:~?[\\/]|[A-Za-z]:[\\/])/.test(x);
function attNames(list) {
  const out = []; let cur = "";
  const ends = x => { const m = x.trimEnd().match(/\.([^.]*)$/); return !!m && ATT_ENDS.has(m[1].length === 1 ? m[1] : m[1].toLowerCase()); };
  for (const bit of list.split(", ")) {
    if (cur && (attFull(bit) || !attFull(cur) && ends(cur))) { out.push(cur); cur = bit; }
    else cur = cur ? `${cur}, ${bit}` : bit.trim() && bit;
  }
  return [...out, cur].map(x => x.trim()).filter(Boolean);
}
const OWN_LINE = /\n*The user's own files? (?:is|are) at: [^\n]*do not search for it\./g;      // for the agent; chats saved before 0.0.52 show it
function splitAtt(text) {
  text = String(text ?? "");
  const files = [], wheres = [];
  const rest = text.replace(ATT_LINE, (m, where, list) => {
    for (const f of attNames(list)) { files.push(f); wheres.push(where); }
    return "";
  }).replace(OWN_LINE, "");
  if (!files.length) return {text, where: "", files: [], wheres: []};
  return {text: rest.replace(/\s+$/, ""), where: wheres[0], files, wheres};
}
// A file name for a label: the last part of a path, with / or \ (a Windows path showed whole).
const baseName = p => String(p ?? "").split(/[\\/]/).pop();
// Where a chip opens its file. A file dropped into a chat is kept in meshpool's data (runs/_uploads/chat-<id>/name) and
// named by its absolute path, which the file routes refuse: it opens from the runs folder by a relative path, and the
// server lets only that chat open it.
function attTarget(f) {
  const m = String(f ?? "").match(/^(.*)[\\/]_uploads[\\/](chat-[\w-]+)[\\/](.+)$/);
  return m ? {root: m[1], path: `_uploads/${m[2]}/${m[3].replace(/\\/g, "/")}`} : {root: "", path: String(f ?? "")};
}
// A message of yours as the chat shows it: the files sent with it as chips (a click opens them), not the line the
// server adds for the model ("Attached files (in this chat's folder): ..."). What was sent is unchanged.
// A paste that was a chip in the box stays one line in the message (0.0.52): 900 lines were printed in full. Any other
// long message shows its start, with "Show all".
const PASTE_RX = /(?:^|\n\n)\[(Pasted[^\]\n]*)\]\n```\n([\s\S]*?)\n```(?=\n\n|$)/g;
function longText(t) {
  const rows = t.split("\n").reduce((n, l) => n + Math.max(1, Math.ceil(l.length / 68)), 0);
  return rows > 14 ? `<span class="ulong">${esc(t)}</span><button class="linkbtn umore" type="button" aria-expanded="false">${T("chat.show_all")}</button>` : esc(t);
}
document.addEventListener("click", e => {
  const b = e.target.closest(".umore"); if (!b) return;
  const on = b.previousElementSibling.classList.toggle("open"); b.setAttribute("aria-expanded", String(on)); b.textContent = T(on ? "chat.show_less" : "chat.show_all");
});
// said: what is wrong with a file of this message (locked, cut off, very long), one sentence each, written by the app.
function userBody(text, said) {
  const a = splitAtt(text), pastes = [];
  a.text = a.text.replace(PASTE_RX, (m, name, body) => { pastes.push([name, body]); return ""; }).trim();
  return longText(a.text) + pastes.map(([name, body]) => `<details class="upaste"><summary>${esc(name)}</summary><pre>${esc(body)}</pre></details>`).join("") + (a.files.length ? `<span class="att">${a.files.map(f => { const o = attTarget(f); return `<button class="flink" data-open="${esc(o.path)}"${o.root ? ` data-root="${esc(o.root)}"` : ""} title="${esc(f)}">${ICON.file}${esc(baseName(f))}</button>`; }).join(" ")}</span>` : "") + saidOf(said);
}
// opts.back: Undo or Rewind put the message back. The box is focused with the caret at the end, so Enter sends it again
// (Daniel, round 3: Enter did nothing because the box was not focused), and a note says so.
function fillInput(text, opts = {}) {
  const pics = (opts.images || []).filter(p => !p.gone), noPic = (opts.images || []).filter(p => p.gone).map(p => p.name);
  const inp = $("#input"); if (!inp || !text && !(opts.images || []).length) return;
  const sp = splitAtt(text);
  text = sp.text;
  const norm = x => String(x).replace(/^\.\//, "");
  const gone = new Set((opts.removed || []).map(norm));            // copies Undo or Rewind just deleted: no chip, a note instead
  const whereOf = new Map(sp.files.map((f, k) => [f, sp.wheres[k]]));
  const refs = sp.files.filter(r => !gone.has(norm(r)));
  const lost = sp.files.filter(r => gone.has(norm(r))).map(baseName);
  const draft = inp.value, ours = S.filled != null && draft === S.filled;
  if (ours) S.attachments = S.attachments.filter(a => !a.filled);
  if (!draft.trim() || ours) inp.value = text;
  else if (text.trim() && draft.trim() !== text.trim()) inp.value = draft.replace(/\s+$/, "") + "\n\n" + text;
  for (const r of refs) if (!S.attachments.some(a => a.ref && a.path === r)) S.attachments.push({name: baseName(r), path: r, ref: true, where: whereOf.get(r), filled: true});
  for (const p of pics) S.attachments.push({...picAtt(p), filled: true});
  if (refs.length || pics.length || ours) renderAttach();
  S.filled = inp.value; resetInput(inp);
  S.suggSkip = inp.value.trim();        // put back by Undo or Rewind, not typed: no "Use $skill" chips for it
  inp.dispatchEvent(new Event("input"));
  inp.focus();
  if (!opts.back) return;
  try { inp.setSelectionRange(inp.value.length, inp.value.length); } catch (e) { /* a box that takes no caret */ }
  toast(T("chat.back_in_box"), 6000, null, "undo");
  if (lost.length) toast(T(lost.length === 1 ? "attach.undone_one" : "attach.undone", {names: nameList(lost)}), 8000, null, "undo");
  if (noPic.length) toast(T("attach.gone", {names: nameList(noPic)}), 8000);
}
const nameList = xs => xs.map(ltr).join(T("common.comma"));
// A picture of a message that is sent again (the server reads it back from the chat), as a new attachment.
const picAtt = p => ({name: p.name, mime: p.mime, data: p.data, size: Math.round((p.data || "").length * .75), image: true});
// What Undo will do, file by file, comes from the server (nothing is touched): what goes, what comes back, and what stays
// because it was changed after. If it cannot be read the dialog says that, and guesses nothing.
async function undoTurn(n) {
  let plan = null; try { plan = await post(`/api/agent/${S.cur.id}/undo_plan`, {turn: n}); } catch (e) { plan = null; }
  const turns = (S.cur.view?.turns || []).filter(x => x.n >= n), rel = p => String(p || "").replace(/\\/g, "/").replace(/^\.\//, ""), vis = p => p && !pvBuildFile(p);
  const last = p => turns.flatMap(x => x.changed || []).filter(c => rel(c.path) === rel(p)).pop()?.status;
  const name = p => { const i = p.lastIndexOf("/"); return i < 0 ? ltr(p) : T("undo.in_folder", {name: ltr(p.slice(i + 1)), folder: ltr(p.slice(0, i))}); }, line = (k, p) => T(k, {name: name(p)});
  // Without the server's plan the files themselves are still known: what this reply and the later ones changed. Nobody says yes to an unseen list.
  const lines = !plan ? turns.flatMap(x => x.changed || []).map(c => rel(c.path)).filter(vis).map(name) : [...(plan?.delete || []).filter(vis).map(p => line("undo.goes", p)), ...(plan?.restore || []).filter(vis).map(p => line(last(p) === "deleted" ? "undo.returns" : "undo.back", p)), ...(plan?.kept || []).filter(vis).map(p => line("undo.stays", p))];
  if (!await ask({title: T("undo.title"), text: T("undo.text") + " " + (!plan ? T(lines.length ? "undo.no_plan_files" : "undo.no_plan") : lines.length ? T("undo.files") : T("undo.no_files")), list: lines, ok: T("undo.ok"), cancel: T("common.cancel"), danger: true})) return;
  const t = (S.cur.view?.turns || []).find(x => x.n === n) || {};
  const ue = threadLog().find(e => e.type === "user" && (t.message_index != null && e.mi === t.message_index)) ||
    threadLog().find(e => e.type === "user" && t.event_index != null && e.i === t.event_index);
  const asked = ue?.text || "";
  try { const root = curRoot(); const r = await post(`/api/agent/${S.cur.id}/revert`, {turn: n, since: 1e9}); if (asked) fillInput(asked, {back: true, removed: r.undone?.deleted}); diffTurnGone(n); renderBranch(true); clearTimeout(S.cur.pollT); resetChat(S.cur); await poll(); panelFresh(); afterUndo(root, r.undone); announce(undoWords(r.undone)); }
  catch (e) { toast(e.message); announce("Undo did not work. " + e.message, true); }
}
// QA report (accessibility): a screen reader heard the timer tick but never that a reply finished, a warning came, or
// what Undo did. One hidden live region says those, once each; the timer itself is not announced.
function announce(msg, urgent) {
  if (!msg) return;
  const id = urgent ? "srAlert" : "srLive";
  let r = document.getElementById(id);
  if (!r) { r = document.createElement("div"); r.id = id; r.className = "sr"; r.setAttribute("aria-live", urgent ? "assertive" : "polite"); r.setAttribute("aria-atomic", "true"); document.body.appendChild(r); }
  r.textContent = ""; requestAnimationFrame(() => { r.textContent = String(msg); });
}
function undoWords(u) {
  if (u?.said) return u.said;                            // the line the chat shows: one message, not two that differ
  const n = (u?.restored || []).length + (u?.deleted || []).length, kept = (u?.kept || u?.skipped || []).length;
  return `Undone.${n ? ` ${n} file${n === 1 ? "" : "s"} went back to how ${n === 1 ? "it was" : "they were"}.` : ""}${kept ? ` ${kept} file${kept === 1 ? " was" : "s were"} left as ${kept === 1 ? "it is" : "they are"}.` : ""}`;
}
// OM-05: Undo and Rewind take the reply out of the chat (a rewind, by design), so the Changes tab showing that reply
// asked the server for it and printed "No such turn.". It now shows every change, under a note that the reply was undone.
// n: the reply undone (it and every later one are gone); null: a rewind, which names no reply number.
function diffTurnGone(n) {
  if (S.diffTurn == null || (n != null && S.diffTurn < n)) return;
  S.diffUndone = {cid: S.cur?.id, n: S.diffTurn}; S.diffTurn = null;
}
// After Undo or Rewind: a preview of a file Undo removed closes, one of a file it put back shows the restored version.
function afterUndo(root, u) {
  if (!u || typeof PVX === "undefined" || !PVX.open || PVX.root !== root || !PVX.path) return;
  if ((u.deleted || []).includes(PVX.path)) { const nm = PVX.path.split("/").pop(); closePreview(true); toast(`${nm} was removed by Undo, so its preview closed.`, 4000, null, "undo"); }
  else if ((u.restored || []).includes(PVX.path)) openPreview(root, PVX.path);
}

// "Rewind to here" / "Fork from here" under one of your messages (the server finds the message from the event number).
async function rewindFork(kind, el) {
  const cur = S.cur, ei = el && el.dataset.ei !== undefined ? +el.dataset.ei : -1;
  if (!cur || ei < 0) return;
  if (["working", "waiting"].includes(cur.view?.state)) { toast(T(kind === "rewind" ? "chat.stop_first" : "chat.fork_wait")); return; }
  try {
    if (kind === "fork") {
      const r = await post(`/api/agent/${cur.id}/fork`, {event_index: ei});
      await loadThreads(); openThread(r.id); toast(T("chat.forked"), 4000); return;
    }
    const a = await ask({title: T("chat.rewind_q"), text: T("chat.rewind_text"),
      ok: T("chat.rewind_ok"), cancel: T("common.cancel"), danger: true, check: T("chat.rewind_files")});
    if (!a) return;
    const r = await post(`/api/agent/${cur.id}/rewind`, {event_index: ei, files: a.checked, since: 1e9});
    if (r.forked) { await loadThreads(); openThread(r.forked); toast(T("chat.rewind_forked"), 5000); return; }
    if (r.text || r.note || r.images) fillInput((r.text || "") + (r.note || ""), {back: true, removed: r.undo?.deleted, images: r.images});
    if (a.checked) diffTurnGone(null);
    renderBranch(true); clearTimeout(cur.pollT); resetChat(cur); await poll(); panelFresh();
    afterUndo(cur.view?.workdir || curRoot(), r.undo);
  } catch (e) { toast(e.message); }
}

/* ================================== right panel ================================== */
const PTABS_ALL = Object.fromEntries(["session", "progress", "outputs", "diff", "files", "term", "git", "preview", "browser", "worktree"].map(k => [k, T(k === "progress" ? "shell.progress" : "panel." + k)]));
/* The sidebar and the side panel change how wide the chat is. The grid commits that in one frame, and what moved
   (the main area, the top bar buttons, the column, the composer parts) then glides from where it was by transform
   alone, so nothing jumps and nothing is laid out again while it moves (FLIP). The panel slides in over the space it
   reserved. A column that would have to shrink does not: fitPanel folds the sidebar first, so the text keeps its
   width and only its position changes. Reduced motion commits the change at once. */
let flipBusy = false;
// The reader's place in the chat across a layout change (a panel opening or closing, the sidebar folding): a reader at
// the end stays at the end; anyone else keeps the same line at the same height. Returns the function that puts it back
// after the change. Without it the text re-wrapped, the chat scrolled, and "Jump to latest" showed over the reply.
function readerAnchor() {
  const c = $("#conv"), col = $("#col");
  const cur = S.cur; if (!c || !col || !onScreen(cur)) return () => {};
  const top = c.getBoundingClientRect().top;
  const atEnd = S.pinned;                        // asked of the reader, not of the distance: a card that was just added under them made it more than any limit
  let el = null, off = 0;
  if (!atEnd) for (const k of col.children) { const r = k.getBoundingClientRect(); if (r.bottom > top + 1) { el = k; off = r.top - top; break; } }
  const was = c.scrollTop;
  const put = () => {
    if (!c.isConnected || !onScreen(cur)) return;
    if (S.pinned) { c.scrollTop = c.scrollHeight; return; }
    if (atEnd) return;
    if (el && el.isConnected) c.scrollTop += (el.getBoundingClientRect().top - c.getBoundingClientRect().top) - off;
    else c.scrollTop = was;
    const g = c.scrollHeight - c.scrollTop - c.clientHeight; $(".jumpdown")?.toggleAttribute("hidden", g < 160);
  };
  // The layout keeps settling for a moment (the column eases to its new width): hold the place until the reader scrolls.
  return () => {
    put();
    let n = 0, stop = false; const quit = () => { stop = true; };
    for (const ev of ["wheel", "touchstart", "keydown", "mousedown"]) c.addEventListener(ev, quit, {once: true, passive: true});
    const tick = () => { if (stop || ++n > 45 || !onScreen(cur)) return; put(); requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  };
}
function flipLayout(change) {
  const main = $("#main");
  if (flipBusy || !main || !main.animate) { const keep = readerAnchor(); const r = change(); keep(); return r; }
  flipBusy = true;
  try {
    // Every piece that can move, keyed by its place in the tree (the top bar is drawn again by renderTop, so ids are not enough).
    const pick = () => {
      const m = new Map(), top = $("#topbar"), bar = $(".composer-wrap");
      const walk = (e, key, depth) => { m.set(key, e); if (depth) [...e.children].forEach((c, i) => walk(c, key + "." + i, depth - 1)); };
      m.set("m", main);
      if (top) [...top.children].forEach((c, i) => walk(c, "t" + i, 3));
      if (bar) [...bar.children].forEach((c, i) => walk(c, "c" + i, 2));
      const col = $("#col"); if (col) m.set("col", col);
      return m;
    };
    const left = m => new Map([...m].map(([k, e]) => [k, e.getBoundingClientRect().left]));
    const clear = m => { for (const e of m.values()) for (const a of e.getAnimations()) if (a.id === "flip") a.cancel(); };
    const was = pick(), wasLeft = left(was);
    clear(was);
    const keep = readerAnchor();
    change();
    keep();
    if (lessMotion()) return;
    const now = pick(), nowLeft = left(now);
    clear(now);
    const moved = new Map([...now].filter(([k]) => wasLeft.has(k)).map(([k]) => [k, nowLeft.get(k) - wasLeft.get(k)]));
    const near = e => { for (let p = e.parentElement; p && p !== main.parentElement; p = p.parentElement) for (const [k, n] of now) if (n === p && moved.has(k)) return k; return null; };
    const cs = getComputedStyle(document.documentElement);
    const duration = parseFloat(cs.getPropertyValue("--t-side")) || 200, easing = cs.getPropertyValue("--ease").trim() || "ease-out";
    for (const [k, e] of now) {
      if (!moved.has(k)) continue;
      const up = near(e), from = -(moved.get(k) - (up ? moved.get(up) : 0));
      if (Math.abs(from) < 0.5) continue;
      { const tf = getComputedStyle(e).transform; if (tf && tf !== "none") continue; }   // an element placed with its own transform (Jump to latest, translateX(-50%)) rides its parent instead
      e.animate({transform: [`translateX(${from}px)`, "none"]}, {duration, easing}).id = "flip";
    }
  } finally { flipBusy = false; }
}
// auto: meshpool opens it, not the person: it does not take the keyboard.
function togglePanel(name, force, auto) {
  const from = document.activeElement, inTabs = !!from?.closest?.("#ptabs"), was = S.panel;
  // The preview and the side panel take the same place (app.css .app.pvopen>.panel hides the panel). Asking for the panel
  // while a file is open closes the file's preview: the first click used to mark the button and show nothing, because the
  // panel was open in the state but hidden under the preview. (A file with unsaved edits asks first, as it does on Close.)
  if (typeof PVX !== "undefined" && PVX.open && !(S.panel === name && force === false)) { force = true; closePreview(true); }
  if (!panelSet().includes(name)) name = panelSet()[0];
  if (S.panel === name && !force && curMode() === "cowork") store("cw_panel_closed", true);
  if (force) store("cw_panel_closed", false);
  S.panel = (S.panel === name && !force) ? null : name; store("panel", S.panel);
  if (!S.panel) S.panelWas = null;      // closed by the person: the next chat does not bring it back
  else { S.panelOver = !auto || !!(was && S.panelOver); if (!auto && from && from !== document.body && !from.closest("#panel")) S.panelFrom = from; }
  flipLayout(() => { renderPanel(); renderTop(); });
  if (S.panel && !was && !auto) panelHides();
  if (inTabs && S.panel) $(`#ptabs [data-t="${S.panel}"]`)?.focus({preventScroll: true});      // the row of tabs was drawn again
  syncOver(!S.panel);
  if (!S.panel && was === "browser" && BRW.src === "signin") endSignIn();
}
/* ---------- pane widths: the sidebar, the side panel and the preview, each resized by a handle on its edge ----------
   paneSizes works out the widths and paneLayout puts them on the page. The drag, the arrow keys, a window resize and a
   panel opening all go through these two, so a drag never draws a layout that the next redraw undoes.
   Bounds: the sidebar 200 to 480 px, the right pane (Progress and the other panel tabs, or the preview) 320 px to 60% of
   the window, and the chat never under 420 px: the right pane gives way first, then the sidebar. A width a person chose
   is kept per pane (mp_sw, mp_pw, mp_pvw) and clamped again to the window on every layout. A smaller window does not
   change the stored number, so the width comes back when the window grows again. Whether the sidebar folds for a panel
   (fitPanel) does not depend on these widths, so a drag never folds or unfolds it. At 980 px and under the right pane is
   an overlay, and at 760 px and under the sidebar is one: they have no handle there. */
const PANE_CHAT_MIN = 420, PANE_SIDE = [200, 480], PANE_RIGHT_MIN = 320, PANE_SIDE_DEFAULT = 288;
const PANE = {drag: null};     // {key, w}: the width under the pointer while a drag runs; every layout uses it until the drop
const PANE_LABEL = {get sw() { return T("shell.resize_side"); }, get pw() { return T("shell.resize_panel"); }, get pvw() { return T("shell.resize_preview"); }};
function paneRightKey() { return typeof PVX !== "undefined" && PVX.open ? "pvw" : (S.panel ? "pw" : null); }
// The widths before anyone drags (the 0.0.20 rule: what the window leaves after the sidebar and a 688px chat). s0 is the
// sidebar as that rule sees it, 288 or 0, never a dragged width: dragging the sidebar does not move the right pane.
function paneDefault(key, vw, s0) {
  if (key === "sw") return PANE_SIDE_DEFAULT;
  if (key === "pvw") return Math.min(Math.min(920, Math.max(480, vw * 0.46)), Math.max(vw - s0 - chatBeside(vw, true), 384));
  return vw < 1440 ? Math.min(460, Math.max(336, vw - s0 - CHAT_ROOM_MIN)) : 460;
}
function paneWant(key, vw, s0) {
  if (PANE.drag && PANE.drag.key === key) return PANE.drag.w;
  const v = Number(store(key)); return v > 0 ? v : paneDefault(key, vw, s0);
}
function paneSizes() {
  const a = $("#app"), vw = innerWidth;
  const side = vw > 760 && !!a && !a.classList.contains("noside") && !a.classList.contains("autoside");
  const k = paneRightKey(), key = k && vw > 980 ? k : null;
  const sideWant = Math.max(PANE_SIDE[0], Math.min(PANE_SIDE[1], paneWant("sw", vw, 0)));
  let s = side ? sideWant : 0, p = 0;
  if (key) p = Math.max(PANE_RIGHT_MIN, Math.min(paneWant(key, vw, side ? PANE_SIDE_DEFAULT : 0), vw * 0.6, vw - s - PANE_CHAT_MIN));
  if (side) s = Math.max(PANE_SIDE[0], Math.min(s, vw - p - PANE_CHAT_MIN));
  s = Math.round(s); p = Math.round(p);
  return {vw, side, key, s, p, sideWant: Math.round(sideWant),
    sMax: Math.round(Math.max(PANE_SIDE[0], Math.min(PANE_SIDE[1], vw - p - PANE_CHAT_MIN))),
    pMax: Math.round(Math.max(PANE_RIGHT_MIN, Math.min(vw * 0.6, vw - s - PANE_CHAT_MIN)))};
}
function paneLayout() {
  const a = $("#app"); if (!a) return;
  const z = paneSizes(), st = a.style;
  // --sw-user: the sidebar's width (shell.css .app --sw, .side-in); while it is folded, the width it slides in at.
  st.setProperty("--sw-user", (z.side ? z.s : z.sideWant) + "px");
  if (z.key) st.setProperty("--rw", z.p + "px"); else st.removeProperty("--rw");     // app.css .panel, .pvp
  { const pw = Number(store("pw")); if (pw > 0) st.setProperty("--pw", pw + "px"); else st.removeProperty("--pw"); }   // the overlay panel under 981px
  const hs = $("#rzSide"), hr = $("#rzRight");
  if (hs) {
    hs.hidden = !z.side; hs.style.left = (z.s - 1) + "px";      // from the sidebar's 1px border into the chat: clear of the sidebar list's scrollbar
    hs.setAttribute("aria-valuenow", z.s); hs.setAttribute("aria-valuemin", PANE_SIDE[0]); hs.setAttribute("aria-valuemax", z.sMax);
  }
  if (hr) {
    hr.hidden = !z.key; hr.style.left = (z.vw - z.p) + "px";     // from the pane's border inward: clear of the chat's scrollbar
    if (z.key) {
      hr.setAttribute("aria-label", PANE_LABEL[z.key]); hr.setAttribute("aria-controls", z.key === "pvw" ? "pvp" : "panel");
      hr.setAttribute("aria-valuenow", z.p); hr.setAttribute("aria-valuemin", PANE_RIGHT_MIN); hr.setAttribute("aria-valuemax", z.pMax);
    }
  }
}
// The reading position: the deepest block at the top of the chat (a paragraph, a list item) and how far into it the top of
// the view is. When a width change wraps the text again, the same line stays at the top, during a drag and while the
// window is resized (the browser's own scroll anchoring keeps a whole message in place, not the line inside it).
function paneAnchor() {
  const c = $("#conv"), col = $("#col");
  if (!c || !col || !c.isConnected || c.scrollHeight <= c.clientHeight + 1) return () => {};
  if (c.scrollHeight - c.scrollTop - c.clientHeight < 2) return () => { c.scrollTop = c.scrollHeight; };    // at the end: stay there
  const top = c.getBoundingClientRect().top;
  let el = null;
  for (let kids = col.children, depth = 0; kids.length && depth < 8; depth++) {
    let hit = null;
    for (const k of kids) { const r = k.getBoundingClientRect(); if (r.height && r.bottom > top && !/^inline/.test(getComputedStyle(k).display)) { hit = k; break; } if (r.top > top) break; }
    if (!hit) break;
    el = hit; kids = hit.children;
  }
  if (!el) return () => {};
  const r = el.getBoundingClientRect(), frac = r.height ? (top - r.top) / r.height : 0;
  return () => { if (!el.isConnected) return; const b = el.getBoundingClientRect(); const d = b.top + frac * b.height - c.getBoundingClientRect().top; if (Math.abs(d) >= 0.5) c.scrollTop += d; };
}
function paneSet(key, w) {      // keep a width, clamped to the window as it is now, so the stored number is one that was on screen
  PANE.drag = {key, w}; const z = paneSizes(); PANE.drag = null;
  const keep = paneAnchor(); store(key, key === "sw" ? z.s : z.p); paneLayout(); keep();
}
function paneReset(key) { const keep = paneAnchor(); try { localStorage.removeItem("mp_" + key); } catch (e) { /* storage is off: the default shows anyway */ } paneLayout(); keep(); }
function paneHandle(id, isSide) {
  const h = document.createElement("div");
  Object.assign(h, {id, className: "pane-rz", tabIndex: 0, hidden: true});
  h.setAttribute("role", "separator"); h.setAttribute("aria-orientation", "vertical");
  h.setAttribute("aria-label", isSide ? PANE_LABEL.sw : PANE_LABEL.pw); h.setAttribute("aria-controls", isSide ? "side" : "panel");
  h.title = T("shell.drag_width");
  const keyOf = () => isSide ? "sw" : paneRightKey();
  const widthOf = z => isSide ? z.s : z.p;
  h.addEventListener("pointerdown", e => {
    const key = keyOf(); if (e.button !== 0 || !key || PANE.drag) return;
    e.preventDefault();          // no text selection, and the focus stays where it was (the message box keeps it)
    const x0 = e.clientX, w0 = widthOf(paneSizes()), app = $("#app"), keep = paneAnchor();
    let x = x0, raf = 0, done = false;
    try { h.setPointerCapture(e.pointerId); } catch (err) { /* the pointer is already gone */ }
    PANE.drag = {key, w: w0}; app.classList.add("pane-drag"); h.classList.add("on");
    const frame = () => { raf = 0; if (PANE.drag) { PANE.drag.w = w0 + (isSide ? x - x0 : x0 - x); paneLayout(); keep(); } };
    const move = ev => { x = ev.clientX; if (!raf) raf = requestAnimationFrame(frame); };
    const end = () => {
      if (done) return; done = true;
      if (raf) cancelAnimationFrame(raf);
      frame();                                                  // the last position, drawn now
      const w = widthOf(paneSizes()); PANE.drag = null; store(key, w); paneLayout();
      app.classList.remove("pane-drag"); h.classList.remove("on");
      h.removeEventListener("pointermove", move); h.removeEventListener("pointerup", end); h.removeEventListener("pointercancel", end); h.removeEventListener("lostpointercapture", end);
      try { h.releasePointerCapture(e.pointerId); } catch (err) { /* released already */ }
    };
    h.addEventListener("pointermove", move); h.addEventListener("pointerup", end); h.addEventListener("pointercancel", end); h.addEventListener("lostpointercapture", end);
  });
  h.addEventListener("dblclick", e => { const key = keyOf(); if (key) { e.preventDefault(); paneReset(key); } });
  h.addEventListener("keydown", e => {
    const key = keyOf(); if (!key || e.altKey || e.ctrlKey || e.metaKey) return;
    const step = e.shiftKey ? 64 : 16, w = widthOf(paneSizes()), grow = isSide ? 1 : -1;    // the handle moves the way the arrow points
    let to = null;
    if (e.key === "ArrowLeft") to = w - step * grow;
    else if (e.key === "ArrowRight") to = w + step * grow;
    else if (e.key === "Home") to = 0;            // the narrowest
    else if (e.key === "End") to = 1e5;           // the widest the window allows
    else if (e.key === "Enter") { e.preventDefault(); paneReset(key); return; }
    if (to === null) return;
    e.preventDefault(); paneSet(key, to);
  });
  // M42: the resize handles sit outside every landmark (axe "region"); one labelled, size-less region holds them. The wrapper
  // is not positioned, so the handles keep placing themselves against #app.
  let wrap = $("#rzWrap");
  if (!wrap) { wrap = document.createElement("div"); wrap.id = "rzWrap"; wrap.setAttribute("role", "region"); wrap.setAttribute("aria-label", T("a11y.resize_region")); $("#app").appendChild(wrap); }
  wrap.appendChild(h);
  return h;
}
function setupPanes() {
  paneHandle("rzSide", true); paneHandle("rzRight", false);
  paneLayout();
  // Every frame of a window resize, not only after it settles (fitPanel). By then the page has its new size, so the reading
  // position is the one taken at the last scroll (PANE.read), kept up to date while the person reads.
  const conv = $("#conv"); let rt = 0;
  if (conv) conv.addEventListener("scroll", () => { if (!rt) rt = requestAnimationFrame(() => { rt = 0; PANE.read = paneAnchor(); }); }, {passive: true});
  window.addEventListener("resize", () => { paneLayout(); if (PANE.read) PANE.read(); });
}
// The room the chat would have with the sidebar kept and the side panel (or the preview) open: the sidebar folds only
// when that drops under about 640px, not at a fixed window width (priya018). The panel widths are the default ones
// (paneDefault), worked out for the sidebar being open so the answer does not flip when it folds.
// Beside a file in a window of 1360px or more the file gets about half of it, as in the drawing the owner approved
// (24 December 2026). In a smaller one the sidebar folds instead: the file has as much room and no line of the chat wraps again.
const chatBeside = (vw, file) => file && vw >= 1360 ? 520 : CHAT_ROOM_MIN;
const CHAT_ROOM_MIN = 688;      // the 656px text column and its 16px gutters: opening a panel never wraps the text again
function chatRoomWithSide() {
  const vw = innerWidth, side = 288, pv = typeof PVX !== "undefined" && PVX.open;
  let w = 0;
  if (vw > 980) {
    // paneDefault: what the window leaves after the sidebar and the chat (chatBeside). Progress takes 336px at
    // the least and the preview 384px; the sidebar folds only when the chat would be narrower than that even then.
    // The default widths, never the dragged ones (paneDefault): a drag does not fold or unfold the sidebar.
    w = paneDefault(pv ? "pvw" : "pw", vw, side);
  }
  return vw - side - w;
}
function fitPanel() {
  // The sidebar folds while the panel or the preview is open wherever the chat column would otherwise get narrower than
  // it is (656px): the text keeps its width and the column only moves, which is also what keeps the open and close smooth.
  const pv = typeof PVX !== "undefined" && PVX.open;
  const want = (!!S.panel || pv) && innerWidth > 760 && !S.keepSide && chatRoomWithSide() < chatBeside(innerWidth, pv);
  if ($("#app").classList.contains("autoside") !== want) { $("#app").classList.toggle("autoside", want); renderTop(); }
  paneLayout();
}
// Each drawing of the side panel gets a number. A tab that loads its data (Git and CI, Changes) checks it after the
// wait: when another tab or chat was drawn meanwhile, its late answer is dropped instead of drawn over that tab.
const panelGen = body => (body._gen || 0);
const panelStale = (body, gen) => !body.isConnected || panelGen(body) !== gen;
// The open panel lists files: drawn again when a turn ends and after Undo. It keeps its length until the new list is there, so the reader's place is
// never lost and never put back: no jump for one who does nothing, and one who goes on scrolling is not thrown back. A list with a scroll of its own
// (Files, Changes) is made anew: its place is given to it once, when it has its height, unless the person has moved by then.
function panelFresh() {
  if (!["session", "progress", "outputs", "diff", "files"].includes(S.panel) || S.cur?.stage) return;
  clearTimeout(S.pfT); S.pfT = setTimeout(panelAgain, 120);
}
function panelAgain() {
  const b = $("#pbody"); if (!b) return;
  if (b._of !== S.panel + S.cur?.id) return renderPanel();                            // another chat or tab: from its top
  if (S.panel === "session" && $(".spw", b) && S.spTick) return S.spTick(false);      // it draws only what changed, in place
  const name = e => e.id ? "#" + CSS.escape(e.id) : e.tagName.toLowerCase() + [...e.classList].map(c => "." + CSS.escape(c)).join("");
  let own = $$("*", b).filter(e => e.scrollTop).map(e => [name(e), e.scrollTop]);
  if (!b.scrollTop && !own.length) return renderPanel();
  for (const ev of ["wheel", "touchstart", "keydown", "mousedown"]) b.addEventListener(ev, () => { own = []; }, {once: true, passive: true});
  let held = b.scrollTop + b.clientHeight; b.style.setProperty("--held", held + "px");
  const t0 = Date.now(), fit = () => {
    if (!b.isConnected) return;
    const need = Date.now() - t0 > 3000 ? 0 : Math.max(0, Math.ceil(b.scrollTop + b.clientHeight - (b.scrollHeight - held)));
    if (need < held) { held = need; held ? b.style.setProperty("--held", held + "px") : b.style.removeProperty("--held"); }
    own = need || Date.now() - t0 < 3000 ? own.filter(([k, top]) => { const e = $(k, b); if (!e || e.scrollHeight - e.clientHeight < top) return true; e.scrollTop = top; return false; }) : [];
    if (held || own.length) requestAnimationFrame(fit);
  };
  renderPanel(); fit();
}
function renderPanel() {
  const p = $("#panel");
  clearTimeout(S.spT);
  { const pb = $("#pbody"); if (pb) pb._gen = panelGen(pb) + 1; }
  if (S.panel && !panelSet().includes(S.panel)) { S.panel = chatMode() && panelSet().includes("progress") ? "progress" : panelSet()[0]; store("panel", S.panel); }
  flipLayout(() => { fitPanel(); p.hidden = !S.panel; });
  if (S.panel !== "browser") brwStop();
  if (!S.panel) return;
  $("#ptabs").innerHTML = `<button class="pnav" id="pnavl" aria-label="Show tabs to the left" hidden>${ICON.chevR}</button><div class="pstrip" role="tablist" aria-label="Side panel tabs">` + panelSet().map(k => [k, PTABS_ALL[k]]).map(([k, lb]) => `<button role="tab" aria-selected="${S.panel === k}" data-t="${k}">${lb}</button>`).join("") + `</div><button class="pnav" id="pnavr" aria-label="Show more tabs" hidden>${ICON.chevR}</button><span class="sp"></span><button class="iconbtn" id="pclose" aria-label="${T('panel.close')}">${ICON.x}</button>`;
  $$("#ptabs [data-t]").forEach(b => b.onclick = () => togglePanel(b.dataset.t, true));
  $("#pclose").onclick = () => togglePanel(S.panel);
  { const st = $("#ptabs .pstrip"), on = $('[aria-selected="true"]', st);   // one row that scrolls: the open tab is brought into view, the wheel scrolls it sideways
    const bring = () => { if (on && st.scrollWidth > st.clientWidth) st.scrollLeft += on.getBoundingClientRect().left - st.getBoundingClientRect().left - (st.clientWidth - on.offsetWidth) / 2; };
    bring();
    const nl = $("#pnavl"), nr = $("#pnavr");      // an arrow at each end where tabs are out of sight, so none is hidden without a sign
    const fade = () => { const l = st.scrollLeft > 1, r = st.scrollLeft + st.clientWidth < st.scrollWidth - 1; st.classList.toggle("fl", l); st.classList.toggle("fr", r); nl.hidden = !l; nr.hidden = !r; };
    nl.onclick = () => st.scrollBy({left: -Math.max(80, st.clientWidth * 0.7), behavior: "smooth"}); nr.onclick = () => st.scrollBy({left: Math.max(80, st.clientWidth * 0.7), behavior: "smooth"});
    fade(); bring(); fade();      // the arrows take room from the row: the open tab is brought into view once more with them in place
    st.addEventListener("scroll", fade, {passive: true});
    st.addEventListener("wheel", e => { if (e.deltaY && !e.deltaX && st.scrollWidth > st.clientWidth) { st.scrollLeft += e.deltaY; e.preventDefault(); } }, {passive: false}); }
  const body = $("#pbody"); body.innerHTML = ""; body._of = S.panel + S.cur?.id;
  if (!S.cur && S.panel !== "session" && S.panel !== "browser") { body.innerHTML = `<div class="pnote">Start a chat and what it makes, changes or runs shows up here.</div>`; return; }
  ({session: panelSession, progress: panelProgress, outputs: panelOutputs, diff: panelDiff, files: panelFiles, term: panelTerm, git: panelGit,
    preview: panelPreview, browser: panelBrowser, worktree: panelWorktree})[S.panel](body);
}

/* ---------- Cowork: progress, files made, context ---------- */
function threadLog() { return S.cur?.log || []; }
function progressSteps() {
  const log = threadLog();
  // The turn starts at the last message that started one: a message added while it works (steer) does not, so the
  // steps before it stay in the list.
  let lastUser = -1; for (let i = log.length - 1; i >= 0; i--) if (log[i].type === "user" && !log[i].steer) { lastUser = i; break; }
  const turn = log.slice(Math.max(0, lastUser));
  const plan = [...turn].reverse().find(e => e.type === "plan");
  if (plan && (plan.entries || []).length) return {kind: "plan", items: plan.entries.map((e, i) => ({key: "p" + i, text: e.content, status: e.status}))};
  const tools = {}, latest = {}, seq = {};
  let turnIds = [];
  // A step is told apart by its id AND its order: some agents number every round of calls from 1 again, and one row
  // then replaced the one before it (the panel showed only the latest step of the turn).
  const keyOf = id => latest[id], one = id => tools[latest[id]];
  for (const e of turn) {
    if (e.type === "tool_start") { const id = e.id, n = seq[id] = (seq[id] || 0) + 1, k = n > 1 ? id + "#" + n : id; latest[id] = k;
      const nm = e.mcp ? String(e.name || "").split("__").slice(2).join("__") : e.name; const pl = chatMode() && e.plain ? e.plain : null; const sm = pl ? "" : stepSummary(nm, e); tools[k] = {name: nm, sm, pl, text: pl ? pl.run : `${TOOL_RUN[nm] || e.label || plainTool(nm, e.mcp, "run")}${sm ? " " + sm : ""}`, status: "in_progress", mcp: !!e.mcp}; }
    const t = e.type === "tool_end" ? one(e.id) : null;
    if (t && t.pl) t.text = e.ok ? t.pl.done : t.pl.base;
    else if (t && e.ok) t.text = `${TOOL_DONE[t.name] || TOOL_LABEL[t.name] || plainTool(t.name, t.mcp, "done")}${t.sm ? " " + t.sm : ""}`;
    if (t) t.status = t.status === "stopped" ? "stopped" : e.ok ? "completed" : /^Not finished: the turn ended/.test(String(e.output || "")) ? "stopped" : "failed";
    if (e.type === "steps_retried") for (const id of e.ids || []) { const r = one(id); if (r && r.status === "failed") r.status = "completed"; }
    if (e.type === "user" && !e.steer) turnIds = [];
    if (e.type === "tool_start") turnIds.push(keyOf(e.id));
    if (e.type === "interrupted") for (const k of turnIds) { const t2 = tools[k]; if (t2 && (t2.status === "in_progress" || t2.status === "failed")) { t2.status = "stopped"; t2.text = t2.pl ? `${t2.pl.base} (stopped)` : `${TOOL_LABEL[t2.name] || t2.name}${t2.sm ? " " + t2.sm : ""} (stopped)`; } }
    if (e.type === "turn_end") for (const t3 of Object.values(tools)) if (t3.status === "in_progress") t3.status = "completed";
  }
  let items = Object.entries(tools).map(([id, t]) => Object.assign({key: "t" + id}, t));
  items.forEach((t, i) => { if (t.status === "failed" && items.slice(i + 1).some(u => u.name === t.name && u.sm === t.sm && u.status === "completed")) t.status = "completed"; });   // tried again and it worked
  // The same step four times is one row: "Read rooms-summary.xlsx (4 times)".
  const rank = {in_progress: 3, failed: 2, stopped: 1}, byText = new Map(), merged = [];
  for (const it of items) {
    const m = byText.get(it.text);
    if (!m) { byText.set(it.text, it); it.n = 1; merged.push(it); continue; }
    m.n++; if ((rank[it.status] || 0) > (rank[m.status] || 0)) m.status = it.status;
  }
  for (const it of merged) if (it.n > 1) it.text = `${it.text} (${it.n} times)`;
  return {kind: "steps", items: merged};
}
const relPath = p => { const n = String(p).replace(/\\/g, "/"), r = String(curRoot()).replace(/\\/g, "/").replace(/\/$/, ""); return n.startsWith(r + "/") ? n.slice(r.length + 1) : n; };
function outputFiles() {
  const seen = new Map(), last = new Map(), rel = relPath;   // last: what the newest reply that touched a file did to it
  for (const t of S.cur?.view?.turns || []) for (const c of t.changed || []) { last.set(rel(c.path), c.status); if (c.status !== "deleted") seen.set(rel(c.path), {path: rel(c.path), turn: t.n}); }
  // the files the server found on disk (its "files" event): no sentence of a tool is read for a name ("nothing to store in X.xlsx" had a card)
  for (const e of threadLog()) if (e.type === "files") for (const f of e.files || []) if (f.inside && f.new !== false) seen.set(rel(f.path), {path: rel(f.path)});
  return [...seen.values()].filter(o => !pvBuildFile(o.path) && !pvScratch(S.cur, o.path) && !S.cur?.gone?.has(o.path) && last.get(o.path) !== "deleted");   // the user's files, not an engine's build files or one since deleted or renamed
}
function fileIcon(p) { return ICON.files; }
// The chat's folder as people know it: a chat with its own folder is named after the chat, not its id ("dab817694f87").
function rootLabel() { const v = S.cur?.view; return v && v.scratch ? T("panel.own_folder", {chat: clip(v.title || T("panel.this_chat"), 36)}) : projName(curRoot()); }
// The Progress tab is built once and then patched by key, so a step finishing changes one row, not the whole panel.
function reconcile(parent, items, keyOf, make, update) {
  const have = new Map([...parent.children].map(el => [el.dataset.k, el]));
  let ref = parent.firstElementChild;
  for (const it of items) {
    const k = keyOf(it); let el = have.get(k);
    if (el) { have.delete(k); update(el, it); if (el === ref) ref = ref.nextElementSibling; else parent.insertBefore(el, ref); }
    else { el = make(it); el.dataset.k = k; parent.insertBefore(el, ref); }
  }
  for (const el of have.values()) el.remove();
}
const setTxt = (el, t) => { if (el && el.textContent !== t) el.textContent = t; };
const setCls = (el, c) => { if (el && el.className !== c) el.className = c; };
function progressSoon() { updateStep(); if (S.panel !== "progress" || S.pgT) return; S.pgT = setTimeout(() => { S.pgT = null; if (S.panel === "progress") progressUpdate(); }, 250); }
function progressUpdate() {
  const body = $("#pbody .cw"); if (!body || !S.cur) return;
  const v = S.cur.view || {}; const pr = progressSteps(); const outs = outputFiles();
  const busy = ["working", "waiting", "starting"].includes(v.state);
  if (!busy && !threadLog().slice(-12).some(e => e.type === "interrupted")) for (const it of pr.items) if (it.status === "pending" || it.status === "in_progress") it.status = "completed";   // the turn is over: no step stays unticked
  const icon = st => st === "completed" ? `<span class="pi ok">${ICON.check2}</span>` : st === "failed" ? `<span class="pi bad">${ICON.x}</span>` : st === "in_progress" ? `<span class="pi run"><span class="dot run"></span></span>` : `<span class="pi">${ICON.ring}</span>`;
  const hd = $("#pgState", body);
  const stateHTML = busy ? `<span class="cwbusy">${v.state === "waiting" ? T("panel.waiting") : T("panel.working")}</span>` : v.state === "idle" && pr.items.length ? (threadLog().slice(-12).some(e => e.type === "interrupted") ? `<span class="cwstop">${T("panel.stopped")}</span>` : `<span class="cwdone">${T("panel.done")}</span>`) : "";
  if (hd._h !== stateHTML) { hd._h = stateHTML; hd.innerHTML = stateHTML; }
  const box = $("#pgSteps", body); let ol = $("ol", box);
  if (box.classList.contains("live") !== busy) box.classList.toggle("live", busy);
  if (!pr.items.length) { ol?.remove(); setHTML(box, `<div class="pnote" style="padding:4px 0">${T(busy ? "panel.starting" : "panel.no_steps")}</div>`); }
  else {
    if (!ol) { box.innerHTML = ""; box._h = null; ol = document.createElement("ol"); ol.className = "stepl"; box.appendChild(ol); }
    reconcile(ol, pr.items, it => it.key, it => { const li = document.createElement("li"); li.className = it.status; li.innerHTML = `${icon(it.status)}<span class="stx"></span>`; $(".stx", li).textContent = it.text; li.dataset.st = it.status; return li; },
      (li, it) => { if (li.dataset.st !== it.status) { li.dataset.st = it.status; li.className = it.status; $(".pi", li).outerHTML = icon(it.status); } setTxt($(".stx", li), it.text); });   // .stx: a running icon has its own inner span
  }
  const fbox = $("#pgFiles", body); let ul = $("ul", fbox);
  if (!outs.length) { ul?.remove(); setHTML(fbox, `<div class="pnote" style="padding:4px 0">${T("panel.no_files")}</div>`); }
  else {
    if (!ul) { fbox.innerHTML = ""; fbox._h = null; ul = document.createElement("ul"); ul.className = "outs"; fbox.appendChild(ul); }
    reconcile(ul, outs, o => o.path, o => { const li = document.createElement("li"); li.innerHTML = `<button data-open="${esc(o.path)}" title="Open ${esc(o.path)}"><span class="fi">${fileIcon(o.path)}</span><span class="fp">${esc(o.path.split("/").pop())}${o.path.includes("/") ? `<small>${esc(o.path)}</small>` : ""}</span></button>`; $("button", li).onclick = () => openPreview(curRoot(), o.path); return li; }, () => {});
  }
  setTxt($("#pgHarness", body), lowBrand(v.harness?.name || "")); setTxt($("#pgModel", body), modelName(v.model || ""));
}
function panelProgress(body) {
  if (!S.cur) { body.innerHTML = `<div class="pnote">Start a task and its progress shows here: the plan, each step as it finishes, the files it makes and what it can reach.</div>`; return; }
  const v = S.cur.view || {}, chat = chatMode();
  const users = threadLog().filter(e => e.type === "user");
  const skills = [...new Set(users.flatMap(u => (String(u.text).match(/\$[\w-]+/g) || [])))].filter(x => S.skills.some(k => "$" + k.name === x));
  body.innerHTML = `<div class="cw">
    <section><h4>${T("shell.progress")} <span id="pgState"></span></h4><div id="pgSteps"></div></section>
    <section><h4>${chat ? T("panel.files_outputs") : "Files made"}</h4><div id="pgFiles"></div></section>
    <section><h4>${chat ? T("panel.where") : "Context"}</h4><ul class="ctxl">
      <li>${ICON.dir}<span><b>${esc(rootLabel())}</b><small title="${esc(curRoot())}">${esc(shortPath(curRoot()))}</small></span><button class="linkbtn" id="cwOpen">${T("panel.browse")}</button></li>
      ${chat ? "" : `<li>${ICON.cpu}<span><b id="pgHarness"></b><small id="pgModel"></small></span></li>
      <li>${ICON.plug}<span><b>Connectors</b><small id="cwConn">Loading...</small></span><button class="linkbtn" id="cwConnMgr">Manage</button></li>`}
      ${skills.length ? `<li>${ICON.skill}<span><b>Skills</b><small>${esc(skills.join(", "))}</small></span></li>` : ""}
    </ul></section>
    <section id="pgBg" hidden><h4>${T("panel.background")}</h4><div></div></section></div>`;
  progressUpdate(); if (chat) progressBg(S.cur.id);
  $("#cwOpen").onclick = () => openFolderInApp(curRoot(), "");
  if ($("#cwConnMgr")) $("#cwConnMgr").onclick = () => openSettings("connectors");
  if (!chat) (S.connCache ? Promise.resolve(S.connCache) : api("/api/connectors").then(r => (S.connCache = r.connectors))).then(cs => {
    const on = cs.filter(c => c.connected && c.enabled).map(c => c.name); const el = $("#cwConn"); if (el) el.textContent = on.length ? on.join(", ") : "None connected";
  }).catch(() => {});
}
// What still runs in the background, with a way to stop it: asked every 5 s while something runs or the agent works, every 15 s
// while the chat is idle, not at all while the tab is hidden (coming back asks at once), and shown only when there is something.
async function progressBg(sid) {
  const box = $("#pgBg"); if (!box || S.panel !== "progress" || S.cur?.id !== sid) return;
  clearTimeout(S.pgBgT); if (document.hidden) return;
  let running = [];
  try {
    running = (await api(`/api/session/${sid}/panel?only=background`)).background.running; if (!box.isConnected) return;
    box.hidden = !running.length;
    if (setHTML($("div", box), bgRows(running))) bgStops(box, sid, () => progressBg(sid));
  } catch (e) { /* the list just stays as it was */ }
  clearTimeout(S.pgBgT); S.pgBgT = setTimeout(() => progressBg(sid), running.length || S.cur?.busy ? 5000 : 15000);
}
const bgStops = (box, sid, then) => $$("[data-stop]", box).forEach(b => b.onclick = async () => { const [kind, ...id] = b.dataset.stop.split(":"); try { await post(`/api/session/${sid}/bg/stop`, {kind, id: id.join(":")}); toast("Stopped"); then(); } catch (e) { toast(e.message); } });
const bgRows = list => list.length ? `<ul class="spl">${list.map(t => `<li><span class="cidot run"></span><span class="cn" title="${esc(t.title)}">${esc(t.title)}</span><span class="cs">${esc({subagent: "Sub-agent", terminal: "Command", scheduled: "Scheduled"}[t.kind])} · ${spDur(t.elapsed)}</span><button class="linkbtn" data-stop="${esc(t.kind)}:${esc(t.id)}">Stop</button></li>`).join("")}</ul>` : "";
function panelOutputs(body) {
  const outs = S.cur ? outputFiles() : [];
  const own = !!S.cur?.view?.scratch;
  body.innerHTML = `<div class="pbar"><span class="chip" title="${esc(curRoot())}">${ICON.dir}<bdi class="bdcut">${esc(rootLabel())}</bdi></span><span style="flex:1"></span>${outs.length > 1 ? `<button class="btn" id="oAll" data-bd="{}"><span>${T("bundle.download_all")}</span></button>` : ""}<button class="btn" id="oOpen" aria-label="Show every file in the folder">${T("panel.browse")}</button></div>
    ${outs.length ? `<ul class="outs" style="padding:12px">${outs.map(o => `<li><button data-open="${esc(o.path)}"><span class="fi">${fileIcon(o.path)}</span><span class="fp">${esc(o.path.split("/").pop())}${o.path.includes("/") ? `<small>${esc(o.path)}</small>` : ""}</span></button></li>`).join("")}</ul>` : `<div class="pnote">Files this chat makes or changes show here. Click one to preview it.</div>`}
    ${own ? "" : `<div style="border-top:1px solid var(--line-2);flex:1;min-height:160px;display:flex;flex-direction:column"><div class="pnote" style="padding:8px 12px 0">All files in the folder</div><div style="flex:1;overflow:auto" id="tree"></div></div>`}</div>`;
  // the folder in the in-app file list (the viewer pane): the list below was already on screen, so scrolling to it did nothing
  $("#oOpen").onclick = () => { if (curRoot()) edFolderPane(curRoot(), ""); };
  $$("[data-open]", body).forEach(b => b.onclick = () => openPreview(curRoot(), b.dataset.open));
  if (!own) fsTree($("#tree"), curRoot(), {open: S.fsOpen?.root === curRoot() ? S.fsOpen.path : ""});      // a chat's own folder holds what is listed above
  S.fsOpen = null;
}
async function panelDiff(body) {
  if (!S.cur) { body.innerHTML = `<div class="pnote">This chat hasn't changed any files yet. Each reply's changes show here, and you can undo them.</div>`; return; }
  const turns = S.cur.view?.turns || [];
  const sel = S.diffTurn ?? "";
  const gone = S.diffUndone && S.diffUndone.cid === S.cur.id && !sel ? `<div class="pnote" id="dgone">This turn was undone, so it has no changes to show. Below: every change still in this chat.</div>` : "";
  body.innerHTML = `<div class="pbar"><select id="dturn" aria-label="Which changes"><option value="">All changes</option>${turns.slice().reverse().map(t => `<option value="${t.n}" ${+sel === t.n ? "selected" : ""}>Reply ${t.n}${t.title ? ": " + esc(clip(t.title, 50)) : ""}</option>`).join("")}</select>
    <button class="btn" id="dref" title="Refresh">${ICON.refresh}</button><button class="btn" id="dsplit" aria-pressed="${store("diffSplit") === "1"}" title="Show old and new next to each other">${store("diffSplit") === "1" ? "Unified" : "Side by side"}</button>${sel && (turns.find(t => t.n === +sel)?.changed || []).length ? `<button class="btn danger" id="dundo">${ICON.undo} Undo</button>` : ""}</div>${gone}<div id="dbody" class="pbody"><div class="pnote">Loading...</div></div>`;
  const dt = $("#dturn"), dtTitle = () => { dt.title = dt.options[dt.selectedIndex]?.text || ""; }; dtTitle();   // a long reply title is cut by the narrow bar: the full text is in the tooltip
  dt.onchange = () => { S.diffTurn = dt.value ? +dt.value : null; S.diffUndone = null; renderPanel(); };
  $("#dref").onclick = renderPanel;
  $("#dsplit").onclick = () => { store("diffSplit", store("diffSplit") === "1" ? "0" : "1"); renderPanel(); };
  $("#dundo")?.addEventListener("click", () => undoTurn(+sel));
  const gen = panelGen(body);
  try {
    const d = await api(`/api/agent/${S.cur.id}/diff${sel ? "?turn=" + sel : ""}`);
    if (panelStale(body, gen)) return;
    if (!d.files.length) { $("#dbody").innerHTML = `<div class="pnote">${esc(d.note || S.cur.view?.checkpoints_note || (sel ? "This reply didn't change any files." : "This chat hasn't changed any files yet. Other changes in this folder are under Git and CI."))}</div>`; return; }
    const add = d.files.reduce((a, f) => a + (f.add || 0), 0), del = d.files.reduce((a, f) => a + (f.del || 0), 0);
    $("#dbody").innerHTML = `<div class="pnote" style="padding:8px 12px">${d.files.length} file${d.files.length === 1 ? "" : "s"} · <span style="color:var(--add)">+${add}</span> <span style="color:var(--del)">−${del}</span></div>
      <ul class="flist">${d.files.map((f, i) => `<li data-i="${i}"><span class="badge ${esc(f.status)}">${esc(String(f.status)[0].toUpperCase())}</span><span class="p">${esc(String(f.path).replace(/^"|"$/g, ""))}</span><span class="a">+${f.add || 0}</span><span class="r">−${f.del || 0}</span></li>`).join("")}</ul>
      ${store("diffSplit") === "1" ? `<div class="sbs-wrap" id="patch">${splitHTML(d.patch)}</div>` : `<pre class="patch" id="patch">${patchHTML(d.patch)}</pre>`}`;
    $$("#dbody .flist li").forEach(li => li.onclick = () => { const f = d.files[+li.dataset.i]; const el = $(`#patch [data-file="${CSS.escape(f.path)}"]`); el?.scrollIntoView({block: "start"}); });
  } catch (e) {
    if (panelStale(body, gen)) return;
    if (sel && /No such turn/.test(e.message)) { diffTurnGone(null); renderPanel(); return; }   // undone elsewhere (the terminal)
    $("#dbody").innerHTML = `<div class="pnote">${esc(e.message)}</div>`;
  }
}
/* The same patch with old and new next to each other: removed lines on the left, added on the right, paired in
   order within each run of changes; unchanged lines on both sides. */
function splitHTML(p) {
  const rows = []; let o = 0, n = 0, dels = [], adds = [];
  const cell = (num, text, cls) => `<td class="ln">${num ?? ""}</td><td class="tx ${cls}">${text === null ? "" : esc(text) || " "}</td>`;
  const flush = () => {
    for (let i = 0; i < Math.max(dels.length, adds.length); i++) {
      const d = dels[i], a = adds[i];
      rows.push(`<tr>${d ? cell(d[0], d[1], "d") : cell(null, null, "e")}${a ? cell(a[0], a[1], "a") : cell(null, null, "e")}</tr>`);
    }
    dels = []; adds = [];
  };
  for (const l of String(p || "").split("\n")) {
    if (l.startsWith("--- a/") || l.startsWith("--- /dev/null")) continue;
    if (l.startsWith("+++ ") || l.startsWith("diff --meshpool")) {
      flush();
      const f = l.startsWith("+++ ") ? l.slice(4).replace(/^b\//, "") : (l.split(" b/")[1] || l);
      rows.push(`<tr class="f" data-file="${esc(f)}"><td colspan="4">${esc(f)}</td></tr>`); continue;
    }
    const h = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(l);
    if (h) { flush(); o = +h[1]; n = +h[2]; rows.push(`<tr class="h"><td colspan="4">${esc(l)}</td></tr>`); continue; }
    if (l.startsWith("-")) { dels.push([o++, l.slice(1)]); continue; }
    if (l.startsWith("+")) { adds.push([n++, l.slice(1)]); continue; }
    flush();
    if (l.startsWith("\\") || !l) continue;
    const t = l.slice(1); rows.push(`<tr>${cell(o++, t, "")}${cell(n++, t, "")}</tr>`);
  }
  flush();
  return `<table class="sbs">${rows.join("")}</table>`;
}
function patchHTML(p) {
  return String(p || "").split("\n").map(l => {
    if (l.startsWith("--- a/")) return "";
    if (l.startsWith("+++ b/")) { const f = l.slice(6); return `<span class="l f" data-file="${esc(f)}">${esc(f)}</span>`; }
    if (l.startsWith("diff --meshpool")) return `<span class="l f">${esc(l.split(" b/")[1] || l)}</span>`;
    const c = l.startsWith("@@") ? "h" : l.startsWith("+") ? "a" : l.startsWith("-") ? "d" : "";
    return `<span class="l ${c}">${esc(l) || " "}</span>`;
  }).join("");
}
async function panelFiles(body) {
  const root = curRoot(); if (!root) { body.innerHTML = `<div class="pnote">Choose a project folder first.</div>`; return; }
  body.innerHTML = `<div class="pbar"><span class="chip" title="${esc(root)}">${ICON.dir}${esc(projName(root))}</span><span style="flex:1"></span><button class="btn" id="fref" aria-label="Refresh the file list" title="Refresh">${ICON.refresh}</button><button class="iconbtn" id="fmore" aria-label="More actions for this folder" title="More actions">${ICON.more}</button></div><div style="flex:1;overflow:auto;min-height:120px" id="tree"></div>`;
  $("#fref").onclick = renderPanel;
  $("#fmore").onclick = e => ctxMenu(e, [{label: "Copy folder path", icon: ICON.copy, fn: () => { try { navigator.clipboard.writeText(root); toast("Path copied", 2000); } catch (err) { toast("Could not copy the path."); } }}, {sep: true}, {label: edRevealLabel(), icon: ICON.ext, fn: () => edReveal(root, "")}]);
  const open = S.fsOpen?.root === root ? S.fsOpen.path : (PVX.open && PVX.root === root ? PVX.path : ""); S.fsOpen = null;
  fsTree($("#tree"), root, {open});
}
/* ---------- Terminal: a real shell. xterm.js draws it here; a pseudo-terminal runs it on the computer (pty_term.py) ----------
   One shell per chat and folder. Your keys go straight to it, as in your own terminal: the agent never types here,
   and its own commands keep their permission and approval rules. The page asks for new output in a loop: the server
   waits up to half a second for some, so an idle shell costs two requests a second, and one every 2 s while the tab
   is not on screen. The panel's size decides the shell's columns and rows, also while the panel is dragged wider.
   Without a pseudo-terminal (os.openpty on Mac and Linux, pywinpty on Windows), panelTerm keeps the one-command mode. */
const PTY = {};                 // chat and folder -> {id, term, fit, since, alive, ...}
let ptyAssetsP = null;
function ptyAssets() {
  if (!ptyAssetsP) {
    document.head.appendChild(Object.assign(document.createElement("link"), {rel: "stylesheet", href: "/ui/vendor/xterm.css"}));
    const load = src => new Promise((ok, no) => { const s = Object.assign(document.createElement("script"), {src}); s.onload = ok; s.onerror = () => no(new Error("Could not load the terminal. Reload the window.")); document.head.appendChild(s); });
    ptyAssetsP = load("/ui/vendor/xterm.min.js").then(() => load("/ui/vendor/xterm-addon-fit.min.js")).catch(e => { ptyAssetsP = null; throw e; });
  }
  return ptyAssetsP;
}
function ptyTheme() {
  const de = document.documentElement, cs = getComputedStyle(de), v = n => cs.getPropertyValue(n).trim();
  const dark = de.dataset.theme === "dark" || (de.dataset.theme !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
  // ANSI colours that read on the panel's own background: darker ones on light, the usual ones on dark
  const pal = dark ? ["#3a4653", "#f0716a", "#5fd38d", "#e6c35c", "#6aa8f0", "#c792ea", "#5cc8d6", "#d6d6d8", "#8b949e", "#ff8f87", "#7ee2a8", "#f2d57e", "#8dbdf5", "#d8aef2", "#7fd9e4", "#ffffff"]
    : ["#1f1f1f", "#c4271d", "#18794e", "#8a5300", "#1556b2", "#8e3ab8", "#0b7285", "#6a6a6a", "#5c5c5c", "#d93a2f", "#22915f", "#a87900", "#1a62c6", "#a64fd1", "#138a9e", "#3a3a3a"];
  const names = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white", "brightBlack", "brightRed", "brightGreen", "brightYellow", "brightBlue", "brightMagenta", "brightCyan", "brightWhite"];
  const t = {background: v("--surface"), foreground: v("--ink"),
    cursor: v("--ink"), cursorAccent: v("--surface"), selectionBackground: dark ? "#2b4a70" : "#bcd6f5"};
  names.forEach((n, i) => { t[n] = pal[i]; });
  return t;
}
const ptyShown = st => S.panel === "term" && st.wrap.isConnected && !document.hidden;
const ptyNap = (st, ms) => new Promise(ok => { const t = setTimeout(ok, ms); st.wake = () => { clearTimeout(t); ok(); }; });
function ptyFit(st) {
  cancelAnimationFrame(st.fitR);
  st.fitR = requestAnimationFrame(() => { if (st.wrap.isConnected && st.wrap.clientWidth > 20 && st.wrap.clientHeight > 20) { try { st.fit.fit(); } catch (e) { /* not measurable yet */ } } });
}
function ptyMake(key, root, owner) {
  const wrap = Object.assign(document.createElement("div"), {className: "pty-wrap"});
  const mono = getComputedStyle(document.documentElement).getPropertyValue("--mono").trim() || "ui-monospace, monospace";
  const term = new window.Terminal({fontFamily: mono, fontSize: 13, lineHeight: 1.15, cursorBlink: true, scrollback: 5000, theme: ptyTheme()});
  const fit = new window.FitAddon.FitAddon(); term.loadAddon(fit);
  const st = {key, root, owner, wrap, term, fit, id: null, since: 0, alive: false, starting: false, polling: false, opened: false, out: "", sending: false};
  term.onData(d => ptyInput(st, d));
  term.onResize(({cols, rows}) => { clearTimeout(st.rzT); st.rzT = setTimeout(() => { if (st.id && st.alive) post(`/api/pty/${st.id}/resize`, {cols, rows}).catch(() => {}); }, 60); });
  // Windows and Linux: Ctrl+Shift+C copies, Ctrl+Shift+V pastes, and Ctrl+C copies when text is selected (else it
  // interrupts, as in any terminal). On a Mac, Cmd+C and Cmd+V do it and Ctrl+C always interrupts.
  term.attachCustomKeyEventHandler(e => {
    if (isMac || e.type !== "keydown" || !e.ctrlKey || e.altKey) return true;
    const k = e.key.toLowerCase();
    if (k === "v" && e.shiftKey) return false;                       // the browser pastes into the terminal
    if (k === "c" && (e.shiftKey || term.hasSelection())) {
      const sel = term.getSelection(); if (sel) { try { navigator.clipboard.writeText(sel); } catch (err) { /* no clipboard here */ } }
      term.clearSelection(); e.preventDefault(); return false;
    }
    return true;
  });
  return st;
}
async function ptyStart(st, fresh) {
  if (st.starting) return;
  st.starting = true; ptyBar(st);
  const d = (st.opened && st.fit.proposeDimensions()) || {};
  try {
    const v = await post("/api/pty", {root: st.root, owner: st.owner, shell: store("term_shell") || S.settings?.shells?.default || "", cols: d.cols || st.term.cols, rows: d.rows || st.term.rows, new: !!fresh});
    if (v.id !== st.id) { if (st.id || fresh) st.term.reset(); st.id = v.id; st.since = 0; }
    st.alive = !!v.running;
  } catch (e) {
    st.term.write(`\r\n\x1b[2m${e.message}\x1b[0m\r\n`);
  }
  st.starting = false; ptyBar(st);
  if (st.alive) ptyPoll(st);
}
async function ptyPoll(st) {
  if (st.polling || !st.id) return;
  st.polling = true;
  let fails = 0;
  try {
    while (st.id && PTY[st.key] === st) {
      const id = st.id, vis = ptyShown(st);
      let r;
      try { r = await api(`/api/pty/${id}?since=${st.since}&wait=${vis ? 0.5 : 0}`); fails = 0; }
      catch (e) {
        const gone = /not found/i.test(e.message);
        if (gone || ++fails >= 4) { st.alive = false; st.id = null; st.term.write(`\r\n\x1b[2m[${gone ? "This shell was closed." : e.message} Press Enter to start a new one.]\x1b[0m\r\n`); ptyBar(st); return; }
        await ptyNap(st, 1000 * fails); continue;
      }
      if (id !== st.id) continue;                          // a new shell was started meanwhile
      if (r.data) st.term.write(r.data);
      st.since = r.next;
      if (!r.running) {
        st.alive = false; ptyBar(st);
        st.term.write(`\r\n\x1b[2m[The shell ended${r.rc ? ` (exit ${r.rc})` : ""}. Press Enter to start a new one.]\x1b[0m\r\n`);
        return;
      }
      if (!vis) await ptyNap(st, 2000);                   // off screen: read every 2 s, so a dev server costs little
    }
  } finally { st.polling = false; }
}
function ptyInput(st, d) {
  if (!st.alive) { if (/\r/.test(d) && !st.starting) ptyStart(st, true); return; }
  st.out += d;
  if (!st.sending) ptySend(st);
}
async function ptySend(st) {
  st.sending = true;
  try {
    while (st.out && st.id && st.alive) {
      const d = st.out.slice(0, 60000); st.out = st.out.slice(d.length);
      await post(`/api/pty/${st.id}/input`, {data: d});
    }
  } catch (e) { st.out = ""; }
  finally { st.sending = false; }
  if (st.wake) st.wake();
}
function ptyBar(st) {
  if (!st.wrap.isConnected) return;
  const b = $("#ptyStop"), n = $("#ptyNote");
  if (b) b.hidden = !st.alive;
  if (n) n.textContent = st.starting ? "Starting..." : st.alive ? "" : "Not running";
}
async function ptyStop(st) {
  if (!st.id) return;
  try { await post(`/api/pty/${st.id}/stop`); } catch (e) { /* already gone */ }
  if (st.wake) st.wake();
}
function panelPty(body, root) {
  const owner = S.cur?.id || "", key = owner + "|" + root;
  const shs = S.settings?.shells?.shells || {}, one = Object.keys(shs).length < 2;      // one shell: its name; else the picker
  body.innerHTML = `<div class="pty-bar">${one ? `<span class="pty-shell">${esc(Object.values(shs)[0] || "Shell")}</span>` : termShellPicker()}<span class="pty-note" id="ptyNote"></span><span style="flex:1"></span><button class="btn" id="ptyStop" hidden title="End the shell and everything it started">Stop</button></div><div class="pty-host" id="ptyHost" role="region" aria-label="Terminal in ${esc(shortPath(root))}"></div>`;
  const host = $("#ptyHost");
  ptyAssets().then(() => {
    if (!host.isConnected) return;
    const st = PTY[key] || (PTY[key] = ptyMake(key, root, owner));
    host.appendChild(st.wrap);
    if (!st.opened) { st.term.open(st.wrap); st.opened = true; }
    st.term.options.theme = ptyTheme();
    if (st.ro) st.ro.disconnect();
    st.ro = new ResizeObserver(() => ptyFit(st)); st.ro.observe(host);
    ptyFit(st);
    $("#ptyStop").onclick = () => ptyStop(st);
    const sh = $("#tshell"); if (sh) sh.addEventListener("change", async () => { store("term_shell", sh.value); if (st.alive) await ptyStop(st); setTimeout(() => ptyStart(st, true), 300); });
    ptyBar(st);
    if (!st.id) ptyStart(st); else { ptyPoll(st); if (st.wake) st.wake(); }
    requestAnimationFrame(() => st.term.focus());
  }).catch(e => { if (host.isConnected) host.innerHTML = `<div class="pnote">${esc(e.message)}</div>`; });
}
function panelTerm(body) {
  const root = curRoot(); if (!root) { body.innerHTML = `<div class="pnote">Choose a project folder first.</div>`; return; }
  if (S.settings?.terminal?.pty) return panelPty(body, root);       // a real shell; else one command at a time, below
  S.term = S.term && S.term.root === root ? S.term : {root, html: "", hist: [], hi: 0, id: null, running: false};
  body.innerHTML = `<pre class="term-out" id="tout">${S.term.html || `<span class="rc">Commands run in ${esc(shortPath(root))}</span>\n`}</pre><div class="term-in">${termShellPicker()}<input id="tin" placeholder="Run a command" spellcheck="false" autocomplete="off"><button class="btn" id="tstop" ${S.term.running ? "" : "hidden"}>Stop</button></div>`;
  const out = $("#tout"), inp = $("#tin"); out.scrollTop = out.scrollHeight; inp.focus();
  const term = S.term, save = () => { term.html = out.innerHTML; };
  // A command's output goes to the terminal on screen now (the panel may have been closed and opened again since it
  // started, which made a new #tout), or into the saved text while the Terminal tab is not shown. Writing to the
  // element the command started in lost everything printed after a tab switch, and hid its Stop button.
  const shown = () => { const o = $("#tout"); return S.term === term && S.panel === "term" && o ? o : null; };
  const put = html => { const o = shown(); if (o) { o.insertAdjacentHTML("beforeend", html); o.scrollTop = o.scrollHeight; term.html = o.innerHTML; } else term.html += html; };
  inp.onkeydown = async e => {
    if (e.key === "ArrowUp") { e.preventDefault(); if (S.term.hist.length) { S.term.hi = Math.max(0, S.term.hi - 1); inp.value = S.term.hist[S.term.hi] || ""; } return; }
    if (e.key === "ArrowDown") { e.preventDefault(); S.term.hi = Math.min(S.term.hist.length, S.term.hi + 1); inp.value = S.term.hist[S.term.hi] || ""; return; }
    if (e.key !== "Enter") return;
    const cmd = inp.value.trim(); if (!cmd) return;
    if (cmd === "clear") { out.innerHTML = ""; inp.value = ""; save(); return; }
    term.hist.push(cmd); term.hi = term.hist.length; inp.value = "";
    put(`<span class="cmd">$ ${esc(cmd)}</span>\n`);
    const stopBtn = v => { const b = shown() && $("#tstop"); if (b) b.hidden = !v; };
    try {
      const t = await post("/api/term", {root, command: cmd, shell: store("term_shell") || S.settings?.shells?.default || "", owner: S.cur?.id || ""}); term.id = t.id; term.running = true; stopBtn(true);
      let since = 0, fails = 0;
      const tick = async () => {
        let r;
        try { r = await api(`/api/term/${t.id}?since=${since}`); fails = 0; }
        catch (err) {                            // a lost request must not leave Stop up and the output frozen for good
          if (++fails < 4) { setTimeout(tick, 1000 * fails); return; }
          term.running = false; stopBtn(false); put(`<span class="rc">${esc(err.message)}</span>\n`); return;
        }
        since = r.next;
        if (r.lines.length) put(esc(r.lines.join("")));
        // Four times a second while its output is on screen. A long command (a dev server) with the panel closed or
        // the window hidden is read every 2 s instead, so it does not keep the app and the server busy.
        if (r.running) setTimeout(tick, shown() && !document.hidden ? 250 : 2000);
        else { term.running = false; put(r.rc ? `<span class="rc">[exit ${r.rc}]</span>\n` : ""); stopBtn(false); }
      };
      tick();
    } catch (err) { put(esc(err.message) + "\n"); }
  };
  $("#tstop").onclick = () => term.id && post(`/api/term/${term.id}/stop`).catch(() => {});
}
async function panelGit(body) {
  const root = curRoot(); if (!root) { body.innerHTML = `<div class="pnote">Choose a project folder first.</div>`; return; }
  body.innerHTML = `<div class="pnote">Loading...</div>`;
  const gen = panelGen(body);
  let g; try { g = await api("/api/git?root=" + encodeURIComponent(root)); } catch (e) { if (!panelStale(body, gen)) body.innerHTML = `<div class="pnote">${esc(e.message)}</div>`; return; }
  if (panelStale(body, gen)) return;
  if (!g.git) { body.innerHTML = `<div class="pnote">Git is not installed on this computer.${isMac ? " Open Terminal and run <code>xcode-select --install</code>, then come back." : ""}</div>`; return; }
  if (!g.repo) { body.innerHTML = `<div class="gitbox"><div class="stat">This folder is not a Git repository.</div><div class="row"><button class="btn primary" id="ginit">Start a Git repository here</button></div></div>`; $("#ginit").onclick = () => gitAct({action: "init"}); return; }
  body.innerHTML = `<div class="gitbox">
    <div><h4>Branch</h4><div class="row" style="margin-top:4px"><select id="gbr">${g.branches.map(b => `<option ${b === g.branch ? "selected" : ""}>${esc(b)}</option>`).join("")}</select></div>
      <div class="row" style="margin-top:4px"><input id="gnew" placeholder="New branch name"><button class="btn" id="gcreate">Create</button></div>
      <div class="stat" style="margin-top:4px">${g.upstream ? `${g.ahead} to push, ${g.behind} to pull` : "Not pushed yet"}${g.remote ? ` · ${esc(g.github || g.remote)}` : " · no remote"}</div></div>
    <div><h4>Changes (${g.dirty})${g.staged ? ` · ${g.staged} staged` : ""}</h4><ul class="flist" style="border:1px solid var(--line-2);border-radius:var(--r-s);margin-top:4px;max-height:180px;overflow:auto">${g.files.map((f, i) => `<li><span class="badge modified">${esc(GIT_WORD[String(f.status).trim()] || f.status)}</span><span class="p">${esc(f.path)}</span>${f.unstaged ? `<button class="linkbtn" data-gst="${i}" title="Stage this file for the next commit">Stage</button>` : ""}${f.staged ? `<button class="linkbtn" data-gun="${i}" title="Take it out of the next commit; the change stays">Unstage</button>` : ""}</li>`).join("") || `<li class="pnote" style="padding:8px 12px">Nothing to commit.</li>`}</ul></div>
    <div><h4>Commit</h4><textarea id="gmsg" rows="2" placeholder="What changed and why" style="margin-top:4px"></textarea><div class="row" style="margin-top:4px">${g.staged ? `<button class="btn primary" id="gcommitst">Commit staged (${g.staged})</button>` : ""}<button class="btn ${g.staged ? "" : "primary"}" id="gcommit" ${g.dirty ? "" : `disabled title="Nothing to commit: no files have changed."`}>Commit all</button><button class="btn" id="gpush" ${g.remote ? "" : `disabled title="This folder has no remote to push to."`}>Push</button><button class="btn" id="gpull" ${g.upstream ? "" : `disabled title="This branch is not linked to a remote branch yet."`}>Pull</button></div></div>
    <div id="chgBox"></div>
    ${g.log?.length ? `<details class="cil"><summary><b>Recent commits</b> <span class="stat">${g.log.length}</span></summary><ul class="flist glog">${g.log.map(c => `<li title="${esc(c.author)}"><code>${esc(c.hash)}</code> <span class="cn">${esc(c.subject)}</span> <span class="stat">${esc(c.when)}</span></li>`).join("")}</ul></details>` : ""}
    <div id="ciBox"><h4>Pull request, checks and deployments</h4><div class="pnote" style="padding:8px 0">Loading from GitHub...</div></div>
    <div><h4>Open a pull request</h4><input id="gprt" placeholder="Title (defaults to the last commit)" style="margin-top:4px"><textarea id="gprb" rows="3" placeholder="Description" style="margin-top:4px"></textarea><div class="row" style="margin-top:4px"><button class="btn" id="gpr" ${g.github ? "" : `disabled title="Needs a GitHub remote."`}>Open pull request</button>${g.github ? "" : `<span class="stat">Needs a GitHub remote.</span>`}</div><div class="stat" id="gres"></div></div>
  </div>`;
  $("#gbr").onchange = () => gitAct({action: "checkout", branch: $("#gbr").value});
  $("#gcreate").onclick = () => gitAct({action: "checkout", branch: $("#gnew").value, create: true});
  $("#gcommit").onclick = () => gitAct({action: "commit", message: $("#gmsg").value});
  $("#gcommitst")?.addEventListener("click", () => gitAct({action: "commit", message: $("#gmsg").value, staged_only: true}));
  $$("[data-gst]", body).forEach(b => b.onclick = () => gitAct({action: "stage", paths: [g.files[+b.dataset.gst].path]}));
  $$("[data-gun]", body).forEach(b => b.onclick = () => gitAct({action: "unstage", paths: [g.files[+b.dataset.gun].path]}));
  $("#gpush").onclick = () => gitAct({action: "push"});
  $("#gpull").onclick = () => gitAct({action: "pull"});
  $("#gpr").onclick = () => gitAct({action: "pr", title: $("#gprt").value, body: $("#gprb").value});
  api("/api/git/changes?root=" + encodeURIComponent(root)).then(ch => { const b = $("#chgBox"); if (b) b.innerHTML = changesHTML(ch, g.branch); }).catch(() => {});
  if (g.github) drawCI(root); else $("#ciBox").innerHTML = `<h4>Pull request, checks and deployments</h4><div class="stat">Pull requests, checks and deployments show here for repositories on GitHub.</div>`;
}
const CK = {success: ["ok", "Passed"], failure: ["bad", "Failed"], timed_out: ["bad", "Timed out"], cancelled: ["bad", "Cancelled"],
  action_required: ["bad", "Needs action"], skipped: ["", "Skipped"], neutral: ["", "Neutral"]};
function ckState(c) { if (c.status && c.status !== "completed") return ["run", c.status === "queued" ? "Queued" : "Running"]; return CK[c.conclusion] || ["", c.conclusion || "Done"]; }
/* What the branch (and its pull request) adds and removes, file by file, against the branch it merges into. */
const CH_BADGE = {added: ["added", "Added"], deleted: ["deleted", "Removed"], renamed: ["modified", "Renamed"], copied: ["modified", "Copied"], changed: ["modified", "Changed"]};
function changesHTML(ch, branch) {
  if (!ch || ch.same) return "";                                  // on the base branch: nothing to compare
  const base = String(ch.base || "").replace(/^origin\//, "");
  if (!ch.files?.length) return `<div class="cil"><b>Changes in this branch</b><div class="stat">${esc(ch.note || `${branch} has nothing that ${base || "the base branch"} does not have yet.`)}</div></div>`;
  const n = ch.count || ch.files.length; const by = k => ch.files.filter(f => f.status === k).length;
  const parts = [["added", "added"], ["changed", "changed"], ["deleted", "removed"], ["renamed", "renamed"]].map(([k, w]) => by(k) ? `${by(k)} ${w}` : "").filter(Boolean).join(", ");
  const num = (v, cl, sign) => `<span class="${v ? cl : "zero"}">${sign}${v}</span>`;
  const name = p => { const i = p.lastIndexOf("/"); return i < 0 ? `<b>${esc(p)}</b>` : `<b>${esc(p.slice(i + 1))}</b> <span class="dir">${esc(p.slice(0, i))}</span>`; };
  return `<details class="cil chg" open><summary><b>Changes against ${esc(base)}</b> <span class="stat">${n} file${n === 1 ? "" : "s"} (${parts}) · <span class="nw">${num(ch.added, "plus", "+")} ${num(ch.removed, "minus", "−")}</span></span></summary>
    <ul>${ch.files.map(f => { const [cl, w] = CH_BADGE[f.status] || CH_BADGE.changed; return `<li title="${esc(f.from ? f.from + " → " + f.path : f.path)}"><span class="badge ${cl}">${w}</span><span class="cn">${name(f.path)}${f.from ? ` <span class="dir">from ${esc(f.from)}</span>` : ""}</span><span class="cs nw">${f.binary ? "binary" : `${num(f.added, "plus", "+")} ${num(f.removed, "minus", "−")}`}</span></li>`; }).join("")}</ul>
    ${n > ch.files.length ? `<div class="stat">and ${n - ch.files.length} more</div>` : ""}</details>`;
}
async function drawCI(root, fresh) {
  const box = $("#ciBox"); if (!box) return;
  let ci;
  try { ci = await api("/api/git/ci?root=" + encodeURIComponent(root)); } catch (e) { box.innerHTML = `<h4>Pull request, checks and deployments</h4><div class="stat">${esc(e.message)}</div>`; return; }
  S.ciCache = {...(S.ciCache || {}), [root]: {t: Date.now(), ci}};
  if (!$("#ciBox")) return;
  const pr = ci.pr; const failingRuns = ci.runs.filter(r => r.conclusion === "failure");
  box.innerHTML = `<h4>Pull request, checks and deployments <button class="iconbtn" id="ciRef" title="Refresh" aria-label="Refresh checks">${ICON.refresh}</button> <button class="linkbtn" id="ciView">Open the full view</button></h4>
    ${!ci.connected ? `<div class="stat">Connect GitHub to see private repositories and to rerun or merge. <button class="linkbtn" id="ciConn">Connect GitHub</button></div>` : ""}
    ${ci.error ? `<div class="stat">${esc(ci.error)}</div>` : ""}
    ${pr ? `<div class="prcard"><a href="${esc(pr.url)}" target="_blank" rel="noopener"><b>#${pr.number} ${esc(pr.title)}</b></a><span class="badge ${pr.state === "open" ? "added" : pr.state === "merged" ? "modified" : "deleted"}">${pr.draft ? "Draft" : pr.state === "open" ? "Open" : pr.state === "merged" ? "Merged" : "Closed"}</span><small>${esc(ci.branch)} into ${esc(pr.base)}${pr.author ? " by " + esc(pr.author) : ""}</small>
      ${pr.state === "open" && ci.connected ? `<div class="row" style="margin-top:4px"><button class="btn" id="ciMerge" ${ci.summary === "failing" ? "disabled title='Fix the failing checks first'" : ""}>Squash and merge</button></div>` : ""}</div>`
      : `<div class="stat">No pull request for ${esc(ci.branch)} yet.</div>`}
    <div class="cil"><b>Checks</b> <span class="stat">${esc(ci.sha)}</span>${ci.checks.length ? `<ul>${ci.checks.map(c => { const [cl, tx] = ckState(c); return `<li><span class="cidot ${cl}"></span><span class="cn">${esc(c.name)}</span><span class="cs">${esc(tx)}</span>${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">Details</a>` : ""}</li>`; }).join("")}</ul>` : `<div class="stat">No checks on this commit.</div>`}</div>
    ${ci.runs.length ? `<div class="cil"><b>Workflow runs (CI)</b><ul>${ci.runs.map(r => { const [cl, tx] = ckState(r); return `<li><span class="cidot ${cl}"></span><span class="cn">${esc(r.name)}</span><span class="cs">${esc(tx)}</span><a href="${esc(r.url)}" target="_blank" rel="noopener">Logs</a>${r.conclusion === "failure" && ci.connected ? `<button class="linkbtn" data-rerun="${esc(r.id)}">Rerun failed</button>` : ""}</li>`; }).join("")}</ul></div>` : ""}
    <div class="cil"><b>Deployments (CD)</b>${ci.deployments.length ? `<ul>${ci.deployments.map(d => `<li><span class="cidot ${d.state === "success" || d.state === "active" ? "ok" : d.state === "failure" || d.state === "error" ? "bad" : d.state === "in_progress" || d.state === "pending" || d.state === "queued" ? "run" : ""}"></span><span class="cn">${esc(d.environment || "deployment")}</span><span class="cs">${esc(d.state)} · ${esc(d.ref || d.sha)}</span>${d.url ? `<a href="${esc(d.url)}" target="_blank" rel="noopener">Open</a>` : ""}</li>`).join("")}</ul>` : `<div class="stat">No deployments recorded on GitHub.</div>`}</div>
    ${failingRuns.length ? `<div class="row" style="margin-top:8px"><button class="btn primary" id="ciFix">Ask the agent to fix the failing CI</button></div>` : ""}`;
  $("#ciRef").onclick = () => drawCI(root, true);
  $("#ciView").onclick = () => openPRView(root, pr?.number);
  $("#ciConn")?.addEventListener("click", () => openSettings("connectors"));
  $("#ciMerge")?.addEventListener("click", async () => { if (!await ask({title: `Merge #${pr.number}?`, text: `Squash and merge ${ci.branch} into ${pr.base} on GitHub.`, ok: "Merge"})) return; try { await post("/api/git/ci", {root, action: "merge", pr: pr.number}); toast("Pull request merged"); drawCI(root, true); } catch (e) { toast(e.message, 5000); } });
  $$("[data-rerun]", box).forEach(b => b.onclick = async () => { try { await post("/api/git/ci", {root, action: "rerun", run: b.dataset.rerun}); toast("Rerunning the failed jobs"); setTimeout(() => drawCI(root, true), 3000); } catch (e) { toast(e.message, 5000); } });
  $("#ciFix")?.addEventListener("click", () => { const i = $("#input"); i.value = `CI is failing on ${ci.branch}: ${failingRuns.map(r => r.name + " (" + r.url + ")").join(", ")}. Find out why from the logs (use gh or the GitHub tools), fix it, run the tests, commit and push.`; i.focus(); i.dispatchEvent(new Event("input")); });
}
async function gitAct(b) {
  const root = curRoot();
  try {
    const r = await post("/api/git", {root, ...b});
    if (b.action === "pr" && r.pr) { renderPanel(); setTimeout(() => { const el = $("#gres"); if (el) el.innerHTML = `${esc(r.note || "Pull request ready:")} <a href="${esc(r.pr)}" target="_blank" rel="noopener">${esc(r.pr)}</a>`; }, 300); }
    else { toast({checkout: "Switched branch", commit: "Committed", push: "Pushed", pull: "Pulled", init: "Repository created", stage: "Staged", unstage: "Unstaged"}[b.action] || "Done"); renderPanel(); }
    renderBranch(true);
  } catch (e) { toast(e.message, 5000); }
}
function panelPreview(body) {
  const url = store("preview") || "http://localhost:3000";
  body.innerHTML = `<div class="pbar"><input id="purl" value="${esc(url)}" aria-label="Address"><button class="btn" id="pgo">Open</button><button class="btn" id="pext" title="Open in your browser">${ICON.globe}</button></div><div class="pnote" id="pempty" style="padding:8px 12px">Start your app first (for example ask meshpool to run it), then enter its address.</div><iframe class="preview" id="pframe" hidden title="Preview" sandbox="allow-scripts allow-same-origin allow-forms allow-popups"></iframe>`;
  const go = () => {
    let u = $("#purl").value.trim(); if (!/^https?:\/\//.test(u)) u = "http://" + u; store("preview", u);
    const fr = $("#pframe"), msg = $("#pempty");
    // Only an address on this computer can be asked first (the page's policy allows nothing else); any other is just shown.
    (/^http:\/\/(localhost|127\.0\.0\.1)([:\/]|$)/i.test(u) ? fetch(u, {mode: "no-cors"}) : Promise.resolve()).then(() => { fr.hidden = false; msg.hidden = true; fr.src = u; })
      .catch(() => { fr.hidden = true; msg.hidden = false; msg.textContent = `Nothing is running at ${u} yet. Start your app (or ask the agent to), then press Open.`; });
  };
  $("#pgo").onclick = go; $("#purl").onkeydown = e => { if (e.key === "Enter") go(); };
  $("#pext").onclick = () => openExternal($("#purl").value);
  if (store("preview")) go();                 // an address the user chose; never probe a default nobody asked for
  else { $("#pframe").hidden = true; const msg = $("#pempty"); msg.hidden = false; msg.textContent = "Type the address of your running app (for example localhost:3000) and press Open."; }
}

/* ================================== session panel + GitHub sessions ================================== */
const isMgd = p => !!S.projects.find(x => x.path === p)?.managed;
const spDur = fmtDur;
const spOpen = k => { const o = store("sp_open") || {}; return k === "conn" ? o[k] === true : o[k] !== false; };   // the connector list starts folded
const spTok = n => n >= 1e6 ? (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M" : n >= 1e3 ? Math.round(n / 1e3) + "K" : String(n);
// ---- the plan: the agent's checklist. In the Session panel, patched by row; in the chat only one quiet line (the status slot).
function planData() {
  const cur = S.cur; if (!cur) return null;
  const e = cur.planEv, sp = S.spPlan && S.spPlan.sid === cur.id ? S.spPlan : null, src = e || sp; if (!src) return null;
  if (cur._pd && cur._pd.src === src) return cur._pd.v;
  // events: items/entries {content, status}; the panel's data: steps {text, state: done|current|pending}
  const raw = src.items || src.entries || (src.steps || []).map(x => ({text: x.text, status: x.state === "done" ? "completed" : x.state === "current" ? "in_progress" : "pending"}));
  const items = raw.map(x => ({text: String(x.content ?? x.text ?? ""), status: x.status === "done" ? "completed" : x.status || "pending"}));
  // the backend's `current` is 1-based (0 = every step done); here it is an index into items
  let c = Number.isInteger(src.current) && src.current > 0 ? src.current - 1 : items.findIndex(x => x.status !== "completed");
  if (c < 0) c = Math.max(0, items.length - 1);
  const v = items.length ? {items, current: c, total: src.total || items.length} : null;
  cur._pd = {src, v}; return v;
}
const planLine = pd => `Step ${Math.min(pd.current + 1, pd.total)} of ${pd.total} · ${clip(String(pd.items[pd.current]?.text || ""), 60)}`;
const planIcon = (st, cur) => st === "completed" ? `<span class="pi ok">${ICON.check2}</span>` : cur || st === "in_progress" ? `<span class="pi run"><span class="dot run"></span></span>` : `<span class="pi">${ICON.ring}</span>`;
function planRows(pd) { return pd.items.map((it, i) => ({key: "s" + i, text: it.text, st: it.status === "completed" ? "completed" : i === pd.current || it.status === "in_progress" ? "current" : "pending"})); }
function planUpdate() {
  updateStep();
  const ol = $("#spPlanList"), pd = planData(); if (!ol || !pd) return;
  reconcile(ol, planRows(pd), r => r.key, r => { const li = document.createElement("li"); li.className = r.st; li.dataset.st = r.st; li.innerHTML = `${planIcon(r.st, r.st === "current")}<span></span>`; li.lastElementChild.textContent = r.text; return li; },
    (li, r) => { if (li.dataset.st !== r.st) { li.dataset.st = r.st; li.className = r.st; $(".pi", li).outerHTML = planIcon(r.st, r.st === "current"); } setTxt(li.lastElementChild, r.text); });
  setTxt($("[data-k=plan] .spc"), `${pd.items.filter(x => x.status === "completed").length}/${pd.items.length}`);
}
function planSoon() { if (S.plT) return; S.plT = setTimeout(() => { S.plT = null; if ($("#spPlanList") || S.panel !== "session") planUpdate(); else sessionSoon(); }, 120); }
function sessionSoon() { if (S.panel !== "session" || S.seT) return; S.seT = setTimeout(() => { S.seT = null; if (S.panel === "session" && S.spLast && S.cur) spDraw(S.cur.id, curRoot(), S.spLast); }, 300); }
function spSec(k, title, count, inner, tip) {
  return `<details class="spsec" data-k="${k}" ${spOpen(k) ? "open" : ""}><summary${tip ? ` title="${esc(tip)}"` : ""}><span class="chev">${ICON.chev}</span><b>${title}</b>${count ? `<span class="spc">${count}</span>` : ""}</summary><div class="spbody">${inner}</div></details>`;
}
function spHTML(d, pr) {
  const env = d.environment, rp = d.repo, br = d.branch, cx = d.context, cn = d.connectors, bg = d.background, tr = d.tree;
  const buttons = [["term", ICON.term, "Terminal"], ["browser", ICON.globe, "Browser"], ["preview", ICON.dir, "Preview"], ["diff", ICON.diff, "Changes"], [panelSet().includes("files") ? "files" : "outputs", ICON.files, panelSet().includes("files") ? "Files" : "Artifacts"]]
    .filter(([k]) => panelSet().includes(k));
  const own = !!S.cur?.view?.scratch, chat = chatMode();     // chat mode: the folder, the steps and the files; nothing for developers
  // chat mode names the folder, never its path or an internal chat id (qa1-016); "Show in folder" opens it
  const idLike = /^[0-9a-f]{8,}$/i.test(String(env.name || "")) || /[\\/](chats|scratch)[\\/]/.test(String(env.folder || ""));
  const envHTML = chat && !own && !idLike ? `<div class="sprow">${ICON.folder}<span><b>${esc(env.name)}</b><small>The folder meshpool works in</small></span><button class="linkbtn" id="spReveal" type="button">${esc(typeof edRevealLabel === "function" ? edRevealLabel() : "Show in folder")}</button></div>` : chat && !own ? `<div class="sprow">${ICON.folder}<span><b>This chat’s own folder</b><small>Private to this chat. Files it makes show under Artifacts.</small></span><button class="linkbtn" id="spReveal" type="button">${esc(typeof edRevealLabel === "function" ? edRevealLabel() : "Show in folder")}</button></div>` : own ? `<div class="sprow">${ICON.folder}<span><b>This chat’s own folder</b><small>Private to this chat. Files it makes show under Artifacts.</small></span></div>` : `<div class="sprow">${env.managed ? ICON.cloud : ICON.cpu}<span><b>${esc(env.label)}</b>${env.managed ? "" : `<small title="${esc(env.folder)}">${esc(shortPath(env.folder))}</small>`}</span></div>
    ${rp ? `<div class="sprow">${ICON.pr}<span><b>${rp.url ? `<a href="${esc(rp.url)}" target="_blank" rel="noopener">${esc(rp.slug)}</a>` : esc(env.name)}</b><small>${rp.slug ? "GitHub repository" : "Git repository without a GitHub remote"}</small></span></div>` : `<div class="sprow">${ICON.dir}<span><b>${esc(env.name)}</b><small>Not a Git repository</small></span></div>`}
    ${br ? `<div class="sprow">${ICON.branch}<span><b>${esc(br.name)}</b><small>${br.upstream ? `${br.ahead} to push, ${br.behind} to pull` : "Not pushed yet"}</small></span></div>
      <div class="row spbr"><select id="spBr" aria-label="Switch branch">${br.branches.map(b => `<option ${b === br.name ? "selected" : ""}>${esc(b)}</option>`).join("")}</select></div>
      <div class="row spbr"><input id="spNew" placeholder="New branch name" aria-label="New branch name"><button class="btn" id="spCreate">Create</button></div>` : ""}`;
  const cls = cx.percent >= 90 ? "bad" : cx.percent >= 70 ? "warn" : "";
  const ctxHTML = `<div class="spctx"><div class="spbar ${cls}" role="progressbar" aria-valuenow="${cx.percent}" aria-valuemin="0" aria-valuemax="100" aria-label="Context used"><i style="transform:scaleX(${Math.max(0, Math.min(100, Number(cx.percent) || 0)) / 100})"></i></div>
    <div class="spnum"><b>${cx.percent}%</b><span>${spTok(cx.used)} of ${spTok(cx.size)} tokens${/estimate/.test(cx.source) ? " (window estimated)" : ""}</span></div></div>`;
  const cRows = cn.servers.map(c => `<li><span class="cidot ${c.status === "connected" ? (c.used ? "ok" : "") : c.error || c.status === "error" ? "bad" : "run"}"></span><span class="cn">${esc(c.name)}</span><span class="cs">${c.used ? `used ${c.used}×` : c.status === "connected" ? `${c.tools} tools` : esc(c.status)}</span></li>`).join("");
  const outs = d.outputs;
  const outHTML = outs.length ? `<ul class="outs">${outs.map(o => `<li><button data-open="${esc(o.path)}" title="${esc(o.path)}"><span class="fi">${ICON.file}</span><span class="fp">${esc(o.path.split("/").pop())}<small>${esc(o.path)}</small></span><span class="spc">${esc(o.how)}</span></button></li>`).join("")}</ul>` : `<div class="pnote">Documents, spreadsheets, decks and other files meshpool makes show up here.</div>`;
  const num = (v, c, sg) => `<span class="${v ? c : "zero"}">${sg}${v}</span>`;
  let chg = `<div class="sprow">${ICON.diff}<span><b>${tr.files ? `${tr.files} file${tr.files === 1 ? "" : "s"} changed` : "Working tree is clean"}</b>${tr.files ? `<small class="nw">${num(tr.added, "plus", "+")} ${num(tr.removed, "minus", "−")} not committed</small>` : ""}</span></div>`;
  if (!pr) chg += `<div class="pnote spmini">Checking GitHub...</div>`;
  else if (!pr.available) chg += `<div class="pnote spmini">${esc(pr.error || "No GitHub remote.")}${/Connect GitHub/.test(pr.error || "") ? ` <button class="linkbtn" id="spConn">Connect GitHub</button>` : ""}</div>`;
  else {
    const p = pr.pr;
    chg += p ? `<div class="prcard"><a href="${esc(p.url)}" target="_blank" rel="noopener"><b>#${p.number} ${esc(p.title)}</b></a><span class="badge ${p.draft ? "modified" : "added"}">${p.draft ? "Draft" : "Open"}</span>
        <span class="nw">${num(p.additions, "plus", "+")} ${num(p.deletions, "minus", "−")}</span>
        ${p.checks !== "none" ? `<span class="chip ci ${p.checks}"><span class="cidot"></span>${esc(CI_TEXT[p.checks] || p.checks)}</span>` : `<span class="stat">No checks</span>`}
        <small>${esc(p.head)} into ${esc(p.base)}</small>
        ${p.failing.length ? `<small class="bad">Failing: ${esc(p.failing.join(", "))}</small>` : ""}
        <div class="row">${p.draft ? `<button class="btn primary" id="spReady" ${p.can_ready ? "" : "disabled title='Connect GitHub first'"}>Mark ready</button>` : ""}<button class="btn" id="spPrView">Open the full view</button></div></div>`
      : `<div class="pnote spmini">No pull request for ${esc(pr.branch)} yet.</div><div class="row"><button class="btn" id="spDraft">Open a draft PR</button><button class="btn" id="spGit">Commit and push</button></div>`;
    if (pr.others.length) chg += `<div class="spsub">Other open pull requests</div><ul class="spl">${pr.others.map(o => `<li><a href="${esc(o.url)}" target="_blank" rel="noopener"><span class="cn">#${o.number} ${esc(o.title)}</span></a>${o.draft ? `<span class="spc">draft</span>` : ""}</li>`).join("")}</ul>`;
  }
  const bgHTML = (bgRows(bg.running) || `<div class="pnote spmini">Nothing running in the background.</div>`) + (bg.finished ? `<div class="stat">${bg.finished} finished</div>` : "");
  const cur = S.cur, pd = planData(), rc = [...(cur?.log || [])].reverse().find(e => e.type === "receipt"), mn = cur?.mcpNote || "";
  const mcpBad = /Failed|did not start/.test(mn);
  const planHTML = pd ? spSec("plan", "Plan", `${pd.items.filter(x => x.status === "completed").length}/${pd.items.length}`, `<ol class="stepl plan" id="spPlanList">${planRows(pd).map(r => `<li class="${r.st}" data-st="${r.st}" data-k="${r.key}">${planIcon(r.st, r.st === "current")}<span>${esc(r.text)}</span></li>`).join("")}</ol>`) : "";
  const au = cur?.auto, agentHTML = cur?.using ? spSec("agent", "Agent", "", `<div class="sprow">${ICON.cpu}<span><b>${esc(String(cur.using).replace(/^Using /, ""))}</b><small>${au ? `Picked by Auto${au.category ? " for " + esc(String(au.category)) : ""}.${au.reason ? " " + esc(au.reason) : ""}` : "Chosen by you."}</small></span></div>`) : "";
  const routeHTML = agentHTML + (cur?.route ? spSec("route", "Kind of task", "", `<div class="sprow">${ICON.cpu}<span><b>${esc(cur.route.label.replace(/ · /g, ", "))}</b>${cur.route.why ? `<small>${esc(cur.route.why)}</small>` : ""}</span><button class="linkbtn" id="spRoute">Change</button></div>`, "What meshpool took your request to be (for example tests, in Python). It picks its way of working from this. Change it if it guessed wrong.") : "");
  const reviewHTML = rc ? spSec("review", "Review", "", `<div class="rcbody md">${md(rc.text || "")}</div>`) : "";
  const mcpHTML = mn ? `<div class="pnote spmini ${mcpBad ? "bad" : ""}">${esc(mn.replace(/^MCP: ?/, ""))}</div>` : "";
  return `<div class="spw"><div class="spbtns">${buttons.map(([k, ic, lb]) => `<button class="btn" data-go="${k}">${ic}${lb}</button>`).join("")}</div>
    ${planHTML}${spSec("env", chat ? "Where it works" : "Environment", "", envHTML)}${chat ? "" : routeHTML}${chat ? "" : spSec("ctx", "Context", `${cx.percent}%`, ctxHTML)}
    ${chat ? "" : spSec("conn", `Connectors (${cn.servers.length})${mcpBad ? ` <span class="cidot bad" title="A connector did not start"></span>` : ""}`, cn.used.length ? `${cn.used.length} used` : "", (cRows ? `<ul class="spl">${cRows}</ul>` : `<div class="pnote spmini">No connectors are enabled for this session.</div>`) + mcpHTML)}${reviewHTML}
    ${spSec("out", chat ? "Files and outputs" : "Artifacts", outs.length || "", outHTML)}${own || chat ? "" : spSec("chg", "Changes", pr?.pr ? `#${pr.pr.number}` : tr.files || "", chg)}
    ${spSec("bg", "Background tasks", bg.running.length || "", bgHTML)}
    <div class="viewer" id="viewer" hidden></div></div>`;
}
async function panelSession(body) {
  if (!S.cur) { body.innerHTML = `<div class="pnote">Start a session and its environment, context, connectors, files and pull request show here.</div>`; return; }
  const sid = S.cur.id, root = curRoot();
  S.spPr = S.spPr?.sid === sid ? S.spPr : {sid, t: 0, data: null};
  body.innerHTML = `<div class="pnote">Loading...</div>`;
  // Each refresh runs git several times on the server. It refreshes every 4 s while the agent works, every 15 s while the
  // chat is idle, not at all while the tab is hidden, and at once when the tab or window comes back or the chat starts
  // or stops working (S.spTick). The same answer twice is not drawn again.
  let busy = false;
  const tick = async first => {
    clearTimeout(S.spT);
    if (S.panel !== "session" || S.cur?.id !== sid || S.spTick !== tick) return;
    if (document.hidden && !first) return;            // visibilitychange calls S.spTick again
    if (busy) return; busy = true;
    try {
      if (!S.spPr.data || Date.now() - S.spPr.t > 30000) { api(`/api/session/${sid}/pr`).then(r => { S.spPr = {sid, t: Date.now(), data: r}; if (S.panel === "session") spDraw(sid, root, last); }).catch(() => {}); S.spPr.t = Date.now(); }
      const d = await api(`/api/session/${sid}/panel`), j = JSON.stringify(d);
      last = d; if (first || j !== lastJ || !$("#pbody .spw")) { spDraw(sid, root, d); if (S.spLast === d) lastJ = j; }
    } catch (e) { if (first) body.innerHTML = `<div class="pnote">${esc(e.message)}</div>`; }
    finally { busy = false; }
    if (S.spTick !== tick) return;
    clearTimeout(S.spT); S.spT = setTimeout(() => tick(false), S.cur?.busy ? 4000 : 15000);
  };
  let last = null, lastJ = ""; clearTimeout(S.spT); S.spTick = tick; tick(true);
}
function spDraw(sid, root, d) {
  const body = $("#pbody"); if (!body || !d || S.panel !== "session" || S.cur?.id !== sid) return;
  if (body.contains(document.activeElement) && /INPUT|SELECT/.test(document.activeElement.tagName)) return;   // never rebuild under the user's typing
  S.spLast = d; if (d.plan) S.spPlan = Object.assign({sid}, d.plan);
  const keep = $("#viewer", body); const vh = keep && !keep.hidden ? keep.innerHTML : "";
  // The list that scrolls stays; what is in it is new.
  const was = $(".spw", body), t = document.createElement("template"); t.innerHTML = spHTML(d, S.spPr?.data);
  if (was) { const at = was.scrollTop; was.replaceChildren(...t.content.firstElementChild.childNodes); was.scrollTop = at; } else body.replaceChildren(t.content);
  if (vh) { const v = $("#viewer", body); v.hidden = false; v.innerHTML = vh; }
  $$("details.spsec", body).forEach(el => el.ontoggle = () => { const o = store("sp_open") || {}; o[el.dataset.k] = el.open; store("sp_open", o); });
  $$("[data-go]", body).forEach(b => b.onclick = () => togglePanel(b.dataset.go, true));
  $("#spRoute", body)?.addEventListener("click", e => routeMenu(e.currentTarget.parentElement));
  $("#spReveal", body)?.addEventListener("click", () => edReveal(root, ""));
  $$("[data-open]", body).forEach(b => b.onclick = () => openPreview(root, b.dataset.open));
  $("#spBr", body)?.addEventListener("change", e => gitAct({action: "checkout", branch: e.target.value}));
  $("#spCreate", body)?.addEventListener("click", () => gitAct({action: "checkout", branch: $("#spNew").value, create: true}));
  $("#spConn", body)?.addEventListener("click", () => openSettings("connectors"));
  $("#spGit", body)?.addEventListener("click", () => togglePanel("git", true));
  $("#spPrView", body)?.addEventListener("click", () => openPRView(root, S.spPr.data.pr.number));
  $("#spReady", body)?.addEventListener("click", async () => { try { await post("/api/git/pr", {root, action: "ready", pr: S.spPr.data.pr.number}); toast("Marked ready for review"); S.spPr.data = null; S.spPr.t = 0; } catch (e) { toast(e.message, 5000); } });
  $("#spDraft", body)?.addEventListener("click", async () => { const t = await ask({title: "Open a draft pull request", text: "Pushes this branch and opens a draft on GitHub.", value: S.spPr.data.branch, ok: "Open draft"}); if (t) { try { const r = await post("/api/git", {root, action: "pr", title: t, draft: true}); toast("Draft pull request opened"); S.spPr.data = null; S.spPr.t = 0; if (r.pr) window.open?.(r.pr, "_blank", "noopener"); } catch (e) { toast(e.message, 5000); } } });
  bgStops(body, sid, () => S.spTick?.(false));
}
function openGithubPicker(opts = {}) {
  const sc = document.createElement("div"); sc.className = "scrim dlg-scrim";
  const gtitle = opts.title || "Work on a GitHub repository";
  sc.innerHTML = `<div class="dlg fb ghp" role="dialog" aria-modal="true" aria-label="${esc(gtitle)}"><h3>${esc(gtitle)}</h3>
    <p>Pick a repository. meshpool keeps its own copy and works there, so it doesn’t need to be on this computer first.</p>
    <input id="ghQ" placeholder="Search your repositories, or type owner/name" spellcheck="false" autocomplete="off" aria-label="Search repositories">
    <ul class="fblist" id="ghList" role="listbox"><li class="pnote">Loading...</li></ul>
    <div id="ghBr" class="ghbr" hidden><label>Branch<select id="ghSel"></select></label><label class="chk"><input type="checkbox" id="ghNewOn"> New branch from it</label><input id="ghNewName" placeholder="New branch name" hidden></div>
    <div class="row"><span class="fbsel" id="ghMsg"></span><button class="btn" data-a="0">Cancel</button><button class="btn primary" id="ghGo" disabled title="Choose a repository first">${esc(opts.cta || "Start chat")}</button></div></div>`;
  document.body.appendChild(sc);
  let repo = null, qT = null;
  const done = () => { sc.remove(); document.removeEventListener("keydown", key, true); };
  const key = e => { if (e.key === "Escape") { e.stopPropagation(); done(); } };
  document.addEventListener("keydown", key, true);
  sc.addEventListener("mousedown", e => { if (e.target === sc) done(); });
  $("[data-a='0']", sc).onclick = done;
  const list = $("#ghList", sc), msg = $("#ghMsg", sc);
  const load = async () => {
    try {
      const r = await api("/api/github/repos?q=" + encodeURIComponent($("#ghQ", sc).value.trim()));
      list.innerHTML = r.repos.length ? r.repos.map((x, i) => `<li><button data-i="${i}" class="${repo?.full_name === x.full_name ? "act" : ""}">${ICON.pr}<span class="ghn"><b>${esc(x.full_name)}</b>${x.private ? `<span class="spc">private</span>` : ""}${x.cloned ? `<span class="spc">ready</span>` : ""}<small>${esc(x.description)}</small></span></button></li>`).join("") : `<li class="pnote">No repositories match.</li>`;
      $$("[data-i]", list).forEach(b => b.onclick = () => pick(r.repos[+b.dataset.i]));
    } catch (e) {
      list.innerHTML = `<li class="pnote">${esc(e.message)} ${/Connect GitHub/.test(e.message) ? `<button class="linkbtn" id="ghConn">Connect GitHub</button>` : ""}</li>`;
      $("#ghConn", sc)?.addEventListener("click", () => { done(); openSettings("connectors"); });
    }
  };
  const pick = async x => {
    repo = x; $$("#ghList button", sc).forEach(b => b.classList.toggle("act", b.textContent.includes(x.full_name))); $("#ghGo", sc).disabled = true; msg.textContent = "Loading branches...";
    try {
      const b = await api("/api/github/branches?repo=" + encodeURIComponent(x.full_name));
      $("#ghSel", sc).innerHTML = b.branches.map(n => `<option ${n === b.default ? "selected" : ""}>${esc(n)}</option>`).join(""); $("#ghBr", sc).hidden = false; $("#ghGo", sc).disabled = false; msg.textContent = x.full_name;
    } catch (e) { msg.textContent = e.message; }
  };
  $("#ghQ", sc).oninput = () => { clearTimeout(qT); qT = setTimeout(load, 250); };
  $("#ghNewOn", sc).onchange = e => { $("#ghNewName", sc).hidden = !e.target.checked; if (e.target.checked) $("#ghNewName", sc).focus(); };
  $("#ghGo", sc).onclick = async () => {
    const mk = $("#ghNewOn", sc).checked, nm = $("#ghNewName", sc).value.trim(); if (mk && !nm) { msg.textContent = "Name the new branch."; return; }
    $("#ghGo", sc).disabled = true; msg.textContent = "Getting the repository ready. A large one can take a minute...";
    try {
      const r = await post("/api/github/workspace", {repo: repo.full_name, branch: mk ? nm : $("#ghSel", sc).value, create: mk, base: $("#ghSel", sc).value});
      done(); await loadProjects();
      if (opts.onReady) return opts.onReady(r);
      renderSide(); newThread(r.path); toast(`${r.name} on ${r.branch} is ready`);
    } catch (e) { msg.textContent = e.message; $("#ghGo", sc).disabled = false; }
  };
  load(); $("#ghQ", sc).focus();
}

/* ================================== settings ================================== */
/* The settings window (openSettings, the seven pages and their tabs) is in settings.js. */
// Developer details (qa1-009, -010): engineering wording and set-up (agent engines, model addresses, tool commands) stay
// behind one switch that is off for everyone until they turn it on.
const devOn = () => { try { return localStorage.getItem("mp_dev") === "1"; } catch (e) { return false; } };
const devRow = () => `<div class="devrow"><label class="switch"><input type="checkbox" id="devSw" ${devOn() ? "checked" : ""} aria-label="Show developer details"><span></span></label><span>Show developer details</span></div>`;
function devBind(b, sec) { $("#devSw", b)?.addEventListener("change", e => { try { localStorage.setItem("mp_dev", e.target.checked ? "1" : "0"); } catch (x) { /* private mode */ } renderSection(sec); }); }
// Which skills a banker or analyst would look for (qa1-010): finance and office work first, software work behind developer details.
const SKILL_FIN = /\b(financ\w*|valuation|dcf|lbo|comps?|earnings|portfolio|invest\w*|equity|credit|budget\w*|forecast\w*|variance|reconcil\w*|audit|accounting|ledger|journal|spreadsheet|excel|workbook|xlsx|deck|slides?|powerpoint|pptx|word|docx|pdf|memo|report\w*|research|summar\w*|meeting|email|contract|legal|market|pitch|model(?:l?ing)?|sec|filing\w*|10-?k)\b/i;
const SKILL_DEV = /\b(api|rest|graphql|next\.?js|react|vue|angular|node\w*|typescript|javascript|python|django|flask|rust|golang|java|kotlin|swift|docker\w*|kubernetes|k8s|terraform|git|github|gitlab|ci|cd|devops|deploy\w*|debug\w*|refactor\w*|lint\w*|unit-?test\w*|tdd|pytest|jest|code|coding|codebase|repo|repository|pull-?request|pr|commit|branch|compiler|frontend|backend|database|migration\w*|orm|css|html|tailwind|webpack|vite|npm|pip|sdk|cli|microservice\w*|architecture|system-?design|security-?review|engineering|developer|programming|software|bug)\b/i;
function skillKind(s) {
  const t = `${s.name || ""} ${s.description || ""}`.replace(/_/g, " ");
  if (SKILL_FIN.test(t) && !/\b(api|code|git|deploy\w*|typescript|react|next\.?js|docker\w*)\b/i.test(String(s.name || ""))) return "finance";
  return SKILL_DEV.test(t) ? "dev" : "other";
}
const PLAIN_AGENT = {"meshpool-auto": "Chooses the right way of working for each task and tells you which one it used.",
  "meshpool-work": "Makes Word, Excel and PowerPoint files, reads PDFs and does research. Every deck and workbook is checked before it reaches you."};
// What the system lets meshpool do, in Settings > Permissions. The Mac asks when Allow is pressed and waits for the
// answer as long as it takes, so the row says so and is read again until the answer is in; the page never waits for it.
const PERM_STATE = {allowed: "perm_allowed", allowed_before: "perm_allowed_before", denied: "perm_denied", not_asked: "perm_not_asked", asking: "perm_asking", failed: "perm_failed"};
function permRows(ul, r) {
  if (!ul?.isConnected) return;
  const mac = r.platform === "darwin", st = x => PERM_STATE[x.state] ? T("settings." + PERM_STATE[x.state]) + " " : "";
  ul.innerHTML = r.rows.map(x => `<li data-state="${esc(x.state || "")}"><span class="dot ${x.ok === true ? "" : "wait"}" style="margin-top:8px;${x.ok === true ? "background:var(--add)" : ""}"></span><span class="tg"><b>${esc(x.name)}</b><small>${esc(st(x) + x.why)}</small></span>${!mac || x.state === "asking" || (x.ok === true && x.state !== "allowed_before") ? "" : `<button class="btn" data-perm="${esc(x.id)}">${x.ok === true ? T("settings.perm_check_again") : x.ok === false || x.id === "folders" ? T("settings.perm_allow") : T("settings.perm_open_settings")}</button>`}</li>`).join("");
  $$("[data-perm]", ul).forEach(x => x.onclick = () => permAsk(ul, x.dataset.perm));
  clearTimeout(ul.permT);
  if (r.asking) ul.permT = setTimeout(() => ul.isConnected && permAsk(ul), 1500);
}
async function permAsk(ul, id) {
  try { permRows(ul, await post("/api/permissions", id ? {id} : {})); } catch (e) { if (id) toast(e.message, 5000); }
}
// The element a Settings page draws into: the page the latest renderSection made (company.js), read synchronously at
// the start of a render, so a render that finishes late draws into its own page and never over a newer one.
function settingsPage() { return window.SET_PAGE?.isConnected ? window.SET_PAGE : $("#mbody"); }
async function renderSection(sec) {
  const b = settingsPage(); b.classList.add("loading");
  new MutationObserver((_, o) => { b.classList.remove("loading"); b.scrollTop = 0; o.disconnect(); }).observe(b, {childList: true});
  const close = `<button class="iconbtn mclose" aria-label="Close settings">${ICON.x}</button>`;
  const done = () => $(".mclose", b)?.addEventListener("click", () => closeSettings());
  await loadSettings();
  const F = S.settings.fields; const get = k => F.find(x => x.key === k) || {};
  if (sec === "models") {
    if (!S.models) await loadModels();
    const M = S.models;
    b.innerHTML = `${close}<h3>Models</h3><p class="lead">${devOn() ? `Every model your meshpool account can use on ${esc(M.base_url)}.` : "The models you can use."} Star the ones you use most; they show first in the picker.</p>
      <div style="display:flex;gap:8px;margin-bottom:12px"><input id="smq" class="btn" style="flex:1;text-align:left;font-weight:400" placeholder="Search models"><button class="btn" id="smr">${ICON.refresh} Refresh</button></div>
      ${M.error ? `<div class="res bad">${esc(devOn() ? M.error : "The list of models could not be loaded. Check your connection and press Refresh.")}</div>` : ""}<ul class="rows2" id="sml"></ul>${devRow()}`;
    devBind(b, "models");
    const draw = () => {
      const q = $("#smq").value.trim().toLowerCase();
      $("#sml").innerHTML = M.models.filter(m => !q || (m.id + " " + modelLabel(m.id, M.models)).toLowerCase().includes(q)).map(m => `<li><span class="tg"><b>${esc(modelLabel(m.id, M.models))}</b><small>${esc(m.provider)}${devOn() && m.context ? ` · ${fmt(m.context)} context` : ""}${(m.caps || []).length ? " · " + esc(devOn() ? m.caps.join(", ") : m.caps.map(c => c === "vision" ? "reads images" : c).join(", ")) : ""}</small></span>
        ${m.id === M.default ? `<span class="badge modified">Default</span>` : `<button class="btn" data-def="${esc(m.id)}">Make default</button>`}
        <button class="iconbtn" data-fav="${esc(m.id)}" title="Favorite" style="color:${M.favorites.includes(m.id) ? "var(--warn)" : "var(--ink-3)"}">${ICON.star}</button></li>`).join("") || `<li class="pnote">No models.</li>`; nameRows($("#sml"));
      // A refused change says why; it used to end in an unhandled promise rejection and nothing on screen.
      $$("[data-def]", b).forEach(x => x.onclick = async () => { try { S.models = await post("/api/models/default", {id: x.dataset.def}); } catch (e) { return toast(e.message, 6000); } Object.assign(M, S.models); draw(); renderBar(); });
      $$("[data-fav]", b).forEach(x => x.onclick = async () => { try { S.models = await post("/api/models/favorite", {id: x.dataset.fav, on: !M.favorites.includes(x.dataset.fav)}); } catch (e) { return toast(e.message, 6000); } Object.assign(M, S.models); draw(); });
    };
    $("#smq").oninput = draw; $("#smr").onclick = async () => { await refreshModels(); Object.assign(M, S.models); renderSection("models"); }; draw();
  } else if (sec === "personal") {
    const a = await api("/api/assistant");
    b.innerHTML = `${close}<h3>Instructions and memory</h3><p class="lead">Every agent reads these at the start of each new chat, so you do not repeat yourself.</p>
      <label class="field" style="max-width:none"><span>Instructions for every chat</span><textarea id="paIns" rows="6" placeholder="For example: Be direct and concise. No em dashes. I work in strategy and finance in the GCC.">${esc(a.instructions)}</textarea><small>How you want answers: tone, format, what to avoid, context about your work.</small></label>
      <label class="switchrow"><input type="checkbox" id="paInsOn" ${a.settings.instructions_on ? "checked" : ""}> Use these instructions</label>
      <div class="field" style="max-width:none;margin-top:16px"><span>Memory</span><p class="lead" style="margin:4px 0 8px">${a.memory.split("\n").filter(x => x.trim()).length} things remembered.</p><button class="btn" id="paMemPage">Open What meshpool knows</button></div>
      <label class="switchrow"><input type="checkbox" id="paMemOn" ${a.settings.memory_on ? "checked" : ""}> Let agents use and add to memory</label>
      <label class="switchrow"><input type="checkbox" id="paEdits" ${a.settings.learn_from_edits ? "checked" : ""}> Learn from my edits to files meshpool makes</label>
      ${a.org_memory ? `<div class="field" style="max-width:none;margin-top:16px"><span>Organization memory (preview)</span><p class="lead" style="margin:4px 0 8px">Facts your team shares, used in new chats next to your own. Nothing is shared unless you choose a fact.</p>
        <label class="field" style="max-width:none"><span>Address</span><input id="orgUrl" value="${esc(a.org_memory.url)}" placeholder="https://example.com" autocomplete="off"></label>
        <label class="field" style="max-width:none"><span>Key</span><input id="orgKey" type="password" value="" placeholder="${esc(a.org_memory.key_hint || "Paste your key")}" autocomplete="off"></label>
        <label class="switchrow"><input type="checkbox" id="orgOn" ${a.org_memory.on ? "checked" : ""}> Use organization memory</label>
        <div style="display:flex;gap:8px;margin-top:8px"><button class="btn" id="orgSave">Save</button><button class="btn" id="orgTest">Test connection</button></div><div class="res" id="orgRes"></div></div>` : ""}
      <div style="display:flex;gap:8px;margin-top:12px"><button class="btn primary" id="paSave">Save</button></div><div class="res" id="paRes"></div>
      <p class="lead" style="margin-top:16px">Coming from ChatGPT, Codex or another assistant? <button class="linkbtn" id="paImport">Import your chats and context</button></p>`;
    $("#paImport").onclick = () => renderSection("import");
    if (a.org_memory) {
      const orgBody = () => ({url: $("#orgUrl").value.trim(), key: $("#orgKey").value, on: $("#orgOn").checked});
      const orgRes = (t, bad) => { $("#orgRes").className = "res " + (bad ? "bad" : "ok"); $("#orgRes").textContent = t; };
      $("#orgSave").onclick = async () => { try { const r = await post("/api/assistant", {action: "org_memory_save", ...orgBody()}); a.org_memory = r.org_memory; $("#orgKey").value = ""; orgRes("Saved."); } catch (e) { orgRes(e.message, true); } };
      $("#orgTest").onclick = async () => { try { const r = await post("/api/assistant", {action: "org_memory_test", url: $("#orgUrl").value.trim(), key: $("#orgKey").value}); orgRes(r.org_test.text, !r.org_test.ok); } catch (e) { orgRes(e.message, true); } };
    }
    $("#paMemPage").onclick = () => { closeSettings?.(); goPage("memory"); };
    $("#paSave").onclick = async () => {
      try {
        // Send only what this person changed on the page, never the whole snapshot it loaded (M19-01).
        if ($("#paIns").value !== a.instructions) await post("/api/assistant", {action: "instructions", text: $("#paIns").value, base: a.instructions});
        const sw = {}; for (const [k, id] of [["memory_on", "paMemOn"], ["instructions_on", "paInsOn"], ["learn_from_edits", "paEdits"]]) if ($("#" + id).checked !== !!a.settings[k]) sw[k] = $("#" + id).checked;
        if (Object.keys(sw).length) await post("/api/assistant", {action: "settings", ...sw});
        a.instructions = $("#paIns").value; Object.assign(a.settings, sw);
        RES("paRes").className = "res ok"; RES("paRes").textContent = "Saved. New chats use it.";
      } catch (e) { RES("paRes").className = "res bad"; RES("paRes").textContent = e.message; }
    };
  } else if (sec === "import") {
    b.innerHTML = `${close}<div id="impAgents"></div><div id="impBox"></div>`;
    importPanel($("#impAgents", b));
    await contextPanel($("#impBox", b));
  } else if (sec === "about") {
    const a = await api("/api/about");
    b.innerHTML = `${close}<img class="logo" src="${logoSrc()}" alt="meshpool" style="height:30px;margin-bottom:12px"><h3>meshpool ${esc(a.version)}${/^0\./.test(a.version) ? " beta" : ""}</h3>
      <p class="lead">Made by meshpool. <a href="https://meshpool.ai" target="_blank" rel="noopener">meshpool.ai</a> · <button class="linkbtn" id="aboutDiag">Copy diagnostics</button></p>
      <div class="updbox" id="updBox"><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><button class="btn" id="updCheck">Check for updates</button><span class="res" id="updRes" style="margin:0"></span></div><div id="updMore"></div></div>
      <details style="margin-top:16px"><summary class="linkbtn" style="display:inline-block">Third-party software</summary><pre class="lic">${esc(a.third_party)}</pre></details>`;
    $("#aboutDiag").onclick = () => showDiagnostics();
    updatePanel(S.upd);
    $("#updCheck").onclick = async () => { RES("updRes").className = "res"; RES("updRes").textContent = "Checking..."; updatePanel(await checkUpdate(true)); };
  } else if (sec === "web") {
    const keys = ["BRAVE_SEARCH_API_KEY", "TAVILY_API_KEY", "SERPER_API_KEY", "SEARXNG_URL"];
    b.innerHTML = `${close}<h3>Web search</h3><p class="lead">Every agent can search the web, read pages and PDFs, and research a question across many sources at once, without opening a browser. It works with no setup through free search engines. For heavy research, add a key below: searches get faster and are never limited.</p>
      ${keys.map(k => { const f = get(k); return `<label class="field"><span>${esc(f.label)}</span>${f.key === "SEARXNG_URL" ? `<input data-wk="${k}" spellcheck="false" value="${esc(f.value || "")}" placeholder="http://localhost:8888">` : `<input data-wk="${k}" type="password" autocomplete="off" spellcheck="false" placeholder="${f.set ? "Saved, " + esc(f.hint) : "Not set"}">`}<small>${esc(f.help)}</small></label>`; }).join("")}
      ${(() => { const f = get("MH_SHARP_FETCH"); if (!f) return ""; const v = f.value || "fallback"; return `<label class="field"><span>${esc(f.label)}</span><select data-wk="MH_SHARP_FETCH">${["fallback", "first", "off"].map(o => `<option value="${o}"${o === v ? " selected" : ""}>${o}</option>`).join("")}</select><small>${esc(f.help)}</small></label>`; })()}
      <div style="display:flex;gap:8px"><button class="btn primary" id="wSave">Save</button><button class="btn" id="wTest">Test search</button></div><div class="res" id="wRes"></div>`;
    $("#wSave").onclick = async () => { const values = {}; $$("[data-wk]", b).forEach(x => { if (x.value.trim() || x.dataset.wk === "SEARXNG_URL" || x.dataset.wk === "MH_SHARP_FETCH") values[x.dataset.wk] = x.value.trim(); }); try { await post("/api/settings", {values}); RES("wRes").className = "res ok"; RES("wRes").textContent = "Saved."; } catch (e) { RES("wRes").className = "res bad"; RES("wRes").textContent = e.message; } };
    $("#wTest").onclick = async () => { RES("wRes").className = "res"; RES("wRes").textContent = "Searching..."; try { const r = await post("/api/web-test"); RES("wRes").className = "res " + (r.ok ? "ok" : "bad"); RES("wRes").textContent = r.ok ? `Search works: ${r.count} results in ${r.seconds} s, first: ${r.first}` : r.error; } catch (e) { RES("wRes").className = "res bad"; RES("wRes").textContent = e.message; } };
  } else if (sec === "connectors") {
    if (!S.brandIcons) loadMarks().then(() => document.querySelectorAll("#cnl > li").forEach(li => {
      const t = li.querySelector(".clogo"); if (t) t.outerHTML = connLogo({id: li.dataset.id, name: li.querySelector("b")?.textContent || ""});
    }));
    const cats = ["Connected", "Market data and research", "Email and calendar", "Files and documents", "Projects and tasks",
      "Chat and meetings", "CRM and sales", "Marketing and web", "Design and content", "Finance and payments", "Automation", "Developer tools", "Cloud and databases", "Yours"];
    const redirect = `${location.origin}/oauth/callback`;
    const say = (t, cls = "") => { RES("cnRes").className = "res " + cls; RES("cnRes").textContent = t; };
    const row = c => {
      const cat = c.connected ? "Connected" : c.custom ? "Yours" : c.category || "Yours";
      const btn = c.connected ? `<label class="chk" title="Chats can read from it but not change anything: its create, update, delete and send tools are left out"><input type="checkbox" data-ro="${esc(c.id)}" ${c.read_only ? "checked" : ""}> Read only</label><label class="switch" title="Use in new chats"><input type="checkbox" data-on="${esc(c.id)}" ${c.enabled ? "checked" : ""} aria-label="Use ${esc(c.name)}"><span></span></label><button class="btn" data-test="${esc(c.id)}">Test</button><button class="btn" data-off="${esc(c.id)}">${c.auth === "none" ? "Turn off" : "Disconnect"}</button>`
        : c.auth === "none" ? `<button class="btn primary" data-turnon="${esc(c.id)}">Turn on</button>`
        : cgAsks(c) ? cgButton(c)
        : c.auth === "oauth" ? `<button class="btn primary" data-go="${esc(c.id)}">${c.expired ? "Sign in again" : "Connect"}</button>`
        : c.auth === "device" ? `<button class="btn primary" data-msdev="${esc(c.id)}">Connect</button>`
        : c.auth === "terminal" ? `<button class="btn primary" data-terminal="${esc(c.id)}">Connect</button>` : "";
      return `<li data-id="${esc(c.id)}" data-cat="${esc(cat)}" data-text="${esc((c.name + " " + c.description + " " + (c.category || "") + " " + (c.keywords || "")).toLowerCase())}" data-name="${esc(c.name.toLowerCase())}">${connLogo(c)}<span class="tg"><b>${esc(c.name)}</b>${c.connected ? ` <span class="badge added">${c.auth === "none" ? "On" : "Connected"}</span>` : c.expired ? ` <span class="badge deleted">Sign in again</span>` : c.auth === "none" ? ` <span class="badge">No sign-in</span>` : ""}<small>${esc(c.description)}</small>
        ${c.id === "github" && !c.connected ? `<span class="row" style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">${c.can_sign_in ? `<button class="btn primary" data-ghdev="1">Sign in with GitHub</button>` : ""}<button class="btn ${c.can_sign_in ? "" : "primary"}" data-ghfound="1">Use the GitHub login on this computer</button><a class="btn" href="https://github.com/settings/tokens/new?scopes=repo,workflow,read:org&amp;description=meshpool" target="_blank" rel="noopener">Create a token</a></span>` : ""}
        ${c.auth === "token" && !c.connected ? `<span class="keyrow" style="margin-top:4px"><input type="password" data-tok="${esc(c.id)}" placeholder="Paste a token" autocomplete="off" spellcheck="false"><button class="btn" data-save="${esc(c.id)}">Save</button></span><small>${esc(c.token_help)}</small>` : ""}
        ${cgPanel(c)}</span>${btn}</li>`;
    };
    const filter = () => {
      const q = ($("#cnq")?.value || "").trim().toLowerCase(), cat = S.cnCat || "";
      const lis = $$("#cnl > li", b);
      lis.forEach(li => {
        const sc = q ? fuzzyScore(q, li.dataset.name || "", li.dataset.text) : 1;
        li.dataset.score = sc;
        li.hidden = sc <= 0 || (cat && li.dataset.cat !== cat);
      });
      if (q) lis.sort((x, z) => z.dataset.score - x.dataset.score).forEach(li => li.parentNode.appendChild(li));   // best match first
      $$("[data-cncat]", b).forEach(x => x.classList.toggle("primary", x.dataset.cncat === cat));
    };
    const signIn = (r, id) => {                       // poll until the browser sign-in finished
      if (r.needs_client) { S.cgOpen = r.needs_client; draw(r.connectors); $(`#cnl form[data-cg="${CSS.escape(r.needs_client)}"]`)?.scrollIntoView({block: "nearest"}); return; }
      RES("cnRes").className = "res"; RES("cnRes").innerHTML = `${connLogo((r.connectors || S.connCache || []).find(c => c.id === id) || {id})}Finish signing in in the ${r.inapp ? "Browser panel" : "browser window"}. <a href="${esc(r.url)}" target="_blank" rel="noopener">Open the sign-in page again</a>`;
      const t0 = Date.now(), again = () => { const x = $(`[data-go="${CSS.escape(id)}"]`, b); if (x) { x.disabled = false; x.textContent = "Connect"; } };
      const tick = async () => {
        if (!$("#cnl")) return;
        const l = (await api("/api/connectors")).connectors, c = l.find(x => x.id === id);
        if (!c) return;
        if (c.connected) { S.cgOpen = ""; S.connCache = l; draw(l); say(T("cg.connected", {name: c.name}), "ok"); return; }
        if (c.signin_error) { again(); say(cgSaid(c.signin_error), "bad"); return; }
        if (Date.now() - t0 < 900000) setTimeout(tick, 2000); else { again(); say(T("cg.too_long", {name: c.name}), "bad"); }
      };
      setTimeout(tick, 2000);
    };
    const draw = rows => {
      const order = c => (c.connected ? 0 : 1);
      b.innerHTML = `${close}<h3>${T("set.connectors")}</h3><p class="lead">Connect the apps you work in. Every agent can then use them as tools. Sign-in happens between this computer and the app itself: meshpool keeps the access on this computer only and runs no server in between.</p>
        <div class="cnbar"><input id="cnq" placeholder="Search ${rows.length} apps" spellcheck="false" value="${esc(S.cnQ || "")}"><span class="cnchips"><button class="btn${S.cnCat ? "" : " primary"}" data-cncat="">All</button>${cats.filter(k => rows.some(c => (c.connected ? "Connected" : c.custom ? "Yours" : c.category) === k)).map(k => `<button class="btn" data-cncat="${esc(k)}">${esc(k)}</button>`).join("")}</span></div>
        <div class="res" id="cnRes"></div>
        <ul class="rows2" id="cnl">${[...rows].sort((x, z) => order(x) - order(z)).map(row).join("")}</ul>
        <h3 style="font-size:16px;margin:16px 0 4px">Add another app</h3><p class="lead" style="font-size:13px">Any app with a remote MCP server works. Paste its address; meshpool works out whether it needs nothing, a token or a browser sign-in. For a key that goes in another header, paste it as <code>Header-Name: value</code>.</p>
        <div class="cform"><input id="cxName" placeholder="Name" spellcheck="false"><input id="cxUrl" placeholder="https://mcp.example.com/mcp" spellcheck="false"><input id="cxTok" type="password" placeholder="${T('settings.token_optional')}" title="${T('settings.token_or_api_key')}" aria-label="${T('settings.token_or_api_key')}" autocomplete="off"><button class="btn primary" id="cxAdd">Add</button></div>
        <details style="margin-top:8px"><summary class="linkbtn" style="display:inline;padding-left:0">More options: your own sign-in client</summary><span class="keyrow" style="margin-top:4px"><input id="cxCid" placeholder="Client ID" autocomplete="off" spellcheck="false"><input id="cxSec" type="password" placeholder="Client secret" autocomplete="off" spellcheck="false"></span><small class="muted">For apps that only sign in apps they know. Redirect URL: <code>${esc(redirect)}</code></small></details>`; nameRows($("#cnl"));
      done();
      $("#cnq", b).oninput = () => { S.cnQ = $("#cnq", b).value; filter(); };   // b: drawn late, after another section opened, it is detached
      $$("[data-cncat]", b).forEach(x => x.onclick = () => { S.cnCat = x.dataset.cncat; filter(); });
      filter();
      $("#cxAdd").onclick = async () => {
        const url = $("#cxUrl").value.trim(); if (!url) { say("Paste the address of the app's MCP server first.", "bad"); $("#cxUrl").setAttribute("aria-invalid", "true"); $("#cxUrl").focus(); return; }
        $("#cxAdd").disabled = true; say("Checking the server...");
        const r = await act({action: "custom", name: $("#cxName").value.trim(), url, token: $("#cxTok").value.trim(), client_id: $("#cxCid").value.trim(), client_secret: $("#cxSec").value.trim()}); $("#cxAdd").disabled = false;
        if (!r) return;
        S.connCache = r.connectors; S.cnCat = ""; draw(r.connectors);
        if (r.url || r.needs_client) signIn(r, r.id); else say(r.message || "Added. New chats can use it.", "ok");
      };
      const act = async body => { try { const r = await post("/api/connectors", body); return r; } catch (e) { say(cgSaid(e.message), "bad"); return null; } };
      cgBind(b, {act: body => post("/api/connectors", body), signIn, draw, say});
      $$("[data-go]", b).forEach(x => x.onclick = async () => {
        x.disabled = true; x.textContent = "Opening sign-in...";
        const r = await act({action: "connect", id: x.dataset.go});
        if (!r) { x.disabled = false; x.textContent = "Connect"; return; }
        signIn(r, x.dataset.go);
      });
      $$("[data-turnon]", b).forEach(x => x.onclick = async () => {
        x.disabled = true;
        const r = await act({action: "enable", id: x.dataset.turnon, on: true}); if (!r) { x.disabled = false; return; }
        draw(r.connectors); say("Checking it...");
        const t = await act({action: "check", id: x.dataset.turnon}); if (t) say(t.ok ? `On: ${t.tools.length} tools. New chats can use it.` : t.error, t.ok ? "ok" : "bad");
      });
      $$("[data-test]", b).forEach(x => x.onclick = async () => {
        x.disabled = true; say("Testing...");
        const t = await act({action: "check", id: x.dataset.test}); x.disabled = false;
        if (t) say(t.ok ? `Works: ${t.tools.length} tools (${t.tools.slice(0, 6).join(", ")}${t.tools.length > 6 ? ", ..." : ""}).` : t.error, t.ok ? "ok" : "bad");
      });
      $("[data-ghfound]", b)?.addEventListener("click", async e => {
        e.target.disabled = true; RES("cnRes").className = "res"; RES("cnRes").textContent = "Looking for a GitHub login on this computer...";
        const r = await act({action: "github_found", id: "github"}); e.target.disabled = false;
        if (r) { S.connCache = r.connectors; draw(r.connectors); RES("cnRes").className = "res ok"; RES("cnRes").textContent = r.message; }
      });
      $("[data-ghdev]", b)?.addEventListener("click", async () => {
        const r = await act({action: "github_device", id: "github"}); if (!r) return;
        RES("cnRes").className = "res"; RES("cnRes").innerHTML = `Enter this code on GitHub: <b class="ucode">${esc(r.user_code)}</b> <a href="${esc(r.url)}" target="_blank" rel="noopener">Open github.com/login/device</a>`;
        const tick = async () => {
          if (!$("#cnl")) return;
          let q; try { q = await post("/api/connectors", {action: "github_poll", id: "github"}); } catch (e) { return; }
          if (q.status === "done") { S.connCache = q.connectors; draw(q.connectors); RES("cnRes").className = "res ok"; RES("cnRes").textContent = `Connected to GitHub${q.login ? " as " + q.login : ""}.`; return; }
          if (q.status === "failed") { RES("cnRes").className = "res bad"; RES("cnRes").textContent = q.error; return; }
          setTimeout(tick, (q.interval || r.interval || 5) * 1000);
        };
        setTimeout(tick, (r.interval || 5) * 1000);
      });
      $("[data-terminal]", b)?.addEventListener("click", async e => {
        e.target.disabled = true; say("Looking for the Bloomberg Terminal...");
        let r = await act({action: "terminal_connect", id: "bloomberg"});
        if (r && !r.ok && r.problem === "library") { say("Installing Bloomberg's API library (one time)..."); r = await act({action: "terminal_connect", id: "bloomberg", install: true}); }
        e.target.disabled = false; if (!r) return;
        S.connCache = r.connectors; draw(r.connectors);
        say(r.ok ? "Connected to your Bloomberg Terminal. New chats can read prices, fundamentals and estimates from it." : r.message, r.ok ? "ok" : "bad");
      });
      $("[data-msdev]", b)?.addEventListener("click", async e => {
        e.target.disabled = true; say("Starting the Microsoft sign-in...");
        const r = await act({action: "ms365_device", id: "microsoft-365"}); e.target.disabled = false; if (!r) return;
        RES("cnRes").className = "res"; RES("cnRes").innerHTML = `Enter this code on Microsoft's page: <b class="ucode">${esc(r.user_code)}</b> <a href="${esc(r.url)}" target="_blank" rel="noopener">Open the sign-in page</a>`;
        const tick = async () => {
          if (!$("#cnl")) return;
          let q; try { q = await post("/api/connectors", {action: "ms365_poll", id: "microsoft-365"}); } catch (err) { return; }
          if (q.status === "done") { S.connCache = q.connectors; draw(q.connectors); say("Connected to Microsoft 365. New chats can read your mail, calendar and files.", "ok"); return; }
          if (q.status === "failed") { say(q.error, "bad"); return; }
          setTimeout(tick, (q.interval || 3) * 1000);
        };
        setTimeout(tick, 3000);
      });
      $$("[data-save]", b).forEach(x => x.onclick = async () => { const v = $(`[data-tok="${x.dataset.save}"]`, b).value.trim(); if (!v) return; const r = await act({action: "token", id: x.dataset.save, token: v}); if (r) { S.connCache = r.connectors; draw(r.connectors); const t = await act({action: "check", id: x.dataset.save}); if (t) say(t.ok ? `Connected: ${t.tools.length} tools.` : t.error, t.ok ? "ok" : "bad"); } });
      $$("[data-on]", b).forEach(x => x.onchange = async () => { const r = await act({action: "enable", id: x.dataset.on, on: x.checked}); if (r) draw(r.connectors); });
      $$("[data-ro]", b).forEach(x => x.onchange = async () => { const r = await act({action: "read_only", id: x.dataset.ro, on: x.checked}); if (r) { draw(r.connectors); say(x.checked ? "Read only: new chats get only its read tools." : "New chats get all its tools again.", "ok"); } });
      $$("[data-off]", b).forEach(x => x.onclick = async () => { if (!await ask({title: "Disconnect this app?", text: rows.find(c => c.id === x.dataset.off)?.own_client ? T("cg.keeps_client") : "Chats stop using it. You can connect it again any time.", ok: "Disconnect", danger: true})) return; const r = await act({action: "disconnect", id: x.dataset.off}); if (r) draw(r.connectors); });
    };
    draw((await api("/api/connectors")).connectors);
    return;
  } else if (sec === "skills") {
    await loadSkills();
    b.innerHTML = `${close}<h3>Skills</h3><p class="lead">Skills are instructions the agent loads when a task matches, or when you type <code>$name</code> in the message box. ${devOn() ? "They use the same SKILL.md format as Codex and Hermes, and meshpool shares them with every agent." : "Switch on the ones you want; meshpool shares them with every agent."}</p>
      <div class="dropzone" id="skDrop" tabindex="0" role="button">Drop a skill folder, a .zip or a SKILL.md here, or click to choose files<input type="file" id="skFile" multiple hidden></div>
      <div class="res bad" id="skBad" role="status" hidden></div>
      <ul class="rows2" id="skl"></ul>
      <details><summary class="btn" style="display:inline-block">Write a new skill</summary>
        <div style="margin-top:12px"><label class="field"><span>Name</span><input id="skName" placeholder="e.g. release-notes"></label>
        <label class="field"><span>When to use it (one line)</span><input id="skDesc" placeholder="Write release notes from the commits since the last tag."></label>
        <label class="field"><span>Instructions</span><textarea id="skBody" class="code" placeholder="Step-by-step instructions the agent follows."></textarea></label>
        <button class="btn primary" id="skCreate">Create skill</button></div></details>
      <div class="res" id="skRes"></div>${devOn() ? `<div style="display:flex;gap:8px;margin-top:8px"><button class="btn" id="skImp">Import from other apps</button><button class="btn" id="skOpen">Browse the skills folder</button></div>` : ""}<div id="skImpBox" style="margin-top:8px"></div>${devRow()}`;
    devBind(b, "skills");
    if ($("#skImp")) $("#skImp").onclick = () => importPanel($("#skImpBox"), r => { if (r) renderSection("skills"); });
    const drawSk = () => {
      const bad = $("#skBad"), pb = S.skillProblems || [];       // B2: a skill that could not be read is named, not hidden
      if (bad) { bad.hidden = !pb.length; bad.innerHTML = skillProblemsHtml(pb); }
      const all = S.skills, shownSk = (devOn() ? [...all] : all.filter(x => skillKind(x) !== "dev")), hiddenSk = all.length - shownSk.length;
      shownSk.sort((x, y) => (skillKind(x) === "finance" ? 0 : 1) - (skillKind(y) === "finance" ? 0 : 1));        // finance work first
      $("#skl").innerHTML = shownSk.map(s => `<li><label class="switch"><input type="checkbox" data-id="${esc(s.id)}" ${s.enabled ? "checked" : ""} aria-label="Use ${esc(s.name)}"><span></span></label><span class="tg"><b>$${esc(s.name)}</b><small class="clip2" title="${esc(s.description)}">${esc(s.description)}</small></span><button class="btn" data-edit="${esc(s.id)}">Edit</button><button class="iconbtn" data-rm="${esc(s.id)}" aria-label="Remove ${esc(s.name)}">${ICON.x}</button></li>`).join("") || `<li class="pnote">No skills yet.</li>`; nameRows($("#skl"));
      if (hiddenSk > 0) $("#skl").insertAdjacentHTML("beforeend", `<li class="pnote">${hiddenSk} skill${hiddenSk === 1 ? "" : "s"} for software work ${hiddenSk === 1 ? "is" : "are"} hidden. Switch on developer details below to see ${hiddenSk === 1 ? "it" : "them"}.</li>`);
      $$("#skl input[data-id]").forEach(i => i.onchange = () => skillAct({action: "toggle", id: i.dataset.id, on: i.checked}));
      $$("#skl [data-rm]").forEach(x => x.onclick = async () => { if (await ask({title: "Remove this skill?", text: "Its folder is deleted from your skills folder. This can't be undone.", ok: "Remove skill", danger: true})) skillAct({action: "remove", id: x.dataset.rm}); });
      $$("#skl [data-edit]").forEach(x => x.onclick = async () => {
        const sk = await api("/api/skill?id=" + encodeURIComponent(x.dataset.edit));
        $("#skl .sked")?.remove();                 // one editor at a time: its Save always saves its own skill
        const li = x.closest("li"); li.insertAdjacentHTML("afterend", `<li class="sked"><div style="flex:1"><textarea class="code">${esc(sk.text)}</textarea><div style="display:flex;gap:8px;margin-top:4px"><button class="btn primary" data-sk="save">Save</button><button class="btn" data-sk="cancel">Cancel</button></div></div></li>`);
        const ed = li.nextElementSibling;
        $("[data-sk=save]", ed).onclick = () => skillAct({action: "update", id: sk.id, text: $("textarea", ed).value});
        $("[data-sk=cancel]", ed).onclick = drawSk;
        $("textarea", ed).focus();
      });
    };
    const skillAct = async body => { try { const r = await post("/api/skills", body); S.skills = r.skills; S.skillProblems = r.problems || []; drawSk(); RES("skRes").className = "res ok"; RES("skRes").textContent = body.action === "upload" ? "Added." : body.action === "create" ? "Created." : body.action === "update" ? "Saved." : "";
      const rk = Object.entries(r.risks || {}); if (rk.length) { RES("skRes").className = "res bad"; RES("skRes").textContent = "Added. Check these before you use them: " + rk.map(([n, l]) => `${n}: ${l.slice(0, 4).join("; ")}${l.length > 4 ? ` and ${l.length - 4} more` : ""}`).join(" | "); } } catch (e) { RES("skRes").className = "res bad"; RES("skRes").textContent = e.message; } };
    drawSk();
    const upload = async (files, paths) => {
      const list = [], bad = {};
      for (let i = 0; i < files.length; i++) {
        const f = files[i], name = (paths && paths[i]) || f.webkitRelativePath || f.name;
        try { list.push({name, data: await readB64(f)}); } catch (e) { (bad[e.why] ||= []).push(name); }
      }
      if (list.length) await skillAct({action: "upload", files: list});
      const left = Object.entries(bad).map(([why, names]) => upWords(why, names)).join(" "), r = RES("skRes");
      if (left && r) { r.className = "res bad"; r.textContent = [list.length ? r.textContent : "", left].filter(Boolean).join(" "); }
    };
    const dz = $("#skDrop");
    dz.onclick = () => $("#skFile").click(); $("#skFile").onchange = () => upload([...$("#skFile").files]);
    dz.ondragover = e => { e.preventDefault(); dz.classList.add("over"); }; dz.ondragleave = () => dz.classList.remove("over");
    dz.ondrop = async e => {
      e.preventDefault(); dz.classList.remove("over");
      const items = [...(e.dataTransfer.items || [])].map(i => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
      if (items.some(x => x.isDirectory)) {
        const files = [], paths = [];
        const walk = (entry, prefix) => new Promise(res => {
          if (entry.isFile) entry.file(f => { files.push(f); paths.push(prefix + f.name); res(); });
          else { const rd = entry.createReader(); const all = []; const read = () => rd.readEntries(async ents => { if (!ents.length) { for (const en of all) await walk(en, prefix + entry.name + "/"); res(); } else { all.push(...ents); read(); } }); read(); }
        });
        for (const it of items) await walk(it, "");
        upload(files, paths);
      } else upload([...e.dataTransfer.files]);
    };
    $("#skCreate").onclick = () => { if (!$("#skName").value.trim() || !$("#skBody").value.trim()) { RES("skRes").className = "res bad"; RES("skRes").textContent = "Give the skill a name and instructions."; return; } skillAct({action: "create", name: $("#skName").value, description: $("#skDesc").value, body: $("#skBody").value}); };
    if ($("#skOpen")) $("#skOpen").onclick = () => openHomeFolder("skills");
  } else if (sec === "plugins") { await drawPlugins(b, close);
  } else if (sec === "harnesses") {
    await loadHarnesses();
    const dev = devOn(), ex = dev ? (S.hInfo.examples || []) : [];
    const plainAgent = h => h.type === "auto" || h.id === "meshpool-work" || (h.mode === "cowork" && h.id !== "hermes" && h.available !== false && h.ready !== false);
    const shown = S.harnesses.filter(h => !h.hidden && (dev || plainAgent(h)));       // the coding engines and Hermes are developer details
    b.innerHTML = `${close}<h3>Agents</h3><p class="lead">The agent is who does the work in a chat. meshpool Auto picks the right one for each task.${dev ? ` What it runs on is your provider (Settings, Account): ${esc((S.settings.providers || {})[S.settings.provider || "meshpool"] || "")}.` : ""}${dev ? ` Each agent runs on the provider of the model you pick in the message box: your meshpool account. Other agents can be added too.` : ""}</p>
      <div class="dflt">${[["cowork", "Work"], ["code", "Code"]].filter(([m]) => dev || m === "cowork").map(([m, lb]) => `<label class="field"><span>Default for ${lb}</span><select data-dm="${m}">${S.harnesses.filter(h => h.available !== false && !h.error && h.ready !== false && (dev || plainAgent(h))).map(h => `<option value="${esc(h.id)}" ${h.id === S.defaults[m] ? "selected" : ""}>${esc(h.name)}${h.mode !== m && h.type !== "auto" ? " · made for " + (h.mode === "code" ? "Code" : "Work") : ""}</option>`).join("")}</select><small>${m === "code" ? "meshpool Code and Pi both solve most coding tasks; Pi is a little faster and cheaper, meshpool Code has the full toolset (browser, connectors, skills)." : "meshpool Work makes Word, Excel and PowerPoint files and does research." + (dev ? " Hermes adds long-term memory for ongoing work." : "")}</small></label>`).join("")}</div>
      <ul class="rows2">${shown.map(h => `<li><span class="tg"><b>${esc(h.name)}</b> <span class="badge modified">${h.type === "auto" ? "Any task" : h.mode === "cowork" ? "Work" : "Code"}</span>${h.available === false ? ` <span class="badge deleted">${h.unsupported ? "Not available" : "Not installed"}</span>` : h.ready === false ? ` <span class="badge deleted">Needs setup</span>` : ""}<small>${esc(!dev && PLAIN_AGENT[h.id] || h.description || "")}</small>${dev && h.runs_on && h.ready !== false ? `<small>Runs on ${esc(h.runs_on)}.</small>` : ""}${h.ready === false && h.setup ? `<small>${esc(h.setup)}</small>` : ""}${h.install && h.available === false ? `<small>${esc(h.install)}</small>` : ""}${h.id === "claude-agent" ? claudeSigninLine(h.signin) + `<small>${esc(CLAUDE_TERMS)}</small>` : ""}</span>${h.login ? (h.signed_in ? `<span class="badge added">Signed in</span>${h.id === "claude-agent" ? `<button class="btn" data-logout="${esc(h.id)}">Sign out</button>` : `<button class="btn" data-login="${esc(h.id)}">Sign in again</button>`}` : `<button class="btn primary" data-login="${esc(h.id)}" ${h.available === false || h.version_ok === false ? `disabled title="${h.version_ok === false ? "Update Claude Code first." : "Not available on this computer."}"` : ""}>${h.id === "claude-agent" ? "Sign in with Claude" : "Sign in"}</button>`) : h.builtin || h.id === "hermes" ? "" : `<button class="iconbtn" data-rm="${esc(h.id)}" aria-label="Remove ${esc(h.name)}">${ICON.x}</button>`}</li>`).join("")}</ul>
      ${ex.length ? `<h3 style="font-size:16px;margin:16px 0 8px">Add one</h3><div style="display:flex;gap:8px;flex-wrap:wrap">${ex.map(e => `<button class="btn" data-ex="${esc(e.id)}">${esc(e.name)}</button>`).join("")}</div>` : ""}
      ${dev ? `<div class="dropzone" id="hDrop" style="margin-top:16px" tabindex="0" role="button">Or drop an agent's .json file here<input type="file" id="hFile" accept=".json" hidden></div>` : ""}<div class="res" id="hRes"></div>${devRow()}`;
    devBind(b, "harnesses");
    const act = async body => { try { await post("/api/harnesses", body); await loadHarnesses(); renderSection("harnesses"); renderBar(); } catch (e) { RES("hRes").className = "res bad"; RES("hRes").textContent = e.message; } };
    $$("[data-rm]", b).forEach(x => x.onclick = () => act({remove: x.dataset.rm}));
    $$("[data-login]", b).forEach(x => x.onclick = async () => {
      try { const r = await post("/api/harness-login", {id: x.dataset.login}); RES("hRes").className = "res " + (r.ok ? "" : "bad"); RES("hRes").textContent = r.message; }
      catch (e) { RES("hRes").className = "res bad"; RES("hRes").textContent = e.message; return; }
      const id = x.dataset.login, t0 = Date.now();
      if (r.url) { RES("hRes").textContent = r.message + " "; const a = document.createElement("a"); a.href = r.url; a.target = "_blank"; a.rel = "noopener noreferrer"; a.textContent = "Open Anthropic's sign-in page"; RES("hRes").appendChild(a); }
      const tick = async () => { if (!RES("hRes")) return; await loadHarnesses(); const h = harness(id); if (h.signed_in) { await loadSettings(); renderSection("harnesses"); renderBar(); toast(h.name + " is signed in."); return; } if (h.signin?.failed) { renderSection("harnesses"); return; } if (Date.now() - t0 < 600000) setTimeout(tick, 3000); };
      setTimeout(tick, 3000);
    });
    $$("[data-logout]", b).forEach(x => x.onclick = async () => {
      if (!await ask({title: "Sign out of Claude Code?", text: "This runs `claude auth logout`: Claude Code is signed out on this computer, in your terminal too.", ok: "Sign out"})) return;
      try { const r = await post("/api/harness-logout", {id: x.dataset.logout}); toast(r.message); } catch (e) { RES("hRes").className = "res bad"; RES("hRes").textContent = e.message; return; }
      await loadHarnesses(); renderSection("harnesses"); renderBar();
    });
    $$("[data-dm]", b).forEach(x => x.onchange = async () => { await act({default_mode: x.dataset.dm, id: x.value}); store("harness_" + x.dataset.dm, null); if (!S.cur) { S.draft.harness = modeHarness(); renderBar(); renderHero(); } });
    $$("[data-ex]", b).forEach(x => x.onclick = () => act({example: x.dataset.ex}));
    const hd = $("#hDrop"); if (hd) {
    hd.onclick = () => $("#hFile").click();
    $("#hFile").onchange = async () => { for (const f of $("#hFile").files) await act({text: await f.text()}); };
    hd.ondragover = e => { e.preventDefault(); hd.classList.add("over"); }; hd.ondragleave = () => hd.classList.remove("over");
    hd.ondrop = async e => { e.preventDefault(); hd.classList.remove("over"); for (const f of e.dataTransfer.files) await act({text: await f.text()}); }; }
  } else if (sec === "mcp") {
    const m = await api("/api/mcp");
    b.innerHTML = `${close}<h3>${T("set.mcp")}</h3><p class="lead">Tools every agent can use, such as reading your files, looking up filings and prices, and searching the web. New chats pick up changes.</p>
      ${m.error ? `<div class="res bad">${esc(m.error)}</div>` : ""}
      <ul class="rows2">${m.servers.map(s => `<li><label class="switch"><input type="checkbox" data-n="${esc(s.name)}" ${s.enabled ? "checked" : ""} aria-label="Use ${esc(s.name)}"><span></span></label><span class="tg"><b>${esc(s.name)}</b><small>${esc(s.description)}</small>${s.problem ? `<small class="bad">Could not start: ${esc(s.problem)}</small>` : ""}${devOn() ? `<details class="tech"><summary>Technical details</summary><code>${esc(s.target)}</code></details>` : ""}</span></li>`).join("")}</ul>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn" id="mTest">${devOn() ? "Check servers" : "Check that tools work"}</button>${devOn() ? `<button class="btn" id="mEdit">Edit the server list</button><button class="btn" id="mImp">Import from other apps</button>` : ""}</div><div class="res" id="mRes"></div><div id="mImpBox" style="margin-top:8px"></div>
      <div id="mEd" hidden style="margin-top:12px"><textarea class="code" id="mText">${esc(m.text)}</textarea><button class="btn primary" id="mSave" style="margin-top:8px">Save mcp.json</button><p class="lead" style="font-size:13px;margin-top:8px">The common mcpServers format most MCP apps use. Write \${NAME} to use a value from the settings file, such as \${GITHUB_TOKEN}.</p></div>`;
    $$("input[data-n]", b).forEach(i => i.onchange = () => post("/api/mcp", {name: i.dataset.n, enabled: i.checked}).catch(e => toast(e.message)));
    if ($("#mEdit")) $("#mEdit").onclick = () => $("#mEd").hidden = !$("#mEd").hidden;
    if ($("#mImp")) $("#mImp").onclick = () => importPanel($("#mImpBox"), r => { if (r) setTimeout(() => renderSection("mcp"), 1500); });
    $("#mSave").onclick = async () => { try { await post("/api/mcp", {text: $("#mText").value}); renderSection("mcp"); } catch (e) { RES("mRes").className = "res bad"; RES("mRes").textContent = e.message; } };
    $("#mTest").onclick = async () => { RES("mRes").className = "res"; RES("mRes").textContent = "Starting each server..."; try { const r = await post("/api/mcp/test", {workdir: curRoot()}); const rows = r.status.filter(s => s.status !== "disabled"); RES("mRes").className = "res"; /* each server has its own colour: one broken server does not paint the working ones red */ RES("mRes").innerHTML = rows.map(s => `<div class="srv ${s.status === "connected" ? "ok" : s.status === "starting" ? "wait" : "bad"}">${esc(s.name)}: ${s.status === "connected" ? `connected, ${s.tools.length} tools` : esc(s.error || s.status)}</div>`).join("") || "No servers are on."; } catch (e) { RES("mRes").className = "res bad"; RES("mRes").textContent = e.message; } };
    await drawMcpLibrary(b);
    b.insertAdjacentHTML("beforeend", devRow()); devBind(b, "mcp");
  } else if (sec === "permissions") {
    const draw = async () => {
      const r = await post("/api/permissions", {});
      const autoOn = !["0", "off", "false", "no"].includes(String(get0("MH_SANDBOX_AUTO") ?? "1").toLowerCase());
      const saved = defaultMode(), mode = saved === "ask" && !autoOn ? "ask_all" : saved;      // what a new chat starts in, said as the picker by the send button says it
      const fullOn = ["auto", "skip", "bypass"].includes(saved), skipAll = ["1", "true", "yes", "on"].includes(String(get0("MH_DANGEROUSLY_SKIP_PERMISSIONS") ?? "0").toLowerCase());
      b.innerHTML = `${close}<h3>Permissions</h3>
        <label class="field"><span>${T("set.new_chats_start")}</span><select class="sr-sel" id="permAuto">${["ask_all", ...ACCESS].map(k => `<option value="${k}" ${k === mode ? "selected" : ""}>${T("access." + k)}</option>`).join("")}</select></label>
        <p class="lead" id="permSays">${T(`access.${mode}_desc`)}</p><span class="res" id="permAutoRes"></span>
        ${skipAll ? `<label class="chk" style="margin:8px 0 4px;display:flex;gap:8px;align-items:flex-start"><input type="checkbox" id="permSkipAll" checked><span><b>${T("set.skip_every_chat")}</b><br><small>${T("set.skip_every_chat_desc")}</small></span></label>` : ""}
        ${fullOn && homeScoped() ? `<div class="riskbox" id="permRisk" role="alert">${ICON.warn}<span>${esc(HOME_FULL_WARN)} <button class="linkbtn" id="permRiskAsk">Ask only for risky actions</button></span></div>` : ""}
        <p class="lead">${esc(r.note || "")}${fullOn ? "" : " meshpool works only in the folders you add."}${r.platform === "darwin" ? " When an agent opens a protected folder such as Desktop, Documents or Downloads for the first time, your Mac asks you to allow it." : ""}</p>
        ${r.platform === "darwin" ? `<button class="btn primary" id="permAll" style="margin-bottom:8px">Allow all</button>` : ""}
        <ul class="rows2" id="permRows"></ul>
        <h3 style="font-size:16px;margin:16px 0 8px">Folders meshpool works in</h3>
        <ul class="rows2">${S.projects.map(p => `<li><span class="tg"><b>${esc(p.name)}</b><small title="${esc(p.managed ? "" : p.path)}">${esc(p.managed ? "GitHub" : homePath(p.path))}</small></span><button class="iconbtn" data-rmp="${esc(p.path)}" aria-label="Remove">${ICON.x}</button></li>`).join("") || `<li class="pnote">No folders yet.</li>`}</ul>
        <button class="btn" id="addP">${ICON.folder} Add a folder</button>
        <h3 style="font-size:16px;margin:16px 0 4px">Chats without a folder</h3>
        <p class="lead" id="permChats">A chat you start without a folder works in a private folder of its own, that stays on this computer. Files from your chats stay there until you delete the chat. You can also open them from Progress, at the top of the chat.</p>
        <button class="btn" id="permChatsOpen">${ICON.folder} Show the folder</button>
        <div id="rulesBox"></div>`;
      done();
      permRows($("#permRows", b), r);
      $("#permAuto", b).onchange = async e => {
        const v = e.target.value, sure = {skip: [SKIP_ASK], bypass: [BYPASS_ASK, BYPASS_ASK2]}[v] || [];
        for (const q of sure) if (!await ask(q)) { e.target.value = mode; return; }
        const values = v === "ask" || v === "ask_all" ? {MH_AGENT_PERMISSIONS: "ask", MH_SANDBOX_AUTO: v === "ask" ? "1" : "0"} : {MH_AGENT_PERMISSIONS: v};
        try { await post("/api/settings", {values}); await loadSettings(); S.draft.mode = ""; renderBar(); draw(); const now = defaultMode(); toast(T("set.new_chats_saved", {mode: now === values.MH_AGENT_PERMISSIONS ? T("access." + v) : MODE_NAME[now]})); }
        catch (err) { $("#permAutoRes", b).className = "res bad"; $("#permAutoRes", b).textContent = err.message; }
      };
      $("#permSkipAll", b)?.addEventListener("change", async e => {
        try { await post("/api/settings", {values: {MH_DANGEROUSLY_SKIP_PERMISSIONS: "0"}}); await loadSettings(); toast(T("set.skip_every_chat_off")); draw(); }
        catch (err) { e.target.checked = true; toast(err.message, 5000); }
      });
      $("#permAll", b)?.addEventListener("click", () => permAsk($("#permRows", b), "all"));
      $$("[data-rmp]", b).forEach(x => x.onclick = async () => {
        const p = S.projects.find(y => y.path === x.dataset.rmp), after = async () => { await loadProjects(); await loadPj(); renderSide(); renderBar(); if (S.view === "chat" && !S.cur) renderHero(); if (b.isConnected) draw(); };
        try {
          const r = await post("/api/projects", {action: "remove", path: p.path}), was = S.draft.project; if (was === p.path) S.draft.project = "";
          await after();
          toast(T("set.folder_removed", {name: ltr(p.name)}), 8000, {label: T("chat.undo"), fn: async () => { try { await post("/api/projects", {action: "add", path: p.path, name: p.name, relink: r.unlinked}); if (was === p.path && !S.cur) S.draft.project = was; await after(); toast(T("set.folder_back", {name: ltr(p.name)})); } catch (e) { toast(e.message); } }});
        } catch (e) { toast(e.message); }
      });
      drawRules($("#rulesBox", b));                    // the one rules panel: allow, ask, deny and per-folder rules
      $("#addP").onclick = async () => { await pickProject(); await loadProjects(); draw(); };
      $("#permChatsOpen", b).onclick = () => { closeSettings(); openHomeFolder("chats"); };
      $("#permRiskAsk", b)?.addEventListener("click", () => { $("#permAuto", b).value = "ask"; $("#permAuto", b).dispatchEvent(new Event("change")); });
    };
    await draw(); return;
  } else if (sec === "usage") {
    const u = await api("/api/usage"); const t = u.total;
    // Cost: "$0.42", with "3 calls not priced" under it when some were not, and "-" when none were. Never $0.00 for a
    // call without a price; the tooltip says why there is none. Today's cost is the number under the message box.
    if (u.today) { S.today = u.today; renderBar(); }
    const usd = fmtCost;
    const money = r => !r.calls || r.unpriced_calls >= r.calls ? "-" : usd(r.cost || 0);
    const unpriced = r => !r.unpriced_calls ? "" : r.unpriced_calls === 1 ? T("settings.call_not_priced") : T("settings.calls_not_priced", {n: fmt(r.unpriced_calls)});
    const LEGACY = "unknown (before usage tracking)", noPrice = r => (r.unpriced_calls || 0) - (r.failed_calls || 0);
    const why = (r, models) => !r.unpriced_calls ? "" : [r.failed_calls ? T("settings.why_no_answer", {n: fmt(r.failed_calls)}) : "",
      models.includes(LEGACY) ? T("settings.why_before_tracking") : "",
      noPrice(r) > 0 && models.some(m => m !== LEGACY) ? T("settings.why_no_price", {models: models.filter(m => m !== LEGACY).map(modelName).join(", ")}) : noPrice(r) > 0 && !models.length ? T("settings.why_no_price_any") : ""].filter(Boolean).join(" ");
    const guessed = Math.max(0, (t.unreported_calls || 0) - (t.failed_calls || 0));      // a call without an answer has no dollars to estimate
    const missing = Object.entries(u.by_model || {}).filter(([, r]) => noPrice(r) > 0).map(([m]) => m);
    const cell = (r, models = []) => `<td class="n" title="${esc(why(r, models))}">${esc(money(r))}${r.unpriced_calls ? `<small>${esc(unpriced(r))}</small>` : ""}</td>`;
    const tile = (id, r, label, models) => `<div id="${id}" title="${esc(why(r, models))}"><b>${esc(money(r))}</b><span>${esc(label)}</span>${r.unpriced_calls ? `<small>${esc(unpriced(r))}</small>` : ""}</div>`;
    const SRC = [["Chat", /^chat$/], ["Engines", /^engine:/], ["Recordings", /^audio$/], ["Reviewers and grader", /^(review|grader)/], ["Checks and tools", /^helper:/], ["Sub-agents", /^subagent/], ["External agents", /^external:/], ["Background", /^background/]];
    const bySrc = {}; for (const [k, r] of Object.entries(u.by_source || {})) { const name = (SRC.find(([, re]) => re.test(k)) || ["Other"])[0]; const b = bySrc[name] || (bySrc[name] = {in: 0, cached: 0, out: 0, calls: 0, cost: 0, unpriced_calls: 0, failed_calls: 0}); for (const f in b) b[f] += r[f] || 0; }
    const srcRows = [...SRC.map(x => x[0]), "Other"].filter(n => bySrc[n]);
    const gw = (u.gateway || []).filter(g => g.inflight || g.waiting);
    b.innerHTML = `${close}<h3>Usage</h3><p class="lead">Every model call meshpool's own agents made on this computer, including the ones its tools, checks and sub-agents made. A cost shows only where the model's price is known.</p>
      <div class="statgrid"><div><b>${fmt(t.in)}</b><span>Input tokens</span></div><div><b>${t.in ? Math.round(100 * t.cached / t.in) : 0}%</b><span>Served from cache</span></div><div><b>${fmt(t.out)}</b><span>Output tokens</span></div><div><b>${fmt(t.calls)}</b><span>Model calls</span></div>${tile("usCost", t, T("settings.cost"), missing)}${u.today?.calls ? tile("usToday", u.today, T("settings.cost_today"), []) : ""}${t.list_calls && Math.abs(t.saved) > 1e-9 ? `<div id="usSaved" class="${t.saved < 0 ? "bad" : ""}" title="The same calls priced at the lab's own list price (DeepSeek: the off-peak list), minus what they cost here. Only calls whose list price is known count. Cache tokens count only where both sides publish a cache price."><b>${esc(usd(Math.abs(t.saved)))}</b><span>${t.saved < 0 ? "More than provider list" : "Saved vs provider list"}</span></div>` : ""}</div>
      ${guessed ? `<p class="pnote">${fmt(guessed)} call${guessed === 1 ? "" : "s"} did not report their tokens, so those tokens and their dollars are estimated.</p>` : ""}
      ${t.unpublished_cache_calls ? `<p class="pnote">${fmt(t.unpublished_cache_calls)} call${t.unpublished_cache_calls === 1 ? "" : "s"} used cache tokens whose rate is not published, so they are counted at the input rate.</p>` : ""}
      ${t.peak_calls ? `<p class="pnote">${fmt(t.peak_calls)} call${t.peak_calls === 1 ? "" : "s"} ran in DeepSeek peak hours and are shown at the off-peak list price (peak is about double).</p>` : ""}
      <p class="pnote">All amounts are in US dollars, the tokens each call reported times the model's published price. A cache price the model does not publish is counted at its input price.</p>
      ${gw.map(g => `<p class="pnote">Model calls running: ${g.inflight} of ${g.limit} on ${esc(g.endpoint)}${g.waiting ? `, ${g.waiting} waiting` : ""}</p>`).join("")}
      <h3 style="font-size:16px;margin:0 0 8px">By model</h3><table class="t"><tr><th>Model</th><th>Chats</th><th>In</th><th>Cached</th><th>Out</th><th>Cost</th></tr>${Object.entries(u.by_model).map(([m, r]) => `<tr><td>${esc(modelName(m))}</td><td class="n">${r.threads}</td><td class="n">${fmt(r.in)}</td><td class="n">${fmt(r.cached)}</td><td class="n">${fmt(r.out)}</td>${cell(r, noPrice(r) > 0 ? [m] : [])}</tr>`).join("")}</table>
      <h3 style="font-size:16px;margin:16px 0 8px">By source</h3><table class="t"><tr><th>Source</th><th>Calls</th><th>In</th><th>Cached</th><th>Out</th><th>Cost</th></tr>${srcRows.map(n => { const r = bySrc[n]; return `<tr><td>${esc(n)}</td><td class="n">${fmt(r.calls)}</td><td class="n">${fmt(r.in)}</td><td class="n">${fmt(r.cached)}</td><td class="n">${fmt(r.out)}</td>${cell(r)}</tr>`; }).join("")}</table>`;
  } else if (sec === "terminal") {
    const c = S.settings.cli || {};
    b.innerHTML = `${close}<h3>Terminal command</h3><p class="lead">The same agent works in any terminal. Go to a project folder and type <code>meshpool</code>. Use <code>meshpool -p "..."</code> for one answer, and <code>meshpool acp</code> to plug meshpool into Zed, JetBrains or other ACP apps.</p>
      <div class="res ${c.installed ? "ok" : ""}">${c.available ? (c.installed ? (c.new_window ? "Installed. Open a new terminal window and type meshpool." : "Installed. In any terminal window, type meshpool.") : "Not on your PATH yet.") : "The meshpool command comes with the meshpool app for Mac and Windows. On other computers, install it with the one-line installer on the meshpool download page."}</div>
      ${c.available && !c.installed ? `<button class="btn primary" id="cliBtn" style="margin-top:8px">Install the meshpool command</button>` : ""}`;
    $("#cliBtn")?.addEventListener("click", async () => { try { const r = await post("/api/install-cli"); $(".res", b).textContent = r.message; } catch (e) { $(".res", b).textContent = e.message; } });
  } else if (sec === "office") {
    // 0.0.39: four steps with a picture each, for people who have never added an add-in: one button, restart Office,
    // open meshpool from Add-ins (Office lists it under Developer Add-ins), click Allow. Each step ticks itself off as the app sees it happen (added, served,
    // a panel connected). Office in a browser has its own four steps behind a link. The pictures are drawn here
    // (they follow the theme and need no image files); help.html and docs/setup/office-add-in.md show the same ones.
    let st = {}, pairs = {}, where = store("ofWhere") || "";
    const code = "482 913";
    const PIC = {
      prompt: os => `<div class="ofp ofp-dlg"><div class="ofp-win"><div class="ofp-tl"><i></i><i></i><i></i></div><div class="ofp-body">
        <span class="ofp-lock" aria-hidden="true"></span><div><b>${os === "mac" ? "meshpool wants to make changes." : "Security warning"}</b><small>${os === "mac" ? "Enter your password to allow this." : "Do you want to install this certificate?"}</small>
        <div class="ofp-btns"><span>${os === "mac" ? "Cancel" : "No"}</span><span class="hi">${os === "mac" ? "OK" : "Yes"}</span></div></div></div></div></div>`,
      restart: `<div class="ofp ofp-apps"><span class="ofp-app x">X</span><span class="ofp-app p">P</span><span class="ofp-app w">W</span><span class="ofp-re" aria-hidden="true">↻</span><small>Close it, then open it again</small></div>`,
      addins: `<div class="ofp ofp-menu"><div class="ofp-tabs"><span>File</span><span class="on">Home</span><span>Insert</span><span>Review</span></div><div class="ofp-list">
        <small class="ofp-h">Developer Add-ins</small><span class="ofp-btn"><img src="/brand/mark.png" alt="">meshpool</span></div></div>`,
      allow: `<div class="ofp ofp-pair"><div class="ofp-side"><small>In Excel</small><b>${code}</b></div><span class="ofp-eq">=</span>
        <div class="ofp-side"><small>In meshpool</small><b>${code}</b><span class="ofp-allow">Allow</span></div></div>`,
      upload: `<div class="ofp ofp-menu"><div class="ofp-tabs"><span>File</span><span class="on">Home</span><span>Insert</span></div><div class="ofp-list">
        <span>Add-ins</span><span>More add-ins</span><span class="hi">Upload My Add-in</span></div></div>`,
      browser: `<div class="ofp ofp-browser"><div class="ofp-url">office.com</div><div class="ofp-files"><span class="ofp-app x">X</span><span class="ofp-app p">P</span><span class="ofp-app w">W</span><small>Open any file</small></div></div>`};
    b.innerHTML = `${close}<div class="of-hero"><h3>Add meshpool to PowerPoint, Excel and Word</h3><p class="lead">Click one button, then open your file. It takes about a minute, and only once. Every change meshpool makes can be undone.</p></div>
      <div class="res" id="ofRes">Checking…</div>
      <ol class="of-steps" id="ofSteps"></ol>
      <p class="of-switch"><button class="linkbtn" id="ofWhere"></button></p>
      <div class="of-more"><p class="pnote" id="ofPaired"></p><div class="of-row"><button class="btn" id="ofForget" hidden>Disconnect Office panels</button><button class="btn" id="ofRemove" hidden>Remove from Office</button></div></div>
      <details class="of-help"><summary>I can't find meshpool in Add-ins</summary><ul>
        <li><b>Close Excel, PowerPoint or Word completely</b>, then open it again. On a Mac, choose Quit from the app's menu.</li>
        <li><b>Windows:</b> click Home, then Add-ins, then More Add-ins. Open the My Add-ins tab: meshpool is under Developer Add-ins. In some versions the button is Insert, then My Add-ins.</li>
        <li><b>Mac:</b> click Insert, then the arrow next to My Add-ins: meshpool is under Developer Add-ins.</li>
        <li><b>The panel is blank:</b> keep this meshpool app open while you use the panel.</li>
        <li><b>Office 2016 or 2019:</b> these are too old. You need Microsoft 365, Office 2021 or later, or Office in a browser.</li></ul></details>
      <details class="of-help" id="ofLog" hidden><summary>Technical details</summary><pre class="pnote" id="ofLines" hidden></pre></details>`;
    const step = (k, t, body, pic, extra = "") => `<li data-k="${k}"><span class="of-n"></span><div class="of-txt"><b>${t}</b><p>${body}</p>${extra}</div><div class="of-pic">${pic}</div></li>`;
    const draw = () => {
      const r = st, web = where === "web", man = r.manifest || "";
      const added = !!(r.manifest && r.certificate) && !r.needs_trust, served = added && r.running, linked = (pairs.sessions || 0) > 0;
      const renew = !!r.manifest && r.days_left !== null && r.days_left < 30;
      const label = r.manifest && r.needs_trust ? "Finish adding" : renew ? "Renew" : "Add to Office";
      const add = `<div class="of-act"><button class="btn primary big" id="ofInstall">${label}</button></div>
        <p class="pnote of-note" id="ofNote">Your computer asks once to trust meshpool's own certificate. It is limited to localhost, this computer, so it cannot be used for any other website.</p>`;
      const steps = web ? [
        step("add", "Click Add to Office", added ? "Your browser must trust meshpool too. Click Show the certificate, open <code>ca.crt</code> and choose to trust it." : "One click. The next steps open below it.", PIC.prompt(r.platform), add + (added ? `<div class="of-file"><button class="btn" id="ofCert">Show the certificate</button></div>` : "")),
        step("open", "Open a file in Office in your browser", `Go to <a href="https://www.office.com" target="_blank" rel="noopener">office.com</a> and open any workbook, deck or document.`, PIC.browser),
        step("upload", "Upload meshpool once", "Click Home, then Add-ins, then More add-ins, then Upload My Add-in. Choose this file:", PIC.upload,
          `<div class="of-file">${man ? `<button class="btn" id="ofCopy">Copy file location</button><button class="btn" id="ofShow">Show the file</button>` : `<small>The file appears after step 1.</small>`}</div>`),
        step("pair", "Click meshpool, then Allow", "The meshpool panel opens next to your file (if not, click Home, then Add-ins, then meshpool). meshpool asks you here to allow it: check the six numbers match, then click Allow.", PIC.allow)]
      : [
        step("add", "Click Add to Office", r.platform === "mac" ? "Your Mac asks for your password once. Type it and click OK." : r.platform === "win" ? "Windows asks once if you trust meshpool. Click Yes." : "Your computer may ask once if you trust meshpool. Say yes.", PIC.prompt(r.platform), add),
        step("restart", "Close and reopen Excel, PowerPoint or Word", "Close the app completely, then open it again with any file.", PIC.restart),
        step("open", "Click Add-ins, then meshpool", "Click Add-ins on the Home tab. meshpool is listed under Developer Add-ins: click it, and the panel opens next to your file.", PIC.addins),
        step("pair", "Click Allow", "The first time, meshpool asks you here to allow the panel. Check that the six numbers match, then click Allow. That's it.", PIC.allow)];
      $("#ofSteps").innerHTML = steps.join("");
      const done = {add: added && !renew, restart: served && linked, open: linked, upload: linked, pair: linked};
      let now = false;
      $$("#ofSteps li", b).forEach((li, i) => { $(".of-n", li).textContent = i + 1; const d = !!done[li.dataset.k];
        li.classList.toggle("later", i > 0 && !added);          // nothing to do there yet: its name alone, so one step is in view
        li.classList.toggle("done", d); if (!d && !now) { li.classList.add("now"); now = true; } });
      $("#ofInstall").hidden = added && !renew;
      $("#ofNote").hidden = added && !renew;
      if (added && !renew) $(".of-act", b).insertAdjacentHTML("beforeend", `<span class="of-ok">Added</span>`);
      $("#ofInstall").onclick = e => act("install", e.currentTarget);
      $("#ofWhere").textContent = web ? "Using Excel, PowerPoint or Word on this computer? Show those steps" : "Using Office in a web browser? Show those steps";
      $("#ofRemove").hidden = !r.manifest;
      $("#ofCopy") && ($("#ofCopy").onclick = async () => { try { await navigator.clipboard.writeText(man); toast("Copied. Paste it in the Upload box.", 2500); } catch (e) { toast(man, 6000); } });
      const reveal = f => async () => { try { const h = await api("/api/fs/home"); post("/api/fs/reveal", {root: h.home, path: "office/" + f}).catch(e2 => toast(e2.message)); } catch (e) { toast(e.message); } };
      $("#ofShow") && ($("#ofShow").onclick = reveal("manifest.xml"));
      $("#ofCert") && ($("#ofCert").onclick = reveal("ca.crt"));
    };
    const show = r => {
      st = S.officeSt = r; if (!where) where = r.desktop_office ? "desktop" : "web";
      const on = !!(r.manifest && r.certificate) && !r.needs_trust && !(r.days_left !== null && r.days_left < 30);
      $("#ofRes").className = "res" + (on && r.running ? " ok" : "");
      $("#ofRes").textContent = r.manifest && r.needs_trust ? "Almost there: click Finish adding and say yes when your computer asks." :
        r.manifest && r.days_left !== null && r.days_left < 30 ? `meshpool's certificate runs out in ${Math.max(0, r.days_left)} days. Click Renew.` : !on ? "Not added yet." :
        r.running ? "Added. Now do steps 2 to 4." : "Added, but meshpool needs a restart. Quit and reopen meshpool.";
      draw();
      if (pairs.sessions) paired(pairs);
    };
    const act = async (action, btn) => { btn.disabled = true; try { const r = await post("/api/office", {action}); show(r); $("#ofLog").hidden = false; $("#ofLines").hidden = false; $("#ofLines").textContent = (r.lines || []).join("\n"); } catch (e) { $("#ofRes").className = "res bad"; $("#ofRes").textContent = e.message; } btn.disabled = false; };
    $("#ofRemove").onclick = e => act("uninstall", e.currentTarget);
    $("#ofWhere").onclick = () => { where = where === "web" ? "desktop" : "web"; store("ofWhere", where); draw(); };
    api("/api/office").then(show).catch(e => { $("#ofRes").className = "res bad"; $("#ofRes").textContent = e.message; });
    const paired = r => { pairs = r; const n = r.sessions || 0; $("#ofPaired").textContent = n ? `${n} Office panel${n === 1 ? " is" : "s are"} connected to this app.` : ""; $("#ofForget").hidden = !n;
      if (n && st.running && st.manifest && !st.needs_trust) { $("#ofRes").className = "res ok"; $("#ofRes").textContent = "All set. To open meshpool again, click Add-ins, then meshpool under Developer Add-ins."; }
      if (st.manifest !== undefined) draw(); };
    $("#ofForget").onclick = async () => { try { paired(await post("/api/office/pairs", {action: "forget"})); } catch (e) { toast(e.message); } };
    api("/api/office/pairs").then(paired).catch(() => {});
  } else if (sec === "advanced") {
    const CH = {MH_AGENT_PERMISSIONS: [["ask", "Ask"], ["edits", "Accept edits"], ["auto", "Full access"], ["skip", "Skip permissions"], ["bypass", "Bypass permissions (extremely dangerous)"]], MH_AUTO_SUBSCRIPTIONS: [["0", "Off"], ["1", "On"]], MH_SUBAGENTS: [["1", "On"], ["0", "Off"]], MH_SUBAGENT_ACCESS: [["inherit", "Same as the chat"], ["edit", "Read and edit files, no commands"], ["read", "Read and research"]], MH_SUBAGENT_AUTO_APPROVE: [["0", "Off"], ["1", "On"]], MH_SUBAGENT_DEPTH: [["1", "1"], ["2", "2"], ["3", "3"]], MH_PRE_CI_REVIEW: [["1", "On"], ["0", "Off"]], MH_CI_WAIT: [["1", "On"], ["0", "Off"]]};
    // Search keys and the GitHub token have their own pages (Web search, Connectors).
    const keys = F.filter(x => !["MESHPOOL_API_KEY", "MESHPOOL_BASE_URL", "MH_MODEL", "MH_PROVIDER", "GITHUB_TOKEN", "MH_ONBOARDED", "BRAVE_SEARCH_API_KEY", "TAVILY_API_KEY", "SERPER_API_KEY", "SEARXNG_URL", "INSTANTLY_API_KEY", "MH_KEEP_DAYS", "MH_CHECKPOINT_MAX_MB", "MH_BUDGET_USD", "MH_TEAMS_FAST_MODEL", "MH_TEAMS_BEST_MODEL", "MH_AUTH_HEADER", "MH_AUTH_SCHEME", "MESHPOOL_AZURE_API_VERSION", "MH_EXTRA_HEADERS", "MH_EXTRA_QUERY", "MH_SUPPORT_ENDPOINT", "MH_AUTO_SUBSCRIPTIONS", "MH_GATEWAY_PRICING_INFO", "MH_MESHPOOL_SIGNIN", "MH_SIGNIN_AUTHORIZE_URL", "MH_SIGNIN_TOKEN_URL", "MH_SIGNIN_DEVICE_URL", "MH_SIGNIN_CLIENT_ID"].includes(x.key));   // sign-in, endpoint and key settings are environment-only: meshpool signs in, there is no key to set   // the spending limit is on Plan and billing   // the last two live in Your data, where setting them asks first
    b.innerHTML = `${close}<h3>${T("set.advanced")}</h3><p class="lead">Most people never need to change these.</p>
      ${keys.map(x => (CH[x.key] = CH[x.key] || (["MH_OTEL", "MH_OTEL_CONTENT", "MH_CRASH_REPORTS", "MH_SANDBOX_AUTO", "MH_DANGEROUSLY_SKIP_PERMISSIONS", "MH_COMMAND_JUDGE", "MH_HOOKS", "MH_AUTO_GOAL", "MH_TIPS", "MH_LOOK_REVIEW"].includes(x.key) ? [["1", "On"], ["0", "Off"]] : x.key === "MH_REASONING_EFFORT" ? [["", "Each model's default"], ["off", "Off"], ["low", "Low"], ["medium", "Medium"], ["high", "High"], ["xhigh", "Extra high"]] : null)) ? `<label class="field"><span>${esc(x.label)}</span><select id="ad_${x.key}">${CH[x.key].map(([v, l]) => `<option value="${esc(v)}" ${(x.key === "MH_AGENT_PERMISSIONS" ? defaultMode() : x.value || x.default || "") === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select><small>${esc(String(x.help || "").replace(/^1(?: \(default\))?:? /, "On: ").replace(/^0 /, "Off: "))}</small></label>`
        : `<label class="field"><span>${esc(x.label)}</span><input id="ad_${x.key}" ${x.key === "GITHUB_TOKEN" ? `type="password" placeholder="${x.set ? "Saved, " + esc(x.hint) : "ghp_... or github_pat_..."}"` : `value="${esc(x.value)}" placeholder="${esc(x.default)}"`} spellcheck="false"><small>${esc(x.help)}</small></label>`).join("")}
      <div style="display:flex;gap:8px"><button class="btn primary" id="adSave">Save</button><button class="btn" id="adData">Browse the data folder</button></div><div class="res" id="adRes"></div>`;
    let shown = $("#ad_MH_AGENT_PERMISSIONS")?.value;             // what the page showed or saved last
    $("#adSave").onclick = async () => { const values = {}; keys.forEach(x => { values[x.key] = $("#ad_" + x.key).value; });
      const mode = values.MH_AGENT_PERMISSIONS;
      if (mode === shown) delete values.MH_AGENT_PERMISSIONS;      // not touched: it may come from the shell or a policy
      if (values.MH_AGENT_PERMISSIONS === "bypass" && !(await ask(BYPASS_ASK) && await ask(BYPASS_ASK2))) return; const btn = $("#adSave"); btn.disabled = true; try { await post("/api/settings", {values}); shown = mode; await loadSettings().then(() => { const m = $("#ad_MH_AGENT_PERMISSIONS"); shown = defaultMode(); if (m && m.value === mode) m.value = shown; }).catch(() => {}); RES("adRes").className = "res ok"; RES("adRes").textContent = "Saved."; } catch (e) { RES("adRes").className = "res bad"; RES("adRes").textContent = e.message; } btn.disabled = false; };
    $("#adData").onclick = () => openHomeFolder("");
  }
  done();
}

/* ================================== first run ================================== */
// Two steps when the model step is shown; one (and no step line) when meshpool already had a key. Importing from other
// apps is an optional link on the last step, not a step of its own (CXO U-OB9), so onboarding ends sooner.
const onbSteps = n => { const t = store("onbFull") ? 2 : 1, k = n - 2 + t; if (t < 2) return ""; return `<div class="onb-steps" aria-label="${T('signin.step', {k, t})}">${Array.from({length: t}, (_, i) => `<span class="${i < k ? "on" : ""}"></span>`).join("")}<small>${T('signin.step', {k, t})}</small></div>`; };
// meshpool's own pages: a new user signs up, an account is topped up after signing in, and the prices.
const MP_SIGNUP = "https://meshpool.ai/auth/signup", MP_SIGNIN = "https://meshpool.ai/auth/signin", MP_PRICING = "https://meshpool.ai/pricing";
/* Step 1 of first run (0.0.47): Sign in with meshpool is the only way in. meshpool opens its sign-in page in the
   browser, makes a key for this computer and the app saves it; there is no key to paste and no other provider. */
function showOnboarding() {
  if ($("#onb")) return;
  store("onbFull", 1);
  const o = document.createElement("div"); o.className = "onb"; o.id = "onb";
  o.innerHTML = `<div class="onb-card" id="onbKey"><img class="logo mlogo" src="${logoSrc()}" alt="meshpool"><div class="onb-body">
    ${onbSteps(1)}<h1>${T('signin.title')}</h1><p>${T('signin.lede')}</p>
    <div id="oMpSignin">
      <button class="bigbtn" id="oMpSign" type="button">${T('signin.button')}</button>
      <p class="credit onb-status" id="oMpMsg" role="status" aria-live="polite"></p>
      <div id="oMpWait"></div>
      <p class="credit" id="oCredit">${T('signin.no_account')} <a href="${MP_SIGNUP}" target="_blank" rel="noopener">${T('onb.sign_up_at_meshpoolai')}</a> · <a href="${MP_PRICING}" target="_blank" rel="noopener">${T('onb.pricing')}</a></p>
    </div></div></div>
    <div class="onb-card" id="onbPerm" hidden></div>`;
  document.body.appendChild(o);
  const msg = $("#oMpMsg", o), btn = $("#oMpSign", o);
  const say = (t, bad) => { msg.textContent = t || ""; msg.className = "credit onb-status" + (bad ? " bad" : ""); };
  btn.focus();
  btn.onclick = async () => {
    btn.disabled = true; const ok = await mpSignIn(say, $("#oMpWait", o)); btn.disabled = false; if (!ok) btn.focus();
    if (!ok) return;
    await loadSettings(); await refreshAccount(); await loadHarnesses(); await loadModels(true); renderBar(); renderHero?.();
    endOnboarding(o, {toFolders: true});        // step 2: where meshpool can work
    keyNote(true, null, !!mpSignIn.noCredit);
  };
}

/* Sign in with meshpool: one routine for setup, Settings and a chat whose key stopped working. It opens meshpool's
   sign-in page, waits for the browser to come back, and resolves true once the key the service made is saved. The key
   never reaches the page: /api/signin answers only with a status. say(text, bad) shows progress. */
let mpSigning = null;
function mpSignIn(say = () => {}, host = null) {
  if (mpSigning) { say(T('signin.finish_on_page')); return mpSigning; }
  mpSignIn.serviceError = false; let wait = null, url = "", stopped = false;
  // The page can be closed by mistake, open in the wrong browser or not open at all: it can be opened again, its link
  // copied, or the wait ended, for as long as the app waits.
  const row = () => {
    if (!host || wait) return;
    wait = document.createElement("div"); wait.className = "mpwait";
    wait.innerHTML = `<button type="button" class="btn" data-w="again">${T('signin.open_again')}</button><button type="button" class="linkbtn" data-w="copy">${T('signin.copy_link')}</button><button type="button" class="linkbtn" data-w="stop">${T('signin.stop_waiting')}</button>`;
    host.appendChild(wait); if (!document.activeElement || document.activeElement === document.body || document.activeElement.disabled) $("[data-w=again]", wait).focus();
    $("[data-w=again]", wait).onclick = async () => { try { const r = await post("/api/signin", {action: "start"}); if (r.ok) url = r.url; else say(r.detail || T('signin.could_not_start'), true); } catch (e) { say(e.message, true); } };
    $("[data-w=copy]", wait).onclick = () => navigator.clipboard.writeText(url).then(() => toast(T('signin.link_copied'), 3000), () => toast(T('signin.no_copy')));
    $("[data-w=stop]", wait).onclick = () => { stopped = true; wait.remove(); post("/api/signin", {action: "cancel"}).catch(() => {}); };
  };
  mpSigning = (async () => {
    say(T('signin.opening'));
    let r; try { r = await post("/api/signin", {action: "start"}); } catch (e) { say(e.message, true); return false; }
    if (!r.ok) { mpSignIn.serviceError = !!r.service_error; say(r.detail || r.error || T('signin.could_not_start'), true); return false; }
    url = r.url; say(T('signin.finish_on_page')); row();
    for (let i = 0; i < 1500; i++) {
      await new Promise(f => setTimeout(f, 400));
      if (stopped) { say(""); return false; }
      if (i % 3) continue;                                   // asked every 1.2 s; a click on Cancel is seen at once
      let st; try { st = await post("/api/signin", {action: "status"}); } catch (e) { st = {status: "pending"}; }
      if (stopped) continue;
      if (st.status === "done") { mpSignIn.noCredit = !!st.no_credit; say(T(st.no_credit ? 'signin.done_no_credit' : 'signin.done'), false); return true; }
      if (st.status === "error") { mpSignIn.serviceError = !!st.service_error; say(st.message, true); return false; }
      if (st.status === "idle") { say(T('signin.cancelled'), true); return false; }
    }
    post("/api/signin", {action: "cancel"}).catch(() => {});
    say(T('signin.too_long'), true); return false;
  })().finally(() => { mpSigning = null; wait?.remove(); });
  return mpSigning;
}
// After a sign-in from Settings or a chat: everything that depends on the key is read again.
async function mpSignedIn() { await loadSettings(); await refreshAccount(); await loadModels(true); await loadHarnesses(); renderBar(); renderHero?.(); }

/* Bring your context: what ChatGPT, Claude or Gemini already knows about you, by prompt or by data export, and
   custom GPT / project instructions as skills. */
async function contextPanel(box, opts = {}) {
  if (!box) return;
  let prompt = "", local = {}, links = [];
  try { const ic = await api("/api/import-context"); prompt = ic.prompt; links = ic.links || []; } catch (e) { /* the server is older: hide the panel */ return; }
  try { local = await api("/api/import-chats"); } catch (e) { local = {}; }
  const srcs = opts.noLocal ? [] : Object.entries(local).filter(([, v]) => v.found);     // onboarding has the tick box for these chats: one control
  const n = x => Number(x || 0).toLocaleString();
  box.innerHTML = `<h3 class="onb-h">${T('onb.bring_your_chats_and_memory')}</h3>
    <p class="muted">${T('onb.it_all_stays_on_this')}</p>
    <ol class="ctx-steps">
      <li><b>${T('onb.bring_in_chats_from_chatgpt')}</b>
        <div class="ctx-acts">${links.map(l => `<button class="btn" data-ext="${esc(l.url)}">Get your ${esc(l.name)} export</button>`).join("")}</div>
        <div class="dropzone" id="ctxDrop" tabindex="0" role="button">${T('onb.then_drop_the_export_file')}<input type="file" id="ctxZip" accept=".zip" hidden></div></li>
      ${srcs.length ? `<li><b>${T('onb.on_this_computer')}</b>
        ${srcs.map(([k, v]) => `<span class="ctx-src"><span>${esc(v.name)} <small class="muted">${n(v.found)} session${v.found === 1 ? "" : "s"}</small></span><button class="btn" data-local="${esc(k)}" ${v.imported >= v.found ? "disabled" : ""}>${v.imported >= v.found ? "Imported" : "Import"}</button></span>`).join("")}</li>` : ""}
      <li><b>${T('onb.what_an_assistant_knows_about')}</b>
        <div class="ctx-acts"><button class="btn" id="ctxCopy">1. Copy this prompt</button></div>
        <textarea id="ctxText" rows="3" placeholder="2. Paste its answer here"></textarea>
        <div class="ctx-acts end"><button class="btn primary" id="ctxGo">3. Add to memory</button></div></li>
      <li><details><summary><b>${T('onb.a_custom_gpts_instructions')}</b></summary>
        <input id="ctxName" placeholder="Name" spellcheck="false">
        <textarea id="ctxIns" rows="4" placeholder="${T('onb.paste_the_instructions')}"></textarea>
        <div class="ctx-acts end"><button class="btn primary" id="ctxSkill">${T('onb.save_as_a_skill')}</button></div></details></li>
    </ol><div class="res" id="ctxRes"></div>`;
  $$("[data-ext]", box).forEach(x => { x.onclick = () => openExternal(x.dataset.ext); });
  const res = (t, bad, ok) => { const r = $("#ctxRes", box); r.className = "res" + (bad ? " bad" : ok ? " ok" : ""); r.textContent = t; };
  const refresh = async () => { try { if (typeof loadThreads === "function") await loadThreads(); } catch (e) { /* the list refreshes later */ } };
  $("#ctxCopy", box).onclick = async () => { try { await navigator.clipboard.writeText(prompt); res(T('onb.copied_paste_it_into_your')); } catch (e) { $("#ctxText", box).value = prompt; res(T('onb.copy_the_text_in_the')); } };
  $("#ctxGo", box).onclick = async () => {
    const text = $("#ctxText", box).value.trim(); if (!text) return res(T('onb.paste_the_answer_first'), true);
    try { const r = await post("/api/import-context", {text}); res(`${r.memory} to review in Memory, ${r.instructions} instructions saved.` + (r.skipped?.length ? ` ${r.skipped.length} skipped.` : ""), false, true); if (r.memory) toast(T('onb.review_what_it_found'), 9000, {label: T('onb.open_memory'), fn: () => { try { closeSettings(); } catch (e) { /* onboarding */ } goPage("memory"); }}); } catch (e) { res(e.message, true); }
  };
  const upload = async f => {
    if (!f) return;
    if (!/\.zip$/i.test(f.name)) return res(T('onb.choose_the_export_file_you'), true);
    res(T('memimp.ph_upload'));
    try {
      await api("/api/import-file?job=1&model=1", {method: "POST", body: f, headers: {"Content-Type": "application/zip"}});
      for (let tries = 0; tries < 3000; tries++) {          // the same background import as the Memory page, with its progress
        await new Promise(ok => setTimeout(ok, 700));
        let st; try { st = await api("/api/import-status"); } catch (e) { continue; }
        if (st.state === "failed") return res(st.error || T('memimp.failed'), true);
        if (st.state === "done") {
          await refresh(); const c = st.counts || {};
          res(T('memimp.done', {chats: n(c.imported), facts: n(c.memory)}) + ". " + T('memimp.next'), false, true);
          if (c.imported && st.first) toast(T('memimp.done', {chats: n(c.imported), facts: n(c.memory)}), 9000, {label: T('memimp.review'), fn: () => { try { closeSettings(); } catch (e) { /* onboarding */ } goPage("memory"); }});
          return;
        }
        res(T('memimp.ph_' + (st.phase || "reading"), {done: n(st.done), total: n(st.total)}));
      }
    } catch (e) { res(e.message, true); }
  };
  const dz = $("#ctxDrop", box);
  dz.onclick = () => $("#ctxZip", box).click(); dz.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("#ctxZip", box).click(); } };
  $("#ctxZip", box).onchange = ev => upload(ev.target.files[0]);
  dz.ondragover = e => { e.preventDefault(); dz.classList.add("over"); }; dz.ondragleave = () => dz.classList.remove("over");
  dz.ondrop = e => { e.preventDefault(); dz.classList.remove("over"); upload(e.dataTransfer.files[0]); };
  $$("[data-local]", box).forEach(x => x.onclick = async () => {
    x.disabled = true; res(`Importing ${local[x.dataset.local].name} sessions…`);
    try {
      const r = await post("/api/import-chats", {sources: [x.dataset.local]}); await refresh();
      res(`${local[x.dataset.local].name}: ${r.summary}`, false, true);
      if (r.imported && r.ids?.[0]) toast(`${n(r.imported)} session${r.imported === 1 ? "" : "s"} imported.`, 9000, {label: "Open", fn: () => { try { closeSettings(); } catch (e) { /* onboarding */ } openThread(r.ids[0]); }});
      x.textContent = "Imported";
    } catch (e) { x.disabled = false; res(e.message, true); }
  });
  $("#ctxSkill", box).onclick = async () => {
    const instructions = $("#ctxIns", box).value.trim(); if (!instructions) return res(T('onb.paste_the_instructions_first'), true);
    try { const r = await post("/api/import-context", {name: $("#ctxName", box).value.trim(), instructions}); res(`Saved the skill ${r.skill}.`, false, true); } catch (e) { res(e.message, true); }
  };
}

/* Settings, Plugins: built-in plugin groups (one switch each) and installed plugins in the Claude Code format.
   Nothing in a plugin runs at install; its MCP servers stay off until the user turns each one on. */
async function drawPlugins(b, close) {
  let d;
  try { d = await api("/api/plugins"); } catch (e) { b.innerHTML = `${close}<h3>${T('onb.plugin_bundles')}</h3><div class="res bad">${esc(e.message)}</div>`; return; }
  const say = (text, bad) => { RES("plRes").className = "res " + (bad ? "bad" : "ok"); RES("plRes").textContent = text; };
  const act = async body => { try { const r = await post("/api/plugins", body); await loadSkills(); render(r); return r; } catch (e) { say(e.message, true); return null; } };
  const installed = r => { if (!r?.installed?.length) return; const p = r.installed; const sv = p.reduce((n, x) => n + x.servers.length, 0); say(`Installed ${p.map(x => x.name).join(", ")}: ${p.reduce((n, x) => n + x.skills.length, 0)} skills${sv ? `, ${sv} MCP server${sv === 1 ? "" : "s"} (off until you turn them on)` : ""}.` + p.flatMap(x => x.notes).map(n => " " + n).join("")); };
  const group = g => `<li><label class="switch"><input type="checkbox" data-pb="${esc(g.id)}" ${g.enabled ? "checked" : ""} aria-label="Use ${esc(g.name)}"><span></span></label><span class="tg"><b>${esc(g.name)}</b> <span class="badge modified">${g.agents ? g.agents.length + " sub-agents" : g.skills.length + " skills"}</span>${g.partly ? ` <span class="badge modified">Some on</span>` : ""}<small>${esc(g.description)}</small><small>${esc(g.source)}</small><details><summary style="cursor:pointer;font-size:12px;color:var(--ink-3)">${g.agents ? "Sub-agents it adds" : "Skills it turns on"}</summary><small>${g.agents ? g.agents.map(a => esc(a.id)).join(", ") : g.skills.map(s => "$" + esc(s.id)).join(", ")}</small></details></span></li>`;
  const server = s => `<span style="display:flex;gap:8px;align-items:center;margin-top:4px"><label class="switch" title="Run this server"><input type="checkbox" data-ps="${esc(s.name)}" data-cmd="${esc(s.target)}" ${s.enabled ? "checked" : ""} ${s.present ? "" : "disabled"} aria-label="Turn on ${esc(s.name)}"><span></span></label><code>${esc(s.target)}</code></span>`;
  const plugin = p => `<li><label class="switch"><input type="checkbox" data-pi="${esc(p.name)}" ${p.enabled ? "checked" : ""} aria-label="Use ${esc(p.name)}"><span></span></label><span class="tg"><b>${esc(p.name)}</b>${p.version ? ` <span class="badge modified">${esc(p.version)}</span>` : ""}<small>${esc(p.description)}</small>${p.skills.length ? `<small>Skills: ${p.skills.map(s => "$" + esc(s)).join(", ")}</small>` : ""}${(p.server_status || []).map(server).join("")}<small>From ${esc(p.source)}</small></span><button class="iconbtn" data-pr="${esc(p.name)}" aria-label="Remove ${esc(p.name)}">${ICON.x}</button></li>`;
  const render = v => {
    d = v;
    b.innerHTML = `${close}<h3>Plugin bundles</h3><p class="lead">${T('onb.a_plugin_bundles_skills_mcp')}</p>
      <h3 style="font-size:16px;margin:16px 0 4px">${T('onb.built_in')}</h3><ul class="rows2">${d.catalog.map(group).join("")}</ul>
      <h3 style="font-size:16px;margin:16px 0 4px">${T('onb.installed')}</h3><ul class="rows2">${d.plugins.map(plugin).join("") || `<li class="pnote">${T('onb.no_plugins_installed_yet')}</li>`}</ul>
      <div class="keyrow"><input id="plSrc" placeholder="${T('onb.folder_zip_git_url_or')}" spellcheck="false"><button class="btn primary" id="plAdd">${T('onb.install')}</button></div>
      <div class="dropzone" id="plDrop" style="margin-top:8px" tabindex="0" role="button">${T('onb.or_drop_a_plugin_zip')}<input type="file" id="plFile" accept=".zip,.json" hidden></div><div class="res" id="plRes"></div>`;
    $(".mclose", b)?.addEventListener("click", () => closeSettings());
    $$("[data-pb]", b).forEach(x => x.onchange = async () => { const r = await act({action: "enable", name: x.dataset.pb, on: x.checked}); if (r?.note) say(r.note); });
    $$("[data-pi]", b).forEach(x => x.onchange = () => act({action: "enable", name: x.dataset.pi, on: x.checked}));
    $$("[data-pr]", b).forEach(x => x.onclick = async () => { if (await ask({title: T('onb.remove_this_plugin'), text: T('onb.its_skills_mcp_servers_and'), ok: T('onb.remove_plugin'), danger: true})) act({action: "remove", name: x.dataset.pr}); });
    $$("[data-ps]", b).forEach(x => x.onchange = async () => {
      if (x.checked && !await ask({title: T('onb.turn_on_this_server'), text: `It runs on this computer: ${x.dataset.cmd}`, ok: T('onb.turn_on')})) { x.checked = false; return; }
      try { await post("/api/mcp", {name: x.dataset.ps, enabled: x.checked}); } catch (e) { say(e.message, true); x.checked = !x.checked; }
    });
    $("#plAdd").onclick = async () => { const src = $("#plSrc").value.trim(); if (!src) { $("#plSrc").focus(); return; } say("Installing..."); installed(await act({action: "install", source: src})); };
    const upload = async f => { if (!f) return; let data; try { data = await readB64(f); } catch (e) { return say(upWords(e.why, [f.name]), true); } say("Installing..."); installed(await act({action: "upload", file: {name: f.name, data}})); };
    const dz = $("#plDrop"); dz.onclick = () => $("#plFile").click(); $("#plFile").onchange = () => upload($("#plFile").files[0]);
    dz.ondragover = e => { e.preventDefault(); dz.classList.add("over"); }; dz.ondragleave = () => dz.classList.remove("over");
    dz.ondrop = e => { e.preventDefault(); dz.classList.remove("over"); upload(e.dataTransfer.files[0]); };
  };
  render(d);
}

/* Settings, MCP servers: a library of well-known servers. Adding one puts it in the list switched off; the user fills
   its settings (saved in meshpool.config on this computer) and turns it on. OAuth ones sign in through Connectors. */
async function drawMcpLibrary(b) {
  const box = document.createElement("div"); b.appendChild(box);
  let d;
  try { d = await api("/api/mcp-library"); } catch (e) { box.innerHTML = `<div class="res bad">${esc(e.message)}</div>`; return; }
  const say = (text, bad) => { RES("mlRes").className = "res " + (bad ? "bad" : "ok"); RES("mlRes").textContent = text; };
  const secret = n => /KEY|TOKEN|SECRET|PASSWORD|URI|STRING/.test(n);
  const fields = e => e.settings.map(s => `<label class="field" style="margin-top:4px"><span>${esc(s.name)}</span><input data-ms="${esc(s.name)}" type="${secret(s.name) ? "password" : "text"}" placeholder="${esc(s.hint)}" autocomplete="off" spellcheck="false"></label>`).join("");
  const button = e => e.transport === "connector" || e.transport === "oauth" ? (e.enabled ? "" : `<button class="btn" data-ma="${esc(e.id)}">${T('onb.connect')}</button>`)
    : !e.added ? `<button class="btn" data-ma="${esc(e.id)}">Add</button>` : e.enabled ? "" : `<button class="btn primary" data-mo="${esc(e.id)}">${e.settings.length ? T('onb.save_and_turn_on') : "Turn on"}</button>`;
  const row = e => `<li data-me="${esc(e.id)}"><span class="tg"><b>${esc(e.name)}</b> ${e.enabled ? `<span class="badge added">On</span>` : e.added ? `<span class="badge modified">Added, off</span>` : ""}<small>${esc(e.description)}</small>${dev && e.target ? `<code>${esc(e.target)}</code>` : ""}<small>${dev ? `${esc(e.license)} · <a href="${esc(e.docs)}" target="_blank" rel="noopener">Docs</a>${e.settings.length ? ` · Needs ${e.settings.map(s => esc(s.name)).join(", ")}` : ""}` : e.settings.length ? T('onb.needs_a_key_or_signin') : ""}</small>${e.added && !e.enabled && e.settings.length && e.transport !== "connector" ? fields(e) : ""}</span>${button(e)}</li>`;
  const dev = devOn();
  const order = ["finance", "files", "data", "research", "productivity", "design", "dev"];
  const cats = [...d.categories].filter(c => dev || c !== "dev").sort((a, b) => order.indexOf(a) - order.indexOf(b));
  const draw = () => {
    const cat = S.mcpLibCat || "";
    box.innerHTML = `<h3 style="font-size:16px;margin:16px 0 4px">${T('onb.more_tools')}</h3><p class="lead" style="font-size:13px">${dev ? "Well-known MCP servers, checked to exist. " : ""}Adding one puts it in the list above, switched off. Fill in its settings, then turn it on. Keys stay on this computer.</p>
      <div class="cnchips" style="margin-bottom:12px">${["", ...cats].map(c => `<button class="btn${c === cat ? " primary" : ""}" data-mc="${c}">${c ? c[0].toUpperCase() + c.slice(1) : "All"}</button>`).join("")}</div>
      <ul class="rows2">${d.library.filter(e => (dev || e.category !== "dev") && (!cat || e.category === cat)).sort((a, b) => order.indexOf(a.category) - order.indexOf(b.category)).map(row).join("")}</ul><div class="res" id="mlRes"></div>`;
    nameRows(box);
    $$("[data-mc]", box).forEach(x => x.onclick = () => { S.mcpLibCat = x.dataset.mc; draw(); });
    $$("[data-ma]", box).forEach(x => x.onclick = async () => {
      try {
        const r = await post("/api/mcp-library", {action: "add", id: x.dataset.ma});
        if (r.result.connector) { await post("/api/connectors", {action: "connect", id: r.result.connector}); S.connCache = null; d = r; draw(); say(`Finish signing in in the ${r.inapp === false ? "browser window" : "Browser panel"}. New chats can then use it.`); return; }
        renderSection("mcp");
      } catch (e) { say(e.message, true); }
    });
    $$("[data-mo]", box).forEach(x => x.onclick = async () => {
      const values = {}; $$(`[data-me="${x.dataset.mo}"] [data-ms]`, box).forEach(i => { if (i.value.trim()) values[i.dataset.ms] = i.value.trim(); });
      try { await post("/api/mcp-library", {action: "configure", id: x.dataset.mo, values}); renderSection("mcp"); } catch (e) { say(e.message, true); }
    });
  };
  draw();
}

/* Bring your setup: skills and MCP servers from Claude, Codex, Cursor and other apps on this computer. */
async function importPanel(box, onDone) {
  box.innerHTML = "";
  let loading = true;
  const slow = setTimeout(() => { if (loading) box.innerHTML = `<div class="res">Looking…</div>`; }, 300);      // a quick answer shows no loading text at all
  let f;
  try { f = await api("/api/import-agents"); } catch (e) { loading = false; clearTimeout(slow); box.innerHTML = `<div class="res bad">${esc(e.message)}</div>`; return; }
  loading = false; clearTimeout(slow);
  // Plain labels for what other apps hold ("Notes from Claude Code", "Saved skills"); a hook has no plain name, so it is not listed
  const agents = f.agents.map(a => Object.assign({}, a, {items: a.items.filter(i => i.kind !== "hook")})).filter(a => a.items.length);
  if (!agents.length) { box.innerHTML = `<span></span>`; onDone?.(null); return; }
  const KIND = {skill: "Saved skill", mcp: "Connected tool", memory: "Saved memory", instructions: "Notes"};
  let curAgent = "";
  const itemName = it => it.kind === "instructions" ? `Notes from ${curAgent}` : it.name;
  const item = it => `<label class="imp ${it.exists ? "have" : ""}"><input type="checkbox" data-key="${esc(it.key)}" ${it.exists ? "disabled" : ""}><span class="tg"><b>${esc(itemName(it))}</b> <span class="badge modified">${KIND[it.kind] || "Item"}</span>${it.exists ? ` <span class="badge">Already here</span>` : ""}${it.kind === "memory" ? "" : `<small>${esc((it.preview || "").slice(0, 140))}</small>`}${(it.stripped || []).length ? `<small>Left out: ${esc(it.stripped.join(", "))}</small>` : ""}${(it.risks || []).length ? `<small class="bad">Check first: ${esc(it.risks.slice(0, 3).join("; "))}</small>` : ""}</span></label>`;
  const sum = a => ["skill", "mcp", "memory", "instructions"].map(k => [k, a.items.filter(i => i.kind === k).length]).filter(([, n]) => n).map(([k, n]) => `${n} ${({skill: "saved skill", mcp: "connected tool", memory: "saved memor", instructions: "set of notes"})[k]}${k === "memory" ? (n === 1 ? "y" : "ies") : n === 1 ? "" : k === "instructions" ? "" : "s"}`).join(", ");
  box.innerHTML = `<h3 class="onb-h">Agents on this computer</h3>
    ${agents.map(a => (curAgent = a.name, `<details class="impag" open><summary><b>${esc(a.name)}</b> <small class="muted">${esc(sum(a))}</small></summary><div class="impl">${a.items.map(item).join("")}</div></details>`)).join("")}${agents.some(a => a.credentials_not_read.length) ? `<small class="muted">Logins are never read.</small>` : ""}
    <div style="display:flex;gap:8px;align-items:center;margin-top:8px"><button class="btn primary" id="impGo">Import selected</button><button class="linkbtn" id="impDry">Preview only</button></div><div class="res" id="impRes"></div>`;
  const keys = () => $$("[data-key]", box).filter(x => x.checked && !x.disabled).map(x => x.dataset.key);
  const say = (t, cls) => { const r = $("#impRes", box); r.className = "res " + (cls || ""); r.textContent = t; };
  const text = (r, dry) => `${dry ? "Would import" : "Imported"} ${r.skills.length} skill${r.skills.length === 1 ? "" : "s"}, ${r.mcp.length} tool${r.mcp.length === 1 ? "" : "s"}, ${r.memory} to review in Memory, ${r.instructions} instruction file${r.instructions === 1 ? "" : "s"}.`
    + ((r.hooks || []).length ? ` ${dry ? "Would add" : "Added"} ${r.hooks.length} hook${r.hooks.length === 1 ? "" : "s"}.` : "") + (r.stripped.length ? ` Keys left out of ${r.stripped.map(x => x.server).join(", ")}: add them in Settings.` : "") + (r.errors.length ? " Problems: " + r.errors.join("; ") : "");
  $("#impDry", box).onclick = async () => { const k = keys(); if (!k.length) return say("Nothing selected."); try { say(text(await post("/api/import-agents", {keys: k, dry_run: true}), true)); } catch (e) { say(e.message, "bad"); } };
  $("#impGo", box).onclick = box._import = async () => {
    const k = keys(); if (!k.length) return say("Nothing selected.");
    $("#impGo", box).disabled = true;
    try {
      const r = await post("/api/import-agents", {keys: k});
      await loadSkills(); S.connCache = null;
      say(text(r, false), r.errors.length ? "bad" : "ok"); box.dataset.done = "1"; onDone?.(r);
      if (r.memory) toast("Review what it found.", 9000, {label: "Open Memory", fn: () => { try { closeSettings(); } catch (e) { /* onboarding */ } goPage("memory"); }});
    } catch (e) { say(e.message, "bad"); }
    $("#impGo", box).disabled = false;
  };
}

/* Where meshpool can work: the last onboarding step (and, once after an update, a step of its own). "Start without a
   folder" is chosen from the start, as the safest choice; the whole home folder comes last, quieter, with its risk said
   (CXO U-OB5, U-OB6). macOS permissions are not asked for here, all at once: the Mac asks for each one the first time
   its feature needs it (folders when an agent opens them, Screen Recording and Accessibility when computer use starts,
   Automation when an agent controls another app), and Settings, Permissions lists them (U-OB7). Importing from other
   apps is one optional link, not a step (U-OB9). opts.keyOk: the sign-in just finished (U-OB3). */
const SCOPE_LATER = T('onb.add_your_own_folders_any');
// U4: an account with no credit left gets an Add credit link after signing in
const keyEmpty = sp => !!(sp && sp.budget != null && sp.spent != null && sp.spent >= sp.budget);
function permStep(host, opts = {}) {
  const o = host || Object.assign(document.createElement("div"), {className: "onb", id: "onb"});
  if (!host) { if ($("#onb")) return; document.body.appendChild(o); }
  store("permsAsked", 1); store("onbStep", 2);
  const mac = S.settings.platform === "darwin";
  let card = $("#onbPerm", o);
  if (!card) { card = document.createElement("div"); card.className = "onb-card"; card.id = "onbPerm"; o.appendChild(card); }
  card.hidden = false;
  const mine = () => S.pj.filter(q => q.link?.type === "folder" && q.pinned);
  let chosen = mine().length ? "pick" : "later";
  const opt = (id, name, text, extra = "") => `<button class="scopeopt${id === "home" ? " quiet" : ""}" data-scope="${id}" role="radio" aria-checked="${id === chosen}"><b>${name}</b><small>${text}</small>${extra}</button>`;
  card.innerHTML = `<img class="logo mlogo" src="${logoSrc()}" alt="meshpool"><div class="onb-body">
    ${onbSteps(2)}<h1>${T('onb.choose_where_meshpool_can_work')}</h1><p>${defaultMode() === "skip" ? esc(T('onb.where_chats_work', {skip: MODE_NAME.skip})) : T('onb.only_where_you_allow')}</p><p class="pnote" id="oCap">${esc(capLine())}${defaultMode() === "skip" ? ` <span id="oMode">${esc(T('onb.mode_skip', {skip: MODE_NAME.skip, ask: MODE_NAME.ask}))}</span>` : ""}</p>
    ${opts.keyOk && opts.noCredit ? `<p class="credit" id="oKeyOk">${T('onb.your_key_works_but_your')}<a href="${MP_SIGNIN}" target="_blank" rel="noopener">${T('onb.add_credit_at_meshpoolai')}</a>${T('signin.before_first_message')}</p>` : opts.keyOk ? `<p class="credit" id="oKeyOk">${T('onb.key_accepted')} <a href="${MP_SIGNIN}" target="_blank" rel="noopener">${keyEmpty(opts.spend) ? T('onb.add_credit_at_meshpoolai') : T('onb.add_credit_or_manage_your')}</a></p>` : ""}
    <div class="scope rows" role="radiogroup" aria-label="${esc(T('onb.where_meshpool_can_work'))}">
      ${opt("later", T('onb.start_without_a_folder'), T('onb.each_chat_keeps_its_files'))}
      ${opt("pick", T('onb.folders_i_choose'), T('onb.add_one_or_more_folders'))}
      ${opt("home", T('onb.my_whole_home_folder'), T('onb.documents_desktop_downloads_and_everything'), `<small class="risk">${T('onb.agents_can_read_and_change')}</small>`)}
    </div><div class="res" id="oScope"></div>
    <div id="oPermH" hidden><h3 class="onb-h">${T('onb.what_meshpool_can_do')}</h3>
    <ul class="rows2" id="oPerms"></ul></div>
    ${mac ? `<p class="credit" id="oPermLater">${T('onb.your_mac_asks_for_each')}</p>` : ""}</div>
    <div class="onb-go"><button class="bigbtn" id="oDone">${T('onb.start_using_meshpool')}</button><span class="sp"></span>${$("#onbKey", o) ? `<button class="linkbtn" id="oBack">${T('onb.back')}</button>` : ""}<button class="linkbtn" id="oImp">${T('onb.import_optional')}</button></div>`;
  const draw = async () => {           // Windows and Linux: what is set up, to read; nothing is asked for here
    if (mac) return;
    try {
      const r = await post("/api/permissions", {});
      const rows = r.rows.filter(x => x.id !== "automation");
      $("#oPerms", card).innerHTML = rows.map(x => `<li><span class="tg"><b>${esc(x.name)}</b><small>${esc(x.why)}</small></span>${x.ok ? `<span class="badge added">${T('onb.allowed')}</span>` : `<span class="badge">${T('onb.not_found')}</span>`}</li>`).join("") || (r.note ? `<li class="pnote">${esc(r.note)}</li>` : "");
      $("#oPermH", card).hidden = !rows.length && !r.note;
    } catch (e) { /* the step still works without the list */ }
  };
  const mark = id => { chosen = id; $$("[data-scope]", card).forEach(y => y.setAttribute("aria-checked", String(y.dataset.scope === id))); };
  $$("[data-scope]", card).forEach(x => x.onclick = async () => {
    const res = $("#oScope", card), was = chosen;
    try {
      if (x.dataset.scope === "pick") {     // the folder becomes a project: in the sidebar, the picker, and new chats work in it
        const r = await pickProject({project: true, noHome: true}), p = r?.pid && S.pj.find(q => q.id === r.pid);
        if (p) { newThread({last: true}); }
        const m = mine();
        mark(m.length ? "pick" : was);      // a closed picker leaves the earlier choice selected
        res.className = m.length ? "res ok" : "res"; res.textContent = m.length ? T('onb.folders_added', {names: m.map(q => q.name).join(", "), folder: p ? p.name : m[0].name}) : T('onb.no_folder_added_yet');
      }
      else if (x.dataset.scope === "home") {
        const r = await post("/api/projects", {action: "home"}); S.projects = r.projects; renderSide(); newThread(r.picked); mark("home"); res.className = "res ok"; res.textContent = T('onb.home_allowed');
        if (mac) post("/api/permissions", {id: "folders"}).catch(() => {});      // the feature is used now: the Mac asks for those folders once
      }
      else { mark("later"); res.className = "res"; res.textContent = SCOPE_LATER; }
    } catch (e) { res.className = "res bad"; res.textContent = e.message; }
    // a short window: the line under the choices is never left under the body's faded edge (only the body scrolls)
    const bd = res.closest(".onb-body"), over = bd ? res.getBoundingClientRect().bottom + 16 - bd.getBoundingClientRect().bottom : 0;
    if (over > 0) bd.scrollTop += over;
  });
  $("#oDone", card).onclick = () => endOnboarding(o);
  $("#oBack", card)?.addEventListener("click", () => { card.hidden = true; $("#onbKey", o).hidden = false; $("#oMpSign")?.focus(); });
  $("#oImp", card).onclick = () => setupStep(o, card);
  draw();
}

/* After the key step: what the key check said, once, as a toast with the way to add credit. */
function keyNote(mine, spend, noCredit) {
  if (!mine) return toast(T('signin.toast_connected'), 3500);
  if (noCredit || keyEmpty(spend)) return toast(T('signin.toast_no_credit'), 8000, {label: T('settings.add_credit'), fn: () => window.open(MP_SIGNIN, "_blank", "noopener")});
  toast(T('signin.toast_ready'), 4500);
}

/* The end of onboarding, from the last step or from the import page. */
function endOnboarding(o, next) {
  if (next?.toFolders) { const kc = $("#onbKey", o); if (kc) kc.hidden = true; return permStep(o, next); }   // the key step hands over to step 2, where meshpool can work
  store("onbDone", 1); store("onbFull", 0); post("/api/settings", {values: {MH_ONBOARDED: "1"}}).catch(() => {});
  o.remove(); renderBar(); renderHero();
}

/* Import (optional): skills, tools and notes from other apps on this computer, past chats, and what another assistant
   knows about you. Opened from the onboarding link; not a numbered step. */
function setupStep(o, prev) {
  prev?.remove();
  const card = document.createElement("div"); card.className = "onb-card"; card.id = "onbSetup"; o.appendChild(card);
  card.innerHTML = `<img class="logo mlogo" src="${logoSrc()}" alt="meshpool"><div class="onb-body">
    <h1>${T('onb.import_optional')}</h1><p>${T('onb.nothing_from_other_apps_is')}</p>
    <div id="oImport"></div>
    <div id="oContext"></div>
    <label class="switchrow" id="oLocalRow" hidden><input type="checkbox" id="oLocal"> <span id="oLocalTxt"></span></label></div>
    <div class="onb-go"><button class="bigbtn" id="oFinish">${T('onb.start_using_meshpool')}</button></div>`;
  importPanel($("#oImport", card)).then(() => { const b = $("#impGo", card); if (b) b.hidden = true; });
  contextPanel($("#oContext", card), {noLocal: true});
  let found = {};
  api("/api/import-chats").then(l => { found = l; const n = Object.values(l).filter(v => v.default).reduce((a, v) => a + v.found - v.imported, 0); if (n) { $("#oLocalTxt", card).textContent = T('onb.copy_past_chats', {apps: Object.values(l).filter(v => v.default).map(v => v.name).join(", "), n: n.toLocaleString()}); $("#oLocalRow", card).hidden = false; } }).catch(() => {});
  store("onbStep", 3);
  $("#oFinish", card).onclick = async () => {
    store("onbDone", 1); store("onbFull", 0);         // ticked items are imported on the way out; no extra click
    const box = $("#oImport", card);
    const srcs = Object.entries(found).filter(([, v]) => v.default).map(([k]) => k);
    if (srcs.length && $("#oLocal", card)?.checked && !$("#oLocalRow", card).hidden) { try { const r = await post("/api/import-chats", {sources: srcs}); if (r.imported) toast(T('onb.chats_imported', {n: r.imported.toLocaleString()}), 9000, {label: T('onb.open'), fn: () => openThread(r.ids[0])}); await loadThreads(); } catch (e) { /* the page can import later */ } }
    if (box?._import && !box.dataset.done && $$("[data-key]", box).some(x => x.checked)) { $("#oFinish", card).disabled = true; $("#oFinish", card).textContent = T('onb.importing'); await box._import(); }
    endOnboarding(o);
  };
}

/* ================================== updates ================================== */
async function checkUpdate(force) {
  try { S.upd = await post("/api/update/check", {force: !!force}); } catch (e) { S.upd = {ok: false, error: e.message}; }
  await updStatus();
  return S.upd;
}
/* The background updater's state: downloading, ready ("Restart to update"), installing, or an error. Polled quickly while it works. */
async function updStatus() {
  try { S.ust = await post("/api/update/status", {}); } catch (e) { S.ust = null; }
  const c = S.ust?.check;       // a release only the background check found shows without a reload
  if (c && (!S.upd || !S.upd.ok || (c.checked_at || 0) > (S.upd.checked_at || 0))) S.upd = Object.assign({}, c, {ok: true});
  renderUpdBar(); if ($("#updMore") && !S.updBusy) updatePanel(curUpd());
  const r = S.ust?.last_result;
  if (r) toast(r.message || (r.ok ? "meshpool was updated." : "The update did not finish."), r.ok ? 5000 : 12000);
  clearTimeout(S.ustT); S.ustT = 0;
  // Not while the tab is hidden: the poll stops there, and coming back to the tab starts it again at once.
  const next = () => { S.ustT = 0; if (document.hidden) S.ustOff = true; else updStatus(); };
  if (document.hidden) S.ustOff = true;
  else S.ustT = setTimeout(next, ["downloading", "verifying", "staging", "checking", "installing"].includes(S.ust?.state) ? 3000 : 60000);
  return S.ust;
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && S.ustOff) { S.ustOff = false; updStatus(); } });
function updPct(s) { return s && s.total ? Math.min(99, Math.floor(100 * s.done / s.total)) : 0; }
/* The release to talk about: the last check, or the one the updater's own state names. */
function curUpd() {
  const u = S.upd, s = S.ust;
  if (s?.state === "available" && !(u?.ok && u.newer)) return {ok: true, newer: true, latest: s.latest || s.tag, current: s.current, url: s.url, kind: s.kind, pending_restart: false};
  return u;
}
const updKind = () => curUpd()?.kind || S.ust?.kind || S.ust?.check?.kind || "";
const updWhen = t => { if (!t) return ""; const d = new Date(t > 1e12 ? t : t * 1000); return isNaN(d) ? "" : d.toLocaleString([], {dateStyle: "medium", timeStyle: "short"}); };
function renderUpdBar() {
  const bar = $("#updBar"); if (!bar) return;
  const s = S.ust, u = curUpd();
  if (updKind() === "dev") bar.hidden = true;           // a git checkout updates with git pull, not from here
  else if (s?.state === "installing") { bar.hidden = false; bar.dataset.act = "about"; bar.innerHTML = `<span class="dot"></span>Installing update...`; }
  else if (s?.state === "ready") { bar.hidden = false; bar.dataset.act = "apply"; bar.innerHTML = `<span class="dot"></span>Update ready<span class="go">Restart</span>`; }
  else if (["downloading", "verifying", "staging"].includes(s?.state)) { bar.hidden = false; bar.dataset.act = "about"; bar.innerHTML = `<span class="dot"></span>Downloading update${s.state === "downloading" && s.total ? " " + updPct(s) + "%" : "..."}`; }
  else if (u?.ok && u.newer) { bar.hidden = false; bar.dataset.act = "about"; bar.innerHTML = `<span class="dot"></span>meshpool ${esc(u.latest || "")} is available<span class="go">Update</span>`; }
  else bar.hidden = true;
}
/* The data folder passed about 2 GB and nothing cleans it: ask once (either answer is final), offering Keep chat files
   for in Settings, Your data. */
async function storageNotice() {
  const n = S.settings?.storage_notice; if (!n || $(".scrim")) return;
  const go = await ask({title: `meshpool's data folder is ${fmtBytes(n.bytes)}`, text: "Old chats and their files can be deleted on their own. Choose how long to keep them in Settings, Your data. Pinned and open chats always stay.", ok: "Choose", cancel: "Not now"});
  post("/api/data", {action: "size_notice_seen"}).catch(() => {});
  S.settings.storage_notice = null;
  if (go) openSettings("data");
}
/* An update (or a policy) changed the access mode new chats start in without the person choosing it: tell them once,
   staying until dismissed, and offer Settings, Permissions. */
async function modeNotice() {
  const n = S.settings?.mode_notice; if (!n || $(".scrim")) return;
  const text = n.text || T("set.mode_changed_notice", {new: MODE_NAME[n.new] || n.new, old: MODE_NAME[n.old] || n.old});
  const go = await ask({title: T("set.mode_changed_title"), text, ok: T("set.mode_changed_open"), cancel: T("set.mode_changed_ok")});
  post("/api/settings", {dismiss_mode_notice: true}).catch(() => {});
  S.settings.mode_notice = null;
  if (go) openSettings("permissions");
}
/* A first start that needs no set-up steps (a key is there already): their last one says that new chats start in Skip
   permissions, so it is said here. Set-up counts as finished once it was read. */
async function firstModeNotice() {
  if (QUICK || store("onbDone") || get0("MH_ONBOARDED") === "1" || $("#onb")) return;
  const go = defaultMode() === "skip" && await ask({title: T("composer.how_much_meshpool_does_without"),
    text: T("onb.mode_skip", {skip: MODE_NAME.skip, ask: MODE_NAME.ask}), ok: T("set.mode_changed_open"), cancel: T("set.mode_changed_ok")});
  store("onbDone", 1); post("/api/settings", {values: {MH_ONBOARDED: "1"}}).catch(() => {});
  if (go) openSettings("permissions");
}
/* What the start has to say, one after the other, each once the dialog before it is closed. */
async function startNotices(ms = 1000) {
  for (const say of [modeNotice, firstModeNotice, storageNotice]) {
    do await new Promise(r => setTimeout(r, ms)); while ($(".scrim"));
    await say();
  }
}
async function bootId() {
  try { const r = await fetch("/healthz", {cache: "no-store"}); if (r.ok) return (await r.json()).boot || null; } catch (e) {}
  return null;
}
/* Wait for a new server process (a different boot id on /healthz), then reload. Never reloads on the old server. */
function waitForNewServer(oldBoot, out) {
  const t0 = Date.now(); let down = false;
  const say = t => { if (out) out.textContent = t; else toast(t, 12000); };
  return new Promise(resolve => {
    const tick = async () => {
      let b = null;
      try { const r = await fetch("/healthz", {cache: "no-store"}); if (r.ok) b = (await r.json()).boot || null; else down = true; } catch (e) { down = true; }
      if (b && (oldBoot ? b !== oldBoot : down)) { location.reload(); resolve(true); return; }
      if (Date.now() - t0 < 90000) setTimeout(tick, 1000);
      else { say("meshpool closed. Open it again to use the new version."); resolve(false); }
    };
    setTimeout(tick, 1000);
  });
}
async function applyUpdate() {
  const before = await bootId();
  let r; try { r = await post("/api/update/apply", {}); } catch (e) { r = {ok: false, error: e.message}; }
  if (!r.ok) { toast(r.error || "Could not restart to update.", 8000); return; }
  if (r.mode === "code") { toast("Restarting meshpool...", 60000); waitForNewServer(r.boot || before); return; }
  toast("Updating meshpool. It reopens in a moment.", 60000);
}
function updatePanel(u) {
  const res = RES("updRes"), more = $("#updMore"); if (!res || !more) return;
  const s = S.ust || {}, st = s.settings || {};
  const cerr = s.check_error ? `<div><small style="color:var(--ink-3)">The last check for updates did not work: ${esc(s.check_error)}</small></div>` : "";
  const opts = `<div style="margin-top:12px"><label style="display:flex;gap:8px;align-items:center;min-height:24px"><input type="checkbox" id="updAuto" ${st.auto_download === false ? "" : "checked"}> Download updates automatically</label><small style="color:var(--ink-3)">An update that is ready installs when you quit meshpool, or when you press Restart.</small></div>${cerr}`;
  const bindOpts = () => { const c = $("#updAuto"); if (c) c.onchange = () => post("/api/update/settings", {auto_download: c.checked}).catch(() => {}); };
  const ver = s.latest || s.tag || u?.latest || "";
  const link = url => url ? `<a class="btn" href="${esc(url)}" target="_blank" rel="noopener">What's new</a>` : "";
  if (s.state === "installing") { res.className = "res"; res.textContent = `Installing meshpool ${ver}. meshpool restarts when it is done.`; more.innerHTML = opts; bindOpts(); return; }
  if (s.state === "ready") {
    const err = s.error || s.fail?.error || "";
    if ((s.install_failures || 0) > 0) { res.className = "res bad"; res.textContent = `${err || "The last install did not finish."} It will not install automatically when you quit. Press Restart to try again.`; }
    else { res.className = "res ok"; res.textContent = s.manual ? `meshpool ${ver} is ready. It installs when you press Restart.` : `meshpool ${ver} is ready to install.`; }
    more.innerHTML = `<div style="display:flex;gap:8px;align-items:center;margin-top:8px"><button class="btn primary" id="updGo">Restart to update</button>${link(s.url)}</div>${opts}`;
    $("#updGo").onclick = applyUpdate; bindOpts(); return; }
  if (["downloading", "verifying", "staging"].includes(s.state)) { res.className = "res"; res.textContent = s.state === "downloading" ? `Downloading meshpool ${ver}${s.total ? " (" + updPct(s) + "%)" : ""}. You can keep working.` : `Checking meshpool ${ver}...`; more.innerHTML = opts; bindOpts(); return; }
  if (s.state === "failed" || (s.state === "error" && s.error && u?.newer !== false)) {
    const nt = updWhen(s.fail?.next_try || s.next_try);
    res.className = "res bad"; res.textContent = s.error || s.fail?.error || "The update did not finish.";
    more.innerHTML = `<div style="display:flex;gap:8px;align-items:center;margin-top:8px"><button class="btn" id="updGo">Try again</button>${s.url ? `<a class="btn" href="${esc(s.url)}" target="_blank" rel="noopener">Release page</a>` : ""}${nt ? `<small id="updNext" style="color:var(--ink-3)">meshpool tries again at ${esc(nt)}.</small>` : ""}</div>${opts}`;
    $("#updGo").onclick = async () => { await post("/api/update/download", {}).catch(() => {}); setTimeout(updStatus, 800); }; bindOpts(); return; }
  if (s.state === "withdrawn") { res.className = "res bad"; res.textContent = s.error || `meshpool ${ver} was withdrawn. Stay on your current version.`; more.innerHTML = opts; bindOpts(); return; }
  if (!u) { res.textContent = ""; more.innerHTML = cerr; return; }
  if (!u.ok) { res.className = "res bad"; res.textContent = u.error; more.innerHTML = cerr; return; }
  if (!u.newer) { res.className = "res ok"; res.textContent = `You have the latest version (${u.current}).`; more.innerHTML = opts; bindOpts(); return; }
  const kind = u.kind || s.kind;
  if (kind === "dev") {
    res.className = "res"; res.textContent = `meshpool ${u.latest} is available. This copy runs from a git checkout: run git pull in it to update.`;
    more.innerHTML = `<div style="display:flex;gap:8px;align-items:center;margin-top:8px"><button class="btn" id="updCopy">Copy</button>${link(u.url)}</div>${cerr}`;
    $("#updCopy").onclick = () => { try { navigator.clipboard.writeText("git pull").then(() => toast("Copied: git pull"), () => toast("Could not copy.")); } catch (e) { toast("Could not copy."); } };
    return; }
  res.className = "res"; res.textContent = `meshpool ${u.latest} is available. You have ${u.current}.`;
  const how = ["mac-app", "win-app"].includes(kind) ? "Downloads in the background; installs when you restart." : "Installs in place in under a minute, then restarts.";
  const busy = !!S.updBusy;
  more.innerHTML = `<div style="display:flex;gap:8px;align-items:center;margin-top:8px"><button class="btn primary" id="updGo" ${busy ? `disabled title="Wait until the current work finishes."` : ""}>${busy ? "Installing..." : ["mac-app", "win-app"].includes(kind) ? "Download update" : "Update now"}</button>${link(u.url)}<small style="color:var(--ink-3)">${esc(how)}</small></div><div class="res" id="updOut"></div>${["mac-app", "win-app"].includes(kind) ? opts : cerr}`;
  bindOpts();
  const btn = $("#updGo"); if (!btn) return;
  btn.onclick = async () => {
    const out = RES("updOut"); S.updBusy = true; btn.disabled = true; btn.textContent = "Installing...";
    out.className = "res"; out.textContent = "Starting the update.";
    const before = await bootId();
    let r; try { r = await post("/api/update/install", {}); } catch (err) { r = {ok: false, error: err.message}; }
    S.updBusy = false;
    if (!r.ok) { btn.disabled = false; btn.textContent = ["mac-app", "win-app"].includes(kind) ? "Download update" : "Update now"; out.className = "res bad"; out.textContent = r.error; return; }
    out.className = "res ok"; out.textContent = r.message || "Restarting meshpool...";
    if (r.action === "restarting") { btn.disabled = true; waitForNewServer(r.boot || before, out); }
    else if (r.action === "downloading" || r.action === "ready") { btn.remove(); updStatus(); }
    else if (r.action === "restart") { btn.disabled = false; btn.textContent = "Restart now"; btn.onclick = () => restartApp(); }
    else if (r.action !== "installer") btn.remove();
    else { btn.disabled = false; btn.textContent = "Update now"; }
  };
}
async function restartApp(bootBefore) {
  const out = RES("updOut"); if (out) { out.className = "res"; out.textContent = "Restarting meshpool..."; }
  const before = (typeof bootBefore === "string" && bootBefore) || await bootId();
  let r = {}; try { r = await post("/api/update/restart", {}); } catch (e) {}
  waitForNewServer(before || r.boot, out && out.id ? out : null);
}

/* ================================== boot ================================== */
(async () => {
  shell();
  // The window shows once, whole: the shell, the sidebar and the chat that was open arrive together, not in three steps.
  let booting = null; const reveal = () => $("#app")?.classList.remove("booting"); setTimeout(reveal, 2500);
  document.addEventListener("click", e => {          // the buttons that appear on hover under a message of yours
    const ma = e.target.closest("[data-ma]"); if (!ma || !ma.closest(".msg-user")) return;   // the MCP library's Add button also has data-ma
    const text = userText(ma.closest(".msg-user"));
    if (ma.dataset.ma === "copy") copyMarkdown(splitAtt(text).text);   // your words, not the files note
    else if (ma.dataset.ma === "rewind" || ma.dataset.ma === "fork") rewindFork(ma.dataset.ma, ma.closest(".msg-user"));
    else { const i = $("#input"); i.value = text; i.focus(); i.dispatchEvent(new Event("input")); toast("Edit it and send to ask again.", 3500); }
  });
  document.addEventListener("click", e => { const b = e.target.closest(".flink, .outs [data-open]"); if (!b || !b.classList.contains("flink")) return;
    openPreview(b.dataset.root || curRoot(), b.dataset.open); });
  // New items in an open thread ease in; a thread being opened shows at once (no wave of animations).
  new MutationObserver(ms => { if (!S.cur?.ready) return; for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1 && n.id !== "working" && !n.classList.contains("hist")) n.classList.add("enter"); })
    .observe($("#col"), {childList: true});
  try { await Promise.all([loadSettings(), loadProjects(), loadHarnesses(), loadSkills(), loadPj()]); }
  catch (e) { reveal(); $("#col").innerHTML = `<div class="hero"><h1>meshpool could not start</h1><p class="sub">${esc(e.message)}</p></div>`; return; }
  applyProfile();                                      // MH_PROFILE=teams: no Code tab, Auto only, Fast or Best (composer.js)
  // One failed request must not end start-up here: try again, then go on without the list (its timer below fetches it).
  await loadThreads().catch(() => new Promise(r => setTimeout(r, 400)).then(loadThreads)).catch(() => {});
  await loadPj();
  // The same window (sessionStorage) on the same server process: the page was reloaded, not the app opened again.
  let reloaded = false;
  try { const boot = await bootId(); reloaded = !!boot && sessionStorage.getItem("mp_boot") === boot; if (boot) sessionStorage.setItem("mp_boot", boot); } catch (e) { /* no storage */ }
  loadAccount(); loadCaps(); loadConnectors(); loadStyles().then(() => renderBar());
  // Words typed while a slow computer was still starting: they stay, in the new chat they were typed in.
  const early = $("#input").value.trim() || S.attachments.length ? S.attachments : null;
  // A chat, a project or a page opened from the sidebar meanwhile stays: start-up used to put a new chat in its place, and
  // the message just sent in it was gone.
  const here = !!S.cur || S.view !== "chat";
  if (!here) newThread();
  if (early && !here) { S.attachments = early; renderAttach(); }
  if (QUICK) booting = quickBack();
  if (!S.settings.ready) showOnboarding();
  else {
    S.modelsP = loadModels().then(renderBar);
    startNotices();
    // 21. a thread waiting for the user's OK opens straight away after a restart. A reload stays in the chat being read:
    // the sidebar says another one waits (shell.js waitRow).
    const waiting = S.threads.find(t => t.state === "waiting" && !t.archived);
    const at = store("last_chat"), last = S.threads.some(t => t.id === at && !t.archived) ? at : "";
    if (QUICK) { /* its own chat, above */ }
    else if (here) booting = null;
    else if (early) booting = null;                                // words typed meanwhile stay in the new chat
    else if (waiting && !(reloaded && last)) booting = openThread(waiting.id);
    else if (last) booting = openThread(last);
  }   // set up but onboarding left halfway
  // A panel left open comes back with its chat. With no chat to open there is nothing to show in it, and the sidebar it folded
  // would leave New out of reach: start with the panel shut (it stays remembered for the next chat).
  if (S.panel && !S.cur) { S.panelWas = S.panel; S.panel = null; }
  renderPanel();
  slideLibEmpty();   // the slide-library card is drawn with the first screen, not pushed in after it
  Promise.race([Promise.all([booting, S.libP, S.modelsP]).catch(() => {}), new Promise(r => setTimeout(r, 1200))]).then(() => requestAnimationFrame(reveal));
  if (MP.desktop) { const ping = () => post("/api/ping").catch(() => {}); ping(); setInterval(ping, 30000); }
  setTimeout(() => checkUpdate(false), 3000); setTimeout(updStatus, 1000);
  window.addEventListener("resize", () => { clearTimeout(S.rzT); S.rzT = setTimeout(fitPanel, 120); });
  window.addEventListener("focus", () => { loadPj().then(renderSide); });
  window.addEventListener("focus", () => { loadSettings().catch(() => {}); });      // the mode by Send, saved elsewhere meanwhile
  setupScroll();
  { const h = /^#settings\/([\w-]+)/.exec(location.hash); if (h && S.settings.ready) openSettings(h[1]); }      // a link to a settings page opens it
  // The sidebar list: every 4 s while something runs, every 20 s otherwise, never while the tab is hidden.
  let thT = 0;
  setInterval(() => { if (document.hidden) return; const run = S.threads.some(t => ["working", "waiting"].includes(t.state)); if (Date.now() - thT < (run ? 3500 : 20000)) return; thT = Date.now(); Promise.resolve(loadThreads()).catch(() => {}); }, 4000);
  officePairs();                                       // an Office panel asking to connect: every 4 s while the listener runs
  setInterval(() => { if (S.officeOn) officePairs(); }, 4000);
  window.addEventListener("focus", officePairs);
  window.addEventListener("focus", () => { if (!document.hidden) S.spTick?.(); });     // back from an editor: the Session panel shows its edits
  document.addEventListener("visibilitychange", () => { if (document.hidden) return; S.spTick?.(); if (S.cur) progressBg(S.cur.id); thT = Date.now(); Promise.resolve(loadThreads()).catch(() => {}); wakeFrame(); const c = S.cur; if (c && !c.stage) { clearTimeout(c.pollT); c.quiet = 0; poll(); } });
  loadToday();          // the running total under the message box (U-C3)
  S.booted = true;      // start-up is over: the first chat (or a new one) is open; the UI tests wait for this
  window.quickTake?.();                                // a chat the small window handed over while this one started
  if (S.sendEarly) sendNow(false);
})();

/* The research trail: "Searched the web" with one row per query; a row opens to the sources it found (letter tile, title,
   domain; no favicon is fetched, so no site learns what was searched). ev.sources = [{url, title}] when the engine sends them. */
function searchTrail(cur, ev, add, closeGroup) {
  let el = cur.trailEl && inCol(cur.trailEl) && cur.trailTurn === cur.turn ? cur.trailEl : null;
  if (!el) { closeGroup(); el = add(`<details class="srchd" open><summary>${ICON.search}<span class="st">Searched the web</span><span class="sn"></span>${ICON.chev}</summary><ol class="srows"></ol></details>`, "note srchtrail"); cur.trailEl = el; cur.trailN = 0; cur.trailTurn = cur.turn; }
  const ol = $(".srows", el), t = String(ev.text || "");
  const dom = u => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch (e) { return ""; } };
  if (t.startsWith("Searched the web: ")) {
    const src = (ev.sources || []).filter(x => x && x.url);
    const li = document.createElement("li"); li.className = "srow";
    const head = `<span class="q">${esc(clip(t.slice(18), 140))}</span>${src.length ? `<span class="c">${src.length}</span>` : ""}`;
    li.innerHTML = src.length ? `<details><summary>${head}${ICON.chev}</summary><ul class="slist">${src.map(x => `<li><span class="fav" aria-hidden="true">${esc((dom(x.url)[0] || "?").toUpperCase())}</span><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer"><span class="ti">${esc(clip(x.title || dom(x.url), 90))}</span><span class="dm">${esc(dom(x.url))}</span></a></li>`).join("")}</ul></details>` : `<div class="sh">${head}</div>`;
    ol.appendChild(li); cur.trailN++;
    $(".sn", el).textContent = cur.trailN === 1 ? "1 search" : cur.trailN + " searches";
  } else {
    const li = document.createElement("li"); li.className = "srow note2"; li.innerHTML = `<div class="sh"><span class="q">${esc(t)}</span></div>`; ol.appendChild(li);
  }
}

/* ---------- pull requests: the repository's pull requests, one in full with its diff, checks, runs and deployments ---------- */
const PRV = {root: "", n: null, timer: null, list: null};
function prVerdictChip(v) {
  const m = {passing: ["ok", "Checks passed"], failing: ["bad", "Checks failing"], running: ["run", "Checks running"], none: ["", "No checks"]}[v] || ["", ""];
  return `<span class="prv-chk ${esc(v)}"><span class="cidot ${m[0]}"></span>${m[1]}</span>`;
}
function prStateBadge(p) {
  const [cl, w] = p.draft && p.state === "open" ? ["draft", "Draft"] : ({open: ["open", "Open"], merged: ["merged", "Merged"], closed: ["closed", "Closed"]}[p.state] || ["", p.state]);
  return `<span class="prv-state ${esc(cl)}">${esc(w)}</span>`;
}
// Pull requests, comments: ISO dates from GitHub. (Named apart from ago(): two functions of one name meant the
// later won, and every chat in the sidebar read "NaN d ago".)
function agoIso(t) { const ms = Date.parse(t); if (!t || isNaN(ms)) return ""; const s = (Date.now() - ms) / 1000; return s < 90 ? "just now" : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 129600 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`; }
function diffHTML(patch) {
  // a GitHub patch: hunks of "@@ -a,b +c,d @@", then lines starting with space, + or -
  let o = 0, n = 0; const rows = [];
  for (const ln of String(patch || "").split("\n")) {
    const h = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)/.exec(ln);
    if (h) { o = +h[1]; n = +h[2]; rows.push(`<tr class="hk"><td></td><td></td><td>${esc(ln)}</td></tr>`); continue; }
    const c = ln[0];
    if (c === "+") rows.push(`<tr class="ad"><td></td><td>${n++}</td><td>${esc(ln.slice(1)) || " "}</td></tr>`);
    else if (c === "-") rows.push(`<tr class="dl"><td>${o++}</td><td></td><td>${esc(ln.slice(1)) || " "}</td></tr>`);
    else if (c === "\\") rows.push(`<tr class="nt"><td></td><td></td><td>${esc(ln)}</td></tr>`);
    else rows.push(`<tr><td>${o++}</td><td>${n++}</td><td>${esc(ln.slice(1)) || " "}</td></tr>`);
  }
  return `<table class="prv-diff">${rows.join("")}</table>`;
}
async function openPRView(root, n) {
  root = root || curRoot();
  if (!root) { toast("Open a project first."); return; }
  $(".scrim")?.remove();
  PRV.root = root; PRV.n = n || null;
  const sc = document.createElement("div"); sc.className = "scrim prv-scrim";
  sc.innerHTML = `<div class="prv" role="dialog" aria-label="Pull requests"><div class="prv-top"><b>Pull requests</b><span class="stat" id="prvRepo"></span><span class="sp"></span>
      <button class="btn" id="prvNew">New pull request</button><button class="iconbtn" id="prvRef" title="Refresh" aria-label="Refresh">${ICON.refresh}</button><button class="iconbtn" id="prvX" aria-label="Close">${ICON.x}</button></div>
    <div class="prv-body"><aside class="prv-list" id="prvList"><div class="pnote">Loading pull requests...</div></aside><main class="prv-main" id="prvMain"><div class="pnote">Loading...</div></main></div></div>`;
  document.body.appendChild(sc);
  sc.onclick = e => { if (e.target === sc) closePRView(); };
  $("#prvX").onclick = closePRView;
  $("#prvRef").onclick = () => prLoad(true);
  $("#prvNew").onclick = async () => {                   // a pull request for the current branch, opened on GitHub
    const title = await ask({title: "New pull request", text: `Pushes ${PRV.list?.branch || "the current branch"} and opens a pull request for it on GitHub. Title:`, value: PRV.list?.branch || "", ok: "Open"});
    if (!title) return;
    try {
      const r = await post("/api/git", {root: PRV.root, action: "pr", title: typeof title === "string" ? title : "", body: ""});
      if (r.note) { toast(r.note, 6000); if (/^https?:\/\//i.test(r.pr || "")) window.open(r.pr, "_blank", "noopener"); return; }
      toast("Pull request opened"); PRV.n = null; prLoad(true);
    } catch (e) { toast(e.message, 6000); }
  };
  await prLoad();
}
function closePRView() { clearTimeout(PRV.timer); $(".prv-scrim")?.remove(); }
async function prLoad(fresh) {
  const L = $("#prvList"); if (!L) return;
  try { PRV.list = await api("/api/git/prs?root=" + encodeURIComponent(PRV.root)); }
  catch (e) { L.innerHTML = `<div class="pnote">${esc(e.message)}</div>`; $("#prvMain").innerHTML = prEmpty(e.message); return; }
  const d = PRV.list; $("#prvRepo").textContent = d.slug;
  if (!d.prs.length) { L.innerHTML = `<div class="pnote">No pull requests yet.</div>`; $("#prvMain").innerHTML = prEmpty(""); return; }
  if (!PRV.n || !d.prs.some(p => p.number === PRV.n)) PRV.n = d.current || d.prs[0].number;
  const group = (t, rows) => rows.length ? `<div class="prv-grp">${t}</div>` + rows.map(p => `<button class="prv-item${p.number === PRV.n ? " on" : ""}" data-n="${p.number}">
      <span class="prv-it-top">${prStateBadge(p)}<span class="stat">#${p.number}</span>${p.checks ? `<span class="cidot ${({passing: "ok", failing: "bad", running: "run"})[p.checks] || ""}" title="${esc(p.checks)}"></span>` : ""}</span>
      <span class="prv-it-t">${esc(p.title)}</span><span class="stat">${esc(p.head)} · ${agoIso(p.updated)}</span></button>`).join("") : "";
  L.innerHTML = (d.connected ? "" : `<div class="pnote">Connect GitHub to see private repositories and to merge. <button class="linkbtn" id="prvConn">Connect</button></div>`)
    + group("Open", d.prs.filter(p => p.state === "open")) + group("Recently closed", d.prs.filter(p => p.state !== "open"));
  $("#prvConn")?.addEventListener("click", () => { closePRView(); openSettings("connectors"); });
  $$(".prv-item", L).forEach(b => b.onclick = () => { PRV.n = +b.dataset.n; $$(".prv-item", L).forEach(x => x.classList.toggle("on", x === b)); prDetail(); });
  await prDetail();
}
function prEmpty(msg) { return `<div class="prv-empty"><h3>Pull requests</h3><p>${esc(msg || "Pull requests meshpool or you open for this repository show here, with what they change and how their checks are doing.")}</p></div>`; }
async function prDetail() {
  clearTimeout(PRV.timer);
  const M = $("#prvMain"); if (!M) return; const n = PRV.n;
  let p; try { p = await api(`/api/git/pr?root=${encodeURIComponent(PRV.root)}&n=${n}`); } catch (e) { M.innerHTML = prEmpty(e.message); return; }
  if (PRV.n !== n || !$("#prvMain")) return;
  const fails = p.checks.filter(c => ckState(c)[0] === "bad");
  const ok = p.checks.filter(c => ckState(c)[0] === "ok").length, run = p.checks.filter(c => ckState(c)[0] === "run").length;
  const why = p.can_merge ? "" : p.state !== "open" ? "" : !p.connected ? "Connect GitHub to merge" : p.draft ? "Mark it ready for review first"
    : p.verdict === "failing" ? "Fix the failing checks first" : p.verdict === "running" ? "Wait for the checks to finish" : p.mergeable === false ? "It has merge conflicts" : "GitHub is still working out if it can merge";
  const tot = Math.max(1, p.additions + p.deletions);
  M.innerHTML = `<header class="prv-head">
      <div class="prv-title">${prStateBadge(p)}<h2>${esc(p.title)} <span class="stat">#${p.number}</span></h2></div>
      <div class="stat">${esc(p.author)} wants to merge <code>${esc(p.head)}</code> into <code>${esc(p.base)}</code> · ${p.commits} commit${p.commits === 1 ? "" : "s"} · updated ${agoIso(p.updated)}</div>
      <div class="prv-acts"><a class="btn" href="${esc(p.url)}" target="_blank" rel="noopener">Open on GitHub</a>
        ${p.preview_url ? `<button class="btn" id="prvPrev" title="${esc(p.preview_url)}">Preview</button>` : ""}
        <button class="btn" id="prvRev">Review with the agent</button>
        ${p.state === "open" && p.draft && p.connected ? `<button class="btn" id="prvReady">Ready for review</button>` : ""}
        ${p.state === "open" ? `<button class="btn primary" id="prvMerge" ${p.can_merge ? "" : `disabled title="${esc(why)}"`}>Squash and merge</button>${why ? `<span class="stat">${esc(why)}</span>` : ""}` : ""}</div>
    </header>
    <section class="prv-sum">
      <div class="prv-card"><div class="k">Changes</div><div class="v"><span class="plus">+${p.additions}</span> <span class="minus">−${p.deletions}</span></div><div class="stat">${p.changed_files} file${p.changed_files === 1 ? "" : "s"}</div>
        <div class="prv-bar"><i class="a" style="width:${100 * p.additions / tot}%"></i><i class="d" style="width:${100 * p.deletions / tot}%"></i></div></div>
      <div class="prv-card"><div class="k">CI checks</div><div class="v">${prVerdictChip(p.verdict)}</div><div class="stat">${ok} passed${fails.length ? `, ${fails.length} failing` : ""}${run ? `, ${run} running` : ""}</div></div>
      <div class="prv-card"><div class="k">Reviews</div><div class="v">${p.reviews.length ? p.reviews.map(r => `<span class="prv-rv ${esc(r.state)}">${esc(r.user)}: ${r.state === "approved" ? "approved" : r.state === "changes_requested" ? "changes requested" : "commented"}</span>`).join(" ") : `<span class="stat">None yet</span>`}</div></div>
      <div class="prv-card"><div class="k">Deployments (CD)</div><div class="v">${p.deployments.length ? p.deployments.map(d => `<span class="prv-dep"><span class="cidot ${d.state === "success" || d.state === "active" ? "ok" : d.state === "failure" || d.state === "error" ? "bad" : d.state === "in_progress" || d.state === "pending" || d.state === "queued" ? "run" : ""}"></span>${d.url ? `<a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.environment)}</a>` : esc(d.environment)}</span>`).join(" ") : `<span class="stat">None for this commit</span>`}</div></div>
    </section>
    <section class="prv-sec"><h4>Checks <span class="stat">${esc(p.sha.slice(0, 7))}</span></h4>${p.checks.length ? `<ul class="prv-ck">${p.checks.map(c => { const [cl, tx] = ckState(c); return `<li class="${cl}"><span class="cidot ${cl}"></span><span class="cn">${esc(c.name)}${c.summary ? ` <span class="stat">${esc(c.summary)}</span>` : ""}</span><span class="cs">${esc(tx)}${c.seconds != null ? ` · ${c.seconds < 90 ? c.seconds + " s" : Math.round(c.seconds / 60) + " min"}` : ""}</span>${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">Details</a>` : ""}</li>`; }).join("")}</ul>` : `<div class="stat">No checks have run on this commit.</div>`}
      ${p.runs.length ? `<h4 style="margin-top:16px">Workflow runs</h4><ul class="prv-ck">${p.runs.map(r => { const [cl, tx] = ckState(r); return `<li class="${cl}"><span class="cidot ${cl}"></span><span class="cn">${esc(r.name)} <span class="stat">${esc(r.event || "")}${r.attempt > 1 ? ` · attempt ${r.attempt}` : ""}</span></span><span class="cs">${esc(tx)}</span><a href="${esc(r.url)}" target="_blank" rel="noopener">Logs</a>${r.conclusion === "failure" && p.connected ? `<button class="linkbtn" data-rerun="${esc(r.id)}">Rerun failed jobs</button>` : ""}</li>`; }).join("")}</ul>` : ""}
      ${fails.length ? `<div class="row" style="margin-top:8px"><button class="btn" id="prvFix">Ask the agent to fix the failing checks</button></div>` : ""}</section>
    <section class="prv-sec"><h4>Conversation <span class="stat">${p.comments.length}</span></h4>
      ${p.body ? `<div class="prv-cm"><div class="stat"><b>${esc(p.author)}</b> opened it</div><div class="prv-cmb">${esc(p.body).slice(0, 4000)}</div></div>` : ""}
      ${p.comments.map(c => `<div class="prv-cm"><div class="stat"><b>${esc(c.user)}</b> · ${agoIso(c.created)}</div><div class="prv-cmb">${esc(c.body)}</div></div>`).join("")}
      ${p.connected ? `<div class="prv-cmnew"><textarea id="prvCm" rows="3" placeholder="Comment on GitHub"></textarea><button class="btn" id="prvCmGo">Comment</button></div>` : `<div class="stat">Connect GitHub to comment.</div>`}</section>
    <section class="prv-sec"><h4>Files changed <span class="stat">${p.files.length}${p.files.length < p.changed_files ? ` of ${p.changed_files}` : ""}</span><span class="sp"></span><button class="linkbtn" id="prvAll">Expand all</button></h4>
      ${p.files.map((f, i) => { const [cl, w] = CH_BADGE[f.status === "removed" ? "deleted" : f.status === "modified" ? "changed" : f.status] || CH_BADGE.changed;
        const pv = PRV_KIND(f.path) && f.status !== "removed";
        return `<details class="prv-file" data-i="${i}"><summary><span class="badge ${cl}">${w}</span><span class="cn">${esc(f.from ? f.from + " → " + f.path : f.path)}</span>${pv ? `<button class="linkbtn prv-pvb" data-pv="${i}">Preview</button>` : ""}<span class="nw"><span class="plus">+${f.added}</span> <span class="minus">−${f.removed}</span></span></summary><div class="prv-fb"></div></details>`; }).join("")}
    </section>`;
  $$(".prv-file", M).forEach(d => d.addEventListener("toggle", () => {   // a file's diff is drawn when it is opened
    const fb = $(".prv-fb", d); if (!d.open || fb.dataset.done) return; fb.dataset.done = 1;
    const f = p.files[+d.dataset.i];
    fb.innerHTML = f.patch ? diffHTML(f.patch) : `<div class="stat" style="padding:12px">${f.binary ? "A binary file: no text to show." : "Too large to show here. Open it on GitHub."}</div>`;
  }));
  if (p.files.length && p.files.length <= 4) $$(".prv-file", M).forEach(d => d.open = true);
  $$("[data-pv]", M).forEach(b => b.onclick = e => { e.preventDefault(); e.stopPropagation(); prPreview(p, +b.dataset.pv, b.closest(".prv-file")); });
  $("#prvPrev")?.addEventListener("click", () => { store("preview", p.preview_url); closePRView(); togglePanel("preview", true); });
  $("#prvRev").onclick = () => { closePRView(); sendCmd(`Review pull request #${p.number} (${p.url}): ${p.head} into ${p.base}. Read its diff (git fetch, then git diff origin/${p.base}...origin/${p.head}, or the GitHub tools) and the changed files in full. Look for correctness bugs, security problems, missing tests and anything that would break on Mac or Windows. Report findings most severe first, each with file:line, what goes wrong and the fix. Do not change any files.`); };
  $("#prvAll").onclick = () => $$(".prv-file", M).forEach(d => d.open = true);
  $("#prvMerge")?.addEventListener("click", async () => {
    if (!await ask({title: `Merge #${p.number}?`, text: `Squash and merge ${p.head} into ${p.base} on GitHub. ${p.verdict === "none" ? "No checks have run." : "Its checks passed."}`, ok: "Merge"})) return;
    try { await post("/api/git/pr", {root: PRV.root, action: "merge", pr: p.number}); toast("Pull request merged"); prLoad(true); } catch (e) { toast(e.message, 6000); }
  });
  $("#prvCmGo")?.addEventListener("click", async () => {
    const t = $("#prvCm").value.trim(); if (!t) return;
    try { await post("/api/git/pr", {root: PRV.root, action: "comment", pr: p.number, body: t}); toast("Comment posted on GitHub"); prDetail(); } catch (e) { toast(e.message, 6000); }
  });
  $("#prvReady")?.addEventListener("click", async () => { try { await post("/api/git/pr", {root: PRV.root, action: "ready", pr: p.number}); toast("Marked ready for review"); prDetail(); } catch (e) { toast(e.message, 6000); } });
  $$("[data-rerun]", M).forEach(b => b.onclick = async () => { try { await post("/api/git/pr", {root: PRV.root, action: "rerun", pr: p.number, run: b.dataset.rerun}); toast("Rerunning the failed jobs"); setTimeout(prDetail, 3000); } catch (e) { toast(e.message, 6000); } });
  $("#prvFix")?.addEventListener("click", () => {
    closePRView(); const i = $("#input");
    i.value = `The checks on pull request #${p.number} (${p.url}) are failing: ${fails.map(c => c.name + (c.url ? " (" + c.url + ")" : "")).join(", ")}. Read the logs, find the root cause, fix it, run the tests and push to ${p.head}.`;
    i.dispatchEvent(new Event("input")); i.focus();
  });
  // keep it live while anything is still running
  if (p.verdict === "running" || p.runs.some(r => r.status !== "completed")) PRV.timer = setTimeout(() => { if ($(".prv-scrim")) prDetail(); }, 20000);
}

/* File previews in a pull request: images before and after, Markdown rendered, HTML in a sandbox (no scripts). */
const PRV_KIND = path => /\.(png|jpe?g|gif|webp|svg)$/i.test(path) ? "image" : /\.(md|markdown)$/i.test(path) ? "md" : /\.html?$/i.test(path) ? "html" : "";
async function prFile(p, path, side) {
  const r = await fetch(`/api/git/pr/file?root=${encodeURIComponent(PRV.root)}&n=${p.number}&side=${side}&path=${encodeURIComponent(path)}`, {headers: {"X-Meshpool-Token": MP.token}});
  if (!r.ok) { let m = `Could not load ${side === "head" ? "the new" : "the old"} version.`; try { m = (await r.json()).error || m; } catch (e) {} throw new Error(m); }
  return r;
}
async function prPreview(p, i, det) {
  const f = p.files[i], kind = PRV_KIND(f.path), fb = $(".prv-fb", det);
  det.open = true; fb.dataset.done = 1;
  fb.innerHTML = `<div class="stat" style="padding:12px">Loading the preview...</div>`;
  try {
    if (kind === "image") {
      const sides = [["base", "Before"], ["head", "After"]].filter(([sd]) => !(sd === "base" && f.status === "added"));
      const urls = await Promise.all(sides.map(async ([sd]) => URL.createObjectURL(await (await prFile(p, sd === "base" && f.from ? f.from : f.path, sd)).blob())));
      fb.innerHTML = `<div class="prv-img">${sides.map(([, lb], k) => `<figure><figcaption>${lb}</figcaption><img src="${urls[k]}" alt="${esc(lb + " " + f.path)}"></figure>`).join("")}</div>`;
    } else {
      const text = await (await prFile(p, f.path, "head")).text();
      if (kind === "md") fb.innerHTML = `<div class="prv-md md">${md(text)}</div>`;
      else { fb.innerHTML = `<iframe class="prv-html" sandbox title="${esc(f.path)}"></iframe>`; $(".prv-html", fb).srcdoc = text; }
    }
    fb.insertAdjacentHTML("beforeend", `<div class="prv-pvbar"><button class="linkbtn" data-diff="1">Show the diff</button></div>`);
    $("[data-diff]", fb).onclick = () => { fb.innerHTML = f.patch ? diffHTML(f.patch) : `<div class="stat" style="padding:12px">No text diff.</div>`; };
  } catch (e) { fb.innerHTML = `<div class="stat" style="padding:12px">${esc(e.message)}</div>`; }
}

// A connector's brand mark, from brand/connectors.json: a one-colour drawing (simple-icons, CC0) on a tile of its colour,
// or the service's own mark, a file in brand/connectors/. Two letters stand in for an app the user added. The marks
// only identify each connector.
const loadMarks = async () => S.brandIcons ||= await fetch("/brand/connectors.json?v=2").then(r => r.ok ? r.json() : {}).then(j => j.icons || {}, () => ({}));
function connLogo(c, cls = "") {
  const ic = (S.brandIcons || {})[c.id], tile = (a, x) => `<span class="clogo ${cls}${a}" aria-hidden="true"${x}</span>`;
  if (!ic) return tile(" mono", `>${esc((c.name || "?").replace(/[^\p{L}\p{N}]/gu, "").slice(0, 2) || "?")}`);
  return tile("", ` style="background:#${esc(ic.hex)}">` + (ic.file ? `<img src="/brand/connectors/${esc(ic.file)}" alt="" style="width:${+ic.w}%;height:${+ic.w}%">`
    : `<svg viewBox="0 0 24 24" style="width:${+ic.w || 56}%;height:auto"><path fill="${contrastOn(ic.hex)}" d="${esc(ic.path)}"/></svg>`));
}
function contrastOn(hex) {
  const n = parseInt(hex, 16), r = n >> 16 & 255, g = n >> 8 & 255, bl = n & 255;
  return (0.299 * r + 0.587 * g + 0.114 * bl) > 170 ? "#111" : "#fff";
}

// Typo-tolerant search for the connector list: every word typed must match a word of the name, description, group or
// search words, exactly, as a prefix, or within one typo (two from five letters); the name counts most. 0 = no match.
function fuzzyScore(q, name, text) {
  const words = text.split(/[^a-z0-9]+/).filter(Boolean), nameWords = name.split(/[^a-z0-9]+/).filter(Boolean);
  let total = 0;
  for (const t of q.split(/\s+/).filter(Boolean)) {
    let best = 0;
    for (const w of words) {
      const s = w === t ? 3 : w.startsWith(t) ? 2.5 : (t.length >= 4 && editWithin(t, w.slice(0, t.length + 1), t.length >= 5 ? 2 : 1)) ? 1.5 : 0;
      if (s > best) best = s;
    }
    if (!best) return 0;
    if (nameWords.some(w => w === t || w.startsWith(t))) best += 3;
    total += best;
  }
  return total;
}
function editWithin(a, b, k) {
  if (Math.abs(a.length - b.length) > k + 1) return false;
  let prev = Array.from({length: b.length + 1}, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i]; let rowMin = i;
    for (let j = 1; j <= b.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      rowMin = Math.min(rowMin, cur[j]);
    }
    if (rowMin > k) return false;
    prev = cur;
  }
  return Math.min(prev[b.length], prev[Math.max(0, b.length - 1)] ?? 99) <= k;
}
