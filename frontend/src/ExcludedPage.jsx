// Lines the pipeline set aside: rejected lines (unusable) and superseded applications
// (the same person applied again later). Read-only.

import { useEffect, useState } from "react";
import { getJSON } from "./api.js";
import Icon from "./icons.jsx";

export default function ExcludedPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getJSON("/api/excluded").then(setData).catch((err) => setError(err.message));
  }, []);

  if (error) return <div className="card notice notice-red"><Icon name="alert" size={18} /> {error}</div>;
  if (!data) return <p className="muted loading">Loading…</p>;

  return (
    <>
      <div className="page-head">
        <h1>Rejected &amp; superseded</h1>
        <p className="muted">What the pipeline set aside, and why. Nothing here is shown in the main list.</p>
      </div>

      <section className="card">
        <div className="card-head">
          <h2><Icon name="alert" size={18} /> Rejected lines</h2>
          <span className="muted small">{data.rejected.length} lines that could not be used</span>
        </div>
        {data.rejected.length === 0 ? (
          <p className="card-body muted">No rejected lines.</p>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Line</th><th>Application id</th><th>Reason</th></tr></thead>
              <tbody>
                {data.rejected.map((row) => (
                  <tr key={row.line_number}>
                    <td><span className="chip chip-mono">#{row.line_number}</span></td>
                    <td>{row.application_id || <span className="muted">unreadable</span>}</td>
                    <td>{row.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <div className="card-head">
          <h2><Icon name="archive" size={18} /> Superseded applications</h2>
          <span className="muted small">{data.superseded.length} earlier submissions replaced by a later one</span>
        </div>
        {data.superseded.length === 0 ? (
          <p className="card-body muted">No superseded applications.</p>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Earlier application</th><th></th><th>Replaced by</th></tr></thead>
              <tbody>
                {data.superseded.map((row) => (
                  <tr key={row.application_id}>
                    <td>
                      <span className="chip chip-mono">{row.application_id}</span> <span className="muted">{row.name}</span>
                    </td>
                    <td className="arrow"><Icon name="right" size={16} /></td>
                    <td>
                      <a href={`#/app/${encodeURIComponent(row.replaced_by)}`}>
                        {row.replaced_by}{row.replaced_by_name ? ` · ${row.replaced_by_name}` : ""}
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
