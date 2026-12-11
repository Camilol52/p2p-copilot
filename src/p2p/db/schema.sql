-- Procure-to-pay schema. Money is stored as NUMERIC (never float) with its ISO 4217 currency.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS fx_rates (
    currency      CHAR(3) PRIMARY KEY,
    rate_to_usd   NUMERIC(18, 8) NOT NULL,      -- 1 unit of currency = rate_to_usd USD
    as_of         DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS sites (
    site_id   SERIAL PRIMARY KEY,
    code      TEXT UNIQUE NOT NULL,
    name      TEXT NOT NULL,
    city      TEXT NOT NULL,
    country   CHAR(2) NOT NULL,
    currency  CHAR(3) NOT NULL
);

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id  SERIAL PRIMARY KEY,
    code         TEXT UNIQUE NOT NULL,
    name         TEXT NOT NULL,
    tax_id       TEXT UNIQUE NOT NULL,
    country      CHAR(2) NOT NULL,
    currency     CHAR(3) NOT NULL,
    invoice_channel TEXT NOT NULL CHECK (invoice_channel IN ('ubl_dian', 'ubl_peppol', 'pdf')),
    lead_time_days INT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    product_id   SERIAL PRIMARY KEY,
    sku          TEXT UNIQUE NOT NULL,
    description  TEXT NOT NULL,
    category     TEXT NOT NULL,
    unit         TEXT NOT NULL DEFAULT 'EA',
    pack_size    INT NOT NULL DEFAULT 1,
    list_price_usd NUMERIC(14, 2) NOT NULL,
    supplier_id  INT NOT NULL REFERENCES suppliers
);

CREATE TABLE IF NOT EXISTS contracts (
    contract_id         SERIAL PRIMARY KEY,
    code                TEXT UNIQUE NOT NULL,
    supplier_id         INT NOT NULL REFERENCES suppliers,
    start_date          DATE NOT NULL,
    end_date            DATE NOT NULL,
    currency            CHAR(3) NOT NULL,
    payment_terms_days  INT NOT NULL,
    price_tolerance_pct NUMERIC(5, 2) NOT NULL,  -- allowed invoice price deviation
    language            CHAR(2) NOT NULL,
    file_path           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contract_prices (
    contract_id   INT NOT NULL REFERENCES contracts,
    product_id    INT NOT NULL REFERENCES products,
    agreed_price  NUMERIC(14, 4) NOT NULL,
    PRIMARY KEY (contract_id, product_id)
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    po_id        SERIAL PRIMARY KEY,
    po_number    TEXT UNIQUE NOT NULL,
    supplier_id  INT NOT NULL REFERENCES suppliers,
    site_id      INT NOT NULL REFERENCES sites,
    order_date   DATE NOT NULL,
    currency     CHAR(3) NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('draft', 'approved', 'rejected', 'received', 'closed')),
    created_by   TEXT NOT NULL,                 -- 'agent' drafts can never approve themselves
    approved_by  TEXT,
    approved_at  TIMESTAMPTZ,
    CHECK (approved_by IS NULL OR approved_by <> 'agent')
);

CREATE TABLE IF NOT EXISTS po_lines (
    po_line_id  SERIAL PRIMARY KEY,
    po_id       INT NOT NULL REFERENCES purchase_orders ON DELETE CASCADE,
    line_no     INT NOT NULL,
    product_id  INT NOT NULL REFERENCES products,
    qty         NUMERIC(14, 3) NOT NULL CHECK (qty > 0),
    unit_price  NUMERIC(14, 4) NOT NULL CHECK (unit_price >= 0),
    UNIQUE (po_id, line_no)
);

