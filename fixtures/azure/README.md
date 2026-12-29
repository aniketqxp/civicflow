# Saved Azure responses for offline replay

Raw `prebuilt-layout` responses (API 2024-11-30) for the **synthetic** images in `imgs/`, named
`<image name>.raw.json`. The demo and evals read them instead of calling Azure. Never put responses
for real documents here.

| Folder | For | Copied from (git-ignored) |
|---|---|---|
| `runs/20261112T213257Z/adi-layout/` | img1-img5 | committed earlier |
| `fixtures/azure/tickets/` | CF-01 to CF-10 | `runs/20261202T075028Z/adi-layout/` |
| `fixtures/azure/logs/` | IDL-001 to IDL-005 | `runs/logs_raw/` |

A response is matched to an upload by the image's content hash, so a changed image is not replayed.
When adding one, check that it holds only synthetic content and no endpoint or key, then run
`python -m pytest tests` and the evals.
