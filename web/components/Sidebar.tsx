import { formatDate, overview } from "@/lib/overview";

const planned = [
  "Demand forecasting",
  "Inventory intelligence",
  "Replenishment center",
  "Product analytics",
  "Store analytics",
  "Financial intelligence",
  "Scenario simulator",
  "Model laboratory",
  "Anomaly detection",
  "Model monitoring",
  "Supplier intelligence",
  "AI assistant",
];

export function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="brand">
        <svg viewBox="0 0 32 32" width="32" height="32" aria-hidden="true">
          <rect width="32" height="32" rx="8" fill="#6a4ce2" />
          <path d="M7 22l6-7 4 4 8-10" fill="none" stroke="#fff" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
          <circle cx="25" cy="9" r="2.5" fill="#fff" />
        </svg>
        <span>DemandIQ</span>
      </div>
      <nav aria-label="Main">
        <a href="/" aria-current="page">Overview</a>
        <div className="planned">
          <p id="planned-label">Planned</p>
          <ul aria-labelledby="planned-label">
            {planned.map((name) => (
              <li key={name}>{name}</li>
            ))}
          </ul>
        </div>
      </nav>
      <div className="source">
        <strong>M5 Walmart dataset</strong>
        <span>Historical data to {formatDate(overview.lastDay)}</span>
      </div>
    </aside>
  );
}
