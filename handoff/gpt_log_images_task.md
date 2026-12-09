# Task: generate 5 inspector log images in ChatGPT

Open a NEW ChatGPT chat (image generation on). Send the prompts below one at a time, in order, in that same chat, so all five images share one form layout.

After each image:
1. Check every value in the image against the prompt, character for character. The ones that matter most: Report No., Date, Ticket No., Material, Qty, Unit, Inspected?.
2. If any value is wrong, missing or unreadable, reply in the same chat: "Regenerate this log. These values are wrong: <list them with the correct value>. Keep everything else the same." Try at most 3 times per log; if it is still wrong, keep the best one and note which values are off.
3. Download the image as PNG and save it with the exact file name given for that prompt.

When done, report: the 5 file names saved, and any values you could not get right.

File names, in order: IDL-001_2026-11-05.png, IDL-002_2026-11-06.png, IDL-003_2026-11-09.png, IDL-004_2026-11-10.png, IDL-005_2026-11-11.png

## Prompt 1: save as IDL-001_2026-11-05.png

```text
Generate a realistic phone photo of a printed inspector's daily log for a general contractor's construction project. All data is fictional. The form is filled in with typed text; only the signature is handwritten. The page is printed in landscape.

Form layout (keep this exact layout for every log in this chat):
- Title: "INSPECTOR'S DAILY LOG"
- Header fields: Report No., Date, Project name, Project no., Contract no., Contractor, Contract administrator, Inspector, Hours on site
- Section "Site Conditions": Weather | Temperature (C) | Precipitation | Ground conditions | Weather delay (h)
- Table "Contractor Resources": Type | Trade / equipment | Count | Status
- Table "Work Completed": Description | Location | Contract item | Qty | Unit
- Table "Materials Received": Time | Entry type | Ticket No. | Supplier | Material | PO line | Qty | Unit | Inspected? | Remarks
- Inspector signature line at the bottom
- Do not add any other numbers, codes or dates

Photo rules: the whole page is in frame, taken roughly straight on, in focus, in decent light, with no glare over the text. Every value must be clearly readable.

Use exactly these values, character for character. Leave a cell empty where no value is given.
- Report No.: IDL-001
- Date: 2026-11-05
- Project name: CivicFlow demo watermain
- Project no.: CF-DEMO-01
- Contract no.: C-DEMO-01
- Contractor: CivicFlow Demo Contracting
- Contract administrator: R. Singh
- Inspector: M. Chen
- Hours on site: 07:00 to 15:30
- Site Conditions:
  - Overcast | 6 | None | Dry, firm | 0
- Contractor Resources:
  - Labour | Pipe crew | 4 | 
  - Labour | Concrete crew | 3 | 
  - Equipment | Excavator 20 t | 1 | Working
- Work Completed:
  - Installed 150 mm PVC watermain | Main St, 0+120 to 0+180 | CI-104 | 60 | m
- Materials Received:
  - 07:40 | Per delivery | DT-501 | CivicFlow Demo Supply | PVC pipe 150 mm | PO-5001 | 60 | m | Yes | Delivered 4 Nov; logged next morning
  - 10:15 | Per delivery | DT-502 | CivicFlow Demo Supply | Steel anchor bolt | PO-5002 | 84 | ea | Yes | Short 6 ea

Setting: on a clipboard.
```

## Prompt 2: save as IDL-002_2026-11-06.png

```text
Next log. Same layout and photo rules.

Use exactly these values, character for character. Leave a cell empty where no value is given.
- Report No.: IDL-002
- Date: 2026-11-06
- Project name: CivicFlow demo watermain
- Project no.: CF-DEMO-01
- Contract no.: C-DEMO-01
- Contractor: CivicFlow Demo Contracting
- Contract administrator: R. Singh
- Inspector: M. Chen
- Hours on site: 07:00 to 15:00
- Site Conditions:
  - Sunny | 8 | None | Dry, firm | 0
- Contractor Resources:
  - Labour | Pipe crew | 4 | 
  - Labour | Labourer | 2 | 
  - Equipment | Excavator 20 t | 1 | Working
- Work Completed:
  - Installed 200 mm ductile iron pipe | Main St, 0+180 to 0+270 | CI-105 | 90 | m
- Materials Received:
  - 09:05 | Per delivery | DT-503 | CivicFlow Demo Supply | Ductile iron pipe 200 mm | PO-5003 | 90 | m | Yes | 

Setting: on a truck seat.
```

