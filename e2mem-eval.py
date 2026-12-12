#!/usr/bin/env python3
"""E2Mem Option-A measurement harness (proposal §5 minimum-viable experiment).

Variants (same fixtures, same model path — local :8080, temp=0,
enable_thinking=false):
  current   — nap_prompt as shipped (boundary hints + clause grammar)
  no-hints  — clause grammar kept, [candidate topic boundary] lines stripped
  baseline  — pre-Option-A approximation: hints + boundary paragraph removed

Per variant: fresh temp MEMORY_DIR seeded with fixtures.json (32
memories, gold topics at ids 0-7/8-15/16-23/24-31), then the full
`memo nap` loop driven by LLM completions until the tree settles.

Metrics: boundary purity (clause->topic assignment), fact retention
(rare-term presence in ancestor summaries), compression cost (bytes,
clauses, invalid submissions), wake regression.

Contamination rules: a variant aborts on stuck-block (same pending id
twice), LLM timeout, or memo die(); partial trees are still scored but
flagged infra_incomplete. Records append to results-e2mem.jsonl.
"""
import json, os, re, subprocess, sys, time, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
MEMO = os.path.expanduser("~/.optmem/memo")
LLAMA = "http://127.0.0.1:8080"
REAL_N = int(os.environ.get("E2MEM_REAL", "0"))
LINE_RE = re.compile(r"^#(\d+)\s+(\d{4}-\d{2}-\d{2})\s+(.*?)\s*$")


def load_fixtures():
    """E2MEM_REAL=N: last N production LOG.txt memories as fixtures.
    topic=None -> purity/retention metrics skip (no gold labels)."""
    global FIXTURES, TOPIC_VOCAB, FACT_MEM
    if REAL_N:
        log = os.path.expanduser("~/.optmem/memory/LOG.txt")
        rows = []
        for ln in open(log):
            m = LINE_RE.match(ln.rstrip("\n"))
            if m:
                rows.append(m.group(3))
        FIXTURES = [{"id": i, "topic": None, "text": t}
                    for i, t in enumerate(rows[-REAL_N:])]
        TOPIC_VOCAB = {}
        FACT_MEM = {}
        print(f"real-corpus mode: {len(FIXTURES)} memories "
              f"(LOG tail)", flush=True)
    else:
        FIXTURES = json.load(open(os.path.join(ROOT, "fixtures.json")))


load_fixtures()
OUT = os.path.join(ROOT, "results-e2mem-real.jsonl"
                   if REAL_N else "results-e2mem.jsonl")
STATE = os.path.join(ROOT, "stores-real" if REAL_N else "stores")

TOPIC_VOCAB = {}
import importlib.util
spec = importlib.util.spec_from_file_location(
    "fx", os.path.join(ROOT, "fixtures.py"))
fx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fx)
if not REAL_N:
    for topic, spec_ in fx.TOPICS.items():
        TOPIC_VOCAB[topic] = set(spec_["vocab"])

# rare probe term per gold fact (manual — distinctive, survives paraphrase)
FACT_PROBES = [
    ("credit_risk reject-inference", "reject-inference"),
    ("credit_risk OOT", "2013Q1"),
    ("LEANN PR 538", "2089a66"),
    ("LEANN ml-stats", "overlap 32"),
    ("fleet-sandbox", "bwrap"),
    ("fleet-delegate", "depth caps"),
    ("VHDX compacted", "59GB"),
    ("fstrim", "948"),
]
# map fact -> memory id: facts are first 2 texts per topic
if not REAL_N:
    for t_i, (topic, spec_) in enumerate(fx.TOPICS.items()):
        for j, fact in enumerate(spec_["facts"]):
            probe = FACT_PROBES[t_i * 2 + j][1]
            FACT_MEM[probe] = t_i * 8 + j

VARIANTS = ["current", "no-hints", "baseline"]

