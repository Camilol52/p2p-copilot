// Turns the codes and fixed-format messages that come from the API into the person's language.
// Data that is a record of the world (company names, contract text, product names) is shown as it was written.
import type { Lang } from "./i18n";
import { siteName } from "./workspace";

export const L = (lang: Lang, en: string, es: string) => (lang === "es" ? es : en);
const pick = (m: Record<string, [string, string]>, k: string, lang: Lang) => (m[k] ? m[k][lang === "es" ? 1 : 0] : k.replaceAll("_", " "));

const EXCEPTIONS: Record<string, [string, string]> = {
  duplicate_invoice: ["Duplicate invoice", "Factura duplicada"], tax_error: ["Tax error", "Error de impuestos"],
  qty_over_received: ["Billed > received", "Cobrado > recibido"], price_over_contract: ["Price over contract", "Precio mayor al contrato"],
  arithmetic_error: ["Arithmetic error", "Error de cálculo"], unknown_item: ["Item not on PO", "Artículo fuera de la orden"],
  missing_po: ["Missing PO", "Sin orden de compra"], no_goods_receipt: ["No goods receipt", "Sin recibo de mercancía"],
  unknown_supplier: ["Unknown supplier", "Proveedor desconocido"], po_supplier_mismatch: ["PO of another supplier", "Orden de otro proveedor"],
  currency_mismatch: ["Currency mismatch", "Moneda distinta"],
};
export const exceptionType = (k: string, lang: Lang) => pick(EXCEPTIONS, k, lang);

const ACTIONS: Record<string, [string, string]> = {
  ingest: ["Invoice read", "Factura leída"], ingest_failed: ["Invoice rejected", "Factura rechazada"],
  three_way_match: ["Three-way match", "Cruce de tres vías"], agent_question: ["Copilot answered", "El copiloto respondió"],
  draft_po: ["Draft PO created", "Borrador de orden creado"], approved: ["PO approved", "Orden aprobada"],
  rejected: ["PO rejected", "Orden rechazada"], exception_resolved: ["Exception resolved", "Excepción resuelta"],
  exception_dismissed: ["Exception dismissed", "Excepción descartada"], seed: ["Demo data loaded", "Datos de la demo cargados"],
  index_documents: ["Contracts indexed", "Contratos indexados"], secop_download: ["Public data loaded", "Datos públicos cargados"],
  secop_sync: ["Public data synced", "Datos públicos sincronizados"], demo_reset: ["Demo restarted", "Demo reiniciada"],
  report_export: ["Report exported", "Reporte exportado"], contract_upload: ["Contract added", "Contrato agregado"],
  contract_removed: ["Contract removed", "Contrato quitado"], company_import: ["Company loaded", "Empresa cargada"],
};
export const actionName = (k: string, lang: Lang) => pick(ACTIONS, k, lang);

const ENTITIES: Record<string, [string, string]> = {
  invoice: ["invoice", "factura"], match_exception: ["exception", "excepción"], purchase_order: ["purchase order", "orden de compra"],
  agent: ["copilot", "copiloto"], documents: ["documents", "documentos"], database: ["database", "base de datos"],
  secop_contracts: ["public contracts", "contratos públicos"], file: ["file", "archivo"], report: ["report", "reporte"],
};
export const entityName = (k: string, lang: Lang) => pick(ENTITIES, k, lang);

const STATUSES: Record<string, [string, string]> = {
  draft: ["Draft", "Borrador"], approved: ["Approved", "Aprobada"], rejected: ["Rejected", "Rechazada"], received: ["Received", "Recibida"],
  matched: ["Matched", "Coincide"], exception: ["Exception", "Excepción"], needs_review: ["Needs review", "Por revisar"],
  already_ingested: ["Already processed", "Ya procesada"],
};
export const statusName = (k: string, lang: Lang) => pick(STATUSES, k, lang);

const ROLES: Record<string, [string, string]> = {
  ap_clerk: ["Accounts payable clerk", "Auxiliar de cuentas por pagar"], head_of_procurement: ["Head of Procurement", "Jefe de Compras"],
  cfo: ["Chief Financial Officer", "Dirección Financiera"], agent: ["AI agent", "Agente de IA"], matcher: ["Automatic match", "Cruce automático"],
  cli: ["Command line", "Línea de comandos"], system: ["System", "Sistema"], user: ["User", "Usuario"],
};
export function roleName(k: string, lang: Lang) {
  const [base, site] = k.split(".");
  if (site) {
    const city = siteName(site, lang);
    if (base === "site_manager") return L(lang, `Site manager, ${city}`, `Gerencia de sede, ${city}`);
    if (base === "buyer") return L(lang, `Buyer, ${city}`, `Compras, ${city}`);
  }
  return ROLES[k] ? pick(ROLES, k, lang) : k;
}
export const cityName = siteName;

