// The applications list: overview cards, filters and the table.
// Filtering is done by the server; this page only sends the chosen filters as query parameters.

import { useEffect, useState } from "react";
import { getJSON } from "./api.js";
import Icon from "./icons.jsx";
import { Avatar, Chips, DecisionBadge, ResultBadge, ReviewFlag, DECISIONS } from "./badges.jsx";

export const EMPTY_FILTERS = { q: "", area: "", rules: "", review: "", decision: "", channel: "" };

export default function ListPage({ meta, filters, setFilters, onRowsLoaded }) {
  const [rows, setRows] = useState(null);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState("");
  // The search box has its own state so typing feels instant; the filter follows 250 ms later.
  const [search, setSearch] = useState(filters.q);

  // Debounce: only search once the person has stopped typing for 250 ms.
  useEffect(() => {
    const timer = setTimeout(() => {
      setFilters((current) => (current.q === search ? current : { ...current, q: search }));
    }, 250);
    return () => clearTimeout(timer);
  }, [search, setFilters]);

  // Ask the server for the list whenever the filters change.
  useEffect(() => {
    let stale = false; // ignore an answer that arrives after a newer request was sent
    const params = new URLSearchParams();
    for (const [name, value] of Object.entries(filters)) {
      if (value) params.set(name, value);
    }
    getJSON(`/api/applications?${params}`)
      .then((data) => {
        if (stale) return;
        setRows(data.rows);
        setTotal(data.total);
        setError("");
        onRowsLoaded(data.rows.map((row) => row.id));
      })
      .catch((err) => !stale && setError(err.message));
    return () => {
      stale = true;
    };
  }, [filters, onRowsLoaded]);

  const setFilter = (name, value) => setFilters((current) => ({ ...current, [name]: value }));
  const activeCount = Object.values(filters).filter(Boolean).length;
  const clearFilters = () => {
    setSearch("");
    setFilters(EMPTY_FILTERS);
  };

  return (
    <>
      <div className="page-head">
        <h1>Applications</h1>
        <p className="muted">
          Read each application with its rule checks and the AI draft, then record your own decision.
        </p>
      </div>

      <OverviewCards overview={meta.overview} filters={filters} setFilters={setFilters} setSearch={setSearch} />

      <section className="card filters">
        <label className="search">
          <Icon name="search" size={18} />
          <input
            type="search"
            placeholder="Search by name or application id"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            aria-label="Search by name or application id"
          />
        </label>
        <div className="filter-row">
          <Select label="Area" value={filters.area} onChange={(v) => setFilter("area", v)}
            options={meta.areas.map((area) => [area.id, `${area.name} (${area.id})`])} />
          <Select label="Rule checks" value={filters.rules} onChange={(v) => setFilter("rules", v)}
            options={[["issues", "Any fail or unclear"], ["fail", "Any fail"], ["unclear", "Any unclear"], ["pass", "All pass"]]} />
          <Select label="Draft" value={filters.review} onChange={(v) => setFilter("review", v)}
            options={[["yes", "Says: read the original"], ["no", "No flag"]]} />
          <Select label="Decision" value={filters.decision} onChange={(v) => setFilter("decision", v)}
            options={[["undecided", "Not decided yet"], ["decided", "Decided (any)"],
              ...Object.entries(DECISIONS).map(([id, info]) => [id, info.label])]} />
          <Select label="Channel" value={filters.channel} onChange={(v) => setFilter("channel", v)}
            options={meta.channels.map((channel) => [channel, channel])} />
          {activeCount > 0 && (
            <button type="button" className="button button-ghost" onClick={clearFilters}>
              <Icon name="x" size={14} />
              Clear {activeCount} {activeCount === 1 ? "filter" : "filters"}
            </button>
          )}
        </div>
      </section>

      {error && <div className="card notice notice-red"><Icon name="alert" size={18} /> {error}</div>}

      <section className="card list-card">
        <div className="card-head">
          <h2>{rows ? `${rows.length} of ${total} applications` : "Loading…"}</h2>
        </div>
        {rows && rows.length === 0 ? (
          <div className="empty">
            <Icon name="inbox" size={36} />
            <p>No applications match these filters.</p>
            <button type="button" className="button button-ghost" onClick={clearFilters}>Clear filters</button>
          </div>
        ) : (
          rows && <ApplicationsTable rows={rows} />
        )}
      </section>
    </>
  );
}

