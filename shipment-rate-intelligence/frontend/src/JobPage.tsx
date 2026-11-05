import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type JobDetail, type Lookups, type Party } from "./api";
import { getInvoiceAvailability } from "./invoiceEligibility";
import { formatMoney } from "./money";

const moneyPattern = /^\d+(?:\.\d{1,4})?$/;
const exchangeRatePattern = /^\d+(?:\.\d{1,8})?$/;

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
        <Documents job={job} lookups={lookups} onChanged={reload} />
        <Invoices job={job} onChanged={reload} />
        <SupplierBills job={job} onChanged={reload} />
        <Reminders job={job} onChanged={reload} />
        <History job={job} />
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
    if (!moneyPattern.test(quantity) || !moneyPattern.test(unitAmount)) {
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
  async function perform(action: "lock" | "void" | "confirm") {
    if (action === "void" && !window.confirm(`Void ${charge.charge_name}? This cannot be undone.`)) return;
    setBusy(true);
    setMessage("");
    try {
      if (action === "lock") await api.lockChargeRate(charge.id);
      else if (action === "confirm") await api.updateCharge(charge.id, { version: charge.version, status: "confirmed" });
      else await api.voidCharge(charge.id);
      setMessage(action === "lock" ? "Rate locked." : action === "confirm" ? "Charge confirmed." : "Charge voided.");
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
    {charge.status === "estimate" && <button className="small-action" disabled={busy} onClick={() => void perform("confirm")}>Confirm</button>}
    {charge.status !== "void" && <button className="small-action danger-action" disabled={busy} onClick={() => void perform("void")}>Void</button>}
    {message && <span className="action-hint" role="status">{message}</span>}
  </div>;
}

function Documents({ job, lookups, onChanged }: { job: JobDetail; lookups: Lookups; onChanged: () => void }) {
  const [adding, setAdding] = useState(false);
  const [documentCode, setDocumentCode] = useState("");
  const [title, setTitle] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (documentCode || !lookups.document_types.length) return;
    setDocumentCode(lookups.document_types[0].code);
  }, [documentCode, lookups.document_types]);

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("");
    setBusy(true);
    try {
      await api.createDocument(job.id, { document_code: documentCode, title: title.trim() });
      setTitle("");
      setAdding(false);
      setMessage("Document added. Upload file metadata to add its first version.");
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not add this document.");
    } finally {
      setBusy(false);
    }
  }

  const missing = new Set(job.missing_documents.map((item) => item.code));
  return (
    <section className="panel job-section">
      <PanelTitle title="Documents" subtitle="File metadata and forwarding records" action={
        <button className="text-button" onClick={() => setAdding((value) => !value)}>{adding ? "Cancel" : "+ Add document"}</button>
      } />
      {job.missing_documents.length > 0 && <div className="missing-documents">
        <strong>Required documents still missing</strong>
        {job.missing_documents.map((item) => <span key={item.code}>{item.name}</span>)}
      </div>}
      {adding && <form className="inline-form compact-form" onSubmit={(event) => void add(event)}>
        <label>Document type<select required value={documentCode} onChange={(event) => setDocumentCode(event.target.value)}>
          {lookups.document_types.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}
        </select></label>
        <label>Title<input required maxLength={300} value={title} onChange={(event) => setTitle(event.target.value)} /></label>
        <button className="button button-primary" disabled={busy || !documentCode}>{busy ? "Adding…" : "Save document"}</button>
      </form>}
      {message && <p className="form-message" role="status">{message}</p>}
      {job.documents.length ? <div className="document-list">
        {job.documents.map((document) => <DocumentRow key={document.id} document={document} missing={missing.has(document.document_code)} onChanged={onChanged} />)}
      </div> : <EmptyState title="No documents added" body="Document file contents stay in your file store; this page records versions and forwarding metadata only." />}
    </section>
  );
}

