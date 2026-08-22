import { LogOut } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getOwnerSession, getOwnPortalLedger, ownerLogout } from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import logo from "../assets/logo.png";
import type { OwnerLedgerGroup, OwnerLedgerRow } from "../types";

const MONTHS_BG = [
  "Януари", "Февруари", "Март", "Април", "Май", "Юни",
  "Юли", "Август", "Септември", "Октомври", "Ноември", "Декември",
];

function monthKey(dateStr: string): string {
  return dateStr.slice(0, 7);
}

function monthLabel(key: string): string {
  const [year, month] = key.split("-").map(Number);
  return `${MONTHS_BG[month - 1]} ${year}`;
}

function money(value: string | null): string {
  return value ?? "—";
}

function sum(values: (string | null)[]): number {
  return values.reduce((total, v) => total + (v ? Number(v) : 0), 0);
}

function groupByMonth(rows: OwnerLedgerRow[]): [string, OwnerLedgerRow[]][] {
  const groups = new Map<string, OwnerLedgerRow[]>();
  for (const row of rows) {
    const key = monthKey(row.check_in);
    const list = groups.get(key) ?? [];
    list.push(row);
    groups.set(key, list);
  }
  return [...groups.entries()].sort(([a], [b]) => a.localeCompare(b));
}

export default function OwnerPortal() {
  const navigate = useNavigate();
  const [ownerName, setOwnerName] = useState<string | null>(null);
  const [groups, setGroups] = useState<OwnerLedgerGroup[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getOwnerSession()
      .then((result) => {
        if (!result.authenticated || !result.owner) {
          navigate("/owner-login");
          return;
        }
        setOwnerName(result.owner.name);
      })
      .catch(() => navigate("/owner-login"));

    getOwnPortalLedger()
      .then(setGroups)
      .catch(() => setError("Възникна грешка. Опитайте отново."));
  }, [navigate]);

  async function handleLogout() {
    await ownerLogout();
    navigate("/owner-login");
  }

  return (
    <div className="cleaner-page">
      <header className="cleaner-header">
        <img src={logo} alt="GS Apartments" className="brand-mark" width={34} height={34} />
        <div>
          <h1 className="no-margin">{ownerName ?? "Собственик"}</h1>
          <p className="subtitle no-margin">Резервации и приходи по апартаменти</p>
        </div>
      </header>

      <div className="row-between" style={{ marginBottom: 16 }}>
        <span />
        <button className="secondary" onClick={handleLogout}>
          <LogOut size={15} />
          Изход
        </button>
      </div>

      {error && <p className="error">{error}</p>}

      {!groups ? (
        <section className="card">
          <SkeletonRows />
        </section>
      ) : groups.length === 0 ? (
        <section className="card">
          <EmptyState title="Няма назначени апартаменти" />
        </section>
      ) : (
        groups.map((group) => (
          <section className="card" key={group.apartment_id}>
            <h2>Апартамент {group.apartment_code}</h2>

            {group.rows.length === 0 ? (
              <EmptyState title="Няма резервации" />
            ) : (
              groupByMonth(group.rows).map(([key, rows], index) => {
                const totalNeto = sum(rows.map((r) => r.neto));
                const totalOwner = sum(rows.map((r) => r.owner_share));
                const totalManager = sum(rows.map((r) => r.manager_share));

                return (
                  <div key={key} style={{ marginTop: index === 0 ? 12 : 24 }}>
                    <div className="owner-month-header">{monthLabel(key)}</div>
                    <div style={{ overflowX: "auto" }}>
                      <table>
                        <thead>
                          <tr>
                            <th>Гост</th>
                            <th>Брой нощувки</th>
                            <th>Сума</th>
                            <th>Комисионна</th>
                            <th>Нетна сума</th>
                            <th>Закуска</th>
                            <th>60</th>
                            <th>40</th>
                            <th>Банка</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((row) => (
                            <tr key={row.reservation_id}>
                              <td>{row.guest_name ?? "—"}</td>
                              <td>{row.nights}</td>
                              <td>{money(row.price)} {row.currency ?? ""}</td>
                              <td>{money(row.commission)}</td>
                              <td>{money(row.neto)}</td>
                              <td>{money(row.breakfast)}</td>
                              <td>{money(row.owner_share)}</td>
                              <td>{money(row.manager_share)}</td>
                              <td>{money(row.owner_share)}</td>
                            </tr>
                          ))}
                        </tbody>
                        <tfoot>
                          <tr className="owner-ledger-totals">
                            <td colSpan={4}>Общо</td>
                            <td>{totalNeto.toFixed(2)}</td>
                            <td></td>
                            <td>{totalOwner.toFixed(2)}</td>
                            <td>{totalManager.toFixed(2)}</td>
                            <td>{totalOwner.toFixed(2)}</td>
                          </tr>
                        </tfoot>
                      </table>
                    </div>
                  </div>
                );
              })
            )}
          </section>
        ))
      )}
    </div>
  );
}
