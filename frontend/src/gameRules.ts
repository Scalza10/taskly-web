// The Quest's rules, pure: no network, no clock. taskly/game_rules.py works them out the same way;
// both are tested on game.cases.json.

export const DAY_HERO_XP = 10;
export const DAY_AREA_XP = 5;
export const TRACKER_WEEK_XP = 15;
export const ENCOUNTER_XP = 5;
export const ENCOUNTERS_PER_DAY_MAX = 2;
export const SHIELDS_MAX = 2;
export const HERO_CLASSES = ["knight", "mage", "archer", "druid", "necromancer", "monk"] as const;
export type HeroClass = (typeof HERO_CLASSES)[number];
// What a class's camp gains every 5 levels (campScene.ts draws the knight's), and the chapter that comes with it,
// from level 1 and then every 5 levels.
export const PROPS: Record<HeroClass, string[]> = {
  knight: ["tent", "cooking pot", "banner", "treasure chest", "horse", "oath stone", "war drum", "forge", "keep", "dragon skull"],
  mage: ["floating candles", "cauldron", "lectern", "crystal ball", "owl", "rune circle", "flying books", "alchemy bench", "orrery", "dragon hatchling"],
  archer: ["leaf shelter", "kettle", "target", "lanterns", "fox", "moon gate", "harp", "bow rack", "tree hall", "white stag"],
  druid: ["flower meadow", "cooking pot", "beehive", "glowing runes", "bear cub", "spring", "butterflies", "totem", "floating stones", "waking tree"],
  necromancer: ["grave candles", "raven", "skeleton", "soul lanterns", "skeleton cat", "ghosts", "bone throne", "skeleton band", "rift", "bone dragon"],
  monk: ["paper lanterns", "training dummy", "temple bell", "koi pond", "panda", "cherry tree", "censer", "cranes", "waterfall", "cloud dragon"],
};
const CHAPTER_NAMES: Record<HeroClass, string[]> = {
  knight: ["On the road", "Made camp", "Squire", "Knight-errant", "Champion", "Outrider", "Oathkeeper", "Gilded Captain", "Forgemaster", "Castellan", "Dragonslayer"],
  mage: ["First Page", "Candlelighter", "Apprentice", "Scholar", "Adept", "Owlkeeper", "Runebinder", "Archmage", "Alchemist", "Stargazer", "Dragonkeeper"],
  archer: ["Wayfarer", "Hidden Camp", "Scout", "Keen Eye", "Nightwatch", "Foxfriend", "Gatekeeper", "Silverleaf", "Bowyer", "Treewarden", "Stagfriend"],
  druid: ["Seedling", "Bloomcaller", "Grovekeeper", "Beekeeper", "Stonewaker", "Bearfriend", "Springkeeper", "Archdruid", "Wildshaper", "Sunkeeper", "Treewaker"],
  necromancer: ["Gravedigger", "Candlelit", "Acolyte", "Bonecaller", "Soulbinder", "Catfriend", "Ghostfriend", "Bone Lord", "Bandleader", "Riftopener", "Dragonraiser"],
  monk: ["Novice", "Lanternlit", "Disciple", "Bellringer", "Koikeeper", "Pandafriend", "Blossom", "Master", "Cranedancer", "Stillwater", "Cloud Dragon"],
};
const CHAPTER_LEVELS = [1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50];

const LEVEL_FIRST_COST = 30;
const LEVEL_COST_STEP = 15;
const BOSS_BASE_XP = 20;
const BOSS_STEP_XP = 5;
const BOSS_MAX_XP = 100;
const COMPOUND_RATE = 1.01;
const SHIELD_EVERY = 7;
const MISSES_TO_BREAK = 2;
const LEVELS_PER_PROP = 5;
const ARMOR_TIERS: [number, string][] = [
  [35, "gilded"],
  [10, "plate"],
  [1, "leather"],
];
const ROARING_STREAK = 7;
const ROARING_LEVEL = 20;
const ROMAN_DIGITS: [number, string][] = [
  [1000, "M"], [900, "CM"], [500, "D"], [400, "CD"], [100, "C"], [90, "XC"],
  [50, "L"], [40, "XL"], [10, "X"], [9, "IX"], [5, "V"], [4, "IV"], [1, "I"],
];
const DAY_MS = 86_400_000;

export type Fire = "embers" | "steady" | "roaring";
export type Verdict = "cleared" | "open" | "rested";
export type Award = [string | null, string, number];

// Level 1 costs 30 XP, and each next level 15 more than the one before.
export function levelFor(xp: number): { level: number; into: number; need: number } {
  let level = 1;
  let need = LEVEL_FIRST_COST;
  let left = Math.max(xp, 0);
  while (left >= need) {
    left -= need;
    level += 1;
    need += LEVEL_COST_STEP;
  }
  return { level, into: left, need };
}

// Standard numerals; from 4000 on, more leading Ms.
export function roman(n: number): string {
  let out = "";
  for (const [value, digits] of ROMAN_DIGITS) {
    out += digits.repeat(Math.floor(n / value));
    n %= value;
  }
  return out;
}

export const compound = (cleared: number): number => COMPOUND_RATE ** cleared;

export const compoundLabel = (cleared: number): string => `×${compound(cleared).toFixed(2)}`;

// cleared: every quest done (and there is one); open: one still undecided; else rested. Bonus ones don't count.
export function dayVerdict(quests: { kind: string; outcome: string | null }[]): Verdict {
  const outcomes = quests.filter((q) => q.kind === "quest").map((q) => q.outcome);
  if (outcomes.some((o) => o === null)) return "open";
  if (outcomes.length > 0 && outcomes.every((o) => o === "done")) return "cleared";
  return "rested";
}

