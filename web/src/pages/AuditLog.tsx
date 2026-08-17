import { History } from "lucide-react";
import { useEffect, useState } from "react";
import { getAuditLog } from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import type { AuditAction, AuditLogEntry } from "../types";

function actionLabel(action: string): string {
  return action.replaceAll("_", " ");
}

// Same idiom as SharedQueue's DECISION_PILL: color carries the outcome, not
// just the action name, so the log is scannable without reading every row.
const ACTION_PILL: Record<AuditAction, string> = {
  RESERVATION_CREATED: "pill-active",
  RESERVATION_UPDATED: "",
  RESERVATION_CANCELLED: "pill-cancelled",
  KAMM_ITEM_RESOLVED: "pill-resolved",
  SHARED_ASSIGNMENT_RESOLVED: "pill-resolved",
  USER_ACCESS_TOGGLED: "",
};

export default function AuditLog() {
  const [entries, setEntries] = useState<AuditLogEntry[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getAuditLog()
      .then(setEntries)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load audit log."));
  }, []);

  if (error) return <p className="error">{error}</p>;

  return (
    <div>
      <h1>Audit log</h1>
      <p className="subtitle">
        Every manual reservation, cancellation, and queue resolution — append-only, never edited.
      </p>

      <section className="card">
        <p className="eyebrow">
          <History size={13} className="heading-icon" />
          History
        </p>
        {entries && <p className="subtitle">{entries.length} entries</p>}

        {!entries ? (
          <SkeletonRows />
        ) : entries.length === 0 ? (
          <EmptyState title="Nothing recorded yet" />
        ) : (
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Who</th>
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
                  <td>{entry.actor ?? "—"}</td>
                  <td>
                    <span className={`pill ${ACTION_PILL[entry.action]}`}>{actionLabel(entry.action)}</span>
                  </td>
                  <td>
                    {entry.entity_type} <span className="subtitle">{entry.entity_id.slice(0, 8)}</span>
                  </td>
                  <td>{entry.summary}</td>
                  <td className="subtitle mono">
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