function DocumentRow({ document, missing, onChanged }: {
  document: JobDetail["documents"][number]; missing: boolean; onChanged: () => void;
}) {
  const [addingVersion, setAddingVersion] = useState(false);
  const [filename, setFilename] = useState("");
  const [mime, setMime] = useState("application/pdf");
  const [size, setSize] = useState("");
  const [sha256, setSha256] = useState("");
  const [storageKey, setStorageKey] = useState("");
  const [status, setStatus] = useState<"draft" | "sent_for_review" | "approved" | "final">("draft");
  const [notes, setNotes] = useState("");
  const [forwardVersion, setForwardVersion] = useState("");
  const [contact, setContact] = useState("");
  const [channel, setChannel] = useState<"email" | "whatsapp" | "hand" | "courier" | "other">("email");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const versions = document.versions ?? [];

  async function saveVersion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!/^\d+$/.test(size)) {
      setMessage("Enter the file size as a whole number of bytes.");
      return;
    }
    if (!/^[a-fA-F0-9]{64}$/.test(sha256)) {
      setMessage("Enter the file's 64-character SHA-256 checksum.");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api.createDocumentVersion(document.id, {
        filename: filename.trim(), mime: mime.trim(), size_bytes: parseInteger(size), sha256,
        storage_key: storageKey.trim(), status, notes: notes.trim() || undefined,
      });
      setAddingVersion(false);
      setFilename("");
      setSize("");
      setSha256("");
      setStorageKey("");
      setNotes("");
      setMessage("Version saved.");
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not save this version.");
    } finally {
      setBusy(false);
    }
  }

  async function forward(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      await api.forwardDocument(document.id, {
        version_id: forwardVersion,
        to_contact: contact.trim() || undefined,
        channel,
      });
      setMessage("Forwarding recorded.");
      setForwardVersion("");
      setContact("");
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not record forwarding.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="document-card">
      <div className="document-title-row">
        <div><strong>{document.document_name}</strong><span>{document.title}</span></div>
        <div className="document-badges">
          {missing && <span className="profit-warning">Required · missing</span>}
          {!missing && <span className="rate-locked">Requirement met</span>}
        </div>
      </div>
      {versions.length ? <ol className="version-list">{versions.map((version) => (
        <li key={version.id}>
          <div className="version-top"><strong>Version {version.version_no}: {version.filename}</strong><StatusBadge status={version.status} /></div>
          <span>{version.mime} · {version.size_bytes.toLocaleString("en")} bytes · {formatDateTime(version.created_at)}</span>
          <span className="checksum">{version.sha256}</span>
          {(version.forwards ?? []).map((forwardRecord) => <span key={forwardRecord.id} className="forward-record">Forwarded by {forwardRecord.channel} to {forwardRecord.to_contact ?? "contact"} · {formatDateTime(forwardRecord.forwarded_at)}</span>)}
        </li>
      ))}</ol> : <p className="empty-row">No versions have been recorded.</p>}
      <div className="document-actions">
        <button className="small-action" onClick={() => setAddingVersion((value) => !value)}>{addingVersion ? "Cancel version" : "Add version / mark final"}</button>
      </div>
      {addingVersion && <form className="inline-form document-form" onSubmit={(event) => void saveVersion(event)}>
        <label>Filename<input required maxLength={500} value={filename} onChange={(event) => setFilename(event.target.value)} /></label>
        <label>MIME type<input required maxLength={200} value={mime} onChange={(event) => setMime(event.target.value)} /></label>
        <label>Size in bytes<input required inputMode="numeric" value={size} onChange={(event) => setSize(event.target.value)} /></label>
        <label>Version status<select value={status} onChange={(event) => setStatus(event.target.value as typeof status)}>
          <option value="draft">Draft</option><option value="sent_for_review">Sent for review</option><option value="approved">Approved</option><option value="final">Final</option>
        </select></label>
        <label className="wide-field">SHA-256 checksum<input required minLength={64} maxLength={64} value={sha256} onChange={(event) => setSha256(event.target.value)} /></label>
        <label className="wide-field">Storage key<input required maxLength={1000} value={storageKey} onChange={(event) => setStorageKey(event.target.value)} /></label>
        <label className="wide-field">Notes (optional)<input maxLength={2000} value={notes} onChange={(event) => setNotes(event.target.value)} /></label>
        <p className="form-message wide-field">Enter metadata for a file already stored in your configured file store. This form does not upload file bytes.</p>
        <button className="button button-primary wide-field" disabled={busy}>{busy ? "Saving…" : "Save version"}</button>
      </form>}
      {versions.length > 0 && <form className="inline-form forward-form" onSubmit={(event) => void forward(event)}>
        <label>Version to forward<select required value={forwardVersion} onChange={(event) => setForwardVersion(event.target.value)}>
          <option value="">Choose version</option>{versions.map((version) => <option key={version.id} value={version.id}>Version {version.version_no} · {version.filename}</option>)}
        </select></label>
        <label>Channel<select value={channel} onChange={(event) => setChannel(event.target.value as typeof channel)}>
          <option value="email">Email</option><option value="whatsapp">WhatsApp</option><option value="hand">Hand delivery</option><option value="courier">Courier</option><option value="other">Other</option>
        </select></label>
        <label>Contact (optional)<input maxLength={300} value={contact} onChange={(event) => setContact(event.target.value)} /></label>
        <button className="button button-secondary" disabled={busy || !forwardVersion}>Record forward</button>
      </form>}
      {message && <p className="form-message" role="status">{message}</p>}
    </article>
  );
}

