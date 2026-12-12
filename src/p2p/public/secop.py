"""Real public procurement data: Colombia's SECOP II electronic contracts (datos.gov.co, open data).

Scope, chosen to match the copilot's domain and to keep personal data out:
  - purchases of goods only (contract types "Compraventa" and "Suministros"),
  - awarded to companies only (supplier document type NIT and a legal-entity NIT: 9 digits starting with 8 or 9;
    natural persons, who can also hold a NIT, are dropped before anything is stored),
  - signed since 2025-01-01.

Only public, non-personal columns are requested. Data is read from the open API (inbound only); nothing from this
machine is sent anywhere.

    python -m p2p.public.secop download      # full pull (~55k rows, ~1 min)
    python -m p2p.public.secop sync          # only contracts signed after the newest one stored
"""
from __future__ import annotations

import json
import sys
import time
import contextlib
from datetime import datetime

import httpx
import numpy as np
import pandas as pd

from p2p import workspace
from p2p.config import settings
from p2p.db import conn as db
from p2p.db.conn import audit

API = "https://www.datos.gov.co/resource/jbjy-vk9h.json"
SOURCE_URL = "https://www.datos.gov.co/Gastos-Gubernamentales/SECOP-II-Contratos-Electr-nicos/jbjy-vk9h"
SINCE = "2025-01-01T00:00:00"
WHERE = "tipodocproveedor='NIT' AND tipo_de_contrato in('Compraventa','Suministros')"
COLUMNS = {  # API column -> our column
    "id_contrato": "contract_id", "nombre_entidad": "entity", "nit_entidad": "entity_nit",
    "departamento": "department", "ciudad": "city", "orden": "gov_level", "sector": "sector",
    "estado_contrato": "status", "codigo_de_categoria_principal": "unspsc", "objeto_del_contrato": "description",
    "tipo_de_contrato": "contract_type", "modalidad_de_contratacion": "modality", "fecha_de_firma": "signed_at",
    "fecha_de_inicio_del_contrato": "start_date", "fecha_de_fin_del_contrato": "end_date",
    "documento_proveedor": "supplier_nit", "proveedor_adjudicado": "supplier", "es_pyme": "is_sme",
    "valor_del_contrato": "value_cop", "valor_facturado": "billed_cop", "valor_pagado": "paid_cop",
    "dias_adicionados": "days_added",
}
# a goods contract above COP 2 trillion (~USD 500M) is treated as a data-entry error and kept out of totals
IMPLAUSIBLE_COP = 2e12

UNSPSC_SEGMENTS = {
    10: "Live plants & animals", 11: "Raw materials", 12: "Chemicals", 13: "Resins & rubber", 14: "Paper materials",
    15: "Fuels & lubricants", 20: "Mining machinery", 21: "Farming machinery", 22: "Construction machinery",
    23: "Industrial machinery", 24: "Material handling", 25: "Vehicles", 26: "Power equipment", 27: "Tools",
    30: "Building components", 31: "Manufacturing components", 32: "Electronic components",
    39: "Electrical & lighting", 40: "HVAC & plumbing", 41: "Lab & measuring", 42: "Medical supplies",
    43: "IT & telecom", 44: "Office supplies", 45: "Audio-visual", 46: "Security & safety", 47: "Cleaning supplies",
    48: "Service industry equipment", 49: "Sports & recreation", 50: "Food & beverages", 51: "Pharmaceuticals",
    52: "Domestic appliances", 53: "Apparel & personal care", 54: "Jewelry", 55: "Published products",
    56: "Furniture", 60: "Educational materials", 70: "Farming services", 71: "Mining & oil services",
    72: "Construction services", 73: "Industrial services", 76: "Cleaning services", 77: "Environmental services",
    78: "Transport & storage", 80: "Management services", 81: "Engineering services", 82: "Design & editorial",
    83: "Utilities", 84: "Financial services", 85: "Healthcare services", 86: "Education services",
    90: "Travel & food services", 91: "Personal services", 92: "Public order services", 93: "Civic services",
    94: "Organizations", 95: "Land & buildings",
}

DDL = """
create table if not exists secop_contracts (
  contract_id text primary key, entity text, entity_nit text, department text, city text, gov_level text,
  sector text, status text, unspsc text, segment int, category text, description text, contract_type text,
  modality text, signed_at timestamp, start_date timestamp, end_date timestamp, supplier_nit text,
  supplier text, is_sme boolean, value_cop numeric, billed_cop numeric, paid_cop numeric, days_added int,
  implausible boolean default false, loaded_at timestamptz default now()
);
create index if not exists secop_signed_idx on secop_contracts(signed_at);
grant select on secop_contracts to p2p_agent;
"""


# Public market data is the same for every company: it is kept once, in the built-in database.
@contextlib.contextmanager
def connection():
    with workspace.using("demo"), db.connection() as c:
        yield c


