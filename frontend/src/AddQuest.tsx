// Adding quests on the Quest screen: type a new one (it becomes a task on the list picked) or pick one of
// the open tasks, which typing narrows down. Either counts for the area picked. Queued like any task
// change, so it works offline. The form stays open for the next one.
import { useState, type FormEvent } from "react";
import type { Game, TaskList } from "./api";
import { pickList, savedList, savedTodayList, saveTodayList } from "./pickList";
import { questChoices } from "./questEdit";
import { areaOptions, Field, listOptions, Select, TaskChoices } from "./QuestFields";
import { questChange } from "./questMarks";
import type { Enqueue } from "./useLocal";

type Props = { game: Game; lists: TaskList[]; enqueue: Enqueue; onClose: () => void };

export function AddQuest({ game, lists, enqueue, onClose }: Props) {
  const [title, setTitle] = useState("");
  const [picked, setPicked] = useState(savedTodayList);
  const [area, setArea] = useState("");
  const { day } = game.day;
  const list = pickList(lists, picked, savedList());
  // An area removed meanwhile on another device would have the server refuse the quest.
  const areaId = game.areas.some((a) => a.id === area) ? area : null;

  async function add(event: FormEvent) {
    event.preventDefault();
    const text = title.trim();
    if (!text || !list) return;
    const id = crypto.randomUUID();
    setTitle("");
    await enqueue({ method: "POST", path: "/api/tasks", body: { id, list_id: list, title: text } });
    await enqueue(questChange(day, id, true, areaId));
  }

  return (
    <form className="quest-form" aria-label="add a quest" onSubmit={add} autoComplete="off">
      <Field label="New quest, or find a task">
        <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={500} placeholder="Something you can finish today" autoFocus />
      </Field>
      <div className="fields">
        {game.areas.length > 0 && <Field label="Counts for"><Select value={area} options={areaOptions(game.areas)} onChange={setArea} /></Field>}
        {lists.length > 1 && list && (
          <Field label="List for a new one">
            <Select value={list} options={listOptions(lists)} onChange={(id) => { setPicked(id); saveTodayList(id); }} />
          </Field>
        )}
      </div>
      {lists.length === 0 && <p className="hint">A quest is a task on a list: make a list on the List screen first.</p>}
      <div className="form-actions">
        <button type="submit" className="primary" disabled={!title.trim() || !list}>Add quest</button>
        <button type="button" className="text" onClick={onClose}>Done</button>
      </div>
      <TaskChoices choices={questChoices(lists, game, title)} showList={lists.length > 1} verb="make a quest of"
        onPick={({ task }) => { setTitle(""); void enqueue(questChange(day, task.id, true, areaId)); }} />
    </form>
  );
}