function Invoices({ job, onChanged }: { job: JobDetail; onChanged: () => void }) {
  const [selected, setSelected] = useState<string[]>([]);
  const [dueDate, setDueDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [formOpen, setFormOpen] = useState(false);
  const availability = getInvoiceAvailability(job.charges);
  const invoiceable = availability.kind === "ready" ? availability.charges : [];
  const selectedCharges = invoiceable.filter((charge) => selected.includes(charge.id));
  const selectedCurrencies = new Set(selectedCharges.map((charge) => charge.currency));
  const invoiceCurrency = selectedCharges[0]?.currency ?? job.base_currency;

  function toggleCharge(id: string) {
    setSelected((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current, id]);
  }

  function openForm() {
    setSelected(invoiceable.map((charge) => charge.id));
    setDueDate("");
    setMessage("");
    setFormOpen(true);
  }

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected.length) {
      setMessage("Choose at least one confirmed selling charge.");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api.createInvoice(job.id, {
        charge_ids: selected,
        due_date: dueDate || undefined,
        currency: invoiceCurrency,
      });
      setSelected([]);
      setDueDate("");
      setFormOpen(false);
      setMessage("Draft invoice created.");
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not create this invoice.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel job-section">
      <PanelTitle title="Invoices" subtitle="Create invoices from confirmed selling charges" />
      {availability.kind === "ready"
        ? <>
          {!formOpen && <button className="button button-primary" onClick={openForm}>Create invoice</button>}
          {formOpen && <form className="inline-form invoice-create-form" onSubmit={(event) => void create(event)}>
            <fieldset className="charge-picker wide-field"><legend>Choose charges · invoice currency {invoiceCurrency}</legend>
              {invoiceable.map((charge) => <label key={charge.id} className="checkbox-row">
                <input type="checkbox" checked={selected.includes(charge.id)} onChange={() => toggleCharge(charge.id)} />
                <span>{charge.charge_name} · {formatMoney(charge.amount, charge.currency)}</span>
              </label>)}
            </fieldset>
            {selectedCurrencies.size > 1 && <p className="form-message wide-field" role="alert">Invoice charges must all use the same currency.</p>}
            <label>Due date (optional)<input type="date" value={dueDate} onChange={(event) => setDueDate(event.target.value)} /></label>
            <button className="button button-primary" disabled={busy || selected.length === 0}>{busy ? "Saving…" : "Save as draft"}</button>
            <button className="button button-secondary" type="button" onClick={() => setFormOpen(false)}>Cancel</button>
          </form>}
        </>
        : <p className="empty-row">{availability.message}</p>}
      {message && <p className="form-message" role="status">{message}</p>}
      {job.invoices.length ? <div className="finance-list">{job.invoices.map((invoice) => (
        <InvoiceRow key={invoice.id} invoice={invoice} onChanged={onChanged} />
      ))}</div> : <EmptyState title="No invoices yet" body="Draft and issued invoices will appear here." />}
    </section>
  );
}

