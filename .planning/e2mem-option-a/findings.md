# Findings — e2mem-option-a

## 2026-12-12 — harness built + smoke-verified

- fixtures.py: 32 memories / 4 topics, deterministic. Gold boundaries at
  ids 8/16/24; 2 probe facts per topic.
- e2mem-eval.py: variant prompt transform (current / no-hints / baseline),
  nap-loop driver, TREE-file scorer (purity, retention, cost, wake).
- Smoke (/tmp/e2mem-smoke, 8 memories): parse OK, LLM 164s/call, tagged
  clause output `#0 ... ; #1 ...` accepted by `memo nap` (rc=0).
- Throughput reality: ~164s per compression on local 4B CPU → full run
  ≈ 4-5h for 3 variants. Resumable per-variant via store persistence.
