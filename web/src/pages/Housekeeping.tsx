import { Copy, Sparkles, Undo2 } from "lucide-react";
import { useEffect, useState } from "react";
import { getHousekeeping, getHousekeepingCleanerLink, markClean, markPending } from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { HousekeepingItem } from "../types";

export default function Housekeeping() {
  const showToast = useToast();
  const [items, setItems] = useState<HousekeepingItem[] | null>(null);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [copyingLink, setCopyingLink] = useState(false);

  function refresh() {
    getHousekeeping()
      .then(setItems)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load housekeeping."));
  }

  useEffect(refresh, []);

  async function handleCopyCleanerLink() {
    setCopyingLink(true);
    try {
      const { token } = await getHousekeepingCleanerLink();
      const link = `${window.location.origin}/housekeeping-cleaner?token=${token}`;
      await navigator.clipboard.writeText(link);
      showToast("Cleaner link copied — no login needed, works in Bulgarian.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not get the cleaner link.", "error");
    } finally {
      setCopyingLink(false);
    }
  }

  async function handleMarkClean(reservationId: string) {
    setBusyId(reservationId);
    try {
      const updated = await markClean(reservationId, null);
      setItems((prev) => (prev ? prev.map((i) => (i.reservation_id === updated.reservation_id ? updated : i)) : prev));
      showToast("Marked clean.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update.", "error");
    } finally {
      setBusyId(null);
    }
  }

  async function handleMarkPending(reservationId: string) {
    setBusyId(reservationId);
    try {
      const updated = await markPending(reservationId);
      setItems((prev) => (prev ? prev.map((i) => (i.reservation_id === updated.reservation_id ? updated : i)) : prev));
      showToast("Reverted to pending.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update.", "error");
    } finally {
      setBusyId(null);
    }
  }

  if (error) return <p className="error">{error}</p>;

  const pendingCount = items?.filter((i) => i.status === "PENDING").length ?? 0;

  return (
    <div>
      <h1>Housekeeping</h1>
      <p className="subtitle">
        Checkouts from the last few days through the next two weeks — mark an apartment clean once
        it's ready for the next guest.
      </p>

      <section className="card row-between">
        <div>
          <p className="eyebrow">For cleaning staff</p>
          <h2 className="no-margin">Cleaner link</h2>
          <p className="subtitle no-margin">
            A Bulgarian, no-login page for the cleaning staff themselves — copy the link and send it
            once, they just bookmark it.
          </p>
        </div>
        <button className="secondary" onClick={handleCopyCleanerLink} disabled={copyingLink}>
          <Copy size={15} />
          {copyingLink ? "Copying…" : "Copy link"}
        </button>
      </section>

      <section className="card">
        {items && (
          <p className="subtitle">
            {items.length} checkout{items.length === 1 ? "" : "s"}
            {pendingCount > 0 && ` — ${pendingCount} pending`}
          </p>
        )}

        {!items ? (
          <SkeletonRows />
        ) : items.length === 0 ? (
          <EmptyState
            title="Nothing to clean right now"
            subtitle="No checkouts in the last few days or the next two weeks."
          />
        ) : (
          <table>
            <thead>
              <tr>
                <th>Apartment</th>
                <th>Checkout</th>
                <th>Guest</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.reservation_id} className={item.status === "DONE" ? "muted" : ""}>
                  <td>{item.apartment_code}</td>
                  <td className="date-col">{item.check_out}</td>
                  <td>{item.guest_name ?? "—"}</td>
                  <td>
                    <span className={`pill ${item.status === "DONE" ? "pill-active" : "pill-pending"}`}>
                      {item.status === "DONE" ? "Clean" : "Pending"}
                    </span>
                  </td>
                  <td>
                    {item.status === "PENDING" ? (
                      <button
                        className="link-button"
                        onClick={() => handleMarkClean(item.reservation_id)}
                        disabled={busyId === item.reservation_id}
                      >
                        <Sparkles size={13} />
                        Mark clean
                      </button>
                    ) : (
                      <button
                        className="link-button"
                        onClick={() => handleMarkPending(item.reservation_id)}
                        disabled={busyId === item.reservation_id}
                      >
                        <Undo2 size={13} />
                        Undo
                      </button>
                    )}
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
