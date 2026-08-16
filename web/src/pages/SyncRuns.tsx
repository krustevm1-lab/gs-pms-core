import { RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { getSyncRuns } from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import type { SyncJobType, SyncRun, SyncRunStatus } from "../types";

const JOB_TYPE_LABEL: Record<SyncJobType, string> = {
  CHANNEL_LISTING_ICAL: "Channel listing",
  SHARED_GROUP_ICAL: "Shared group",
  KAMM_GMAIL: "KAMM Booking (Gmail)",
  AIRBNB_GMAIL: "Airbnb confirmations (Gmail)",
};

const STATUS_PILL: Record<SyncRunStatus, string> = {
  SUCCESS: "pill-active",
  FAILED: "pill-cancelled",
};

export default function SyncRuns() {
  const [runs, setRuns] = useState<SyncRun[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getSyncRuns()
      .then(setRuns)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load sync runs."));
  }, []);

  if (error) return <p className="error">{error}</p>;

  return (
    <div>
      <h1>Sync runs</h1>
      <p className="subtitle">
        Every automated sync attempt (every 15 minutes) and manual "sync now" click, one row per
        apartment/group/Gmail query — a broken feed shows up here on its own, not buried inside a
        batch result.
      </p>

      <section className="card">
        <p className="eyebrow">
          <RefreshCw size={13} className="heading-icon" />
          History
        </p>
        {runs && <p className="subtitle">{runs.length} run{runs.length === 1 ? "" : "s"}</p>}

        {!runs ? (
          <SkeletonRows />
        ) : runs.length === 0 ? (
          <EmptyState
            title="No syncs yet"
            subtitle="The first automated run happens shortly after the server starts."
          />
        ) : (
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Type</th>
                <th>Target</th>
                <th>Status</th>
                <th>Summary</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.id} className={run.status === "FAILED" ? "muted" : ""}>
                  <td>{new Date(run.started_at).toLocaleString()}</td>
                  <td>{JOB_TYPE_LABEL[run.job_type]}</td>
                  <td>{run.target_label ?? "—"}</td>
                  <td>
                    <span className={`pill ${STATUS_PILL[run.status]}`}>{run.status}</span>
                  </td>
                  <td>
                    {run.summary}
                    {run.error_message && <p className="error">{run.error_message}</p>}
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
