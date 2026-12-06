import { useState } from "react";
import { LogOut, Menu, X } from "lucide-react";
import type { UserProfile } from "../api/types";

interface NavbarProps {
  activeSection: string;
  user: UserProfile | null;
  onLogout: () => void;
  onGoLogin: () => void;
  onGoRegister: () => void;
  onNavigate: (sectionId: string) => void;
}

export function Navbar({
  activeSection,
  user,
  onLogout,
  onGoLogin,
  onGoRegister,
  onNavigate,
}: NavbarProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const links = [
    { id: "home", label: "Overview" },
    { id: "assistant", label: "Concierge" },
    { id: "explore", label: "Directory" },
    { id: "bookings", label: "Schedule" },
    { id: "support", label: "Policy & Wallet" },
  ];

  const handleNav = (id: string) => {
    setMobileOpen(false);
    onNavigate(id);
  };

  const initial = user?.full_name?.trim().charAt(0).toUpperCase() || "S";

  return (
    <header className="navbar">
      <div className="container navbar-inner">
        <a
          href="#home"
          className="brand-mark"
          onClick={(e) => {
            e.preventDefault();
            handleNav("home");
          }}
        >
          <svg width="28" height="28" viewBox="0 0 32 32" fill="none" aria-hidden="true">
            <rect width="32" height="32" rx="2" fill="#173729" />
            <circle cx="16" cy="16" r="8" stroke="#B9A477" strokeWidth="1.2" />
            <path
              d="M12.2 16.2L14.8 18.8L20.1 13.5"
              stroke="#F4F3EC"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <span className="brand-wordmark">Sahulat</span>
        </a>

        <nav className="nav-links" aria-label="Primary Navigation">
          {links.map((item) => (
            <a
              key={item.id}
              href={`#${item.id}`}
              className={`nav-link ${activeSection === item.id ? "active" : ""}`}
              onClick={(e) => {
                e.preventDefault();
                handleNav(item.id);
              }}
            >
              {item.label}
            </a>
          ))}
        </nav>

        <div className="nav-actions">
          {user ? (
            <>
              <div className="user-identity desktop-only" title={user.email}>
                <span className="user-monogram">{initial}</span>
                <span>{user.full_name}</span>
              </div>
              <button
                type="button"
                className="btn btn-secondary desktop-only"
                style={{ padding: "0.48rem 0.9rem", fontSize: "0.78rem" }}
                onClick={onLogout}
              >
                <LogOut size={13} />
                Sign Out
              </button>
            </>
          ) : (
            <>
              <button type="button" className="btn btn-ghost desktop-only" onClick={onGoLogin}>
                Sign In
              </button>
              <button
                type="button"
                className="btn btn-primary desktop-only"
                style={{ padding: "0.55rem 1.1rem" }}
                onClick={onGoRegister}
              >
                Create Account
              </button>
            </>
          )}

          <button
            type="button"
            className="mobile-menu-btn"
            onClick={() => setMobileOpen((o) => !o)}
            aria-label={mobileOpen ? "Close menu" : "Open menu"}
          >
            {mobileOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>
      </div>

      {mobileOpen && (
        <div className="mobile-drawer">
          {links.map((item) => (
            <a
              key={item.id}
              href={`#${item.id}`}
              className={`nav-link ${activeSection === item.id ? "active" : ""}`}
              onClick={(e) => {
                e.preventDefault();
                handleNav(item.id);
              }}
            >
              {item.label}
            </a>
          ))}
          {user ? (
            <button type="button" className="btn btn-secondary" onClick={onLogout}>
              <LogOut size={14} />
              Sign Out ({user.full_name})
            </button>
          ) : (
            <div style={{ display: "flex", gap: "8px" }}>
              <button type="button" className="btn btn-secondary" style={{ flex: 1 }} onClick={onGoLogin}>
                Sign In
              </button>
              <button type="button" className="btn btn-primary" style={{ flex: 1 }} onClick={onGoRegister}>
                Register
              </button>
            </div>
          )}
        </div>
      )}
    </header>
  );
}
