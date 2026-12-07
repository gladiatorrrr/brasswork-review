// The dashboard: the four overview numbers and a few small charts.
// It only reads data the API already gives (/api/meta and the full /api/applications list)
// and counts things in the browser. Clicking a number opens the list with that filter.

import { useEffect, useState } from "react";
import { getJSON } from "./api.js";
import Icon from "./icons.jsx";
import { Avatar, DecisionBadge, ResultBadge, ReviewFlag, DECISIONS } from "./badges.jsx";

// Colours for the charts, in order (they match the gradient cards).
const CHART_COLOURS = ["var(--c-pink)", "var(--c-purple)", "var(--c-blue)", "var(--c-orange)", "var(--c-teal)", "var(--c-grey)"];

export default function DashboardPage({ meta, openList }) {
  const [rows, setRows] = useState(null);
  const [excluded, setExcluded] = useState(null);
  const [error, setError] = useState("");

  const load = () => {
    setError("");
    Promise.all([getJSON("/api/applications"), getJSON("/api/excluded")])
      .then(([list, set]) => {
        setRows(list.rows);
        setExcluded(set);
      })
      .catch((err) => setError(err.message));
  };
  useEffect(load, []);

  const { overview } = meta;
  const cards = [
    { key: "all", icon: "inbox", colour: "pink", number: overview.current, label: "Current applications", filter: {} },
    { key: "undecided", icon: "clock", colour: "purple", number: overview.undecided, label: "Not decided yet",
      filter: { decision: "undecided" } },
    { key: "review", icon: "eye", colour: "blue", number: overview.needs_review, label: "Draft says: read the original",
      filter: { review: "yes" } },
    { key: "decided", icon: "check", colour: "orange", number: overview.decided, label: "Decided",
      filter: { decision: "decided" } },
  ];

  return (
    <>
      <div className="page-head">
        <h1>Dashboard</h1>
        <p>An overview of this batch of applications. Click a number to see those applications.</p>
      </div>

      <div className="overview">
        {cards.map((card) => (
          <button key={card.key} type="button" className={`stat stat-${card.colour}`} onClick={() => openList(card.filter)}>
            <span className="stat-label">{card.label}</span>
            <span className="stat-number">{card.number}</span>
            <span className="stat-icon"><Icon name={card.icon} size={20} /></span>
            <span className="stat-link">View list <Icon name="right" size={14} /></span>
          </button>
        ))}
      </div>

      {error && (
        <div className="card notice notice-red">
          <Icon name="alert" size={18} />
          <div>
            <strong>The charts could not be loaded.</strong>
            <p>{error}</p>
            <button type="button" className="button button-ghost" onClick={load}>Try again</button>
          </div>
        </div>
      )}

      {!error && (
        <>
          <div className="dash-grid">
            <AreasCard rows={rows} areas={meta.areas} openList={openList} />
            <DecisionsCard rows={rows} />
          </div>
          <div className="dash-grid">
            <AttentionCard rows={rows} openList={openList} />
            <div className="dash-stack">
              <RulesCard rows={rows} openList={openList} />
              <SetAsideCard excluded={excluded} />
            </div>
          </div>
        </>
      )}
    </>
  );
}

// Grey placeholder blocks while the numbers load.
function Skeleton({ lines = 4 }) {
  return (
    <div className="card-body" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => <div key={i} className="skeleton" />)}
    </div>
  );
}

// --- Applications per requested area (horizontal bars) -------------------------------------

