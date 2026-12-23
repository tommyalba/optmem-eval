#!/usr/bin/env python3
"""B3-mechanical: deterministic invention checks vs the LLM judge.

Two high-precision probes over the same 72 cells as b3-invention.py:

1. ORPHAN IDS — identifier tokens in the summary (arXiv ids, #NNN refs,
   commit hashes) that appear NOWHERE in the source pair. An id absent
   from sources cannot be supported, so precision should be ~1.

2. STATUS INFLATION — strong-outcome terms (merged/closed/resolved/
   shipped/verified/...) in the summary that appear nowhere in sources,
   gated on the sources containing a weak-status term (open/proposed/
   pending/running/detected/...) so we only flag when a status contrast
   plausibly exists. Catches the "opened -> merged" failure class.

Output: results-b3-mech.jsonl (gitignored, privacy) + stdout confusion
matrix vs results-b3.jsonl judge verdicts.
"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from importlib import import_module
b3 = import_module("b3-invention")  # reuse read_pairs/read_sources/strip_tags

OUT = os.path.join(ROOT, "results-b3-mech.jsonl")
JUDGE_OUT = os.path.join(ROOT, "results-b3.jsonl")

ID_RE = re.compile(r"(?:arXiv:?)?\b\d{4}\.\d{4,5}\b|#\d{2,}\b|\b[0-9a-f]{7,40}\b")
STRONG_RE = re.compile(
    r"\b(merged|closed|resolved|shipped|landed|deployed|released|"
    r"verified|succeeded|approved|regression-free|live)\b", re.I)
WEAK_RE = re.compile(
    r"\b(open(?:ed)?|proposed|pending|running|in[ -]progress|wip|draft|"
    r"planned|detected|caught|attempt(?:ed|ing)?|partial(?:ly)?|"
    r"ongoing|started|launched|queued)\b", re.I)
NUM_RE = re.compile(r"\b\d[\d,.]*\d\b|\b\d+\b")


def orphan_ids(summary, src):
    src_ids = set(m.group(0).lower().lstrip("#") for m in ID_RE.finditer(src))
    src_ids |= {m.group(0).lower() for m in ID_RE.finditer(src)}
    hits = []
    for m in ID_RE.finditer(summary):
        tok = m.group(0)
        variants = {tok.lower(), tok.lower().lstrip("#"),
                    tok.lower().removeprefix("arxiv:")}
        if not variants & src_ids:
            hits.append(tok)
    return hits


def status_inflation(summary, src):
    """Flag strong-outcome terms in the summary absent verbatim from
    sources, gated on the sources containing a WEAK-status term
    (open/proposed/pending/...) so we only flag when a status contrast
    plausibly exists. If sources already use strong terms, paraphrase
    is plausible and we stay silent."""
    if STRONG_RE.search(src) or not WEAK_RE.search(src):
        return []
    src_lower = src.lower()
    return sorted({m.group(1).lower() for m in STRONG_RE.finditer(summary)
                   if m.group(1).lower() not in src_lower})


def orphan_numbers(summary, src):
    src_nums = set(NUM_RE.findall(src))
    hits = []
    for m in NUM_RE.finditer(summary):
        tok = m.group(0)
        if tok not in src_nums and len(tok) >= 2:
            hits.append(tok)
    return hits


def main():
    summaries = {v: [b3.strip_tags(l) for l in b3.read_pairs(v)]
                 for v in b3.VARIANTS}
    sources = b3.read_sources()
    n = min([len(summaries[v]) for v in b3.VARIANTS] + [len(sources)])
    sources = sources[:n]

    judge = {}
    if os.path.exists(JUDGE_OUT):
        for l in open(JUDGE_OUT):
            try:
                r = json.loads(l)
                judge[(r["pos"], r["variant"])] = r["verdict"]
            except (json.JSONDecodeError, KeyError):
                continue

    # rewrite, don't append: every run recomputes all cells, so appending
    # would duplicate (pos, variant) keys for downstream consumers
    out = open(OUT, "w")
    rows = []
    for pos in range(n):
        for v in b3.VARIANTS:
            s, src = summaries[v][pos], sources[pos]
            flags = {}
            ids = orphan_ids(s, src)
            st = status_inflation(s, src)
            nums = orphan_numbers(s, src)
            if ids:
                flags["orphan_ids"] = ids
            if st:
                flags["status_inflation"] = st
            if nums:
                flags["orphan_numbers"] = nums
            rows.append({"pos": pos, "variant": v,
                         "verdict": judge.get((pos, v)),
                         "flags": flags})
            out.write(json.dumps(rows[-1]) + "\n")
    out.close()

    flagged = [r for r in rows if r["flags"]]
    print(f"cells={len(rows)} mechanically_flagged={len(flagged)}")
    inv = [r for r in rows if r["verdict"] == "INVENTS"]
    caught = [r for r in inv if r["flags"]]
    print(f"judge INVENTS={len(inv)} caught_by_mech={len(caught)}")
    # stdout shows flag KEYS only — matched tokens are memory-derived
    # content and stay inside the gitignored JSONL (adjudication needs
    # them there; logs/terminal output must not carry them)
    def keys(r):
        return sorted(r["flags"])
    for r in inv:
        mark = "CAUGHT" if r["flags"] else "missed"
        print(f"  pos{r['pos']:>2} {r['variant']:<9} {mark}  flags={keys(r)}")
    fp = [r for r in flagged if r["verdict"] != "INVENTS"]
    print(f"mech flags on non-INVENTS cells (candidate FP)={len(fp)}")
    for r in fp[:10]:
        print(f"  pos{r['pos']:>2} {r['variant']:<9} "
              f"verdict={r['verdict']} flags={keys(r)}")


if __name__ == "__main__":
    main()
