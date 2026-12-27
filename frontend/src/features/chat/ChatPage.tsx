import { useEffect, useRef, useState } from "react";
import { ArrowUp, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { useT } from "@/contexts/AppContext";
import { pendingPreview, useChat } from "@/hooks/useChat";
import type { VoiceApi } from "@/hooks/useVoice";
import { cn } from "@/lib/utils";
import type { Language } from "@/types";
import { ConfirmCard, RestaurantCards } from "./Cards";
import { OrderPlacedCard } from "./OrderPlacedCard";
import { ToolTrace } from "./ToolTrace";
import { UsualCard } from "./UsualCard";
import { VoiceBar } from "./VoiceBar";

const SUGGESTIONS = [
  "Order something spicy under ₹300 that arrives in 30 minutes",
  "A light, healthy lunch under ₹250",
  "Show me my previous order",
  "Track my order",
];

interface Props { chat: ReturnType<typeof useChat>; voice?: VoiceApi; language?: Language; onLanguage?: (l: Language) => void }

export function ChatPage({ chat, voice, language, onLanguage }: Props) {
  const t = useT();
  const { messages, busy, error, send } = chat;
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  // block body on purpose: scrollIntoView() returns a Promise in current Chromium, and React would treat it as a cleanup fn
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);
  const preview = busy ? null : pendingPreview(messages);
  const submit = () => { const t = text.trim(); if (t) { setText(""); send(t); } };

  return (
    <div className="flex h-full flex-col">
      <div className="scroll-thin min-h-0 flex-1 space-y-4 overflow-y-auto px-3 py-4 md:space-y-5 md:px-8 md:py-6">
        {!messages.length && (
          <div className="mx-auto mt-4 max-w-xl text-center animate-fadeUp md:mt-16">
            <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-500 text-white shadow-lg shadow-brand-500/30"><Sparkles /></div>
            <h2 className="text-xl font-extrabold md:text-2xl">{t("craving")}</h2>
            <p className="mt-1 text-slate-500">Tell Genie in plain words. It respects your diet, allergens and budget — and never orders without your yes.</p>
            <div className="mt-5 grid gap-2 sm:grid-cols-2">
              {SUGGESTIONS.map((s) => (<button key={s} onClick={() => send(s)} className="min-h-[44px] rounded-xl border border-slate-200 p-3 text-left text-sm hover:border-brand-500 hover:bg-brand-50">{s}</button>))}
            </div>
            <UsualCard onAsk={send} />
          </div>
        )}
        {messages.map((m, i) => (
          <div key={m.id} className={cn("flex animate-fadeUp", m.role === "user" ? "justify-end" : "justify-start")}>
            <div className={cn("min-w-0 max-w-[92%] md:max-w-[85%]", m.role === "user" ? "rounded-2xl rounded-br-md bg-brand-500 px-4 py-2.5 text-white" : "w-full")}>
              {m.role === "assistant" && <ToolTrace events={m.trace} />}
              {(m.text || m.streaming) && (
                <div className={cn("whitespace-pre-wrap break-words text-[15px] leading-relaxed", m.role === "assistant" && "rounded-2xl rounded-bl-md bg-slate-50 px-4 py-2.5")}>
                  {m.text || <span className="inline-flex gap-1"><i className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400" /><i className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400 [animation-delay:.15s]" /><i className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400 [animation-delay:.3s]" /></span>}
                </div>
              )}
              {m.role === "assistant" && <RestaurantCards events={m.trace} onAsk={send} />}
              {m.role === "assistant" && <OrderPlacedCard events={m.trace} />}
              {m.role === "assistant" && i === messages.length - 1 && preview && <ConfirmCard preview={preview} busy={busy} onAsk={send} />}
            </div>
          </div>
        ))}
        {error && <div className="mx-auto max-w-md break-words rounded-xl bg-red-50 p-3 text-sm text-red-700">{error}</div>}
        <div ref={end} />
      </div>
      <div className="shrink-0 border-t border-slate-100 p-2 md:p-4">
        {(voice || (language && onLanguage)) && (
          <div className="mx-auto mb-1 flex max-w-3xl flex-wrap items-center justify-between gap-x-2 md:mb-2">
            {voice ? <VoiceBar voice={voice} /> : <span />}
            {language && onLanguage && <div className="mb-1 flex items-center gap-2 text-xs text-slate-500 md:mb-2"><span className="hidden sm:inline">{t("language")}</span><LanguageSwitch value={language} onChange={onLanguage} label={t("language")} /></div>}
          </div>)}
        <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-slate-200 bg-white p-2 shadow-sm focus-within:border-brand-500">
          <textarea value={text} rows={1} onChange={(e) => setText(e.target.value)} placeholder={t("placeholder")}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }}
            className="max-h-32 min-w-0 flex-1 resize-none bg-transparent px-2 py-2.5 text-base outline-none md:py-2 md:text-sm" />
          <Button size="icon" className="h-11 w-11 shrink-0 rounded-xl md:h-9 md:w-9" disabled={busy || !text.trim()} onClick={submit} aria-label="Send"><ArrowUp className="h-4 w-4" /></Button>
        </div>
      </div>
    </div>
  );
}
