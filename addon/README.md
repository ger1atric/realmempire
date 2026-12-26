# Realm Empires

A several-day, Civilization-style strategy game for Anki. Reviews are the only
economy: production, food, science, culture and gold all come from
studying, and every yield is normalized to your own review baseline so the size
of your collection doesn't decide the winner.

## Design rules that shape everything else

1. **Honest reviews never cost you.** Production is granted for every review
   regardless of ease. Pressing "Again" truthfully pays exactly what pressing
   "Good" pays, so the game can't teach you to lie to Anki.
2. **Doing all your cards pays; grinding doesn't.** Yields are full value up to
   twice your own median over the days you studied in the 30 days before you
   joined (at least 20 a day), then half. A heavy day of due cards is never a
   bad deal, but tripling your reviews gains 150% more, not 200%.
3. **The baseline is frozen at join.** Otherwise players could tank their
   reviews for a week before joining to get an easy target.
4. **Cram and spam earn nothing.** Filtered-deck reviews, manual reschedules,
   and answers under 1.5 seconds are all worth zero.
5. **Nothing you have already put in disappears.** Take something off a city's
   build list and its production is kept for that item; queue it again later and
   it picks up where it left off. Switching research banks the science on the
   tech you left, and science earned while nothing is being researched is
   saved for the next tech you pick (the game never picks one for you). Gold rush-buy prices account for both.
6. **Movement is earned by reviewing.** Every 10% of your usual daily reviews
   gives each unit another step (scouts two), capped at 15 handouts a day. Units
   path around mountains and water and keep walking to wherever you sent them;
   scouts explore on their own by default.
   Explored terrain remains on the map as a dim memory, while live ownership,
   cities and improvements are shown only within sight of your cities, units,
   Outposts, or owned land.
7. **Reviews count wherever you do them.** Scoring reads the revlog rather than
   the desktop answer hook, so studying on a phone or on AnkiWeb counts as soon
   as the collection syncs. A 48-hour lookback catches late syncs and a list of
   already-scored revlog ids stops anything counting twice.

## Yields

