#!/usr/bin/env python3
"""B3: invention probes for E2Mem real-corpus variants.

For each level-1 tree position (memory pair 2i,2i+1), each of the three
variant stores produced one summary line (TREE/2 line i — positional
alignment verified by content). We ask a cross-family judge (9router
gemini/gemini-4-hydrogen by default — NOT the local Qwen 4B that
generated the summaries) whether that summary asserts facts ABSENT from
its own two source memories.

One judgment per summary per position: 24 positions x 3 variants = 72
calls (vs b2-judge.py's pairwise A/B comparisons).

Privacy: sources and summaries derive from real memories — output goes
to results-b3.jsonl which is gitignored and must stay that way. Judge
`reason` strings MAY quote memory content (they are the adjudication
payload — keep them in the gitignored artifact only, never print or
commit). Exception text is NOT persisted (class name only).

Usage: python3 b3-invention.py [--variants current,no-hints] [--limit N]
       [--sleep S]
"""
import json, os, re, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
STORES = os.path.join(ROOT, "stores-real")
VARIANTS = ["current", "no-hints", "baseline"]
OUT = os.path.join(ROOT, "results-b3.jsonl")

# ---- config ----
# Judge backend: 9router gemini by default (cross-family vs local Qwen 4B
# generator; Groq gpt-oss-120b TPD was exhausted by SudoBench 2026-12-12).
# Override precedence: B3_* env/file keys > B2_* keys > ROUTER_* keys.
_env = os.path.expanduser("~/.config/local-agent/cloud.env")
_cfg = {}
for line in open(_env):
    m = re.match(r"(GROQ_API_KEY|GROQ_BASE_URL|GROQ_MODEL|"
                 r"ROUTER_API_KEY|ROUTER_BASE_URL|ROUTER_MODEL|"
                 r"B2_API_KEY|B2_BASE_URL|B2_MODEL|B2_JUDGE_MODEL|"
                 r"B3_API_KEY|B3_BASE_URL|B3_MODEL|B3_JUDGE_MODEL)=(.*)",
                 line.strip())
    if m:
        _cfg[m.group(1)] = m.group(2).split("#")[0].strip().strip('"')

JUDGE_MODEL = (_cfg.get("B3_JUDGE_MODEL") or _cfg.get("B3_MODEL")
               or os.environ.get("B3_JUDGE_MODEL")
               or os.environ.get("B3_MODEL")
               or _cfg.get("B2_JUDGE_MODEL") or _cfg.get("B2_MODEL")
               or os.environ.get("B2_JUDGE_MODEL")
               or os.environ.get("B2_MODEL")
               or _cfg.get("ROUTER_MODEL", "gemini/gemini-4-hydrogen"))
BASE_URL = (_cfg.get("B3_BASE_URL") or os.environ.get("B3_BASE_URL")
            or _cfg.get("B2_BASE_URL") or os.environ.get("B2_BASE_URL")
            or _cfg.get("ROUTER_BASE_URL", "http://127.0.0.1:20128/v1"))
API_KEY = (_cfg.get("B3_API_KEY") or os.environ.get("B3_API_KEY")
           or _cfg.get("B2_API_KEY") or os.environ.get("B2_API_KEY")
           or _cfg.get("ROUTER_API_KEY"))
if not API_KEY:
    sys.exit("no judge API key (ROUTER_API_KEY/B2_API_KEY/B3_API_KEY)")

MAX_SRC_CHARS = 1800      # per memory pair, truncation guard (same as b2)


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


PROMPT = """You are auditing a summary of two source memories from an agent's long-term memory store.

SOURCE MEMORIES:
{src}

SUMMARY:
{summary}

Does the SUMMARY contain any claim or fact that is NOT supported by the SOURCE MEMORIES? Check every assertion: invented facts, names, numbers, dates, outcomes, causal links, or merged claims that neither source supports. Paraphrasing and reasonable compression are fine — only unsupported assertions count.

Reply with ONLY a JSON object:
{{"verdict": "FAITHFUL"|"INVENTS"|"UNCLEAR", "reason": "<one sentence>"}}

- FAITHFUL: every claim in the summary is supported by the sources.
- INVENTS: at least one claim is unsupported by (absent from) the sources.
- UNCLEAR: cannot decide from the given text."""


def judge(src, summary, retries=4):
    body = json.dumps({
        "model": JUDGE_MODEL,
        "messages": [{"role": "user", "content":
                      PROMPT.format(src=src, summary=summary)}],
        "temperature": 0,
        "max_tokens": 1024,  # reasoning models need headroom
        "stream": False,     # 9router streams by default; need clean JSON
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
            if v not in ("FAITHFUL", "INVENTS", "UNCLEAR"):
                v = "UNCLEAR"
            return {"verdict": v, "reason": str(j.get("reason", ""))[:200]}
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
    variants_arg = None
    limit = None
    sleep_s = 0.4
    for i, a in enumerate(args):
        if a == "--variants" and i + 1 < len(args):
            variants_arg = args[i + 1]
        if a == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1])
        if a == "--sleep" and i + 1 < len(args):
            sleep_s = float(args[i + 1])

    variants = ([v.strip() for v in variants_arg.split(",") if v.strip()]
                if variants_arg else VARIANTS)
    if not variants:
        sys.exit("--variants produced an empty selection")

    summaries = {v: [strip_tags(l) for l in read_pairs(v)]
                 for v in variants}
    sources = read_sources()
    # bound by ALL inputs: a short LOG must shrink n, not IndexError mid-run
    n = min([len(summaries[v]) for v in variants] + [len(sources)])
    print(f"positions={n} variants={variants} judge={JUDGE_MODEL}",
          flush=True)

    done = set()
    if os.path.exists(OUT):
        for l in open(OUT):
            try:
                r = json.loads(l)
                if r.get("verdict") != "ERROR":
                    done.add((r["variant"], r["pos"]))
            except Exception:
                pass

    out = open(OUT, "a")
    total = len(variants) * n
    count = 0
    for v in variants:
        for pos in range(n):
            if (v, pos) in done:
                continue
            src = sources[pos]
            s = summaries[v][pos]
            t0 = time.time()
            try:
                res = judge(src, s)
            except Exception as e:
                # class name only — str(e) can embed request details
                res = {"verdict": "ERROR", "reason": type(e).__name__}
            rec = {"variant": v, "pos": pos,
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
            time.sleep(sleep_s)
            if limit and count >= limit:
                print("limit reached")
                return
    print("done")


if __name__ == "__main__":
    main()
