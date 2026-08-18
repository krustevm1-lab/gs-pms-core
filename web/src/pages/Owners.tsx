import { Check, Pencil, Search, X } from "lucide-react";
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
        Every active booking, grouped by owner — the same register you'd have kept in a spreadsheet.
        Neto is price minus commission; the owner gets 60% of neto, the manager 40%.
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
          <EmptyState title="Nothing here yet" subtitle="No active bookings for this date range." />
        </section>
      ) : (
        groups.map((group) => {
          const totalNeto = sum(group.rows.map((r) => r.neto));
          const totalOwner = sum(group.rows.map((r) => r.owner_share));
          const totalManager = sum(group.rows.map((r) => r.manager_share));

          return (
            <section className="card" key={group.owner_name}>
              <div className="row-between">
                <h2>{group.owner_name}</h2>
                <span className="subtitle">{group.rows.length} booking{group.rows.length === 1 ? "" : "s"}</span>
              </div>

              <div style={{ overflowX: "auto" }}>
                <table>
                  <thead>
                    <tr>
                      <th>Apartment</th>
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
                        <td>{row.apartment_code}</td>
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
                      <td colSpan={8}>Total</td>
                      <td>{totalNeto.toFixed(2)}</td>
                      <td>{totalOwner.toFixed(2)}</td>
                      <td>{totalManager.toFixed(2)}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            </section>
          );
        })
      )}
    </div>
  );
}