| Resource | Source |
|---|---|
| Production | Every countable review, any ease |
| Food | Young cards (interval < 21d); mature reviews still trickle |
| Science | Correct answers; mature cards give slightly more than young cards |
| Gold | Up to 42 a day for doing your usual number of reviews (proportional, paid as you review), cards you forget or relearn (they pay gold instead of science; more with a Hospital), river/coast/gem tiles and cities set to Trade goods |
| Culture | Culture buildings (a share of each city's reviews), a daily amount for your usual reviews, and a bonus per day in a row in this game |

Worked tiles pay their yield every 10% of your usual reviews: ten times on a
normal day, in full up to twice your usual amount (20 times), then at half, up
to 22.5 times on a 250% day. This applies to terrain,
resources, rivers, improvements, and natural-wonder tile bonuses.

In new games (0.57+) rivers run along the sides between tiles. Water on two or
more sides makes a river tile (gold, Irrigation, Big Ben, Colosseum:
`rules.river_tile`); water on any side counts as beside a river. With Sailing,
going from one riverside tile to another costs half a step. The save's
`border_rivers` flag turns this on (server: `border_rivers_game`, gated on
`BORDER_RIVERS_FROM`); older games keep rivers through the middle of tiles.

Cities generate a small amount of local production each day, scaling gently
with population. In 0.40+ games (`tile_production`) food and production come
from worked tiles only: every 10% of your usual reviews each city collects what
its tiles make (production at twice the terrain value), so reviews set the pace
and a bigger city, or a new one, simply works more tiles. The capital starts
at size 2 there. In 0.41+ games (`improvement_upgrades`) the Hydraulics tech
(Irrigation + Construction) lets a Builder spend a charge to upgrade a Farm,
Mine, Camp or Homestead into an Irrigated Farm (+2 food), Deep Mine (+2
production), Lodge (+2 gold) or Farmstead (+1 of each); the tile keeps its
improvement, so it still counts for Granaries and Eurekas. The Trial there
costs 620. Those games also tie city conversions to mid-tree techs: Trade
goods (production into 1.5 gold, Trade), Scholarships (0.1 science,
Mathematics) and Festival (0.05 culture, Pageantry), one per city at a time,
always behind real builds. Libraries grow with their city (+0.1 science per
correct answer, +0.04 per citizen), there is no daily gold allowance (gold
comes from tiles, missed cards, Trade goods and Mints), and land costs 6x.
Older games have Trade goods (1 gold) from the start and nothing else. Culture buildings
turn a share of their city's tile production into culture. Older games pay food
and production per review into one pool shared between cities, with a Focus
city getting a larger share. Settlers
cost 10 more production for each city after the capital, and Workshops boost
only the city that built them.

## Layout

- `text.md`  -  every piece of text players read (tutorial, tooltips, descriptions, messages). Edit it freely; `texts.py` reads it
- `rules.py`  -  all game data (terrain, buildings, techs, wonders, units)
- `yields.py`  -  review to yield conversion; pure and unit-testable
- `collection_stats.py`  -  the only module that reads revlog
- `mapgen.py`  -  deterministic hex map from a seed, shared by client and server
- `state.py`  -  empire model: cities, queues, research, day rollover
- `net.py`  -  background sync with offline tolerance
- `ai.py`  -  computer players: one brain shared by `tools/race_sim.py` and the server
- `hud.py` + `web/review_hud.js`  -  the small readout on Anki's review screen
- `readout.py`  -  the game's part of Elemental's Live Stats, and what the home card says
- `look.py`  -  dark or light, the accent and the lobby photo; follows the Elemental add-on when it's there
- `web/`  -  the game UI (canvas map + panels); `web/deck_preview.js` is the home screen card
  - The tilted 3D map: `map3d.js` (WebGL2 renderer, clouds), `models3d.js` (buildings, units, improvements),
    `wonders3d.js` (wonders, natural wonders), `cities3d.js` (each country's houses, halls and capital
    landmark; growth), `world3d.js` (land, rivers, what stands where). `app.js` `sync3()` feeds it. Past `FAR` (40)
    the map draws a plainer build of each block, made ahead of time while the map is still;
    the cloud pattern is drawn once into a picture.
    `map_3d: false`, no WebGL2 or a lost graphics card falls back to the flat map.
- `server/server.py`  -  Flask + SQLite; deploy like the Realm Battle server

## Status

Phase 1: map, cities, build queues, tech tree with eurekas, wonders, gold
rushing, public and private matchmaking, three victory paths, and Envoys that
conduct Cultural Missions. Not yet built: barbarians from your review backlog,
policy cards, guilds, or pillaging.


## Maps

Maps are square and grow with the player count, about 320 tiles per player:
26x26 for 2 players up to 44x44 for 6. The creating client picks the size, the
server stores it, and every player regenerates the same map from the seed and
that size. Games created before this keep the original 24x16 map. The server
refuses clients older than 0.4.0 from joining a scaled-map game, because they
would generate the old map.

Land is always one connected continent and every start is on it. Mountains cost
3 steps to cross (units on them see one tile further) and form broken ranges
with hills between them rather than one solid block.

## Nothing you earn is thrown away

- A city with an empty build list saves its production and spends it on the next
  thing you add. Idle cities are flagged on their card and in the top bar.
- Gold is kept up to a treasury limit (150 + 50 per city, plus 75 for each
  Bank). In games made with 0.39 or later, gold over the limit is lost, during
  the day as well as overnight; older games turn it into culture at 1 per 4.
- Land is bought with gold in games made with 0.39 or later (culture before).
  A Mint (Currency) turns up to 15 culture a day into gold at 6 gold each, and
  every Mint adds to that daily amount.
- Faith was folded into gold (it came from relearning, bought things at about 4 a
  day, and duplicated gold). Old saves convert leftover faith at 2 gold each, the
  same buying power.
- Science earned after the last tech adds a point of score per 10.

The game never picks builds or research for you to achieve this.

## Winning

There are three victories; the first player to reach any of them wins. If time
runs out, whoever is closest to any victory wins (then total progress, then
total progress). The Race tab shows everyone's progress on each.

### Science Victory

Research **Chemistry**, then complete the **Global Clinical Trial**
project in any city. The final technology requires 20 earlier technologies
across medicine, engineering, economics and observation, so this victory uses
most of the tree without requiring every optional branch. Research accounts for
75% of its Race progress; the clinical trial is the final 25%.

The research path is the same length in every game, so games shorter than 10
days earn science faster in proportion: 1.43x in a 7-day game, 2x in a 5-day
one. Without it the Science Victory couldn't be finished in a week.

The trial costs 160 production in a seven-day game, scales with game length and
cannot be bought with gold. This keeps cities and production relevant after the
research phase.

### Wonders

Wonders support the three victories rather than providing a victory of their
own. In games created with 0.10 or later, each wonder is globally unique: the
first player to complete it owns its trait and nobody can build a copy. If two
players finish between syncs, the loser receives all invested production back.

| Wonder | Supports | Trait |
|---|---|---|
| Great Library | Science | +0.2 science per correct review |
| Oracle of Delphi | Science | +0.25 science per mature correct review |
| Pyramids of Giza | Frontier | Settlers cost 15% less |
| Colossus | Frontier | Land claims cost 15% less culture |
| Angkor Wat | Renown | +8 culture and renown after meeting the daily review target; one missed-day streak protection |
| Big Ben | Flexible | Gold grows 5% each night |
| Stanford University | Science | +0.15 science per correct review; Clinical Trial costs 20% less |
| Colosseum | Renown | Culture buildings produce 15% more culture and renown |
| Royal Observatory | Frontier | Cities can claim land up to 4 tiles away |

Any owned city can build a wonder. Its site must be an owned tile 2-3 tiles from
that city and must meet the wonder's placement rule:

| Wonder | Site requirement |
|---|---|
| Great Library | Plains or grassland |
| Pyramids of Giza | Desert |
| Angkor Wat | Forest |
| Colossus | Coast |
| Oracle of Delphi | Hills or mountain |
| Big Ben | River tile |
| Stanford University | Tundra |
| Colosseum | Plains or grassland with a river |
| Royal Observatory | Hills or mountain |

Each additional wonder costs 8% more. Gold can finish one only after it is half
built. A rival can pause an unfinished wonder by taking its site; completed
wonders are safe.

### Renown Victory (culture)

Earn a minimum amount of renown (322 in a 7-day game, 428 in a 10-day one: 46
a day in a week, climbing more gently in longer games) and 1.5x as much as every
other player who is still playing. Other players rarely build culture buildings,
so the minimum is what decides it; at 350 Renown players finished 7-day games at
260-300 and almost never won.

- Renown is the culture your culture buildings (Monument, Amphitheater, Hall of
  Records) and Angkor Wat have made all game. It never goes down when you spend
  culture, and the daily culture for reviewing, the streak bonus and gold
  overflow don't count.
- Envoys unlock with Rhetoric and have three Cultural Missions. Each city may host
  one mission per player; your cities give 8 renown and rival cities give 12.
- It used to be the culture you were holding. That made blocking free: every
  player earns some culture just by reviewing, so anyone could stop a Renown
  player by not spending it. Now blocking takes culture buildings or wonders,
  which still pay the blocker back in culture to spend.
- Culture no longer comes from your Anki streak (it gave long-time users up to
  four times as much); the daily culture and streak bonus count only this game.
- Gold over the treasury limit used to become culture at 1:4; from 0.38 it is
  lost, since a full treasury had become a second source of culture.

### Frontier Victory (territorial control, 0.18+)

In new games, own the land target and support it with today's reviews, then
keep it through the nightly upkeep. The capital starts with its usual seven
nearby tiles; later cities take their centre and up to two adjacent unclaimed land tiles.
Population improves a city's output but no longer claims free land. Settlers
therefore open new fronts rather than supplying most of the victory target.
The target is 80% of the earlier land-total target to compensate for the
smaller city footprints.

The Survey Office, unlocked with Surveying after Sailing, reduces claim costs by 20% within
three tiles of its city; overlapping offices do not stack. Watchtowers reduce
local upkeep and reveal rival Frontier progress. Walls and fortification
protect valuable border land. Culture still buys tiles, and capturing an
unprotected rival tile helps twice: it raises your total and lowers theirs.
Cartography follows Surveying and unlocks Outposts and the Royal
Observatory. Games started before 0.19 keep the Survey Office on Cartography;
games started in 0.19 keep Surveying and Cartography as parallel branches.

### Legacy Frontier Victory (paired provinces, 0.17)

Establish three provinces. Each joins two cities no more than six tiles apart
with connected territory, at least 24 combined land tiles, and at least six
combined population, and one local objective (Farm, Monument, or Watchtower).
A city belongs to one province only. City growth does
not claim the second ring for free in these games.

- Cities claim land as they grow. Culture buys tiles next to your land within 3
  of a city; each one makes the next cost more.
- Culture can also take another player's tile, for 2.5x the price. That's the
  contest: it's a double swing. Land right next to a city, tiles a city works,
  land within 2 tiles of a city with Walls, and tiles that changed hands in the
  last day can't be taken. The server checks all of this and refunds anything
  it turns down.
- A rival Outpost within 2 tiles of a province disputes it, so it stops counting
  toward victory. Fortifying every affected border tile neutralizes the dispute;
  taking the Outpost tile removes it.
- Land needs upkeep every night, in reviews and gold. Holding the full target
  takes 120% of your usual day and 120 gold before defenses. A usual day of
  review gold is about 50, so holding a large territory takes Markets, Banks or
  Trade goods. Land itself is cheap (1.5 culture plus 0.05 per tile bought), so
  the gold to keep it is the real limit. Land only counts toward the victory once
  last night's upkeep paid for it (state.frontier_land), and the victory needs
  today's reviews and tonight's gold as well, both when the land target is first
  held and when the win is awarded the next day. Both use convex power curves:
  half the target takes 30% of a day and 26 gold, while 125% takes about 188% of
  a day and 196 gold. Placed Watchtowers lower the
  effective land count before the curve, so their savings grow as an empire
  approaches the target. Walls still defend nearby land from rivals and enable
  fortification, but do not reduce upkeep. Overnight, land that yesterday's reviews or tonight's gold
  couldn't hold goes back to unclaimed: a quarter of the shortfall, never more than a tenth of your land, outer unworked
  tiles first, never the tiles next to a city. A growing city doesn't reclaim it
  for free; it has to be bought back with culture.

Games made before 0.15 keep the original single land-total victory.
Games made with 0.15 retain the one-city province rules. Games made with 0.16
retain paired provinces without local objectives. In 0.17 and 0.18 games,
Settlers cost 40 production plus 2 per existing city, land claims start at 3.5
culture and rise by 0.14. Only 0.17 paired-province games use an upkeep target
40% above the old land target. The Renown minimum is 75% of the earlier target
to offset slower city growth.

### Tuning

Two harnesses, both headless:

- `python3 tools/balance_sim.py` plays one committed bot per victory alone on a
  map: how fast can it win with nobody in the way? At the usual pace in a 7-day
  game: Wonders 7.5, Renown 7.0, Frontier 6.5 (alone, nobody takes your land).
  Collection size and deck type don't change the results.
- `python3 tools/race_sim.py` puts the bots on the same map at once, every
  pairing and a three-way game, seats rotated, over 8 maps. With blocking on,
  a bot that sees a rival more than halfway to a victory (and ahead of itself)
  spends effort stopping it. This is what the numbers are tuned against (see
  the table below).

An earlier pass found Wonders won 15 of 16 two-player games because nothing
anyone did could slow it down, and Renown won none.

### Blocking each victory

Each strategy's natural byproduct slows another, and every victory has a direct
block that isn't wasted effort:

- **Science:** research cannot be removed. Rivals can race for the globally
  unique Great Library, Oracle or Stanford University, or pursue a faster Renown or
  Frontier finish while the Science player completes the clinical trial.
- **Wonders:** while one is being built, taking its site with culture puts it
  on hold. Only fortifying protects the site. Completing a globally unique
  wonder first permanently denies its trait to rivals.
- **Renown:** earn renown yourself with culture buildings or wonders. Blocking
  no longer happens by accident: in the head-to-head sim a Renown player reaches
  the victory about as often with blocking on as off.
- **Frontier:** research **Cartography** (55 science in all, through Pottery and Sailing), then
  plant an **Outpost** (35 production, at most 2) on open land at
  their border, then take their unprotected tiles next to it with culture, at 2x
  the claim price instead of 2.5x and without bordering them. Nobody else can
  claim the open land next to an outpost either. The first version only walled
  off open land and did nothing (their land was already claimed by the time
  they were a threat); the reach version cut Frontier wins by more than half.
  Putting Outposts behind a tech makes science part of blocking: a blocker who
  starts researching only when it's time to block gets there too late (at 100
  science after Writing, Wonder players reached the victory 3x as often). The
  sim's blockers start on Cartography once a rival is 30% of the way to Frontier
  or Wonders; Renown players don't, since the detour costs them their culture
  techs (when they did, Renown stopped winning at all).

