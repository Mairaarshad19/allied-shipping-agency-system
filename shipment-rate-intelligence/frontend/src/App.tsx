import { createContext, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  Link,
  Navigate,
  NavLink,
  Outlet,
  Route,
  Routes,
  useNavigate,
} from "react-router-dom";
import {
  ApiError,
  api,
  type AccountsJob,
  type AccountsJobDetail,
  type AccountsSummary,
  type CurrentUser,
  type HomeResponse,
  type JobListItem,
  type Party,
} from "./api";
import ChatPage from "./ChatPage";
import ReportsPage from "./ReportsPage";
import JobPage from "./JobPage";
import JobWorkspacePage from "./JobWorkspacePage";
import { ClientsPage, SettingsPage } from "./WorkspaceAdminPages";
import { BrandMark, Icon, type IconName } from "./Icon";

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
          <Route path="/jobs/new" element={<CreateJobPage />} />
          <Route path="/jobs/:jobId" element={<JobWorkspacePage />} />
          <Route path="/jobs/:jobId/legacy" element={<JobPage role={user?.role ?? "staff"} />} />
          <Route path="/accounts" element={<AccountsPage />} />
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
      <aside className="sidebar">
        <Link to="/dashboard" className="brand">
          <BrandMark />
          <span><strong>Allied</strong><small>SHIPPING AGENCY</small></span>
        </Link>
        <p className="menu-label">WORKSPACE</p>
        <nav className="navigation" aria-label="Main navigation">
          <NavItem to="/dashboard" icon="dashboard">Dashboard</NavItem>
          <NavItem to="/jobs" icon="jobs">Jobs</NavItem>
          <NavItem to="/accounts" icon="reports">Accounts</NavItem>
          <NavItem to="/assistant" icon="assistant">Assistant</NavItem>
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
        <main className="page-content"><Outlet /></main>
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
  const navigate = useNavigate();
  const [jobs, setJobs] = useState<{ items: JobListItem[]; total: number; limit: number; offset: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [field, setField] = useState<"container_no" | "client" | "destination" | "job_no">("job_no");
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError("");
    api.jobs({ field, query: search, offset })
      .then((response) => { if (mounted) setJobs(response); })
      .catch((reason: unknown) => { if (mounted) setError(reason instanceof Error ? reason.message : "Could not load jobs."); })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [field, search, offset, refresh]);

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setOffset(0);
    setSearch(searchInput.trim());
  }

  return (
    <>
      <div className="page-title-row">
        <div><p className="eyebrow">OPERATIONS</p><h1>Jobs</h1><p className="intro-copy">Search and track every shipment.</p></div>
      </div>
      <section className="panel jobs-panel">
        <form className="job-filter-form" onSubmit={submitSearch}>
          <label className="job-search" htmlFor="job-search">
            <span aria-hidden="true">⌕</span>
            <input id="job-search" placeholder={`Search ${field === "container_no" ? "container number" : field === "client" ? "client name" : field === "job_no" ? "job number" : field}`} value={searchInput} onChange={(event) => setSearchInput(event.target.value)} />
          </label>
          <label className="filter-field" htmlFor="job-filter">Filter by
            <select id="job-filter" value={field} onChange={(event) => { setField(event.target.value as typeof field); setOffset(0); }}>
              <option value="container_no">Container no</option>
              <option value="client">Client name</option>
              <option value="destination">Destination</option>
              <option value="job_no">Job no</option>
            </select>
          </label>
          <button className="button button-secondary" type="submit">Search</button>
          <Link className="button button-primary" to="/jobs/new">Create job</Link>
        </form>
        {loading && !jobs ? <Loading label="Loading jobs…" /> : error && !jobs ? <ErrorPanel message={error} onRetry={() => setRefresh((value) => value + 1)} /> : jobs?.items.length ? (
          <>
            <div className="table-wrap jobs-list-wrap"><table>
              <thead><tr><th>Job no</th><th>Client</th><th>Shipper</th><th>Destination</th><th>Size</th><th>Vessel</th><th>Status</th></tr></thead>
              <tbody>{jobs.items.map((job) => (
                <tr
                  key={job.id}
                  className="clickable-job-row"
                  role="link"
                  tabIndex={0}
                  aria-label={`Open job ${job.job_number}`}
                  onClick={() => navigate(`/jobs/${job.id}`)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      navigate(`/jobs/${job.id}`);
                    }
                  }}
                >
                  <td><span className="table-job-link">{job.job_number}</span></td>
                  <td>{job.client_name ?? "—"}</td>
                  <td>{job.shipper_name ?? "—"}</td>
                  <td>{job.destination ?? "—"}</td>
                  <td>{job.size_summary ?? "—"}</td>
                  <td>{job.vessel_name ?? "—"}</td>
                  <td><StatusBadge status={job.operational_status} label={job.status_label} /></td>
                </tr>
              ))}</tbody>
            </table></div>
            <div className="pagination">
              <span>{jobs.total ? `${jobs.offset + 1}–${Math.min(jobs.offset + jobs.items.length, jobs.total)} of ${jobs.total} jobs` : "No jobs"}</span>
              <div><button className="page-button" disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - jobs.limit))}>Previous</button><button className="page-button" disabled={offset + jobs.items.length >= jobs.total || loading} onClick={() => setOffset(offset + jobs.limit)}>Next</button></div>
            </div>
          </>
        ) : loading ? <Loading label="Refreshing jobs…" /> : <EmptyState title="No jobs found" body={search ? "Try another search." : "Create a job to start tracking shipments."} />}
      </section>
    </>
  );
}

