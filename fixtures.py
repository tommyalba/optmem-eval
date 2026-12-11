#!/usr/bin/env python3
"""E2Mem Option-A fixtures: 32 synthetic memories, 4 contiguous gold topics.

Boundaries at positions 8, 16, 24 (0-indexed memory ids). Each topic has
a distinctive vocabulary signature + 2 gold facts with rare terms for
retention probing. Deterministic — same output every run.
"""
import json, os

TOPICS = {
    "credit-risk": {
        "vocab": ["credit", "risk", "pd", "ead", "lgd", "reject", "inference",
                  "odds", "application", "scorecard", "capital", "default"],
        "facts": [
            "credit_risk reject-inference bounds funded PD between 1.4x and 1.9x",
            "credit_risk OOT validation window starts 2013Q1 with grade lever",
        ],
    },
    "vector-db": {
        "vocab": ["leann", "ivf", "hnsw", "diskann", "embedding", "passage",
                  "index", "recall", "vector", "mkl", "zmq", "faiss"],
        "facts": [
            "LEANN PR 538 merged upstream at commit 2089a66 after verification",
            "LEANN ml-stats index uses overlap 32 vs default 128 elsewhere",
        ],
    },
    "agent-fleet": {
        "vocab": ["fleet", "delegate", "sandbox", "bwrap", "aider", "router",
                  "groq", "gemini", "watchdog", "queue", "inbox", "kiro"],
        "facts": [
            "fleet-sandbox bwrap ro-binds root with rw cwd and state dirs",
            "fleet-delegate gained pi and devin targets plus depth caps",
        ],
    },
    "disk-space": {
        "vocab": ["vhdx", "compact", "fstrim", "diskpart", "wsl", "models",
                  "symlink", "drvfs", "storage", "gigabyte", "partition"],
        "facts": [
            "WSL VHDX compacted to ~59GB after models moved to D drive",
            "fstrim trimmed 948 GiB on dev sdd before diskpart compact",
        ],
    },
}

# per-topic filler memories cycling through vocab so blocks have content
FILLER = [
    "noted {t} detail {i}: {w} interacts with {w2} during normal operation",
    "{t} observation {i}: {w} measurement recorded for later reference",
    "{t} update {i}: {w} and {w2} both appear in the pipeline logs",
    "{t} note {i}: {w} config value confirmed stable across runs",
]

def build():
    """Return list of (id, topic, text) — ids 0..31, 8 per topic."""
    mems = []
    for t_i, (topic, spec) in enumerate(TOPICS.items()):
        vocab = spec["vocab"]
        texts = spec["facts"] + [
            FILLER[(t_i + j) % len(FILLER)].format(
                t=topic, i=t_i * 8 + j, w=vocab[j % len(vocab)],
                w2=vocab[(j + 3) % len(vocab)])
            for j in range(6)
        ]
        for j, text in enumerate(texts):
            mems.append({"id": t_i * 8 + j, "topic": topic, "text": text})
    return mems

if __name__ == "__main__":
    mems = build()
    out = os.path.join(os.path.dirname(__file__), "fixtures.json")
    json.dump(mems, open(out, "w"), indent=1)
    print(f"wrote {len(mems)} memories -> {out}")
    for m in mems[:10]:
        print(f"  #{m['id']:02d} [{m['topic']}] {m['text'][:70]}")
