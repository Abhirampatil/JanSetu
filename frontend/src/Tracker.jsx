import React, { useEffect, useState, useRef } from "react";
import {
  Search,
  ChevronLeft,
  ChevronRight,
  X,
  Check,
  RotateCcw,
  Save,
} from "lucide-react";
import * as vault from "./drafts";
import { api, useApp, useData, Wait, Ward, date } from "./core";

export function Dialog({ title, close, children }) {
  const ref = useRef();
  useEffect(() => {
    ref.current.showModal();
    return () => ref.current?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      aria-label={title}
    >
      <div className="row">
        <h2>{title}</h2>
        <button className="plain" aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
const blank = {
  citizen: "",
  mobile: "",
  ward_id: "",
  category: "",
  sentiment: "",
  notes: "",
};
function uuid() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}
export function Add({ close }) {
  const { go, refresh, initialWard } = useApp();
  const [saved, restored] = useState(false);
  const [ready, setReady] = useState(false);
  const [saving, setSaving] = useState(false);
  const latest = useRef(0);
  const [draft, set] = useState(() => ({
    ...blank,
    ward_id: initialWard,
    key: uuid(),
  }));
  const [busy, loading] = useState(false),
    [err, error] = useState(""),
    [receipt, done] = useState(null),
    [safe, safeSet] = useState(true);
  useEffect(() => {
    let active = true;
    vault.recover().then(({ draft, safe }) => {
      if (!active) return;
      if (draft) {
        set(draft);
        restored(true);
      }
      safeSet(safe);
      setReady(true);
    });
    return () => {
      active = false;
    };
  }, []);
  function edit(k, v) {
    const d = {
      ...draft,
      [k]: v,
      key: draft.sent ? uuid() : draft.key,
      sent: false,
    };
    persist(d);
  }
  async function persist(d) {
    const seq = ++latest.current;
    set(d);
    setSaving(true);
    const ok = await vault.save(d);
    if (latest.current === seq) {
      safeSet(ok);
      setSaving(false);
    }
  }
  const props = (k) => ({
    required: true,
    value: draft[k],
    onChange: (e) => edit(k, e.target.value),
  });
  async function submit(e) {
    e.preventDefault();
    if (busy || !ready) return;
    loading(true);
    error("");
    if (!receipt) await persist({ ...draft, sent: true });
    const { key, sent, ...data } = draft;
    try {
      const item = await api("grievances", {
        method: "POST",
        headers: { "Idempotency-Key": key },
        body: JSON.stringify({ ...data, ward_id: Number(data.ward_id) }),
      });
      done({ id: item.id, replayed: !!receipt && receipt.id === item.id });
      vault.discard();
      refresh();
    } catch (e) {
      error(e.message);
    } finally {
      loading(false);
    }
  }
  function discard() {
    vault.discard();
    close();
  }
  return (
    <Dialog
      title={receipt ? "Grievance logged" : "Add grievance"}
      close={() => !busy && close()}
    >
      {receipt ? (
        <div className="receipt">
          <Check />
          <h2>
            Case #{receipt.id} · {draft.citizen}
          </h2>
          <p role="status">
            {receipt.replayed
              ? "Same case returned. No duplicate created."
              : "Saved. You can repeat this request to verify retry protection."}
          </p>
          <div className="tools">
            <button disabled={busy} onClick={submit}>
              <RotateCcw />
              Replay request
            </button>
            <button
              className="primary"
              onClick={() => {
                go("Grievances");
                close();
              }}
            >
              View tracker
            </button>
          </div>
        </div>
      ) : (
        <form onSubmit={submit} autoComplete="off">
          <p className="hint">
            <Save />
            <span role="status">
              {!ready
                ? "Checking draft…"
                : saving
                  ? "Encrypting…"
                  : !safe
                    ? "Draft recovery unavailable. Keep this form open."
                    : saved
                      ? "Draft restored · Clears at sign-out or session expiry"
                      : "Encrypted draft · Clears at sign-out or session expiry"}
            </span>
          </p>
          <fieldset disabled={busy || !ready}>
            <label>
              Citizen name
              <input
                {...props("citizen")}
                minLength="2"
                maxLength="80"
                placeholder="Full name"
              />
            </label>
            <label>
              Mobile number
              <input
                {...props("mobile")}
                inputMode="numeric"
                pattern="[0-9]{10}"
                maxLength="10"
                placeholder="10 digits"
              />
            </label>
            <label>
              Ward
              <Ward
                required
                value={draft.ward_id}
                onChange={(v) => edit("ward_id", v)}
              />
            </label>
            <label>
              Issue category
              <select {...props("category")}>
                <option value="">Select category</option>
                {[
                  "Water supply",
                  "Roads",
                  "Sanitation",
                  "Streetlights",
                  "Drainage",
                  "Transport",
                  "Other",
                ].map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
            <label className="wide">
              Sentiment
              <select {...props("sentiment")}>
                <option value="">Select sentiment</option>
                {["Positive", "Neutral", "Negative"].map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
            <label className="wide">
              Notes
              <textarea
                {...props("notes")}
                minLength="5"
                maxLength="1000"
                placeholder="Describe the issue and location"
                rows="4"
              />
            </label>
          </fieldset>
          <div className="row">
            <button type="button" disabled={busy} onClick={discard}>
              Discard draft
            </button>
            <button disabled={busy || !ready} className="primary">
              {busy ? "Saving…" : "Save grievance"}
            </button>
          </div>
        </form>
      )}
      {err && <p role="alert">{err}</p>}
    </Dialog>
  );
}
function History({ row, close }) {
  const { data, error } = useData("grievances/" + row.id + "/history");
  return (
    <Dialog title={"Case #" + row.id} close={close}>
      <h3>
        {row.citizen} · •••• {row.mobile.slice(-4)}
      </h3>
      <small>
        {row.ward} · {row.category} · {row.sentiment}
      </small>
      {row.notes && <p className="notes">{row.notes}</p>}
      <h3>Activity · IST</h3>
      {data ? (
        data.map((item, i) => (
          <p className="row" key={i}>
            <b>{item.status}</b>
            {item.username} · {date(item.at)}
          </p>
        ))
      ) : (
        <Wait error={error} />
      )}
    </Dialog>
  );
}
export default function Tracker() {
  const { initialWard, write, refresh, setWard } = useApp();
  const [filters, set] = useState({
    q: "",
    ward: initialWard,
    status: "",
    page: 1,
    size: 8,
  });
  const [selected, select] = useState(null),
    [busy, loading] = useState(null),
    [err, error] = useState("");
  const { q, ward, status, page, size } = filters;
  const params = new URLSearchParams(
    Object.entries(filters).filter(([k, v]) => v !== ""),
  );
  const { data, error: failure } = useData("grievances?" + params, q ? 240 : 0);
  const filter = (f) => {
    if ("ward" in f) setWard(f.ward);
    set({ ...filters, page: 1, ...f });
  };
  useEffect(() => {
    if (data && !data.items.length && page > 1) filter({ page: page - 1 });
  }, [data]);
  async function toggle(row) {
    loading(row.id);
    error("");
    try {
      await api("grievances/" + row.id + "/status", {
        method: "PATCH",
        body: JSON.stringify({
          version: row.version,
          status: row.status === "Resolved" ? "Pending" : "Resolved",
        }),
      });
      refresh();
    } catch (e) {
      error(e.message);
      refresh();
    } finally {
      loading(null);
    }
  }
  return (
    <>
      <div className="title">
        <h1>Grievances</h1>
        <button onClick={refresh}>
          <RotateCcw />
          Refresh
        </button>
      </div>
      <article className="tracker">
        <div className="tools filters">
          <label>
            <Search />
            <input
              type="search"
              aria-label="Search"
              placeholder="Search citizen or ward"
              maxLength="100"
              value={q}
              onChange={(e) => filter({ q: e.target.value })}
            />
          </label>
          <Ward value={ward} onChange={(ward) => filter({ ward })} />
          <select
            aria-label="Status"
            value={status}
            onChange={(e) => filter({ status: e.target.value })}
          >
            <option value="">All statuses</option>
            <option>Pending</option>
            <option>Resolved</option>
          </select>
          <button
            className="plain"
            onClick={() => filter({ ward: "", status: "", q: "" })}
          >
            Clear
          </button>
        </div>
        {err && <p role="alert">{err}</p>}
        {!data ? (
          <Wait error={failure} />
        ) : !data.total ? (
          <div className="wait">
            No matching grievances. Try clearing your filters.
          </div>
        ) : (
          <>
            <table>
              <thead>
                <tr>
                  {[
                    "Citizen",
                    "Ward",
                    "Issue",
                    "Sentiment",
                    "Logged · IST",
                    "Status",
                    write ? "Action" : "",
                  ].map((k) => (
                    <th key={k}>{k}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.items.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <button className="plain link" onClick={() => select(r)}>
                        {r.citizen}
                      </button>
                      <small>
                        #{r.id} · •••• {r.mobile.slice(-4)}
                      </small>
                    </td>
                    <td>{r.ward}</td>
                    <td>{r.category}</td>
                    <td>
                      <i className={r.sentiment} />
                      {r.sentiment}
                    </td>
                    <td>{date(r.created)}</td>
                    <td>
                      <span
                        className={
                          r.status === "Resolved"
                            ? "badge green"
                            : "badge orange"
                        }
                      >
                        {r.status}
                      </span>
                    </td>
                    <td>
                      {write && (
                        <button
                          disabled={busy !== null}
                          onClick={() => toggle(r)}
                        >
                          {busy === r.id
                            ? "Saving…"
                            : r.status === "Resolved"
                              ? "Reopen"
                              : "Resolve"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="row pages">
              <small>
                {(page - 1) * size + 1}–{Math.min(page * size, data.total)} of{" "}
                {data.total} cases
              </small>
              <div className="tools">
                <button
                  aria-label="Previous"
                  disabled={page === 1}
                  onClick={() => filter({ page: page - 1 })}
                >
                  <ChevronLeft />
                </button>
                {page}
                <button
                  aria-label="Next"
                  disabled={page * size >= data.total}
                  onClick={() => filter({ page: page + 1 })}
                >
                  <ChevronRight />
                </button>
              </div>
            </div>
          </>
        )}
      </article>
      {selected && <History row={selected} close={() => select(null)} />}
    </>
  );
}
