import {
  Building2,
  CalendarDays,
  CalendarPlus,
  ClipboardList,
  Crown,
  History,
  Inbox,
  KeyRound,
  LayoutDashboard,
  Layers,
  LogOut,
  Moon,
  RefreshCw,
  Rss,
  Sparkles,
  Sun,
  UserCog,
  Users as UsersIcon,
  Wallet,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Navigate, NavLink, Route, Routes } from "react-router-dom";
import logo from "./assets/logo.png";
import mascot from "./assets/mascot.png";
import { getSession, logout } from "./api";
import { Avatar } from "./Avatar";
import Apartments from "./pages/Apartments";
import AuditLog from "./pages/AuditLog";
import Booking from "./pages/Booking";
import BookingRequests from "./pages/BookingRequests";
import Calendar from "./pages/Calendar";
import CalendarFeeds from "./pages/CalendarFeeds";
import Dashboard from "./pages/Dashboard";
import Guests from "./pages/Guests";
import Housekeeping from "./pages/Housekeeping";
import HousekeepingCleaner from "./pages/HousekeepingCleaner";
import KammReview from "./pages/KammReview";
import Login from "./pages/Login";
import LoginActivity from "./pages/LoginActivity";
import Oversight from "./pages/Oversight";
import OwnerLogin from "./pages/OwnerLogin";
import OwnerPortal from "./pages/OwnerPortal";
import Owners from "./pages/Owners";
import Reservations from "./pages/Reservations";
import SharedQueue from "./pages/SharedQueue";
import SyncRuns from "./pages/SyncRuns";
import Users from "./pages/Users";
import { useTheme } from "./theme";
import type { User } from "./types";

export default function App() {
  return (
    <Routes>
      {/* Public, no login - a guest reaches this directly, never through
          the authenticated shell below. */}
      <Route path="/book" element={<Booking />} />
      {/* Public, token-gated (not a login) - cleaning staff open a
          bookmarked link, see housekeeping_cleaner.py's docstring. */}
      <Route path="/housekeeping-cleaner" element={<HousekeepingCleaner />} />
      {/* Public - the owner portal's own login (a real account, but a
          completely separate session from staff - see owner_auth.py). */}
      <Route path="/owner-login" element={<OwnerLogin />} />
      <Route path="/owner" element={<OwnerPortal />} />
      <Route path="/*" element={<AuthenticatedApp />} />
    </Routes>
  );
}

