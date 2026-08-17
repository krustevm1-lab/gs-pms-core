import { Ban, CircleCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { getUsers, setUserActive } from "../api";
import { Avatar } from "../Avatar";
import { SkeletonRows } from "../Skeleton";
import { useToast } from "../toast";
import type { UserAccount } from "../types";

export default function Users() {
  const showToast = useToast();
  const [users, setUsers] = useState<UserAccount[] | null>(null);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    getUsers()
      .then(setUsers)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load users."));
  }, []);

  async function toggle(user: UserAccount) {
    setBusyId(user.id);
    try {
      const updated = await setUserActive(user.id, !user.active);
      setUsers((prev) => (prev ? prev.map((u) => (u.id === updated.id ? updated : u)) : prev));
      showToast(updated.active ? `${updated.display_name} can sign in again.` : `${updated.display_name}'s access has been cut off.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Could not update this account.", "error");
    } finally {
      setBusyId(null);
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
                      onClick={() => toggle(user)}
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
    </div>
  );
}
