import { Mic, MicOff, Volume2, VolumeX } from "lucide-react";
import { useT } from "@/contexts/AppContext";
import { cn } from "@/lib/utils";
import type { VoiceApi } from "@/hooks/useVoice";

/** Mic start/stop, mute/unmute and a listening/speaking indicator. Renders nothing if the browser can't do voice. */
export function VoiceBar({ voice }: { voice: VoiceApi }) {
  const t = useT();
  const { phase, muted, error, active } = voice;
  const status = { off: t("vOff"), listening: t("vListening"), hearing: t("vHearing"), transcribing: t("vTranscribing"), speaking: t("vSpeaking") }[phase];
  return (
    <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
      <button type="button" onClick={active ? voice.stop : voice.start} aria-pressed={active}
        aria-label={active ? t("micStop") : t("micStart")} title={active ? t("micStop") : t("micStart")}
        className={cn("flex h-9 w-9 items-center justify-center rounded-full border", active ? "border-brand-500 bg-brand-500 text-white" : "border-slate-200 text-slate-600 hover:bg-slate-50")}>
        {active ? <Mic className={cn("h-4 w-4", phase === "hearing" && "animate-pulse")} /> : <MicOff className="h-4 w-4" />}
      </button>
      {active && (
        <button type="button" onClick={voice.toggleMute} aria-pressed={muted} aria-label={muted ? t("unmute") : t("mute")} title={muted ? t("unmute") : t("mute")}
          className="flex h-9 w-9 items-center justify-center rounded-full border border-slate-200 text-slate-600 hover:bg-slate-50">
          {muted ? <VolumeX className="h-4 w-4" /> : <Volume2 className="h-4 w-4" />}
        </button>)}
      <span role="status" aria-live="polite" data-phase={phase} className={cn("rounded-full px-2.5 py-1", active ? "bg-brand-50 font-medium text-brand-700" : "text-slate-400")}>
        {status}{active && muted ? ` · ${t("vMuted")}` : ""}
      </span>
      {error && <span role="alert" className="flex items-center gap-2 rounded-full bg-amber-50 px-2.5 py-1 text-amber-800">{error}<button className="underline" onClick={voice.clearError}>×</button></span>}
    </div>
  );
}
