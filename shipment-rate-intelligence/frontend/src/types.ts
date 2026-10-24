export interface Dashboard {
  active_jobs_by_status: Array<{ operational_status: string; job_count: number }>;
  jobs_needing_attention: Array<{
    job_id: string;
    job_number: string;
    open_reminder_count: number;
    highest_severity: string | null;
    latest_event_at: string | null;
    profit_incomplete: boolean;
    receivable: string;
    payable: string;
  }>;
  open_reminders: Array<{
    id: string;
    job_id: string;
    job_number: string;
    rule_code: string;
    message: string;
    severity: string;
    due_at: string;
    status: string;
  }>;
  missing_documents: Array<{
    job_id: string;
    job_number: string;
    code: string;
    name: string;
  }>;
  receivable_payable: { currency: string; receivable: string; payable: string };
  overdue_invoices: Array<{
    id: string;
    job_number: string;
    client_name: string | null;
    invoice_number: string;
    currency: string;
    balance: string;
    due_date: string;
  }>;
  job_profit: Array<{
    job_id: string;
    job_number: string;
    profit_base: string | null;
    margin_pct: string | null;
    profit_incomplete: boolean;
  }>;
}

export interface JobSummary {
  id: string;
  job_number: string;
  client_id: string;
  client_name: string | null;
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

export interface JobDetail {
  id: string;
  job_number: string;
  client_name: string | null;
  origin: string | null;
  destination: string | null;
  pol: string | null;
  pod: string | null;
  operational_status: string;
  financial_status: string;
  direction: string;
  mode: string;
  carrier_name: string | null;
  base_currency: string;
  created_at: string;
  updated_at: string;
  references: Array<{ id: string; reference_type: string; reference_value: string }>;
  containers: Array<{
    id: string;
    size_type: string;
    container_number: string | null;
    seal_number: string | null;
    notes: string | null;
  }>;
  voyages: Array<{
    id: string;
    vessel_name: string | null;
    voyage_number: string | null;
    pol: string | null;
    pod: string | null;
    etd: string | null;
    eta: string | null;
  }>;
  timeline: Array<{
    id: string;
    event_type: string;
    occurred_at: string;
    notes: string | null;
  }>;
  charges: Array<{
    id: string;
    side: "buy" | "sell";
    description: string | null;
    amount: string;
    currency: string;
    status: string;
    charge_name: string;
  }>;
  profit: {
    buy_total_base: string;
    sell_total_base: string;
    profit_base: string;
    margin_pct: string | null;
    profit_incomplete: boolean;
  };
  missing_documents: Array<{ code: string; name: string }>;
  invoices: Array<{
    id: string;
    invoice_number: string;
    status: string;
    currency: string;
    total: string;
    balance: string;
    due_date: string | null;
  }>;
}