export function dayAwards(dayId: number, doneAreas: (string | null)[]): Award[] {
  const awards: Award[] = [[null, `day:${dayId}`, DAY_HERO_XP]];
  const areas = [...new Set(doneAreas.filter((a): a is string => a !== null))].sort();
  for (const area of areas) awards.push([area, `day:${dayId}:${area}`, DAY_AREA_XP]);
  return awards;
}

export type BossDifficulty = "easy" | "medium" | "hard";
export const BOSS_DIFFICULTIES: [BossDifficulty, string][] = [
  ["easy", "Easy · 0.5× XP"],
  ["medium", "Medium · 1× XP"],
  ["hard", "Hard · 1.5× XP"],
];

export function isBossDifficulty(value: string): value is BossDifficulty {
  return value === "easy" || value === "medium" || value === "hard";
}

export function bossXp(steps: number, difficulty: BossDifficulty = "medium"): number {
  const base = Math.min(BOSS_MAX_XP, BOSS_BASE_XP + BOSS_STEP_XP * steps);
  if (difficulty === "easy") return Math.ceil(base / 2);
  if (difficulty === "medium") return base;
  if (difficulty === "hard") return Math.ceil(base * 1.5);
  throw new Error("difficulty must be easy, medium or hard");
}

// "2026-W50": the ISO week (Monday first; the week with the year's first Thursday is week 1).
export function isoWeek(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  const weekday = (date.getUTCDay() + 6) % 7;
  date.setUTCDate(date.getUTCDate() - weekday + 3); // this week's Thursday decides the year
  const year = date.getUTCFullYear();
  const yearStart = Date.UTC(year, 0, 1);
  const week = Math.floor((date.getTime() - yearStart) / DAY_MS / 7) + 1;
  return `${year}-W${String(week).padStart(2, "0")}`;
}

export function trackerDayHit(direction: string, target: number, total: number, closed: boolean): boolean {
  const t = Math.max(total, 0);
  if (direction === "at_least") return t >= target;
  return closed && t <= target;
}

export interface TrackerRule {
  direction: string;
  target: number;
  period: string;
  week_days: number;
}

export function trackerWeekMet(tracker: TrackerRule, days: { total: number; closed: boolean }[]): boolean {
  if (tracker.period === "day") {
    const hits = days.filter((d) => trackerDayHit(tracker.direction, tracker.target, d.total, d.closed)).length;
    return hits >= tracker.week_days;
  }
  const total = days.reduce((sum, d) => sum + Math.max(d.total, 0), 0);
  if (tracker.direction === "at_least") return total >= tracker.target;
  return days.some((d) => d.closed) && total <= tracker.target;
}

// Cleared days in a row, today's too once it is cleared (an open today is never a miss). One miss is
// forgiven; a second in a row ends the run unless a shield (one earned per 7 cleared days, at most
// SHIELDS_MAX) covers it. Rest weekdays (0 = Monday) don't count against it. The walk starts at the first
// cleared day: the days before it change nothing.
export function streak(
  days: { day: string; cleared: boolean }[],
  today: string,
  restWeekdays: number[],
): { streak: number; best: number; shields: number } {
  const cleared = new Set(days.filter((d) => d.cleared && d.day <= today).map((d) => d.day));
  let run = 0;
  let best = 0;
  let shields = 0;
  let misses = 0;
  if (cleared.size > 0) {
    const first = [...cleared].sort()[0];
    const end = Date.parse(`${today}T00:00:00Z`);
    for (let t = Date.parse(`${first}T00:00:00Z`); t <= end; t += DAY_MS) {
      const day = new Date(t);
      if (cleared.has(day.toISOString().slice(0, 10))) {
        run += 1;
        if (run % SHIELD_EVERY === 0) shields = Math.min(SHIELDS_MAX, shields + 1);
        misses = 0;
      } else if (t < end && !restWeekdays.includes((day.getUTCDay() + 6) % 7)) {
        misses += 1;
        if (misses >= MISSES_TO_BREAK) {
          if (shields > 0) {
            shields -= 1;
          } else {
            run = 0;
            shields = 0;
          }
          misses = 0;
        }
      }
      best = Math.max(best, run);
    }
  }
  return { streak: run, best, shields };
}

export function armorTier(level: number): string {
  return (ARMOR_TIERS.find(([from]) => level >= from) ?? ARMOR_TIERS[ARMOR_TIERS.length - 1])[1];
}

// One camp prop per 5 levels, until the list is used up. A class the page doesn't know is the knight.
export const props = (level: number, cls: HeroClass = "knight"): string[] =>
  (PROPS[cls] ?? PROPS.knight).slice(0, Math.floor(level / LEVELS_PER_PROP));

export function chapter(level: number, cls: HeroClass = "knight"): string {
  const names = CHAPTER_NAMES[cls] ?? CHAPTER_NAMES.knight;
  return names[Math.max(0, CHAPTER_LEVELS.filter((from) => level >= from).length - 1)];
}

// The campfire: roaring on the day a boss fell; else embers after a broken streak; else roaring in a long
// streak or for a champion; else steady.
export function fireSize(level: number, streak: number, best: number, bossToday: boolean): Fire {
  if (bossToday) return "roaring";
  if (streak === 0 && best > 0) return "embers";
  return streak >= ROARING_STREAK || level >= ROARING_LEVEL ? "roaring" : "steady";
}
