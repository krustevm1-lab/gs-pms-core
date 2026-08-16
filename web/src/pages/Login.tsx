import { LogIn, Moon, Plane, Sun } from "lucide-react";
import { useState } from "react";
import logo from "../assets/logo.png";
import loginPhoto from "../assets/login-photo.webp";
import mascot from "../assets/mascot-captain.png";
import { login } from "../api";
import { Avatar } from "../Avatar";
import type { User } from "../types";

const ACCOUNTS: { username: string; displayName: string }[] = [
  { username: "manager", displayName: "Manager" },
  { username: "admin", displayName: "Admin" },
];

// Beach umbrella (open canopy on a straight pole, ribs radiating to a
// scalloped edge) - lucide's own "Umbrella" icon is a closed rain umbrella
// with a curved handle, wrong silhouette for this brand. Hand-drawn to
// match the logo's umbrella instead.
function BeachUmbrellaIcon({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 100 100"
      fill="none"
      stroke="currentColor"
      strokeWidth={1}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M8 42 Q50 8 92 42 Q71 30 50 42 Q29 30 8 42 Z" />
      <path d="M50 42 L50 88" />
      <path d="M50 42 L18 40 M50 42 L34 32 M50 42 L50 26 M50 42 L66 32 M50 42 L82 40" />
      <path d="M50 88 Q56 92 50 96 Q44 92 50 88" />
    </svg>
  );
}

// Decorative backdrop echoing the brand mark's own motif (plane/sun/
// umbrella/horizon) instead of an unrelated stock photo - reuses lucide's
// icons at large scale rather than hand-authored SVG paths, since those
// are already proven to render correctly everywhere else in the app.
function LoginBackdrop() {
  return (
    <div className="login-backdrop" aria-hidden="true">
      <Plane className="login-backdrop-icon login-backdrop-plane" strokeWidth={1} />
      <Sun className="login-backdrop-icon login-backdrop-sun" strokeWidth={1} />
      <BeachUmbrellaIcon className="login-backdrop-icon login-backdrop-umbrella" />
      <svg className="login-backdrop-horizon" viewBox="0 0 1000 200" preserveAspectRatio="none">
        <path d="M0,140 Q500,40 1000,140" />
      </svg>
    </div>
  );
}

// Greets the person picking an account, standing beside the card rather
// than on it - the card itself stays purely functional (picker + password).
function LoginMascot() {
  return (
    <div className="login-mascot-column" aria-hidden="true">
      <div className="login-speech-bubble">
        <p>Welcome to GS Apartments PMS. Choose your role.</p>
      </div>
      <img src={mascot} alt="" className="login-mascot" />
    </div>
  );
}

export default function Login({
  onSuccess,
  theme,
  onToggleTheme,
}: {
  onSuccess: (user: User) => void;
  theme: "light" | "dark";
  onToggleTheme: () => void;
}) {
  const [username, setUsername] = useState(ACCOUNTS[0].username);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setSubmitting(true);

    try {
      const result = await login(username, password);
      if (result.authenticated && result.user) {
        onSuccess(result.user);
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
      <img src={loginPhoto} alt="" className="login-photo" aria-hidden="true" />
      <div className="login-scrim" aria-hidden="true" />
      <LoginBackdrop />
      <button
        className="theme-toggle-floating"
        onClick={onToggleTheme}
        aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
      >
        {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
      </button>
      <div className="login-card-anchor">
        <LoginMascot />
        <form className="login-card" onSubmit={handleSubmit}>
          <img src={logo} alt="GS Apartments" className="login-brand-mark" />
          <h1>GS Apartments PMS</h1>
          <p className="subtitle">Who's signing in?</p>

          <div className="account-picker">
            {ACCOUNTS.map((account) => (
              <button
                type="button"
                key={account.username}
                className={`account-option${username === account.username ? " selected" : ""}`}
                onClick={() => setUsername(account.username)}
              >
                <Avatar username={account.username} displayName={account.displayName} size={44} />
                <span>{account.displayName}</span>
              </button>
            ))}
          </div>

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
    </div>
  );
}
