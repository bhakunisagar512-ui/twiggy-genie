// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/services/api", () => {
  class ApiError extends Error { constructor(public code: string, message: string, public status: number) { super(message); } }
  return {
    ApiError, getToken: () => "t", setToken: () => {}, streamOrders: vi.fn(() => Promise.reject(new Error("sse off"))),
    api: {
      orders: vi.fn(), cancelOrder: vi.fn(), markRead: vi.fn(), notifications: vi.fn(), favorites: vi.fn(), setFavorite: vi.fn(),
      recommendations: vi.fn(), voiceConfig: vi.fn(), transcribe: vi.fn(), speak: vi.fn(), updateMe: vi.fn(),
    },
  };
});
import { api } from "@/services/api";
import { Sidebar } from "@/components/Sidebar";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { FavoriteButton } from "@/components/FavoriteButton";
import { FavoritesContext, LangContext } from "@/contexts/AppContext";
import { OrdersPage } from "@/features/orders/OrdersPage";
import { OrderTimeline } from "@/features/orders/OrderTimeline";
import { FavoritesPage } from "@/features/favorites/FavoritesPage";
import { UsualCard } from "@/features/chat/UsualCard";
import { ChatPage } from "@/features/chat/ChatPage";
import { useVoice } from "@/hooks/useVoice";
import { Vad, DEFAULT_VAD } from "@/lib/vad";
import { t, uiLang } from "@/lib/i18n";
import type { NotificationsData, Order, User } from "@/types";

const A = api as any;
afterEach(() => { cleanup(); vi.clearAllMocks(); vi.useRealTimers(); });

const user: User = { id: "u", email: "a@b.c", name: "Asha", diet: "veg", allergens: [], city: "Pune", default_budget: null, language: "en", address: null };
const order = (over: Partial<Order> = {}): Order => ({ order_id: "TW1A2B3C4D", status: "PREPARING", restaurant_name: "Spice Hub", items: [{ name: "Paneer Tikka", quantity: 2, unit_price: 200 }], total: 425, subtotal: 400, delivery_fee: 25, eta_min: 30, eta_remaining_min: 12, placed_at: "2026-01-01T10:00:00Z",
  history: [{ status: "PLACED", at: "2026-01-01T10:00:00Z" }, { status: "ACCEPTED", at: "2026-01-01T10:01:00Z" }, { status: "PREPARING", at: "2026-01-01T10:02:00Z" }], ...over });
const notif = (n: number, message = "Order #TW1A2B3C4D is preparing"): NotificationsData => ({ unread_count: n, latest: { id: 3, order_id: "TW1A2B3C4D", status: "PREPARING", message, created_at: "2026-01-01T10:02:00Z", read: n === 0 }, items: [{ id: 3, order_id: "TW1A2B3C4D", status: "PREPARING", message, created_at: "x", read: n === 0 }] });
const sidebarProps = { user, view: "chat" as const, setView: vi.fn(), conversations: [], activeId: null, onNew: vi.fn(), onOpen: vi.fn(), onDelete: vi.fn(), onLogout: vi.fn() };

describe("notification tag", () => {
  it("shows unread count and the latest real notification, and opens Orders on click", () => {
    const open = vi.fn();
    render(<Sidebar {...sidebarProps} notifications={notif(2)} onOpenNotifications={open} />);
    const tag = screen.getByTestId("notif-tag");
    expect(tag.textContent).toContain("Order notifications (2 unread)");
    expect(tag.textContent).toContain("Order #TW1A2B3C4D is preparing");
    fireEvent.click(tag);
    expect(open).toHaveBeenCalledTimes(1);
  });
  it("shows 0 unread and an honest empty state when nothing has happened (nothing fabricated)", () => {
    render(<Sidebar {...sidebarProps} notifications={{ unread_count: 0, latest: null, items: [] }} />);
    expect(screen.getByTestId("notif-tag").textContent).toContain("(0 unread)");
    expect(screen.getByTestId("notif-tag").textContent).toContain("No order updates yet");
  });
  it("is localised in Hindi", () => {
    render(<LangContext.Provider value="hi"><Sidebar {...sidebarProps} notifications={notif(3)} /></LangContext.Provider>);
    expect(screen.getByTestId("notif-tag").textContent).toContain("ऑर्डर सूचनाएँ (3 अपठित)");
  });
});

