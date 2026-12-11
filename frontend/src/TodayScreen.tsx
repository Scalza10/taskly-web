// The Today screen: from every list, today's quests, what's starred (whatever its date), what's overdue, what's due
// today (timed ones in time order) and what's in progress, then what was finished today, crossed out until midnight (today.ts). The
// rows are the List screen's, with their list's name, all in one list so a row that changes section
// (a time passes, someone starts it) keeps an open editor. The add bar (AddTask.tsx) adds a task due
// today, unless another day is picked, to the list picked next to it (remembered on this device; no
// picker with only one list).
import { ChevronDown } from "lucide-react";
import { useState } from "react";
import { AddTask } from "./AddTask";
import type { TaskList } from "./api";
import { Empty } from "./Chrome";
import { localDay } from "./due";
import { pickList, savedList, savedTodayList, saveTodayList } from "./pickList";
import type { QuestMarks } from "./questMarks";
import { todayHeadline } from "./stages";
import { StatusLine } from "./StatusLine";
import { TaskItem } from "./TaskItem";
import { todayView, type Today } from "./today";
import type { Enqueue, Local } from "./useLocal";
import { useWide } from "./useWide";

type Props = { lists: TaskList[]; marks: QuestMarks; local: Local; enqueue: Enqueue; onFocus: (taskId: string, listId: string) => void };

const SECTIONS: [keyof Today, string][] = [["quests", "Today's quests"], ["starred", "Starred"], ["overdue", "Overdue"], ["today", "Today"], ["progress", "In progress"], ["done", "Done today"]];

export function TodayScreen({ lists, marks, local, enqueue, onFocus }: Props) {
  const wide = useWide();
  const [picked, setPicked] = useState(savedTodayList);
  // Worked out on every draw (each sync redraws, at least every 30 s), as on the List screen.
  const now = new Date();
  const view = todayView(lists, now, [...marks.quests.keys()]);
  const open = view.quests.length + view.starred.length + view.overdue.length + view.today.length + view.progress.length;
  const target = pickList(lists, picked, savedList());
  const sections = SECTIONS.filter(([key]) => view[key].length > 0);

  function pick(id: string) {
    setPicked(id);
    saveTodayList(id);
  }

  const status = <StatusLine local={local} />;
  if (lists.length === 0) {
    return (
      <div className="screen list-screen today-screen">
        <h1 className="headline">No lists yet.</h1>
        <Empty>Make one on the List screen.</Empty>
        {wide ? status : <div className="list-footer">{status}</div>}
      </div>
    );
  }

  return (
    <div className="screen list-screen today-screen">
      <h1 className="headline">{todayHeadline(open)}</h1>
      <AddTask listId={target} label="new task, due today" placeholder="What's for today?" defaultDay={localDay(now)}
        now={now} wide={wide} enqueue={enqueue} picker={lists.length > 1 && target && (
          <label className="select">
            <select aria-label="add to list" value={target} onChange={(e) => pick(e.target.value)}>
              {lists.map((list) => <option key={list.id} value={list.id}>{list.name}</option>)}
            </select>
            <ChevronDown size={14} strokeWidth={2.5} aria-hidden="true" />
          </label>
        )} />
      {sections.length > 0 ? (
        <ul className="tasks">
          {sections.flatMap(([key, label]) => [
            <li key={`section-${key}`} className="today-heading">
              <h2 className="found-list">
                {label}
                <span className="count">{view[key].length}</span>
              </h2>
            </li>,
            ...view[key].map(({ task, list }) => (
              <TaskItem key={task.id} task={task} listName={list.name} now={now} marks={marks} enqueue={enqueue} onFocus={(id) => onFocus(id, list.id)} />
            )),
          ])}
        </ul>
      ) : (
        <Empty>Nothing due today. Today's quests and what's starred, overdue, due today or in progress in any list shows here.</Empty>
      )}
      {wide ? status : <div className="list-footer">{status}</div>}
    </div>
  );
}
