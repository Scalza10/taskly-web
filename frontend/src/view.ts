// What the screen shows: the last snapshot from the server with the unsent changes applied on
// top, sorted as the server sorts. Pure: easy to test, and the same answer every time.
import type { ChecklistItem, Snapshot, Status, Task, TaskList } from "./api";
import { checked, fresh, statusAfterCheck } from "./checklist";
import { dueMoment } from "./due";
import { nextDue } from "./repeat";
import type { QueuedChange, TaskChange } from "./store";

const TASKS = "/api/tasks";

export type Connection = "online" | "offline" | "trouble";

type DueBody = { due_date?: string | null; due_time?: string | null; due_zone?: string | null };
type NotesBody = { notes?: string | null };
type RepeatBody = { repeat?: string | null };
type StarBody = { starred?: boolean | null };
type ChecklistBody = { checklist?: ChecklistItem[] | null };
type CheckBody = { check?: { id: string; done: boolean } };
// What the page sends when it finishes a repeating task: the next one's id and the day it was finished.
type FinishBody = { next_id?: string; finished_on?: string };

export function applyQueue(snapshot: Snapshot, queue: QueuedChange[]): Snapshot {
  // A snapshot stored by the page before tasks had a status has only done; one from before due dates, times, notes, repeats,
  // stars or checklists has none.
  const lists = snapshot.lists.map((list) => ({
    ...list,
    tasks: list.tasks.map((task) => ({
      ...task, status: task.status ?? (task.done ? "done" : "new"),
      due_date: task.due_date ?? null, due_time: task.due_time ?? null, due_zone: task.due_zone ?? null,
      notes: task.notes ?? null, repeat: task.repeat ?? null, starred: task.starred ?? false, checklist: task.checklist ?? [],
    })),
  }));
  const find = (id: string) => {
    for (const list of lists) {
      const index = list.tasks.findIndex((task) => task.id === id);
      if (index >= 0) return { list, index };
    }
    return undefined;
  };

  for (const change of queue) {
    if (change.method === "POST" && change.path === TASKS) {
      const body = change.body as { id: string; list_id: string; title: string } & DueBody & NotesBody & RepeatBody & StarBody & ChecklistBody;
      const list = lists.find((l) => l.id === body.list_id);
      if (!list || find(body.id)) continue;
      list.tasks.push({
        id: body.id, list_id: body.list_id, title: body.title, status: "new", done: false,
        due_date: body.due_date ?? null, due_time: body.due_time ?? null, due_zone: body.due_zone ?? null,
        notes: body.notes || null, repeat: body.repeat || null, starred: body.starred ?? false,
        checklist: (body.checklist ?? []).map((item) => ({ ...item, done: item.done ?? false })),
        created_by: snapshot.me, done_by: null, created_at: change.queuedAt, updated_at: change.queuedAt, pending: true,
      });
      continue;
    }
    if (!change.path.startsWith(`${TASKS}/`)) continue;
    const found = find(change.path.slice(TASKS.length + 1));
    if (!found) continue;
    if (change.method === "DELETE") {
      found.list.tasks.splice(found.index, 1);
      continue;
    }
    const body = change.body as { title?: string; done?: boolean; status?: Status } & DueBody & NotesBody & RepeatBody & StarBody
      & ChecklistBody & CheckBody & FinishBody;
    const task = found.list.tasks[found.index];
    if (body.check) {
      // As the server does: a step that's gone (removed on another device) drops the whole change.
      const before = body.checklist !== undefined ? body.checklist ?? [] : task.checklist;
      if (!checked(before, body.check.id, body.check.done)) continue;
    }
    if (body.title !== undefined) task.title = body.title;
    if (body.starred != null) task.starred = body.starred; // null leaves it, as on the server
    if (body.notes !== undefined) task.notes = body.notes || null; // null or "" removes them, as on the server
    if (body.due_date !== undefined) {
      // As the server does: the date replaces the due date as a whole, its time too; null removes it.
      task.due_date = body.due_date;
      task.due_time = body.due_time ?? null;
      task.due_zone = body.due_zone ?? null;
    }
    if (body.repeat !== undefined) task.repeat = body.repeat || null;
    if (!task.due_date) task.repeat = null; // removing the due date stops the repeat
    if (body.checklist !== undefined) task.checklist = body.checklist ?? []; // null or [] removes it; never moves the status
    let ticked: Status | undefined;
    if (body.check) {
      const after = checked(task.checklist, body.check.id, body.check.done)!;
      ticked = statusAfterCheck(task.checklist, after, task.status);
      task.checklist = after;
    }
    const wasDone = task.status === "done";
    const status = nextStatus(task.status, body) ?? ticked; // a status sent with the tick wins
    if (status !== undefined) {
      task.status = status;
      task.done = status === "done";
      task.done_by = task.done ? snapshot.me : null;
    }
    if (!wasDone && task.done && task.repeat) {
      // As the server does: finishing a repeating task makes the next one, which takes the repeat
      // over. Shown only with the id and day this page sends; for an older page's change, the server
      // makes it with its own id, and it shows after the sync.
      const due = body.next_id && body.finished_on ? nextDue(task.repeat, task.due_date!, body.finished_on) : null;
      if (due && !find(body.next_id!)) {
        found.list.tasks.push({
          ...task, id: body.next_id!, status: "new", done: false, done_by: null, due_date: due, checklist: fresh(task.checklist),
          created_at: change.queuedAt, updated_at: change.queuedAt, pending: true,
        });
      }
      task.repeat = null;
    }
    task.updated_at = change.queuedAt; // as the server bumps it (the Today screen's "Done today" reads it)
    task.pending = true;
  }

  return { ...snapshot, lists: lists.map((list) => ({ ...list, tasks: sortTasks(list.tasks) })) };
}

