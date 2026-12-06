import type { HealthResponse } from "../api/types";

interface FooterProps {
  health: HealthResponse | null;
  healthError: boolean;
}

export function Footer({ health, healthError }: FooterProps) {
  return (
    <footer
      style={{
        borderTop: "1px solid var(--hairline-light)",
        backgroundColor: "var(--color-evergreen)",
        color: "var(--color-fresh-green)",
        paddingBlock: "2.25rem",
      }}
    >
      <div
        className="container"
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "1rem",
          fontSize: "0.82rem",
        }}
      >
        <div>
          <span className="font-display" style={{ fontSize: "1.25rem", color: "var(--color-cream)", marginRight: "14px" }}>
            Sahulat
          </span>
          <span>Everyday home, health & support concierge · Karachi</span>
        </div>

        <div className="status-inline" style={{ color: "var(--color-pale-sage)" }}>
          {healthError ? (
            <>
              <span className="status-dot dot-err" />
              <span>Service temporarily offline</span>
            </>
          ) : health ? (
            <>
              <span className="status-dot" style={{ backgroundColor: "#88C9A1" }} />
              <span>All Services Active</span>
            </>
          ) : (
            <span>Connecting...</span>
          )}
        </div>
      </div>
    </footer>
  );
}
