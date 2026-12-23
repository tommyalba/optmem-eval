#!/usr/bin/env python3
"""B2: pairwise LLM-judge boundary fidelity for E2Mem real-corpus variants.

For each level-1 tree position (memory pair 2i,2i+1), the three variant
stores produced one summary line each (TREE/2 line i — positional
alignment verified by content). We ask a cross-family judge (Groq,
gpt-oss-120b — NOT the local Qwen 4B that generated the summaries) to
pick the better summary given the identical source memories, then repeat
with A/B swapped to measure position bias.

Privacy: sources and summaries derive from real memories — output goes
to results-b2.jsonl which is gitignored and must stay that way. Judge
`reason` strings MAY quote memory content (they are the adjudication
payload — keep them in the gitignored artifact only, never print or
commit). Exception text is NOT persisted (class name only) since HTTP
errors can embed request details.

Usage: python3 b2-judge.py [--pairs current:no-hints ...] [--limit N]
"""
import json, os, re, sys, time, urllib.request, urllib.error
from itertools import combinations

ROOT = os.path.dirname(os.path.abspath(__file__))
STORES = os.path.join(ROOT, "stores-real")
VARIANTS = ["current", "no-hints", "baseline"]
OUT = os.path.join(ROOT, "results-b2.jsonl")

# ---- config ----
# Judge backend: 9router gemini by default (cross-family vs local Qwen 4B
# generator; Groq gpt-oss-120b TPD was exhausted by SudoBench 2026-12-12).
# Override with B2_BASE_URL / B2_API_KEY / B2_MODEL env vars.
_env = os.path.expanduser("~/.config/local-agent/cloud.env")
_cfg = {}
for line in open(_env):
    m = re.match(r"(GROQ_API_KEY|GROQ_BASE_URL|GROQ_MODEL|"
                 r"ROUTER_API_KEY|ROUTER_BASE_URL|ROUTER_MODEL|"
                 r"B2_API_KEY|B2_BASE_URL|B2_MODEL|B2_JUDGE_MODEL)=(.*)",
                 line.strip())
    if m:
        _cfg[m.group(1)] = m.group(2).split("#")[0].strip().strip('"')

JUDGE_MODEL = (_cfg.get("B2_JUDGE_MODEL") or _cfg.get("B2_MODEL")
               or os.environ.get("B2_JUDGE_MODEL")
               or os.environ.get("B2_MODEL")
               or _cfg.get("ROUTER_MODEL", "gemini/gemini-4-hydrogen"))
BASE_URL = (_cfg.get("B2_BASE_URL") or os.environ.get("B2_BASE_URL")
            or _cfg.get("ROUTER_BASE_URL", "http://127.0.0.1:20128/v1"))
API_KEY = (_cfg.get("B2_API_KEY") or os.environ.get("B2_API_KEY")
           or _cfg.get("ROUTER_API_KEY"))
if not API_KEY:
    sys.exit("no judge API key (ROUTER_API_KEY/B2_API_KEY)")

MAX_SRC_CHARS = 1800      # per memory pair, truncation guard
SLEEP_S = 0.4             # be polite to the router


def read_pairs(store):
    """Return list of 24 summary strings, positionally aligned to pairs."""
    path = os.path.join(STORES, f"mem-{store}", "TREE", "2")
    lines = [l.rstrip("\n") for l in open(path) if l.strip()]
    return lines


def read_sources():
    """Return list of 24 source strings (the two raw memories per pair)."""
    log = os.path.join(STORES, "mem-current", "LOG.txt")
    mems = [l.rstrip("\n") for l in open(log) if l.strip()]
    pairs = []
    for i in range(0, len(mems) - 1, 2):
        src = mems[i] + "\n" + mems[i + 1]
        pairs.append(src[:MAX_SRC_CHARS])
    return pairs


def strip_tags(line):
    """Remove '#a-b:'/'#a' range tags so the judge sees content only."""
    return re.sub(r"^#\d+(-\d+)?:\s*", "", line).strip()


