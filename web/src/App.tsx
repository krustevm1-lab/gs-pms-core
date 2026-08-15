import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { getSession, logout } from "./api";
import Apartments from "./pages/Apartments";
import AuditLog from "./pages/AuditLog";
import Calendar from "./pages/Calendar";
import CalendarFeeds from "./pages/CalendarFeeds";
import Dashboard from "./pages/Dashboard";
import KammReview from "./pages/KammReview";
import Login from "./pages/Login";
import Reservations from "./pages/Reservations";
import SharedQueue from "./pages/SharedQueue";

export default function App() {
  const [authenticated, setAuthenticated] = useState<boolean | null>(null);

  useEffect(() => {
    getSession()
      .then((s) => setAuthenticated(s.authenticated))
      .catch(() => setAuthenticated(false));
  }, []);

  async function handleLogout() {
    await logout();
    setAuthenticated(false);
  }

  if (authenticated === null) {
    return <p className="loading-screen">Loading…</p>;
  }

  if (!authenticated) {
    return <Login onSuccess={() => setAuthenticated(true)} />;
  }

  return (
    <div className="shell">
      <nav className="topbar">
        <span className="brand">GS Apartments PMS</span>
        <NavLink to="/" end>
          Dashboard
        </NavLink>
        <NavLink to="/calendar">Calendar</NavLink>
        <NavLink to="/reservations">Reservations</NavLink>
        <NavLink to="/apartments">Apartments</NavLink>
        <NavLink to="/kamm-review">KAMM Review</NavLink>
        <NavLink to="/shared-queue">Shared Queue</NavLink>
        <NavLink to="/feeds">Feeds</NavLink>
        <NavLink to="/audit-log">Audit Log</NavLink>
        <button className="logout-button" onClick={handleLogout}>
          Sign out
        </button>
      </nav>

      <main className="content">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/calendar" element={<Calendar />} />
          <Route path="/reservations" element={<Reservations />} />
          <Route path="/apartments" element={<Apartments />} />
          <Route path="/kamm-review" element={<KammReview />} />
          <Route path="/shared-queue" element={<SharedQueue />} />
          <Route path="/feeds" element={<CalendarFeeds />} />
          <Route path="/audit-log" element={<AuditLog />} />
        </Routes>
      </main>
    </div>
  );
}
