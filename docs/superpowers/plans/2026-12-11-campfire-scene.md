# Campfire scene Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put the approved 3D camp, its levels to 50 and its two celebrations on the Quest tab and the chat card.

**Architecture:** The rules (chapter, fire, props, armour) live in `game_rules.py` and `gameRules.ts`, tested on the shared cases. `celebrations.ts` decides what plays, pure. `knightWorld.ts` runs the renderer and the loop over the scene built by `campKit.ts`, `campScene.ts` and `campKnight.ts`. `KnightScene.tsx` and `knight_card.html` are its two hosts.

**Tech Stack:** FastAPI/SQLite, React + TypeScript, three 0.187, Vite 8, Vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-11-campfire-scene-design.md`

## Global Constraints

- Only `knightWorld.ts`, `campKit.ts`, `campScene.ts` and `campKnight.ts` import three, and only `knightWorld.ts` is imported from outside them (dynamically by the page).
- Nothing is fetched: no model files, no outside addresses.
- Durations: day 2500 ms, boss 4200 ms with the sword up from 500 ms.
- `knight.armor` is one of `leather`, `plate`, `gilded`; `knight.pose` stays `idle`/`rest`/`victory`.

## Review Focus

- The device's saved copy of the game from before this version has no new knight fields: the page must not need them.
- A boss and the day finished by the same tick: one celebration, and the day's must not play after it.
- The scene hidden halfway through a celebration: it plays again from the start when it is back, and isn't marked as seen.
- A level above 50: the Dragonslayer's camp, not an empty or failing one.
- The chat card in a narrow frame (about 250 x 204): the knight and the fire in view, the chip not cut.

---

### Task 1: The rules

**Files:** Modify `taskly/game_rules.py`, `taskly/game.py`, `frontend/src/gameRules.ts`, `frontend/src/game.cases.json`; Test `tests/test_game_rules.py`, `tests/test_game.py`, `tests/test_mcp.py`, `frontend/src/gameRules.test.ts`

**Interfaces:** Produces `chapter(level)`, `fire_size(level, streak, best, boss_today)` / `fireSize(level, streak, best, bossToday)` → `"embers" | "steady" | "roaring"`; the server's `knight` gains `chapter`, `fire` and `celebrate` (`null` or `{"kind": "day" | "boss", "xp": int}`, the boss first, XP from the ledger of that day).

- [ ] Cases: `armor` 1, 9 leather; 10, 34 plate; 35, 99 gilded. `props` 4 → []; 5 → tent; 50 and 75 → all ten (tent, cooking pot, banner, treasure chest, horse, oath stone, war drum, forge, keep, dragon skull). `chapter` at 1, 4, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 99. `fire`: new player steady; broken streak embers, also at level 20; streak 6 steady, 7 roaring; level 20 roaring; boss today roaring over a broken streak.
- [ ] Run both suites: the new cases fail. Implement. Both pass.
- [ ] Server tests: a new player's knight is `{armor: leather, props: [], pose: idle, chapter: On the road, fire: steady, celebrate: None}`; a cleared day celebrates `day` with 10 XP; a boss and a cleared day celebrate `boss` with the boss's XP; the card of `plan_day` carries the same fields.
- [ ] Commit.

### Task 2: What to celebrate

**Files:** Create `frontend/src/celebrations.ts`, `celebrations.test.ts`; Delete `knightPose.ts`, `knightPose.test.ts`

**Interfaces:** Produces `celebrationFor(game, seen): { kind: "day" | "boss"; event: string; settles: string[]; xp: number } | null`, `bossFellToday(game): boolean`, `CELEBRATION_MS`, `parseSeen`, `addSeen(seen, events[])`.

- [ ] Port the boss and day detection tests from `knightPose.test.ts`; add: both unseen → the boss, and `settles` holds both events; the day's XP is 10 plus 5 per area of its done quests; a boss's is `bossXp(max_hp)`.
- [ ] Fail, implement, pass, commit.

### Task 3: The scene

**Files:** Create `frontend/src/campKit.ts`, `campScene.ts`, `campKnight.ts`, `campLight.test.ts`; Rewrite `frontend/src/knightWorld.ts`

**Interfaces:** Produces `createWorld(canvas, state): World` with `WorldState = { level: number; fire: Fire; act: "day" | "boss" | null; event?: string; still: boolean }`, `World = { update(state), dispose() }`. A new `event` starts its act from 0; the world sits him down by itself when it is over.

- [ ] Port the prototype's `buildScene` as it is. Put r149's light back: intensities times PI and the old distance falloff (a test checks that three still has the line it replaces).
- [ ] Compare with the prototype frame by frame, on a fixed clock and fixed random numbers: levels 1, 10, 20, 35 and 50, the day's cheer and the boss. Fix what differs.
- [ ] Commit.

### Task 4: The Quest tab

**Files:** Modify `frontend/src/KnightScene.tsx`, `frontend/src/style.css`

- [ ] The level chip, the celebration chip and the rising XP over the canvas; seen events written when one has played in view; the fallback drawing.
- [ ] Check in a browser on a seeded database: phone and desktop widths, both celebrations, reduced motion, no WebGL. Commit.

### Task 5: The chat card

**Files:** Modify `taskly/knight_card.html`; Test `tests/test_mcp.py`

- [ ] Feed the world level, fire and act from the server's `knight`; the chapter in the words; the celebration chip; the simple drawing as the same night camp. Ticking the last quest celebrates at once, and its XP shows when `get_game` answers.
- [ ] Check it in an iframe host at 250-tall desktop and phone widths. Commit.

### Task 6: Docs

- [ ] `CLAUDE.md`, `README.md`. Full test runs and a build. Commit.
