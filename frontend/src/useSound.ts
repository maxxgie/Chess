let audioContext: AudioContext | null = null;
let unlocked = false;

function unlock(): void {
  if (unlocked || typeof window === "undefined") return;
  const resume = () => {
    unlocked = true;
    if (audioContext && audioContext.state === "suspended") void audioContext.resume().catch(() => {});
    window.removeEventListener("pointerdown", resume);
    window.removeEventListener("keydown", resume);
  };
  window.addEventListener("pointerdown", resume, { once: true });
  window.addEventListener("keydown", resume, { once: true });
}

function context(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  if (!audioContext) audioContext = new Ctor();
  if (audioContext.state === "suspended") {
    // Only create/resume after a gesture; before that the browser would warn.
    unlock();
    if (!unlocked) return null;
    void audioContext.resume().catch(() => {});
  }
  return audioContext;
}

unlock();

export function playTone(kind: "move" | "capture" | "check" | "castle" | "promote" | "result", enabled: boolean): void {
  if (!enabled) return;
  try {
    const ctx = context();
    if (!ctx || ctx.state !== "running") return;
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    const freq = kind === "capture" ? 180 : kind === "check" ? 760 : kind === "castle" ? 320 : kind === "promote" ? 660 : kind === "result" ? 240 : 260;
    osc.type = kind === "capture" ? "triangle" : "sine";
    osc.frequency.setValueAtTime(freq, now);
    if (kind === "capture") osc.frequency.exponentialRampToValueAtTime(90, now + 0.08);
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(0.045, now + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.11);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.12);
  } catch {
    // Audio is best-effort and must never affect move handling.
  }
}