Head-to-head results (`tools/race_sim.py`, 8 maps, seats rotated, with
Outposts behind Cartography, gold paid as you review, and Builders):

| Wins | Wonders | Renown | Frontier |
|---|---|---|---|
| 2 players, blocking on (48) | 21 | 9 | 18 |
| 3 players, blocking on (24) | 10 | 5 | 9 |
| 2 players, blocking off (48) | 11 | 21 | 16 |
| 3 players, blocking off (24) | 7 | 12 | 5 |

With the old 13-tech tree (same Builders): 22/13/13, 10/6/8, 14/19/15 and 9/10/5.
Before Builders: 18/9/21, 8/6/10, 17/14/17 and 10/3/11. Small shifts like these
come and go with any change; the sim has no luck, so a day's difference flips games.

### Tech tree

30 techs in four eras. Most unlock one thing; costs are deliberately low enough
that a normal seven-day player can explore a substantial part of the tree.
Chemistry requires 20 earlier technologies and is the 21st technology
on its shortest path. Other techs give bonuses instead: Agriculture (+10%
food), Mining (chops +10), Animal Husbandry (improvements +1), The Wheel (units
earn steps 50% faster), Bronze Working (Builders get a third charge), Sailing
(units see 1 further), Irrigation (river tiles +1 food), Trade (+10% gold),
Mathematics (+0.25 science per mature card), Machinery (+10% production),
Printing Press (culture buildings +20% culture and renown) and Sanitation
(+25% to everything reviews make). Side-tech effects merge with building effects
(`yields.collect_effects`). Every tech has a eureka. Since 0.37 each tech draws
one of two goals per match from `rules.EUREKA_POOLS_037`, harder the deeper the
tech sits: study goals climb from a run of 15 correct answers to 40 and from a
quarter of your usual reviews to 150%, and game goals ask for something you set
out to do rather than something you'd have anyway.

