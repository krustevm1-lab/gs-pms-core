import { History } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { getLoginEvents } from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import type { LoginEvent } from "../types";

export default function LoginActivity() {
  const [events, setEvents] = useState<LoginEvent[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getLoginEvents()
      .then(setEvents)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load login activity."));
  }, []);

  // One tile per account, not per role - Manager and Admin are both
  // single-person accounts today, so "how often does X log in" is really
  // asking about the account, not the role label on it.
  const counts = useMemo(() => {
    if (!events) return [];
    const byAccount = new Map<string, { display_name: string; role: string; count: number; last: string }>();
    for (const event of events) {
      const existing = byAccount.get(event.username);
      if (existing) {
        existing.count += 1;
        if (event.created_at > existing.last) existing.last = event.created_at;
      } else {
        byAccount.set(event.username, {
          display_name: event.display_name,
          role: event.role,
          count: 1,
          last: event.created_at,
        });
      }
    }
    return [...byAccount.values()].sort((a, b) => b.count - a.count);
  }, [events]);

  if (error) return <p className="error">{error}</p>;

  return (
    <div>
      <h1>Login activity</h1>
      <p className="subtitle">How often each account actually logs in — every successful login, newest first.</p>

      {!events ? (
        <section className="card">
          <SkeletonRows count={2} />
        </section>
      ) : (
        <div className="stat-grid">
          {counts.map((c) => (
            <div key={c.display_name} className="stat-card">
              <span>{c.display_name}</span>
              <strong>{c.count}</strong>
              <span className="subtitle">last: {new Date(c.last).toLocaleString()}</span>
            </div>
          ))}
        </div>
      )}

      <section className="card">
        <p className="eyebrow">
          <History size={13} className="heading-icon" />
          Every login
        </p>
        {events && <p className="subtitle">{events.length} recorded</p>}

        {!events ? (
          <SkeletonRows />
        ) : events.length === 0 ? (
          <EmptyState title="Nothing recorded yet" />
        ) : (
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Account</th>
                <th>Role</th>
              </tr>
            </thead>
            <tbody>
              {events.map((event) => (
                <tr key={event.id}>
                  <td>{new Date(event.created_at).toLocaleString()}</td>
                  <td>{event.display_name}</td>
                  <td>
                    <span className="pill">{event.role}</span>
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
