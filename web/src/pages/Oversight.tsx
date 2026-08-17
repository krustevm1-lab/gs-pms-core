import {
  AlertTriangle,
  Building2,
  ClipboardCheck,
  CreditCard,
  History,
  Layers,
  RefreshCw,
  Sparkles,
  Users,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getOversightSummary } from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonBlock, SkeletonRows, SkeletonStatGrid } from "../Skeleton";
import type { AuditAction, OversightSummary, SyncJobType, SyncRunStatus } from "../types";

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

const ACTION_PILL: Record<AuditAction, string> = {
  RESERVATION_CREATED: "pill-active",
  RESERVATION_UPDATED: "",
  RESERVATION_CANCELLED: "pill-cancelled",
  KAMM_ITEM_RESOLVED: "pill-resolved",
  SHARED_ASSIGNMENT_RESOLVED: "pill-resolved",
  USER_ACCESS_TOGGLED: "",
};

function actionLabel(action: string): string {
  return action.replaceAll("_", " ");
}

export default function Oversight() {
  const [data, setData] = useState<OversightSummary | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getOversightSummary()
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load oversight."));
  }, []);

  if (error) return <p className="error">{error}</p>;

  if (!data) {
    return (
      <div>
        <h1>Oversight</h1>
        <SkeletonBlock width={260} height={13} />
        <div style={{ marginTop: 20 }}>
          <SkeletonStatGrid count={7} />
        </div>
        <div className="two-col">
          <section className="card">
            <SkeletonRows />
          </section>
          <section className="card">
            <SkeletonRows />
          </section>
        </div>
      </div>
    );
  }

  const anyFailuresLast24h = data.sync_health.some((h) => h.failures_last_24h > 0);

  return (
    <div>
      <h1>Oversight</h1>
      <p className="subtitle">
        The whole system at a glance — every queue, automation health, and recent activity from both
        accounts, in one place.
      </p>

      <section className="stat-grid">
        <StatCard
          icon={AlertTriangle}
          label="KAMM review pending"
          value={data.pending_kamm_review_count}
          warning={data.pending_kamm_review_count > 0}
          linkTo="/kamm-review"
        />
        <StatCard
          icon={Layers}
          label="Shared queue pending"
          value={data.pending_shared_queue_count}
          warning={data.pending_shared_queue_count > 0}
          linkTo="/shared-queue"
        />
        <StatCard
          icon={Sparkles}
          label="Housekeeping pending"
          value={data.pending_housekeeping_count}
          warning={data.pending_housekeeping_count > 0}
          linkTo="/housekeeping"
        />
        <StatCard
          icon={CreditCard}
          label="Unpaid reservations"
          value={data.unpaid_reservation_count}
          warning={data.unpaid_reservation_count > 0}
          linkTo="/reservations"
        />
        <StatCard icon={ClipboardCheck} label="Active reservations" value={data.active_reservation_count} />
        <StatCard icon={Building2} label="Apartments" value={data.total_apartments} />
        <StatCard icon={Users} label="Guests" value={data.total_guests} />
      </section>

      <div className="two-col">
        <section className="card">
          <p className="eyebrow">
            <RefreshCw size={13} className="heading-icon" />
            Automation health
          </p>
          {anyFailuresLast24h && (
            <p className="error">One or more sync jobs failed in the last 24 hours — see below.</p>
          )}
          <table>
            <thead>
              <tr>
                <th>Job</th>
                <th>Last status</th>
                <th>Last run</th>
                <th>Failures (24h)</th>
              </tr>
            </thead>
            <tbody>
              {data.sync_health.map((h) => (
                <tr key={h.job_type} className={h.failures_last_24h > 0 ? "muted" : ""}>
                  <td>{JOB_TYPE_LABEL[h.job_type]}</td>
                  <td>
                    {h.last_status ? (
                      <span className={`pill ${STATUS_PILL[h.last_status]}`}>{h.last_status}</span>
                    ) : (
                      <span className="subtitle">Never run</span>
                    )}
                  </td>
                  <td>{h.last_finished_at ? new Date(h.last_finished_at).toLocaleString() : "—"}</td>
                  <td>{h.failures_last_24h}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="subtitle" style={{ marginTop: 8 }}>
            <Link to="/sync-runs">Full sync history →</Link>
          </p>
        </section>

        <section className="card">
          <p className="eyebrow">
            <History size={13} className="heading-icon" />
            Recent activity
          </p>
          {data.recent_activity.length === 0 ? (
            <EmptyState title="Nothing recorded yet" />
          ) : (
            <ul className="activity-feed">
              {data.recent_activity.map((entry) => (
                <li key={entry.id} className="activity-feed-item">
                  <div className="activity-feed-head">
                    <span className={`pill ${ACTION_PILL[entry.action]}`}>{actionLabel(entry.action)}</span>
                    <span className="subtitle">
                      {entry.actor ?? "—"} · {new Date(entry.created_at).toLocaleString()}
                    </span>
                  </div>
                  <p>{entry.summary}</p>
                </li>
              ))}
            </ul>
          )}
          <p className="subtitle" style={{ marginTop: 8 }}>
            <Link to="/audit-log">Full audit log →</Link>
          </p>
        </section>
      </div>
    </div>
  );
}

function StatCard({
  icon: Icon,
  label,
  value,
  warning,
  linkTo,
}: {
  icon: React.ComponentType<{ size?: number }>;
  label: string;
  value: number;
  warning?: boolean;
  linkTo?: string;
}) {
  const body = (
    <div className={`stat-card ${warning ? "stat-card-warning" : ""}`}>
      <Icon size={16} />
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );

  return linkTo ? <Link to={linkTo}>{body}</Link> : body;
}
