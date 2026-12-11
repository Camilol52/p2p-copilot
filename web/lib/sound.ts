// Interface sounds, synthesized with Web Audio: no files, nothing to download, very quiet by design.
import { getSettings } from "./settings";

export type Sound = "tap" | "on" | "off" | "day" | "night" | "open" | "close" | "success" | "error" | "rise" | "fall" | "notify" | "send" | "receive";

type Note = { f: number; to?: number; at?: number; dur: number; gain: number; type?: OscillatorType };
const SOUNDS: Record<Sound, Note[]> = {
  tap: [{ f: 620, to: 460, dur: 0.05, gain: 0.3 }],
  on: [{ f: 587, dur: 0.09, gain: 0.26 }, { f: 880, at: 0.06, dur: 0.13, gain: 0.24 }],
  off: [{ f: 784, dur: 0.09, gain: 0.24 }, { f: 523, at: 0.06, dur: 0.13, gain: 0.24 }],
  day: [{ f: 523, dur: 0.3, gain: 0.2 }, { f: 784, at: 0.09, dur: 0.32, gain: 0.18 }, { f: 1047, at: 0.18, dur: 0.45, gain: 0.15 }],
  night: [{ f: 659, dur: 0.3, gain: 0.2 }, { f: 494, at: 0.1, dur: 0.35, gain: 0.2 }, { f: 330, at: 0.2, dur: 0.55, gain: 0.2 }],
  open: [{ f: 320, to: 520, dur: 0.16, gain: 0.2 }],
  close: [{ f: 500, to: 310, dur: 0.14, gain: 0.18 }],
  success: [{ f: 523, dur: 0.14, gain: 0.24 }, { f: 659, at: 0.08, dur: 0.16, gain: 0.24 }, { f: 784, at: 0.16, dur: 0.32, gain: 0.24 }],
  error: [{ f: 247, dur: 0.15, gain: 0.3, type: "triangle" }, { f: 196, at: 0.12, dur: 0.24, gain: 0.3, type: "triangle" }],
  rise: [{ f: 330, to: 660, dur: 0.42, gain: 0.15 }, { f: 880, at: 0.34, dur: 0.28, gain: 0.1 }],
  fall: [{ f: 620, to: 330, dur: 0.42, gain: 0.15 }],
  notify: [{ f: 880, dur: 0.32, gain: 0.18 }, { f: 1320, at: 0.02, dur: 0.24, gain: 0.06 }],
  send: [{ f: 440, to: 700, dur: 0.1, gain: 0.22 }],
  receive: [{ f: 659, dur: 0.13, gain: 0.2 }, { f: 988, at: 0.09, dur: 0.28, gain: 0.17 }],
};

let ctx: AudioContext | null = null;
const last: Partial<Record<Sound, number>> = {};

export function play(name: Sound) {
  const { sound, volume } = getSettings();
  if (!sound || volume <= 0 || typeof window === "undefined" || document.hidden) return;
  const now = performance.now();
  if (now - (last[name] ?? -1e9) < (name === "tap" ? 50 : 400)) return; // never machine-gun the same sound
  // Browsers only allow audio after the person has interacted with the page.
  if (!ctx && !(navigator.userActivation?.hasBeenActive ?? true)) return;
  last[name] = now;
  try {
    ctx ??= new AudioContext();
    if (ctx.state === "suspended") void ctx.resume();
    const t0 = ctx.currentTime + 0.005;
    const soft = ctx.createBiquadFilter();
    soft.type = "lowpass"; soft.frequency.value = 2600;
    const master = ctx.createGain();
    master.gain.value = volume * 0.5;
    soft.connect(master).connect(ctx.destination);
    let end = 0;
    for (const n of SOUNDS[name]) {
      const o = ctx.createOscillator(), g = ctx.createGain(), s = t0 + (n.at ?? 0);
      o.type = n.type ?? "sine";
      o.frequency.setValueAtTime(n.f, s);
      if (n.to) o.frequency.exponentialRampToValueAtTime(n.to, s + n.dur);
      g.gain.setValueAtTime(0.0001, s);
      g.gain.exponentialRampToValueAtTime(n.gain, s + Math.min(0.015, n.dur / 4));
      g.gain.exponentialRampToValueAtTime(0.0001, s + n.dur);
      o.connect(g).connect(soft);
      o.start(s); o.stop(s + n.dur + 0.02);
      end = Math.max(end, (n.at ?? 0) + n.dur);
    }
    window.setTimeout(() => { soft.disconnect(); master.disconnect(); }, (end + 0.3) * 1000);
  } catch {} // no audio device: the interface works the same in silence
}

/** One listener gives every control a soft tap. A control can choose another sound with data-sound, or "none". */
export function listenToTaps() {
  const onClick = (e: MouseEvent) => {
    const el = (e.target as Element | null)?.closest?.("button, a[href], summary, select, input[type=checkbox]") as HTMLElement | null;
    if (!el || (el as HTMLButtonElement).disabled) return;
    const s = el.dataset.sound ?? "tap";
    if (s !== "none") play(s as Sound);
  };
  document.addEventListener("click", onClick, true);
  return () => document.removeEventListener("click", onClick, true);
}