CREATE TABLE IF NOT EXISTS goods_receipts (
    gr_id         SERIAL PRIMARY KEY,
    gr_number     TEXT UNIQUE NOT NULL,
    po_id         INT NOT NULL REFERENCES purchase_orders,
    received_date DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS gr_lines (
    gr_line_id    SERIAL PRIMARY KEY,
    gr_id         INT NOT NULL REFERENCES goods_receipts ON DELETE CASCADE,
    po_line_id    INT NOT NULL REFERENCES po_lines,
    qty_received  NUMERIC(14, 3) NOT NULL CHECK (qty_received >= 0)
);

CREATE TABLE IF NOT EXISTS invoices (
    invoice_id      SERIAL PRIMARY KEY,
    invoice_number  TEXT NOT NULL,
    supplier_id     INT REFERENCES suppliers,
    supplier_tax_id TEXT NOT NULL,
    po_number       TEXT,
    issue_date      DATE NOT NULL,
    due_date        DATE,
    currency        CHAR(3) NOT NULL,
    subtotal        NUMERIC(16, 2) NOT NULL,
    tax_total       NUMERIC(16, 2) NOT NULL,
    total           NUMERIC(16, 2) NOT NULL,
    source_format   TEXT NOT NULL,             -- ubl_dian | ubl_peppol | pdf
    source_file     TEXT NOT NULL,
    file_sha256     CHAR(64) UNIQUE NOT NULL,  -- the same file can never be ingested twice
    extraction      TEXT NOT NULL,             -- deterministic | llm
    status          TEXT NOT NULL DEFAULT 'ingested'
                    CHECK (status IN ('ingested', 'matched', 'exception', 'needs_review', 'approved', 'paid')),
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Note: duplicates of the same invoice number from the same supplier are DETECTED (not blocked) by the matcher.

CREATE TABLE IF NOT EXISTS invoice_lines (
    invoice_line_id SERIAL PRIMARY KEY,
    invoice_id      INT NOT NULL REFERENCES invoices ON DELETE CASCADE,
    line_no         INT NOT NULL,
    product_id      INT REFERENCES products,
    item_code       TEXT,
    description     TEXT NOT NULL,
    qty             NUMERIC(14, 3) NOT NULL,
    unit_price      NUMERIC(14, 4) NOT NULL,
    line_total      NUMERIC(16, 2) NOT NULL,
    tax_rate        NUMERIC(5, 2) NOT NULL
);

CREATE TABLE IF NOT EXISTS match_exceptions (
    exception_id    SERIAL PRIMARY KEY,
    invoice_id      INT NOT NULL REFERENCES invoices ON DELETE CASCADE,
    invoice_line_id INT REFERENCES invoice_lines ON DELETE CASCADE,
    type            TEXT NOT NULL,
    severity        TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high')),
    expected        TEXT,
    actual          TEXT,
    amount_impact   NUMERIC(16, 2),            -- in invoice currency, positive = overpayment risk
    message         TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed')),
    detected_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sales (
    sale_date   DATE NOT NULL,
    site_id     INT NOT NULL REFERENCES sites,
    product_id  INT NOT NULL REFERENCES products,
    qty         NUMERIC(14, 3) NOT NULL,
    revenue     NUMERIC(16, 2) NOT NULL,       -- in the site currency
    PRIMARY KEY (sale_date, site_id, product_id)
);

CREATE TABLE IF NOT EXISTS inventory (
    site_id     INT NOT NULL REFERENCES sites,
    product_id  INT NOT NULL REFERENCES products,
    on_hand     NUMERIC(14, 3) NOT NULL,
    as_of       DATE NOT NULL,
    PRIMARY KEY (site_id, product_id)
);

CREATE TABLE IF NOT EXISTS documents (
    doc_id       SERIAL PRIMARY KEY,
    doc_type     TEXT NOT NULL,                 -- contract | policy
    title        TEXT NOT NULL,
    supplier_id  INT REFERENCES suppliers,
    language     CHAR(2) NOT NULL,
    file_path    TEXT NOT NULL,
    sha256       CHAR(64) UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS doc_chunks (
    chunk_id   SERIAL PRIMARY KEY,
    doc_id     INT NOT NULL REFERENCES documents ON DELETE CASCADE,
    ord        INT NOT NULL,
    section    TEXT NOT NULL,
    page       INT,
    text       TEXT NOT NULL,
    embedding  vector(1024),
    -- stemmed in both languages + exact tokens (SKUs, codes): 'payments' matches 'payment', 'pagos' matches 'pago'
    tsv        tsvector GENERATED ALWAYS AS (to_tsvector('english', section || ' ' || text)
                                            || to_tsvector('spanish', section || ' ' || text)
                                            || to_tsvector('simple', section || ' ' || text)) STORED
);
CREATE INDEX IF NOT EXISTS doc_chunks_tsv ON doc_chunks USING gin (tsv);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id  BIGSERIAL PRIMARY KEY,
    ts        TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor     TEXT NOT NULL,
    action    TEXT NOT NULL,
    entity    TEXT NOT NULL,
    entity_id TEXT,
    details   JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS forecasts (
    site_id     INT NOT NULL REFERENCES sites,
    product_id  INT NOT NULL REFERENCES products,
    week_start  DATE NOT NULL,
    yhat        NUMERIC(14, 2) NOT NULL,
    model       TEXT NOT NULL,
    PRIMARY KEY (site_id, product_id, week_start)
);

CREATE TABLE IF NOT EXISTS forecast_accuracy (
    site_id     INT NOT NULL REFERENCES sites,
    product_id  INT NOT NULL REFERENCES products,
    model       TEXT NOT NULL,
    mae         NUMERIC(14, 3) NOT NULL,
    wape        NUMERIC(8, 4),
    naive_mae   NUMERIC(14, 3) NOT NULL,
    resid_std   NUMERIC(14, 3) NOT NULL,
    PRIMARY KEY (site_id, product_id)
);

-- Real public procurement data (SECOP II, datos.gov.co), loaded by p2p.public.secop
create table if not exists secop_contracts (
  contract_id text primary key, entity text, entity_nit text, department text, city text, gov_level text,
  sector text, status text, unspsc text, segment int, category text, description text, contract_type text,
  modality text, signed_at timestamp, start_date timestamp, end_date timestamp, supplier_nit text,
  supplier text, is_sme boolean, value_cop numeric, billed_cop numeric, paid_cop numeric, days_added int,
  implausible boolean default false, loaded_at timestamptz default now()
);
create index if not exists secop_signed_idx on secop_contracts(signed_at);
