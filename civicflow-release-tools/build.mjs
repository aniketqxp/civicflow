// Build civicflow-release/ from the original app running offline: its UI file, its real responses
// for the synthetic samples, and two screen captures. PYTHON overrides the interpreter.
//   node civicflow-release-tools/build.mjs
import { spawn } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { browser, retry, sleep } from "./lib.mjs";

const root = p => fileURLToPath(new URL("../" + p, import.meta.url));
const BASE = "http://127.0.0.1:5078";
const TICKETS = [1, 2, 3, 4, 5].map(i => `img${i}.png`);
const LOGS = ["05", "06", "09", "10", "11"].map((d, i) => `IDL-00${i + 1}_2026-11-${d}.png`);

if (await fetch(BASE).then(() => true, () => false)) throw new Error("port 5078 is already in use");
const server = spawn(process.env.PYTHON || "python", [root("civicflow-demo/run.py"), "--port", "5078"],
  { stdio: "ignore", env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" } });
let b;
try {
  await retry(async () => (await fetch(BASE + "/api/config")).ok, "server");
  console.log("server up");
  b = await browser();
  console.log("chrome up");
  await b.size(1440, 900);
  await b.go(BASE + "/");

  const data = { samples: { ticket: TICKETS, log: LOGS }, images: {}, extract: {}, submit: {} };
  for (const [doc, names] of Object.entries(data.samples)) {
    for (const name of names) {
      const fd = new FormData();
      fd.set("file", new Blob([readFileSync(root("imgs/" + name))]), name);
      fd.set("doc", doc); fd.set("offline", "1");
      const res = await fetch(BASE + "/api/extract", { method: "POST", body: fd });
      const text = await res.text();
      if (!res.ok) throw new Error(name + " HTTP " + res.status + " " + text.slice(-300));
      const x = JSON.parse(text);
      if (x.source !== "replay") throw new Error("not a replay: " + name);
      delete x.image_url;
      delete x.result.raw_response_path;
      console.log("extracted", name);
      data.extract[name] = x;
      // smaller JPEG copy; field boxes are positioned from the page size in the response
      data.images[name] = await b.js(`(async () => {
        const im = await createImageBitmap(await (await fetch("/samples/${name}")).blob());
        const k = Math.min(1, 1300 / Math.max(im.width, im.height));
        const c = Object.assign(document.createElement("canvas"), { width: im.width * k, height: im.height * k });
        c.getContext("2d").drawImage(im, 0, 0, c.width, c.height);
        return c.toDataURL("image/jpeg", 0.8).split(",")[1];
      })()`);
    }
  }

  // two captures of the original app, with only the five evaluation tickets loaded
  mkdirSync(root("civicflow-release"), { recursive: true });
  await b.js(`(async () => addFiles(await Promise.all(${JSON.stringify(TICKETS)}.map(async n =>
    new File([await (await fetch("/samples/" + n)).blob()], n, {type: "image/png"})))))()`);
  await b.js(`document.querySelector("#analyze").click()`);
  await retry(() => b.js(`!running && docs.every(d => d.status === "done")`), "analysis");
  const click = s => b.js(`document.querySelector(${JSON.stringify(s)}).click()`);
  const send = async file => {
    await click("#ack"); await click("#submit");
    await retry(() => b.js("!!docs[sel].sub && !docs[sel].submitting"), "submit");
    await b.js(`document.querySelector("#pane").scrollTop = 1e6`); await sleep(1200);
    writeFileSync(root("civicflow-release/" + file), await b.shot());
  };
  await b.js("select(2)");
  await click(`#pane [data-act="confirm"]`);
  await click(`#pane [data-id="l1-quantity"] [data-act="edit"]`);
  await b.js(`document.querySelector("#fx-in").value = "60abc"`);
  await click(`#pane [data-act="save"]`);
  await send("capture-refused.jpg");
  await click(`#pane [data-id="l1-quantity"] [data-act="undo"]`);
  await send("capture-saved.jpg");

  // what the original server answered for each ticket with flagged fields confirmed, no edits
  for (const name of TICKETS) {
    const x = data.extract[name];
    const r = await (await fetch(BASE + "/api/submit", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: x.key, filename: name, review: {}, confirmed: true, source: "replay" }) })).json();
    // the plain request has no confirms, so tickets with flags are recorded from a confirming review below
    data.submit[name] = r.saved ? r : await b.js(`(async () => {
      const d = docs.find(d => d.name === "${name}"); select(docs.indexOf(d));
      for (let c; (c = document.querySelector('#pane [data-act="confirm"]')); ) c.click();
      const res = await fetch("/api/submit", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({key: d.data.key, filename: d.name, review: d.rev || {}, confirmed: true, source: "replay"})});
      return res.json();
    })()`);
    if (!data.submit[name].saved) throw new Error("no recorded result for " + name + ": " + data.submit[name].error);
    delete data.submit[name].db;
  }

  // the original UI, with only the edits listed here
  let html = readFileSync(root("app/static/index.html"), "utf-8");
  const swap = (from, to) => {
    if (!html.includes(from)) throw new Error("UI text not found: " + from);
    html = html.replace(from, () => to);
  };
  const shim = readFileSync(root("civicflow-release-tools/shim.js"), "utf-8");
  swap('<meta charset="utf-8">', `<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src 'none'; base-uri 'none'; form-action 'none'">
<script>const REPLAY = ${JSON.stringify(data).replace(/</g, "\\u003c")};
${shim}</script>`);
  swap('<a class="link" href="/pm-review" target="_blank" rel="noopener">PM review page (static snapshot)</a>',
    `<p class="note"><b>Public replay</b> of the original app on synthetic samples. Nothing is uploaded or saved.</p><a class="link" href="about.html">About, credits and evidence</a>`);
  swap("<p><b>Saved.</b> ${d.sub.lines.length} line${d.sub.lines.length > 1 ? \"s\" : \"\"} written to the demo database and read back.</p>",
    "<p><b>Recorded result.</b> This is what the original app answered for these values. This replay saves nothing.</p>");
  swap('Logged as submission ${d.sub.lines.map(l => "#" + l.submission_id).join(", ")} in ${esc(d.sub.db)}', "Rules engine by teammate Vasudev");
  writeFileSync(root("civicflow-release/index.html"), html);
  console.log("built", Object.keys(data.extract).length, "samples;",
    Object.values(data.submit).map(s => s.lines.map(l => l.flag).join("+")).join(", "));
} finally {
  await b?.close(); server.kill();
}
