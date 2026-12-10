# The Quest layer (schema 12)

## Context

The user plans each day with Claude Duet, Anthropic's proactive agent app. Duet sends a morning brief, runs scheduled routines, and uses the claude.ai account's skills and connectors, including this Taskly MCP connector. It manages tasks well but doesn't motivate. The user wants a game: quests, boss fights, levels and something visual. Their notes describe the root problem. Knowledge work never says "done", so loops stay open and feel like failure.

**Design principle: closure.** The game gives verdicts. It never punishes, never shrinks a number, and never leaves open loops of its own.

The rules come from research:
- Self-Determination Theory: quests are offered, not assigned.
- The overjustification effect: XP only for closures.
- The novelty effect: seasons, run by the skill.
- Goal gradient and endowed progress: boss HP.
- Lally et al. on habit formation: streaks forgive a missed day.
- Self-monitoring: the evening debrief.
- Optimal challenge: the Game Master tunes for about 80% of days cleared.
- Identity framing: titles in Roman numerals.

## Decided with the user (2026-12-10)

- **The day.** Duet suggests the day's quests and the user keeps, swaps or adds. The baseline is 3 quests (a setting). When every planned quest is done the day is **Cleared**; anything more is a bonus.
- **Evening debrief.** Each unfinished quest is carried to tomorrow, rescheduled or dropped. A summary of at most 3 lines is saved. Progress shows per area for the week, month and year.
- **Areas** are the user's own (Work, Contracting, Body, Mind, Money, Admin…), each with an emoji and a Game Master tone.
- **Bosses.** A boss is a task whose checklist steps are its HP, and each tick is a hit. Several bosses can be active, but only **one per area**. A boss is defeated when its task is done.
- **Trackers** are numeric habits defined on the server:
  - unit: count, minutes, reps, pages or yes/no
  - at least or at most
  - target and period (day or week)
  - logged by Duet, or with +1 on the page; Reels minutes are reported in the debrief
- **XP only from closures** (option B): a cleared day, a defeated boss, a tracker's week met, an encounter done. Levels per area and overall have no cap and show in Roman numerals. Real rewards sit at levels the user picks.
- **Compound** = 1.01^(cleared days). It never goes down.
- **Streaks** forgive misses: shields, and "never miss twice".
- **Random encounters.** At most 1–2 a day, optional, about 20 minutes or less, always with a link. Each one advances a goal or explores something new. Encounters not done expire at the end of the day; 👍/👎 feedback is kept.
- **Game Master settings live here**, returned with `get_game` and changed through an MCP tool only after the user approves. Behaviour lives in a claude.ai skill, outside this repo.
- **The Quest tab ships with the knight.** It is a three.js knight at a campfire:
  - he rests there every evening, cleared or not;
  - he strikes a victory pose for a cleared day or a defeated boss;
  - his armour rises with level;
  - a new background item appears every 5 levels.
- **MCP App.** The knight inside Claude starts as a spike: it is unknown whether Duet renders MCP Apps.
- **Out of scope:** shared quests, web push (its own Enhancements item), Google sync.
- **Privacy.** No text from the user's private notes (the Ikigai vault) is stored here. Only quest titles, links and game data.

## Design

### Storage (schema 12)

Nine tables:
- **`game_profiles`**: `time_zone`, `daily_quest_count`, and `settings` (JSON, checked by `GameSettings`).
- **`areas`**: archived, never deleted.
- **`days`**:
  - `cleared_at` is set once and never undone.
  - `closed_at` and `closed_by` (`user` or `auto`), plus `summary`.
- **`day_quests`**:
  - `task_id` is `ON DELETE SET NULL`, and the title is copied.
  - `kind` is `quest` or `bonus`.
  - `outcome` is `done`, `carried`, `rescheduled`, `dropped` or `lapsed`.
  - Also `done_by` and `carried_from`.
- **`bosses`**:
  - `task_id` is `ON DELETE SET NULL`.
  - `status` is `active`, `defeated` or `retired`.
  - A partial unique index allows one active boss per area.
- **`trackers`**.
- **`tracker_logs`**: ids are made by the page, so offline retries count once; a negative amount is a correction.
- **`encounters`**: an http(s) link is required.
- **`xp_ledger`**: `xp > 0`, and `UNIQUE (user_id, source, source_key)`.

