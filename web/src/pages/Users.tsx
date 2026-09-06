import { Ban, CircleCheck, KeyRound } from "lucide-react";
import { useEffect, useState } from "react";
import { getSession, getUsers, setActionPassword, setUserActive } from "../api";
import { Avatar } from "../Avatar";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { UserAccount } from "../types";

export default function Users() {
  const showToast = useToast();
  const [users, setUsers] = useState<UserAccount[] | null>(null);
  const [selfId, setSelfId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [pendingToggle, setPendingToggle] = useState<UserAccount | null>(null);
  const [confirmPassword, setConfirmPassword] = useState("");
  const [confirmError, setConfirmError] = useState("");
  const [currentActionPassword, setCurrentActionPassword] = useState("");
  const [newActionPassword, setNewActionPassword] = useState("");
  const [actionPasswordError, setActionPasswordError] = useState("");
  const [savingActionPassword, setSavingActionPassword] = useState(false);

  function load() {
    getUsers()
      .then(setUsers)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load users."));
  }

  useEffect(load, []);
  useEffect(() => {
    getSession().then((result) => setSelfId(result.user?.id ?? null));
  }, []);

  const self = users?.find((u) => u.id === selfId) ?? null;

  function openConfirm(user: UserAccount) {
    setConfirmError("");
    setConfirmPassword("");
    setPendingToggle(user);
  }

  async function confirmToggle() {
    if (!pendingToggle) return;

    setBusyId(pendingToggle.id);
    setConfirmError("");
    try {
      const updated = await setUserActive(pendingToggle.id, !pendingToggle.active, confirmPassword);
      setUsers((prev) => (prev ? prev.map((u) => (u.id === updated.id ? updated : u)) : prev));
      showToast(updated.active ? `${updated.display_name} can sign in again.` : `${updated.display_name}'s access has been cut off.`);
      setPendingToggle(null);
    } catch (err) {
      setConfirmError(err instanceof Error ? err.message : "Could not update this account.");
    } finally {
      setBusyId(null);
    }
  }

  async function saveActionPassword(e: React.FormEvent) {
    e.preventDefault();
    setSavingActionPassword(true);
    setActionPasswordError("");
    try {
      await setActionPassword(newActionPassword, currentActionPassword || undefined);
      setCurrentActionPassword("");
      setNewActionPassword("");
      load();
      showToast("Confirmation password saved.");
    } catch (err) {
      setActionPasswordError(err instanceof Error ? err.message : "Could not save confirmation password.");
    } finally {
      setSavingActionPassword(false);
    }
  }

  if (error) return <p className="error">{error}</p>;

  return (
    <div>
      <h1>Users</h1>
      <p className="subtitle">
        Deactivating an account blocks it immediately — even a session that's already logged in gets
        signed out on its very next request, not just on the next login attempt.
      </p>

      <section className="card">
        <p className="eyebrow">
          <KeyRound size={12} />
          Confirmation password
        </p>
        <p className="subtitle">
          A separate password from your login, re-entered every time you deactivate or reactivate an
          account — a safeguard against an unattended session, not a login method of its own.
        </p>
        <form className="form-grid" onSubmit={saveActionPassword}>
          {self?.has_action_password && (
            <label>
              Current confirmation password
              <input
                type="password"
                value={currentActionPassword}
                onChange={(e) => setCurrentActionPassword(e.target.value)}
                required
                autoComplete="current-password"
              />
            </label>
          )}
          <label>
            {self?.has_action_password ? "New confirmation password" : "Set a confirmation password"}
            <input
              type="password"
              value={newActionPassword}
              onChange={(e) => setNewActionPassword(e.target.value)}
              required
              minLength={4}
              autoComplete="new-password"
            />
          </label>
          <button className="secondary" type="submit" disabled={savingActionPassword || !newActionPassword}>
            {savingActionPassword ? "Saving…" : "Save"}
          </button>
        </form>
        {actionPasswordError && <p className="error">{actionPasswordError}</p>}
      </section>

      <section className="card">
        {!users ? (
          <SkeletonRows />
        ) : (
          <table>
            <thead>
              <tr>
                <th>Account</th>
                <th>Role</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {users.map((user) => (
                <tr key={user.id} className={user.active ? "" : "muted"}>
                  <td>
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <Avatar username={user.username} displayName={user.display_name} size={26} />
                      {user.display_name}
                    </div>
                  </td>
                  <td>{user.role}</td>
                  <td>
                    <span className={`pill ${user.active ? "pill-active" : "pill-cancelled"}`}>
                      {user.active ? "Active" : "Deactivated"}
                    </span>
                  </td>
                  <td>
                    <button
                      className="link-button"
                      onClick={() => openConfirm(user)}
                      disabled={busyId === user.id}
                    >
                      {user.active ? (
                        <>
                          <Ban size={13} />
                          Deactivate
                        </>
                      ) : (
                        <>
                          <CircleCheck size={13} />
                          Reactivate
                        </>
                      )}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {pendingToggle && (
        <div className="modal-backdrop" onClick={() => setPendingToggle(null)}>
          <div className="modal modal-compact" onClick={(e) => e.stopPropagation()}>
            <button className="modal-close" onClick={() => setPendingToggle(null)}>
              ×
            </button>
            <div className="modal-header">
              <p className="eyebrow">Confirm</p>
              <h2>
                {pendingToggle.active ? "Deactivate" : "Reactivate"} {pendingToggle.display_name}?
              </h2>
            </div>
            <form
              className="modal-guest-edit"
              onSubmit={(e) => {
                e.preventDefault();
                confirmToggle();
              }}
            >
              <label>
                Enter your confirmation password
                <input
                  type="password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  autoFocus
                  autoComplete="off"
                />
              </label>
              {confirmError && <p className="error">{confirmError}</p>}
              <div className="button-row" style={{ marginTop: 10 }}>
                <button className="primary" type="submit" disabled={busyId === pendingToggle.id || !confirmPassword}>
                  {busyId === pendingToggle.id ? "Confirming…" : "Confirm"}
                </button>
                <button className="secondary" type="button" onClick={() => setPendingToggle(null)}>
                  Cancel
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
