import { LogIn, Moon, Plane, Sun, Umbrella } from "lucide-react";
import { useState } from "react";
import logo from "../assets/logo.png";
import { login } from "../api";

// Decorative backdrop echoing the brand mark's own motif (plane/sun/
// umbrella/horizon) instead of an unrelated stock photo - reuses lucide's
// icons at large scale rather than hand-authored SVG paths, since those
// are already proven to render correctly everywhere else in the app.
function LoginBackdrop() {
  return (
    <div className="login-backdrop" aria-hidden="true">
      <Plane className="login-backdrop-icon login-backdrop-plane" strokeWidth={1} />
      <Sun className="login-backdrop-icon login-backdrop-sun" strokeWidth={1} />
      <Umbrella className="login-backdrop-icon login-backdrop-umbrella" strokeWidth={1} />
      <svg className="login-backdrop-horizon" viewBox="0 0 1000 200" preserveAspectRatio="none">
        <path d="M0,140 Q500,40 1000,140" />
      </svg>
    </div>
  );
}

export default function Login({
  onSuccess,
  theme,
  onToggleTheme,
}: {
  onSuccess: () => void;
  theme: "light" | "dark";
  onToggleTheme: () => void;
}) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setSubmitting(true);

    try {
      const result = await login(password);
      if (result.authenticated) {
        onSuccess();
      } else {
        setError("Incorrect password.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="login-shell">
      <LoginBackdrop />
      <button
        className="theme-toggle-floating"
        onClick={onToggleTheme}
        aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
      >
        {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
      </button>
      <form className="login-card" onSubmit={handleSubmit}>
        <img src={logo} alt="GS Apartments" className="login-brand-mark" />
        <h1>GS Apartments PMS</h1>
        <p className="subtitle">Sign in to continue</p>

        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoFocus
            required
          />
        </label>

        {error && <p className="error">{error}</p>}

        <button className="primary" type="submit" disabled={submitting}>
          <LogIn size={16} />
          {submitting ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </div>
  );
}
