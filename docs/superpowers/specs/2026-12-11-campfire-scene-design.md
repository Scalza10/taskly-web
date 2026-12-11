# The knight's camp in 3D (approved 2026-12-11)

**Why.** The knight's scene on the Quest tab and on the card in Claude and Duet looks plain. The user designed a
better one: a night camp where he sits by a living fire, that grows every 5 levels and celebrates with him.

**Reference.** The "3D prototype" board of the user's design canvas "Campfire scene" (three.js r149). Same shapes,
colours, places, light and timings. `New_Animation/campfire-scene-handoff.md` is where it came from; where they
differ, the prototype wins.

## What it does

- **Always at camp.** He sits by the fire, breathing, whatever the hour. No more standing or resting poses.
- **Levels.** Each adds to the same scene and everything earlier stays:

  | Level | Chapter | New |
  |---|---|---|
  | 1 | On the road | sword, shield, bedroll, sack |
  | 5 | Made camp | tent |
  | 10 | Squire | helm, chest plate, pot over the fire |
  | 15 | Knight-errant | banner |
  | 20 | Champion | cape, treasure chest |
  | 25 | Outrider | horse |
  | 30 | Oathkeeper | oath stone |
  | 35 | Gilded Captain | golden armour, plume, war drum |
  | 40 | Forgemaster | forge |
  | 45 | Castellan | keep on the hill |
  | 50 | Dragonslayer | dragon's skull |

  After 50 nothing new comes (the props used to start again). The server's armour and props follow the same table,
  so what an agent reads is what the card shows.
- **Fire.** Roaring on a day a boss fell; else embers after a broken streak (streak 0, best above 0); else roaring
  from a 7-day streak or level 20; else steady.
- **Day complete** (2.5 s): the day's last quest is done. Fist pump, the fire puffs, a "Day complete" chip, the XP
  earned rises and fades. Ticking one quest of several plays nothing.
- **Boss defeated** (4.2 s): he stands, and from 0.5 s raises his sword and hops, with sparks, a ring, a bigger fire
  and a gold "Boss defeated" chip with its XP. Then he sits down.
- Each plays once per event on a device, when the scene is in view; one that came while it wasn't waits. Both at once:
  only the boss. A new one cancels the one playing.
- **Level chip** at the top left of the page's scene: "Level 5 · Made camp". The card says it in its words instead.
- **Reduced motion:** one still frame, the chip and the bigger fire.
- Without WebGL a simple drawing of the same camp.

## Constraints

- Old installed pages keep working: `knight.armor`, `props` and `pose` stay, with values they know or ignore.
- The card loads nothing from outside and stays short enough for Duet's fold (about 250px on a desktop).
- three.js stays in its own lazy chunk.

## Approaches

1. **Port the prototype into the page's three.js world (picked).** The card gets it for free. Taskly's three (r187)
   lights differently from r149, so the old light falloff is put back and the result compared frame by frame.
2. Animate the flat mockup as SVG: lighter, but flat. The user replaced it with the 3D prototype.
3. Ship the prototype as it is, with its own three r149: a second copy of three, and no dispose, pause or sizes.

## Left to the builder

Files and module borders; how often shadows are redrawn (phones); chip sizes on small screens.