const ES_CATEGORY: Record<string, string> = {
  "Ceramics": "Cerámica", "Home Decor": "Decoración", "Bags": "Bolsos", "Kitchen & Baking": "Cocina y repostería", "Paper & Party": "Papelería y fiesta",
  "Lighting & Candles": "Iluminación y velas", "Textiles": "Textiles", "Toys & Games": "Juguetes y juegos",
  "Live plants & animals": "Plantas y animales", "Raw materials": "Materias primas", "Chemicals": "Químicos", "Resins & rubber": "Resinas y caucho",
  "Paper materials": "Papel", "Fuels & lubricants": "Combustibles y lubricantes", "Mining machinery": "Maquinaria minera",
  "Farming machinery": "Maquinaria agrícola", "Construction machinery": "Maquinaria de construcción", "Industrial machinery": "Maquinaria industrial",
  "Material handling": "Manejo de materiales", "Vehicles": "Vehículos", "Power equipment": "Equipos de energía", "Tools": "Herramientas",
  "Building components": "Materiales de construcción", "Manufacturing components": "Componentes de manufactura", "Electronic components": "Componentes electrónicos",
  "Electrical & lighting": "Eléctricos e iluminación", "HVAC & plumbing": "Climatización y plomería", "Lab & measuring": "Laboratorio y medición",
  "Medical supplies": "Insumos médicos", "IT & telecom": "Tecnología y telecom", "Office supplies": "Útiles de oficina", "Audio-visual": "Audiovisual",
  "Security & safety": "Seguridad y protección", "Cleaning supplies": "Aseo", "Service industry equipment": "Equipos para servicios",
  "Sports & recreation": "Deporte y recreación", "Food & beverages": "Alimentos y bebidas", "Pharmaceuticals": "Medicamentos",
  "Domestic appliances": "Electrodomésticos", "Apparel & personal care": "Ropa y cuidado personal", "Jewelry": "Joyería",
  "Published products": "Publicaciones", "Furniture": "Muebles", "Educational materials": "Material educativo", "Farming services": "Servicios agrícolas",
  "Mining & oil services": "Servicios de minería y petróleo", "Construction services": "Servicios de construcción", "Industrial services": "Servicios industriales",
  "Cleaning services": "Servicios de aseo", "Environmental services": "Servicios ambientales", "Transport & storage": "Transporte y bodegaje",
  "Management services": "Servicios de gestión", "Engineering services": "Servicios de ingeniería", "Design & editorial": "Diseño y edición",
  "Utilities": "Servicios públicos", "Financial services": "Servicios financieros", "Healthcare services": "Servicios de salud",
  "Education services": "Servicios educativos", "Travel & food services": "Viajes y alimentación", "Personal services": "Servicios personales",
  "Public order services": "Orden público", "Civic services": "Servicios cívicos", "Organizations": "Organizaciones", "Land & buildings": "Inmuebles",
  "Other": "Otros", "Unclassified": "Sin clasificar",
};
export const category = (k: string, lang: Lang) => (lang === "es" ? ES_CATEGORY[k] ?? k : k);

const EN_MODALITY: Record<string, string> = {
  "mínima cuantía": "Small purchases", "selección abreviada subasta inversa": "Reverse auction", "contratación régimen especial": "Special regime",
  "selección abreviada de menor cuantía": "Abbreviated selection", "contratación régimen especial (con ofertas)": "Special regime (with bids)",
  "contratación directa": "Direct award", "contratación directa (con ofertas)": "Direct award (with bids)", "licitación pública": "Public tender",
  "seleccion abreviada menor cuantia sin manifestacion interes": "Abbreviated selection (open)",
};
export const modality = (k: string, lang: Lang) => (lang === "en" ? EN_MODALITY[k.toLowerCase()] ?? k : k);

const REASONS: Record<string, string> = {
  "value looks like a data-entry error": "parece un error de digitación", "billed above contract value": "facturado por encima del contrato",
  "value far above category norm": "muy por encima de su categoría",
};
export const reviewReason = (k: string, lang: Lang) => (lang === "es" ? REASONS[k] ?? k : k);

