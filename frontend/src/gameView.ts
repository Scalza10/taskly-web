// The Quest as the screen shows it: the last game from the server with the unsent changes applied on top
// (tracker +1s, encounter taps, quests added and taken off, quests and bosses that follow the tasks in the view). Pure: no network, no clock.
import type { Boss, Game, Snapshot, Task } from "./api";
import { progress } from "./checklist";
import { localDay } from "./due";
import { dayVerdict, isoWeek, trackerDayHit } from "./gameRules";
import type { QueuedChange, TaskChange } from "./store";
import type { Connection } from "./view";

const TRACKERS = "/api/trackers/";
const ENCOUNTERS = "/api/encounters/";
const TASKS = "/api/tasks/";
const QUEST = /^\/api\/game\/days\/([^/]+)\/quests\/([^/]+)$/; // questMarks.questChange

type Encounter = Game["encounters"][number];
type EncounterBody = { state?: Encounter["state"]; feedback?: Encounter["feedback"] };

// +1 (or any amount) on a tracker; the id makes a resend harmless.
export function trackerLog(trackerId: string, amount: number, now = new Date()): TaskChange {
  return { method: "POST", path: `${TRACKERS}${trackerId}/logs`, body: { id: crypto.randomUUID(), amount, day: localDay(now) } };
}

export function encounterChange(id: string, change: EncounterBody): TaskChange {
  return { method: "PATCH", path: `${ENCOUNTERS}${id}`, body: { ...change } };
}

// Whether the page should tell the server the device's time zone: only when the game has none (one set by an
// agent or the user is never changed from here), only online, and only once per page load.
export function needsZone(game: Game | undefined, connection: Connection, sent: boolean): boolean {
  return !!game && game.time_zone === null && connection === "online" && !sent;
}

export function applyGameQueue(game: Game, queue: QueuedChange[], view: Snapshot): Game {
  const out: Game = structuredClone(game);
  const week = isoWeek(game.today);
  const userClosed = out.day.closed && out.day.closed_by === "user";

  const tasks = new Map<string, Task>();
  for (const list of view.lists) for (const task of list.tasks) tasks.set(task.id, task);
  const finished = new Set<string>(); // finished by a change earlier in the queue

  for (const change of queue) {
    const planned = QUEST.exec(change.path);
    if (planned) {
      const [, day, id] = planned;
      const index = out.day.quests.findIndex((x) => x.task_id === id);
      const task = tasks.get(id);
      if (day !== game.today || out.day.closed) continue;
      out.day.planned = true; // the server counts both as planning the day
      if (change.method === "DELETE" && index >= 0 && out.day.quests[index].outcome === null) out.day.quests.splice(index, 1);
      const area = (change.body as { area_id?: string | null } | undefined)?.area_id;
      // As on the server: a day already cleared has paid its areas, so they stay.
      if (change.method === "PUT" && index >= 0 && area !== undefined && !out.day.cleared) out.day.quests[index].area_id = area;
      if (change.method === "PUT" && index < 0 && task) {
        out.day.quests.push({
          id: -1 - out.day.quests.length, task_id: id, title: task.title, area_id: area ?? null, kind: out.day.cleared ? "bonus" : "quest",
          outcome: null, done_by: null, carried_from: null, status: task.status, list_id: task.list_id,
        });
      }
    } else if (change.path.startsWith(TASKS)) {
      const id = change.path.slice(TASKS.length);
      const body = change.body as { status?: string; done?: boolean } | undefined;
      if (change.method === "PATCH" && (body?.status === "done" || body?.done)) finished.add(id);
      // As the server does: the open quest of a deleted task leaves the day.
      if (change.method !== "DELETE" || out.day.closed) continue;
      for (const x of out.day.quests) if (x.task_id === id && finished.has(id)) x.outcome ??= "done";
      out.day.quests = out.day.quests.filter((x) => x.task_id !== id || x.outcome !== null);
    } else if (change.method === "POST" && change.path.startsWith(TRACKERS) && change.path.endsWith("/logs")) {
      const tracker = out.trackers.find((t) => t.id === change.path.slice(TRACKERS.length, -"/logs".length));
      const body = change.body as { amount?: number; day?: string } | undefined;
      if (!tracker || !body || typeof body.amount !== "number" || typeof body.day !== "string") continue;
      if (body.day === game.today) tracker.today_total += body.amount;
      if (isoWeek(body.day) === week) tracker.week_total += body.amount;
    } else if (change.method === "PATCH" && change.path.startsWith(ENCOUNTERS)) {
      const encounter = out.encounters.find((e) => e.id === change.path.slice(ENCOUNTERS.length));
      const body = change.body as EncounterBody | undefined;
      if (!encounter || !body) continue;
      if (body.state !== undefined) encounter.state = body.state;
      if ("feedback" in body) encounter.feedback = body.feedback ?? null;
    }
  }
  // The server never shows a total below 0.
  for (const tracker of out.trackers) {
    tracker.today_total = Math.max(tracker.today_total, 0);
    tracker.week_total = Math.max(tracker.week_total, 0);
  }
  // day_hit follows the tracker's own totals; week_met is the server's to pay, so it stays.
  const queued = new Set(queue.flatMap((c) => (c.path.startsWith(TRACKERS) ? [c.path.slice(TRACKERS.length, -"/logs".length)] : [])));
  for (const tracker of out.trackers) {
    if (queued.has(tracker.id)) tracker.day_hit = trackerDayHit(tracker.direction, tracker.target, tracker.today_total, userClosed);
  }

  for (const quest of out.day.quests) {
    const task = quest.task_id ? tasks.get(quest.task_id) : undefined;
    if (!task) continue;
    quest.status = task.status;
    if (task.status === "done" && quest.outcome === null) quest.outcome = "done";
  }
  out.day.verdict = dayVerdict(out.day.quests);
  // A day the server cleared is never un-cleared; one nobody planned yet isn't cleared, there or here.
  if (out.day.verdict === "cleared" && out.day.planned !== false) out.day.cleared = true;

  out.bosses = out.bosses.map((boss: Boss) => {
    const task = boss.status === "active" && boss.task_id ? tasks.get(boss.task_id) : undefined;
    if (!task) return boss;
    const { done, total } = progress(task.checklist);
    return { ...boss, hp: total - done, max_hp: total, fell: task.status === "done" };
  });
  return out;
}
