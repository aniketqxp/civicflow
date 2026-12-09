"""Build the image-generation task for the inspector logs from the one source file.

    python -m eval.make_log_prompts            # writes handoff/gpt_log_images_task.md

Every value in the prompts is read from ground_truth_logs/inspector_logs.xlsx, so if the
source changes, rerun this and regenerate the images; nothing is typed by hand.
"""
from pathlib import Path

from eval.log_truth import ROOT, fmt_qty, load_logs

OUT = ROOT / "handoff" / "gpt_log_images_task.md"
SETTINGS = ["on a clipboard", "on a truck seat", "slightly creased, lying on a desk",
            "held in a hand outdoors", "on a site office table"]

LAYOUT = """Form layout (keep this exact layout for every log in this chat):
- Title: "INSPECTOR'S DAILY LOG"
- Header fields: Report No., Date, Project name, Project no., Contract no., Contractor, Contract administrator, Inspector, Hours on site
- Section "Site Conditions": Weather | Temperature (C) | Precipitation | Ground conditions | Weather delay (h)
- Table "Contractor Resources": Type | Trade / equipment | Count | Status
- Table "Work Completed": Description | Location | Contract item | Qty | Unit
- Table "Materials Received": Time | Entry type | Ticket No. | Supplier | Material | PO line | Qty | Unit | Inspected? | Remarks
- Inspector signature line at the bottom
- Do not add any other numbers, codes or dates"""

PHOTO = ("Photo rules: the whole page is in frame, taken roughly straight on, in focus, in decent light, "
         "with no glare over the text. Every value must be clearly readable.")


def row(*vals):
    return "  - " + " | ".join(str(v) for v in vals)


def prompt(log, first, setting):
    s = log["site"]
    lines = []
    if first:
        lines += ["Generate a realistic phone photo of a printed inspector's daily log for a general "
                  "contractor's construction project. All data is fictional. The form is filled in with "
                  "typed text; only the signature is handwritten. The page is printed in landscape.", "",
                  LAYOUT, "", PHOTO, ""]
    else:
        lines += ["Next log. Same layout and photo rules.", ""]
    lines += ["Use exactly these values, character for character. Leave a cell empty where no value is given.",
              f"- Report No.: {log['report_no']}",
              f"- Date: {log['log_date']}",
              f"- Project name: {log['project_name']}",
              f"- Project no.: {log['project_no']}",
              f"- Contract no.: {log['contract_no']}",
              f"- Contractor: {log['contractor']}",
              f"- Contract administrator: {log['contract_admin']}",
              f"- Inspector: {log['inspector']}",
              f"- Hours on site: {log['hours_from']} to {log['hours_to']}",
              "- Site Conditions:",
              row(s.get("weather", ""), s.get("temperature_c", ""), s.get("precipitation", ""),
                  s.get("ground", ""), s.get("weather_delay_h", "")),
              "- Contractor Resources:"]
    lines += [row(r["type"], r["name"], r["count"], r["status"]) for r in log["resources"]]
    lines += ["- Work Completed:"]
    lines += [row(w["description"], w["location"], w["contract_item"], fmt_qty(w["qty"]), w["unit"])
              for w in log["work"]]
    lines += ["- Materials Received:"]
    lines += [row(m["log_time"], m["entry_type"], m["ticket_nos"], m["supplier"], m["material"],
                  m["po_line"], fmt_qty(m["qty"]), m["unit"], m["inspected"], m["remarks"])
              for m in log["materials"]]
    lines += ["", f"Setting: {setting}."]
    return "\n".join(lines)


def build():
    logs = load_logs()
    names = [Path(l["image"]).name for l in logs]
    parts = [
        "# Task: generate 5 inspector log images in ChatGPT",
        "",
        "Open a NEW ChatGPT chat (image generation on). Send the prompts below one at a time, in order, "
        "in that same chat, so all five images share one form layout.",
        "",
        "After each image:",
        "1. Check every value in the image against the prompt, character for character. The ones that "
        "matter most: Report No., Date, Ticket No., Material, Qty, Unit, Inspected?.",
        "2. If any value is wrong, missing or unreadable, reply in the same chat: \"Regenerate this log. "
        "These values are wrong: <list them with the correct value>. Keep everything else the same.\" "
        "Try at most 3 times per log; if it is still wrong, keep the best one and note which values are off.",
        "3. Download the image as PNG and save it with the exact file name given for that prompt.",
        "",
        "When done, report: the 5 file names saved, and any values you could not get right.",
        "",
        "File names, in order: " + ", ".join(names),
        "",
    ]
    for i, log in enumerate(logs):
        parts += [f"## Prompt {i + 1}: save as {names[i]}", "", "```text",
                  prompt(log, i == 0, SETTINGS[i % len(SETTINGS)]), "```", ""]
    OUT.write_text("\n".join(parts), encoding="utf-8")
    return OUT


if __name__ == "__main__":
    print(build())
