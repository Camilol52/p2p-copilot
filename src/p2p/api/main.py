"""HTTP API (FastAPI). Binds to 127.0.0.1 only: nothing is exposed outside this computer.

Identity: the demo has no login; the caller picks a role with the X-User header from a fixed list. A real
deployment would replace `current_user` with SSO (OIDC) and keep every other rule unchanged."""
from __future__ import annotations

import json
import re
import uuid
from datetime import date
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from p2p import llm
from p2p.agent import agent as copilot
from p2p.analytics import kpis
from p2p.analytics.forecast import reorder_suggestions
from p2p.analytics.procurement import ApprovalError, decide, draft_purchase_orders, required_role
from p2p.config import settings
from p2p.db.conn import audit, connection, read_df
from p2p.ingest.pipeline import MAX_BYTES, ingest_file
from p2p.rag.answer import answer as ask_docs
from p2p.reports import build as build_report, options as report_options
from p2p.reports.files import to_pdf, to_xlsx

app = FastAPI(title="P2P Copilot API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3010", "http://127.0.0.1:3010", "http://localhost:3000"],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type", "X-User"])

@app.on_event("startup")
def _warm_up() -> None:
    # start/attach the embedded database before the first concurrent requests arrive
    from p2p.db.conn import engine
    engine()


USERS = {
    "ap_clerk": "Accounts payable clerk",
    "site_manager.bog": "Site manager Bogotá",
    "site_manager.mde": "Site manager Medellín",
    "site_manager.mex": "Site manager Mexico City",
    "head_of_procurement": "Head of Procurement",
    "cfo": "Chief Financial Officer",
}
INBOX = settings.generated_dir / "invoices" / "inbox"
UPLOADS = settings.data_dir / "uploads"


def current_user(x_user: str = Header(default="ap_clerk")) -> str:
    if x_user not in USERS:
        raise HTTPException(401, "unknown user")
    return x_user


def records(df: pd.DataFrame) -> list[dict]:
    return json.loads(df.to_json(orient="records", date_format="iso"))


@app.get("/api/health")
def health():
    try:
        models = llm.available_models()
        ollama = True
    except Exception:
        models, ollama = [], False
    with connection() as c:
        n = c.execute("select count(*) n from invoices").fetchone()["n"]
    return {"database": True, "invoices": n, "ollama": ollama, "llm_model": settings.llm_model,
            "models": models, "local_only": True}


@app.get("/api/users")
def users():
    return [{"id": k, "name": v} for k, v in USERS.items()]


# ------------------------------------------------------------------ dashboard
@app.get("/api/overview")
def overview():
    return kpis.overview()


@app.get("/api/spend/suppliers")
def spend_suppliers(start: date = date(2026, 1, 1), end: date = date(2026, 12, 31)):
    return records(kpis.spend_by_supplier(start.isoformat(), end.isoformat()))


@app.get("/api/spend/monthly")
def spend_monthly():
    return records(kpis.spend_by_month())


@app.get("/api/analytics/categories")
def categories(start: date = date(2026, 1, 1), end: date = date(2026, 12, 31), site: str | None = None):
    return records(kpis.sales_by_category(start.isoformat(), end.isoformat(), site))


@app.get("/api/analytics/top-products")
def top_products(n: int = 10, site: str | None = None):
    return records(kpis.top_products(min(n, 50), site=site))


@app.get("/api/analytics/slow-movers")
def slow_movers():
    return records(kpis.slow_movers())


@app.get("/api/analytics/suppliers")
def suppliers_perf():
    return records(kpis.supplier_performance())


@app.get("/api/analytics/price-variance")
def price_variance():
    return records(kpis.price_variance())


# ------------------------------------------------------------------ invoices & exceptions
@app.get("/api/exceptions")
def exceptions(status: str = "open", supplier: str | None = None, type: str | None = None):
    return records(kpis.exceptions(status, supplier, type))


@app.get("/api/exceptions/summary")
def exceptions_summary():
    return records(kpis.exceptions_summary())


