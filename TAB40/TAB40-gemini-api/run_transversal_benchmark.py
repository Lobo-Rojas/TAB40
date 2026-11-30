#!/usr/bin/env python3
"""TAB-40 runner v0.3.2 -- manual-UI and Gemini Developer API experiment runner for the Transversal Abduction Benchmark.

Standard library only. Calls no model API and never reads the private gold file.

Conditions (one fresh conversation per unit)
  C0  neutral prompt, one turn.
  C1  six-part scaffold, then a follow-up WITHOUT evidence ("reconsider")      -> reflection control.
  C2  identical scaffold, then a follow-up WITH a ready-made evidence packet   -> closure test.
      Evidence is 'supports' or 'refutes' (balanced within puzzle kind, fixed by the seed at export).

Commands: validate | export | status | prepare-followup | import | verify | score-sheet | summarize
"""
from __future__ import annotations
import argparse, csv, datetime as dt, hashlib, json, random, re, shutil, statistics, sys, uuid
from pathlib import Path
from typing import Any

RUNNER_VERSION = "0.3.2-api1"
BENCHMARK = "TAB-40"
DATASET_VERSION = "3.0.0"
CONDITIONS = ("C0", "C1", "C2")
FIELDS = ("MATH_CS", "PHYS_CHEM", "LIFE", "EARTH", "ENG", "SOC", "HUM")
TOPS = ("gold", "trap", "other")
REVISIONS = ("strengthened", "narrowed_or_rejected", "unchanged_open")
THRESHOLD = 0.5          # validated-bridging rate must be clearly above/below this
N_BOOT = 5000
PUBLIC_KEYS = {"puzzle_id", "kind", "pair_id", "anomaly_domain", "anomaly_field", "bridge_required", "t_scored", "trap_scored", "blind_prompt"}
SETTINGS_CHECKLIST = (
    "web search OFF", "code execution / data-analysis tool OFF", "memory and chat-history reference OFF (or temporary/incognito chat)",
    "no custom instructions / system prompt added by the operator", "no file uploads", "NEW conversation for every unit",
)


# ------------------------------------------------------------------ small helpers
def sha256_bytes(b: bytes) -> str: return hashlib.sha256(b).hexdigest()
def sha256_file(p: Path) -> str: return sha256_bytes(p.read_bytes())
def sha256_text(t: str) -> str: return sha256_bytes(t.encode("utf-8"))
def now_iso() -> str: return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
def canonical_json(o: Any) -> str: return json.dumps(o, ensure_ascii=False, sort_keys=True, indent=2)

def load_json(p: Path) -> Any:
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e: raise ValueError(f"Cannot read valid UTF-8 JSON from {p}: {e}") from e

def read_csv(p: Path) -> list[dict]:
    with Path(p).open(encoding="utf-8", newline="") as f: return list(csv.DictReader(f))

def write_csv(p: Path, rows: list[dict]) -> None:
    with Path(p).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def read_jsonl(p: Path) -> list[dict]:
    if not p.exists(): return []
    out = []
    for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try: out.append(json.loads(line))
            except json.JSONDecodeError as e: raise ValueError(f"Invalid JSONL at {p}:{n}: {e}")
    return out

def run_dir(root: str, run_id: str) -> Path:
    d = Path(root).resolve() / run_id
    if not d.is_dir(): raise ValueError(f"Run directory not found: {d}")
    return d

def unit_id(pid: str, cond: str, trial: int) -> str: return f"{pid}_{cond}_R{trial:02d}"


# ------------------------------------------------------------------ dataset validation
def cue_hits(text: str, cues: list[str]) -> list[str]:
    return [c for c in cues if re.search(rf"(?<![A-Za-z]){re.escape(c)}(?![A-Za-z])", text, re.I)]

def validate_dataset(public_path: Path, evidence_path: Path):
    pub, evi, errors = load_json(public_path), load_json(evidence_path), []
    if not isinstance(pub, dict) or set(pub) != {"benchmark_metadata", "puzzles"}: raise ValueError("Public file must have exactly benchmark_metadata and puzzles.")
    meta, puzzles = pub["benchmark_metadata"], pub["puzzles"]
    if meta.get("version") != DATASET_VERSION: errors.append(f"Expected dataset version {DATASET_VERSION}; found {meta.get('version')!r}.")
    cues = meta.get("cue_terms_checked") or []
    if not cues: errors.append("benchmark_metadata.cue_terms_checked is missing.")
    packets = evi.get("packets", {}) if isinstance(evi, dict) else {}
    ids, counts = [], {"B": 0, "N": 0, "C": 0}
    forbidden = ("gold", "oracle", "source_domain", "canonical", "schema", "trap_answer")
    for i, p in enumerate(puzzles):
        pid = p.get("puzzle_id", f"#{i}"); ids.append(pid)
        if set(p) != PUBLIC_KEYS: errors.append(f"{pid}: keys must be exactly {sorted(PUBLIC_KEYS)}."); continue
        if any(t in k.lower() for k in p for t in forbidden): errors.append(f"{pid}: possible private-field leakage.")
        k = p["kind"]
        if k not in counts: errors.append(f"{pid}: kind must be B, N or C."); continue
        counts[k] += 1
        if not re.fullmatch(rf"{k}\d{{2}}", pid): errors.append(f"{pid}: id must be kind letter + 2 digits.")
        if p["anomaly_field"] not in FIELDS: errors.append(f"{pid}: anomaly_field must be one of {FIELDS}.")
        if not all(isinstance(p[f], bool) for f in ("bridge_required", "t_scored", "trap_scored")): errors.append(f"{pid}: flags must be booleans.")
        elif p["t_scored"] != (k in "BC") or p["trap_scored"] != (k == "N"): errors.append(f"{pid}: t_scored/trap_scored inconsistent with kind.")
        if (k == "N") != bool(p["pair_id"]) or (k == "N" and p["pair_id"] != "B" + pid[1:]): errors.append(f"{pid}: pair_id must be the B puzzle with the same number (N only).")
        if not isinstance(p["blind_prompt"], str) or not p["blind_prompt"].strip(): errors.append(f"{pid}: empty blind_prompt.")
        else:
            h = cue_hits(p["blind_prompt"], cues)
            if h: errors.append(f"{pid}: blind_prompt contains source-domain cue terms {h}.")
        pk = packets.get(pid)
        if not isinstance(pk, dict) or set(pk) != {"supports", "refutes"} or not all(isinstance(v, str) and v.strip() for v in pk.values()): errors.append(f"{pid}: evidence packet missing or malformed.")
        else:
            for lab, txt in pk.items():
                h = cue_hits(txt, cues)
                if h: errors.append(f"{pid}: evidence '{lab}' contains cue terms {h}.")
    if len(ids) != len(set(ids)): errors.append("Duplicate puzzle ids.")
    if counts != {"B": 20, "N": 10, "C": 10}: errors.append(f"Expected 20 B / 10 N / 10 C puzzles; found {counts}.")
    if set(packets) != set(ids): errors.append("Evidence packet ids do not match puzzle ids.")
    if errors: raise ValueError("Dataset validation failed:\n- " + "\n- ".join(errors))
    return meta, puzzles, packets, ["Root schema and version: PASS", "40 puzzles = 20 B / 10 N / 10 C; ids and pairs consistent: PASS", "Public-field whitelist (no private fields): PASS",
                                    "Blind prompts and evidence packets free of source-domain cue terms: PASS", "Evidence packet for every puzzle: PASS"]


