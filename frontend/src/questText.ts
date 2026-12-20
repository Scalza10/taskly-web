// The Quest screen's words, pure. There is no "x of N left" anywhere: a day is cleared, in
// progress or rested, never counted down.
import type { GameArea, Tracker } from "./api";
import type { Verdict } from "./gameRules";
import { isWebAddress } from "./notes";

// "💼 Work": an area's name with its emoji, when it has one.
export const areaLabel = (area: Pick<GameArea, "name" | "emoji">) => `${area.emoji ? `${area.emoji} ` : ""}${area.name}`;

// An encounter's link, by the notes' rule (notes.ts): http or https only, so an encounter can't make a
// javascript: link. Anything else gets no link.
export function encounterHref(url: string): string | undefined {
  return isWebAddress(url) ? url : undefined;
}

// "Level XIV": the game's levels are shown in Roman numerals (the server sends them as roman).
export function levelLine(level: number, roman: string): string {
  return `Level ${roman || level}`;
}

const VERDICTS: Record<Verdict, string> = { cleared: "Cleared ✅", open: "In progress", rested: "Rested 🔥" };

export function verdictText(verdict: Verdict): string {
  return VERDICTS[verdict];
}

// The chip over the day's quests: "Cleared" only once the server has cleared (and paid) the day. Every
// quest done on a day not cleared yet (one nobody planned, or not begun) is "All done": it pays when it's
// planned, when its date comes or when it's closed.
export function dayVerdictText(day: { verdict: Verdict; cleared: boolean }): string {
  return day.verdict === "cleared" && !day.cleared ? "All done" : VERDICTS[day.verdict];
}

// "10 pages", "1 page", "30 min", "3" (a count or a yes/no is just the number).
const UNITS: Record<Tracker["unit"], [string, string] | null> = {
  count: null, yesno: null, minutes: ["min", "min"], reps: ["rep", "reps"], pages: ["page", "pages"],
};

function amount(n: number, unit: Tracker["unit"]): string {
  const words = UNITS[unit];
  return words ? `${n} ${n === 1 ? words[0] : words[1]}` : `${n}`;
}

// "At least 10 pages a day, 5 days a week", "At most 30 min a day".
export function trackerGoal(tracker: Tracker): string {
  const direction = tracker.direction === "at_most" ? "At most" : "At least";
  const days = tracker.period === "day" && tracker.week_days ? `, ${tracker.week_days} days a week` : "";
  return `${direction} ${amount(tracker.target, tracker.unit)} a ${tracker.period}${days}`;
}

// What's logged so far, in the tracker's own period: "4 pages today", "22 min this week".
export function trackerSoFar(tracker: Tracker): string {
  return tracker.period === "week"
    ? `${amount(tracker.week_total, tracker.unit)} this week`
    : `${amount(tracker.today_total, tracker.unit)} today`;
}

// "minutes", "how many": what a form asks for an amount of.
export function howMuch(unit: Tracker["unit"]): string {
  return unit === "count" || unit === "yesno" ? "how many" : `how many ${unit}`;
}

// From debrief_at ("20:00") on, by the device's clock: "at most" trackers are reported when the day closes then.
export function afterDebrief(now: Date, debriefAt: string): boolean {
  const clock = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  return clock >= debriefAt;
}
