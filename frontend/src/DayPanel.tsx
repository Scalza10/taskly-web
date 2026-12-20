// The Quest screen's day: today's quests (each a task: ticking one finishes the task, as everywhere,
// through stages.statusChange), then the bonus ones, the day's verdict in words (never a count of what's
// left) and, once closed, its summary. The × takes an undecided quest off the day; its task stays. Below them
// the quests that lapsed earlier this week and still wait. "Add quest" opens AddQuest.tsx, an open quest's
// area is picked on its row (until the day clears, which pays the areas), and "Close the day" opens
// CloseDay.tsx.
import { Check, MoonStar, Plus, X } from "lucide-react";
import { useState } from "react";
import { AddQuest } from "./AddQuest";
import type { DayQuest, Game, Task, TaskList, WaitingQuest } from "./api";
import { Empty } from "./Chrome";
import { CloseDay } from "./CloseDay";
import { localDay } from "./due";
import { areaLabel, areaOptions, Select } from "./QuestFields";
import { questChange } from "./questMarks";
import { afterDebrief, dayVerdictText } from "./questText";
import { stage, statusChange } from "./stages";
import type { Enqueue } from "./useLocal";

type Props = { game: Game; tasks: Map<string, Task>; lists: TaskList[]; enqueue: Enqueue; now: Date; online: boolean };

const OUTCOMES: Record<string, string> = { carried: "Carried", rescheduled: "Rescheduled", dropped: "Dropped", lapsed: "Lapsed" };

export function DayPanel({ game, tasks, lists, enqueue, now, online }: Props) {
  const [panel, setPanel] = useState<"add" | "close" | null>(null);
  const { day } = game;
  // Past midnight, before the first sync, the copy is still yesterday's: it only shows.
  const editable = !day.closed && game.today === localDay(now);
  const planned = new Set(day.quests.map((q) => q.task_id));
  const waiting = game.waiting.filter((q) => !planned.has(q.task_id)); // one just put on today isn't waiting
  const quests = day.quests.filter((q) => q.kind === "quest");
  const bonus = day.quests.filter((q) => q.kind === "bonus");
  const areaOf = (id: string | null) => game.areas.find((a) => a.id === id);
  const listName = (id: string | null) => lists.find((l) => l.id === id)?.name;

  function row(quest: DayQuest | WaitingQuest, outcome: DayQuest["outcome"], kind?: "bonus") {
    const task = quest.task_id ? tasks.get(quest.task_id) : undefined;
    const done = outcome === "done" || task?.status === "done";
    // A quest decided another way (carried, dropped…) or whose task is gone can't be ticked from here.
    const tickable = !!task && !done && (outcome === null || outcome === "lapsed");
    const area = areaOf(quest.area_id);
    const pickArea = editable && !day.cleared && game.areas.length > 0 && !!task && (outcome === null || outcome === "done");
    return (
      <li key={`${quest.id}`} className={`quest-row ${done ? "done" : ""} ${task?.pending ? "pending" : ""}`.trim()}>
        <button type="button" className="check" role="checkbox" aria-checked={done} aria-label={`done: ${quest.title}`}
                disabled={!tickable} onClick={() => task && void enqueue(statusChange(task, "done")!)}>
          {done && <Check size={13} strokeWidth={3.5} aria-hidden="true" />}
        </button>
        <span className="quest-title">{quest.title}</span>
        <span className="quest-meta">
          {pickArea ? (
            <span className="area-pick">
              <Select label={`area of "${quest.title}"`} value={area?.id ?? ""} options={areaOptions(game.areas)}
                onChange={(id) => void enqueue(questChange(day.day, task.id, true, id || null))} />
            </span>
          ) : area && <span className="area-tag" title={area.name}>{areaLabel(area)}</span>}
          {kind === "bonus" && <span className="chip">Bonus</span>}
          {!done && task?.status === "progress" && <span className="chip chip-progress">{stage("progress").label}</span>}
          {outcome && outcome !== "done" && OUTCOMES[outcome] && <span className="chip">{OUTCOMES[outcome]}</span>}
          {!task && <span className="chip">Task gone</span>}
          {task && listName(task.list_id) && <span className="list-tag">{listName(task.list_id)}</span>}
        </span>
        {task && !done && outcome === null && !day.closed && (
          <button type="button" className="delete" aria-label={`take "${quest.title}" off today's quests`} title="Take off today's quests"
                  onClick={() => void enqueue(questChange(day.day, task.id, false))}>
            <X aria-hidden="true" />
          </button>
        )}
        {task && !done && outcome === "lapsed" && editable && (
          <button type="button" className="action" aria-label={`add "${quest.title}" to today's quests`}
                  onClick={() => void enqueue(questChange(day.day, task.id, true, area?.id ?? null))}>Today</button>
        )}
      </li>
    );
  }

  return (
    <section className="card quest-card day-panel" aria-labelledby="quest-day">
      <div className="quest-card-head">
        <h2 id="quest-day">Today's quests</h2>
        {quests.length > 0 && <span className={`chip verdict verdict-${day.verdict === "cleared" && !day.cleared ? "done" : day.verdict}`}>{dayVerdictText(day)}</span>}
      </div>
      {quests.length > 0 ? (
        <ul className="quest-rows">{quests.map((q) => row(q, q.outcome))}</ul>
      ) : (
        <Empty>
          {day.closed ? "The day is closed." : `Nothing planned for today yet. Pick about ${game.daily_quest_count} things you can finish: add them here, or tap the crossed swords on a task.`}
        </Empty>
      )}
      {bonus.length > 0 && <ul className="quest-rows">{bonus.map((q) => row(q, q.outcome, "bonus"))}</ul>}
      {day.closed && day.summary && <p className="day-summary">{day.summary}</p>}
      {editable && panel === "add" && <AddQuest game={game} lists={lists} enqueue={enqueue} onClose={() => setPanel(null)} />}
      {editable && panel === "close" && <CloseDay game={game} tasks={tasks} onClose={() => setPanel(null)} />}
      {editable && panel === null && (
        <div className="form-actions">
          <button type="button" className="action" onClick={() => setPanel("add")}><Plus size={15} aria-hidden="true" /> Add quest</button>
          <button type="button" className={afterDebrief(now, game.settings.debrief_at) ? "action due-now" : "action"} disabled={!online}
                  title={online ? undefined : "Needs a connection"} onClick={() => setPanel("close")}>
            <MoonStar size={15} aria-hidden="true" /> Close the day
          </button>
        </div>
      )}
      {waiting.length > 0 && (
        <div className="waiting">
          <h3 className="quest-subhead">Still waiting</h3>
          <ul className="quest-rows">{waiting.map((q) => row(q, "lapsed"))}</ul>
        </div>
      )}
    </section>
  );
}
