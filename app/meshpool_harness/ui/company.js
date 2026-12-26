/* Settings > Company: the company look decks are built in. Add a few existing decks and Meshpool learns the
   colours, fonts, logo, name and slide master (engines/forge/brand.py); every field can be changed here.
   Kept in its own file and hooked into the settings dialog from outside app.js (SECTIONS and renderSection). */
(() => {
  if (typeof SECTIONS === "undefined" || typeof renderSection !== "function") return;
  const at = SECTIONS.findIndex(s => s[0] === "personal");
  SECTIONS.splice(at < 0 ? 1 : at + 1, 0, ["company", "Company and brand"]);

  const css = document.createElement("style");
  css.textContent = `
.co-top{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:0 0 16px}
.co-top select{min-width:220px;border:1px solid var(--line-3);border-radius:var(--r-s);padding:8px 12px;background:var(--surface);color:var(--ink)}
.co-drop{border:1px dashed var(--line-3);border-radius:var(--r-m);padding:16px;text-align:center;color:var(--ink-2);font-size:var(--fs-s);cursor:pointer;margin:0 0 20px}
.co-drop:hover,.co-drop.over{background:var(--hover)}
.co-drop b{color:var(--ink);font-weight:500}
.co-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px;margin:0 0 16px}
.co-sw{display:flex;gap:8px;align-items:center;border:1px solid var(--line);border-radius:var(--r-s);padding:8px 12px}
.co-sw input[type=color]{width:34px;height:34px;border:1px solid var(--line-3);border-radius:var(--r-s);padding:0;background:none;flex:none;cursor:pointer}
.co-sw span{display:flex;flex-direction:column;min-width:0;font-size:var(--fs-s);font-weight:500}
.co-sw small{font-weight:400;color:var(--ink-3);font-size:var(--fs-xs);line-height:1.3}
.co-sw code{font-family:var(--mono);font-size:var(--fs-xs);color:var(--ink-2)}
.co-h{font-size:var(--fs-m);font-weight:600;margin:20px 0 8px}
.co-logo{display:flex;gap:12px;align-items:center;margin:0 0 16px}
.co-logo .im{width:180px;height:56px;border:1px solid var(--line);border-radius:var(--r-s);display:grid;place-items:center;background:#fff;color:#6B6B6B;font-size:var(--fs-xs)}
.co-logo img{max-width:170px;max-height:48px}
.co-row{display:flex;gap:12px;flex-wrap:wrap}.co-row .field{flex:1 1 220px}
.co-opts{display:flex;flex-direction:column;gap:8px;margin:0 0 16px;font-size:var(--fs-s)}
.co-opts label{display:flex;gap:8px;align-items:flex-start}.co-opts small{display:block;color:var(--ink-3);font-size:var(--fs-xs)}
.co-prev{width:100%;max-width:560px;aspect-ratio:16/9;border:1px solid var(--line-3);border-radius:var(--r-s);background:#fff;position:relative;overflow:hidden;color:#111;margin:0 0 16px}
.co-prev .co-t{position:absolute;left:4.5%;top:6%;right:4.5%;font-weight:700;font-size:15px;line-height:1.2}
.co-prev .co-r{position:absolute;left:4.5%;right:4.5%;top:19%;height:1px}
.co-prev .co-bars{position:absolute;left:4.5%;top:25%;width:52%;height:58%;display:flex;align-items:flex-end;gap:6%;border-bottom:1px solid #999}
.co-prev .co-bars i{flex:1;display:flex;flex-direction:column;justify-content:flex-end}
.co-prev .co-side{position:absolute;left:61%;right:4.5%;top:25%;height:58%;padding:3%;font-size:9px;line-height:1.35}
.co-prev .co-side b{display:block;font-size:10px;margin-bottom:4px}
.co-prev .co-hl{margin-top:8px;padding:4px 4px;font-weight:700}
.co-prev .co-call{margin-top:4px;padding:4px 8px;color:#fff;font-weight:600}
.co-prev .co-ft{position:absolute;left:4.5%;right:4.5%;bottom:4%;display:flex;justify-content:space-between;align-items:center;font-size:7px;border-top:1px solid #999;padding-top:4px}
.co-prev .co-ft img{max-height:12px;max-width:70px}
.co-styles{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:8px;margin:0 0 8px}
.co-style{display:flex;flex-direction:column;gap:8px;text-align:left;border:1px solid var(--line);border-radius:var(--r-s);padding:8px 12px;background:var(--surface);color:var(--ink);cursor:pointer;font:inherit}
.co-style:hover{background:var(--hover)}
.co-style[aria-pressed=true]{border-color:var(--ink);box-shadow:0 0 0 1px var(--ink)}
.co-style .sw{display:flex;width:auto;height:18px;border-radius:3px;overflow:hidden;border:1px solid var(--line)}
.co-style .sw i{flex:1}.co-style .sw::after{content:none}
.co-style b{font-size:var(--fs-s);font-weight:500}
.co-style small{color:var(--ink-3);font-size:var(--fs-xs);line-height:1.3}
.co-state{display:flex;gap:8px;align-items:flex-start;border:1px solid var(--line);border-radius:var(--r-s);padding:8px 12px;margin:0 0 16px;font-size:var(--fs-s);color:var(--ink-2)}
.co-state b{color:var(--ink);font-weight:500}.co-state svg{width:16px;height:16px;flex:none;margin-top:2px;color:var(--add)}.co-state.off{display:block}
.co-note{font-size:var(--fs-s);color:var(--ink-2);margin:0 0 4px}
.co-note.bad{color:var(--del)}
#coLearnRes:empty,#coStyleRes:empty,#coBarRes:empty{display:none}
.co-note+.co-row{margin-top:12px}
`;
  document.head.appendChild(css);

  const CO = {data: null, sel: null};
  const hex = v => "#" + (String(v || "").replace(/[^0-9a-fA-F]/g, "").slice(0, 6).toUpperCase() || "000000");   // only hex digits: a learned palette is data from a document
  const fontsList = ["Arial", "Georgia", "Calibri", "Cambria", "Aptos", "Helvetica", "Segoe UI", "Times New Roman", "Garamond", "Verdana", "Century Gothic", "Franklin Gothic Book", "Gill Sans MT"];

  async function uploadAll(files) {
    const paths = [];
    for (const f of files) {
      const r = await api(`/api/upload?name=${encodeURIComponent(f.name)}`, {method: "POST", body: f, headers: {"Content-Type": "application/octet-stream"}});
      paths.push(r.path);
    }
    return paths;
  }

  function current() { return (CO.data?.profiles || []).find(p => p.id === CO.sel) || null; }

  function readForm(b) {
    const p = current(); if (!p) return null;
    const colors = {...p.colors};
    $$("[data-role]", b).forEach(i => colors[i.dataset.role] = i.value.replace("#", "").toUpperCase());
    return {id: p.id, name: $("#coName", b).value.trim(), footer: $("#coFoot", b).value.trim(), colors,
            fonts: {major: $("#coMajor", b).value.trim() || "Georgia", minor: $("#coMinor", b).value.trim() || "Arial"},
            template_mode: ($("[name=coMode]:checked", b) || {}).value || "forge"};
  }

  function preview(b) {
    const f = readForm(b); const p = current(); if (!f) return;
    const c = k => hex(f.colors[k]);
    const pv = $("#coPrev", b);
    const vals = [42, 52, 64, 80, 100], top = [8, 16, 26, 34, 38];
    pv.style.fontFamily = `"${f.fonts.minor}", Arial, sans-serif`;
    pv.innerHTML = `<div class="co-t" style="font-family:'${esc(f.fonts.major)}',Georgia,serif;color:${c("dk1")}">Revenue grew 18% a year as the new segment scaled</div>
      <div class="co-r" style="background:${c("dk1")}"></div>
      <div class="co-bars">${vals.map((v, i) => `<i style="height:${v}%"><em style="display:block;height:${top[i]}%;background:${c("accent4")}"></em><em style="display:block;flex:1;background:${c("accent1")}"></em></i>`).join("")}</div>
      <div class="co-side" style="background:${c("lt2")};color:${c("dk1")}"><b>The new segment is now 38% of revenue</b>Core grew <strong style="color:${c("accent1")}">7%</strong> a year, in line with the market.
        <div class="co-hl" style="background:${c("accent2")};color:${c("dk1")}">B: bolt-on acquisition · 19%</div>
        <div class="co-call" style="background:${c("dk2")}">So what: recommend option B</div></div>
      <div class="co-ft" style="color:${c("accent6")}"><span>Source: illustrative figures</span><span>${p?.logo_data ? `<img src="${esc(p.logo_data)}" alt="">` : esc(f.footer || f.name || "Your company")}</span></div>`;
  }

  // What new decks look like right now, in one line at the top of the page.
  function status(D) {
    const a = D.profiles.find(x => x.id === D.active);
    if (!D.profiles.length) return "";
    if (!a) return `<p class="co-state off" id="coState"><b>Not in use.</b> New decks use the meshpool look. Tick "Use for new decks" to use yours.</p>`;
    const from = (a.sources || []).map(s => esc(s.file)).join(", ");
    return `<p class="co-state" id="coState">${ICON.check}<span><b>In use for new decks: ${esc(a.name || "Unnamed company")}.</b> ${a.template_mode === "master" && a.has_master ? `Decks are built on your template${from ? ` (${from})` : ""}.` : `Decks use your colours, fonts and logo, with meshpool's layouts.`}</span></p>`;
  }

  function draw(b, close) {
    const D = CO.data, ps = D.profiles;
    if (!CO.sel || !ps.some(p => p.id === CO.sel)) CO.sel = D.active || ps[0]?.id || null;
    const p = current();
    const roles = D.roles;
    b.innerHTML = `${close}<h3>Company and brand</h3>
      <p class="lead">Add your PowerPoint template, or a few of your decks. New decks are then built on it: your cover, layouts, fonts, colours, logo and footer. The words are still written fresh each time.</p>
      ${status(D)}
      ${ps.length ? `<div class="co-top"><select id="coSel" aria-label="Company">${ps.map(x => `<option value="${esc(x.id)}" ${x.id === CO.sel ? "selected" : ""}>${esc(x.name || "Unnamed company")}${x.id === D.active ? " (used for new decks)" : ""}</option>`).join("")}</select>
        <label class="switchrow" style="margin:0"><input type="checkbox" id="coActive" ${p && p.id === D.active ? "checked" : ""}> Use for new decks</label>
        <span style="flex:1"></span><button class="btn danger" id="coDel">Delete</button></div>` : ""}
      <div class="co-drop" id="coDrop" role="button" tabindex="0"><b>${ps.length ? "Add another template" : "Add your template or decks"}</b><br>Drop 1 to 5 PowerPoint files here (.pptx or .potx), or click to choose them. You can add your house rules too (.docx, .md or .txt).<input type="file" id="coFiles" accept=".pptx,.potx,.pptm,.docx,.md,.txt" multiple hidden></div>
      <div class="res" id="coLearnRes"></div>
      <p class="co-note">Do you also have a set of ready slides? Add them in <button class="linkbtn" id="coToLib">Slide library</button>, and decks use them where they fit.</p>
      ${p ? `
      <div class="co-h">Name and footer</div>
      ${(p.sources || []).length && !(p.id === D.active && p.template_mode === "master") ? `<p class="co-note">Learned from ${p.sources.map(s => `${esc(s.file)} (${s.slides} slides)`).join(", ")}.</p>` : ""}
      ${(p.notes || []).filter(n => !/^meshpool will build decks on your template exactly/.test(n)).map(n => `<p class="co-note">${esc(n)}</p>`).join("")}
      <div class="co-row"><label class="field"><span>Company name</span><input id="coName" value="${esc(p.name || "")}" placeholder="Acme Capital"><small>On the cover and, without a logo, in the footer.</small></label>
        <label class="field"><span>Footer line</span><input id="coFoot" value="${esc(p.footer || "")}" placeholder="Strictly confidential"><small>Used in the footer when it is short (30 characters or fewer).</small></label></div>
      <div class="co-h">Logo</div>
      <div class="co-logo"><div class="im">${p.logo_data ? `<img src="${esc(p.logo_data)}" alt="Logo">` : "No logo"}</div>
        <button class="btn" id="coLogoBtn">${p.logo_data ? "Replace" : "Upload"}</button>${p.logo_data ? `<button class="btn" id="coLogoDel">Remove</button>` : ""}<input type="file" id="coLogo" accept=".png,.jpg,.jpeg,.gif" hidden></div>
      <div class="co-h">Colours</div>
      <div class="co-grid">${roles.map(r => `<label class="co-sw"><input type="color" data-role="${esc(r.key)}" value="${hex(p.colors[r.key])}"><span>${esc(r.label)} <code data-hex="${esc(r.key)}">${hex(p.colors[r.key])}</code><small>${esc(r.use)}</small></span></label>`).join("")}</div>
      <div id="coProb">${(p.problems || []).map(x => `<p class="co-note bad">${esc(x)}</p>`).join("")}</div>
      <div class="co-h">Fonts</div>
      <div class="co-row"><label class="field"><span>Headings</span><input id="coMajor" list="coFonts" value="${esc(p.fonts?.major || "")}"></label>
        <label class="field"><span>Body text</span><input id="coMinor" list="coFonts" value="${esc(p.fonts?.minor || "")}"></label>
        <datalist id="coFonts">${fontsList.map(f => `<option value="${f}">`).join("")}</datalist></div>
      <div class="co-h">Layout</div>
      <div class="co-opts">
        <label><input type="radio" name="coMode" value="master" ${p.template_mode === "master" ? "checked" : ""} ${p.has_master ? "" : "disabled"}><span>Your slide master<small>${p.has_master ? (p.follow_exactly ? "meshpool builds decks on your template exactly: your layouts, fonts, colours, footer and page numbers." : "Your master's background and artwork, with meshpool's page layouts on top.") : esc("Not available: " + (p.master_note || "learn from a deck to use its master."))}</small></span></label>
        <label><input type="radio" name="coMode" value="forge" ${p.template_mode !== "master" ? "checked" : ""}><span>meshpool layout in your colours<small>A clean white master with your colours, fonts and logo.</small></span></label></div>
      <div class="co-h">Preview</div>
      <div class="co-prev" id="coPrev" aria-label="Preview of a slide in this look"></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn primary" id="coSave">Save</button><button class="btn" id="coSample">Build a sample deck</button></div>
      <div class="res" id="coRes"></div>` : `<p class="co-note">Or <button class="linkbtn" id="coBlank">set the colours by hand</button>.</p>`}
      <div class="co-h">Ready-made looks</div>
      <p class="co-note">No template? Pick a ready-made look for new decks. It is used when no template above is in use.</p>
      <div class="co-styles" id="coStyles">${[{name: "", label: "meshpool default", description: "Navy and blue on white, Segoe UI.", palette: {dk2: "0A2540", accent1: "1E5BD8", accent2: "D6E3F8", accent3: "29B6E8", accent4: "1A73B8"}}, ...(D.styles || [])].map(s => `<button type="button" class="co-style" data-style="${esc(s.name)}" aria-pressed="${(D.style || "") === s.name}"><span class="sw">${["dk2", "accent1", "accent2", "accent3", "accent4"].map(k => `<i style="background:${hex(s.palette[k])}"></i>`).join("")}</span><b>${esc(s.label)}</b><small>${esc(s.description)}</small></button>`).join("")}</div>
      <div class="res" id="coStyleRes"></div>
      <div class="co-h">Quality bar</div>
      <p class="co-note">Every slide of a deck is held against a bar. ${CO.bar?.source === "user" ? "Your own reference decks set it." : "Until you add reference decks, the bar is meshpool's built-in one."} Add decks you consider the standard (.pptx or .pdf); they stay on this computer, and only small page pictures go to your model when a deck is checked, if it can read images.</p>
      ${(CO.bar?.refs || []).map(r => `<div class="co-top"><span><b>${esc(r.name)}</b> <small>${r.pages} pages, added ${esc(r.added || "")}</small></span><span style="flex:1"></span><button class="btn" data-bar-del="${esc(r.id)}">Remove</button></div>`).join("")}
      <div class="co-drop" id="coBarDrop" role="button" tabindex="0"><b>Add a reference deck</b><br>Drop PowerPoint or PDF files here, or click to choose them.<input type="file" id="coBarFiles" accept=".pptx,.pdf" multiple hidden></div>
      <div class="res" id="coBarRes"></div>`;
    wire(b, close);
    if (p) preview(b);
  }

  function wire(b, close) {
    const redraw = () => draw(b, close);
    $$("[data-style]", b).forEach(btn => btn.onclick = async () => {
      try { CO.data = await post("/api/company/style", {name: btn.dataset.style || null}); redraw();
            toast(btn.dataset.style ? `${btn.querySelector("b").textContent} style saved` : "Style cleared"); }
      catch (e) { RES("coStyleRes").className = "res bad"; RES("coStyleRes").innerHTML = errHtml(e); }
    });
    const drop = $("#coDrop", b), inp = $("#coFiles", b);
    const learn = async files => {
      const all = [...files], decks = all.filter(f => /\.(pptx|potx|pptm)$/i.test(f.name)).slice(0, 5);
      files = decks.concat(all.filter(f => /\.(docx|md|txt)$/i.test(f.name)).slice(0, 2));
      if (!decks.length) { RES("coLearnRes").className = "res bad"; RES("coLearnRes").textContent = "Choose PowerPoint files (.pptx or .potx)."; return; }
      RES("coLearnRes").className = "res"; RES("coLearnRes").textContent = `Reading ${decks.length} deck${decks.length > 1 ? "s" : ""}${files.length > decks.length ? " and your rules" : ""}…`;
      try {
        const paths = await uploadAll(files);
        const r = await post("/api/company/learn", {paths});
        CO.data = r; CO.sel = r.learned; redraw();
        RES("coLearnRes").className = "res ok"; RES("coLearnRes").textContent = "Added. New decks use it from now on. If something below is not right, change it and save.";
      } catch (e) { RES("coLearnRes").className = "res bad"; RES("coLearnRes").innerHTML = errHtml(e); }
    };
    const bdrop = $("#coBarDrop", b), binp = $("#coBarFiles", b);
    const addBar = async files => {
      files = [...files].filter(f => /\.(pptx|pdf)$/i.test(f.name)).slice(0, 5);
      if (!files.length) { RES("coBarRes").className = "res bad"; RES("coBarRes").textContent = "Choose PowerPoint or PDF files."; return; }
      RES("coBarRes").className = "res"; RES("coBarRes").textContent = `Reading ${files.length} deck${files.length > 1 ? "s" : ""}…`;
      try {
        const paths = await uploadAll(files);
        CO.bar = await post("/api/deckbar/add", {paths}); redraw();
        RES("coBarRes").className = "res ok"; RES("coBarRes").textContent = "Added. New and reworked decks are held against it.";
      } catch (e) { RES("coBarRes").className = "res bad"; RES("coBarRes").innerHTML = errHtml(e); }
    };
    bdrop.onclick = () => binp.click();
    bdrop.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); binp.click(); } };
    binp.onchange = () => addBar(binp.files);
    bdrop.ondragover = e => { e.preventDefault(); bdrop.classList.add("over"); };
    bdrop.ondragleave = () => bdrop.classList.remove("over");
    bdrop.ondrop = e => { e.preventDefault(); bdrop.classList.remove("over"); addBar(e.dataTransfer.files); };
    $$("[data-bar-del]", b).forEach(btn => btn.onclick = async () => {
      if (!await ask({title: "Remove this reference deck?", text: "Its pages are deleted from this computer.", ok: "Remove", danger: true})) return;
      try { CO.bar = await post("/api/deckbar/remove", {id: btn.dataset.barDel}); redraw(); } catch (e) { toast(e.message); }
    });
    $("#coToLib", b).onclick = () => renderSection("library");
    drop.onclick = () => inp.click();
    drop.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); inp.click(); } };
    inp.onchange = () => learn(inp.files);
    drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
    drop.ondragleave = () => drop.classList.remove("over");
    drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); learn(e.dataTransfer.files); };
    $("#coBlank", b)?.addEventListener("click", async () => {
      try { const r = await post("/api/company/save", {profile: {name: ""}}); CO.data = r; CO.sel = r.saved; redraw(); }
      catch (e) { toast(e.message); }
    });
    const p = current(); if (!p) return;
    $("#coSel", b).onchange = e => { CO.sel = e.target.value; redraw(); };
    $("#coActive", b).onchange = async e => {
      try { CO.data = await post("/api/company/activate", {id: e.target.checked ? p.id : null}); redraw(); toast(e.target.checked ? "New decks use this look" : "New decks use the meshpool look"); }
      catch (err) { toast(err.message); }
    };
    $("#coDel", b).onclick = async () => {
      if (!await ask({title: `Delete ${p.name || "this company"}?`, text: "Its learned colours, logo and master are removed.", ok: "Delete", danger: true})) return;
      try { CO.data = await post("/api/company/delete", {id: p.id}); CO.sel = null; redraw(); } catch (e) { toast(e.message); }
    };
    $$("[data-role]", b).forEach(i => i.oninput = () => { $(`[data-hex="${i.dataset.role}"]`, b).textContent = i.value.toUpperCase(); preview(b); });
    ["#coName", "#coFoot", "#coMajor", "#coMinor"].forEach(s => $(s, b).oninput = () => preview(b));
    $$("[name=coMode]", b).forEach(r => r.onchange = () => preview(b));
    const save = async () => {
      const r = await post("/api/company/save", {profile: readForm(b)});
      CO.data = r; return r;
    };
    $("#coSave", b).onclick = async () => {
      try { await save(); redraw(); const q = current()?.problems || []; RES("coRes").className = "res " + (q.length ? "bad" : "ok"); RES("coRes").textContent = q.length ? "Saved, but some colours are hard to read; see above." : "Saved. New decks use this look" + (CO.data.active === CO.sel ? "." : " when it is set to be used for new decks."); }
      catch (e) { RES("coRes").className = "res bad"; RES("coRes").innerHTML = errHtml(e); }
    };
    $("#coSample", b).onclick = async () => {
      RES("coRes").className = "res"; RES("coRes").textContent = "Saving and building a three-slide sample…";
      try {
        await save();
        const r = await post("/api/company/sample", {id: CO.sel});
        redraw();
        RES("coRes").className = "res ok";
        RES("coRes").innerHTML = `Sample ready: <a href="${esc(r.url)}" download="${esc(r.file)}">${esc(r.file)}</a> · <button class="linkbtn" id="coOpen">View it</button>`;
        $("#coOpen")?.addEventListener("click", () => post("/api/company/sample-path", {id: CO.sel}).then(r => openPreview(r.root, r.path)).catch(e => toast(e.message)));
      } catch (e) { RES("coRes").className = "res bad"; RES("coRes").innerHTML = errHtml(e); }
    };
    $("#coLogoBtn", b).onclick = () => $("#coLogo", b).click();
    $("#coLogo", b).onchange = async () => {
      const f = $("#coLogo", b).files[0]; if (!f) return;
      try {
        await save();
        CO.data = await api(`/api/company/logo?id=${encodeURIComponent(p.id)}&name=${encodeURIComponent(f.name)}`, {method: "POST", body: f, headers: {"Content-Type": "application/octet-stream"}});
        redraw();
      } catch (e) { toast(e.message, 5000); }
    };
    $("#coLogoDel", b)?.addEventListener("click", async () => {
      try { const r = await post("/api/company/save", {profile: {...readForm(b), remove_logo: true}}); CO.data = r; redraw(); } catch (e) { toast(e.message); }
    });
  }

  const base = renderSection;
  // eslint-disable-next-line no-global-assign
  renderSection = async function (sec) {
    if (sec !== "company") return base(sec);
    if (typeof markSettings === "function") markSettings(sec);
    const b = settingsPage();
    const close = `<button class="iconbtn mclose" aria-label="Close settings">${ICON.x}</button>`;
    try { CO.data = await api("/api/company"); CO.bar = await api("/api/deckbar").catch(() => null); }
    catch (e) { b.innerHTML = `${close}<h3>Company and brand</h3><div class="res bad">${errHtml(e)}</div>`; }
    if (CO.data) draw(b, close);
    b.scrollTop = 0;
    if (!b.dataset.coClose) { b.dataset.coClose = "1"; b.addEventListener("click", e => { if (e.target.closest(".mclose")) closeSettings(); }); }
  };
})();

