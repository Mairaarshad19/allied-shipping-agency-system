import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useParams } from "react-router-dom";
import { api, type JobDetail, type JobOperations, type Lookups, type Party } from "./api";
import "./JobWorkspacePage.css";

type JobStatus = "in_transit" | "at_port" | "loaded";
type ClientForm = { name: string; phone: string; email: string };

const emptyOperations: JobOperations = {
  bl_status: null,
  gp_shared: false,
  bank_certificate_status: null,
};

function displayStatus(status: string) {
  if (status === "in_transit") return "In transit";
  if (status === "at_port") return "At port";
  if (status === "closed") return "Loaded";
  return status.replace(/_/g, " ");
}

function parseBlStatus(value: string): JobOperations["bl_status"] {
  if (value === "draft" || value === "checking_copy" || value === "bl_confirmed") return value;
  return null;
}

function parseBankCertificateStatus(value: string): JobOperations["bank_certificate_status"] {
  if (value === "received" || value === "delivered") return value;
  return null;
}

function parseJobStatus(value: string): JobStatus | null {
  if (value === "in_transit" || value === "at_port" || value === "loaded") return value;
  return null;
}

function selectedStatus(status: string): JobStatus | "" {
  if (status === "in_transit" || status === "at_port") return status;
  if (status === "closed") return "loaded";
  return "";
}

function OperationsFields({
  operations,
  saving,
  feedback,
  error,
  onSave,
}: {
  operations: JobOperations;
  saving: boolean;
  feedback: string;
  error: string;
  onSave: (patch: Partial<JobOperations>, label: string) => void;
}) {
  return (
    <>
      <div className="workspace-operations-grid">
        <label className="workspace-field">
          <span>BL status</span>
          <select
            value={operations.bl_status ?? ""}
            disabled={saving}
            onChange={(event) => onSave({ bl_status: parseBlStatus(event.target.value) }, "BL status")}
          >
            <option value="">Not set</option>
            <option value="draft">Draft</option>
            <option value="checking_copy">Checking copy</option>
            <option value="bl_confirmed">BL confirmed</option>
          </select>
        </label>
        <div className="workspace-field">
          <span>GP shared</span>
          <label className="workspace-toggle">
            <input
              type="checkbox"
              checked={operations.gp_shared}
              disabled={saving}
              onChange={(event) => onSave({ gp_shared: event.target.checked }, "GP shared")}
            />
            <span className="workspace-toggle-track" aria-hidden="true" />
            <span>{operations.gp_shared ? "Yes" : "No"}</span>
          </label>
        </div>
        <label className="workspace-field">
          <span>Bank certificate</span>
          <select
            value={operations.bank_certificate_status ?? ""}
            disabled={saving}
            onChange={(event) => onSave(
              { bank_certificate_status: parseBankCertificateStatus(event.target.value) },
              "Bank certificate",
            )}
          >
            <option value="">Not set</option>
            <option value="received">Received</option>
            <option value="delivered">Delivered</option>
          </select>
        </label>
      </div>
      {feedback && <p className="workspace-feedback" role="status">{feedback}</p>}
      {error && <p className="workspace-error" role="alert">{error}</p>}
    </>
  );
}

