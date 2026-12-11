// What the Quest screen's forms work out, pure: which tasks to offer as a quest or a boss, which areas can
// take a boss, what closing the day sends, and the reward list. The forms: AddQuest, CloseDay, BossForm,
// TrackerForm, AreasEditor, EncounterForm, RewardsEditor and GameSettingsForm.
import type { Game, GameArea, GameReward, StoredReward, Task, TaskList, Tracker } from "./api";
import { addDays } from "./due";
import { searchTasks } from "./search";

export const AREA_PRESETS: { emoji: string; name: string }[] = [
  { emoji: "💼", name: "Work" }, { emoji: "💪", name: "Body" }, { emoji: "🧠", name: "Mind" }, { emoji: "💰", name: "Money" },
  { emoji: "🏠", name: "Home" }, { emoji: "❤️", name: "People" }, { emoji: "🎨", name: "Fun" },
];

// The presets not used yet, by name.
export function presetsLeft(areas: Pick<GameArea, "name">[]): typeof AREA_PRESETS {
  const used = new Set(areas.map((a) => a.name.toLowerCase()));
  return AREA_PRESETS.filter((p) => !used.has(p.name.toLowerCase()));
}

export type Choice = { task: Task; list: TaskList };
const CHOICES_MAX = 6;

// The open tasks to offer for what's typed (all of them when nothing is): starred first, then by due day,
// then in their lists' order; a few, as typing narrows them down.
function choices(lists: TaskList[], typed: string, fits: (task: Task) => boolean): Choice[] {
  const found = typed.trim() ? searchTasks(lists, typed) : lists.map((list) => ({ list, tasks: list.tasks }));
  const all = found.flatMap(({ list, tasks }) => tasks.filter((t) => t.status !== "done" && fits(t)).map((task) => ({ task, list })));
  const day = ({ task }: Choice) => task.due_date ?? "9999";
  return all
    .sort((a, b) => Number(b.task.starred) - Number(a.task.starred) || (day(a) < day(b) ? -1 : day(a) > day(b) ? 1 : 0))
    .slice(0, CHOICES_MAX);
}

export function questChoices(lists: TaskList[], game: Game, typed: string): Choice[] {
  const planned = new Set(game.day.quests.map((q) => q.task_id));
  return choices(lists, typed, (t) => !planned.has(t.id));
}

// A repeating task has no end, so it can't be a boss; one that is already isn't offered again.
export function bossChoices(lists: TaskList[], game: Game, typed: string): Choice[] {
  const bosses = new Set(game.bosses.map((b) => b.task_id));
  return choices(lists, typed, (t) => !t.repeat && !bosses.has(t.id));
}

// An area has one active boss at a time.
export function freeAreas(game: Game): GameArea[] {
  const taken = new Set(game.bosses.filter((b) => b.status === "active").map((b) => b.area_id));
  return game.areas.filter((a) => !taken.has(a.id));
}

// The quests closing the day has to decide: not done, carried or dropped yet.
export function undecided(game: Game): { task_id: string; title: string }[] {
  return game.day.quests.flatMap((q) => (q.outcome === null && q.task_id ? [{ task_id: q.task_id, title: q.title }] : []));
}

export type Fate = { outcome: "carry" | "reschedule" | "drop"; date: string };

// Until picked otherwise a quest goes on tomorrow's day; "another day" starts with the one after.
export function defaultFate(day: string): Fate {
  return { outcome: "carry", date: addDays(day, 2) };
}

export function closeBody(game: Game, fates: Record<string, Fate>, amounts: Record<string, string>, summary: string) {
  return {
    resolutions: undecided(game).map(({ task_id }) => {
      const { outcome, date } = fates[task_id] ?? defaultFate(game.day.day);
      return outcome === "reschedule" ? { task_id, outcome, date } : { task_id, outcome };
    }),
    trackers: Object.entries(amounts).flatMap(([tracker_id, typed]) => {
      const amount = wholeNumber(typed);
      return amount ? [{ tracker_id, amount }] : [];
    }),
    summary: summary.trim() || null,
  };
}

// "At most" trackers are told when the day closes; the rest are logged as they happen.
export function toReport(game: Game): Tracker[] {
  return game.trackers.filter((t) => !t.archived && t.direction === "at_most");
}

// A number typed in a field; undefined when it isn't a whole one above 0.
export function wholeNumber(typed: string): number | undefined {
  const n = Number(typed);
  return typed.trim() !== "" && Number.isInteger(n) && n > 0 ? n : undefined;
}

// The server names a tracker's area; the form needs its id. "" for none (or one removed since).
export function trackerAreaId(tracker: Tracker, areas: GameArea[]): string {
  return areas.find((a) => a.name === tracker.area)?.id ?? "";
}

type NewReward = Pick<StoredReward, "level" | "area" | "text">;

// All the rewards as the server takes them: it replaces the list, and keeps the claims of the ones that stay.
export function rewardsBody(rewards: GameReward[], change: { remove?: string; add?: NewReward }): { rewards: NewReward[] } {
  const kept = rewards.filter((r) => r.id !== change.remove).map(({ level, area, text }) => ({ level, area, text }));
  return { rewards: change.add ? [...kept, change.add] : kept };
}