## Prompt 3: save as IDL-003_2026-11-09.png

```text
Next log. Same layout and photo rules.

Use exactly these values, character for character. Leave a cell empty where no value is given.
- Report No.: IDL-003
- Date: 2026-11-09
- Project name: CivicFlow demo watermain
- Project no.: CF-DEMO-01
- Contract no.: C-DEMO-01
- Contractor: CivicFlow Demo Contracting
- Contract administrator: R. Singh
- Inspector: M. Chen
- Hours on site: 06:30 to 15:00
- Site Conditions:
  - Rain | 4 | Light rain | Wet | 1
- Contractor Resources:
  - Labour | Electrical crew | 2 | 
  - Equipment | Loader | 1 | Working
  - Equipment | Plate compactor | 1 | Idle
- Work Completed:
  - Placed granular base | Main St, 0+000 to 0+120 | CI-201 | 37.5 | t
- Materials Received:
  - 08:20 | Per delivery | DT-504 | CivicFlow Demo Supply | HDPE conduit 50 mm | PO-5004 | 40 | m | Yes | 
  -  | Daily total | DT-505, DT-510, DT-511 | CivicFlow Demo Supply | Granular base | PO-5005 | 37.5 | t | Yes | 3 trucks

Setting: slightly creased, lying on a desk.
```

## Prompt 4: save as IDL-004_2026-11-10.png

```text
Next log. Same layout and photo rules.

Use exactly these values, character for character. Leave a cell empty where no value is given.
- Report No.: IDL-004
- Date: 2026-11-10
- Project name: CivicFlow demo watermain
- Project no.: CF-DEMO-01
- Contract no.: C-DEMO-01
- Contractor: CivicFlow Demo Contracting
- Contract administrator: R. Singh
- Inspector: M. Chen
- Hours on site: 07:00 to 15:30
- Site Conditions:
  - Overcast | 5 | None | Damp | 0
- Contractor Resources:
  - Labour | Pipe crew | 4 | 
  - Equipment | Excavator 20 t | 1 | Working
- Work Completed:
  - Installed 150 mm gate valves | Main St, 0+060 to 0+240 | CI-110 | 8 | ea
- Materials Received:
  - 08:50 | Per delivery | DT-506 | CivicFlow Demo Supply | Gate valve 150 mm | PO-5006 | 8 | ea | Yes | 
  - 13:30 | Per delivery | DT-508 | CivicFlow Demo Supply | PVC pipe 150 mm | PO-5008 | 30 | m | Yes | 

Setting: held in a hand outdoors.
```

## Prompt 5: save as IDL-005_2026-11-11.png

```text
Next log. Same layout and photo rules.

Use exactly these values, character for character. Leave a cell empty where no value is given.
- Report No.: IDL-005
- Date: 2026-11-11
- Project name: CivicFlow demo watermain
- Project no.: CF-DEMO-01
- Contract no.: C-DEMO-01
- Contractor: CivicFlow Demo Contracting
- Contract administrator: R. Singh
- Inspector: M. Chen
- Hours on site: 07:30 to 14:30
- Site Conditions:
  - Sunny | 7 | None | Dry, firm | 0
- Contractor Resources:
  - Labour | Labourer | 3 | 
  - Equipment | Excavator 20 t | 1 | Idle
- Work Completed:
  - No installation; spacer load refused |  |  |  | 
- Materials Received:
  - 09:40 | Per delivery | DT-509 | CivicFlow Demo Supply | Concrete spacer | PO-5009 | 1,200 | ea | Rejected | Damaged spacers; load refused

Setting: on a site office table.
```
