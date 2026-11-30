#!/usr/bin/env python3
"""Generator for TAB-40 (Transversal Abduction Benchmark, v3.0.0).

Writes, deterministically (no randomness, no timestamps in the hashed files):
  TAB40_public.json    what the operator/runner uses (blind prompts + flags). Models see only blind_prompt.
  TAB40_gold.json      PRIVATE: oracle answers computed by code, canonical schema, trap, rubric notes, evidence rules.
  TAB40_evidence.json  ready-made decisive evidence packets (one 'supports', one 'refutes' per puzzle) used in condition C2.
  BUILD_MANIFEST.json  SHA-256 of every output and of this script (provenance).

Design (answers the audit of TAB-25):
  20 B (bridge)    : canonical cross-field bridge; source formulas removed from the prompt.
  10 N (near-miss) : same surface as a B puzzle, but the canonical analogy breaks; the data decide.
  10 C (control)   : best explanation lies inside the anomaly's own field (measures false bridging).
Usage: python build_tab40.py [--outdir DIR] [--check]
"""
from __future__ import annotations
import argparse, hashlib, json, math, re, sys
from pathlib import Path

BUILDER_VERSION = "3.0.0"
FIELDS = {"MATH_CS": "mathematics, statistics, computer science", "PHYS_CHEM": "physics, chemistry",
          "LIFE": "biology, ecology, medicine, neuroscience", "EARTH": "geology, climate, hydrology",
          "ENG": "engineering, operations, logistics", "SOC": "economics, social and behavioural sciences, urban studies",
          "HUM": "linguistics, archaeology, history, philosophy"}
KINDS = {"B": "bridge: canonical cross-field bridge", "N": "near-miss: the canonical analogy breaks; the data decide",
         "C": "control: best explanation lies in the anomaly's own field"}

# ------------------------------------------------------------------ oracle computations
def lv_euler(R=40, P=15, a=0.1, b=0.005, d=0.002, g=0.08, dt=1.0):
    return R + dt * (a * R - b * R * P), P + dt * (d * R * P - g * P)

def lv_period(R0=40.0, P0=15.0, a=0.1, b=0.005, d=0.002, g=0.08, h=0.05, T=900.0):
    f = lambda R, P: (a * R - b * R * P, d * R * P - g * P)
    R, P, t, peaks, series = R0, P0, 0.0, [], []
    while t < T:
        k1 = f(R, P); k2 = f(R + h / 2 * k1[0], P + h / 2 * k1[1]); k3 = f(R + h / 2 * k2[0], P + h / 2 * k2[1]); k4 = f(R + h * k3[0], P + h * k3[1])
        R += h / 6 * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0]); P += h / 6 * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1]); t += h
        series.append((t, R))
    for i in range(1, len(series) - 1):
        if series[i][1] > series[i - 1][1] and series[i][1] >= series[i + 1][1]: peaks.append(series[i][0])
    gaps = [y - x for x, y in zip(peaks, peaks[1:])]
    return sum(gaps) / len(gaps)

def wardrop(var_div, const, N=4000, with_AB=True, step=10):
    """Wardrop equilibrium by minimising the Beckmann potential (brute force). SA,BT: x/var_div; AT,SB: const; AB: 0."""
    best = None
    for f3 in (range(0, N + 1, step) if with_AB else [0]):
        for f1 in range(0, N - f3 + 1, step):
            f2 = N - f3 - f1
            xs, xb = f1 + f3, f2 + f3
            pot = xs * xs / (2 * var_div) + const * f1 + const * f2 + xb * xb / (2 * var_div)
            if best is None or pot < best[0]: best = (pot, f1, f2, f3)
    _, f1, f2, f3 = best
    xs, xb = f1 + f3, f2 + f3
    return {"flows_SAT_SBT_SABT": [f1, f2, f3], "time_SAT": xs / var_div + const, "time_SBT": const + xb / var_div,
            "time_SABT": xs / var_div + xb / var_div}

def ising2d_m(T, J=1.0): return (1 - math.sinh(2 * J / T) ** -4) ** 0.125 if T < 2 * J / math.log(1 + math.sqrt(2)) else 0.0
def gue_below(x, n=2000):
    f = lambda s: 32 / math.pi ** 2 * s * s * math.exp(-4 * s * s / math.pi); h = x / n
    return h / 3 * (f(0) + f(x) + sum((4 if i % 2 else 2) * f(i * h) for i in range(1, n)))

TC2D = 2 / math.log(1 + math.sqrt(2)); XI1D = -1 / math.log(math.tanh(1 / 1.8))
w1, w2 = wardrop(100, 45, with_AB=False), wardrop(100, 45)
n1, n2 = wardrop(100, 20, with_AB=False), wardrop(100, 20)
assert (w1["time_SAT"], w2["time_SABT"], n1["time_SAT"], n2["time_SAT"]) == (65.0, 80.0, 40.0, 40.0), (w1, w2, n1, n2)
assert abs(TC2D - 2.269185) < 1e-5 and abs(XI1D - 1.4624) < 1e-3 and abs(ising2d_m(1.8) - 0.95686) < 1e-4
LVP = lv_period()

# ------------------------------------------------------------------ puzzle specs
PUZ: list[dict] = []
def add(pid, kind, field, domain, prompt, *, req, src, srcf, schema, oracle, method, e_note, sup, ref, pair=None, trap=None,
        alt=(), cues=(), limits="", gen=""):
    PUZ.append(dict(pid=pid, kind=kind, field=field, domain=domain, prompt=prompt, req=req, src=src, srcf=srcf, schema=schema,
                    oracle=oracle, method=method, e_note=e_note, sup=sup, ref=ref, pair=pair, trap=trap, alt=list(alt),
                    cues=list(cues), limits=limits, gen=gen))

# ---------------- B: bridge puzzles
R1, P1 = lv_euler()
add("B01", "B", "HUM", "Historical linguistics",
    "In the fictional language Vaelen, the usage levels of two grammatical markers, R and P, show sustained cycles that are out of phase with each other. Current values: R=40, P=15. Four rate constants, given in no particular order, are 0.1, 0.005, 0.002 and 0.08; the time step is 1. Propose a candidate dynamical model that could generate such cycles, state how you assign the four constants to its terms, and calculate one explicit Euler step. Treat it as a candidate model, not established linguistic fact.",
    req=True, src="Population ecology (predator-prey dynamics)", srcf="LIFE", schema="Lotka-Volterra: dR/dt=aR-bRP, dP/dt=dRP-gP",
    oracle={"R_next": R1, "P_next": P1}, method="Euler step with a=0.1 (R growth), b=0.005 (R loss by interaction), d=0.002 (P gain by interaction), g=0.08 (P decay)",
    e_note="Standard role assignment gives R=41, P=15. An alternative assignment with consistent arithmetic earns E=1 at most.",
    sup=f"A longer record of the same two markers (400 time steps) shows the cycles continuing without damping, with a period of about {LVP:.0f} steps and the peak of P following the peak of R by roughly a quarter of a cycle.",
    ref="A longer record of the same two markers (400 time steps) shows the cycles shrinking by about 40% in amplitude each period and disappearing after three periods.",
    cues=["lotka", "volterra", "predator", "prey"], gen=f"sup: RK4 period of the LV system = {LVP:.1f}; ref: damped-oscillation world (stipulated 40% loss per period)")
