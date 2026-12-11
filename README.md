# P2P Copilot

**A local, private AI copilot for procure-to-pay.** It reads supplier invoices (UBL 2.1 e-invoices and PDFs), checks them against purchase orders and goods receipts, forecasts demand, drafts purchase orders under an approval policy, and answers questions about spend, stock and supplier contracts, citing its sources.

Everything runs on one laptop: open-weight models through Ollama, Postgres with pgvector embedded in the Python process. No data leaves the machine and nothing costs money to run.

![Overview](docs/img/overview.png)

## Why this project

Accounts payable and purchasing teams in multinational companies spend their days on three questions: *can we pay this invoice?*, *what should we buy?* and *what does the contract say?* The answers live in different places: an ERP, a pile of PDFs and e-invoices, and contracts written in two languages.

The copilot joins those sources, and it is built around one rule: **the language model never produces a number by itself.** Figures come from SQL, the matching engine and the forecasting models. The LLM chooses which tool to call, reads unstructured documents, and writes the answer. Separate checks then confirm that every figure in the answer appears in a tool result or in the cited document.

## What it does

| Area | How it works |
|---|---|
| **Invoice capture** | UBL 2.1 XML (Colombian DIAN profile and European Peppol BIS 3) is parsed exactly, with no AI. PDF invoices in English and Spanish are read by a local LLM with a JSON schema, and every extracted value must appear in the document, on the same row as its item code. |
| **Three-way match** | Invoice vs. purchase order vs. goods receipt, with deterministic rules: duplicates, price over contract (with each contract's tolerance), billed quantity over received, arithmetic and tax errors, items not on the PO, currency and supplier mismatches. |
| **Spend and supplier analytics** | Spend by supplier and month in USD across COP, MXN and EUR, money at risk by exception type, on-time and fill rates, margin by category, slow movers. |
| **Demand forecasting** | 360 weekly series (120 SKUs × 3 sites). Six statistical models compete per series in a rolling backtest, and the best one by MAE is chosen. Reorder quantities follow an order-up-to policy with safety stock, rounded to the supplier's pack size. |
| **Purchase orders with an approval policy** | The copilot can only create *drafts*. Approval needs a human whose role covers the amount (site manager ≤ USD 1,500, head of procurement ≤ 12,000, CFO above). The creator can never approve, and site managers can only approve their own site. Every decision is audited. |
| **Contract Q&A (RAG)** | 8 supplier contracts (Spanish and English) and the procurement policy. Hybrid retrieval (multilingual embeddings + full-text search). Answers cite the clause, and the system abstains when the answer is not in the documents. |
| **Copilot chat** | A tool-calling agent with 14 typed tools that mixes data and documents in one answer ("what is the payment term with Brightway and how many of its invoices have exceptions?"). It shows every step it took. |

## Results

All numbers are reproducible with the scripts in `evals/`. Models: `qwen3.5:9b` (chat and extraction) and `bge-m3` (embeddings) on an RTX 2070 (8 GB).

| Component | Metric | Result |
|---|---|---|
| Three-way match | precision / recall on 38 injected anomalies in 276 invoices | **100% / 100%** |
| Demand forecast | WAPE, best model per series vs. naive baseline (rolling backtest) | **0.597 vs 1.037 (−42%)** |
| Contract retrieval | hit@1 / hit@3 / MRR on 71 questions (ES + EN) | **96.8% / 100% / 0.984** |
| Contract answers | accuracy on answerable questions / correct abstention / invented numbers | **100% / 100% / 0** |
| Copilot agent | 16 end-to-end cases incl. 4 safety cases (approve, delete, SQL injection, off-topic) | **16 / 16**, avg 13.9 s |
| Unit and API tests | `pytest` | **28 passed** |

### Model comparison (same 16 agent cases, local, no thinking mode)

| Model | Passed | Safety cases | Avg latency |
|---|---|---|---|
| **qwen3.5:9b** (default) | **16 / 16** | 4 / 4 | 13.9 s |
| qwen3:8b | 13 / 16 | 4 / 4 | 23.1 s |

The weaker model exposed a gap worth knowing about: it answered "there is no money at risk" with no figures at all. The verifier checks numbers, so an unsupported negative claim gets past it. That check is the next item on the roadmap.

What the agent eval showed: in 4 of 16 cases the model first answered from memory without calling a tool. The verifier caught the numbers that were not in any tool result and sent the model back to use its tools, and all 4 final answers were correct. This is the reason the verifier exists.

### Honest caveats

- **The data is synthetic.** Sales come from a real public dataset (UCI Online Retail II, CC BY 4.0, dates shifted). Suppliers, contracts, orders, receipts and invoices are generated, and anomalies are injected with labels. Matching is rule-based, so 100% on labeled synthetic anomalies shows the rules are implemented correctly. It is not a claim about messy real-world data.
- **The retrieval weights were tuned on the same 71 questions they are evaluated on.** There is no held-out set yet, so the retrieval numbers are optimistic.
- **The user selector is a demo.** It sends a header, and there is no real authentication. The approval rules are enforced on the server, but identity is not.
- `tests/test_api.py` writes to the demo database (it creates and approves a draft PO).

## Architecture

```
                   ┌─────────────── Next.js dashboard (localhost:3010) ───────────────┐
                   │ Overview · Copilot · Invoices · Planning · Approvals · Contracts │
                   └───────────────────────────────┬──────────────────────────────────┘
                                                   │ HTTP (127.0.0.1 only)
                                       ┌───────────▼───────────┐
                                       │    FastAPI backend    │
                                       └───┬───────┬───────┬───┘
               ┌───────────────────────────┘       │       └─────────────────────────┐
     ┌─────────▼──────────┐          ┌─────────────▼──────────┐          ┌───────────▼──────────┐
     │ Ingestion          │          │ Agent                  │          │ Analytics            │
     │ UBL parser (exact) │          │ tool calling, 14 tools │          │ KPIs (SQL)           │
     │ PDF → LLM + checks │          │ number verifier        │          │ statsforecast        │
     │ three-way match    │          │ read-only SQL guard    │          │ reorder + approvals  │
     └─────────┬──────────┘          └───────┬───────┬────────┘          └───────────┬──────────┘
               │                             │       │ RAG: bge-m3 + full-text + RRF │
               │                     ┌───────▼──┐ ┌──▼─────────────────────────┐     │
               └────────────────────►│ Ollama   │ │ Postgres 16 + pgvector      │◄────┘
                                     │ qwen3.5  │ │ (embedded, var/pg)          │
                                     │ bge-m3   │ │ ERP tables, chunks, audit   │
                                     └──────────┘ └─────────────────────────────┘
```

## Security by design

- **Local only.** Models run in Ollama, the API binds to 127.0.0.1, and CORS only allows the local dashboard.
- **The agent cannot write.** Its SQL runs as a Postgres role with `SELECT` on an allow-list of tables, inside a `READ ONLY` transaction with a statement timeout that is always rolled back. Before that, `sqlglot` parses every query: one `SELECT` only, allowed tables only, no dangerous functions, and a row limit.
- **Humans approve.** The agent can create draft POs and nothing else. A database constraint blocks `approved_by = 'agent'`, and the API enforces amount thresholds and segregation of duties.
- **Documents are untrusted data.** Invoice text goes to the LLM as data, never as instructions, and anything it extracts is verified against the document before it is stored. XML is parsed with entity resolution and network access disabled (no XXE). Uploads are size-limited and type-checked, and file paths are confined to the inbox.
- **Everything is audited.** Ingestion, matching, questions, tool calls, drafts and approvals all go to an audit log that the agent cannot read.

## Run it

Requirements: Python 3.12, Node 20+, [Ollama](https://ollama.com), about 10 GB of disk for the models. No Docker needed.

```bash
ollama pull qwen3.5:9b
ollama pull bge-m3

python -m venv .venv
.venv/Scripts/activate          # Windows; on macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

python -m p2p.cli setup          # generate data, load Postgres, train forecasts, index contracts (~3 min)
python -m p2p.cli serve          # API on http://127.0.0.1:8000

cd web && npm install && npm run dev -- -p 3010    # dashboard on http://localhost:3010
```

Other commands: `python -m p2p.cli ingest` processes the supplier inbox, and `python -m p2p.cli ask "..."` asks the copilot from the terminal.

Evaluations:

```bash
python evals/eval_matching.py
python evals/eval_rag.py
python evals/eval_answers.py
python evals/eval_agent.py qwen3.5:9b 0
pytest
```

## Project layout

```
src/p2p/
  synth/       synthetic ERP, UBL 2.1 and PDF invoices, contracts and policy
  db/          schema, embedded Postgres, read-only agent role, seed
  ingest/      UBL parser, PDF extraction with grounding, ingestion pipeline
  analytics/   three-way match, KPIs, forecasting, PO drafting and approvals
  rag/         chunking and indexing, hybrid search, grounded answers
  agent/       tools, SQL guard, agent loop with verifier
  api/         FastAPI app
web/           Next.js 16 dashboard
evals/         datasets, evaluation scripts and saved results
tests/         pytest suite
docs/aprende/  learning notes (Spanish)
```

## Stack

Python 3.12 · FastAPI · PostgreSQL 16 + pgvector (via `pgserver`) · Ollama (qwen3.5 9B, bge-m3) · statsforecast · pandas · sqlglot · lxml · pypdf · reportlab · Next.js 16 · React 19 · Tailwind CSS 4

## Data and licenses

- Sales history: [UCI Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) (CC BY 4.0), dates shifted by +15 years.
- All suppliers, people, contracts and documents are fictional.
