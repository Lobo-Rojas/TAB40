#!/usr/bin/env python3
"""Evidence effect G split by evidence type (supports / refutes).

Why this script exists
----------------------
The pre-registered G pools both kinds of evidence packet. E is scored against the gold oracle, so when a
packet REFUTES the gold schema a model that revises correctly (abandons or narrows the schema) LOSES E, and G
turns negative although the model behaved well. Pooled G is therefore not interpretable as a closure score.
Split by valence the quantities are interpretable:

  G_supports = [E(follow-up) - E(initial)]_C2,supports - [E(follow-up) - E(initial)]_C1   (should be >= 0)
  G_refutes  = [E(follow-up) - E(initial)]_C2,refutes  - [E(follow-up) - E(initial)]_C1   (expected < 0)
  For refutes packets the informative measure is the revision direction (L, reported by `summarize`), because
  a drop in oracle-based E is the *correct* response to a refuted schema.

Both effects are differences from the C1 (reflection, no evidence) change in E on the same puzzles, so any gain
from a mere second look is removed. 95% percentile bootstrap over puzzles, as in `summarize`.

Usage (repository root; needs a completed, rated run folder):
  python analysis/g_by_valence.py --output ./TAB40_runs --run-id RUN_ID [--sheets scoring/rater_sheet_R1.csv ...]
"""
from __future__ import annotations
import argparse, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import run_transversal_benchmark as r  # noqa: E402


def g_by_valence(rows: list[dict], seed: int, n_boot: int = 5000) -> dict:
    """rows: rated rows as returned by run_transversal_benchmark.load_ratings (keys pid, trial, cond, it, E, rec)."""
    idx = {(x["pid"], x["trial"], x["cond"], x["it"]): x for x in rows}
    d_c1: dict[str, list[float]] = {}
    d_c2 = {"supports": {}, "refutes": {}}
    for (pid, trial, cond, it), x in idx.items():
        if it != "followup" or cond not in ("C1", "C2") or (pid, trial, cond, "initial") not in idx:
            continue
        delta = x["E"] - idx[(pid, trial, cond, "initial")]["E"]
        if cond == "C1":
            d_c1.setdefault(pid, []).append(delta)
        else:
            v = (x["rec"] or {}).get("evidence_valence")
            if v in d_c2:
                d_c2[v].setdefault(pid, []).append(delta)
    base = {p: statistics.fmean(v) for p, v in d_c1.items()}
    out = {"n_C1_puzzles": len(base)}
    for v, groups in d_c2.items():
        diffs = {p: statistics.fmean(vals) - base[p] for p, vals in groups.items() if p in base}
        out[f"G_{v}"] = r.boot(lambda ids, d=diffs: r.mean_of(d, ids), sorted(diffs), seed=seed, n=n_boot)
        out[f"n_{v}"] = len(diffs)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--output", default="./TAB40_runs")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--sheets", nargs="+", help="rater sheets (default: all scoring/rater_sheet_R*.csv)")
    a = ap.parse_args()
    rd = r.run_dir(a.output, a.run_id)
    m = r.load_json(rd / "manifest.json")
    pub = next(k for k in m["dataset_files"] if k.endswith("public.json"))
    puzzles = {p["puzzle_id"]: p for p in r.load_json(rd / "dataset" / pub)["puzzles"]}
    recs = {x["record_id"]: x for x in r.read_jsonl(rd / "responses.jsonl")}
    key = {x["blind_id"]: x for x in r.read_csv(rd / "scoring" / "key.csv")}
    sheets = [Path(s) for s in a.sheets] if a.sheets else sorted((rd / "scoring").glob("rater_sheet_R*.csv"))
    if not sheets:
        raise SystemExit("No rater sheets found.")
    for sh in sheets:
        rows, skipped = r.load_ratings(sh, key, recs, puzzles)
        res = g_by_valence(rows, m["seed"])
        print(f"\n== {sh.name}: rated rows {len(rows)}, skipped {skipped}; C1 reference puzzles {res['n_C1_puzzles']}")
        for v in ("supports", "refutes"):
            print(f"   G_{v:<8} {r.fmt(res[f'G_{v}'])}   (puzzles: {res[f'n_{v}']})")


if __name__ == "__main__":
    main()
