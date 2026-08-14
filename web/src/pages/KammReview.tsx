import { useEffect, useState } from "react";
import { getApartments, getUnmatchedKammItems, resolveUnmatchedKammItem } from "../api";
import type { Apartment, UnmatchedImportItem } from "../types";

const KAMM_CODES = ["76", "77", "78", "92", "28", "29"];

export default function KammReview() {
  const [items, setItems] = useState<UnmatchedImportItem[]>([]);
  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [loading, setLoading] = useState(true);
  const [drafts, setDrafts] = useState<Record<string, { apartment_id: string; check_in: string; check_out: string }>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});

  function refresh() {
    setLoading(true);
    Promise.all([getUnmatchedKammItems(), getApartments()])
      .then(([queueItems, allApartments]) => {
        setItems(queueItems);
        setApartments(allApartments.filter((a) => KAMM_CODES.includes(a.code)));
        setDrafts((prev) => {
          const next = { ...prev };
          for (const item of queueItems) {
            if (!next[item.id]) {
              next[item.id] = {
                apartment_id: "",
                check_in: item.check_in ?? "",
                check_out: item.check_out ?? "",
              };
            }
          }
          return next;
        });
      })
      .finally(() => setLoading(false));
  }

  useEffect(refresh, []);

  function draftFor(item: UnmatchedImportItem) {
    return drafts[item.id] ?? { apartment_id: "", check_in: item.check_in ?? "", check_out: item.check_out ?? "" };
  }

  function updateDraft(id: string, patch: Partial<{ apartment_id: string; check_in: string; check_out: string }>) {
    setDrafts((prev) => {
      const base = prev[id] ?? { apartment_id: "", check_in: "", check_out: "" };
      return { ...prev, [id]: { ...base, ...patch } };
    });
  }

  async function resolve(item: UnmatchedImportItem) {
    const draft = draftFor(item);
    setErrors((prev) => ({ ...prev, [item.id]: "" }));

    if (!draft.apartment_id || !draft.check_in || !draft.check_out) {
      setErrors((prev) => ({ ...prev, [item.id]: "Apartment, check-in, and check-out are all required." }));
      return;
    }

    try {
      await resolveUnmatchedKammItem(item.id, {
        apartment_id: draft.apartment_id,
        check_in: draft.check_in,
        check_out: draft.check_out,
      });
      refresh();
    } catch (err) {
      setErrors((prev) => ({
        ...prev,
        [item.id]: err instanceof Error ? err.message : "Could not resolve this item.",
      }));
    }
  }

  return (
    <div>
      <h1>KAMM review queue</h1>
      <p className="subtitle">
        Booking's notification email for KAMM only ever carries a reservation number and a link to
        the extranet — no guest name, check-out date, or room. Open the extranet link, read the
        real details, then complete each item below.
      </p>

      {loading ? (
        <p>Loading…</p>
      ) : items.length === 0 ? (
        <section className="card">
          <p className="subtitle">Nothing pending — every KAMM notification has been resolved.</p>
        </section>
      ) : (
        items.map((item) => {
          const draft = draftFor(item);
          return (
            <section className="card" key={item.id}>
              <div className="row-between">
                <div>
                  <p className="eyebrow">KAMM · Booking</p>
                  <strong>Reservation {item.external_reservation_id}</strong>
                  <span className="pill pill-pending" style={{ marginLeft: 8 }}>
                    PENDING
                  </span>
                  <p className="subtitle">{item.reason}</p>
                </div>
                {item.extranet_url && (
                  <a className="link" href={item.extranet_url} target="_blank" rel="noreferrer">
                    Open in Booking extranet →
                  </a>
                )}
              </div>

              <div className="form-grid">
                <label>
                  Apartment
                  <select
                    value={draft.apartment_id}
                    onChange={(e) => updateDraft(item.id, { apartment_id: e.target.value })}
                  >
                    <option value="">Select…</option>
                    {apartments.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.code}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  Check-in {item.check_in && <span title="From the email subject - not confirmed">(unconfirmed hint)</span>}
                  <input
                    type="date"
                    value={draft.check_in}
                    onChange={(e) => updateDraft(item.id, { check_in: e.target.value })}
                  />
                </label>

                <label>
                  Check-out
                  <input
                    type="date"
                    value={draft.check_out}
                    onChange={(e) => updateDraft(item.id, { check_out: e.target.value })}
                  />
                </label>

                <button className="primary" onClick={() => resolve(item)}>
                  Resolve
                </button>
              </div>

              {errors[item.id] && <p className="error">{errors[item.id]}</p>}
            </section>
          );
        })
      )}
    </div>
  );
}
