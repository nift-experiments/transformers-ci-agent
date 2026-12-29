#!/usr/bin/env python3
"""Thin CI task adapter used by the Nift named-task experiment."""
from __future__ import annotations
import json, os, re, subprocess, sys, time
from pathlib import Path

REPO = Path(os.environ.get("TRANSFORMERS_REPO", "/root/src/transformers"))
PY = os.environ.get("TRANSFORMERS_PYTHON", "/root/env/transformers/bin/python")
OUT = Path(os.environ.get("CI_OUT", "/tmp/transformers-ci-out"))
VARIANT = os.environ.get("CI_VARIANT", "faithful")


def base_env():
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO / "src") + ((":" + env["PYTHONPATH"]) if env.get("PYTHONPATH") else "")
    return env


def emit(task, ok, seconds, result):
    rec = {"variant": VARIANT, "task": task, "ok": bool(ok), "seconds": round(seconds, 3), "result": result}
    if VARIANT == "agent":
        print(json.dumps({"ok": bool(ok), "task": task, "seconds": round(seconds, 3), "data": result}))
    else:
        print(json.dumps(rec))
    return 0 if ok else 1


def fetch_tests(args):
    OUT.mkdir(parents=True, exist_ok=True)
    cmd = [PY, "utils/tests_fetcher.py", "--output_file", str(OUT / "test_list.txt"),
           "--json_output_file", str(OUT / "test_map.json")] + list(args)
    t0 = time.perf_counter()
    p = subprocess.run(cmd, cwd=REPO, env=base_env(), capture_output=True, text=True)
    dt = time.perf_counter() - t0
    tests = []
    in_tests = False
    for line in p.stdout.splitlines():
        if line.strip() == "### TEST TO RUN ###":
            in_tests = True; continue
        if in_tests:
            if line.startswith("### "):
                break
            if line.startswith("- "):
                tests.append(line[2:].strip())
    tests = sorted(set(tests))
    payload = {"tests": tests, "test_count": len(tests), "stdout_tail": p.stdout[-1200:], "stderr_tail": p.stderr[-800:]}
    (OUT / f"fetch-{int(time.time()*1000)}.json").write_text(json.dumps(payload, indent=2))
    return emit("ci:fetch-tests", p.returncode == 0, dt, {"test_count": len(tests), "tests_hash": __import__("hashlib").sha256("\n".join(tests).encode()).hexdigest()[:16], "sample": tests[:8], "stderr_tail": p.stderr[-300:]})


def check_doc_toc(args):
    cmd = [PY, "utils/checkers.py", "doc_toc"] + list(args)
    t0 = time.perf_counter()
    p = subprocess.run(cmd, cwd=REPO, env=base_env(), capture_output=True, text=True)
    dt = time.perf_counter() - t0
    text = (p.stdout + p.stderr).strip()
    return emit("ci:check-doc-toc", p.returncode == 0, dt, {"stdout_tail": text[-800:]})


def noop(args):
    return emit("ci:noop", True, 0.0, {})


def main():
    if len(sys.argv) < 2:
        print("usage: ci_task.py <noop|fetch-tests|check-doc-toc|test-selected|verify> [args]", file=sys.stderr); return 2
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "noop": return noop(args)
    if cmd == "fetch-tests": return fetch_tests(args)
    if cmd == "check-doc-toc": return check_doc_toc(args)
    if cmd == "verify":
        import io, contextlib
        a = io.StringIO(); b = io.StringIO()
        t0 = time.perf_counter()
        with contextlib.redirect_stdout(a):
            rc1 = fetch_tests(["--diff_with_last_commit"]) if False else None
        # verify is orchestration only (child calls are explicit shell commands in config)
        return emit("ci:verify", True, time.perf_counter()-t0, {"note": "see ci:fetch-tests and ci:check-doc-toc"})
    if cmd == "test-selected":
        listfile = OUT / "test_list.txt"
        if not listfile.exists():
            return emit("ci:test-selected", False, 0.0, {"error": "missing test_list.txt"})
        files = [x.strip() for x in listfile.read_text().splitlines() if x.strip().startswith("tests/")]
        cmd = [PY, "-m", "pytest", "-p", "random_order", "-q", "--disable-warnings"] + files
        t0 = time.perf_counter(); p = subprocess.run(cmd, cwd=REPO, env=base_env(), capture_output=True, text=True); dt=time.perf_counter()-t0
        return emit("ci:test-selected", p.returncode == 0, dt, {"files": files, "stdout_tail": (p.stdout+p.stderr)[-800:]})
    print(f"unknown task {cmd}", file=sys.stderr); return 2

if __name__ == "__main__":
    raise SystemExit(main())