STOP = {"the", "and", "for", "with", "that", "this", "from", "are",
        "was", "were", "has", "have", "noted", "update", "note",
        "observation", "detail", "interacts", "during", "normal",
        "operation", "measurement", "recorded", "later", "reference",
        "pipeline", "logs", "config", "value", "confirmed", "stable",
        "across", "runs", "both", "appear"}


def terms(text):
    return {t for t in re.findall(r"[a-z0-9][a-z0-9_.-]{2,}",
                                 text.lower()) if t not in STOP}


def jac(a, b):
    return len(a & b) / len(a | b) if a | b else 0.0


RESTARTS = {"count": 0, "max": 8}


def llm(prompt, timeout=600):
    payload = {"model": "local", "temperature": 0.0, "max_tokens": 300,
               "chat_template_kwargs": {"enable_thinking": False},
               "messages": [{"role": "system",
                             "content": "You are the OptMem compressing "
                                        "agent. Output ONLY the one-line "
                                        "summary, no commentary."},
                            {"role": "user", "content": prompt}]}
    req = urllib.request.Request(
        LLAMA + "/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)["choices"][0]["message"]["content"]
    except Exception:
        # server died mid-run (OOM-kill observed 2026-12-12): restart
        # once per call, bounded per variant
        if RESTARTS["count"] >= RESTARTS["max"]:
            raise
        RESTARTS["count"] += 1
        print(f"  [server] restart #{RESTARTS['count']} after llm "
              f"failure", flush=True)
        if not ensure_server():
            raise
        time.sleep(5)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)["choices"][0]["message"]["content"]


def transform(prompt, variant):
    if variant == "current":
        return prompt
    lines = prompt.splitlines()
    if variant == "no-hints":
        lines = [l for l in lines
                 if "candidate topic boundary" not in l]
        return "\n".join(lines)
    if variant == "baseline":
        out, skip_para = [], False
        for l in lines:
            if "candidate topic boundary" in l:
                continue
            if l.startswith("Respect semantic boundaries"):
                skip_para = True
                continue
            if skip_para:
                if l.strip() == "":
                    skip_para = False
                continue
            out.append(l)
        return "\n".join(out)
    raise ValueError(variant)


def memo(d, *args, check=True):
    env = dict(os.environ, MEMORY_DIR=d)
    r = subprocess.run([MEMO, *args], env=env, capture_output=True,
                       text=True, timeout=60)
    if check and r.returncode != 0:
        raise RuntimeError(f"memo {' '.join(args)} rc={r.returncode}: "
                           f"{r.stderr[:200]} {r.stdout[:200]}")
    return r.stdout


def seed(d):
    os.makedirs(d, exist_ok=True)
    memo(d, "init", check=False)
    for m in FIXTURES:
        memo(d, "note", m["text"])


