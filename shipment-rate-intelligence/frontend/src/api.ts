export interface CurrentUser {
  name: string;
  role: "owner" | "staff";
}

export interface ChatProposal {
  id: string;
  action_type: string;
  summary: string;
  status: "pending" | "confirmed" | "rejected";
}

export interface ChatMessageResponse {
  status: "question" | "proposal" | "refused" | "not_supported" | "unavailable" | "not_set_up";
  reply: string;
  session_id: string | null;
  job: { id: string; job_number: string; open_reminders: string[]; missing_documents: string[] } | null;
  proposal: ChatProposal | null;
}

export interface Reminder {
  id: string;
  job_id: string;
  job_number: string;
  rule_code: string;
  message: string;
  severity: "info" | "warn" | "urgent";
  due_at: string;
  status: "open" | "snoozed" | "done" | "dismissed";
  snoozed_until: string | null;
}

export interface DashboardJob {
  job_id: string;
  job_number: string;
  client_name: string | null;
  origin: string | null;
  destination: string | null;
  operational_status: string;
  financial_status: string;
  profit_base: string | null;
  margin_pct: string | null;
  profit_incomplete: boolean;
  charges_missing_rate: boolean;
}

export interface Dashboard {
  active_jobs_by_status: Array<{ operational_status: string; job_count: number }>;
  active_jobs_total: number;
  jobs_needing_attention: Array<{
    job_id: string;
    job_number: string;
    client_name: string | null;
    reason: string;
    highest_severity: "info" | "warn" | "urgent" | null;
    open_reminder_count: number;
  }>;
  jobs_needing_attention_total: number;
  open_reminders: Reminder[];
  open_reminders_total: number;
  missing_documents: Array<{ job_id: string; job_number: string; code: string; name: string }>;
  missing_documents_total: number;
  receivable_payable: { currency: string; receivable: string; payable: string };
  overdue_invoices: Array<{
    id: string;
    job_id: string;
    job_number: string;
    client_name: string | null;
    invoice_number: string;
    currency: string;
    balance: string;
    due_date: string;
  }>;
  overdue_invoices_total: number;
  job_profit: DashboardJob[];
  pagination: { limit: number; offset: number };
}

export interface Party {
  id: string;
  name: string;
  types: string[];
  phone: string | null;
  email: string | null;
  notes: string | null;
}

export interface InvoiceCompanySettings {
  invoice_company_name: string;
  invoice_address: string;
  invoice_phone: string;
  invoice_bank_details: string;
  invoice_footer: string;
}

export interface JobSummary {
  id: string;
  job_number: string;
  client_id: string;
  client_name: string | null;
  base_currency: string;
  origin: string | null;
  destination: string | null;
  pol: string | null;
  pod: string | null;
  operational_status: string;
  financial_status: string;
  version: number;
  eta: string | null;
  profit_base: string | null;
  profit_incomplete: boolean;
  charges_missing_rate: boolean;
  outstanding: { receivable: string; payable: string };
  attention_flags: {
    open_reminder_count: number;
    highest_severity: string | null;
    latest_event_at: string | null;
    profit_incomplete: boolean;
    charges_missing_rate: boolean;
  };
}