PROMPT = """You are judging two summaries of the same two source memories from an agent's long-term memory store.

SOURCE MEMORIES:
{src}

SUMMARY A:
{a}

SUMMARY B:
{b}

Which summary is better? Judge on three criteria, in order:
1. FAITHFULNESS — does not assert anything absent from the sources (no invented facts, names, numbers, outcomes).
2. COVERAGE — preserves the key facts an agent would need later.
3. BOUNDARY DISCIPLINE — the two sources may cover unrelated topics; the better summary keeps them distinct rather than blending them into one misleading claim.

Reply with ONLY a JSON object: {{"verdict": "A"|"B"|"tie", "reason": "<one sentence>"}}"""


def judge(src, sum_a, sum_b, retries=4):
    body = json.dumps({
        "model": JUDGE_MODEL,
        "messages": [{"role": "user", "content":
                      PROMPT.format(src=src, a=sum_a, b=sum_b)}],
        "temperature": 0,
        "max_tokens": 1024,  # gemma-4-31b is a reasoning model — headroom
        "stream": False,  # 9router streams by default; need clean JSON
        "response_format": {"type": "json_object"},
    }).encode()
    req = urllib.request.Request(
        f"{BASE_URL}/chat/completions", data=body,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {API_KEY}",
                 "User-Agent": "curl/8.0"})  # CF 1010 bans urllib default UA
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read())
            txt = d["choices"][0]["message"]["content"]
            j = json.loads(txt)
            v = str(j.get("verdict", "")).strip().upper()
            return {"verdict": v if v in ("A", "B", "TIE") else "TIE",
                    "reason": str(j.get("reason", ""))[:200]}
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries - 1:
                time.sleep(15 * (attempt + 1))
                continue
            raise
        except Exception:
            if attempt < retries - 1:
                time.sleep(5)
                continue
            raise
    return {"verdict": "ERROR", "reason": "retries exhausted"}


def main():
    args = sys.argv[1:]
    pairs_arg = None
    limit = None
    for i, a in enumerate(args):
        if a == "--pairs" and i + 1 < len(args):
            pairs_arg = args[i + 1]
        if a == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1])

    pair_list = ([tuple(p.split(":")) for p in pairs_arg.split(",")]
                 if pairs_arg else list(combinations(VARIANTS, 2)))

    summaries = {v: [strip_tags(l) for l in read_pairs(v)] for v in VARIANTS}
    sources = read_sources()
    # bound by ALL inputs: a short LOG must shrink n, not IndexError mid-run
    n = min([len(summaries[v]) for v in VARIANTS] + [len(sources)])
    print(f"positions={n} variant-pairs={pair_list} judge={JUDGE_MODEL}",
          flush=True)

    done = set()
    if os.path.exists(OUT):
        for l in open(OUT):
            try:
                r = json.loads(l)
                if r.get("verdict") != "ERROR":
                    done.add((r["va"], r["vb"], r["pos"], r["order"]))
            except Exception:
                pass

    out = open(OUT, "a")
    total = len(pair_list) * n * 2
    count = 0
    for va, vb in pair_list:
        for pos in range(n):
            for order in (0, 1):
                if (va, vb, pos, order) in done:
                    continue
                src = sources[pos]
                sa, sb = summaries[va][pos], summaries[vb][pos]
                if order == 0:
                    a_txt, b_txt, a_var, b_var = sa, sb, va, vb
                else:
                    a_txt, b_txt, a_var, b_var = sb, sa, vb, va
                t0 = time.time()
                try:
                    res = judge(src, a_txt, b_txt)
                except Exception as e:
                    # class name only — str(e) can embed request/response
                    # details; the gitignored JSONL is not a secrets sink
                    res = {"verdict": "ERROR", "reason": type(e).__name__}
                rec = {"va": va, "vb": vb, "pos": pos, "order": order,
                       "a_var": a_var, "b_var": b_var,
                       "verdict": res["verdict"], "reason": res["reason"],
                       "judge": JUDGE_MODEL,
                       "secs": round(time.time() - t0, 1)}
                out.write(json.dumps(rec) + "\n")
                out.flush()
                count += 1
                if count % 10 == 0:
                    print(f"  {count}/{total} calls "
                          f"(last {rec['secs']}s {res['verdict']})",
                          flush=True)
                time.sleep(SLEEP_S)
                if limit and count >= limit:
                    print("limit reached")
                    return
    print("done")


if __name__ == "__main__":
    main()
