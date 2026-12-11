// The knight at the campfire, at the top of the Quest tab. The three.js world (knightWorld.ts, the only
// module that imports three) is loaded lazily here, so the page's own chunk stays small and three is its
// own chunk, precached by the service worker. The pose comes from knightPose (victory once per event,
// rest in the evening, else on the road); the armour and props from the server's game.knight.
// - Reduced motion (prefers-reduced-motion, followed live) draws one still frame.
// - The scene pauses (a still frame, no loop) while the page is hidden or the scene is off screen.
// - Without WebGL, if the chunk can't load, or if the context is lost, an SVG knight and fire show instead.
// - A victory is written to localStorage taskly.questSeen once it has played (~3 s on screen).
import { useEffect, useRef, useState } from "react";
import type { Game } from "./api";
import { addSeen, captionFor, parseSeen, poseFor, type Pose } from "./knightPose";
import type { World, WorldState } from "./knightWorld";

const SEEN = "taskly.questSeen";
const VICTORY_MS = 3200;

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

type Props = { game: Game; now: Date };

export function KnightScene({ game, now }: Props) {
  const [seen, setSeen] = useState(readSeen);
  const { pose, event } = poseFor(game, now, seen);
  const caption = captionFor(pose);
  const reduced = useReducedMotion();
  const [pageVisible, setPageVisible] = useState(() => !document.hidden);
  const [onScreen, setOnScreen] = useState(true);
  const [failed, setFailed] = useState(false);
  const [ready, setReady] = useState(false);
  const frameRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const worldRef = useRef<World | null>(null);

  const state: WorldState = {
    pose, event, armor: game.knight.armor, props: game.knight.props, still: reduced || !pageVisible || !onScreen,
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

  // Tell the world what changed (pose, the victory's event, armour, props, still). A new event with the
  // pose still victory (a cleared day, then a boss) plays the raise again.
  const propsKey = state.props.join("|");
  useEffect(() => {
    if (ready) worldRef.current?.update(stateRef.current);
  }, [ready, pose, event, state.armor, propsKey, state.still]);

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
      ? new IntersectionObserver((entries) => setOnScreen(entries.some((e) => e.isIntersecting)))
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

  // A victory counts as played after ~3 s with the scene drawn (the world ready, or the fallback shown)
  // and in view; then the knight settles.
  useEffect(() => {
    if (pose !== "victory" || !event || !pageVisible || !onScreen || !(ready || failed)) return;
    const timer = window.setTimeout(() => {
      const next = addSeen(readSeen(), event);
      try {
        localStorage.setItem(SEEN, JSON.stringify(next));
      } catch {
        // storage full or blocked: it plays again next time, which is harmless
      }
      setSeen(next);
    }, VICTORY_MS);
    return () => window.clearTimeout(timer);
  }, [pose, event, pageVisible, onScreen, ready, failed]);

  return (
    <figure className="knight">
      <div ref={frameRef} className="knight-slot" data-slot="knight">
        {failed
          ? <KnightFallback pose={pose} />
          : <canvas ref={canvasRef} className="knight-canvas" role="img" aria-label={`The knight: ${caption}`} />}
      </div>
      <figcaption className="knight-caption">{caption}</figcaption>
    </figure>
  );
}

// Without WebGL: a simple knight by the fire, the same pose in spirit.
function KnightFallback({ pose }: { pose: Pose }) {
  const sitting = pose === "rest";
  const y = sitting ? 10 : 0; // sitting puts him lower
  return (
    <svg className="knight-fallback" viewBox="0 0 160 90" role="img" aria-label={`The knight: ${captionFor(pose)}`}>
      <ellipse cx="96" cy="80" rx="34" ry="6" fill="var(--quest-fire)" opacity="0.25" />
      <rect x="84" y="74" width="26" height="4" rx="2" fill="#5a3a22" transform="rotate(-12 97 76)" />
      <rect x="84" y="74" width="26" height="4" rx="2" fill="#3b2a1e" transform="rotate(12 97 76)" />
      <path d="M97 50 C104 60 108 66 104 74 L90 74 C86 66 91 60 97 50 Z" fill="var(--quest-fire)" />
      <path d="M97 60 C101 65 102 69 100 74 L94 74 C92 69 94 65 97 60 Z" fill="#ffd27a" />
      <g transform={`translate(0 ${y})`} fill="#c3c9d2">
        {sitting
          ? <path d="M48 66 h20 v6 h-14 v10 h-6 Z" fill="#3c3a46" />
          : <path d="M50 64 h6 v18 h-6 Z M60 64 h6 v18 h-6 Z" fill="#3c3a46" />}
        <rect x="47" y="40" width="22" height="26" rx="4" />
        <circle cx="58" cy="32" r="8" />
        <rect x="52" y="31" width="12" height="2" fill="#15171d" />
        <ellipse cx="46" cy="54" rx="7" ry="9" fill="#2f4c7c" />
        {pose === "victory"
          ? <path d="M68 42 L76 26 L78 27 L71 43 Z M74 28 L82 6 L84 7 L77 29 Z" />
          : <path d="M68 44 L74 58 L72 59 L66 45 Z M73 56 L86 74 L84 75 L71 57 Z" />}
      </g>
    </svg>
  );
}
