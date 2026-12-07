// One application: the application itself, its rule checks, the AI draft (read-only)
// and the staff decision form with its history.
//
// The draft and the decision are kept apart on purpose: the draft is a suggestion,
// the decision is made by the person using this page.

import { useEffect, useState } from "react";
import { getJSON, postJSON } from "./api.js";
import Icon from "./icons.jsx";
import { Avatar, Chips, DecisionBadge, ResultBadge, DECISIONS } from "./badges.jsx";

const CHECK_LABELS = {
  area_open: "Area open",
  age: "Age",
  induction: "Induction on record",
  availability: "Availability",
};

// Show any value as text. JSX would refuse to render an object, and the draft file
// could in principle hold an unexpected shape.
function text(value) {
  if (value === null || value === undefined) return "";
  return typeof value === "string" ? value : JSON.stringify(value);
}

function list(value) {
  return Array.isArray(value) ? value : [];
}

function formatTime(iso) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? text(iso) : date.toLocaleString();
}

export default function DetailPage({ id, visibleIds, onDecision }) {
  const [item, setItem] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getJSON(`/api/applications/${encodeURIComponent(id)}`)
      .then(setItem)
      .catch((err) => setError(err.message));
  }, [id]);

  // A new decision comes back with the updated history; keep the rest of the page as it is.
  const decisionSaved = (result) => {
    setItem((current) => ({ ...current, decision: result.decision, history: result.history }));
    onDecision();
  };

  return (
    <>
      <div className="detail-nav">
        <a className="back-link" href="#/applications">
          <Icon name="back" size={16} />
          Back to applications
        </a>
        <Pager id={id} visibleIds={visibleIds} />
      </div>

      {error && (
        <div className="card notice notice-red">
          <Icon name="alert" size={18} /> {error}
        </div>
      )}
      {!item && !error && <p className="muted loading">Loading…</p>}

      {item && (
        <>
          <Hero item={item} />
          <div className="detail-grid">
            <div className="detail-col">
              <ApplicationCard application={item.application} />
              <RulesCard rules={item.rules} />
            </div>
            <div className="detail-col">
              <DraftCard draft={item.draft} />
              <DecisionCard id={item.id} decision={item.decision} history={item.history} onSaved={decisionSaved} />
            </div>
          </div>
        </>
      )}
    </>
  );
}

// --- Previous / next through the filtered list --------------------------------------

function Pager({ id, visibleIds }) {
  const index = visibleIds ? visibleIds.indexOf(id) : -1;
  if (index === -1) return null; // opened directly, or not in the current filtered list
  const go = (otherIndex) => {
    window.location.hash = `#/app/${encodeURIComponent(visibleIds[otherIndex])}`;
  };
  return (
    <div className="pager">
      <button type="button" className="button button-ghost" disabled={index === 0} onClick={() => go(index - 1)}>
        <Icon name="left" size={16} /> Previous
      </button>
      <span className="muted small">{index + 1} of {visibleIds.length}</span>
      <button type="button" className="button button-ghost" disabled={index === visibleIds.length - 1}
        onClick={() => go(index + 1)}>
        Next <Icon name="right" size={16} />
      </button>
    </div>
  );
}

// --- Top card --------------------------------------------------------------------------

function Hero({ item }) {
  return (
    <section className="card hero">
      <Avatar name={item.name} size={56} />
      <div className="hero-main">
        <h1>{item.name || "(no name)"}</h1>
        <div className="hero-meta">
          <span className="chip chip-mono">{item.id}</span>
          {item.channel && <span className="muted">via {item.channel}</span>}
          {item.submitted_at && <span className="muted">submitted {formatTime(item.submitted_at)}</span>}
          {item.replaces.map((oldId) => (
            <span key={oldId} className="muted">
              replaces <a href="#/excluded">{oldId}</a>
            </span>
          ))}
        </div>
      </div>
      <div className="hero-decision">
        <span className="muted small">Current decision</span>
        <DecisionBadge decision={item.decision ? item.decision.decision : "undecided"} />
      </div>
    </section>
  );
}

// --- The application as submitted -------------------------------------------------------

