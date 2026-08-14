import { NavLink, Route, Routes } from "react-router-dom";
import Apartments from "./pages/Apartments";
import KammReview from "./pages/KammReview";
import Reservations from "./pages/Reservations";

export default function App() {
  return (
    <div className="shell">
      <nav className="topbar">
        <span className="brand">GS Apartments PMS</span>
        <NavLink to="/" end>
          Reservations
        </NavLink>
        <NavLink to="/apartments">Apartments</NavLink>
        <NavLink to="/kamm-review">KAMM Review</NavLink>
      </nav>

      <main className="content">
        <Routes>
          <Route path="/" element={<Reservations />} />
          <Route path="/apartments" element={<Apartments />} />
          <Route path="/kamm-review" element={<KammReview />} />
        </Routes>
      </main>
    </div>
  );
}
