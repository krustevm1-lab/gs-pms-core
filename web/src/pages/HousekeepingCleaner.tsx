import { CheckCircle2, ChevronLeft, ChevronRight, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { getCleanerHousekeeping, markCleanerClean, markCleanerPending } from "../api";
import logo from "../assets/logo.png";
import type { CleaningTaskItem, CleaningTaskType } from "../types";

const WEEKDAYS_BG = ["Неделя", "Понеделник", "Вторник", "Сряда", "Четвъртък", "Петък", "Събота"];
const MONTHS_BG = [
  "януари", "февруари", "март", "април", "май", "юни",
  "юли", "август", "септември", "октомври", "ноември", "декември",
];

const TASK_LABELS: Record<CleaningTaskType, string> = {
  ARRIVAL: "Настаняване + Зареждане",
  DEPARTURE: "ЧО (Чек-аут)",
  INTERIM: "Междинно почистване",
};

const TASK_CARD_CLASS: Record<CleaningTaskType, string> = {
  ARRIVAL: "cleaner-card-arrival",
  DEPARTURE: "cleaner-card-departure",
  INTERIM: "cleaner-card-interim",
};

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

function formatDateBg(iso: string): string {
  const d = new Date(iso + "T00:00:00");
  return `${d.getDate()} ${MONTHS_BG[d.getMonth()]}, ${WEEKDAYS_BG[d.getDay()]}`;
}

function hourNote(item: CleaningTaskItem): string | null {
  if (!item.hour) return null;
  if (item.task_type === "DEPARTURE") return `След ${item.hour}ч.`;
  if (item.task_type === "ARRIVAL") return `До ${item.hour}ч.`;
  return null;
}

function taskKey(item: CleaningTaskItem): string {
  return `${item.reservation_id}:${item.task_type}`;
}

export default function HousekeepingCleaner() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token");

  const [date, setDate] = useState(todayIso());
  const [items, setItems] = useState<CleaningTaskItem[] | null>(null);
  const [error, setError] = useState("");
  const [busyKey, setBusyKey] = useState<string | null>(null);

  function refresh() {
    if (!token) return;
    setItems(null);
    getCleanerHousekeeping(token, date)
      .then(setItems)
      .catch(() => setError("Възникна грешка. Опитайте отново."));
  }

  useEffect(refresh, [token, date]);

  async function handleMarkClean(item: CleaningTaskItem) {
    if (!token) return;
    const key = taskKey(item);
    setBusyKey(key);
    try {
      const updated = await markCleanerClean(item.reservation_id, item.task_type, token);
      setItems((prev) => (prev ? prev.map((i) => (taskKey(i) === taskKey(updated) ? updated : i)) : prev));
    } catch {
      setError("Възникна грешка. Опитайте отново.");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleMarkPending(item: CleaningTaskItem) {
    if (!token) return;
    const key = taskKey(item);
    setBusyKey(key);
    try {
      const updated = await markCleanerPending(item.reservation_id, item.task_type, token);
      setItems((prev) => (prev ? prev.map((i) => (taskKey(i) === taskKey(updated) ? updated : i)) : prev));
    } catch {
      setError("Възникна грешка. Опитайте отново.");
    } finally {
      setBusyKey(null);
    }
  }

  if (!token) {
    return (
      <div className="cleaner-page">
        <p className="error">Невалидна връзка. Моля, свържете се с администратора.</p>
      </div>
    );
  }

  const isToday = date === todayIso();
  const pendingCount = items?.filter((i) => i.status === "PENDING").length ?? 0;

  return (
    <div className="cleaner-page">
      <header className="cleaner-header">
        <img src={logo} alt="GS Apartments" className="brand-mark" width={34} height={34} />
        <div>
          <h1 className="no-margin">Почистване</h1>
          <p className="subtitle no-margin">Апартаменти за преглед и почистване</p>
        </div>
      </header>

      <div className="cleaner-day-nav">
        <button className="secondary" onClick={() => setDate((d) => shiftDate(d, -1))} aria-label="Предишен ден">
          <ChevronLeft size={16} />
        </button>
        <div className="cleaner-day-label">
          <strong>{isToday ? "Днес" : "Ден"}: {formatDateBg(date)}</strong>
          {!isToday && (
            <button className="link-button" onClick={() => setDate(todayIso())}>
              Днес
            </button>
          )}
        </div>
        <button className="secondary" onClick={() => setDate((d) => shiftDate(d, 1))} aria-label="Следващ ден">
          <ChevronRight size={16} />
        </button>
      </div>

      {error && <p className="error">{error}</p>}

      {items && (
        <div className="cleaner-summary">
          <div className="cleaner-stat">
            <strong>{items.length}</strong>
            <span className="subtitle">задачи общо</span>
          </div>
          <div className="cleaner-stat">
            <strong>{pendingCount}</strong>
            <span className="subtitle">за почистване</span>
          </div>
        </div>
      )}

      {!items ? (
        <p className="subtitle">Зареждане…</p>
      ) : items.length === 0 ? (
        <p className="subtitle">Няма нищо за почистване на този ден.</p>
      ) : (
        items.map((item) => {
          const key = taskKey(item);
          const note = hourNote(item);

          return (
            <div
              key={key}
              className={`cleaner-card ${TASK_CARD_CLASS[item.task_type]}${item.status === "DONE" ? " done" : ""}`}
            >
              <div className="cleaner-card-top">
                <span className="cleaner-card-apartment">{item.apartment_code}</span>
                <span className={`pill ${item.status === "DONE" ? "pill-active" : "pill-pending"}`}>
                  {item.status === "DONE" ? "Почистено" : "За почистване"}
                </span>
              </div>
              <p className="cleaner-card-detail">{TASK_LABELS[item.task_type]}</p>
              {note && <p className="cleaner-card-detail cleaner-card-hour">{note}</p>}
              <p className="cleaner-card-detail">Гост: {item.guest_name ?? "—"}</p>

              {item.status === "PENDING" ? (
                <button
                  className="cleaner-card-button cleaner-card-button-clean"
                  onClick={() => handleMarkClean(item)}
                  disabled={busyKey === key}
                >
                  <CheckCircle2 size={18} />
                  {busyKey === key ? "Запазване…" : "Почистено"}
                </button>
              ) : (
                <button
                  className="cleaner-card-button cleaner-card-button-undo"
                  onClick={() => handleMarkPending(item)}
                  disabled={busyKey === key}
                >
                  <RotateCcw size={16} />
                  {busyKey === key ? "Запазване…" : "Отмени"}
                </button>
              )}
            </div>
          );
        })
      )}
    </div>
  );
}
