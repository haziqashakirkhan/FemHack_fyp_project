import { useEffect, useRef, useState, type FormEvent } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowRight,
  Calendar,
  CheckCircle2,
  Clock,
  MapPin,
  Plus,
  ShieldCheck,
  Star,
  Wallet,
} from "lucide-react";
import { ApiError, sahulatApi } from "../api/sahulatApi";
import type {
  ConfirmActionResponse,
  PendingConfirmationItem,
  ProviderRecord,
  UserConversationSummary,
  UserProfile,
} from "../api/types";

export interface UiChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  providers?: ProviderRecord[];
  slots?: { providerId?: string; date: string; slot: string }[];
  pendingConfirmations?: PendingConfirmationItem[];
}

interface ConciergeSectionProps {
  user: UserProfile | null;
  externalPrompt: string | null;
  onConsumeExternalPrompt: () => void;
  onMutationSuccess: () => void;
  onGoLogin: () => void;
}

const SUGGESTED_PROMPTS_EN = [
  "Find an electrician.",
  "Book a doctor appointment.",
  "Check cancellation policy.",
  "Show my bookings.",
];

const SUGGESTED_PROMPTS_RU = [
  "Mujhe Gulshan mein electrician chahiye.",
  "Kal ke liye appointment book kar dein.",
  "Meri booking cancel karni hai.",
  "Aapki service ki policy kya hai?",
];

const SLOT_MATCH_RE = /(202\d-\d{2}-\d{2})\s+(\d{2}:\d{2})/g;
const PROV_ID_RE = /\b(P\d{4})\b/;

function extractSlotsFromReply(text: string): { providerId?: string; date: string; slot: string }[] {
  const pidMatch = PROV_ID_RE.exec(text);
  const providerId = pidMatch ? pidMatch[1] : undefined;
  const found: { providerId?: string; date: string; slot: string }[] = [];
  const seen = new Set<string>();
  let match: RegExpExecArray | null;
  const regex = new RegExp(SLOT_MATCH_RE);
  while ((match = regex.exec(text)) !== null) {
    const key = `${match[1]} ${match[2]}`;
    if (!seen.has(key)) {
      seen.add(key);
      found.push({ providerId, date: match[1], slot: match[2] });
    }
  }
  return found.slice(0, 6);
}

function makeConvId(): string {
  return `conv-${Math.random().toString(36).slice(2, 10)}`;
}