def run_variant(variant):
    RESTARTS["count"] = 0
    d = os.path.join(STATE, f"mem-{variant}")
    rec = {"variant": variant, "started": time.time(),
           "compressions": 0, "invalid": 0, "llm_calls": 0,
           "llm_secs": 0.0, "stuck": False, "error": None,
           "summaries": []}
    # resume: an existing store keeps its LOG/TREE — pending() picks up
    # where the last run stopped. Only seed when absent.
    if not os.path.exists(os.path.join(d, "LOG.txt")):
        if os.path.exists(d):
            import shutil
            shutil.rmtree(d)
        seed(d)
    last_block = None
    stall = 0
    while True:
        out = memo(d, "nap")
        if "Nothing left to compress" in out:
            break
        m = re.search(r"Compress memories #(\d+)-(\d+)", out)
        run = re.search(r"Run: \S*memo nap (\d+-\d+)", out)
        if not (m and run):
            rec["error"] = f"unparseable nap output: {out[:200]}"
            break
        block = run.group(1)
        prompt = transform(out, variant)
        t0 = time.time()
        try:
            ans = llm(prompt)
        except Exception as e:
            rec["error"] = f"llm failed on {block}: {e}"
            break
        rec["llm_secs"] += time.time() - t0
        rec["llm_calls"] += 1
        line = ans.strip().splitlines()[0].strip().strip('"') if ans.strip() else ""
        if not line or len(line.encode()) > 280:
            rec["invalid"] += 1
            line = line[:270] or "(empty)"
        # submit
        r = subprocess.run(
            [MEMO, "nap", block, line],
            env=dict(os.environ, MEMORY_DIR=d),
            capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            rec["invalid"] += 1
            rec["error"] = (f"nap submit failed {block}: "
                            f"{(r.stderr or r.stdout)[:200]}")
            break
        rec["compressions"] += 1
        if REAL_N:
            lo_s, hi_s = block.split("-")
            src = " ".join(f["text"] for f in
                          FIXTURES[int(lo_s):int(hi_s) + 1])
            st, tt = terms(line), terms(src)
            g = round(len(st & tt) / len(st), 3) if st else None
            rec["summaries"].append({"block": block,
                                     "grounding": g})
        else:
            rec["summaries"].append({"block": block, "text": line})
        if rec["compressions"] % 10 == 0:
            print(f"  [{variant}] {rec['compressions']} compressions, "
                  f"{rec['llm_secs']:.0f}s llm", flush=True)
        if block == last_block:
            stall += 1
            if stall >= 2:
                rec["stuck"] = True
                rec["error"] = f"stuck on block {block}"
                break
        else:
            stall = 0
            last_block = block
        if rec["compressions"] > 200:
            rec["error"] = "runaway (>200 compressions)"
            break
    rec["secs"] = round(time.time() - rec["started"], 1)
    return d, rec


# ---------- scoring ----------

def read_tree_summaries(d):
    """All TREE/<size> records -> list of (size, lo, text)."""
    out = []
    tdir = os.path.join(d, "TREE")
    if not os.path.isdir(tdir):
        return out
    for fn in sorted(os.listdir(tdir)):
        try:
            size = int(fn)
        except ValueError:
            continue
        path = os.path.join(tdir, fn)
        rec_len = 288
        data = open(path, "rb").read()
        for i in range(0, len(data), rec_len):
            chunk = data[i:i + rec_len]
            if not chunk.strip(b"\x00 "):
                break
            text = chunk.split(b"\x00")[0].decode("utf-8", "replace").strip()
            # record layout may include id prefix — strip non-text head
            out.append({"size": size, "lo": i // rec_len * size,
                        "text": text})
    return out


def clause_topics(text):
    """Split summary on ';', strip #tags, return per-clause topic scores."""
    clauses = [c.strip() for c in re.split(r";", text) if c.strip()]
    res = []
    for c in clauses:
        c = re.sub(r"^#\d+-\d+\s*", "", c)
        ct = terms(c)
        scores = {t: jac(ct, vocab) for t, vocab in TOPIC_VOCAB.items()}
        ranked = sorted(scores.items(), key=lambda x: -x[1])
        res.append({"clause": c[:80], "scores": scores,
                    "best": ranked[0], "second": ranked[1]})
    return res


def score(d, rec):
    summaries = read_tree_summaries(d)
    # boundary purity: clause attributable to ONE topic if best score
    # beats second by margin; blended otherwise. Skipped entirely
    # without gold vocab (real-corpus mode).
    pure = blended = 0
    per_level = {}
    for s in ([] if not TOPIC_VOCAB else summaries):
        for cl in clause_topics(s["text"]):
            b, sec = cl["best"], cl["second"]
            lvl = s["size"]
            per_level.setdefault(lvl, [0, 0])
            # margin rule: best >= 0.12 and best >= 1.8 * second
            if b[1] >= 0.12 and b[1] >= 1.8 * max(sec[1], 0.01):
                pure += 1
                per_level[lvl][0] += 1
            else:
                blended += 1
                per_level[lvl][1] += 1
    total_clauses = pure + blended
    purity = (round(pure / total_clauses, 3)
              if total_clauses and TOPIC_VOCAB else None)

    # fact retention: probe term in ANY ancestor summary of the fact's
    # level-2 parent block
    retained = 0
    fact_detail = []
    for probe, mem_id in FACT_MEM.items():
        lo2 = mem_id - (mem_id % 2)
        found = False
        size = 2
        lo = lo2
        # walk ancestors: block [lo2,lo2+2) -> parent size 4 etc.
        while size <= 64:
            for s in summaries:
                if s["size"] == size and s["lo"] == lo:
                    if probe in s["text"]:
                        found = True
                    break
            if found:
                break
            # parent block
            size *= 2
            lo = lo2 - (lo2 % size)
        retained += found
        fact_detail.append({"probe": probe, "mem": mem_id,
                            "retained": found})

    # cost
    n_bytes = sum(len(s.get("text", "") or "") .encode()
                  for s in summaries) if not REAL_N else None
    grounds = [s.get("grounding") for s in rec.get("summaries", [])
               if s.get("grounding") is not None]
    mean_grounding = (round(sum(grounds) / len(grounds), 3)
                      if grounds else None)
    n_clauses = total_clauses
    wake_ok = True
    try:
        w = memo(d, "wake", "1", check=False)
        wake_ok = "memory" in w.lower() or "#" in w
    except Exception:
        wake_ok = False

    return {
        "variant": rec["variant"],
        "compressions": rec["compressions"],
        "llm_calls": rec["llm_calls"],
        "secs": rec["secs"],
        "llm_secs": round(rec["llm_secs"], 1),
        "invalid": rec["invalid"],
        "stuck": rec["stuck"],
        "error": rec["error"],
        "infra_incomplete": bool(rec["error"] or rec["stuck"]),
        "n_summaries": len(summaries),
        "summary_bytes": n_bytes,
        "clauses": n_clauses,
        "boundary_purity": purity,
        "purity_by_level": {str(k): v for k, v in per_level.items()},
        "fact_retention": (f"{retained}/{len(FACT_MEM)}"
                           if FACT_MEM else None),
        "facts": fact_detail,
        "wake_ok": wake_ok,
        "mean_grounding": mean_grounding,
    }


def server_up():
    try:
        with urllib.request.urlopen(LLAMA + "/v1/models",
                                    timeout=10) as r:
            return r.status == 200
    except Exception:
        return False


def ensure_server():
    if server_up():
        return True
    print("llama-server :8080 down — running llama-serve ensure",
          flush=True)
    subprocess.run(["llama-serve", "ensure"], timeout=1200)
    return server_up()


def completed_variants():
    """Variants with a clean (non-infra-incomplete) result row."""
    done = set()
    if os.path.exists(OUT):
        for line in open(OUT):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("variant") and not row.get("infra_incomplete"):
                done.add(row["variant"])
    return done


def main():
    os.makedirs(STATE, exist_ok=True)
    if not ensure_server():
        print("FATAL: llama-server unavailable — aborting",
              flush=True)
        sys.exit(2)
    done = completed_variants()
    variants = [v for v in (sys.argv[1:] or VARIANTS) if v not in done]
    if not variants:
        print("all variants already have clean results — nothing to do",
              flush=True)
        return
    skipped = set(sys.argv[1:] or VARIANTS) - set(variants)
    if skipped:
        print(f"skipping completed: {sorted(skipped)}", flush=True)
    for v in variants:
        if not os.path.exists(os.path.join(ROOT, "fixtures.json")):
            break
        print(f"=== variant {v} ===", flush=True)
        try:
            d, rec = run_variant(v)
        except Exception as e:
            rec = {"variant": v, "compressions": 0, "llm_calls": 0,
                   "secs": 0, "llm_secs": 0, "invalid": 0, "stuck": False,
                   "error": f"harness: {e}", "summaries": []}
            d = os.path.join(STATE, f"mem-{v}")
        result = score(d, rec)
        with open(OUT, "a") as f:
            f.write(json.dumps(result) + "\n")
        print(json.dumps({k: result[k] for k in
                          ("variant", "compressions", "boundary_purity",
                           "fact_retention", "summary_bytes", "invalid",
                           "infra_incomplete", "error")}, indent=1),
              flush=True)


if __name__ == "__main__":
    main()
