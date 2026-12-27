import { createContext, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  Link,
  Navigate,
  NavLink,
  Outlet,
  Route,
  Routes,
  useNavigate,
} from "react-router-dom";
import { ApiError, api, type CurrentUser, type Dashboard, type JobListResponse, type Party, type Reminder } from "./api";
import ChatPage from "./ChatPage";
import ReportsPage from "./ReportsPage";
import JobPage from "./JobPage";
import { ClientsPage, SettingsPage } from "./WorkspaceAdminPages";
import { formatMoney } from "./money";
import { BrandMark, Icon, type IconName } from "./Icon";
import { StatusBadge } from "./StatusBadge";

type AuthState = {
  user: CurrentUser | null;
  setUser: (user: CurrentUser | null) => void;
};

const AuthContext = createContext<AuthState | null>(null);

function useAuth(): AuthState {
  const context = useContext(AuthContext);
  if (!context) throw new Error("AuthContext is missing.");
  return context;
}

function AppRoutes() {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [authStatus, setAuthStatus] = useState<"loading" | "ready" | "error">("loading");
  const [authError, setAuthError] = useState("");
  const navigate = useNavigate();
  useEffect(() => {
    function navigateWithKeyboard(event: KeyboardEvent) {
      if (event.altKey && !event.ctrlKey && !event.metaKey && ["1", "2", "3"].includes(event.key)) {
        if (!user) return;
        event.preventDefault();
        navigate(({ "1": "/dashboard", "2": "/jobs", "3": "/assistant" } as Record<string, string>)[event.key]);
      }
    }
    window.addEventListener("keydown", navigateWithKeyboard);
    return () => window.removeEventListener("keydown", navigateWithKeyboard);
  }, [navigate, user]);

  useEffect(() => {
    let mounted = true;
    api.me()
      .then((currentUser) => {
        if (!mounted) return;
        setUser(currentUser);
        setAuthStatus("ready");
      })
      .catch((error: unknown) => {
        if (!mounted) return;
        if (error instanceof ApiError && error.status !== 401) {
          setAuthError(error.message);
          setAuthStatus("error");
          return;
        }
        setUser(null);
        setAuthStatus("ready");
      });
    return () => { mounted = false; };
  }, []);

  useEffect(() => {
    const onExpired = () => {
      setUser(null);
      setAuthStatus("ready");
      navigate("/login", { replace: true });
    };
    window.addEventListener("asa:session-expired", onExpired);
    return () => window.removeEventListener("asa:session-expired", onExpired);
  }, [navigate]);

  if (authStatus === "loading") return <Loading label="Opening your workspace…" />;
  if (authStatus === "error") {
    return (
      <main className="center-page">
        <section className="notice-card">
          <BrandMark />
          <h1>We couldn’t open the workspace</h1>
          <p role="alert">{authError}</p>
          <button className="button button-primary" onClick={() => window.location.reload()}>Try again</button>
        </section>
      </main>
    );
  }

  return (
    <AuthContext.Provider value={{ user, setUser }}>
      <Routes>
        <Route path="/login" element={user ? <Navigate to="/dashboard" replace /> : <LoginPage />} />
        <Route element={user ? <WorkspaceLayout /> : <Navigate to="/login" replace />}>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/jobs" element={<JobsPage />} />
          <Route path="/jobs/:jobId" element={<JobPage role={user?.role ?? "staff"} />} />
          <Route path="/assistant" element={<ChatPage />} />
          <Route path="/reports" element={user?.role === "owner" ? <ReportsPage /> : <Navigate to="/dashboard" replace />} />
          <Route path="/clients" element={<ClientsPage />} />
          <Route path="/settings" element={<SettingsPage role={user?.role ?? "staff"} />} />
        </Route>
        <Route path="*" element={<Navigate to={user ? "/dashboard" : "/login"} replace />} />
      </Routes>
    </AuthContext.Provider>
  );
}