Tuning against the old tree in race_sim found:

- Renown's victory is a knife edge. A Library at 70 science compounded into
  earlier culture buildings and Renown won 28 of 48 two-player games; the
  Library is back at 130 (on Literacy).
- The other strategies rely on the Colossus coming with Pottery; behind Sailing it
  tilted every pairing.
- Side techs cost 50-80: cheaper, computer players' leftover science drifted into them.
- A computer player drops Trade goods as soon as anything its strategy builds is
  available. It used to check only culture buildings and wonders, which had
  worked only because the Colossus unlocked with Pottery.

### Scouts

A Scout moves 30 steps in all (forest and hills cost more), then it's gone. It
reveals about 6 tiles a step, so one Scout sees roughly a quarter of a 2-player
map and a tenth of a 6-player one. Before this one Scout explored the whole map.

### Natural wonders and villages

Every map has natural wonders (2 plus one per player, up to 8) and villages
(one per 60 tiles of the main continent: 8 on a 2-player map, 23 on a 6-player
one). None are within 4 tiles of a start.

- **Natural wonders**: there are 20 kinds (12 in games made before 0.58), so each map has a different mix, and
  most cover 2 or 3 tiles. Each has its own picture on the map.
  - Seeing one is enough: everyone who finds it gets its bonus for the rest of
    the game (about half a side tech, e.g. Matterhorn +0.15 science per
    mature card, Great Sand Dunes +3 culture a day). Every first discovery also
    inspires that empire for 10 spendable culture; this does not add Renown.
  - Working its tiles gives extra yield (about an improvement and a half), and
    the tiles next to it get a smaller bonus, so it's worth settling nearby. No
    city can be built on one.
  - Half of them help units that stand on or next to them: Matterhorn,
    Monument Valley and Zhangjiajie Pillars let units see further; Old Faithful and
    Ha Long Bay give a visiting unit free steps, Torres del Paine a Scout more
    steps, and Sequoia Grove a Builder another charge (once per unit).
