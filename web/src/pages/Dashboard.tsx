import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getDashboardSummary } from "../api";
import type { DashboardSummary, Reservation } from "../types";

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
  if (!data) return <p>Loading…</p>;

  return (
    <div>
      <h1>Dashboard</h1>
      <p className="subtitle">{data.today}</p>

      <section className="stat-grid">
        <StatCard label="Arrivals today" value={data.arrivals_today.length} />
        <StatCard label="Departures today" value={data.departures_today.length} />
        <StatCard label="In house" value={data.in_house.length} />
        <StatCard label="Active reservations" value={data.active_reservation_count} />
        <StatCard
          label="KAMM review pending"
          value={data.pending_kamm_review_count}
          warning={data.pending_kamm_review_count > 0}
          linkTo="/kamm-review"
        />
      </section>

      <div className="two-col">
        <section className="card">
          <h2>Arrivals today</h2>
          <ReservationMiniList items={data.arrivals_today} emptyText="No arrivals today." />
        </section>

        <section className="card">
          <h2>Upcoming arrivals (7 days)</h2>
          <ReservationMiniList items={data.upcoming_arrivals} emptyText="Nothing upcoming." showDate />
        </section>
      </div>
    </div>
  );
}

function StatCard({
  label,
  value,
  warning,
  linkTo,
}: {
  label: string;
  value: number;
  warning?: boolean;
  linkTo?: string;
}) {
  const body = (
    <div className={`stat-card ${warning ? "stat-card-warning" : ""}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );

  return linkTo ? <Link to={linkTo}>{body}</Link> : body;
}

function ReservationMiniList({
  items,
  emptyText,
  showDate,
}: {
  items: Reservation[];
  emptyText: string;
  showDate?: boolean;
}) {
  if (items.length === 0) return <p className="subtitle">{emptyText}</p>;

  return (
    <ul className="mini-list">
      {items.map((r) => (
        <li key={r.id}>
          <strong>{r.apartment_code}</strong>
          <span className={`channel-badge channel-badge-${r.channel}`}>{r.channel}</span>
          {showDate && <span className="subtitle">{r.check_in}</span>}
        </li>
      ))}
    </ul>
  );
}
