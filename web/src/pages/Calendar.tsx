import { useEffect, useMemo, useState } from "react";
import { getApartments, getReservations } from "../api";
import type { Apartment, Reservation } from "../types";

const WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function pad(n: number) {
  return String(n).padStart(2, "0");
}

function monthKeyToday(): string {
  const now = new Date();
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}`;
}

function shiftMonth(monthKey: string, delta: number): string {
  const [year, month] = monthKey.split("-").map(Number);
  const date = new Date(year, month - 1 + delta, 1);
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}`;
}

function daysInMonth(monthKey: string): { date: string; day: number; weekday: string; isWeekend: boolean }[] {
  const [year, month] = monthKey.split("-").map(Number);
  const count = new Date(year, month, 0).getDate();
  const days = [];

  for (let day = 1; day <= count; day++) {
    const jsDate = new Date(year, month - 1, day);
    const weekdayIndex = (jsDate.getDay() + 6) % 7; // Monday-first
    days.push({
      date: `${year}-${pad(month)}-${pad(day)}`,
      day,
      weekday: WEEKDAY_LABELS[weekdayIndex],
      isWeekend: weekdayIndex >= 5,
    });
  }

  return days;
}

export default function Calendar() {
  const [monthKey, setMonthKey] = useState(monthKeyToday());
  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [reservations, setReservations] = useState<Reservation[]>([]);
  const [apartmentFilter, setApartmentFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<Reservation | null>(null);

  useEffect(() => {
    getApartments().then(setApartments);
  }, []);

  useEffect(() => {
    setLoading(true);
    setError("");

    const fromDate = `${monthKey}-01`;
    const toDate = `${shiftMonth(monthKey, 1)}-01`;

    getReservations({ fromDate, toDate })
      .then(setReservations)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load calendar."))
      .finally(() => setLoading(false));
  }, [monthKey]);

  const days = useMemo(() => daysInMonth(monthKey), [monthKey]);

  const visibleApartments = useMemo(
    () => (apartmentFilter ? apartments.filter((a) => a.id === apartmentFilter) : apartments),
    [apartments, apartmentFilter],
  );

  const occupancy = useMemo(() => {
    const map = new Map<string, Reservation>();
    for (const reservation of reservations) {
      if (reservation.status !== "ACTIVE") continue;
      for (const day of days) {
        if (day.date >= reservation.check_in && day.date < reservation.check_out) {
          map.set(`${day.date}|${reservation.apartment_id}`, reservation);
        }
      }
    }
    return map;
  }, [reservations, days]);

  return (
    <div>
      <h1>Calendar</h1>

      <section className="card calendar-toolbar">
        <div className="month-nav">
          <button className="secondary" onClick={() => setMonthKey((m) => shiftMonth(m, -1))}>
            ‹
          </button>
          <strong>{monthKey}</strong>
          <button className="secondary" onClick={() => setMonthKey((m) => shiftMonth(m, 1))}>
            ›
          </button>
        </div>

        <select value={apartmentFilter} onChange={(e) => setApartmentFilter(e.target.value)}>
          <option value="">All apartments</option>
          {apartments.map((a) => (
            <option key={a.id} value={a.id}>
              {a.code}
            </option>
          ))}
        </select>

        <div className="legend">
          <span className="legend-item legend-DIRECT">DIRECT</span>
          <span className="legend-item legend-BOOKING">BOOKING</span>
          <span className="legend-item legend-AIRBNB">AIRBNB</span>
        </div>
      </section>

      {error && <p className="error">{error}</p>}

      {loading ? (
        <p>Loading…</p>
      ) : (
        <div className="calendar-scroll">
          <table className="calendar-table">
            <thead>
              <tr>
                <th className="calendar-date-col">Date</th>
                {visibleApartments.map((a) => (
                  <th key={a.id}>{a.code}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {days.map((day) => (
                <tr key={day.date} className={day.isWeekend ? "weekend" : ""}>
                  <th className="calendar-date-col">
                    {day.day} <span className="subtitle">{day.weekday}</span>
                  </th>
                  {visibleApartments.map((a) => {
                    const reservation = occupancy.get(`${day.date}|${a.id}`);
                    return (
                      <td key={a.id} className={reservation ? "occupied" : "free"}>
                        {reservation && (
                          <button
                            className={`occupancy-block legend-${reservation.channel}`}
                            onClick={() => setSelected(reservation)}
                            title={`${reservation.channel} · ${reservation.check_in} → ${reservation.check_out}`}
                          >
                            {reservation.channel[0]}
                          </button>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {selected && (
        <div className="modal-backdrop" onClick={() => setSelected(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <button className="modal-close" onClick={() => setSelected(null)}>
              ×
            </button>
            <h2>{selected.apartment_code}</h2>
            <p className={`channel-badge channel-badge-${selected.channel}`}>{selected.channel}</p>
            <dl className="details-list">
              <dt>Check-in</dt>
              <dd>{selected.check_in}</dd>
              <dt>Check-out</dt>
              <dd>{selected.check_out}</dd>
              <dt>Status</dt>
              <dd>{selected.status}</dd>
              <dt>Notes</dt>
              <dd>{selected.notes ?? "—"}</dd>
            </dl>
          </div>
        </div>
      )}
    </div>
  );
}