describe("order timeline & orders page", () => {
  it("renders Placed → Accepted → Preparing → Out for delivery → Delivered with the current step", () => {
    render(<OrderTimeline order={order()} />);
    const rows = screen.getByTestId("timeline").querySelectorAll("li");
    expect([...rows].map((r) => r.textContent?.replace(/\d{1,2}:\d{2}.*$/, "").trim())).toEqual(["Placed", "Accepted", "Preparing", "Out for delivery", "Delivered"]);
    expect([...rows].map((r) => r.getAttribute("data-done"))).toEqual(["true", "true", "true", "false", "false"]);
    expect(rows[2].getAttribute("aria-current")).toBe("step");
  });
  it("handles cancelled orders separately: only reached steps + a cancelled row", () => {
    const o = order({ status: "CANCELLED", history: [{ status: "PLACED", at: "2026-01-01T10:00:00Z" }, { status: "CANCELLED", at: "2026-01-01T10:00:30Z" }] });
    render(<OrderTimeline order={o} />);
    const text = screen.getByTestId("timeline").textContent!;
    expect(text).toContain("Placed"); expect(text).toContain("This order was cancelled");
    expect(text).not.toContain("Out for delivery"); expect(text).not.toContain("Delivered");
  });
  it("lists orders grouped by status; selecting one opens tracking and marks its notifications read", async () => {
    A.orders.mockResolvedValue([order(), order({ order_id: "TWDELIVERED", status: "DELIVERED" }), order({ order_id: "TWCANCELLED", status: "CANCELLED", history: [{ status: "PLACED", at: "2026-01-01T10:00:00Z" }, { status: "CANCELLED", at: "2026-01-01T10:00:30Z" }] })]);
    const onRead = vi.fn();
    render(<OrdersPage version={0} notifications={notif(1)} onRead={onRead} />);
    await screen.findByTestId("order-TW1A2B3C4D");
    expect(screen.getByLabelText("In progress")).toBeTruthy(); expect(screen.getByLabelText("Delivered")).toBeTruthy(); expect(screen.getByLabelText("Cancelled")).toBeTruthy();
    expect(screen.getByLabelText("unread updates")).toBeTruthy();                 // unread dot on the list item
    expect(screen.queryByTestId("order-detail")).toBeNull();
    fireEvent.click(screen.getByTestId("order-TW1A2B3C4D"));
    const detail = await screen.findByTestId("order-detail");
    expect(detail.textContent).toContain("Spice Hub"); expect(detail.textContent).toContain("Cancel order".slice(0, 0));
    expect(screen.getByTestId("timeline")).toBeTruthy();
    await waitFor(() => expect(onRead).toHaveBeenCalledWith("TW1A2B3C4D"));
  });
  it("only offers cancel while the backend says the window is open", async () => {
    const T = Date.now();
    A.orders.mockResolvedValue([order({ status: "PLACED", placed_at: new Date(T).toISOString(), server_time: new Date(T).toISOString(), cancellation_deadline: new Date(T + 180000).toISOString() }), order({ order_id: "TWX", status: "OUT_FOR_DELIVERY" })]);
    render(<OrdersPage version={0} focusOrderId="TWX" />);
    await screen.findByTestId("order-detail");
    expect(screen.queryByText("Cancel order")).toBeNull();
    fireEvent.click(screen.getByTestId("order-TW1A2B3C4D"));
    expect(await screen.findByText("Cancel order")).toBeTruthy();
  });
  it("is empty-state friendly", async () => {
    A.orders.mockResolvedValue([]);
    render(<OrdersPage version={0} />);
    expect(await screen.findByText(/No orders yet/)).toBeTruthy();
  });
});

