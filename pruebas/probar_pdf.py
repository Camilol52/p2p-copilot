import sys, json, time
from pathlib import Path
from p2p.ingest.pdf import extract_pdf
truth = {json.loads(l)["file"]: json.loads(l) for l in open("evals/datasets/invoices_truth.jsonl", encoding="utf-8")}
model = sys.argv[1]
files = [f for f in truth if f.endswith(".pdf") and "/inbox/" in f][:int(sys.argv[2])]
for f in files:
    t = truth[f]; t0=time.time()
    r = extract_pdf(Path(f), model=model)
    inv = r["invoice"]
    ok = inv is not None and inv.invoice_number==t["number"] and str(inv.total)==str(t["total"]) and len(inv.lines)==len(t["lines"])
    bad = [] if inv is None else [(a.line_no,str(a.qty),str(b["qty"])) for a,b in zip(inv.lines,t["lines"]) if str(a.qty)!=str(b["qty"]) or str(a.line_total)!=str(b["line_total"])]
    print(bad[:3]) if bad or not ok else None
    print(f"{Path(f).name[:40]:40} {r['status']:12} att={r['attempts']} {r['llm_seconds']:5}s correct={ok} anom={[a['type'] for a in t['anomalies']]} issues={r['issues'][:2]}")
