import { Check, Clock, Copy, Pencil, Sparkles, Undo2, X } from "lucide-react";
import { useEffect, useState } from "react";
import {
  getHousekeeping,
  getHousekeepingActivity,
  getHousekeepingCleanerLink,
  markClean,
  markPending,
  updateReservationCheckInTime,
  updateReservationCheckOutTime,
} from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { CleaningTaskItem, CleaningTaskType } from "../types";

const TASK_LABELS: Record<CleaningTaskType, string> = {
  ARRIVAL: "Arrival",
  DEPARTURE: "Departure",
  INTERIM: "Interim clean",
};

function taskKey(item: Pick<CleaningTaskItem, "reservation_id" | "task_type">): string {
  return `${item.reservation_id}:${item.task_type}`;
}

export default function Housekeeping() {
  const showToast = useToast();
  const [items, setItems] = useState<CleaningTaskItem[] | null>(null);
  const [activity, setActivity] = useState<CleaningTaskItem[] | null>(null);
  const [error, setError] = useState("");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [copyingLink, setCopyingLink] = useState(false);
  const [editingHourKey, setEditingHourKey] = useState<string | null>(null);
  const [hourDraft, setHourDraft] = useState("");
  const [savingHourKey, setSavingHourKey] = useState<string | null>(null);

  function refresh() {
    getHousekeeping()
      .then(setItems)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load housekeeping."));
    getHousekeepingActivity().then(setActivity);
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

  async function handleMarkClean(item: CleaningTaskItem) {
    const key = taskKey(item);
    setBusyKey(key);
    try {
      await markClean(item.reservation_id, item.task_type, null);
      showToast("Marked clean.");
      refresh();
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update.", "error");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleMarkPending(item: CleaningTaskItem) {
    const key = taskKey(item);
    setBusyKey(key);
    try {
      await markPending(item.reservation_id, item.task_type);
      showToast("Reverted to pending.");
      refresh();
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update.", "error");
    } finally {
      setBusyKey(null);
    }
  }

  function startEditingHour(item: CleaningTaskItem) {
    setEditingHourKey(taskKey(item));
    setHourDraft(item.hour ?? "");
  }

  async function saveHour(item: CleaningTaskItem) {
    const key = taskKey(item);
    setSavingHourKey(key);
    try {
      const time = hourDraft || null;
      if (item.task_type === "ARRIVAL") {
        await updateReservationCheckInTime(item.reservation_id, time);
      } else if (item.task_type === "DEPARTURE") {
        await updateReservationCheckOutTime(item.reservation_id, time);
      }
      setEditingHourKey(null);
      showToast("Time saved.");
      refresh();
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not save.", "error");
    } finally {
      setSavingHourKey(null);
    }
  }

  if (error) return <p className="error">{error}</p>;

  const pendingCount = items?.filter((i) => i.status === "PENDING").length ?? 0;

  return (
    <div>
      <h1>Housekeeping</h1>
      <p className="subtitle">
        Arrival prep, checkouts, and interim cleans from the last few days through the next two weeks —
        mark a task done once it's handled.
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
            {items.length} task{items.length === 1 ? "" : "s"}
            {pendingCount > 0 && ` — ${pendingCount} pending`}
          </p>
        )}

        {!items ? (
          <SkeletonRows />
        ) : items.length === 0 ? (
          <EmptyState
            title="Nothing to clean right now"
            subtitle="No tasks in the last few days or the next two weeks."
          />
        ) : (
          <table>
            <thead>
              <tr>
                <th>Apartment</th>
                <th>Task</th>
                <th>Date</th>
                <th>Hour</th>
                <th>Guest</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => {
                const key = taskKey(item);
                const hourEditable = item.task_type !== "INTERIM";

                return (
                  <tr key={key} className={item.status === "DONE" ? "muted" : ""}>
                    <td>{item.apartment_code}</td>
                    <td>{TASK_LABELS[item.task_type]}</td>
                    <td className="date-col">{item.task_date}</td>
                    <td>
                      {!hourEditable ? (
                        "—"
                      ) : editingHourKey === key ? (
                        <div className="inline-edit-row">
                          <input
                            type="time"
                            value={hourDraft}
                            onChange={(e) => setHourDraft(e.target.value)}
                            autoFocus
                          />
                          <button
                            className="icon-button"
                            onClick={() => saveHour(item)}
                            disabled={savingHourKey === key}
                            aria-label="Save"
                          >
                            <Check size={13} />
                          </button>
                          <button
                            className="icon-button"
                            onClick={() => setEditingHourKey(null)}
                            aria-label="Cancel edit"
                          >
                            <X size={13} />
                          </button>
                        </div>
                      ) : (
                        <button className="cell-edit-trigger" onClick={() => startEditingHour(item)}>
                          <Clock size={12} />
                          {item.hour ?? "—"}
                          <Pencil size={12} />
                        </button>
                      )}
                    </td>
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
                          onClick={() => handleMarkClean(item)}
                          disabled={busyKey === key}
                        >
                          <Sparkles size={13} />
                          Mark clean
                        </button>
                      ) : (
                        <button
                          className="link-button"
                          onClick={() => handleMarkPending(item)}
                          disabled={busyKey === key}
                        >
                          <Undo2 size={13} />
                          Undo
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>

      <section className="card">
        <p className="eyebrow">Recent activity</p>
        <h2>What the cleaner did</h2>
        {!activity ? (
          <SkeletonRows count={3} />
        ) : activity.length === 0 ? (
          <EmptyState title="Nothing marked clean yet" />
        ) : (
          <table>
            <thead>
              <tr>
                <th>Apartment</th>
                <th>Task</th>
                <th>Completed at</th>
              </tr>
            </thead>
            <tbody>
              {activity.map((item) => (
                <tr key={`${taskKey(item)}:activity`}>
                  <td>{item.apartment_code}</td>
                  <td>{TASK_LABELS[item.task_type]}</td>
                  <td className="date-col">{item.completed_at ? new Date(item.completed_at).toLocaleString() : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
