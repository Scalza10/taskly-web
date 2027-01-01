// A new boss: its area (one that has no boss yet), its name, which becomes a task on the list picked, or
// one of the open tasks, and its steps, one hit each. A task that has a checklist brings its own. Not a
// <form>: the steps' field is one. It needs a connection.
import { useState } from "react";
import type { Game, Task, TaskList } from "./api";
import type { DraftStep } from "./draft";
import { pickList, savedList } from "./pickList";
import { bossChoices, freeAreas } from "./questEdit";
import { areaLabel, Field, FormActions, listOptions, Select, TaskChoices } from "./QuestFields";
import { DraftSteps } from "./TaskChecklist";
import { useGameCall } from "./useGameCall";
import { BOSS_DIFFICULTIES, isBossDifficulty, type BossDifficulty } from "./gameRules";

type Props = { game: Game; lists: TaskList[]; onClose: () => void };

export function BossForm({ game, lists, onClose }: Props) {
  const areas = freeAreas(game);
  const [title, setTitle] = useState("");
  const [task, setTask] = useState<Task | null>(null);
  const [area, setArea] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const [steps, setSteps] = useState<DraftStep[]>([]);
  const [timeLimitHours, setTimeLimitHours] = useState("");
  const [difficulty, setDifficulty] = useState<BossDifficulty>("medium");
  const server = useGameCall();
  const list = pickList(lists, picked, savedList());
  const areaId = areas.some((a) => a.id === area) ? area : (areas[0]?.id ?? "");
  const own = task?.checklist.length ?? 0;
  const parsedTimeLimit = timeLimitHours === "" ? null : Number(timeLimitHours);
  const validTimeLimit = parsedTimeLimit === null ||
    (Number.isInteger(parsedTimeLimit) && parsedTimeLimit >= 1 && parsedTimeLimit <= 8760);
  const ready = !!areaId && (own > 0 || steps.length > 0) && (!!task || (!!title.trim() && !!list)) && validTimeLimit;

  if (areas.length === 0) {
    return (
      <div className="quest-form">
        <p className="hint">
          {game.areas.length === 0 ? "A boss belongs to an area: add one first." : "Every area has its boss. Defeat or retire one first, or add another area."}
        </p>
        <div className="form-actions"><button type="button" className="text" onClick={onClose}>Close</button></div>
      </div>
    );
  }

  async function start() {
    const what = task ? { task_id: task.id } : { title: title.trim(), list_id: list };
    const timeLimit = parsedTimeLimit === null ? {} : { time_limit_hours: parsedTimeLimit };
    if (await server.call("POST", "/api/bosses", { ...what, area_id: areaId, today: game.today, steps, difficulty, ...timeLimit })) onClose();
  }

  return (
    <div className="quest-form" role="group" aria-label="new boss">
      {task ? (
        <p className="picked">
          <span className="choice-title">{task.title}</span>
          <button type="button" className="text" onClick={() => setTask(null)}>Change</button>
        </p>
      ) : (
        <Field label="The big thing to beat, or find a task">
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={500} placeholder="Something with several steps" autoFocus />
        </Field>
      )}
      <div className="fields">
        <Field label="Area"><Select value={areaId} options={areas.map((a) => [a.id, areaLabel(a)])} onChange={setArea} /></Field>
        {!task && lists.length > 1 && list && <Field label="List"><Select value={list} options={listOptions(lists)} onChange={setPicked} /></Field>}
        <Field label="Difficulty"><Select value={difficulty} options={BOSS_DIFFICULTIES}
          onChange={(value) => { if (isBossDifficulty(value)) setDifficulty(value); }} /></Field>
      </div>
      {!task && lists.length === 0 && <p className="hint">A boss is a task on a list: make a list on the List screen first.</p>}
      <Field label="Time limit (hours, optional)">
        <input type="number" min={1} max={8760} step={1} inputMode="numeric" value={timeLimitHours}
               onChange={(e) => setTimeLimitHours(e.target.value)} />
      </Field>
      <p className="hint">Difficulty changes boss XP: easy 0.5×, medium 1×, hard 1.5× (rounded up).</p>
      <p className="hint">If time runs out, the boss becomes overdue. Retake it to keep going.</p>
      {own > 0 ? (
        <p className="hint">Its checklist is its health: {own} {own === 1 ? "step" : "steps"}.</p>
      ) : (
        <div>
          <h3 className="quest-subhead">Steps: each one is a hit, an hour or less</h3>
          <DraftSteps steps={steps} onChange={setSteps} label="steps of the new boss" focus={task !== null} />
        </div>
      )}
      <FormActions save="Start the fight" ready={ready} server={server} onSave={() => void start()} onCancel={onClose} />
      {!task && <TaskChoices choices={bossChoices(lists, game, title)} showList={lists.length > 1} verb="make a boss of" onPick={(c) => setTask(c.task)} />}
    </div>
  );
}