function InvoiceRow({ invoice, onChanged }: { invoice: JobDetail["invoices"][number]; onChanged: () => void }) {
  const [paying, setPaying] = useState(false);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("bank_transfer");
  const [reference, setReference] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function updateStatus(action: "issue" | "void") {
    const verb = action === "issue" ? "Issue" : "Void";
    if (!window.confirm(`${verb} invoice ${invoice.invoice_number}? ${action === "void" ? "This cannot be undone." : ""}`)) return;
    setBusy(true);
    setMessage("");
    try {
      if (action === "issue") await api.issueInvoice(invoice.id);
      else await api.voidInvoice(invoice.id, `Voided from job ${invoice.invoice_number}`);
      setMessage(action === "issue" ? "Invoice issued." : "Invoice voided.");
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : `Could not ${action} this invoice.`);
    } finally {
      setBusy(false);
    }
  }

  async function pay(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!isPositiveDecimal(amount, moneyPattern)) {
      setMessage("Enter a payment amount greater than zero, with up to 4 decimal places.");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api.recordPayment("invoice", invoice.id, {
        amount, currency: invoice.currency, method: method.trim(),
        reference: reference.trim() || undefined,
      });
      setMessage("Payment recorded.");
      setAmount("");
      setReference("");
      setPaying(false);
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not record payment.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="finance-card">
      <div className="finance-card-heading">
        <div><strong>{invoice.invoice_number}</strong><span>{formatMoney(invoice.total, invoice.currency)} · paid {formatMoney(invoice.paid, invoice.currency)} · balance {formatMoney(invoice.balance, invoice.currency)}</span></div>
        <StatusBadge status={invoice.status} />
      </div>
      <div className="finance-card-sub"><span>Due {invoice.due_date ? formatDate(invoice.due_date) : "not set"}</span><span>{invoice.lines.length} line(s)</span></div>
      {invoice.lines.map((line) => <div className="line-item" key={line.id}><span>{line.description} · {line.quantity} × {formatMoney(line.unit_price, invoice.currency)}</span><strong>{formatMoney(line.amount, invoice.currency)}</strong></div>)}
      {invoice.payments.map((payment) => <div className="payment-item" key={payment.id}><span>Payment · {payment.method} · {formatDateTime(payment.paid_at)}</span><strong>{formatMoney(payment.amount, payment.currency)}</strong></div>)}
      <div className="finance-actions">
        {invoice.status === "draft" && <button className="small-action" disabled={busy} onClick={() => void updateStatus("issue")}>Issue invoice</button>}
        {invoice.status === "draft" && <button className="small-action danger-action" disabled={busy} onClick={() => void updateStatus("void")}>Void invoice</button>}
        {invoice.status === "issued" && isPositiveDecimal(invoice.balance, moneyPattern) && <button className="small-action" onClick={() => setPaying((value) => !value)}>{paying ? "Cancel payment" : "Record payment"}</button>}
        {invoice.status === "issued" && <button className="small-action" onClick={() => window.open(`/api/invoices/${encodeURIComponent(invoice.id)}/pdf`, "_blank", "noopener,noreferrer")}>Download PDF</button>}
      </div>
      {paying && <form className="inline-form payment-form" onSubmit={(event) => void pay(event)}>
        <label>Amount<input required inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} placeholder={invoice.currency} /></label>
        <label>Method<input required maxLength={100} value={method} onChange={(event) => setMethod(event.target.value)} /></label>
        <label>Reference (optional)<input maxLength={200} value={reference} onChange={(event) => setReference(event.target.value)} /></label>
        <button className="button button-primary" disabled={busy}>{busy ? "Saving…" : "Save payment"}</button>
      </form>}
      {message && <p className="form-message" role="status">{message}</p>}
    </article>
  );
}

