# E2Mem Option-A measurement — task plan

Parent plan: `~/docs/systems/optmem/.planning/optmem-v2/` (umbrella OptMem v2).
Proposal: `~/.config/local-agent/.planning/done/e2mem-structural/proposal.md` §5.

## Goal

Measure whether the shipped Option-A mechanisms (semantic-boundary hints +
clause grammar + `#lo-hi` range tags in `nap_prompt`) improve compression
quality vs pre-Option-A behavior, on a fixture with known topic boundaries.

## Design (fixed)

- Fixtures: `fixtures.py` → 32 synthetic memories, 4 contiguous gold topics
  (credit-risk / vector-db / agent-fleet / disk-space), boundaries at ids
  8/16/24. 2 gold facts per topic with rare probe terms.
- Variants: `current` (shipped prompt), `no-hints` (clause grammar only),
  `baseline` (pre-Option-A approximation: hints + boundary paragraph stripped).
- Model path: local llama-server :8080, temp=0, `enable_thinking=false`,
  max_tokens=300. Identical across variants — measured difference is the
  prompt, not the model.
- Scale: ~31 compressions per variant × 3 ≈ 93 LLM calls × ~164s ≈ **4-5h**.

## Metrics (scored post-run from TREE files)

- boundary_purity: fraction of `;`-clauses attributable to one gold topic
  (jaccard vs topic vocab, margin rule best≥0.12 and ≥1.8×second)
- fact_retention: rare probe term present in ancestor summary chain
- cost: summary bytes, clause count, invalid submissions
- wake_ok: `memo wake` regression check
- infra_incomplete flag on any error/stuck variant

## Preflight failure-mode review (2026-12-12, before launch)

**Detection**
- Progress: stdout log line every 10 compressions (`stores/` + log mtime =
  liveness). Per-variant result row in `results-e2mem.jsonl` (~1.4h cadence).
- Silent-wrong-output: degenerate summaries surface as purity≈0 /
  fact_retention=0 — detectable in scoring, not hidden.

**Recovery**
- Process death / WSL restart: stores persist; `run_variant` resumes via
  `pending()` (seeds only when LOG.txt absent). Script skips variants with
  clean rows in results-e2mem.jsonl (`completed_variants()`).
- llama-server down at start: `ensure_server()` runs `llama-serve ensure`
  once, aborts rc=2 if still down (no silent 3-variant failure loop).
- Mid-run server death: LLM call raises → variant aborts with
  infra_incomplete=true → rerun after `llama-serve ensure`.

**Contamination**
- Every row self-classifies: `error`, `stuck`, `infra_incomplete`,
  `invalid` counts, per-compression `summaries[]` audit trail.
- Resume double-count: `compressions`/`llm_calls` count this session only —
  cosmetic; TREE-based metrics are complete regardless.
- Accepted risk: garbage-but-valid LLM line gets committed to TREE (memo
  validates length only). Mitigations: temp=0, audit trail in `summaries[]`,
  purity/retention metrics expose degeneration.

**Environment (probed)**
- :8080 healthy, `enable_thinking=false` path verified (smoke: 164s/call,
  valid `#0`/`#1` tagged output submitted rc=0).
- `memo` + MEMORY_DIR override verified on /tmp smoke store.
- llama-server cgroup cap 5G already running; harness is stdlib-only, ~MBs.
- SudoBench legs are API-bound — no CPU/RAM contention.
- WSL sleep kills server → covered by recovery path above.

## Phases

- [x] Phase 1: fixtures + harness + scorer built, smoke-tested end-to-end
- [x] Phase 2: preflight review + resume/dedup/server-ensure hardening
- [ ] Phase 3: full run (3 variants) — launched background; RESUMED after
      llama-server OOM-kill (hardened: auto ensure+retry, 8 restarts/variant)
- [ ] Phase 4: score + decision per proposal §5 gates, write findings.md,
      update umbrella plan + ARCHITECTURE.md if decision changes shipped state

## Phase 5 (follow-up, from /reframe + /sharpen 2026-12-12) — deeper eval

Current harness measures compression fidelity on synthetic fixtures. The
sharpened version evaluates the consolidation layer as a memory-systems
experiment:

- Real material: replay production `~/.optmem/memory/LOG.txt` memories and
  real agent-issued recall queries — not generated fixtures
- Rubric-based LLM judge for boundary fidelity (replace/augment jaccard proxy)
- Invention probes alongside retention (does the summary hallucinate?)
- Real counterfactual: flat FTS5-only recall with NO TREE at all
- Cost accounting: tokens+time per compression, amortized per durable memory
- Paired comparison: identical blocks across variants; pre-registered
  ship/iterate/revert thresholds per mechanism
- Open-choice prototypes: does clause grammar survive upward through tree
  levels? does the recall-merge instruction matter when the compressing
  agent cannot run tools?
- Statistical honesty: n=1 fixture per variant is a smoke test, not an
  experiment — either multiple topics/seeds or scope claims accordingly
- Leave to user: corpus scope, threshold values, ship decisions