// As the server applies a PATCH: status wins; done: true finishes; done: false reopens only a
// finished task (one in progress stays in progress). undefined: the status doesn't change.
function nextStatus(current: Status, body: { done?: boolean; status?: Status }): Status | undefined {
  if (body.status !== undefined) return body.status;
  if (body.done === true) return "done";
  if (body.done === false && current === "done") return "new";
  return undefined;
}

// "Clear done": a delete for each of the list's finished tasks.
export function clearDoneChanges(list: TaskList): TaskChange[] {
  return list.tasks.filter((task) => task.status === "done").map((task) => ({ method: "DELETE", path: `${TASKS}/${task.id}` }));
}

// As the server sorts: not done first; then the starred ones; then the ones with a due date, soonest
// first; then oldest first. Ties keep their order (the server's). A date alone counts as the end of
// that day: this device's day here, UTC's on the server, which has no zone (they differ only around midnight).
export function sortTasks(tasks: Task[]): Task[] {
  return tasks
    .map((task, index) => ({ task, index, due: dueMoment(task) }))
    .sort((a, b) =>
      Number(a.task.status === "done") - Number(b.task.status === "done") ||
      Number(b.task.starred) - Number(a.task.starred) ||
      Number(a.due === undefined) - Number(b.due === undefined) ||
      (a.due ?? 0) - (b.due ?? 0) ||
      a.task.created_at.localeCompare(b.task.created_at) ||
      a.index - b.index)
    .map(({ task }) => task);
}

export function syncedLabel(syncedAt: string | undefined, now: Date): string {
  if (!syncedAt) return "Not synced yet";
  const minutes = Math.floor((now.getTime() - new Date(syncedAt).getTime()) / 60_000);
  if (minutes < 1) return "Synced just now";
  if (minutes < 60) return `Synced ${minutes} min ago`;
  return `Synced at ${new Date(syncedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
}

export function statusText(connection: Connection, waiting: number, syncedAt: string | undefined, now: Date): string {
  const changes = waiting === 1 ? "1 change waiting" : `${waiting} changes waiting`;
  if (connection === "offline") return waiting ? `Offline · ${changes}` : "Offline";
  if (connection === "trouble") return waiting ? `Can't reach the server · ${changes}` : "Can't reach the server";
  if (waiting) return `Syncing · ${changes}`;
  return syncedLabel(syncedAt, now);
}
