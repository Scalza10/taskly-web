// The Quest tab: the game over the tasks (spec: docs/superpowers/specs/2026-12-10-quest-design.md). It
// needs no list. It draws the device's copy of the game with the unsent changes on top
// (gameView.applyGameQueue, worked out in ListsPage): the day's quests, the bosses (HP is a task's
// unticked steps; hits through ChecklistDialog), the trackers with +1, today's encounters and the
// character sheet. On a phone one column; from 900px two. Calm on purpose: no "x of N left" anywhere.
// Everything can be made and changed here, so it's playable without an agent: with no areas yet it opens
// with a card to pick the first ones.
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import type { Game, Task, TaskList } from "./api";
import { NewArea } from "./AreasEditor";
import { BossCard } from "./BossCard";
import { BossForm } from "./BossForm";
import { CharacterSheet } from "./CharacterSheet";
import { Empty } from "./Chrome";
import { DayPanel } from "./DayPanel";
import { Encounters } from "./Encounters";
import { KnightScene } from "./KnightScene";
import { StatusLine } from "./StatusLine";
import { ChecklistDialog } from "./TaskChecklist";
import { TrackerForm } from "./TrackerForm";
import { TrackerRow } from "./TrackerRow";
import { useGameCall } from "./useGameCall";
import type { Enqueue, Local } from "./useLocal";
import { useWide } from "./useWide";

type Props = { game: Game | undefined; lists: TaskList[]; local: Local; enqueue: Enqueue };

export function QuestScreen({ game, lists, local, enqueue }: Props) {
  const wide = useWide();
  const [opened, setOpened] = useState<string | null>(null); // the boss task whose checklist dialog is open
  const [making, setMaking] = useState<"boss" | "tracker" | null>(null);
  const server = useGameCall(); // the first areas
  // The card for the first areas stays after one is picked, for the next ones, until "Done".
  const [starting, setStarting] = useState(false);
  const noAreas = game?.areas.length === 0;
  useEffect(() => {
    if (noAreas) setStarting(true);
  }, [noAreas]);
  const online = local.sync.connection !== "offline";
  const status = <StatusLine local={local} />;
  const footer = wide ? status : <div className="list-footer">{status}</div>;

  if (!game) {
    return (
      <div className="screen quest-screen">
        <h1 className="headline">Quest</h1>
        <Empty>Your game shows here once it has been downloaded. That needs a connection the first time.</Empty>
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

  const knight = <KnightScene game={game} covered={!!dialogTask} />;
  const makeButton = (what: "boss" | "tracker") => making !== what && (
    <button type="button" className="action" disabled={!online} title={online ? undefined : "Needs a connection"} aria-label={`new ${what}`}
            onClick={() => setMaking(what)}>
      <Plus size={15} aria-hidden="true" /> New
    </button>
  );
  const start = (noAreas || starting) && (
    <section className="card quest-card" aria-labelledby="quest-start">
      <div className="quest-card-head"><h2 id="quest-start">Start here</h2></div>
      <p className="hint">
        Pick the areas of your life you want to level up. Then choose a few quests for today: finish them all and the day is cleared,
        which earns XP for you and for their areas.
      </p>
      {online ? <NewArea areas={game.areas} server={server} /> : <p className="hint">Adding areas needs a connection.</p>}
      {!noAreas && <div className="form-actions"><button type="button" className="primary" onClick={() => setStarting(false)}>Done</button></div>}
    </section>
  );
  const day = <DayPanel game={game} tasks={tasks} lists={lists} enqueue={enqueue} now={now} online={online} />;
  const bosses = (
    <section className="card quest-card" aria-labelledby="quest-bosses">
      <div className="quest-card-head"><h2 id="quest-bosses">Bosses</h2>{makeButton("boss")}</div>
      {making === "boss" && <BossForm game={game} lists={lists} onClose={() => setMaking(null)} />}
      {game.bosses.length > 0 ? (
        <ul className="bosses">
          {game.bosses.map((boss) => (
            <BossCard key={boss.id} boss={boss} area={areaOf(boss.area_id)} task={boss.task_id ? tasks.get(boss.task_id) : undefined}
                      online={online} onOpen={setOpened} />
          ))}
        </ul>
      ) : making !== "boss" && <Empty>Something big with steps: each step you tick is a hit. One boss per area.</Empty>}
    </section>
  );
  const trackerCard = (
    <section className="card quest-card" aria-labelledby="quest-trackers">
      <div className="quest-card-head"><h2 id="quest-trackers">Trackers</h2>{makeButton("tracker")}</div>
      {making === "tracker" && <TrackerForm areas={game.areas} onClose={() => setMaking(null)} />}
      {trackers.length > 0 ? (
        <ul className="trackers">
          {trackers.map((t) => (
            <TrackerRow key={t.id} tracker={t} areas={game.areas} debriefAt={game.settings.debrief_at} dayClosed={game.day.closed} now={now}
                        online={online} enqueue={enqueue} />
          ))}
        </ul>
      ) : making !== "tracker" && <Empty>A habit with a number: pages read, minutes walked, or a limit on phone time.</Empty>}
    </section>
  );
  const encounters = <Encounters game={game} online={online} enqueue={enqueue} />;
  const sheet = <CharacterSheet game={game} online={online} />;
  const dialog = dialogTask && <ChecklistDialog key={dialogTask.id} task={dialogTask} enqueue={enqueue} onClose={() => setOpened(null)} />;

  if (wide) {
    return (
      <div className="screen quest-screen">
        <h1 className="visually-hidden">Quest</h1>
        <div className="quest-col">
          {knight}
          {start}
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
      {start}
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
