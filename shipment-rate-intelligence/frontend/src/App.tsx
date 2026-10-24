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
import { ApiError, api, type CurrentUser } from "./api";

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
          <Route path="/dashboard" element={<Placeholder title="Dashboard" body="Your shipment overview will appear here." />} />
          <Route path="/jobs" element={<Placeholder title="Jobs" body="Search and manage shipments here." />} />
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

function Loading({ label }: { label: string }) {
  return <main className="center-page"><div className="loading" role="status"><span className="spinner" />{label}</div></main>;
}

export default function App() {
  return <AppRoutes />;
}
