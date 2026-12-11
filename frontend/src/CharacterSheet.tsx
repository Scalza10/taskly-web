// The character sheet: the hero's level and each area's (Roman numerals) with a bar to the next level,
// the Compound number (1.01 to the power of cleared days; it never goes down), the streak with its
// shields and best, the bosses defeated lately, and the rewards the user set at levels. An unlocked
// reward is claimed here; that goes straight to the server (PATCH /api/game/settings), so it needs a
// connection, and a refusal shows the server's words under it. The areas, the rewards and how the game
// runs are changed here too (AreasEditor, RewardsEditor and GameSettingsForm).
import { Lock, Settings2, Shield } from "lucide-react";
import { useState } from "react";
import { api, ApiError, type Game, type GameReward } from "./api";
import { AreasEditor } from "./AreasEditor";
import { sync } from "./device";
import { localDay } from "./due";
import { roman, SHIELDS_MAX } from "./gameRules";
import { GameSettingsForm } from "./GameSettingsForm";
import { areaLabel } from "./QuestFields";
import { levelLine } from "./questText";
import { RewardsEditor } from "./RewardsEditor";
import { Meter } from "./TaskChecklist";

type Props = { game: Game; online: boolean };

export function CharacterSheet({ game, online }: Props) {
  const [panel, setPanel] = useState<"areas" | "rewards" | "settings" | null>(null);
  const { hero, areas, compound, streak } = game;
  const close = () => setPanel(null);
  const offline = online ? undefined : "Needs a connection";
  return (
    <section className="card quest-card character-sheet" aria-labelledby="quest-sheet">
      <div className="quest-card-head">
        <h2 id="quest-sheet">Character</h2>
        <button type="button" className="delete" aria-label="game settings" title={offline ?? "Game settings"} disabled={!online}
                aria-expanded={panel === "settings"} onClick={() => setPanel(panel === "settings" ? null : "settings")}>
          <Settings2 aria-hidden="true" />
        </button>
      </div>
      {panel === "settings" && <GameSettingsForm game={game} onClose={close} />}
      <div className="hero-line">
        <span className="hero-level">{levelLine(hero.level, hero.roman)}</span>
        <span className="hero-xp">{hero.xp} XP</span>
      </div>
      <Meter value={hero.into} max={hero.need} className="xp"
             label={`${hero.into} of ${hero.need} XP to ${levelLine(hero.level + 1, roman(hero.level + 1))}`} />

      <dl className="sheet-stats">
        <div>
          <dt>Compound</dt>
          <dd className="stat-number">{compound.label}</dd>
          <dd className="stat-note">{compound.cleared_days} {compound.cleared_days === 1 ? "day" : "days"} cleared</dd>
        </div>
        <div>
          <dt>Streak</dt>
          <dd className="stat-number">{streak.streak}</dd>
          <dd className="stat-note">best {streak.best}</dd>
        </div>
        <div>
          <dt>Shields</dt>
          <dd className="shields" aria-label={`${streak.shields} of ${SHIELDS_MAX} shields`}>
            {Array.from({ length: SHIELDS_MAX }, (_, i) => (
              <Shield key={i} size={18} className={i < streak.shields ? "shield on" : "shield"} aria-hidden="true" />
            ))}
          </dd>
        </div>
      </dl>

      {/* With no area yet, the screen opens with a card for the first ones (QuestScreen). */}
      {areas.length > 0 && (
        <div className="sheet-part">
          <h3 className="quest-subhead">Areas</h3>
          {panel !== "areas" && <button type="button" className="text" aria-label="change the areas" disabled={!online} title={offline} onClick={() => setPanel("areas")}>Change</button>}
        </div>
      )}
      {panel === "areas" && <AreasEditor areas={areas} onClose={close} />}
      {panel !== "areas" && areas.length > 0 && (
        <ul className="areas">
          {areas.map((area) => (
            <li key={area.id} className="area-row">
              <span className="area-name">{area.emoji && <span aria-hidden="true">{area.emoji} </span>}{area.name}</span>
              <span className="area-level">{levelLine(area.level, area.roman)}</span>
              <Meter value={area.into} max={area.need} className="xp"
                     label={`${area.name}: ${area.into} of ${area.need} XP to ${levelLine(area.level + 1, roman(area.level + 1))}`} />
            </li>
          ))}
        </ul>
      )}

      {game.trophies.length > 0 && (
        <div>
          <h3 className="quest-subhead">Bosses defeated</h3>
          <ul className="trophies">
            {game.trophies.map((boss) => <li key={boss.id}>{boss.title}</li>)}
          </ul>
        </div>
      )}

      <div className="sheet-part">
        <h3 className="quest-subhead">Rewards</h3>
        {panel !== "rewards" && (
          <button type="button" className="text" aria-label="change the rewards" disabled={!online} title={offline} onClick={() => setPanel("rewards")}>
            {game.rewards.length > 0 ? "Change" : "Add one"}
          </button>
        )}
      </div>
      {panel === "rewards" && <RewardsEditor game={game} onClose={close} />}
      {panel !== "rewards" && game.rewards.length > 0 && (
        <ul className="rewards">
          {game.rewards.map((reward) => <RewardRow key={reward.id} reward={reward} game={game} online={online} />)}
        </ul>
      )}
    </section>
  );
}

function RewardRow({ reward, game, online }: { reward: GameReward; game: Game; online: boolean }) {
  const [claiming, setClaiming] = useState(false);
  const [claimed, setClaimed] = useState(false); // until the next download brings claimed_on
  const [error, setError] = useState("");
  const area = reward.area ? game.areas.find((a) => a.id === reward.area || a.name.toLowerCase() === reward.area!.toLowerCase()) : undefined;
  const where = reward.area ? (area ? areaLabel(area) : "An area") : "Hero";

  async function claim() {
    setClaiming(true);
    setError("");
    try {
      // The device's day: the claim is stamped with it and the server settles the game up to it.
      await api("PATCH", "/api/game/settings", { claim_reward: reward.id, today: localDay(new Date()) });
      setClaimed(true);
      void sync.request(); // brings the game back with the claim
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't reach the server. Try again when you're online.");
    } finally {
      setClaiming(false);
    }
  }

  const done = reward.claimed_on || claimed;
  return (
    <li className={`reward ${reward.unlocked ? "unlocked" : "locked"}`}>
      <span className="reward-text">
        {!reward.unlocked && <Lock size={13} aria-label="locked" />}
        {reward.text}
      </span>
      <span className="reward-level">{where} · {levelLine(reward.level, roman(reward.level))}</span>
      {done ? (
        <span className="chip chip-done">{reward.claimed_on ? `Claimed ${reward.claimed_on}` : "Claimed"}</span>
      ) : reward.unlocked ? (
        <button type="button" className="action" disabled={!online || claiming} onClick={() => void claim()}
                title={online ? undefined : "Claiming needs a connection"}>
          {claiming ? "Claiming…" : "Claim"}
        </button>
      ) : null}
      {!done && reward.unlocked && !online && <span className="hint reward-note">Claiming needs a connection.</span>}
      {error && <span className="error reward-note" role="alert">{error}</span>}
    </li>
  );
}
