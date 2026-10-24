export interface CurrentUser {
  name: string;
  role: "owner" | "staff";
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
  login: (email: string, password: string) =>
    request<{ status: string }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () => request<CurrentUser>("/auth/me"),
  logout: () => request<{ status: string }>("/auth/logout", { method: "POST" }),
  dashboard: () => request<Dashboard>("/dashboard"),
  jobs: (params: { q?: string; status?: string; financial_status?: string; offset: number }) => {
    const query = new URLSearchParams({ limit: "20", offset: String(params.offset) });
    if (params.q) query.set("q", params.q);
    if (params.status) query.set("status", params.status);
    if (params.financial_status) query.set("financial_status", params.financial_status);
    return request<JobListResponse>(`/jobs?${query.toString()}`);
  },
  parties: (type?: string) => {
    const query = new URLSearchParams({ limit: "200" });
    if (type) query.set("type", type);
    return request<{ items: Party[]; limit: number; offset: number }>(`/parties?${query.toString()}`);
  },
  createParty: (party: { name: string; types: string[]; email?: string; phone?: string; notes?: string }) =>
    request<Party>("/parties", { method: "POST", body: JSON.stringify(party) }),
  createJob: (job: {
    client_id: string;
    mode: "sea" | "air" | "road";
    direction: "import" | "export";
    origin: string;
    destination: string;
    pol?: string;
    pod?: string;
    legacy_booking_id?: string;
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
