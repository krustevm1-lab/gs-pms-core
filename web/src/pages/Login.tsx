import { LogIn, Moon, Sun } from "lucide-react";
import { useState } from "react";
import logo from "../assets/logo.png";
import { login } from "../api";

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
