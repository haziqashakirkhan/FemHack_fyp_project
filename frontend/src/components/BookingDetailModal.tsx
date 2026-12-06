import { AnimatePresence, motion } from "framer-motion";
import { X } from "lucide-react";
import type { BookingRecord } from "../api/types";

interface BookingDetailModalProps {
  booking: BookingRecord | null;
  onClose: () => void;
  onCancelBooking: (bookingId: string) => Promise<void>;
  cancelling: boolean;
  cancelError: string | null;
}

export function BookingDetailModal({
  booking,
  onClose,
  onCancelBooking,
  cancelling,
  cancelError,
}: BookingDetailModalProps) {
  const canCancel =
    booking &&
    !booking.is_historical &&
    booking.status !== "Cancelled" &&
    booking.status !== "Completed" &&
    booking.status !== "No-show";

  return (
    <AnimatePresence>
      {booking && (
        <motion.div
          className="modal-backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
        >
          <motion.div
            className="modal-panel"
            initial={{ opacity: 0, scale: 0.96, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 10 }}
            transition={{ duration: 0.2 }}
            onClick={(e) => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-labelledby="modal-booking-title"
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: "1rem" }}>
              <div>
                <span className="eyebrow">Booking Details</span>
                <h3 id="modal-booking-title" style={{ fontSize: "1.45rem", marginTop: "6px" }}>
                  {booking.service_name || "Service Appointment"}
                </h3>
              </div>
              <button
                type="button"
                className="btn btn-ghost"
                style={{ padding: "0.4rem" }}
                onClick={onClose}
                aria-label="Close modal"
              >
                <X size={18} />
              </button>
            </div>

            <div className="confirmation-grid" style={{ fontSize: "0.86rem", marginBottom: "1.25rem" }}>
              <div>
                <span style={{ color: "var(--color-text-muted)" }}>Provider:</span>{" "}
                <strong>{booking.provider_name}</strong>
              </div>
              <div>
                <span style={{ color: "var(--color-text-muted)" }}>Status:</span>{" "}
                <strong>{booking.status}</strong>
              </div>
              <div>
                <span style={{ color: "var(--color-text-muted)" }}>Neighbourhood:</span>{" "}
                <strong>{booking.area}</strong>
              </div>
              <div>
                <span style={{ color: "var(--color-text-muted)" }}>Appointment:</span>{" "}
                <strong>
                  {booking.scheduled_for}
                  {booking.scheduled_slot ? ` at ${booking.scheduled_slot}` : ""}
                </strong>
              </div>
              <div>
                <span style={{ color: "var(--color-text-muted)" }}>Quoted Price:</span>{" "}
                <strong>PKR {booking.quoted_price_pkr}</strong>
              </div>
              <div>
                <span style={{ color: "var(--color-text-muted)" }}>Booked via:</span>{" "}
                <span>{booking.channel}</span>
              </div>
            </div>

            {booking.payment && (
              <div
                style={{
                  padding: "0.75rem 1rem",
                  backgroundColor: "var(--color-light-sage)",
                  borderRadius: "var(--radius-md)",
                  fontSize: "0.82rem",
                  marginBottom: "0.9rem",
                }}
              >
                <strong>Payment:</strong> {booking.payment.method} · PKR {booking.payment.amount_pkr}
              </div>
            )}

            {booking.review && (
              <div
                style={{
                  padding: "0.75rem 1rem",
                  backgroundColor: "var(--color-ivory)",
                  border: "1px solid var(--color-border)",
                  borderRadius: "var(--radius-md)",
                  fontSize: "0.82rem",
                  marginBottom: "0.9rem",
                }}
              >
                <strong>Your Review ({booking.review.rating}/5):</strong> “{booking.review.comment}”
              </div>
            )}

            {booking.cancellation_reason && (
              <p style={{ fontSize: "0.82rem", color: "var(--color-status-err-text)", marginBottom: "0.9rem" }}>
                Cancellation note: {booking.cancellation_reason}
              </p>
            )}

            {cancelError && (
              <p style={{ fontSize: "0.82rem", color: "var(--color-status-err-text)", marginBottom: "0.9rem" }}>
                {cancelError}
              </p>
            )}

            <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px", marginTop: "1rem" }}>
              {canCancel && (
                <button
                  type="button"
                  className="btn btn-danger-outline"
                  disabled={cancelling}
                  onClick={() => onCancelBooking(booking.booking_id)}
                >
                  {cancelling ? "Cancelling..." : "Cancel Booking"}
                </button>
              )}
              <button type="button" className="btn btn-secondary" onClick={onClose}>
                Close
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
