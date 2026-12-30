# CivicFlow public replay

A browser-only replay of the original CivicFlow team app, centred on Aniket Shinde's part
(extraction, review screen, evaluation). **Not deployed.** Open `index.html` from disk, or serve
this folder as static files.

## Release files (exact)

| File | Bytes | SHA-256 |
|---|---|---|
| `index.html` | 2272600 | `21d744a01f6f7777da6782b69aa78882bbbf9a0ed47141f6a5066b31346d172e` |
| `about.html` | 3833 | `26ee0a66ff69f84b36edada7b7bfcb02867111a9d5fe5e90743fe09667d27dc5` |
| `capture-refused.jpg` | 147044 | `726ef7b69d042630baa6b28af33884864676a0f473d7aa6fef208a7ecf6d0f19` |
| `capture-saved.jpg` | 154374 | `4ce2a4c3f66a777072a3640fcee3dbad93804bca884ef0524b8026db73738358` |

`RELEASE.md` and `.gitattributes` (stops line-ending conversion, so hashes hold) are not site content.

## What is real and what is replayed

- **UI:** the original `app/static/index.html`. The build adds a content security policy and a
  `fetch` shim, and changes the PM-review link and two "saved" messages so nothing claims a save.
- **Results:** recorded from the original app running offline on saved Azure responses, for
  `img1`-`img5` and `IDL-001`-`IDL-005`. Images are smaller JPEG copies. No live Azure calls.
- **Submit:** returns the recorded answer for unedited values. Edited values get a message
  saying this replay cannot check them; no result is invented.
- **Captures:** screenshots of the original app refusing `60abc`, then saving a valid value.
- The UI's **Code** tab still shows the original `127.0.0.1` sample request.

## Not included

Teammates' source, the rules engine, the database, the PM review page, the test-pack files and
answer key, and any client data.

## Checked

`node civicflow-release-tools/verify.mjs` opens the folder from disk in headless Chrome at
1440x900 and 390x844 (emulated, not a physical phone): 20/20 checks passed, including no network
requests and no page errors.

The evaluation numbers on `about.html` come from earlier replay runs on a small synthetic set.
They are not held-out or real-world accuracy.

## Owner should confirm before publishing

1. The inspector-log sample images reuse synthetic case values from the team test pack.
2. Vasudev and Arpit are credited by first name; they have not been asked about this release.
3. Sample tickets are made up but name a real city ("City of Riverside"), with a 555 phone number
   and generated signatures.

## Rebuild

From the repository root, with Node 22+, Chrome, and the app's Python environment:

```sh
PYTHON=/path/to/python node civicflow-release-tools/build.mjs
node civicflow-release-tools/verify.mjs
```

A rebuild re-takes the captures, so update the sizes and hashes above afterwards.

Credit: Aniket Shinde (extraction, review screen, evaluation); Vasudev (database, rules engine,
PM review); Arpit (test pack, answer key). Claude assisted with code and documentation.
