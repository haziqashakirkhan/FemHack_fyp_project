import { useState, type FormEvent } from "react";
import { motion } from "framer-motion";
import { ArrowRight, UserPlus } from "lucide-react";
import { ApiError, sahulatApi, setStoredToken } from "../api/sahulatApi";
import type { UserProfile } from "../api/types";

interface RegisterPageProps {
  onSuccess: (user: UserProfile) => void;
  onGoLogin: () => void;
  onGoHome: () => void;
}

const KARACHI_AREAS = [
  "DHA",
  "Clifton",
  "PECHS",
  "Gulshan-e-Iqbal",
  "North Nazimabad",
  "Nazimabad",
  "Gulistan-e-Johar",
  "FB Area",
  "Saddar",
  "Malir",
  "Korangi",
  "Lyari",
];

export function RegisterPage({ onSuccess, onGoLogin, onGoHome }: RegisterPageProps) {
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [phone, setPhone] = useState("");
  const [area, setArea] = useState("DHA");
  const [preferredLanguage, setPreferredLanguage] = useState("English");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (fullName.trim().length < 2) {
      setError("Please enter your full name.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    setLoading(true);
    try {
      const res = await sahulatApi.register({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        phone: phone.trim() || "0300-0000000",
        area,
        preferred_language: preferredLanguage,
      });
      setStoredToken(res.token);
      onSuccess(res.user);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to create account right now.");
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
            Join Sahulat
          </span>
          <h1 style={{ fontSize: "clamp(2.2rem, 3.6vw, 3.2rem)", lineHeight: 1.08, marginTop: "1.25rem" }}>
            One personal concierge for Karachi homes.
          </h1>
          <p style={{ color: "var(--color-fresh-green)", marginTop: "1.1rem", maxWidth: "40ch", fontSize: "1rem" }}>
            Create your account in seconds to book verified home technicians, schedule doctor
            appointments, and ask questions in English or Urdu.
          </p>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem", fontSize: "0.86rem", color: "var(--color-light-sage)" }}>
          <div>• Transparent PKR pricing before every visit</div>
          <div>• Built-in Sahulat Wallet with session spending limits</div>
          <div>• Dedicated personal dashboard & booking controls</div>
        </div>
      </div>

      <div className="auth-form-pane">
        <div className="auth-card">
          <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "0.5rem" }}>
            <UserPlus size={16} color="#244B3A" />
            <span style={{ fontSize: "0.78rem", fontWeight: 600, color: "var(--color-forest)", textTransform: "uppercase", letterSpacing: "0.08em" }}>
              Create Account
            </span>
          </div>
          <h2 style={{ fontSize: "1.75rem", marginBottom: "0.4rem" }}>Get started with Sahulat</h2>
          <p style={{ fontSize: "0.86rem", color: "var(--color-text-muted)", marginBottom: "1.25rem" }}>
            Tell us your name and neighbourhood so we can personalise your experience.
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

          <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
            <div>
              <label style={{ display: "block", fontSize: "0.8rem", fontWeight: 500, marginBottom: "4px" }}>
                Full Name
              </label>
              <input
                className="input"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Ayesha Siddiqui"
                required
              />
            </div>

            <div>
              <label style={{ display: "block", fontSize: "0.8rem", fontWeight: 500, marginBottom: "4px" }}>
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
              <label style={{ display: "block", fontSize: "0.8rem", fontWeight: 500, marginBottom: "4px" }}>
                Password (min. 8 characters)
              </label>
              <input
                type="password"
                className="input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Create a strong password"
                minLength={8}
                required
              />
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
              <div>
                <label style={{ display: "block", fontSize: "0.8rem", fontWeight: 500, marginBottom: "4px" }}>
                  Karachi Area
                </label>
                <select className="select" value={area} onChange={(e) => setArea(e.target.value)}>
                  {KARACHI_AREAS.map((a) => (
                    <option key={a} value={a}>
                      {a}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label style={{ display: "block", fontSize: "0.8rem", fontWeight: 500, marginBottom: "4px" }}>
                  Language
                </label>
                <select
                  className="select"
                  value={preferredLanguage}
                  onChange={(e) => setPreferredLanguage(e.target.value)}
                >
                  <option value="English">English</option>
                  <option value="Urdu">Urdu</option>
                  <option value="Roman Urdu">Roman Urdu</option>
                </select>
              </div>
            </div>

            <div>
              <label style={{ display: "block", fontSize: "0.8rem", fontWeight: 500, marginBottom: "4px" }}>
                Phone Number (optional)
              </label>
              <input
                className="input"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="0300-1234567"
              />
            </div>

            <button type="submit" className="btn btn-primary" style={{ marginTop: "0.35rem" }} disabled={loading}>
              {loading ? "Creating account..." : "Create Account"}
              <ArrowRight size={15} />
            </button>
          </form>

          <div style={{ marginTop: "1.35rem", paddingTop: "1.1rem", borderTop: "1px solid var(--color-border)", fontSize: "0.84rem", display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "8px" }}>
            <button type="button" className="btn btn-ghost" style={{ padding: 0 }} onClick={onGoLogin}>
              Already registered? Sign in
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
