// The Quest tab: the game over the tasks (spec: docs/superpowers/specs/2026-12-10-quest-design.md). It
// needs no list. It draws the device's copy of the game with the unsent changes on top
// (gameView.applyGameQueue, worked out in ListsPage): the day's quests, the bosses (HP is a task's
// unticked steps; hits through ChecklistDialog), the trackers with +1, today's encounters and the
// character sheet. On a phone one column; from 900px two. Calm on purpose: no "x of N left" anywhere.
import { useState } from "react";
import type { Game, Task, TaskList } from "./api";
import { BossCard } from "./BossCard";
import { CharacterSheet } from "./CharacterSheet";
import { Empty } from "./Chrome";
import { DayPanel } from "./DayPanel";
import { Encounters } from "./Encounters";
import { StatusLine } from "./StatusLine";
import { ChecklistDialog } from "./TaskChecklist";
import { TrackerRow } from "./TrackerRow";
import type { Enqueue, Local } from "./useLocal";
import { useWide } from "./useWide";

type Props = { game: Game | undefined; lists: TaskList[]; local: Local; enqueue: Enqueue };

export function QuestScreen({ game, lists, local, enqueue }: Props) {
  const wide = useWide();
  const [opened, setOpened] = useState<string | null>(null); // the boss task whose checklist dialog is open
  const status = <StatusLine local={local} />;
  const footer = wide ? status : <div className="list-footer">{status}</div>;

  if (!game) {
    return (
      <div className="screen quest-screen">
        <h1 className="headline">Quest</h1>
        <Empty>Ask Claude to plan your first day.</Empty>
        {footer}
      </div>
    );
  }

  const now = new Date(); // redrawn on every sync, at least every 30 s, as the other screens
  const tasks = new Map<string, Task>();
  for (const list of lists) for (const task of list.tasks) tasks.set(task.id, task);
  const dialogTask = opened ? tasks.get(opened) : undefined;
  const areaOf = (id: string | null) => game.areas.find((a) => a.id === id);
  const trackers = game.trackers.filter((t) => !t.archived);

  // Task 17 mounts the knight at the campfire (KnightScene) in this slot.
  const knight = <div className="knight-slot" data-slot="knight" aria-hidden="true"><span className="knight-ember pebble-a" /></div>;
  const day = <DayPanel game={game} tasks={tasks} lists={lists} enqueue={enqueue} />;
  const bosses = game.bosses.length > 0 && (
    <section className="card quest-card" aria-labelledby="quest-bosses">
      <div className="quest-card-head"><h2 id="quest-bosses">Bosses</h2></div>
      <ul className="bosses">
        {game.bosses.map((boss) => (
          <BossCard key={boss.id} boss={boss} area={areaOf(boss.area_id)} task={boss.task_id ? tasks.get(boss.task_id) : undefined}
                    onOpen={setOpened} />
        ))}
      </ul>
    </section>
  );
  const trackerCard = trackers.length > 0 && (
    <section className="card quest-card" aria-labelledby="quest-trackers">
      <div className="quest-card-head"><h2 id="quest-trackers">Trackers</h2></div>
      <ul className="trackers">
        {trackers.map((t) => <TrackerRow key={t.id} tracker={t} debriefAt={game.settings.debrief_at} now={now} enqueue={enqueue} />)}
      </ul>
    </section>
  );
  const encounters = game.encounters.length > 0 && <Encounters encounters={game.encounters} areas={game.areas} enqueue={enqueue} />;
  const sheet = <CharacterSheet game={game} online={local.sync.connection !== "offline"} />;
  const dialog = dialogTask && <ChecklistDialog key={dialogTask.id} task={dialogTask} enqueue={enqueue} onClose={() => setOpened(null)} />;

  if (wide) {
    return (
      <div className="screen quest-screen">
        <h1 className="visually-hidden">Quest</h1>
        <div className="quest-col">
          {knight}
          {day}
          {encounters}
          {footer}
        </div>
        <div className="quest-col">
          {sheet}
          {bosses}
          {trackerCard}
        </div>
        {dialog}
      </div>
    );
  }
  return (
    <div className="screen quest-screen">
      <h1 className="visually-hidden">Quest</h1>
      {knight}
      {day}
      {bosses}
      {trackerCard}
      {encounters}
      {sheet}
      {footer}
      {dialog}
    </div>
  );
}
