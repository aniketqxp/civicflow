# CivicFlow: AI Extraction, Methodology and Results (Sprint 5)

Aniket | 12 November 2026 | run `runs/20261112T213257Z`

## 1. Summary
- **Recommended service:** Azure Document Intelligence (ADI) `prebuilt-layout` with the key-value-pairs feature, plus a small mapping layer that turns ticket labels into our fields.
- **Result on the 5 synthetic test tickets:** 36 of 36 fields correct (100%), valid output 5 of 5, 0 silent errors. This meets the slide-8 target of "90%+ AI fields correct" on this test set. Section 5 covers why 5 tickets isn't yet enough to claim it in general.
- **Not recommended:** ADI `prebuilt-invoice`. It scored 12 of 36 (33%) and returned no line items on any ticket.
- **Cost so far:** 10 of the 500 free (F0) pages this month.

## 2. What the extraction step does
Input is a material ticket (image or PDF). The output is one record per ticket line with six fields: `po_number`, `source_ticket_id`, `date`, `item`, `quantity`, `unit`. Each field keeps:

| Kept per field | Why |
|---|---|
| `raw`: exactly what the service read | Audit trail; becomes `AIValue`, which is never overwritten |
| `value`: lightly normalized | What the rules engine compares (ISO date, numeric qty, canonical unit) |
| `confidence` (0 to 1) | Drives the review flag |
| `bounding_regions` (page and polygon) | Lets the review screen highlight where the value is on the ticket |
| `needs_review` and `review_reasons` | "AI drafts, people approve": anything uncertain is flagged for the receiving user |

The service name, model version and full raw ADI response are saved for every ticket.

All extraction sits behind one function, `extract(ticket_path) -> ExtractionResult`. ADI can be swapped for another service (for example the multimodal-LLM fallback) without changing the rules engine or the UI.

### Normalization rules
Normalization is kept light, following the "no automatic conversion" rule:
- **Unit:** only fixes case and spacing and merges true synonyms (`pcs`/`pieces`, `tonnes`/`tonne`, `CY`/`cubic yards`). **`Ton` and `tonne` are kept separate on purpose.** A US short ton is about 907 kg and a metric tonne is 1000 kg, and test ticket 3 uses "Ton". `units` and `pcs` are also kept separate until the business-rules team decides.
- **Date:** converted to ISO `YYYY-MM-DD`. A numeric date like 03/04/2025 could mean March 4 or April 3 in Canada, so it is flagged instead of guessed.
- **Quantity:** converted to a number. Thousands separators are handled. A negative value or extra text gets flagged.
- **PO and ticket numbers:** converted to uppercase with spacing cleaned up. Separators are kept as read.

### Review flag
A field is flagged when any of these is true:
- its confidence is below 0.80
- it is missing
- it could not be normalized
- the service gave no confidence

ADI gives no confidence for table cells. A cell's confidence is therefore the **lowest** confidence of the OCR words inside it, so one unclear character is enough to flag the whole value.

## 3. Method
**Test set:** 5 AI-generated synthetic tickets, each covering one test case. There are 2 supplier layouts, 6 ticket lines and **36 scored fields**.

| # | Case | Notes |
|---|---|---|
| 1 | Clean typed ticket | Label and value table |
| 2 | Different layout | Uses "Qty"; header fields are reordered into a side box |
| 3 | Two line items | Second supplier layout; units "Ton" and "CY" |
| 4 | Unit variation | "pcs"; header fields laid out as a column-header table |
| 5 | Messy phone photo | Angled, crumpled, shadowed |

**Ground truth:** the correct answer for each ticket is what the image actually shows, not what the generation prompt asked for. Stored in `ground_truth/*.json`.

**Configurations compared:** both are training-free. That's deliberate: a custom model trained on these same 5 tickets would be tested on its own training data, which would inflate its score.
1. `prebuilt-layout` with key-value pairs, plus the label mapping
2. `prebuilt-invoice`, using its typed fields (PurchaseOrder, InvoiceId, InvoiceDate, Items)

**Metrics:**
- **Valid output:** the result passes a schema check.
- **Field accuracy:** fields correct out of all ground-truth fields, after normalization. A missing field counts as wrong.
- **Silent errors:** wrong fields that were **not** flagged. This is the safety metric, because these are the errors a user could approve without noticing.
- **False alarms:** correct fields that were flagged anyway. This measures extra checking work for the user.

## 4. Results

