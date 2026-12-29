#!/usr/bin/env python3
"""Time-boxed Transformers CI task-runner experiment for Nift named tasks."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, statistics, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(os.environ.get("TRANSFORMERS_SRC", "/root/src/transformers"))
PY = os.environ.get("TRANSFORMERS_PYTHON", "/root/env/transformers/bin/python")
NIFT = os.environ.get("NIFT_BIN", "/root/bin/nift-4.24.0")
VARIANT = os.environ.get("CI_VARIANT", "agent" if ROOT.name.endswith("-agent") else "faithful")


def run(cmd, cwd, env, timeout=300):
    t0 = time.perf_counter()
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    return {"rc": p.returncode, "wall_s": round(time.perf_counter()-t0, 4), "stdout": p.stdout, "stderr": p.stderr}


def nift_task(task, worktree, out, extra_env=None, timeout=300):
    env = os.environ.copy()
    env.update({"TRANSFORMERS_REPO": str(worktree), "TRANSFORMERS_PYTHON": PY,
                "CI_OUT": str(out), "CI_VARIANT": VARIANT, "NIFT_BIN": NIFT})
    if extra_env: env.update(extra_env)
    r = run([NIFT, "run", task], ROOT, env, timeout)
    parsed = None
    for line in reversed(r["stdout"].splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try: parsed = json.loads(line); break
            except Exception: pass
    return {"task": task, "rc": r["rc"], "wall_s": r["wall_s"], "parsed": parsed, "stderr_tail": r["stderr"][-300:]}


def setup_worktree(path: Path):
    if path.exists():
        subprocess.run(["git", "-C", str(SRC), "worktree", "remove", "--force", str(path)], capture_output=True)
        shutil.rmtree(path, ignore_errors=True)
    subprocess.run(["git", "-C", str(SRC), "worktree", "add", "--detach", str(path), "HEAD"], check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "bench@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "Nift bench"], check=True)
    base = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["git", "-C", str(path), "branch", "-f", "main", base], check=True, capture_output=True)
    return base


def reset_worktree(wt: Path):
    subprocess.run(["git", "-C", str(wt), "reset", "--hard", "HEAD"], capture_output=True)
    subprocess.run(["git", "-C", str(wt), "clean", "-fd", "test_preparation"], capture_output=True)
    for p in (wt / "test_preparation",):
        shutil.rmtree(p, ignore_errors=True)
    # Remove checkers caches if untracked
    subprocess.run(["git", "-C", str(wt), "clean", "-fd", ".checkers_cache", "utils/.noisy_comments_cache.json"], capture_output=True)


def parse_test_list(stdout):
    tests=[]; inside=False
    for line in stdout.splitlines():
        if line.strip()=="### TEST TO RUN ###": inside=True; continue
        if inside:
            if line.startswith("### "): break
            if line.startswith("- "): tests.append(line[2:].strip())
    return sorted(set(tests))


def direct_fetch(wt: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy(); env["PYTHONPATH"] = str(wt / "src") + ((":" + env.get("PYTHONPATH", "")) if env.get("PYTHONPATH") else "")
    r = run([PY, "utils/tests_fetcher.py", "--output_file", str(out/"test_list.txt"), "--json_output_file", str(out/"test_map.json"), "--diff_with_last_commit"], wt, env, timeout=300)
    tests = parse_test_list(r["stdout"])
    return {"rc": r["rc"], "wall_s": r["wall_s"], "tests": tests, "test_count": len(tests),
            "tests_hash": hashlib.sha256("\n".join(tests).encode()).hexdigest()[:16]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", default="/tmp/tfci-work")
    ap.add_argument("--out", default=str(ROOT / "results" / "results.json"))
    ap.add_argument("--skip-dependency", action="store_true")
    ap.add_argument("--sequence", type=int, default=24)
    args = ap.parse_args()
    wt = Path(args.worktree)
    out = Path("/tmp") / f"tfci-out-{VARIANT}"
    shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    base = setup_worktree(wt)
    results = {"project": ROOT.name, "variant": VARIANT, "pinned_commit": base,
               "nift_version": "4.24.0", "sequence_edits": args.sequence, "scenarios": {}}
    # 1. Nift named-task invocation overhead
    overhead = []; overhead_rc = []
    for _ in range(12):
        r = nift_task("ci:noop", wt, out)
        overhead.append(r["wall_s"]); overhead_rc.append(r["rc"])
    results["scenarios"]["nift_task_overhead"] = {"runs": overhead, "median_ms": round(statistics.median(overhead)*1000, 2),
                                                   "p95_ms": round(sorted(overhead)[int(len(overhead)*0.95)-1]*1000, 2),
                                                   "rcs": overhead_rc, "all_rc0": all(x == 0 for x in overhead_rc)}
    # 2. Checker cache semantics through Nift task
    c1 = nift_task("ci:check-doc-toc", wt, out)
    c2 = nift_task("ci:check-doc-toc", wt, out)
    doc = wt / "docs/source/en/quicktour.md"
    orig = doc.read_text()
    try:
        doc.write_text(orig + "\n\nTask-runner cache benchmark doc edit.\n")
        c3 = nift_task("ci:check-doc-toc", wt, out)
    finally:
        doc.write_text(orig)
    c4 = nift_task("ci:check-doc-toc", wt, out)
    results["scenarios"]["checker_cache"] = {"cold": c1, "warm": c2, "after_doc_edit": c3, "after_revert": c4,
        "warm_faster": c2["wall_s"] < c1["wall_s"],
        "invalidation_reran": c3["wall_s"] > c2["wall_s"] or c3["rc"] != 0}
    reset_worktree(wt)
    # 3. Dependency selection: doc-only edit vs model code edit
    if not args.skip_dependency:
        dep = {}
        doc.write_text(orig + "\n\nTask-runner dependency benchmark edit.\n")
        subprocess.run(["git", "-C", str(wt), "add", "docs/source/en/quicktour.md"], check=True)
        subprocess.run(["git", "-C", str(wt), "commit", "-q", "-m", "doc-only benchmark edit"], check=True)
        n_doc = nift_task("ci:fetch-tests", wt, out, timeout=300)
        d_doc = direct_fetch(wt, out / "direct-doc")
        def _data(x):
            p = x.get("parsed") or {}
            return p.get("result") or p.get("data") or {}
        dep["doc_edit"] = {"nift": n_doc, "direct": {k:d_doc[k] for k in ("rc","wall_s","test_count","tests_hash")},
                           "match": _data(n_doc).get("tests_hash") == d_doc["tests_hash"]}
        reset_worktree(wt)
        model = wt / "src/transformers/models/bert/modeling_bert.py"
        model.write_text(model.read_text() + "\n_CI_TASK_BENCHMARK = 1\n")
        subprocess.run(["git", "-C", str(wt), "add", "src/transformers/models/bert/modeling_bert.py"], check=True)
        subprocess.run(["git", "-C", str(wt), "commit", "-q", "-m", "model code benchmark edit"], check=True)
        n_model = nift_task("ci:fetch-tests", wt, out, timeout=300)
        d_model = direct_fetch(wt, out / "direct-model")
        dep["model_code_edit"] = {"nift": n_model, "direct": {k:d_model[k] for k in ("rc","wall_s","test_count","tests_hash")},
                                  "match": _data(n_model).get("tests_hash") == d_model["tests_hash"]}
        results["scenarios"]["dependency_selection"] = dep
        reset_worktree(wt)
    # 4. Agent-style 24-edit sequence through Nift task, alternating doc and source edits
    seq = []
    seq_doc = wt / "docs/source/en/quicktour.md"; seq_src = wt / "src/transformers/models/bert/modeling_bert.py"
    orig_doc = seq_doc.read_text(); orig_src = seq_src.read_text()
    try:
        for i in range(1, args.sequence + 1):
            if i % 2:
                seq_doc.write_text(orig_doc + f"\n\nAgent edit {i}.\n")
                target = "doc"
            else:
                seq_src.write_text(orig_src + f"\n# Agent edit {i}.\n")
                target = "src"
            t0 = time.perf_counter()
            r = nift_task("ci:check-doc-toc", wt, out)
            seq.append({"edit": i, "target": target, "rc": r["rc"], "wall_s": r["wall_s"]})
            if i % 2: seq_doc.write_text(orig_doc)
            else: seq_src.write_text(orig_src)
    finally:
        seq_doc.write_text(orig_doc); seq_src.write_text(orig_src)
    results["scenarios"]["agent_edit_sequence"] = {
        "edits": args.sequence, "ok": all(x["rc"] == 0 for x in seq),
        "total_s": round(sum(x["wall_s"] for x in seq), 3),
        "median_ms": round(statistics.median(x["wall_s"] for x in seq)*1000, 2),
        "doc_median_ms": round(statistics.median([x["wall_s"] for x in seq if x["target"]=="doc"])*1000, 2),
        "src_median_ms": round(statistics.median([x["wall_s"] for x in seq if x["target"]=="src"])*1000, 2),
        "runs": seq,
    }
    results["scenario_names"] = sorted(results["scenarios"].keys())
    results["pass"] = (results["scenarios"]["nift_task_overhead"]["all_rc0"] and
                       all(v["rc"] == 0 for v in results["scenarios"]["checker_cache"].values() if isinstance(v, dict) and "rc" in v) and
                       results["scenarios"]["agent_edit_sequence"]["ok"] and
                       (args.skip_dependency or all(v["match"] for v in results["scenarios"]["dependency_selection"].values())))
    outpath = Path(args.out); outpath.parent.mkdir(parents=True, exist_ok=True)
    outpath.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"variant": VARIANT, "pass": results["pass"],
                      "overhead_median_ms": results["scenarios"]["nift_task_overhead"]["median_ms"],
                      "checker_cache": {k: (v["wall_s"] if isinstance(v, dict) else v) for k,v in results["scenarios"]["checker_cache"].items()},
                      "dependency_selection": {k: {"match": v["match"], "nift_count": ((v["nift"].get("parsed") or {}).get("result") or (v["nift"].get("parsed") or {}).get("data") or {}).get("test_count"), "direct_count": v["direct"]["test_count"]} for k,v in results["scenarios"].get("dependency_selection",{}).items()},
                      "sequence_total_s": results["scenarios"]["agent_edit_sequence"]["total_s"]}, indent=2))
    if not results["pass"]: raise SystemExit(1)


if __name__ == "__main__":
    main()