function AreasCard({ rows, areas, openList }) {
  const counts = areas.map((area) => ({
    ...area,
    count: rows ? rows.filter((row) => row.areas.includes(area.id)).length : 0,
  }));
  const max = Math.max(1, ...counts.map((area) => area.count));
  return (
    <section className="card dash-wide">
      <div className="card-head">
        <h2>Applications by area</h2>
        <span className="muted small">One application can ask for more than one area</span>
      </div>
      {!rows ? <Skeleton /> : (
        <div className="card-body bars">
          {counts.map((area, i) => (
            <button key={area.id} type="button" className="bar-row" onClick={() => openList({ area: area.id })}
              title={`Show applications for ${area.name}`}>
              <span className="bar-label">{area.name}</span>
              <span className="bar-track">
                <span className="bar-fill" style={{ width: `${(area.count / max) * 100}%`, background: CHART_COLOURS[i % CHART_COLOURS.length] }} />
              </span>
              <span className="bar-value">{area.count}</span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

// --- Staff decisions so far (donut) ------------------------------------------------------------

function DecisionsCard({ rows }) {
  const parts = [
    ...Object.entries(DECISIONS).map(([id, info]) => ({ id, label: info.short, colour: `var(--${info.tone})` })),
    { id: "undecided", label: "Not decided", colour: "var(--c-grey)" },
  ].map((part) => ({
    ...part,
    count: rows ? rows.filter((row) => (DECISIONS[row.decision] ? row.decision : "undecided") === part.id).length : 0,
  }));
  const total = rows ? rows.length : 0;
  const decided = total - parts[parts.length - 1].count;

  return (
    <section className="card">
      <div className="card-head"><h2>Decisions</h2></div>
      {!rows ? <Skeleton /> : (
        <div className="card-body">
          <Donut parts={parts} total={total} centre={`${total ? Math.round((decided / total) * 100) : 0}%`} caption="decided" />
          <ul className="legend">
            {parts.map((part) => (
              <li key={part.id}>
                <span className="legend-dot" style={{ background: part.colour }} />
                {part.label}
                <strong>{part.count}</strong>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

// A ring split into coloured parts. The circle's length is 100, so each part's
// stroke length is simply its percentage; the offset moves it past the parts before it.
function Donut({ parts, total, centre, caption }) {
  let before = 0;
  return (
    <div className="donut">
      <svg viewBox="0 0 42 42" role="img" aria-label={parts.map((p) => `${p.label}: ${p.count}`).join(", ")}>
        <circle cx="21" cy="21" r="15.915" fill="none" stroke="var(--track)" strokeWidth="5" />
        {parts.map((part) => {
          const share = total ? (part.count / total) * 100 : 0;
          const circle = (
            <circle key={part.id} cx="21" cy="21" r="15.915" fill="none" stroke={part.colour} strokeWidth="5"
              strokeDasharray={`${share} ${100 - share}`} strokeDashoffset={25 - before} />
          );
          before += share;
          return share > 0 ? circle : null;
        })}
      </svg>
      <div className="donut-centre">
        <strong>{centre}</strong>
        <span>{caption}</span>
      </div>
    </div>
  );
}

// --- Applications that deserve a closer look -------------------------------------------------

function AttentionCard({ rows, openList }) {
  // Not decided yet, and either a rule check failed / is unclear, or the draft says "read the original".
  const needsLook = rows
    ? rows.filter((row) => !DECISIONS[row.decision] && (row.needs_review || ["fail", "unclear"].includes(row.rules.overall)))
    : [];
  const open = (id) => {
    window.location.hash = `#/app/${encodeURIComponent(id)}`;
  };
  return (
    <section className="card dash-wide">
      <div className="card-head">
        <h2>Needs a closer look</h2>
        <button type="button" className="button button-ghost" onClick={() => openList({ rules: "issues", decision: "undecided" })}>
          View all <Icon name="right" size={14} />
        </button>
      </div>
      {!rows ? <Skeleton lines={5} /> : needsLook.length === 0 ? (
        <div className="empty">
          <Icon name="check" size={32} />
          <p>Nothing undecided with a failed or unclear check.</p>
          <button type="button" className="button button-ghost" onClick={() => openList({})}>Open all applications</button>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Applicant</th><th>Rule checks</th><th>Draft</th><th>Decision</th></tr></thead>
            <tbody>
              {needsLook.slice(0, 6).map((row) => (
                <tr key={row.id} className="clickable" tabIndex={0} onClick={() => open(row.id)}
                  onKeyDown={(event) => event.key === "Enter" && open(row.id)}>
                  <td>
                    <div className="applicant">
                      <Avatar name={row.name} size={32} />
                      <div>
                        <div className="applicant-name">{row.name || "(no name)"}</div>
                        <div className="muted small">{row.id}</div>
                      </div>
                    </div>
                  </td>
                  <td><ResultBadge result={row.rules.overall} /></td>
                  <td>{row.needs_review ? <ReviewFlag /> : <span className="muted">—</span>}</td>
                  <td><DecisionBadge decision={row.decision} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="card-foot muted small">Showing {Math.min(6, needsLook.length)} of {needsLook.length}</p>
        </div>
      )}
    </section>
  );
}

// --- Overall rule check result (one stacked bar) -----------------------------------------------

function RulesCard({ rows, openList }) {
  const parts = [
    { id: "pass", label: "All pass", colour: "var(--green)", filter: { rules: "pass" } },
    { id: "needs_induction", label: "Needs induction", colour: "var(--purple)", filter: { rules: "induction" } },
    { id: "unclear", label: "Unclear", colour: "var(--amber)", filter: { rules: "unclear" } },
    { id: "fail", label: "Fail", colour: "var(--red)", filter: { rules: "fail" } },
  ].map((part) => ({ ...part, count: rows ? rows.filter((row) => row.rules.overall === part.id).length : 0 }));
  const total = Math.max(1, parts.reduce((sum, part) => sum + part.count, 0));
  return (
    <section className="card">
      <div className="card-head"><h2><Icon name="shield" size={18} /> Rule checks</h2></div>
      {!rows ? <Skeleton lines={2} /> : (
        <div className="card-body">
          <div className="stacked" role="img" aria-label={parts.map((p) => `${p.label}: ${p.count}`).join(", ")}>
            {parts.map((part) => part.count > 0 && (
              <span key={part.id} style={{ width: `${(part.count / total) * 100}%`, background: part.colour }} />
            ))}
          </div>
          <ul className="legend legend-row">
            {parts.map((part) => (
              <li key={part.id}>
                <button type="button" className="legend-button" onClick={() => openList(part.filter)}>
                  <span className="legend-dot" style={{ background: part.colour }} />
                  {part.label} <strong>{part.count}</strong>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

// --- What the pipeline set aside --------------------------------------------------------------

function SetAsideCard({ excluded }) {
  return (
    <section className="card">
      <div className="card-head"><h2><Icon name="archive" size={18} /> Set aside by the pipeline</h2></div>
      {!excluded ? <Skeleton lines={2} /> : (
        <div className="card-body set-aside">
          <a href="#/excluded" className="mini-stat">
            <strong>{excluded.rejected.length}</strong>
            <span>Rejected lines</span>
          </a>
          <a href="#/excluded" className="mini-stat">
            <strong>{excluded.superseded.length}</strong>
            <span>Superseded</span>
          </a>
        </div>
      )}
    </section>
  );
}