function AuthenticatedApp() {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const { theme, toggle: toggleTheme } = useTheme();

  useEffect(() => {
    getSession()
      .then((s) => setUser(s.user))
      .catch(() => setUser(null));
  }, []);

  async function handleLogout() {
    await logout();
    setUser(null);
  }

  if (user === undefined) {
    return (
      <div className="loading-screen">
        <div className="loading-mascot-wrap">
          <span className="loading-bubble" />
          <span className="loading-bubble" />
          <span className="loading-bubble" />
          <img src={mascot} alt="" className="loading-mascot" />
        </div>
        <p>Loading…</p>
      </div>
    );
  }

  if (!user) {
    return <Login onSuccess={setUser} theme={theme} onToggleTheme={toggleTheme} />;
  }

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `sidebar-link${isActive ? " active" : ""}`;
  const isAdmin = user.role === "ADMIN";

  // Backend already 403s these routes for a non-admin session (app.py's
  // _admin_only wiring) - this is the UI-side mirror of that, so Manager
  // never sees a broken page if they land on the URL directly (bookmark,
  // typed URL, back button) rather than via the (already-hidden) nav link.
  function AdminRoute({ children }: { children: React.ReactNode }) {
    return isAdmin ? <>{children}</> : <Navigate to="/" replace />;
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="sidebar-brand">
          <img src={logo} alt="GS Apartments" className="brand-mark" />
          <span className="brand-name">
            GS Apartments
            <small>PMS</small>
          </span>
        </div>

        <nav className="sidebar-nav">
          {isAdmin && (
            <NavLink to="/oversight" className={navLinkClass}>
              <Crown size={16} />
              Oversight
            </NavLink>
          )}
          <NavLink to="/" end className={navLinkClass}>
            <LayoutDashboard size={16} />
            Dashboard
          </NavLink>
          <NavLink to="/calendar" className={navLinkClass}>
            <CalendarDays size={16} />
            Calendar
          </NavLink>
          <NavLink to="/reservations" className={navLinkClass}>
            <ClipboardList size={16} />
            Reservations
          </NavLink>
          <NavLink to="/guests" className={navLinkClass}>
            <UsersIcon size={16} />
            Guests
          </NavLink>
          <NavLink to="/apartments" className={navLinkClass}>
            <Building2 size={16} />
            Apartments
          </NavLink>
          <NavLink to="/housekeeping" className={navLinkClass}>
            <Sparkles size={16} />
            Housekeeping
          </NavLink>
          <NavLink to="/owners" className={navLinkClass}>
            <Wallet size={16} />
            Owners
          </NavLink>
          <NavLink to="/kamm-review" className={navLinkClass}>
            <Inbox size={16} />
            KAMM Review
          </NavLink>
          <NavLink to="/shared-queue" className={navLinkClass}>
            <Layers size={16} />
            Shared Queue
          </NavLink>
          <NavLink to="/booking-requests" className={navLinkClass}>
            <CalendarPlus size={16} />
            Booking Requests
          </NavLink>
          {isAdmin && (
            <NavLink to="/feeds" className={navLinkClass}>
              <Rss size={16} />
              Feeds
            </NavLink>
          )}
          {isAdmin && (
            <NavLink to="/sync-runs" className={navLinkClass}>
              <RefreshCw size={16} />
              Sync Runs
            </NavLink>
          )}
          {isAdmin && (
            <NavLink to="/audit-log" className={navLinkClass}>
              <History size={16} />
              Audit Log
            </NavLink>
          )}
          {isAdmin && (
            <NavLink to="/users" className={navLinkClass}>
              <UserCog size={16} />
              Users
            </NavLink>
          )}
          {isAdmin && (
            <NavLink to="/login-activity" className={navLinkClass}>
              <KeyRound size={16} />
              Login Activity
            </NavLink>
          )}
        </nav>

        <div className="sidebar-user">
          <Avatar username={user.username} displayName={user.display_name} size={30} />
          <span className="sidebar-user-name">{user.display_name}</span>
        </div>

        <button
          className="sidebar-signout"
          onClick={toggleTheme}
          aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
        >
          {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
          {theme === "dark" ? "Light mode" : "Dark mode"}
        </button>

        <button className="sidebar-signout" onClick={handleLogout}>
          <LogOut size={15} />
          Sign out
        </button>
      </aside>

      <main className="content">
        <Routes>
          <Route
            path="/oversight"
            element={
              <AdminRoute>
                <Oversight />
              </AdminRoute>
            }
          />
          <Route path="/" element={<Dashboard />} />
          <Route path="/calendar" element={<Calendar />} />
          <Route path="/reservations" element={<Reservations />} />
          <Route path="/guests" element={<Guests />} />
          <Route path="/apartments" element={<Apartments />} />
          <Route path="/housekeeping" element={<Housekeeping />} />
          <Route path="/owners" element={<Owners />} />
          <Route path="/kamm-review" element={<KammReview />} />
          <Route path="/shared-queue" element={<SharedQueue />} />
          <Route path="/booking-requests" element={<BookingRequests />} />
          <Route
            path="/feeds"
            element={
              <AdminRoute>
                <CalendarFeeds />
              </AdminRoute>
            }
          />
          <Route
            path="/sync-runs"
            element={
              <AdminRoute>
                <SyncRuns />
              </AdminRoute>
            }
          />
          <Route
            path="/audit-log"
            element={
              <AdminRoute>
                <AuditLog />
              </AdminRoute>
            }
          />
          <Route
            path="/users"
            element={
              <AdminRoute>
                <Users />
              </AdminRoute>
            }
          />
          <Route
            path="/login-activity"
            element={
              <AdminRoute>
                <LoginActivity />
              </AdminRoute>
            }
          />
        </Routes>
      </main>
    </div>
  );
}
