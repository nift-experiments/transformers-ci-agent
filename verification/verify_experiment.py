#!/usr/bin/env python3
"""Verification for the Transformers CI task-runner experiment result artifacts."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
p = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "results" / "results.json"
r = json.loads(p.read_text())
issues = []
sc = r.get("scenarios", {})
if not sc.get("nift_task_overhead", {}).get("all_rc0"): issues.append("noop Nift task failed")
if sc.get("nift_task_overhead", {}).get("median_ms", 9999) > 500: issues.append("Nift task overhead > 500 ms")
cc = sc.get("checker_cache", {})
if not all(cc.get(k, {}).get("rc") == 0 for k in ("cold", "warm", "after_doc_edit", "after_revert")): issues.append("checker cache scenarios failed")
dep = sc.get("dependency_selection", {})
if not dep: issues.append("dependency selection scenarios missing")
for k, v in dep.items():
    if not v.get("match"): issues.append(f"dependency selection mismatch: {k}")
    if not v.get("nift", {}).get("rc") == 0: issues.append(f"Nift fetch-tests failed: {k}")
seq = sc.get("agent_edit_sequence", {})
if not seq.get("ok") or seq.get("edits") != r.get("sequence_edits"): issues.append("agent edit sequence failed")
if not r.get("pass"): issues.append("result pass flag is false")
out = {"verified": not issues, "issues": issues, "scenarios": r.get("scenario_names", [])}
print(json.dumps(out, indent=2))
if issues: raise SystemExit(1)
