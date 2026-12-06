import { useState, type FormEvent } from "react";
import { motion } from "framer-motion";
import { ArrowRight } from "lucide-react";
import { ServiceHubVisual } from "./ServiceHubVisual";

interface HeroSectionProps {
  onStartConversation: () => void;
  onQuickAsk: (prompt: string) => void;
  onExploreServices: (category?: string) => void;
  onJumpSupport: () => void;
}

const HEADLINE_LINES = [
  { text: "Everyday", italic: false },
  { text: "services.", italic: true },
  { text: "One intelligent", italic: false },
  { text: "concierge.", italic: false },
];

export function HeroSection({
  onStartConversation,
  onQuickAsk,
  onExploreServices,
  onJumpSupport,
}: HeroSectionProps) {
  const [heroQuery, setHeroQuery] = useState("");

  const handleSelect = (key: "home" | "health" | "policy") => {
    if (key === "home") onExploreServices("Home Services");
    else if (key === "health") onExploreServices("Health");
    else onJumpSupport();
  };

  const handleHeroSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (heroQuery.trim()) {
      onQuickAsk(heroQuery.trim());
      setHeroQuery("");
    } else {
      onStartConversation();
    }
  };

  return (
    <section id="home" className="hero-editorial grid-backdrop">
      <div className="hero-watermark" aria-hidden="true">
        SAHULAT
      </div>

      <div className="container hero-asymmetric-grid">
        <div>
          <motion.span
            className="editorial-label"
            initial={{ opacity: 0, x: -12 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.45, ease: [0.19, 1, 0.22, 1] }}
          >
            00 / Karachi Service Concierge
          </motion.span>

          <h1 className="hero-headline" aria-label="Everyday services. One intelligent concierge.">
            {HEADLINE_LINES.map((line, idx) => (
              <span key={line.text} className="mask-line" style={{ display: "block" }}>
                <motion.span
                  style={{ display: "inline-block" }}
                  initial={{ y: "105%" }}
                  animate={{ y: "0%" }}
                  transition={{
                    duration: 0.65,
                    delay: 0.08 + idx * 0.08,
                    ease: [0.19, 1, 0.22, 1],
                  }}
                >
                  {line.italic ? <em>{line.text}</em> : line.text}
                </motion.span>
              </span>
            ))}
          </h1>

          <motion.p
            className="hero-supporting"
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.38, ease: [0.19, 1, 0.22, 1] }}
          >
            Find trusted services, manage appointments, and get the help you need — all through one
            simple conversation.
          </motion.p>

          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.48, ease: [0.19, 1, 0.22, 1] }}
          >
            <form className="hero-command-form" onSubmit={handleHeroSubmit}>
              <input
                className="hero-command-input"
                value={heroQuery}
                onChange={(e) => setHeroQuery(e.target.value)}
                placeholder="Ask Sahulat — e.g. Find an electrician in DHA..."
                aria-label="Ask Sahulat"
              />
              <button type="submit" className="btn btn-primary" style={{ borderRadius: 0 }}>
                Ask Sahulat
                <ArrowRight size={15} />
              </button>
            </form>

            <div className="hero-quick-links">
              <span>Try:</span>
              <button type="button" className="hero-quick-btn" onClick={() => onQuickAsk("Find an electrician in DHA")}>
                Electrician in DHA
              </button>
              <button type="button" className="hero-quick-btn" onClick={() => onQuickAsk("Book a doctor appointment.")}>
                Doctor appointment
              </button>
              <button type="button" className="hero-quick-btn" onClick={() => onQuickAsk("Check cancellation policy.")}>
                Cancellation policy
              </button>
            </div>
          </motion.div>
        </div>

        <motion.div
          initial={{ opacity: 0, y: 24 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.65, delay: 0.2, ease: [0.19, 1, 0.22, 1] }}
        >
          <ServiceHubVisual onSelectCategory={handleSelect} />
        </motion.div>
      </div>
    </section>
  );
}
