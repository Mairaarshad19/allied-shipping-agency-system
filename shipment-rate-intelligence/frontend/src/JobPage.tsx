import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type JobDetail, type Lookups } from "./api";
import { formatMoney } from "./money";

const decimalPattern = /^\d+(?:\.\d{1,4})?$/;

export default function JobPage({ role }: { role: "owner" | "staff" }) {
  const { jobId = "" } = useParams();
  const [job, setJob] = useState<JobDetail | null>(null);
  const [lookups, setLookups] = useState<Lookups | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError("");
    Promise.all([api.job(jobId), api.lookups()])
      .then(([jobData, lookupData]) => {
        if (!mounted) return;
        setJob(jobData);
        setLookups(lookupData);
      })
      .catch((reason: unknown) => {
        if (mounted) setError(reason instanceof Error ? reason.message : "Could not load this job.");
      })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [jobId, refresh]);

  if (loading && !job) return <Loading />;
  if (error && !job) return <ErrorPanel message={error} onRetry={() => setRefresh((value) => value + 1)} />;
  if (!job || !lookups) return null;
  const reload = () => setRefresh((value) => value + 1);

  return (
    <>
      <Link className="back-link" to="/jobs">‹ Back to jobs</Link>
      {error && <div className="inline-error" role="alert">{error}</div>}
      <header className="job-sticky-header">
        <div className="job-identity">
          <div><p className="eyebrow">SHIPMENT DETAILS</p><h1>{job.job_number}</h1><p>{job.client_name ?? "Client not set"} · {job.mode} freight · {job.direction}</p></div>
          <div className="job-statuses"><StatusBadge status={job.operational_status} /><StatusBadge status={job.financial_status} /></div>
        </div>
        <div className="job-header-finance">
          <div><span>Route</span><strong>{[job.origin, job.destination].filter(Boolean).join(" → ") || "Not set"}</strong></div>
          <div><span>Profit</span><strong>{job.profit.profit_incomplete ? <em>Incomplete</em> : role === "owner" ? formatMoney(job.profit.profit_base, job.base_currency) : "Owner only"}</strong></div>
          <div><span>Receivable</span><strong>{formatMoney(job.outstanding.receivable_base, job.base_currency)}</strong></div>
          <div><span>Payable</span><strong>{formatMoney(job.outstanding.payable_base, job.base_currency)}</strong></div>
        </div>
      </header>

      <div className="job-page-grid">
        <section className="panel job-overview-panel">
          <PanelTitle title="Shipment overview" subtitle="Route and job information" />
          <div className="job-info-grid">
            <Info label="Client" value={job.client_name} />
            <Info label="Carrier" value={job.carrier_name} />
            <Info label="Origin" value={job.origin} />
            <Info label="Destination" value={job.destination} />
            <Info label="Port of loading" value={job.pol} />
            <Info label="Port of discharge" value={job.pod} />
            <Info label="Created" value={formatDate(job.created_at)} />
            <Info label="Updated" value={formatDate(job.updated_at)} />
          </div>
          <div className="reference-list">
            <strong>References</strong>
            {job.references.length ? job.references.map((reference) => (
              <span key={reference.id}>{reference.reference_type.replaceAll("_", " ")}: {reference.reference_value}</span>
            )) : <span>No additional references</span>}
          </div>
        </section>

        <section className="panel profit-card">
          <PanelTitle title="Profit summary" subtitle={`Amounts in ${job.base_currency}`} />
          {job.profit.profit_incomplete && <p className="warning-note">Profit incomplete — one or more charges need an exchange rate.</p>}
          {role === "owner" ? (
            <>
              <MoneyLine label="Buying total" value={job.profit.buy_total_base} currency={job.base_currency} />
              <MoneyLine label="Selling total" value={job.profit.sell_total_base} currency={job.base_currency} />
              <MoneyLine label="Profit" value={job.profit.profit_base} currency={job.base_currency} strong />
              {job.profit.margin_pct !== null && <p className="margin-label">Margin {job.profit.margin_pct}%</p>}
            </>
          ) : <p className="muted-copy">Profit details are visible to owners only.</p>}
        </section>

        <Timeline job={job} lookups={lookups} onChanged={reload} />
        <Containers job={job} onChanged={reload} />
        <Voyages job={job} onChanged={reload} />
        <Charges job={job} lookups={lookups} role={role} onChanged={reload} />
      </div>
    </>
  );
}

