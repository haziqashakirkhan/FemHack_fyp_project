import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { ArrowUpRight, MapPin, Search, ShieldCheck, Star } from "lucide-react";
import { ApiError, sahulatApi } from "../api/sahulatApi";
import type { ProviderRecord } from "../api/types";

interface ExploreServicesSectionProps {
  selectedCategory: string;
  onChangeCategory: (cat: string) => void;
  onTriggerChatPrompt: (prompt: string) => void;
}

const CATEGORIES = ["All", "Home Services", "Health", "Bills & Top-ups", "Education"];
const AREAS = [
  "",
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

export function ExploreServicesSection({
  selectedCategory,
  onChangeCategory,
  onTriggerChatPrompt,
}: ExploreServicesSectionProps) {
  const [query, setQuery] = useState("");
  const [area, setArea] = useState("");
  const [verifiedOnly, setVerifiedOnly] = useState(true);
  const [providers, setProviders] = useState<ProviderRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const fetchProviders = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await sahulatApi.getProviders({
          query: query.trim() || undefined,
          category: selectedCategory === "All" ? undefined : selectedCategory,
          area: area || undefined,
          verified_only: verifiedOnly,
          limit: 8,
        });
        if (active) setProviders(res.providers);
      } catch (err) {
        if (active) {
          setError(err instanceof ApiError ? err.detail : "Unable to load service providers.");
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    fetchProviders();
    return () => {
      active = false;
    };
  }, [query, selectedCategory, area, verifiedOnly]);

  return (
    <section id="explore" className="directory-band">
      <div className="container directory-split">
        {/* Sticky Left Filter Column */}
        <div className="directory-filters-sticky">
          <span className="editorial-label">03 / Provider Ledger</span>
          <h2 style={{ fontSize: "clamp(1.9rem, 3vw, 2.7rem)", lineHeight: 1.08 }}>
            Verified specialists across Karachi.
          </h2>
          <p style={{ fontSize: "0.9rem", color: "var(--color-text-muted)" }}>
            Filter by discipline or neighbourhood and jump straight into live slot checking.
          </p>

          <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
            {CATEGORIES.map((cat) => (
              <button
                key={cat}
                type="button"
                className={`btn ${selectedCategory === cat ? "btn-primary" : "btn-secondary"}`}
                style={{ padding: "0.42rem 0.85rem", fontSize: "0.78rem" }}
                onClick={() => onChangeCategory(cat)}
              >
                {cat}
              </button>
            ))}
          </div>

          <div style={{ position: "relative" }}>
            <Search
              size={14}
              style={{ position: "absolute", left: "11px", top: "50%", transform: "translateY(-50%)", color: "var(--color-text-muted)" }}
            />
            <input
              className="input"
              style={{ paddingLeft: "32px" }}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search name or service..."
              aria-label="Search providers"
            />
          </div>

          <select
            className="select"
            value={area}
            onChange={(e) => setArea(e.target.value)}
            aria-label="Filter by area"
          >
            <option value="">All Karachi Areas</option>
            {AREAS.filter(Boolean).map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>

          <label style={{ display: "inline-flex", alignItems: "center", gap: "8px", fontSize: "0.82rem", cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={verifiedOnly}
              onChange={(e) => setVerifiedOnly(e.target.checked)}
            />
            Verified professionals only
          </label>
        </div>

        {/* Right Hairline Ledger */}
        <div>
          {loading ? (
            <div style={{ padding: "3rem 0", borderTop: "1px solid var(--hairline-strong)" }}>
              <div className="line-loader">
                <span className="line-loader-bar" />
                <span>Loading directory</span>
              </div>
            </div>
          ) : error ? (
            <div style={{ padding: "1.5rem", borderLeft: "2px solid var(--dot-err)", color: "var(--dot-err)" }}>
              {error}
            </div>
          ) : providers.length === 0 ? (
            <div style={{ padding: "2.5rem 0", borderTop: "1px solid var(--hairline-strong)", color: "var(--color-text-muted)" }}>
              No providers matched your current filters.
            </div>
          ) : (
            <div className="directory-ledger">
              {providers.map((p, idx) => (
                <motion.article
                  key={p.provider_id}
                  className="directory-ledger-row"
                  initial={{ opacity: 0, y: 8 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true, amount: 0.1 }}
                  transition={{ duration: 0.25, delay: idx * 0.03 }}
                >
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: "8px", fontSize: "0.7rem", fontWeight: 600, letterSpacing: "0.1em", textTransform: "uppercase", color: "var(--color-forest)" }}>
                      <span>{p.service_name || p.category}</span>
                      {p.verified && (
                        <span style={{ display: "inline-flex", alignItems: "center", gap: "3px", color: "var(--color-evergreen)" }}>
                          <ShieldCheck size={12} /> Verified
                        </span>
                      )}
                    </div>
                    <h3 style={{ fontSize: "1.35rem", marginTop: "2px" }}>{p.provider_name}</h3>
                    <div style={{ display: "flex", alignItems: "center", gap: "5px", marginTop: "4px", fontSize: "0.76rem", color: "var(--color-text-muted)" }}>
                      <MapPin size={12} />
                      <span>{p.areas_served.join(", ")}</span>
                    </div>
                  </div>

                  <div style={{ fontSize: "0.82rem" }}>
                    <div style={{ fontWeight: 600, color: "var(--color-evergreen)" }}>
                      PKR {p.min_price_pkr} – {p.max_price_pkr}
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: "8px", marginTop: "4px", color: "var(--color-text-muted)" }}>
                      <span style={{ display: "inline-flex", alignItems: "center", gap: "3px", color: "var(--color-charcoal)" }}>
                        <Star size={12} color="#B9A477" fill="#B9A477" />
                        {p.rating_avg}
                      </span>
                      <span>({p.review_count})</span>
                      <span>· {p.years_experience} yrs</span>
                    </div>
                  </div>

                  <button
                    type="button"
                    className="btn btn-secondary"
                    style={{ padding: "0.5rem 0.9rem", fontSize: "0.78rem" }}
                    onClick={() =>
                      onTriggerChatPrompt(
                        `Check available slots for ${p.provider_id} (${p.service_name}) in ${area || p.areas_served[0] || "DHA"}`
                      )
                    }
                  >
                    Book
                    <ArrowUpRight size={14} />
                  </button>
                </motion.article>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
