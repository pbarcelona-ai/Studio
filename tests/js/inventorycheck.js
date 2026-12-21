// Runs web/static/js/inventory_check.js in jsdom with a fake server: the check is not done at first, then it is, with a
// model added and one removed. The dialog opens listing them, the Models & Hardware page is told to read the inventory
// again, and OK closes the dialog and tells Studio it was seen. One JSON line for tests/test_inventory_check.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");
const html = fs.readFileSync(path.join(__dirname, "..", "..", "web", "index.html"), "utf8");
const start = html.indexOf('<dialog id="invCheckDlg"');
const dlg = html.slice(start, html.indexOf("</dialog>", start) + 9);
const dom = new JSDOM(`<!doctype html><body>${dlg}</body>`, { runScripts: "outside-only" });
const w = dom.window;
const calls = [];
let asks = 0, reread = 0, suggested = 0;
w.refreshSuggestions = () => { suggested += 1; };
const changed = process.argv[2] !== "same";
w.api = async (url, body) => {
  calls.push([url, body || null]);
  if (url === "/api/models/inventory_check") {
    asks += 1;
    if (asks < 2) return { checked: false };
    if (!changed) return { checked: true, version: 0, changed: false, added: [], removed: [] };
    if (asks < 4) return { checked: true, version: 1, changed: true, added: ["Pika H3 Flex Turbo"], removed: ["SDXL"] };
    // later, while Studio runs: a model is deleted (a new version)
    return { checked: true, version: 2, changed: !calls.some((c) => c[0] === "/api/models/inventory_check/ok" && c.at > 3),
             added: [], removed: ["Wan2GP"] };
  }
  return {};
};
w.document.addEventListener("studio:inventory-checked", () => { reread += 1; });
// fast polling for the test
const src = fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "inventory_check.js"), "utf8").replace("ASK_EVERY_MS = 2000", "ASK_EVERY_MS = 20").replace("WATCH_EVERY_MS = 30000", "WATCH_EVERY_MS = 60");
w.eval(src);
const $ = (id) => w.document.getElementById(id);
setTimeout(() => {
  const out = { asks, reread, suggested, opened: $("invCheckDlg").open,
                added: [...$("invCheckAdded").querySelectorAll("li")].map((l) => l.textContent), addedShown: !$("invCheckAdded").hidden,
                removed: [...$("invCheckRemoved").querySelectorAll("li")].map((l) => l.textContent),
                restart: /Restart Studio/.test($("invCheckIntro").textContent), ok: $("invCheckOk").textContent.trim() };
  $("invCheckOk").click();
  out.closed = !$("invCheckDlg").open;           // at once: the next change (below) may open it again a moment later
  Promise.resolve().then(() => {
    out.toldSeen = calls.some((c) => c[0] === "/api/models/inventory_check/ok");
    setTimeout(() => {                 // the model deleted while Studio runs: every section again, and the dialog again
      out.later = { reread, suggested, opened: $("invCheckDlg").open,
                    removed: [...$("invCheckRemoved").querySelectorAll("li")].map((l) => l.textContent), addedShown: !$("invCheckAdded").hidden };
      console.log(JSON.stringify(out));
      process.exit(0);                 // the page keeps asking every 30 s: stop here
    }, 400);
  });
}, 120);