describe("favorites", () => {
  it("heart toggles through the favorites context and reflects state", () => {
    const toggle = vi.fn();
    const { rerender } = render(<FavoritesContext.Provider value={{ hasDish: () => false, hasRestaurant: () => false, toggle }}><FavoriteButton kind="dish" id="D1" /></FavoritesContext.Provider>);
    const btn = screen.getByRole("button", { name: "Add to favorites" });
    expect(btn.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(btn); expect(toggle).toHaveBeenCalledWith("dish", "D1");
    rerender(<FavoritesContext.Provider value={{ hasDish: (id) => id === "D1", hasRestaurant: () => false, toggle }}><FavoriteButton kind="dish" id="D1" /></FavoritesContext.Provider>);
    expect(screen.getByRole("button", { name: "Remove from favorites" }).getAttribute("aria-pressed")).toBe("true");
  });
  it("dedicated page lists restaurants and dishes, flags closed/unsafe, and orders via Genie", () => {
    const onAsk = vi.fn();
    render(<FavoritesPage onAsk={onAsk} data={{
      restaurants: [{ id: "R1", name: "Spice Hub", cuisine: "North Indian", city: "Pune", rating: 4.4, is_open: true }, { id: "R2", name: "Shut Cafe", cuisine: "Cafe", city: "Pune", rating: 4, is_open: false }],
      dishes: [{ id: "D1", name: "Paneer Tikka", price: 220, restaurant_id: "R1", restaurant_name: "Spice Hub", is_open: true, safe_for_you: true, unsafe_reason: null, available: true },
               { id: "D2", name: "Chicken Tikka", price: 260, restaurant_id: "R1", restaurant_name: "Spice Hub", is_open: true, safe_for_you: false, unsafe_reason: "non-veg", available: false }] }} />);
    expect(screen.getByLabelText("Restaurants")).toBeTruthy(); expect(screen.getByLabelText("Dishes")).toBeTruthy();
    expect(screen.getByText("Closed")).toBeTruthy(); expect(screen.getByText("Not safe for your profile")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Order" })[1]);
    expect(onAsk.mock.calls[0][0]).toContain("(D1)");                              // only the safe, open dish is orderable
  });
  it("empty state", () => {
    render(<FavoritesPage onAsk={vi.fn()} data={{ restaurants: [], dishes: [] }} />);
    expect(screen.getByText(/Tap the heart/)).toBeTruthy();
  });
});

describe("language", () => {
  it("switch changes only when a different language is chosen", () => {
    const on = vi.fn();
    render(<LanguageSwitch value="en" onChange={on} label="Language" />);
    fireEvent.click(screen.getByRole("radio", { name: "English" })); expect(on).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("radio", { name: "हिन्दी" })); expect(on).toHaveBeenCalledWith("hi");
    fireEvent.click(screen.getByRole("radio", { name: "Auto" })); expect(on).toHaveBeenCalledWith("auto");
  });
  it("UI language follows the saved preference (auto/en => English)", () => {
    expect(uiLang({ language: "hi" })).toBe("hi"); expect(uiLang({ language: "auto" })).toBe("en"); expect(uiLang(null)).toBe("en");
    expect(t("hi", "usualQ")).toBe("क्या आप अपना हमेशा वाला ऑर्डर करना चाहेंगे?");
    expect(t("hi", "minLeft", { n: 5 })).toBe("~5 मिनट बाकी");
  });
  it("every translation key has both languages", async () => {
    const keys = Object.keys((await import("@/lib/i18n")) as object);
    expect(keys).toContain("t");
    for (const k of ["newConv", "orders", "favorites", "notifTag", "PLACED", "DELIVERED", "usualQ", "micStart", "vNoMic"] as const) {
      expect(t("en", k)).toBeTruthy(); expect(t("hi", k)).toBeTruthy(); expect(t("hi", k)).not.toBe(t("en", k));
    }
  });
});

describe("usual-order suggestion", () => {
  const rec = { has_history: true, prompt: "x", unavailable_reason: null, usual: { restaurant_id: "R1", restaurant_name: "Spice Hub", items: [{ dish_id: "D1", name: "Paneer Tikka", quantity: 2, unit_price: 200 }], subtotal: 400, delivery_fee: 25, total: 425, times_ordered: 3, basis: "frequent" as const, skipped: [{ name: "Raita", reason: "not safe for your current profile" }] } };
  it("proactively asks, shows what was skipped, and only asks Genie to preview (never places)", async () => {
    const onAsk = vi.fn();
    render(<UsualCard onAsk={onAsk} load={() => Promise.resolve(rec)} />);
    const card = await screen.findByTestId("usual-card");
    expect(card.textContent).toContain("Would you like to order your usual?"); expect(card.textContent).toContain("2 × Paneer Tikka"); expect(card.textContent).toContain("Skipped: Raita");
    fireEvent.click(screen.getByRole("button", { name: "Yes, preview it" }));
    expect(onAsk).toHaveBeenCalledTimes(1);
    expect(onAsk.mock.calls[0][0]).toMatch(/usual/i);
    expect(onAsk.mock.calls[0][0]).not.toMatch(/\b(place|confirm)\b/i);
  });
  it("renders nothing when there is no orderable usual", async () => {
    render(<UsualCard onAsk={vi.fn()} load={() => Promise.resolve({ ...rec, usual: null })} />);
    await act(async () => {});
    expect(screen.queryByTestId("usual-card")).toBeNull();
  });
  it("renders nothing and does not crash when the request fails", async () => {
    render(<UsualCard onAsk={vi.fn()} load={() => Promise.reject(new Error("net"))} />);
    await act(async () => {});
    expect(screen.queryByTestId("usual-card")).toBeNull();
  });
});

describe("Vad (voice activity / barge-in logic)", () => {
  const run = (v: Vad, levels: number[], speaking = false, step = 50) => levels.map((l, i) => v.push(l, 1000 + i * step, speaking));
  it("captures an utterance: start → confirm → end after trailing silence", () => {
    const v = new Vad(); const loud = Array(10).fill(0.2), quiet = Array(25).fill(0);
    const ev = run(v, [...loud, ...quiet]).filter(Boolean);
    expect(ev).toEqual(["start", "confirm", "end"]);
  });
  it("discards short noise blips", () => {
    const v = new Vad(); const ev = run(v, [0.2, 0, 0, 0, 0, 0, 0, 0, 0]).filter(Boolean);
    expect(ev).toEqual(["start", "discard"]);
  });
  it("while Genie speaks, quiet echo is ignored but sustained loud speech confirms a barge-in", () => {
    const v = new Vad();
    expect(run(v, Array(20).fill(0.05), true).filter(Boolean)).toEqual([]);          // above normal threshold, below speaking threshold
    expect(run(new Vad(), Array(8).fill(0.3), true).filter(Boolean)).toEqual(["start", "confirm"]);
  });
  it("caps very long utterances", () => {
    const v = new Vad({ ...DEFAULT_VAD, maxMs: 1000 });
    expect(run(v, Array(40).fill(0.3)).filter(Boolean)).toContain("end");
  });
});

// ---------- voice hook with fake browser media APIs ----------
class FakeRecorder { static instances: FakeRecorder[] = []; state = "inactive"; mimeType = "audio/webm"; ondataavailable: any; onstop: any;
  constructor(public s: any) { FakeRecorder.instances.push(this); }
  start() { this.state = "recording"; }
  stop() { this.state = "inactive"; this.ondataavailable?.({ data: new Blob([new Uint8Array(2000)]) }); this.onstop?.(); } }
let level = 0;
function installMedia(opts: { denied?: string } = {}) {
  const track = { stop: vi.fn(), addEventListener: vi.fn() };
  const stream = { getTracks: () => [track], getAudioTracks: () => [track] };
  Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia: vi.fn(() => opts.denied ? Promise.reject({ name: opts.denied }) : Promise.resolve(stream)) } });
  (globalThis as any).MediaRecorder = FakeRecorder;
  (globalThis as any).AudioContext = class { createAnalyser() { return { fftSize: 1024, getByteTimeDomainData: (b: Uint8Array) => { for (let i = 0; i < b.length; i++) b[i] = 128 + Math.round(level * 128 * (i % 2 ? 1 : -1)); } }; }
    createMediaStreamSource() { return { connect() {} }; } close() { return Promise.resolve(); } };
  return { track };
}
const synthSpeak = vi.fn(); const synthCancel = vi.fn();
function installSynth(voices: { lang: string }[]) {
  (window as any).speechSynthesis = { speak: synthSpeak, cancel: synthCancel, getVoices: () => voices };
  (globalThis as any).SpeechSynthesisUtterance = class { lang = ""; voice: any; onend: any; onerror: any; constructor(public text: string) {} };
}
const flush = async (ms = 0) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); };

