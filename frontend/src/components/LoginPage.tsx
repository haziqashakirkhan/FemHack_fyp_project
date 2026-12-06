import { useState, type FormEvent } from "react";
import { motion } from "framer-motion";
import { ArrowRight, Lock } from "lucide-react";
import { ApiError, sahulatApi, setStoredToken } from "../api/sahulatApi";
import type { UserProfile } from "../api/types";

interface LoginPageProps {
  onSuccess: (user: UserProfile) => void;
  onGoRegister: () => void;
  onGoHome: () => void;
}

export function LoginPage({ onSuccess, onGoRegister, onGoHome }: LoginPageProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError("Please enter both your email address and password.");
      return;
    }
    setLoading(true);
    try {
      const res = await sahulatApi.login({ email: email.trim(), password });
      setStoredToken(res.token);
      onSuccess(res.user);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to sign in right now. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <motion.div
      className="auth-split"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.35 }}
    >
      <div className="auth-brand-pane">
        <div>
          <span className="eyebrow eyebrow-dark">
            <span className="eyebrow-dot" />
            Member Access
          </span>
          <h1 style={{ fontSize: "clamp(2.2rem, 3.6vw, 3.2rem)", lineHeight: 1.08, marginTop: "1.25rem" }}>
            Welcome back to calmer household care.
          </h1>
          <p style={{ color: "var(--color-fresh-green)", marginTop: "1.1rem", maxWidth: "40ch", fontSize: "1rem" }}>
            Sign in to continue your conversations, manage upcoming bookings, and review your
            protected Sahulat Wallet.
          </p>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem", fontSize: "0.86rem", color: "var(--color-light-sage)" }}>
          <div>• Private booking history & upcoming schedule</div>
          <div>• Remembered neighbourhood preferences across Karachi</div>
          <div>• Explicit confirmation before every booking or payment</div>
        </div>
      </div>

      <div className="auth-form-pane">
        <div className="auth-card">
          <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "0.5rem" }}>
            <Lock size={16} color="#244B3A" />
            <span style={{ fontSize: "0.78rem", fontWeight: 600, color: "var(--color-forest)", textTransform: "uppercase", letterSpacing: "0.08em" }}>
              Sign In
            </span>
          </div>
          <h2 style={{ fontSize: "1.75rem", marginBottom: "0.4rem" }}>Access your account</h2>
          <p style={{ fontSize: "0.86rem", color: "var(--color-text-muted)", marginBottom: "1.5rem" }}>
            Enter the email and password you registered with Sahulat.
          </p>

          {error && (
            <div
              style={{
                padding: "0.75rem 0.9rem",
                borderRadius: "var(--radius-md)",
                backgroundColor: "var(--color-status-err-bg)",
                color: "var(--color-status-err-text)",
                fontSize: "0.84rem",
                marginBottom: "1rem",
              }}
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
            <div>
              <label style={{ display: "block", fontSize: "0.8rem", fontWeight: 500, marginBottom: "5px" }}>
                Email Address
              </label>
              <input
                type="email"
                className="input"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="ayesha@example.com"
                required
              />
            </div>

            <div>
              <label style={{ display: "block", fontSize: "0.8rem", fontWeight: 500, marginBottom: "5px" }}>
                Password
              </label>
              <input
                type="password"
                className="input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
                required
              />
            </div>

            <button type="submit" className="btn btn-primary" style={{ marginTop: "0.35rem" }} disabled={loading}>
              {loading ? "Signing in..." : "Sign In"}
              <ArrowRight size={15} />
            </button>
          </form>

          <div style={{ marginTop: "1.5rem", paddingTop: "1.25rem", borderTop: "1px solid var(--color-border)", fontSize: "0.84rem", display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "8px" }}>
            <button type="button" className="btn btn-ghost" style={{ padding: 0 }} onClick={onGoRegister}>
              New to Sahulat? Create an account
            </button>
            <button type="button" className="btn btn-ghost" style={{ padding: 0, color: "var(--color-text-muted)" }} onClick={onGoHome}>
              Back to Home
            </button>
          </div>
        </div>
      </div>
    </motion.div>
  );
}
