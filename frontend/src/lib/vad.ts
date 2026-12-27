/** Tiny energy-based voice-activity detector driving utterance capture and barge-in. Pure + unit-tested. */
export interface VadOpts { threshold: number; speakingThreshold: number; minVoicedMs: number; silenceMs: number; maxMs: number; abortMs: number }
export const DEFAULT_VAD: VadOpts = { threshold: 0.03, speakingThreshold: 0.09, minVoicedMs: 250, silenceMs: 900, maxMs: 30000, abortMs: 350 };
export type VadEvent = "start" | "confirm" | "discard" | "end" | null;

export class Vad {
  recording = false; confirmed = false;
  private voiced = 0; private startedAt = 0; private lastVoiceAt = 0; private lastTick = 0;
  constructor(private o: VadOpts = DEFAULT_VAD) {}
  reset() { this.recording = false; this.confirmed = false; this.voiced = 0; }
  /** level: 0..1 RMS. speaking: Genie is currently talking (needs louder, sustained input => barge-in). */
  push(level: number, now: number, speaking: boolean): VadEvent {
    const voice = level > (speaking ? this.o.speakingThreshold : this.o.threshold);
    const dt = this.lastTick ? now - this.lastTick : 0;
    this.lastTick = now;
    if (!this.recording) {
      if (!voice) return null;
      this.recording = true; this.confirmed = false; this.voiced = 0; this.startedAt = now; this.lastVoiceAt = now;
      return "start";
    }
    if (voice) { this.voiced += dt; this.lastVoiceAt = now; }
    if (!this.confirmed) {
      if (this.voiced >= this.o.minVoicedMs) { this.confirmed = true; return "confirm"; }
      if (now - this.lastVoiceAt > this.o.abortMs) { this.reset(); return "discard"; }
      return null;
    }
    if (now - this.lastVoiceAt >= this.o.silenceMs || now - this.startedAt >= this.o.maxMs) { this.reset(); return "end"; }
    return null;
  }
}

export const rms = (samples: Uint8Array): number => {
  let sum = 0;
  for (let i = 0; i < samples.length; i++) { const v = (samples[i] - 128) / 128; sum += v * v; }
  return Math.sqrt(sum / (samples.length || 1));
};
