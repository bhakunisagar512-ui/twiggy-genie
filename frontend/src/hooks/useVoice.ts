import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/services/api";
import { t, type Lang } from "@/lib/i18n";
import { rms, Vad } from "@/lib/vad";

export type VoicePhase = "off" | "listening" | "hearing" | "transcribing" | "speaking";
interface Opts { lang: Lang; busy: boolean; onTranscript: (text: string) => void }

const stripForSpeech = (s: string) => s.replace(/[*_`#>|~]+/g, "").replace(/₹\s?(\d[\d,]*)/g, "$1 rupees").replace(/^\s*[-•]\s+/gm, "").replace(/\s*\n+\s*/g, ". ").trim();

/**
 * Voice conversation. STT: one utterance at a time is recorded (MediaRecorder), sent to OUR backend which calls
 * Deepgram (the API key never reaches the browser). TTS: English via Deepgram through the backend; Hindi (no Deepgram voice
 * exists) via the browser's speech synthesis. The mic stays open while Genie speaks, so talking over it interrupts it.
 */
export function useVoice({ lang, busy, onTranscript }: Opts) {
  const [phase, setPhase] = useState<VoicePhase>("off");
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const L = useRef(lang); L.current = lang;
  const busyRef = useRef(busy); busyRef.current = busy;
  const cb = useRef(onTranscript); cb.current = onTranscript;
  const mutedRef = useRef(false);
  const active = useRef(false);
  const speaking = useRef(false);
  const stream = useRef<MediaStream | null>(null);
  const ctx = useRef<AudioContext | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const rec = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const audio = useRef<HTMLAudioElement | null>(null);
  const vad = useRef(new Vad());
  const fails = useRef(0);

  const supported = typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined";

  const setListening = () => { if (active.current) setPhase(speaking.current ? "speaking" : "listening"); };

  const cancelSpeech = useCallback(() => {
    if (audio.current) { audio.current.pause(); audio.current.src = ""; audio.current = null; }
    try { window.speechSynthesis?.cancel(); } catch { /* not available */ }
    speaking.current = false;
  }, []);

  const finishSpeaking = () => { speaking.current = false; if (active.current) setPhase("listening"); };

  const speakBrowser = useCallback((text: string, language: Lang) => {
    const synth = window.speechSynthesis;
    if (!synth || typeof SpeechSynthesisUtterance === "undefined") { finishSpeaking(); return; }
    const u = new SpeechSynthesisUtterance(stripForSpeech(text));
    u.lang = language === "hi" ? "hi-IN" : "en-IN";
    const voice = synth.getVoices().find((v) => v.lang.toLowerCase().startsWith(language === "hi" ? "hi" : "en"));
    if (language === "hi" && !voice) { setError(t(L.current, "vNoHindiVoice")); finishSpeaking(); return; }
    if (voice) u.voice = voice;
    u.onend = finishSpeaking; u.onerror = finishSpeaking;
    synth.speak(u);
  }, []);

  /** Speak a reply (called when a chat turn finishes). No-op unless voice mode is on and not muted. */
  const speak = useCallback(async (text: string, language: string) => {
    if (!active.current || mutedRef.current || !text.trim()) return;
    const lg: Lang = language === "hi" ? "hi" : "en";
    cancelSpeech(); speaking.current = true; setPhase("speaking");
    if (lg === "hi") { speakBrowser(text, "hi"); return; }          // Deepgram has no Hindi voice
    try {
      const blob = await api.speak(text, "en");
      if (!active.current || mutedRef.current || !speaking.current) { finishSpeaking(); return; }  // stopped/muted/interrupted meanwhile
      const url = URL.createObjectURL(blob);
      const a = new Audio(url); audio.current = a;
      a.onended = () => { URL.revokeObjectURL(url); finishSpeaking(); };
      a.onerror = () => { URL.revokeObjectURL(url); speakBrowser(text, "en"); };
      await a.play();
    } catch (e) {
      speakBrowser(text, "en");                                     // graceful fallback; reply is still on screen
      if (e instanceof ApiError && e.code === "VOICE_NOT_CONFIGURED") setError(t(L.current, "vNotConfigured"));
    }
  }, [cancelSpeech, speakBrowser]);

  const handleBlob = useCallback(async (blob: Blob) => {
    if (blob.size < 800) { setListening(); return; }
    setPhase("transcribing");
    try {
      const { transcript } = await api.transcribe(blob);
      fails.current = 0;
      if (!transcript.trim()) { setError(t(L.current, "vNoSpeech")); setListening(); return; }
      setError(null);
      setListening();
      cb.current(transcript.trim());
    } catch (e) {
      fails.current += 1;
      if (e instanceof ApiError && e.code === "VOICE_NOT_CONFIGURED") { setError(t(L.current, "vNotConfigured")); stop(); return; }
      setError(e instanceof ApiError && e.status && e.status < 500 && e.status !== 429 ? t(L.current, "vFailed") : t(L.current, "vNetwork"));
      if (fails.current >= 3) { stop(); return; }
      setListening();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const startRecorder = () => {
    if (!stream.current) return;
    chunks.current = [];
    const mr = new MediaRecorder(stream.current);
    mr.ondataavailable = (e) => { if (e.data.size) chunks.current.push(e.data); };
    rec.current = mr; mr.start();
  };
  const stopRecorder = (send: boolean) => {
    const mr = rec.current; rec.current = null;
    if (!mr || mr.state === "inactive") return;
    mr.onstop = () => { const b = new Blob(chunks.current, { type: mr.mimeType || "audio/webm" }); chunks.current = []; if (send) void handleBlob(b); };
    mr.stop();
  };

  const stop = useCallback(() => {
    active.current = false;
    if (timer.current) clearInterval(timer.current); timer.current = null;
    stopRecorder(false); vad.current.reset(); cancelSpeech();
    stream.current?.getTracks().forEach((tr) => tr.stop()); stream.current = null;
    void ctx.current?.close().catch(() => {}); ctx.current = null;
    setPhase("off");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cancelSpeech]);

  const start = useCallback(async () => {
    if (active.current) return;
    setError(null);
    if (!supported) { setError(t(L.current, "vUnsupported")); return; }
    try {
      const cfg = await api.voiceConfig();
      if (!cfg.stt) { setError(t(L.current, "vNotConfigured")); return; }
    } catch { setError(t(L.current, "vNetwork")); return; }
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (e: any) {
      setError(e?.name === "NotFoundError" || e?.name === "OverconstrainedError" ? t(L.current, "vNoDevice") : t(L.current, "vNoMic"));
      return;
    }
    const AC = window.AudioContext || (window as any).webkitAudioContext;
    ctx.current = new AC();
    const an = ctx.current.createAnalyser(); an.fftSize = 1024;
    ctx.current.createMediaStreamSource(stream.current).connect(an);
    const buf = new Uint8Array(an.fftSize);
    active.current = true; fails.current = 0; vad.current.reset(); setPhase("listening");
    stream.current.getAudioTracks()[0]?.addEventListener("ended", () => { setError(t(L.current, "vNetwork")); stop(); });
    timer.current = setInterval(() => {
      if (busyRef.current && !speaking.current && !vad.current.recording) return;     // Genie is working: don't capture
      an.getByteTimeDomainData(buf);
      const ev = vad.current.push(rms(buf), performance.now(), speaking.current);
      if (ev === "start") startRecorder();
      else if (ev === "confirm") { if (speaking.current) cancelSpeech(); setPhase("hearing"); }     // barge-in
      else if (ev === "discard") stopRecorder(false);
      else if (ev === "end") stopRecorder(true);
    }, 50);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [supported, stop, cancelSpeech]);

  const toggleMute = useCallback(() => {
    mutedRef.current = !mutedRef.current; setMuted(mutedRef.current);
    if (mutedRef.current) { cancelSpeech(); if (active.current) setPhase("listening"); }
  }, [cancelSpeech]);

  useEffect(() => () => stop(), [stop]);
  return { phase, muted, error, supported, active: phase !== "off", start, stop, toggleMute, speak, clearError: () => setError(null) };
}
export type VoiceApi = ReturnType<typeof useVoice>;
