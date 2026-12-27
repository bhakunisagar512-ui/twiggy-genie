import type { Cart, FavoritesData, NotificationsData, Order, Preferences, Recommendation, User, VoiceConfig } from "@/types";

const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "";
let token: string | null = localStorage.getItem("twiggy_token");
export const getToken = () => token;
export function setToken(t: string | null) {
  token = t;
  t ? localStorage.setItem("twiggy_token", t) : localStorage.removeItem("twiggy_token");
}

export class ApiError extends Error { constructor(public code: string, message: string, public status: number) { super(message); } }

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const r = await fetch(BASE + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(init.headers || {}) },
  });
  if (r.status === 204) return undefined as T;
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(body?.error?.code ?? "ERROR", body?.error?.message ?? body?.detail?.[0]?.msg ?? "Request failed", r.status);
  return body as T;
}

export const api = {
  register: (b: object) => req<{ token: string; user: User }>("/api/auth/register", { method: "POST", body: JSON.stringify(b) }),
  login: (b: object) => req<{ token: string; user: User }>("/api/auth/login", { method: "POST", body: JSON.stringify(b) }),
  me: () => req<User>("/api/me"),
  updateMe: (b: object) => req<User>("/api/me", { method: "PATCH", body: JSON.stringify(b) }),
  addAddress: (b: object) => req("/api/addresses", { method: "POST", body: JSON.stringify(b) }),
  cart: () => req<Cart>("/api/cart"),
  setQty: (dish_id: string, quantity: number) => req<Cart>("/api/cart/items", { method: "POST", body: JSON.stringify({ dish_id, quantity, set_quantity: true }) }),
  orders: () => req<Order[]>("/api/orders"),
  order: (id: string) => req<Order>(`/api/orders/${id}`),
  cancelOrder: (id: string) => req<Order>(`/api/orders/${id}/cancel`, { method: "POST" }),
  conversations: () => req<{ id: string; title: string }[]>("/api/conversations"),
  conversation: (id: string) => req<{ id: string; messages: { role: "user" | "assistant"; text: string; trace: any[] | null }[] }>(`/api/conversations/${id}`),
  notifications: () => req<NotificationsData>("/api/notifications"),
  markRead: (b: { ids?: number[]; order_id?: string } = {}) => req<{ unread_count: number }>("/api/notifications/read", { method: "POST", body: JSON.stringify(b) }),
  favorites: () => req<FavoritesData>("/api/favorites"),
  setFavorite: (kind: "restaurant" | "dish", id: string, on: boolean) =>
    req<{ favorite: boolean }>(`/api/favorites/${kind === "dish" ? "dishes" : "restaurants"}/${id}`, { method: on ? "PUT" : "DELETE" }),
  recommendations: () => req<Recommendation>("/api/recommendations"),
  preferences: () => req<Preferences>("/api/preferences"),
  setPreferences: (b: { likes?: string[]; dislikes?: string[] }) => req<Preferences>("/api/preferences", { method: "PUT", body: JSON.stringify(b) }),
  resetPreferences: () => req<Preferences>("/api/preferences", { method: "DELETE" }),
  voiceConfig: () => req<VoiceConfig>("/api/voice/config"),
  /** One recorded utterance -> transcript. Audio goes to OUR backend; the Deepgram key never reaches the browser. */
  transcribe: async (blob: Blob): Promise<{ transcript: string }> => {
    const r = await fetch(BASE + "/api/voice/transcribe", { method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": blob.type || "audio/webm" }, body: blob });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new ApiError(body?.error?.code ?? "VOICE", body?.error?.message ?? "Voice request failed", r.status);
    return body;
  },
  speak: async (text: string, language: string): Promise<Blob> => {
    const r = await fetch(BASE + "/api/voice/speak", { method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: JSON.stringify({ text, language }) });
    if (!r.ok) { const b = await r.json().catch(() => ({})); throw new ApiError(b?.error?.code ?? "VOICE", b?.error?.message ?? "Speech failed", r.status); }
    return r.blob();
  },
  deleteConversation: (id: string) => req<void>(`/api/conversations/${id}`, { method: "DELETE" }),
};

/** POST + Server-Sent Events over fetch (EventSource cannot send auth headers / POST bodies). */
export async function streamChat(message: string, conversationId: string | null, onEvent: (ev: string, data: any) => void, signal?: AbortSignal) {
  const r = await fetch(BASE + "/api/chat/stream", {
    method: "POST", signal,
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({ message, conversation_id: conversationId }),
  });
  if (!r.ok || !r.body) throw new ApiError("STREAM", `Chat failed (${r.status})`, r.status);
  const reader = r.body.getReader(); const dec = new TextDecoder(); let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
      const ev = /^event: (.*)$/m.exec(chunk)?.[1]; const data = /^data: (.*)$/m.exec(chunk)?.[1];
      if (ev && data) onEvent(ev, JSON.parse(data));
    }
  }
}

/** Live order updates (SSE over fetch so the normal Bearer header is used; the token is never put in a URL).
 *  Resolves when the server ends the stream; throws if it can't connect. `lastId` resumes after a disconnect. */
export async function streamOrders(onEvent: (ev: string, data: any, id: number | null) => void, lastId: number | null, signal: AbortSignal) {
  const r = await fetch(BASE + "/api/orders/events", {
    signal, headers: { Authorization: `Bearer ${token}`, Accept: "text/event-stream", ...(lastId != null ? { "Last-Event-ID": String(lastId) } : {}) },
  });
  if (!r.ok || !r.body) throw new ApiError("STREAM", `Live updates unavailable (${r.status})`, r.status);
  if (!(r.headers.get("content-type") ?? "").includes("text/event-stream")) throw new ApiError("STREAM", "Live updates unavailable", 0);
  const reader = r.body.getReader(); const dec = new TextDecoder(); let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
      const ev = /^event: (.*)$/m.exec(chunk)?.[1]; const data = /^data: (.*)$/m.exec(chunk)?.[1]; const id = /^id: (\d+)$/m.exec(chunk)?.[1];
      if (ev && data) onEvent(ev, JSON.parse(data), id ? Number(id) : null);
    }
  }
}
