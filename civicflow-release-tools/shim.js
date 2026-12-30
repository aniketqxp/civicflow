// Public replay: answers the UI's own requests from REPLAY (recorded from the original app).
// Replaces window.fetch, so nothing goes over the network.
window.fetch = async (url, opts = {}) => {
  const json = (body, status = 200) => new Response(JSON.stringify(body), {status, headers: {"Content-Type": "application/json"}});
  const [path, query] = String(url).split("?");
  if (path === "/api/config") return json({live_enabled: false});
  if (path === "/api/samples") return json(REPLAY.samples[query === "doc=log" ? "log" : "ticket"]);
  if (path.startsWith("/samples/")) {
    const b64 = REPLAY.images[path.slice(9)];
    return new Response(new Blob([Uint8Array.from(atob(b64), c => c.charCodeAt(0))], {type: "image/jpeg"}));
  }
  if (path === "/api/extract") {
    const file = opts.body.get("file"), hit = REPLAY.extract[file.name];
    // same name is not enough: only the bundled image bytes get a result
    const same = hit && file.size === atob(REPLAY.images[file.name]).length;
    return same ? json(hit) : json({error: "public replay: only the bundled sample images have results"}, 404);
  }
  if (path === "/api/submit") {
    const req = JSON.parse(opts.body);
    const name = req.filename, edited = Object.values(req.review || {}).some(v => v.action !== "confirmed");
    if (!REPLAY.submit[name] || edited)
      return json({error: "This public replay has no server, so edited values are not checked. In the original app the server validates them and runs the rules check. Undo the edit to see the recorded result."}, 422);
    return json(REPLAY.submit[name]);
  }
  return json({error: "not available in the public replay"}, 404);
};
