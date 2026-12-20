import "@fontsource-variable/inter";
import React, { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  Layers,
  LayoutDashboard,
  ClipboardList,
  ChartNoAxesCombined,
  Plus,
  LogOut,
  Eye,
  EyeOff,
} from "lucide-react";
import { api, setCsrf, Context, useData, Wait } from "./core";
import * as vault from "./drafts";
import Dashboard, { Skyline } from "./Dashboard";
import Tracker, { Add } from "./Tracker";
import "./style.css";

function ThemeToggle() {
  const [dark, setDark] = useState(() => {
    try {
      return localStorage.getItem("theme") === "dark";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";

    try {
      localStorage.setItem("theme", dark ? "dark" : "light");
    } catch {
      // The toggle still works if browser storage is unavailable.
    }
  }, [dark]);

  return (
    <button
      type="button"
      className="theme-toggle"
      onClick={() => setDark((current) => !current)}
      aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
    >
      {dark ? "☀️ Light" : "🌙 Dark"}
    </button>
  );
}

const logo = (
  <div className="brand">
    <Layers />
    JanSetu
  </div>
);

function Workspace({ session, logout, busy, errorText }) {
  const [tab, set] = useState("Overview"),
    [initialWard, ward] = useState(""),
    [show, open] = useState(false),
    [seq, bump] = useState(0);

  const { data: profile, error } = useData("constituency");
  const write = session.role === "Coordinator";

  function go(t, w = "") {
    set(t);
    ward(String(w));
    bump((n) => n + 1);
    window.scrollTo(0, 0);
  }

  const parent = React.useContext(Context);

  return (
    <Context.Provider
      value={{
        ...parent,
        profile,
        write,
        go,
        initialWard,
        setWard: ward,
      }}
    >
      <header>
        <div className="wrap">
          {logo}
          <nav>
            {[
              ["Overview", LayoutDashboard],
              ["Grievances", ClipboardList],
              ["Reports", ChartNoAxesCombined],
            ].map(([t, Icon]) => (
              <button
                key={t}
                className={tab === t ? "active" : ""}
                onClick={() => go(t)}
              >
                <Icon />
                {t}
              </button>
            ))}
          </nav>

          <div className="account">
            <ThemeToggle />
            <span>{session.role}</span>
            <button
              aria-label="Sign out"
              title="Sign out"
              disabled={busy}
              onClick={logout}
            >
              <LogOut />
            </button>
          </div>
        </div>
      </header>

      <main className="wrap">
        <div className="row intro">
          <span>
            <i className="Positive" />
            Assessment workspace · Synthetic data
          </span>

          {write && (
            <button
              className="primary"
              disabled={!profile}
              onClick={() => open(true)}
            >
              <Plus />
              Add grievance
            </button>
          )}
        </div>

        {errorText && <p role="alert">{errorText}</p>}

        {!profile ? (
          <Wait error={error} />
        ) : tab === "Grievances" ? (
          <Tracker key={seq} />
        ) : (
          <Dashboard report={tab === "Reports"} key={seq} />
        )}

        {show && profile && <Add close={() => open(false)} />}
      </main>
    </Context.Provider>
  );
}

vault.removeLegacy();

const tabs =
  typeof BroadcastChannel !== "undefined"
    ? new BroadcastChannel("jansetu-auth")
    : null;

function App() {
  const [session, set] = useState(null);
  const [ready, setReady] = useState(false),
    [err, error] = useState(""),
    [busy, loading] = useState(false),
    [revision, bump] = useState(0);

  const [visible, setVisible] = useState(false);

  const refresh = () => bump((n) => n + 1);

  function clear(message = "") {
    setCsrf("");
    vault.lock();
    set(null);
    error(message);
  }

  async function accept({ username, role, csrf, draftKey, expires }) {
    await vault.unlock(draftKey);
    setCsrf(csrf);
    set({ username, role, expires });
    error("");
  }

  async function start() {
    error("");

    try {
      await accept(await api("session"));
    } catch (e) {
      if (e.status === 401) clear();
      else error(e.message);
    } finally {
      setReady(true);
    }
  }

  async function login(e) {
    e.preventDefault();
    setVisible(false);

    if (busy) return;

    const { user, password } = e.currentTarget.elements;

    const body = JSON.stringify({
      username: user.value,
      password: password.value,
    });

    loading(true);
    error("");

    try {
      const s = await api("login", { method: "POST", body });
      vault.lock();
      await accept(s);
      tabs?.postMessage("changed");
    } catch (e) {
      error(e.message);
      password.value = "";
    } finally {
      loading(false);
    }
  }

  async function logout() {
    loading(true);

    try {
      await api("logout", { method: "POST", body: "{}" });
      clear();
      tabs?.postMessage("changed");
    } catch (e) {
      if (e.status !== 401)
        error("Sign-out failed. Please retry. " + e.message);
    } finally {
      loading(false);
    }
  }

  useEffect(() => {
    start();

    const expire = () => clear("Your session ended. Sign in again.");
    const changed = () => window.location.reload();

    const restore = (event) => {
      if (event.persisted) changed();
    };

    window.addEventListener("expired", expire);
    window.addEventListener("pageshow", restore);
    tabs?.addEventListener("message", changed);

    return () => {
      window.removeEventListener("expired", expire);
      window.removeEventListener("pageshow", restore);
      tabs?.removeEventListener("message", changed);
    };
  }, []);

  useEffect(() => {
    if (!session) return;

    const timer = setTimeout(
      () => clear("Your session ended. Sign in again."),
      Math.max(0, session.expires * 1000 - Date.now()),
    );

    return () => clearTimeout(timer);
  }, [session]);

  return session ? (
    <Context.Provider value={{ revision, refresh }}>
      <Workspace {...{ session, logout, busy }} errorText={err} />
    </Context.Provider>
  ) : (
    <main className="auth-page">
      <article className="login">
        <div className="auth-banner">
          {logo}
          <p>Shivajinagar · Pune</p>
          <Skyline />
        </div>

        <div className="auth-body">
          <h1>Sign in</h1>
          <p>Constituency operations</p>

          {!ready ? (
            <p role="status">Connecting…</p>
          ) : (
            <form onSubmit={login}>
              <label htmlFor="user">Account</label>

              <select
                id="user"
                name="user"
                autoComplete="username"
                disabled={busy}
                onChange={() => setVisible(false)}
              >
                <option value="field">Coordinator</option>
                <option value="office">Viewer</option>
              </select>

              <label htmlFor="password">Password</label>

              <div className="password-field">
                <input
                  id="password"
                  type={visible ? "text" : "password"}
                  name="password"
                  maxLength="256"
                  required
                  placeholder="Enter your password"
                  autoComplete="current-password"
                  disabled={busy}
                />

                <button
                  type="button"
                  aria-label={visible ? "Hide password" : "Show password"}
                  aria-controls="password"
                  disabled={busy}
                  onClick={() => setVisible((value) => !value)}
                >
                  {visible ? (
                    <EyeOff aria-hidden="true" />
                  ) : (
                    <Eye aria-hidden="true" />
                  )}
                </button>
              </div>

              {err && <p role="alert">{err}</p>}

              <button className="primary" disabled={busy}>
                {busy ? "Signing in…" : "Sign in"}
              </button>
            </form>
          )}

          <small>Assessment workspace · Use fictional details only</small>
        </div>
      </article>
    </main>
  );
}

// Load the local typeface before measuring the initial responsive layout.
const mount = () => createRoot(document.getElementById("root")).render(<App />);

Promise.race([
  document.fonts.load('14px "Inter Variable"'),
  new Promise((resolve) => setTimeout(resolve, 500)),
]).then(mount, mount);