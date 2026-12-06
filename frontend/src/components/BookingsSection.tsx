import { useEffect, useState } from "react";
import { Eye, Lock, RefreshCw, XCircle } from "lucide-react";
import { ApiError, sahulatApi } from "../api/sahulatApi";
import type { BookingRecord, UserProfile } from "../api/types";
import { BookingDetailModal } from "./BookingDetailModal";

interface BookingsSectionProps {
  user: UserProfile | null;
  refreshTick: number;
  onMutationSuccess: () => void;
  onGoLogin: () => void;
  onGoRegister: () => void;
}

function getDotClass(status: string): string {
  if (status === "Confirmed" || status === "Completed") return "dot-ok";
  if (status === "Pending" || status === "In Progress") return "dot-warn";
  if (status === "Cancelled" || status === "No-show") return "dot-err";
  return "dot-muted";
}

export function BookingsSection({
  user,
  refreshTick,
  onMutationSuccess,
  onGoLogin,
  onGoRegister,
}: BookingsSectionProps) {
  const [bookings, setBookings] = useState<BookingRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedBooking, setSelectedBooking] = useState<BookingRecord | null>(null);
  const [cancellingId, setCancellingId] = useState<string | null>(null);
  const [cancelError, setCancelError] = useState<string | null>(null);

  const loadBookings = async () => {
    if (!user) {
      setBookings([]);
      setError(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await sahulatApi.getBookings({
        include_historical: true,
        limit: 20,
      });
      setBookings(res.bookings);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load your bookings right now.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadBookings();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.email, refreshTick]);

  const handleViewDetails = async (bookingId: string) => {
    setCancelError(null);
    try {
      const detail = await sahulatApi.getBooking(bookingId);
      setSelectedBooking(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not open booking details.");
    }
  };

  const handleCancelBooking = async (bookingId: string) => {
    setCancellingId(bookingId);
    setCancelError(null);
    try {
      await sahulatApi.cancelBooking(bookingId, {
        reason: "Cancelled by customer",
      });
      onMutationSuccess();
      await loadBookings();
      if (selectedBooking?.booking_id === bookingId) {
        const updated = await sahulatApi.getBooking(bookingId);
        setSelectedBooking(updated);
      }
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Cancellation could not be completed.";
      setCancelError(msg);
      setError(msg);
    } finally {
      setCancellingId(null);
    }
  };

  return (
    <section id="bookings" className="schedule-band">
      <div className="container">
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "flex-end", gap: "1rem", marginBottom: "1.75rem" }}>
          <div>
            <span className="editorial-label">04 / Personal Schedule</span>
            <h2 style={{ fontSize: "clamp(2rem, 3.2vw, 2.9rem)", lineHeight: 1.08, marginTop: "0.75rem" }}>
              {user ? `${user.full_name.split(" ")[0]}’s Bookings` : "Your Bookings"}
            </h2>
          </div>

          {user && (
            <button type="button" className="btn btn-secondary" style={{ backgroundColor: "var(--color-cream)" }} onClick={loadBookings} disabled={loading}>
              <RefreshCw size={14} />
              Refresh
            </button>
          )}
        </div>

        {!user ? (
          <div className="schedule-ledger-wrap" style={{ padding: "2.25rem", display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "1.5rem" }}>
            <div style={{ display: "flex", alignItems: "flex-start", gap: "14px" }}>
              <Lock size={20} color="#173729" style={{ marginTop: "3px" }} />
              <div>
                <h3 style={{ fontSize: "1.35rem", marginBottom: "4px" }}>Sign in to view your bookings</h3>
                <p style={{ fontSize: "0.9rem", color: "var(--color-text-muted)" }}>
                  Your bookings, appointments, and cancellation controls are private to your account.
                </p>
              </div>
            </div>
            <div style={{ display: "flex", gap: "10px" }}>
              <button type="button" className="btn btn-primary" onClick={onGoLogin}>
                Sign In
              </button>
              <button type="button" className="btn btn-secondary" onClick={onGoRegister}>
                Create Account
              </button>
            </div>
          </div>
        ) : (
          <>
            {error && (
              <div style={{ marginBottom: "1rem", padding: "0.85rem 1rem", backgroundColor: "var(--color-cream)", borderLeft: "3px solid var(--dot-err)", color: "var(--dot-err)", fontSize: "0.84rem" }}>
                {error}
              </div>
            )}

            <div className="schedule-ledger-wrap" style={{ overflowX: "auto" }}>
              {loading ? (
                <div style={{ padding: "2.5rem", textAlign: "center" }}>
                  <div className="line-loader" style={{ justifyContent: "center" }}>
                    <span className="line-loader-bar" />
                    <span>Loading schedule</span>
                  </div>
                </div>
              ) : bookings.length === 0 ? (
                <div style={{ padding: "2.75rem", textAlign: "center", color: "var(--color-text-muted)", fontSize: "0.95rem" }}>
                  No bookings yet. Start by finding a service.
                </div>
              ) : (
                <table className="bookings-table">
                  <thead>
                    <tr>
                      <th>Service</th>
                      <th>Provider</th>
                      <th>Date & Time</th>
                      <th>Price</th>
                      <th>Status</th>
                      <th style={{ textAlign: "right" }}>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {bookings.map((b) => {
                      const canCancel =
                        !b.is_historical &&
                        b.status !== "Cancelled" &&
                        b.status !== "Completed" &&
                        b.status !== "No-show";
                      return (
                        <tr key={b.booking_id}>
                          <td>
                            <div style={{ fontWeight: 600, color: "var(--color-evergreen)" }}>
                              {b.service_name}
                            </div>
                            <div style={{ fontSize: "0.74rem", color: "var(--color-text-muted)" }}>
                              {b.area}
                            </div>
                          </td>
                          <td>{b.provider_name}</td>
                          <td>
                            {b.scheduled_for}
                            {b.scheduled_slot ? ` at ${b.scheduled_slot}` : ""}
                          </td>
                          <td>PKR {b.quoted_price_pkr}</td>
                          <td>
                            <span className="status-inline">
                              <span className={`status-dot ${getDotClass(b.status)}`} />
                              {b.status}
                            </span>
                          </td>
                          <td style={{ textAlign: "right" }}>
                            <div style={{ display: "inline-flex", gap: "6px" }}>
                              <button
                                type="button"
                                className="btn btn-secondary"
                                style={{ padding: "0.35rem 0.7rem", fontSize: "0.75rem" }}
                                onClick={() => handleViewDetails(b.booking_id)}
                              >
                                <Eye size={13} />
                                View
                              </button>
                              {canCancel && (
                                <button
                                  type="button"
                                  className="btn btn-danger-outline"
                                  style={{ padding: "0.35rem 0.7rem", fontSize: "0.75rem" }}
                                  disabled={cancellingId === b.booking_id}
                                  onClick={() => handleCancelBooking(b.booking_id)}
                                >
                                  <XCircle size={13} />
                                  {cancellingId === b.booking_id ? "..." : "Cancel"}
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>

      <BookingDetailModal
        booking={selectedBooking}
        onClose={() => {
          setSelectedBooking(null);
          setCancelError(null);
        }}
        onCancelBooking={handleCancelBooking}
        cancelling={cancellingId !== null}
        cancelError={cancelError}
      />
    </section>
  );
}
