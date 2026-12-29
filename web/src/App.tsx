import { useCallback, useEffect, useState } from "react";
import { api, Summary } from "./api";
import Overview from "./pages/Overview";
import Devices from "./pages/Devices";
import Faults from "./pages/Faults";
import Findings from "./pages/Findings";
import Reports from "./pages/Reports";

export type Page = "overview" | "devices" | "faults" | "findings" | "reports";

const PAGES: { id: Page; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "devices", label: "Devices" },
  { id: "faults", label: "Faults" },
  { id: "findings", label: "Findings" },
  { id: "reports", label: "Reports" },
];

const isPage = (value: string): value is Page => PAGES.some((item) => item.id === value);

export default function App() {
  // The hash is the route, so a page can be linked to and the back button works.
  const [page, setPage] = useState<Page>(() => {
    const initial = window.location.hash.replace("#", "");
    return isPage(initial) ? initial : "overview";
  });
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    api
      .summary()
      .then((value) => {
        setSummary(value);
        setError(null);
      })
      .catch((problem) => setError(String(problem)));
  }, []);

  useEffect(() => {
    window.location.hash = page;
    refresh();
  }, [refresh, page]);

  useEffect(() => {
    const onHash = () => {
      const next = window.location.hash.replace("#", "");
      if (isPage(next)) setPage(next);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const badgeFor = (id: Page) => {
    if (!summary) return null;
    if (id === "devices") return summary.devices;
    if (id === "faults") return summary.open_faults;
    if (id === "findings") return summary.open_findings;
    return null;
  };

  return (
    <div className="app">
      <aside className="rail">
        <div className="brand">
          <h1>Manara</h1>
          <p>Device fleet</p>
        </div>
        <nav className="nav">
          {PAGES.map((item) => {
            const count = badgeFor(item.id);
            return (
              <button
                key={item.id}
                className={page === item.id ? "active" : ""}
                onClick={() => setPage(item.id)}
              >
                <span>{item.label}</span>
                {count !== null && count !== undefined && (
                  <span className={"count" + (count > 0 && item.id !== "devices" ? " alert" : "")}>
                    {count}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
        <div className="rail-foot">
          {summary?.last_scan
            ? `Last scan ${summary.last_scan.mode}`
            : "No scan yet"}
        </div>
      </aside>

      <main className="main">
        {error && <div className="panel panel-body">Cannot reach the API: {error}</div>}
        {page === "overview" && <Overview summary={summary} onChange={refresh} go={setPage} />}
        {page === "devices" && <Devices onChange={refresh} />}
        {page === "faults" && <Faults onChange={refresh} />}
        {page === "findings" && <Findings onChange={refresh} />}
        {page === "reports" && <Reports />}
      </main>
    </div>
  );
}