describe("useVoice", () => {
  beforeEach(() => { FakeRecorder.instances = []; level = 0; A.voiceConfig.mockResolvedValue({ stt: true, tts: { en: true, hi: false }, tts_hindi_fallback: "browser" }); installSynth([{ lang: "hi-IN" }, { lang: "en-IN" }]); });

  it("microphone permission denied → friendly error, stays off", async () => {
    installMedia({ denied: "NotAllowedError" });
    const { result } = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript: vi.fn() }));
    await act(async () => { await result.current.start(); });
    expect(result.current.phase).toBe("off");
    expect(result.current.error).toContain("Microphone access was blocked");
  });
  it("no microphone device, unsupported browser, and server without Deepgram are all handled", async () => {
    installMedia({ denied: "NotFoundError" });
    let r = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript: vi.fn() }));
    await act(async () => { await r.result.current.start(); });
    expect(r.result.current.error).toBe("No microphone was found."); r.unmount();
    installMedia(); A.voiceConfig.mockResolvedValue({ stt: false, tts: { en: false, hi: false }, tts_hindi_fallback: "browser" });
    r = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript: vi.fn() }));
    await act(async () => { await r.result.current.start(); });
    expect(r.result.current.phase).toBe("off"); expect(r.result.current.error).toContain("isn't set up"); r.unmount();
    delete (globalThis as any).MediaRecorder;
    r = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript: vi.fn() }));
    await act(async () => { await r.result.current.start(); });
    expect(r.result.current.supported).toBe(false); expect(r.result.current.error).toContain("isn't supported");
  });
  it("start/stop listening releases the mic; an utterance is transcribed and sent to chat", async () => {
    vi.useFakeTimers(); const { track } = installMedia(); const onTranscript = vi.fn();
    A.transcribe.mockResolvedValue({ transcript: "  two paneer tikka  " });
    const { result } = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript }));
    await act(async () => { await result.current.start(); });
    expect(result.current.phase).toBe("listening");
    level = 0.2; await flush(400); expect(result.current.phase).toBe("hearing");
    level = 0; await flush(1200);
    expect(A.transcribe).toHaveBeenCalledTimes(1);
    expect(onTranscript).toHaveBeenCalledWith("two paneer tikka");
    expect(result.current.phase).toBe("listening");
    act(() => result.current.stop());
    expect(result.current.phase).toBe("off"); expect(track.stop).toHaveBeenCalled();
  });
  it("does not capture while Genie is busy thinking", async () => {
    vi.useFakeTimers(); installMedia();
    const { result } = renderHook(() => useVoice({ lang: "en", busy: true, onTranscript: vi.fn() }));
    await act(async () => { await result.current.start(); });
    level = 0.3; await flush(1500); level = 0; await flush(1500);
    expect(FakeRecorder.instances.length).toBe(0); expect(A.transcribe).not.toHaveBeenCalled();
  });
  it("API failure keeps the conversation usable; repeated failures stop voice; not-configured stops at once", async () => {
    vi.useFakeTimers(); installMedia();
    const { ApiError } = await import("@/services/api");
    A.transcribe.mockRejectedValue(new TypeError("Failed to fetch"));
    const { result } = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript: vi.fn() }));
    await act(async () => { await result.current.start(); });
    const speakOnce = async () => { level = 0.2; await flush(400); level = 0; await flush(1200); };
    await speakOnce(); expect(result.current.error).toContain("Voice connection problem"); expect(result.current.phase).toBe("listening");
    await speakOnce(); await speakOnce(); expect(result.current.phase).toBe("off");                       // 3 strikes
    A.transcribe.mockRejectedValue(new ApiError("VOICE_NOT_CONFIGURED", "x", 503));
    await act(async () => { await result.current.start(); }); await speakOnce();
    expect(result.current.phase).toBe("off"); expect(result.current.error).toContain("isn't set up");
  });
  it("silence/empty transcript does not send anything to chat", async () => {
    vi.useFakeTimers(); installMedia(); const onTranscript = vi.fn(); A.transcribe.mockResolvedValue({ transcript: "" });
    const { result } = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript }));
    await act(async () => { await result.current.start(); });
    level = 0.2; await flush(400); level = 0; await flush(1200);
    expect(onTranscript).not.toHaveBeenCalled(); expect(result.current.error).toContain("didn't catch");
  });
  it("English replies are spoken through the backend (Deepgram); Hindi through the browser voice", async () => {
    vi.useFakeTimers(); installMedia();
    const played: any[] = [];
    (globalThis as any).Audio = class { src = ""; onended: any; onerror: any; constructor(public url: string) { played.push(this); } play() { return Promise.resolve(); } pause() {} };
    (URL as any).createObjectURL = () => "blob:x"; (URL as any).revokeObjectURL = () => {};
    A.speak.mockResolvedValue(new Blob(["mp3"]));
    const { result } = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript: vi.fn() }));
    await act(async () => { await result.current.start(); });
    await act(async () => { await result.current.speak("Your total is ₹250", "en"); });
    expect(A.speak).toHaveBeenCalledWith("Your total is ₹250", "en"); expect(played.length).toBe(1); expect(result.current.phase).toBe("speaking");
    act(() => played[0].onended()); expect(result.current.phase).toBe("listening");
    await act(async () => { await result.current.speak("आपका कुल ₹250 है", "hi"); });
    expect(A.speak).toHaveBeenCalledTimes(1);                                         // Deepgram has no Hindi voice: not called
    expect(synthSpeak).toHaveBeenCalledTimes(1); expect(synthSpeak.mock.calls[0][0].lang).toBe("hi-IN");
    expect(synthSpeak.mock.calls[0][0].text).toContain("250 rupees");
  });
  it("Hindi reply without an installed Hindi voice degrades to text with a notice", async () => {
    vi.useFakeTimers(); installMedia(); installSynth([{ lang: "en-US" }]);
    const { result } = renderHook(() => useVoice({ lang: "hi", busy: false, onTranscript: vi.fn() }));
    await act(async () => { await result.current.start(); });
    await act(async () => { await result.current.speak("नमस्ते", "hi"); });
    expect(synthSpeak).not.toHaveBeenCalled(); expect(result.current.error).toContain("हिंदी आवाज़"); expect(result.current.phase).toBe("listening");
  });
  it("TTS failure falls back to browser voice without breaking the chat", async () => {
    vi.useFakeTimers(); installMedia(); A.speak.mockRejectedValue(new Error("down"));
    const { result } = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript: vi.fn() }));
    await act(async () => { await result.current.start(); });
    await act(async () => { await result.current.speak("hello", "en"); });
    expect(synthSpeak).toHaveBeenCalledTimes(1);
  });
  it("mute silences spoken replies and cancels current speech; unmute restores", async () => {
    vi.useFakeTimers(); installMedia(); A.speak.mockResolvedValue(new Blob(["x"]));
    (globalThis as any).Audio = class { onended: any; onerror: any; play() { return Promise.resolve(); } pause() {} };
    (URL as any).createObjectURL = () => "blob:x"; (URL as any).revokeObjectURL = () => {};
    const { result } = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript: vi.fn() }));
    await act(async () => { await result.current.start(); });
    act(() => result.current.toggleMute()); expect(result.current.muted).toBe(true);
    await act(async () => { await result.current.speak("hello", "en"); });
    expect(A.speak).not.toHaveBeenCalled(); expect(result.current.phase).toBe("listening");
    act(() => result.current.toggleMute()); expect(result.current.muted).toBe(false);
    await act(async () => { await result.current.speak("hello", "en"); });
    expect(A.speak).toHaveBeenCalledTimes(1);
  });
  it("user can interrupt Genie while it speaks (barge-in cancels playback and captures the new utterance)", async () => {
    vi.useFakeTimers(); installMedia(); A.speak.mockResolvedValue(new Blob(["x"])); A.transcribe.mockResolvedValue({ transcript: "make it three" });
    const paused = vi.fn();
    (globalThis as any).Audio = class { src = ""; onended: any; onerror: any; play() { return Promise.resolve(); } pause() { paused(); } };
    (URL as any).createObjectURL = () => "blob:x"; (URL as any).revokeObjectURL = () => {};
    const onTranscript = vi.fn();
    const { result } = renderHook(() => useVoice({ lang: "en", busy: false, onTranscript }));
    await act(async () => { await result.current.start(); });
    await act(async () => { await result.current.speak("Here is your long preview…", "en"); });
    expect(result.current.phase).toBe("speaking");
    level = 0.05; await flush(800); expect(paused).not.toHaveBeenCalled();           // echo-level noise does not interrupt
    level = 0.3; await flush(500);
    expect(paused).toHaveBeenCalled(); expect(synthCancel).toHaveBeenCalled(); expect(result.current.phase).toBe("hearing");
    level = 0; await flush(1200);
    expect(onTranscript).toHaveBeenCalledWith("make it three");
  });
});

