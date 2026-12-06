/**
 * Isolated API Service Layer for Sahulat AI Concierge.
 * Handles Bearer token authentication and all customer-facing requests.
 */

import type {
  AuthResponse,
  BookingRecord,
  ChatResponse,
  ConfirmActionResponse,
  ConversationDetail,
  HealthResponse,
  ProviderRecord,
  UserConversationSummary,
  UserProfile,
  WalletResponse,
  WalletTransaction,
} from "./types";

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
const TOKEN_KEY = "sahulat_auth_token";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getStoredToken();
  const authHeaders: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};

  const res = await fetch(`${BASE_URL}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...authHeaders,
      ...(init?.headers || {}),
    },
    ...init,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
        detail = body.detail[0].msg;
      }
    } catch {
      // keep default message
    }
    throw new ApiError(res.status, detail);
  }

  return res.json() as Promise<T>;
}

export const sahulatApi = {
  getHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>("/health");
  },

  register(payload: {
    full_name: string;
    email: string;
    password: string;
    phone?: string;
    area?: string;
    preferred_language?: string;
  }): Promise<AuthResponse> {
    return requestJson<AuthResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  login(payload: { email: string; password: string }): Promise<AuthResponse> {
    return requestJson<AuthResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  logout(): Promise<{ success: boolean; message: string }> {
    return requestJson("/api/auth/logout", { method: "POST" });
  },

  getMe(): Promise<UserProfile> {
    return requestJson<UserProfile>("/api/auth/me");
  },

  getMyConversations(): Promise<{ count: number; conversations: UserConversationSummary[] }> {
    return requestJson("/api/auth/conversations");
  },

  sendChat(payload: {
    message: string;
    conversation_id?: string | null;
    preferred_language?: string | null;
  }): Promise<ChatResponse> {
    return requestJson<ChatResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getConversation(conversationId: string): Promise<ConversationDetail> {
    return requestJson<ConversationDetail>(
      `/api/conversations/${encodeURIComponent(conversationId)}`
    );
  },

  getProviders(params: {
    query?: string;
    category?: string;
    service_name?: string;
    area?: string;
    verified_only?: boolean;
    limit?: number;
  } = {}): Promise<{ count: number; providers: ProviderRecord[] }> {
    const qs = new URLSearchParams();
    if (params.query) qs.set("query", params.query);
    if (params.category) qs.set("category", params.category);
    if (params.service_name) qs.set("service_name", params.service_name);
    if (params.area) qs.set("area", params.area);
    if (params.verified_only) qs.set("verified_only", "true");
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<{ count: number; providers: ProviderRecord[] }>(`/api/providers${suffix}`);
  },

  getBookings(params: {
    include_historical?: boolean;
    limit?: number;
  } = {}): Promise<{ count: number; bookings: BookingRecord[] }> {
    const qs = new URLSearchParams();
    if (params.include_historical !== undefined) {
      qs.set("include_historical", String(params.include_historical));
    }
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<{ count: number; bookings: BookingRecord[] }>(`/api/bookings${suffix}`);
  },

  getBooking(bookingId: string): Promise<BookingRecord> {
    return requestJson<BookingRecord>(`/api/bookings/${encodeURIComponent(bookingId)}`);
  },

  cancelBooking(
    bookingId: string,
    payload: { reason?: string } = {}
  ): Promise<{ success: boolean; booking_id: string; status: string }> {
    return requestJson(`/api/bookings/${encodeURIComponent(bookingId)}/cancel`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  confirmPendingAction(confirmationId: string): Promise<ConfirmActionResponse> {
    return requestJson<ConfirmActionResponse>(
      `/api/confirmations/${encodeURIComponent(confirmationId)}/confirm`,
      {
        method: "POST",
        body: JSON.stringify({}),
      }
    );
  },

  getWallet(conversationId?: string | null): Promise<WalletResponse> {
    const qs = new URLSearchParams();
    if (conversationId) qs.set("conversation_id", conversationId);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<WalletResponse>(`/api/wallet${suffix}`);
  },

  getTransactions(limit = 10): Promise<{ count: number; transactions: WalletTransaction[] }> {
    return requestJson(`/api/transactions?limit=${limit}`);
  },
};
