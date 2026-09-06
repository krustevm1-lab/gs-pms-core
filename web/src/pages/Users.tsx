import { Ban, CircleCheck, KeyRound, Lock } from "lucide-react";
import { useEffect, useState } from "react";
import { getUsers, setActionPassword, setUserActive, verifyActionPassword } from "../api";
import { Avatar } from "../Avatar";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { UserAccount } from "../types";

export default function Users() {
  const showToast = useToast();
  const [users, setUsers] = useState<UserAccount[] | null>(null);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  // The page itself is the gate - nothing below renders until this password
  // is entered once, instead of a popup on every Deactivate/Reactivate click.
  // Held only in memory (never sent anywhere but the verify call and the
  // PATCH calls it unlocks), lost on refresh/navigating away by design.
  const [unlocked, setUnlocked] = useState(false);
  const [gateInput, setGateInput] = useState("");
  const [gateError, setGateError] = useState("");
  const [verifying, setVerifying] = useState(false);
  const [unlockedPassword, setUnlockedPassword] = useState("");
  const [showReset, setShowReset] = useState(false);

  const [showChangePassword, setShowChangePassword] = useState(false);
  const [newActionPassword, setNewActionPassword] = useState("");
  const [actionPasswordError, setActionPasswordError] = useState("");
  const [savingActionPassword, setSavingActionPassword] = useState(false);

  function load() {
    getUsers()
      .then(setUsers)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load users."));
  }

  useEffect(load, []);

  const hasActionPassword = !!users?.find((u) => u.has_action_password);

  async function submitGate(e: React.FormEvent) {
    e.preventDefault();
    setVerifying(true);
    setGateError("");
    try {
      await verifyActionPassword(gateInput);
      setUnlockedPassword(gateInput);
      setUnlocked(true);
      setGateInput("");
    } catch (err) {
      setGateError(err instanceof Error ? err.message : "Could not verify password.");
    } finally {
      setVerifying(false);
    }
  }

  async function toggle(user: UserAccount) {
    setBusyId(user.id);
    try {
      const updated = await setUserActive(user.id, !user.active, unlockedPassword);
      setUsers((prev) => (prev ? prev.map((u) => (u.id === updated.id ? updated : u)) : prev));
      showToast(updated.active ? `${updated.display_name} can sign in again.` : `${updated.display_name}'s access has been cut off.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update this account.", "error");
    } finally {
      setBusyId(null);
    }
  }

  async function saveActionPassword(e: React.FormEvent) {
    e.preventDefault();
    setSavingActionPassword(true);
    setActionPasswordError("");
    try {
      await setActionPassword(newActionPassword);
      setNewActionPassword("");
      setShowChangePassword(false);
      setShowReset(false);
      setUnlockedPassword(newActionPassword);
      setUnlocked(true);
      load();
      showToast("Confirmation password saved.");
    } catch (err) {
      setActionPasswordError(err instanceof Error ? err.message : "Could not save confirmation password.");
    } finally {
      setSavingActionPassword(false);
    }
  }

  if (error) return <p className="error">{error}</p>;

  if (!users) {
    return (
      <div>
        <h1>Users</h1>
        <section className="card">
          <SkeletonRows />
        </section>
      </div>
    );
  }

  // First-time setup: nothing to gate against yet, so there's nothing to
  // unlock - just ask to set one.
  if (!hasActionPassword) {
    return (
      <div>
        <h1>Users</h1>
        <section className="card">
          <p className="eyebrow">
            <KeyRound size={12} />
            Set a confirmation password
          </p>
          <p className="subtitle">
            A separate password from your login. Once set, it's needed every time this page is opened
            and every time an account is deactivated or reactivated.
          </p>
          <form className="form-grid" onSubmit={saveActionPassword}>
            <label>
              Confirmation password
              <input
                type="password"
                value={newActionPassword}
                onChange={(e) => setNewActionPassword(e.target.value)}
                required
                minLength={4}
                autoComplete="new-password"
                autoFocus
              />
            </label>
            <button className="primary" type="submit" disabled={savingActionPassword || !newActionPassword}>
              {savingActionPassword ? "Saving…" : "Save"}
            </button>
          </form>
          {actionPasswordError && <p className="error">{actionPasswordError}</p>}
        </section>
      </div>
    );
  }

  if (!unlocked) {
    return (
      <div>
        <h1>Users</h1>
        <section className="card">
          <p className="eyebrow">
            <Lock size={12} />
            Confirmation password required
          </p>
          <p className="subtitle">This page stays locked until the confirmation password is entered.</p>

          {!showReset ? (
            <>
              <form className="form-grid" onSubmit={submitGate}>
                <label>
                  Confirmation password
                  <input
                    type="password"
                    value={gateInput}
                    onChange={(e) => setGateInput(e.target.value)}
                    autoFocus
                    autoComplete="off"
                  />
                </label>
                <button className="primary" type="submit" disabled={verifying || !gateInput}>
                  {verifying ? "Checking…" : "Unlock"}
                </button>
              </form>
              {gateError && <p className="error">{gateError}</p>}
              <p className="subtitle" style={{ marginTop: 12 }}>
                Don't remember it?{" "}
                <button
                  className="link-button"
                  style={{ display: "inline", padding: 0 }}
                  onClick={() => {
                    setShowReset(true);
                    setGateError("");
                  }}
                >
                  Set a new one
                </button>
              </p>
            </>
          ) : (
            <>
              <form className="form-grid" onSubmit={saveActionPassword}>
                <label>
                  New confirmation password
                  <input
                    type="password"
                    value={newActionPassword}
                    onChange={(e) => setNewActionPassword(e.target.value)}
                    required
                    minLength={4}
                    autoComplete="new-password"
                    autoFocus
                  />
                </label>
                <div className="button-row">
                  <button className="primary" type="submit" disabled={savingActionPassword || !newActionPassword}>
                    {savingActionPassword ? "Saving…" : "Save and unlock"}
                  </button>
                  <button
                    className="secondary"
                    type="button"
                    onClick={() => {
                      setShowReset(false);
                      setNewActionPassword("");
                      setActionPasswordError("");
                    }}
                  >
                    Cancel
                  </button>
                </div>
              </form>
              {actionPasswordError && <p className="error">{actionPasswordError}</p>}
            </>
          )}
        </section>
      </div>
    );
  }

  return (
    <div>
      <h1>Users</h1>
      <p className="subtitle">
        Deactivating an account blocks it immediately — even a session that's already logged in gets
        signed out on its very next request, not just on the next login attempt.
      </p>

      <section className="card">
        {!showChangePassword ? (
          <button className="link-button" onClick={() => setShowChangePassword(true)}>
            <KeyRound size={13} />
            Change confirmation password
          </button>
        ) : (
          <>
            <p className="eyebrow">
              <KeyRound size={12} />
              New confirmation password
            </p>
            <form className="form-grid" onSubmit={saveActionPassword}>
              <label>
                New confirmation password
                <input
                  type="password"
                  value={newActionPassword}
                  onChange={(e) => setNewActionPassword(e.target.value)}
                  required
                  minLength={4}
                  autoComplete="new-password"
                  autoFocus
                />
              </label>
              <div className="button-row">
                <button className="secondary" type="submit" disabled={savingActionPassword || !newActionPassword}>
                  {savingActionPassword ? "Saving…" : "Save"}
                </button>
                <button
                  className="secondary"
                  type="button"
                  onClick={() => {
                    setShowChangePassword(false);
                    setNewActionPassword("");
                    setActionPasswordError("");
                  }}
                >
                  Cancel
                </button>
              </div>
            </form>
            {actionPasswordError && <p className="error">{actionPasswordError}</p>}
          </>
        )}
      </section>

      <section className="card">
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
                  <button className="link-button" onClick={() => toggle(user)} disabled={busyId === user.id}>
                    {user.active ? (
                      <>
                        <Ban size={13} />
                        {busyId === user.id ? "Deactivating…" : "Deactivate"}
                      </>
                    ) : (
                      <>
                        <CircleCheck size={13} />
                        {busyId === user.id ? "Reactivating…" : "Reactivate"}
                      </>
                    )}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
