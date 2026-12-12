"""Adds a contract uploaded by a person to the searchable documents.

The built-in contracts have known headings. A contract from outside can look like anything, so this reader accepts the
usual ways of naming clauses in Spanish and English and, when there are none, falls back to blocks of similar length.
"""
from __future__ import annotations

import hashlib
import io
import re
import uuid
from pathlib import Path

from pypdf import PdfReader

from p2p import llm, workspace
from p2p.config import settings
from p2p.db.conn import audit, connection
from p2p.rag.search import detect_suppliers

FOLDER = settings.data_dir / "uploads" / "contracts"
MAX_PAGES = 80
BLOCK = 1400        # characters per fragment: about one long clause
_ORD = ("primera|segunda|tercera|cuarta|quinta|sexta|s[eé]ptima|octava|novena|d[eé]cima|und[eé]cima|duod[eé]cima|"
        "vig[eé]sima|trig[eé]sima")
HEADING = re.compile(
    rf"^(?:(?:cl[aá]usula|art[ií]culo|cap[ií]tulo|par[aá]grafo|anexo|section|clause|article|annex|schedule|exhibit)\b.*"
    rf"|(?:{_ORD})(?:\s+(?:{_ORD}))?\s*[.:\-–].*"
    r"|\d{1,2}(?:\.\d{1,2}){0,2}[.)]?\s+[A-ZÁÉÍÓÚÑ].{2,})$", re.I)
_NUMBERED = re.compile(r"^\d{1,2}(?:\.\d{1,2}){0,2}[.)]?\s+([^\W\d_])")


class BadDocument(ValueError):
    pass


def _is_heading(line: str) -> bool:
    if not HEADING.match(line):
        return False
    m = _NUMBERED.match(line)
    # "30 días después…" and "cláusula anterior…" are sentences that happen to start a line
    return m[1].isupper() if m else line[0].isupper()


def read_sections(data: bytes) -> list[dict]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise BadDocument("the PDF is protected with a password")
        if len(reader.pages) > MAX_PAGES:
            raise BadDocument(f"the PDF has more than {MAX_PAGES} pages")
        pages = [(p.extract_text() or "") for p in reader.pages]
    except BadDocument:
        raise
    except Exception as e:
        raise BadDocument("the PDF is damaged and cannot be read") from e
    if sum(len(re.sub(r"\s", "", p)) for p in pages) < 200:
        raise BadDocument("the PDF has no readable text (it looks like a scan)")
    secs = [{"section": "", "page": 1, "lines": []}]
    for n, page in enumerate(pages, 1):
        for line in page.replace("\x00", "").splitlines():
            line = re.sub(r"\s+", " ", line).strip()
            if not line:
                continue
            if _is_heading(line):
                # the heading may carry the whole clause after it, so the line also stays in the text
                name = line if len(line) <= 90 else line[:87].rsplit(" ", 1)[0] + "…"
                secs.append({"section": name, "page": n, "lines": [line]})
            else:
                if sum(map(len, secs[-1]["lines"])) > BLOCK:    # long clause: continue in a new fragment, same name
                    secs.append({"section": secs[-1]["section"], "page": n, "lines": []})
                secs[-1]["lines"].append(line)
    return [s for s in secs if sum(map(len, s["lines"])) > 20]


def _language(text: str) -> str:
    words = re.findall(r"[a-záéíóúñ]+", text.lower())
    es = sum(w in {"el", "la", "los", "de", "del", "que", "en", "por", "para"} for w in words)
    en = sum(w in {"the", "of", "and", "to", "in", "shall", "this", "by", "for"} for w in words)
    return "es" if es >= en else "en"


def add_contract(data: bytes, filename: str, actor: str) -> dict:
    secs = read_sections(data)
    digest = hashlib.sha256(data).hexdigest()
    title = re.sub(r"[_\s]+", " ", Path(filename).stem).strip()[:90] or "Contract"
    text = "\n".join(" ".join(s["lines"]) for s in secs)
    lang = _language(text)
    with connection() as c:
        old = c.execute("select doc_id, title from documents where sha256=%s", (digest,)).fetchone()
    if old:
        return {"doc_id": old["doc_id"], "title": old["title"], "already": True}
    named, _ = detect_suppliers(text[:3000])
    supplier = named[0] if len(named) == 1 else None
    first = "Encabezado" if lang == "es" else "Opening"
    chunks = [(s["section"] or first, s["page"], f"[{title}] {s['section'] or first}\n" + " ".join(s["lines"]))
              for s in secs]
    vecs = llm.embed([ch[2] for ch in chunks])      # before touching the database: if the model is off, nothing is half saved
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / f"{workspace.active()}_{uuid.uuid4().hex}.pdf"
    path.write_bytes(data)
    try:
        with connection() as c:
            doc_id = c.execute(
                """insert into documents(doc_type,title,supplier_id,language,file_path,sha256)
                   values ('contract',%s,%s,%s,%s,%s) returning doc_id""",
                (title, supplier, lang, path.resolve().relative_to(settings.root).as_posix(), digest)).fetchone()["doc_id"]
            for k, ((section, page, body), v) in enumerate(zip(chunks, vecs)):
                c.execute("""insert into doc_chunks(doc_id, ord, section, page, text, embedding)
                             values (%s,%s,%s,%s,%s,%s::vector)""",
                          (doc_id, k, section, page, body, "[" + ",".join(map(str, v)) + "]"))
            audit(c, actor, "contract_upload", "documents", str(doc_id), {"title": title, "fragments": len(chunks)})
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {"doc_id": doc_id, "title": title, "language": lang, "fragments": len(chunks), "already": False}


def remove_contracts(conn, doc_id: int | None = None) -> int:
    """Removes uploaded contracts (one, or all of them) and their files. Built-in documents are never touched."""
    rows = conn.execute("""delete from documents where file_path like '%%uploads/contracts/%%'
                           and (%s::int is null or doc_id = %s::int) returning file_path""", (doc_id, doc_id)).fetchall()
    for r in rows:
        path = (settings.root / r["file_path"]).resolve()
        if FOLDER.resolve() in path.parents:
            path.unlink(missing_ok=True)
    return len(rows)