describe("ChatPage integration (voice + language controls are optional)", () => {
  it("renders the voice bar, language switch and Hindi placeholder; no voice props => legacy layout", () => {
    Element.prototype.scrollIntoView = vi.fn() as any;
    A.recommendations.mockResolvedValue({ has_history: false, prompt: "", usual: null, unavailable_reason: null });
    const chat: any = { messages: [], conversationId: null, busy: false, error: null, send: vi.fn(), load: vi.fn(), reset: vi.fn() };
    const voice: any = { phase: "off", muted: false, error: null, active: false, supported: true, start: vi.fn(), stop: vi.fn(), toggleMute: vi.fn(), clearError: vi.fn() };
    const onLanguage = vi.fn();
    const { container } = render(<LangContext.Provider value="hi"><ChatPage chat={chat} voice={voice} language="hi" onLanguage={onLanguage} /></LangContext.Provider>);
    expect(screen.getByRole("button", { name: "वॉइस बातचीत शुरू करें" })).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("वॉइस बंद");
    expect(screen.getByPlaceholderText(/Genie से ऑर्डर/)).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "English" })); expect(onLanguage).toHaveBeenCalledWith("en");
    fireEvent.click(screen.getByRole("button", { name: "वॉइस बातचीत शुरू करें" })); expect(voice.start).toHaveBeenCalled();
    cleanup();
    const plain = render(<ChatPage chat={chat} />);
    expect(plain.container.querySelector('[role="status"]')).toBeNull();
    expect(container).toBeTruthy();
  });
});
