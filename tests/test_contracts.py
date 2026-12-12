"""Uploading a contract: any reasonable PDF is split into clauses; the rest is refused with a reason."""
import io

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate

from p2p.api.main import app
from p2p.rag import upload

c = TestClient(app)


def pdf(*paragraphs: str) -> bytes:
    out = io.BytesIO()
    style = getSampleStyleSheet()["Normal"]
    SimpleDocTemplate(out).build([Paragraph(p, style) for p in paragraphs])
    return out.getvalue()


LEASE = pdf("CONTRATO DE ARRENDAMIENTO DE LOCAL COMERCIAL entre Inversiones Robledo y Café Prueba, firmado en Bogotá.",
            "PRIMERA. OBJETO: El arrendador entrega el local 204 para uso comercial de venta de café.",
            "SEGUNDA. CANON: El canon mensual es de $3.450.000, pagadero dentro de los primeros 5 días de cada mes.",
            "CLÁUSULA TERCERA. INCUMPLIMIENTO: La mora causa una penalidad del 2,5 % mensual sobre el saldo.")


def send(data: bytes, name="Arriendo local 204.pdf"):
    return c.post("/api/documents/upload", files={"file": (name, data, "application/pdf")})


def test_clauses_are_found_however_they_are_named():
    names = [s["section"] for s in upload.read_sections(LEASE)]
    assert names[0] == "" and names[1].startswith("PRIMERA") and names[2].startswith("SEGUNDA") and names[3].startswith("CLÁUSULA TERCERA")


def test_a_contract_without_headings_is_split_anyway():
    secs = upload.read_sections(pdf(*["El proveedor entrega las mercancías en la bodega del cliente y asume el transporte. " * 4] * 20))
    assert len(secs) > 3 and all(sum(map(len, s["lines"])) < 2200 for s in secs)


def test_a_sentence_that_starts_with_a_number_is_not_a_heading():
    assert not upload._is_heading("30 días después de la entrega se paga el saldo")
    assert upload._is_heading("4.2 Plazo de entrega")


@pytest.mark.parametrize("data,status", [(b"MZ not a pdf", 400), (b"%PDF-1.4 broken", 400), (pdf("Corto."), 400)])
def test_unusable_files_are_refused(data, status):
    r = send(data)
    assert r.status_code == status and r.json()["detail"]


def test_upload_search_and_remove(monkeypatch):
    monkeypatch.setattr(upload.llm, "embed", lambda texts, **k: [[0.01] * 1024 for _ in texts])
    before = len(c.get("/api/documents").json())
    r = send(LEASE).json()
    try:
        assert r["fragments"] == 4 and r["language"] == "es" and not r["already"]
        assert send(LEASE).json()["already"]        # the same file twice is one document
        mine = next(d for d in c.get("/api/documents").json() if d["doc_id"] == r["doc_id"])
        assert mine["uploaded"] and mine["title"] == "Arriendo local 204"
        assert c.get(f"/api/documents/{r['doc_id']}/file").content == LEASE
    finally:
        assert c.post(f"/api/documents/{r['doc_id']}/delete").status_code == 200
    docs = c.get("/api/documents").json()
    assert len(docs) == before
    built_in = next(d for d in docs if not d["uploaded"])
    assert c.post(f"/api/documents/{built_in['doc_id']}/delete").status_code == 404      # the demo's own are protected