function SupplierBills({ job, onChanged }: { job: JobDetail; onChanged: () => void }) {
  const [suppliers, setSuppliers] = useState<Party[]>([]);
  const [adding, setAdding] = useState(false);
  const [supplierId, setSupplierId] = useState("");
  const [billNumber, setBillNumber] = useState("");
  const [currency, setCurrency] = useState(job.base_currency);
  const [dueDate, setDueDate] = useState("");
  const [description, setDescription] = useState("");
  const [amount, setAmount] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let mounted = true;
    api.parties("supplier")
      .then((response) => { if (mounted) setSuppliers(response.items); })
      .catch((reason: unknown) => { if (mounted) setMessage(reason instanceof Error ? reason.message : "Could not load suppliers."); });
    return () => { mounted = false; };
  }, []);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!isPositiveDecimal(amount, moneyPattern)) {
      setMessage("Enter a bill amount greater than zero, with up to 4 decimal places.");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api.createSupplierBill(job.id, {
        supplier_id: supplierId, bill_number: billNumber.trim(), currency,
        due_date: dueDate || undefined,
        lines: [{ description: description.trim(), quantity: "1", unit_price: amount }],
      });
      setBillNumber("");
      setDescription("");
      setAmount("");
      setDueDate("");
      setAdding(false);
      setMessage("Supplier bill added.");
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not add this supplier bill.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel job-section">
      <PanelTitle title="Supplier bills" subtitle="Supplier costs and payment balances" action={
        <button className="text-button" onClick={() => setAdding((value) => !value)}>{adding ? "Cancel" : "+ Add bill"}</button>
      } />
      {adding && <form className="inline-form bill-form" onSubmit={(event) => void create(event)}>
        <label>Supplier<select required value={supplierId} onChange={(event) => setSupplierId(event.target.value)}><option value="">Choose supplier</option>{suppliers.map((supplier) => <option key={supplier.id} value={supplier.id}>{supplier.name}</option>)}</select></label>
        <label>Bill number<input required maxLength={100} value={billNumber} onChange={(event) => setBillNumber(event.target.value)} /></label>
        <label>Currency<input required minLength={3} maxLength={3} pattern="[A-Z]{3}" value={currency} onChange={(event) => setCurrency(event.target.value.toUpperCase())} /></label>
        <label>Due date (optional)<input type="date" value={dueDate} onChange={(event) => setDueDate(event.target.value)} /></label>
        <label>Description<input required maxLength={500} value={description} onChange={(event) => setDescription(event.target.value)} /></label>
        <label>Amount<input required inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
        <p className="form-message wide-field">For USD bills, record a USD-to-base exchange rate when you enter a payment.</p>
        <button className="button button-primary wide-field" disabled={busy || !supplierId}>{busy ? "Saving…" : "Save bill"}</button>
      </form>}
      {message && <p className="form-message" role="status">{message}</p>}
      {job.supplier_bills.length ? <div className="finance-list">{job.supplier_bills.map((bill) => <SupplierBillRow key={bill.id} bill={bill} baseCurrency={job.base_currency} onChanged={onChanged} />)}</div> : <EmptyState title="No supplier bills" body="Supplier bills and their balances will appear here." />}
    </section>
  );
}

function SupplierBillRow({ bill, baseCurrency, onChanged }: {
  bill: JobDetail["supplier_bills"][number]; baseCurrency: string; onChanged: () => void;
}) {
  const [paying, setPaying] = useState(false);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("bank_transfer");
  const [reference, setReference] = useState("");
  const [fx, setFx] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function pay(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!isPositiveDecimal(amount, moneyPattern)) {
      setMessage("Enter a payment amount greater than zero, with up to 4 decimal places.");
      return;
    }
    if (bill.currency !== baseCurrency && !isPositiveDecimal(fx, exchangeRatePattern)) {
      setMessage("Enter the exchange rate as a positive decimal number.");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api.recordPayment("bill", bill.id, {
        amount, currency: bill.currency, method: method.trim(),
        reference: reference.trim() || undefined,
        exchange_rate_to_base: fx || undefined,
      });
      setMessage("Payment recorded.");
      setAmount("");
      setReference("");
      setFx("");
      setPaying(false);
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not record payment.");
    } finally {
      setBusy(false);
    }
  }

  return <article className="finance-card">
    <div className="finance-card-heading"><div><strong>{bill.bill_number} · {bill.supplier_name ?? "Supplier"}</strong><span>{formatMoney(bill.amount, bill.currency)} · paid {formatMoney(bill.paid, bill.currency)} · balance {formatMoney(bill.balance, bill.currency)}</span></div><StatusBadge status={bill.status} /></div>
    <div className="finance-card-sub"><span>Due {bill.due_date ? formatDate(bill.due_date) : "not set"}</span><span>{bill.lines.length} line(s)</span></div>
    {bill.lines.map((line) => <div className="line-item" key={line.id}><span>{line.description} · {line.quantity} × {formatMoney(line.unit_price, bill.currency)}</span><strong>{formatMoney(line.amount, bill.currency)}</strong></div>)}
    {bill.payments.map((payment) => <div className="payment-item" key={payment.id}><span>Payment · {payment.method} · {formatDateTime(payment.paid_at)}</span><strong>{formatMoney(payment.amount, payment.currency)}</strong></div>)}
    {isPositiveDecimal(bill.balance, moneyPattern) && bill.status !== "void" && <button className="small-action" onClick={() => setPaying((value) => !value)}>{paying ? "Cancel payment" : "Record payment"}</button>}
    {paying && <form className="inline-form payment-form" onSubmit={(event) => void pay(event)}>
      <label>Amount<input required inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
      <label>Method<input required maxLength={100} value={method} onChange={(event) => setMethod(event.target.value)} /></label>
      {bill.currency !== baseCurrency && <label>Exchange rate to base<input required inputMode="decimal" value={fx} onChange={(event) => setFx(event.target.value)} /></label>}
      <label>Reference (optional)<input maxLength={200} value={reference} onChange={(event) => setReference(event.target.value)} /></label>
      <button className="button button-primary" disabled={busy}>{busy ? "Saving…" : "Save payment"}</button>
    </form>}
    {message && <p className="form-message" role="status">{message}</p>}
  </article>;
}

