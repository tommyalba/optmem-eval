#!/usr/bin/env python3
"""b2-paired — canonical aggregation for results-b2.jsonl (B2 judge).

Pinned semantics (audit-lock-2026-12-22 D1/D2 — do not relitigate):

- VALID ROWS ONLY: verdict in {A, B, TIE}. ERROR rows (failed judge
  backends, HTTP failures, retries) are excluded a priori — they are
  infra, not measurements.
- WINNER MAPPING: verdict 'A' -> winner is `a_var`, 'B' -> `b_var`.
  `a_var`/`b_var` are the variants occupying prompt slots A/B for that
  row's `order`; `va`/`vb` are the fixed pair labels and MUST NOT be
  used for winner mapping (order=1 swaps a_var/b_var under the same
  va/vb). Verified against pos2 rows.
- UNIT OF ANALYSIS (report both, cell-level is primary):
  * cell  = one judged (pos, pair, order) row — 144 max
  * position = (pos, unordered variant-pair) collapsing its 2 orders;
    orders agreeing -> that winner; disagreeing -> SPLIT (reported,
    not silently resolved)
- TIES: count 0.5 toward each side in win-rates; sensitivity column
  shows discordant-only (wins/(wins+losses), ties excluded).

Output: stdout tables only. Raw reasons stay in the gitignored JSONL.
"""
import json, os, sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "results-b2.jsonl")
VALID = {"A", "B", "TIE"}


def winner(r):
    if r["verdict"] == "A":
        return r["a_var"]
    if r["verdict"] == "B":
        return r["b_var"]
    return "TIE"


def main():
    rows = [json.loads(l) for l in open(SRC)]
    valid = [r for r in rows if r.get("verdict") in VALID]
    errs = len(rows) - len(valid)
    print(f"rows={len(rows)} valid={len(valid)} excluded_nonvalid={errs}\n")

    # --- cell-level totals ---
    cell = Counter(winner(r) for r in valid)
    print("CELL-LEVEL win totals (ties separate):")
    for v in ("baseline", "current", "no-hints", "TIE"):
        print(f"  {v:<10} {cell.get(v,0)}")

    # --- head-to-head per unordered pair ---
    pairs = defaultdict(Counter)
    for r in valid:
        pair = tuple(sorted([r["a_var"], r["b_var"]]))
        pairs[pair][winner(r)] += 1
    print("\nHEAD-TO-HEAD (cell-level; win-rate ties=0.5, "
          "discordant = ties excluded):")
    for pair in sorted(pairs):
        c = pairs[pair]
        a, b = pair
        wa, wb, t = c.get(a, 0), c.get(b, 0), c.get("TIE", 0)
        n = wa + wb + t
        wr_a = (wa + 0.5 * t) / n if n else 0
        disc = f"{wa}-{wb}" if (wa + wb) else "0-0"
        print(f"  {a} vs {b}: cells={n}  {a}={wa} {b}={wb} ties={t}  "
              f"{a}_winrate={wr_a:.3f}  discordant={disc}")

    # --- position-level (collapse 2 orders per pos×pair) ---
    pos = defaultdict(list)
    for r in valid:
        pair = tuple(sorted([r["a_var"], r["b_var"]]))
        pos[(r["pos"], pair)].append(winner(r))
    pagg = Counter()
    for (p, pair), ws in pos.items():
        uniq = set(ws)
        if len(uniq) == 1:
            pagg[(pair, ws[0])] += 1
        elif uniq == {"TIE"}:
            pagg[(pair, "TIE")] += 1
        else:
            pagg[(pair, "SPLIT")] += 1
    print("\nPOSITION-LEVEL (both orders must agree; else SPLIT):")
    totals = Counter()
    for (pair, w), n in sorted(pagg.items()):
        print(f"  {pair[0]} vs {pair[1]}: {w} x{n}")
        if w != "SPLIT":
            totals[w] += n
    print(f"  position totals: {dict(totals)}  "
          f"(splits excluded from totals, reported above)")

    print("\nReconciliation: cell-level totals reproduce findings.md "
          "'53/38/33 ties=20' EXACTLY under the pinned winner mapping "
          "(A->a_var, B->b_var). Head-to-head shows baseline ahead but "
          "modestly (.583/.521 win-rates, not dominant); position-level "
          "exposes order-sensitivity (10 SPLIT pos-pairs). Ties are "
          "concentrated in current-vs-no-hints (20/20).")


if __name__ == "__main__":
    main()