function Timeline({ job, lookups, onChanged }: { job: JobDetail; lookups: Lookups; onChanged: () => void }) {
  const events = [...job.timeline].sort((left, right) => right.occurred_at.localeCompare(left.occurred_at));
  const [correcting, setCorrecting] = useState<string | null>(null);
  return (
    <section className="panel job-section">
      <PanelTitle title="Timeline" subtitle="Recorded events, newest first" />
      <EventForm jobId={job.id} lookups={lookups} onSaved={onChanged} />
      {events.length ? <ol className="event-timeline">{events.map((event) => (
        <li key={event.id}>
          <span className="event-point" />
          <div className="event-content">
            <div className="event-title"><strong>{event.event_type.replaceAll("_", " ")}</strong><time>{formatDateTime(event.occurred_at)}</time></div>
            <p>{event.notes || "No note added"} <span className="source-tag">{event.source}</span></p>
            {correcting === event.id
              ? <EventForm jobId={job.id} lookups={lookups} original={event} onSaved={() => { setCorrecting(null); onChanged(); }} onCancel={() => setCorrecting(null)} />
              : <button className="text-button" onClick={() => setCorrecting(event.id)}>Correct event</button>}
          </div>
        </li>
      ))}</ol> : <EmptyState title="No events recorded" body="Add an event to start the shipment timeline." />}
    </section>
  );
}

