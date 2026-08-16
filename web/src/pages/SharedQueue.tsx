import { Check } from "lucide-react";
import { useEffect, useState } from "react";
import { ApiError, getSharedQueue, resolveSharedQueueItem } from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { SharedQueueItem } from "../types";

const DECISION_PILL: Record<string, string> = {
  AUTO_ASSIGN: "pill-active",
  REVIEW: "pill-pending",
  CONFLICT: "pill-cancelled",
};

export default function SharedQueue() {
  const showToast = useToast();
  const [items, setItems] = useState<SharedQueueItem[] | null>(null);
  const [selections, setSelections] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState("");

  function refresh() {
    getSharedQueue()
      .then((list) => {
        setItems(list);
        setSelections((prev) => {
          const next = { ...prev };
          for (const item of list) {
            if (!next[item.id] && item.automatic_apartment_code) {
              const auto = item.apartment_options.find(
                (o) => o.apartment_code === item.automatic_apartment_code,
              );
              if (auto) next[item.id] = auto.apartment_id;
            }
          }
          return next;
        });
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load shared queue."));
  }

  useEffect(refresh, []);

  async function resolve(item: SharedQueueItem) {
    setErrors((prev) => ({ ...prev, [item.id]: "" }));

    try {
      const result = await resolveSharedQueueItem(item.id, {
        apartment_id: selections[item.id] || null,
        note: notes[item.id] || null,
      });
      refresh();
      showToast(`Assigned to ${result.apartment_code}.`);
    } catch (err) {
      const message =
        err instanceof ApiError
          ? typeof err.detail === "string"
            ? err.detail
            : "Could not resolve this item."
          : err instanceof Error
            ? err.message
            : "Could not resolve this item.";
      setErrors((prev) => ({ ...prev, [item.id]: message }));
    }
  }

  if (error) return <p className="error">{error}</p>;
  if (!items) {
    return (
      <div>
        <h1>Shared inventory queue</h1>
        <section className="card">
          <SkeletonRows />
        </section>
      </div>
    );
  }

  return (
    <div>
      <h1>Shared inventory queue</h1>
      <p className="subtitle">
        Airbnb sells a shared pool (e.g. G2/G6) as one listing — an event here doesn't say which
        physical apartment it's for until it's resolved. Exactly one apartment free auto-assigns;
        both free needs your pick; both busy is blocked.
      </p>

      {items.length === 0 ? (
        <section className="card">
          <EmptyState title="Nothing pending" />
        </section>
      ) : (
        items.map((item) => (
          <section className="card" key={item.id}>
            <div className="row-between">
              <div>
                <p className="eyebrow">{item.group_code}</p>
                <strong>Event {item.external_event_id}</strong>
                <span className={`pill ${DECISION_PILL[item.decision]}`} style={{ marginLeft: 8 }}>
                  {item.decision.replace("_", " ")}
                </span>
                <p className="subtitle">
                  {item.check_in} → {item.check_out}
                </p>
              </div>
            </div>

            <div className="chip-row chip-row-spaced">
              {item.apartment_options.map((option) => (
                <label
                  key={option.apartment_id}
                  className={`chip chip-radio ${option.available ? "" : "chip-radio-disabled"}`}
                >
                  <input
                    type="radio"
                    name={`apartment-${item.id}`}
                    disabled={!option.available}
                    checked={selections[item.id] === option.apartment_id}
                    onChange={() =>
                      setSelections((prev) => ({ ...prev, [item.id]: option.apartment_id }))
                    }
                  />
                  {option.apartment_code} {option.available ? "" : "(occupied)"}
                </label>
              ))}
            </div>

            {item.decision !== "CONFLICT" && (
              <div className="form-grid">
                <label>
                  Note (optional)
                  <input
                    type="text"
                    value={notes[item.id] ?? ""}
                    onChange={(e) => setNotes((prev) => ({ ...prev, [item.id]: e.target.value }))}
                  />
                </label>
                <button
                  className="primary"
                  disabled={!selections[item.id]}
                  onClick={() => resolve(item)}
                >
                  <Check size={16} />
                  Assign
                </button>
              </div>
            )}

            {item.decision === "CONFLICT" && (
              <p className="error">Both apartments are occupied — assignment is blocked.</p>
            )}

            {errors[item.id] && <p className="error">{errors[item.id]}</p>}
          </section>
        ))
      )}
    </div>
  );
}
