// The knight at his camp, at the top of the Quest tab. The three.js world (knightWorld.ts) is loaded lazily
// here, so the page's own chunk stays small and three is its own chunk, precached by the service worker. The
// camp follows the level, the fire the streak (gameRules), and celebrations.ts says what he celebrates: the
// finished day or a fallen boss, once each, with a chip and the XP earned over the canvas.
// - Reduced motion (prefers-reduced-motion, followed live) draws one still frame.
// - The scene pauses (a still frame, no loop) while the page is hidden or the scene is off screen.
// - Without WebGL, if the chunk can't load, or if the context is lost, an SVG camp shows instead.
// - A celebration waits until at least half the scene is in view and no dialog is over it, and is written to
//   localStorage taskly.questSeen once it has played; cut short, it plays again from its start.
import { Swords } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Game } from "./api";
import { addSeen, bossFellToday, type Celebration, CELEBRATION_MS, celebrationFor, parseSeen } from "./celebrations";
import { chapter, fireSize } from "./gameRules";
import type { World, WorldState } from "./knightWorld";

const SEEN = "taskly.questSeen";
const HALF = 0.5;

function readSeen(): string[] {
  try {
    return parseSeen(localStorage.getItem(SEEN));
  } catch {
    return [];
  }
}

function useReducedMotion(): boolean {
  const query = "(prefers-reduced-motion: reduce)";
  const [reduced, setReduced] = useState(() => typeof matchMedia === "function" && matchMedia(query).matches);
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const list = matchMedia(query);
    const changed = () => setReduced(list.matches);
    changed();
    list.addEventListener("change", changed);
    return () => list.removeEventListener("change", changed);
  }, []);
  return reduced;
}

// covered: a dialog is open over the page.
export function KnightScene({ game, covered }: { game: Game; covered: boolean }) {
  const [seen, setSeen] = useState(readSeen);
  const celebration = celebrationFor(game, seen);
  const { level } = game.hero;
  const camp = `Level ${level} · ${chapter(level)}`;
  const reduced = useReducedMotion();
  const [pageVisible, setPageVisible] = useState(() => !document.hidden);
  const [onScreen, setOnScreen] = useState(true);
  const [inView, setInView] = useState(true); // half of it, enough to celebrate
  const [failed, setFailed] = useState(false);
  const [ready, setReady] = useState(false);
  const frameRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const worldRef = useRef<World | null>(null);

  const playing = celebration && pageVisible && inView && !covered && (ready || failed) ? celebration : null;
  // A day cleared here counts in the streak before the server says so.
  const streak = Math.max(game.streak.streak, game.day.cleared ? 1 : 0);
  const state: WorldState = {
    level, fire: fireSize(level, streak, game.streak.best, bossFellToday(game)),
    act: playing?.kind ?? null, event: playing?.event, still: reduced || !pageVisible || !onScreen,
  };
  const stateRef = useRef(state);
  stateRef.current = state;

  // Load the world once; free it all on unmount.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let cancelled = false;
    const lost = (e: Event) => {
      e.preventDefault();
      setFailed(true);
    };
    canvas.addEventListener("webglcontextlost", lost);
    (async () => {
      try {
        const { createWorld } = await import("./knightWorld");
        if (cancelled) return;
        worldRef.current = createWorld(canvas, stateRef.current);
        setReady(true);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
      // The listener goes first: dispose() loses the context on purpose.
      canvas.removeEventListener("webglcontextlost", lost);
      worldRef.current?.dispose();
      worldRef.current = null;
    };
  }, []);

  // A failed world frees what it had, so a lost context leaves nothing running.
  useEffect(() => {
    if (!failed) return;
    worldRef.current?.dispose();
    worldRef.current = null;
  }, [failed]);

  // Tell the world what changed. A new event plays from its start, over one still playing.
  useEffect(() => {
    if (ready) worldRef.current?.update(stateRef.current);
  }, [ready, state.level, state.fire, state.act, state.event, state.still]);

  // Pause while the page is hidden.
  useEffect(() => {
    const changed = () => setPageVisible(!document.hidden);
    document.addEventListener("visibilitychange", changed);
    return () => document.removeEventListener("visibilitychange", changed);
  }, []);

  // Pause while the scene is scrolled off screen; redraw at the new size when it's resized.
  useEffect(() => {
    const frame = frameRef.current;
    if (!frame) return;
    const io = typeof IntersectionObserver === "function"
      ? new IntersectionObserver((entries) => {
        const latest = entries[entries.length - 1];
        setOnScreen(latest.isIntersecting);
        setInView(latest.intersectionRatio >= HALF);
      }, { threshold: [0, HALF] })
      : undefined;
    io?.observe(frame);
    // The world sizes itself to the canvas (device pixel ratio capped at 2) as it draws; a still
    // world draws again only when told, so a resize asks for a frame.
    const ro = typeof ResizeObserver === "function" ? new ResizeObserver(() => worldRef.current?.update(stateRef.current)) : undefined;
    ro?.observe(frame);
    return () => {
      io?.disconnect();
      ro?.disconnect();
    };
  }, []);

  // A celebration counts as played once its time has passed with the scene drawn (the world ready, or the
  // fallback shown) and in view; then he goes back to the fire. What it settles is read at the end: a day
  // finished while a boss was being celebrated goes with it.
  const settles = useRef<string[]>([]);
  settles.current = celebration?.settles ?? [];
  const event = playing?.event;
  const kind = playing?.kind;
  useEffect(() => {
    if (!event || !kind) return;
    const timer = window.setTimeout(() => {
      const next = addSeen(readSeen(), settles.current);
      try {
        localStorage.setItem(SEEN, JSON.stringify(next));
      } catch {
        // storage full or blocked: it plays again next time, which is harmless
      }
      setSeen(next);
    }, CELEBRATION_MS[kind]);
    return () => window.clearTimeout(timer);
  }, [event, kind]);

  const label = `The knight at his camp. ${camp}`;
  return (
    <figure className={`knight${playing ? " celebrating" : ""}`} ref={frameRef} data-slot="knight">
      {failed ? <CampDrawing level={level} label={label} /> : <canvas ref={canvasRef} className="knight-canvas" role="img" aria-label={label} />}
      <figcaption className="knight-chip knight-camp">{camp}</figcaption>
      <div role="status">{playing && <Won key={playing.event} celebration={playing} />}</div>
    </figure>
  );
}

