# CivicFlow public replay candidate

A browser-only replay of the original CivicFlow team prototype, centred on Aniket Shinde's extraction, review screen and evaluation work. **Not deployed.** Open `index.html` from disk or serve this folder as static files.

The exact public export, review screenshots and hashes are listed in `../final-review/MANIFEST.md`. Only the files listed there as the public export are intended for publication. The rest of this repository and its history include original fixtures and other material and are not part of the public candidate.

## What is real and what is replayed

- The UI is the original app with an offline fetch shim, a content security policy, a link to the evidence page and wording that does not claim the replay saves data.
- The ten synthetic sample images are redacted: identifying names, signatures, addresses, contact and project details are covered with labels. The inspector name in recorded extraction metadata is also redacted. The line items and recorded rules results are retained.
- Results were previously recorded from the original app on saved Azure responses. No live service or new experiment was used for this candidate. Edited values do not receive invented results.
- The two original-app captures show the refusal of `60abc` and a saved valid result. Identifying image areas and thumbnails were covered after capture; the result panels are unchanged.
- The Code tab still shows the original `127.0.0.1` sample request. The replay does not send it.

## Evidence and credit

The evaluation numbers on `about.html` come from earlier replay runs on a small synthetic set. They are not held-out or real-world accuracy. Aniket Shinde contributed extraction, normalization and review flags, the review screen, hand-off adapter, offline replay and evaluations. Teammates contributed the database, rules engine and project-manager review, and the test pack and answer key. Claude assisted with code, ground-truth transcription and documentation.

The original build tool calls a local app and recreates unredacted captures; it is not a safe way to reproduce this candidate. Verify the finished export with `node civicflow-release-tools/verify.mjs [screenshot-dir]` without running the build.
