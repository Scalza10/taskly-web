// A task's checklist: the bar (how much is ticked, on the List, Today and the Board) and the editor,
// a row under a task on the List and Today like the notes: tick a step (which can move the task, see
// checklist.ts), click a step to rename it (Enter or leaving the field saves, Escape cancels), × removes
// it, and the field at the bottom adds one (Enter adds and stays, for typing several in a row).
import { Check, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { ChecklistItem, Task } from "./api";
import { CHECKLIST_MAX, ITEM_MAX, progress } from "./checklist";
import { checkChange } from "./stages";
import type { Enqueue } from "./useLocal";

export function ProgressBar({ items, className = "" }: { items: ChecklistItem[]; className?: string }) {
  const { done, total, percent } = progress(items);
  return (
    <span className={`progress ${percent === 100 ? "full" : ""} ${className}`.trim()}>
      <span className="progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done}
            aria-label={`${done} of ${total} steps done`}>
        <span className="progress-fill" style={{ width: `${percent}%` }} />
      </span>
      <span className="progress-count">{done}/{total}</span>
    </span>
  );
}

type Props = { task: Task; title: string; enqueue: Enqueue; onClose: () => void };

export function ChecklistEditor({ task, title, enqueue, onClose }: Props) {
  // The steps as this editor last sent them. Changes queued here but not yet back in task.checklist
  // would otherwise be lost by the next edit, which sends the whole list: so the task's list is taken
  // only when nothing from here is on its way (another device's change, after a sync).
  const [items, setItems] = useState(task.checklist);
  const sending = useRef(0);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [adding, setAdding] = useState("");
  const cancelled = useRef(false);
  const path = `/api/tasks/${task.id}`;

  useEffect(() => {
    if (sending.current === 0) setItems(task.checklist);
  }, [task.checklist]);

  async function send(change: Parameters<Enqueue>[0], next: ChecklistItem[]) {
    setItems(next);
    sending.current += 1;
    try {
      await enqueue(change);
    } finally {
      sending.current -= 1;
    }
  }

  const edit = (next: ChecklistItem[]) => void send({ method: "PATCH", path, body: { checklist: next } }, next);
  const tick = (item: ChecklistItem) =>
    void send(checkChange({ ...task, checklist: items }, item.id, !item.done),
      items.map((i) => (i.id === item.id ? { ...i, done: !i.done } : i)));

  function add(event: FormEvent) {
    event.preventDefault();
    const text = adding.trim();
    if (!text || items.length >= CHECKLIST_MAX) return;
    setAdding("");
    edit([...items, { id: crypto.randomUUID(), text, done: false }]);
  }

  function rename(item: ChecklistItem, text: string) {
    setRenaming(null);
    if (cancelled.current) {
      cancelled.current = false;
      return;
    }
    const trimmed = text.trim();
    if (trimmed && trimmed !== item.text) edit(items.map((i) => (i.id === item.id ? { ...i, text: trimmed } : i)));
  }

  function onRenameKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter") event.currentTarget.blur();
    if (event.key === "Escape") {
      event.stopPropagation(); // Escape here cancels the rename, not the editor
      cancelled.current = true;
      event.currentTarget.blur();
    }
  }

  return (
    <div className="checklist-editor" role="group" aria-label={`checklist of "${title}"`}
         onKeyDown={(e) => e.key === "Escape" && onClose()}>
      {items.length > 0 && <ProgressBar items={items} />}
      {items.length > 0 && (
        <ul className="checklist-items">
          {items.map((item) => (
            <li key={item.id} className={item.done ? "step done" : "step"}>
              <button type="button" className="check" role="checkbox" aria-checked={item.done} aria-label={`done: ${item.text}`}
                      onClick={() => tick(item)}>
                {item.done && <Check size={12} strokeWidth={3.5} aria-hidden="true" />}
              </button>
              {renaming === item.id ? (
                <input className="step-text" aria-label="step" defaultValue={item.text} maxLength={ITEM_MAX} autoFocus
                       onKeyDown={onRenameKey} onBlur={(e) => rename(item, e.currentTarget.value)} />
              ) : (
                <span className="step-text" onClick={() => setRenaming(item.id)}>{item.text}</span>
              )}
              <button type="button" className="delete" aria-label={`remove step "${item.text}"`}
                      onClick={() => edit(items.filter((i) => i.id !== item.id))}>
                <X size={16} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {items.length < CHECKLIST_MAX && (
        <form className="step-add" onSubmit={add}>
          <input aria-label="new step" placeholder={items.length ? "Add a step…" : "First step…"} value={adding}
                 onChange={(e) => setAdding(e.target.value)} maxLength={ITEM_MAX} autoFocus />
          <button type="submit" className="primary" disabled={!adding.trim()}>Add</button>
        </form>
      )}
      <div className="notes-actions">
        <button type="button" className="text" onClick={onClose}>Close</button>
        {items.length > 0 && <button type="button" className="text" onClick={() => edit([])}>Remove checklist</button>}
      </div>
    </div>
  );
}
