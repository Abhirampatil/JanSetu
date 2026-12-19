import React, { useState } from "react";
import {
  Users,
  MapPin,
  Radio,
  Files,
  CheckCircle2,
  Clock3,
  ChevronRight,
  ArrowRight,
  Download,
  Landmark,
} from "lucide-react";
import { useApp, useData, Wait, Ward, num } from "./core";

export function Skyline() {
  return (
    <svg aria-hidden="true" className="sky" viewBox="0 0 530 170">
      <circle cx="350" cy="108" r="94" fill="#ffc77c" />
      <path
        fill="#696ba8"
        d="M0 170L130 81L183 106L259 64L356 115L474 55L530 84V170Z"
      />
      <path
        fill="#414780"
        d="M20 170L111 114L166 131L242 92L364 153L491 91L530 110V170Z"
      />
      <g stroke="#ffe4ac" strokeWidth="1.5" fill="none">
        <path d="M200 42q6 -1 10 5q4 -7 10 -7M230 30q4 0 7 4q4 -5 8 -5M452 40q5 0 10 5q6 -7 11 -6" />
      </g>
      <g
        fill="#222950"
        stroke="#b7b9e4"
        strokeWidth="1.2"
        strokeLinejoin="round"
      >
        <path d="M80 170V127H530V170M80 135H530" />
        {Array.from({ length: 30 }, (_, i) => (
          <path key={i} d={`M${86 + i * 15} 127v-7q4 -6 8 0v7`} />
        ))}
        {[144, 478].map((x) => (
          <g key={x} transform={"translate(" + x + " 0)"}>
            <path d="M-30 172V117L-34 110V103H34V110L30 117V172M-34 110H34M-30 118H30" />
            {[-24, -10, 4, 18].map((v) => (
              <path key={v} d={`M${v} 103v-8q4 -7 8 0v8m-5 27v10`} />
            ))}
          </g>
        ))}
        <path d="M230 172V98H392V172M224 98H398L382 88H240ZM249 88V67H373V88ZM237 67H385L362 54H260ZM311 54V17" />
        <path
          fill="#ff9d58"
          stroke="none"
          d="M312 17l33 5l-14 3l12 6l-31 -2Z"
        />
        {Array.from({ length: 10 }, (_, i) => (
          <rect
            key={i}
            x={256 + i * 11.5}
            y="72"
            width="6"
            height="12"
            rx="3"
            fill="#ffd594"
          />
        ))}
        <path d="M279 172V108H343V172M287 172V140Q288 124 311 116Q334 124 335 140V172M311 116V172M230 106H392" />
        {[246, 264, 358, 376].map((x) => (
          <path key={x} d={`M${x - 4} 138v-15q4 -10 8 0v15Z`} />
        ))}
      </g>
    </svg>
  );
}
function Cards({ a }) {
  return (
    <section className="cards">
      {[
        [
          Radio,
          "Voter outreach",
          a.outreach + "%",
          num(a.wards.reduce((s, w) => s + w.reached, 0)) + " voters reached",
          "blue",
        ],
        [
          Files,
          "Grievances",
          a.total,
          a.wards.length +
            " ward" +
            (a.wards.length === 1 ? "" : "s") +
            " covered",
          "purple",
        ],
        [
          CheckCircle2,
          "Resolved",
          a.resolved,
          a.resolution + "% resolution rate",
          "green",
        ],
        [Clock3, "Pending", a.pending, "Awaiting action", "orange"],
      ].map(([Icon, label, val, sub, c]) => (
        <article key={label}>
          <span className={"icon " + c}>
            <Icon size={20} />
          </span>
          {label}
          <strong>{val}</strong>
          <small>{sub}</small>
        </article>
      ))}
    </section>
  );
}
function Issues({ a }) {
  return (
    <article>
      <h2>Top issues</h2>
      <small>By grievance count · All statuses</small>
      {Object.entries(a.issues).map(([name, n]) => (
        <div key={name} className="issue">
          <div className="row">
            {name}
            <b>{n}</b>
          </div>
          <div className="track">
            <div
              style={{
                width: (n / Math.max(...Object.values(a.issues))) * 100 + "%",
              }}
            />
          </div>
        </div>
      ))}
    </article>
  );
}
function Sentiment({ a }) {
  return (
    <article>
      <h2>Citizen sentiment</h2>
      <small>Recorded at intake</small>
      <div className="stack">
        {Object.entries(a.sentiment).map(([k, v]) => (
          <div key={k} className={k} style={{ width: v + "%" }} />
        ))}
      </div>
      {Object.entries(a.sentiment).map(([k, v]) => (
        <p key={k} className="row">
          <span>
            <i className={k} />
            {k}
          </span>
          <b>{v}%</b>
        </p>
      ))}
    </article>
  );
}
function download(a) {
  const text = [
    "Ward,Voters,Booths,Reached,Outreach %,Pending,Resolved,Top issue",
    ...a.wards.map((w) =>
      [
        w.name,
        w.voters,
        w.booths,
        w.reached,
        w.outreach,
        w.pending,
        w.resolved,
        Object.keys(w.issues)[0],
      ].join(","),
    ),
  ].join("\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  link.download = "Shivajinagar-wards.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
export default function Dashboard({ report }) {
  const { profile: p, go } = useApp();
  const [ward, setWard] = useState("");
  const [sort, setSort] = useState("Pending");
  const { data: a, error } = useData(
    "analytics" + (ward ? "?ward=" + ward : ""),
  );
  return (
    <>
      {report ? (
        <div className="title">
          <h1>Analytics report</h1>
          <div className="tools">
            <Ward value={ward} onChange={setWard} />
            <button disabled={!a} onClick={() => download(a)}>
              <Download /> Export CSV
            </button>
          </div>
        </div>
      ) : (
        <section className="hero">
          <Skyline />
          <div>
            <span className="eyebrow">
              <MapPin size={15} />
              {p.constituency} · {p.city}
            </span>
            <h1>{p.leader}</h1>
            <div className="tools">
              <span>
                <Users /> {num(p.voters)} voters
              </span>
              <span>
                <Landmark /> {p.booths} booths
              </span>
              <span>{p.wards.length} wards</span>
            </div>
          </div>
        </section>
      )}
      {!a ? (
        <Wait error={error} />
      ) : (
        <>
          <Cards a={a} />
          {report && (
            <div className="three">
              <Issues a={a} />
              <Sentiment a={a} />
              <article>
                <h2>Resolution rate</h2>
                <div className="ring" style={{ "--rate": a.resolution + "%" }}>
                  <strong>{a.resolution}%</strong>
                </div>
                <div className="row">
                  {a.resolved} resolved <span>{a.pending} pending</span>
                </div>
              </article>
            </div>
          )}
          <section className={report ? "" : "columns"}>
            <article className="breakdown">
              <div className="row">
                <h2>Ward breakdown</h2>
                <select
                  value={sort}
                  aria-label="Sort wards"
                  onChange={(e) => setSort(e.target.value)}
                >
                  {["Pending", "Outreach", "Total", "Name"].map((k) => (
                    <option key={k} value={k}>
                      Sort by {k.toLowerCase()}
                    </option>
                  ))}
                </select>
              </div>
              <table>
                <thead>
                  <tr>
                    <th>Ward</th>
                    <th>Outreach</th>
                    <th>Pending</th>
                    <th>Resolved</th>
                    <th>Top issue</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {[...a.wards]
                    .sort((l, r) =>
                      sort === "Name"
                        ? l.name.localeCompare(r.name)
                        : r[sort.toLowerCase()] - l[sort.toLowerCase()],
                    )
                    .map((w) => (
                      <tr
                        className="click"
                        key={w.id}
                        onClick={() => go("Grievances", w.id)}
                      >
                        <td>
                          <button className="plain">{w.name}</button>
                          <small>
                            {num(w.voters)} voters · {w.booths} booths
                          </small>
                        </td>
                        <td>
                          <span className="bar">
                            <span style={{ width: w.outreach + "%" }} />
                          </span>
                          {w.outreach}%
                        </td>
                        <td>
                          <b className="amber">{w.pending}</b>
                        </td>
                        <td>{w.resolved}</td>
                        <td>{Object.keys(w.issues)[0]}</td>
                        <td>
                          <ChevronRight />
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </article>
            {!report && (
              <aside>
                <Issues a={a} />
                <Sentiment a={a} />
                <button onClick={() => go("Reports")}>
                  View full report <ArrowRight />
                </button>
              </aside>
            )}
          </section>
        </>
      )}
    </>
  );
}