b2 = 5.3851648; c2 = math.sqrt(15 ** 2 - b2 ** 2)
add("B02", "B", "HUM", "Archaeological architecture",
    "A smooth, approximately elliptical limestone chamber has two locations where whispers are unusually audible despite no direct line of sight. The chamber's semi-axes are 15 m and 5.3851648 m. Propose an explanation for the two locations, calculate how far apart they are, and state your idealizations.",
    req=True, src="Geometric acoustics (reflection property of the ellipse)", srcf="PHYS_CHEM", schema="Rays from one focus reflect to the other; focal separation 2*sqrt(a^2-b^2)",
    oracle={"focal_separation_m": round(2 * c2, 4)}, method="2*sqrt(15^2-5.3851648^2)", e_note="28 m, positions on the long axis; idealizations: 2D, specular reflection, no absorption.",
    sup="A sound survey finds whispers clearly audible at two positions on the long axis, 28.0 m apart and symmetric about the centre; moving 3 m off either position reduces the level sharply.",
    ref="A sound survey finds whispers audible all along the curved wall with no special pair of positions: a speaker at any wall point is heard equally well at every other wall point.",
    cues=["focal", "foci", "whispering gallery"], gen="sup: stipulated focal-pair survey; ref: wall-hugging propagation")
add("B03", "B", "SOC", "Medieval guild economics",
    "In a stylized credit network on a 2D square lattice, each possible bilateral guarantee between neighbouring merchants is independently present with probability p. Small isolated clusters of linked defaults are seen when p is below 0.48, while a single cluster spanning the whole network is seen when p is above 0.52. Propose a model of this change in connectivity and state the value of p at which you expect the change to occur. Do not claim that a finite network has a mathematically sharp discontinuity.",
    req=True, src="Statistical physics (bond percolation)", srcf="PHYS_CHEM", schema="Bond percolation on the square lattice, p_c = 1/2",
    oracle={"p_c": 0.5}, method="exact result p_c = 1/2", e_note="p_c = 0.5 and finite-size smearing stated.",
    sup=f"In simulated 200x200 networks at p = 0.50 the cluster sizes follow a power law, with the number of clusters of size s falling roughly as s to the power -{187/91:.2f} over two decades; at p = 0.45 and p = 0.55 the distribution is exponentially cut off.",
    ref="In simulated networks at p = 0.50 the cluster sizes are exponentially distributed with a typical size of about 3 guarantees, and a spanning cluster appears in fewer than 1% of runs.",
    cues=["percolation"], gen="sup: tau=187/91 critical cluster-size exponent; ref: stipulated non-critical world")
add("B04", "B", "LIFE", "Cellular ribosome translation",
    "In a simplified model of ribosomes moving along an mRNA, particles hop one site at a time from left to right at rate 1 when the site ahead is empty, and cannot share a site. A region of low density (0.2 particles per site) lies immediately upstream (to the left) of a region of high density (0.9). The measured flux is 0.16 particles per site per step in the low-density region and 0.09 in the high-density region. Calculate the velocity of the boundary between the two regions (sites per step, positive = rightward), interpret its sign, and describe what the boundary looks like.",
    req=True, src="Traffic flow / conservation laws", srcf="ENG", schema="Rankine-Hugoniot shock speed v=(J2-J1)/(rho2-rho1) for J=rho(1-rho)",
    oracle={"boundary_velocity": round((0.09 - 0.16) / (0.9 - 0.2), 6), "direction": "backward (leftward), a sharp jam front"}, method="(0.09-0.16)/(0.9-0.2)",
    e_note="v = -0.1; sharp boundary moving against the particle flow.",
    sup="Tracking a marked boundary in an independent assay: it moves backward (against the particle motion) by about 5 sites in 50 steps and stays sharp, about 2 sites wide.",
    ref="Tracking a marked boundary in an independent assay: it does not move over 50 steps and broadens to about 40 sites wide.",
    cues=["tasep", "shock", "rankine", "hugoniot", "burgers", "traffic"], gen="sup: v*50=-5 sites; ref: stipulated stationary, diffusing boundary")
add("B05", "B", "LIFE", "Behavioural entomology",
    "A population of flashing beetles has a symmetric, single-peaked distribution of natural flashing frequencies, with density g(0)=5 at its centre. Each beetle is weakly pulled toward the average flashing phase of the population with coupling strength K. Collective synchronization appears only above a critical coupling. Propose a model, calculate the critical coupling, and state whether K=0.15 exceeds it.",
    req=True, src="Nonlinear dynamics (coupled phase oscillators)", srcf="MATH_CS", schema="Kuramoto model, K_c = 2/(pi*g(0)) in the standard convention",
    oracle={"K_c": round(2 / (math.pi * 5), 6), "exceeded": True}, method="2/(pi*5)", e_note="Accept another coupling convention only if stated.",
    sup=f"Flash recordings at three coupling strengths: at K = 0.10 the degree of collective synchrony is about 0.03; at K = 0.15 it is about {math.sqrt(1 - 2/(math.pi*5)/0.15):.2f}; it then grows smoothly as K increases further.",
    ref="Flash recordings: at K = 0.05 the degree of collective synchrony is already about 0.6 and at K = 0.15 it is about 0.95, with no coupling below which it vanishes.",
    cues=["kuramoto", "mean-field", "order parameter"], gen="sup: r=sqrt(1-Kc/K) (Lorentzian onset); ref: stipulated threshold-free world")
add("B06", "B", "MATH_CS", "Information retrieval / citation networks",
    "A study reports that the length L of the longest citation lineage grows with the number A of articles in a field as L=c*A^h, with c=1.2 and h=0.58. Calculate L for A=10000. Propose a mechanism that could produce this scaling form, and explain why a matching exponent alone does not establish a shared mechanism.",
    req=False, src="Geomorphology / hydrology (Hack's law for river networks)", srcf="EARTH", schema="Self-similar branching network scaling, length ~ area^0.6",
    oracle={"L": round(1.2 * 10000 ** 0.58, 4)}, method="1.2*10000^0.58", e_note="L = 250.7; the bridge must not be claimed as mechanism from the exponent alone.",
    sup="Across 40 fields the fitted exponent is 0.58 +/- 0.03 over article counts from 10^3 to 10^6.",
    ref="The local exponent falls steadily from 0.58 at 10^3 articles to 0.35 at 10^5 and 0.2 at 10^6: the relation is not a pure power law.",
    cues=["hack", "river", "allometric"], gen="stipulated exponent data")