| | prebuilt-layout + KV | prebuilt-invoice |
|---|---|---|
| Valid output | 5/5 | 5/5 |
| **Fields correct** | **36/36 (100%)** | 12/36 (33%) |
| Tickets fully correct | 5/5 | 0/5 |
| Lines found (vs truth) | 6/6 | 0/6 |
| Silent errors | **0** | 0 |
| Caught errors (wrong and flagged) | 0 | 24 |
| False alarms | 3 (8% of fields) | 4 |
| Mean confidence, correct fields | 0.97 | 0.81 |
| Mean latency per ticket (F0) | 8.1 s | 10.9 s |
| Pages billed | 5 | 5 |

**prebuilt-layout, by field:** PO 6/6, ticket ID 6/6, date 6/6, item 6/6, quantity 6/6, unit 6/6. Correct on both layouts and on the phone photo.
- All header fields came from ADI's own key-value pairs. The table and text-pattern fallbacks were never needed.
- All 3 false alarms were on the `item` field: tickets 3, 4 and 5, confidence 0.61 to 0.73. The cause was small tokens such as the "x" in "(8' x 4')" and the "II)" in "Class II)".
- The text was read correctly, so the cost was only a quick check by the receiving user.

**prebuilt-invoice, by field:** PO 5/6, ticket ID 5/6 (read as "InvoiceId"), date 2/6, item, quantity and unit 0/6.
- It found **no line items** on any ticket. That rules it out, since quantity is the field the whole workflow depends on.
- Dates were missing on tickets 1 and 2, cut down to "29," on ticket 4, and below 0.42 confidence even when correct.
- Its confidence did separate right from wrong: 0.81 on correct fields versus 0.37 on wrong ones. Every error was flagged, which shows the review flag doing its job.

**Cost:** each ticket is 1 page. At paid rates, prebuilt models cost about 1.4 cents CAD per page, compared with about 4.2 cents for custom extraction. *To check: whether the key-value-pairs feature is billed as an extra on the paid tier.*

## 5. Limitations (read before quoting 100%)
- **Small sample.** 36 of 36 correct gives a 95% confidence interval of about **90% to 100%**. Fields on the same ticket aren't independent, so the true uncertainty is wider. The result is consistent with the 90% target but doesn't prove it.
- **Tuned on the test set.** I wrote the label synonyms (e.g. "PO No." means PO number) after seeing these tickets. Each test case is a single ticket, so all 5 come from just 2 synthetic supplier layouts. A fair number needs **held-out tickets** from new layouts that weren't used while building.
- **Review threshold not yet tested.** No field was wrong, so the data can't yet show whether 0.80 catches errors. It stays at a conservative default and wasn't tuned on 5 tickets.
- **Ground truth not yet human-checked.** It was transcribed with AI help and needs a person to confirm it against the images.
- **Ticket shows received quantity only.** Accepted and rejected quantities aren't on these tickets, so the receiving user enters them, as in Arpit's workflow step 3.
- **Synthetic images only**, as agreed with the partner. Real carbon-copy or handwritten weigh tickets would be harder.

## 6. Next steps
1. **Arpit, Arshdeep, Omer:** 5 to 10 more tickets from new layouts (new supplier, scale/weigh ticket, handwritten quantity, PDF, a "units" ticket). These become the held-out set. I'll report held-out accuracy separately.
2. **Dev:** confirm column names and types for `AIExtractions`. Proposed changes:
   - add `source ticket id` to `FieldName`
   - add `AIRawValue`, `NeedsReview` and `BoundingRegions` columns
   - one `DeliveryDraft` per ticket line, since a draft has one `POLineID`

   Mapping is in `extraction/to_db.py`.
3. **Business rules:** decide whether "units" and "pcs" are the same unit. Today they are kept separate, so the rules engine will block on a mismatch.
4. **Only if the held-out set shows failures:** try ADI custom extraction (label at least 5 tickets) or the LLM fallback behind the same interface.
5. **Hand-off to the rules engine by Nov 16:** JSON from `extract()`; examples in `runs/20261112T213257Z/adi-layout/*.extraction.json`.

## 7. How to reproduce
```
uv pip install -r requirements.txt        # into .venv
copy .env.example .env                    # add AZURE_DI_ENDPOINT and AZURE_DI_KEY (git-ignored)
python -m eval.run_eval                   # calls Azure, writes runs/<timestamp>/report.md
python -m eval.run_eval --cached runs/20261112T213257Z   # re-score saved responses, no Azure calls
python -m pytest tests                    # offline tests
```

*AI use: Claude assisted with the code, the ground-truth transcription and the structure of this document.*
