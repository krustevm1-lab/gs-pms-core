import { Check, ChevronRight, Pencil, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import { getOwnerLedger, updateReservationBreakfast } from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { OwnerLedgerGroup } from "../types";

function money(value: string | null): string {
  return value ?? "—";
}

function sum(values: (string | null)[]): number {
  return values.reduce((total, v) => total + (v ? Number(v) : 0), 0);
}

export default function Owners() {
  const showToast = useToast();
  const [groups, setGroups] = useState<OwnerLedgerGroup[] | null>(null);
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [editingId, setEditingId] = useState<string | null>(null);
  const [breakfastDraft, setBreakfastDraft] = useState("");
  const [savingId, setSavingId] = useState<string | null>(null);

  function refresh() {
    getOwnerLedger({ fromDate: fromDate || undefined, toDate: toDate || undefined }).then(setGroups);
  }

  useEffect(refresh, []);

  function handleFilter(event: React.FormEvent) {
    event.preventDefault();
    setGroups(null);
    refresh();
  }

  function toggleExpanded(apartmentId: string) {
    setExpanded((prev) => ({ ...prev, [apartmentId]: !prev[apartmentId] }));
  }

  function startEditing(reservationId: string, current: string | null) {
    setEditingId(reservationId);
    setBreakfastDraft(current ?? "");
  }

  async function saveBreakfast(reservationId: string) {
    setSavingId(reservationId);
    try {
      await updateReservationBreakfast(reservationId, breakfastDraft ? Number(breakfastDraft) : null);
      setEditingId(null);
      refresh();
      showToast("Breakfast charge saved.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not save.", "error");
    } finally {
      setSavingId(null);
    }
  }

  return (
    <div>
      <h1>Owners</h1>
      <p className="subtitle">
        One register per apartment — the same layout you'd have kept in a spreadsheet.
        Neto is price minus commission minus breakfast; the owner gets 60% of neto, the manager 40%.
      </p>

      <section className="card">
        <form className="form-grid" onSubmit={handleFilter}>
          <label>
            From
            <input type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} />
          </label>
          <label>
            To
            <input type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} />
          </label>
          <button className="secondary" type="submit">
            <Search size={15} />
            Filter
          </button>
        </form>
      </section>

      {!groups ? (
        <section className="card">
          <SkeletonRows />
        </section>
      ) : groups.length === 0 ? (
        <section className="card">
          <EmptyState title="Nothing here yet" subtitle="No apartments in the portfolio." />
        </section>
      ) : (
        <section className="card">
          {groups.map((group) => {
            const isExpanded = !!expanded[group.apartment_id];
            const totalNeto = sum(group.rows.map((r) => r.neto));
            const totalOwner = sum(group.rows.map((r) => r.owner_share));
            const totalManager = sum(group.rows.map((r) => r.manager_share));

            return (
              <div key={group.apartment_id} className="listing-row">
                <button
                  className="apartment-group-toggle"
                  onClick={() => toggleExpanded(group.apartment_id)}
                  aria-expanded={isExpanded}
                >
                  <span className={`apartment-group-chevron${isExpanded ? " expanded" : ""}`}>
                    <ChevronRight size={16} />
                  </span>
                  <strong>{group.apartment_code}</strong>
                  <span className="subtitle">{group.owner_name}</span>
                  <span className="subtitle">
                    {group.rows.length} booking{group.rows.length === 1 ? "" : "s"}
                  </span>
                  <span className="pill">60%: {totalOwner.toFixed(2)}</span>
                </button>

                {isExpanded && (
                  <div style={{ overflowX: "auto" }}>
                    {group.rows.length === 0 ? (
                      <EmptyState title="No bookings" subtitle="No active bookings for this date range." />
                    ) : (
                      <table>
                        <thead>
                          <tr>
                            <th>Guest</th>
                            <th>Check-in</th>
                            <th>Check-out</th>
                            <th>Nights</th>
                            <th>Price</th>
                            <th>Commission</th>
                            <th>Breakfast</th>
                            <th>Neto</th>
                            <th>60% (Owner)</th>
                            <th>40% (Manager)</th>
                          </tr>
                        </thead>
                        <tbody>
                          {group.rows.map((row) => (
                            <tr key={row.reservation_id}>
                              <td>{row.guest_name ?? "—"}</td>
                              <td className="date-col">{row.check_in}</td>
                              <td className="date-col">{row.check_out}</td>
                              <td>{row.nights}</td>
                              <td>{money(row.price)} {row.currency ?? ""}</td>
                              <td>{money(row.commission)}</td>
                              <td>
                                {editingId === row.reservation_id ? (
                                  <div className="inline-edit-row">
                                    <input
                                      type="number"
                                      step="0.01"
                                      min="0"
                                      value={breakfastDraft}
                                      onChange={(e) => setBreakfastDraft(e.target.value)}
                                      autoFocus
                                    />
                                    <button
                                      className="icon-button"
                                      onClick={() => saveBreakfast(row.reservation_id)}
                                      disabled={savingId === row.reservation_id}
                                      aria-label="Save"
                                    >
                                      <Check size={13} />
                                    </button>
                                    <button
                                      className="icon-button"
                                      onClick={() => setEditingId(null)}
                                      aria-label="Cancel edit"
                                    >
                                      <X size={13} />
                                    </button>
                                  </div>
                                ) : (
                                  <button
                                    className="cell-edit-trigger"
                                    onClick={() => startEditing(row.reservation_id, row.breakfast)}
                                  >
                                    {money(row.breakfast)}
                                    <Pencil size={12} />
                                  </button>
                                )}
                              </td>
                              <td>{money(row.neto)}</td>
                              <td>{money(row.owner_share)}</td>
                              <td>{money(row.manager_share)}</td>
                            </tr>
                          ))}
                        </tbody>
                        <tfoot>
                          <tr className="owner-ledger-totals">
                            <td colSpan={7}>Total</td>
                            <td>{totalNeto.toFixed(2)}</td>
                            <td>{totalOwner.toFixed(2)}</td>
                            <td>{totalManager.toFixed(2)}</td>
                          </tr>
                        </tfoot>
                      </table>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </section>
      )}
    </div>
  );
}