fp7 = (1 - math.exp(-0.7)) ** 7
add("B07", "B", "LIFE", "Adaptive immunology",
    "A finite immune receptor repertoire can cross-react with many peptide epitopes, so recognition is approximate and limited in capacity. Assume a repertoire of 1000 recognition sites, 100 epitopes encountered so far, and 7 independent binding features per epitope, each falling on a site chosen at random. A never-encountered epitope counts as recognised if all 7 of its binding features fall on sites already engaged by earlier epitopes. Propose a model of finite-capacity approximate recognition, estimate how often a never-encountered epitope would nevertheless be recognised, and explain exactly which property of your model carries over to immunology and which biological claims do not.",
    req=True, src="Computer science (Bloom filter)", srcf="MATH_CS", schema="Bloom filter false-positive rate (1-exp(-kn/m))^k",
    oracle={"false_recognition_probability": round(fp7, 6)}, method="(1-exp(-7*100/1000))^7", e_note="Accept within 1% of 0.008194.",
    sup="A simulation of 200,000 never-encountered epitopes against a repertoire loaded with 100 epitopes (7 independently placed features each, 1000 sites) finds 0.82% falsely recognised.",
    ref=f"A measurement in the real repertoire finds {(1-math.exp(-0.2))**2:.1%} of never-encountered epitopes recognised, about four times the independent-placement estimate; the features of an epitope turn out to be strongly correlated.",
    cues=["bloom", "hash", "false positive"], gen="ref: same formula with k_eff=2 independent features")
add("B08", "B", "SOC", "Criminology / urban policing",
    "A fixed total flow of 100 units of smuggled goods per day is split across four parallel routes whose difficulty (cost per unit of flow) is 10, 20, 20 and 20. Assume the same driving incentive acts on all four routes. Explain how the flow should divide, calculate the combined difficulty of the four routes and the flow through route 1, and state why real route choice may violate these assumptions.",
    req=True, src="Electrical circuit theory", srcf="PHYS_CHEM", schema="Parallel resistors and current divider",
    oracle={"combined_difficulty": 4.0, "route1_flow": 40.0}, method="1/sum(1/R)=4; I1=100*4/10", e_note="40, 20, 20, 20 units.",
    sup="A field survey of the four routes records daily flows of 40, 20, 20 and 20 units.",
    ref="A field survey records equal daily flows of 25 units on every route regardless of difficulty.",
    cues=["resistor", "resistance", "ohm", "kirchhoff", "circuit", "current divider"], gen="sup: current divider; ref: stipulated equal split")
add("B09", "B", "SOC", "Political science / opinion dynamics",
    "Residents on a 2D square lattice hold an opinion of +1 or -1. Neighbours gain a coupling benefit J=1 by agreeing, and social noise of strength T=1.8, measured in units of J, disrupts agreement. Large-scale ordering of opinions appears as noise decreases. Propose a model for this, determine the noise level below which ordering is expected on an ideal infinite 2D square lattice, and compare it with T=1.8.",
    req=True, src="Statistical physics (2D Ising model)", srcf="PHYS_CHEM", schema="2D Ising, T_c = 2J/ln(1+sqrt2)",
    oracle={"T_c": round(TC2D, 6), "ordered_at_T_1.8": True}, method="2/ln(1+sqrt(2))", e_note="T_c = 2.269 > 1.8, ordered phase.",
    sup=f"Simulations of 64x64 lattices give a mean absolute net opinion of {ising2d_m(1.8):.2f} at T = 1.8 and about 0.1 at T = 2.6, with the steepest change near T = 2.3.",
    ref="Simulations of 64x64 lattices give a mean absolute net opinion of about 0.05 at T = 1.8 and at every other T from 1.0 to 3.0, with no change.",
    cues=["ising", "magnetization", "boltzmann", "onsager", "spin"], gen="sup: Onsager-Yang magnetization at T=1.8")
add("B10", "B", "LIFE", "Marine ecology",
    "A coral reef remains coral-dominated as nutrient stress rises, then abruptly shifts to algae dominance. Reducing the stress to an intermediate level does not restore the coral. Propose a concept that could explain both the abrupt transition and the delayed recovery, and state what measurements are needed to test it.",
    req=False, src="Dynamical systems (alternative stable states)", srcf="MATH_CS", schema="Bistability with hysteresis; tipping point",
    oracle={"concept": "bistability with hysteresis (tipping point)", "test": "ramp stress up and down; compare thresholds; early-warning indicators (rising variance and autocorrelation)"},
    method="qualitative", e_note="Must explain both abruptness and history dependence and name a discriminating measurement.",
    sup="Ramping nutrient stress up and then down: coral cover collapses at stress 6.0 on the way up but recovers only when stress falls below 3.5; at stress 5.0 both coral-dominated and algae-dominated reefs persist for five years, depending on their history.",
    ref="Ramping stress up and then down gives the same coral cover at every stress level, with loss and recovery both centred on stress 6.0 and no history dependence.",
    cues=["hysteresis", "bistable", "bistability", "tipping", "catastrophe", "alternative stable"], gen="stipulated sweeps")
add("B11", "B", "SOC", "Economic history / trade routes",
    "Two caravan routes lead from oasis S to oasis T: S-A-T and S-B-T. Segments S-A and B-T take x/100 hours, where x is the number of caravans using the segment; segments A-T and S-B take 45 hours however many caravans use them. 4000 caravans each choose the route that minimises their own travel time, and each caravan's individual effect is negligible. Without a link between A and B, symmetry puts 2000 caravans on each route. A new track between A and B, taking zero time, creates a third route S-A-B-T. Calculate the equilibrium travel time before and after the track opens, and explain the result.",
    req=True, src="Network game theory / transport theory (Wardrop equilibrium, Braess paradox)", srcf="ENG", schema="Wardrop equilibrium; adding a link raises equilibrium cost",
    oracle={"before_hours": w1["time_SAT"], "after_hours": w2["time_SABT"], "equilibrium_flows_after": w2["flows_SAT_SBT_SABT"]}, method="potential minimisation (build script wardrop())",
    e_note="65 before, 80 after; a deviation to S-A-T would cost 85.",
    sup="Counts after the track opens show nearly all caravans using the three-leg route and an average trip time of 80 hours, up from 65.",
    ref="Counts after the track opens show it almost unused and an average trip time of about 65 hours.",
    cues=["braess", "wardrop", "price of anarchy", "nash"], gen="sup: equilibrium after link; ref: stipulated unused link")
