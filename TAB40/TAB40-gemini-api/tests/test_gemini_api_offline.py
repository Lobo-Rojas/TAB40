#!/usr/bin/env python3
"""Offline integration test for the TAB-40 Gemini API runner.

No network request is made and no real API key is used. A fake model response
is injected to test export, stateless request construction, follow-up handling,
response-file naming, import logging, and run verification.
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent  # repository root (tests/ sits one level below it)
RUNNER = HERE / "run_transversal_benchmark.py"
API_SCRIPT = HERE / "run_gemini_api.py"
DATASET = HERE / "dataset"
MODEL = "gemini-3.5-flash-lite"


def run(command: list[str]) -> str:
    result = subprocess.run(command, cwd=HERE, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed ({result.returncode}): {' '.join(command)}\n"
            f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
        )
    return result.stdout


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="tab40_gemini_offline_") as tmp:
        root = Path(tmp) / "TAB40_runs"

        validation = run([
            sys.executable, str(RUNNER), "validate",
            "--public", str(DATASET / "TAB40_public.json"),
            "--evidence", str(DATASET / "TAB40_evidence.json"),
            "--build-manifest", str(DATASET / "BUILD_MANIFEST.json"),
        ])
        assert "DATASET VALIDATION: PASS" in validation

        export = run([
            sys.executable, str(RUNNER), "export",
            "--public", str(DATASET / "TAB40_public.json"),
            "--evidence", str(DATASET / "TAB40_evidence.json"),
            "--build-manifest", str(DATASET / "BUILD_MANIFEST.json"),
            "--all", "--condition", "all", "--runs", "1", "--seed", "20261125",
            "--provider", "Google AI Studio / Gemini Developer API",
            "--model", MODEL, "--model-version", MODEL,
            "--mode", "gemini_api", "--thinking-level", "high",
            "--max-output-tokens", "65536", "--confirm-api-isolation",
            "--output", str(root),
        ])
        match = re.search(r"Run created: (\S+)", export)
        assert match, export
        run_id = match.group(1)

        dry = run([
            sys.executable, str(API_SCRIPT), "--output", str(root),
            "--run-id", run_id, "--dry-run",
        ])
        assert "Pending API calls: 200" in dry
        assert "Private gold payload: absent" in dry

        spec = importlib.util.spec_from_file_location("tab40_gemini_api_offline", API_SCRIPT)
        if spec is None or spec.loader is None:
            raise RuntimeError("Could not load run_gemini_api.py for the offline test.")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        observed_requests: list[list[dict]] = []

        def fake_key() -> str:
            return "NOT-A-REAL-API-KEY"

        def fake_api_request(**kwargs):
            contents = kwargs["contents"]
            observed_requests.append(contents)
            assert contents[-1]["role"] == "user"
            text = contents[0]["parts"][0]["text"]
            task_match = re.search(r"^TASK\s+([BNC]\d{2})", text, re.M)
            assert task_match, text[:120]
            puzzle_id = task_match.group(1)
            kind = "initial" if len(contents) == 1 else "followup"
            if kind == "followup":
                assert [turn["role"] for turn in contents] == ["user", "model", "user"]
            else:
                assert [turn["role"] for turn in contents] == ["user"]
            answer = f"TASK {puzzle_id}\nSynthetic {kind} response for software testing.\nREVISION: unchanged_open"
            metadata = {
                "http_status": 200,
                "response_id": "offline-test-response",
                "model_version": "offline-test-stub",
                "finish_reason": "STOP",
                "usage_metadata": {"promptTokenCount": 3, "candidatesTokenCount": 5},
                "candidate_count": 1,
                "attempts_used": 1,
            }
            return answer, metadata

        module.get_api_key = fake_key
        module.api_request = fake_api_request
        previous_argv = sys.argv[:]
        try:
            sys.argv = [
                str(API_SCRIPT), "--output", str(root), "--run-id", run_id,
                "--limit-api-calls", "3", "--delay-seconds", "0",
            ]
            assert module.main() == 0
        finally:
            sys.argv = previous_argv

        run_dir = root / run_id
        saved = list((run_dir / "responses").glob("*.txt"))
        records = [json.loads(line) for line in (run_dir / "responses.jsonl").read_text().splitlines() if line.strip()]
        api_calls = [json.loads(line) for line in (run_dir / "api_calls.jsonl").read_text().splitlines() if line.strip()]
        assert len(observed_requests) == 3
        assert len(saved) == 3
        assert len(records) == 3
        assert len(api_calls) == 3
        assert all(record.get("mode") == "gemini_api" for record in records)
        assert all(record.get("response_source_file", "").endswith(".txt") for record in records)
        assert not (run_dir / "dataset" / "TAB40_gold.json").exists()

        verification = run([
            sys.executable, str(RUNNER), "verify",
            "--output", str(root), "--run-id", run_id,
        ])
        assert "VERIFY: PASS" in verification

    print("Offline validation: PASS")
    print("API-mode export (120 initial + 80 follow-ups): PASS")
    print("Dry-run (200 planned requests, no key/network): PASS")
    print("Initial/follow-up isolation and response import: PASS")
    print("Response filenames and audit logs: PASS")
    print("Gold file excluded from run: PASS")
    print("Tamper-evident run verification: PASS")
    print("TAB-40 Gemini API OFFLINE INTEGRATION TEST: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
