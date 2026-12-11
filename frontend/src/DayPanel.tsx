// The Quest screen's day: today's quests (each a task: ticking one finishes the task, as everywhere,
// through stages.statusChange), then the bonus ones, the day's verdict in words (never a count of what's
// left) and, once closed, its summary. The × takes an undecided quest off the day; its task stays. Below them the quests that lapsed earlier this week and still wait.
import { Check, X } from "lucide-react";
import type { DayQuest, Game, Task, TaskList, WaitingQuest } from "./api";
import { Empty } from "./Chrome";
import { questChange } from "./questMarks";
import { verdictText } from "./questText";
import { stage, statusChange } from "./stages";
import type { Enqueue } from "./useLocal";

type Props = { game: Game; tasks: Map<string, Task>; lists: TaskList[]; enqueue: Enqueue };

const OUTCOMES: Record<string, string> = { carried: "Carried", rescheduled: "Rescheduled", dropped: "Dropped", lapsed: "Lapsed" };

export function DayPanel({ game, tasks, lists, enqueue }: Props) {
  const { day } = game;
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
    return (
      <li key={`${quest.id}`} className={`quest-row ${done ? "done" : ""} ${task?.pending ? "pending" : ""}`.trim()}>
        <button type="button" className="check" role="checkbox" aria-checked={done} aria-label={`done: ${quest.title}`}
                disabled={!tickable} onClick={() => task && void enqueue(statusChange(task, "done")!)}>
          {done && <Check size={13} strokeWidth={3.5} aria-hidden="true" />}
        </button>
        <span className="quest-title">{quest.title}</span>
        <span className="quest-meta">
          {area && <span className="area-tag" title={area.name}>{area.emoji ? `${area.emoji} ` : ""}{area.name}</span>}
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
      </li>
    );
  }

  return (
    <section className="card quest-card day-panel" aria-labelledby="quest-day">
      <div className="quest-card-head">
        <h2 id="quest-day">Today's quests</h2>
        {quests.length > 0 && <span className={`chip verdict verdict-${day.verdict}`}>{verdictText(day.verdict)}</span>}
      </div>
      {quests.length > 0 ? (
        <ul className="quest-rows">{quests.map((q) => row(q, q.outcome))}</ul>
      ) : (
        <Empty>Nothing planned for today yet. Ask Claude to plan your day, or tap the crossed swords on a task.</Empty>
      )}
      {bonus.length > 0 && <ul className="quest-rows">{bonus.map((q) => row(q, q.outcome, "bonus"))}</ul>}
      {day.closed && day.summary && <p className="day-summary">{day.summary}</p>}
      {game.waiting.length > 0 && (
        <div className="waiting">
          <h3 className="quest-subhead">Still waiting</h3>
          <ul className="quest-rows">{game.waiting.map((q) => row(q, "lapsed"))}</ul>
        </div>
      )}
    </section>
  );
}
