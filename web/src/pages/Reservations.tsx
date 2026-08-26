import { Check, Pencil, Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import {
  ApiError,
  cancelReservation,
  createReservation,
  getApartments,
  getReservations,
  updateReservationBreakfast,
  updateReservationCommission,
  updateReservationGuest,
  updateReservationPayment,
} from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { Apartment, Channel, Reservation } from "../types";

const CHANNELS: Channel[] = ["DIRECT", "BOOKING", "AIRBNB"];

// Matches the fixed split used by the owner ledger (owners.py): neto is
// price minus commission minus breakfast, owner gets 60% of that, the
// company (firma) gets 40% - same staple rate for every apartment.
const OWNER_SHARE = 0.6;
const FIRMA_SHARE = 0.4;

function nightsBetween(checkIn: string, checkOut: string): number {
  const ms = new Date(checkOut).getTime() - new Date(checkIn).getTime();
  return Math.round(ms / (1000 * 60 * 60 * 24));
}

function money(value: number | null): string {
  return value === null ? "—" : value.toFixed(2);
}

function splitFor(price: string | null, commission: string | null, breakfast: string | null) {
  if (!price) return { neto: null, ownerSum: null, firmaSum: null };
  const neto = Number(price) - (commission ? Number(commission) : 0) - (breakfast ? Number(breakfast) : 0);
  return { neto, ownerSum: neto * OWNER_SHARE, firmaSum: neto * FIRMA_SHARE };
}

export default function Reservations() {
  const showToast = useToast();
  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [reservations, setReservations] = useState<Reservation[]>([]);
  const [filterApartmentId, setFilterApartmentId] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [formError, setFormError] = useState("");
  const [editingGuestId, setEditingGuestId] = useState<string | null>(null);
  const [guestEditDraft, setGuestEditDraft] = useState("");
  const [savingGuestId, setSavingGuestId] = useState<string | null>(null);
  const [editingPaymentId, setEditingPaymentId] = useState<string | null>(null);
  const [paymentDraft, setPaymentDraft] = useState({ paid: false, amount: "" });
  const [savingPaymentId, setSavingPaymentId] = useState<string | null>(null);
  const [editingBreakfastId, setEditingBreakfastId] = useState<string | null>(null);
  const [breakfastDraft, setBreakfastDraft] = useState("");
  const [savingBreakfastId, setSavingBreakfastId] = useState<string | null>(null);
  const [editingCommissionId, setEditingCommissionId] = useState<string | null>(null);
  const [commissionDraft, setCommissionDraft] = useState("");
  const [savingCommissionId, setSavingCommissionId] = useState<string | null>(null);

  const [form, setForm] = useState({
    apartment_id: "",
    channel: "DIRECT" as Channel,
    check_in: "",
    check_out: "",
    guest_name: "",
    negotiated_by: "",
    notes: "",
    price: "",
    commission: "",
    currency: "BGN",
  });

  const apartmentById = new Map(apartments.map((a) => [a.id, a]));

  function refresh(apartmentId: string) {
    setLoading(true);
    getReservations({ apartmentId: apartmentId || undefined })
      .then(setReservations)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load reservations."))
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    getApartments().then((list) => {
      setApartments(list);
      setForm((f) => ({ ...f, apartment_id: f.apartment_id || list[0]?.id || "" }));
    });
    refresh("");
  }, []);

  function handleFilterChange(apartmentId: string) {
    setFilterApartmentId(apartmentId);
    refresh(apartmentId);
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setFormError("");
    setSubmitting(true);

    try {
      await createReservation({
        apartment_id: form.apartment_id,
        channel: form.channel,
        check_in: form.check_in,
        check_out: form.check_out,
        guest_name: form.guest_name || null,
        negotiated_by: form.negotiated_by || null,
        notes: form.notes || null,
        price: form.price ? Number(form.price) : null,
        commission: form.commission ? Number(form.commission) : null,
        currency: form.currency || null,
      });
      setForm((f) => ({
        ...f,
        check_in: "",
        check_out: "",
        guest_name: "",
        notes: "",
        price: "",
        commission: "",
      }));
      refresh(filterApartmentId);
      showToast("Reservation created.");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        const detail = err.detail as { message?: string } | string;
        setFormError(typeof detail === "string" ? detail : detail.message ?? "Dates conflict with an existing reservation.");
      } else {
        setFormError(err instanceof Error ? err.message : "Could not create reservation.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCancel(id: string) {
    await cancelReservation(id);
    refresh(filterApartmentId);
    showToast("Reservation cancelled.");
  }

  function startEditingGuest(r: Reservation) {
    setEditingGuestId(r.id);
    setGuestEditDraft(r.guest_name ?? "");
  }

  async function saveGuestEdit(id: string) {
    setSavingGuestId(id);
    try {
      const updated = await updateReservationGuest(id, guestEditDraft.trim() || null);
      setReservations((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setEditingGuestId(null);
      showToast("Guest name updated.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update guest name.", "error");
    } finally {
      setSavingGuestId(null);
    }
  }

  function startEditingPayment(r: Reservation) {
    setEditingPaymentId(r.id);
    setPaymentDraft({ paid: r.paid, amount: r.amount_paid ?? "" });
  }

  async function savePaymentEdit(id: string) {
    setSavingPaymentId(id);
    try {
      const updated = await updateReservationPayment(
        id,
        paymentDraft.paid,
        paymentDraft.amount ? Number(paymentDraft.amount) : null,
      );
      setReservations((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setEditingPaymentId(null);
      showToast("Payment updated.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update payment.", "error");
    } finally {
      setSavingPaymentId(null);
    }
  }

  function startEditingBreakfast(r: Reservation) {
    setEditingBreakfastId(r.id);
    setBreakfastDraft(r.breakfast ?? "");
  }

  async function saveBreakfastEdit(id: string) {
    setSavingBreakfastId(id);
    try {
      const updated = await updateReservationBreakfast(id, breakfastDraft ? Number(breakfastDraft) : null);
      setReservations((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setEditingBreakfastId(null);
      showToast("Breakfast charge saved.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not save.", "error");
    } finally {
      setSavingBreakfastId(null);
    }
  }

  function startEditingCommission(r: Reservation) {
    setEditingCommissionId(r.id);
    setCommissionDraft(r.commission ?? "");
  }

  async function saveCommissionEdit(id: string) {
    setSavingCommissionId(id);
    try {
      const updated = await updateReservationCommission(id, commissionDraft ? Number(commissionDraft) : null);
      setReservations((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setEditingCommissionId(null);
      showToast("Commission saved.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not save.", "error");
    } finally {
      setSavingCommissionId(null);
    }
  }

  return (
    <div>
      <h1>Reservations</h1>

      <section className="card">
        <p className="eyebrow">Create</p>
        <h2>New reservation</h2>
        <form className="form-grid" onSubmit={handleSubmit}>
          <label>
            Apartment
            <select
              value={form.apartment_id}
              onChange={(e) => setForm({ ...form, apartment_id: e.target.value })}
              required
            >
              {apartments.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.code} ({a.organization.name})
                </option>
              ))}
            </select>
          </label>

          <label>
            Channel
            <select value={form.channel} onChange={(e) => setForm({ ...form, channel: e.target.value as Channel })}>
              {CHANNELS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>

          <label>
            Check-in
            <input
              type="date"
              value={form.check_in}
              onChange={(e) => setForm({ ...form, check_in: e.target.value })}
              required
            />
          </label>

          <label>
            Check-out
            <input
              type="date"
              value={form.check_out}
              onChange={(e) => setForm({ ...form, check_out: e.target.value })}
              required
            />
          </label>

          <label>
            Guest name
            <input
              type="text"
              value={form.guest_name}
              onChange={(e) => setForm({ ...form, guest_name: e.target.value })}
              placeholder="Optional"
            />
          </label>

          <label>
            Negotiated by (Direct only)
            <input
              type="text"
              value={form.negotiated_by}
              onChange={(e) => setForm({ ...form, negotiated_by: e.target.value })}
              placeholder="Employee name"
            />
          </label>

          <label>
            Notes
            <input
              type="text"
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
            />
          </label>

          <label>
            Price
            <input
              type="number"
              step="0.01"
              min="0"
              value={form.price}
              onChange={(e) => setForm({ ...form, price: e.target.value })}
              placeholder="0.00"
            />
          </label>

          <label>
            Commission
            <input
              type="number"
              step="0.01"
              min="0"
              value={form.commission}
              onChange={(e) => setForm({ ...form, commission: e.target.value })}
              placeholder="0.00"
            />
          </label>

          <label>
            Currency
            <select value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value })}>
              <option value="BGN">BGN</option>
              <option value="EUR">EUR</option>
            </select>
          </label>

          <button type="submit" className="primary" disabled={submitting}>
            <Plus size={16} />
            {submitting ? "Creating…" : "Create reservation"}
          </button>
        </form>
        {formError && <p className="error">{formError}</p>}
      </section>

      <section className="card">
        <div className="row-between">
          <div>
            <p className="eyebrow">Register</p>
            <h2>All reservations</h2>
          </div>
          <select value={filterApartmentId} onChange={(e) => handleFilterChange(e.target.value)}>
            <option value="">All apartments</option>
            {apartments.map((a) => (
              <option key={a.id} value={a.id}>
                {a.code}
              </option>
            ))}
          </select>
        </div>

        {!loading && !error && (
          <p className="subtitle">{reservations.length} reservation{reservations.length === 1 ? "" : "s"}</p>
        )}

        {error && <p className="error">{error}</p>}
        {loading ? (
          <SkeletonRows count={5} />
        ) : reservations.length === 0 ? (
          <EmptyState title="No reservations yet" subtitle="The sea is calm… for now." />
        ) : (
          <div className="register-scroll register-compact">
            <table>
              <thead>
                <tr>
                  <th>Firma</th>
                  <th>Guest</th>
                  <th>Platform</th>
                  <th>Service</th>
                  <th>Apartment</th>
                  <th>Nights</th>
                  <th>Price/night</th>
                  <th>Whole price</th>
                  <th>Commission</th>
                  <th>Breakfast</th>
                  <th>Owner</th>
                  <th>Owner %</th>
                  <th className="register-money-cell">Owner sum</th>
                  <th className="register-money-cell">Firma sum</th>
                  <th>Status</th>
                  <th>Paid</th>
                  <th>Notes</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {reservations.map((r) => {
                  const apartment = apartmentById.get(r.apartment_id);
                  const nights = nightsBetween(r.check_in, r.check_out);
                  const pricePerNight = r.price && nights > 0 ? Number(r.price) / nights : null;
                  const { ownerSum, firmaSum } = splitFor(r.price, r.commission, r.breakfast);

                  return (
                    <tr key={r.id} className={r.status === "CANCELLED" ? "muted" : ""}>
                      <td>{apartment?.organization.name ?? "—"}</td>
                      <td>
                        {editingGuestId === r.id ? (
                          <div className="inline-edit-row">
                            <input
                              type="text"
                              value={guestEditDraft}
                              onChange={(e) => setGuestEditDraft(e.target.value)}
                              onKeyDown={(e) => e.key === "Escape" && setEditingGuestId(null)}
                              autoFocus
                            />
                            <button
                              className="icon-button"
                              onClick={() => saveGuestEdit(r.id)}
                              disabled={savingGuestId === r.id}
                              aria-label="Save"
                            >
                              <Check size={13} />
                            </button>
                            <button
                              className="icon-button"
                              onClick={() => setEditingGuestId(null)}
                              aria-label="Cancel edit"
                            >
                              <X size={13} />
                            </button>
                          </div>
                        ) : (
                          <button className="cell-edit-trigger" onClick={() => startEditingGuest(r)}>
                            {r.guest_name ?? "—"}
                            <Pencil size={12} />
                          </button>
                        )}
                      </td>
                      <td>
                        {r.channel === "DIRECT" ? (
                          r.negotiated_by ?? "Direct"
                        ) : (
                          <span className={`channel-badge channel-badge-${r.channel}`}>{r.channel}</span>
                        )}
                      </td>
                      <td>Accommodation (100%)</td>
                      <td>{r.apartment_code}</td>
                      <td>{nights}</td>
                      <td>{pricePerNight !== null ? `${pricePerNight.toFixed(2)} ${r.currency ?? ""}`.trim() : "—"}</td>
                      <td>{r.price ? `${r.price} ${r.currency ?? ""}`.trim() : "—"}</td>
                      <td>
                        {editingCommissionId === r.id ? (
                          <div className="inline-edit-row">
                            <input
                              type="number"
                              step="0.01"
                              min="0"
                              value={commissionDraft}
                              onChange={(e) => setCommissionDraft(e.target.value)}
                              autoFocus
                            />
                            <button
                              className="icon-button"
                              onClick={() => saveCommissionEdit(r.id)}
                              disabled={savingCommissionId === r.id}
                              aria-label="Save"
                            >
                              <Check size={13} />
                            </button>
                            <button
                              className="icon-button"
                              onClick={() => setEditingCommissionId(null)}
                              aria-label="Cancel edit"
                            >
                              <X size={13} />
                            </button>
                          </div>
                        ) : (
                          <button className="cell-edit-trigger" onClick={() => startEditingCommission(r)}>
                            {r.commission ?? "—"}
                            <Pencil size={12} />
                          </button>
                        )}
                      </td>
                      <td>
                        {editingBreakfastId === r.id ? (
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
                              onClick={() => saveBreakfastEdit(r.id)}
                              disabled={savingBreakfastId === r.id}
                              aria-label="Save"
                            >
                              <Check size={13} />
                            </button>
                            <button
                              className="icon-button"
                              onClick={() => setEditingBreakfastId(null)}
                              aria-label="Cancel edit"
                            >
                              <X size={13} />
                            </button>
                          </div>
                        ) : (
                          <button className="cell-edit-trigger" onClick={() => startEditingBreakfast(r)}>
                            {r.breakfast ?? "—"}
                            <Pencil size={12} />
                          </button>
                        )}
                      </td>
                      <td>{apartment?.owner?.name ?? "Unassigned"}</td>
                      <td>60%</td>
                      <td className="register-money-cell">{money(ownerSum)}</td>
                      <td className="register-money-cell">{money(firmaSum)}</td>
                      <td>
                        <span className={`pill ${r.status === "ACTIVE" ? "pill-active" : "pill-cancelled"}`}>
                          {r.status}
                        </span>
                      </td>
                      <td>
                        {editingPaymentId === r.id ? (
                          <div className="inline-edit-row">
                            <label className="payment-edit-checkbox">
                              <input
                                type="checkbox"
                                checked={paymentDraft.paid}
                                onChange={(e) => setPaymentDraft({ ...paymentDraft, paid: e.target.checked })}
                              />
                              Paid
                            </label>
                            <input
                              type="number"
                              step="0.01"
                              min="0"
                              value={paymentDraft.amount}
                              onChange={(e) => setPaymentDraft({ ...paymentDraft, amount: e.target.value })}
                              placeholder="Amount"
                              className="payment-edit-amount"
                            />
                            <button
                              className="icon-button"
                              onClick={() => savePaymentEdit(r.id)}
                              disabled={savingPaymentId === r.id}
                              aria-label="Save"
                            >
                              <Check size={13} />
                            </button>
                            <button
                              className="icon-button"
                              onClick={() => setEditingPaymentId(null)}
                              aria-label="Cancel edit"
                            >
                              <X size={13} />
                            </button>
                          </div>
                        ) : (
                          <button className="cell-edit-trigger" onClick={() => startEditingPayment(r)}>
                            <span className={`pill ${r.paid ? "pill-active" : "pill-pending"}`}>
                              {r.paid ? "Paid" : "Unpaid"}
                            </span>
                            <Pencil size={12} />
                          </button>
                        )}
                      </td>
                      <td>{r.notes ?? "—"}</td>
                      <td>
                        {r.status === "ACTIVE" && (
                          <button className="link-button" onClick={() => handleCancel(r.id)}>
                            <X size={13} />
                            Cancel
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