// --- The four clickable numbers at the top ------------------------------------------

function OverviewCards({ overview, filters, setFilters, setSearch }) {
  const noFilters = Object.values(filters).every((value) => !value);
  const cards = [
    { key: "all", icon: "inbox", tone: "indigo", number: overview.current, label: "Current applications",
      active: noFilters, apply: {} },
    { key: "undecided", icon: "clock", tone: "sky", number: overview.undecided, label: "Not decided yet",
      active: filters.decision === "undecided", apply: { decision: "undecided" } },
    { key: "review", icon: "eye", tone: "amber", number: overview.needs_review, label: "Draft says: read the original",
      active: filters.review === "yes", apply: { review: "yes" } },
    { key: "decided", icon: "check", tone: "green", number: overview.decided, label: "Decided",
      active: filters.decision === "decided", apply: { decision: "decided" } },
  ];

  const click = (card) => {
    setSearch("");
    // Clicking the active card again clears it; otherwise show just that card's filter.
    setFilters(card.active ? EMPTY_FILTERS : { ...EMPTY_FILTERS, ...card.apply });
  };

  return (
    <div className="overview">
      {cards.map((card) => (
        <button key={card.key} type="button" className={`card stat ${card.active ? "active" : ""}`}
          onClick={() => click(card)} aria-pressed={card.active}>
          <span className={`stat-icon tone-${card.tone}`}><Icon name={card.icon} size={20} /></span>
          <span className="stat-number">{card.number}</span>
          <span className="stat-label">{card.label}</span>
        </button>
      ))}
    </div>
  );
}

function Select({ label, value, onChange, options }) {
  return (
    <label className={`select ${value ? "selected" : ""}`}>
      <span className="select-label">{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">All</option>
        {options.map(([optionValue, optionLabel]) => (
          <option key={optionValue} value={optionValue}>{optionLabel}</option>
        ))}
      </select>
    </label>
  );
}

// --- The table ----------------------------------------------------------------------

function ApplicationsTable({ rows }) {
  const open = (id) => {
    window.location.hash = `#/app/${encodeURIComponent(id)}`;
  };
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>Applicant</th>
            <th>Areas</th>
            <th>Rule checks</th>
            <th>Draft</th>
            <th>Decision</th>
            <th aria-label="Open"></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="clickable" tabIndex={0} onClick={() => open(row.id)}
              onKeyDown={(event) => event.key === "Enter" && open(row.id)}>
              <td>
                <div className="applicant">
                  <Avatar name={row.name} />
                  <div>
                    <div className="applicant-name">{row.name || "(no name)"}</div>
                    <div className="muted small">{row.id}{row.channel ? ` · ${row.channel}` : ""}</div>
                  </div>
                </div>
              </td>
              <td><Chips items={row.areas} /></td>
              <td><RuleCell rules={row.rules} /></td>
              <td>
                <div className="draft-cell">
                  <Chips items={row.tags} tone="chip-indigo" />
                  {row.needs_review && <ReviewFlag />}
                </div>
              </td>
              <td><DecisionBadge decision={row.decision} /></td>
              <td className="chevron"><Icon name="right" size={18} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RuleCell({ rules }) {
  const { counts } = rules;
  return (
    <div className="rule-cell">
      <ResultBadge result={rules.overall} />
      <span className="rule-counts" title="Not counting the induction check: no induction on record just means one needs booking">
        <span className="text-green" title={`${counts.pass} passed`}>{counts.pass}✓</span>
        <span className="text-red" title={`${counts.fail} failed`}>{counts.fail}✗</span>
        <span className="text-amber" title={`${counts.unclear} unclear`}>{counts.unclear}?</span>
      </span>
    </div>
  );
}
