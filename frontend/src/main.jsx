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
} from "lucide-react";
import { api, Context, useData, Wait } from "./core";
import Dashboard from "./Dashboard";
import Tracker, { Add } from "./Tracker";
import "./style.css";
const logo = (
  <div className="brand">
    <Layers />
    JanSetu
  </div>
);
function Workspace({ session, demo, logout, refresh }) {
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
        demo,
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
            <span>{session.role}</span>
            <button aria-label="Sign out" title="Sign out" onClick={logout}>
              <LogOut />
            </button>
          </div>
        </div>
      </header>
      <main className="wrap">
        <div className="row intro">
          <span>
            <i className="Positive" />
            {demo
              ? "Demo workspace · Synthetic data"
              : "Constituency operations"}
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
function App() {
  const [session, set] = useState(() =>
    JSON.parse(sessionStorage.getItem("session") || "null"),
  );
  const [demo, mode] = useState(null),
    [err, error] = useState(""),
    [busy, loading] = useState(false),
    [revision, bump] = useState(0);
  const refresh = () => bump((n) => n + 1);
  function logout() {
    sessionStorage.removeItem("session");
    set(null);
  }
  async function login(username, password = "") {
    loading(true);
    error("");
    try {
      const s = await api("login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      sessionStorage.setItem("session", JSON.stringify(s));
      set(s);
    } catch (e) {
      error(e.message);
    } finally {
      loading(false);
    }
  }
  async function start() {
    try {
      const h = await api("health");
      mode(h.demo);
      if (h.demo && !session) login("field");
    } catch (e) {
      error(e.message);
    }
  }
  useEffect(() => {
    start();
    function expire() {
      logout();
      error("Session expired. Sign in to resume.");
    }
    window.addEventListener("expired", expire);
    return () => window.removeEventListener("expired", expire);
  }, []);
  return session && demo !== null ? (
    <Context.Provider value={{ revision, refresh }}>
      <Workspace {...{ session, demo, logout, refresh }} />
    </Context.Provider>
  ) : (
    <article className="login">
      {logo}
      <h2>Shivajinagar · Pune</h2>
      {demo === null ? (
        err ? (
          <button onClick={start}>Retry</button>
        ) : (
          "Connecting…"
        )
      ) : demo ? (
        <>
          <button
            disabled={busy}
            className="primary"
            onClick={() => login("field")}
          >
            Coordinator demo
          </button>
          <button disabled={busy} onClick={() => login("office")}>
            Viewer demo
          </button>
        </>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            login(e.target.user.value, e.target.password.value);
          }}
        >
          <select name="user">
            <option value="field">Coordinator</option>
            <option value="office">Viewer</option>
          </select>
          <input
            type="password"
            required
            placeholder="Password"
            name="password"
          />
          <button>Sign in</button>
        </form>
      )}
      {err && <p role="alert">{err}</p>}
    </article>
  );
}
// Load the local typeface before measuring the initial responsive layout.
const mount = () => createRoot(document.getElementById("root")).render(<App />);
Promise.race([
  document.fonts.load('14px "Inter Variable"'),
  new Promise((resolve) => setTimeout(resolve, 500)),
]).then(mount, mount);
