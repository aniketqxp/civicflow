# CivicFlow

A Sheridan team project: delivery tickets and inspector logs are read by AI, checked by rules and approved by people. All data is synthetic.

## Run and check

- Run: see README.md. The app runs offline by default and replays saved Azure answers for the sample images.
- Check: `python scripts/check.py`. It runs the app and extraction tests and the rules engine's own tests, and opens the demo and the public export. No Azure calls. Work joins only if nothing here that passes today stops passing.

## Where things live

- Current version: the private repo `aniketqxp/civicflow`. Every task starts from it and ends in it.
- Old unsorted changes: branches named `leftovers/<date>` in the private repo. Lines of work that never joined: `before-<date>/*`.
- Data: Sample images and saved answers are in Git. Uploads, the demo database and sent inspector logs are written to `runs/`, which is not.

## Decisions

- 2026-12-31: `rules_engine/` is Vasudev's work; the extraction, app and evaluation are Aniket's.
- 2026-12-31: The sample images in `imgs/` are the unmasked ones, which the tests match by content. The public export in `civicflow-release/` has names and signatures covered: publish only that folder, never this repository.
- 2026-12-31: Inspector logs sent from the app go to `runs/inspector_logs_sent.csv`, so using the demo no longer changes the prepared handoff file.

## Tried, not kept

