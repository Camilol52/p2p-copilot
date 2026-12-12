"""Evaluates the three-way match against the labelled supplier errors injected by the generator.

Metric per error type: precision (flags that were real) and recall (real errors that were flagged),
computed at invoice level. Run after `python -m p2p.cli setup` (and optionally after ingesting the inbox)."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from p2p.db.conn import read_df

ROOT = Path(__file__).resolve().parents[1]


def run(verbose: bool = True) -> dict:
    truth = [json.loads(line) for line in (ROOT / "evals/datasets/invoices_truth.jsonl").read_text(encoding="utf-8").splitlines()]
    db = read_df("""select i.invoice_id, i.source_file, i.status, coalesce(string_agg(distinct e.type, ','), '') types
                    from invoices i left join match_exceptions e using (invoice_id)
                    group by 1,2,3""")
    detected = {r.source_file: set(filter(None, r.types.split(","))) for r in db.itertuples()}
    tp, fp, fn = Counter(), Counter(), Counter()
    misses = []
    evaluated = 0
    for t in truth:
        if t["file"] not in detected:
            continue  # not ingested yet (inbox)
        evaluated += 1
        real = {a["type"] for a in t["anomalies"]}
        got = detected[t["file"]]
        for k in real | got:
            if k in real and k in got:
                tp[k] += 1
            elif k in got:
                fp[k] += 1
                misses.append(("false_positive", k, t["file"]))
            else:
                fn[k] += 1
                misses.append(("missed", k, t["file"]))
    rows = []
    for k in sorted(set(tp) | set(fp) | set(fn)):
        p = tp[k] / (tp[k] + fp[k]) if tp[k] + fp[k] else 1.0
        r = tp[k] / (tp[k] + fn[k]) if tp[k] + fn[k] else 1.0
        rows.append(dict(type=k, true_pos=tp[k], false_pos=fp[k], missed=fn[k], precision=round(p, 3),
                         recall=round(r, 3)))
    T, F, N = sum(tp.values()), sum(fp.values()), sum(fn.values())
    summary = dict(invoices_evaluated=evaluated, precision=round(T / (T + F), 3) if T + F else 1.0,
                   recall=round(T / (T + N), 3) if T + N else 1.0, by_type=rows, errors=misses[:20])
    if verbose:
        print(json.dumps(summary, indent=1))
    return summary


if __name__ == "__main__":
    run()
