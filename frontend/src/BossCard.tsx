// A boss: a task whose unticked checklist steps are its HP. A click on it opens its steps in place, with its
// timer button and the rest; each tick is a hit. The boss is
// defeated when its task is done. An overdue boss can be retaken, optionally with a fresh time limit.
import { ChevronDown, Timer } from "lucide-react";
import { useState } from "react";
import type { Boss, GameArea, Task } from "./api";
import { areaLabel, AskTwice, Field, Select } from "./QuestFields";
import { ChecklistEditor, Meter } from "./TaskChecklist";
import { useGameCall } from "./useGameCall";
import type { Enqueue } from "./useLocal";
import { BOSS_DIFFICULTIES, isBossDifficulty } from "./gameRules";

type Props = { boss: Boss; area: GameArea | undefined; task: Task | undefined; online: boolean; now: Date; open: boolean; enqueue: Enqueue; onToggle: () => void; onFocus: (taskId: string) => void };

export function BossCard({ boss, area, task, online, now, open, enqueue, onToggle, onFocus }: Props) {
  const [retakeTimeLimitHours, setRetakeTimeLimitHours] = useState("");
  const [timerEditHours, setTimerEditHours] = useState("");
  const [editingTimer, setEditingTimer] = useState(false);
  const server = useGameCall();
  const difficulty = boss.difficulty ?? "medium";
  const timer = boss.status === "active" && boss.deadline_at ? timeLeft(boss.deadline_at, now) : null;
  const overdue = boss.status === "failed" || !!timer?.expired;
  const parsedRetakeLimit = retakeTimeLimitHours === "" ? null : Number(retakeTimeLimitHours);
  const validRetakeLimit = parsedRetakeLimit === null ||
    (Number.isInteger(parsedRetakeLimit) && parsedRetakeLimit >= 1 && parsedRetakeLimit <= 8760);
  const parsedTimerEdit = timerEditHours === "" ? null : Number(timerEditHours);
  const validTimerEdit = parsedTimerEdit === null ||
    (Number.isInteger(parsedTimerEdit) && parsedTimerEdit >= 1 && parsedTimerEdit <= 8760);

  function editTimer() {
    const remainingHours = boss.deadline_at
      ? Math.max(1, Math.ceil((Date.parse(boss.deadline_at) - now.getTime()) / 3_600_000))
      : null;
    setTimerEditHours(remainingHours === null ? "" : String(remainingHours));
    setEditingTimer(true);
  }

  async function saveTimer() {
    const updated = await server.call("PATCH", `/api/bosses/${boss.task_id}/timer`,
      { time_limit_hours: parsedTimerEdit });
    if (updated) setEditingTimer(false);
  }

  return (
    <li className={["boss-card", open && "open", task?.pending && "pending"].filter(Boolean).join(" ")}>
      <button type="button" className="boss-head" aria-expanded={open} onClick={onToggle}>
        <span className="boss-title">{boss.title}</span>
        <span className={`difficulty-tag difficulty-${difficulty}`}>{difficulty}</span>
        {area && <span className="area-tag" title={area.name}>{areaLabel(area)}</span>}
        <ChevronDown size={18} aria-hidden="true" />
      </button>
      <div className="boss-hp">
        <span className="hp-word" aria-hidden="true">HP</span>
        <Meter value={boss.hp} max={boss.max_hp} label={`HP ${boss.hp}/${boss.max_hp}`} className="hp" />
      </div>
      {open && boss.status === "active" && boss.task_id && (
        <Field label="Difficulty">
          <Select value={difficulty} options={BOSS_DIFFICULTIES} disabled={!online || server.busy}
            onChange={(value) => {
              if (isBossDifficulty(value)) {
                void server.call("PATCH", `/api/bosses/${boss.task_id}/difficulty`, { difficulty: value });
              }
            }} />
        </Field>
      )}
      {overdue ? (
        <p className="boss-deadline expired">Overdue — retake this boss to continue.</p>
      ) : timer ? <p className="boss-deadline">{timer.text}</p> : null}
      {overdue && boss.task_id && !boss.fell && (
        <div className="boss-retake">
          <label>
            Add time from now (hours, optional)
            <input type="number" min={1} max={8760} step={1} inputMode="numeric" value={retakeTimeLimitHours}
                   disabled={!online || server.busy} onChange={(e) => setRetakeTimeLimitHours(e.target.value)} />
          </label>
          <p className="hint">
            Leave blank to retake without a timer.
            {task?.status === "done" ? " Retaking reopens the task and resets its checklist." : ""}
          </p>
          <button type="button" className="action" disabled={!online || server.busy || !validRetakeLimit}
                  title={online ? undefined : "Retaking needs a connection"}
                  onClick={() => {
                    setEditingTimer(false);
                    void server.call("POST", `/api/bosses/${boss.task_id}/retake`,
                      { time_limit_hours: parsedRetakeLimit });
                  }}>
            Retake boss
          </button>
        </div>
      )}
      {overdue && !boss.task_id && <p className="hint">Its task was removed, so this boss cannot be retaken.</p>}
      {!overdue && editingTimer && boss.task_id && (
        <div className="boss-timer-edit">
          <label>
            Remaining hours from now (optional)
            <input type="number" min={1} max={8760} step={1} inputMode="numeric" value={timerEditHours}
                   disabled={!online || server.busy} onChange={(e) => setTimerEditHours(e.target.value)} />
          </label>
          <p className="hint">Leave blank to remove the timer.</p>
          <div className="form-actions">
            <button type="button" className="action" disabled={!online || server.busy || !validTimerEdit}
                    title={online ? undefined : "Changing a timer needs a connection"}
                    onClick={() => void saveTimer()}>
              Save timer
            </button>
            <button type="button" className="text" disabled={server.busy} onClick={() => setEditingTimer(false)}>Cancel</button>
          </div>
        </div>
      )}
      {open && task && <ChecklistEditor task={task} title={boss.title} enqueue={enqueue} onClose={onToggle} bare />}
      {open && <div className="form-actions">
        {task && task.status !== "done" && (
          <button type="button" className="action" aria-label={`focus on "${boss.title}"`} onClick={() => onFocus(task.id)}>
            <Timer size={15} aria-hidden="true" /> Focus
          </button>
        )}
        {online && boss.status === "active" && !timer?.expired && boss.task_id && !boss.fell && (
          <>
            {!editingTimer && (
              <button type="button" className="action" disabled={server.busy} onClick={editTimer}>
                {boss.deadline_at ? "Change timer" : "Set timer"}
              </button>
            )}
            <AskTwice verb="Retire" question={`Retire "${boss.title}"? Its task stays.`} busy={server.busy}
              onYes={() => void server.call("DELETE", `/api/bosses/${boss.task_id}`)} />
          </>
        )}
      </div>}
      {server.error && <p className="error" role="alert">{server.error}</p>}
    </li>
  );
}

function timeLeft(deadline: string, now: Date): { text: string; expired: boolean } | null {
  const milliseconds = Date.parse(deadline) - now.getTime();
  if (!Number.isFinite(milliseconds)) return null;
  if (milliseconds <= 0) return { text: "Overdue", expired: true };
  const minutes = Math.ceil(milliseconds / 60_000);
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const rest = minutes % 60;
  const remaining = days > 0
    ? `${days}d${hours ? ` ${hours}h` : ""}${rest ? ` ${rest}m` : ""}`
    : hours > 0 ? `${hours}h${rest ? ` ${rest}m` : ""}` : `${rest}m`;
  return { text: `Time left: ${remaining}`, expired: false };
}
