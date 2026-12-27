export type Diet = "veg" | "nonveg" | "jain" | "eggetarian";
export type Language = "en" | "hi" | "auto";
export interface User { id: string; email: string; name: string; diet: Diet; allergens: string[]; city: string; default_budget: number | null; language: Language; address: { line1: string; city: string } | null }
export interface CartItem { dish_id: string; name: string; unit_price: number; quantity: number; line_total: number }
export interface Cart { restaurant_id: string | null; restaurant_name: string | null; items: CartItem[]; subtotal: number; delivery_fee: number; total: number; budget: number | null; eta_min: number | null }
export interface Preview extends Cart { confirmation_id: string; expires_in_s: number; requires_high_value_ack: boolean; deliver_to: string }
export interface Order { order_id: string; status: string; restaurant_name: string | null; items: { name: string; quantity: number; unit_price: number }[]; total: number; subtotal: number; delivery_fee: number; eta_min: number; eta_remaining_min: number | null; placed_at: string; history: { status: string; at: string }[]; cancellation_deadline?: string | null; cancellable?: boolean; cancel_seconds_remaining?: number; accepted_at?: string | null; server_time?: string }
export interface Restaurant { id: string; name: string; cuisine: string; rating: number; eta_min: number; distance_km: number; top: { id: string; name: string; price: number; spice: number }[] }
export interface ToolEvent { id: string; tool: string; label: string; args?: Record<string, unknown>; ok?: boolean; summary?: string; ms?: number; data?: any; error?: string | null; done: boolean }
export interface ChatMessage { id: string; role: "user" | "assistant"; text: string; trace: ToolEvent[]; streaming?: boolean }

export interface Notification { id: number; order_id: string; status: string; message: string; created_at: string; read: boolean }
export interface NotificationsData { unread_count: number; latest: Notification | null; items: Notification[] }
export interface FavRestaurant { id: string; name: string; cuisine: string; city: string; rating: number; is_open: boolean }
export interface FavDish { id: string; name: string; price: number; restaurant_id: string; restaurant_name: string; is_open: boolean; safe_for_you: boolean; unsafe_reason: string | null; available: boolean }
export interface FavoritesData { restaurants: FavRestaurant[]; dishes: FavDish[] }
export interface Usual { restaurant_id: string; restaurant_name: string; items: { dish_id: string; name: string; quantity: number; unit_price: number }[]; subtotal: number; delivery_fee: number; total: number; times_ordered: number; basis: "frequent" | "last_order"; skipped: { name: string; reason: string }[] }
export interface Recommendation { has_history: boolean; prompt: string; usual: Usual | null; unavailable_reason: string | null }
export interface VoiceConfig { stt: boolean; tts: { en: boolean; hi: boolean }; tts_hindi_fallback: string }
