/* TypeScript types strictly aligned with FastAPI backend schemas */

export interface UserProfile {
  full_name: string;
  email: string;
  area: string;
  preferred_language: string;
}

export interface AuthResponse {
  token: string;
  user: UserProfile;
}

export interface UserConversationSummary {
  conversation_id: string;
  title: string;
  preferred_area: string | null;
  updated_at: string | null;
}

export interface HealthResponse {
  status: string;
  app_name: string;
  version: string;
  environment: string;
  database_connected: boolean;
  llm_mode: string;
  table_counts: Record<string, number>;
}

export interface PendingConfirmationSummary {
  customer_id: string;
  provider_id?: string;
  provider_name?: string;
  service_id?: string;
  service_name?: string;
  date?: string;
  slot?: string;
  area?: string;
  quoted_price_pkr?: number;
  wallet_id?: string;
  booking_id?: string | null;
  amount_pkr?: number;
  current_balance_pkr?: number;
  balance_after_pkr?: number;
  description?: string;
}

export interface PendingConfirmationItem {
  success: boolean;
  confirmation_id: string;
  action_type: "create_booking" | "charge_wallet";
  summary: PendingConfirmationSummary;
  already_pending: boolean;
}

export interface ToolCallTrace {
  tool: string;
  args?: Record<string, unknown>;
  count?: number;
  success?: boolean;
}

export interface ChatResponse {
  conversation_id: string;
  trace_id: string;
  customer_id: string | null;
  reply: string;
  llm_mode: string;
  preferred_area: string | null;
  preferred_language?: string;
  preferences: Record<string, unknown>;
  completed_intents: string[];
  tool_calls: ToolCallTrace[];
  pending_confirmations: PendingConfirmationItem[];
  errors: string[];
}

export interface ProviderRecord {
  provider_id: string;
  provider_name: string;
  service_id: string;
  service_name: string | null;
  category: string;
  areas_served: string[];
  rating_avg: number;
  years_experience: number;
  verified: boolean;
  min_price_pkr: number | null;
  max_price_pkr: number | null;
  review_count: number;
  historical_review_avg: number | null;
}

export interface BookingPaymentInfo {
  payment_id: string;
  method: string;
  amount_pkr: number;
  is_flagged_fraud: boolean;
}

export interface BookingReviewInfo {
  review_id: string;
  rating: number;
  comment: string;
}

export interface BookingRecord {
  booking_id: string;
  customer_id: string;
  customer_name: string | null;
  provider_id: string;
  provider_name: string | null;
  service_id: string;
  service_name: string | null;
  category: string | null;
  area: string;
  booked_at: string;
  scheduled_for: string;
  scheduled_slot: string | null;
  status: string;
  quoted_price_pkr: number;
  channel: string;
  is_historical: boolean;
  cancellation_reason: string | null;
  payment: BookingPaymentInfo | null;
  review: BookingReviewInfo | null;
}

export interface WalletResponse {
  wallet_id: string;
  customer_id: string;
  balance_pkr: number;
  session_limit_pkr: number;
  session_spent_pkr: number;
  remaining_session_limit_pkr: number;
}

export interface WalletTransaction {
  transaction_id: string;
  wallet_id: string;
  customer_id: string;
  booking_id: string | null;
  conversation_id: string | null;
  tx_type: string;
  amount_pkr: number;
  balance_after_pkr: number;
  status: string;
  description: string;
  created_at: string | null;
}

export interface PersistedMessage {
  id: number;
  role: "user" | "assistant" | "system";
  content: string;
  created_at: string | null;
}

export interface ConversationDetail {
  conversation_id: string;
  customer_id: string | null;
  preferred_area: string | null;
  preferences: Record<string, unknown>;
  active_intent: string | null;
  messages: PersistedMessage[];
}

export interface ConfirmActionResponse {
  success: boolean;
  confirmation_id: string;
  action_type: "create_booking" | "charge_wallet";
  status: string;
  result: {
    success: boolean;
    booking?: BookingRecord;
    transaction?: WalletTransaction;
  };
}