// Settings pages load their data, then draw. A page left before it finished (Settings closed, or another page
// opened) still drew afterwards: into a closed window, where wiring its buttons threw "Cannot set properties of null"
// (seen by testkit/ux_v3_flows.js), or over the newer page while the newer page's tab was selected. The outermost
// renderSection (this file loads last) drops errors from such a stale page, and when a stale page finishes after the
// newer one it draws the newer one again. Errors from the current page still show.
// A page drawn again (Save on Custom tools, a library tool set up, the developer switch, a sign-in that finished) keeps
// the reader's place: every page scrolled itself to the top when drawn, so a Save at the end of a long page jumped to
// its start. Another page still opens at its top.
(() => {
  const inner = renderSection;
  let gen = 0, latest = null, latestDone = false;
  // The place is put back once the page is tall enough for it: parts of a page fill in after it is drawn, and WebKit (the
  // Mac app) keeps a place cut short on a page that was not tall enough yet. Stops at the reader's own scroll, or after 3 s.
  const keepPlace = (b, y) => {
    b.scrollTop = y; if (b.scrollTop >= y - 1) return;
    const ev = ["wheel", "touchstart", "keydown", "pointerdown"];
    const stop = () => { mo.disconnect(); clearTimeout(t); ev.forEach(k => b.removeEventListener(k, stop)); };
    const mo = new MutationObserver(() => { b.scrollTop = y; if (b.scrollTop >= y - 1) stop(); });
    const t = setTimeout(stop, 3000);
    mo.observe(b, {childList: true, subtree: true}); ev.forEach(k => b.addEventListener(k, stop, {passive: true}));
  };
  // 0.0.39: each render draws into a page of its own (settingsPage()). Clicking Plan and billing, then Usage, showed
  // Plan and billing under the Usage tab, with the usage card inserted into it: the slower page drew while the newer
  // one was still loading, which the redraw below could not see. Now a page that is no longer the latest removes
  // itself when it draws, and the page on screen stays, dimmed, until the newer one has drawn. When another page
  // was opened and its data is slow (Plan and billing asks meshpool.ai), the old page goes after 150 ms and the grey
  // bars Search shows while it looks take its place: the Models list under the Plan and billing tab read as the wrong
  // page, and a bare "Loading" line for 2 to 5 s read as a page that had stopped.
  const waiting = (body, on) => {
    body.classList.toggle("waiting", on); $(".setwait", body)?.remove();
    if (on) body.insertAdjacentHTML("afterbegin", `<div class="setwait" role="status" aria-label="${esc(T("settings.loading"))}">${[28, 72, 56, 90, 90, 64].map(w => `<span class="sk-bar" style="width:${w}%"></span>`).join("")}</div>`);
  };
  const newPage = (body, place, same) => {
    waiting(body, false);
    const loose = [...body.childNodes].filter(n => !(n.classList && n.classList.contains("mpage")));
    if (loose.length) { const old = document.createElement("div"); old.className = "mpage"; old.append(...loose); body.prepend(old); }
    $$(".mpage", body).forEach(x => x.classList.add("stale"));
    const pg = document.createElement("div"); pg.className = "mpage";
    // First, before the page that goes: both have the same ids until then, and a list looked up by its id was drawn into the
    // old one. Refresh on Models left an empty list that way.
    body.prepend(pg); body.classList.add("loading");
    window.SET_PAGE = pg;
    if (!same) setTimeout(() => { if (pg === window.SET_PAGE && pg.isConnected && !pg.childNodes.length && body.classList.contains("loading")) waiting(body, true); }, 150);
    new MutationObserver((_, o) => {
      o.disconnect();
      if (pg !== window.SET_PAGE) { pg.remove(); return; }              // a page left before it finished
      $$(".mpage", body).forEach(x => { if (x !== pg) x.remove(); });
      body.classList.remove("loading"); waiting(body, false);
      if (place) keepPlace(body, place); else body.scrollTop = 0;
    }).observe(pg, {childList: true});
  };
  // eslint-disable-next-line no-global-assign
  renderSection = function (sec) {
    const my = ++gen, body = $("#mbody");
    latest = sec; latestDone = false;
    const place = body && body.dataset.sec === sec ? body.scrollTop : 0;
    const same = !!body && body.dataset.sec === sec;
    if (body) { body.dataset.sec = sec; newPage(body, place, same); }
    const open = () => !!body && body.isConnected && $("#mbody") === body;   // the same Settings window is still up
    const finish = () => {
      if (my === gen) {
        latestDone = true;
        if (open() && !window.SET_PAGE?.childNodes.length) {          // drew nothing (an error, or another page
          $$(".mpage.stale", body).forEach(x => x.classList.remove("stale"));   // opened): the last page comes back
          body.classList.remove("loading"); waiting(body, false);
        }
        if (place && open()) keepPlace(body, place);
      }
    };
    let run;
    try { run = Promise.resolve(inner(sec)); } catch (e) { run = Promise.reject(e); }
    return run.then(r => { finish(); return r; }, e => { const stale = my !== gen || !open(); finish(); if (!stale) throw e; });
  };
})();
