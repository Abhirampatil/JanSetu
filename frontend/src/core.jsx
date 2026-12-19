import React, { createContext, useContext, useEffect, useState } from "react";
export const Context = createContext();
export const useApp = () => useContext(Context);
let csrf = "";
export function setCsrf(value) {
  csrf = value;
}

export async function api(path, options = {}) {
  const r = await fetch("/api/" + path, {
    ...options,
    credentials: "same-origin",
    mode: "same-origin",
    redirect: "error",
    cache: "no-store",
    headers: {
      ...(options.body
        ? {
            "Content-Type": "application/json",
            "X-JanSetu": "1",
            ...(csrf ? { "X-CSRF-Token": csrf } : {}),
          }
        : {}),
      ...options.headers,
    },
  });
  if (r.status === 401 && path !== "login" && path !== "session")
    window.dispatchEvent(new Event("expired"));
  const result = await r.json().catch(() => ({}));
  if (!r.ok) {
    const wait = r.status === 429 ? r.headers.get("Retry-After") : "";
    throw Object.assign(
      new Error(
        wait
          ? "Too many requests. Try again in " + wait + " seconds."
          : result.detail || "Please try again",
      ),
      { status: r.status },
    );
  }
  return result;
}
export function useData(path, delay = 0) {
  const { revision } = useApp();
  const [state, set] = useState({});
  const key = path + "#" + (path === "constituency" ? 0 : revision);
  useEffect(() => {
    const ctrl = new AbortController();
    const timer = setTimeout(
      () =>
        api(path, { signal: ctrl.signal })
          .then((data) => {
            if (!ctrl.signal.aborted) set({ data, key });
          })
          .catch((e) => {
            if (!ctrl.signal.aborted) set({ error: e.message, key });
          }),
      delay,
    );
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [key]);
  return state.key === key ? state : {};
}
export function Wait({ error }) {
  const { refresh } = useApp();
  return (
    <div className="wait" role="status">
      {error ? (
        <>
          {error} <button onClick={refresh}>Retry</button>
        </>
      ) : (
        "Loading…"
      )}
    </div>
  );
}
export function Ward({ value, onChange, required = false }) {
  const { profile } = useApp();
  return (
    <select
      required={required}
      aria-label="Ward"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      <option value="">{required ? "Select ward" : "All wards"}</option>
      {profile.wards.map((w) => (
        <option key={w.id} value={w.id}>
          {w.name}
        </option>
      ))}
    </select>
  );
}
export const num = (n) => n.toLocaleString("en-IN");
export const date = (s) =>
  new Date(s.replace(" ", "T") + "Z").toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZone: "Asia/Kolkata",
  });
