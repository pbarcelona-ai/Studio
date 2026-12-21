// Runs web/static/js/data_folders.js in jsdom with a fake server: at the first start with no folders chosen the dialog opens
// with the suggested folders; Browse fills a field; Save sends the folders and closes the dialog. One JSON line for
// tests/test_studio_paths.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");
const html = fs.readFileSync(path.join(__dirname, "..", "..", "web", "index.html"), "utf8");
const dlg = html.slice(html.indexOf('<dialog id="dataFoldersDlg"'), html.indexOf("</dialog>", html.indexOf('<dialog id="dataFoldersDlg"')) + 9);
const dom = new JSDOM(`<!doctype html><body>${dlg}</body>`, { runScripts: "outside-only" });
const w = dom.window;


const calls = [];
const ST = { in_use: { projects: "C:/Neon/projects", books: "C:/Neon/books" }, saved: { projects: "", books: "" }, chosen: false,
             suggested: { projects: "C:/dev/Studio/projects", books: "C:/dev/Studio/books" }, ask: true };
w.STUDIO_NO_RELOAD = true;
w.api = async (url, body) => {
  calls.push([url, body || null]);
  if (url === "/api/data_folders" && !body) return ST;
  if (url === "/api/data_folders/browse") return { path: "D:/Films/books" };
  if (url === "/api/data_folders") return { ...ST, chosen: true, in_use: { projects: body.projects, books: body.books } };
  return {};
};
w.eval(fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "data_folders.js"), "utf8"));
const $ = (id) => w.document.getElementById(id);
setTimeout(async () => {
  const out = { opened: $("dataFoldersDlg").open, projects: $("dfProjects").value, books: $("dfBooks").value };
  w.document.querySelector("[data-browse='dfBooks']").click();
  await new Promise((r) => setTimeout(r, 30));
  out.browsed = $("dfBooks").value;
  $("dfForm").dispatchEvent(new w.Event("submit", { cancelable: true }));
  await new Promise((r) => setTimeout(r, 30));
  out.sent = calls.find((c) => c[0] === "/api/data_folders" && c[1])[1];
  out.closed = !$("dataFoldersDlg").open;
  out.noMove = !$("dfMove");
  out.markedAsked = calls.some((c) => c[0] === "/api/data_folders/asked");
  console.log(JSON.stringify(out));
}, 900);
