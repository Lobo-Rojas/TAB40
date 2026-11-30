#!/usr/bin/env python3
"""Run an exported TAB-40 v4 experiment through the Gemini Developer API.

- Each INITIAL unit is a stateless, one-user-turn generateContent request.
- Each C1/C2 follow-up is a separate request containing only that unit's
  initial prompt, initial model response, and its generated follow-up prompt.
- No tools, search grounding, code execution, files, or external context are sent.
- Responses are saved in <run_dir>/responses/ using the prompt filename.
- Responses are imported into the TAB-40 append-only log via the benchmark runner.

Standard library only. API key comes from GEMINI_API_KEY or a hidden prompt.
"""
from __future__ import annotations

import argparse
import datetime as dt
import getpass
import hashlib
import json
import os
import random
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_MODEL = "gemini-3.5-flash-lite"
API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
RETRYABLE_HTTP = {408, 429, 500, 502, 503, 504}


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cannot read JSON file {path}: {exc}") from exc
    if not isinstance(obj, dict):
        raise RuntimeError(f"Expected a JSON object in {path}")
    return obj


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"Invalid JSONL in {path}, line {lineno}: {exc}") from exc
            if isinstance(value, dict):
                rows.append(value)
    return rows


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def import_records(records: list[dict[str, Any]]) -> dict[tuple[str, str, int, str], dict[str, Any]]:
    return {
        (r["puzzle_id"], r["condition"], int(r["trial"]), r["interaction_type"]): r
        for r in records
    }


def get_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key
    key = getpass.getpass("Gemini API key (input hidden; not saved): ").strip()
    if not key:
        raise RuntimeError("No API key supplied. Set GEMINI_API_KEY or enter the key at the hidden prompt.")
    return key


def api_request(
    *,
    api_key: str,
    model: str,
    contents: list[dict[str, Any]],
    thinking_level: str,
    max_output_tokens: int,
    timeout: int,
    retries: int,
) -> tuple[str, dict[str, Any]]:
    """Call native Gemini generateContent. No tools/system instruction are included."""
    if not contents or contents[-1].get("role") != "user":
        raise RuntimeError("Gemini 3.5 Flash-Lite requests must end with a user turn; refusing an invalid/context-leaking payload.")
    allowed_roles = {"user", "model"}
    if any(item.get("role") not in allowed_roles for item in contents):
        raise RuntimeError("Unexpected conversation role in API payload.")
    url = f"{API_BASE}/{model}:generateContent"
    payload = {
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": max_output_tokens,
            "thinkingConfig": {"thinkingLevel": thinking_level},
        },
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    last_error: Exception | None = None
    attempts_used = 0
    for attempt in range(retries + 1):
        attempts_used = attempt + 1
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                body = response.read().decode("utf-8", errors="replace")
                parsed = json.loads(body)
                break
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            last_error = RuntimeError(f"Gemini API HTTP {exc.code}: {body[:2500]}")
            if exc.code not in RETRYABLE_HTTP or attempt >= retries:
                raise last_error from exc
            retry_after = exc.headers.get("Retry-After")
            try:
                wait = float(retry_after) if retry_after else min(60.0, 2.0 ** attempt + random.random())
            except ValueError:
                wait = min(60.0, 2.0 ** attempt + random.random())
            print(f"  API returned HTTP {exc.code}; retrying in {wait:.1f}s ({attempt + 1}/{retries}).", flush=True)
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = RuntimeError(f"Gemini API connection/response error: {exc}")
            if attempt >= retries:
                raise last_error from exc
            wait = min(60.0, 2.0 ** attempt + random.random())
            print(f"  Connection/response error; retrying in {wait:.1f}s ({attempt + 1}/{retries}).", flush=True)
            time.sleep(wait)
    else:
        raise last_error or RuntimeError("Gemini API request failed without a response.")

    candidates = parsed.get("candidates") or []
    if not candidates:
        feedback = parsed.get("promptFeedback") or {}
        raise RuntimeError(f"Gemini returned no candidates. Prompt feedback: {feedback}. Response metadata: {parsed.get('usageMetadata', {})}")

    candidate = candidates[0]
    parts = (candidate.get("content") or {}).get("parts") or []
    text_parts = [p.get("text", "") for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)]
    answer = "".join(text_parts).strip()
    if not answer:
        raise RuntimeError(
            "Gemini returned a candidate without text. "
            f"finishReason={candidate.get('finishReason')!r}; safetyRatings={candidate.get('safetyRatings')!r}"
        )

    metadata = {
        "http_status": 200,
        "response_id": parsed.get("responseId"),
        "model_version": parsed.get("modelVersion"),
        "finish_reason": candidate.get("finishReason"),
        "usage_metadata": parsed.get("usageMetadata", {}),
        "candidate_count": len(candidates),
        "attempts_used": attempts_used,
    }
    return answer, metadata


