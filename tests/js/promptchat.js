// Runs web/static/js/prompt_chat.js alone in jsdom with a fake api(): the Step 17 "Paste the chat's reply" box checks a
// reply (dry run), applies it, reloads the step, and wants a new check after the text changes. Prints one JSON line for
// tests/test_step_apps.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "prompt_chat.js"), "utf8");
const dom = new JSDOM(`<!doctype html><body>
  <select id="proj"><option value="demo" selected>demo</option></select>
  <details class="v2-chat-paste" data-step="17" open>
    <summary>Paste the chat's reply</summary>
    <label class="f" for="chatPaste17">The chat's reply</label>
    <textarea id="chatPaste17"></textarea>
    <button type="button" data-act="check">Check reply</button>
    <button type="button" data-act="apply" disabled>Apply</button>
    <p class="v2-chat-paste__status" role="status"></p>
    <ul class="v2-chat-paste__list"></ul>
  </details>
</body>`, { url: "http://127.0.0.1:8000/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
const out = { errors: [], reloaded: [] };
w.api = async (url, body) => {
  if (url !== "/api/prompt_chat/apply") throw new Error("unexpected " + url);
  if (!/\[S\d{3}-\d{2}\]/.test(body.text)) throw new Error("no shot lines found");
  if (body.dry_run) out.checkBody = body; else out.applyBody = body;
  return { applied: [{ id: "S001-01", before: "old", after: "style, A fox." }], skipped: [{ id: "S009-09", why: "no such shot in the shot list" }], dry_run: body.dry_run };
};
w.studioReloadStep = n => out.reloaded.push(n);
w.addEventListener("error", e => out.errors.push(String(e.message)));
const tick = () => new Promise(r => setTimeout(r, 20));
const $ = sel => w.document.querySelector(sel);
const status = () => $(".v2-chat-paste__status").textContent;

(async () => {
  try {
    w.eval(src);
    const text = $("#chatPaste17"), check = $('[data-act="check"]'), apply = $('[data-act="apply"]');
    out.applyDisabledAtStart = apply.disabled;
    check.click(); await tick();
    out.emptyStatus = status();
    text.value = "[S001-01] A fox.\n[S009-09] x";
    text.dispatchEvent(new w.Event("input"));
    check.click(); await tick();
    out.checkStatus = status();
    out.applyLabel = apply.textContent;
    out.checkList = [...w.document.querySelectorAll(".v2-chat-paste__list li")].map(li => li.textContent);
    apply.click(); await tick();
    out.applyStatus = status();
    check.click(); await tick();
    text.value += "\n[S001-02] more";
    text.dispatchEvent(new w.Event("input"));
    out.editDisablesApply = apply.disabled;
    text.value = "nothing here";
    text.dispatchEvent(new w.Event("input"));
    check.click(); await tick();
    out.errStatus = status();
    w.close();
  } catch (e) { out.errors.push(String(e && e.stack || e)); }
  console.log(JSON.stringify(out));
})();
