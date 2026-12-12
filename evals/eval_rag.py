"""Retrieval evaluation on 71 questions (Spanish + English, cross-lingual, unanswerable ones).

Hit@k: the right clause (same supplier and same section) is among the top k results. Unanswerable questions are
skipped here (they are measured in the answer evaluation, where the system must say it does not know)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from p2p.rag.search import search

ROOT = Path(__file__).resolve().parents[1]


def is_hit(r: dict, q: dict) -> bool:
    if q["supplier_code"] and r["supplier"] != q["supplier_code"]:
        return False
    if not q["supplier_code"] and r["doc_type"] != "policy":
        return False
    return r["section"].startswith(q["section"]) or q["section"].startswith(r["section"].split(" ")[0] + " ") \
        and r["section"].split(".")[0] == q["section"].split(".")[0]


def run(k: int = 5, verbose: bool = True, search_fn=search) -> dict:
    qs = [json.loads(line) for line in (ROOT / "evals/datasets/rag_qa.jsonl").read_text(encoding="utf-8").splitlines()]
    qs = [q for q in qs if not q["abstain"]]
    hits = {1: 0, 3: 0, 5: 0}
    mrr = 0.0
    fails = []
    for q in qs:
        res = search_fn(q["question"], k=k)
        rank = next((i for i, r in enumerate(res, 1) if is_hit(r, q)), None)
        for kk in hits:
            hits[kk] += int(rank is not None and rank <= kk)
        mrr += 1 / rank if rank else 0
        if rank != 1:
            fails.append(dict(q=q["question"], want=f"{q['supplier_code']} {q['section']}", rank=rank,
                              got=[f"{r['supplier']} {r['section'][:30]}" for r in res[:2]]))
    n = len(qs)
    out = dict(questions=n, hit_at_1=round(hits[1] / n, 3), hit_at_3=round(hits[3] / n, 3),
               hit_at_5=round(hits[5] / n, 3), mrr=round(mrr / n, 3), failures=fails)
    if verbose:
        print(json.dumps({k_: v for k_, v in out.items() if k_ != "failures"}))
        for f in fails[: int(sys.argv[1]) if len(sys.argv) > 1 else 10]:
            print("  ", f)
    return out


if __name__ == "__main__":
    run()
