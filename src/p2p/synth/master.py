"""Master data of the fictional company "Andina Home Retail" (all names are invented)."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

TODAY = "2026-12-09"           # last day of (date-shifted) sales history
DATE_SHIFT_YEARS = 15          # Online Retail II (2009-12 .. 2011-12) shifted to 2024-12 .. 2026-12

FX_TO_USD = {"USD": Decimal("1"), "COP": Decimal("0.00025"), "MXN": Decimal("0.0556"), "EUR": Decimal("1.08")}

SITES = [
    # code, name, city, country, currency
    ("BOG", "Andina Home Bogotá", "Bogotá", "CO", "COP"),
    ("MDE", "Andina Home Medellín", "Medellín", "CO", "COP"),
    ("MEX", "Andina Home Ciudad de México", "Ciudad de México", "MX", "MXN"),
]

DOMESTIC_TAX = {"CO": Decimal("19"), "MX": Decimal("16"), "ES": Decimal("21"), "US": Decimal("0")}


@dataclass(frozen=True)
class Supplier:
    code: str
    name: str
    tax_id: str
    country: str
    currency: str
    channel: str          # ubl_dian | ubl_peppol | pdf
    lead_time: int
    language: str
    payment_terms: int
    tolerance_pct: Decimal
    early_discount: str | None
    incoterm: str | None
    min_order: str
    late_penalty: str
    claim_days: int
    address: str
    email: str


def nit_check_digit(nit: str) -> int:
    """DIAN verification digit (módulo 11) for a Colombian NIT."""
    weights = [3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71]
    s = sum(int(d) * w for d, w in zip(reversed(nit), weights))
    r = s % 11
    return r if r < 2 else 11 - r


def _nit(base: str) -> str:
    return f"{base}-{nit_check_digit(base)}"


SUPPLIERS = [
    Supplier("SUP-CO-01", "Empaques del Valle S.A.S.", _nit("901245678"), "CO", "COP", "ubl_dian", 5, "es", 30,
             Decimal("2.0"), "2 % si se paga dentro de los 10 días siguientes a la factura", None,
             "COP 1.500.000", "0,5 % del valor de la orden por día de retraso, máximo 10 %", 15,
             "Cra. 7 # 45-12, Cali, Colombia", "facturacion@empaquesdelvalle.example"),
    Supplier("SUP-CO-02", "Cerámicas La Sabana S.A.S.", _nit("900876543"), "CO", "COP", "ubl_dian", 7, "es", 45,
             Decimal("1.5"), None, None, "COP 2.000.000",
             "1 % del valor de la orden por día de retraso, máximo 8 %", 10,
             "Km 3 vía Chía, Cundinamarca, Colombia", "cartera@ceramicaslasabana.example"),
    Supplier("SUP-CO-03", "Papelería Andina Ltda.", _nit("830112233"), "CO", "COP", "ubl_dian", 4, "es", 30,
             Decimal("2.0"), "1,5 % si se paga dentro de los 8 días siguientes a la factura", None,
             "COP 800.000", "0,3 % del valor de la orden por día de retraso, máximo 6 %", 20,
             "Calle 13 # 68-40, Bogotá, Colombia", "facturas@papeleriaandina.example"),
    Supplier("SUP-MX-01", "Velas y Luz de Jalisco S.A. de C.V.", "VLJ190315AB2", "MX", "MXN", "pdf", 10, "es", 60,
             Decimal("3.0"), None, "DAP", "MXN 25,000", "0,5 % por día de retraso, máximo 5 %", 30,
             "Av. Vallarta 2440, Guadalajara, Jalisco, México", "cobranza@velasjalisco.example"),
    Supplier("SUP-US-01", "Brightway Home Goods Inc.", "84-3920175", "US", "USD", "pdf", 21, "en", 60,
             Decimal("2.5"), "1% if paid within 15 days of invoice date", "FOB Miami",
             "USD 2,500", "0.5% of the order value per week of delay, capped at 5%", 30,
             "2200 NW 72nd Ave, Miami, FL 33122, USA", "ar@brightwayhome.example"),
    Supplier("SUP-US-02", "Little Makers Toys LLC", "47-1185520", "US", "USD", "pdf", 18, "en", 45,
             Decimal("2.0"), None, "FOB Houston", "USD 1,000",
             "1% of the order value per week of delay, capped at 6%", 21,
             "9800 Westpark Dr, Houston, TX 77063, USA", "billing@littlemakers.example"),
    Supplier("SUP-ES-01", "Hogar Mediterráneo S.L.", "ESB65432198", "ES", "EUR", "ubl_peppol", 30, "es", 60,
             Decimal("2.0"), None, "CIF Cartagena", "EUR 1.200",
             "0,5 % por semana de retraso, máximo 5 %", 30,
             "Carrer de Pallars 85, 08018 Barcelona, España", "facturacion@hogarmediterraneo.example"),
    Supplier("SUP-ES-02", "Textil Barcelona S.L.", "ESB08765432", "ES", "EUR", "ubl_peppol", 28, "es", 45,
             Decimal("1.0"), "2 % por pronto pago dentro de 10 días", "CIF Cartagena", "EUR 800",
             "1 % por semana de retraso, máximo 8 %", 20,
             "Carrer de Sants 120, 08014 Barcelona, España", "admin@textilbcn.example"),
]

# description keyword -> (category, supplier). First match wins, so order matters.
CATEGORY_RULES = [
    (("APRON", "CUSHION", "TOWEL", "DOORMAT", "DOOR MAT", "TEA TOWEL", "OVEN GLOVE", "HOT WATER BOTTLE"), "Textiles", "SUP-ES-02"),
    (("BAG", "SHOPPER", "LUNCHBOX", "LUNCH BOX"), "Bags", "SUP-CO-01"),
    (("MUG", "BOWL", "PLATE", "CERAMIC", "TRINKET", "CUP", "SAUCER", "TEAPOT"), "Ceramics", "SUP-CO-02"),
    (("CAKE CASES", "BAKING", "TIN", "JAR", "BOTTLE", "CAKESTAND", "CAKE STAND", "KITCHEN", "STRAWS", "COOKIE CUTTER",
      "CUTLERY", "SNACK BOX", "MILK JUG", "MEASURING", "MINI CASES"),
     "Kitchen & Baking", "SUP-ES-01"),
    (("T-LIGHT", "CANDLE", "LIGHT", "LANTERN", "HOLDER", "NIGHT"), "Lighting & Candles", "SUP-MX-01"),
    (("NAPKIN", "PAPER", "CARD", "BUNTING", "WRAP", "PARTY", "PENCIL", "NOTEBOOK", "STICKER", "CHALKBOARD"),
     "Paper & Party", "SUP-CO-03"),
    (("BLOCK", "TOY", "GAME", "SNAP", "SPACEBOY", "DOLLY", "DOMINOES", "SKITTLES", "PLAYHOUSE", "JIGSAW", "GLIDERS",
      "FELTCRAFT"),
     "Toys & Games", "SUP-US-02"),
]
DEFAULT_CATEGORY = ("Home Decor", "SUP-US-01")


def classify(description: str) -> tuple[str, str]:
    d = description.upper()
    for keys, cat, sup in CATEGORY_RULES:
        if any(k in d for k in keys):
            return cat, sup
    return DEFAULT_CATEGORY


APPROVAL_POLICY = {
    # PO amount in USD -> approver role
    "site_manager_max_usd": 1500,
    "procurement_head_max_usd": 12000,
    # above that: CFO
}