def read_df(sql: str, params: dict | None = None) -> pd.DataFrame:
    with workspace.using("demo"):
        return db.read_df(sql, params)


def _fetch(where: str, page_size: int = 50000) -> pd.DataFrame:
    frames, offset = [], 0
    with httpx.Client(timeout=180, headers={"User-Agent": "p2p-copilot-demo"}) as client:
        while True:
            params = {"$select": ",".join(COLUMNS), "$where": where, "$order": "id_contrato",
                      "$limit": page_size, "$offset": offset}
            for attempt in range(3):
                try:
                    r = client.get(API, params=params)
                    r.raise_for_status()
                    break
                except httpx.HTTPError:
                    if attempt == 2:
                        raise
                    time.sleep(3 * (attempt + 1))
            rows = r.json()
            if not rows:
                break
            frames.append(pd.DataFrame(rows))
            print(f"  fetched {offset + len(rows):,} rows")
            if len(rows) < page_size:
                break
            offset += page_size
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=list(COLUMNS))


def _clean(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.reindex(columns=list(COLUMNS)).rename(columns=COLUMNS)
    for c in ("value_cop", "billed_cop", "paid_cop"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).clip(lower=0)
    df["days_added"] = pd.to_numeric(df["days_added"], errors="coerce").fillna(0).astype(int)
    for c in ("signed_at", "start_date", "end_date"):
        df[c] = pd.to_datetime(df[c], errors="coerce")
    df["is_sme"] = df["is_sme"].astype(str).str.lower().eq("si") | df["is_sme"].astype(str).str.lower().eq("sí")
    seg = df["unspsc"].astype(str).str.extract(r"V1\.(\d{2})")[0]
    df["segment"] = pd.to_numeric(seg, errors="coerce").astype("Int64")
    df["category"] = df["segment"].map(lambda s: UNSPSC_SEGMENTS.get(int(s), "Other") if pd.notna(s) else "Unclassified")
    df["description"] = df["description"].astype(str).str.slice(0, 400)
    df["entity"] = df["entity"].astype(str).str.strip().str.upper()
    # some supplier names embed an email or phone number in parentheses: keep only the company name
    df["supplier"] = (df["supplier"].astype(str).str.replace(r"\s*\([^)]*(?:@|\d{6,})[^)]*\)?", "", regex=True)
                      .str.replace(r"\S+@\S+|\b3\d{9}\b", "", regex=True).str.strip(" -").str.upper())
    df["implausible"] = df["value_cop"] > IMPLAUSIBLE_COP
    # Natural persons in Colombia can also hold a NIT (their ID number). Legal entities' NITs are 9 digits starting
    # with 8 or 9, so anything else is dropped: no individual's name or number is stored.
    df = df[df["supplier_nit"].astype(str).str.fullmatch(r"[89]\d{8}")]
    return df.drop_duplicates("contract_id")


def _store(df: pd.DataFrame) -> int:
    cols = ["contract_id", "entity", "entity_nit", "department", "city", "gov_level", "sector", "status", "unspsc",
            "segment", "category", "description", "contract_type", "modality", "signed_at", "start_date", "end_date",
            "supplier_nit", "supplier", "is_sme", "value_cop", "billed_cop", "paid_cop", "days_added", "implausible"]
    recs = [tuple(None if (v is pd.NaT or (isinstance(v, float) and np.isnan(v)) or v is pd.NA) else
                  (v.to_pydatetime() if isinstance(v, pd.Timestamp) else v.item() if hasattr(v, "item") else v)
                  for v in row) for row in df[cols].itertuples(index=False)]
    with connection() as c:
        c.execute(DDL)
        with c.cursor() as cur:
            cur.executemany(
                f"insert into secop_contracts ({','.join(cols)}) values ({','.join(['%s'] * len(cols))}) "
                "on conflict (contract_id) do update set status=excluded.status, supplier=excluded.supplier, billed_cop=excluded.billed_cop, "
                "paid_cop=excluded.paid_cop, days_added=excluded.days_added, value_cop=excluded.value_cop, "
                "implausible=excluded.implausible, loaded_at=now()", recs)
    return len(recs)


def download() -> dict:
    t = time.time()
    df = _clean(_fetch(f"{WHERE} AND fecha_de_firma>='{SINCE}'"))
    n = _store(df)
    with connection() as c:
        audit(c, "system", "secop_download", "secop_contracts", None, {"rows": n})
    return dict(rows=n, implausible=int(df["implausible"].sum()), seconds=round(time.time() - t, 1))


def sync() -> dict:
    """Pulls contracts signed after the newest stored one (the source updates daily)."""
    with connection() as c:
        c.execute(DDL)
        last = c.execute("select max(signed_at) m from secop_contracts").fetchone()["m"]
    since = (last or datetime.fromisoformat(SINCE)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:23]
    df = _clean(_fetch(f"{WHERE} AND fecha_de_firma>'{since}'"))
    n = _store(df) if len(df) else 0
    with connection() as c:
        audit(c, "system", "secop_sync", "secop_contracts", None, {"new_rows": n, "since": since})
    return dict(new_rows=n, since=since)


# ---------------------------------------------------------------- analytics (all figures computed in SQL)

OK = "not implausible"


def summary() -> dict:
    s = read_df(f"""
        select count(*) contracts, count(distinct entity) entities, count(distinct supplier_nit) suppliers,
               sum(value_cop) filter (where {OK})::float value_cop,
               percentile_cont(0.5) within group (order by value_cop) filter (where {OK})::float median_cop,
               avg(case when starts_with(lower(modality), 'contratación directa') then 1.0 else 0 end)::float direct_share,
               avg(is_sme::int)::float sme_share,
               count(*) filter (where implausible) implausible,
               count(*) filter (where {OK} and billed_cop > value_cop * 1.001 and value_cop > 0) over_billed,
               max(signed_at) latest_signed, max(loaded_at) loaded_at
        from secop_contracts""").iloc[0].to_dict()
    top10 = read_df(f"""
        with s as (select supplier_nit, sum(value_cop) v from secop_contracts where {OK} group by 1)
        select (select sum(v) from (select v from s order by v desc limit 10) t) / nullif(sum(v),0) share,
               sum(power(v / nullif((select sum(v) from s),0) * 100, 2)) hhi from s""").iloc[0]
    s.update(top10_supplier_share=float(top10["share"] or 0), hhi=float(top10["hhi"] or 0),
             source=SOURCE_URL)
    return s


def monthly() -> pd.DataFrame:
    return read_df(f"""
        select to_char(date_trunc('month', signed_at), 'YYYY-MM') as month, count(*) contracts,
               sum(value_cop)::float value_cop,
               avg(case when starts_with(lower(modality), 'contratación directa') then 1.0 else 0 end)::float direct_share
        from secop_contracts where {OK} and signed_at is not null group by 1 order by 1""")


def by_category(n: int = 10) -> pd.DataFrame:
    return read_df(f"""
        select category, count(*) contracts, sum(value_cop)::float value_cop from secop_contracts
        where {OK} group by 1 order by value_cop desc limit :n""", {"n": n})


def by_modality() -> pd.DataFrame:
    return read_df(f"""
        select modality, count(*) contracts, sum(value_cop)::float value_cop from secop_contracts
        where {OK} group by 1 order by contracts desc""")


def by_department(n: int = 12) -> pd.DataFrame:
    return read_df(f"""
        select department, count(*) contracts, sum(value_cop)::float value_cop from secop_contracts
        where {OK} group by 1 order by value_cop desc limit :n""", {"n": n})


def top_suppliers(n: int = 10) -> pd.DataFrame:
    return read_df(f"""
        select max(supplier) supplier, supplier_nit, count(*) contracts, count(distinct entity) entities,
               sum(value_cop)::float value_cop, bool_or(is_sme) is_sme
        from secop_contracts where {OK} group by supplier_nit order by value_cop desc limit :n""", {"n": n})


def review_queue(n: int = 25) -> pd.DataFrame:
    """Contracts a control team would look at first: billed above contract value, or a value far above what is
    normal for its category (robust z-score of log value, median/MAD within category)."""
    df = read_df(f"""
        select contract_id, entity, supplier, category, modality, signed_at, value_cop::float, billed_cop::float,
               implausible from secop_contracts where value_cop > 0""")
    if df.empty:
        return df
    lv = np.log10(df["value_cop"])
    g = lv.groupby(df["category"])
    med, mad = g.transform("median"), g.transform(lambda x: (x - x.median()).abs().median())
    df["robust_z"] = ((lv - med) / (1.4826 * mad.replace(0, np.nan))).fillna(0).round(1)
    df["reason"] = np.select(
        [df["implausible"], df["billed_cop"] > df["value_cop"] * 1.001, df["robust_z"] >= 4],
        ["value looks like a data-entry error", "billed above contract value", "value far above category norm"],
        default="")
    df = df[df["reason"] != ""].copy()
    df["priority"] = np.where(df["implausible"], 3, np.where(df["reason"] == "billed above contract value", 2, 1))
    return df.sort_values(["priority", "value_cop"], ascending=[False, False]).head(n).drop(columns=["priority"])


def latest(n: int = 12) -> pd.DataFrame:
    return read_df(f"""
        select contract_id, signed_at, entity, supplier, category, modality, value_cop::float
        from secop_contracts where {OK} order by signed_at desc nulls last limit :n""", {"n": n})


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "download"
    out = download() if cmd == "download" else sync() if cmd == "sync" else summary()
    print(json.dumps(out, default=str, indent=1))
