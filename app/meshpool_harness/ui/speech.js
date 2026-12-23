/* Talking to meshpool and hearing it. The microphone in the message box: a click starts and ends it, or hold Ctrl+D
   (Cmd+D on a Mac). The words go into the box and are never sent by themselves; the server's half is speech_api.py. And
   "read aloud" under a reply, with the computer's own voices. composer.js and chat.js only place the two buttons. */
"use strict";

const MIC_ICON = I('<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/>');
const READ_ICON = I('<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M15.5 9a4.2 4.2 0 0 1 0 6M18 6.5a7.7 7.7 0 0 1 0 11"/>');
const MIC_MAX_MS = 600000;                   // a microphone nobody ended is closed after ten minutes, and its words are kept
const MIC = {run: null};                     // the recording the message box shows: {state: starting | listening | working, key, chat, held}

function micHTML() {
  return `<span class="micsay" id="micSay" aria-hidden="true"></span><button class="pill icon" id="micBtn" aria-pressed="false" data-tip="${T("speech.talk")}" data-kbd="${MOD}D" data-tip-pos="above" aria-label="${T("speech.talk")}">${MIC_ICON}</button>`;
}
// What the bar shows now. The bar is drawn again by renderBar whenever something in it changes, so this runs after it too.
function micPaint() {
  const b = $("#micBtn"), say = $("#micSay"), r = MIC.run, st = r?.state || ""; if (!b) return;
  if (b.dataset.st !== st) {
    b.dataset.st = st;
    b.setAttribute("aria-pressed", String(st === "listening")); b.setAttribute("aria-busy", String(st === "working"));
    b.dataset.tip = T(st === "listening" ? "speech.stop" : st === "working" ? "speech.working" : "speech.talk");
    b.innerHTML = st === "listening" ? ICON.stop : MIC_ICON;
    say.innerHTML = st === "listening" ? `<i></i><b></b><span>${T("speech.listening")}</span>` : st === "working" ? `<span>${T("speech.working")}</span>` : "";
  }
  if (st === "listening") { const s = Math.floor((Date.now() - r.t0) / 1000); $("b", say).textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }
}
const _renderBarMic = renderBar;
renderBar = function () { const r = _renderBarMic.apply(this, arguments); micPaint(); return r; };

