import { useEffect, useState, type FormEvent } from "react";
import { api, type InvoiceCompanySettings, type Lookups, type Party } from "./api";

type PartyForm = { name: string; email: string; phone: string; notes: string };
const emptyPartyForm: PartyForm = { name: "", email: "", phone: "", notes: "" };
const emptyInvoiceCompanySettings: InvoiceCompanySettings = {
  invoice_company_name: "",
  invoice_address: "",
  invoice_phone: "",
  invoice_bank_details: "",
  invoice_footer: "",
};
const ratePattern = /^\d+(?:\.\d{1,8})?$/;

export function ClientsPage() {
  const [clients, setClients] = useState<Party[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [formError, setFormError] = useState("");
  const [success, setSuccess] = useState("");
  const [editing, setEditing] = useState<Party | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [form, setForm] = useState<PartyForm>(emptyPartyForm);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError("");
    api.parties("client")
      .then(({ items }) => { if (mounted) setClients(items); })
      .catch((reason: unknown) => {
        if (mounted) setError(reason instanceof Error ? reason.message : "Could not load clients.");
      })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [refresh]);

  function startAdd() {
    setEditing(null);
    setFormOpen(true);
    setForm(emptyPartyForm);
    setFormError("");
    setSuccess("");
  }

  function startEdit(client: Party) {
    setEditing(client);
    setFormOpen(true);
    setForm({
      name: client.name,
      email: client.email ?? "",
      phone: client.phone ?? "",
      notes: client.notes ?? "",
    });
    setFormError("");
    setSuccess("");
  }

  async function saveClient(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setFormError("");
    setSuccess("");
    const details = {
      name: form.name.trim(),
      email: form.email.trim() || null,
      phone: form.phone.trim() || null,
      notes: form.notes.trim() || null,
    };
    try {
      if (editing) {
        await api.updateParty(editing.id, details);
        setSuccess(`${details.name} was updated.`);
      } else {
        await api.createParty({
          ...details,
          types: ["client"],
          email: details.email ?? undefined,
          phone: details.phone ?? undefined,
          notes: details.notes ?? undefined,
        });
        setSuccess(`${details.name} was added.`);
      }
      setEditing(null);
      setFormOpen(false);
      setForm(emptyPartyForm);
      setRefresh((value) => value + 1);
    } catch (reason) {
      setFormError(reason instanceof Error ? reason.message : "Could not save this client.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="page-title-row">
        <div><p className="eyebrow">WORKSPACE</p><h1>Clients</h1><p className="intro-copy">Manage the companies you ship for.</p></div>
        <button className="button button-primary" onClick={startAdd}>＋ Add client</button>
      </div>
      {success && <p className="success-banner" role="status">{success}</p>}
      {error && <section className="panel"><p className="form-error" role="alert">{error}</p><button className="button button-secondary" onClick={() => setRefresh((value) => value + 1)}>Retry</button></section>}
      {!error && loading && <div className="panel loading-state">Loading clients…</div>}
      {!error && !loading && clients.length === 0 && !editing && (
        <section className="panel empty-state"><strong>No clients yet</strong><span>Add a client to use when creating a job.</span></section>
      )}
      {(!error && clients.length > 0) && (
        <section className="panel admin-list">
          <div className="panel-heading"><div><h2>Client directory</h2><p>{clients.length} client{clients.length === 1 ? "" : "s"}</p></div></div>
          {clients.map((client) => (
            <article className="admin-list-row" key={client.id}>
              <div><strong>{client.name}</strong><span>{client.email || "No email"}{client.phone ? ` · ${client.phone}` : ""}</span></div>
              <button className="small-action" onClick={() => startEdit(client)}>Edit</button>
            </article>
          ))}
        </section>
      )}
      {formOpen && (
        <section className="panel admin-form-panel">
          <div className="panel-heading"><div><h2>{editing ? "Edit client" : "Add a client"}</h2><p>Client contact details are optional.</p></div></div>
          <form className="admin-form" onSubmit={(event) => void saveClient(event)}>
            <label>Name<input required maxLength={300} value={form.name} onChange={(event) => setForm((value) => ({ ...value, name: event.target.value }))} /></label>
            <label>Email<input type="email" maxLength={320} value={form.email} onChange={(event) => setForm((value) => ({ ...value, email: event.target.value }))} /></label>
            <label>Phone<input maxLength={100} value={form.phone} onChange={(event) => setForm((value) => ({ ...value, phone: event.target.value }))} /></label>
            <label className="wide-field">Notes<textarea maxLength={5000} rows={3} value={form.notes} onChange={(event) => setForm((value) => ({ ...value, notes: event.target.value }))} /></label>
            {formError && <p className="form-error wide-field" role="alert">{formError}</p>}
            <div className="admin-form-actions wide-field">
              <button className="button button-secondary" type="button" onClick={() => { setFormOpen(false); setEditing(null); }}>Cancel</button>
              <button className="button button-primary" disabled={busy}>{busy ? "Saving…" : editing ? "Save changes" : "Add client"}</button>
            </div>
          </form>
        </section>
      )}
    </>
  );
}

export function SettingsPage({ role }: { role: "owner" | "staff" }) {
  const [lookups, setLookups] = useState<Lookups | null>(null);
  const [invoiceCompany, setInvoiceCompany] = useState<InvoiceCompanySettings>(emptyInvoiceCompanySettings);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [quote, setQuote] = useState("");
  const [rate, setRate] = useState("");
  const [invoiceError, setInvoiceError] = useState("");
  const [invoiceSuccess, setInvoiceSuccess] = useState("");
  const [rateError, setRateError] = useState("");
  const [rateSuccess, setRateSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError("");
    Promise.all([api.lookups(), api.invoiceCompanySettings()])
      .then(([data, company]) => {
        if (mounted) {
          setLookups(data);
          setInvoiceCompany(company);
        }
      })
      .catch((reason: unknown) => {
        if (mounted) setError(reason instanceof Error ? reason.message : "Could not load workspace settings.");
      })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [refresh]);

  async function addRate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!lookups) return;
    const normalizedQuote = quote.trim().toUpperCase();
    const digits = rate.replace(".", "");
    if (!/^[A-Z]{3}$/.test(normalizedQuote) || normalizedQuote === lookups.base_currency) {
      setRateError("Enter a different three-letter quote currency.");
      return;
    }
    if (!ratePattern.test(rate) || !/[1-9]/.test(digits)) {
      setRateError("Enter a rate greater than zero with up to 8 decimal places.");
      return;
    }
    setBusy(true);
    setRateError("");
    setRateSuccess("");
    try {
      await api.createExchangeRate(lookups.base_currency, normalizedQuote, rate);
      setRateSuccess(`Rate ${lookups.base_currency}/${normalizedQuote} was added.`);
      setQuote("");
      setRate("");
      setRefresh((value) => value + 1);
    } catch (reason) {
      setRateError(reason instanceof Error ? reason.message : "Could not add this exchange rate.");
    } finally {
      setBusy(false);
    }
  }

  async function saveInvoiceCompany(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setInvoiceError("");
    setInvoiceSuccess("");
    try {
      const saved = await api.saveInvoiceCompanySettings(invoiceCompany);
      setInvoiceCompany(saved);
      setInvoiceSuccess("Invoice details saved.");
    } catch (reason) {
      setInvoiceError(reason instanceof Error ? reason.message : "Could not save invoice details.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="page-title-row">
        <div><p className="eyebrow">WORKSPACE</p><h1>Settings</h1><p className="intro-copy">Review your organization defaults and exchange rates.</p></div>
      </div>
      {error && <section className="panel"><p className="form-error" role="alert">{error}</p><button className="button button-secondary" onClick={() => setRefresh((value) => value + 1)}>Retry</button></section>}
      {!error && loading && <div className="panel loading-state">Loading settings…</div>}
      {!error && !loading && lookups && <>
        <section className="panel settings-summary">
          <div><span>Job number prefix</span><strong>{lookups.job_number_prefix || "—"}</strong><small>Automatically assigned to new shipments</small></div>
          <div><span>Base currency</span><strong>{lookups.base_currency}</strong><small>Used for consolidated profit and balances</small></div>
        </section>
        <section className="panel admin-form-panel">
          <div className="panel-heading"><div><h2>Invoice details</h2><p>These details appear on downloadable invoice PDFs.</p></div></div>
          {invoiceSuccess && <p className="success-banner" role="status">{invoiceSuccess}</p>}
          <form className="admin-form" onSubmit={(event) => void saveInvoiceCompany(event)}>
            <label>Company name<input maxLength={500} value={invoiceCompany.invoice_company_name} onChange={(event) => setInvoiceCompany((value) => ({ ...value, invoice_company_name: event.target.value }))} /></label>
            <label>Phone<input maxLength={500} value={invoiceCompany.invoice_phone} onChange={(event) => setInvoiceCompany((value) => ({ ...value, invoice_phone: event.target.value }))} /></label>
            <label className="wide-field">Address<textarea maxLength={500} rows={2} value={invoiceCompany.invoice_address} onChange={(event) => setInvoiceCompany((value) => ({ ...value, invoice_address: event.target.value }))} /></label>
            <label className="wide-field">Bank details<textarea maxLength={500} rows={3} value={invoiceCompany.invoice_bank_details} onChange={(event) => setInvoiceCompany((value) => ({ ...value, invoice_bank_details: event.target.value }))} /></label>
            <label className="wide-field">Invoice footer<textarea maxLength={500} rows={2} value={invoiceCompany.invoice_footer} onChange={(event) => setInvoiceCompany((value) => ({ ...value, invoice_footer: event.target.value }))} /></label>
            {invoiceError && <p className="form-error wide-field" role="alert">{invoiceError}</p>}
            <div className="admin-form-actions wide-field"><button className="button button-primary" disabled={busy}>{busy ? "Saving…" : "Save invoice details"}</button></div>
          </form>
        </section>
        <section className="panel exchange-rates-panel">
          <div className="panel-heading"><div><h2>Exchange rates</h2><p>Latest known rate per quote currency, relative to {lookups.base_currency}.</p></div></div>
          {lookups.exchange_rates.length === 0
            ? <div className="empty-state"><strong>No exchange rates yet</strong><span>Manual rates can be added by an owner.</span></div>
            : lookups.exchange_rates.map((item) => (
              <article className="admin-list-row rate-list-row" key={item.currency}>
                <div><strong>{lookups.base_currency} / {item.currency}</strong><span>{item.rate} · {item.source} · {new Date(item.fetched_at).toLocaleString()}</span></div>
              </article>
            ))}
        </section>
        {role === "owner" && <section className="panel admin-form-panel">
          <div className="panel-heading"><div><h2>Add manual rate</h2><p>Rates are stored as entered and used for later charge/payment conversion.</p></div></div>
          {rateSuccess && <p className="success-banner" role="status">{rateSuccess}</p>}
          <form className="admin-form rate-form" onSubmit={(event) => void addRate(event)}>
            <label>Base currency<input readOnly value={lookups.base_currency} /></label>
            <label>Quote currency<input required maxLength={3} value={quote} onChange={(event) => setQuote(event.target.value.toUpperCase())} placeholder="USD" /></label>
            <label>Rate<input required inputMode="decimal" value={rate} onChange={(event) => setRate(event.target.value)} placeholder="280.00000000" /></label>
            {rateError && <p className="form-error wide-field" role="alert">{rateError}</p>}
            <div className="admin-form-actions wide-field"><button className="button button-primary" disabled={busy}>{busy ? "Adding…" : "Add rate"}</button></div>
          </form>
        </section>}
      </>}
    </>
  );
}
