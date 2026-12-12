"""End-to-end answer evaluation for contract/policy questions.

correct: expected number (or keyword) present in the answer, with found=true and verified citations.
abstention: for unanswerable questions the system must answer found=false (no invented clause).
Usage: python evals/eval_answers.py [model] [max_questions]"""
from __future__ import annotations

import json
import sys
import time
from decimal import Decimal
from pathlib import Path

from p2p.ingest.pdf import numbers_in
from p2p.rag.answer import answer

ROOT = Path(__file__).resolve().parents[1]


def is_correct(q: dict, r: dict) -> bool:
    if q["abstain"]:
        return not r["found"]
    if not r["found"]:
        return False
    txt = r["answer"]
    if q.get("expect_number") is not None:
        target = Decimal(str(q["expect_number"])).quantize(Decimal("0.01"))
        if target in numbers_in(txt):
            return True
    return any(k.lower() in txt.lower() for k in q.get("expect_any") or []) and q.get("expect_number") is None


def run(model: str | None = None, limit: int | None = None) -> dict:
    qs = [json.loads(line) for line in (ROOT / "evals/datasets/rag_qa.jsonl").read_text(encoding="utf-8").splitlines()][:limit]
    rows, t0 = [], time.time()
    for q in qs:
        r = answer(q["question"], model=model)
        rows.append(dict(question=q["question"], abstain=q["abstain"], correct=is_correct(q, r), found=r["found"],
                         answer=r["answer"], sources=[s["section"] for s in r.get("sources", [])],
                         seconds=r.get("seconds")))
    ans = [r for r in rows if not r["abstain"]]
    unans = [r for r in rows if r["abstain"]]
    out = dict(model=model or "default", questions=len(rows),
               accuracy_answerable=round(sum(r["correct"] for r in ans) / max(1, len(ans)), 3),
               abstention_unanswerable=round(sum(r["correct"] for r in unans) / max(1, len(unans)), 3),
               hallucinated_on_unanswerable=sum(1 for r in unans if r["found"]),
               avg_seconds=round((time.time() - t0) / max(1, len(rows)), 1))
    res = ROOT / "evals/results"
    res.mkdir(exist_ok=True)
    with open(res / f"answers_{(model or 'default').replace(':', '_')}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(json.dumps(out))
    for r in rows:
        if not r["correct"]:
            print("  WRONG:", r["question"][:80], "->", r["answer"][:120])
    return out


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else None, int(sys.argv[2]) if len(sys.argv) > 2 else None)
