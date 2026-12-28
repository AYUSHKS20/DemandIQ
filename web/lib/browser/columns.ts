/** Works out which column holds what, by the same rules as src/workspace/columns.py. */
import { DataProblem, type Table } from "./read.ts";
import { isBlank, toDay, toFlag, toNumber } from "./values.ts";

type Kind = "date" | "number" | "flag" | "text";
type FieldRule = { label: string; names: string[]; kind: Kind; required?: boolean };

// "sales" and "amount" are left out on purpose, because they may be money or units.
export const FIELDS: Record<string, FieldRule> = {
  date: { label: "Date", kind: "date", required: true, names: ["date", "sale date", "sales date", "invoice date", "bill date", "transaction date", "day"] },
  product: { label: "Product ID or SKU", kind: "text", required: true, names: ["sku", "sku id", "sku code", "product id", "product code", "item id", "item code", "material code", "article code", "product", "item", "product name", "item name"] },
  store: { label: "Store or location", kind: "text", names: ["store id", "store code", "store", "location id", "location", "outlet id", "outlet", "branch id", "branch", "warehouse", "depot", "shop", "store name", "branch name"] },
  units: { label: "Units sold", kind: "number", required: true, names: ["units sold", "units", "quantity sold", "qty sold", "quantity", "qty", "sales qty", "sales quantity", "sold qty", "sold quantity"] },
  price: { label: "Selling price per unit", kind: "number", names: ["selling price", "sell price", "sale price", "unit price", "price", "rate"] },
  promotion: { label: "Discount or promotion", kind: "flag", names: ["promotion", "promo", "on promotion", "is promotion", "discount", "discount percent", "discount pct", "scheme"] },
  on_hand: { label: "Stock on hand", kind: "number", names: ["on hand", "stock on hand", "inventory on hand", "closing stock", "current stock", "stock", "inventory", "stock qty"] },
  stockout: { label: "Out of stock", kind: "flag", names: ["stockout", "stock out", "out of stock", "oos"] },
  supplier: { label: "Supplier", kind: "text", names: ["supplier id", "supplier code", "supplier", "vendor id", "vendor code", "vendor", "supplier name", "vendor name"] },
  order_date: { label: "Purchase order date", kind: "date", names: ["purchase order date", "po date", "order date", "purchase date"] },
  delivery_date: { label: "Delivery date", kind: "date", names: ["delivery date", "delivered on", "received date", "receipt date", "grn date"] },
};

const SAMPLE_ROWS = 2000;
const plain = (name: string) => name.toLowerCase().replaceAll("%", " percent ").replace(/[^a-z0-9]+/g, " ").trim();
const READS: Record<Exclude<Kind, "text">, (cell: string) => boolean> = {
  date: (cell) => !Number.isNaN(toDay(cell, "dmy")) || !Number.isNaN(toDay(cell, "mdy")),
  number: (cell) => !Number.isNaN(toNumber(cell)),
  flag: (cell) => toFlag(cell) !== null,
};

/** At least half of the filled cells can be read as this kind of value. */
function fits(cells: string[], kind: Kind): boolean {
  const filled = cells.slice(0, SAMPLE_ROWS).filter((cell) => !isBlank(cell));
  if (!filled.length || kind === "text") return filled.length > 0;
  return filled.filter(READS[kind]).length / filled.length >= 0.5;
}

/** Suggested column for each field. A known name must also hold values that fit it. */
export function suggestColumns({ columns, cells }: Table): Record<string, string> {
  const byName = new Map<string, string>();
  for (const column of columns) if (!byName.has(plain(column))) byName.set(plain(column), column);
  const mapping: Record<string, string> = {};
  const free = (column: string) => !Object.values(mapping).includes(column);
  const cellsOf = (column: string) => cells[columns.indexOf(column)];
  for (const [key, field] of Object.entries(FIELDS)) {
    const column = field.names.map((name) => byName.get(name)).find((name) => name !== undefined && free(name) && fits(cellsOf(name), field.kind));
    if (column !== undefined) mapping[key] = column;
  }
  if (!mapping.date) {
    const dated = columns.filter((column) => free(column) && fits(cellsOf(column), "date"));
    if (dated.length === 1) mapping.date = dated[0];
  }
  return mapping;
}

/** The user's choices win over suggestions. An empty choice leaves a field out. */
export function chooseColumns(table: Table, chosen: Record<string, string>): Record<string, string> {
  const taken = Object.values(chosen);
  const suggested = Object.entries(suggestColumns(table)).filter(([key, column]) => !(key in chosen) && !taken.includes(column));
  const mapping = Object.fromEntries([...suggested, ...Object.entries(chosen).filter(([, column]) => column)]);
  const used = Object.values(mapping);
  const absent = used.filter((column) => !table.columns.includes(column));
  if (absent.length) throw new DataProblem(`Columns not in the file: ${absent.join(", ")}`);
  if (new Set(used).size < used.length) throw new DataProblem("Two fields point at the same column");
  const missing = Object.entries(FIELDS).filter(([key, field]) => field.required && !mapping[key]).map(([, field]) => field.label);
  if (missing.length) throw new DataProblem(`No column chosen for: ${missing.join(", ")}`);
  return mapping;
}