function Won({ celebration: { kind, xp } }: { celebration: Celebration }) {
  return (
    <div className={`knight-won ${kind}`}>
      <span className="knight-chip knight-title">
        {kind === "boss" ? <Swords size={18} aria-hidden="true" /> : <span className="knight-dot" />}
        {kind === "boss" ? "Boss defeated" : "Day complete"}
      </span>
      <span className="knight-chip knight-xp">+{xp} XP</span>
    </div>
  );
}

// Without WebGL: the same camp, drawn flat.
function CampDrawing({ level, label }: { level: number; label: string }) {
  const helmed = level >= 10;
  return (
    <svg className="knight-canvas" viewBox="0 0 960 540" preserveAspectRatio="xMidYMid slice" role="img" aria-label={label}>
      <defs>
        <linearGradient id="camp-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#15112a" /><stop offset="0.6" stopColor="#2a2040" /><stop offset="1" stopColor="#5a3446" /></linearGradient>
        <radialGradient id="camp-glow"><stop offset="0" stopColor="#ff9a4a" stopOpacity="0.55" /><stop offset="1" stopColor="#ff7a2e" stopOpacity="0" /></radialGradient>
      </defs>
      <rect width="960" height="260" fill="url(#camp-sky)" />
      <circle cx="760" cy="82" r="18" fill="#efe4cc" />
      <path d="M0 238 90 204 170 224 260 190 360 220 450 198 540 226 640 194 740 216 840 188 960 212V262H0Z" fill="#2b2339" />
      <rect y="250" width="960" height="290" fill="#120f18" />
      <ellipse cx="520" cy="414" rx="340" ry="112" fill="url(#camp-glow)" />
      {level >= 5 && <><path d="M110 384 205 262V384Z" fill="#5e4c38" /><path d="M205 262 300 384H205Z" fill="#8f7656" /></>}
      {level >= 15 && <><path d="M782 444V236" stroke="#4a3020" strokeWidth="5" /><path d="M784 242 852 248 842 268 852 290 784 286Z" fill="#9c2f28" /></>}
      <rect x="148" y="372" width="94" height="30" rx="15" fill="#4f5c3f" />
      <path d="M262 444V352M248 350H276M262 346V326" stroke="#8c9cb4" strokeWidth="7" />
      <rect x="276" y="394" width="140" height="24" rx="4" fill="#3e2619" />
      <path d="M482 404 520 270 560 404Z" fill="#d9481f" />
      <path d="M496 404 524 300 546 404Z" fill="#ff9436" />
      <path d="M507 404 520 342 533 404Z" fill="#fff0b0" />
      <path d="M362 398 412 392 416 440" fill="none" stroke="#3d2c24" strokeWidth="20" />
      <path d="M320 302H372L376 394H318Z" fill={helmed ? "#5d6470" : "#5c2a1c"} />
      <path d="M356 302H372L376 394H360Z" fill={helmed ? "#aab3c0" : "#b05a32"} />
      <path d="M366 312 396 350 434 344" fill="none" stroke="#8a3e24" strokeWidth="15" />
      <rect x="328" y="256" width="38" height="38" fill="#e0a070" />
      <path d={helmed ? "M324 278 325 252 346 242 368 252 369 270Z" : "M326 268 328 254 346 248 366 254 368 262 332 272Z"} fill={helmed ? "#8a93a0" : "#2e1c14"} />
      <circle cx="284" cy="424" r="34" fill="#5e2818" stroke="#3e1a10" strokeWidth="6" />
      <circle cx="284" cy="424" r="9" fill="#c9a24a" />
    </svg>
  );
}
