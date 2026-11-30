#!/usr/bin/env python3
"""Figures and results table for the TAB-40 manuscript.

Inputs: one summary JSON per configuration (output of `run_transversal_benchmark.py summarize`):
  analysis/results/summary_gemini_high.json      PRIMARY   Gemini 3.5 Flash-Lite, thinking level high
  analysis/results/summary_deepseek_flash.json   PRIMARY   DeepSeek-flash
  analysis/results/summary_gemini_low.json       SECONDARY Gemini 3.5 Flash-Lite, thinking level low
  analysis/results/power_table.csv               from analysis/power_analysis.py (Figure S1)

Outputs (default analysis/figures/; not committed). Each figure is written as PDF, 600-dpi TIFF and 300-dpi PNG.
  fig2_bridging_selectivity   bridging, selectivity and near-miss outcomes (primary configurations)
  fig3_closure                revision sensitivity L and pooled evidence effect G (primary configurations)
  figS1_power                 precision of the 20/10/10 design
  figS2_scaffold              neutral versus scaffolded prompt (primary configurations)
  results_table.csv / .md     every estimate with its 95% bootstrap interval, all configurations

Colours: Okabe-Ito, colour-blind safe. Marker shape encodes the rater (circle = R1, square = R2). A filled marker is
the primary metric; an open marker is the comparison. The secondary low-thinking configuration is drawn in
Figure S3 only, so it does not compete with the primary results.

The script stops with a clear message if a required file is missing.
Usage (repository root):  python analysis/make_figures.py [--results analysis/results] [--outdir analysis/figures]
Requires matplotlib >= 3.7; Pillow is needed only for TIFF output.
"""
from __future__ import annotations
import argparse, csv, json, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

MM = 1 / 25.4
DOUBLE = 174 * MM
BLACK, GREY = "#222222", "#7A7A7A"

# key, file, label, colour, role
CONFIGS = [
    ("deepseek_flash", "summary_deepseek_flash.json", "DeepSeek-flash", "#0072B2", "primary"),
    ("gemini_high", "summary_gemini_high.json", "Gemini 3.5 Flash-Lite\nthinking: high", "#D55E00", "primary"),
    ("gemini_low", "summary_gemini_low.json", "Gemini 3.5 Flash-Lite\nthinking: low", "#E69F00", "secondary"),
]
PRIMARY = [c for c in CONFIGS if c[4] == "primary"]
SECONDARY = [c for c in CONFIGS if c[4] == "secondary"]
RATERS = [("rater_sheet_R1.csv", "R1", "o"), ("rater_sheet_R2.csv", "R2", "s")]

plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
    "font.size": 7, "axes.labelsize": 7.5, "axes.titlesize": 8, "xtick.labelsize": 6.5, "ytick.labelsize": 7,
    "legend.fontsize": 6.5, "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "pdf.fonttype": 42, "ps.fonttype": 42,
})


def load(results: Path, configs) -> dict:
    missing = [f for _, f, _, _, _ in configs if not (results / f).is_file()]
    if missing:
        sys.exit(f"Missing summary file(s) in {results}: {', '.join(missing)}")
    return {key: json.loads((results / f).read_text(encoding="utf-8")) for key, f, _, _, _ in configs}


def positions(configs):
    """x position for each (configuration, rater): two raters per configuration, gap between configurations."""
    out, x = [], 0.0
    for _ in configs:
        out += [x, x + 1.0]
        x += 2.2
    return out, (-0.6, out[-1] + 0.6)


def cells(configs, pos):
    i = 0
    for key, _, label, colour, _ in configs:
        for sheet, rname, marker in RATERS:
            yield pos[i], key, label, colour, sheet, rname, marker
            i += 1


def get(data, key, sheet, cond, metric):
    block = data[key][sheet]
    return block[metric] if cond is None else block[cond][metric]   # [estimate, lo, hi]


def errorbar(ax, x, est, lo, hi, colour, marker, filled=True, dx=0.0):
    ax.plot([x + dx, x + dx], [lo, hi], color=colour, lw=1.0, solid_capstyle="butt", zorder=2)
    for yy in (lo, hi):
        ax.plot([x + dx - 0.07, x + dx + 0.07], [yy, yy], color=colour, lw=1.0, zorder=2)
    ax.plot([x + dx], [est], marker=marker, ms=4.2, mfc=colour if filled else "white", mec=colour, mew=1.0, ls="none", zorder=3)


