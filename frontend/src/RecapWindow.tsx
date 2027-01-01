// The weekly recap: the hero's fire under seven lanterns, one lit for each day, then the week's XP by area, its
// bosses, its trackers, and the level with one suggestion for the next week. A window over the page (a phone's
// whole screen), with the page's one scene in it (HeroScene.tsx) and the words under or beside it. It goes on by
// itself, as the bar at the top says; Pause stops it, and with prefers-reduced-motion it never does. The numbers
// come from the server each time (recap.py), after what is still queued: it needs a connection.
import { X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import type { Recap } from "./api";
import { ApiError } from "./api";
import { localDay } from "./due";
import { SceneSlot } from "./HeroScene";
import { HERO } from "./heroClasses";
import type { Told } from "./KnightScene";
import { canMove, closeWindow, openWindow } from "./motion";
import { areaLabel, levelLine } from "./questText";
import {
  areasTitle, type BeatKey, beatsOf, bossesTitle, daysText, daysTitle, plural, suggestionText, tell, trackersTitle, trackerShare, trackerWeek,
  weekDates,
} from "./recapBeats";
import { send, useGameCall } from "./useGameCall";

const LIMIT_MS = 20_000;

// onTell: how the scene stands (null while there is nothing to tell). onWatched: the last part has shown.
type Props = { week: string; host: HTMLElement; onTell: (told: Told | null) => void; onWatched: () => void; onClose: () => void };

export function RecapWindow({ week, host, onTell, onWatched, onClose: onGone }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [recap, setRecap] = useState<Recap>();
  const [error, setError] = useState("");
  const [at, setAt] = useState(0);
  const [paused, setPaused] = useState(() => !canMove());
  const [picked, setPicked] = useState<number>();
  const server = useGameCall(LIMIT_MS);
  const onClose = () => closeWindow(dialog.current, onGone);

  const load = useCallback(() => {
    setError("");
    send<Recap>("GET", `/api/game/recap?week=${week}&today=${localDay(new Date())}`, undefined, LIMIT_MS).then(setRecap, (e: unknown) =>
      setError(e instanceof ApiError ? e.message : "Couldn't reach the server. Try again when you're online."));
  }, [week]);
  useEffect(load, [load]);

  useEffect(() => {
    const shown = dialog.current;
    openWindow(shown);
    shown?.focus();
    return () => shown?.close();
  }, []);

  const beats = recap && beatsOf(recap);
  const beat = beats?.[at];
  const last = beats !== undefined && at === beats.length - 1;
  const calls = useRef({ onTell, onWatched });
  calls.current = { onTell, onWatched };
  useEffect(() => {
    if (recap && beat) calls.current.onTell(tell(recap, beat.key));
  }, [recap, beat?.key]);
  useEffect(() => {
    if (last) calls.current.onWatched();
  }, [last]);
  useEffect(() => () => calls.current.onTell(null), []);

  const go = (to: number) => beats && setAt(Math.max(0, Math.min(to, beats.length - 1)));

  return (
    <dialog ref={dialog} className="recap-window" aria-label="Your week" tabIndex={-1}
      onCancel={(e) => {
        e.preventDefault(); // closed by unmounting, so React and the dialog agree
        onClose();
      }}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") go(at + 1);
        if (e.key === "ArrowLeft") go(at - 1);
      }}
      onClick={(e) => e.target === e.currentTarget && onClose()} // the backdrop
    >
      <div className="recap-body">
        <div className="recap-sky">
          <SceneSlot host={host} />
          <div className="recap-bars" aria-hidden="true">
            {beats?.map(({ key, ms }, i) => (
              <i key={key}>
                <b key={i === at ? "now" : "not"} className={i < at || (i === at && (last || !canMove())) ? "full" : i === at ? "now" : undefined}
                  style={{ "--ms": `${ms}ms`, animationPlayState: paused ? "paused" : "running" } as CSSProperties} onAnimationEnd={() => go(at + 1)} />
              </i>
            ))}
          </div>
        </div>
        <button type="button" className="round recap-close" aria-label="close" onClick={onClose}><X size={20} aria-hidden="true" /></button>
        <div className="recap-panel">
          <div className="recap-say" aria-live="polite">
            {recap && beat ? <div key={beat.key} className="recap-beat">
              <Words recap={recap} beat={beat.key} picked={picked} busy={server.busy} error={server.error} onPick={async (count) => {
                if (count === recap.suggestion.now) return setPicked(count);
                if (await server.call("PATCH", "/api/game/settings", { daily_quest_count: count })) setPicked(count);
              }} />
            </div>
              : error ? <div className="recap-beat"><h2>Your week isn’t here yet</h2><p role="alert">{error}</p><button type="button" className="recap-pill" onClick={load}>Try again</button></div>
              : <div className="recap-beat"><h2>Your week by the fire</h2><p>{weekDates(week)}</p></div>}
          </div>
          {beats && (
            <div className="recap-nav">
              <button type="button" className="recap-pill" disabled={at === 0} onClick={() => go(at - 1)}>Back</button>
              {last ? <button type="button" className="recap-pill" onClick={() => go(0)}>Watch again</button>
                : canMove() && <button type="button" className="recap-pill" onClick={() => setPaused(!paused)}>{paused ? "Play" : "Pause"}</button>}
              <button type="button" className="recap-pill go" onClick={() => (last ? onClose() : go(at + 1))}>{last ? "Done" : "Next"}</button>
            </div>
          )}
        </div>
      </div>
    </dialog>
  );
}

