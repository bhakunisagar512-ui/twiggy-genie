import { useCallback, useRef, useState } from "react";
import { api, streamChat } from "@/services/api";
import type { ChatMessage, Preview, ToolEvent } from "@/types";

const CART_TOOLS = new Set(["add_to_cart", "preview_order", "place_order", "view_cart"]);
const uid = () => Math.random().toString(36).slice(2);

export function useChat(onCartChange: () => void, onOrderChange: () => void, onConversations: () => void, onReply?: (text: string, language: string) => void) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const convRef = useRef<string | null>(null);

  const patchLast = (fn: (m: ChatMessage) => ChatMessage) =>
    setMessages((ms) => ms.map((m, i) => (i === ms.length - 1 ? fn(m) : m)));

  const send = useCallback(async (text: string) => {
    if (!text.trim() || busy) return;
    setError(null); setBusy(true);
    setMessages((ms) => [...ms, { id: uid(), role: "user", text, trace: [] }, { id: uid(), role: "assistant", text: "", trace: [], streaming: true }]);
    try {
      await streamChat(text, convRef.current, (ev, d) => {
        if (ev === "conversation") { convRef.current = d.id; setConversationId(d.id); }
        else if (ev === "text") patchLast((m) => ({ ...m, text: m.text + d.delta }));
        else if (ev === "tool_start") patchLast((m) => ({ ...m, trace: [...m.trace, { id: d.id, tool: d.tool, label: d.label, args: d.args, done: false }] }));
        else if (ev === "tool_end") {
          patchLast((m) => ({ ...m, trace: m.trace.map((t): ToolEvent => (t.id === d.id ? { ...t, ...d, done: true } : t)) }));
          if (CART_TOOLS.has(d.tool)) onCartChange();
          if (d.tool === "place_order" || d.tool === "cancel_order") onOrderChange();
        } else if (ev === "error") setError(d.message);
        else if (ev === "done") { onConversations(); onCartChange(); if (d.text) onReply?.(d.text, d.language ?? "en"); }
      });
    } catch (e: any) { setError(e.message ?? "Something went wrong"); }
    finally { patchLast((m) => ({ ...m, streaming: false })); setBusy(false); }
  }, [busy, onCartChange, onOrderChange, onConversations, onReply]);

  const load = useCallback(async (id: string) => {
    const c = await api.conversation(id);
    convRef.current = id; setConversationId(id);
    setMessages(c.messages.map((m) => ({ id: uid(), role: m.role, text: m.text, trace: (m.trace ?? []).map((t: any) => ({ ...t, label: t.tool, done: true })) })));
  }, []);

  const reset = useCallback(() => { convRef.current = null; setConversationId(null); setMessages([]); setError(null); }, []);
  return { messages, conversationId, busy, error, send, load, reset };
}

/** The latest preview that the user still needs to confirm (after which the cart/preview is stale). */
export function pendingPreview(messages: ChatMessage[]): Preview | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const t = [...messages[i].trace].reverse();
    if (t.some((x) => x.tool === "place_order" && x.ok)) return null;
    const p = t.find((x) => x.tool === "preview_order" && x.ok);
    if (p) return p.data as Preview;
    if (t.some((x) => x.tool === "add_to_cart" && x.ok)) return null;
  }
  return null;
}
