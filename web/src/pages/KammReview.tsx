import { Check, Loader2, RefreshCw, X } from "lucide-react";
import { useEffect, useState } from "react";
import {
  dismissUnmatchedKammItem,
  getApartments,
  getUnmatchedKammItems,
  resolveUnmatchedKammItem,
  syncGmailAirbnbConfirmations,
  syncGmailKammNotifications,
} from "../api";
import mascot from "../assets/mascot.png";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { Apartment, GmailSyncResult, UnmatchedImportItem } from "../types";

const KAMM_CODES = ["76", "77", "78", "92", "28", "29"];

// Which physical apartments a Beds24 KAMM room type actually covers - Love
// and Presidential are the same 4 apartments marketed under two listing
// names (see gs-pms-kamm-quantities-decision memory), so both map to the
// same set. Only narrows the picker; the exact apartment is still a human
// call.
const KAMM_ROOM_TYPE_APARTMENTS: Record<string, string[]> = {
  "One-Bedroom Apartment": ["28", "29"],
  "Love Apartment": ["76", "77", "78", "92"],
  "Presidential Top Floor Apartment": ["76", "77", "78", "92"],
};

type Draft = { apartment_id: string; check_in: string; check_out: string; guest_name: string };

export default function KammReview() {
  const showToast = useToast();
  const [items, setItems] = useState<UnmatchedImportItem[]>([]);
  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [loading, setLoading] = useState(true);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [syncing, setSyncing] = useState<"kamm" | "airbnb" | null>(null);
  const [syncResult, setSyncResult] = useState<{ source: string; result: GmailSyncResult } | null>(null);
  const [syncError, setSyncError] = useState("");
  const [dismissingId, setDismissingId] = useState<string | null>(null);

  function refresh() {
    setLoading(true);
    Promise.all([getUnmatchedKammItems(), getApartments()])
      .then(([queueItems, allApartments]) => {
        setItems(queueItems);
        setApartments(allApartments);
        setDrafts((prev) => {
          const next = { ...prev };
          for (const item of queueItems) {
            if (!next[item.id]) {
              next[item.id] = {
                apartment_id: "",
                check_in: item.check_in ?? "",
                check_out: item.check_out ?? "",
                guest_name: item.guest_name ?? "",
              };
            }
          }
          return next;
        });
      })
      .finally(() => setLoading(false));
  }

  useEffect(refresh, []);

  // Candidates are the room type actually booked; alternates are the other
  // KAMM apartments, for when the usual ones are full (same green/yellow
  // split as the Calendar page's placement UI - this dropdown needs the
  // same escape hatch, not just the click-to-place flow there).
  function apartmentsFor(item: UnmatchedImportItem): { candidates: Apartment[]; alternates: Apartment[] } {
    const roomTypeCodes = item.room_type_label ? KAMM_ROOM_TYPE_APARTMENTS[item.room_type_label] : undefined;
    if (roomTypeCodes) {
      return {
        candidates: apartments.filter((a) => roomTypeCodes.includes(a.code)),
        alternates: apartments.filter((a) => KAMM_CODES.includes(a.code) && !roomTypeCodes.includes(a.code)),
      };
    }
    // KAMM's Booking notification is only ever for the KAMM property; an Airbnb-only
    // booking could belong to any apartment, so it isn't restricted the same way.
    if (item.channel === "BOOKING") {
      return { candidates: apartments.filter((a) => KAMM_CODES.includes(a.code)), alternates: [] };
    }
    return { candidates: apartments, alternates: [] };
  }

  function draftFor(item: UnmatchedImportItem): Draft {
    return (
      drafts[item.id] ?? {
        apartment_id: "",
        check_in: item.check_in ?? "",
        check_out: item.check_out ?? "",
        guest_name: item.guest_name ?? "",
      }
    );
  }

  function updateDraft(id: string, patch: Partial<Draft>) {
    setDrafts((prev) => {
      const base = prev[id] ?? { apartment_id: "", check_in: "", check_out: "", guest_name: "" };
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
        guest_name: draft.guest_name || null,
      });
      refresh();
      showToast(`Resolved reservation ${item.external_reservation_id}.`);
    } catch (err) {
      setErrors((prev) => ({
        ...prev,
        [item.id]: err instanceof Error ? err.message : "Could not resolve this item.",
      }));
    }
  }

  async function dismiss(item: UnmatchedImportItem) {
    setDismissingId(item.id);
    setErrors((prev) => ({ ...prev, [item.id]: "" }));
    try {
      await dismissUnmatchedKammItem(item.id);
      refresh();
      showToast(`Dismissed ${item.external_reservation_id} without creating a reservation.`);
    } catch (err) {
      setErrors((prev) => ({
        ...prev,
        [item.id]: err instanceof Error ? err.message : "Could not dismiss this item.",
      }));
    } finally {
      setDismissingId(null);
    }
  }

  async function runSync(source: "kamm" | "airbnb") {
    setSyncing(source);
    setSyncError("");
    try {
      const result =
        source === "kamm" ? await syncGmailKammNotifications() : await syncGmailAirbnbConfirmations();
      setSyncResult({ source, result });
      refresh();
    } catch (err) {
      setSyncError(err instanceof Error ? err.message : "Could not sync Gmail.");
    } finally {
      setSyncing(null);
    }
  }

  return (
    <div>
      <h1>KAMM review queue</h1>
      <p className="subtitle">
        Booking's notification email for KAMM only ever carries a reservation number and a link to
        the extranet — no guest name, check-out date, or room. Airbnb-only bookings that don't
        match an existing reservation by exact dates land here too. Complete each item below.
      </p>

      <section className="card">
        <div className="row-between">
          <div>
            <p className="eyebrow">Gmail import</p>
            <h2>Sync now</h2>
          </div>
          <div className="button-row">
            <button
              className="secondary"
              disabled={syncing !== null}
              onClick={() => runSync("kamm")}
            >
              {syncing === "kamm" ? <Loader2 size={15} className="spin" /> : <RefreshCw size={15} />}
              {syncing === "kamm" ? "Syncing…" : "Sync KAMM Booking emails"}
            </button>
            <button
              className="secondary"
              disabled={syncing !== null}
              onClick={() => runSync("airbnb")}
            >
              {syncing === "airbnb" ? <Loader2 size={15} className="spin" /> : <RefreshCw size={15} />}
              {syncing === "airbnb" ? "Syncing…" : "Sync Airbnb confirmations"}
            </button>
          </div>
        </div>
        {syncing && (
          <div className="sync-mascot-banner">
            <img src={mascot} alt="" className="sync-mascot" aria-hidden="true" />
            <p>{syncing === "kamm" ? "Checking KAMM Booking emails…" : "Checking Airbnb confirmations…"}</p>
          </div>
        )}
        {!syncing && syncResult && (
          <p className="subtitle">
            {syncResult.source === "kamm" ? "KAMM Booking" : "Airbnb confirmation"} sync: checked{" "}
            {syncResult.result.messages_seen} email(s)
            {syncResult.result.enriched > 0 && `, enriched ${syncResult.result.enriched}`}
            {syncResult.result.queued_for_review > 0 && `, queued ${syncResult.result.queued_for_review} for review`}
            {syncResult.result.skipped > 0 && `, skipped ${syncResult.result.skipped}`}.
          </p>
        )}
        {syncError && <p className="error">{syncError}</p>}
      </section>

      {loading ? (
        <section className="card">
          <SkeletonRows />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState title="Nothing pending" subtitle="Every KAMM notification has been resolved." />
        </section>
      ) : (
        items.map((item) => {
          const draft = draftFor(item);
          return (
            <section className="card" key={item.id}>
              <div className="row-between">
                <div>
                  <p className="eyebrow">
                    {item.external_reservation_id.startsWith("beds24-")
                      ? "Beds24 · webhook"
                      : item.channel === "BOOKING"
                        ? "KAMM · Booking"
                        : "Airbnb · confirmation email"}
                  </p>
                  <strong>Reservation {item.external_reservation_id}</strong>
                  <span className="pill pill-pending" style={{ marginLeft: 8 }}>
                    PENDING
                  </span>
                  <p className="subtitle">{item.reason}</p>
                  {item.room_type_label && <p className="subtitle">Room type: {item.room_type_label}</p>}
                  {(item.guest_name || item.price || item.commission) && (
                    <p className="subtitle">
                      {item.guest_name && `Guest: ${item.guest_name}`}
                      {item.guest_name && (item.price || item.commission) && " · "}
                      {item.price && `Price: ${item.price} ${item.currency ?? ""}`.trim()}
                      {item.price && item.commission && " · "}
                      {item.commission && `Commission: ${item.commission} ${item.currency ?? ""}`.trim()}
                    </p>
                  )}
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
                    {(() => {
                      const { candidates, alternates } = apartmentsFor(item);
                      if (alternates.length === 0) {
                        return candidates.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.code}
                          </option>
                        ));
                      }
                      return (
                        <>
                          <optgroup label="Usual room type">
                            {candidates.map((a) => (
                              <option key={a.id} value={a.id}>
                                {a.code}
                              </option>
                            ))}
                          </optgroup>
                          <optgroup label="Other KAMM apartments (if usual is full)">
                            {alternates.map((a) => (
                              <option key={a.id} value={a.id}>
                                {a.code}
                              </option>
                            ))}
                          </optgroup>
                        </>
                      );
                    })()}
                  </select>
                </label>

                <label>
                  Check-in {item.check_in && <span title="From the email - not necessarily confirmed">(hint)</span>}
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

                <label>
                  Guest name
                  <input
                    type="text"
                    value={draft.guest_name}
                    onChange={(e) => updateDraft(item.id, { guest_name: e.target.value })}
                    placeholder="Optional"
                  />
                </label>

                <button className="primary" onClick={() => resolve(item)}>
                  <Check size={16} />
                  Resolve
                </button>

                <button
                  className="secondary"
                  onClick={() => dismiss(item)}
                  disabled={dismissingId === item.id}
                  title="Give up on this one - no reservation will be created, no revenue recorded"
                >
                  <X size={16} />
                  {dismissingId === item.id ? "Dismissing…" : "Dismiss"}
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