function EventForm({
  jobId, lookups, original, onSaved, onCancel,
}: {
  jobId: string;
  lookups: Lookups;
  original?: JobDetail["timeline"][number];
  onSaved: () => void;
  onCancel?: () => void;
}) {
  const [eventType, setEventType] = useState(original?.event_type ?? lookups.event_types[0]?.code ?? "");
  const [occurredAt, setOccurredAt] = useState(toLocalDateTime(original?.occurred_at));
  const [notes, setNotes] = useState(original?.notes ?? "");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!eventType && lookups.event_types.length) setEventType(lookups.event_types[0].code);
  }, [eventType, lookups.event_types]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("");
    setBusy(true);
    try {
      const payload = { event_type: eventType, occurred_at: new Date(occurredAt).toISOString(), notes: notes.trim() || undefined };
      if (original) await api.correctEvent(original.id, payload);
      else await api.createEvent(jobId, payload);
      setMessage(original ? "Correction saved." : "Event added.");
      onSaved();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not save this event.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="inline-form event-form" onSubmit={(event) => void submit(event)}>
      <label>Event type<select required value={eventType} onChange={(event) => setEventType(event.target.value)}>{lookups.event_types.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label>
      <label>Date and time<input type="datetime-local" required value={occurredAt} onChange={(event) => setOccurredAt(event.target.value)} /></label>
      <label className="wide-field">Note<input maxLength={5000} value={notes} onChange={(event) => setNotes(event.target.value)} /></label>
      {message && <p className="form-message wide-field" role="status">{message}</p>}
      <div className="wide-field form-actions">
        <button className="button button-primary" disabled={busy || !eventType}>{busy ? "Saving…" : original ? "Save correction" : "Add event"}</button>
        {onCancel && <button className="button button-secondary" type="button" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

function Containers({ job, onChanged }: { job: JobDetail; onChanged: () => void }) {
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [size, setSize] = useState("40");
  const [number, setNumber] = useState("");
  const [seal, setSeal] = useState("");

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await api.createContainer(job.id, {
        size_type: size,
        container_number: number.trim() || undefined,
        seal_number: seal.trim() || undefined,
      });
      setNumber("");
      setSeal("");
      setAdding(false);
      onChanged();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not add this container.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel job-section">
      <PanelTitle title="Containers" subtitle={`${job.containers.length} listed`} action={<button className="text-button" onClick={() => setAdding((value) => !value)}>{adding ? "Cancel" : "+ Add container"}</button>} />
      {adding && <form className="inline-form compact-form" onSubmit={(event) => void add(event)}>
        <label>Size<select value={size} onChange={(event) => setSize(event.target.value)}><option value="20">20 ft</option><option value="40">40 ft</option><option value="40HC">40 ft high cube</option><option value="other">Other</option></select></label>
        <label>Container number (optional)<input maxLength={20} value={number} onChange={(event) => setNumber(event.target.value.toUpperCase())} placeholder="ABCD1234567" /></label>
        <label>Seal number (optional)<input maxLength={100} value={seal} onChange={(event) => setSeal(event.target.value)} /></label>
        <button className="button button-primary" disabled={busy}>{busy ? "Adding…" : "Save container"}</button>
      </form>}
      {error && <p className="form-message" role="alert">{error}</p>}
      {job.containers.length ? <div className="container-list">{job.containers.map((container) => <ContainerRow key={container.id} container={container} onSaved={onChanged} />)}</div> : <EmptyState title="No containers yet" body="Add a container now or leave its number blank and fill it in later." />}
    </section>
  );
}

function ContainerRow({ container, onSaved }: { container: JobDetail["containers"][number]; onSaved: () => void }) {
  const [editing, setEditing] = useState(!container.container_number);
  const [number, setNumber] = useState(container.container_number ?? "");
  const [seal, setSeal] = useState(container.seal_number ?? "");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("");
    setBusy(true);
    try {
      await api.updateContainer(container.id, {
        container_number: number.trim() || undefined,
        seal_number: seal.trim() || undefined,
      });
      setEditing(false);
      setMessage("Container updated.");
      onSaved();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not update this container.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="container-row">
      <div><strong>{container.container_number ?? "Container number not set"}</strong><span>{container.size_type} ft{container.seal_number ? ` · seal ${container.seal_number}` : ""}</span></div>
      {editing ? <form className="container-edit" onSubmit={(event) => void save(event)}>
        <label htmlFor={`container-${container.id}`}>Container number</label>
        <input id={`container-${container.id}`} required maxLength={20} value={number} onChange={(event) => setNumber(event.target.value.toUpperCase())} />
        <label htmlFor={`seal-${container.id}`}>Seal number</label>
        <input id={`seal-${container.id}`} maxLength={100} value={seal} onChange={(event) => setSeal(event.target.value)} />
        <button className="button button-secondary" disabled={busy}>{busy ? "Saving…" : "Save number"}</button>
      </form> : <button className="text-button" onClick={() => setEditing(true)}>Edit number</button>}
      {message && <span className="form-message" role="status">{message}</span>}
    </article>
  );
}

function Voyages({ job, onChanged }: { job: JobDetail; onChanged: () => void }) {
  const [adding, setAdding] = useState(false);
  const [vessel, setVessel] = useState("");
  const [voyageNumber, setVoyageNumber] = useState("");
  const [pol, setPol] = useState("");
  const [pod, setPod] = useState("");
  const [eta, setEta] = useState("");
  const [etd, setEtd] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!vessel.trim() && !voyageNumber.trim()) {
      setMessage("Enter a vessel name or voyage number.");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api.createVoyage(job.id, {
        vessel_name: vessel.trim() || undefined,
        voyage_number: voyageNumber.trim() || undefined,
        pol: pol.trim() || undefined,
        pod: pod.trim() || undefined,
        etd: etd ? new Date(etd).toISOString() : undefined,
        eta: eta ? new Date(eta).toISOString() : undefined,
      });
      setVessel("");
      setVoyageNumber("");
      setPol("");
      setPod("");
      setEta("");
      setEtd("");
      setAdding(false);
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not add this voyage.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel job-section">
      <PanelTitle title="Voyages & ETA" subtitle="Vessel schedule and port details" action={<button className="text-button" onClick={() => setAdding((value) => !value)}>{adding ? "Cancel" : "+ Add voyage"}</button>} />
      {adding && <form className="inline-form voyage-form" onSubmit={(event) => void add(event)}>
        <label>Vessel name<input maxLength={200} value={vessel} onChange={(event) => setVessel(event.target.value)} /></label>
        <label>Voyage number<input maxLength={100} value={voyageNumber} onChange={(event) => setVoyageNumber(event.target.value)} /></label>
        <label>Port of loading<input maxLength={200} value={pol} onChange={(event) => setPol(event.target.value)} /></label>
        <label>Port of discharge<input maxLength={200} value={pod} onChange={(event) => setPod(event.target.value)} /></label>
        <label>ETD<input type="datetime-local" value={etd} onChange={(event) => setEtd(event.target.value)} /></label>
        <label>ETA<input type="datetime-local" value={eta} onChange={(event) => setEta(event.target.value)} /></label>
        {message && <p className="form-message wide-field" role="alert">{message}</p>}
        <button className="button button-primary wide-field" disabled={busy}>{busy ? "Adding…" : "Save voyage"}</button>
      </form>}
      {job.voyages.length ? <div className="voyage-list">{job.voyages.map((voyage) => (
        <article className="voyage-row" key={voyage.id}>
          <div><strong>{voyage.vessel_name || "Vessel not set"}</strong><span>{voyage.voyage_number ? `Voyage ${voyage.voyage_number}` : "Voyage number not set"}</span></div>
          <div><span>Route</span><strong>{[voyage.pol, voyage.pod].filter(Boolean).join(" → ") || "Not set"}</strong></div>
          <div><span>ETA</span><strong>{voyage.eta ? formatDateTime(voyage.eta) : "Not set"}</strong></div>
        </article>
      ))}</div> : !adding && <EmptyState title="No voyages added" body="Add vessel details and an ETA when they are available." />}
    </section>
  );
}

function Charges({ job, lookups, role, onChanged }: { job: JobDetail; lookups: Lookups; role: "owner" | "staff"; onChanged: () => void }) {
  const [adding, setAdding] = useState(false);
  const buying = job.charges.filter((charge) => charge.side === "buy");
  const selling = job.charges.filter((charge) => charge.side === "sell");
  return (
    <section className="panel job-section charge-section">
      <PanelTitle title="Charges" subtitle={`Buy and sell charges · base currency ${job.base_currency}`} action={<button className="text-button" onClick={() => setAdding((value) => !value)}>{adding ? "Cancel" : "+ Add charge"}</button>} />
      {adding && <ChargeForm jobId={job.id} lookups={lookups} baseCurrency={job.base_currency} onSaved={() => { setAdding(false); onChanged(); }} />}
      <div className="charge-summary">
        {role === "owner" ? <>
          <MoneyLine label="Buying total" value={job.profit.buy_total_base} currency={job.base_currency} />
          <MoneyLine label="Selling total" value={job.profit.sell_total_base} currency={job.base_currency} />
          <MoneyLine label="Profit" value={job.profit.profit_base} currency={job.base_currency} strong />
          {job.profit.profit_incomplete && <p className="warning-note">Profit incomplete while one or more charges need a rate.</p>}
        </> : <p className="muted-copy">Profit totals are visible to owners only.</p>}
      </div>
      <ChargeTable title="Buying charges" charges={buying} job={job} onChanged={onChanged} />
      <ChargeTable title="Selling charges" charges={selling} job={job} onChanged={onChanged} />
    </section>
  );
}

function ChargeForm({ jobId, lookups, baseCurrency, onSaved }: { jobId: string; lookups: Lookups; baseCurrency: string; onSaved: () => void }) {
  const [code, setCode] = useState(lookups.charge_types[0]?.code ?? "");
  const [side, setSide] = useState<"buy" | "sell">("sell");
  const [quantity, setQuantity] = useState("1");
  const [unitAmount, setUnitAmount] = useState("");
  const [currency, setCurrency] = useState(baseCurrency);
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState<"estimate" | "confirmed">("estimate");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!decimalPattern.test(quantity) || !decimalPattern.test(unitAmount)) {
      setMessage("Enter quantity and amount as decimal numbers with up to 4 decimal places.");
      return;
    }
    setMessage("");
    setBusy(true);
    try {
      await api.createCharge(jobId, {
        charge_code: code, side, quantity, unit_amount: unitAmount, currency,
        description: description.trim() || undefined, status,
      });
      onSaved();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not add this charge.");
    } finally {
      setBusy(false);
    }
  }

  return <form className="inline-form charge-form" onSubmit={(event) => void submit(event)}>
    <label>Charge type<select required value={code} onChange={(event) => setCode(event.target.value)}>{lookups.charge_types.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label>
    <label>Buy or sell<select value={side} onChange={(event) => setSide(event.target.value as "buy" | "sell")}><option value="sell">Selling</option><option value="buy">Buying</option></select></label>
    <label>Quantity<input required inputMode="decimal" value={quantity} onChange={(event) => setQuantity(event.target.value)} /></label>
    <label>Unit amount<input required inputMode="decimal" value={unitAmount} onChange={(event) => setUnitAmount(event.target.value)} placeholder="0.00" /></label>
    <label>Currency<input required minLength={3} maxLength={3} pattern="[A-Z]{3}" value={currency} onChange={(event) => setCurrency(event.target.value.toUpperCase())} /></label>
    <label>Status<select value={status} onChange={(event) => setStatus(event.target.value as "estimate" | "confirmed")}><option value="estimate">Estimate</option><option value="confirmed">Confirmed</option></select></label>
    <label className="wide-field">Description (optional)<input maxLength={500} value={description} onChange={(event) => setDescription(event.target.value)} /></label>
    {message && <p className="form-message wide-field" role="alert">{message}</p>}
    <button className="button button-primary wide-field" disabled={busy || !code}>{busy ? "Adding charge…" : "Save charge"}</button>
  </form>;
}

