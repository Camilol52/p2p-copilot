"""API tests on the seeded database (no LLM needed). Run after `python -m p2p.cli setup`."""
import pytest
from fastapi.testclient import TestClient

from p2p.api.main import app

c = TestClient(app)


def test_overview():
    r = c.get("/api/overview").json()
    assert r["invoices"] > 200 and r["money_at_risk_usd"] > 0


def test_unknown_user_rejected():
    assert c.post("/api/purchase-orders/draft", json={"site": "BOG"}, headers={"X-User": "hacker"}).status_code == 401


def test_inbox_path_traversal_blocked():
    r = c.post("/api/inbox/ingest", json={"file": "../../src/p2p/config.py"}, headers={"X-User": "ap_clerk"})
    assert r.status_code == 400


def test_upload_rejects_wrong_type():
    r = c.post("/api/invoices/upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")},
               headers={"X-User": "ap_clerk"})
    assert r.status_code == 400


def test_upload_rejects_fake_pdf():
    r = c.post("/api/invoices/upload", files={"file": ("x.pdf", b"not a pdf", "application/pdf")},
               headers={"X-User": "ap_clerk"})
    assert r.status_code == 400


@pytest.fixture
def clean_drafts():
    """Drafts left by someone using the demo would make 'create drafts' return nothing; remove what the test creates."""
    from p2p.db.conn import connection

    def wipe(where):
        with connection() as conn:
            conn.execute(f"delete from po_lines where po_id in (select po_id from purchase_orders where {where})")
            conn.execute(f"delete from purchase_orders where {where}")
    with connection() as conn:
        last = conn.execute("select max(po_id) m from purchase_orders").fetchone()["m"]
    wipe("status='draft' and site_id=(select site_id from sites where code='BOG')")
    yield
    wipe(f"po_id > {last}")


def test_draft_and_segregation_of_duties(clean_drafts):
    drafts = c.post("/api/purchase-orders/draft", json={"site": "BOG"}, headers={"X-User": "head_of_procurement"}).json()
    assert drafts, "expected at least one draft"
    po = drafts[0]["po_number"]
    # asking again does not order the same items twice
    assert c.post("/api/purchase-orders/draft", json={"site": "BOG"}, headers={"X-User": "head_of_procurement"}).json() == []
    # the creator cannot approve their own draft
    r = c.post(f"/api/purchase-orders/{po}/decision", json={"approve": True}, headers={"X-User": "head_of_procurement"})
    assert r.status_code == 403
    # a site manager of another site cannot approve it
    r = c.post(f"/api/purchase-orders/{po}/decision", json={"approve": True}, headers={"X-User": "site_manager.mex"})
    assert r.status_code == 403
    # the CFO can approve anything
    r = c.post(f"/api/purchase-orders/{po}/decision", json={"approve": True}, headers={"X-User": "cfo"})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    # and it cannot be decided twice
    r = c.post(f"/api/purchase-orders/{po}/decision", json={"approve": False}, headers={"X-User": "cfo"})
    assert r.status_code == 403


def test_audit_records_decisions():
    log = c.get("/api/audit?limit=50").json()
    assert any(e["action"] == "approved" and e["actor"] == "cfo" for e in log)
