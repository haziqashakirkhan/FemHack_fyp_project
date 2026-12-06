import { useState, type MouseEvent } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowUpRight, HeartPulse, ShieldCheck, Wrench } from "lucide-react";

interface ServiceHubVisualProps {
  onSelectCategory: (categoryKey: "home" | "health" | "policy") => void;
}

const ECOSYSTEM_NODES = [
  {
    key: "home" as const,
    index: "01",
    label: "Home Services",
    caption: "Verified electricians, plumbers, AC specialists & cleaners across Karachi.",
    icon: Wrench,
    style: { left: "4%", top: "10%" },
  },
  {
    key: "health" as const,
    index: "02",
    label: "Health",
    caption: "GP consultations, home lab tests, dental check-ups & physiotherapy.",
    icon: HeartPulse,
    style: { right: "4%", top: "18%" },
  },
  {
    key: "policy" as const,
    index: "03",
    label: "Support",
    caption: "Clear refund, cancellation, and verified-provider standards.",
    icon: ShieldCheck,
    style: { left: "24%", bottom: "4%" },
  },
];

export function ServiceHubVisual({ onSelectCategory }: ServiceHubVisualProps) {
  const [activeKey, setActiveKey] = useState<"home" | "health" | "policy">("home");
  const [tilt, setTilt] = useState({ x: 0, y: 0 });

  const activeItem = ECOSYSTEM_NODES.find((n) => n.key === activeKey) || ECOSYSTEM_NODES[0];

  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const rx = (e.clientX - rect.left) / rect.width - 0.5;
    const ry = (e.clientY - rect.top) / rect.height - 0.5;
    setTilt({ x: rx * 10, y: ry * 8 });
  };

  return (
    <div
      className="ecosystem-monolith"
      onMouseMove={handleMouseMove}
      onMouseLeave={() => setTilt({ x: 0, y: 0 })}
    >
      <div className="ecosystem-ambient" />

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.7rem", letterSpacing: "0.14em", textTransform: "uppercase", color: "var(--color-fresh-green)", zIndex: 2 }}>
        <span>Connected Service Architecture</span>
        <span style={{ color: "var(--color-brass)" }}>Karachi</span>
      </div>

      <motion.div
        className="ecosystem-stage-3d"
        animate={{ rotateY: tilt.x * 0.5, rotateX: -tilt.y * 0.5 }}
        transition={{ type: "spring", stiffness: 100, damping: 20 }}
      >
        <div className="ecosystem-plane" />

        <svg className="ecosystem-svg-layer" viewBox="0 0 420 295" fill="none" aria-hidden="true">
          <ellipse
            cx="210"
            cy="148"
            rx="165"
            ry="98"
            stroke="#B8D0B5"
            strokeOpacity="0.22"
            strokeWidth="1"
          />
          <ellipse
            cx="210"
            cy="148"
            rx="114"
            ry="66"
            stroke="#B9A477"
            strokeOpacity="0.32"
            strokeWidth="1"
            transform="rotate(-14 210 148)"
          />

          <motion.path
            d="M210 148 Q 140 102 96 66"
            stroke={activeKey === "home" ? "#B9A477" : "#B8D0B5"}
            strokeOpacity={activeKey === "home" ? "0.9" : "0.35"}
            strokeWidth="1.4"
            strokeDasharray="4 5"
            animate={{ strokeDashoffset: [0, -18] }}
            transition={{ repeat: Infinity, duration: 3.5, ease: "linear" }}
          />
          <motion.path
            d="M210 148 Q 285 112 328 84"
            stroke={activeKey === "health" ? "#B9A477" : "#B8D0B5"}
            strokeOpacity={activeKey === "health" ? "0.9" : "0.35"}
            strokeWidth="1.4"
            strokeDasharray="4 5"
            animate={{ strokeDashoffset: [0, -18] }}
            transition={{ repeat: Infinity, duration: 3.8, ease: "linear" }}
          />
          <motion.path
            d="M210 148 Q 195 208 186 244"
            stroke={activeKey === "policy" ? "#B9A477" : "#B8D0B5"}
            strokeOpacity={activeKey === "policy" ? "0.9" : "0.35"}
            strokeWidth="1.4"
            strokeDasharray="4 5"
            animate={{ strokeDashoffset: [0, -18] }}
            transition={{ repeat: Infinity, duration: 4.2, ease: "linear" }}
          />

          <circle cx="84" cy="184" r="3" fill="#B8D0B5" fillOpacity="0.7" />
          <circle cx="348" cy="188" r="3" fill="#B9A477" fillOpacity="0.85" />
          <circle cx="222" cy="51" r="3" fill="#B8D0B5" fillOpacity="0.7" />
        </svg>

        <div className="ecosystem-hub-core">
          <span className="font-display" style={{ fontSize: "1.12rem", color: "#F8F7F0" }}>
            Sahulat
          </span>
        </div>

        {ECOSYSTEM_NODES.map((node) => {
          const Icon = node.icon;
          const isActive = activeKey === node.key;
          return (
            <button
              key={node.key}
              type="button"
              className={`ecosystem-anchor ${isActive ? "active" : ""}`}
              style={node.style}
              onMouseEnter={() => setActiveKey(node.key)}
              onFocus={() => setActiveKey(node.key)}
              onClick={() => onSelectCategory(node.key)}
            >
              <Icon size={15} color="#B9A477" />
              <span style={{ textAlign: "left" }}>
                <span style={{ display: "block", fontSize: "0.8rem", fontWeight: 600 }}>
                  {node.label}
                </span>
                <span style={{ display: "block", fontSize: "0.66rem", color: "var(--color-fresh-green)" }}>
                  {node.index}
                </span>
              </span>
            </button>
          );
        })}
      </motion.div>

      <div style={{ borderTop: "1px solid rgba(244, 243, 236, 0.16)", paddingTop: "1rem", display: "flex", alignItems: "center", justifyContent: "space-between", gap: "1rem", zIndex: 2 }}>
        <AnimatePresence mode="wait">
          <motion.div
            key={activeItem.key}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.22 }}
          >
            <div style={{ fontSize: "0.68rem", letterSpacing: "0.14em", textTransform: "uppercase", color: "var(--color-brass)" }}>
              {activeItem.index} · {activeItem.label}
            </div>
            <p style={{ fontSize: "0.82rem", color: "var(--color-pale-sage)", marginTop: "3px" }}>
              {activeItem.caption}
            </p>
          </motion.div>
        </AnimatePresence>

        <button
          type="button"
          className="btn btn-ghost"
          style={{ color: "#F4F3EC", flexShrink: 0 }}
          onClick={() => onSelectCategory(activeItem.key)}
        >
          <ArrowUpRight size={17} />
        </button>
      </div>
    </div>
  );
}
