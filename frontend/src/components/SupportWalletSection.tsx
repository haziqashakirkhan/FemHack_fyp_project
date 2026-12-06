import { useEffect, useState } from "react";
import { ArrowRight, Lock, RefreshCw, ShieldCheck, Wallet } from "lucide-react";
import { ApiError, sahulatApi } from "../api/sahulatApi";
import type { UserProfile, WalletResponse, WalletTransaction } from "../api/types";

interface SupportWalletSectionProps {
  user: UserProfile | null;
  refreshTick: number;
  onTriggerChatPrompt: (prompt: string) => void;
  onGoLogin: () => void;
}

const POLICY_QUESTIONS = [
  { label: "No-show & refund timeline", query: "What is the refund policy for a provider no-show and how long do refunds take?" },
  { label: "Late cancellation fee", query: "What is the late cancellation fee for home services vs health?" },
  { label: "Confirmed price & overcharging", query: "Can a provider charge above the confirmed quote?" },
  { label: "Accepted payment methods", query: "Which payment methods are accepted on Sahulat?" },
  { label: "Female providers & verification", query: "Can I request a female provider and what does Verified mean?" },
  { label: "Human support hours", query: "What are Sahulat human support hours and escalation rules?" },
];

export function SupportWalletSection({
  user,
  refreshTick,
  onTriggerChatPrompt,
  onGoLogin,
}: SupportWalletSectionProps) {
  const [policyAnswer, setPolicyAnswer] = useState<string | null>(null);
  const [policyQuestion, setPolicyQuestion] = useState<string | null>(null);
  const [policyLoading, setPolicyLoading] = useState(false);
  const [policyError, setPolicyError] = useState<string | null>(null);

  const [wallet, setWallet] = useState<WalletResponse | null>(null);
  const [transactions, setTransactions] = useState<WalletTransaction[]>([]);
  const [walletLoading, setWalletLoading] = useState(false);
  const [walletError, setWalletError] = useState<string | null>(null);

  const loadWalletAndTx = async () => {
    if (!user) {
      setWallet(null);
      setTransactions([]);
      setWalletError(null);
      return;
    }
    setWalletLoading(true);
    setWalletError(null);
    try {
      const [w, tx] = await Promise.all([
        sahulatApi.getWallet(),
        sahulatApi.getTransactions(5),
      ]);
      setWallet(w);
      setTransactions(tx.transactions);
    } catch (err) {
      setWallet(null);
      setTransactions([]);
      setWalletError(err instanceof ApiError ? err.detail : "Could not load wallet right now.");
    } finally {
      setWalletLoading(false);
    }
  };

  useEffect(() => {
    loadWalletAndTx();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.email, refreshTick]);

  const askPolicyQuick = async (q: string) => {
    setPolicyLoading(true);
    setPolicyError(null);
    setPolicyQuestion(q);
    try {
      const res = await sahulatApi.sendChat({ message: q });
      setPolicyAnswer(res.reply);
    } catch (err) {
      setPolicyError(err instanceof ApiError ? err.detail : "Could not load policy guidance.");
    } finally {
      setPolicyLoading(false);
    }
  };

  return (
    <section id="support" className="support-wallet-band">
      {/* Left: Warm Ivory Policy Index */}
      <div className="policy-pane">
        <span className="editorial-label">05 / Policy Index</span>
        <h2 style={{ fontSize: "clamp(1.9rem, 3vw, 2.7rem)", lineHeight: 1.08, marginTop: "0.75rem", marginBottom: "0.75rem" }}>
          Clear rules, zero guesswork.
        </h2>
        <p style={{ fontSize: "0.92rem", color: "var(--color-text-muted)", maxWidth: "46ch", marginBottom: "1.75rem" }}>
          Select any topic to read Sahulat's official Help Centre guidance.
        </p>

        <div style={{ borderTop: "1px solid var(--hairline-strong)" }}>
          {POLICY_QUESTIONS.map((item) => (
            <button
              key={item.label}
              type="button"
              className="hairline-prompt-btn"
              style={{ paddingBlock: "0.9rem", fontSize: "0.88rem" }}
              onClick={() => askPolicyQuick(item.query)}
            >
              <span>{item.label}</span>
              <ArrowRight size={14} color="#244B3A" />
            </button>
          ))}
        </div>

        {policyLoading && (
          <div className="line-loader" style={{ marginTop: "1.25rem" }}>
            <span className="line-loader-bar" />
            <span>Reading Help Centre</span>
          </div>
        )}

        {policyError && (
          <div style={{ marginTop: "1rem", padding: "0.9rem", borderLeft: "2px solid var(--dot-err)", color: "var(--dot-err)", fontSize: "0.85rem" }}>
            {policyError}
          </div>
        )}

        {!policyLoading && policyAnswer && (
          <div style={{ marginTop: "1.5rem", padding: "1.15rem 1.25rem", backgroundColor: "var(--color-pale-sage)", borderLeft: "3px solid var(--color-forest)" }}>
            <div style={{ fontSize: "0.75rem", fontWeight: 600, color: "var(--color-forest)", marginBottom: "6px" }}>
              {policyQuestion}
            </div>
            <p style={{ fontSize: "0.88rem", whiteSpace: "pre-wrap", lineHeight: 1.62 }}>
              {policyAnswer}
            </p>
            <button
              type="button"
              className="btn btn-ghost"
              style={{ marginTop: "8px", padding: 0, fontSize: "0.78rem" }}
              onClick={() => onTriggerChatPrompt(policyQuestion || "Check cancellation policy.")}
            >
              Continue in Concierge →
            </button>
          </div>
        )}
      </div>

      {/* Right: Deep Evergreen Wallet Monolith */}
      <div className="wallet-pane">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "1rem" }}>
          <div>
            <span className="editorial-label editorial-label-light">06 / Protected Wallet</span>
            <h2 style={{ fontSize: "clamp(1.9rem, 3vw, 2.7rem)", lineHeight: 1.08, marginTop: "0.75rem" }}>
              Sahulat Wallet
            </h2>
          </div>
          {user && (
            <button
              type="button"
              className="btn btn-ghost"
              style={{ color: "var(--color-fresh-green)", fontSize: "0.78rem" }}
              onClick={loadWalletAndTx}
              disabled={walletLoading}
            >
              <RefreshCw size={13} />
              Refresh
            </button>
          )}
        </div>

        {!user ? (
          <div style={{ marginTop: "2rem", padding: "1.75rem", border: "1px solid var(--hairline-light)", backgroundColor: "rgba(244, 243, 236, 0.05)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "8px", fontWeight: 600, color: "var(--color-brass)", marginBottom: "8px" }}>
              <Lock size={16} />
              Member Wallet Access
            </div>
            <p style={{ fontSize: "0.9rem", color: "var(--color-pale-sage)", marginBottom: "1.25rem" }}>
              Sign in to view your wallet balance, session spending limits, and transaction ledger.
            </p>
            <button
              type="button"
              className="btn"
              style={{ backgroundColor: "var(--color-ivory)", color: "var(--color-evergreen)" }}
              onClick={onGoLogin}
            >
              Sign In
            </button>
          </div>
        ) : walletLoading ? (
          <div className="line-loader" style={{ marginTop: "2rem", color: "var(--color-fresh-green)" }}>
            <span className="line-loader-bar" />
            <span>Loading wallet</span>
          </div>
        ) : walletError ? (
          <div style={{ marginTop: "1.5rem", padding: "1rem", borderLeft: "2px solid var(--color-brass)", color: "var(--color-pale-sage)", fontSize: "0.86rem" }}>
            {walletError}
          </div>
        ) : wallet ? (
          <div style={{ marginTop: "2rem" }}>
            <div style={{ borderTop: "1px solid var(--hairline-light)", borderBottom: "1px solid var(--hairline-light)", paddingBlock: "1.5rem", marginBottom: "1.5rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.76rem", color: "var(--color-fresh-green)", textTransform: "uppercase", letterSpacing: "0.1em" }}>
                <span>Available Balance</span>
                <span style={{ display: "inline-flex", alignItems: "center", gap: "5px", color: "var(--color-brass)" }}>
                  <ShieldCheck size={13} />
                  Session Guardrail Active
                </span>
              </div>
              <div className="font-display" style={{ fontSize: "clamp(2.4rem, 4vw, 3.2rem)", color: "var(--color-cream)", marginTop: "6px" }}>
                PKR {wallet.balance_pkr.toLocaleString()}
              </div>
              <div style={{ fontSize: "0.82rem", color: "var(--color-pale-sage)", marginTop: "8px" }}>
                Session limit: <strong>PKR {wallet.session_limit_pkr.toLocaleString()}</strong> ·
                Remaining: <strong>PKR {wallet.remaining_session_limit_pkr.toLocaleString()}</strong>
              </div>
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.85rem" }}>
              <span style={{ fontSize: "0.74rem", fontWeight: 600, letterSpacing: "0.12em", textTransform: "uppercase", color: "var(--color-fresh-green)", display: "inline-flex", alignItems: "center", gap: "6px" }}>
                <Wallet size={13} />
                Recent Transactions
              </span>
              <button
                type="button"
                className="btn"
                style={{ padding: "0.42rem 0.85rem", fontSize: "0.76rem", backgroundColor: "rgba(244, 243, 236, 0.1)", color: "var(--color-ivory)", borderColor: "var(--hairline-light)" }}
                onClick={() => onTriggerChatPrompt("Pay PKR 1500 from my wallet")}
              >
                Make a wallet payment
              </button>
            </div>

            {transactions.length === 0 ? (
              <p style={{ fontSize: "0.88rem", color: "var(--color-fresh-green)" }}>
                You don't have any transactions yet.
              </p>
            ) : (
              <div style={{ borderTop: "1px solid var(--hairline-light)" }}>
                {transactions.map((tx) => (
                  <div
                    key={tx.transaction_id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      paddingBlock: "0.8rem",
                      borderBottom: "1px solid var(--hairline-light)",
                      fontSize: "0.84rem",
                    }}
                  >
                    <div>
                      <div style={{ color: "var(--color-cream)" }}>{tx.description || "Wallet Payment"}</div>
                      <div style={{ fontSize: "0.72rem", color: "var(--color-fresh-green)" }}>Completed</div>
                    </div>
                    <div style={{ textAlign: "right" }}>
                      <div style={{ fontWeight: 600, color: "var(--color-brass)" }}>
                        − PKR {tx.amount_pkr}
                      </div>
                      <div style={{ fontSize: "0.72rem", color: "var(--color-fresh-green)" }}>
                        Balance: PKR {tx.balance_after_pkr}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : null}
      </div>
    </section>
  );
}