### Where XP is earned

- **On finishing a task.** `tasks.update_task` is the one place a task becomes done (the page's queue, `complete_task`, `set_task_status`, the last `check_item` tick). Inside its `BEGIN IMMEDIATE`, next to `_make_next`, it calls `game.task_finished`. That function only runs SQL that can't fail, so a task change never turns into a 5xx. It:
  - closes the task's open quests;
  - settles their days: cleared → `INSERT OR IGNORE` the XP;
  - defeats the task's boss.
- **Reopening.** Reopening and finishing again pays nothing more. XP is never taken back, and a cleared day stays cleared.
- **In `close_day`.** It resolves unfinished quests, judges "at most" trackers and settles finished weeks.
- **In `game.settle`, on every game read.** It cleans up:
  - Days before yesterday that were never closed are auto-closed, with their quests `lapsed` (never carried). They are offered back as `waiting`.
  - Encounters from earlier days expire.
  - A boss whose task is gone is retired.
- **Today.** The `today` argument, else today in `game_profiles.time_zone`, else UTC's.

### Shared rules

`taskly/game_rules.py` and `frontend/src/gameRules.ts` are tested on one `frontend/src/game.cases.json`, like the checklist rules.
- **Levels.** Going from level n to n+1 costs `30 + 15(n−1)` XP.
- **XP amounts:**

  | Closure | XP |
  |---|---|
  | Cleared day | +10 to the hero, +5 to each area with a done quest |
  | Defeated boss | `20 + 5·steps`, at most 100 |
  | A tracker's week met | +15 |
  | An encounter done | +5 |

- `roman`, and `compound` (whose cases include the display text).
- `day_verdict`: `cleared`, `open` or `rested`.
- Tracker hits for the day and the week.
- Streak: a shield every 7 cleared days, at most 2.
- Armour: leather, chain from level 5, scale 10, plate 20, gilded 35.
- Props: one more every 5 levels.

### Agents

Ten new tools:
- `get_game` (read): state, settings and the knight.
- `plan_day`.
- `close_day`: every unfinished quest must be resolved.
- `log_tracker`.
- `offer_encounters`.
- `update_encounter`.
- `start_boss`: refuses a repeating task, a done task, a task with no steps, or an area that already has an active boss.
- `set_area`.
- `set_tracker`.
- `update_game_settings`: only after the user approves.

`INSTRUCTIONS` gains the daily loop and the privacy rule.

### Page

- **New endpoints:**
  - `GET /api/game?today=`
  - `POST /api/trackers/{id}/logs`
  - `PATCH /api/encounters/{id}`
  - `PATCH /api/game/settings`

  The two queued endpoints are frozen from their first deploy.
- **How the page gets the game.** `/api/sync` is unchanged. `sync.ts` fetches `/api/game` after it and keeps the copy under a `"game"` key in the existing IndexedDB store, so there is no version bump. Tracker +1 and encounter changes go through the queue, and `gameView.applyGameQueue` shows them while offline.
- **Quest tab.** A fifth tab that doesn't need a list:
  - the day's quests;
  - bosses with HP bars: a numeric `Meter` pulled out of `ProgressBar`, and hits through `ChecklistDialog`;
  - trackers with +1;
  - encounters;
  - the character sheet.

  There is no "x of 3 left" counter.
- **Knight.** `KnightScene.tsx` lazily imports `knightWorld.ts`, the only module that imports three. It is built from primitives only.
  - Poses: idle, rest and victory.
  - Reduced motion shows one still frame. Without WebGL, or if the context is lost, an SVG fallback shows.
  - It pauses when hidden and disposes everything on unmount.

### MCP App

The spike: a self-contained Canvas2D `ui://taskly/knight.html`, linked from `get_game` with `_meta.ui.resourceUri`. Try it in the Claude app and in Duet, then decide whether to build the real scene for it.

## Calls made (not asked)

- Every quest is a Taskly task, so "done" lives in one place.
- On a shared list, the quest's or boss's owner gets the closure and the XP. Whoever finished it is recorded.
- Bonus quests give no XP.
- `get_game` is marked read-only even though its cleanup writes.
- The game is stored in IndexedDB under a new key, not a new store.
- XP numbers and the curve are starting values, to tune after a few weeks.