def call_runner(runner: Path, args: list[str]) -> None:
    cmd = [sys.executable, str(runner), *args]
    proc = subprocess.run(cmd, text=True, capture_output=True)
    if proc.stdout.strip():
        print(proc.stdout.rstrip())
    if proc.returncode != 0:
        if proc.stderr.strip():
            print(proc.stderr.rstrip(), file=sys.stderr)
        raise RuntimeError(f"Benchmark runner command failed with exit code {proc.returncode}: {' '.join(cmd)}")


def verify_run_source_files(run_dir: Path, manifest: dict[str, Any]) -> dict[str, str]:
    """Verify the copied public/evidence inputs against BUILD_MANIFEST and run manifest.

    Only file hashes are read here. TAB40_gold.json is never opened, copied, or sent.
    """
    dataset_files = manifest.get("dataset_files")
    dataset_hashes = manifest.get("dataset_sha256")
    if not isinstance(dataset_files, dict) or not isinstance(dataset_hashes, dict):
        raise RuntimeError("Run manifest lacks dataset_files/dataset_sha256 provenance.")

    resolved: dict[str, Path] = {}
    for filename in ("TAB40_public.json", "TAB40_evidence.json", "BUILD_MANIFEST.json"):
        rel = dataset_files.get(filename)
        if not isinstance(rel, str):
            raise RuntimeError(f"The exported run does not contain {filename}; export again with --build-manifest.")
        candidate = (run_dir / rel).resolve()
        if run_dir.resolve() not in candidate.parents:
            raise RuntimeError(f"Unsafe dataset path in manifest for {filename}.")
        if not candidate.is_file():
            raise RuntimeError(f"Missing copied dataset file: {candidate}")
        expected_run_hash = dataset_hashes.get(filename)
        actual_run_hash = sha256_file(candidate)
        if expected_run_hash != actual_run_hash:
            raise RuntimeError(f"The copied {filename} no longer matches manifest.json.")
        resolved[filename] = candidate

    # Ensure no accidental gold payload was copied into the model-testing run.
    gold_path = run_dir / "dataset" / "TAB40_gold.json"
    if gold_path.exists():
        raise RuntimeError(
            "TAB40_gold.json was found inside the exported run. Remove it from the run directory; "
            "the API experiment must not expose private gold answers to the tested model."
        )

    build_manifest = load_json(resolved["BUILD_MANIFEST.json"])
    declared = build_manifest.get("files")
    if not isinstance(declared, dict):
        raise RuntimeError("Copied BUILD_MANIFEST.json has no 'files' hash map.")
    checked: dict[str, str] = {}
    for filename in ("TAB40_public.json", "TAB40_evidence.json"):
        expected = declared.get(filename)
        actual = sha256_file(resolved[filename])
        if not isinstance(expected, str) or expected.lower() != actual.lower():
            raise RuntimeError(f"{filename} does not match the SHA-256 recorded in BUILD_MANIFEST.json.")
        checked[filename] = actual
    return checked

