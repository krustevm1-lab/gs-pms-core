import { ChevronLeft, ChevronRight, Loader2, RotateCcw, Save, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  getApartments,
  getReservations,
  getUnmatchedKammItems,
  reopenReservationForReview,
  resolveUnmatchedKammItem,
  updateReservationGuest,
} from "../api";
import mascot from "../assets/mascot.png";
import { useToast } from "../toast";
import type { Apartment, Reservation, UnmatchedImportItem } from "../types";

const WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

// Fixed display order within each org block, matching the legacy sheet's
// column order - not alphabetical (the API returns apartments sorted by
// code, which doesn't match how these are laid out on paper/in Sheets).
const AMM_ORDER = ["7065", "C22", "C26", "G2", "G6", "G14", "A2", "A5", "A54", "A61", "A87"];
const KAMM_ORDER = ["76", "77", "78", "92", "28", "29"];

// Which physical apartments a Beds24 KAMM room type actually covers - kept
// in sync with the same mapping in KammReview.tsx. Love and Presidential are
// the same 4 apartments marketed under two listing names (see
// gs-pms-kamm-quantities-decision memory), so both map to the same set.
const KAMM_ROOM_TYPE_APARTMENTS: Record<string, string[]> = {
  "One-Bedroom Apartment": ["28", "29"],
  "Love Apartment": ["76", "77", "78", "92"],
  "Presidential Top Floor Apartment": ["76", "77", "78", "92"],
};

function pad(n: number) {
  return String(n).padStart(2, "0");
}

