// The task being typed in an add bar (AddTask.tsx): its title and, from the section that opens under
// the bar, its due date (and repeat), notes and checklist; and the POST /api/tasks body it makes.
// due undefined: the screen's own (today on Today and the List's "Due today", else none); null: none
// picked ("No due date"). Only what was given goes in the body, so a plain task is sent as before.
import type { DueInput } from "./due";

export type DraftStep = { id: string; text: string };
export type Draft = { title: string; due: DueInput | null | undefined; notes: string; steps: DraftStep[] };

export function emptyDraft(): Draft {
  return { title: "", due: undefined, notes: "", steps: [] };
}

// The section stays open while anything is in it, so clearing the title keeps notes typed there.
export function draftOpen(draft: Draft): boolean {
  return draft.title.trim() !== "" || draft.due !== undefined || draft.notes.trim() !== "" || draft.steps.length > 0;
}

// The due date it gets: the one picked, else the screen's day (no time, no repeat).
export function draftDue(draft: Draft, defaultDay: string | null): DueInput | null {
  if (draft.due !== undefined) return draft.due;
  return defaultDay ? { date: defaultDay, time: null, repeat: null } : null;
}

type Where = { id: string; listId: string; defaultDay: string | null; zone: string };

// A time is kept with this device's zone, as when it's set on a task (TaskItem.pickDue).
export function newTaskBody(draft: Draft, { id, listId, defaultDay, zone }: Where): Record<string, unknown> {
  const due = draftDue(draft, defaultDay);
  const notes = draft.notes.trim();
  return {
    id, list_id: listId, title: draft.title.trim(),
    ...(due && { due_date: due.date }),
    ...(due?.time && { due_time: due.time, due_zone: zone }),
    ...(due?.repeat && { repeat: due.repeat }),
    ...(notes && { notes }),
    ...(draft.steps.length > 0 && { checklist: draft.steps.map(({ id: stepId, text }) => ({ id: stepId, text, done: false })) }),
  };
}
