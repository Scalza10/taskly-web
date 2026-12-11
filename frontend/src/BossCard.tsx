// A boss: a task whose unticked checklist steps are its HP. Each tick is a hit, made in the Board's
// checklist dialog (ChecklistDialog), which a click on the card or its button opens. The boss is
// defeated when its task is done.
import { ListChecks } from "lucide-react";
import type { Boss, GameArea, Task } from "./api";
import { Meter } from "./TaskChecklist";

type Props = { boss: Boss; area: GameArea | undefined; task: Task | undefined; onOpen: (taskId: string) => void };

export function BossCard({ boss, area, task, onOpen }: Props) {
  const open = () => task && onOpen(task.id);
  return (
    <li className={`boss-card ${task ? "can-open" : ""} ${task?.pending ? "pending" : ""}`.trim()}
        onClick={(e) => !(e.target as HTMLElement).closest("button, a") && open()}>
      <div className="boss-head">
        <span className="boss-title">{boss.title}</span>
        {area && <span className="area-tag" title={area.name}>{area.emoji ? `${area.emoji} ` : ""}{area.name}</span>}
      </div>
      <div className="boss-hp">
        <span className="hp-word" aria-hidden="true">HP</span>
        <Meter value={boss.hp} max={boss.max_hp} label={`HP ${boss.hp}/${boss.max_hp}`} className="hp" />
      </div>
      {task && (
        <button type="button" className="action" aria-label={`steps of "${boss.title}"`} onClick={open}>
          <ListChecks size={15} aria-hidden="true" /> Steps
        </button>
      )}
    </li>
  );
}
