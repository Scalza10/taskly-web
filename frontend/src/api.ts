// Talks to the FastAPI backend. JSON in and out; errors become ApiError with the HTTP status.

// new → progress (in progress) → done. done is status === "done", kept for older pages and agents.
export type Status = "new" | "progress" | "done";

export type Task = {
  id: string; list_id: string; title: string; status: Status; done: boolean;
  due_date: string | null; // a calendar day, "2026-10-17" (see due.ts)
  due_time: string | null; due_zone: string | null; // "15:00" in "America/New_York", with the date, or both null
  notes: string | null; // plain text (see notes.ts); null, never "", when there are none
  repeat: string | null; // how it repeats from its due date, like "FREQ=WEEKLY;BYDAY=MO" (see repeat.ts)
  starred: boolean; // shared by the list; open starred tasks sort above all others
  checklist: ChecklistItem[]; // steps ticked off one by one, [] for none (see checklist.ts)
  created_by: string | null; done_by: string | null; created_at: string; updated_at: string;
  pending?: boolean; // only on this device: a change not sent yet
};
export type ChecklistItem = { id: string; text: string; done: boolean };
export type TaskList = { id: string; name: string; owner: string | null; role: "owner" | "member"; members: string[]; tasks: Task[] };
export type ListInfo = Omit<TaskList, "tasks">; // what creating, renaming or adding a member answers
export type Snapshot = { me: string; lists: TaskList[] };

export type Me = { username: string };

// GET /api/game?today=YYYY-MM-DD: the Quest's state, field for field as game.state makes it.
export type Level = { level: number; into: number; need: number };
export type Weekday = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";
export type StoredReward = { id: string; level: number; area: string | null; text: string; claimed_on: string | null };
export type GameReward = StoredReward & { unlocked: boolean }; // state.rewards adds whether its level is reached
export type GameSettings = {
  nudges: "off" | "light" | "normal" | "eager";
  quiet_hours: { start: string; end: string } | null;
  season: { name: string; theme: string } | null;
  rest_days: Weekday[];
  encounters_per_day: number;
  debrief_at: string; // "20:00"
  rewards: StoredReward[];
};
export type AreaPeriod = { quests_done: number; xp: number };
export type GameArea = Level & {
  id: string; name: string; emoji: string; tone: string | null; xp: number; roman: string;
  week: AreaPeriod; month: AreaPeriod; year: AreaPeriod;
};
export type QuestOutcome = "done" | "carried" | "rescheduled" | "dropped" | "lapsed";
export type DayQuest = {
  id: number; task_id: string | null; title: string; area_id: string | null; kind: "quest" | "bonus";
  outcome: QuestOutcome | null; done_by: number | null; carried_from: number | null;
  status: Status | null; list_id: string | null; // the task's; null when the task is gone
};
export type GameDay = {
  id: number; day: string; verdict: "open" | "cleared" | "rested"; cleared: boolean; closed: boolean;
  planned?: boolean; // missing in copies from before the camp
  closed_by: "user" | "auto" | null; summary: string | null; quests: DayQuest[];
};
export type WaitingQuest = { id: number; task_id: string; title: string; area_id: string | null; day: string };
export type Boss = {
  id: string; task_id?: string | null; title: string; area_id: string; status: "active" | "defeated" | "retired";
  hp: number; max_hp: number; started_on: string; ended_at: string | null;
  fell?: boolean; // the view's: its task is done here, and the server hasn't answered yet (gameView)
};
export type Tracker = {
  id: string; name: string; area: string | null; unit: "count" | "minutes" | "reps" | "pages" | "yesno";
  direction: "at_least" | "at_most"; target: number; period: "day" | "week"; week_days: number | null;
  archived: boolean; today_total: number; week_total: number; week_met: boolean; day_hit: boolean;
};
export type Encounter = {
  id: string; day: string; area_id: string | null; title: string; url: string; kind: "advance" | "explore";
  minutes: number; why: string | null; state: "offered" | "taken" | "done" | "skipped" | "expired";
  feedback: -1 | 1 | null;
};
export type EncounterFeedback = { title: string; kind: "advance" | "explore"; area_id: string | null; feedback: -1 | 1 };
export type Game = {
  today: string;
  time_zone: string | null;
  daily_quest_count: number;
  settings: GameSettings;
  hero: Level & { xp: number; roman: string };
  areas: GameArea[];
  compound: { cleared_days: number; value: number; label: string };
  streak: { streak: number; best: number; shields: number };
  day: GameDay;
  waiting: WaitingQuest[];
  bosses: Boss[];
  trophies: Boss[];
  trackers: Tracker[];
  encounters: Encounter[];
  feedback: EncounterFeedback[];
  rewards: GameReward[];
  recent_days: { day: string; verdict: "open" | "cleared" | "rested"; summary: string | null }[];
  knight: { armor: "leather" | "chain" | "scale" | "plate" | "gilded"; props: string[]; pose: "idle" | "victory" | "rest" };
};

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const detail = await response.json().then((json) => json?.detail, () => undefined);
    const message = typeof detail === "string" ? detail : `${method} ${path} failed (${response.status})`;
    throw new ApiError(response.status, message);
  }
  return (response.status === 204 ? null : await response.json()) as T;
}