- **Villages**: move any unit onto one. The first player to arrive gets a
  one-off reward and the village is gone for everyone: 30 gold, 25 science,
  20 culture, 25 production or food for the nearest city, a map of the land
  within 5 tiles, or 12 more steps for the Scout that found it. Online, the
  server decides who got there first, so the reward arrives on the next sync
  (which starts at once). Scouts exploring on their own go up to 6 steps out of
  their way for a village they've seen.

Both show a popup when found. Computer players collect them by the same rules,
though they don't scout for them.

### Builders

A Builder (50 production) is temporary: 2 charges, then it's gone. Each charge is
spent on the tile it stands on:

- **Improve** a tile you own: Farm (grassland or plains, +3 food), Mine
  (hills, +2 production) or Camp (forest, +3 gold). Improvements belong to the
  tile, so a tile someone takes keeps its farm.
- **Chop** a forest you own: it becomes plains and the nearest city within 3
  tiles gets 20 production.
- **Help** a wonder being built on that tile (or in the city, without wonder
  sites): +10% of its cost, at most 20% per wonder from Builders. Needs
  **Architecture**, and each Builder can spend only one of its charges this way.

What a Builder did is stored in the empire (`improvements`, `chopped`), synced
with it, and put on everyone's map by `state.apply_tile_changes`. Tile yields are
small next to reviews (a usual day is about 100 production), which is why the
bonuses are a few points rather than +1. Tuning: the first numbers (cost 40,
chop 25, help 15% up to 30%) made Wonders win 28 of 48 two-player games and
Renown none of the 3-player ones. Cheaper Builders always tilted games toward
Wonders; at 50 they're about break-even in mirror matches (the same strategy
with and without them), so they're a choice, not a must-build.

