import pandas as pd, pathlib
p = pathlib.Path("data/raw/uci")
pq = p/"online_retail_ii.parquet"
if not pq.exists():
    xs = pd.read_excel(p/"online_retail_II.xlsx", sheet_name=None, dtype={"Invoice":str,"StockCode":str,"Customer ID":"float"})
    df = pd.concat(xs.values(), ignore_index=True)
    for c in ("Description","Country","StockCode","Invoice"): df[c] = df[c].astype("string")
    df.to_parquet(pq)
df = pd.read_parquet(pq)
print(df.shape, df.columns.tolist())
print(df.InvoiceDate.min(), df.InvoiceDate.max())
ok = df[(df.Quantity>0)&(df.Price>0)&~df.Invoice.str.startswith("C")&df.StockCode.str.match(r"^\d{5}[A-Z]?$")]
g = ok.groupby("StockCode").agg(q=("Quantity","sum"), days=("InvoiceDate", lambda s: s.dt.date.nunique()), desc=("Description","first"), price=("Price","median"))
g = g.sort_values("days", ascending=False)
print(g.head(30).to_string())
print((g.days>400).sum(), "products with >400 selling days")
