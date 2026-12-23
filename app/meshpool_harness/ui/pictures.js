/* Pictures meshpool made in a chat (make_image, G1): each is shown large in the reply, with Download, Edit and Try again
   of its own. The turn's "files" event says which files are such pictures and what they were asked for: `image`
   (agent/make_image.py). preview.js draws them (pvBigImages); this file has their buttons and their words. */
Object.assign(TOOL_RUN, {make_image: T("pic.making")});
Object.assign(TOOL_DONE, {make_image: T("pic.made")});
Object.assign(TOOL_BASE, {make_image: T("pic.make")});
Object.assign(TOOL_LABEL, {make_image: T("pic.made")});

// The three buttons under a made picture. Their names say which picture: several can be on the screen.
function picActs(p) {
  const nm = ltr(p.split("/").pop());
  const b = (what, icon, text, name) => `<button type="button" data-pic="${what}" data-p="${esc(p)}" aria-label="${esc(name)}">${icon}<span>${esc(text)}</span></button>`;
  return `<span class="picacts">${b("download", ICON.dl, T("file.download"), T("file.download_named", {name: nm}))}${b("edit", ICON.pencil, T("pic.edit"), T("pic.edit_named", {name: nm}))}${b("again", ICON.refresh, T("chat.try_again"), T("pic.again_named", {name: nm}))}</span>`;
}
// A made picture the reply's own text shows (![fox](fox.png), or its bare path) gets its buttons right there.
function picInReply(im, p) {
  const el = im.closest(".rimgb") || im; if (el.hidden || el.closest(".picbox")) return;
  const box = document.createElement("span"); box.className = "picbox"; el.replaceWith(box); box.append(el);
  box.insertAdjacentHTML("beforeend", picActs(p));
}
const picAsk = p => (S.cur?.pics || {})[p] || {};
// Edit: the picture goes in the message box as an attachment, and the person says what to change.
async function picEdit(root, p) {
  const name = p.split("/").pop();
  if (!S.attachments.some(a => a.name === name)) {
    const r = await fetch(`/raw?t=${encodeURIComponent(MP.token)}&${pvQuery(root, p)}`); if (!r.ok) throw new Error(T("pic.gone", {name: ltr(name)}));
    const blob = await r.blob();
    await addAttachments([new File([blob], name, {type: blob.type})]);
  }
  $("#input")?.focus({preventScroll: true}); toast(T("pic.edit_hint"), 5000);
}
// Try again: the same request as a message, so the chat shows what was asked. What is in the message box stays there.
async function picAgain(p) {
  if (cfg().busy) return toast(T("pic.busy"));
  const a = picAsk(p), inp = $("#input"), draft = inp.value, atts = S.attachments;
  const how = [a.size, a.background ? T("pic.clear_background") : ""].filter(Boolean).join(", ");
  S.attachments = []; inp.value = T(a.from ? "pic.again_change" : "pic.again_ask", {name: a.from || "", prompt: a.prompt || p.split("/").pop()}) + (how ? ` (${how})` : "");
  await sendNow(false);
  if (!inp.value.trim() && draft.trim()) { inp.value = draft; inp.dispatchEvent(new Event("input")); }
  if (!S.attachments.length && atts.length) { S.attachments = atts; renderAttach(); }
}
document.addEventListener("click", async e => {
  const b = e.target.closest?.("[data-pic]"); if (!b || b.disabled) return;
  e.preventDefault(); e.stopPropagation();
  const root = b.closest(".pvbigs")?.dataset.root || curRoot(), p = b.dataset.p;
  b.disabled = true;                                     // a second click while it works is not a second picture
  try { await (b.dataset.pic === "download" ? pvDownload(root, p) : b.dataset.pic === "edit" ? picEdit(root, p) : picAgain(p)); }
  catch (err) { toast(err.message); }
  finally { b.disabled = false; }
});
// The + menu: the start of the request, for someone who does not know meshpool can do this.
function picStart() {
  const inp = $("#input"); if (!inp.value.trim()) inp.value = T("pic.start") + " ";
  inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); inp.dispatchEvent(new Event("input"));
}