type WordsProps = { recap: Recap; beat: BeatKey; picked: number | undefined; busy: boolean; error: string; onPick: (count: number) => void };

function Words({ recap, beat, picked, busy, error, onPick }: WordsProps) {
  if (beat === "open") return <><h2>Your week by the fire</h2><p>{weekDates(recap.week)}</p></>;
  if (beat === "days") {
    return (
      <>
        <h2>{daysTitle(recap)}</h2>
        <p>{daysText(recap)}</p>
        <ol className="recap-week">
          {recap.days.map((day, i) => (
            <li key={day.day} className={day.light}>
              <span aria-hidden="true">{"MTWTFSS"[i]}</span>
              <span className="visually-hidden">{new Date(`${day.day}T12:00`).toLocaleDateString(undefined, { weekday: "long" })}{day.cleared ? ", cleared" : ""}: </span>
              <b>{day.planned > 0 ? `${day.done}/${day.planned}` : "–"}</b>
            </li>
          ))}
        </ol>
      </>
    );
  }
  if (beat === "areas") {
    const most = Math.max(1, ...recap.areas.map((area) => area.xp));
    return (
      <>
        <h2>{areasTitle(recap)}</h2>
        <ul className="recap-rows">
          {recap.areas.map((area) => (
            <Row key={area.id} name={areaLabel(area)} xp={area.xp} share={area.xp > 0 ? area.xp / most : null}
              tag={area.level > area.level_before ? levelLine(area.level, area.roman) : undefined}
              more={area.quests_done > 0 ? plural(area.quests_done, "quest") : undefined} />
          ))}
        </ul>
      </>
    );
  }
  if (beat === "bosses") {
    const area = (id: string) => recap.areas.find((a) => a.id === id);
    return (
      <>
        <h2>{bossesTitle(recap)}</h2>
        <ul className="recap-rows">
          {recap.bosses.map((boss) => {
            const its = area(boss.area_id);
            return (
              <li key={boss.id} className="recap-boss">
                <strong>{boss.title}
                  <span className={`difficulty-tag difficulty-${boss.difficulty ?? "medium"}`}>{boss.difficulty ?? "medium"}</span>
                </strong>
                <em>+{boss.xp} XP</em>
                <small>{[its && areaLabel(its), boss.steps ? plural(boss.steps, "step") : ""].filter(Boolean).join(", ")}</small>
              </li>
            );
          })}
        </ul>
      </>
    );
  }
  if (beat === "trackers") {
    return (
      <>
        <h2>{trackersTitle(recap)}</h2>
        <ul className="recap-rows">
          {recap.trackers.map((t) => <Row key={t.id} name={t.name} more={trackerWeek(t)} xp={t.xp} share={trackerShare(t)} blue />)}
        </ul>
      </>
    );
  }

  const { hero, classes, new_props: props, suggestion: { now, daily_quest_count: next } } = recap;
  const text = suggestionText(recap);
  return (
    <>
      {recap.xp > 0 ? <p className="recap-total">+{recap.xp} <span>XP</span></p> : <h2>Next week</h2>}
      <ul className="recap-rows">
        <Row name={`Level ${hero.level} ${HERO[hero.class].name.toLowerCase()}`} tag={hero.level > hero.level_before ? "Level up" : undefined}
          right={`${hero.into}/${hero.need} XP`} share={hero.into / hero.need} />
      </ul>
      {props.length > 0 && <p>New in your camp: {props.join(", ")}.</p>}
      {classes.length > 1 && <p>{classes.map((c) => `${HERO[c.class].name} +${c.xp}`).join(", ")}: you changed class that week.</p>}
      {text && (
        <div className="recap-next">
          {picked === undefined ? text : `${plural(picked, "quest")} a day next week.`}
          {next !== now && picked === undefined && (
            <div>
              <button type="button" className="recap-pill gold" disabled={busy} onClick={() => onPick(next)}>Make it {next}</button>
              <button type="button" className="recap-pill" disabled={busy} onClick={() => onPick(now)}>Keep {now}</button>
            </div>
          )}
          {error && <span role="alert">{error}</span>}
        </div>
      )}
    </>
  );
}

// A name, what it earned, and a bar that fills as it comes in.
function Row({ name, tag, more, xp = 0, right, share, blue }: {
  name: string; tag?: string; more?: string; xp?: number; right?: ReactNode; share: number | null; blue?: boolean;
}) {
  return (
    <li>
      <strong>{name}{tag && <span className="recap-up">{tag}</span>}{more && <small>{more}</small>}</strong>
      {right ? <small>{right}</small> : xp > 0 && <em>+{xp} XP</em>}
      {share !== null && <span className={blue ? "recap-meter blue" : "recap-meter"} aria-hidden="true"><span style={{ width: `${share * 100}%` }} /></span>}
    </li>
  );
}

// "Your week is ready": over the Quest, from Sunday's debrief time until it has been watched or put away.
export function RecapStrip({ week, online, onWatch, onHide }: { week: string; online: boolean; onWatch: () => void; onHide: () => void }) {
  return (
    <div className="recap-strip">
      <span className="recap-strip-lights" aria-hidden="true">{[..."1234567"].map((n) => <i key={n} />)}</span>
      <p><b>Your week is ready</b> <span>{weekDates(week)}</span></p>
      <button type="button" className="recap-pill gold" disabled={!online} title={online ? undefined : "Needs a connection"} onClick={onWatch}>Watch</button>
      <button type="button" className="round" aria-label="put this week away" title="Not this time" onClick={onHide}><X size={18} aria-hidden="true" /></button>
    </div>
  );
}
