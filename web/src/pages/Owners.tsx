import { Check, ChevronRight, KeyRound, Pencil, Search, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";
import {
  deleteOwnerAccount,
  getOwnerAccounts,
  getOwnerLedger,
  getSession,
  setOwnerCredentials,
  updateOwnerAccountActive,
  updateReservationBreakfast,
} from "../api";
import { EmptyState } from "../EmptyState";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { OwnerAccount, OwnerLedgerGroup } from "../types";

function money(value: string | null): string {
  return value ?? "—";
}

function sum(values: (string | null)[]): number {
  return values.reduce((total, v) => total + (v ? Number(v) : 0), 0);
}

export default function Owners() {
  const showToast = useToast();
  const [groups, setGroups] = useState<OwnerLedgerGroup[] | null>(null);
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [editingId, setEditingId] = useState<string | null>(null);
  const [breakfastDraft, setBreakfastDraft] = useState("");
  const [savingId, setSavingId] = useState<string | null>(null);

  const [isAdmin, setIsAdmin] = useState(false);
  const [accounts, setAccounts] = useState<OwnerAccount[] | null>(null);
  const [editingAccountId, setEditingAccountId] = useState<string | null>(null);
  const [accountDraft, setAccountDraft] = useState({ username: "", password: "" });
  const [savingAccountId, setSavingAccountId] = useState<string | null>(null);

  function refresh() {
    getOwnerLedger({ fromDate: fromDate || undefined, toDate: toDate || undefined }).then(setGroups);
  }

  function refreshAccounts() {
    getOwnerAccounts().then(setAccounts);
  }

  useEffect(refresh, []);

  useEffect(() => {
    getSession().then((result) => {
      if (result.user?.role === "ADMIN") {
        setIsAdmin(true);
        refreshAccounts();
      }
    });
  }, []);

  function startEditingAccount(account: OwnerAccount) {
    setEditingAccountId(account.id);
    setAccountDraft({ username: account.username ?? "", password: "" });
  }

  async function saveAccount(accountId: string) {
    setSavingAccountId(accountId);
    try {
      await setOwnerCredentials(accountId, accountDraft.username, accountDraft.password);
      setEditingAccountId(null);
      refreshAccounts();
      showToast("Owner login saved.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not save login.", "error");
    } finally {
      setSavingAccountId(null);
    }
  }

  async function toggleAccountActive(account: OwnerAccount) {
    try {
      await updateOwnerAccountActive(account.id, !account.active);
      refreshAccounts();
      showToast(account.active ? "Owner login deactivated." : "Owner login activated.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update.", "error");
    }
  }

  async function handleDeleteAccount(account: OwnerAccount) {
    try {
      await deleteOwnerAccount(account.id);
      refreshAccounts();
      showToast(`Removed unused owner record "${account.name}".`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not delete.", "error");
    }
  }

  function handleFilter(event: React.FormEvent) {
    event.preventDefault();
    setGroups(null);
    refresh();
  }

  function toggleExpanded(apartmentId: string) {
    setExpanded((prev) => ({ ...prev, [apartmentId]: !prev[apartmentId] }));
  }

  function startEditing(reservationId: string, current: string | null) {
    setEditingId(reservationId);
    setBreakfastDraft(current ?? "");
  }

  async function saveBreakfast(reservationId: string) {
    setSavingId(reservationId);
    try {
      await updateReservationBreakfast(reservationId, breakfastDraft ? Number(breakfastDraft) : null);
      setEditingId(null);
      refresh();
      showToast("Breakfast charge saved.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not save.", "error");
    } finally {
      setSavingId(null);
    }
  }

  return (
    <div>
      <h1>Owners</h1>
      <p className="subtitle">
        One register per apartment — the same layout you'd have kept in a spreadsheet.
        Neto is price minus commission minus breakfast; the owner gets 60% of neto, the manager 40%.
      </p>

      <section className="card">
        <form className="form-grid" onSubmit={handleFilter}>
          <label>
            From
            <input type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} />
          </label>
          <label>
            To
            <input type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} />
          </label>
          <button className="secondary" type="submit">
            <Search size={15} />
            Filter
          </button>
        </form>
      </section>

      {isAdmin && (
        <section className="card">
          <p className="eyebrow">Admin only</p>
          <h2>Owner portal logins</h2>
          <p className="subtitle">
            Owners can log in at /owner-login to see just their own apartments' bookings and payouts, in
            Bulgarian. No self-registration — set or reset a login here and tell them directly.
          </p>

          {!accounts ? (
            <SkeletonRows count={3} />
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Owner</th>
                  <th>Username</th>
                  <th>Status</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {accounts.map((account) => (
                  <tr key={account.id}>
                    <td>{account.name}</td>
                    <td>
                      {editingAccountId === account.id ? (
                        <div className="inline-edit-row">
                          <input
                            type="text"
                            placeholder="Username"
                            value={accountDraft.username}
                            onChange={(e) => setAccountDraft({ ...accountDraft, username: e.target.value })}
                            autoFocus
                          />
                          <input
                            type="text"
                            placeholder="New password"
                            value={accountDraft.password}
                            onChange={(e) => setAccountDraft({ ...accountDraft, password: e.target.value })}
                          />
                          <button
                            className="icon-button"
                            onClick={() => saveAccount(account.id)}
                            disabled={
                              savingAccountId === account.id ||
                              !accountDraft.username ||
                              !accountDraft.password
                            }
                            aria-label="Save"
                          >
                            <Check size={13} />
                          </button>
                          <button
                            className="icon-button"
                            onClick={() => setEditingAccountId(null)}
                            aria-label="Cancel edit"
                          >
                            <X size={13} />
                          </button>
                        </div>
                      ) : (
                        <button className="cell-edit-trigger" onClick={() => startEditingAccount(account)}>
                          <KeyRound size={12} />
                          {account.username ?? "No login set"}
                          <Pencil size={12} />
                        </button>
                      )}
                    </td>
                    <td>
                      <span className={`pill ${account.active ? "pill-active" : "pill-cancelled"}`}>
                        {account.active ? "Active" : "Deactivated"}
                      </span>
                    </td>
                    <td>
                      {account.has_account && (
                        <button className="link-button" onClick={() => toggleAccountActive(account)}>
                          {account.active ? "Deactivate" : "Activate"}
                        </button>
                      )}
                      {account.apartment_count === 0 && (
                        <button
                          className="link-button"
                          onClick={() => handleDeleteAccount(account)}
                          title="No apartments assigned - safe to remove"
                        >
                          <Trash2 size={13} />
                          Delete
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}

      {!groups ? (
        <section className="card">
          <SkeletonRows />
        </section>
      ) : groups.length === 0 ? (
        <section className="card">
          <EmptyState title="Nothing here yet" subtitle="No apartments in the portfolio." />
        </section>
      ) : (
        <section className="card">
          {groups.map((group) => {
            const isExpanded = !!expanded[group.apartment_id];
            const totalNeto = sum(group.rows.map((r) => r.neto));
            const totalOwner = sum(group.rows.map((r) => r.owner_share));
            const totalManager = sum(group.rows.map((r) => r.manager_share));

            return (
              <div key={group.apartment_id} className="listing-row">
                <button
                  className="apartment-group-toggle"
                  onClick={() => toggleExpanded(group.apartment_id)}
                  aria-expanded={isExpanded}
                >
                  <span className={`apartment-group-chevron${isExpanded ? " expanded" : ""}`}>
                    <ChevronRight size={16} />
                  </span>
                  <strong>{group.apartment_code}</strong>
                  <span className="subtitle">{group.owner_name}</span>
                  <span className="subtitle">
                    {group.rows.length} booking{group.rows.length === 1 ? "" : "s"}
                  </span>
                  <span className="pill">60%: {totalOwner.toFixed(2)}</span>
                </button>

                {isExpanded && (
                  <div style={{ overflowX: "auto" }}>
                    {group.rows.length === 0 ? (
                      <EmptyState title="No bookings" subtitle="No active bookings for this date range." />
                    ) : (
                      <table>
                        <thead>
                          <tr>
                            <th>Guest</th>
                            <th>Check-in</th>
                            <th>Check-out</th>
                            <th>Nights</th>
                            <th>Price</th>
                            <th>Commission</th>
                            <th>Breakfast</th>
                            <th>Neto</th>
                            <th>60% (Owner)</th>
                            <th>40% (Manager)</th>
                          </tr>
                        </thead>
                        <tbody>
                          {group.rows.map((row) => (
                            <tr key={row.reservation_id}>
                              <td>{row.guest_name ?? "—"}</td>
                              <td className="date-col">{row.check_in}</td>
                              <td className="date-col">{row.check_out}</td>
                              <td>{row.nights}</td>
                              <td>{money(row.price)} {row.currency ?? ""}</td>
                              <td>{money(row.commission)}</td>
                              <td>
                                {editingId === row.reservation_id ? (
                                  <div className="inline-edit-row">
                                    <input
                                      type="number"
                                      step="0.01"
                                      min="0"
                                      value={breakfastDraft}
                                      onChange={(e) => setBreakfastDraft(e.target.value)}
                                      autoFocus
                                    />
                                    <button
                                      className="icon-button"
                                      onClick={() => saveBreakfast(row.reservation_id)}
                                      disabled={savingId === row.reservation_id}
                                      aria-label="Save"
                                    >
                                      <Check size={13} />
                                    </button>
                                    <button
                                      className="icon-button"
                                      onClick={() => setEditingId(null)}
                                      aria-label="Cancel edit"
                                    >
                                      <X size={13} />
                                    </button>
                                  </div>
                                ) : (
                                  <button
                                    className="cell-edit-trigger"
                                    onClick={() => startEditing(row.reservation_id, row.breakfast)}
                                  >
                                    {money(row.breakfast)}
                                    <Pencil size={12} />
                                  </button>
                                )}
                              </td>
                              <td>{money(row.neto)}</td>
                              <td>{money(row.owner_share)}</td>
                              <td>{money(row.manager_share)}</td>
                            </tr>
                          ))}
                        </tbody>
                        <tfoot>
                          <tr className="owner-ledger-totals">
                            <td colSpan={7}>Total</td>
                            <td>{totalNeto.toFixed(2)}</td>
                            <td>{totalOwner.toFixed(2)}</td>
                            <td>{totalManager.toFixed(2)}</td>
                          </tr>
                        </tfoot>
                      </table>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </section>
      )}
    </div>
  );
}
