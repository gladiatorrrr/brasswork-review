// The app shell: top bar, routing by URL hash, and the state shared between pages.
//
// Routes (the part after # in the address):
//   #/            the applications list
//   #/app/<id>    one application
//   #/excluded    rejected lines and superseded applications
// Using the hash means the browser's back button and refresh just work, with no router library.

import { useCallback, useEffect, useState } from "react";
import { getJSON } from "./api.js";
import Icon from "./icons.jsx";
import ListPage, { EMPTY_FILTERS } from "./ListPage.jsx";
import DetailPage from "./DetailPage.jsx";
import ExcludedPage from "./ExcludedPage.jsx";

function readRoute() {
  const hash = window.location.hash.replace(/^#/, "") || "/";
  if (hash.startsWith("/app/")) {
    return { page: "detail", id: decodeURIComponent(hash.slice("/app/".length)) };
  }
  if (hash === "/excluded") return { page: "excluded" };
  return { page: "list" };
}

export default function App() {
  const [route, setRoute] = useState(readRoute);
  const [meta, setMeta] = useState(null);
  const [metaError, setMetaError] = useState("");
  // Kept here (not in ListPage) so they survive opening an application and coming back.
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  // The ids the list is showing, in order, so the detail page can go to previous / next.
  // null until the list has loaded once (the detail page was opened directly).
  const [visibleIds, setVisibleIds] = useState(null);

  useEffect(() => {
    const onHashChange = () => {
      setRoute(readRoute());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  // Counts change when a decision is recorded, so pages can ask for fresh numbers.
  const refreshMeta = useCallback(() => {
    getJSON("/api/meta")
      .then((data) => {
        setMeta(data);
        setMetaError("");
      })
      .catch((error) => setMetaError(error.message));
  }, []);

  useEffect(refreshMeta, [refreshMeta]);

  let content;
  if (metaError) {
    content = (
      <div className="card notice notice-red">
        <Icon name="alert" size={20} />
        <div>
          <strong>The app can't load its data.</strong>
          <p>{metaError}</p>
        </div>
      </div>
    );
  } else if (!meta) {
    content = <p className="muted loading">Loading…</p>;
  } else if (route.page === "detail") {
    content = <DetailPage key={route.id} id={route.id} visibleIds={visibleIds} onDecision={refreshMeta} />;
  } else if (route.page === "excluded") {
    content = <ExcludedPage />;
  } else {
    content = <ListPage meta={meta} filters={filters} setFilters={setFilters} onRowsLoaded={setVisibleIds} />;
  }

  const excludedCount = meta ? meta.rejected_count + meta.superseded_count : 0;
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <a className="brand" href="#/">
            <span className="brand-mark">B</span>
            <span>
              <span className="brand-name">Brasswork review</span>
              <span className="brand-sub">Makerspace applications</span>
            </span>
          </a>
          <nav className="tabs">
            <a className={`tab ${route.page !== "excluded" ? "active" : ""}`} href="#/">
              Applications {meta && <span className="count">{meta.overview.current}</span>}
            </a>
            <a className={`tab ${route.page === "excluded" ? "active" : ""}`} href="#/excluded">
              Rejected &amp; superseded {meta && <span className="count">{excludedCount}</span>}
            </a>
          </nav>
          <div className="topbar-right">
            {meta && <ModelChip meta={meta} />}
            <a className="button button-primary" href="/export/decisions.csv">
              <Icon name="download" size={16} />
              Export decisions.csv
            </a>
          </div>
        </div>
      </header>
      <main className="page">{content}</main>
      <footer className="footer">The model drafts. A person decides.</footer>
    </>
  );
}

// Which drafter wrote the drafts, e.g. "Drafts: gemini-3-flash-preview" or "Drafts: offline".
function ModelChip({ meta }) {
  const sources = Object.entries(meta.drafted_by);
  const title = sources.map(([source, count]) => `${source}: ${count}`).join(", ");
  const label = meta.models.length > 0 ? meta.models.join(", ") : "offline keyword rules";
  const someOffline = meta.models.length > 0 && meta.drafted_by.offline;
  return (
    <span className="model-chip" title={`Drafts written by ${title}`}>
      <Icon name="sparkles" size={14} />
      Drafts: {label}
      {someOffline ? ` (+${meta.drafted_by.offline} offline)` : ""}
    </span>
  );
}
