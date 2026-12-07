// The app shell: sidebar, top bar, routing by URL hash, and the state shared between pages.
//
// Routes (the part after # in the address):
//   #/              the dashboard (overview numbers and charts)
//   #/applications  the applications list
//   #/app/<id>      one application
//   #/excluded      rejected lines and superseded applications
// Using the hash means the browser's back button and refresh just work, with no router library.

import { useCallback, useEffect, useState } from "react";
import { getJSON } from "./api.js";
import Icon from "./icons.jsx";
import DashboardPage from "./DashboardPage.jsx";
import ListPage, { EMPTY_FILTERS } from "./ListPage.jsx";
import DetailPage from "./DetailPage.jsx";
import ExcludedPage from "./ExcludedPage.jsx";

function readRoute() {
  const hash = window.location.hash.replace(/^#/, "") || "/";
  if (hash.startsWith("/app/")) {
    return { page: "detail", id: decodeURIComponent(hash.slice("/app/".length)) };
  }
  if (hash === "/applications") return { page: "list" };
  if (hash === "/excluded") return { page: "excluded" };
  return { page: "dashboard" };
}

export default function App() {
  const [route, setRoute] = useState(readRoute);
  const [meta, setMeta] = useState(null);
  const [metaError, setMetaError] = useState("");
  // Kept here (not in ListPage) so they survive opening an application and coming back,
  // and so the dashboard cards can open the list with a filter already chosen.
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  // The ids the list is showing, in order, so the detail page can go to previous / next.
  // null until the list has loaded once (the detail page was opened directly).
  const [visibleIds, setVisibleIds] = useState(null);
  // On phones the sidebar is hidden until the menu button opens it.
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const onHashChange = () => {
      setRoute(readRoute());
      setMenuOpen(false);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  // Escape closes the phone menu.
  useEffect(() => {
    if (!menuOpen) return undefined;
    const onKey = (event) => event.key === "Escape" && setMenuOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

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

  // Light or dark colours. styles.css swaps the colour values when <html data-theme="dark">.
  // The choice is remembered in the browser; light is the default.
  const [theme, setTheme] = useState(() => localStorage.getItem("theme") || "light");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("theme", theme);
  }, [theme]);
  const nextTheme = theme === "dark" ? "light" : "dark";

  // Used by the dashboard cards: show the list with just this filter.
  const openList = (filter) => {
    setFilters({ ...EMPTY_FILTERS, ...filter });
    window.location.hash = "#/applications";
  };

  let content;
  if (metaError) {
    content = (
      <div className="card notice notice-red">
        <Icon name="alert" size={20} />
        <div>
          <strong>The app can't load its data.</strong>
          <p>{metaError}</p>
          <button type="button" className="button button-ghost" onClick={refreshMeta}>Try again</button>
        </div>
      </div>
    );
  } else if (!meta) {
    content = <p className="muted loading">Loading…</p>;
  } else if (route.page === "detail") {
    content = <DetailPage key={route.id} id={route.id} visibleIds={visibleIds} onDecision={refreshMeta} />;
  } else if (route.page === "excluded") {
    content = <ExcludedPage />;
  } else if (route.page === "list") {
    content = <ListPage meta={meta} filters={filters} setFilters={setFilters} onRowsLoaded={setVisibleIds} />;
  } else {
    content = <DashboardPage meta={meta} openList={openList} />;
  }

  // Sidebar links. The detail page belongs to "Applications".
  const activePage = route.page === "detail" ? "list" : route.page;
  const nav = [
    { page: "dashboard", href: "#/", label: "Dashboard", icon: "grid" },
    { page: "list", href: "#/applications", label: "Applications", icon: "inbox",
      count: meta ? meta.overview.current : null },
    { page: "excluded", href: "#/excluded", label: "Rejected & superseded", icon: "archive",
      count: meta ? meta.rejected_count + meta.superseded_count : null },
  ];
  const pageTitle = route.page === "detail" ? "Application" : nav.find((item) => item.page === activePage).label;

  return (
    <div className="shell">
      <aside className={`sidebar ${menuOpen ? "open" : ""}`}>
        <a className="brand" href="#/">
          <span className="brand-mark">B</span>
          <span>
            <span className="brand-name">Brasswork</span>
            <span className="brand-sub">Makerspace review</span>
          </span>
        </a>
        <nav className="nav" aria-label="Main">
          <span className="nav-heading">Menu</span>
          {nav.map((item) => (
            <a key={item.page} href={item.href} className={`nav-link ${activePage === item.page ? "active" : ""}`}
              aria-current={activePage === item.page ? "page" : undefined}>
              <Icon name={item.icon} size={18} />
              <span className="nav-label">{item.label}</span>
              {item.count !== null && item.count !== undefined && <span className="count">{item.count}</span>}
            </a>
          ))}
        </nav>
        <p className="sidebar-foot">The model drafts.<br />A person decides.</p>
      </aside>
      {/* Dark layer behind the open phone menu; clicking it closes the menu. */}
      {menuOpen && <div className="backdrop" onClick={() => setMenuOpen(false)} aria-hidden="true" />}

      <div className="main">
        <header className="topbar">
          <button type="button" className="button button-ghost icon-button menu-button"
            onClick={() => setMenuOpen(true)} aria-label="Open menu">
            <Icon name="menu" size={18} />
          </button>
          <span className="topbar-title">{pageTitle}</span>
          <div className="topbar-right">
            {meta && <ModelChip meta={meta} />}
            <button
              type="button"
              className="button button-ghost icon-button"
              onClick={() => setTheme(nextTheme)}
              aria-label={`Switch to ${nextTheme} mode`}
              title={`Switch to ${nextTheme} mode`}
            >
              <Icon name={theme === "dark" ? "sun" : "moon"} size={16} />
            </button>
            <a className="button button-primary" href="/export/decisions.csv" aria-label="Export decisions.csv"
              title="Download the latest decision for every application">
              <Icon name="download" size={16} />
              <span className="hide-small">Export decisions.csv</span>
            </a>
          </div>
        </header>
        <main className="page">{content}</main>
      </div>
    </div>
  );
}

// Which drafter wrote the drafts, e.g. "Drafts: qwen/qwen3.8-27b" or "Drafts: offline".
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