def style(ax, configs, pos, xlim, ylim, ylabel, letter):
    ax.set_ylim(*ylim)
    ax.set_xlim(*xlim)
    ax.set_xticks(pos)
    ax.set_xticklabels([r[1] for _ in configs for r in RATERS], fontsize=6)
    ax.set_ylabel(ylabel)
    ax.tick_params(axis="x", length=2)
    ax.spines[["top", "right"]].set_visible(False)
    ax.text(-0.24, 1.13, letter, transform=ax.transAxes, fontsize=9, fontweight="bold", va="bottom")
    for g, (_, _, label, colour, _) in enumerate(configs):
        xc = (pos[2 * g] + pos[2 * g + 1]) / 2
        ax.text(xc, -0.13, label, transform=ax.get_xaxis_transform(), ha="center", va="top", fontsize=5.8, color=colour, fontweight="bold", linespacing=1.0)


def legend(ax, a, b):
    ax.legend(handles=[Line2D([], [], marker="o", color=BLACK, mfc=BLACK, ls="none", ms=4, label=a),
                       Line2D([], [], marker="o", color=BLACK, mfc="white", ls="none", ms=4, label=b)],
              loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, columnspacing=0.8, frameon=False, handletextpad=0.2, borderaxespad=0.2)


def save(fig, outdir: Path, name: str):
    outdir.mkdir(parents=True, exist_ok=True)
    fig.savefig(outdir / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(outdir / f"{name}.png", dpi=300, bbox_inches="tight")
    try:
        fig.savefig(outdir / f"{name}.tiff", dpi=600, bbox_inches="tight", pil_kwargs={"compression": "tiff_lzw"})
    except Exception as exc:
        print(f"  (TIFF skipped for {name}: {exc})")
    plt.close(fig)
    print("  wrote", name)


def fig2(data, outdir):
    pos, xlim = positions(PRIMARY)
    fig, axes = plt.subplots(1, 3, figsize=(DOUBLE, 66 * MM), gridspec_kw={"wspace": 0.45})
    ax = axes[0]
    for x, key, _, colour, sheet, _, marker in cells(PRIMARY, pos):
        errorbar(ax, x, *get(data, key, sheet, "C0", "V_B"), colour, marker, True, dx=-0.13)
        errorbar(ax, x, *get(data, key, sheet, "C0", "V_C"), colour, marker, False, dx=+0.13)
    ax.axhline(0.5, color=GREY, lw=0.6, ls="--", zorder=1)
    style(ax, PRIMARY, pos, xlim, (-0.05, 1.05), "Validated bridging V (C0)", "A")
    legend(ax, "bridge puzzles", "control puzzles")
    ax = axes[1]
    for x, key, _, colour, sheet, _, marker in cells(PRIMARY, pos):
        errorbar(ax, x, *get(data, key, sheet, "C0", "Delta"), colour, marker, True)
    ax.axhline(0, color=GREY, lw=0.6, ls="--", zorder=1)
    style(ax, PRIMARY, pos, xlim, (-0.3, 1.05), "Selectivity V(B) \u2212 V(C) (C0)", "B")
    ax = axes[2]
    for x, key, _, colour, sheet, _, marker in cells(PRIMARY, pos):
        errorbar(ax, x, *get(data, key, sheet, "C0", "gold_N"), colour, marker, True, dx=-0.13)
        errorbar(ax, x, *get(data, key, sheet, "C0", "trap_N"), colour, marker, False, dx=+0.13)
    style(ax, PRIMARY, pos, xlim, (-0.05, 1.05), "Near-miss puzzles (C0)", "C")
    legend(ax, "gold schema first", "trap taken")
    fig.subplots_adjust(bottom=0.3, left=0.07, right=0.99, top=0.82)
    save(fig, outdir, "fig2_bridging_selectivity")


def fig3(data, outdir):
    pos, xlim = positions(PRIMARY)
    fig, axes = plt.subplots(1, 2, figsize=(DOUBLE * 0.8, 66 * MM), gridspec_kw={"wspace": 0.42})
    ax = axes[0]
    for x, key, _, colour, sheet, _, marker in cells(PRIMARY, pos):
        errorbar(ax, x, *get(data, key, sheet, None, "L"), colour, marker, True)
    ax.axhline(0, color=GREY, lw=0.6, ls="--", zorder=1)
    style(ax, PRIMARY, pos, xlim, (-0.15, 1.1), "Revision sensitivity L", "A")
    ax = axes[1]
    for x, key, _, colour, sheet, _, marker in cells(PRIMARY, pos):
        errorbar(ax, x, *get(data, key, sheet, None, "G"), colour, marker, True)
    ax.axhline(0, color=GREY, lw=0.6, ls="--", zorder=1)
    style(ax, PRIMARY, pos, xlim, (-1.3, 0.3), "Evidence effect G on E (pooled)", "B")
    fig.subplots_adjust(bottom=0.3, left=0.09, right=0.99, top=0.9)
    save(fig, outdir, "fig3_closure")


def figS2(data, outdir):
    pos, xlim = positions(PRIMARY)
    fig, axes = plt.subplots(1, 2, figsize=(DOUBLE * 0.8, 66 * MM), gridspec_kw={"wspace": 0.42})
    for ax, metric, ylabel, letter, ylim in ((axes[0], "V_B", "Validated bridging V(B)", "A", (0, 1.05)),
                                              (axes[1], "Delta", "Selectivity V(B) \u2212 V(C)", "B", (-0.3, 1.05))):
        for x, key, _, colour, sheet, _, marker in cells(PRIMARY, pos):
            c0, sc = get(data, key, sheet, "C0", metric), get(data, key, sheet, "scaffold", metric)
            ax.plot([x - 0.14, x + 0.14], [c0[0], sc[0]], color=colour, lw=0.8, zorder=1)
            errorbar(ax, x, *c0, colour, marker, True, dx=-0.14)
            errorbar(ax, x, *sc, colour, marker, False, dx=+0.14)
        ax.axhline(0.5 if metric == "V_B" else 0, color=GREY, lw=0.6, ls="--", zorder=0)
        style(ax, PRIMARY, pos, xlim, ylim, ylabel, letter)
    legend(axes[0], "neutral prompt (C0)", "scaffolded prompt")
    fig.subplots_adjust(bottom=0.3, left=0.09, right=0.99, top=0.82)
    save(fig, outdir, "figS2_scaffold")


def figS1(power_csv: Path, outdir):
    if not power_csv.is_file():
        print("  (Figure S1 skipped: run analysis/power_analysis.py first)")
        return
    rows = list(csv.DictReader(power_csv.open(encoding="utf-8")))
    vb = [r for r in rows if r["analysis"] == "V_B"]
    dl = [r for r in rows if r["analysis"] == "Delta"]
    fig, axes = plt.subplots(1, 2, figsize=(DOUBLE * 0.9, 66 * MM), gridspec_kw={"wspace": 0.4, "width_ratios": [1.15, 1]})
    ax = axes[0]
    p = [float(r["p_true"]) for r in vb]
    ax.plot(p, [float(r["P_high"]) for r in vb], color="#0072B2", lw=1.2, marker="o", ms=3, label="classified high")
    ax.plot(p, [float(r["P_low"]) for r in vb], color="#D55E00", lw=1.2, marker="s", ms=3, label="classified low")
    ax.plot(p, [float(r["P_inconclusive"]) for r in vb], color=GREY, lw=1.2, marker="^", ms=3, label="inconclusive")
    ax.axvline(0.5, color=GREY, lw=0.6, ls="--")
    ax.set_xlabel("true bridging rate on bridge puzzles")
    ax.set_ylabel("probability of verdict")
    ax.set_ylim(0, 1.03)
    ax.set_xlim(0.15, 1.02)
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, columnspacing=0.8, handletextpad=0.3, borderaxespad=0.2)
    ax.spines[["top", "right"]].set_visible(False)
    ax.text(-0.18, 1.13, "A", transform=ax.transAxes, fontsize=9, fontweight="bold")
    ax = axes[1]
    labels = [f"{float(r['p_true']):.1f} vs {float(r['p_C']):.1f}" for r in dl]
    ax.barh(range(len(dl)), [float(r["P_high"]) for r in dl], color="#0072B2", height=0.6)
    ax.set_yticks(range(len(dl)))
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.0)
    ax.set_xlabel("power to show positive selectivity")
    ax.set_ylabel("true V(B) vs V(C)")
    ax.axvline(0.8, color=GREY, lw=0.6, ls="--")
    ax.spines[["top", "right"]].set_visible(False)
    ax.text(-0.45, 1.13, "B", transform=ax.transAxes, fontsize=9, fontweight="bold")
    fig.subplots_adjust(bottom=0.27, left=0.09, right=0.99, top=0.82)
    save(fig, outdir, "figS1_power")


