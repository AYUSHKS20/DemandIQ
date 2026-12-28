"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { formatDate, overview } from "@/lib/overview";
import { API_URL } from "@/lib/workspace";

const groups: [string, [string, string][]][] = [
  ["", [["/", "Overview"], ["/upload", API_URL ? "Data workspace" : "Check your data"]]],
  ["Demand intelligence", [["/forecasting", "Demand forecasting"], ["/products", "Product analytics"], ["/models", "Model laboratory"]]],
  ["Inventory intelligence", [["/inventory", "Stock risk"], ["/replenishment", "Replenishment center"]]],
  ["Financial intelligence", [["/financial", "Policy costs"]]],
];
const planned = ["Scenario simulator", "Decision tracker", "Anomaly detection", "Model monitoring", "Supplier intelligence", "AI assistant"];

function toggleTheme() {
  const root = document.documentElement;
  const next = root.dataset.theme === "dark" ? "light" : "dark";
  root.dataset.theme = next;
  try {
    localStorage.setItem("theme", next);
  } catch {
    // Storage can be blocked; the theme then lasts for this visit only.
  }
}

export function Sidebar() {
  const path = usePathname();
  return (
    <aside className="sidebar">
      <div className="brand">
        <svg viewBox="0 0 32 32" width="32" height="32" aria-hidden="true">
          <rect width="32" height="32" rx="8" fill="#6a4ce2" />
          <path d="M7 22l6-7 4 4 8-10" fill="none" stroke="#fff" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
          <circle cx="25" cy="9" r="2.5" fill="#fff" />
        </svg>
        <span>DemandIQ</span>
        <button onClick={toggleTheme}>Theme</button>
      </div>
      <nav aria-label="Main">
        {groups.map(([group, pages]) => (
          <div key={group} className="nav-group">
            {group && <p>{group}</p>}
            {pages.map(([href, name]) => (
              <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>{name}</Link>
            ))}
          </div>
        ))}
        <div className="planned">
          <p id="planned-label">Planned</p>
          <ul aria-labelledby="planned-label">{planned.map((name) => <li key={name}>{name}</li>)}</ul>
        </div>
      </nav>
      <div className="source">
        <strong>M5 Walmart dataset</strong>
        <span>Sales to {formatDate("2016-04-24")}, {overview.stores.length} stores</span>
      </div>
    </aside>
  );
}
