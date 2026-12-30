// Minimal headless-Chrome driver (Node 22+, no packages).
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

export const sleep = ms => new Promise(r => setTimeout(r, ms));
export const retry = async (fn, what) => {
  for (let i = 0; i < 200; i++) { try { const v = await fn(); if (v) return v; } catch {} await sleep(200); }
  throw new Error("timeout: " + what);
};

export async function browser(port = 9334) {
  const proc = spawn(process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe",
    ["--headless=new", `--remote-debugging-port=${port}`, "--no-first-run", "--hide-scrollbars",
      "--user-data-dir=" + mkdtempSync(join(tmpdir(), "cf-release-")), "about:blank"], { stdio: "ignore" });
  const target = await retry(async () => (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(t => t.type === "page"), "chrome");
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise(r => ws.onopen = r);
  let id = 0;
  const wait = {}, requests = [], errors = [];
  ws.onmessage = m => {
    const j = JSON.parse(m.data);
    if (j.id) wait[j.id](j);
    if (j.method === "Network.requestWillBeSent") requests.push(j.params.request.url);
    if (j.method === "Runtime.exceptionThrown") errors.push(j.params.exceptionDetails.exception?.description);
    if (j.method === "Log.entryAdded" && j.params.entry.level === "error") errors.push(j.params.entry.text);
  };
  const send = (method, params = {}) => new Promise(r => { wait[++id] = r; ws.send(JSON.stringify({ id, method, params })); });
  for (const d of ["Runtime", "Log", "Network", "Page"]) await send(d + ".enable");
  const js = async e => {
    const r = await send("Runtime.evaluate", { expression: e, awaitPromise: true, returnByValue: true });
    if (r.result.exceptionDetails) throw new Error(e.slice(0, 120) + " -> " + r.result.exceptionDetails.exception?.description);
    return r.result.result.value;
  };
  return {
    js, send, requests, errors,
    size: (width, height, mobile = false) => send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile }),
    go: async url => { await send("Page.navigate", { url }); await sleep(900); },
    shot: async (quality = 80) => Buffer.from((await send("Page.captureScreenshot", { format: "jpeg", quality })).result.data, "base64"),
    close: async () => { await Promise.race([send("Browser.close"), sleep(3000)]); ws.close(); proc.kill(); },
  };
}
