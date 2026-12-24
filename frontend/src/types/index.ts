export type Diet = "veg" | "nonveg" | "jain" | "eggetarian";
export interface User { id: string; email: string; name: string; diet: Diet; allergens: string[]; city: string; default_budget: number | null; address: { line1: string; city: string } | null }
export interface CartItem { dish_id: string; name: string; unit_price: number; quantity: number; line_total: number }
export interface Cart { restaurant_id: string | null; restaurant_name: string | null; items: CartItem[]; subtotal: number; delivery_fee: number; total: number; budget: number | null; eta_min: number | null }
export interface Preview extends Cart { confirmation_id: string; expires_in_s: number; requires_high_value_ack: boolean; deliver_to: string }
export interface Order { order_id: string; status: string; restaurant_name: string | null; items: { name: string; quantity: number; unit_price: number }[]; total: number; subtotal: number; delivery_fee: number; eta_min: number; eta_remaining_min: number | null; placed_at: string; history: { status: string; at: string }[] }
export interface Restaurant { id: string; name: string; cuisine: string; rating: number; eta_min: number; distance_km: number; top: { id: string; name: string; price: number; spice: number }[] }
export interface ToolEvent { id: string; tool: string; label: string; args?: Record<string, unknown>; ok?: boolean; summary?: string; ms?: number; data?: any; error?: string | null; done: boolean }
export interface ChatMessage { id: string; role: "user" | "assistant"; text: string; trace: ToolEvent[]; streaming?: boolean }