function Reminders({ job, onChanged }: { job: JobDetail; onChanged: () => void }) {
  const [message, setMessage] = useState("");
  const [busyId, setBusyId] = useState("");
  async function update(id: string, action: "done" | "dismiss" | "snooze") {
    setBusyId(id);
    setMessage("");
    try {
      await api.reminder(id, action, new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString());
      setMessage(action === "done" ? "Reminder marked done." : action === "snooze" ? "Reminder snoozed for one day." : "Reminder dismissed.");
      onChanged();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not update this reminder.");
    } finally {
      setBusyId("");
    }
  }
  const reminders = job.open_reminders;
  return <section className="panel job-section">
    <PanelTitle title="Reminders" subtitle="Open items and snoozed follow-ups" />
    {message && <p className="form-message" role="status">{message}</p>}
    {reminders.length ? <ul className="job-reminders">{reminders.map((reminder) => <li key={reminder.id}>
      <div><span className={`severity-tag severity-${reminder.severity}`}>{reminder.severity}</span><strong>{reminder.message}</strong><span>{reminder.status === "snoozed" && reminder.snoozed_until ? `Snoozed until ${formatDateTime(reminder.snoozed_until)}` : `Due ${formatDateTime(reminder.due_at)}`}</span></div>
      <div className="finance-actions">
        <button className="small-action" disabled={busyId === reminder.id} onClick={() => void update(reminder.id, "done")}>Done</button>
        <button className="small-action" disabled={busyId === reminder.id} onClick={() => void update(reminder.id, "snooze")}>Snooze 1 day</button>
        <button className="small-action danger-action" disabled={busyId === reminder.id} onClick={() => void update(reminder.id, "dismiss")}>Dismiss</button>
      </div>
    </li>)}</ul> : <EmptyState title="No open reminders" body="This shipment has no pending follow-ups." />}
  </section>;
}

function History({ job }: { job: JobDetail }) {
  const history = [...job.history].sort((left, right) => right.occurred_at.localeCompare(left.occurred_at));
  return <section className="panel job-section">
    <PanelTitle title="History" subtitle="Read-only audit and event timeline" />
    {history.length ? <ol className="history-list">{history.map((entry, index) => <li key={`${entry.record_id}-${entry.source}-${index}`}>
      <time>{formatDateTime(entry.occurred_at)}</time>
      <strong>{entry.action.replaceAll("_", " ")}</strong>
      <span>{entry.source}{entry.detail ? ` · ${entry.detail}` : ""}</span>
    </li>)}</ol> : <EmptyState title="No history recorded" body="Job changes and events will appear here." />}
  </section>;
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

function parseInteger(value: string): number {
  const result = Number(value);
  if (!Number.isSafeInteger(result)) throw new Error("File size must be a safe whole number of bytes.");
  return result;
}

function isPositiveDecimal(value: string, pattern: RegExp): boolean {
  return pattern.test(value) && /[1-9]/.test(value);
}
