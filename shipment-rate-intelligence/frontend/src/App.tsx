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
import { ApiError, api, type CurrentUser, type Dashboard, type Reminder } from "./api";
import { formatMoney } from "./money";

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
          <span className="brand-mark" aria-hidden="true">A</span>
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
          <Route path="/jobs" element={<Placeholder title="Jobs" body="Search and manage shipments here." />} />
          <Route path="/jobs/:jobId" element={<Placeholder title="Job details" body="The complete shipment page is coming in Step 4." />} />
          <Route path="/clients" element={<Placeholder title="Clients" body="Your clients and partners will appear here." />} />
          <Route path="/settings" element={<Placeholder title="Settings" body="Workspace settings will appear here." />} />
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
        <span className="brand-mark" aria-hidden="true">A</span>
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
          <span className="brand-mark" aria-hidden="true">A</span>
          <span><strong>Allied</strong><small>SHIPPING AGENCY</small></span>
        </Link>
        <p className="menu-label">WORKSPACE</p>
        <nav className="navigation" aria-label="Main navigation">
          <NavItem to="/dashboard" marker="D">Dashboard</NavItem>
          <NavItem to="/jobs" marker="J">Jobs</NavItem>
          <NavItem to="/clients" marker="C">Clients</NavItem>
          <NavItem to="/settings" marker="S">Settings</NavItem>
        </nav>
        <div className="sidebar-footer">
          <span className="online-indicator"><span />Workspace connected</span>
          <button className="signout-button" onClick={() => void logout()} disabled={busy}>
            <span aria-hidden="true">↪</span>{busy ? "Signing out…" : "Log out"}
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

function NavItem({ to, marker, children }: { to: string; marker: string; children: ReactNode }) {
  return (
    <NavLink to={to} className={({ isActive }) => `navigation-link${isActive ? " active" : ""}`}>
      <span className="nav-marker" aria-hidden="true">{marker}</span>{children}
    </NavLink>
  );
}

function Placeholder({ title, body }: { title: string; body: string }) {
  return (
    <section className="page-heading">
      <div><p className="eyebrow">WORKSPACE</p><h1>{title}</h1><p className="intro-copy">{body}</p></div>
    </section>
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

function StatusBadge({ status }: { status: string }) {
  return <span className={`status-badge status-${status}`}>{status.replaceAll("_", " ")}</span>;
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