export function ConciergeSection({
  user,
  externalPrompt,
  onConsumeExternalPrompt,
  onMutationSuccess,
  onGoLogin,
}: ConciergeSectionProps) {
  const [conversationId, setConversationId] = useState<string>(() => makeConvId());
  const [userConversations, setUserConversations] = useState<UserConversationSummary[]>([]);
  const [messages, setMessages] = useState<UiChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [preferredArea, setPreferredArea] = useState<string | null>(user?.area || null);
  const [preferredLanguage, setPreferredLanguage] = useState<"Auto" | "English" | "Roman Urdu">(
    user?.preferred_language === "Roman Urdu" ? "Roman Urdu" : "Auto"
  );
  const [activeLanguageLabel, setActiveLanguageLabel] = useState<string>(
    user?.preferred_language || "English"
  );

  const [confirmState, setConfirmState] = useState<
    Record<
      string,
      {
        status: "idle" | "loading" | "confirmed" | "dismissed" | "error";
        detail?: string;
        result?: ConfirmActionResponse;
      }
    >
  >({});

  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [messages, isSending]);

  const refreshConversationList = async () => {
    if (!user) {
      setUserConversations([]);
      return;
    }
    try {
      const res = await sahulatApi.getMyConversations();
      setUserConversations(res.conversations);
    } catch {
      setUserConversations([]);
    }
  };

  useEffect(() => {
    setConversationId(makeConvId());
    setMessages([]);
    setPreferredArea(user?.area || null);
    setPreferredLanguage(user?.preferred_language === "Roman Urdu" ? "Roman Urdu" : "Auto");
    setActiveLanguageLabel(user?.preferred_language || "English");
    setErrorMsg(null);
    refreshConversationList();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.email]);

  const loadConversation = async (id: string) => {
    setErrorMsg(null);
    setConversationId(id);
    try {
      const detail = await sahulatApi.getConversation(id);
      setPreferredArea(detail.preferred_area || user?.area || null);
      setMessages(
        detail.messages
          .filter((m) => m.role === "user" || m.role === "assistant")
          .map((m) => ({
            id: `persisted-${m.id}`,
            role: m.role as "user" | "assistant",
            content: m.content,
          }))
      );
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.detail : "Unable to load this conversation.");
    }
  };

  const sendMessage = async (textToSend: string) => {
    const trimmed = textToSend.trim();
    if (!trimmed || isSending) return;

    setErrorMsg(null);
    setInput("");
    setMessages((prev) => [...prev, { id: `user-${Date.now()}`, role: "user", content: trimmed }]);
    setIsSending(true);

    try {
      const res = await sahulatApi.sendChat({
        message: trimmed,
        conversation_id: conversationId,
        preferred_language: preferredLanguage === "Auto" ? undefined : preferredLanguage,
      });

      if (res.preferred_area) setPreferredArea(res.preferred_area);
      if (res.preferred_language) setActiveLanguageLabel(res.preferred_language);

      let fetchedProviders: ProviderRecord[] | undefined;
      const searchTool = [...res.tool_calls]
        .reverse()
        .find((tc) => tc.tool === "search_providers" && (tc.count ?? 0) > 0);
      if (searchTool?.args) {
        try {
          const provData = await sahulatApi.getProviders({
            category: typeof searchTool.args.category === "string" ? searchTool.args.category : undefined,
            service_name: typeof searchTool.args.service_name === "string" ? searchTool.args.service_name : undefined,
            area: typeof searchTool.args.area === "string" ? searchTool.args.area : undefined,
            verified_only: true,
            limit: 3,
          });
          if (provData.providers.length > 0) {
            fetchedProviders = provData.providers;
          }
        } catch {
          // keep reply clean
        }
      }

      const slots =
        res.tool_calls.some((tc) => tc.tool === "check_availability") ||
          SLOT_MATCH_RE.test(res.reply)
          ? extractSlotsFromReply(res.reply)
          : [];

      setMessages((prev) => [
        ...prev,
        {
          id: `asst-${Date.now()}`,
          role: "assistant",
          content: res.reply,
          providers: fetchedProviders,
          slots,
          pendingConfirmations: res.pending_confirmations,
        },
      ]);

      if (user) {
        refreshConversationList();
      }
      if (res.reply.toLowerCase().includes("cancelled")) {
        onMutationSuccess();
      }
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.detail
          : "We couldn't reach Sahulat right now. Please try again shortly."
      );
    } finally {
      setIsSending(false);
    }
  };

  useEffect(() => {
    if (externalPrompt) {
      const prompt = externalPrompt;
      onConsumeExternalPrompt();
      sendMessage(prompt);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [externalPrompt]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    sendMessage(input);
  };

  const handleNewConversation = () => {
    setConversationId(makeConvId());
    setMessages([]);
    setPreferredArea(user?.area || null);
    setPreferredLanguage(user?.preferred_language === "Roman Urdu" ? "Roman Urdu" : "Auto");
    setActiveLanguageLabel(user?.preferred_language || "English");
    setErrorMsg(null);
  };

  const handleConfirmAction = async (conf: PendingConfirmationItem) => {
    const cid = conf.confirmation_id;
    setConfirmState((prev) => ({ ...prev, [cid]: { status: "loading" } }));
    try {
      const res = await sahulatApi.confirmPendingAction(cid);
      setConfirmState((prev) => ({
        ...prev,
        [cid]: { status: "confirmed", result: res },
      }));
      onMutationSuccess();
    } catch (err) {
      setConfirmState((prev) => ({
        ...prev,
        [cid]: {
          status: "error",
          detail: err instanceof ApiError ? err.detail : "Could not complete confirmation.",
        },
      }));
    }
  };

  const handleDismissConfirmation = (confId: string) => {
    setConfirmState((prev) => ({
      ...prev,
      [confId]: { status: "dismissed" },
    }));
  };

  return (
    <section id="assistant" className="conversation-band grid-backdrop">
      <div className="container">
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "flex-end", gap: "1.5rem", marginBottom: "2rem" }}>
          <div>
            <span className="editorial-label">
              02 / {user ? `Welcome back, ${user.full_name}` : "Live Conversation"}
            </span>
            <h2 style={{ fontSize: "clamp(2rem, 3.6vw, 3.1rem)", lineHeight: 1.05, marginTop: "0.75rem" }}>
              {user
                ? "Speak with Sahulat."
                : "One conversation, English or Urdu."}
            </h2>
          </div>

          <p style={{ maxWidth: "42ch", color: "var(--color-text-muted)", fontSize: "0.95rem" }}>
            Discover specialists, inspect open time slots, clarify policies, and confirm bookings
            only when you are ready.
          </p>
        </div>

        <div className="conversation-split">
          {/* Left Typographic Index Rail */}
          <aside className="conversation-index-rail">
            <div style={{ display: "flex", flexDirection: "column", gap: "1.5rem" }}>
              <button
                type="button"
                className="btn btn-primary"
                style={{ width: "100%", justifyContent: "space-between" }}
                onClick={handleNewConversation}
              >
                <span>New conversation</span>
                <Plus size={15} />
              </button>

              <div>
                <div style={{ fontSize: "0.7rem", fontWeight: 600, letterSpacing: "0.14em", textTransform: "uppercase", color: "var(--color-text-muted)", marginBottom: "0.5rem" }}>
                  Suggested Prompts
                </div>
                {(preferredLanguage === "Roman Urdu" ? SUGGESTED_PROMPTS_RU : SUGGESTED_PROMPTS_EN).map((p) => (
                  <button
                    key={p}
                    type="button"
                    className="hairline-prompt-btn"
                    onClick={() => sendMessage(p)}
                  >
                    <span>{p}</span>
                    <ArrowRight size={12} color="#244B3A" />
                  </button>
                ))}
              </div>

              <div>
                <div style={{ fontSize: "0.7rem", fontWeight: 600, letterSpacing: "0.14em", textTransform: "uppercase", color: "var(--color-text-muted)", marginBottom: "0.5rem" }}>
                  Saved Sessions
                </div>
                {!user ? (
                  <div style={{ fontSize: "0.8rem", color: "var(--color-text-muted)" }}>
                    <p style={{ marginBottom: "0.75rem" }}>
                      Sign in to save your conversations and access personal bookings.
                    </p>
                    <button type="button" className="btn btn-secondary" style={{ width: "100%", padding: "0.5rem" }} onClick={onGoLogin}>
                      Sign In
                    </button>
                  </div>
                ) : userConversations.length === 0 ? (
                  <p style={{ fontSize: "0.8rem", color: "var(--color-text-muted)" }}>
                    Your conversations will appear here.
                  </p>
                ) : (
                  <div>
                    {userConversations.slice(0, 5).map((c) => (
                      <button
                        key={c.conversation_id}
                        type="button"
                        className="hairline-prompt-btn"
                        style={{
                          fontWeight: c.conversation_id === conversationId ? 700 : 400,
                          color: c.conversation_id === conversationId ? "var(--color-evergreen)" : undefined,
                        }}
                        onClick={() => loadConversation(c.conversation_id)}
                      >
                        <span>{c.title}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div style={{ borderTop: "1px solid var(--hairline)", paddingTop: "0.75rem" }}>
              <div style={{ fontSize: "0.7rem", color: "var(--color-text-muted)", marginBottom: "0.4rem", textTransform: "uppercase", letterSpacing: "0.06em" }}>
                Language
              </div>
              <div style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                {(["Auto", "English", "Roman Urdu"] as const).map((langOpt) => {
                  const active = preferredLanguage === langOpt;
                  return (
                    <button
                      key={langOpt}
                      type="button"
                      onClick={() => {
                        setPreferredLanguage(langOpt);
                        if (langOpt !== "Auto") setActiveLanguageLabel(langOpt);
                      }}
                      style={{
                        fontSize: "0.72rem",
                        padding: "0.25rem 0.55rem",
                        border: "1px solid var(--hairline)",
                        backgroundColor: active ? "var(--color-evergreen)" : "transparent",
                        color: active ? "#FAFAF6" : "var(--color-text-muted)",
                        cursor: "pointer",
                        fontWeight: active ? 600 : 400,
                      }}
                    >
                      {langOpt}
                    </button>
                  );
                })}
              </div>
            </div>
          </aside>

          {/* Right Conversation Stream */}
          <div className="chat-stream-pane">
            <div className="chat-stream-header">
              <div className="status-inline">
                <span className="status-dot dot-ok" />
                <span>Sahulat Concierge</span>
                {preferredArea && (
                  <span style={{ color: "var(--color-text-muted)", display: "inline-flex", alignItems: "center", gap: "4px", marginLeft: "8px" }}>
                    <MapPin size={12} />
                    {preferredArea}
                  </span>
                )}
                <span style={{ color: "var(--color-text-muted)", marginLeft: "8px", fontSize: "0.72rem" }}>
                  · {preferredLanguage === "Auto" ? `Auto (${activeLanguageLabel})` : preferredLanguage}
                </span>
              </div>

              {user ? (
                <span style={{ fontSize: "0.78rem", fontWeight: 600, color: "var(--color-evergreen)" }}>
                  {user.full_name}
                </span>
              ) : (
                <button type="button" className="btn btn-ghost" style={{ fontSize: "0.78rem", padding: 0 }} onClick={onGoLogin}>
                  Sign in to book →
                </button>
              )}
            </div>

            <div className="chat-stream-body">
              {messages.length === 0 && !isSending && (
                <div style={{ margin: "auto", textAlign: "center", maxWidth: "42ch", padding: "2rem 1rem" }}>
                  <h3 style={{ fontSize: "1.65rem", marginBottom: "0.5rem" }}>
                    {user ? `How can we help, ${user.full_name.split(" ")[0]}?` : "Begin a conversation."}
                  </h3>
                  <p style={{ fontSize: "0.9rem", color: "var(--color-text-muted)" }}>
                    Ask for a plumber or electrician in {preferredArea || "DHA"}, book a doctor
                    visit, or check Sahulat's policies.
                  </p>
                </div>
              )}

              <AnimatePresence initial={false}>
                {messages.map((msg) => (
                  <motion.div
                    key={msg.id}
                    className={`msg-entry ${msg.role}`}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.24, ease: [0.19, 1, 0.22, 1] }}
                  >
                    <div className="msg-text-block">{msg.content}</div>
                    <div className="msg-author">
                      {msg.role === "user" ? user?.full_name || "You" : "Sahulat"}
                    </div>

                    {msg.providers && msg.providers.length > 0 && (
                      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "10px", width: "100%", marginTop: "10px" }}>
                        {msg.providers.map((p) => (
                          <div
                            key={p.provider_id}
                            style={{
                              padding: "0.9rem",
                              backgroundColor: "var(--color-cream)",
                              border: "1px solid var(--hairline-strong)",
                              fontSize: "0.8rem",
                            }}
                          >
                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "6px" }}>
                              <div>
                                <div style={{ fontWeight: 600, color: "var(--color-evergreen)" }}>
                                  {p.provider_name}
                                </div>
                                <div style={{ color: "var(--color-text-muted)", fontSize: "0.74rem" }}>
                                  {p.service_name}
                                </div>
                              </div>
                              {p.verified && <ShieldCheck size={15} color="#244B3A" aria-label="Verified" />}
                            </div>

                            <div style={{ display: "flex", gap: "10px", marginTop: "8px", fontSize: "0.75rem" }}>
                              <span style={{ display: "inline-flex", alignItems: "center", gap: "3px" }}>
                                <Star size={12} color="#B9A477" fill="#B9A477" />
                                {p.rating_avg} ({p.review_count})
                              </span>
                              <span>PKR {p.min_price_pkr}–{p.max_price_pkr}</span>
                            </div>

                            <div style={{ color: "var(--color-text-muted)", fontSize: "0.72rem", marginTop: "4px" }}>
                              {p.areas_served.join(", ")}
                            </div>

                            <button
                              type="button"
                              className="btn btn-secondary"
                              style={{ width: "100%", marginTop: "10px", padding: "0.42rem", fontSize: "0.75rem" }}
                              onClick={() => sendMessage(`Check available slots for ${p.provider_id}`)}
                            >
                              <Calendar size={13} />
                              Check availability
                            </button>
                          </div>
                        ))}
                      </div>
                    )}

                    {msg.slots && msg.slots.length > 0 && (
                      <div style={{ display: "flex", flexWrap: "wrap", gap: "8px", marginTop: "10px" }}>
                        {msg.slots.map((s) => (
                          <button
                            key={`${s.date}-${s.slot}`}
                            type="button"
                            className="btn btn-secondary"
                            style={{ padding: "0.35rem 0.7rem", fontSize: "0.75rem", backgroundColor: "var(--color-pale-sage)" }}
                            onClick={() => {
                              const areaText = preferredArea || "DHA";
                              const provPart = s.providerId ? s.providerId : "this provider";
                              sendMessage(`Book ${provPart} in ${areaText} on ${s.date} at ${s.slot}`);
                            }}
                          >
                            <Clock size={12} />
                            {s.date} · {s.slot}
                          </button>
                        ))}
                      </div>
                    )}

                    {msg.pendingConfirmations &&
                      msg.pendingConfirmations.map((conf) => {
                        const state = confirmState[conf.confirmation_id] || { status: "idle" };
                        const isBooking = conf.action_type === "create_booking";
                        const sum = conf.summary;
                        return (
                          <div key={conf.confirmation_id} className="confirmation-strip">
                            <div style={{ display: "flex", alignItems: "center", gap: "6px", fontWeight: 600, fontSize: "0.86rem", color: "var(--color-evergreen)" }}>
                              {isBooking ? <Calendar size={15} /> : <Wallet size={15} />}
                              {isBooking ? "Confirm your booking" : "Confirm wallet payment"}
                            </div>

                            {isBooking ? (
                              <div className="confirmation-grid">
                                <div>
                                  <span style={{ color: "var(--color-text-muted)" }}>Service:</span>{" "}
                                  <strong>{sum.service_name}</strong>
                                </div>
                                <div>
                                  <span style={{ color: "var(--color-text-muted)" }}>Provider:</span>{" "}
                                  <strong>{sum.provider_name}</strong>
                                </div>
                                <div>
                                  <span style={{ color: "var(--color-text-muted)" }}>Date & Time:</span>{" "}
                                  <strong>{sum.date} at {sum.slot}</strong>
                                </div>
                                <div>
                                  <span style={{ color: "var(--color-text-muted)" }}>Area:</span>{" "}
                                  <strong>{sum.area}</strong>
                                </div>
                                <div>
                                  <span style={{ color: "var(--color-text-muted)" }}>Estimated Price:</span>{" "}
                                  <strong>PKR {sum.quoted_price_pkr}</strong>
                                </div>
                              </div>
                            ) : (
                              <div className="confirmation-grid">
                                <div>
                                  <span style={{ color: "var(--color-text-muted)" }}>Amount:</span>{" "}
                                  <strong>PKR {sum.amount_pkr}</strong>
                                </div>
                                <div>
                                  <span style={{ color: "var(--color-text-muted)" }}>Current Balance:</span>{" "}
                                  <strong>PKR {sum.current_balance_pkr}</strong>
                                </div>
                                <div>
                                  <span style={{ color: "var(--color-text-muted)" }}>Balance After Payment:</span>{" "}
                                  <strong>PKR {sum.balance_after_pkr}</strong>
                                </div>
                              </div>
                            )}

                            {state.status === "confirmed" ? (
                              <div className="status-inline" style={{ marginTop: "6px", color: "var(--color-evergreen)" }}>
                                <CheckCircle2 size={14} color="#244B3A" />
                                {isBooking
                                  ? "Booking confirmed and saved to your schedule."
                                  : "Payment completed successfully."}
                              </div>
                            ) : state.status === "dismissed" ? (
                              <div className="status-inline" style={{ marginTop: "6px", color: "var(--color-text-muted)" }}>
                                Cancelled before confirmation.
                              </div>
                            ) : (
                              <div>
                                {state.status === "error" && (
                                  <p style={{ fontSize: "0.78rem", color: "var(--dot-err)", marginBottom: "8px" }}>
                                    {state.detail}
                                  </p>
                                )}
                                <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                                  <button
                                    type="button"
                                    className="btn btn-primary"
                                    style={{ padding: "0.46rem 1rem", fontSize: "0.78rem" }}
                                    disabled={state.status === "loading"}
                                    onClick={() => handleConfirmAction(conf)}
                                  >
                                    {state.status === "loading"
                                      ? "Confirming..."
                                      : isBooking
                                        ? "Confirm Booking"
                                        : "Confirm Payment"}
                                  </button>
                                  <button
                                    type="button"
                                    className="btn btn-secondary"
                                    style={{ padding: "0.46rem 1rem", fontSize: "0.78rem" }}
                                    disabled={state.status === "loading"}
                                    onClick={() => handleDismissConfirmation(conf.confirmation_id)}
                                  >
                                    Cancel
                                  </button>
                                </div>
                              </div>
                            )}
                          </div>
                        );
                      })}
                  </motion.div>
                ))}
              </AnimatePresence>

              {isSending && (
                <div className="msg-entry assistant">
                  <div className="msg-text-block line-loader">
                    <span className="line-loader-bar" aria-hidden="true" />
                    <span>Thinking</span>
                  </div>
                </div>
              )}

              {errorMsg && (
                <div style={{ padding: "0.8rem 1rem", borderLeft: "2px solid var(--dot-err)", backgroundColor: "rgba(140, 59, 50, 0.08)", color: "var(--dot-err)", fontSize: "0.83rem" }}>
                  {errorMsg}
                </div>
              )}

              <div ref={messagesEndRef} />
            </div>

            <form className="chat-composer" onSubmit={handleSubmit}>
              <input
                className="chat-composer-input"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Write a message in English or Roman Urdu..."
                aria-label="Message Sahulat"
              />
              <button
                type="submit"
                className="btn btn-primary"
                style={{ borderRadius: 0, paddingInline: "1.6rem" }}
                disabled={isSending || !input.trim()}
              >
                Send
                <ArrowRight size={15} />
              </button>
            </form>
          </div>
        </div>
      </div>
    </section>
  );
}
