import { Check, Pencil, X } from "lucide-react";
import { useEffect, useState } from "react";
import { getGuests, updateGuest } from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { Guest } from "../types";

type EditField = "phone" | "email";

export default function Guests() {
  const showToast = useToast();
  const [guests, setGuests] = useState<Guest[] | null>(null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<{ guestId: string; field: EditField } | null>(null);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState<string | null>(null);

  useEffect(() => {
    getGuests()
      .then(setGuests)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load guests."));
  }, []);

  function startEditing(guest: Guest, field: EditField) {
    setEditing({ guestId: guest.id, field });
    setDraft((field === "phone" ? guest.phone : guest.email) ?? "");
  }

  async function saveEdit(guestId: string, field: EditField) {
    setSaving(guestId);
    try {
      const updated = await updateGuest(guestId, { [field]: draft.trim() || null });
      setGuests((prev) => (prev ? prev.map((g) => (g.id === updated.id ? updated : g)) : prev));
      setEditing(null);
      showToast(`${field === "phone" ? "Phone" : "Email"} updated.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update guest.", "error");
    } finally {
      setSaving(null);
    }
  }

  if (error) return <p className="error">{error}</p>;

  return (
    <div>
      <h1>Guests</h1>
      <p className="subtitle">
        Every guest on record, matched by exact name from reservations and Airbnb confirmation
        emails. Phone and email aren't collected automatically — add them here as you learn them.
      </p>

      <section className="card">
        {guests && <p className="subtitle">{guests.length} guest{guests.length === 1 ? "" : "s"}</p>}

        {!guests ? (
          <SkeletonRows />
        ) : guests.length === 0 ? (
          <EmptyState title="No guests yet" subtitle="They'll show up here once a reservation names one." />
        ) : (
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Phone</th>
                <th>Email</th>
                <th>Reservations</th>
              </tr>
            </thead>
            <tbody>
              {guests.map((guest) => (
                <tr key={guest.id}>
                  <td>{guest.full_name ?? "—"}</td>
                  {(["phone", "email"] as const).map((field) => (
                    <td key={field}>
                      {editing?.guestId === guest.id && editing.field === field ? (
                        <div className="inline-edit-row">
                          <input
                            type="text"
                            value={draft}
                            onChange={(e) => setDraft(e.target.value)}
                            onKeyDown={(e) => e.key === "Escape" && setEditing(null)}
                            autoFocus
                          />
                          <button
                            className="icon-button"
                            onClick={() => saveEdit(guest.id, field)}
                            disabled={saving === guest.id}
                            aria-label="Save"
                          >
                            <Check size={13} />
                          </button>
                          <button
                            className="icon-button"
                            onClick={() => setEditing(null)}
                            aria-label="Cancel edit"
                          >
                            <X size={13} />
                          </button>
                        </div>
                      ) : (
                        <button className="cell-edit-trigger" onClick={() => startEditing(guest, field)}>
                          {guest[field] ?? "—"}
                          <Pencil size={12} />
                        </button>
                      )}
                    </td>
                  ))}
                  <td>{guest.reservation_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
