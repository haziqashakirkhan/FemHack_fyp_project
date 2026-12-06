import { motion } from "framer-motion";
import { ArrowUpRight } from "lucide-react";

interface CategoriesSectionProps {
  onSelectHome: () => void;
  onSelectHealth: () => void;
  onSelectPolicy: () => void;
}

const PILLARS = [
  {
    num: "01",
    key: "home",
    title: "Home Services",
    description:
      "Electricians, plumbers, AC repair, carpentry, deep cleaning, and pest control with verified profiles and PKR estimates.",
    cta: "Browse home providers",
  },
  {
    num: "02",
    key: "health",
    title: "Health Appointments",
    description:
      "GP consultations, lab tests at home, dental check-ups, and physiotherapy scheduled safely without automated medical diagnoses.",
    cta: "Browse health providers",
  },
  {
    num: "03",
    key: "policy",
    title: "Policy & Support",
    description:
      "Immediate, grounded answers on no-show refunds, cancellation fees, accepted payment channels, and safety verification.",
    cta: "Explore policy guide",
  },
];

export function CategoriesSection({
  onSelectHome,
  onSelectHealth,
  onSelectPolicy,
}: CategoriesSectionProps) {
  const handleSelect = (key: string) => {
    if (key === "home") onSelectHome();
    else if (key === "health") onSelectHealth();
    else onSelectPolicy();
  };

  return (
    <section className="pillars-band">
      <div className="container">
        <div className="pillars-header-split">
          <motion.div
            initial={{ opacity: 0, y: 18 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.25 }}
            transition={{ duration: 0.5 }}
          >
            <span className="editorial-label editorial-label-light">
              01 / Service Ecosystem
            </span>
            <h2 className="section-title" style={{ marginTop: "0.9rem" }}>
              Three disciplines, unified by a single thread.
            </h2>
          </motion.div>

          <motion.p
            initial={{ opacity: 0, y: 16 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.25 }}
            transition={{ duration: 0.5, delay: 0.1 }}
            style={{ color: "var(--color-fresh-green)", fontSize: "1rem", lineHeight: 1.65 }}
          >
            Sahulat connects household maintenance, healthcare scheduling, and transparent policy
            support—remembering your neighbourhood and requiring your explicit approval before any
            booking or payment is finalised.
          </motion.p>
        </div>

        <div className="pillars-horizontal-strip">
          {PILLARS.map((item, idx) => (
            <motion.article
              key={item.key}
              className="pillar-column"
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.2 }}
              transition={{ duration: 0.42, delay: idx * 0.08 }}
              onClick={() => handleSelect(item.key)}
            >
              <div>
                <div className="pillar-index">{item.num}</div>
                <h3 style={{ fontSize: "1.6rem", marginTop: "1.1rem", marginBottom: "0.65rem" }}>
                  {item.title}
                </h3>
                <p style={{ fontSize: "0.9rem", color: "var(--color-pale-sage)", lineHeight: 1.65 }}>
                  {item.description}
                </p>
              </div>

              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: "0.82rem", fontWeight: 500, color: "var(--color-brass)" }}>
                <span>{item.cta}</span>
                <ArrowUpRight size={17} />
              </div>
            </motion.article>
          ))}
        </div>
      </div>
    </section>
  );
}
