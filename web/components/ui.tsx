"use client";

import { type ReactNode, useMemo, useState } from "react";
import { ALL, categories, categoryName, overview } from "@/lib/overview";
import type { Level } from "@/lib/inventory";

export const storeName = (id: string) => (id === ALL ? "All stores" : id.replace("_", " "));

export function StoreSelect({ value, onChange, all = true }: { value: string; onChange: (v: string) => void; all?: boolean }) {
  return (
    <label>Store
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {all && <option value={ALL}>All stores</option>}
        {overview.stores.map((id) => <option key={id} value={id}>{storeName(id)}</option>)}
      </select>
    </label>
  );
}

export function CategorySelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <label>Category
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value={ALL}>All categories</option>
        {categories.map((id) => <option key={id} value={id}>{categoryName(id)}</option>)}
      </select>
    </label>
  );
}

export function PageHead({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return <header><div><h1>{title}</h1><p>{children}</p></div>{action}</header>;
}

export function Kpi({ label, value, note }: { label: string; value: string; note?: ReactNode }) {
  return <article><h2>{label}</h2><strong>{value}</strong><span className="muted">{note}</span></article>;
}

const icons: Record<Level, string> = { Critical: "■", High: "▲", Medium: "◆", Low: "●" };
export function RiskBadge({ level }: { level: Level }) {
  return <span className={`risk ${level.toLowerCase()}`}><span aria-hidden="true">{icons[level]}</span> {level}</span>;
}

export function Loading({ error }: { error: string }) {
  return error ? <p className="card" role="alert">{error}. Reload the page to try again.</p> : <p className="card muted" role="status">Loading products…</p>;
}

export type Column<T> = {
  key: string; label: string; render: (row: T) => ReactNode; sort?: (row: T) => number | string; number?: boolean;
};

export function DataTable<T extends { item: string }>({ rows, columns, sortBy, onSelect, selected, empty }: {
  rows: T[]; columns: Column<T>[]; sortBy: { key: string; down: boolean }; onSelect?: (item: string) => void;
  selected?: string; empty: string;
}) {
  const [sort, setSort] = useState(sortBy);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const sorted = useMemo(() => {
    const text = search.trim().toUpperCase().replaceAll(" ", "_");
    const found = text ? rows.filter((row) => row.item.includes(text)) : rows;
    const by = columns.find((column) => column.key === sort.key)?.sort;
    if (!by) return found;
    return [...found].sort((a, b) => {
      const x = by(a), y = by(b);
      return (x < y ? -1 : x > y ? 1 : 0) * (sort.down ? -1 : 1);
    });
  }, [rows, search, sort]);
  const pages = Math.max(Math.ceil(sorted.length / 20), 1);
  const current = Math.min(page, pages - 1);
  return (
    <>
      <div className="table-tools">
        <input type="search" placeholder="Find a product, e.g. FOODS_3_090" aria-label="Find a product" value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }} />
        <span className="muted">{sorted.length.toLocaleString("en-US")} products</span>
      </div>
      <div className="table-wrap">
        <table>
          <thead><tr>{columns.map((column) => (
            <th key={column.key} className={column.number ? "number" : ""} aria-sort={sort.key === column.key ? (sort.down ? "descending" : "ascending") : undefined}>
              {column.sort ? (
                <button onClick={() => { setSort({ key: column.key, down: sort.key === column.key ? !sort.down : Boolean(column.number) }); setPage(0); }}>
                  {column.label}{sort.key === column.key && <span aria-hidden="true"> {sort.down ? "↓" : "↑"}</span>}
                </button>
              ) : column.label}
            </th>
          ))}</tr></thead>
          <tbody>
            {sorted.slice(current * 20, current * 20 + 20).map((row) => (
              <tr key={row.item} className={selected === row.item ? "selected" : ""}>
                {columns.map((column, i) => (
                  <td key={column.key} className={column.number ? "number" : ""}>
                    {i === 0 && onSelect ? <button className="link" onClick={() => onSelect(row.item)}>{row.item}</button> : column.render(row)}
                  </td>
                ))}
              </tr>
            ))}
            {!sorted.length && <tr><td colSpan={columns.length} className="muted">{empty}</td></tr>}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <div className="pager">
          <button className="secondary" disabled={!current} onClick={() => setPage(current - 1)}>Previous</button>
          <span className="muted">Page {current + 1} of {pages}</span>
          <button className="secondary" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>Next</button>
        </div>
      )}
    </>
  );
}
