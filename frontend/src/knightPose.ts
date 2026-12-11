// The knight's pose on the Quest tab, pure (KnightScene draws it). The server sends game.knight.pose by
// the day alone; the page refines it by the device's clock and by what this device has already played:
// - victory, once per event: "day:<date>" when today is cleared, "boss:<id>" for a boss defeated today;
// - rest when the day is closed or the clock reaches settings.debrief_at, cleared or not (never sad);
// - idle (on the road) otherwise.
import type { Game } from "./api";
import { localDay } from "./due";
import { afterDebrief } from "./questText";

export type Pose = "idle" | "rest" | "victory";

// The victories today, in the order they play: the cleared day first, then today's bosses.
function victories(game: Game): string[] {
  const events: string[] = [];
  if (game.day.cleared) events.push(`day:${game.day.day}`);
  // The server's victory pose is the word that a boss fell today (or the day was cleared); the trophies
  // say which. Its "today" is the user's day; a trophy's moment read by the device's clock can fall on
  // another date near midnight, so with none dated today the latest trophy is named.
  if (game.knight.pose === "victory" && game.trophies.length > 0) {
    const today = game.trophies.filter((boss) => boss.ended_at && localDay(new Date(boss.ended_at)) === game.today);
    const fell = today.length > 0 ? today : game.day.cleared ? [] : [game.trophies[0]];
    for (const boss of fell) events.push(`boss:${boss.id}`);
  }
  return events;
}

export function poseFor(game: Game, now: Date, seen: string[]): { pose: Pose; event?: string } {
  const event = victories(game).find((e) => !seen.includes(e));
  if (event) return { pose: "victory", event };
  if (game.day.closed || afterDebrief(now, game.settings.debrief_at)) return { pose: "rest" };
  return { pose: "idle" };
}

// localStorage taskly.questSeen: the victory events already played on this device.
const KEEP = 50;

export function parseSeen(raw: string | null): string[] {
  if (!raw) return [];
  try {
    const value: unknown = JSON.parse(raw);
    return Array.isArray(value) ? value.filter((e): e is string => typeof e === "string") : [];
  } catch {
    return [];
  }
}

export function addSeen(seen: string[], event: string): string[] {
  return seen.includes(event) ? seen : [...seen, event].slice(-KEEP);
}

const CAPTIONS: Record<Pose, string> = { victory: "Victory!", rest: "Resting at the campfire", idle: "On the road" };

export function captionFor(pose: Pose): string {
  return CAPTIONS[pose];
}
