# CivicFlow portfolio demo (offline)

![Workflow screen: a replayed synthetic ticket held as over-invoiced](preview.png)

A local walk-through of ticket extraction, human review and the rules check, on synthetic data.
No Azure account or key is needed, and no real client data is involved.

From the repository root:

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python civicflow-demo/run.py        # open http://127.0.0.1:5055/demo
```

The overview page covers the walk-through, architecture, who built what, the evidence with its
denominators, and the limits.

| File | What |
|---|---|
| `run.py` | Starts the existing app with live calls forced off, on a throwaway database |
| `index.html` | Overview page |
| `evidence.py` | Recomputes the page's figures from the saved responses; fails if they differ |
| `verify.mjs` | Headless Chrome run of the workflow (Node 22+, Chrome); rewrites `preview.png` |

The workflow screen is the app in `app/`, not a copy. Figures and results are **replays** of saved
`prebuilt-layout` (and, for the comparison, `prebuilt-invoice`) responses. The rules engine and the
static PM review snapshot are teammate Vasudev's work, used unchanged.
