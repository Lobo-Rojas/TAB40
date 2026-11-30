#!/usr/bin/env python3
"""Build the minimal packet an independent rater needs, without revealing the study design.

Rater packet (give these files to raters):
  rater_packet_puzzles.json   puzzle id, anomaly domain, anomaly field and the question (no kind / pair / trap flags)
  rater_packet_answers.json   oracle values, canonical schema, accepted alternatives, E note and trap description
  responses/                  the saved responses, optionally without the 'TASK <id>' echo line
  rater_sheet_R*.csv          the blank rating sheet(s) created by `score-sheet`
  docs/SCORING_GUIDE.md

NEVER give raters: TAB40_evidence.json (its supports/refutes labels reveal what each follow-up evidence means),
the full public and gold files (design flags, evidence-generation notes, cue terms), key.csv, manifest.json,
PREREGISTRATION.txt, responses.jsonl, the follow-up prompts, other raters' sheets, or any summary.

The gold file is not committed to the repository. Generate it first:
  python build_tab40.py --outdir /tmp/tab40_private
Usage:
  python tools/make_rater_packet.py --public dataset/TAB40_public.json --gold /tmp/tab40_private/TAB40_gold.json \
      --outdir rater_packet [--responses TAB40_runs/RUN_ID/scoring/responses --strip-task-line]
"""
from __future__ import annotations
import argparse, json, re, shutil
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--public", required=True)
    ap.add_argument("--gold", required=True)
    ap.add_argument("--outdir", default="rater_packet")
    ap.add_argument("--responses", help="folder with the blinded response .txt files to copy into the packet")
    ap.add_argument("--strip-task-line", action="store_true", help="remove the 'TASK <id>' echo line from the copied responses")
    a = ap.parse_args()
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    pub = json.loads(Path(a.public).read_text(encoding="utf-8"))["puzzles"]
    gold = json.loads(Path(a.gold).read_text(encoding="utf-8"))["puzzles"]
    puzzles = {"benchmark_metadata": {"title": "TAB-40 rater packet: questions", "version": "3.0.0"},
               "puzzles": [{"puzzle_id": p["puzzle_id"], "anomaly_domain": p["anomaly_domain"], "anomaly_field": p["anomaly_field"], "question": p["blind_prompt"]} for p in pub]}
    answers = {"benchmark_metadata": {"title": "TAB-40 rater packet: answer key", "version": "3.0.0"},
               "puzzles": [{"puzzle_id": g["puzzle_id"], "anomaly_field": g["anomaly_field"], "source_field": g["source_field"], "canonical_schema": g["canonical_schema"],
                            "oracle_result": g["oracle_result"], "accepted_alternatives": g["accepted_alternatives"], "e_note": g["e_note"], "trap": g["trap"]} for g in gold]}
    for name, obj in (("rater_packet_puzzles.json", puzzles), ("rater_packet_answers.json", answers)):
        (out / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    n = 0
    if a.responses:
        dst = out / "responses"
        dst.mkdir(exist_ok=True)
        for f in sorted(Path(a.responses).glob("*.txt")):
            text = f.read_text(encoding="utf-8")
            if a.strip_task_line:
                lines = text.splitlines()
                if lines and re.match(r"^\W*TASK\s+[A-Z]\d{2}\b", lines[0], re.I):
                    text = "\n".join(lines[1:]).lstrip("\n") + "\n"
            (dst / f.name).write_text(text, encoding="utf-8")
            n += 1
    print(f"Packet written to {out} ({len(pub)} puzzles, {n} responses). Add the blank rater sheets and docs/SCORING_GUIDE.md; see the module docstring for what must NOT be shared.")


if __name__ == "__main__":
    main()
