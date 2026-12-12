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

## 2026-12-12 — incident: llama-server OOM-kill, harness hardened

- systemd unit `llama-serve-p8080.service` OOM-killed at 5.2GB anon-rss
  (cgroup cap 5G) after ~57min / 18 compressions on variant `current`.
  Journal: `Memory cgroup out of memory: Killed process ... llama-server`.
- Contributing factor: observed 8k-token prompt from an unidentified
  client sharing :8080 — server is shared infra, KV-cache pressure is
  environmental, not harness-caused.
- All 3 result rows correctly `infra_incomplete=true` — zero contamination.
- Partial data (current, 18 compressions): purity 0.41, retention 7/8 —
  directional only, tree incomplete.
- Fix: `llm()` now restarts server via `llama-serve ensure` once per
  failed call, bounded at 8 restarts/variant; `run_variant` resets the
  budget. Relaunched pid 166561 — `current` resumed mid-tree via
  pending(), no-hints/baseline will follow.

## 2026-12-12 — FULL RUN COMPLETE: flat/null result across variants

| variant | purity | retention | invalid | complete |
|---|---|---|---|---|
| current | 0.500 | 7/8 | 3 | yes |
| no-hints | 0.463 | 8/8 | — | yes |
| baseline | 0.534 | 6/8 | — | yes |

**The Option-A mechanisms show no measurable benefit on this fixture.**
Baseline purity is highest; retention differences are within noise
(±1 fact). Caveats: n=1 fixture, jaccard-proxy purity metric, 4B
compressor, temp=0. Interpretation options: (a) mechanisms genuinely
don't help at this scale/model, (b) fixture too easy — boundaries were
contiguous topics the model could infer anyway, (c) metric can't see
the benefit (purity measures clause-topic mapping, not downstream
recall utility). This is exactly what Phase 5 (real corpus, LLM
judge, no-TREE counterfactual, downstream probes) exists to resolve.
