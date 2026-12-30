// Open the release from disk in headless Chrome, desktop and phone width.
//   node civicflow-release-tools/verify.mjs [screenshot-dir]
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { browser, retry, sleep } from "./lib.mjs";

const page = f => new URL("../civicflow-release/" + f, import.meta.url).href;
const out = process.argv[2];
if (out) mkdirSync(out, { recursive: true });
let failed = 0;
const check = (name, ok, got) => { if (!ok) failed++; console.log(ok ? "ok  " : "FAIL", name, ok ? "" : JSON.stringify(got)); };
const b = await browser(9335);
const { js } = b;
const click = s => js(`document.querySelector(${JSON.stringify(s)}).click()`);
const shot = async name => { if (out) { await sleep(900); writeFileSync(join(out, name + ".jpg"), await b.shot(60)); } };
const analyze = async () => {
  await click("#samples"); await retry(() => js("docs.length > 0"), "samples");
  await click("#analyze"); await retry(() => js(`!running && docs.every(d => d.status === "done" || d.status === "error")`), "analysis");
  return js(`docs.filter(d => d.status === "done" && d.data.source === "replay").length`);
};
const submit = async () => {
  await click("#ack"); await click("#submit");
  await retry(() => js("!!docs[sel].sub && !docs[sel].submitting"), "submit");
  return js(`document.querySelector("#pane .rules").innerText`);
};
const fits = () => js("document.documentElement.scrollWidth <= innerWidth");
try {
  for (const [label, width, height, mobile] of [["desktop", 1440, 900, false], ["mobile", 390, 844, true]]) {
    await b.size(width, height, mobile);
    await b.go(page("index.html"));
    check(`${label}: 5 tickets replayed`, await analyze() === 5);
    await js(`select(docs.findIndex(d => d.name === "img3.png"))`);
    check(`${label}: flagged field blocks sending`, await js(`document.querySelector("#submit").disabled`));
    check(`${label}: field boxes drawn`, await js(`document.querySelectorAll("svg.boxes *").length`) > 0);
    await click(`#pane [data-act="confirm"]`);
    await click(`#pane [data-id="l1-quantity"] [data-act="edit"]`);
    await js(`document.querySelector("#fx-in").value = "11"`);
    await click(`#pane [data-act="save"]`);
    let text = await submit();
    check(`${label}: edited value is not given a made-up result`, /no server/.test(text), text);
    await click(`#pane [data-id="l1-quantity"] [data-act="undo"]`);
    text = await submit();
    check(`${label}: recorded result, no claim of saving`, /Recorded result/.test(text) && /Awaiting invoice/i.test(text) && !/written to|read back|Logged as/.test(text), text);
    check(`${label}: no sideways scroll`, await fits());
    await shot(label + "-result");
    await js(`scrollTo(0, 0)`); await shot(label + "-top");
    await js(`setMode("log")`);
    check(`${label}: 5 inspector logs replayed`, await analyze() === 5);
    await shot(label + "-logs");
    await b.go(page("about.html"));
    check(`${label}: about page captures load`, await js(`[...document.images].length === 2 && [...document.images].every(i => i.naturalWidth > 0)`));
    check(`${label}: about page fits`, await fits());
    await shot(label + "-about");
  }
  const outside = b.requests.filter(u => !/^(file|data|blob|about):/.test(u));
  check("no network requests", outside.length === 0, outside);
  check("no page errors", b.errors.length === 0, b.errors);
} finally {
  await b.close();
}
console.log(failed ? `${failed} FAILED` : "all checks passed");
process.exit(failed ? 1 : 0);
