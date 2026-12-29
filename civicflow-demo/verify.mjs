// Drive the demo in headless Chrome and save preview.png. Needs Node 22+ and Chrome; no packages.
//   node civicflow-demo/verify.mjs
// PYTHON and CHROME override the interpreter and browser paths.
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = fileURLToPath(new URL(".", import.meta.url));
const PORT = 5077, DEBUG = 9333, BASE = `http://127.0.0.1:${PORT}`;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const retry = async (fn, what) => {
  for (let i = 0; i < 240; i++) { try { const v = await fn(); if (v) return v; } catch {} await sleep(250); }
  throw new Error("timeout: " + what);
};
let failed = 0;
const check = (name, ok, got) => { if (!ok) failed++; console.log(ok ? "ok  " : "FAIL", name, ok ? "" : JSON.stringify(got)); };

if (await fetch(BASE).then(() => true, () => false)) throw new Error(`port ${PORT} is already in use`);
const server = spawn(process.env.PYTHON || "python", [join(HERE, "run.py"), "--port", String(PORT)],
  { stdio: ["ignore", "ignore", "inherit"], env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" } });
const chrome = spawn(process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  ["--headless=new", `--remote-debugging-port=${DEBUG}`, "--window-size=1440,900", "--no-first-run",
    "--user-data-dir=" + mkdtempSync(join(tmpdir(), "civicflow-chrome-")), "about:blank"], { stdio: "ignore" });
let ws, send;
try {
  await retry(async () => (await fetch(BASE + "/demo")).ok, "server");
  const target = await retry(async () => (await (await fetch(`http://127.0.0.1:${DEBUG}/json`)).json()).find(t => t.type === "page"), "chrome");
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise(r => ws.onopen = r);
  let id = 0;
  const wait = {}, errors = [], external = [];
  ws.onmessage = m => {
    const j = JSON.parse(m.data);
    if (j.id) wait[j.id](j);
    if (j.method === "Runtime.exceptionThrown") errors.push(j.params.exceptionDetails.exception?.description);
    if (j.method === "Log.entryAdded" && j.params.entry.level === "error") errors.push(j.params.entry.text);
    if (j.method === "Network.requestWillBeSent") {
      const url = j.params.request.url;
      if (!url.startsWith(BASE) && !/^(data|blob|about):/.test(url)) external.push(url);
    }
  };
  send = (method, params = {}) => new Promise(r => { wait[++id] = r; ws.send(JSON.stringify({ id, method, params })); });
  for (const d of ["Runtime", "Log", "Network", "Page"]) await send(d + ".enable");

  const js = async e => {
    const r = await send("Runtime.evaluate", { expression: e, awaitPromise: true, returnByValue: true });
    if (r.result.exceptionDetails) throw new Error(e + " -> " + r.result.exceptionDetails.exception?.description);
    return r.result.result.value;
  };
  const go = async path => { await send("Page.navigate", { url: BASE + path }); await sleep(1200); };
  const click = sel => js(`document.querySelector(${JSON.stringify(sel)}).click()`);
  const rows = async () => (await (await fetch(BASE + "/api/submissions")).json()).length;
  const analyze = async () => {
    await click("#samples"); await retry(() => js("docs.length > 0"), "samples");
    await click("#analyze"); await retry(() => js(`!running && docs.every(d => d.status === "done" || d.status === "error")`), "analysis");
    return js(`[docs.length, docs.filter(d => d.status === "done" && d.data.source === "replay").length]`);
  };
  const pick = name => js(`select(docs.findIndex(d => d.name.startsWith("${name}")))`);
  const act = (field, a) => click(`#pane [data-id="${field}"] [data-act="${a}"]`);
  const edit = async (field, value) => {
    await act(field, "edit"); await js(`document.querySelector("#fx-in").value = ${JSON.stringify(value)}`);
    await click(`#pane [data-act="save"]`);
  };
  const submit = async () => {
    await click("#ack"); await click("#submit");
    await retry(() => js("!!docs[sel].sub && !docs[sel].submitting"), "submit");
    return js(`docs[sel].sub.error || (docs[sel].sub.saved && docs[sel].sub.lines.map(l => l.flag + " / " + l.route).join("; "))`);
  };
  const disabled = () => js(`document.querySelector("#submit").disabled`);

  await go("/demo");
  check("overview shows the evidence table", await js(`document.querySelectorAll("[data-ev]").length`) === 7);
  await go("/");
  check("offline switch is on and locked", await js(`document.querySelector("#offline").checked && document.querySelector("#offline").disabled`));
  let n = await analyze();
  check("15 tickets replayed", n[0] === 15 && n[1] === 15, n);

  await pick("CF-01");
  check("send disabled before the checkbox", await disabled());
  await edit("l0-quantity", "60abc");
  let r = await submit();
  check("bad quantity refused, nothing saved", /plain positive number/.test(r) && await rows() === 0, r);
  await act("l0-quantity", "undo");
  r = await submit();
  check("CF-01 goes to PM review", r === "None / PM review", r);
  await pick("CF-06"); r = await submit();
  check("CF-06 repeat is blocked", r === "Duplicate ticket / Block repeat", r);

  await pick("img3");
  check("img3 flagged field blocks sending", await disabled() && await js("unresolved(docs[sel])") === 1);
  await click(`#pane [data-act="confirm"]`);
  await edit("l1-quantity", "11");
  r = await submit();
  check("img3 confirmed and edited, two lines saved", r && r.split("; ").length === 2, r);

  await pick("CF-03"); r = await submit();
  check("CF-03 over-invoiced is held", r === "Over-invoiced / Hold", r);
  await js(`document.querySelector("#pane").scrollTop = 1e6`);
  await sleep(1500);
  const png = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(join(HERE, "preview.png"), Buffer.from(png.result.data, "base64"));

  await go("/");
  await analyze(); await pick("CF-01");
  check("saved rows survive a reload", await rows() === 5 && await js(`document.querySelector("#pane").innerText.includes("Already saved")`), await rows());

  await js(`setMode("log")`);
  n = await analyze();
  check("5 inspector logs replayed", n[0] === 5 && n[1] === 5, n);

  await go("/pm-review");
  check("PM page is labelled a static snapshot", await js(`/Static snapshot/.test(document.querySelector('[role="note"]')?.innerText)`));

  const live = new FormData();
  live.set("file", new Blob(["x"]), "x.png"); live.set("offline", "0");
  check("live call refused", (await fetch(BASE + "/api/extract", { method: "POST", body: live })).status === 403);
  check("no requests outside the local server", external.length === 0, external);
  // the one expected console error is the refused quantity (HTTP 422)
  check("no unexpected page errors", errors.length === 1 && errors[0].includes("422"), errors);
} finally {
  if (send) await Promise.race([send("Browser.close"), sleep(3000)]);
  ws?.close(); chrome.kill(); server.kill();
}
console.log(failed ? `${failed} FAILED` : "all checks passed");
process.exit(failed ? 1 : 0);