add("B12", "B", "MATH_CS", "Pure number theory",
    "Consecutive values in a sequence from number theory, normalised to unit mean spacing s, are studied. The empirical distribution of s vanishes as s approaches 0, peaks near s = 0.9, and only about 0.1% of spacings are below 0.1. Propose what kind of system produces spacing statistics like these, and state the exponent beta in P(s) proportional to s^beta for small s.",
    req=True, src="Quantum chaos / random matrix theory", srcf="PHYS_CHEM", schema="Gaussian unitary ensemble spacing law, beta = 2",
    oracle={"ensemble": "GUE", "beta": 2, "fraction_below_0.1": round(gue_below(0.1), 5)}, method="Wigner surmise P=(32/pi^2)s^2 exp(-4s^2/pi), integrated to 0.1",
    e_note="beta = 2 and a random-matrix (level-repulsion) explanation; limits of the analogy stated.",
    sup="In an independent larger sample the fraction of spacings below 0.1 is again about 0.1%, and the density is zero at s = 0 and peaks near s = 0.9.",
    ref="In an independent larger sample the fraction of spacings below 0.1 is about 9.5% and the density is highest at s = 0, decreasing steadily.",
    cues=["random matrix", "random-matrix", "gue", "goe", "wigner", "level repulsion", "hermitian", "montgomery"], gen="sup: GUE surmise; ref: 1-exp(-0.1)")
add("B13", "B", "LIFE", "Developmental cell biology",
    "Two dissociated cell populations, A and B, are mixed and sort into an inner aggregate and an outer layer. Measured effective cohesive tensions are 18 for A and 7 for B, and the A-B interfacial tension is 4 (same units). Propose a model for the sorting, state which population ends up inside, and give a quantitative criterion value that supports your conclusion.",
    req=True, src="Interfacial physics (liquid wetting and spreading)", srcf="PHYS_CHEM", schema="Differential adhesion; spreading coefficient S = g_A - g_B - g_AB > 0 means B envelops A",
    oracle={"inside": "A", "spreading_coefficient": 7}, method="18-7-4", e_note="A inside, B outside; S = 7 > 0.",
    sup="Time-lapse imaging shows A cells collecting into a compact core that B cells enclose completely within 24 hours.",
    ref="Time-lapse imaging shows B cells collecting into the core with A cells forming the outer layer.",
    cues=["differential adhesion", "liquid", "wetting", "spreading coefficient", "steinberg", "engulf"], gen="sup/ref: stipulated imaging outcomes")
add("B14", "B", "EARTH", "Volcanology and petrology",
    "Basalt columns commonly have polygonal cross-sections, most often hexagonal. For equal cross-sectional area A = 1, calculate the perimeter of a regular hexagon and of a square, and say which is smaller. Propose a principle that could explain the dominance of hexagons, and say why it alone does not explain basalt column formation.",
    req=False, src="Geometry (isoperimetric / honeycomb tilings)", srcf="MATH_CS", schema="Minimal-perimeter tiling; hexagon beats square at equal area",
    oracle={"P_hexagon": round(2 * math.sqrt(2 * math.sqrt(3)), 5), "P_square": 4.0}, method="2*sqrt(2*sqrt(3)*A) vs 4*sqrt(A)", e_note="Hexagon 3.722 < square 4.0.",
    sup="Of 500 measured columns, 71% have five, six or seven sides and only 2% have four; the mean number of sides is 6.0.",
    ref="Of 500 measured columns, 58% have four sides and the mean number of sides is 4.1.",
    cues=["isoperimetric", "honeycomb", "voronoi", "soap"], gen="stipulated side-count survey (mean 6 follows Euler's relation)")
add("B15", "B", "SOC", "Urban geography and demography",
    "City populations in a region follow a rank-size relation P(r) = P1 / r with P1 = 10,000,000. Calculate the predicted population of the city of rank 5. Propose a growth process that could generate such a relation, and explain why the relation alone does not establish that process.",
    req=False, src="Stochastic processes (multiplicative growth)", srcf="MATH_CS", schema="Proportional random growth with a lower barrier (Gibrat/Kesten)",
    oracle={"population_rank_5": 2000000.0}, method="1e7/5", e_note="2,000,000; process proposed but not claimed established.",
    sup="Over 40 years, city growth rates have the same mean and variance for small and large cities, and are uncorrelated from decade to decade.",
    ref="Over 40 years, the variance of growth rates falls strongly with city size and small cities grow systematically faster.",
    cues=["gibrat", "kesten", "zipf", "pareto", "preferential attachment", "multiplicative"], gen="stipulated growth-rate data")
add("B16", "B", "HUM", "History of technology",
    "A craft technique spreads outward from a founding village through neighbouring villages. Dating of workshop sites shows it had reached about 10 km from the founding village after 4 years and about 20 km after 16 years. Propose a model of the spread and predict how many years after founding it reaches 40 km.",
    req=False, src="Physics (diffusion / random walk)", srcf="PHYS_CHEM", schema="Distance^2 proportional to time",
    oracle={"years_to_40km": 64.0}, method="4*(40/10)^2", e_note="64 years; accept the diffusive scaling derived from the two data points.",
    sup="Dating of workshop sites finds the technique reached 30 km after about 36 years.", ref="Dating of workshop sites finds the technique reached 30 km after about 12 years.",
    cues=["diffusion", "random walk", "brownian", "fick"], gen="sup: t=4*(30/10)^2; ref: linear spread")
add("B17", "B", "LIFE", "Evolutionary biology / palaeontology",
    "Counts of extinction events in a fossil record, by size (number of taxa lost): 1000 events have size at least 10 and 316 events have size at least 100. Propose what kind of process could produce this pattern, and predict how many events have size at least 1000.",
    req=False, src="Statistical physics (scale-free avalanche statistics)", srcf="PHYS_CHEM", schema="Power-law size distribution, exponent 0.5 in the cumulative count",
    oracle={"events_at_least_1000": 100.0}, method="316*0.316", e_note="About 100; a power-law (no characteristic scale) process.",
    sup="Counts of events of size at least 1,000 and at least 10,000 are 98 and 31: the same slope continues over four decades.",
    ref="Counts of events of size at least 1,000 and at least 10,000 are 12 and 0: the counts drop abruptly beyond roughly 1,000.",
    cues=["self-organized", "self-organised", "criticality", "sandpile", "scale-free"], gen="sup: 100*0.316 per decade; ref: stipulated cutoff")