function monthKeyToday(): string {
  const now = new Date();
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}`;
}

function todayISO(): string {
  const now = new Date();
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

function nightsBetween(checkIn: string, checkOut: string): number {
  const ms = new Date(checkOut).getTime() - new Date(checkIn).getTime();
  return Math.round(ms / (1000 * 60 * 60 * 24));
}

function addDaysISO(dateStr: string, delta: number): string {
  const d = new Date(dateStr);
  d.setDate(d.getDate() + delta);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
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
  const showToast = useToast();
  const [monthKey, setMonthKey] = useState(monthKeyToday());
  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [reservations, setReservations] = useState<Reservation[]>([]);
  const [apartmentFilter, setApartmentFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<Reservation | null>(null);
  const [guestDraft, setGuestDraft] = useState("");
  const [savingGuest, setSavingGuest] = useState(false);
  const [reopening, setReopening] = useState(false);

  const [pendingItems, setPendingItems] = useState<UnmatchedImportItem[]>([]);
  const [activeItemId, setActiveItemId] = useState<string | null>(null);
  const [placing, setPlacing] = useState(false);
  const [lastPlaced, setLastPlaced] = useState<{
    reservationId: string;
    guestName: string;
    apartmentCode: string;
  } | null>(null);
  const [undoing, setUndoing] = useState(false);
  const [confirmOverride, setConfirmOverride] = useState<Apartment | null>(null);

  useEffect(() => {
    getApartments().then(setApartments);
  }, []);

  function loadReservations() {
    setLoading(true);
    setError("");

    const fromDate = `${monthKey}-01`;
    const toDate = `${shiftMonth(monthKey, 1)}-01`;

    return getReservations({ fromDate, toDate })
      .then(setReservations)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load calendar."))
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    loadReservations();
  }, [monthKey]);

  function loadPendingItems() {
    // Only Beds24 KAMM webhook items qualify for calendar placement - they're
    // the only ones with both a known room type (to narrow which apartments)
    // and known dates already. Everything else (undated Gmail notifications,
    // Airbnb-only items that could be any apartment) stays in KAMM Review.
    getUnmatchedKammItems().then((items) =>
      setPendingItems(items.filter((i) => i.room_type_label && i.check_in && i.check_out)),
    );
  }

  useEffect(loadPendingItems, []);

  const activeItem = pendingItems.find((i) => i.id === activeItemId) ?? null;
  const candidateCodes = activeItem?.room_type_label ? KAMM_ROOM_TYPE_APARTMENTS[activeItem.room_type_label] : undefined;
  const lastNightDate = activeItem?.check_out ? addDaysISO(activeItem.check_out, -1) : null;

  function startPlacing(item: UnmatchedImportItem) {
    setActiveItemId(item.id);
    if (item.check_in && item.check_in.slice(0, 7) !== monthKey) {
      setMonthKey(item.check_in.slice(0, 7));
    }
  }

  function handlePlacementClick(apartment: Apartment, isOverride: boolean) {
    if (!activeItem || !activeItem.check_in || !activeItem.check_out) return;

    if (isOverride) {
      setConfirmOverride(apartment);
      return;
    }
    void performPlacement(apartment);
  }

  async function performPlacement(apartment: Apartment) {
    if (!activeItem || !activeItem.check_in || !activeItem.check_out) return;

    setPlacing(true);
    try {
      const resolved = await resolveUnmatchedKammItem(activeItem.id, {
        apartment_id: apartment.id,
        check_in: activeItem.check_in,
        check_out: activeItem.check_out,
        guest_name: activeItem.guest_name,
      });
      setActiveItemId(null);
      await Promise.all([loadReservations(), loadPendingItems()]);
      showToast(`Placed ${activeItem.guest_name ?? "reservation"} in ${apartment.code}.`);
      if (resolved.resolved_reservation_id) {
        setLastPlaced({
          reservationId: resolved.resolved_reservation_id,
          guestName: activeItem.guest_name ?? "this reservation",
          apartmentCode: apartment.code,
        });
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not place this reservation.", "error");
    } finally {
      setPlacing(false);
    }
  }

  async function handleUndoLastPlaced() {
    if (!lastPlaced) return;
    setUndoing(true);
    try {
      await reopenReservationForReview(lastPlaced.reservationId);
      await loadReservations();
      loadPendingItems();
      showToast(`${lastPlaced.guestName} returned to the review queue.`);
      setLastPlaced(null);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not undo this placement.", "error");
    } finally {
      setUndoing(false);
    }
  }

  useEffect(() => {
    setGuestDraft(selected?.guest_name ?? "");
  }, [selected]);

  async function handleSaveGuest() {
    if (!selected) return;
    setSavingGuest(true);
    try {
      const updated = await updateReservationGuest(selected.id, guestDraft.trim() || null);
      setSelected(updated);
      setReservations((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      showToast("Guest name updated.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update guest name.", "error");
    } finally {
      setSavingGuest(false);
    }
  }

  async function handleReopenForReview() {
    if (!selected) return;
    setReopening(true);
    try {
      const updated = await reopenReservationForReview(selected.id);
      setReservations((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setSelected(null);
      showToast("Cancelled and returned to the review queue.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not reopen this reservation.", "error");
    } finally {
      setReopening(false);
    }
  }

  const days = useMemo(() => daysInMonth(monthKey), [monthKey]);
  const today = useMemo(() => todayISO(), []);

  const visibleApartments = useMemo(
    () => (apartmentFilter ? apartments.filter((a) => a.id === apartmentFilter) : apartments),
    [apartments, apartmentFilter],
  );

  // Grouped by organization - AMM block, then KAMM block, matching the
  // legacy sheet's layout ("АММ 95 ЕООД" / "КАММ 2000 ЕООД" as separate
  // header blocks) - and within each block, the sheet's own column order
  // rather than the API's alphabetical-by-code order.
  const apartmentsByCode = useMemo(
    () => new Map(visibleApartments.map((a) => [a.code, a])),
    [visibleApartments],
  );
  const ammApartments = useMemo(
    () => AMM_ORDER.map((code) => apartmentsByCode.get(code)).filter((a): a is Apartment => !!a),
    [apartmentsByCode],
  );
  const kammApartments = useMemo(
    () => KAMM_ORDER.map((code) => apartmentsByCode.get(code)).filter((a): a is Apartment => !!a),
    [apartmentsByCode],
  );
  const orderedApartments = useMemo(
    () => [...ammApartments, ...kammApartments],
    [ammApartments, kammApartments],
  );
  const showDivider = ammApartments.length > 0 && kammApartments.length > 0;
  const dividerIndex = ammApartments.length - 1;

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
          <button className="secondary" onClick={() => setMonthKey((m) => shiftMonth(m, -1))} aria-label="Previous month">
            <ChevronLeft size={15} />
          </button>
          <strong>{monthKey}</strong>
          <button className="secondary" onClick={() => setMonthKey((m) => shiftMonth(m, 1))} aria-label="Next month">
            <ChevronRight size={15} />
          </button>
          <button className="secondary month-nav-today" onClick={() => setMonthKey(monthKeyToday())}>
            Today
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

      {pendingItems.length > 0 && (
        <div className="pending-panel">
          <img src={mascot} alt="" className="pending-panel-mascot" aria-hidden="true" />
          <div className="pending-panel-body">
            <p className="pending-panel-title">Beds24 pending placement · {pendingItems.length}</p>
            <div className="chip-row">
              {pendingItems.map((item) => (
                <button
                  key={item.id}
                  className={`pending-chip${activeItemId === item.id ? " pending-chip-active" : ""}`}
                  onClick={() => (activeItemId === item.id ? setActiveItemId(null) : startPlacing(item))}
                  disabled={placing}
                >
                  {item.guest_name ?? "Guest unknown"} · {item.room_type_label} · {item.check_in} → {item.check_out}
                </button>
              ))}
            </div>
            {activeItem && (
              <p className="pending-panel-hint">
                Click a highlighted apartment for {activeItem.check_in} → {activeItem.check_out} — green is the
                usual room type, yellow is another KAMM apartment (if the usual one's full).
              </p>
            )}
          </div>
        </div>
      )}

      {lastPlaced && (
        <div className="pending-panel pending-undo-banner">
          <p className="pending-panel-title" style={{ margin: 0 }}>
            Placed {lastPlaced.guestName} in {lastPlaced.apartmentCode}.
          </p>
          <button className="secondary" onClick={handleUndoLastPlaced} disabled={undoing}>
            {undoing ? <Loader2 size={14} className="spin" /> : <RotateCcw size={14} />}
            Undo
          </button>
          <button className="icon-button" onClick={() => setLastPlaced(null)} aria-label="Dismiss">
            <X size={14} />
          </button>
        </div>
      )}

      {error && <p className="error">{error}</p>}

      {loading ? (
        <p>Loading…</p>
      ) : (
        <div className="calendar-scroll">
          <table className="calendar-table">
            <thead>
              <tr>
                <th className="calendar-date-col" rowSpan={2}>
                  Date
                </th>
                {ammApartments.length > 0 && (
                  <th className="calendar-org-header" colSpan={ammApartments.length}>
                    AMM
                  </th>
                )}
                {kammApartments.length > 0 && (
                  <th className="calendar-org-header calendar-group-divider" colSpan={kammApartments.length}>
                    KAMM
                  </th>
                )}
              </tr>
              <tr>
                {orderedApartments.map((a, index) => (
                  <th key={a.id} className={showDivider && index === dividerIndex ? "calendar-group-divider" : ""}>
                    {a.code}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {days.map((day) => (
                <tr
                  key={day.date}
                  className={[day.isWeekend && "weekend", day.date === today && "today"]
                    .filter(Boolean)
                    .join(" ")}
                >
                  <th className="calendar-date-col">
                    {day.day} <span className="subtitle">{day.weekday}</span>
                  </th>
                  {orderedApartments.map((a, index) => {
                    const reservation = occupancy.get(`${day.date}|${a.id}`);
                    const dividerClass = showDivider && index === dividerIndex ? " calendar-group-divider" : "";
                    // Only free KAMM cells within the active item's stay range are
                    // placement targets - an occupied cell already shows why it's
                    // unavailable via its existing reservation block, so it's left
                    // untouched rather than getting a second "blocked" treatment.
                    const inRange =
                      !reservation &&
                      activeItem?.check_in &&
                      activeItem?.check_out &&
                      day.date >= activeItem.check_in &&
                      day.date < activeItem.check_out &&
                      KAMM_ORDER.includes(a.code);
                    const role = inRange ? (candidateCodes?.includes(a.code) ? "candidate" : "alt") : null;
                    const isFirstNight = role && day.date === activeItem?.check_in;
                    const isLastNight = role && day.date === lastNightDate;
                    return (
                      <td
                        key={a.id}
                        className={(reservation ? "occupied" : "free") + dividerClass + (role ? " has-placement" : "")}
                      >
                        {reservation && (
                          <button
                            className={`occupancy-block legend-${reservation.channel}`}
                            onClick={() => setSelected(reservation)}
                            title={`${reservation.guest_name ?? reservation.channel} · ${reservation.check_in} → ${reservation.check_out}`}
                          >
                            {reservation.guest_name ?? reservation.channel[0]}
                          </button>
                        )}
                        {role && (
                          <button
                            className={[
                              "placement-chip",
                              `placement-chip-${role}`,
                              isFirstNight && "placement-chip-start",
                              isLastNight && "placement-chip-end",
                            ]
                              .filter(Boolean)
                              .join(" ")}
                            onClick={() => handlePlacementClick(a, role === "alt")}
                            title={
                              role === "candidate"
                                ? `Place here (${a.code})`
                                : `Place here (${a.code}) - different room type than booked`
                            }
                          >
                            {isFirstNight ? "Place" : ""}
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

      {confirmOverride && activeItem && (
        <div className="modal-backdrop" onClick={() => setConfirmOverride(null)}>
          <div className="modal modal-compact" onClick={(e) => e.stopPropagation()}>
            <button className="modal-close" onClick={() => setConfirmOverride(null)}>
              ×
            </button>
            <div className="modal-header">
              <p className="eyebrow">Different room type</p>
              <h2>Place in {confirmOverride.code} anyway?</h2>
            </div>
            <p className="subtitle">
              {confirmOverride.code} isn't the usual apartment for "{activeItem.room_type_label}" - this booked
              category is presumably full for these dates.
            </p>
            <div className="button-row" style={{ marginTop: 16 }}>
              <button className="secondary" onClick={() => setConfirmOverride(null)} disabled={placing}>
                Cancel
              </button>
              <button
                onClick={async () => {
                  const apartment = confirmOverride;
                  setConfirmOverride(null);
                  await performPlacement(apartment);
                }}
                disabled={placing}
              >
                {placing ? <Loader2 size={15} className="spin" /> : null}
                Assign anyway
              </button>
            </div>
          </div>
        </div>
      )}

      {selected && (
        <div className="modal-backdrop" onClick={() => setSelected(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <button className="modal-close" onClick={() => setSelected(null)}>
              ×
            </button>
            <div className="modal-header">
              <p className="eyebrow">{selected.apartment_code}</p>
              <h2>{selected.guest_name ?? "Guest name unknown"}</h2>
              <span className={`channel-badge channel-badge-${selected.channel}`}>{selected.channel}</span>
            </div>
            <dl className="details-list">
              <dt>Stay</dt>
              <dd>
                {selected.check_in} → {selected.check_out} (
                {nightsBetween(selected.check_in, selected.check_out)} night
                {nightsBetween(selected.check_in, selected.check_out) === 1 ? "" : "s"})
              </dd>
              <dt>Status</dt>
              <dd>
                <span className={`pill ${selected.status === "ACTIVE" ? "pill-active" : "pill-cancelled"}`}>
                  {selected.status}
                </span>
              </dd>
              <dt>Notes</dt>
              <dd>{selected.notes ?? "—"}</dd>
            </dl>

            <label className="modal-guest-edit">
              Guest name
              <div className="inline-edit-row">
                <input
                  type="text"
                  value={guestDraft}
                  onChange={(e) => setGuestDraft(e.target.value)}
                  placeholder="Unknown"
                />
                <button
                  className="secondary"
                  onClick={handleSaveGuest}
                  disabled={savingGuest || guestDraft.trim() === (selected.guest_name ?? "")}
                >
                  {savingGuest ? <Loader2 size={15} className="spin" /> : <Save size={15} />}
                  Save
                </button>
              </div>
            </label>

            {/* No longer gated on channel !== "DIRECT" - a Beds24-resolved
                reservation can be DIRECT-channel too, so eligibility is
                whatever the backend decides (it 400s cleanly, caught below,
                if this reservation never came from a queue item). */}
            {selected.status === "ACTIVE" && (
              <button
                className="secondary"
                onClick={handleReopenForReview}
                disabled={reopening}
                title="Cancels this reservation and sends it back to the KAMM review queue for a fresh Resolve"
                style={{ marginTop: 14 }}
              >
                {reopening ? <Loader2 size={15} className="spin" /> : <RotateCcw size={15} />}
                {reopening ? "Reopening…" : "Reopen for review"}
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