// Fixed-format messages written by the matching and approval code. Order does not matter: each pattern is exact.
const role = (s: string) => roleName(s, "es");
const MESSAGES: [RegExp, (...m: string[]) => string][] = [
  [/^Invoice (.+) was already registered \(invoice_id (\d+)\)\. Do not pay\.$/, (a, b) => `La factura ${a} ya estaba registrada (id ${b}). No pagar.`],
  [/^Supplier tax id (.+) is not in the vendor master\.$/, (a) => `El NIT ${a} no está en la lista de proveedores.`],
  [/^Line (\d+): (\S+) x (\S+) = (\S+), invoice says (\S+)\.$/, (n, q, p, c, d) => `Línea ${n}: ${q} x ${p} = ${c}, la factura dice ${d}.`],
  [/^Line totals add up to (\S+), invoice subtotal is (\S+)\.$/, (a, b) => `Las líneas suman ${a}, el subtotal de la factura es ${b}.`],
  [/^Tax by line rates should be (\S+), invoice charges (\S+)\.$/, (a, b) => `El impuesto debería ser ${a}, la factura cobra ${b}.`],
  [/^Subtotal \+ tax does not equal the invoice total\.$/, () => "Subtotal + impuesto no da el total de la factura."],
  [/^PO reference (.+) does not exist\. Policy: return invoice\.$/, (a) => `La orden ${a} no existe. Política: devolver la factura.`],
  [/^PO (\S+) belongs to another supplier\.$/, (a) => `La orden ${a} es de otro proveedor.`],
  [/^PO is in (\S+), invoice in (\S+)\.$/, (a, b) => `La orden está en ${a} y la factura en ${b}.`],
  [/^No goods receipt for PO (\S+) yet: hold payment\.$/, (a) => `La orden ${a} aún no tiene recibo de mercancía: retener el pago.`],
  [/^Line (\d+): item (\S+) \((.+)\) is not on PO (\S+)\.$/, (n, i, d, p) => `Línea ${n}: el artículo ${i} (${d}) no está en la orden ${p}.`],
  [/^Line (\d+) \((.+?)\): unit price (\S+) vs agreed (\S+) \(tolerance (\S+)%\)\.$/, (n, i, a, b, c) => `Línea ${n} (${i}): precio unitario ${a}, pactado ${b} (tolerancia ${c} %).`],
  [/^Line (\d+) \((.+?)\): billed (\S+) units but only (\S+) received and not yet billed\.$/, (n, i, a, b) => `Línea ${n} (${i}): cobran ${a} unidades y solo hay ${b} recibidas sin facturar.`],
  [/^unique invoice number$/, () => "número de factura único"],
  [/^item on PO$/, () => "artículo en la orden"],
  [/^AI agents cannot approve purchase orders.*$/, () => "Un agente de IA no puede aprobar órdenes de compra."],
  [/^PO (\S+) not found$/, (a) => `No existe la orden ${a}.`],
  [/^PO (\S+) is (\S+), only drafts can be decided$/, (a, b) => `La orden ${a} ya está en estado «${statusName(b, "es").toLowerCase()}»: solo se deciden borradores.`],
  [/^Segregation of duties: the creator of a PO cannot approve it\.$/, () => "Separación de funciones: quien crea una orden no puede aprobarla."],
  [/^PO amount (\S+ \S+) requires (\S+); (\S+) is not enough\.$/, (a, b, c) => `La orden vale ${a} y requiere: ${role(b)}. Tu cargo (${role(c)}) no alcanza.`],
  [/^A site manager can only approve purchase orders of their own site\.$/, () => "Una gerencia de sede solo aprueba órdenes de su propia sede."],
  [/^open exception not found$/, () => "Esa excepción ya estaba cerrada."],
  [/^only \.xml \(UBL 2\.1\) and \.pdf invoices are accepted$/, () => "Solo se aceptan facturas .xml (UBL 2.1) y .pdf."],
  [/^file larger than 10 MB$/, () => "El archivo pesa más de 10 MB."],
  [/^only PDF contracts are accepted$/, () => "Solo se aceptan contratos en PDF. Si lo tienes en Word, guárdalo como PDF."],
  [/^the PDF is protected with a password$/, () => "El PDF tiene contraseña. Quítala y vuelve a subirlo."],
  [/^the PDF has more than (\d+) pages$/, (a) => `El PDF tiene más de ${a} páginas.`],
  [/^the PDF has no readable text \(it looks like a scan\)$/, () => "El PDF es una foto o un escaneo y no tiene texto que se pueda leer."],
  [/^the PDF is damaged and cannot be read$/, () => "El PDF está dañado y no se puede leer."],
  [/^only \.xlsx and \.csv files are accepted$/, () => "Solo se aceptan archivos .xlsx y .csv."],
  [/^another file is being loaded$/, () => "Ya se está cargando otro archivo. Espera a que termine."],
  [/^not a PDF file$/, () => "El archivo no es un PDF."],
  [/^(.+) is not printed in the document$/, (a) => `${a} no aparece impreso en el documento`],
  [/^Failed to fetch$/, () => "No hay conexión con la app local. Revisa que siga abierta."],
  [/^Local model unavailable: .*$/, () => "El modelo local no responde. Revisa que Ollama esté abierto."],
];
export function message(text: string | null | undefined, lang: Lang): string {
  if (!text) return "";
  const clean = text.replace(/^(Api)?Error: /, "");
  if (lang === "en") {
    if (clean === "Failed to fetch") return "The local app is not answering. Check that it is still open.";
    const m = /^PO amount (\S+ \S+) requires (\S+); (\S+) is not enough\.$/.exec(clean);
    return m ? `This order is worth ${m[1]} and requires: ${roleName(m[2], "en")}. Your role (${roleName(m[3], "en")}) is not enough.` : clean;
  }
  for (const [re, f] of MESSAGES) {
    const m = re.exec(clean);
    if (m) return f(...m.slice(1));
  }
  return clean;
}
