import { CheckCircle2, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { getCleanerHousekeeping, markCleanerClean, markCleanerPending } from "../api";
import logo from "../assets/logo.png";
import type { HousekeepingItem } from "../types";

export default function HousekeepingCleaner() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token");

  const [items, setItems] = useState<HousekeepingItem[] | null>(null);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  function refresh() {
    if (!token) return;
    getCleanerHousekeeping(token)
      .then(setItems)
      .catch(() => setError("Възникна грешка. Опитайте отново."));
  }

  useEffect(refresh, [token]);

  async function handleMarkClean(reservationId: string) {
    if (!token) return;
    setBusyId(reservationId);
    try {
      const updated = await markCleanerClean(reservationId, token);
      setItems((prev) => (prev ? prev.map((i) => (i.reservation_id === updated.reservation_id ? updated : i)) : prev));
    } catch {
      setError("Възникна грешка. Опитайте отново.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleMarkPending(reservationId: string) {
    if (!token) return;
    setBusyId(reservationId);
    try {
      const updated = await markCleanerPending(reservationId, token);
      setItems((prev) => (prev ? prev.map((i) => (i.reservation_id === updated.reservation_id ? updated : i)) : prev));
    } catch {
      setError("Възникна грешка. Опитайте отново.");
    } finally {
      setBusyId(null);
    }
  }

  if (!token) {
    return (
      <div className="cleaner-page">
        <p className="error">Невалидна връзка. Моля, свържете се с администратора.</p>
      </div>
    );
  }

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

      {error && <p className="error">{error}</p>}

      {items && (
        <div className="cleaner-summary">
          <div className="cleaner-stat">
            <strong>{items.length}</strong>
            <span className="subtitle">напускания общо</span>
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
        <p className="subtitle">Няма нищо за почистване в момента.</p>
      ) : (
        items.map((item) => (
          <div key={item.reservation_id} className={`cleaner-card${item.status === "DONE" ? " done" : ""}`}>
            <div className="cleaner-card-top">
              <span className="cleaner-card-apartment">{item.apartment_code}</span>
              <span className={`pill ${item.status === "DONE" ? "pill-active" : "pill-pending"}`}>
                {item.status === "DONE" ? "Почистено" : "За почистване"}
              </span>
            </div>
            <p className="cleaner-card-detail">Напускане: {item.check_out}</p>
            <p className="cleaner-card-detail">Гост: {item.guest_name ?? "—"}</p>

            {item.status === "PENDING" ? (
              <button
                className="cleaner-card-button cleaner-card-button-clean"
                onClick={() => handleMarkClean(item.reservation_id)}
                disabled={busyId === item.reservation_id}
              >
                <CheckCircle2 size={18} />
                {busyId === item.reservation_id ? "Запазване…" : "Почистено"}
              </button>
            ) : (
              <button
                className="cleaner-card-button cleaner-card-button-undo"
                onClick={() => handleMarkPending(item.reservation_id)}
                disabled={busyId === item.reservation_id}
              >
                <RotateCcw size={16} />
                {busyId === item.reservation_id ? "Запазване…" : "Отмени"}
              </button>
            )}
          </div>
        ))
      )}
    </div>
  );
}
