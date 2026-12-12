# Progress log — e2mem-option-a

- 2026-12-12: fixtures.py + e2mem-eval.py written; smoke store verified
  end-to-end (seed → nap parse → LLM → submit). Preflight review done,
  resume + dedup + server-ensure added. Launching full 3-variant run.
- 2026-12-12: first run OOM-killed at variant current ~18/31 compressions.
  Hardened (auto-restart, 8/variant), server ensured, relaunched —
  current resuming, ETA extended by restart overhead.
- 2026-12-12 ~18:30: run COMPLETE after WSL-reboot resume — all 3
  variants clean rows. Results flat: baseline purity .534 > current
  .500 > no-hints .463; retention 6-8/8 noise band. Null result;
  Phase 5 needed for resolution.
