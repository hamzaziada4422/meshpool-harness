// What the suites of run_all.sh share. checks(): check(name, ok, detail) prints a PASS or FAIL line; done() prints the
// "N/M passed" line run_summary.py reads and gives the exit code. MODE, item: how a user gets around the page.
exports.checks = () => {
  const results = [];
  return {
    check: (name, ok, detail = "") => { results.push([name, !!ok]); console.log((ok ? "PASS " : "FAIL ") + name + (ok ? "" : "  -> " + String(detail).slice(0, 400))); return !!ok; },
    done: () => { const ok = results.filter(r => r[1]).length; console.log(`\n${ok}/${results.length} passed`); results.filter(r => !r[1]).forEach(r => console.log("  failed:", r[0])); return results.length && ok === results.length ? 0 : 1; },
  };
};
// Settings and choices only shown with "Show developer details" on (the harness choice) are part of the kit's tests
exports.init = p => p.addInitScript(() => { try { localStorage.setItem("mp_permsAsked", "1"); localStorage.setItem("mp_dev", "1"); } catch (e) {} });
// The Chat and Code tabs: a kind of chat ("code", "cowork") to its tab
exports.setMode = (p, kind) => p.click(kind === "code" ? "#modeCode" : "#modeChat");
// Click a row of the open menu by its text; false when there is none
exports.item = async (p, rx) => { for (const x of await p.$$("#ctx .mi")) if (rx.test((await x.textContent()).trim())) { await x.click(); return true; } return false; };
exports.items = p => p.$$eval("#ctx .mi", xs => xs.map(x => x.textContent.trim()));
// The agents of this build a chat can run in here. Hermes comes with the packaged app only; the other two always do.
exports.AGENTS = [["meshpool-code", "code"], ["meshpool-work", "cowork"], ["hermes", "cowork"]];
exports.agents = async p => {
  const listed = (await p.evaluate(() => api("/api/harnesses"))).harnesses.map(x => x.id);
  return exports.AGENTS.filter(([id]) => { if (id !== "hermes" || listed.includes(id)) return true; console.log("note: Hermes comes with the packaged app; not in this build"); return false; });
};
