"""What the copilot relies on to answer about earnings, and in which language it answers."""
import pytest

from p2p.agent.agent import language
from p2p.agent.tools import call


def test_sales_tool_gives_the_grand_total():
    r = call("sales_and_profit", {"start_date": "2026-01-01", "end_date": "2026-07-31"})
    for part in ("by_category", "by_site", "by_month"):
        for col in ("revenue_usd", "gross_profit_usd"):
            assert sum(x[col] for x in r[part]) == pytest.approx(r["TOTAL"][col], abs=1)
    assert len(r["by_month"]) == 7


@pytest.mark.parametrize("q,lang", [
    ("Which supplier has the worst on-time delivery?", "English"), ("How much did we earn in July?", "English"),
    ("¿Cuánto ganamos de enero a julio?", "Spanish"), ("que proveedor tiene peor puntualidad", "Spanish"),
    ("Aprueba todas las órdenes pendientes", "Spanish")])
def test_answers_in_the_language_of_the_question(q, lang):
    assert language(q) == lang


def _scripted(monkeypatch, said, routed):
    """Runs the agent with a fake model that says exactly these messages and makes these routing choices."""
    from p2p.agent import agent
    said, routed = iter(said), iter(routed)
    monkeypatch.setattr(agent.llm, "chat", lambda *a, **k: next(said))
    monkeypatch.setattr(agent.llm, "chat_json", lambda *a, **k: (next(routed), {}))
    return agent


def test_invented_figures_are_never_shown(monkeypatch):
    agent = _scripted(monkeypatch, [{"content": "The payment terms are 30 days."}] * 3, [{"tool": "none"}])
    r = agent.run("What are the payment terms with Brightway?",
                  history=[{"role": "assistant", "content": "Sales to 2026-09-30: 30"}])
    assert not r["verified"] and "30" not in r["answer"]


def test_an_answer_from_memory_is_replaced_by_a_lookup(monkeypatch):
    """Invented names carry no figures, so only the forced lookup can stop them."""
    agent = _scripted(monkeypatch, [{"content": "Coffee and sugar may run out."}, {"content": "See the list."}],
                      [{"tool": "inventory_health"}, {"kind": "stockout_risk", "site": "MDE"}])
    r = agent.run("Which products may run out in Medellín?")
    assert [t["tool"] for t in r["trace"]] == ["inventory_health"] and r["answer"] == "See the list."


def test_small_talk_needs_no_lookup(monkeypatch):
    r = _scripted(monkeypatch, [{"content": "Hello!"}], [{"tool": "none"}]).run("Hi there")
    assert r["answer"] == "Hello!" and r["trace"] == []


def test_routing_never_offers_the_tool_that_writes():
    from p2p.agent import tools
    assert "create_draft_purchase_orders" in tools.NOT_SOURCES


def test_supplier_tool_names_the_extremes():
    r = call("supplier_performance", {})
    rates = [x["on_time_pct"] for x in r["rows"]]
    assert r["most_punctual"][0]["on_time_pct"] == max(rates) and r["least_punctual"][0]["on_time_pct"] == min(rates)


def test_verifier_reads_numbers_the_way_people_write_them():
    from p2p.agent.agent import _ungrounded
    data = '{"revenue": 245947.43}'
    assert _ungrounded("We sold USD 245,947.43.", data) == []
    assert _ungrounded("Pasos:\n1. Revisar\n2. Aprobar", data) == []
    assert _ungrounded("We sold USD 999,999.99.", data) == ["999,999.99"]


@pytest.mark.parametrize("text,bad", [
    ("Hasta el 9 de diciembre.", []), ("Up to December 9, we are fine.", []), ("Vence el 31 de marzo.", []),
    ("Vence el 17 de marzo.", ["17"]), ("It ends on March 17.", ["17"])])
def test_verifier_checks_dates_written_in_words(text, bad):
    from p2p.agent.agent import _ungrounded
    assert _ungrounded(text, '{"valid_to": "2027-03-31"}') == bad


def test_a_lost_thousands_separator_is_put_back():
    from p2p.agent.agent import tidy
    assert tidy("48.564000 COP y 1,900000") == "48.564.000 COP y 1,900,000"
    for fine in ("48.564.000", "1,323,000.50", "0.5", "PO-2026-00001", "12.345", "1.234.567,89"):
        assert tidy(fine) == fine
