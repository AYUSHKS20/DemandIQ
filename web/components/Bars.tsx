type Row = { label: string; value: number; display: string; detail: string };

/** Horizontal bars. Every bar is labelled, so the chart also reads as a list. */
export function Bars({ rows }: { rows: Row[] }) {
  const max = Math.max(...rows.map((row) => row.value));
  return (
    <ul className="bars">
      {rows.map((row) => (
        <li key={row.label} title={row.detail}>
          <span>{row.label}</span>
          <div><i style={{ width: `${(row.value / max) * 100}%` }} /></div>
          <b>{row.display}</b>
        </li>
      ))}
    </ul>
  );
}

export function Columns({ rows }: { rows: Row[] }) {
  const max = Math.max(...rows.map((row) => row.value));
  return (
    <ul className="columns">
      {rows.map((row) => (
        <li key={row.label} title={row.detail}>
          <b>{row.display}</b>
          <i style={{ height: `${(row.value / max) * 130}px` }} />
          <span>{row.label}</span>
        </li>
      ))}
    </ul>
  );
}