class Resolution(BaseModel):
    status: str = Field(pattern="^(resolved|dismissed)$")
    note: str = Field(default="", max_length=500)


@app.post("/api/exceptions/{exception_id}/resolve")
def resolve_exception(exception_id: int, body: Resolution, user: str = Depends(current_user)):
    with connection() as c:
        r = c.execute("update match_exceptions set status=%s where exception_id=%s and status='open' "
                      "returning exception_id", (body.status, exception_id)).fetchone()
        if not r:
            raise HTTPException(404, "open exception not found")
        audit(c, user, f"exception_{body.status}", "match_exception", str(exception_id), {"note": body.note})
    return {"exception_id": exception_id, "status": body.status}


@app.get("/api/invoices")
def invoices(status: str | None = None, limit: int = 100):
    return records(read_df("""
        select i.invoice_id, i.invoice_number, s.code supplier, s.name supplier_name, i.po_number, i.issue_date,
               i.currency, i.total::float total, i.status, i.source_format, i.extraction,
               (select count(*) from match_exceptions e where e.invoice_id=i.invoice_id and e.status='open') open_exceptions
        from invoices i left join suppliers s using (supplier_id)
        where (cast(:st as text) is null or i.status = cast(:st as text))
        order by i.invoice_id desc limit :lim""", {"st": status, "lim": min(limit, 500)}))


@app.get("/api/invoices/{invoice_id}")
def invoice(invoice_id: int):
    inv = read_df("""select i.*, s.name supplier_name, s.code supplier from invoices i
                     left join suppliers s using (supplier_id) where invoice_id=:i""", {"i": invoice_id})
    if inv.empty:
        raise HTTPException(404, "invoice not found")
    lines = read_df("select * from invoice_lines where invoice_id=:i order by line_no", {"i": invoice_id})
    exc = read_df("select * from match_exceptions where invoice_id=:i", {"i": invoice_id})
    return {"invoice": records(inv)[0], "lines": records(lines), "exceptions": records(exc)}


@app.get("/api/inbox")
def inbox():
    with connection() as c:
        done = {r["source_file"] for r in c.execute("select source_file from invoices")}
    out = []
    for f in sorted(INBOX.rglob("*")):
        if f.is_file() and f.suffix.lower() in (".xml", ".pdf"):
            rel = f.relative_to(settings.root).as_posix()
            out.append({"file": rel, "name": f.name, "supplier": f.parent.name, "format": f.suffix[1:],
                        "ingested": rel in done})
    return out


class IngestRequest(BaseModel):
    file: str


@app.post("/api/inbox/ingest")
def ingest_inbox(body: IngestRequest, user: str = Depends(current_user)):
    path = (settings.root / body.file).resolve()
    if INBOX.resolve() not in path.parents or not path.is_file():   # no path traversal outside the inbox
        raise HTTPException(400, "file must be inside the invoice inbox")
    return ingest_file(path, actor=user)


@app.post("/api/invoices/upload")
async def upload(file: UploadFile = File(...), user: str = Depends(current_user)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".xml", ".pdf"):
        raise HTTPException(400, "only .xml (UBL 2.1) and .pdf invoices are accepted")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "file larger than 10 MB")
    if suffix == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(400, "not a PDF file")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename).stem)[:60]
    dest = UPLOADS / f"{uuid.uuid4().hex[:8]}_{safe}{suffix}"
    dest.write_bytes(data)
    return ingest_file(dest, actor=user)


# ------------------------------------------------------------------ planning & purchase orders
@app.get("/api/forecast/{site}/{sku}")
def forecast_series(site: str, sku: str):
    hist = read_df("""select date_trunc('week', sale_date)::date week, sum(qty)::float qty from sales
                      join sites using (site_id) join products using (product_id)
                      where sites.code=:s and products.sku=:k and sale_date >= date '2026-03-01'
                      group by 1 order by 1""", {"s": site, "k": sku})
    fc = read_df("""select week_start week, yhat::float qty, model from forecasts join sites using (site_id)
                    join products using (product_id) where sites.code=:s and products.sku=:k order by 1""",
                 {"s": site, "k": sku})
    acc = read_df("""select model, mae::float, wape::float, naive_mae::float from forecast_accuracy
                     join sites using (site_id) join products using (product_id)
                     where sites.code=:s and products.sku=:k""", {"s": site, "k": sku})
    return {"history": records(hist), "forecast": records(fc), "accuracy": records(acc)[0] if len(acc) else None}