function CreateJobPage() {
  const navigate = useNavigate();
  const containerCountRef = useRef<HTMLInputElement>(null);
  const [clients, setClients] = useState<Party[]>([]);
  const [clientId, setClientId] = useState("");
  const [shipperName, setShipperName] = useState("");
  const [destination, setDestination] = useState("");
  const [containerCount, setContainerCount] = useState("1");
  const [containerSize, setContainerSize] = useState<"" | "20" | "40">("");
  const [shippingLineName, setShippingLineName] = useState("");
  const [addingClient, setAddingClient] = useState(false);
  const [newClientName, setNewClientName] = useState("");
  const [newClientPhone, setNewClientPhone] = useState("");
  const [newClientEmail, setNewClientEmail] = useState("");
  const [loadingClients, setLoadingClients] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let mounted = true;
    api.parties("client")
      .then((response) => { if (mounted) setClients(response.items); })
      .catch((reason: unknown) => {
        if (mounted) setError(reason instanceof Error ? reason.message : "Could not load clients.");
      })
      .finally(() => { if (mounted) setLoadingClients(false); });
    return () => { mounted = false; };
  }, []);

  async function saveClient(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!newClientName.trim()) {
      setError("Enter a client name.");
      return;
    }
    try {
      const client = await api.createParty({
        name: newClientName.trim(),
        types: ["client"],
        phone: newClientPhone.trim() || undefined,
        email: newClientEmail.trim() || undefined,
      });
      setClients((items) => [...items, client].sort((left, right) => left.name.localeCompare(right.name)));
      setClientId(client.id);
      setNewClientName("");
      setNewClientPhone("");
      setNewClientEmail("");
      setAddingClient(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not add this client.");
    }
  }

  async function submitJob(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!containerSize) {
      setError("Choose a container size.");
      return;
    }
    setSaving(true);
    try {
      const created = await api.createJob({
        client_id: clientId,
        shipper_name: shipperName.trim(),
        destination: destination.trim(),
        container_count: Number(containerCount),
        container_size: containerSize,
        shipping_line_name: shippingLineName.trim(),
      });
      navigate(`/jobs/${created.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create this job.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="page-title-row">
        <div><p className="eyebrow">OPERATIONS</p><h1>Create job</h1><p className="intro-copy">Add the shipment details to start tracking.</p></div>
      </div>
      <section className="panel create-job-card">
        {addingClient && (
          <form className="quick-client create-client-form" onSubmit={(event) => void saveClient(event)}>
            <label htmlFor="new-client-name">Client name</label>
            <input id="new-client-name" required value={newClientName} onChange={(event) => setNewClientName(event.target.value)} />
            <div className="quick-client-row">
              <div><label htmlFor="new-client-phone">Phone (optional)</label><input id="new-client-phone" value={newClientPhone} onChange={(event) => setNewClientPhone(event.target.value)} /></div>
              <div><label htmlFor="new-client-email">Email (optional)</label><input id="new-client-email" type="email" value={newClientEmail} onChange={(event) => setNewClientEmail(event.target.value)} /></div>
            </div>
            <button className="button button-secondary" type="submit">Save client</button>
          </form>
        )}
        <form className="create-job-form" onSubmit={(event) => void submitJob(event)}>
          <div className="form-field form-field-wide">
            <label htmlFor="new-job-client">Client</label>
            <div className="client-picker">
              <select id="new-job-client" required value={clientId} onChange={(event) => setClientId(event.target.value)} disabled={loadingClients}>
                <option value="">{loadingClients ? "Loading clients…" : "Choose a client"}</option>
                {clients.map((client) => <option key={client.id} value={client.id}>{client.name}</option>)}
              </select>
              <button className="button button-secondary" type="button" onClick={() => { setAddingClient((value) => !value); setError(""); }}>
                {addingClient ? "Cancel" : "Add client"}
              </button>
            </div>
          </div>
          <div className="form-field">
            <label htmlFor="new-job-shipper">Shipper name</label>
            <input id="new-job-shipper" required value={shipperName} onChange={(event) => setShipperName(event.target.value)} />
          </div>
          <div className="form-field">
            <label htmlFor="new-job-destination">Destination</label>
            <input id="new-job-destination" required value={destination} onChange={(event) => setDestination(event.target.value)} />
          </div>
          <div className="form-field">
            <label htmlFor="new-job-size">Size</label>
            <div className="container-size-picker">
              <input
                ref={containerCountRef}
                aria-label="Container count"
                type="number"
                min="1"
                max="999"
                step="1"
                required
                value={containerCount}
                onChange={(event) => setContainerCount(event.target.value)}
              />
              <span aria-hidden="true">x</span>
              <select
                id="new-job-size"
                required
                value={containerSize}
                onChange={(event) => {
                  setContainerSize(event.target.value as "" | "20" | "40");
                  containerCountRef.current?.focus();
                }}
              >
                <option value="">Choose size</option>
                <option value="20">20</option>
                <option value="40">40</option>
              </select>
            </div>
          </div>
          <div className="form-field">
            <label htmlFor="new-job-line">Shipping line name</label>
            <input id="new-job-line" required value={shippingLineName} onChange={(event) => setShippingLineName(event.target.value)} />
          </div>
          {error && <p className="form-error form-field-wide" role="alert">{error}</p>}
          <div className="create-job-actions form-field-wide">
            <Link className="button button-secondary" to="/jobs">Cancel</Link>
            <button className="button button-primary" disabled={saving || loadingClients || addingClient}>{saving ? "Saving…" : "Save job"}</button>
          </div>
        </form>
      </section>
    </>
  );
}

function DashboardPage() {
  const [data, setData] = useState<HomeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError("");
    api.home()
      .then((home) => { if (mounted) setData(home); })
      .catch((reason: unknown) => {
        if (mounted) setError(reason instanceof Error ? reason.message : "Could not load shipments.");
      })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [refresh]);

  const emptyCard = { count: 0, rows: [] as HomeResponse["active_shipments"]["rows"] };
  const cards = [
    { key: "active_shipments", title: "Active shipments", data: data?.active_shipments ?? emptyCard },
    { key: "pending_documentation", title: "Pending documentation", data: data?.pending_documentation ?? emptyCard },
    { key: "pending_bank_certificates", title: "Pending bank certificates", data: data?.pending_bank_certificates ?? emptyCard },
  ] as const;

  return (
    <section className="home-dashboard" aria-label="Shipment overview">
      <h1 className="sr-only">Dashboard</h1>
      {cards.map(({ key, title, data: card }) => (
        <article className="home-card" key={key}>
          <div className="home-card-heading">
            <h2>{title}</h2>
            <span className="home-card-count">{loading && !data ? "…" : card.count}</span>
          </div>
          {error && !data ? (
            <div className="home-card-message" role="alert">
              <span>{error}</span>
              <button className="text-button" onClick={() => setRefresh((value) => value + 1)}>Retry</button>
            </div>
          ) : (
            <ul className="home-job-list">
              {card.rows.slice(0, 5).map((job) => (
                <li key={job.id}>
                  <Link to={`/jobs/${job.id}`}>
                    <strong>{job.job_number}</strong>
                    <span>{job.client_name ?? "—"}</span>
                    <small>{job.destination ?? "—"}</small>
                  </Link>
                </li>
              ))}
              {card.rows.length === 0 && !loading && <li className="home-card-empty">Nothing pending</li>}
              {loading && !data && <li className="home-card-empty">Loading shipments…</li>}
            </ul>
          )}
        </article>
      ))}
    </section>
  );
}

function AccountsPage() {
  const [summary, setSummary] = useState<AccountsSummary | null>(null);
  const [jobs, setJobs] = useState<AccountsJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [overdueOpen, setOverdueOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [jobDetail, setJobDetail] = useState<AccountsJobDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [detailRefresh, setDetailRefresh] = useState(0);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError("");
    Promise.all([api.accountsSummary(), api.accountsJobs()])
      .then(([accountsSummary, accountsJobList]) => {
        if (!mounted) return;
        setSummary(accountsSummary);
        setJobs(accountsJobList.items);
      })
      .catch((reason: unknown) => {
        if (mounted) setError(reason instanceof Error ? reason.message : "Could not load accounts.");
      })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [refresh]);

  useEffect(() => {
    if (!selectedJobId) {
      setJobDetail(null);
      setDetailLoading(false);
      setDetailError("");
      return;
    }
    let mounted = true;
    setJobDetail(null);
    setDetailLoading(true);
    setDetailError("");
    api.accountsJob(selectedJobId)
      .then((detail) => { if (mounted) setJobDetail(detail); })
      .catch((reason: unknown) => {
        if (mounted) setDetailError(reason instanceof Error ? reason.message : "Could not load job account details.");
      })
      .finally(() => { if (mounted) setDetailLoading(false); });
    return () => { mounted = false; };
  }, [selectedJobId, detailRefresh]);

  if (loading && !summary) return <Loading label="Loading accounts…" />;
  if (error && !summary) return <ErrorPanel message={error} onRetry={() => setRefresh((value) => value + 1)} />;
  if (!summary) return null;

  const query = search.trim().toLocaleLowerCase();
  const filteredJobs = jobs.filter((job) =>
    `${job.job_number} ${job.client_name ?? ""} ${job.destination ?? ""}`
      .toLocaleLowerCase()
      .includes(query),
  );

  return (
    <>
      <div className="page-title-row">
        <div><p className="eyebrow">FINANCE</p><h1>Accounts</h1><p className="intro-copy">Outstanding balances and job-level profit.</p></div>
      </div>
      {error && <div className="inline-error" role="alert">{error}</div>}
      <section className="metric-grid accounts-metrics" aria-label="Account balances">
        <article className="metric-card">
          <div className="metric-label"><span>Total receivable</span></div>
          <strong className="metric-value">{summary.total_receivable_pkr}</strong>
          <span className="metric-note">Outstanding</span>
        </article>
        <article className="metric-card">
          <div className="metric-label"><span>Total payable</span></div>
          <strong className="metric-value">{summary.total_payable_pkr}</strong>
          <span className="metric-note">Outstanding</span>
        </article>
        <button
          type="button"
          className="metric-card accounts-overdue-trigger"
          aria-expanded={overdueOpen}
          onClick={() => setOverdueOpen((open) => !open)}
        >
          <span className="metric-label"><span>Overdue invoices</span></span>
          <strong className="metric-value">{summary.overdue_invoices.total_pkr}</strong>
          <span className="metric-note">{summary.overdue_invoices.count} invoices · {overdueOpen ? "Hide list" : "View list"}</span>
        </button>
      </section>
      {overdueOpen && (
        <section className="panel account-panel" id="accounts-overdue-list">
          <PanelHeading title="Overdue invoices" subtitle="Issued invoices past their due date with a balance." />
          {summary.overdue_invoices.rows.length ? (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Invoice no</th><th>Job</th><th>Client</th><th>Due date</th><th>Balance</th></tr></thead>
                <tbody>{summary.overdue_invoices.rows.map((invoice, index) => (
                  <tr key={`${invoice.invoice_number}-${index}`}>
                    <td>{invoice.invoice_number}</td><td>{invoice.job_number}</td><td>{invoice.client_name ?? "—"}</td>
                    <td>{formatDate(invoice.due_date)}</td><td>{invoice.balance_pkr}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ) : <EmptyState title="No overdue invoices" body="Issued invoices with a past due date will appear here." />}
        </section>
      )}
      <section className="panel account-panel">
        <PanelHeading title="Active jobs" subtitle="Receivables, payables, and profit completeness." />
        <label className="accounts-search">
          <span>Search active jobs</span>
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Job no, client, or destination"
          />
        </label>
        {filteredJobs.length ? (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Job no</th><th>Client</th><th>Destination</th><th>Payable</th><th>Receivable</th><th>Profit</th></tr></thead>
              <tbody>{filteredJobs.map((job) => (
                <tr key={job.id}>
                  <td>
                    <button
                      type="button"
                      className="table-job-link accounts-job-open"
                      aria-expanded={selectedJobId === job.id}
                      onClick={() => setSelectedJobId((current) => current === job.id ? null : job.id)}
                    >{job.job_number}</button>
                  </td>
                  <td>{job.client_name ?? "—"}</td><td>{job.destination ?? "—"}</td>
                  <td>{job.payable_pkr}</td><td>{job.receivable_pkr}</td>
                  <td>{job.profit_incomplete
                    ? <span className="profit-warning">Profit incomplete</span>
                    : job.profit_pkr ?? "—"}
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ) : <EmptyState
          title={jobs.length ? "No matching jobs" : "No active jobs"}
          body={jobs.length ? "Try a different search." : "Active shipments will appear here."}
        />}
      </section>
      {selectedJobId && (
        <section className="panel account-panel accounts-job-details" aria-labelledby="accounts-job-details-title">
          {detailLoading && <Loading label="Loading job details…" />}
          {detailError && (
            <ErrorPanel message={detailError} onRetry={() => setDetailRefresh((value) => value + 1)} />
          )}
          {jobDetail && (
            <>
              <div className="accounts-detail-heading">
                <div><p className="eyebrow">JOB FINANCIALS</p><h2 id="accounts-job-details-title">{jobDetail.job_number}</h2></div>
                <Link className="button button-primary" to={`/jobs/${selectedJobId}/legacy`}>Open full finance</Link>
              </div>
              <div className="accounts-detail-grid">
                <div><span>Sender</span><strong>{jobDetail.shipper_name ?? "—"}</strong></div>
                <div><span>Receiver</span><strong>{jobDetail.client_name ?? "—"}</strong></div>
                <div><span>Status</span><strong>{jobDetail.status}</strong></div>
                <div><span>Payable</span><strong>{jobDetail.payable_pkr}</strong></div>
                <div><span>Receivable</span><strong>{jobDetail.receivable_pkr}</strong></div>
                <div>
                  <span>Profit</span>
                  <strong>{jobDetail.profit_incomplete
                    ? <span className="profit-warning">Profit incomplete</span>
                    : jobDetail.profit_pkr ?? "—"}
                  </strong>
                </div>
              </div>
            </>
          )}
        </section>
      )}
    </>
  );
}

function PanelHeading({ title, subtitle }: { title: string; subtitle: string }) {
  return <div className="panel-heading"><div><h2>{title}</h2><p>{subtitle}</p></div></div>;
}

function StatusBadge({ status, label }: { status: string; label?: string }) {
  return <span className={`status-badge status-${status}`}>{label ?? formatStatus(status)}</span>;
}

const OPERATIONAL_STATUS_LABELS: Record<string, string> = {
  in_transit: "In transit",
  at_port: "At port",
  closed: "Loaded",
};

function formatStatus(status: string) {
  return OPERATIONAL_STATUS_LABELS[status] ?? status.replaceAll("_", " ");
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
