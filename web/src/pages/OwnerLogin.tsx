import { LogIn } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ownerLogin } from "../api";
import logo from "../assets/logo.png";

export default function OwnerLogin() {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const result = await ownerLogin(username, password);
      if (result.authenticated) {
        navigate("/owner");
      } else {
        setError("Грешно потребителско име или парола.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Възникна грешка.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="cleaner-page">
      <header className="cleaner-header">
        <img src={logo} alt="GS Apartments" className="brand-mark" width={34} height={34} />
        <div>
          <h1 className="no-margin">Вход за собственици</h1>
          <p className="subtitle no-margin">Проверка на резервации и приходи</p>
        </div>
      </header>

      <form className="login-card" onSubmit={handleSubmit} style={{ width: "100%", maxWidth: 340 }}>
        <label>
          Потребителско име
          <input
            type="text"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoFocus
            required
          />
        </label>

        <label>
          Парола
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>

        {error && <p className="error">{error}</p>}

        <button className="primary" type="submit" disabled={submitting}>
          <LogIn size={16} />
          {submitting ? "Влизане…" : "Вход"}
        </button>
      </form>
    </div>
  );
}