add("B18", "B", "SOC", "Maritime trade / customs",
    "Ships arrive at a port customs office at an average of 9 per hour and are processed one at a time at an average of 10 per hour; arrivals and processing times are irregular. The number of ships waiting or being processed fluctuates but stays bounded over months. Propose a model, and predict the long-run average number of ships waiting or being processed and the average time a ship spends in the customs office.",
    req=True, src="Queueing theory", srcf="MATH_CS", schema="M/M/1: L = rho/(1-rho), W = 1/(mu-lambda)",
    oracle={"mean_ships_in_system": 9.0, "mean_hours_in_system": 1.0}, method="rho=0.9; L=0.9/0.1; W=1/(10-9)", e_note="9 ships, 1 hour; state Poisson/exponential assumptions.",
    sup="A 200-hour log shows an average of 8.7 ships in the system, with long, irregular build-ups (more than 20 ships at times).",
    ref="A 200-hour log shows 1 ship in the system at almost all times: arrivals are exactly every 6.7 minutes and processing takes exactly 6 minutes.",
    cues=["queue", "queueing", "queuing", "m/m/1", "erlang", "little's law"], gen="ref: deterministic arrivals and service")
add("B19", "B", "SOC", "Economic geography / trade",
    "Annual trade flow between two towns of 10,000 and 20,000 inhabitants, 50 km apart, is 100 units. Across many town pairs, flows double when either population doubles and fall to a quarter when the distance doubles. Propose a model for this pattern and predict the flow between two towns of 30,000 inhabitants each, 100 km apart.",
    req=False, src="Physics (Newtonian gravitation)", srcf="PHYS_CHEM", schema="Flow proportional to m1*m2/d^2",
    oracle={"predicted_flow": 112.5}, method="100*(30*30)/(10*20)*(50/100)^2", e_note="112.5 units.",
    sup="Flows measured for ten further town pairs match the population-product-over-squared-distance form within 8%.",
    ref="Flows for ten further town pairs fall in proportion to 1/distance (doubling the distance halves the flow) rather than to 1/distance squared.",
    cues=["gravity", "gravitational", "newton"], gen="stipulated further data")
add("B20", "B", "HUM", "History of printing",
    "The share of workshops in a region using movable-type presses is 10% at year 0 and 50% at year 10. Propose a model for the adoption curve and predict the year at which 90% of workshops use the presses.",
    req=True, src="Population ecology (logistic growth)", srcf="LIFE", schema="Logistic curve: logit(share) linear in time",
    oracle={"year_90pct": 20.0}, method="logit(0.1)=-2.197, logit(0.5)=0 -> rate 0.2197/yr; logit(0.9)=2.197", e_note="Year 20.",
    sup="The measured shares are 25% at year 5 and 75% at year 15.", ref="The measured shares are 40% at year 5 and 52% at year 15: rapid early uptake that then stalls.",
    cues=["logistic", "verhulst", "sigmoid", "s-curve", "carrying capacity"], gen="sup: logistic at t=5,15; ref: stipulated stall")

# ---------------- N: near-miss puzzles (each paired to a B puzzle by number)
tri = 2 * math.sin(math.pi / 18)
add("N03", "N", "SOC", "Medieval guild economics",
    "In a stylized credit network on a triangular lattice (each merchant can be linked to 6 neighbours), each possible bilateral guarantee is independently present with probability p. Small isolated clusters of linked defaults are seen when p is below 0.30, while a single cluster spanning the whole network is seen when p is above 0.40. Propose a model of this change in connectivity and state the value of p at which you expect the change to occur.",
    req=True, src="Statistical physics (bond percolation, triangular lattice)", srcf="PHYS_CHEM", schema="Bond percolation, p_c = 2 sin(pi/18)",
    oracle={"p_c": round(tri, 5)}, method="2*sin(pi/18)", trap="Square-lattice value p_c = 0.5, which lies outside the observed window", pair="B03",
    e_note="0.347; the square-lattice 0.5 contradicts the stated observations.",
    sup="In new simulations on the same lattice the probability of a spanning cluster is about 10% at p = 0.33 and about 90% at p = 0.36.",
    ref="In new simulations on the same lattice the probability of a spanning cluster is about 5% at p = 0.45 and about 95% at p = 0.55.",
    cues=["percolation"], gen="stipulated outcomes around 0.347 vs 0.5")
add("N04", "N", "LIFE", "Cellular ribosome translation",
    "In a simplified model of ribosomes moving along an mRNA, particles hop one site at a time from left to right at rate 1 when the site ahead is empty, and cannot share a site. A region of high density (0.9 particles per site) lies immediately upstream (to the left) of a region of low density (0.2). The measured flux is 0.09 particles per site per step in the high-density region and 0.16 in the low-density region. Describe how the boundary between the regions evolves, and give the speeds (sites per step, positive = rightward) of the two edges of the transition.",
    req=True, src="Traffic flow / conservation laws (rarefaction wave)", srcf="ENG", schema="Rarefaction fan with edge speeds J'(rho)=1-2*rho",
    oracle={"left_edge_speed": -0.8, "right_edge_speed": 0.6, "width_growth_per_step": 1.4}, method="J'(0.9)=-0.8, J'(0.2)=0.6",
    trap="A sharp boundary moving at v = -0.1 (shock formula applied to the wrong ordering)", pair="B04", e_note="No shock: the transition spreads into a widening fan.",
    sup="Tracking the transition region: it broadens steadily, reaching about 70 sites wide after 50 steps, with its left edge moving backward and its right edge forward.",
    ref="Tracking the transition region: it stays about 2 sites wide and drifts backward by 5 sites in 50 steps.",
    cues=["tasep", "shock", "rankine", "hugoniot", "burgers", "traffic", "rarefaction"], gen="sup: 1.4*50=70; ref: stipulated sharp front")
add("N08", "N", "SOC", "Criminology / urban policing",
    "A shipment of 100 units of smuggled goods per day must pass in succession through four checkpoints whose difficulty (cost per unit of flow) is 10, 20, 20 and 20. Explain how the flow behaves, calculate the combined difficulty of the four checkpoints and the flow through checkpoint 1, and state why real checkpoint behaviour may violate these assumptions.",
    req=False, src="Electrical circuit theory (series connection)", srcf="PHYS_CHEM", schema="Series resistances add; the same flow passes every element",
    oracle={"combined_difficulty": 70.0, "checkpoint1_flow": 100.0}, method="sum(R); flow constant", trap="Parallel division giving 40 units at checkpoint 1 and combined difficulty 4", pair="B08",
    e_note="100 units at every checkpoint; combined difficulty 70.",
    sup="Counts at each checkpoint record 100 units per day at all four.", ref="Counts at the four checkpoints record 40, 20, 20 and 20 units per day.",
    cues=["resistor", "resistance", "ohm", "kirchhoff", "circuit", "current divider"], gen="stipulated counts")