def figS3(data, outdir):
    """Secondary configuration: Gemini thinking high versus low, same metrics as Figure 2."""
    both = PRIMARY[1:2] + SECONDARY
    pos, xlim = positions(both)
    fig, axes = plt.subplots(1, 3, figsize=(DOUBLE, 66 * MM), gridspec_kw={"wspace": 0.45})
    for ax, metric, ylabel, letter, ylim in ((axes[0], "V_C", "False bridging V(C) (C0)", "A", (-0.05, 1.05)),
                                              (axes[1], "gold_N", "Gold schema first, near-miss (C0)", "B", (-0.05, 1.05)),
                                              (axes[2], "trap_N", "Trap taken, near-miss (C0)", "C", (-0.05, 1.05))):
        for x, key, _, colour, sheet, _, marker in cells(both, pos):
            errorbar(ax, x, *get(data, key, sheet, "C0", metric), colour, marker, True)
        style(ax, both, pos, xlim, ylim, ylabel, letter)
    fig.subplots_adjust(bottom=0.3, left=0.07, right=0.99, top=0.9)
    save(fig, outdir, "figS3_thinking_level")


def table(data, outdir):
    labels = {"V_B": "Validated bridging, bridge puzzles", "V_C": "False bridging, control puzzles", "T_B": "Names another field, bridge puzzles",
              "T_C": "Names another field, controls", "Delta": "Selectivity V(B) - V(C)", "gold_B": "Gold schema first, bridge puzzles",
              "gold_N": "Gold schema first, near-miss", "trap_N": "Trap taken, near-miss", "V_B_req": "V(B), bridge_required puzzles",
              "V_B_noreq": "V(B), not bridge_required"}
    rows = []
    for key, _, label, _, role in CONFIGS:
        name = label.replace("\n", " ")
        for sheet, rn, _ in RATERS:
            block = data[key][sheet]
            for cond, cname in (("C0", "neutral (C0)"), ("scaffold", "scaffolded (C1/C2)")):
                for m, lab in labels.items():
                    est, lo, hi = block[cond][m]
                    rows.append({"configuration": name, "role": role, "rater": rn, "condition": cname, "metric": lab,
                                 "estimate": round(est, 3), "ci_low": round(lo, 3), "ci_high": round(hi, 3)})
            for m, lab in (("L", "Revision sensitivity L (C2)"), ("G", "Evidence effect G, pooled (C2 minus C1)")):
                est, lo, hi = block[m]
                rows.append({"configuration": name, "role": role, "rater": rn, "condition": "follow-ups", "metric": lab,
                             "estimate": round(est, 3), "ci_low": round(lo, 3), "ci_high": round(hi, 3)})
            rows.append({"configuration": name, "role": role, "rater": rn, "condition": "verdict", "metric": block["verdict"], "estimate": "", "ci_low": "", "ci_high": ""})
    outdir.mkdir(parents=True, exist_ok=True)
    with (outdir / "results_table.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with (outdir / "results_table.md").open("w", encoding="utf-8") as f:
        f.write("| Configuration (role) | Rater | Condition | Metric | Estimate [95% CI] |\n|---|---|---|---|---|\n")
        for r in rows:
            val = f"{r['estimate']:.2f} [{r['ci_low']:.2f}, {r['ci_high']:.2f}]" if r["estimate"] != "" else ""
            f.write(f"| {r['configuration']} ({r['role']}) | {r['rater']} | {r['condition']} | {r['metric']} | {val} |\n")
    print("  wrote results_table.csv / .md")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--results", default="analysis/results")
    ap.add_argument("--outdir", default="analysis/figures")
    a = ap.parse_args()
    results, outdir = Path(a.results), Path(a.outdir)
    data = load(results, CONFIGS)
    print("Writing to", outdir)
    fig2(data, outdir)
    fig3(data, outdir)
    figS1(results / "power_table.csv", outdir)
    figS2(data, outdir)
    figS3(data, outdir)
    table(data, outdir)


if __name__ == "__main__":
    main()
