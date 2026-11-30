#!/usr/bin/env python3
"""Sampling-precision and power analysis behind the choice of 40 puzzles (20 B, 10 N, 10 C).

The unit of analysis is the PUZZLE (repetitions of one puzzle are not independent), so with one run per
puzzle the effective sample size is the number of puzzles. For a binary outcome the percentile bootstrap
over puzzles resamples Binomial(n, p_hat)/n, which is what is simulated here.

It reproduces the decision rule pre-registered at export (threshold 0.5, 95% percentile CI):
  V(B) is 'high' if its lower CI bound > 0.5, 'low' if its upper CI bound < 0.5, otherwise 'inconclusive'.
  Selectivity Delta = V(B) - V(C) is 'positive' if its lower CI bound > 0.

Usage (from the repository root):
  python analysis/power_analysis.py [--sims 4000] [--out analysis/results/power_table.csv]
Requires numpy.
"""
from __future__ import annotations
import argparse, csv
from pathlib import Path
import numpy as np

N_B, N_C = 20, 10          # bridge puzzles and control puzzles
THR, B = 0.5, 2000         # decision threshold; bootstrap resamples per simulated study


def classify_single(p_true: float, n: int, sims: int, rng) -> dict:
    k = rng.binomial(n, p_true, size=sims)
    draws = rng.binomial(n, (k / n)[:, None], size=(sims, B)) / n
    lo, hi = np.quantile(draws, 0.025, axis=1), np.quantile(draws, 0.975, axis=1)
    return {"p_true": p_true, "n": n, "P_high": float(np.mean(lo > THR)), "P_low": float(np.mean(hi < THR)),
            "P_inconclusive": float(np.mean((lo <= THR) & (hi >= THR))), "CI_halfwidth_mean": float(np.mean((hi - lo) / 2))}


def delta_power(pb: float, pc: float, sims: int, rng) -> float:
    kb, kc = rng.binomial(N_B, pb, size=sims), rng.binomial(N_C, pc, size=sims)
    db = rng.binomial(N_B, (kb / N_B)[:, None], size=(sims, B)) / N_B
    dc = rng.binomial(N_C, (kc / N_C)[:, None], size=(sims, B)) / N_C
    return float(np.mean(np.quantile(db - dc, 0.025, axis=1) > 0))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sims", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=20261126)
    ap.add_argument("--out", default="analysis/results/power_table.csv")
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    rows = []
    print(f"Decision rule applied to V(B): n_B = {N_B} puzzles, {a.sims} simulated studies")
    print(" p_true  P(high)  P(low)  P(inconclusive)  mean CI half-width")
    for p in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        r = classify_single(p, N_B, a.sims, rng)
        rows.append({"analysis": "V_B", **r})
        print(f"  {p:.1f}    {r['P_high']:.2f}     {r['P_low']:.2f}     {r['P_inconclusive']:.2f}              {r['CI_halfwidth_mean']:.2f}")
    print(f"\nSelectivity Delta = V(B) - V(C): P(lower CI bound > 0), n_B = {N_B}, n_C = {N_C}")
    for pb, pc in ((0.8, 0.0), (0.8, 0.1), (0.8, 0.2), (0.7, 0.2), (0.7, 0.3), (0.6, 0.3), (0.5, 0.3), (0.6, 0.5)):
        pw = delta_power(pb, pc, min(a.sims, 2000), rng)
        rows.append({"analysis": "Delta", "p_true": pb, "p_C": pc, "n": f"{N_B}/{N_C}", "P_high": pw})
        print(f"  V_B = {pb:.1f}, V_C = {pc:.1f}:  power {pw:.2f}")
    keys = ["analysis", "p_true", "p_C", "n", "P_high", "P_low", "P_inconclusive", "CI_halfwidth_mean"]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in keys})
    print("\nwritten:", a.out)


if __name__ == "__main__":
    main()
