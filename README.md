# optmem-eval

Ablation harness for OptMem's consolidation prompt (E2Mem "Option A"):
measures whether semantic-boundary hints + clause grammar + `#lo-hi`
range tags in `memo nap` prompts improve summary-tree quality.

Fork context: [optmem-v2](https://github.com/tommyalba/optmem-v2)
(OptMem by [Victor Taelin](https://github.com/VictorTaelin/OptMem)).

## Method

- `fixtures.py` — 32 synthetic memories, 4 contiguous gold topics
  (boundaries at ids 8/16/24), 2 probe facts per topic
- `e2mem-eval.py` — drives the real `memo nap` loop on a temp
  `MEMORY_DIR` per variant, local llama-server (:8080), temp=0,
  thinking disabled; variants: `current` / `no-hints` / `baseline`
- Scoring (from TREE files): boundary purity (clause→topic jaccard),
  fact retention (probe terms through ancestor chain), cost, wake
  regression; `infra_incomplete` self-classifies failed runs

## Result (2026-12-12, n=1 fixture — smoke test, not experiment)

| variant | purity | retention |
|---|---|---|
| current | 0.500 | 7/8 |
| no-hints | 0.463 | 8/8 |
| baseline | 0.534 | 6/8 |

Flat/null — mechanisms unproven at this scale; sharper eval (real
corpus, LLM judge, no-TREE counterfactual) is planned as Phase 5.

## Run

```sh
python3 e2mem-eval.py [variant ...]   # needs llama-server on :8080
```

Resumable: per-variant stores under `stores/` persist; clean rows in
`results-e2mem.jsonl` are skipped on rerun.
