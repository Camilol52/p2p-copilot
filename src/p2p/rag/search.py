"""Hybrid retrieval: dense vectors (bge-m3, multilingual: an English question finds a Spanish clause) + full-text
keywords (exact SKUs, numbers, names), fused with Reciprocal Rank Fusion, with an automatic supplier filter when
the question names a supplier."""
from __future__ import annotations

import re
import unicodedata

from p2p import llm
from p2p.db.conn import connection

RRF_K = 60
# Measured on evals/eval_rag.py: dense similarity is the stronger signal; keywords help with SKUs and names.
DENSE_WEIGHT = 1.0
SPARSE_WEIGHT = 0.5
SPARSE_LIMIT = 10
OWN_SUPPLIER_BOOST = 1.15


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s)


_LEGAL = {"s", "a", "sas", "s a s", "de", "c", "v", "ltda", "inc", "llc", "s l", "sl", "y", "del", "la", "s a"}


def detect_suppliers(question: str) -> tuple[list[int], str]:
    """Supplier ids explicitly named in the question, and the question with those names removed.

    Once results are filtered to a supplier's documents, the supplier name carries no information for ranking,
    but it would pull every chunk that repeats the name (e.g. the 'Parties' clause) to the top."""
    found, cleaned = [], question
    with connection() as c:
        for r in c.execute("select supplier_id, code, name from suppliers"):
            hit = False
            if r["code"].lower() in question.lower():
                hit = True
                cleaned = re.sub(re.escape(r["code"]), " ", cleaned, flags=re.I)
            words = [w for w in _norm(r["name"]).split() if w not in _LEGAL and len(w) > 2]
            q = " " + _norm(question) + " "
            if words and all(f" {w} " in q for w in words[:2]):
                hit = True
                cleaned = re.sub(re.escape(r["name"]).replace(r"\ ", r"\s+"), " ", cleaned, flags=re.I)
                for w in r["name"].split():
                    if _norm(w).strip() in words:
                        cleaned = re.sub(rf"\b{re.escape(w)}\b", " ", cleaned, flags=re.I)
            if hit:
                found.append(r["supplier_id"])
    return found, re.sub(r"\s+", " ", cleaned).strip()


_TRANSLATIONS: dict[str, str] = {}


def translate(question: str) -> str:
    """Spanish <-> English version of the query (documents exist in both languages)."""
    if question in _TRANSLATIONS:
        return _TRANSLATIONS[question]
    out, _ = llm.chat_json(
        [{"role": "system", "content": "Translate the user's search query. If it is Spanish, translate to English; "
          "if it is English, translate to Spanish. Keep codes, numbers and names unchanged. Output JSON."},
         {"role": "user", "content": question}],
        {"type": "object", "properties": {"translation": {"type": "string"}}, "required": ["translation"]},
        max_tokens=200, num_ctx=2048)
    _TRANSLATIONS[question] = out.get("translation", "") or question
    return _TRANSLATIONS[question]


def _ranked(c, query: str, filt: str, params: dict) -> list[list[int]]:
    qv = "[" + ",".join(map(str, llm.embed([query])[0])) + "]"
    terms = [re.sub(r"[^\w]", "", t) for t in re.findall(r"[\w-]{3,}", query.lower())]
    tsq = " | ".join(t for t in terms if t) or "nothing"
    codes = " | ".join(t for t in terms if any(ch.isdigit() for ch in t)) or "zzzz"
    # each language stems and drops its own stopwords ('payments' -> 'payment'); 'simple' keeps exact codes (SKUs)
    tsq_sql = ("(to_tsquery('english', %(tsq)s) || to_tsquery('spanish', %(tsq)s) "
               "|| to_tsquery('simple', %(codes)s))")
    dense = c.execute(f"""select ch.chunk_id from doc_chunks ch join documents d using (doc_id)
                         where true {filt} order by ch.embedding <=> %(qv)s::vector limit 30""",
                      {**params, "qv": qv}).fetchall()
    sparse = c.execute(f"""select ch.chunk_id from doc_chunks ch join documents d using (doc_id)
                          where ch.tsv @@ {tsq_sql} {filt}
                          order by ts_rank_cd(ch.tsv, {tsq_sql}) desc limit {SPARSE_LIMIT}""",
                       {**params, "tsq": tsq, "codes": codes}).fetchall()
    return [[r["chunk_id"] for r in dense], [r["chunk_id"] for r in sparse]]


def search(question: str, k: int = 6, supplier_ids: list[int] | None = None,
           doc_type: str | None = None, multilingual: bool = True, doc_id: int | None = None) -> list[dict]:
    if doc_id:          # the person chose one document: its text decides, not the names in the question
        supplier_ids, query = [], question
    elif supplier_ids is None:
        supplier_ids, query = detect_suppliers(question)
    else:
        query = question
    query = query or question
    filt, params = "", {}
    if supplier_ids:
        # documents of the named supplier(s) + general policies (which apply to everyone)
        filt = "and (d.supplier_id = any(%(sup)s) or d.doc_type = 'policy')"
        params["sup"] = supplier_ids
    if doc_type:
        filt += " and d.doc_type = %(dt)s"
        params["dt"] = doc_type
    if doc_id:
        filt += " and d.doc_id = %(doc)s"
        params["doc"] = doc_id
    queries = [query] + ([translate(query)] if multilingual else [])
    with connection() as c:
        score: dict[int, float] = {}
        for q in queries:
            for weight, lst in zip((DENSE_WEIGHT, SPARSE_WEIGHT), _ranked(c, q, filt, params)):
                for rank, cid in enumerate(lst):
                    score[cid] = score.get(cid, 0.0) + weight / (RRF_K + rank + 1)
        if supplier_ids and score:
            # the question names a supplier: its own contract outranks the general policy on ties
            own = {r["chunk_id"] for r in c.execute(
                """select chunk_id from doc_chunks join documents using (doc_id)
                   where supplier_id = any(%s) and chunk_id = any(%s)""", (supplier_ids, list(score))).fetchall()}
            for cid in own:
                score[cid] *= OWN_SUPPLIER_BOOST
        top = sorted(score, key=score.get, reverse=True)[:k]
        if not top:
            return []
        rows = c.execute("""select ch.chunk_id, ch.section, ch.page, ch.text, d.title, d.file_path, d.doc_type,
                                   s.code supplier
                            from doc_chunks ch join documents d using (doc_id)
                            left join suppliers s on s.supplier_id = d.supplier_id
                            where ch.chunk_id = any(%s)""", (top,)).fetchall()
    by_id = {r["chunk_id"]: r for r in rows}
    return [{**by_id[i], "score": round(score[i], 5)} for i in top]