## On the review screen

A small pill in the lower left of the review screen (config `review_hud`: a
corner or "off", or pick a corner from its hover panel) shows today's reviews against your usual amount and one line: land at
risk tonight, else a city with nothing to build, else what finishes next
("Library in 23"). Hovering shows builds, research, units on the move, land
upkeep and the race; clicking opens the game. For five seconds after something
happens (a build finishes, a new day, reaching your usual amount, a rival taking
your land) the pill shows it instead. It sits in a shadow root so card
templates can't restyle it, and "Hide" turns it off until Anki restarts.

With the Elemental add-on's Live Stats on, the game joins that pill instead of
showing its own. Elemental offers this as `mw.elemental` (its `companions.py`).

Build counts are exact: production per review depends only on how many reviews
you've done today, not on the answer (tests check the build finishes on exactly
that review). Research counts are an estimate from today's answers so far.

## Public and private games

Private games keep the original code-only flow. Public games appear in the
lobby browser and start automatically when every seat is filled. Browse public
games lists the waiting public games your version can join. The list exposes only
the game code, host display name, length, seat count and number of computer
players; player ids and review baselines are not listed.

Seat assignment runs inside an immediate SQLite transaction so simultaneous
joins cannot overfill a game or receive the same starting slot. Abandoned
public lobbies expire after 24 hours, and a waiting-room host who leaves hands
control to the next human player. Someone who leaves a game already under way
is replaced by a Normal computer player that carries on their empire, as long
as another person is still playing.

## Computer players

Computer players fill seats in any online game: pick how many when you create
the game (fill every other seat to play solo, and it starts straight away), or
add and remove them in the waiting room. They run on the server, so they play
against friends too and keep going while you're offline between syncs.

- **Same brain as the sim.** `ai.Brain` is what `tools/race_sim.py` plays with,
  so the balance numbers above describe what you're playing against. Each goes
  for one victory (a game's computers spread across the three) and, on Normal
  and Hard, blocks whoever is more than halfway to a victory and ahead of it.
- **No cheating.** A computer sees only what a person's client sees (the claims
  map and everyone's public empire), its tile purchases go through the same
  `_take_tiles` checks, and its units walk.
- **Difficulty follows the people in the game.** A computer's day is worth a
  share of what the people's reviews were worth that day (`ai.bot_pace`), counting
  the half-value reviews past twice your usual amount. Through the day it keeps level
  with how far the people have got; when a day ends it settles up on the day they
  actually had (clients sync `last_day_pace`, so reviews that synced late still
  count). Have a short day and the computers do too; nobody reviewing, nobody
  moves. Nothing runs in the background: computers catch up whenever someone in
  the game syncs, and start a new day once a person reaches it.
- **Tuning** (race_sim, against a player who blocks, at different shares of their
  usual reviews). Easy's share changes with pace to stay near 20%:

| Level | Share of your day's worth | Blocks | Computer wins, you at 70% | 90% | 100% | 120% |
|---|---|---|---|---|---|---|
| Easy | 74-91% | no | 22% | 22% | 20% | 22% |
| Normal | 98.5% | yes | 44% | 42% | 40% | 42% |
| Hard | 110% | yes | 68% | 88% | 85% | 72% |

  The sim has no luck, so a small edge wins very consistently; people vary more.
  The game itself never tells players how often they'll win.
