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
  * position = (pos, unordered variant-pair) collapsing its 2 orders.
    BOTH orders must be present and agree -> that winner; disagree ->
    SPLIT; only one order survived -> INCOMPLETE (excluded from totals,
    reported — a lone order is not a position decision).
- TIES: count 0.5 toward each side in win-rates; sensitivity column
  shows discordant-only (wins/(wins+losses), ties excluded).
- COVERAGE: every table discloses observed vs expected cells so
  ERROR/missing rows shrink denominators visibly, never silently.

Output: stdout tables only (no memory content). Raw rows — including
judge reasons, which may quote memory text — stay in the gitignored
JSONL and must never be printed or committed.
"""
import json, os, sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "results-b2.jsonl")
VALID = {"A", "B", "TIE"}
REQUIRED = ("va", "vb", "pos", "order", "a_var", "b_var", "verdict")


def winner(r):
    if r["verdict"] == "A":
        return r["a_var"]
    if r["verdict"] == "B":
        return r["b_var"]
    return "TIE"


def load_rows(path):
    rows, bad = [], 0
    for i, line in enumerate(open(path)):
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            bad += 1
            continue
        if not all(k in r for k in REQUIRED):
            bad += 1
            continue
        rows.append(r)
    if bad:
        print(f"warning: skipped {bad} malformed/incomplete rows",
              file=sys.stderr)
    return rows


def main():
    rows = load_rows(SRC)
    valid = [r for r in rows if r.get("verdict") in VALID]
    errs = len(rows) - len(valid)
    n_pos = len({r["pos"] for r in rows}) or "?"
    print(f"rows={len(rows)} valid={len(valid)} excluded_nonvalid={errs} "
          f"positions_seen={n_pos}\n")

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
    expected_cells = (n_pos * 2) if isinstance(n_pos, int) else None
    print("\nHEAD-TO-HEAD (cell-level; win-rate ties=0.5, "
          "discordant = ties excluded):")
    for pair in sorted(pairs):
        c = pairs[pair]
        a, b = pair
        wa, wb, t = c.get(a, 0), c.get(b, 0), c.get("TIE", 0)
        n = wa + wb + t
        exp = f"/{expected_cells}" if expected_cells else ""
        wr_a = (wa + 0.5 * t) / n if n else 0
        disc = f"{wa}-{wb}" if (wa + wb) else "0-0"
        print(f"  {a} vs {b}: cells={n}{exp}  {a}={wa} {b}={wb} ties={t}  "
              f"{a}_winrate={wr_a:.3f}  discordant={disc}")

    # --- position-level: BOTH orders must be present to decide ---
    pos = defaultdict(dict)  # (pos, pair) -> {order: winner}
    for r in valid:
        pair = tuple(sorted([r["a_var"], r["b_var"]]))
        pos[(r["pos"], pair)][r["order"]] = winner(r)
    pagg = Counter()
    for (p, pair), omap in pos.items():
        if len(omap) < 2:
            pagg[(pair, "INCOMPLETE")] += 1
            continue
        ws = set(omap.values())
        if len(ws) == 1:
            pagg[(pair, ws.pop())] += 1
        else:
            pagg[(pair, "SPLIT")] += 1
    print("\nPOSITION-LEVEL (both orders required; lone order = "
          "INCOMPLETE, excluded from totals):")
    totals = Counter()
    for (pair, w), n in sorted(pagg.items()):
        print(f"  {pair[0]} vs {pair[1]}: {w} x{n}")
        if w not in ("SPLIT", "INCOMPLETE"):
            totals[w] += n
    print(f"  position totals: {dict(totals)}  "
          f"(splits/incompletes excluded, reported above)")

    # --- computed reconciliation (describes THIS file, not a fixed claim)
    decided = sum(totals.values())
    print(f"\nComputed summary: cell-level {dict(cell.most_common())}; "
          f"position-decided={decided} "
          f"(SPLIT+INCOMPLETE={sum(n for (_,w),n in pagg.items() if w in ('SPLIT','INCOMPLETE'))}). "
          "Reference: findings.md B2 reported 53/38/33 ties=20 on the "
          "2026-12-21 file — verify this run reproduces it before citing.")


if __name__ == "__main__":
    main()
