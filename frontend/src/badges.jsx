// Small display pieces used on several pages. All text is rendered through JSX,
// which escapes it: applicant data is shown as text, never as HTML.

import Icon from "./icons.jsx";

// --- Rule result pill: pass / fail / unclear / none ---------------------------

const RESULTS = {
  pass: { label: "Pass", icon: "check", tone: "green" },
  fail: { label: "Fail", icon: "x", tone: "red" },
  unclear: { label: "Unclear", icon: "help", tone: "amber" },
  // Everything else passes, but no valid induction is on record for an area yet.
  needs_induction: { label: "Needs induction", icon: "clock", tone: "purple" },
  none: { label: "No checks", icon: "minus", tone: "grey" },
};

export function ResultBadge({ result }) {
  const info = RESULTS[result] || RESULTS.none;
  return (
    <span className={`pill pill-${info.tone}`}>
      <Icon name={info.icon} size={13} />
      {info.label}
    </span>
  );
}

// --- Staff decision pill --------------------------------------------------------

export const DECISIONS = {
  book_induction: { label: "Book an induction", short: "Induction booked", icon: "check", tone: "green" },
  already_inducted: { label: "Already inducted", short: "Already inducted", icon: "shield", tone: "purple" },
  more_info: { label: "Ask for more information", short: "More info asked", icon: "help", tone: "sky" },
  decline: { label: "Decline", short: "Declined", icon: "x", tone: "red" },
};

export function DecisionBadge({ decision }) {
  const info = DECISIONS[decision];
  if (!info) {
    return (
      <span className="pill pill-grey">
        <Icon name="clock" size={13} />
        Not decided
      </span>
    );
  }
  return (
    <span className={`pill pill-${info.tone}`}>
      <Icon name={info.icon} size={13} />
      {info.short}
    </span>
  );
}

// --- "Read original" flag: the draft says a person should read the application itself ---

export function ReviewFlag() {
  return (
    <span className="pill pill-amber" title="The draft says a person should read the original application">
      <Icon name="eye" size={13} />
      Read original
    </span>
  );
}

// --- A list of small rounded tags ---------------------------------------------------

export function Chips({ items, tone = "" }) {
  if (!items || items.length === 0) return <span className="muted">—</span>;
  return (
    <span className="chips">
      {items.map((item, i) => (
        <span key={`${item}-${i}`} className={`chip ${tone}`}>
          {item}
        </span>
      ))}
    </span>
  );
}

// --- Avatar with initials ----------------------------------------------------------

const AVATAR_COLOURS = ["#4f46e5", "#0369a1", "#15803d", "#b45309", "#c2281d", "#7c3aed", "#0f766e", "#be185d"];

export function initials(name) {
  // Keep only letters, digits and spaces first, so markup like "<script>" can't leak in.
  const clean = String(name || "").replace(/[^\p{L}\p{N}\s]/gu, " ");
  const words = clean.split(/\s+/).filter(Boolean);
  if (words.length === 0) return "?";
  const first = words[0][0];
  const last = words.length > 1 ? words[words.length - 1][0] : "";
  return (first + last).toUpperCase();
}

export function avatarColour(name) {
  // A simple hash of the name, so the same person always gets the same colour.
  let hash = 0;
  for (const ch of String(name || "")) {
    hash = (hash * 31 + ch.codePointAt(0)) % 100000;
  }
  return AVATAR_COLOURS[hash % AVATAR_COLOURS.length];
}

export function Avatar({ name, size = 36 }) {
  return (
    <span
      className="avatar"
      style={{ width: size, height: size, fontSize: size * 0.38, background: avatarColour(name) }}
      aria-hidden="true"
    >
      {initials(name)}
    </span>
  );
}