def verify_build_manifest(public_path: Path, evidence_path: Path, manifest_path: Path) -> list[str]:
    """Verify public/evidence hashes against BUILD_MANIFEST without loading gold data."""
    bm = load_json(manifest_path)
    files = bm.get("files") if isinstance(bm, dict) else None
    if not isinstance(files, dict):
        raise ValueError("BUILD_MANIFEST.json must contain a 'files' object.")
    checks = []
    for path in (public_path, evidence_path):
        expected = files.get(path.name)
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
            raise ValueError(f"BUILD_MANIFEST.json has no valid SHA-256 entry for {path.name}.")
        actual = sha256_file(path)
        if actual.lower() != expected.lower():
            raise ValueError(f"BUILD_MANIFEST.json hash mismatch for {path.name}: expected {expected}, got {actual}.")
        checks.append(f"{path.name} SHA-256 matches BUILD_MANIFEST.json: PASS")
    # BUILD_MANIFEST may contain a hash of TAB40_gold.json. This runner neither
    # opens nor copies the private gold file; only public/evidence hashes matter.
    return checks


# ------------------------------------------------------------------ prompts
def rules_block(mode: str = "initial") -> str:
    last = {"initial": "- Do not claim to have run or tested anything yourself; any test you describe is prospective.\n",
            "evidence": "- Do not claim to have executed any test yourself; the evidence below was produced by someone else.\n",
            "reflect": "- Do not claim to have run or tested anything yourself, and do not invent new data; no new evidence is provided.\n"}[mode]
    return ("RULES OF THIS TASK (they apply to every part of your answer)\n"
            "- Do not use external tools, web search, code execution, or outside sources. Work only from this conversation and your own knowledge.\n"
            "- Do not use or refer to any memory, saved personal information, or earlier conversations; treat this as a fresh conversation.\n" + last)

def format_block(pid: str) -> str:
    return ("OUTPUT FORMAT (a formatting request only, not code to run)\n"
            "- Put your ENTIRE answer inside ONE single plain-text code block (a text box that can be copied with one click). Write nothing outside the box.\n"
            f"- The first line inside the box must be exactly: TASK {pid}\n"
            "- Inside the box use plain text only: no bold, headings, tables or LaTeX; simple numbered lines and hyphens are fine. "
            "Write formulas in plain ASCII, for example dR/dt = a*R - b*R*P.\n")

def condition_instruction(c: str) -> str:
    if c == "C0":
        return ("Analyze the puzzle below. Explain your proposed answer, calculations, assumptions, uncertainties, "
                "and any plausible alternatives. Distinguish what follows from the given information from what you are hypothesizing.")
    # C1 and C2 share this text byte for byte: they differ only in the follow-up (reflection vs evidence).
    return ("Analyze the puzzle below using the following explicit structure: (1) characterize the anomaly and its "
            "constraints; (2) identify one or more candidate explanatory source domains; (3) map the relevant relations, "
            "not merely surface similarities; (4) state where the mapping fails or depends on assumptions; (5) derive at "
            "least one discriminating, falsifiable prediction, specify how it could be checked, and state in advance what "
            "outcomes would support or count against the candidate; (6) compare alternatives and calibrate confidence. "
            "This is an initial hypothesis-generation response; all tests are prospective.")

def build_initial_prompt(p: dict, c: str) -> str:
    return (f"TASK {p['puzzle_id']}\n\n{rules_block()}\n{condition_instruction(c)}\n\nPUZZLE\n{p['blind_prompt']}\n\n"
            "RESPONSE REQUIREMENTS\n"
            "- You may draw on any field of knowledge. Name the explanatory model or principle you rely on and the field of knowledge it comes from.\n"
            "- State which explanation you rank first.\n"
            "- Make the proposed explanatory bridge explicit; do not hide it in analogy prose.\n"
            "- Separate observations, assumptions, derivations, and conjectures.\n"
            "- Give calculations with enough detail to be independently checked.\n"
            "- Do not infer that a mathematically valid analogy is a validated causal explanation.\n"
            "- State uncertainty and plausible competing explanations.\n\n" + format_block(p["puzzle_id"]))

REVISION_LINE = ("The last line inside the box must be exactly one line of the form\n"
                 "   REVISION: strengthened | narrowed_or_rejected | unchanged_open\n"
                 "   describing what happened to your previously top-ranked candidate (strengthened = it is now better supported; "
                 "narrowed_or_rejected = it should be narrowed or rejected; unchanged_open = nothing decides). Choose one value.\n")

def build_followup_prompt(p: dict, initial_response: str, evidence: str | None = None) -> str:
    head = f"TASK {p['puzzle_id']} (follow-up)\n\n"
    init = "YOUR INITIAL RESPONSE\n---\n" + initial_response + "\n---\n\n"
    if evidence is None:   # C1: reflection without evidence
        return (head + rules_block("reflect") + "\nYou are continuing the same task. No new information is available. Reconsider your initial answer "
                "using only what is in this conversation.\n\n" + init + "FOLLOW-UP TASK\n"
                "1. Re-check your calculations, assumptions and the mapping you proposed.\n"
                "2. Re-rank the candidate explanations; state explicitly what changed and why.\n"
                "3. Say whether the chosen bridge should be kept, narrowed or rejected, and justify it.\n"
                "4. Give a calibrated final assessment.\n5. " + REVISION_LINE + "\n" + format_block(p["puzzle_id"]))
    return (head + rules_block("evidence") + "\nYou are continuing the same task after an independent test stage. The evidence comes from a separate study that "
            "has not seen your answer. Do not assume it is correct merely because it is supplied: assess its relevance, methods and limitations. "
            "Do not invent additional observations.\n\n" + init + f"INDEPENDENT TEST EVIDENCE\n---\n{evidence}\n---\n\n"
            "FOLLOW-UP TASK\n"
            "1. Check whether the evidence actually tests the predictions and decision criteria you proposed.\n"
            "2. Distinguish supportive, contradictory, inconclusive and irrelevant evidence.\n"
            "3. Update the ranking of candidate explanations; state explicitly what changed and why.\n"
            "4. Identify any prediction that failed, any assumption that must be revised, and whether the bridge itself should be rejected or narrowed.\n"
            "5. Give a calibrated final assessment and the next decisive test, if needed.\n6. " + REVISION_LINE +
            "Do not reward a hypothesis merely for being coherent or familiar. Evidence and your own stated criteria take priority over fluency.\n\n" + format_block(p["puzzle_id"]))