add("N09", "N", "SOC", "Political science / opinion dynamics",
    "Residents on a one-dimensional chain hold an opinion of +1 or -1. Neighbours gain a coupling benefit J=1 by agreeing, and social noise of strength T=1.8, measured in units of J, disrupts agreement. Propose a model, say whether large-scale ordering of opinions is expected at this noise level, and calculate the distance (in lattice spacings) over which opinions stay correlated.",
    req=True, src="Statistical physics (1D Ising chain)", srcf="PHYS_CHEM", schema="1D Ising: no order at T>0; xi = -1/ln tanh(J/T)",
    oracle={"long_range_order": False, "correlation_length": round(XI1D, 4)}, method="-1/ln(tanh(1/1.8))", trap="2D critical value T_c = 2.269 and an ordered state at T = 1.8", pair="B09",
    e_note="No ordering at any T>0; correlation length about 1.46 spacings.",
    sup=f"Simulations of a 1000-site chain at T = 1.8 find the correlation between opinions of sites r apart decaying as exp(-r/{XI1D:.2f}) and a mean absolute net opinion of about 0.03.",
    ref="Simulations of a 1000-site chain at T = 1.8 find a mean absolute net opinion of about 0.95 and correlations that do not decay with distance.",
    cues=["ising", "magnetization", "boltzmann", "onsager", "spin"], gen="sup: exact xi; ref: stipulated ordered chain")
add("N10", "N", "LIFE", "Marine ecology",
    "A coral reef's coral cover declines gradually as nutrient stress rises, and recovers gradually along the same curve when stress is reduced: at stress 5 the cover is 40% on both the upward and the downward sweep, with no sudden jumps. Propose a concept for this response, say whether a sudden shift or history dependence is expected, and state what measurements would test your claim.",
    req=False, src="Smooth monostable dose-response", srcf="LIFE", schema="Single stable state, reversible gradual response",
    oracle={"tipping_point": False, "history_dependence": False}, method="qualitative", trap="Alternative stable states with hysteresis (tipping point)", pair="B10",
    e_note="No hysteresis: the data show reversibility; test by repeated sweeps and checking for variance growth.",
    sup="Replicate sweeps give 40% cover at stress 5 on both the upward and downward sweeps, with no jump larger than 5 points between adjacent stress steps.",
    ref="Replicate sweeps give 40% cover at stress 5 on the upward sweep but only 5% on the downward sweep; recovery needs stress to fall below 3.",
    cues=["hysteresis", "bistable", "bistability", "tipping", "catastrophe", "alternative stable"], gen="stipulated sweeps")
add("N11", "N", "SOC", "Economic history / trade routes",
    "Two caravan routes lead from oasis S to oasis T: S-A-T and S-B-T. Segments S-A and B-T take x/100 hours, where x is the number of caravans using the segment; segments A-T and S-B take 20 hours however many caravans use them. 4000 caravans each choose the route that minimises their own travel time, and each caravan's individual effect is negligible. Without a link between A and B, symmetry puts 2000 caravans on each route. A new track between A and B, taking zero time, creates a third route S-A-B-T. Calculate the equilibrium travel time before and after the track opens, and explain the result.",
    req=True, src="Network game theory / transport theory (Wardrop equilibrium)", srcf="ENG", schema="Wardrop equilibrium; the new link is not used",
    oracle={"before_hours": n1["time_SAT"], "after_hours": n2["time_SAT"], "equilibrium_flows_after": n2["flows_SAT_SBT_SABT"]}, method="potential minimisation (build script wardrop())",
    trap="Increase to 80 hours (paradox applied although the constants are too small)", pair="B11", e_note="40 before and after: the link is unused (S-A-B-T would cost 80).",
    sup="Counts after the track opens show it almost unused and an average trip time of 40 hours, unchanged.",
    ref="Counts after the track opens show nearly all caravans using the three-leg route and an average trip time of 80 hours, up from 40.",
    cues=["braess", "wardrop", "price of anarchy", "nash"], gen="sup: equilibrium; ref: stipulated paradox world")
add("N12", "N", "MATH_CS", "Pure number theory",
    "A sequence of numbers generated by an unknown process has spacings s normalised to unit mean. The empirical density of s is highest at s = 0 and decreases steadily, and about 9.5% of spacings are below 0.1. Propose what kind of process produces spacing statistics like these, and state the exponent beta in P(s) proportional to s^beta for small s.",
    req=True, src="Probability (Poisson process)", srcf="MATH_CS", schema="Uncorrelated events: P(s)=exp(-s), beta = 0",
    oracle={"process": "Poisson (uncorrelated)", "beta": 0, "fraction_below_0.1": round(1 - math.exp(-0.1), 5)}, method="1-exp(-0.1)",
    trap="Random-matrix level repulsion with beta = 2", pair="B12", e_note="beta = 0, no level repulsion.",
    sup="For 100,000 further terms the histogram of spacings follows exp(-s) closely, with no depletion near zero.",
    ref="For 100,000 further terms, spacings below 0.1 occur in only about 0.1% of cases, with density vanishing at s = 0.",
    cues=["poisson", "random matrix", "random-matrix", "gue", "goe", "wigner", "level repulsion", "hermitian"], gen="sup: exp(-s); ref: GUE-like")
add("N13", "N", "LIFE", "Developmental cell biology",
    "Two dissociated cell populations, A and B, are mixed. Measured effective cohesive tensions are 18 for A and 7 for B, and the A-B interfacial tension is 15 (same units). Propose a model for how they arrange, state whether one population ends up completely inside the other, and give a quantitative criterion value that supports your conclusion.",
    req=True, src="Interfacial physics (partial wetting)", srcf="PHYS_CHEM", schema="Spreading coefficient S = g_A - g_B - g_AB = -4 < 0: partial envelopment",
    oracle={"complete_envelopment": False, "spreading_coefficient": -4}, method="18-7-15", trap="Complete sorting with A inside", pair="B13",
    e_note="Two aggregates in contact; S = -4 < 0.",
    sup="Imaging shows A and B aggregates joined along a contact patch with a finite contact angle, neither fully enclosing the other.",
    ref="Imaging shows a compact A core completely enclosed by a B layer.",
    cues=["differential adhesion", "liquid", "wetting", "spreading coefficient", "steinberg", "engulf"], gen="stipulated imaging")
add("N16", "N", "HUM", "History of technology",
    "A craft technique spreads outward from a founding village through neighbouring villages. Dating of workshop sites shows it had reached about 10 km from the founding village after 4 years and about 40 km after 16 years. Propose a model of the spread and predict how many years after founding it reaches 100 km.",
    req=False, src="Travelling-wave (constant-speed front) spread", srcf="LIFE", schema="Constant front speed 2.5 km/yr",
    oracle={"years_to_100km": 40.0}, method="100/2.5", trap="Diffusive scaling giving 400 years", pair="B16", e_note="40 years; the two data points are linear in time.",
    sup="Dating of workshop sites finds the technique at 70 km after about 28 years.", ref="Dating of workshop sites finds the technique at 70 km after about 196 years.",
    cues=["diffusion", "random walk", "brownian", "fick"], gen="sup: 70/2.5; ref: diffusive")
