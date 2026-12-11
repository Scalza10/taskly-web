// Which tasks are today's quests or an active boss, for the tags and the button on Today, the List and
// the Board (QuestChip.tsx), and the queue changes that put a task on the day or take it off. Read from
// the game as the Quest screen draws it, unsent changes included (gameView.applyGameQueue).
import type { Game } from "./api";
import { localDay } from "./due";
import type { TaskChange } from "./store";

export type QuestMarks = {
  quests: Map<string, "open" | "done">; // by task id, in the day's order
  bosses: Set<string>; // task ids
  day: string | null; // the day whose quests can be changed; null: none can (it's closed, or there's no copy of today yet)
};

export function questMarks(game: Game | undefined, now: Date): QuestMarks {
  const marks: QuestMarks = { quests: new Map(), bosses: new Set(), day: null };
  if (!game) return marks;
  for (const boss of game.bosses) if (boss.status === "active" && boss.task_id) marks.bosses.add(boss.task_id);
  if (game.today !== localDay(now)) return marks; // past midnight, before the first sync: the quests are yesterday's
  for (const { task_id, outcome } of game.day.quests) {
    if (task_id && (outcome === null || outcome === "done")) marks.quests.set(task_id, outcome ?? "open");
  }
  if (!game.day.closed) marks.day = game.today;
  return marks;
}

// area: the area it counts for (null: none); left out, a quest already there keeps its own.
export function questChange(day: string, taskId: string, planned: boolean, area?: string | null): TaskChange {
  const path = `/api/game/days/${day}/quests/${taskId}`;
  if (!planned) return { method: "DELETE", path };
  return area === undefined ? { method: "PUT", path } : { method: "PUT", path, body: { area_id: area } };
}