function ChargeTable({ title, charges, job, onChanged }: {
  title: string; charges: JobDetail["charges"]; job: JobDetail; onChanged: () => void;
}) {
  return (
    <div className="charge-table-block">
      <h3>{title}</h3>
      {charges.length ? <div className="table-wrap"><table>
        <thead><tr><th>Charge</th><th>Amount</th><th>Base amount</th><th>Status</th><th>Rate</th><th>Actions</th></tr></thead>
        <tbody>{charges.map((charge) => (
          <tr key={charge.id}>
            <td><strong>{charge.charge_name}</strong><small>{charge.description || charge.charge_code}</small></td>
            <td>{formatMoney(charge.amount, charge.currency)}</td>
            <td>{charge.amount_base ? formatMoney(charge.amount_base, job.base_currency) : "—"}</td>
            <td><StatusBadge status={charge.status} /></td>
            <td>{charge.exchange_rate_to_base ? <span className="rate-locked">Locked</span> : <span className="profit-warning">Needs rate</span>}</td>
            <td><ChargeActions charge={charge} job={job} onChanged={onChanged} /></td>
          </tr>
        ))}</tbody>
      </table></div> : <p className="empty-row">No {title.toLowerCase()} yet.</p>}
    </div>
  );
}

function ChargeActions({ charge, job, onChanged }: { charge: JobDetail["charges"][number]; job: JobDetail; onChanged: () => void }) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  async function perform(action: "lock" | "void") {
    if (action === "void" && !window.confirm(`Void ${charge.charge_name}? This cannot be undone.`)) return;
    setBusy(true);
    setMessage("");
    try {
      if (action === "lock") await api.lockChargeRate(charge.id);
      else await api.voidCharge(charge.id);
      setMessage(action === "lock" ? "Rate locked." : "Charge voided.");
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not update this charge.");
    } finally {
      setBusy(false);
    }
  }
  const canLock = !charge.exchange_rate_to_base && charge.currency !== job.base_currency && charge.status !== "void";
  return <div className="charge-actions">
    {canLock && <button className="small-action" disabled={busy} onClick={() => void perform("lock")}>Lock rate</button>}
    {charge.status !== "void" && <button className="small-action danger-action" disabled={busy} onClick={() => void perform("void")}>Void</button>}
    {message && <span className="action-hint" role="status">{message}</span>}
  </div>;
}