@app.get("/api/reorder/{site}")
def reorder(site: str):
    df = reorder_suggestions(site)
    return records(df.sort_values(["suggested_qty", "weeks_of_cover"], ascending=[False, True]))


@app.get("/api/purchase-orders")
def purchase_orders(status: str | None = None, limit: int = 100):
    return records(read_df("""
        select po.po_number, s.code supplier, s.name supplier_name, si.code site, po.order_date, po.currency,
               po.status, po.created_by, po.approved_by, sum(pl.qty*pl.unit_price)::float amount,
               round(sum(pl.qty*pl.unit_price) * max(fx.rate_to_usd), 2)::float amount_usd, count(*) lines
        from purchase_orders po join suppliers s using (supplier_id) join sites si using (site_id)
        join po_lines pl using (po_id) join fx_rates fx on fx.currency=po.currency
        where (cast(:st as text) is null or po.status = cast(:st as text))
        group by 1,2,3,4,5,6,7,8,9 order by po.order_date desc, po.po_number desc limit :lim""",
                           {"st": status, "lim": min(limit, 500)}))


class DraftRequest(BaseModel):
    site: str = Field(pattern="^(BOG|MDE|MEX)$")
    supplier: str | None = None


@app.post("/api/purchase-orders/draft")
def draft(body: DraftRequest, user: str = Depends(current_user)):
    return draft_purchase_orders(body.site, body.supplier, created_by=user)


class Decision(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=500)


@app.post("/api/purchase-orders/{po_number}/decision")
def decision(po_number: str, body: Decision, user: str = Depends(current_user)):
    try:
        return decide(po_number, user, body.approve, body.note)
    except ApprovalError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))


# ------------------------------------------------------------------ AI
class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    history: list[dict] = Field(default_factory=list, max_length=20)
    model: str | None = None


@app.post("/api/chat")
def chat(body: ChatRequest, user: str = Depends(current_user)):
    history = [{"role": m["role"], "content": str(m.get("content", ""))[:4000]} for m in body.history
               if m.get("role") in ("user", "assistant")]
    try:
        return copilot.run(body.question, history=history, model=body.model, actor=user)
    except llm.LLMError as e:
        return JSONResponse({"error": f"Local model unavailable: {e}"}, status_code=503)


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@app.post("/api/documents/ask")
def documents_ask(body: AskRequest):
    return ask_docs(body.question)


@app.get("/api/documents")
def documents():
    return records(read_df("""select d.doc_id, d.doc_type, d.title, d.language, s.code supplier,
                              (select count(*) from doc_chunks c where c.doc_id=d.doc_id) chunks
                              from documents d left join suppliers s using (supplier_id) order by d.doc_id"""))


@app.get("/api/documents/{doc_id}/file")
def document_file(doc_id: int):
    df = read_df("select file_path from documents where doc_id=:i", {"i": doc_id})
    if df.empty:
        raise HTTPException(404, "document not found")
    path = (settings.root / df.file_path[0]).resolve()
    if settings.generated_dir.resolve() not in path.parents:
        raise HTTPException(400, "invalid path")
    return FileResponse(path, media_type="application/pdf")


@app.get("/api/audit")
def audit_log(limit: int = 100):
    return records(read_df("select audit_id, ts, actor, action, entity, entity_id, details::text details "
                           "from audit_log order by audit_id desc limit :l", {"l": min(limit, 500)}))