function LoginPage() {
  const { setUser } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await api.login(email.trim(), password);
      setUser(await api.me());
      navigate("/dashboard", { replace: true });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Sign in failed. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-card">
        <BrandMark />
        <p className="eyebrow">ALLIED SHIPPING AGENCY</p>
        <h1>Welcome back</h1>
        <p className="intro-copy">Sign in to continue to your workspace.</p>
        <form className="login-form" onSubmit={submit}>
          <label htmlFor="email">Email address</label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button button-primary button-wide" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p className="login-note">Your account is protected by a secure session.</p>
      </section>
    </main>
  );
}

function WorkspaceLayout() {
  const { user, setUser } = useAuth();
  const [logoutError, setLogoutError] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  async function logout() {
    setBusy(true);
    setLogoutError("");
    try {
      await api.logout();
      setUser(null);
      navigate("/login", { replace: true });
    } catch (reason) {
      setLogoutError(reason instanceof Error ? reason.message : "Could not sign out. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="workspace">
      <a className="skip-link" href="#workspace-content">Skip to workspace content</a>
      <aside className="sidebar">
        <Link to="/dashboard" className="brand">
          <BrandMark />
          <span><strong>Allied</strong><small>SHIPPING AGENCY</small></span>
        </Link>
        <p className="menu-label">WORKSPACE</p>
        <nav className="navigation" aria-label="Main navigation">
          <NavItem to="/dashboard" icon="dashboard">Dashboard</NavItem>
          <NavItem to="/jobs" icon="jobs">Jobs</NavItem>
          <NavItem to="/assistant" icon="assistant">Assistant</NavItem>
          {user?.role === "owner" && <NavItem to="/reports" icon="reports">Reports</NavItem>}
          <NavItem to="/clients" icon="clients">Clients</NavItem>
          <NavItem to="/settings" icon="settings">Settings</NavItem>
        </nav>
        <div className="sidebar-footer">
          <span className="online-indicator"><span />Workspace connected</span>
          <button className="signout-button" onClick={() => void logout()} disabled={busy}>
            <Icon name="logout" size={17} />{busy ? "Signing out…" : "Log out"}
          </button>
        </div>
      </aside>
      <div className="main-area">
        <header className="topbar">
          <span className="topbar-section">OPERATIONS <span>/</span> Workspace</span>
          <div className="user-area">
            <span className="user-avatar" aria-hidden="true">{user?.name.slice(0, 1).toUpperCase() ?? "U"}</span>
            <span className="user-name">{user?.name}</span>
            <span className="role-badge">{user?.role}</span>
          </div>
        </header>
        {logoutError && <div className="toast-error" role="alert">{logoutError}</div>}
        <main className="page-content" id="workspace-content" tabIndex={-1}><Outlet /></main>
      </div>
    </div>
  );
}

function NavItem({ to, icon, children }: { to: string; icon: IconName; children: ReactNode }) {
  return (
    <NavLink to={to} title={typeof children === "string" ? children : undefined} className={({ isActive }) => `navigation-link${isActive ? " active" : ""}`}>
      <span className="nav-icon"><Icon name={icon} size={19} /></span><span className="navigation-label">{children}</span>
    </NavLink>
  );
}

function JobsPage() {
  const [jobs, setJobs] = useState<JobListResponse | null>(null);
  const [clients, setClients] = useState<Party[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [clientError, setClientError] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [financialStatus, setFinancialStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [showNewJob, setShowNewJob] = useState(false);
  const [addingClient, setAddingClient] = useState(false);
  const [clientName, setClientName] = useState("");
  const [clientEmail, setClientEmail] = useState("");
  const [clientPhone, setClientPhone] = useState("");
  const [newJob, setNewJob] = useState({
    client_id: "",
    mode: "sea" as "sea" | "air" | "road",
    direction: "import" as "import" | "export",
    origin: "",
    destination: "",
    pol: "",
    pod: "",
    legacy_booking_id: "",
  });
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError("");
    api.jobs({ q: search || undefined, status: status || undefined, financial_status: financialStatus || undefined, offset })
      .then((response) => { if (mounted) setJobs(response); })
      .catch((reason: unknown) => { if (mounted) setError(reason instanceof Error ? reason.message : "Could not load jobs."); })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [search, status, financialStatus, offset, refresh]);

  useEffect(() => {
    let mounted = true;
    api.parties("client")
      .then((response) => { if (mounted) setClients(response.items); })
      .catch((reason: unknown) => { if (mounted) setClientError(reason instanceof Error ? reason.message : "Could not load clients."); });
    return () => { mounted = false; };
  }, []);

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setOffset(0);
    setSearch(searchInput.trim());
  }

  async function addClient() {
    setFormError("");
    if (!clientName.trim()) {
      setFormError("Enter a client name first.");
      return;
    }
    try {
      const client = await api.createParty({
        name: clientName.trim(),
        types: ["client"],
        email: clientEmail.trim() || undefined,
        phone: clientPhone.trim() || undefined,
      });
      setClients((items) => [...items, client].sort((left, right) => left.name.localeCompare(right.name)));
      setNewJob((value) => ({ ...value, client_id: client.id }));
      setAddingClient(false);
      setClientName("");
      setClientEmail("");
      setClientPhone("");
    } catch (reason) {
      setFormError(reason instanceof Error ? reason.message : "Could not add this client.");
    }
  }

  async function submitJob(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError("");
    setSaving(true);
    try {
      const created = await api.createJob({
        client_id: newJob.client_id,
        mode: newJob.mode,
        direction: newJob.direction,
        origin: newJob.origin.trim(),
        destination: newJob.destination.trim(),
        pol: newJob.pol.trim() || undefined,
        pod: newJob.pod.trim() || undefined,
        legacy_booking_id: newJob.legacy_booking_id.trim() || undefined,
      });
      setSuccess(`${created.job_number} was created.`);
      setShowNewJob(false);
      setNewJob({
        client_id: "",
        mode: "sea",
        direction: "import",
        origin: "",
        destination: "",
        pol: "",
        pod: "",
        legacy_booking_id: "",
      });
      setOffset(0);
      setRefresh((value) => value + 1);
    } catch (reason) {
      setFormError(reason instanceof Error ? reason.message : "Could not create this job.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="page-title-row">
        <div><p className="eyebrow">OPERATIONS</p><h1>Jobs</h1><p className="intro-copy">Find shipments, check progress, or start a new job.</p></div>
        <button className="button button-primary" onClick={() => { setFormError(""); setShowNewJob((value) => !value); }}>
          {showNewJob ? "Close form" : "＋ New job"}
        </button>
      </div>
      {success && <div className="success-banner" role="status">{success}<button aria-label="Dismiss success message" onClick={() => setSuccess("")}>×</button></div>}
      {showNewJob && (
        <section className="panel new-job-panel">
          <PanelHeading title="Create a job" subtitle="Enter the shipment details. You can add containers and charges later." />
          <form className="job-form" onSubmit={(event) => void submitJob(event)}>
            <div className="form-field form-field-wide">
              <label htmlFor="job-client">Client</label>
              <div className="client-picker">
                <select id="job-client" required value={newJob.client_id} onChange={(event) => setNewJob((value) => ({ ...value, client_id: event.target.value }))}>
                  <option value="">Choose a client</option>
                  {clients.map((client) => <option key={client.id} value={client.id}>{client.name}</option>)}
                </select>
                <button className="text-button" type="button" onClick={() => { setAddingClient((value) => !value); setFormError(""); }}>
                  {addingClient ? "Cancel" : "+ Add client"}
                </button>
              </div>
              {clientError && <span className="field-error">{clientError}</span>}
              {addingClient && (
                <div className="quick-client">
                  <label htmlFor="quick-client-name">New client name</label>
                  <input id="quick-client-name" required value={clientName} onChange={(event) => setClientName(event.target.value)} />
                  <div className="quick-client-row">
                    <div><label htmlFor="quick-client-email">Email (optional)</label><input id="quick-client-email" type="email" value={clientEmail} onChange={(event) => setClientEmail(event.target.value)} /></div>
                    <div><label htmlFor="quick-client-phone">Phone (optional)</label><input id="quick-client-phone" value={clientPhone} onChange={(event) => setClientPhone(event.target.value)} /></div>
                  </div>
                  <button className="button button-secondary" type="button" onClick={() => void addClient()}>Save client</button>
                </div>
              )}
            </div>
            <div className="form-field"><label htmlFor="job-direction">Direction</label><select id="job-direction" value={newJob.direction} onChange={(event) => setNewJob((value) => ({ ...value, direction: event.target.value as "import" | "export" }))}><option value="import">Import</option><option value="export">Export</option></select></div>
            <div className="form-field"><label htmlFor="job-mode">Transport mode</label><select id="job-mode" value={newJob.mode} onChange={(event) => setNewJob((value) => ({ ...value, mode: event.target.value as "sea" | "air" | "road" }))}><option value="sea">Sea freight</option><option value="air">Air freight</option><option value="road">Road freight</option></select></div>
            <div className="form-field"><label htmlFor="job-origin">Origin</label><input id="job-origin" required value={newJob.origin} onChange={(event) => setNewJob((value) => ({ ...value, origin: event.target.value }))} /></div>
            <div className="form-field"><label htmlFor="job-destination">Destination</label><input id="job-destination" required value={newJob.destination} onChange={(event) => setNewJob((value) => ({ ...value, destination: event.target.value }))} /></div>
            <div className="form-field"><label htmlFor="job-pol">Port of loading (optional)</label><input id="job-pol" value={newJob.pol} onChange={(event) => setNewJob((value) => ({ ...value, pol: event.target.value }))} /></div>
            <div className="form-field"><label htmlFor="job-pod">Port of discharge (optional)</label><input id="job-pod" value={newJob.pod} onChange={(event) => setNewJob((value) => ({ ...value, pod: event.target.value }))} /></div>
            <div className="form-field form-field-wide"><label htmlFor="job-booking">Legacy booking ID (optional)</label><input id="job-booking" value={newJob.legacy_booking_id} onChange={(event) => setNewJob((value) => ({ ...value, legacy_booking_id: event.target.value }))} /></div>
            {formError && <p className="form-error form-field-wide" role="alert">{formError}</p>}
            <div className="form-actions form-field-wide"><button className="button button-primary" disabled={saving || addingClient}>{saving ? "Creating job…" : "Create job"}</button></div>
          </form>
        </section>
      )}
      <section className="panel jobs-panel">
        <form className="job-filter-form" onSubmit={submitSearch}>
          <label className="job-search" htmlFor="job-search"><span aria-hidden="true">⌕</span><input id="job-search" placeholder="Job number, booking, BL, container or client" value={searchInput} onChange={(event) => setSearchInput(event.target.value)} /><button className="button button-primary" type="submit">Search</button></label>
          <label className="filter-field" htmlFor="operational-filter">Status<select id="operational-filter" value={status} onChange={(event) => { setStatus(event.target.value); setOffset(0); }}><option value="">All statuses</option>{["new", "booked", "in_transit", "arrived", "delivered", "closed", "cancelled"].map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}</select></label>
          <label className="filter-field" htmlFor="financial-filter">Financial status<select id="financial-filter" value={financialStatus} onChange={(event) => { setFinancialStatus(event.target.value); setOffset(0); }}><option value="">All financial statuses</option>{["not_invoiced", "invoiced", "partly_paid", "paid", "overdue"].map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}</select></label>
        </form>
        {loading && !jobs ? <Loading label="Loading jobs…" /> : error && !jobs ? <ErrorPanel message={error} onRetry={() => setRefresh((value) => value + 1)} /> : jobs?.items.length ? (
          <>
            <div className="table-wrap jobs-list-wrap"><table>
              <thead><tr><th>Job</th><th>Client</th><th>Route</th><th>Operational status</th><th>Financial status</th><th>ETA</th><th>Profit</th><th>Outstanding</th></tr></thead>
              <tbody>{jobs.items.map((job) => (
                <tr key={job.id}>
                  <td><Link className="table-job-link" to={`/jobs/${job.id}`}>{job.job_number}</Link></td>
                  <td>{job.client_name ?? "—"}</td>
                  <td>{[job.origin, job.destination].filter(Boolean).join(" → ") || "—"}</td>
                  <td><StatusBadge status={job.operational_status} /></td>
                  <td><StatusBadge status={job.financial_status} /></td>
                  <td>{job.eta ? formatDate(job.eta) : "—"}</td>
                  <td>{job.profit_incomplete || job.charges_missing_rate
                    ? <span className="profit-warning">Profit incomplete</span>
                    : formatMoney(job.profit_base, job.base_currency)}</td>
                  <td className="outstanding-cell">In {formatMoney(job.outstanding.receivable, job.base_currency)}<small>Out {formatMoney(job.outstanding.payable, job.base_currency)}</small></td>
                </tr>
              ))}</tbody>
            </table></div>
            <div className="pagination">
              <span>{jobs.total ? `${jobs.offset + 1}–${Math.min(jobs.offset + jobs.items.length, jobs.total)} of ${jobs.total} jobs` : "No jobs"}</span>
              <div><button className="page-button" disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - jobs.limit))}>Previous</button><button className="page-button" disabled={offset + jobs.items.length >= jobs.total || loading} onClick={() => setOffset(offset + jobs.limit)}>Next</button></div>
            </div>
          </>
        ) : loading ? <Loading label="Refreshing jobs…" /> : <EmptyState title="No jobs found" body={search || status || financialStatus ? "Try another search or clear a filter." : "Create a job to start tracking shipments."} />}
      </section>
    </>
  );
}

function DashboardPage() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [busyReminder, setBusyReminder] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState("");

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError("");
    api.dashboard()
      .then((dashboard) => { if (mounted) setData(dashboard); })
      .catch((reason: unknown) => {
        if (mounted) setError(reason instanceof Error ? reason.message : "Could not load the dashboard.");
      })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [refresh]);

  async function updateReminder(reminder: Reminder, action: "done" | "dismiss" | "snooze") {
    setBusyReminder(reminder.id);
    setActionMessage("");
    try {
      const untilAt = new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString();
      await api.reminder(reminder.id, action, untilAt);
      setActionMessage(action === "done" ? "Reminder marked done." : action === "snooze" ? "Reminder snoozed for 24 hours." : "Reminder dismissed.");
      setRefresh((value) => value + 1);
    } catch (reason) {
      setActionMessage(reason instanceof Error ? reason.message : "Could not update this reminder.");
    } finally {
      setBusyReminder(null);
    }
  }

  if (loading && !data) return <Loading label="Loading dashboard…" />;
  if (error && !data) return <ErrorPanel message={error} onRetry={() => setRefresh((value) => value + 1)} />;
  if (!data) return null;

  const baseCurrency = data.receivable_payable.currency;
  return (
    <>
      <div className="page-title-row">
        <div><p className="eyebrow">OVERVIEW</p><h1>Dashboard</h1><p className="intro-copy">Your shipments, priorities, and balances at a glance.</p></div>
        <span className="updated-note">Updated just now</span>
      </div>
      {error && <div className="inline-error" role="alert">{error}</div>}
      <section className="metric-grid" aria-label="Business overview">
        <Metric label="Active jobs" value={data.active_jobs_total.toLocaleString("en")} note="Currently in progress" />
        <Metric label="Needs attention" value={data.jobs_needing_attention_total.toLocaleString("en")} note="Shipments with open items" warning={data.jobs_needing_attention_total > 0} />
        <Metric label="Missing documents" value={data.missing_documents_total.toLocaleString("en")} note="Required paperwork" warning={data.missing_documents_total > 0} />
        <Metric label="Receivable" value={formatMoney(data.receivable_payable.receivable, baseCurrency)} note={`Outstanding · ${baseCurrency}`} />
        <Metric label="Payable" value={formatMoney(data.receivable_payable.payable, baseCurrency)} note={`Outstanding · ${baseCurrency}`} />
        <Metric label="Overdue invoices" value={data.overdue_invoices_total.toLocaleString("en")} note="Issued and unpaid" warning={data.overdue_invoices_total > 0} />
      </section>
      <div className="dashboard-columns">
        <section className="panel">
          <PanelHeading title="Needs attention" subtitle={`${data.jobs_needing_attention_total} shipments need follow-up`} />
          {data.jobs_needing_attention.length ? (
            <ul className="attention-list">
              {data.jobs_needing_attention.slice(0, 8).map((job) => (
                <li key={job.job_id}>
                  <span className={`severity-mark severity-${job.highest_severity ?? "info"}`} aria-label={`${job.highest_severity ?? "info"} priority`} />
                  <Link to={`/jobs/${job.job_id}`} className="attention-copy">
                    <strong>{job.job_number}<small>{job.client_name ?? "Client not set"}</small></strong>
                    <span>{job.reason}</span>
                  </Link>
                  <Link className="row-open" to={`/jobs/${job.job_id}`} aria-label={`Open ${job.job_number}`}>Open</Link>
                </li>
              ))}
            </ul>
          ) : <EmptyState title="Nothing needs attention" body="Shipments with follow-up items will appear here." />}
        </section>
        <section className="panel">
          <PanelHeading title="Open reminders" subtitle="Take action or review the related job" />
          {actionMessage && <p className="action-message" role="status">{actionMessage}</p>}
          {data.open_reminders.length ? (
            <ul className="reminder-list">
              {data.open_reminders.slice(0, 6).map((reminder) => (
                <li key={reminder.id}>
                  <div className="reminder-heading">
                    <span className={`severity-tag severity-${reminder.severity}`}>{reminder.severity}</span>
                    <Link to={`/jobs/${reminder.job_id}`}>{reminder.job_number}</Link>
                    <time>{formatDate(reminder.due_at)}</time>
                  </div>
                  <p>{reminder.message}</p>
                  <div className="reminder-actions">
                    <button disabled={busyReminder === reminder.id} onClick={() => void updateReminder(reminder, "done")}>Done</button>
                    <button disabled={busyReminder === reminder.id} onClick={() => void updateReminder(reminder, "snooze")}>Snooze 1 day</button>
                    <button disabled={busyReminder === reminder.id} onClick={() => void updateReminder(reminder, "dismiss")}>Dismiss</button>
                  </div>
                </li>
              ))}
            </ul>
          ) : <EmptyState title="No open reminders" body="You’re up to date with your follow-ups." />}
        </section>
      </div>
      <section className="panel table-panel">
        <PanelHeading title="Jobs" subtitle="Recent shipments and profit status" />
        {data.job_profit.length ? (
          <div className="table-wrap"><table>
            <thead><tr><th>Job</th><th>Client</th><th>Route</th><th>Status</th><th>Profit</th></tr></thead>
            <tbody>{data.job_profit.slice(0, 10).map((job) => (
              <tr key={job.job_id}>
                <td><Link className="table-job-link" to={`/jobs/${job.job_id}`}>{job.job_number}</Link></td>
                <td>{job.client_name ?? "—"}</td>
                <td>{[job.origin, job.destination].filter(Boolean).join(" → ") || "—"}</td>
                <td><StatusBadge status={job.operational_status} /></td>
                <td>{job.profit_incomplete || job.charges_missing_rate
                  ? <span className="profit-warning">Profit incomplete</span>
                  : formatMoney(job.profit_base, baseCurrency)}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <EmptyState title="No jobs yet" body="Create a job to start tracking shipments." />}
      </section>
    </>
  );
}

function Metric({ label, value, note, warning = false }: { label: string; value: string; note: string; warning?: boolean }) {
  return (
    <article className={`metric-card${warning ? " metric-warning" : ""}`}>
      <div className="metric-label"><span>{label}</span><span className="metric-dot" aria-hidden="true" /></div>
      <strong className="metric-value">{value}</strong>
      <span className="metric-note">{note}</span>
    </article>
  );
}

function PanelHeading({ title, subtitle }: { title: string; subtitle: string }) {
  return <div className="panel-heading"><div><h2>{title}</h2><p>{subtitle}</p></div></div>;
}

function EmptyState({ title, body }: { title: string; body: string }) {
  return <div className="empty-state"><span aria-hidden="true">—</span><strong>{title}</strong><p>{body}</p></div>;
}

function ErrorPanel({ message, onRetry }: { message: string; onRetry: () => void }) {
  return <div className="error-panel" role="alert"><div><strong>Could not load this page</strong><p>{message}</p></div><button className="button button-secondary" onClick={onRetry}>Try again</button></div>;
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat("en", { dateStyle: "medium" }).format(new Date(value));
}

function Loading({ label }: { label: string }) {
  return <main className="center-page"><div className="loading" role="status"><span className="spinner" />{label}</div></main>;
}

export default function App() {
  return <AppRoutes />;
}