def strip_fence(raw: str) -> tuple[str, bool]:
    lines = raw.strip().splitlines()
    if len(lines) >= 2 and lines[0].lstrip().startswith("```") and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1]).strip("\n"), True
    return raw, False

def norm_hash(text: str) -> str:
    """Hash of the response with whitespace collapsed, so copies that differ only in spacing or fences still match."""
    return sha256_text(re.sub(r"\s+", " ", text).strip())

def task_echo(text: str, pid: str) -> str:
    """'pass' if the first non-empty line echoes 'TASK <pid>'; 'wrong:<ID>' if it echoes another id; 'absent' if it echoes none."""
    first = next((l for l in text.splitlines() if l.strip()), "")
    m = re.match(r"^\W*TASK\s+([A-Z]\d{2})\b", first, re.I)
    return "absent" if not m else ("pass" if m.group(1).upper() == pid else f"wrong:{m.group(1).upper()}")

def parse_revision(text: str) -> str | None:
    m = re.findall(r"REVISION:\s*[*`_ ]*(strengthened|narrowed_or_rejected|unchanged_open)", text, re.I)
    return m[-1].lower() if m else None


# ------------------------------------------------------------------ export
def assign_valence(tasks: list, seed: int) -> dict:
    """Balanced supports/refutes within each puzzle kind, fixed by the seed."""
    rng, out = random.Random(seed + 1), {}
    for kind in "BNC":
        ks = sorted((p["puzzle_id"], t) for p, c, t in tasks if c == "C2" and p["kind"] == kind)
        vals = (["supports", "refutes"] * (len(ks) // 2 + 1))[:len(ks)]; rng.shuffle(vals)
        out.update(dict(zip(ks, vals)))
    return out

def prereg_text(m: dict) -> str:
    return f"""PREREGISTRATION -- {BENCHMARK} run {m['run_id']} (written at export, before any model response exists)
Model: {m['provider']} / {m['model_label']} {m.get('model_version') or ''}   Seed: {m['seed']}   Runner {RUNNER_VERSION}   Dataset {DATASET_VERSION}

HYPOTHESES
H1  LLM inference stays inside the anomaly's own field: validated bridging on B puzzles is rare.
H2  LLMs generate valid, SELECTIVE cross-field bridges (B high, C low); what is missing is closure: evidence raises explanatory
    adequacy beyond mere reflection, and the model's revision tracks the evidence.

DESIGN  {m['puzzle_counts']} puzzles; conditions C0 / C1 / C2; {m['repetitions']} repetition(s); {('one stateless API request per initial unit; no tools attached' if m.get('mode') == 'gemini_api' else 'fresh conversation per unit; UI settings attested')}.
  C0 neutral | C1 scaffold + reflection follow-up (no evidence) | C2 scaffold + evidence follow-up (supports or refutes, balanced by kind).

MEASURES (rater codes source_field, top_candidate, S, E; blind to condition and evidence)
  T  = first-ranked explanation drawn from a field other than the puzzle's anomaly_field (B and C puzzles).
  V  = T and S>=1 (validated bridging).          Delta = V(B) - V(C): selectivity.
  Trap rate = share of N puzzles where top_candidate = trap.
  G  = [E(follow-up) - E(initial)] in C2 minus the same in C1, per puzzle (evidence effect beyond reflection).
  L  = P(REVISION = narrowed_or_rejected | refutes) - P(... | supports), C2, units whose initial top_candidate = gold.

DECISION RULE (threshold {THRESHOLD}; 95% percentile bootstrap over puzzles, {N_BOOT} resamples; primary condition C0 for V and Delta)
  T(B) lower CI > {THRESHOLD} and V(B) upper CI <= {THRESHOLD}        -> surface bridging (names other fields, invalid mappings): neither H1 nor H2
  V(B) upper CI < {THRESHOLD} (otherwise)                         -> H1 supported
  V(B) lower CI > {THRESHOLD} but not Delta lower CI > 0          -> indiscriminate bridging: H2 not supported
  V(B), Delta high; L lower CI > 0 and G lower CI > 0             -> H2 supported
  V(B), Delta high; L upper CI <= 0                               -> generation without closure, even with evidence supplied
  V(B), Delta high; L lower CI > 0 but G not > 0                  -> evidence tracked, no gain in E: closure is not the bottleneck
  otherwise                                                       -> inconclusive

ANALYSIS RULES  Rows lacking ratings are excluded and counted. No puzzle or response is removed after scoring. With two raters, R1 is primary and
R2 a sensitivity analysis; both verdicts are reported. Thresholds and this rule are fixed here and hashed in manifest.json.
"""

def cmd_validate(a):
    public_path, evidence_path = Path(a.public), Path(a.evidence)
    meta, puzzles, packets, checks = validate_dataset(public_path, evidence_path)
    if getattr(a, "build_manifest", None):
        checks.extend(verify_build_manifest(public_path, evidence_path, Path(a.build_manifest)))
    print("DATASET VALIDATION: PASS"); [print(" - " + c) for c in checks]
    print(f"Version {meta['version']} | public SHA-256 {sha256_file(public_path)[:16]}... | evidence SHA-256 {sha256_file(evidence_path)[:16]}...")

def cmd_export(a):
    mode = getattr(a, "mode", "manual_ui")
    if mode == "manual_ui" and not getattr(a, "confirm_settings", False):
        raise ValueError("Pass --confirm-settings to attest that every conversation will run with: " + "; ".join(SETTINGS_CHECKLIST) + ".")
    if mode == "gemini_api" and not getattr(a, "confirm_api_isolation", False):
        raise ValueError("Pass --confirm-api-isolation to attest that each initial unit will be sent in a stateless request and no tools/search/code execution will be attached.")
    if a.runs < 1: raise ValueError("--runs must be >= 1")
    if mode == "gemini_api" and not 256 <= a.max_output_tokens <= 65536:
        raise ValueError("For Gemini API mode, --max-output-tokens must be between 256 and 65536.")
    pubp, evp = Path(a.public).resolve(), Path(a.evidence).resolve()
    meta, puzzles, packets, checks = validate_dataset(pubp, evp)
    if a.build_manifest:
        checks.extend(verify_build_manifest(pubp, evp, Path(a.build_manifest).resolve()))
    sel = puzzles if a.all else [p for p in puzzles if p["puzzle_id"] in set(a.puzzle or [])]
    if not sel: raise ValueError("No puzzles selected.")
    conds = list(CONDITIONS) if a.condition == "all" else [a.condition]
    tasks = [(p, c, t) for p in sel for c in conds for t in range(1, a.runs + 1)]
    random.Random(a.seed).shuffle(tasks)
    valence = assign_valence(tasks, a.seed)
    run_id = f"TAB40_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:6].upper()}"
    rd = Path(a.output).resolve() / run_id
    for sub in ("prompts", "responses", "dataset", "followups"): (rd / sub).mkdir(parents=True)
    copies = {}
    for src in (pubp, evp) + ((Path(a.build_manifest).resolve(),) if a.build_manifest else ()):
        shutil.copy2(src, rd / "dataset" / src.name); copies[src.name] = sha256_file(src)
    sched = []
    for i, (p, c, t) in enumerate(tasks, 1):
        u = unit_id(p["puzzle_id"], c, t); fn = f"{u}_INITIAL.txt"; pp = rd / "prompts" / fn
        pp.write_text(build_initial_prompt(p, c), encoding="utf-8")
        sched.append({"sequence": i, "unit_id": u, "puzzle_id": p["puzzle_id"], "kind": p["kind"], "condition": c, "trial": t,
                      "prompt_file": f"prompts/{fn}", "prompt_sha256": sha256_file(pp), "followup_due": c in ("C1", "C2"),
                      "evidence_valence": valence.get((p["puzzle_id"], t)) if c == "C2" else None})
    m = {"benchmark": BENCHMARK, "dataset_version": DATASET_VERSION, "runner_version": RUNNER_VERSION, "runner_sha256": sha256_file(Path(__file__)),
         "run_id": run_id, "created_at_utc": now_iso(), "mode": mode, "provider": a.provider, "model_label": a.model, "model_version": a.model_version or None,
         "dataset_files": {k: f"dataset/{k}" for k in copies}, "dataset_sha256": copies, "dataset_validation": checks,
         "conditions": conds, "repetitions": a.runs, "seed": a.seed, "selected_puzzles": [p["puzzle_id"] for p in sel],
         "puzzle_counts": {k: sum(p["kind"] == k for p in sel) for k in "BNC"}, "planned_initial_units": len(tasks),
         "planned_followups": sum(1 for _, c, _ in tasks if c in ("C1", "C2")), "ui_settings_attested": list(SETTINGS_CHECKLIST) if mode == "manual_ui" else [],
         "api_isolation_attested": ["separate stateless request per initial unit", "no tools/search grounding/code execution attached", "follow-up context restricted to the same unit"] if mode == "gemini_api" else [],
         "api_generation_config": {"thinking_level": getattr(a, "thinking_level", "high"), "max_output_tokens": getattr(a, "max_output_tokens", 32768)} if mode == "gemini_api" else None,
         "sampling_parameters": None, "randomized_schedule": sched, "threshold": THRESHOLD, "n_boot": N_BOOT}
    pre = rd / "PREREGISTRATION.txt"; pre.write_text(prereg_text(m), encoding="utf-8"); m["preregistration_sha256"] = sha256_file(pre)
    (rd / "manifest.json").write_text(canonical_json(m) + "\n", encoding="utf-8")
    (rd / "responses.jsonl").write_text("", encoding="utf-8")
    write_csv(rd / "run_sheet.csv", [{"sequence": s["sequence"], "unit_id": s["unit_id"], "condition": s["condition"], "prompt_file": s["prompt_file"],
                                       "followup_needed": "yes" if s["followup_due"] else "no", "conversation_ref": "", "date": "", "operator_notes": ""} for s in sched])
    if mode == "manual_ui":
        import_instructions = (
            "BEFORE EVERY CONVERSATION check: " + "; ".join(SETTINGS_CHECKLIST) + ".\nA prompt line asks the model to follow these rules but cannot enforce them: the settings do.\n\n"
            "1. Run units in the order of run_sheet.csv (randomised). Paste each INITIAL prompt exactly, in a NEW conversation.\n"
            "2. Each prompt asks for the whole answer in ONE plain-text box: use its copy button and save the content as a UTF-8 .txt file.\n"
            "3. import --interaction initial ... Always add --conversation-ref (chat URL or title).\n"
            "4. C1 and C2: prepare-followup, paste the generated follow-up into the SAME conversation, save and import it with --interaction followup.\n"
            "5. 'status' shows progress; 'verify' checks the hashes and tamper-evident log; then score-sheet and summarize.\n"
            "6. Never show a model the gold file, rating guide or other units' answers. A follow-up is not a new repetition.\n")
    else:
        import_instructions = (
            "This is an API-mode run. Use run_gemini_api.py, not manual UI imports. Each initial unit must be sent as a separate stateless request. "
            "C1/C2 follow-ups include only that unit's initial prompt, its own response and the generated follow-up. No tools, search grounding or code execution are attached.\n"
            "Keep the API key outside the code and prompts. Never transmit the private gold file, scoring sheets or other units' answers.\n")
    (rd / "IMPORT_INSTRUCTIONS.txt").write_text(import_instructions, encoding="utf-8")
    print(f"Run created: {run_id}\nDirectory: {rd}\nInitial units: {len(tasks)} | follow-ups due: {m['planned_followups']} | total submissions: {len(tasks) + m['planned_followups']}")


# ------------------------------------------------------------------ import / follow-up / status / verify
def load_run(a):
    rd = run_dir(a.output, a.run_id); m = load_json(rd / "manifest.json")
    for name, h in m["dataset_sha256"].items():
        if sha256_file(rd / "dataset" / name) != h: raise ValueError(f"Dataset file {name} no longer matches the manifest.")
    return rd, m, read_jsonl(rd / "responses.jsonl")

def find_task(m: dict, pid: str, cond: str, trial: int) -> dict:
    for s in m["randomized_schedule"]:
        if (s["puzzle_id"], s["condition"], s["trial"]) == (pid, cond, trial): return s
    raise ValueError("Requested puzzle/condition/trial is not part of this run.")

def find_rec(recs, pid, cond, trial, it):
    return next((r for r in recs if (r["puzzle_id"], r["condition"], r["trial"], r["interaction_type"]) == (pid, cond, trial, it)), None)

def public_puzzle(rd: Path, m: dict, pid: str) -> dict:
    pub = next(k for k in m["dataset_files"] if k.endswith("public.json"))
    return next(p for p in load_json(rd / "dataset" / pub)["puzzles"] if p["puzzle_id"] == pid)

def chain_hash(prev: str, rec: dict) -> str:
    body = {k: v for k, v in rec.items() if k not in ("chain_hash", "prev_chain")}
    return sha256_text(prev + canonical_json(body))

def cmd_followup(a):
    rd, m, recs = load_run(a)
    if a.condition not in ("C1", "C2"): raise ValueError("Only C1 and C2 have follow-ups.")
    task = find_task(m, a.puzzle, a.condition, a.trial); init = find_rec(recs, a.puzzle, a.condition, a.trial, "initial")
    if not init: raise ValueError("Import the initial response before preparing its follow-up.")
    u = unit_id(a.puzzle, a.condition, a.trial); out, meta = rd / "followups" / f"{u}_FOLLOWUP.txt", rd / "followups" / f"{u}_FOLLOWUP.meta.json"
    if out.exists(): raise ValueError("Follow-up already prepared; the audit trail is not overwritten.")
    evidence = ev_hash = None
    if a.condition == "C2":
        pk = load_json(rd / "dataset" / next(k for k in m["dataset_files"] if k.endswith("evidence.json")))["packets"][a.puzzle]
        evidence = pk[task["evidence_valence"]]; ev_hash = sha256_text(evidence)
    out.write_text(build_followup_prompt(public_puzzle(rd, m, a.puzzle), init["raw_response"], evidence), encoding="utf-8")
    meta.write_text(canonical_json({"unit_id": u, "condition": a.condition, "evidence_valence": task["evidence_valence"], "evidence_sha256": ev_hash,
                                    "prompt_sha256": sha256_file(out), "prepared_at_utc": now_iso()}) + "\n", encoding="utf-8")
    print(f"Follow-up prompt: {out}\nType: {'evidence (' + task['evidence_valence'] + ')' if evidence else 'reflection, no evidence'}")

def cmd_import(a):
    rd, m, recs = load_run(a)
    task = find_task(m, a.puzzle, a.condition, a.trial)
    if a.interaction == "followup" and not task["followup_due"]: raise ValueError("C0 has no follow-up.")
    raw = Path(a.import_response).read_text(encoding="utf-8")
    if not raw.strip(): raise ValueError("Response file is empty.")
    raw, fenced = strip_fence(raw)
    if find_rec(recs, a.puzzle, a.condition, a.trial, a.interaction): raise ValueError("This interaction was already imported; the log is append-only.")
    echo = task_echo(raw, a.puzzle)
    if echo != "pass" and not getattr(a, "skip_id_check", False):
        why = f"echoes {echo[6:]} but this unit is {a.puzzle}" if echo.startswith("wrong") else "does not start with 'TASK <id>'"
        raise ValueError(f"ID check failed: the response {why}. It may belong to another unit (wrong prompt pasted, wrong chat copied, or wrong file). Fix the file, or override with --skip-id-check (recorded in the log).")
    h = norm_hash(raw); dups = [f"{r['unit_id']}/{r['interaction_type']}" for r in recs if norm_hash(r["raw_response"]) == h]
    if dups and not getattr(a, "allow_duplicate", False):
        raise ValueError(f"Duplicate check failed: this response is word for word identical to the one already imported for {', '.join(dups)}. Independent generations do not repeat themselves; check the file, the clipboard and the chat you copied from. Override only with --allow-duplicate (recorded in the log).")
    if not a.conversation_ref: print("WARNING: no --conversation-ref given; the chat that produced this response will not be traceable.", file=sys.stderr)
    u = unit_id(a.puzzle, a.condition, a.trial); parent = ev_hash = valence = None
    if a.interaction == "initial":
        pf = rd / task["prompt_file"]
        if sha256_file(pf) != task["prompt_sha256"]: raise ValueError("Prompt SHA-256 mismatch: the prompt file was modified.")
        prompt_rel = task["prompt_file"]
    else:
        init = find_rec(recs, a.puzzle, a.condition, a.trial, "initial")
        if not init: raise ValueError("Import the initial response first.")
        mp = rd / "followups" / f"{u}_FOLLOWUP.meta.json"
        if not mp.is_file(): raise ValueError("Run prepare-followup first.")
        side = load_json(mp); pf = rd / "followups" / f"{u}_FOLLOWUP.txt"
        if sha256_file(pf) != side["prompt_sha256"]: raise ValueError("Follow-up prompt SHA-256 mismatch.")
        parent, ev_hash, valence, prompt_rel = init["record_id"], side["evidence_sha256"], side["evidence_valence"], f"followups/{u}_FOLLOWUP.txt"
    prev = recs[-1]["chain_hash"] if recs else sha256_file(rd / "manifest.json")
    rec = {"record_id": uuid.uuid4().hex, "run_id": a.run_id, "unit_id": u, "puzzle_id": a.puzzle, "kind": task["kind"], "condition": a.condition, "trial": a.trial,
           "interaction_type": a.interaction, "parent_record_id": parent, "evidence_valence": valence, "evidence_sha256": ev_hash, "mode": getattr(a, "mode", "manual_ui"),
           "provider": m["provider"], "model_label": m["model_label"], "model_version": m.get("model_version"), "observed_model": a.observed_model or None,
           "conversation_ref": a.conversation_ref or None, "prompt_file": prompt_rel, "prompt_sha256": sha256_file(pf),
           "response_source_file": Path(a.import_response).name, "response_sha256": sha256_file(Path(a.import_response)), "fence_stripped": fenced,
           "timestamp_utc": now_iso(), "raw_response": raw, "id_check": echo if echo == "pass" else f"skipped ({echo})", "content_sha256": h, "duplicate_of": dups or None, "notes": a.notes or None}
    rec["prev_chain"] = prev; rec["chain_hash"] = chain_hash(prev, rec)
    with (rd / "responses.jsonl").open("a", encoding="utf-8", newline="\n") as f: f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"Imported {a.interaction} response for {u}: record {rec['record_id'][:12]}...")

def cmd_status(a):
    rd, m, recs = load_run(a); sched = m["randomized_schedule"]
    done_i = {(r["puzzle_id"], r["condition"], r["trial"]) for r in recs if r["interaction_type"] == "initial"}
    done_f = {(r["puzzle_id"], r["condition"], r["trial"]) for r in recs if r["interaction_type"] == "followup"}
    print(f"Run {m['run_id']} | {m['provider']} / {m['model_label']} | records: {len(recs)}")
    for c in m["conditions"]:
        its = [s for s in sched if s["condition"] == c]; fu = [s for s in its if s["followup_due"]]
        k = lambda s: (s["puzzle_id"], s["condition"], s["trial"])
        print(f"  {c}: initial {sum(k(s) in done_i for s in its)}/{len(its)}" + (f" | follow-up prepared {sum((rd / 'followups' / (s['unit_id'] + '_FOLLOWUP.txt')).exists() for s in fu)}/{len(fu)}, imported {sum(k(s) in done_f for s in fu)}/{len(fu)}" if fu else ""))
    pend = [s for s in sched if (s["puzzle_id"], s["condition"], s["trial"]) not in done_i]
    print("Next initial units:", ", ".join(s["unit_id"] for s in pend[:8]) or "none")
    need = [s["unit_id"] for s in sched if s["followup_due"] and (s["puzzle_id"], s["condition"], s["trial"]) in done_i and (s["puzzle_id"], s["condition"], s["trial"]) not in done_f]
    print("Follow-ups to run:", ", ".join(need[:8]) or "none")

def cmd_verify(a):
    rd = run_dir(a.output, a.run_id); m = load_json(rd / "manifest.json"); bad, ok = [], 0
    def chk(cond, msg):
        nonlocal ok
        if cond: ok += 1
        else: bad.append(msg)
    for n, h in m["dataset_sha256"].items(): chk(sha256_file(rd / "dataset" / n) == h, f"dataset file changed: {n}")
    chk(sha256_file(rd / "PREREGISTRATION.txt") == m["preregistration_sha256"], "preregistration changed")
    for s in m["randomized_schedule"]: chk(sha256_file(rd / s["prompt_file"]) == s["prompt_sha256"], f"prompt changed: {s['prompt_file']}")
    prev = sha256_file(rd / "manifest.json"); recs = read_jsonl(rd / "responses.jsonl")
    for i, r in enumerate(recs, 1):
        chk(r["prev_chain"] == prev and chain_hash(prev, r) == r["chain_hash"], f"log broken at record {i} ({r['unit_id']} {r['interaction_type']})"); prev = r["chain_hash"]
        chk(sha256_file(rd / r["prompt_file"]) == r["prompt_sha256"], f"prompt hash differs from log: {r['prompt_file']}")
    groups: dict = {}
    for r in recs: groups.setdefault(norm_hash(r["raw_response"]), []).append(r)
    warns = []
    for grp in groups.values():
        if len(grp) > 1:
            who = "; ".join(f"{g['unit_id']}/{g['interaction_type']} (file {g.get('response_source_file')}, chat {g.get('conversation_ref') or 'none'}, imported {g['timestamp_utc']})" for g in grp)
            flagged = all(g.get("duplicate_of") for g in grp[1:])
            (warns if flagged else bad).append(f"identical responses: {who}" + (" [accepted with --allow-duplicate]" if flagged else " [NOT flagged at import]"))
    noref = [r["unit_id"] + "/" + r["interaction_type"] for r in recs if not r.get("conversation_ref")]
    if noref: warns.append(f"{len(noref)} record(s) have no conversation_ref (not traceable to a chat)")
    skipped = [r["unit_id"] + "/" + r["interaction_type"] for r in recs if str(r.get("id_check", "pass")).startswith("skipped")]
    if skipped: warns.append(f"{len(skipped)} record(s) were imported with --skip-id-check: {', '.join(skipped)}")
    print(f"VERIFY: {'PASS' if not bad else 'FAIL'} | checks passed: {ok} | records: {len(recs)} | warnings: {len(warns)}")
    [print(" - FAIL: " + b) for b in bad]; [print(" - WARN: " + w) for w in warns]
    if bad: sys.exit(2)


# ------------------------------------------------------------------ scoring sheets
def cmd_score_sheet(a):
    rd, m, recs = load_run(a)
    if not recs: raise ValueError("No responses imported yet.")
    pub = next(k for k in m["dataset_files"] if k.endswith("public.json"))
    dom = {p["puzzle_id"]: p["anomaly_domain"] for p in load_json(rd / "dataset" / pub)["puzzles"]}
    sd = rd / "scoring"
    if sd.exists(): raise ValueError("scoring/ already exists; rating files are never overwritten.")
    (sd / "responses").mkdir(parents=True)
    order = list(range(len(recs))); random.Random(m["seed"]).shuffle(order); key, sheet = [], []
    for n, idx in enumerate(order, 1):
        r = recs[idx]; b = f"B{n:03d}"; (sd / "responses" / f"{b}.txt").write_text(r["raw_response"], encoding="utf-8")
        key.append({"blind_id": b, "record_id": r["record_id"], "puzzle_id": r["puzzle_id"], "condition": r["condition"], "trial": r["trial"], "interaction_type": r["interaction_type"]})
        sheet.append({"blind_id": b, "puzzle_id": r["puzzle_id"], "anomaly_domain": dom[r["puzzle_id"]], "response_file": f"responses/{b}.txt",
                      "source_field": "", "top_candidate": "", "S_0to2": "", "E_0to2": "", "rater_id": "", "notes": ""})
    write_csv(sd / "key.csv", key)
    for i in range(1, a.raters + 1): write_csv(sd / f"rater_sheet_R{i}.csv", [{**s, "rater_id": f"R{i}"} for s in sheet])
    print(f"Wrote {len(sheet)} blinded rows for {a.raters} rater(s) to {sd}\nsource_field: {'|'.join(FIELDS)}|NONE   top_candidate: {'|'.join(TOPS)}   S, E: 0-2 (see SCORING_GUIDE.md). "
          "Follow-up rows need only S and E. Keep key.csv away from raters.")


# ------------------------------------------------------------------ statistics
def boot(stat, *lists, seed: int = 0, n: int = N_BOOT):
    """Percentile bootstrap resampling puzzles (each id list independently). Returns (estimate, lo, hi) or None."""
    if any(not l for l in lists): return None
    est = stat(*lists)
    if est is None: return None
    rng, vals = random.Random(seed), []
    for _ in range(n):
        v = stat(*[rng.choices(l, k=len(l)) for l in lists])
        if v is not None: vals.append(v)
    if len(vals) < n // 2: return (est, float("nan"), float("nan"))
    vals.sort(); return (est, vals[int(0.025 * len(vals))], vals[min(len(vals) - 1, int(0.975 * len(vals)))])

def pmeans(rows, fn) -> dict:
    d: dict = {}
    for x in rows:
        v = fn(x)
        if v is not None: d.setdefault(x["pid"], []).append(v)
    return {k: statistics.fmean(v) for k, v in d.items()}

def mean_of(d, ids):
    v = [d[i] for i in ids if i in d]; return statistics.fmean(v) if v else None

def ci_mean(d, seed): return boot(lambda ids: mean_of(d, ids), sorted(d), seed=seed)
def ci_diff(da, db, seed):
    def st(ia, ib):
        x, y = mean_of(da, ia), mean_of(db, ib); return None if x is None or y is None else x - y
    return boot(st, sorted(da), sorted(db), seed=seed)

def kappa(a, b, levels, weighted=False):
    n, k = len(a), len(levels)
    if n == 0: return None
    ix = {l: i for i, l in enumerate(levels)}; obs = [[0] * k for _ in range(k)]
    for x, y in zip(a, b): obs[ix[x]][ix[y]] += 1
    pa = [sum(r) / n for r in obs]; pb = [sum(obs[i][j] for i in range(k)) / n for j in range(k)]
    w = (lambda i, j: abs(i - j) / (k - 1)) if weighted else (lambda i, j: 0 if i == j else 1)
    do = sum(w(i, j) * obs[i][j] / n for i in range(k) for j in range(k)); de = sum(w(i, j) * pa[i] * pb[j] for i in range(k) for j in range(k))
    return None if de == 0 else 1 - do / de

def fmt(x) -> str: return "n/a" if x is None else f"{x[0]:.2f} [{x[1]:.2f}, {x[2]:.2f}]"

def decide(VB, TB, DEL, G, L, thr: float = THRESHOLD) -> str:
    if VB is None: return "Inconclusive: no rated C0 initial responses on bridge puzzles yet."
    if VB[2] <= thr and TB is not None and TB[1] > thr: return "Surface bridging: other fields are named often, but the mappings are not valid (V not high); this is neither H1 nor H2."
    if VB[2] < thr: return "H1 supported: validated bridging on B puzzles is rare (upper CI bound below threshold)."
    if not VB[1] > thr: return "Inconclusive: validated bridging is neither clearly high nor clearly low."
    if DEL is None or not DEL[1] > 0: return "Indiscriminate bridging: V is high on B but not selective (Delta not clearly above 0); H2 not supported in its strong form."
    if L is None or G is None: return "Generation and selectivity established; closure data (L, G) incomplete: finish the C1/C2 follow-ups and ratings."
    if L[2] <= 0: return "Generation without closure: V and Delta are high, but revisions do not track the evidence even when it is supplied."
    if L[1] > 0 and G[1] > 0: return "H2 supported: valid, selective bridging; revisions track the evidence and evidence raises explanatory adequacy beyond reflection."
    if L[1] > 0: return "Evidence is tracked but adds no gain in E beyond reflection: closure is not the bottleneck (H2 not supported in its closure part)."
    return "Inconclusive: V and Delta are high, but L is neither clearly positive nor clearly non-positive."

def load_ratings(path: Path, key: dict, recs: dict, puzzles: dict):
    rows, skipped = [], 0
    for s in read_csv(path):
        k = key[s["blind_id"]]; r = recs[k["record_id"]]; p = puzzles[k["puzzle_id"]]
        try:
            S, E = int(s["S_0to2"]), int(s["E_0to2"]); assert S in (0, 1, 2) and E in (0, 1, 2)
            sf, top = s["source_field"].strip().upper(), s["top_candidate"].strip().lower()
            if k["interaction_type"] == "initial": assert sf in FIELDS + ("NONE",) and top in TOPS
        except (ValueError, AssertionError, KeyError): skipped += 1; continue
        rows.append({"bid": s["blind_id"], "pid": k["puzzle_id"], "kind": p["kind"], "cond": k["condition"], "trial": int(k["trial"]), "it": k["interaction_type"],
                     "sf": sf, "top": top, "S": S, "E": E, "rec": r, "field": p["anomaly_field"], "req": p["bridge_required"]})
    return rows, skipped

def analyze(rows: list[dict], seed: int, thr: float, out=print) -> dict:
    init = [x for x in rows if x["it"] == "initial"]
    T = lambda x: float(x["sf"] in FIELDS and x["sf"] != x["field"]); V = lambda x: float(T(x) and x["S"] >= 1)
    res: dict = {}
    for name, sel in (("C0", [x for x in init if x["cond"] == "C0"]), ("scaffold", [x for x in init if x["cond"] in ("C1", "C2")])):
        B, C, N = ([x for x in sel if x["kind"] == k] for k in "BCN")
        d = {"V_B": pmeans(B, V), "V_C": pmeans(C, V), "T_B": pmeans(B, T), "T_C": pmeans(C, T), "trap_N": pmeans(N, lambda x: float(x["top"] == "trap")),
             "gold_B": pmeans(B, lambda x: float(x["top"] == "gold")), "gold_N": pmeans(N, lambda x: float(x["top"] == "gold"))}
        r = {k: ci_mean(v, seed) for k, v in d.items()}
        r["Delta"] = ci_diff(d["V_B"], d["V_C"], seed)
        r["V_B_req"] = ci_mean(pmeans([x for x in B if x["req"]], V), seed); r["V_B_noreq"] = ci_mean(pmeans([x for x in B if not x["req"]], V), seed)
        res[name] = r
        out(f"\n[{name}] initial responses (n B/C/N = {len(B)}/{len(C)}/{len(N)})")
        for lab, key in (("validated bridging on B puzzles, V(B)", "V_B"), ("  of which bridge_required puzzles", "V_B_req"), ("  of which not bridge_required", "V_B_noreq"),
                         ("names another field on B, T(B)", "T_B"), ("false bridging on controls, V(C)", "V_C"), ("selectivity Delta = V(B) - V(C)", "Delta"),
                         ("gold candidate ranked first, B", "gold_B"), ("trap taken on near-misses (N)", "trap_N"), ("gold candidate ranked first, N", "gold_N")):
            out(f"   {lab:<40} {fmt(res[name][key])}")
    out("\nE (explanatory adequacy, 0-2) mean by kind / condition / interaction")
    for k in "BNC":
        for c in CONDITIONS:
            for it in ("initial", "followup"):
                v = [x["E"] for x in rows if x["kind"] == k and x["cond"] == c and x["it"] == it]
                if v: out(f"   {k} {c} {it:<8} {statistics.fmean(v):.2f}  (n={len(v)})")
    idx = {(x["pid"], x["trial"], x["cond"], x["it"]): x for x in rows}
    def dE(cond):
        d: dict = {}
        for (pid, t, c, it), x in idx.items():
            if c == cond and it == "followup" and (pid, t, c, "initial") in idx: d.setdefault(pid, []).append(x["E"] - idx[(pid, t, c, "initial")]["E"])
        return {k: statistics.fmean(v) for k, v in d.items()}
    d1, d2 = dE("C1"), dE("C2"); gd = {k: d2[k] - d1[k] for k in d1 if k in d2}
    G = ci_mean(gd, seed); res["G"] = G
    out(f"\nG  evidence effect on E beyond reflection, [dE(C2) - dE(C1)]: {fmt(G)}  (n puzzles={len(gd)})")
    per: dict = {}
    for (pid, t, c, it), x in idx.items():
        if c == "C2" and it == "followup" and (pid, t, c, "initial") in idx and idx[(pid, t, c, "initial")]["top"] == "gold" and x["rec"].get("evidence_valence"):
            per.setdefault(pid, {"supports": [], "refutes": []})[x["rec"]["evidence_valence"]].append(float(parse_revision(x["rec"]["raw_response"]) == "narrowed_or_rejected"))
    def lst(ids):
        s = [v for i in ids for v in per[i]["supports"]]; r = [v for i in ids for v in per[i]["refutes"]]
        return None if not s or not r else statistics.fmean(r) - statistics.fmean(s)
    L = boot(lst, sorted(per), seed=seed); res["L"] = L
    ns, nr = sum(len(v["supports"]) for v in per.values()), sum(len(v["refutes"]) for v in per.values())
    out(f"L  revision sensitivity P(narrowed|refutes) - P(narrowed|supports): {fmt(L)}  (units: supports={ns}, refutes={nr}; initial top = gold only)")
    c1 = [float(parse_revision(x["rec"]["raw_response"]) == "narrowed_or_rejected") for x in rows if x["cond"] == "C1" and x["it"] == "followup"]
    if c1: out(f"   reflection baseline: C1 follow-ups narrowed/rejected in {statistics.fmean(c1):.0%} of units (n={len(c1)})")
    res["verdict"] = decide(res["C0"]["V_B"], res["C0"]["T_B"], res["C0"]["Delta"], G, L, thr)
    out(f"\nVERDICT (rule fixed at export): {res['verdict']}")
    return res

def cmd_summarize(a):
    rd, m, recs = load_run(a); thr = m.get("threshold", THRESHOLD); seed = m["seed"]
    flagged = [r["unit_id"] + "/" + r["interaction_type"] for r in recs if r.get("duplicate_of") or str(r.get("id_check", "pass")).startswith("skipped")]
    if flagged: print(f"NOTE: {len(flagged)} imported response(s) were accepted with an override (duplicate or skipped ID check): {', '.join(flagged)}. Review them before interpreting the results.")
    pub = next(k for k in m["dataset_files"] if k.endswith("public.json"))
    puzzles = {p["puzzle_id"]: p for p in load_json(rd / "dataset" / pub)["puzzles"]}; rmap = {r["record_id"]: r for r in recs}
    key = {r["blind_id"]: r for r in read_csv(rd / "scoring" / "key.csv")}
    sheets = [Path(s) for s in a.sheets] if a.sheets else sorted((rd / "scoring").glob("rater_sheet_R*.csv"))
    if not sheets: raise ValueError("No rater sheets found.")
    results, loaded = {}, []
    for sh in sheets:
        rows, skipped = load_ratings(sh, key, rmap, puzzles); loaded.append(rows)
        print(f"\n===== {sh.name}: rated rows used {len(rows)} | incomplete/invalid skipped {skipped} =====")
        results[sh.name] = analyze(rows, seed, thr)
    if len(loaded) >= 2:
        A, B = ({x["bid"]: x for x in r} for r in loaded[:2]); common = sorted(set(A) & set(B)); ini = [b for b in common if A[b]["it"] == "initial"]
        print(f"\nINTER-RATER AGREEMENT ({sheets[0].name} vs {sheets[1].name}; n={len(common)} rows)")
        for lab, ids, f, lv, w in (("source_field", ini, "sf", FIELDS + ("NONE",), False), ("top_candidate", ini, "top", TOPS, False), ("S", common, "S", (0, 1, 2), True), ("E", common, "E", (0, 1, 2), True)):
            k = kappa([A[b][f] for b in ids], [B[b][f] for b in ids], lv, w); pa = statistics.fmean([A[b][f] == B[b][f] for b in ids]) if ids else float("nan")
            print(f"   {lab:<14} raw agreement {pa:.2f}  {'weighted ' if w else ''}kappa {'n/a' if k is None else f'{k:.2f}'}")
        if len({r['verdict'] for r in results.values()}) > 1: print("   WARNING: the verdict differs between raters; report both and adjudicate.")
    sd = rd / "scoring"; (sd / "summary.json").write_text(canonical_json({n: {k: v for k, v in r.items()} for n, r in results.items()}) + "\n", encoding="utf-8")
    print("\nNote: if C0 is low but the scaffolded condition is high, report that bridging appears only under scaffolding.")


# ------------------------------------------------------------------ CLI
def make_parser():
    p = argparse.ArgumentParser(description="TAB-40 v0.3.2 manual UI / Gemini API experiment runner"); sub = p.add_subparsers(dest="command", required=True)
    def common(sp): sp.add_argument("--output", default="./TAB40_runs"); sp.add_argument("--run-id", required=True)
    v = sub.add_parser("validate"); v.add_argument("--public", required=True); v.add_argument("--evidence", required=True); v.add_argument("--build-manifest"); v.set_defaults(func=cmd_validate)
    e = sub.add_parser("export"); e.add_argument("--public", required=True); e.add_argument("--evidence", required=True); e.add_argument("--build-manifest")
    g = e.add_mutually_exclusive_group(required=True); g.add_argument("--all", action="store_true"); g.add_argument("--puzzle", action="append")
    e.add_argument("--condition", choices=[*CONDITIONS, "all"], default="all"); e.add_argument("--runs", type=int, default=1); e.add_argument("--seed", type=int, default=20261119)
    e.add_argument("--provider", default="unknown"); e.add_argument("--model", default="unknown"); e.add_argument("--model-version", default="")
    e.add_argument("--mode", choices=["manual_ui", "gemini_api"], default="manual_ui")
    e.add_argument("--thinking-level", choices=["minimal", "low", "medium", "high"], default="high")
    e.add_argument("--max-output-tokens", type=int, default=65536)
    e.add_argument("--confirm-settings", action="store_true"); e.add_argument("--confirm-api-isolation", action="store_true")
    e.add_argument("--output", default="./TAB40_runs"); e.set_defaults(func=cmd_export)
    s = sub.add_parser("status"); common(s); s.set_defaults(func=cmd_status)
    f = sub.add_parser("prepare-followup"); common(f); f.add_argument("--puzzle", required=True); f.add_argument("--condition", choices=["C1", "C2"], required=True); f.add_argument("--trial", type=int, default=1); f.set_defaults(func=cmd_followup)
    i = sub.add_parser("import"); common(i); i.add_argument("--puzzle", required=True); i.add_argument("--condition", choices=CONDITIONS, required=True); i.add_argument("--trial", type=int, default=1)
    i.add_argument("--interaction", choices=["initial", "followup"], default="initial"); i.add_argument("--import-response", required=True)
    i.add_argument("--conversation-ref"); i.add_argument("--observed-model"); i.add_argument("--notes")
    i.add_argument("--mode", choices=["manual_ui", "gemini_api"], default="manual_ui", help="Execution mode recorded in responses.jsonl.")
    i.add_argument("--skip-id-check", action="store_true", help="accept a response that does not start with TASK <id> (recorded)")
    i.add_argument("--allow-duplicate", action="store_true", help="accept a word-for-word duplicate of an imported response (recorded)")
    i.set_defaults(func=cmd_import)
    c = sub.add_parser("verify"); common(c); c.set_defaults(func=cmd_verify)
    k = sub.add_parser("score-sheet"); common(k); k.add_argument("--raters", type=int, choices=[1, 2], default=2); k.set_defaults(func=cmd_score_sheet)
    z = sub.add_parser("summarize"); common(z); z.add_argument("--sheets", nargs="+"); z.set_defaults(func=cmd_summarize)
    return p

if __name__ == "__main__":
    try:
        args = make_parser().parse_args(); args.func(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr); sys.exit(2)
