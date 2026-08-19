import { AlertTriangle, ClipboardCheck, DoorOpen, LogIn, LogOut } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getDashboardSummary } from "../api";
import { SkeletonBlock, SkeletonRows, SkeletonStatGrid } from "../Skeleton";
import type { Channel, DashboardSummary, Reservation } from "../types";

const CHANNEL_MIX_ORDER: { key: Channel; label: string }[] = [
  { key: "DIRECT", label: "Direct" },
  { key: "BOOKING", label: "Booking" },
  { key: "AIRBNB", label: "Airbnb" },
];

export default function Dashboard() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [error, setError] = useState("");

  function refresh() {
    getDashboardSummary()
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load dashboard."));
  }

  useEffect(refresh, []);

  if (error) return <p className="error">{error}</p>;

  if (!data) {
    return (
      <div>
        <h1>Dashboard</h1>
        <SkeletonBlock width={110} height={13} />
        <div style={{ marginTop: 20 }}>
          <SkeletonStatGrid />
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

  return (
    <div>
      <h1>Dashboard</h1>
      <p className="subtitle">{data.today}</p>

      <section className="stat-grid">
        <StatCard icon={LogIn} label="Arrivals today" value={data.arrivals_today.length} variant="arrivals" />
        <StatCard icon={LogOut} label="Departures today" value={data.departures_today.length} variant="departures" />
        <StatCard icon={DoorOpen} label="In house" value={data.in_house.length} variant="inhouse" />
        <StatCard icon={ClipboardCheck} label="Active reservations" value={data.active_reservation_count} />
        <StatCard
          icon={AlertTriangle}
          label="KAMM review pending"
          value={data.pending_kamm_review_count}
          warning={data.pending_kamm_review_count > 0}
          linkTo="/kamm-review"
        />
      </section>

      <div className="two-col">
        <section className="card mini-list-card mini-list-card-arrivals">
          <h2>
            <LogIn size={17} />
            Arrivals today
          </h2>
          <ReservationMiniList items={data.arrivals_today} emptyText="No arrivals today." />
        </section>

        <section className="card mini-list-card mini-list-card-departures">
          <h2>
            <LogOut size={17} />
            Departures today
          </h2>
          <ReservationMiniList items={data.departures_today} emptyText="No departures today." />
        </section>
      </div>

      <div className="two-col">
        <section className="card">
          <h2>In house</h2>
          <ReservationMiniList items={data.in_house} emptyText="Nobody in house right now." dateField="check_out" showDate />
        </section>

        <section className="card">
          <h2>Upcoming arrivals (7 days)</h2>
          <ReservationMiniList items={data.upcoming_arrivals} emptyText="Nothing upcoming." showDate />
        </section>
      </div>

      <section className="card">
        <p className="eyebrow">By channel</p>
        <h2>Active reservation mix</h2>
        <ChannelMixChart mix={data.channel_mix} />
      </section>
    </div>
  );
}

function StatCard({
  icon: Icon,
  label,
  value,
  warning,
  linkTo,
  variant,
}: {
  icon: React.ComponentType<{ size?: number }>;
  label: string;
  value: number;
  warning?: boolean;
  linkTo?: string;
  variant?: "arrivals" | "departures" | "inhouse";
}) {
  const variantClass = warning ? "stat-card-warning" : variant ? `stat-card-${variant}` : "";
  const body = (
    <div className={`stat-card ${variantClass}`}>
      <Icon size={16} />
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );

  return linkTo ? <Link to={linkTo}>{body}</Link> : body;
}

function ChannelMixChart({ mix }: { mix: Record<string, number> }) {
  const max = Math.max(1, ...CHANNEL_MIX_ORDER.map((o) => mix[o.key] ?? 0));

  return (
    <div className="channel-mix">
      {CHANNEL_MIX_ORDER.map((o) => {
        const value = mix[o.key] ?? 0;
        const pct = value === 0 ? 0 : Math.max(3, Math.round((value / max) * 100));
        return (
          <div
            className="channel-mix-row"
            key={o.key}
            title={`${o.label}: ${value} active reservation${value === 1 ? "" : "s"}`}
          >
            <span className="channel-mix-label">{o.label}</span>
            <div className="channel-mix-track">
              <div className={`channel-mix-fill legend-${o.key}`} style={{ width: `${pct}%` }} />
            </div>
            <span className="channel-mix-value">{value}</span>
          </div>
        );
      })}
    </div>
  );
}

function ReservationMiniList({
  items,
  emptyText,
  showDate,
  dateField = "check_in",
}: {
  items: Reservation[];
  emptyText: string;
  showDate?: boolean;
  dateField?: "check_in" | "check_out";
}) {
  if (items.length === 0) return <p className="subtitle">{emptyText}</p>;

  return (
    <ul className="mini-list">
      {items.map((r) => (
        <li key={r.id}>
          <strong>{r.apartment_code}</strong>
          <span className={`channel-badge channel-badge-${r.channel}`}>{r.channel}</span>
          {showDate && <span className="subtitle">{r[dateField]}</span>}
        </li>
      ))}
    </ul>
  );
}