# ------------------------------------------------------------------ reports
class ReportRequest(BaseModel):
    kind: Literal["executive", "profit", "spend", "invoices", "suppliers", "stock"]
    start: date
    end: date
    lang: Literal["en", "es"] = "en"
    site: Literal["BOG", "MDE", "MEX"] | None = None
    supplier: str | None = Field(default=None, max_length=20)
    category: str | None = Field(default=None, max_length=60)


class ReportFileRequest(ReportRequest):
    format: Literal["pdf", "xlsx"]
    company: str = Field(default="", max_length=60)
    author: str = Field(default="", max_length=80)


def _report(b: ReportRequest) -> dict:
    try:
        return build_report(b.kind, b.start, b.end, b.lang, b.site, b.supplier, b.category)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/reports/options")
def reports_options():
    return report_options()


@app.post("/api/reports")
def report(body: ReportRequest):
    return _report(body)


@app.post("/api/reports/file")
def report_file(body: ReportFileRequest, user: str = Depends(current_user)):
    r = _report(body)
    data = (to_pdf if body.format == "pdf" else to_xlsx)(r, body.company, body.author)
    with connection() as c:
        audit(c, user, "report_export", "report", None, {"report": body.kind, "format": body.format, "start": body.start.isoformat(),
                                                         "end": body.end.isoformat(), "filters": r["filters"]})
    mime = "application/pdf" if body.format == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(data, media_type=mime)


@app.post("/api/demo/reset")
def demo_reset(user: str = Depends(current_user)):
    from p2p.demo import reset
    return reset(user)


@app.get("/api/approval-rule")
def approval_rule(amount_usd: float, site: str = "BOG"):
    from decimal import Decimal
    return {"required_role": required_role(Decimal(str(amount_usd)), site)}


# ---------------------------------------------------------------- real public procurement data (SECOP II)
from p2p.public import secop  # noqa: E402


@app.get("/api/public/summary")
def public_summary():
    s = secop.summary()
    return json.loads(json.dumps(s, default=str))


@app.get("/api/public/monthly")
def public_monthly():
    return records(secop.monthly())


@app.get("/api/public/categories")
def public_categories(n: int = 10):
    return records(secop.by_category(min(n, 30)))


@app.get("/api/public/modalities")
def public_modalities():
    return records(secop.by_modality())


@app.get("/api/public/departments")
def public_departments(n: int = 12):
    return records(secop.by_department(min(n, 40)))


@app.get("/api/public/suppliers")
def public_suppliers(n: int = 10):
    return records(secop.top_suppliers(min(n, 50)))


@app.get("/api/public/review")
def public_review(n: int = 25):
    return records(secop.review_queue(min(n, 100)))


@app.get("/api/public/latest")
def public_latest(n: int = 12):
    return records(secop.latest(min(n, 50)))


@app.post("/api/public/sync")
def public_sync(user: str = Depends(current_user)):
    try:
        return secop.sync()
    except Exception as e:  # network errors are reported, never crash the app
        raise HTTPException(502, f"could not reach datos.gov.co: {type(e).__name__}")


# ---------------------------------------------------------------- live stream (Server-Sent Events)
import asyncio  # noqa: E402

from fastapi.responses import StreamingResponse  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402


def _live_snapshot() -> dict:
    o = kpis.overview()
    status = read_df("select status, count(*) n from invoices group by 1")
    events = read_df("select audit_id, ts, actor, action, entity, entity_id from audit_log "
                     "order by audit_id desc limit 8")
    return json.loads(json.dumps({"overview": o, "invoice_status": records(status), "events": records(events)},
                                 default=str))


@app.get("/api/live")
async def live():
    """Pushes a snapshot every 2 s while something changed (and a heartbeat otherwise)."""
    async def stream():
        last = None
        for _ in range(1800):  # one hour per connection; the browser reconnects by itself
            snap = await run_in_threadpool(_live_snapshot)
            body = json.dumps(snap)
            if body != last:
                yield f"data: {body}\n\n"
                last = body
            else:
                yield ": heartbeat\n\n"
            await asyncio.sleep(2)
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
