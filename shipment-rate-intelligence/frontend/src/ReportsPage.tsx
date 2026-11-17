import { useEffect, useState } from "react";
import { ApiError, api } from "./api";
import { formatMoney } from "./money";

type Report = {
  from: string; to: string;
  base_currency: string;
  summary: { jobs: number; complete_jobs: number; incomplete_jobs: number; profit: string; receivables: string; payables: string };
  margins: Array<{ job_number: string; job_date: string; client_name: string; origin: string | null; destination: string | null; buy_total_base: string | null; sell_total_base: string | null; profit_base: string | null; margin_pct: string | null; profit_incomplete: boolean }>;
  client_ranking: Array<{ client_name: string; jobs: number; profit: string }>;
  rate_shifts: Array<{ month: string; client_name: string; origin: string; destination: string; currency: string; side: string; average_rate: string; low_rate: string; high_rate: string; observations: number }>;
  delays: Array<{ event_type: string; events: number; avg_days_after_eta: string | null }>;
};

const today = new Date().toISOString().slice(0, 10);
const monthStart = `${today.slice(0, 8)}01`;
const amount = (value: string | null | undefined, currency: string) => formatMoney(value, currency);
const number = (value: string | null | undefined) => value == null ? "—" : Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 });

export default function ReportsPage() {
  const [from, setFrom] = useState(monthStart);
  const [to, setTo] = useState(today);
  const [data, setData] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function load() {
    setBusy(true); setError("");
    try { setData(await api.reports(from, to)); }
    catch (reason) { setError(reason instanceof ApiError && reason.status === 403 ? "Reports are available to the workspace owner." : reason instanceof Error ? reason.message : "Could not load reports."); }
    finally { setBusy(false); }
  }
  useEffect(() => { void load(); }, []);
  async function exportCsv() {
    try {
      const response = await fetch(`/api/reports/margins.csv?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`, { credentials: "include" });
      if (!response.ok) throw new Error("CSV export failed.");
      const blob = await response.blob(); const url = URL.createObjectURL(blob); const link = document.createElement("a");
      link.href = url; link.download = `asa-margins-${from}-${to}.csv`; link.click(); URL.revokeObjectURL(url);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "CSV export failed."); }
  }
  return <main className="page-content">
    <div className="page-title-row"><div><p className="eyebrow">FINANCE</p><h1>Reports</h1><p className="intro-copy">Margin, client performance, rate movement, delays and open balances.</p></div></div>
    <section className="panel report-filters"><label>From<input type="date" value={from} onChange={e => setFrom(e.target.value)} /></label><label>To<input type="date" value={to} onChange={e => setTo(e.target.value)} /></label><button className="button button-primary" disabled={busy} onClick={() => void load()}>{busy ? "Loading…" : "Apply"}</button><button className="button button-secondary" onClick={() => void exportCsv()}>Export margins CSV</button></section>
    {error && <p className="form-error" role="alert">{error}</p>}
    {data && <>
      <section className="metric-grid report-metrics"><Metric label="Jobs in period" value={data.summary.jobs} /><Metric label="Profit complete" value={`${data.summary.complete_jobs} / ${data.summary.jobs}`} /><Metric label={`Total profit · ${data.base_currency}`} value={amount(data.summary.profit, data.base_currency)} /><Metric label="Profit incomplete" value={data.summary.incomplete_jobs} /><Metric label={`Receivables · ${data.base_currency}`} value={amount(data.summary.receivables, data.base_currency)} /><Metric label={`Payables · ${data.base_currency}`} value={amount(data.summary.payables, data.base_currency)} /></section>
      <section className="panel report-table"><h2>Job margins · {data.base_currency}</h2><div className="table-scroll"><table><thead><tr><th>Job</th><th>Date</th><th>Client</th><th>Lane</th><th>Buy</th><th>Sell</th><th>Profit</th><th>Margin</th></tr></thead><tbody>{data.margins.map((r, i) => <tr key={`${r.job_number}-${i}`}><td>{r.job_number}</td><td>{r.job_date}</td><td>{r.client_name}</td><td>{r.origin ?? "—"} → {r.destination ?? "—"}</td><td>{amount(r.buy_total_base, data.base_currency)}</td><td>{amount(r.sell_total_base, data.base_currency)}</td><td>{r.profit_incomplete ? "Incomplete" : amount(r.profit_base, data.base_currency)}</td><td>{r.profit_incomplete ? "—" : `${number(r.margin_pct)}%`}</td></tr>)}</tbody></table>{!data.margins.length && <p className="empty-row">No jobs in this date range.</p>}</div></section>
      <section className="report-columns"><ReportTable title="Client ranking" headers={["Client", "Jobs", "Profit"]} rows={data.client_ranking.map(r => [r.client_name, String(r.jobs), amount(r.profit, data.base_currency)])} /><ReportTable title="Rate movement" headers={["Month", "Client", "Lane", "Currency", "Side", "Average", "Low–high"]} rows={data.rate_shifts.map(r => [String(r.month).slice(0, 10), r.client_name, `${r.origin} → ${r.destination}`, r.currency, r.side, number(r.average_rate), `${number(r.low_rate)}–${number(r.high_rate)}`])} /><ReportTable title="Arrival delays" headers={["Event", "Count", "Avg days after ETA"]} rows={data.delays.map(r => [r.event_type, String(r.events), number(r.avg_days_after_eta)])} /></section>
      <p className="form-message">Jobs with missing exchange rates remain marked incomplete and are excluded from profit totals. Balance totals are current outstanding balances.</p>
    </>}
  </main>;
}

function Metric({ label, value }: { label: string; value: string | number }) { return <article className="metric-card"><span>{label}</span><strong>{value}</strong></article>; }
function ReportTable({ title, headers, rows }: { title: string; headers: string[]; rows: string[][] }) { return <section className="panel report-table"><h2>{title}</h2><div className="table-scroll"><table><thead><tr>{headers.map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>)}</tbody></table>{!rows.length && <p className="empty-row">No data for this period.</p>}</div></section>; }