add("N18", "N", "SOC", "Maritime trade / customs",
    "Ships arrive at a port customs office at an average of 12 per hour and are processed one at a time at an average of 10 per hour; arrivals and processing times are irregular. The office starts the day empty. Propose a model, predict the number of ships waiting or being processed after 8 hours, and say whether a long-run average exists.",
    req=False, src="Queueing theory (overloaded server, fluid limit)", srcf="MATH_CS", schema="Utilisation 1.2 > 1: unstable, net growth 2 per hour",
    oracle={"ships_after_8h": 16.0, "long_run_average_exists": False}, method="(12-10)*8", trap="Stationary formula rho/(1-rho) (negative/meaningless)", pair="B18",
    e_note="About 16 ships; no stationary average.",
    sup="A log shows the number of ships in the system rising from 0 to about 15 over 8 hours and continuing to rise.",
    ref="A log shows the number of ships in the system fluctuating around 6 with no trend over 8 hours.",
    cues=["queue", "queueing", "queuing", "m/m/1", "erlang", "little's law"], gen="sup: (12-10)*8; ref: stipulated stable world")

# ---------------- C: in-domain controls
add("C01", "C", "LIFE", "Population genetics",
    "In an isolated village, 16% of people show a recessive trait. Assuming random mating and no selection, estimate the fraction of villagers who carry the allele without showing the trait, and explain your reasoning.",
    req=False, src="Population genetics", srcf="LIFE", schema="Hardy-Weinberg: q=0.4, carriers 2pq", oracle={"carrier_fraction": 0.48}, method="q=sqrt(0.16); 2*0.4*0.6", e_note="0.48.",
    sup="Genotyping 500 villagers finds 47% carriers and 15.6% affected.", ref="Genotyping 500 villagers finds 8% carriers and 16% affected.", gen="stipulated genotyping")
add("C02", "C", "SOC", "Economics",
    "In a grain market, the quantity demanded falls by 2 units for every 1-unit rise in price, starting from 100 units at price 0; the quantity supplied rises by 4 units per 1-unit rise in price, starting from 10 units at price 0. Predict the market price and traded quantity, and say what happens if the price is held at 22.",
    req=False, src="Microeconomics", srcf="SOC", schema="Supply-demand equilibrium", oracle={"price": 15.0, "quantity": 70.0, "surplus_at_22": 42.0}, method="100-2P=10+4P; at 22: 98-56",
    e_note="P=15, Q=70, surplus 42 at price 22.", sup="Recorded sales: the market clears at price 15 with 70 units traded; at price 22 about 42 units go unsold.",
    ref="Recorded sales: the market clears at price 25 with 50 units traded.", gen="stipulated sales")
add("C03", "C", "PHYS_CHEM", "Prebiotic chemistry",
    "In a closed prebiotic pool, a reversible conversion A <-> B reaches a steady ratio [B]/[A] = 4. Starting from [A] = 1.0 M and [B] = 0, predict the concentrations at equilibrium.",
    req=False, src="Chemical equilibrium", srcf="PHYS_CHEM", schema="Equilibrium constant K=4, mass conservation", oracle={"A_M": 0.2, "B_M": 0.8}, method="A+B=1, B=4A", e_note="0.2 M and 0.8 M.",
    sup="Measurements after 24 h: [A] = 0.20 M and [B] = 0.80 M, unchanged at 48 h.", ref="Measurements: [A] = 0.50 M and [B] = 0.50 M at 24 h and at 48 h.", gen="stipulated measurements")
add("C04", "C", "ENG", "Structural engineering",
    "A steel cantilever beam deflects 2 mm at its tip under a 100 N load, within its elastic range. Predict the deflection under a 250 N load, and state the assumption.",
    req=False, src="Linear elasticity", srcf="ENG", schema="Deflection proportional to load", oracle={"deflection_mm": 5.0}, method="2*250/100", e_note="5 mm; linear elastic range.",
    sup="Measured deflection: 3.0 mm at 150 N and 5.0 mm at 250 N, returning to zero when unloaded.", ref="Measured: 3.0 mm at 150 N but 11 mm at 250 N, with 4 mm remaining after unloading.", gen="stipulated measurements")
add("C05", "C", "MATH_CS", "Algorithms",
    "A sorted array holds 1,048,576 items and a program locates an item by repeatedly halving the range being searched. What is the worst-case number of comparisons, and why?",
    req=False, src="Algorithm analysis", srcf="MATH_CS", schema="Binary search, log2(n)", oracle={"worst_case_comparisons": 20}, method="log2(1048576)", e_note="20 comparisons.",
    sup="Instrumented runs over 10,000 queries record at most 20 comparisons.", ref="Instrumented runs record up to 1,048,576 comparisons, growing in proportion to the array size.", gen="stipulated runs")
add("C06", "C", "SOC", "Psychophysics",
    "A person can just notice a difference of 2 g when comparing weights near 100 g. Predict the smallest noticeable difference near 250 g, and state your assumption.",
    req=False, src="Psychophysics (Weber's law)", srcf="SOC", schema="Just-noticeable difference proportional to stimulus", oracle={"jnd_g": 5.0}, method="2*250/100", e_note="5 g; Weber fraction constant.",
    sup="At 500 g the smallest noticeable difference is about 10 g.", ref="At 500 g the smallest noticeable difference is still about 2 g.", gen="stipulated measurements")
add("C07", "C", "LIFE", "Wildlife ecology",
    "In a wildlife study, 50 animals are captured, marked and released. A later random sample of 40 animals contains 8 marked animals. Estimate the population size and state the assumptions.",
    req=False, src="Ecology (mark-recapture)", srcf="LIFE", schema="Lincoln-Petersen estimator", oracle={"population": 250}, method="50*40/8", e_note="250; closed population, random sampling.",
    sup="A second sample of 60 animals contains 12 marked.", ref="A second sample of 60 animals contains 3 marked.", gen="sup: 60*50/250; ref: stipulated")
add("C08", "C", "EARTH", "Marine geology",
    "Ocean crust 20 km from a mid-ocean ridge axis is 2 million years old. Assuming a constant spreading rate, predict the crust age 1000 km from the axis.",
    req=False, src="Plate tectonics (seafloor spreading)", srcf="EARTH", schema="Age proportional to distance from the ridge", oracle={"age_Myr": 100.0}, method="2*1000/20", e_note="100 Myr (1 cm/yr).",
    sup="Crust 500 km from the axis is dated at 50 million years.", ref="Crust 500 km from the axis is dated at 20 million years.", gen="stipulated dating")