function ApplicationCard({ application }) {
  return (
    <section className="card">
      <div className="card-head"><h2>Application</h2></div>
      <div className="card-body">
        {application.text_blocks.map((block) => (
          <div key={block.label} className="text-block">
            <h3>{block.label}</h3>
            {block.value ? <p className="prose">{block.value}</p> : <p className="muted">Not given</p>}
          </div>
        ))}
        <dl className="kv">
          {application.fields.map((field) => (
            <div key={field.label} className="kv-row">
              <dt>{field.label}</dt>
              <dd>{field.value || <span className="muted">—</span>}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}

// --- Rule checks, one box per requested area ------------------------------------------------

const RESULT_ICONS = { pass: "check", fail: "x", unclear: "help" };

function RulesCard({ rules }) {
  return (
    <section className="card">
      <div className="card-head">
        <h2><Icon name="shield" size={18} /> Rule checks</h2>
        <span className="muted small">Checked by code, not by the model</span>
      </div>
      <div className="card-body">
        {rules.length === 0 && <p className="muted">No rule checks for this application.</p>}
        {rules.map((area) => (
          <div key={area.area_id} className="area-box">
            <h3>{area.area_name ? `${area.area_name} (${area.area_id})` : area.area_id}</h3>
            {area.checks.some((check) => check.check === "area_open" && check.result === "fail") && (
              <p className="muted small area-note">
                This area can't be booked. If the application asks for other areas, its result is for those.
              </p>
            )}
            {area.checks.map((check) => (
              <div key={check.check} className={`check-row tone-${check.result}`}>
                <span className="check-icon"><Icon name={RESULT_ICONS[check.result] || "minus"} size={14} /></span>
                <span className="check-name">{CHECK_LABELS[check.check] || check.check}</span>
                <ResultBadge result={check.result} />
                <span className="check-detail">{check.detail}</span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}

// --- The AI draft: read-only, clearly a suggestion -------------------------------------------

function DraftCard({ draft }) {
  const reasons = list(draft.review_reasons);
  const suggested = list(draft.suggested_areas);
  const evidence = list(draft.evidence);
  const questions = list(draft.questions_for_staff);
  const writer = draft.model ? text(draft.model) : `${text(draft.drafted_by) || "unknown"} drafter`;

  return (
    <section className="card draft-card" aria-label="AI draft, a suggestion only">
      <div className="draft-label">
        <Icon name="sparkles" size={14} />
        AI DRAFT
        <span>A suggestion only, not a decision · written by {writer}</span>
      </div>
      <div className="card-body">
        {draft.needs_review && (
          <div className="notice notice-amber">
            <Icon name="eye" size={18} />
            <div>
              <strong>Read the original application.</strong>
              <ul>{reasons.map((reason, i) => <li key={i}>{text(reason)}</li>)}</ul>
            </div>
          </div>
        )}

        <h3>Summary</h3>
        <p className="prose">{text(draft.summary) || <span className="muted">No summary.</span>}</p>

        <h3>Tags</h3>
        <Chips items={list(draft.tags).map(text)} tone="chip-indigo" />

        {suggested.length > 0 && (
          <>
            <h3>Suggested areas</h3>
            <ul className="plain-list">
              {suggested.map((area, i) => (
                <li key={i}><span className="chip">{text(area.area_id)}</span> {text(area.reason)}</li>
              ))}
            </ul>
          </>
        )}

        {evidence.length > 0 && (
          <>
            <h3>Evidence from the application</h3>
            {evidence.map((item, i) => (
              <blockquote key={i} className="quote">
                <Icon name="quote" size={16} />
                <div>
                  <p>{text(item.quote)}</p>
                  <cite>from {text(item.field).replace(/_/g, " ")}</cite>
                </div>
              </blockquote>
            ))}
          </>
        )}

        {questions.length > 0 && (
          <>
            <h3>Questions for staff</h3>
            <ul className="plain-list questions">
              {questions.map((question, i) => (
                <li key={i}><Icon name="help" size={14} /> {text(question)}</li>
              ))}
            </ul>
          </>
        )}
      </div>
    </section>
  );
}

// --- The staff decision ---------------------------------------------------------------------

const STAFF_NAME_KEY = "brasswork.staffName";

function DecisionCard({ id, decision, history, onSaved }) {
  // The form starts empty for every application: DetailPage is re-created per id (key={id} in App).
  const [choice, setChoice] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [staffName, setStaffName] = useState(() => localStorage.getItem(STAFF_NAME_KEY) || "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    setSaved(false);
    // Quick checks here for a friendly message; the server checks again and has the final say.
    if (!choice) return setError("Choose a decision.");
    if (choice === "decline" && !reason.trim()) return setError("A reason is required to decline.");
    if (!staffName.trim()) return setError("Please enter your name.");

    setSaving(true);
    try {
      const result = await postJSON(`/api/applications/${encodeURIComponent(id)}/decision`,
        { decision: choice, reason, note, staff_name: staffName });
      localStorage.setItem(STAFF_NAME_KEY, staffName.trim());
      setChoice("");
      setReason("");
      setNote("");
      setSaved(true);
      onSaved(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="card">
      <div className="card-head">
        <h2>Your decision</h2>
        <DecisionBadge decision={decision ? decision.decision : "undecided"} />
      </div>
      <form className="card-body decision-form" onSubmit={submit}>
        <div className="options" role="radiogroup" aria-label="Decision">
          {Object.entries(DECISIONS).map(([value, info]) => (
            <label key={value} className={`option option-${info.tone} ${choice === value ? "chosen" : ""}`}>
              <input type="radio" name="decision" value={value} checked={choice === value}
                onChange={() => setChoice(value)} />
              <span className="option-icon"><Icon name={info.icon} size={18} /></span>
              <span className="option-label">{info.label}</span>
            </label>
          ))}
        </div>

        <label className="field">
          <span>Reason {choice === "decline" ? <em className="required">required to decline</em> : <em>optional</em>}</span>
          <textarea rows={3} value={reason} maxLength={2000} onChange={(event) => setReason(event.target.value)} />
        </label>
        <label className="field">
          <span>Note for other staff <em>optional</em></span>
          <textarea rows={2} value={note} maxLength={2000} onChange={(event) => setNote(event.target.value)} />
        </label>
        <label className="field">
          <span>Your name</span>
          <input type="text" value={staffName} maxLength={100} onChange={(event) => setStaffName(event.target.value)} />
        </label>

        {error && <div className="notice notice-red"><Icon name="alert" size={16} /> {error}</div>}
        {saved && <div className="notice notice-green"><Icon name="check" size={16} /> Decision recorded.</div>}

        <button type="submit" className="button button-primary button-wide" disabled={saving}>
          {saving ? "Saving…" : decision ? "Change decision" : "Record decision"}
        </button>
        <p className="muted small">Changing a decision adds a new entry below. Earlier entries are never edited.</p>
      </form>

      <History history={history} />
    </section>
  );
}

function History({ history }) {
  if (history.length === 0) {
    return <div className="card-body history"><p className="muted">No decision recorded yet.</p></div>;
  }
  const newestFirst = [...history].reverse();
  return (
    <div className="card-body history">
      <h3>History</h3>
      <ol className="timeline">
        {newestFirst.map((entry, i) => {
          const info = DECISIONS[entry.decision];
          return (
            <li key={entry.id} className={`timeline-item ${i === 0 ? "current" : ""}`}>
              <span className={`timeline-dot dot-${info ? info.tone : "grey"}`} />
              <div className="timeline-content">
                <div className="timeline-head">
                  <DecisionBadge decision={entry.decision} />
                  {i === 0 && <span className="chip chip-indigo">Current</span>}
                </div>
                <div className="muted small">
                  {entry.staff_name} · {formatTime(entry.created_at)}
                  {entry.previous_decision && ` · was: ${DECISIONS[entry.previous_decision]?.short || entry.previous_decision}`}
                </div>
                {entry.reason && <p className="timeline-text"><strong>Reason:</strong> {entry.reason}</p>}
                {entry.note && <p className="timeline-text"><strong>Note:</strong> {entry.note}</p>}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