function PanelTitle({ title, subtitle, action }: { title: string; subtitle: string; action?: ReactNode }) {
  return <div className="panel-heading"><div><h2>{title}</h2><p>{subtitle}</p></div>{action}</div>;
}

function Info({ label, value }: { label: string; value: string | null }) {
  return <div className="info-item"><span>{label}</span><strong>{value || "—"}</strong></div>;
}

function MoneyLine({ label, value, currency, strong = false }: { label: string; value: string; currency: string; strong?: boolean }) {
  return <div className={`money-line${strong ? " money-line-strong" : ""}`}><span>{label}</span><strong>{formatMoney(value, currency)}</strong></div>;
}

function StatusBadge({ status }: { status: string }) {
  return <span className={`status-badge status-${status}`}>{status.replaceAll("_", " ")}</span>;
}

function EmptyState({ title, body }: { title: string; body: string }) {
  return <div className="empty-state"><span aria-hidden="true">—</span><strong>{title}</strong><p>{body}</p></div>;
}

function ErrorPanel({ message, onRetry }: { message: string; onRetry: () => void }) {
  return <div className="error-panel" role="alert"><div><strong>Could not load this job</strong><p>{message}</p></div><button className="button button-secondary" onClick={onRetry}>Try again</button></div>;
}

function Loading() {
  return <div className="loading-state" role="status"><span className="spinner" />Loading job details…</div>;
}

function toLocalDateTime(value?: string | null) {
  const date = value ? new Date(value) : new Date();
  const localDate = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return localDate.toISOString().slice(0, 16);
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat("en", { dateStyle: "medium" }).format(new Date(value));
}

function formatDateTime(value: string) {
  return new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}
