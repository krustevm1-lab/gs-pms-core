import { useEffect, useState } from "react";
import { getAuditLog } from "../api";
import type { AuditLogEntry } from "../types";

function actionLabel(action: string): string {
  return action.replaceAll("_", " ");
}

export default function AuditLog() {
  const [entries, setEntries] = useState<AuditLogEntry[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getAuditLog()
      .then(setEntries)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load audit log."));
  }, []);

  if (error) return <p className="error">{error}</p>;
  if (!entries) return <p>Loading…</p>;

  return (
    <div>
      <h1>Audit log</h1>
      <p className="subtitle">
        Every manual reservation, cancellation, and queue resolution — append-only, never edited.
        Not yet tied to a specific person: today there's one shared login, not individual accounts.
      </p>

      <section className="card">
        <p className="eyebrow">History</p>
        <p className="subtitle">{entries.length} entries</p>

        {entries.length === 0 ? (
          <p className="subtitle">Nothing recorded yet.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Action</th>
                <th>Entity</th>
                <th>Summary</th>
                <th>Before → After</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <tr key={entry.id}>
                  <td>{new Date(entry.created_at).toLocaleString()}</td>
                  <td>
                    <span className="pill">{actionLabel(entry.action)}</span>
                  </td>
                  <td>
                    {entry.entity_type} <span className="subtitle">{entry.entity_id.slice(0, 8)}</span>
                  </td>
                  <td>{entry.summary}</td>
                  <td className="subtitle">
                    {entry.before_state || "—"}
                    {entry.after_state ? ` → ${entry.after_state}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
