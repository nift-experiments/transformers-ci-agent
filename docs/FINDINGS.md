# Nift named-task runner findings (v4.24.0)

- Tasks are configured as name -> shell string under \`tasks\` in \`.nift/config.json\`; \`nift run <task> [args]\` runs \`/bin/sh -c\` from the project root and forwards args shell-quoted when the command is simple.
- Recursion is detected by project path/task identity via \`NIFT_TASK_STACK\`, but there is no task dependency graph or parallel DAG scheduler.
- There is no task result cache keyed by declared inputs; every \`nift run\` starts a new process. Caching must be delegated to the underlying tool (Transformers \`utils/checkers.py\` hashes file globs; \`tests_fetcher.py\` recomputes dependency selection each invocation).
- There are no structured result, duration, artifact, or cache metadata fields; wrappers must emit their own JSON.
- Recommended enhancements: declared \`inputs\`/\`outputs\` and content-addressed result cache, \`needs\` dependencies with parallel execution, per-task env/cwd declarations, structured JSON run reports, changed-file variables, and a long-lived worker mode for Python-heavy task graphs.
