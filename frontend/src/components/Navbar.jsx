import { useEffect, useState } from "react";
import "./Navbar.css";


// ------------------------------------------------------------
// Login window (pop-up)
// ------------------------------------------------------------
// onLogin(username, password) is provided by App.jsx. It returns an error
// message to show, or an empty string when the login worked.

export function LoginModal({ open, onClose, onLogin }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  // clear any old message each time the window opens
  useEffect(() => {
    if (open) {
      setMessage("");
    }
  }, [open]);

  // Esc closes the window
  useEffect(() => {
    if (!open) {
      return undefined;
    }

    const onKey = (event) => {
      if (event.key === "Escape") {
        onClose();
      }
    };

    window.addEventListener("keydown", onKey);

    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  const submit = async (event) => {
    event.preventDefault();

    setBusy(true);
    setMessage("");

    const problem = await onLogin(username.trim(), password);

    setBusy(false);

    if (problem) {
      setMessage(problem);
    } else {
      setPassword("");
    }
  };

  return (
    <div className="vf-modal-backdrop" onClick={onClose}>
      <div
        className="vf-modal"
        role="dialog"
        aria-modal="true"
        aria-label="Log in"
        onClick={(event) => event.stopPropagation()}
      >
        <h2>Log in to VeriFact AI</h2>

        <p className="vf-modal-hint">
          Demo account: username <strong>demo</strong>, password{" "}
          <strong>demo123</strong>
        </p>

        <form onSubmit={submit}>
          <label htmlFor="vf-username">Username</label>
          <input
            id="vf-username"
            type="text"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            autoComplete="username"
            autoFocus
          />

          <label htmlFor="vf-password">Password</label>
          <input
            id="vf-password"
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="current-password"
          />

          {message && <div className="vf-modal-error">⚠ {message}</div>}

          <div className="vf-modal-actions">
            <button
              type="button"
              className="vf-btn vf-btn-outline"
              onClick={onClose}
            >
              Cancel
            </button>

            <button type="submit" className="vf-btn" disabled={busy}>
              {busy ? "Logging in..." : "Log in"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}


// ------------------------------------------------------------
// Navigation bar
// ------------------------------------------------------------

function Navbar({ user, onLoginClick, onLogout }) {
  const goTo = (id) => {
    if (id === "top") {
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }

    document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <header className="vf-nav">
      <div className="vf-logo" onClick={() => goTo("top")}>
        <span>VeriFact</span> AI
      </div>

      <nav className="vf-links">
        <button onClick={() => goTo("top")}>Home</button>
        <button onClick={() => goTo("verification-section")}>Verify</button>
        <button onClick={() => goTo("history-section")}>History</button>
        <button onClick={() => goTo("how-section")}>How It Works</button>
      </nav>

      <div className="vf-actions">
        {user ? (
          <>
            <span className="vf-user">Hi, {user}</span>

            <button className="vf-btn vf-btn-outline" onClick={onLogout}>
              Log out
            </button>
          </>
        ) : (
          <button className="vf-btn" onClick={onLoginClick}>
            Login
          </button>
        )}
      </div>
    </header>
  );
}

export default Navbar;
