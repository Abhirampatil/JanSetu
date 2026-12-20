// Test-only entry point. esbuild bundles this in memory, never into dist/.
import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import { Context, Wait } from "../frontend/src/core";
import Dashboard from "../frontend/src/Dashboard";
import Tracker, { Add } from "../frontend/src/Tracker";

function Harness() {
  const [revision, bump] = useState(0);
  const [selection, select] = useState("");
  const query = new URLSearchParams(location.search);
  const context = {
    revision,
    refresh: () => bump((n) => n + 1),
    initialWard: "",
    setWard: () => {},
    write: query.has("write"),
    profile: { wards: [{ id: 2, name: "Test Ward" }] },
    go: (tab, ward) => select(tab + "/" + ward),
  };
  const view = {
    report: <Dashboard report />,
    tracker: <Tracker />,
    add: <Add close={() => {}} />,
    wait: <Wait error={query.get("error")} />,
  }[query.get("view")];
  return (
    <Context.Provider value={context}>
      {view}
      <output data-testid="navigation">{selection}</output>
    </Context.Provider>
  );
}

createRoot(document.getElementById("root")).render(<Harness />);
