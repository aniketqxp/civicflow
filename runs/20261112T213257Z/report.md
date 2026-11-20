# Extraction eval - 20261112T213257Z

Ground truth: 5 synthetic tickets, 36 fields (6 per line). Confidence threshold: 0.8.

| Extractor | Valid output | Fields correct | Accuracy | Tickets 100% | Silent errors | Caught errors | False alarms | Lines (pred/GT) | Mean latency s |
|---|---|---|---|---|---|---|---|---|---|
| adi-layout | 5/5 | 36/36 | 100.0% | 5/5 | 0 | 0 | 3 | 6/6 | - |
| adi-invoice | 5/5 | 12/36 | 33.3% | 0/5 | 0 | 24 | 4 | 5/6 | - |

## adi-layout

Per field: `po_number` 6/6, `source_ticket_id` 6/6, `date` 6/6, `item` 6/6, `quantity` 6/6, `unit` 6/6
Mean confidence - correct: 0.97, wrong: None

| Ticket | Line | Field | Truth | Raw read | Normalized | Conf | Flagged | OK |
|---|---|---|---|---|---|---|---|---|
| img3 | 1 | item | Crushed Aggregate Base (3/4" Class II) | Crushed Aggregate Base (3/4" Class II) | Crushed Aggregate Base (3/4" Class II) | 0.70 | yes: low confidence (0.70) | Y |
| img4 | 1 | item | Steel Safety Fence Panel (8' x 4') | Steel Safety Fence Panel (8' x 4') | Steel Safety Fence Panel (8' x 4') | 0.73 | yes: low confidence (0.73) | Y |
| img5 | 1 | item | Aluminum Fence Panel (6' x 8') | Aluminum Fence Panel (6' x 8') | Aluminum Fence Panel (6' x 8') | 0.61 | yes: low confidence (0.61) | Y |

## adi-invoice

Per field: `po_number` 5/6, `source_ticket_id` 5/6, `date` 2/6, `item` 0/6, `quantity` 0/6, `unit` 0/6
Mean confidence - correct: 0.809, wrong: 0.367

| Ticket | Line | Field | Truth | Raw read | Normalized | Conf | Flagged | OK |
|---|---|---|---|---|---|---|---|---|
| img1 | 1 | source_ticket_id | DT-284731 | DT-284731 | DT-284731 | 0.50 | yes: low confidence (0.50) | Y |
| img1 | 1 | date | 2026-11-04 | None | None |  | yes: model did not return field | **N** |
| img1 | 1 | item | Granular A | None | None |  | yes: model did not return field | **N** |
| img1 | 1 | quantity | 18.5 | None | None |  | yes: model did not return field | **N** |
| img1 | 1 | unit | tonne | None | None |  | yes: model did not return field | **N** |
| img2 | 1 | source_ticket_id | DT-284918 | DT-284918 | DT-284918 | 0.74 | yes: low confidence (0.74) | Y |
| img2 | 1 | date | 2026-11-06 | None | None |  | yes: model did not return field | **N** |
| img2 | 1 | item | HL3 Hot Mix Asphalt | None | None |  | yes: model did not return field | **N** |
| img2 | 1 | quantity | 24.75 | None | None |  | yes: model did not return field | **N** |
| img2 | 1 | unit | tonne | None | None |  | yes: model did not return field | **N** |
| img3 | 1 | date | 2025-01-28 | Jan 28, 2025 | 2025-01-28 | 0.38 | yes: low confidence (0.38) | Y |
| img3 | 1 | item | Crushed Aggregate Base (3/4" Class II) | None | None |  | yes: model did not return field | **N** |
| img3 | 1 | quantity | 20 | None | None |  | yes: model did not return field | **N** |
| img3 | 1 | unit | ton | None | None |  | yes: model did not return field | **N** |
| img3 | 2 | po_number | PO-009873 | None | None |  | yes:  | **N** |
| img3 | 2 | source_ticket_id | DT-103487 | None | None |  | yes:  | **N** |
| img3 | 2 | date | 2025-01-28 | None | None |  | yes:  | **N** |
| img3 | 2 | item | Ready-Mix Concrete (3,000 psi) | None | None |  | yes:  | **N** |
| img3 | 2 | quantity | 10 | None | None |  | yes:  | **N** |
| img3 | 2 | unit | cy | None | None |  | yes:  | **N** |
| img4 | 1 | date | 2025-01-29 | 29, | None | 0.37 | yes: unparseable date: '29,'; low confidence (0.37); could not normalize | **N** |
| img4 | 1 | item | Steel Safety Fence Panel (8' x 4') | None | None |  | yes: model did not return field | **N** |
| img4 | 1 | quantity | 50 | None | None |  | yes: model did not return field | **N** |
| img4 | 1 | unit | pcs | None | None |  | yes: model did not return field | **N** |
| img5 | 1 | date | 2025-01-30 | Jan 30, 2025 | 2025-01-30 | 0.42 | yes: low confidence (0.42) | Y |
| img5 | 1 | item | Aluminum Fence Panel (6' x 8') | None | None |  | yes: model did not return field | **N** |
| img5 | 1 | quantity | 75 | None | None |  | yes: model did not return field | **N** |
| img5 | 1 | unit | pcs | None | None |  | yes: model did not return field | **N** |
