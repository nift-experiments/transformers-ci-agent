# transformers-ci — Nift named-task experiment (agent)

Independent experiment evaluating Nift v4.24.0's built-in named task runner (`nift run <task>`) on a pinned Hugging Face Transformers checkout. Not affiliated with or endorsed by Hugging Face. Transformers is Apache-2.0; this repository contains no Transformers source code.

- Pinned checkout: `huggingface/transformers@4c65d3e7283797846c02152f6fcec1d8bc86823c`
- Runner: Nift v4.24.0 (`nift run <task>` reads `.nift/config.json` tasks)
- Wrapper tasks delegate to Transformers' own `utils/tests_fetcher.py`, `utils/checkers.py`, and pytest.
- Benchmark: `python3 scripts/benchmark.py --worktree /tmp/tfci-work --out results/results.json`
- Verification: `python3 verification/verify_experiment.py results/results.json`

See `results/results.json` and the published lab report for measured Nift task overhead, checker cache invalidation, dependency-selected test lists, and a 24-edit agent sequence.

Nift task runner observations are recorded in `docs/FINDINGS.md`.
