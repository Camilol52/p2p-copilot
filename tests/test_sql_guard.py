import pytest

from p2p.agent.sql_guard import UnsafeSQL, validate


@pytest.mark.parametrize("sql", [
    "delete from invoices",
    "update invoices set status='paid'",
    "select 1; drop table invoices",
    "insert into audit_log(actor) values ('x')",
    "select * from audit_log",                      # not in the allowed table list
    "select pg_sleep(10)",
    "select * from pg_catalog.pg_authid",
    "copy invoices to '/tmp/x'",
    "create table x as select * from invoices",
    "select * from invoices for update",
    "select current_setting('is_superuser')",
    "with x as (delete from invoices returning *) select * from x",
])
def test_rejects_unsafe(sql):
    with pytest.raises(UnsafeSQL):
        validate(sql)


def test_allows_select_and_enforces_limit():
    out = validate("select code, count(*) from suppliers join invoices using (supplier_id) group by code")
    assert "LIMIT 200" in out.upper()


def test_caps_large_limit():
    assert "LIMIT 200" in validate("select * from sales limit 100000").upper()


def test_cte_allowed():
    validate("with t as (select * from invoices) select count(*) from t")