function DocumentsSection({
  job,
  lookups,
  lookupsError,
  readOnly,
  onChanged,
}: {
  job: JobDetail;
  lookups: Lookups | null;
  lookupsError: string;
  readOnly: boolean;
  onChanged: () => void;
}) {
  const [adding, setAdding] = useState(false);
  const [documentCode, setDocumentCode] = useState("");
  const [title, setTitle] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (documentCode || !lookups?.document_types.length) return;
    setDocumentCode(lookups.document_types[0].code);
  }, [documentCode, lookups]);

  async function addDocument(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!documentCode || !title.trim()) return;
    setSaving(true);
    setMessage("");
    setError("");
    try {
      await api.createDocument(job.id, { document_code: documentCode, title: title.trim() });
      setTitle("");
      setAdding(false);
      setMessage("Document added.");
      onChanged();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not add this document.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="workspace-documents" aria-label="Documents">
      <div className="workspace-documents-heading">
        <div><h3>Documents</h3><p>Job documents and current file status.</p></div>
        {!readOnly && (
          <button
            type="button"
            className="button button-secondary"
            disabled={!lookups?.document_types.length}
            onClick={() => { setAdding((current) => !current); setError(""); }}
          >
            {adding ? "Cancel" : "Add document"}
          </button>
        )}
      </div>
      {!readOnly && lookupsError && <p className="workspace-error" role="alert">{lookupsError}</p>}
      {!readOnly && !lookups && !lookupsError && <p className="workspace-muted">Loading document types…</p>}
      {!readOnly && lookups && lookups.document_types.length === 0 && (
        <p className="workspace-muted">No document types are available.</p>
      )}
      {adding && lookups && (
        <form className="workspace-document-form" onSubmit={(event) => void addDocument(event)}>
          <label className="workspace-field">
            <span>Document type</span>
            <select required value={documentCode} onChange={(event) => setDocumentCode(event.target.value)}>
              {lookups.document_types.map((type) => <option key={type.code} value={type.code}>{type.name}</option>)}
            </select>
          </label>
          <label className="workspace-field">
            <span>Title</span>
            <input required maxLength={300} value={title} onChange={(event) => setTitle(event.target.value)} />
          </label>
          <button className="button button-primary" disabled={saving || !documentCode}>
            {saving ? "Adding…" : "Save document"}
          </button>
        </form>
      )}
      {message && <p className="workspace-feedback" role="status">{message}</p>}
      {error && <p className="workspace-error" role="alert">{error}</p>}
      {job.documents.length ? (
        <ul className="workspace-document-list">
          {job.documents.map((document) => (
            <WorkspaceDocumentRow
              key={document.id}
              jobId={job.id}
              document={document}
              readOnly={readOnly}
              onChanged={onChanged}
            />
          ))}
        </ul>
      ) : <p className="workspace-muted">No documents added.</p>}
    </section>
  );
}

function WorkspaceDocumentRow({
  jobId,
  document,
  readOnly,
  onChanged,
}: {
  jobId: string;
  document: JobDetail["documents"][number];
  readOnly: boolean;
  onChanged: () => void;
}) {
  const [uploading, setUploading] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [status, setStatus] = useState<"draft" | "sent_for_review" | "approved" | "final">("draft");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const currentVersion = [...document.versions].sort((a, b) => b.version_no - a.version_no)[0];

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setError("Choose a PDF, JPEG, or PNG file.");
      return;
    }
    if (file.size > 20 * 1024 * 1024) {
      setError("File must be 20 MB or smaller.");
      return;
    }
    const extension = file.name.split(".").pop()?.toLowerCase();
    if (!extension || !["pdf", "jpg", "jpeg", "png"].includes(extension)) {
      setError("Choose a PDF, JPEG, or PNG file.");
      return;
    }

    setSaving(true);
    setError("");
    try {
      await api.uploadDocument(jobId, document.id, file, status, notes.trim() || undefined);
      setUploading(false);
      setFile(null);
      setNotes("");
      onChanged();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not upload this file.");
    } finally {
      setSaving(false);
    }
  }

  async function download() {
    if (!currentVersion) return;
    setError("");
    try {
      const blob = await api.downloadDocument(jobId, document.id);
      const url = URL.createObjectURL(blob);
      const link = globalThis.document.createElement("a");
      link.href = url;
      link.download = currentVersion.filename;
      link.click();
      URL.revokeObjectURL(url);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not download this file.");
    }
  }

  return (
    <li className="workspace-document-row">
      <div className="workspace-document-details">
        <strong>{document.title || document.document_name}</strong>
        <span>Type: {document.document_name}</span>
        <span>Status: {currentVersion?.status.replace(/_/g, " ") ?? "No file uploaded"}</span>
      </div>
      {!readOnly && (
        <div className="workspace-document-actions">
          {currentVersion && (
            <button type="button" className="button button-secondary" onClick={() => void download()}>
              Download
            </button>
          )}
          <button
            type="button"
            className="button button-secondary"
            onClick={() => { setUploading((current) => !current); setError(""); }}
          >
            {uploading ? "Cancel upload" : "Upload file"}
          </button>
        </div>
      )}
      {error && <p className="workspace-error" role="alert">{error}</p>}
      {uploading && !readOnly && (
        <form className="workspace-document-form" onSubmit={(event) => void upload(event)}>
          <label className="workspace-field">
            <span>File (PDF, JPEG or PNG; maximum 20 MB)</span>
            <input
              required
              type="file"
              accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            />
          </label>
          <label className="workspace-field">
            <span>Version status</span>
            <select value={status} onChange={(event) => setStatus(event.target.value as typeof status)}>
              <option value="draft">Draft</option>
              <option value="sent_for_review">Sent for review</option>
              <option value="approved">Approved</option>
              <option value="final">Final</option>
            </select>
          </label>
          <label className="workspace-field">
            <span>Notes (optional)</span>
            <input maxLength={2000} value={notes} onChange={(event) => setNotes(event.target.value)} />
          </label>
          <button className="button button-primary" disabled={saving || !file}>
            {saving ? "Uploading…" : "Upload file"}
          </button>
        </form>
      )}
    </li>
  );
}