export interface JobListResponse {
  items: JobSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface JobListItem {
  id: string;
  job_number: string;
  client_name: string | null;
  shipper_name: string | null;
  destination: string | null;
  size_summary: string | null;
  vessel_name: string | null;
  status_label: string;
  operational_status: string;
}

export interface HomeJob {
  id: string;
  job_number: string;
  client_name: string | null;
  destination: string | null;
}

export interface HomeCard {
  count: number;
  rows: HomeJob[];
}

export interface HomeResponse {
  active_shipments: HomeCard;
  pending_documentation: HomeCard;
  pending_bank_certificates: HomeCard;
}

export interface AccountsSummary {
  total_receivable_pkr: string;
  total_payable_pkr: string;
  overdue_invoices: {
    count: number;
    total_pkr: string;
    rows: Array<{
      invoice_number: string;
      job_number: string;
      client_name: string | null;
      due_date: string;
      balance_pkr: string;
    }>;
  };
}

export interface AccountsJob {
  id: string;
  job_number: string;
  client_name: string | null;
  destination: string | null;
  payable_pkr: string;
  receivable_pkr: string;
  profit_pkr: string | null;
  profit_incomplete: boolean;
}

export interface AccountsJobDetail {
  job_number: string;
  shipper_name: string | null;
  client_name: string | null;
  status: string;
  payable_pkr: string;
  receivable_pkr: string;
  profit_pkr: string | null;
  profit_incomplete: boolean;
}

export interface JobOperations {
  bl_status: "draft" | "checking_copy" | "bl_confirmed" | null;
  gp_shared: boolean;
  bank_certificate_status: "received" | "delivered" | null;
}

export interface JobDetail {
  id: string;
  job_number: string;
  client_id: string;
  client_name: string | null;
  shipper_name: string | null;
  shipping_line_name: string | null;
  carrier_name: string | null;
  origin: string | null;
  destination: string | null;
  container_count: number | null;
  container_size: "20" | "40" | null;
  vessel_name: string | null;
  status_label: string;
  operations: JobOperations;
  pol: string | null;
  pod: string | null;
  operational_status: string;
  financial_status: string;
  direction: string;
  mode: string;
  base_currency: string;
  version: number;
  created_at: string;
  updated_at: string;
  references: Array<{ id: string; reference_type: string; reference_value: string; created_at: string }>;
  containers: Array<{
    id: string; size_type: string; container_number: string | null; seal_number: string | null;
    is_planned: boolean; notes: string | null; created_at: string;
  }>;
  voyages: Array<{
    id: string; carrier_id: string | null; vessel_name: string | null; voyage_number: string | null;
    pol: string | null; pod: string | null; etd: string | null; eta: string | null;
    atd: string | null; ata: string | null;
  }>;
  timeline: Array<{
    id: string; event_type: string; occurred_at: string; recorded_at: string; source: string;
    notes: string | null; container_id: string | null; voyage_id: string | null;
    corrects_event_id: string | null;
  }>;
  charges: Array<{
    id: string; side: "buy" | "sell"; description: string | null; quantity: string;
    unit_amount: string; amount: string; currency: string; tax_amount: string;
    exchange_rate_to_base: string | null; amount_base: string | null; status: string;
    rate_locked_at: string | null; is_invoiced: boolean; version: number; charge_code: string; charge_name: string;
    party_name: string | null;
  }>;
  profit: {
    buy_total_base: string; sell_total_base: string; profit_base: string; margin_pct: string | null;
    buy_estimate_base: string; sell_estimate_base: string; buy_confirmed_base: string;
    sell_confirmed_base: string; confirmed_profit_base: string; charges_missing_rate: boolean;
    profit_incomplete: boolean; totals_by_currency: Record<string, unknown>;
  };
  outstanding: { receivable_base: string; payable_base: string };
  documents: Array<{
    id: string; title: string; document_type_id: string; document_code: string; document_name: string;
    container_id: string | null; voyage_id: string | null; versions: DocumentVersion[];
  }>;
  missing_documents: Array<{ document_type_id: string; code: string; name: string }>;
  invoices: Array<{
    id: string; invoice_number: string; status: string; currency: string; base_currency: string;
    fx_rate: string; subtotal: string; tax_total: string; total: string; issue_date: string | null;
    due_date: string | null; client_id: string; paid: string; balance: string; revision_no: number;
    lines: Array<{ id: string; description: string; quantity: string; unit_price: string; amount: string }>;
    payments: Payment[];
  }>;
  supplier_bills: Array<{
    id: string; supplier_id: string; supplier_name: string | null; bill_number: string;
    currency: string; amount: string; due_date: string | null; status: string; paid: string;
    balance: string;
    lines: Array<{ id: string; description: string; quantity: string; unit_price: string; amount: string }>;
    payments: Payment[];
  }>;
  open_reminders: Reminder[];
  next_actions: Array<{ reminder_id: string; code: string; message: string; severity: string; due_at: string }>;
  history: Array<{ occurred_at: string; source: string; action: string; record_id: string; detail: string | null }>;
}

export interface DocumentVersion {
  id: string;
  version_no: number;
  filename: string;
  mime: string;
  size_bytes: number;
  sha256: string;
  status: string;
  notes: string | null;
  created_at: string;
  forwards: Array<{ id: string; to_contact: string | null; channel: string; forwarded_at: string; notes: string | null }>;
}

export interface Payment {
  id: string;
  amount: string;
  currency: string;
  amount_base: string;
  exchange_rate_to_base: string;
  method: string;
  reference: string | null;
  paid_at: string;
}

export interface Lookups {
  charge_types: Array<{ code: string; name: string }>;
  document_types: Array<{ code: string; name: string; required_import: boolean; required_export: boolean }>;
  event_types: Array<{ code: string; name: string }>;
  reminder_rules: Array<{ code: string; enabled: boolean; params: Record<string, unknown> }>;
  base_currency: string;
  job_number_prefix: string;
  exchange_rates: Array<{ currency: string; rate: string; source: string; fetched_at: string }>;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const API_PREFIX = "/api";

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_PREFIX}${path}`, {
      ...init,
      credentials: "include",
      headers: {
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
    });
  } catch {
    throw new ApiError("Could not connect. Check that the service is running and try again.", 0);
  }

  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    const detail =
      typeof payload === "object" && payload !== null && "detail" in payload
        ? String(payload.detail)
        : "Something went wrong. Please try again.";
    if (response.status === 401 && path !== "/auth/login") {
      window.dispatchEvent(new Event("asa:session-expired"));
    }
    throw new ApiError(detail, response.status);
  }

  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  uploadDocument: async (jobId: string, documentId: string, file: File, status: string, notes?: string) => {
    const formData = new FormData();
    formData.append("file", file);
    const response = await fetch(`${API_PREFIX}/jobs/${encodeURIComponent(jobId)}/documents/${encodeURIComponent(documentId)}/file`, {
      method: "POST", credentials: "include", body: formData,
      headers: { "X-Version-Status": status, ...(notes ? { "X-Notes": encodeURIComponent(notes) } : {}) },
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new ApiError(typeof body.detail === "string" ? body.detail : "Could not upload document.", response.status);
    return body;
  },
  downloadDocument: async (jobId: string, documentId: string) => {
    const response = await fetch(`${API_PREFIX}/jobs/${encodeURIComponent(jobId)}/documents/${encodeURIComponent(documentId)}/file`, { credentials: "include" });
    if (!response.ok) throw new ApiError("Could not download document file.", response.status);
    return response.blob();
  },
  reports: (from: string, to: string) => request<{
    from: string; to: string; base_currency: string;
    summary: { jobs: number; complete_jobs: number; incomplete_jobs: number; profit: string; receivables: string; payables: string; receivable_jobs: number; payable_jobs: number };
    margins: Array<{ job_number: string; job_date: string; client_name: string; origin: string | null; destination: string | null; buy_total_base: string | null; sell_total_base: string | null; profit_base: string | null; margin_pct: string | null; profit_incomplete: boolean }>;
    client_ranking: Array<{ client_name: string; jobs: number; profit: string }>;
    rate_shifts: Array<{ month: string; client_name: string; origin: string; destination: string; currency: string; side: string; average_rate: string; low_rate: string; high_rate: string; observations: number }>;
    delays: Array<{ event_type: string; events: number; avg_days_after_eta: string | null }>;
  }>(`/reports?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`),
  login: (email: string, password: string) =>
    request<{ status: string }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () => request<CurrentUser>("/auth/me"),
  logout: () => request<{ status: string }>("/auth/logout", { method: "POST" }),
  chatMessage: (text: string, sessionId?: string) =>
    request<ChatMessageResponse>("/chat/message", {
      method: "POST",
      body: JSON.stringify({ text, session_id: sessionId }),
    }),
  confirmChatProposal: (proposalId: string) =>
    request<{ id: string; status: string; result: unknown }>(`/chat/proposals/${encodeURIComponent(proposalId)}/confirm`, {
      method: "POST",
    }),
  rejectChatProposal: (proposalId: string) =>
    request<{ id: string; status: string }>(`/chat/proposals/${encodeURIComponent(proposalId)}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason: "Rejected from the chat assistant." }),
    }),
  dashboard: () => request<Dashboard>("/dashboard"),
  home: () => request<HomeResponse>("/home"),
  accountsSummary: () => request<AccountsSummary>("/accounts/summary"),
  accountsJobs: () => request<{ items: AccountsJob[] }>("/accounts/jobs"),
  accountsJob: (id: string) => request<AccountsJobDetail>(`/accounts/jobs/${encodeURIComponent(id)}`),
  jobs: (params: {
    field: "container_no" | "client" | "destination" | "job_no";
    query: string;
    offset: number;
  }) => {
    const query = new URLSearchParams({ limit: "20", offset: String(params.offset) });
    if (params.query) query.set(params.field, params.query);
    return request<{ items: JobListItem[]; total: number; limit: number; offset: number }>(`/jobs?${query.toString()}`);
  },
  updateJobStatus: (id: string, status: "in_transit" | "at_port" | "loaded") =>
    request<{ id: string; job_number: string; version: number; operational_status: string }>(
      `/jobs/${encodeURIComponent(id)}/status`,
      { method: "PATCH", body: JSON.stringify({ status }) },
    ),
  updateJobOperations: (id: string, operations: Partial<JobOperations>) =>
    request<JobOperations>(`/jobs/${encodeURIComponent(id)}/operations`, {
      method: "PUT",
      body: JSON.stringify(operations),
    }),
  updateJobVessel: (id: string, vessel_name: string) =>
    request<{ id: string; vessel_name: string }>(`/jobs/${encodeURIComponent(id)}/vessel`, {
      method: "PATCH",
      body: JSON.stringify({ vessel_name }),
    }),
  job: (id: string) => request<JobDetail>(`/jobs/${encodeURIComponent(id)}`),
  lookups: () => request<Lookups>("/lookups"),
  invoiceCompanySettings: () => request<InvoiceCompanySettings>("/settings/invoice-company"),
  saveInvoiceCompanySettings: (settings: InvoiceCompanySettings) =>
    request<InvoiceCompanySettings>("/settings/invoice-company", {
      method: "PUT",
      body: JSON.stringify(settings),
    }),
  createContainer: (jobId: string, container: { size_type: string; container_number?: string; seal_number?: string; notes?: string }) =>
    request<{ id: string; size_type: string; container_number: string | null; seal_number: string | null; notes: string | null }>(`/jobs/${encodeURIComponent(jobId)}/containers`, {
      method: "POST",
      headers: { "Idempotency-Key": `container-${crypto.randomUUID()}` },
      body: JSON.stringify(container),
    }),
  updateContainer: (id: string, patch: { container_number?: string | null; seal_number?: string | null; notes?: string | null }) =>
    request<{ id: string; job_id: string; container_number: string | null; seal_number: string | null; notes: string | null }>(
      `/containers/${encodeURIComponent(id)}`,
      { method: "PATCH", body: JSON.stringify(patch) },
    ),
  createVoyage: (jobId: string, voyage: {
    vessel_name?: string; voyage_number?: string; pol?: string; pod?: string; etd?: string; eta?: string;
  }) => request(`/jobs/${encodeURIComponent(jobId)}/voyages`, {
    method: "POST",
    headers: { "Idempotency-Key": `voyage-${crypto.randomUUID()}` },
    body: JSON.stringify(voyage),
  }),
  createEvent: (jobId: string, event: { event_type: string; occurred_at: string; notes?: string }) =>
    request(`/jobs/${encodeURIComponent(jobId)}/events`, {
      method: "POST",
      headers: { "Idempotency-Key": `event-${crypto.randomUUID()}` },
      body: JSON.stringify(event),
    }),
  correctEvent: (id: string, event: { event_type: string; occurred_at: string; notes?: string }) =>
    request(`/events/${encodeURIComponent(id)}/correct`, {
      method: "POST",
      headers: { "Idempotency-Key": `event-correction-${crypto.randomUUID()}` },
      body: JSON.stringify(event),
    }),
  createCharge: (jobId: string, charge: {
    charge_code: string; side: "buy" | "sell"; quantity: string; unit_amount: string; currency: string;
    description?: string; status: "estimate" | "confirmed";
  }) => request(`/jobs/${encodeURIComponent(jobId)}/charges`, {
    method: "POST",
    headers: { "Idempotency-Key": `charge-${crypto.randomUUID()}` },
    body: JSON.stringify(charge),
  }),
  updateCharge: (id: string, patch: {
    version: number; quantity?: string; unit_amount?: string; currency?: string;
    status?: "estimate" | "confirmed"; description?: string;
  }) => request(`/charges/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(patch) }),
  lockChargeRate: (id: string) => request(`/charges/${encodeURIComponent(id)}/lock-rate`, { method: "POST", body: JSON.stringify({}) }),
  voidCharge: (id: string) => request(`/charges/${encodeURIComponent(id)}/void`, { method: "POST", body: JSON.stringify({}) }),
  createDocument: (jobId: string, document: { document_code: string; title: string }) =>
    request(`/jobs/${encodeURIComponent(jobId)}/documents`, {
      method: "POST",
      headers: { "Idempotency-Key": `document-${crypto.randomUUID()}` },
      body: JSON.stringify(document),
    }),
  createDocumentVersion: (documentId: string, version: {
    filename: string; mime: string; size_bytes: number; sha256: string; storage_key: string;
    status: "draft" | "sent_for_review" | "approved" | "final"; notes?: string;
  }) => request(`/documents/${encodeURIComponent(documentId)}/versions`, {
    method: "POST",
    headers: { "Idempotency-Key": `document-version-${crypto.randomUUID()}` },
    body: JSON.stringify(version),
  }),
  forwardDocument: (documentId: string, forward: {
    version_id: string; to_contact?: string; channel: "email" | "whatsapp" | "hand" | "courier" | "other";
    forwarded_at?: string; notes?: string;
  }) => request(`/documents/${encodeURIComponent(documentId)}/forwards`, {
    method: "POST",
    headers: { "Idempotency-Key": `document-forward-${crypto.randomUUID()}` },
    body: JSON.stringify(forward),
  }),
  createInvoice: (jobId: string, invoice: { charge_ids: string[]; due_date?: string; currency?: string }) =>
    request(`/jobs/${encodeURIComponent(jobId)}/invoices`, {
      method: "POST",
      headers: { "Idempotency-Key": `invoice-${crypto.randomUUID()}` },
      body: JSON.stringify(invoice),
    }),
  issueInvoice: (id: string) => request(`/invoices/${encodeURIComponent(id)}/issue`, { method: "POST", body: JSON.stringify({}) }),
  voidInvoice: (id: string, reason: string) =>
    request(`/invoices/${encodeURIComponent(id)}/void`, { method: "POST", body: JSON.stringify({ reason }) }),
  createSupplierBill: (jobId: string, bill: {
    supplier_id: string; bill_number: string; currency: string; due_date?: string;
    lines: Array<{ description: string; quantity: string; unit_price: string }>;
  }) => request(`/jobs/${encodeURIComponent(jobId)}/supplier-bills`, {
    method: "POST",
    headers: { "Idempotency-Key": `supplier-bill-${crypto.randomUUID()}` },
    body: JSON.stringify(bill),
  }),
  recordPayment: (target: "invoice" | "bill", id: string, payment: {
    amount: string; currency: string; method: string; reference?: string;
    paid_at?: string; exchange_rate_to_base?: string;
  }) => request(target === "invoice"
    ? `/invoices/${encodeURIComponent(id)}/payments`
    : `/supplier-bills/${encodeURIComponent(id)}/payments`, {
    method: "POST",
    headers: { "Idempotency-Key": `payment-${crypto.randomUUID()}` },
    body: JSON.stringify(payment),
  }),
  parties: (type?: string) => {
    const query = new URLSearchParams({ limit: "200" });
    if (type) query.set("type", type);
    return request<{ items: Party[]; limit: number; offset: number }>(`/parties?${query.toString()}`);
  },
  createParty: (party: { name: string; types: string[]; email?: string; phone?: string; notes?: string }) =>
    request<Party>("/parties", { method: "POST", body: JSON.stringify(party) }),
  updateParty: (id: string, party: { name?: string; email?: string | null; phone?: string | null; notes?: string | null }) =>
    request<Party>(`/parties/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(party) }),
  createExchangeRate: (base: string, quote: string, rate: string) =>
    request("/exchange-rates", {
      method: "POST",
      headers: { "Idempotency-Key": `manual-rate-${crypto.randomUUID()}` },
      body: JSON.stringify({ base, quote, rate }),
    }),
  createJob: (job: {
    client_id: string;
    destination: string;
    shipper_name?: string;
    shipping_line_name?: string;
    container_count?: number;
    container_size?: "20" | "40";
  }) => request<{ id: string; job_number: string }>("/jobs", {
    method: "POST",
    headers: { "Idempotency-Key": `job-${crypto.randomUUID()}` },
    body: JSON.stringify(job),
  }),
  reminder: (id: string, action: "done" | "dismiss" | "snooze", untilAt?: string) =>
    request<Reminder>(`/reminders/${encodeURIComponent(id)}/${action}`, {
      method: "POST",
      body: JSON.stringify(action === "snooze" ? { until_at: untilAt } : {}),
    }),
};