/* ---------- from the click to the words ---------- */
async function micStart(held) {
  if (MIC.run) return;
  const r = MIC.run = {state: "starting", key: draftKey(), chat: S.cur?.id || "", pj: S.view === "project" ? S.pjId : "", held};
  const no = (why, action) => { if (MIC.run !== r) return; MIC.run = null; micPaint(); toast(T("speech." + why), 9000, action); };
  micPaint(); readStop();
  let can;                                   // asked first: nobody is asked for a microphone that would be of no use
  try { can = await api("/api/speech"); } catch (e) { return no("failed"); }
  if (MIC.run !== r) return;
  if (!can.ok) return no(can.reason === "no_ffmpeg" ? "no_ffmpeg" : "no_model", can.reason === "no_ffmpeg" ? undefined : {label: T("chat.open_settings"), fn: () => openSettings("models")});
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) return no("no_mic");
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({audio: true}); }
  catch (e) { return no(/NotAllowed|Security/.test(e?.name) ? "denied" : /NotFound|Overconstrained/.test(e?.name) ? "no_mic" : "mic_busy"); }
  const close = () => stream.getTracks().forEach(t => t.stop());
  if (MIC.run !== r) return close();         // Esc, or the key was let go, while the computer was asking
  const bits = [];
  try {
    r.rec = new MediaRecorder(stream, {audioBitsPerSecond: 48000});
    r.rec.ondataavailable = e => { if (e.data?.size) bits.push(e.data); };
    // also when the microphone is pulled out: what was said until then is written down
    r.rec.onstop = () => { close(); clearInterval(r.tick); if (!r.gone) micSend(r, new Blob(bits, {type: r.rec.mimeType || "audio/webm"})); };
    r.rec.start();
  } catch (e) { close(); return no("mic_busy"); }
  r.close = close; r.state = "listening"; r.t0 = Date.now();
  r.tick = setInterval(() => { micPaint(); if (Date.now() - r.t0 > MIC_MAX_MS) micEnd(r); }, 500);
  micPaint(); announce(T("speech.listening"), true);
  if (!can.local && !store("speech_told")) { store("speech_told", 1); toast(T("speech.where"), 9000); }     // once: where the sound goes, while it can still be thrown away
}
function micEnd(r = MIC.run) {
  if (r?.state !== "listening") return;
  r.state = "working"; r.rec.stop(); r.close(); clearInterval(r.tick); micPaint(); announce(T("speech.working"));
}
// Esc: nothing of it is sent or kept.
function micDrop() {
  const r = MIC.run; if (!r) return;
  r.gone = true; MIC.run = null; r.stop?.abort(); clearInterval(r.tick);
  if (r.rec?.state === "recording") r.rec.stop();
  r.close?.(); micPaint();
}
async function micSend(r, sound) {
  r.state = "working"; if (MIC.run === r) micPaint();
  r.stop = new AbortController();
  const late = setTimeout(() => r.stop.abort(), 90000 + (Date.now() - r.t0));
  let text = null;
  try { text = String((await api("/api/speech/transcribe", {method: "POST", body: sound, headers: {"Content-Type": sound.type || "audio/webm"}, signal: r.stop.signal})).text || "").trim(); }
  catch (e) { /* said below, with the recording still here to try again */ }
  clearTimeout(late);
  if (r.gone) return;
  if (MIC.run === r) { MIC.run = null; micPaint(); }
  if (text === null) return toast(T("speech.failed"), 20000, {label: T("chat.try_again"), fn: () => { r.t0 = Date.now(); if (!MIC.run && draftKey() === r.key) MIC.run = r; micSend(r, sound); }});
  if (!text) return toast(T("speech.nothing_heard"), 7000);
  micWrite(r, text);
}
// `text` in `was` at the cursor, with a space where words would touch.
function micJoin(was, text, from, to) {
  const pre = was.slice(0, from), post = was.slice(to);
  return (pre && !/[\s([{"'«“]$/.test(pre) ? " " : "") + text + (post && !/^[\s.,;:!?)\]}"'»”،؛؟]/.test(post) ? " " : "");
}
function micWrite(r, text) {
  const inp = $("#input");
  if (draftKey() !== r.key || S.view === "page" || !inp) {          // another chat is open: the words wait in the one they were said in
    let was = ""; try { was = sessionStorage.getItem(r.key) || ""; sessionStorage.setItem(r.key, was + micJoin(was, text, was.length, was.length)); } catch (e) { return toast(text, 20000); }
    return toast(T("speech.kept"), 12000, {label: T("speech.open"), fn: () => r.chat ? openThread(r.chat) : r.pj ? openProject(r.pj, {focus: true}) : newThread("")});
  }
  const at = document.activeElement, from = inp.selectionStart, to = inp.selectionEnd, add = micJoin(inp.value, text, from, to);
  // Enter sends next, so the cursor goes to the box; never away from another field the person is in
  if (!at || at === document.body || at === inp || at.id === "micBtn") inp.focus({preventScroll: true});
  // insertText can be taken back with Ctrl+Z
  if (document.activeElement !== inp || !document.execCommand("insertText", false, add)) { inp.setRangeText(add, from, to, "end"); inp.dispatchEvent(new Event("input", {bubbles: true})); }
  announce(text);
}
// Leaving the chat ends the listening. The recording goes on to its words by itself, and the box of the next chat is free.
const _leaveChatMic = leaveChat;
leaveChat = function () { readStop(); if (MIC.run?.state === "listening") micEnd(); else if (MIC.run?.state === "starting") micDrop(); MIC.run = null; micPaint(); return _leaveChatMic.apply(this, arguments); };

/* ---------- the button and the keys ---------- */
document.addEventListener("click", e => {
  if (e.target.closest?.("#micBtn")) { const st = MIC.run?.state; return st === "listening" ? micEnd() : st ? undefined : micStart(false); }
  if (e.target.closest?.("#sendBtn, #intrBtn")) micFirst(e);
}, true);
// Send while it listens: the words come into the box first, to be read before they go.
function micFirst(e) {
  const st = MIC.run?.state; if (!st) return;
  if (st === "starting") return micDrop();
  e.preventDefault(); e.stopImmediatePropagation(); micEnd();
}
const micKey = e => (e.key || "").toLowerCase() === "d" || (e.code === "KeyD" && !/^[a-z]$/i.test(e.key || ""));      // D by its place where D types another letter
function micLetGo() {
  const r = MIC.run; if (!r?.held) return;
  if (r.state === "starting" || (r.state === "listening" && Date.now() - r.t0 < 400)) { micDrop(); toast(T("speech.hold_on", {key: MOD + "D"}), 5000); } else micEnd(r);
}
window.addEventListener("keydown", e => {
  const over = $("#pop") || $("#ctx") || $(".scrim") || $("#srch");
  if (e.key === "Escape" && !over && !e.isComposing && (MIC.run || READ.btn)) { e.preventDefault(); e.stopImmediatePropagation(); if (MIC.run) micDrop(); else readStop(); return; }
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.target?.id === "input" && !over) return micFirst(e);
  if (!(isMac ? e.metaKey : e.ctrlKey) || e.shiftKey || e.altKey || !micKey(e)) return;
  if (over || !$("#micBtn")?.offsetParent || (!isMac && e.target?.closest?.(".xterm"))) return;      // Ctrl+D in the terminal is the terminal's
  e.preventDefault(); e.stopImmediatePropagation();
  if (!e.repeat) micStart(true);
}, true);
// Either key let go ends it: a Mac window is not told of the letter let go while Cmd is down.
window.addEventListener("keyup", e => { if (MIC.run?.held && (micKey(e) || e.key === (isMac ? "Meta" : "Control"))) micLetGo(); }, true);
window.addEventListener("blur", micLetGo);

/* ---------- read aloud ---------- */
const READ = {btn: null, us: []};
const SCRIPTS = [["ar", /[\u0600-\u06ff]/g], ["he", /[\u0590-\u05ff]/g], ["ru", /[\u0400-\u04ff]/g], ["el", /[\u0370-\u03ff]/g], ["hi", /[\u0900-\u097f]/g], ["ja", /[\u3040-\u30ff]/g], ["ko", /[\uac00-\ud7af]/g], ["zh", /[\u4e00-\u9fff]/g], ["en", /[a-z]/gi]];
function readHTML() { return `<button class="iconbtn" data-ra="read" data-tip="${T("speech.read")}" data-tip-pos="above" aria-label="${T("speech.read")}" aria-pressed="false">${READ_ICON}</button>`; }
// The language most of the letters are in ("" for a line of numbers). A few Latin words do not make an Arabic line English.
function readLang(s) { let best = "", most = 0; for (const [l, rx] of SCRIPTS) { const n = (s.match(rx) || []).length * (l === "en" ? 1 : 2); if (n > most) { most = n; best = l; } } return best; }
// What a person would read out of a reply: its lines, a table row as one line, without code, pictures and web addresses.
function readLines(text) {
  const d = new DOMParser().parseFromString(md(text), "text/html");
  d.querySelectorAll("pre, .codewrap, .mermaid-box, .mathsrc, button, svg, img, style, script").forEach(x => x.remove());
  d.querySelectorAll("th, td").forEach(x => { if (x.nextElementSibling) x.append(", "); });
  d.querySelectorAll("br, p, li, h3, tr, blockquote").forEach(x => x.localName === "br" ? x.replaceWith("\n") : x.append("\n"));
  const out = [];
  for (const line of (d.body.textContent || "").split("\n")) {
    const s = line.replace(/https?:\/\/\S+/g, "").replace(/\s+/g, " ").trim(); if (!/[\p{L}\p{N}]/u.test(s)) continue;
    // short pieces: some voices stop by themselves in a long one
    let at = ""; for (const p of s.split(/(?<=[.!?؟;؛،,])\s+/)) { if (at && (at + p).length > 220) { out.push(at); at = p; } else at += (at ? " " : "") + p; }
    if (at) out.push(at);
  }
  return out;
}
// The computer's own voices only: a voice from a web service would send the reply there. The list can come late.
function readVoices(syn) {
  const here = () => syn.getVoices().filter(v => v.localService !== false);
  return here().length ? Promise.resolve(here()) : new Promise(ok => { const t = setTimeout(done, 1500); function done() { clearTimeout(t); syn.removeEventListener?.("voiceschanged", done); ok(here()); } syn.addEventListener?.("voiceschanged", done); });
}
function readVoice(voices, lang) {
  const tag = v => String(v.lang || "").replace("_", "-").toLowerCase(), mine = voices.filter(v => tag(v).split("-")[0] === lang);
  return mine.find(v => v.default) || mine.find(v => tag(v) === (navigator.language || "").toLowerCase()) || mine.find(v => tag(v) === "en-us") || mine[0];
}
function readPaint(b, on) { b.setAttribute("aria-pressed", String(on)); b.classList.toggle("on", on); b.dataset.tip = T(on ? "speech.read_stop" : "speech.read"); b.innerHTML = on ? ICON.stop : READ_ICON; }
function readStop() {
  if (!READ.btn) return;
  readPaint(READ.btn, false); READ.btn = null; READ.us = [];
  try { window.speechSynthesis?.cancel(); } catch (e) { /* nothing is being said */ }
}
async function readAloud(b, text) {
  const again = READ.btn === b; readStop(); if (again) return;
  const syn = window.speechSynthesis, lines = readLines(text || ""), no = why => { if (READ.btn === b) readStop(); toast(T("speech." + why), 8000); };
  if (!lines.length) return no("only_code");
  if (!syn || !window.SpeechSynthesisUtterance) return no("no_voice");
  READ.btn = b; readPaint(b, true);
  const voices = await readVoices(syn); if (READ.btn !== b) return;
  const lang = readLang(lines.join(" ")) || MP_LANG, main = readVoice(voices, lang);
  if (!main) return no("no_voice");
  const us = READ.us = lines.map(s => {             // kept: a browser forgets one that nothing holds, and never says it ended
    const u = new SpeechSynthesisUtterance(s), v = readVoice(voices, readLang(s) || lang) || main;
    // the Mac's list starts with its joke voices and marks none as the usual one: by language it picks the right one itself
    u.lang = v.lang; if (!isMac || v.default) u.voice = v;
    u.onerror = e => { if (READ.us === us && !/cancel|interrupt/.test(e.error || "")) no("no_voice"); };
    return u;
  });
  us[us.length - 1].onend = () => { if (READ.us === us) readStop(); };
  us.forEach(u => syn.speak(u));
}
window.addEventListener("pagehide", () => { micDrop(); readStop(); });