export default function JobWorkspacePage() {
  const { jobId = "" } = useParams();
  const [job, setJob] = useState<JobDetail | null>(null);
  const [operations, setOperations] = useState<JobOperations>(emptyOperations);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [activePanel, setActivePanel] = useState<"management" | "operations">("management");
  const [statusSaving, setStatusSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");
  const [statusError, setStatusError] = useState("");
  const [operationsSaving, setOperationsSaving] = useState(false);
  const [operationsMessage, setOperationsMessage] = useState("");
  const [operationsError, setOperationsError] = useState("");
  const [vesselName, setVesselName] = useState("");
  const [vesselSaving, setVesselSaving] = useState(false);
  const [vesselMessage, setVesselMessage] = useState("");
  const [vesselError, setVesselError] = useState("");
  const [containerNumber, setContainerNumber] = useState("");
  const [containerSaving, setContainerSaving] = useState(false);
  const [containerMessage, setContainerMessage] = useState("");
  const [containerError, setContainerError] = useState("");
  const [clients, setClients] = useState<Party[]>([]);
  const [clientsLoading, setClientsLoading] = useState(true);
  const [clientsError, setClientsError] = useState("");
  const [lookups, setLookups] = useState<Lookups | null>(null);
  const [lookupsError, setLookupsError] = useState("");
  const [clientSearch, setClientSearch] = useState("");
  const [clientFormOpen, setClientFormOpen] = useState(false);
  const [editingClient, setEditingClient] = useState<Party | null>(null);
  const [clientForm, setClientForm] = useState<ClientForm>({ name: "", phone: "", email: "" });
  const [clientSaving, setClientSaving] = useState(false);
  const [clientError, setClientError] = useState("");
  const [clientMessage, setClientMessage] = useState("");

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setLoadError("");
    api.job(jobId)
      .then((result) => {
        if (!mounted) return;
        setJob(result);
        setOperations(result.operations ?? emptyOperations);
        setVesselName(result.vessel_name ?? "");
      })
      .catch((reason: unknown) => {
        if (mounted) setLoadError(reason instanceof Error ? reason.message : "Could not load this job.");
      })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [jobId, refresh]);

  useEffect(() => {
    let mounted = true;
    api.parties("client")
      .then(({ items }) => { if (mounted) setClients(items); })
      .catch((reason: unknown) => {
        if (mounted) setClientsError(reason instanceof Error ? reason.message : "Could not load clients.");
      })
      .finally(() => { if (mounted) setClientsLoading(false); });
    return () => { mounted = false; };
  }, []);

  useEffect(() => {
    let mounted = true;
    api.lookups()
      .then((result) => { if (mounted) setLookups(result); })
      .catch((reason: unknown) => {
        if (mounted) setLookupsError(reason instanceof Error ? reason.message : "Could not load document types.");
      });
    return () => { mounted = false; };
  }, []);

  const filteredClients = useMemo(() => {
    const query = clientSearch.trim().toLocaleLowerCase();
    if (!query) return clients;
    return clients.filter((client) =>
      `${client.name} ${client.phone ?? ""} ${client.email ?? ""}`.toLocaleLowerCase().includes(query),
    );
  }, [clients, clientSearch]);

  async function changeStatus(status: JobStatus) {
    if (!job) return;
    setStatusSaving(true);
    setStatusMessage("");
    setStatusError("");
    try {
      await api.updateJobStatus(job.id, status);
      setJob((current) => current ? {
        ...current,
        operational_status: status === "loaded" ? "closed" : status,
        status_label: status === "loaded" ? "Loaded" : status === "at_port" ? "At port" : "In transit",
      } : current);
      setStatusMessage("Status saved.");
    } catch (reason) {
      setStatusError(reason instanceof Error ? reason.message : "Could not update the status.");
    } finally {
      setStatusSaving(false);
    }
  }

  async function saveOperation(patch: Partial<JobOperations>, label: string) {
    if (!job) return;
    const previous = operations;
    setOperations((current) => ({ ...current, ...patch }));
    setOperationsSaving(true);
    setOperationsMessage("");
    setOperationsError("");
    try {
      const saved = await api.updateJobOperations(job.id, patch);
      setOperations(saved);
      setOperationsMessage(`${label} saved.`);
    } catch (reason) {
      setOperations(previous);
      setOperationsError(reason instanceof Error ? reason.message : `Could not save ${label.toLowerCase()}.`);
    } finally {
      setOperationsSaving(false);
    }
  }

  async function saveVessel(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!job) return;
    setVesselSaving(true);
    setVesselMessage("");
    setVesselError("");
    try {
      const saved = await api.updateJobVessel(job.id, vesselName.trim());
      setVesselName(saved.vessel_name ?? "");
      setJob((current) => current ? { ...current, vessel_name: saved.vessel_name ?? "" } : current);
      setVesselMessage("Vessel saved.");
    } catch (reason) {
      setVesselError(reason instanceof Error ? reason.message : "Could not save the vessel.");
    } finally {
      setVesselSaving(false);
    }
  }

  async function addContainer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!job || !containerNumber.trim()) return;
    setContainerSaving(true);
    setContainerMessage("");
    setContainerError("");
    try {
      await api.createContainer(job.id, {
        size_type: job.container_size ?? "20",
        container_number: containerNumber.trim().toUpperCase(),
      });
      setContainerNumber("");
      setContainerMessage("Container number added.");
      setRefresh((value) => value + 1);
    } catch (reason) {
      setContainerError(reason instanceof Error ? reason.message : "Could not add the container number.");
    } finally {
      setContainerSaving(false);
    }
  }

  async function clearContainerNumber(containerId: string) {
    setContainerMessage("");
    setContainerError("");
    try {
      await api.updateContainer(containerId, { container_number: null });
      setJob((current) => current ? {
        ...current,
        containers: current.containers.map((container) =>
          container.id === containerId ? { ...container, container_number: null } : container,
        ),
      } : current);
      setContainerMessage("Container number removed.");
    } catch (reason) {
      setContainerError(reason instanceof Error ? reason.message : "Could not remove the container number.");
    }
  }

  function startClientAdd() {
    setEditingClient(null);
    setClientForm({ name: "", phone: "", email: "" });
    setClientError("");
    setClientMessage("");
    setClientFormOpen(true);
  }

  function startClientEdit(client: Party) {
    setEditingClient(client);
    setClientForm({ name: client.name, phone: client.phone ?? "", email: client.email ?? "" });
    setClientError("");
    setClientMessage("");
    setClientFormOpen(true);
  }

  async function saveClient(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setClientSaving(true);
    setClientError("");
    setClientMessage("");
    const details = {
      name: clientForm.name.trim(),
      phone: clientForm.phone.trim() || null,
      email: clientForm.email.trim() || null,
    };
    try {
      if (editingClient) {
        const saved = await api.updateParty(editingClient.id, details);
        setClients((current) => current.map((client) => client.id === saved.id ? saved : client));
        setClientMessage(`${saved.name} updated.`);
      } else {
        const saved = await api.createParty({
          name: details.name,
          phone: details.phone ?? undefined,
          email: details.email ?? undefined,
          types: ["client"],
        });
        setClients((current) => [...current, saved]);
        setClientMessage(`${saved.name} added.`);
      }
      setClientFormOpen(false);
      setEditingClient(null);
    } catch (reason) {
      setClientError(reason instanceof Error ? reason.message : "Could not save this client.");
    } finally {
      setClientSaving(false);
    }
  }

  if (loading) return <div className="workspace-job-loading">Loading job…</div>;
  if (loadError || !job) {
    return (
      <section className="workspace-job-error">
        <p role="alert">{loadError || "Job not found."}</p>
        <button className="button button-secondary" onClick={() => setRefresh((value) => value + 1)}>Retry</button>
      </section>
    );
  }

  const sizeSummary = job.container_count && job.container_size
    ? `${job.container_count} x ${job.container_size}`
    : "Not set";
  const assignedContainers = job.containers.filter((container) => container.container_number);
  const statusValue = selectedStatus(job.operational_status);

  return (
    <div className="workspace-job-page">
      <header className="workspace-job-header">
        <div className="workspace-job-title">
          <p className="eyebrow">JOB WORKSPACE</p>
          <h1>{job.job_number}</h1>
        </div>
        <label className="workspace-status-control">
          <span>Status</span>
          <select
            value={statusValue}
            disabled={statusSaving}
            aria-label="Job status"
            onChange={(event) => {
              const status = parseJobStatus(event.target.value);
              if (status) void changeStatus(status);
            }}
          >
            {!statusValue && <option value="" disabled>{displayStatus(job.operational_status)}</option>}
            <option value="in_transit">In transit</option>
            <option value="at_port">At port</option>
            <option value="loaded">Loaded</option>
          </select>
        </label>
      </header>

      <section className="workspace-job-summary" aria-label="Job summary">
        <div><span>Client</span><strong>{job.client_name || "—"}</strong></div>
        <div><span>Shipper</span><strong>{job.shipper_name || "—"}</strong></div>
        <div><span>Destination</span><strong>{job.destination || "—"}</strong></div>
        <div><span>Size</span><strong>{sizeSummary}</strong></div>
        <div><span>Shipping line</span><strong>{job.shipping_line_name || "—"}</strong></div>
      </section>
      {statusMessage && <p className="workspace-feedback" role="status">{statusMessage}</p>}
      {statusError && <p className="workspace-error" role="alert">{statusError}</p>}

      <div className="workspace-panel-switcher" role="tablist" aria-label="Job panels">
        <button
          type="button"
          role="tab"
          aria-selected={activePanel === "management"}
          className={activePanel === "management" ? "active" : ""}
          onClick={() => setActivePanel("management")}
        >Management</button>
        <button
          type="button"
          role="tab"
          aria-selected={activePanel === "operations"}
          className={activePanel === "operations" ? "active" : ""}
          onClick={() => setActivePanel("operations")}
        >Operations</button>
      </div>

      {activePanel === "operations" ? (
        <section className="workspace-panel" role="tabpanel" aria-label="Operations">
          <div className="workspace-panel-heading">
            <div><h2>Operations</h2><p>Update document and certificate progress.</p></div>
          </div>
          <OperationsFields
            operations={operations}
            saving={operationsSaving}
            feedback={operationsMessage}
            error={operationsError}
            onSave={(patch, label) => void saveOperation(patch, label)}
          />
          <DocumentsSection
            job={job}
            lookups={lookups}
            lookupsError={lookupsError}
            readOnly={false}
            onChanged={() => setRefresh((value) => value + 1)}
          />
        </section>
      ) : (
        <div className="workspace-management" role="tabpanel" aria-label="Management">
          <section className="workspace-panel">
            <div className="workspace-panel-heading">
              <div><h2>Operations</h2><p>These details can also be updated here.</p></div>
            </div>
            <OperationsFields
              operations={operations}
              saving={operationsSaving}
              feedback={operationsMessage}
              error={operationsError}
              onSave={(patch, label) => void saveOperation(patch, label)}
            />
            <DocumentsSection
              job={job}
              lookups={lookups}
              lookupsError={lookupsError}
              readOnly
              onChanged={() => setRefresh((value) => value + 1)}
            />
          </section>

          <section className="workspace-panel">
            <div className="workspace-panel-heading">
              <div><h2>Vessel</h2><p>Keep the latest vessel name up to date.</p></div>
            </div>
            <form className="workspace-inline-form" onSubmit={(event) => void saveVessel(event)}>
              <label className="workspace-field workspace-vessel-field">
                <span>Vessel name</span>
                <input value={vesselName} maxLength={300} onChange={(event) => setVesselName(event.target.value)} />
              </label>
              <button className="button button-primary" disabled={vesselSaving}>
                {vesselSaving ? "Saving…" : "Save vessel"}
              </button>
            </form>
            {vesselMessage && <p className="workspace-feedback" role="status">{vesselMessage}</p>}
            {vesselError && <p className="workspace-error" role="alert">{vesselError}</p>}
          </section>

          <section className="workspace-panel">
            <div className="workspace-panel-heading">
              <div><h2>Container numbers</h2><p>Optional container numbers for this job.</p></div>
            </div>
            <form className="workspace-inline-form" onSubmit={(event) => void addContainer(event)}>
              <label className="workspace-field workspace-container-field">
                <span>Add a container number</span>
                <input
                  value={containerNumber}
                  maxLength={30}
                  onChange={(event) => setContainerNumber(event.target.value.toUpperCase())}
                  placeholder="e.g. ABCD1234567"
                />
              </label>
              <button className="button button-primary" disabled={containerSaving || !containerNumber.trim()}>
                {containerSaving ? "Adding…" : "Add number"}
              </button>
            </form>
            {containerMessage && <p className="workspace-feedback" role="status">{containerMessage}</p>}
            {containerError && <p className="workspace-error" role="alert">{containerError}</p>}
            {assignedContainers.length > 0 ? (
              <ul className="workspace-container-list">
                {assignedContainers.map((container) => (
                  <li key={container.id}>
                    <span>{container.container_number}</span>
                    <button className="workspace-remove-button" type="button" onClick={() => void clearContainerNumber(container.id)}>
                      Remove number
                    </button>
                  </li>
                ))}
              </ul>
            ) : <p className="workspace-muted">No container numbers added.</p>}
          </section>

          <section className="workspace-panel">
            <div className="workspace-panel-heading workspace-directory-heading">
              <div><h2>Client directory</h2><p>Search and manage client contact details.</p></div>
              <button type="button" className="button button-primary" onClick={startClientAdd}>Add client</button>
            </div>
            {clientMessage && <p className="workspace-feedback" role="status">{clientMessage}</p>}
            {clientsError && <p className="workspace-error" role="alert">{clientsError}</p>}
            <label className="workspace-field workspace-client-search">
              <span>Search clients</span>
              <input value={clientSearch} onChange={(event) => setClientSearch(event.target.value)} placeholder="Name, phone, or email" />
            </label>
            {clientsLoading ? <p className="workspace-muted">Loading clients…</p> : filteredClients.length > 0 ? (
              <ul className="workspace-client-list">
                {filteredClients.map((client) => (
                  <li key={client.id}>
                    <div><strong>{client.name}</strong><span>{client.phone || "No phone"} · {client.email || "No email"}</span></div>
                    <button type="button" className="workspace-remove-button" onClick={() => startClientEdit(client)}>Edit</button>
                  </li>
                ))}
              </ul>
            ) : <p className="workspace-muted">{clients.length ? "No clients match that search." : "No clients yet."}</p>}
            {clientFormOpen && (
              <form className="workspace-client-form" onSubmit={(event) => void saveClient(event)}>
                <h3>{editingClient ? "Edit client" : "Add client"}</h3>
                <div className="workspace-client-form-grid">
                  <label className="workspace-field"><span>Name</span><input required maxLength={300} value={clientForm.name} onChange={(event) => setClientForm((current) => ({ ...current, name: event.target.value }))} /></label>
                  <label className="workspace-field"><span>Phone</span><input maxLength={100} value={clientForm.phone} onChange={(event) => setClientForm((current) => ({ ...current, phone: event.target.value }))} /></label>
                  <label className="workspace-field"><span>Email</span><input type="email" maxLength={320} value={clientForm.email} onChange={(event) => setClientForm((current) => ({ ...current, email: event.target.value }))} /></label>
                </div>
                {clientError && <p className="workspace-error" role="alert">{clientError}</p>}
                <div className="workspace-form-actions">
                  <button type="button" className="button button-secondary" onClick={() => setClientFormOpen(false)}>Cancel</button>
                  <button className="button button-primary" disabled={clientSaving}>{clientSaving ? "Saving…" : "Save client"}</button>
                </div>
              </form>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
