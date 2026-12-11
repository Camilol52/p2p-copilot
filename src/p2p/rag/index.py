"""Indexes contracts and policies: PDF -> sections (clauses) -> contextual chunks -> embeddings in pgvector.

Chunking follows the document structure (one clause = one chunk) instead of fixed sizes, and every chunk is
prefixed with its document title and supplier ("contextual chunking"), so a chunk like "45 días" is never
separated from WHO it applies to. Price annexes are split into blocks of rows that repeat the header."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from pypdf import PdfReader

from p2p import llm
from p2p.config import settings
from p2p.db.conn import audit, connection

HEADING = re.compile(r"^(Cláusula \d+\.|Section \d+\.|Anexo \d+\.|Annex \d+\.|\d+\. [A-Z])")
ROWS_PER_CHUNK = 20


def sections_from_pdf(path: Path) -> list[dict]:
    reader = PdfReader(str(path))
    secs: list[dict] = []
    cur = None
    for pno, page in enumerate(reader.pages, 1):
        for line in (page.extract_text() or "").splitlines():
            line = line.strip()
            if not line:
                continue
            if HEADING.match(line):
                cur = {"section": line, "page": pno, "lines": []}
                secs.append(cur)
            elif cur is not None:
                cur["lines"].append(line)
    return secs


def chunks_for(doc: dict, secs: list[dict]) -> list[dict]:
    prefix = f"[{doc['title']}]"
    out = []
    for s in secs:
        is_table = s["section"].startswith(("Anexo", "Annex"))
        if is_table:  # tables keep one row per line (row-level grounding depends on it)
            header, rows = s["lines"][0], s["lines"][1:]
            for i in range(0, len(rows), ROWS_PER_CHUNK):
                out.append(dict(section=s["section"], page=s["page"],
                                text=f"{prefix} {s['section']}\n{header}\n" + "\n".join(rows[i:i + ROWS_PER_CHUNK])))
        else:
            out.append(dict(section=s["section"], page=s["page"],
                            text=f"{prefix} {s['section']}\n" + " ".join(s["lines"])))
    return out


def index_all(verbose: bool = True) -> dict:
    master = json.loads((settings.generated_dir / "master.json").read_text(encoding="utf-8"))
    n_docs = n_chunks = 0
    with connection() as c:
        c.execute("delete from documents")
        sup_ids = {r["code"]: r["supplier_id"] for r in c.execute("select code, supplier_id from suppliers")}
        for d in master["documents"]:
            path = Path(d["file"])
            secs = sections_from_pdf(path)
            chunks = chunks_for(d, secs)
            vecs = llm.embed([ch["text"] for ch in chunks])
            rel = path.resolve().relative_to(settings.root).as_posix()
            doc_id = c.execute(
                """insert into documents(doc_type,title,supplier_id,language,file_path,sha256)
                   values (%s,%s,%s,%s,%s,%s) returning doc_id""",
                (d["doc_type"], d["title"], sup_ids.get(d["supplier_code"]), d["language"], rel,
                 hashlib.sha256(path.read_bytes()).hexdigest())).fetchone()["doc_id"]
            for k, (ch, v) in enumerate(zip(chunks, vecs)):
                c.execute("""insert into doc_chunks(doc_id, ord, section, page, text, embedding)
                             values (%s,%s,%s,%s,%s,%s::vector)""",
                          (doc_id, k, ch["section"], ch["page"], ch["text"], "[" + ",".join(map(str, v)) + "]"))
            n_docs += 1
            n_chunks += len(chunks)
        audit(c, "system", "index_documents", "documents", None, {"documents": n_docs, "chunks": n_chunks})
    if verbose:
        print(f"indexed {n_docs} documents, {n_chunks} chunks")
    return {"documents": n_docs, "chunks": n_chunks}


if __name__ == "__main__":
    index_all()