def main() -> int:
    ap = argparse.ArgumentParser(
        description="Automatically execute all exported TAB-40 initial prompts and follow-ups through Gemini API."
    )
    ap.add_argument("--output", default="./TAB40_runs", help="Root containing exported run directories (default: ./TAB40_runs).")
    ap.add_argument("--run-id", required=True, help="Run ID printed by run_transversal_benchmark.py export.")
    ap.add_argument("--runner", default=str(Path(__file__).with_name("run_transversal_benchmark.py")), help="Path to the v4 benchmark runner (defaults to the copy beside this script).")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"Gemini model ID (default: {DEFAULT_MODEL}).")
    ap.add_argument("--thinking-level", choices=["minimal", "low", "medium", "high"], default="high")
    ap.add_argument("--max-output-tokens", type=int, default=65536)
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--retries", type=int, default=5)
    ap.add_argument("--delay-seconds", type=float, default=1.5, help="Pause between successful API calls.")
    ap.add_argument("--limit-api-calls", type=int, default=0, help="Stop after N new API calls; 0 means all remaining calls.")
    ap.add_argument("--dry-run", action="store_true", help="Validate the run and print the work plan without calling Gemini.")
    ap.add_argument("--allow-nonfull-run", action="store_true", help="Permit a run that is not exactly 120 initial + 80 follow-up units (e.g. pilot).")
    args = ap.parse_args()

    if args.max_output_tokens < 256 or args.max_output_tokens > 65536:
        raise RuntimeError("--max-output-tokens must be between 256 and 65536.")
    if args.delay_seconds < 0 or args.timeout < 1 or args.retries < 0 or args.limit_api_calls < 0:
        raise RuntimeError("Delay, timeout, retries and API-call limit must be non-negative (timeout must be positive).")

    root = Path(args.output).resolve()
    run_dir = root / args.run_id
    runner = Path(args.runner).resolve()
    if not run_dir.is_dir():
        raise RuntimeError(f"Run directory not found: {run_dir}")
    if not runner.is_file():
        raise RuntimeError(f"Cannot find benchmark runner: {runner}")

    manifest_path = run_dir / "manifest.json"
    manifest = load_json(manifest_path)
    if manifest.get("run_id") != args.run_id:
        raise RuntimeError("The run-id in manifest.json does not match --run-id.")
    if manifest.get("benchmark") != "TAB-40":
        raise RuntimeError("This does not appear to be a TAB-40 run.")
    if manifest.get("mode") != "gemini_api":
        raise RuntimeError(
            "This run was exported in manual-UI mode, not API mode. It cannot be reused for this API experiment. "
            "Create a NEW run with the bundled API-enabled runner using --mode gemini_api --confirm-api-isolation."
        )
    recorded_runner_hash = manifest.get("runner_sha256")
    current_runner_hash = sha256_file(runner)
    if recorded_runner_hash and recorded_runner_hash != current_runner_hash:
        raise RuntimeError(
            "The benchmark runner supplied to the API script is not the exact runner used to export this run. "
            "Use the bundled run_transversal_benchmark.py that created this run."
        )
    checked_dataset_hashes = verify_run_source_files(run_dir, manifest)
    if args.model != manifest.get("model_label"):
        raise RuntimeError(
            f"Requested model {args.model!r} does not match the preregistered model "
            f"{manifest.get('model_label')!r} in manifest.json. Export a new run to change models."
        )
    registered_api_config = manifest.get("api_generation_config") or {}
    if registered_api_config:
        if registered_api_config.get("thinking_level") != args.thinking_level:
            raise RuntimeError("--thinking-level does not match the preregistered API configuration in manifest.json.")
        if int(registered_api_config.get("max_output_tokens", -1)) != args.max_output_tokens:
            raise RuntimeError("--max-output-tokens does not match the preregistered API configuration in manifest.json.")
    schedule = manifest.get("randomized_schedule")
    if not isinstance(schedule, list) or not schedule:
        raise RuntimeError("manifest.json has no randomized_schedule.")

    # Full TAB-40 must be exactly 40 puzzles x 3 conditions, one repetition.
    planned_initial = int(manifest.get("planned_initial_units", -1))
    planned_followups = int(manifest.get("planned_followups", -1))
    if not args.allow_nonfull_run and (planned_initial != 120 or planned_followups != 80):
        raise RuntimeError(
            f"Expected full TAB-40 (120 initial + 80 follow-ups); manifest has {planned_initial} + {planned_followups}. "
            "Use --allow-nonfull-run only for a deliberate pilot."
        )

    response_dir = run_dir / "responses"
    response_dir.mkdir(exist_ok=True)
    log_path = run_dir / "responses.jsonl"
    api_log_path = run_dir / "api_calls.jsonl"
    errors_path = run_dir / "api_errors.jsonl"
    records = read_jsonl(log_path)
    modes = {r.get("mode", "manual_ui") for r in records}
    if modes and modes != {"gemini_api"}:
        raise RuntimeError(
            "This run already contains non-API responses. Do not mix manual UI and Gemini API data; "
            "export a fresh run directory for this model."
        )

    # Keep the run's source manifest and preregistration intact; create a separate API execution manifest.
    api_manifest_path = run_dir / "API_RUN_MANIFEST.json"
    api_config = {
        "execution_mode": "gemini_api_generateContent",
        "provider": "Google AI Studio / Gemini Developer API",
        "model_requested": args.model,
        "thinking_level": args.thinking_level,
        "max_output_tokens": args.max_output_tokens,
        "sampling_parameters": "provider defaults; temperature/topP/topK/seed are not explicitly set",
        "tools_attached": False,
        "google_search_grounding": False,
        "code_execution_tool": False,
        "state_policy": "one stateless request per initial unit; follow-up request contains only that unit's initial prompt, model response and generated follow-up prompt",
        "api_key_storage": "environment variable or hidden terminal prompt; never written to disk or prompt content",
        "runner_sha256": sha256_file(Path(__file__).resolve()),
        "benchmark_runner_sha256": current_runner_hash,
        "source_manifest_sha256": sha256_file(manifest_path),
        "dataset_sha256_verified_against_build_manifest": checked_dataset_hashes,
        "private_gold_payload_present": False,
    }
    addendum_path = run_dir / "API_PREREGISTRATION_ADDENDUM.txt"
    addendum_text = f"""TAB-40 API EXECUTION ADDENDUM
Created before this API execution begins: {now_iso()}
Base run: {args.run_id}
Provider: Google AI Studio / Gemini Developer API
Requested model ID: {args.model}
Thinking level: {args.thinking_level}
Maximum output tokens: {args.max_output_tokens}
Sampling parameters: provider defaults; temperature/topP/topK/seed are not explicitly set
Transport: native Gemini generateContent REST API
Verified input hashes: {json.dumps(checked_dataset_hashes, sort_keys=True)}
Private gold file: not copied into this run; not opened or transmitted

ISOLATION AND TOOL POLICY
- Every initial puzzle is sent as a separate, stateless generateContent request with one user message only.
- No content from another puzzle, condition, trial, response, or conversation is included.
- C1/C2 follow-ups are sent as a separate request containing only that unit's initial prompt, that unit's initial model response, and that unit's generated follow-up prompt.
- No tools field, Google Search grounding, URL context, function calling, or code execution tool is attached.
- No API systemInstruction is added; the benchmark's prompt text is sent as written.
- The API key is read from the environment or hidden terminal input; it is sent only in the x-goog-api-key HTTP header and is never written to prompt text or run files.
- The script does not read or transmit gold answers, scoring sheets, other run folders, or any unrelated files.
- Response text is saved with the exact prompt/follow-up filename inside this run's responses/ directory.

MODEL CONFIGURATION
The configured thinking level and output-token cap are fixed for this run. Actual backend modelVersion, finish reason, and token-usage metadata are recorded per request in api_calls.jsonl.
"""
    if addendum_path.exists():
        existing_addendum = addendum_path.read_text(encoding="utf-8")
        if (f"Requested model ID: {args.model}" not in existing_addendum
                or f"Thinking level: {args.thinking_level}" not in existing_addendum
                or f"Maximum output tokens: {args.max_output_tokens}" not in existing_addendum):
            raise RuntimeError("API_PREREGISTRATION_ADDENDUM.txt already exists with different settings.")
        addendum_hash = sha256_file(addendum_path)
    else:
        addendum_hash = sha256_text(addendum_text)
    api_config["api_preregistration_addendum"] = addendum_path.name
    api_config["api_preregistration_addendum_sha256"] = addendum_hash

    if api_manifest_path.exists():
        existing_config = load_json(api_manifest_path)
        for key in ("model_requested", "thinking_level", "max_output_tokens", "runner_sha256", "benchmark_runner_sha256", "source_manifest_sha256", "api_preregistration_addendum_sha256"):
            if existing_config.get(key) != api_config.get(key):
                raise RuntimeError(
                    f"API_RUN_MANIFEST.json already exists with a different {key}. "
                    "Do not change model/settings during a run; create a new export for a different configuration."
                )

    # Confirm that every scheduled initial prompt exists and still matches its export hash.
    for task in schedule:
        prompt_path = run_dir / task["prompt_file"]
        if not prompt_path.is_file():
            raise RuntimeError(f"Missing initial prompt: {prompt_path}")
        if sha256_file(prompt_path) != task["prompt_sha256"]:
            raise RuntimeError(f"Initial prompt hash mismatch; file may have been edited: {prompt_path}")

    idx = import_records(records)
    done_initial = sum((s["puzzle_id"], s["condition"], int(s["trial"]), "initial") in idx for s in schedule)
    done_followup = sum((s["puzzle_id"], s["condition"], int(s["trial"]), "followup") in idx for s in schedule if s.get("followup_due"))
    pending_initial = sum(
        1 for s in schedule
        if (s["puzzle_id"], s["condition"], int(s["trial"]), "initial") not in idx
    )
    pending_followup = sum(
        1 for s in schedule
        if s.get("followup_due")
        and (s["puzzle_id"], s["condition"], int(s["trial"]), "followup") not in idx
    )
    pending = pending_initial + pending_followup

    print(f"TAB-40 run: {args.run_id}")
    print(f"Model: {args.model} | thinking={args.thinking_level} | max output tokens={args.max_output_tokens}")
    print(f"Already imported: {done_initial}/{planned_initial} initial; {done_followup}/{planned_followups} follow-ups")
    print(f"Pending API calls: {pending}")
    print(f"Responses folder: {response_dir}")
    print("Verified source hashes:")
    for filename, digest in checked_dataset_hashes.items():
        print(f"  {filename}: {digest}")
    print("Private gold payload: absent from exported run.")
    print("Tools/search/code execution: none attached; no system instruction or other files are sent.")
    if args.dry_run:
        print("DRY RUN: no API key requested, no network request made, and no API manifest/addendum written.")
        return 0

    # Record immutable API settings before the first model request.
    if not addendum_path.exists():
        addendum_path.write_text(addendum_text, encoding="utf-8")
    if not api_manifest_path.exists():
        api_manifest_path.write_text(json.dumps(api_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    api_key = get_api_key()
    new_calls = 0

    def ensure_import(task: dict[str, Any], interaction: str, response_path: Path, observed_model: str | None) -> None:
        recs_now = read_jsonl(log_path)
        key = (task["puzzle_id"], task["condition"], int(task["trial"]), interaction)
        if key in import_records(recs_now):
            return
        call_runner(runner, [
            "import", "--output", str(root), "--run-id", args.run_id,
            "--puzzle", task["puzzle_id"], "--condition", task["condition"],
            "--trial", str(task["trial"]), "--interaction", interaction,
            "--import-response", str(response_path),
            "--conversation-ref", f"gemini-api:{args.run_id}/{task['unit_id']}",
            "--observed-model", observed_model or args.model,
            "--mode", "gemini_api",
            # C1 and C2 initial prompts are deliberately identical. A stochastic
            # model can still occasionally return identical text on independent
            # calls; preserve and flag that outcome rather than aborting the run.
            "--allow-duplicate",
        ])

    def save_api_response(
        task: dict[str, Any],
        interaction: str,
        prompt_path: Path,
        contents: list[dict[str, Any]],
    ) -> tuple[Path, str]:
        nonlocal new_calls
        target = response_dir / prompt_path.name
        if target.exists():
            raise RuntimeError(
                f"Response file already exists but is not imported: {target}. "
                "Inspect it; the runner will not overwrite an existing model response."
            )
        answer, meta = api_request(
            api_key=api_key,
            model=args.model,
            contents=contents,
            thinking_level=args.thinking_level,
            max_output_tokens=args.max_output_tokens,
            timeout=args.timeout,
            retries=args.retries,
        )
        # A MAX_TOKENS response is not a complete benchmark answer. Preserve it
        # separately for audit, but do not import it as a valid response.
        if meta.get("finish_reason") == "MAX_TOKENS":
            incomplete_dir = response_dir / "incomplete"
            incomplete_dir.mkdir(exist_ok=True)
            attempt_no = 1 + sum(1 for x in incomplete_dir.glob(f"{prompt_path.stem}*.txt"))
            incomplete_path = incomplete_dir / f"{prompt_path.stem}.attempt{attempt_no:02d}.incomplete.txt"
            incomplete_path.write_text(answer.rstrip() + "\n", encoding="utf-8")
            rec = {
                "timestamp_utc": now_iso(),
                "unit_id": task["unit_id"],
                "puzzle_id": task["puzzle_id"],
                "condition": task["condition"],
                "trial": int(task["trial"]),
                "interaction_type": interaction,
                "model_requested": args.model,
                **meta,
                "status": "incomplete_max_tokens",
                "request_contents_sha256": sha256_text(json.dumps(contents, ensure_ascii=False, sort_keys=True)),
                "response_sha256": sha256_file(incomplete_path),
                "response_file": f"responses/incomplete/{incomplete_path.name}",
            }
            append_jsonl(api_log_path, rec)
            new_calls += 1
            raise RuntimeError(
                f"Gemini stopped at MAX_TOKENS for {task['unit_id']} {interaction}. "
                f"Partial output preserved at {incomplete_path}. Increase --max-output-tokens in a new run; "
                "do not treat this partial response as a completed benchmark observation."
            )

        target.write_text(answer.rstrip() + "\n", encoding="utf-8")
        rec = {
            "timestamp_utc": now_iso(),
            "unit_id": task["unit_id"],
            "puzzle_id": task["puzzle_id"],
            "condition": task["condition"],
            "trial": int(task["trial"]),
            "interaction_type": interaction,
            "model_requested": args.model,
            **meta,
            "status": "completed",
            "request_contents_sha256": sha256_text(json.dumps(contents, ensure_ascii=False, sort_keys=True)),
            "response_sha256": sha256_file(target),
            "response_file": f"responses/{target.name}",
        }
        append_jsonl(api_log_path, rec)
        new_calls += 1
        observed = meta.get("model_version") or args.model
        ensure_import(task, interaction, target, observed)
        print(f"  Saved/imported {interaction}: {target.name} | finish={meta.get('finish_reason')} | usage={meta.get('usage_metadata', {})}", flush=True)
        return target, observed

    for task in schedule:
        pid, cond, trial = task["puzzle_id"], task["condition"], int(task["trial"])
        unit_key = (pid, cond, trial)
        initial_key = (*unit_key, "initial")
        followup_key = (*unit_key, "followup")
        initial_prompt_path = run_dir / task["prompt_file"]
        initial_response_path = response_dir / initial_prompt_path.name

        current_records = read_jsonl(log_path)
        current_idx = import_records(current_records)
        initial_rec = current_idx.get(initial_key)
        if not initial_rec:
            if initial_response_path.exists():
                # Recover a response saved just before a previous interruption.
                ensure_import(task, "initial", initial_response_path, args.model)
                current_records = read_jsonl(log_path)
                current_idx = import_records(current_records)
                initial_rec = current_idx.get(initial_key)
            else:
                prompt = initial_prompt_path.read_text(encoding="utf-8")
                contents = [{"role": "user", "parts": [{"text": prompt}]}]
                try:
                    save_api_response(task, "initial", initial_prompt_path, contents)
                except Exception as exc:
                    append_jsonl(errors_path, {"timestamp_utc": now_iso(), "unit_id": task["unit_id"], "interaction_type": "initial", "error": str(exc)})
                    raise
                if args.delay_seconds:
                    time.sleep(args.delay_seconds)
                if args.limit_api_calls and new_calls >= args.limit_api_calls:
                    print(f"Stopped at --limit-api-calls={args.limit_api_calls}; rerun the same command to resume.")
                    return 0
                current_records = read_jsonl(log_path)
                current_idx = import_records(current_records)
                initial_rec = current_idx.get(initial_key)

        if not task.get("followup_due") or followup_key in current_idx:
            continue

        # Ask the official runner to make the follow-up file from the public puzzle,
        # the imported initial response, and (for C2) the balanced evidence packet.
        followup_rel = f"followups/{task['unit_id']}_FOLLOWUP.txt"
        followup_prompt_path = run_dir / followup_rel
        followup_meta_path = run_dir / "followups" / f"{task['unit_id']}_FOLLOWUP.meta.json"
        if not followup_prompt_path.exists():
            call_runner(runner, [
                "prepare-followup", "--output", str(root), "--run-id", args.run_id,
                "--puzzle", pid, "--condition", cond, "--trial", str(trial),
            ])
        elif not followup_meta_path.exists():
            raise RuntimeError(f"Follow-up prompt exists without metadata; inspect this incomplete state: {followup_prompt_path}")

        # Verify follow-up hash against its preparation metadata before transmitting.
        followup_meta = load_json(followup_meta_path)
        if sha256_file(followup_prompt_path) != followup_meta.get("prompt_sha256"):
            raise RuntimeError(f"Follow-up prompt hash mismatch: {followup_prompt_path}")

        # Reconstruct the same unit's context only; no other unit's content is included.
        initial_prompt = initial_prompt_path.read_text(encoding="utf-8")
        # Use the exact raw text returned by Gemini (including any formatting
        # fences) to reconstruct the same-unit conversation. Fall back to the
        # normalized ledger text only if the response text file is unavailable.
        initial_response_path = response_dir / initial_prompt_path.name
        initial_response = (
            initial_response_path.read_text(encoding="utf-8")
            if initial_response_path.is_file()
            else initial_rec["raw_response"]
        )
        followup_prompt = followup_prompt_path.read_text(encoding="utf-8")
        followup_contents = [
            {"role": "user", "parts": [{"text": initial_prompt}]},
            {"role": "model", "parts": [{"text": initial_response}]},
            {"role": "user", "parts": [{"text": followup_prompt}]},
        ]
        followup_response_path = response_dir / followup_prompt_path.name
        if followup_key not in current_idx:
            if followup_response_path.exists():
                ensure_import(task, "followup", followup_response_path, args.model)
            else:
                try:
                    save_api_response(task, "followup", followup_prompt_path, followup_contents)
                except Exception as exc:
                    append_jsonl(errors_path, {"timestamp_utc": now_iso(), "unit_id": task["unit_id"], "interaction_type": "followup", "error": str(exc)})
                    raise
                if args.delay_seconds:
                    time.sleep(args.delay_seconds)
                if args.limit_api_calls and new_calls >= args.limit_api_calls:
                    print(f"Stopped at --limit-api-calls={args.limit_api_calls}; rerun the same command to resume.")
                    return 0

    final_records = read_jsonl(log_path)
    final_index = import_records(final_records)
    initial_done = sum((s["puzzle_id"], s["condition"], int(s["trial"]), "initial") in final_index for s in schedule)
    followup_done = sum((s["puzzle_id"], s["condition"], int(s["trial"]), "followup") in final_index for s in schedule if s.get("followup_due"))
    print(f"\nRUN STATUS: {initial_done}/{planned_initial} initial responses; {followup_done}/{planned_followups} follow-ups.")
    if initial_done == planned_initial and followup_done == planned_followups:
        print(f"All {planned_initial + planned_followups} model interactions have been saved in responses/ and imported into responses.jsonl.")
        call_runner(runner, ["verify", "--output", str(root), "--run-id", args.run_id])
    else:
        print("Run is partial. Rerun the same command to resume safely.")
        call_runner(runner, ["verify", "--output", str(root), "--run-id", args.run_id])
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted. Completed responses are saved and imported; rerun the same command to resume.", file=sys.stderr)
        raise SystemExit(130)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