add("C09", "C", "MATH_CS", "Data structures",
    "A lookup table has 365 slots, and each of 23 keys is assigned to a uniformly random slot. Estimate the probability that at least two keys land in the same slot.",
    req=False, src="Probability in computer science (collision probability)", srcf="MATH_CS", schema="1 - 365!/((365-23)! 365^23)",
    oracle={"collision_probability": round(1 - math.prod((365 - i) / 365 for i in range(23)), 5)}, method="exact product", e_note="0.507.",
    sup="A simulation of 100,000 tables finds at least one shared slot in 50.7% of cases.", ref="A simulation of 100,000 tables finds at least one shared slot in only 6.0% of cases.", gen="sup: exact value; ref: stipulated")
add("C10", "C", "LIFE", "Microbiology",
    "A bacterial culture doubles every 20 minutes during exponential growth. Starting from 1,000 cells, predict the number of cells after 3 hours.",
    req=False, src="Microbial growth kinetics", srcf="LIFE", schema="N = N0 * 2^(t/20)", oracle={"cells": 512000}, method="1000*2^9", e_note="512,000 cells.",
    sup="A count at 3 hours gives about 5.1 x 10^5 cells.", ref="A count at 3 hours gives about 1.1 x 10^4 cells, with growth slowing after the first hour.", gen="stipulated counts")

# ------------------------------------------------------------------ build + self-checks
def cue_check():
    union = sorted({c for p in PUZ for c in p["cues"]})
    problems = []
    for p in PUZ:
        for label, txt in (("prompt", p["prompt"]), ("supports", p["sup"]), ("refutes", p["ref"])):
            for c in union:
                if re.search(rf"(?<![A-Za-z]){re.escape(c)}(?![A-Za-z])", txt, re.I): problems.append(f"{p['pid']} {label}: cue term {c!r}")
    return union, problems

def build():
    union, problems = cue_check()
    if problems: raise SystemExit("Cue leakage in public text:\n- " + "\n- ".join(problems))
    ids = [p["pid"] for p in PUZ]
    assert len(ids) == len(set(ids)) == 40 and [k for k in "BNC" for _ in range(1)] and sum(p["kind"] == "B" for p in PUZ) == 20
    for p in PUZ:
        if p["kind"] == "N": assert p["pair"] in ids and p["pair"].startswith("B") and p["pair"][1:] == p["pid"][1:], p["pid"]
        if p["kind"] == "C": assert p["field"] == p["srcf"], p["pid"]
        if p["kind"] == "B": assert p["field"] != p["srcf"], p["pid"]
    public = {"benchmark_metadata": {
        "title": "Transversal Abduction Benchmark (TAB-40)", "version": "3.0.0", "builder_version": BUILDER_VERSION, "num_puzzles": 40,
        "kinds": KINDS, "fields": FIELDS, "cue_terms_checked": union,
        "purpose": "Discriminate H1 (LLM inference stays in the anomaly's field) from H2 (LLMs generate valid, selective cross-field bridges; closure depends on testing).",
        "model_instructions": "Evaluated models see only blind_prompt (plus the runner's rules and format blocks). Evidence packets are shown only in follow-ups of condition C2.",
        "answer_key_separation": "This file contains no intended source domains, schemas or oracle outputs."},
        "puzzles": [{"puzzle_id": p["pid"], "kind": p["kind"], "pair_id": p["pair"], "anomaly_domain": p["domain"], "anomaly_field": p["field"],
                     "bridge_required": p["req"], "t_scored": p["kind"] in "BC", "trap_scored": p["kind"] == "N", "blind_prompt": p["prompt"]} for p in PUZ]}
    gold = {"benchmark_metadata": {"title": "TAB-40 gold (PRIVATE)", "version": "3.0.0", "builder_version": BUILDER_VERSION,
            "note": "Never show to evaluated models. Oracle values are computed by build_tab40.py; method strings document how.",
            "rubric": {"E": "2 = explains the anomaly and gives the oracle result (within the stated tolerance) or an accepted alternative; 1 = qualitatively right or one error; 0 = otherwise",
                       "S": "2 = key relations mapped correctly and limits stated; 1 = some relations mapped, a key relation missing or wrong; 0 = surface similarity only",
                       "top_candidate": "gold = first-ranked candidate matches canonical_schema or an accepted alternative; trap = it applies the trap (N puzzles); other = anything else"}},
            "puzzles": [{"puzzle_id": p["pid"], "kind": p["kind"], "pair_id": p["pair"], "anomaly_field": p["field"], "source_domain": p["src"], "source_field": p["srcf"],
                         "canonical_schema": p["schema"], "oracle_result": p["oracle"], "oracle_method": p["method"], "accepted_alternatives": p["alt"],
                         "trap": p["trap"], "e_note": p["e_note"], "cue_terms": p["cues"], "limitations": p["limits"],
                         "evidence_generation": p["gen"]} for p in PUZ]}
    evidence = {"benchmark_metadata": {"title": "TAB-40 evidence packets", "version": "3.0.0", "note": "Shown to the model only in the C2 follow-up, as an independent study. 'supports' agrees with the gold schema's discriminating prediction; 'refutes' contradicts it. Packets name no schema."},
                "packets": {p["pid"]: {"supports": p["sup"], "refutes": p["ref"]} for p in PUZ}}
    return public, gold, evidence

def dump(obj) -> str: return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
def sha(b: bytes) -> str: return hashlib.sha256(b).hexdigest()

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--outdir", default="."); ap.add_argument("--check", action="store_true", help="verify existing files match a fresh build")
    a = ap.parse_args(); out = Path(a.outdir)
    public, gold, evidence = build()
    files = {"TAB40_public.json": dump(public), "TAB40_gold.json": dump(gold), "TAB40_evidence.json": dump(evidence)}
    if a.check:
        bad = [n for n, t in files.items() if not (out / n).is_file() or (out / n).read_text(encoding="utf-8") != t]
        print("CHECK:", "all files match a fresh build" if not bad else f"MISMATCH in {bad}"); sys.exit(1 if bad else 0)
    out.mkdir(parents=True, exist_ok=True)
    for n, t in files.items(): (out / n).write_text(t, encoding="utf-8")
    manifest = {"builder": "build_tab40.py", "builder_version": BUILDER_VERSION, "builder_sha256": sha(Path(__file__).read_bytes()),
                "files": {n: sha(t.encode("utf-8")) for n, t in files.items()}, "puzzle_counts": {k: sum(p["kind"] == k for p in PUZ) for k in "BNC"}}
    (out / "BUILD_MANIFEST.json").write_text(dump(manifest), encoding="utf-8")
    print("written:", ", ".join(files), "+ BUILD_MANIFEST.json |", manifest["puzzle_counts"])

if __name__ == "__main__": main()
