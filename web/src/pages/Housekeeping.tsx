import { Check, ChevronLeft, ChevronRight, Clock, Copy, Pencil, Sparkles, Undo2, X } from "lucide-react";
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

const TASK_CARD_CLASS: Record<CleaningTaskType, string> = {
  ARRIVAL: "cleaner-card-arrival",
  DEPARTURE: "cleaner-card-departure",
  INTERIM: "cleaner-card-interim",
};

function taskKey(item: Pick<CleaningTaskItem, "reservation_id" | "task_type">): string {
  return `${item.reservation_id}:${item.task_type}`;
}

function pad(n: number): string {
  return String(n).padStart(2, "0");
}

function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function shiftDate(iso: string, deltaDays: number): string {
  const d = new Date(iso + "T00:00:00");
  d.setDate(d.getDate() + deltaDays);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function formatDate(iso: string): string {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
}

function hourNote(item: CleaningTaskItem): string | null {
  if (!item.hour) return null;
  if (item.task_type === "DEPARTURE") return `After ${item.hour}`;
  if (item.task_type === "ARRIVAL") return `By ${item.hour}`;
  return null;
}

export default function Housekeeping() {
  const showToast = useToast();
  const [date, setDate] = useState(todayIso());
  const [items, setItems] = useState<CleaningTaskItem[] | null>(null);
  const [activity, setActivity] = useState<CleaningTaskItem[] | null>(null);
  const [error, setError] = useState("");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [copyingLink, setCopyingLink] = useState(false);
  const [editingHourKey, setEditingHourKey] = useState<string | null>(null);
  const [hourDraft, setHourDraft] = useState("");
  const [savingHourKey, setSavingHourKey] = useState<string | null>(null);

  function refresh() {
    setItems(null);
    getHousekeeping(date)
      .then(setItems)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load housekeeping."));
    getHousekeepingActivity().then(setActivity);
  }

  useEffect(refresh, [date]);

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

  const isToday = date === todayIso();
  const pendingCount = items?.filter((i) => i.status === "PENDING").length ?? 0;

  return (
    <div>
      <h1>Housekeeping</h1>
      <p className="subtitle">
        Arrival prep, checkouts, and interim cleans, one day at a time — mark a task done once it's
        handled.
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

      <div className="cleaner-day-nav">
        <button className="secondary" onClick={() => setDate((d) => shiftDate(d, -1))} aria-label="Previous day">
          <ChevronLeft size={16} />
        </button>
        <div className="cleaner-day-label">
          <strong>{isToday ? "Today" : "Day"}: {formatDate(date)}</strong>
          {!isToday && (
            <button className="link-button" onClick={() => setDate(todayIso())}>
              Today
            </button>
          )}
        </div>
        <button className="secondary" onClick={() => setDate((d) => shiftDate(d, 1))} aria-label="Next day">
          <ChevronRight size={16} />
        </button>
      </div>

      {items && (
        <div className="cleaner-summary">
          <div className="cleaner-stat">
            <strong>{items.length}</strong>
            <span className="subtitle">tasks today</span>
          </div>
          <div className="cleaner-stat">
            <strong>{pendingCount}</strong>
            <span className="subtitle">pending</span>
          </div>
        </div>
      )}

      {!items ? (
        <section className="card">
          <SkeletonRows />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState title="Nothing to clean today" />
        </section>
      ) : (
        items.map((item) => {
          const key = taskKey(item);
          const note = hourNote(item);
          const hourEditable = item.task_type !== "INTERIM";

          return (
            <div
              key={key}
              className={`cleaner-card ${TASK_CARD_CLASS[item.task_type]}${item.status === "DONE" ? " done" : ""}`}
            >
              <div className="cleaner-card-top">
                <span className="cleaner-card-apartment">{item.apartment_code}</span>
                <span className={`pill ${item.status === "DONE" ? "pill-active" : "pill-pending"}`}>
                  {item.status === "DONE" ? "Clean" : "Pending"}
                </span>
              </div>
              <p className="cleaner-card-detail">{TASK_LABELS[item.task_type]}</p>
              <p className="cleaner-card-detail">Guest: {item.guest_name ?? "—"}</p>

              <p className="cleaner-card-detail cleaner-card-hour">
                {!hourEditable ? null : editingHourKey === key ? (
                  <span className="inline-edit-row">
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
                    <button className="icon-button" onClick={() => setEditingHourKey(null)} aria-label="Cancel edit">
                      <X size={13} />
                    </button>
                  </span>
                ) : (
                  <button className="cleaner-card-hour-trigger" onClick={() => startEditingHour(item)}>
                    <Clock size={14} />
                    {note ?? "Set hour"}
                    <Pencil size={12} />
                  </button>
                )}
              </p>

              {item.status === "PENDING" ? (
                <button
                  className="cleaner-card-button cleaner-card-button-clean"
                  onClick={() => handleMarkClean(item)}
                  disabled={busyKey === key}
                >
                  <Sparkles size={18} />
                  {busyKey === key ? "Saving…" : "Mark clean"}
                </button>
              ) : (
                <button
                  className="cleaner-card-button cleaner-card-button-undo"
                  onClick={() => handleMarkPending(item)}
                  disabled={busyKey === key}
                >
                  <Undo2 size={16} />
                  {busyKey === key ? "Saving…" : "Undo"}
                </button>
              )}
            </div>
          );
        })
      )}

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
