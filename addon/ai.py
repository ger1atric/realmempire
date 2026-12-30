"""Computer players.

The same decisions drive the head-to-head balance sim (tools/race_sim.py) and the
computer players the server runs in real games, so what the sim says about how
strong they are is what people actually play against.

Pure game logic: no Anki, no Flask, no database. A Brain plays one empire, given a
View of the game: the map, what the other players show publicly, and a way to ask
whether a tile it bought really went through.
"""
import functools
import math
import random

try:
    from . import mapgen, rules, state, yields
except ImportError:
    import mapgen, rules, state, yields  # noqa: F401,E401

# How hard each difficulty plays: `reviews` is the share of the people's reviews
# a computer player does each day. It follows the people in the game, so a short
# day for you is a short day for it too. (This replaced a share of each day's
# *value* after diminishing returns, which kept Easy near 90% of you.)
# `block` is whether it spends effort stopping a leader.
#
# Tuned in race_sim, 10-day games, a reference player at a full day who blocks,
# against 1 / 3 / 5 bots (18 games each, about +-10 points):
#   50%: won 100 / 94 / 100%  -- Easy could not lose
#   65%: won  94 / 78 /  78%  <- Easy
#   80%: won  72 / 39 /  50%  <- Normal
#  125%: won  50 /  6 /  11%  <- Hard
#  150%: won  33 /  0 /   0%  -- several Hard bots were unbeatable
LEVELS = {
    "easy": {"name": "Easy", "reviews": 0.65, "block": False},
    "normal": {"name": "Normal", "reviews": 1.00, "block": True},   # 0.80 before 0.45
    "hard": {"name": "Hard", "reviews": 1.40, "block": True},       # 1.25 before 0.45
}
# 0.55.4+ games (paced_lengths): shares tuned so a player doing their usual day
# wins about 90% against Easy, 60% against Normal and 30% against Hard.
LEVEL_REVIEWS_PACED = {"easy": 0.64, "normal": 0.89, "hard": 1.01}   # 0.56.10: was .72/.88 (Easy and Normal further apart)
DEFAULT_LEVEL = "normal"
# A computer player reviews its level's share of its own usual day (Hard: 140%),
# whatever the people do. During a day it keeps step with their progress through
# their usual day, so it never runs ahead of them; it never follows them past it.
# (Before 0.55.4 it matched what they did, up to 2.5x: a big day of reviews gave
# every Hard bot 1.4x as many.)
MAX_PEOPLE_PACE = 1.0


# Research goals in order; prerequisites are picked up on the way (research_towards).
# Each mirrors the old 13-tech plan: Wonders went Pottery, Writing, Masonry,
# Astronomy, Currency; Renown Pottery, Writing, Drama, Rhetoric, Currency, Mathematics;
# Frontier Pottery, Writing, Drama, Masonry.
# Printing Press comes last for everyone: Renown players want its extra renown,
# and everyone else takes it to keep up with them once their own plan is done.
TECHS = {
    "science": ["literacy", "precision_oncology", "printing_press"],
    "wonders": ["pottery", "writing", "mysticism", "construction", "architecture", "astronomy"],
    "renown": ["pottery", "writing", "drama", "rhetoric", "heritage", "diplomacy", "philosophy", "printing_press"],
    "frontier": ["pottery", "writing", "masonry", "calendar", "currency", "banking", "finance",
                 "printing_press", "railroads"],
}
# Renown settles too (was 0): more cities are more culture buildings, more
# tiles by wonders and more cities for Envoys. One city left Renown bots with
# about 2 culture buildings while Frontier bots, with 4 cities, had 7.
SETTLERS = {"science": 1, "wonders": 1, "renown": 2, "frontier": 8}
# tile_production games (0.40+): a city adds its own production and its own
# culture-building output instead of taking a slice of the capital's, so
# Renown and Science settle more too.
SETTLERS_TILE_PRODUCTION = {"science": 2, "wonders": 2, "renown": 3, "frontier": 8}
BUILDERS = {"science": 1, "wonders": 2, "renown": 1, "frontier": 1}   # built by the capital once it has 2 pop
USE_BUILDERS = True     # race_sim switches this off to measure what Builders are worth
CULTURE_BUILDINGS = [("building", "monument"), ("building", "amphitheater"),
                     ("building", "hall_of_records"), ("building", "consulate")]
# 0.49+ (works): Renown comes from Works, so a Renown player wants slots. It
# adds an Archive or a Museum only once the ones it has are full, up to these.
WORK_BUILDINGS_MAX = {"archive": 3, "museum": 3}
WORKS_CULTURE_BUILDINGS = [("building", "monument"), ("building", "royal_gallery"), ("building", "amphitheater"),
                           ("building", "opera_house"), ("building", "consulate")]
BLOCK_AT = 0.5          # a rival this far along a victory is worth blocking...
BLOCK_LEAD = 0.05       # ...if they're also ahead of your own best victory
PREP_AT = 0.3           # a rival this far along Frontier or Wonders: start on the tech for Outposts
SPY_AT = 0.25
# Frontier can't be spied on but can spy: in 0.45+ games a Frontier bot takes
# Espionage after its land techs and keeps a spy coming while a rival is this far
# along Science or Renown (other bots wait for BLOCK_AT and a lead over them).
FRONTIER_SPY_AT = 0.4
FRONTIER_SPY_MAX = 99         # no cap: with walking Spies (0.45+) the walk is the limit
# 0.49+ (works): a Spy goes for a rival's Art when there's a free Art slot to
# bring it home to, unless a Science leader is this far along. Renown players
# run Covert Operations for Art, up to ART_SPIES a game.
ART_SPY_GUARD = 0.7
ART_SPIES = 3
AI_OUTPOST_SOFT_CAP = 4   # bots stop here even when the rules allow more           # a rival this far along Science is worth a finished spy
# Scouting, as a person plays it: every computer player sends a Scout out early
# to find the other players, and another when one wears out while someone is
# still unfound, up to SCOUTS a game. Until it has seen one of a rival's cities
# it doesn't know where they are, so it can't plant Outposts against them (an
# Envoy already needed a known city). Frontier players also keep a Warrior to
# catch rival settlers and Outposts near their cities.
SCOUTS = {"science": 2, "wonders": 2, "renown": 3, "frontier": 3}
WARRIORS = {"frontier": 2}   # Warriors a Frontier player builds in a game, one at a time
RENOWN_CLAIMS_PER_TURN = 2   # tiles by wonders a Renown player buys at a time
# A citizen works only land you own. Bots that didn't buy land for it (all but
# Frontier) ran out: by day 3 a size-8 capital worked 4-5 tiles, the rest of its
# citizens idle, with 100-280 gold unspent. Each turn they now buy the best food
# tile in reach of any city short of a tile for its next citizen.
# Computer players get a little gold each night that people don't: Normal bots
# lose to an attentive person (TTNDR: won on day 3 of 7), and land is where a
# bot spends gold best. Never shown. Scaled by the level's review share (Easy 26,
# Normal 40, Hard 56). 0.45: with it, 29/36/35 (without, Frontier fell to 19%).
BOT_DAILY_GOLD = 40.0
# Bots used to finish games with ~270 gold and hundreds of culture unspent.
# Gold over this cushion (plus tonight's upkeep) finishes what a city is
# building; in the last ENDGAME_DAYS days the cushion goes and each bot pushes
# its own victory with everything it has.
RUSH_CUSHION = 50
RUSH_BUYS_PER_TURN = 3
ENDGAME_DAYS = 2
# And their worked tiles pay this much more (0.45+ games; scaled by the
# level's review share like the gold: Easy 1.33x, Normal 1.5x, Hard 1.7x).
# Without it most 7-day games ran out of time with nobody near a victory.
BOT_YIELD_BOOST = 0.25
BOT_REVIEW_BOOST = 0.25      # the same for what their reviews pay (science above all)
# Only short games need it: 14-day games finished on time without help, and with
# it were won by day 7-8. Full at 7 days, none at 14, in between on a line.
BOT_BOOST_FULL_DAYS = 7
BOT_BOOST_NONE_DAYS = 14


def bot_boosts(e, level):
    """(tile, review) yield bonus for a computer player in this game."""
    if not state.dear_techs(e):
        return 0.0, 0.0
    days = int(e.get("target_days") or rules.TARGET_GAME_DAYS)
    span = float(BOT_BOOST_NONE_DAYS - BOT_BOOST_FULL_DAYS) or 1.0
    scale = max(0.0, min(1.0, (BOT_BOOST_NONE_DAYS - days) / span)) * level_share(level or DEFAULT_LEVEL, e)
    if planned(e):
        return plan_help(e, level or DEFAULT_LEVEL)[:2]
    return BOT_YIELD_BOOST * scale, BOT_REVIEW_BOOST * scale


def planned(e):
    """Whether a Planner runs this empire (see the end of this file)."""
    return bool(((e or {}).get("ai") or {}).get("plan"))


CITIZEN_LAND_SPARE = 1       # tiles kept free beyond the citizens, for the next one
CITIZEN_CLAIMS_PER_TURN = 3
CITIZEN_LAND_STRATEGIES = ("science", "renown", "wonders", "frontier")   # who does it
RENOWN_TILE_WEIGHT = 4.0     # a Renown player's citizens value a point of renown this much
ENVOYS = 2                   # Envoys a Renown player builds in a game, one at a time
GUARD_RADIUS = 4             # a Warrior chases rival units this close to its own cities
RAID_DISTANCE_COST = 0.25    # worth a raid target loses per tile of walking (0.47+)
ROAD_SCOUTS = 2         # fresh Scouts a bot will build to lay roads, once it has the tech
# Techs a computer player can't make use of. Satellites reveals rival borders;
# the brain reads the world directly, so it would be paying for what it can see.
AI_SKIP_TECHS = {"satellites"}    # unless a planned wonder needs it (Kennedy Space Center)

# Wonders. Each computer player draws its own plan at the start of the game:
# every wonder is a chance, weighted by how well it fits the player's victory
# (the wonder's `victories` in rules.py), whether it helps anyone
# (GENERAL_WONDERS), or neither. Harder players plan more of them and work
# towards them harder (see _queue_wonder and research).
GENERAL_WONDERS = ("big_ben", "mappa_mundi")   # gold that grows; a map with no fog
WONDER_APPETITE = {                 # (fits its victory, general purpose, anything else)
    "easy": (0.50, 0.25, 0.05),
    "normal": (0.75, 0.45, 0.10),
    "hard": (1.00, 0.70, 0.20),
}
PREP_STRATEGIES = ("frontier",)
LATE_WONDER_DEPTH = 6     # wonders this deep in the tree are built if possible, never planned for
MAX_BUYS_PER_TURN = 40  # a tile the server keeps refusing mustn't loop forever


# ---------------------------------------------------------------------------
# What a player can see
# ---------------------------------------------------------------------------

def _outposts_left(empire):
    """Whether a bot may plant another. Bots keep a soft limit of their own even
    though the rules no longer impose one, so they don't spend a whole game's
    production on outposts."""
    planted = len(empire.get("outposts") or [])
    cap = rules.OUTPOST_MAX if rules.OUTPOST_MAX is not None else AI_OUTPOST_SOFT_CAP
    return planted < cap


def public_player(empire, world, rivals=()):
    """Everything the brain reads about another player. The server builds the same
    shape from what clients sync, so the brain never sees anything a person couldn't."""
    built, building = state.wonder_tiles(empire)
    land = state.land_count(empire["uid"], world)
    frontier_target = empire.get("frontier_target")
    provinces = (state.frontier_provinces(empire, world, rivals)
                 if empire.get("province_frontier") else [])
    return {
        "uid": empire["uid"], "name": empire.get("name"),
        "cities": state.public_cities(empire),
        "fortified": list(empire.get("fortified") or []),
        "improvements": dict(empire.get("improvements") or {}),
        "chopped": list(empire.get("chopped") or []),
        "building_tiles": sorted((empire.get("building_tiles") or {}).keys()),
        "building_kinds": dict(empire.get("building_tiles") or {}),     # 0.56+: spy targets and Bureaus
        "wonder_tiles": sorted(built), "wonder_building": list(building),
        "outposts": [{"q": o["q"], "r": o["r"]} for o in empire.get("outposts") or []],
        "units": state.public_units(empire),
        "wonders": list(empire.get("wonders") or []),
        "renown": empire.get("renown", 0.0),
        # 0.49+ (works): the Art a Spy could take, as people's synced rows carry it.
        "art": [{"id": w["id"], "name": w["name"]} for w in empire.get("great_works") or []
                if w.get("kind") == "art"],
        "espionage": rules.SPY_TECH in set((empire.get("techs") or {}).get("researched") or []),
        "land": land,
        "frontier_land": state.frontier_land(empire, world, land),
        "wonder_progress": state.wonder_status(empire)["progress"],
        "science_progress": state.science_status(empire)["progress"],
        "frontier_provinces": sum(p["secured"] for p in provinces),
        "frontier_ready": ((state.province_frontier_ready(empire, world, frontier_target, rivals)
                            if empire.get("province_frontier") else
                            state.frontier_ready(empire, world, frontier_target, land))
                           if frontier_target else True),
        "dormant": False,
        **({"known": list(empire["techs"]["researched"]), "fireproof": bool(state.special(empire, "fire_mountains")),
            "walls": list((empire.get("kit") or {}).get("wall") or ())}
           if empire.get("country_kit") else {}),
    }


def progress(players, targets):
    """{uid: {victory: share}} for public_player-shaped rows."""
    out = {}
    for p in players:
        others = [o.get("renown") or 0.0 for o in players
                  if o["uid"] != p["uid"] and not o.get("dormant")]
        primary = p.get("science_progress") if "science" in targets else \
            float(p.get("wonder_progress") or 0) / rules.WONDER_VICTORY_COUNT
        province_mode = bool(targets.get("province_frontier"))
        frontier_value = (p.get("frontier_provinces") if province_mode
                          else p.get("frontier_land", p.get("land")))
        local_targets = dict(targets)
        if province_mode:
            local_targets["frontier"] = targets["province_frontier"]
        row = state.victory_progress(primary, p.get("renown"), frontier_value, others, local_targets,
                                     p.get("frontier_ready", True))
        if "science" not in targets:
            row["wonders"] = row.pop("science")
        out[p["uid"]] = row
    return out


class View:
    """One player's view of the game for a turn.

    others:  public_player rows for everyone else
    fresh:   tiles that changed hands too recently to be taken
    firsts:  wonder id -> uid of whoever finished it first
    walk:    units walk to where they're needed (real games); the balance sim
             drops them there instead, which is how its numbers were tuned
    confirm: confirm(key, info) -> True if a tile bought with culture went through
    took:    took(key, owner, why) after taking a tile from someone
    planted: planted() after an outpost goes down
    spy:     spy(uid) -> True if a Covert Operation landed on that player
    pillage: pillage(request) -> True if the pillage stands (0.47+; None: no raids)
    """

    def __init__(self, world, others, targets, fresh=(), firsts=None, outposts=True,
                 fortify=True, walk=True, confirm=None, took=None, planted=None, spy=None,
                 pillage=None):
        self.world = world
        self.others = list(others)
        self.targets = targets
        self.fresh = set(fresh)
        self.firsts = firsts or {}
        self.outposts = outposts
        self.fortify = fortify
        self.walk = walk
        self.confirm = confirm or (lambda _k, _info: True)
        self.took = took or (lambda _k, _owner, _why: None)
        self.planted = planted or (lambda: None)
        self.spy = spy
        self.pillage = pillage
        self.refused = set()

    def player(self, uid):
        return next((p for p in self.others if p["uid"] == uid), None)


# ---------------------------------------------------------------------------
# Reviews
# ---------------------------------------------------------------------------

def synthetic_review(i, baseline, effects):
    """Yields of the i-th review of a day for a steady player: 30% young cards,
    90% right, some relearning, spread evenly across the day."""
    young = int((i + 1) * 0.3) > int(i * 0.3)
    miss = int((i + 1) * 0.1) > int(i * 0.1)
    relearn = int((i + 1) * 0.05) > int(i * 0.05)
    return yields.review_yield(5 if young else 60, 1 if miss else (8 if young else 90),
                               1 if miss else 3, 6000, 2 if relearn else 1, baseline, i, effects)


def level_share(level, empire=None):
    """Share of the people's reviews a computer player at this level does."""
    level = level if level in LEVELS else DEFAULT_LEVEL
    if planned(empire):
        return plan_share(level, empire)
    if state.paced_lengths(empire) and level in LEVEL_REVIEWS_PACED:
        return LEVEL_REVIEWS_PACED[level]
    return LEVELS[level]["reviews"]


def bot_pace(level, people_pace, empire=None):
    """Pace a computer player reviews at when the people are people_pace of the way
    through their usual day (1.0 for a day that's over)."""
    return level_share(level, empire) * max(0.0, min(float(people_pace or 0.0), MAX_PEOPLE_PACE))


def daily_reviews(empire, level, people_pace=1.0):
    return int(round(empire["baseline"] * bot_pace(level, people_pace, empire)))


def slice_size(empire):
    """Reviews between decisions: a tenth of the usual day, as the sim plays."""
    return max(1, empire["baseline"] // 10)


def play_reviews(brain, view, upto, limit=None):
    """Review until reviews_today reaches `upto`, taking a turn every slice.
    Returns how many reviews were done (at most `limit`)."""
    e = brain.e
    done = 0
    while e.get("reviews_today", 0) < upto and (limit is None or done < limit):
        n = min(slice_size(e), upto - e.get("reviews_today", 0))
        state.remember_ticks(True)
        for _ in range(n):
            y = synthetic_review(e.get("reviews_today", 0), e["baseline"],
                                 state.review_effects(e, view.world))
            state.count_review(e, view.world, y)
            brain.research()
        state.remember_ticks(False)
        done += n
        brain.turn(view)
        me = public_player(e, view.world, view.others)
        brain.find_threat(view, progress([me] + view.others, view.targets))
    return done


def end_day(brain, view):
    """Roll the day over, then use what it brought. Returns rollover messages."""
    msgs = state.rollover(brain.e, view.world, land_target=view.targets.get("frontier"))
    brain.e["bot_boost"], brain.e["bot_review_boost"] = bot_boosts(brain.e, brain.mem.get("level"))
    if BOT_DAILY_GOLD and state.dear_techs(brain.e):      # 0.45+ games, which it was tuned for
        e = brain.e
        cap = state.treasury_limit(e)
        level = brain.mem.get("level") or DEFAULT_LEVEL
        bonus = plan_help(e, level)[2] if planned(e) else BOT_DAILY_GOLD * level_share(level, e)
        e["resources"]["gold"] = max(e["resources"].get("gold", 0.0),
                                     min(cap, e["resources"].get("gold", 0.0) + bonus))
    brain.refill(view)
    brain.spend(view)
    return msgs


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def queue_first(e, c, options, world=None):
    for kind, iid in options:
        if state.queue_item(e, c, kind, iid, world)[0]:
            return True
    return False


def to_front(city, kind, item_id):
    """Move a queued item to the head of the build list (it may already be built)."""
    queue = city["queue"]
    i = next((i for i, q in enumerate(queue) if q["kind"] == kind and q["id"] == item_id), None)
    if i:
        queue.insert(0, queue.pop(i))


def _at(k, unit=None):
    """A stand-in for a Builder on tile k, for asking what it could do there."""
    q, r = mapgen.unkey(k)
    return {"q": q, "r": r, "charges": (unit or {}).get("charges", 1),
            "helped_wonder": (unit or {}).get("helped_wonder", False)}


def city_spot(e, world, near, lo=3, hi=5, nature_weight=0.0, foxglove=()):
    """Best open place for a new city a few tiles from `near`: the most free land
    around it (plus `nature_weight` for each tile by a natural wonder, which pays
    renown when worked, and FOXGLOVE_PULL for each of these open Foxglove tiles)."""
    best = None
    reach = state.unit_reach(e, world) if e.get("new_lands") else None    # islands need boats
    for dq in range(-hi, hi + 1):
        for dr in range(-hi, hi + 1):
            q, r = mapgen.on_map(near[0] + dq, near[1] + dr)
            t = world["tiles"].get(mapgen.key(q, r))
            if reach is not None and mapgen.key(q, r) not in reach:
                continue
            if not t or not rules.TERRAIN[t["terrain"]]["settle"] or t.get("owner"):
                continue
            d = min(mapgen.distance((q, r), (c["q"], c["r"])) for c in e["cities"])
            if d < max(lo, rules.CITY_MIN_DISTANCE) or d > hi:
                continue
            land = sum(1 for tq, tr in mapgen.workable_tiles(q, r, 2)
                       if rules.is_land((world["tiles"].get(mapgen.key(tq, tr)) or {"terrain": "ocean"})["terrain"])
                       and not (world["tiles"].get(mapgen.key(tq, tr)) or {}).get("owner"))
            if nature_weight:
                land += nature_weight * sum(
                    1 for tq, tr in mapgen.workable_tiles(q, r, 2)
                    if state.tile_renown(world["tiles"].get(mapgen.key(tq, tr)) or {"q": tq, "r": tr}) > 0)
            land += FOXGLOVE_PULL * sum(1 for f in foxglove if mapgen.distance((q, r), f) <= 2)
            if t.get("wonder_craft"):          # beside a natural wonder: more to build on, sometimes a citizen
                land += 1.0 + 2.0 * (rules.WONDER_CRAFT.get(t["near_wonder"]) or {}).get("newcomers", 0)
            if e.get("country_kit") and (best is None or land + HOMELAND_PULL > best[0]):
                land += homeland_pull(e, world, q, r)
            if best is None or land > best[0]:
                best = (land, q, r)
    return (best[1], best[2]) if best else None


def paired_city_spot(e, world, near):
    """Settle beside an unpaired city when possible, anywhere on the map."""
    paired = {cid for p in state.frontier_provinces(e, world) for cid in p["cityIds"]}
    anchors = [c for c in e["cities"] if c["id"] not in paired] or list(e["cities"])
    options = []
    for c in anchors:
        for q, r in mapgen.workable_tiles(c["q"], c["r"], rules.PAIRED_PROVINCE_MAX_DISTANCE):
            spot = (q, r)
            tile = world["tiles"].get(mapgen.key(q, r))
            if not tile or not rules.TERRAIN[tile["terrain"]]["settle"] or tile.get("owner"):
                continue
            distance = min(mapgen.distance(spot, (other["q"], other["r"])) for other in e["cities"])
            if distance < rules.CITY_MIN_DISTANCE:
                continue
            path = state.land_connection_distance(world, (c["q"], c["r"]), spot)
            if path is None:
                continue
            free = sum(1 for tq, tr in mapgen.workable_tiles(q, r, 2)
                       if (t := world["tiles"].get(mapgen.key(tq, tr))) and rules.is_land(t["terrain"])
                       and t.get("owner") in (None, e["uid"]))
            free += homeland_pull(e, world, q, r)
            options.append((path, -free, mapgen.distance(near, spot), q, r))
    if not options:
        return None
    _, _, _, q, r = min(options)
    return q, r


# ---------------------------------------------------------------------------
# The brain
# ---------------------------------------------------------------------------

class Brain:
    """Plays one empire towards one victory, blocking leaders if `block`.

    Everything it has to remember between turns lives in empire["ai"], so a
    computer player can be saved as JSON and picked up again later.
    """

    def __init__(self, empire, strategy=None, block=None, rng=None, level=None):
        self.e = empire
        mem = empire.setdefault("ai", {})
        if strategy:
            mem["strategy"] = strategy
        if level:
            mem["level"] = level
        self._land = None
        mem.setdefault("strategy", (rng or random).choice(rules.VICTORIES))
        if block is not None:
            mem["block"] = bool(block)
        mem.setdefault("block", True)
        mem.setdefault("made", 0)
        mem.setdefault("threat", None)
        mem.setdefault("prep", False)
        mem.setdefault("blocks", 0)
        mem.setdefault("builders", 0)
        self.mem = mem

    @property
    def strategy(self):
        return self.mem["strategy"]

    @property
    def smart(self):
        """Hard computer players plan ahead (for wonders, so far); the rest take
        what's in front of them."""
        return self.mem.get("level") == "hard"

    def turn(self, view):
        self._land = view.world
        wishes = self._tile_weights()
        if wishes:
            self.e["tile_weights"] = wishes
        self.e["bot_boost"], self.e["bot_review_boost"] = bot_boosts(self.e, self.mem.get("level"))
        if state.trial_unlocks(self.e):
            state.note_foxglove(self.e, view.world)
            self._trial_pick()
        if self.e.get("country_kit"):
            state.kits.note_rivals(self.e, view.others)
            self._powers(view)
        self.refill(view)
        if state.mint_status(self.e) and not self._saving_culture(view.world):
            state.mint_gold(self.e)      # culture into gold for land (0.39+ games)
        if self.strategy == "science":
            self._fund_research()
            self._run_experiments(view)
        if self.strategy == "renown" and state.works_game(self.e):
            self._buy_works(view)
        if state.trial_unlocks(self.e):
            self._claim_foxglove(view)
        self.spend(view)
        self.work_scouts(view)
        self.work_warriors(view)
        self.work_builders(view)
        self.work_envoys(view)
        self.act_on_threat(view)
        self._frontier_spies(view)
        self._art_spies(view)
        self._bureau(view)
        self.use_spy(view)

    # -- what its country does its own way (0.70+ games, kits.py) -----------------
    def _powers(self, view):
        """The small choices a country's power asks for, once a turn."""
        e, world, kits = self.e, view.world, state.kits
        gold = e["resources"].get("gold", 0.0)
        now = kits.view(e, world) or {}
        if "palace" in now:
            kits.pick_palace(e, {"science": "science", "renown": "prod"}.get(self.strategy, "gold"))
        if "star" in now and now["star"]["ready"]:
            has = now["star"]["choices"]
            best = max(sorted(has), key=lambda r: has[r])
            if has[best] > has.get(now["star"]["pick"], 0):
                kits.pick_star(e, world, best)
        if "tulips" in now:
            price, held = now["tulips"]["prices"][-1], now["tulips"]["held"]
            if price <= 9 and gold > 60:
                kits.tulips(e, int((gold - 40) // price))
            elif price >= 16 and held:
                kits.tulips(e, -held)
        if "fleet" in now and not now["fleet"]["away"] and gold >= 105 and self.days_left_plain() > 2:
            kits.send_fleet(e, "far")
        for o in (now.get("souk") or {}).get("offers") or ():
            want = {"science": ("science",), "renown": ("culture",)}.get(self.strategy, ()) + ("prod",)
            if o["gone"] or (o["give"] == "culture" and self.strategy == "renown") or (o["get"] not in want and o["give"] == "gold"):
                continue
            if e["resources"].get(o["give"], 0.0) >= o["pay"] + (40 if o["give"] == "gold" else 0):
                kits.souk(e, world, o["i"])
        if "store" in now and now["store"]["open"]:
            left = self.days_left_plain()
            kits.set_share(e, 10 if left > 2 else 0)
            busy = [c for c in e["cities"] if c.get("queue") and c["queue"][0]["kind"] in ("building", "wonder")]
            if busy and now["store"]["amount"] >= (100 if left > 2 else 1):
                kits.spend_store(e, world, max(busy, key=lambda c: (c["queue"][0]["kind"] == "wonder", c.get("pop", 1), c["id"])))
        if "bank" in now and self.strategy == "renown":
            for kind in ("art", "writing"):
                for c in e["cities"]:
                    if (state.free_work_slots(e, c, kind) > 0
                            and e["resources"].get("gold", 0.0) >= kits.work_gold(e, kind, c) + 60):
                        state.commission_work(e, c, kind, gold=True)
        if "games" in now and now["games"]["open"] and gold >= now["games"]["stake"] + (20 if self.strategy == "renown" else 120):
            kits.hold_games(e)
        if kits.has(e, "royal_scholar") and self.strategy == "science":
            taught = (e.get("kit") or {}).get("scholars") or ()
            if (len(taught) < len(e["cities"]) and not any(u["type"] == "warrior" for u in e["units"])
                    and e["resources"].get("culture", 0.0) >= state.envoy_culture(self.e)):
                state.buy_envoy(e, world, next(c for c in e["cities"] if c["id"] not in taught))
        if self._films_left(world) and self.strategy != "renown" and not any(u["type"] == "warrior" for u in e["units"]) \
                and e["resources"].get("culture", 0.0) >= state.envoy_culture(self.e):
            state.buy_envoy(e, world, e["cities"][0])

    def _films_left(self, world):
        """How many more films the sights it knows of are good for."""
        spec = state.special(self.e, "film_crew")
        if not spec:
            return 0
        known = set(self.e.get("explored") or ())
        sights = len(self.e.get("wonders") or ()) + sum(k in known for k in world.get("natural_wonders") or ())
        return max(0, min(spec["most"], sights) - len((self.e.get("kit") or {}).get("films") or ()))

    def _saving_culture(self, world):
        """Culture it wants for Envoys of its country's own, so none goes to the Mint."""
        e = self.e
        if not e.get("country_kit") or self.strategy == "renown" or rules.UNITS["warrior"]["tech"] not in e["techs"]["researched"]:
            return False
        return bool(self._films_left(world)) or (self.strategy == "science" and bool(state.special(e, "royal_scholar"))
                                                 and len((e.get("kit") or {}).get("scholars") or ()) < len(e["cities"]))

    def days_left_plain(self):
        return int(self.e.get("target_days") or rules.TARGET_GAME_DAYS) - int(self.e.get("day") or 1) + 1

    def _kit_scout(self, u, view):
        """A Scout of its country's own, or on the Silk Road: somewhere worth going, once
        it knows of one. True if it has a job."""
        e, world, kits = self.e, view.world, state.kits
        opt = kits.unit_option(e, u, world)
        if opt and opt["ok"]:
            return kits.use_unit(e, u["id"], world)[0]
        k, explored = e.get("kit") or {}, set(e.get("explored") or ())
        rival = [x for x in e.get("rival_homes") or () if x in explored]
        spots = []
        if kits.houses_open(e) and len(k.get("houses") or ()) < min(len(e["cities"]), kits.has(e, "hanse_merchant").get("most", 99)):
            spots = [x for x in rival if x not in (k.get("houses") or {}).values()]
        elif kits.has(e, "camel_caravan"):
            spots = [x for x in rival if x not in (k.get("caravans") or ())]
        elif kits.has(e, "silk_road"):
            spots = [x for uid, x in (e.get("rival_capitals") or {}).items() if x in explored and uid not in (k.get("silk") or ())]
        elif kits.has(e, "chasqui"):
            spots = [mapgen.key(c["q"], c["r"]) for c in e["cities"] if (k.get("runs") or {}).get(c["id"]) != e.get("day")]
            if len(e["cities"]) < 2:
                spots = []
        elif kits.has(e, "steam_power"):              # a railway between its own cities
            if state.empire_effects(e).get("scout_roads"):
                spots = [mapgen.key(c["q"], c["r"]) for c in e["cities"] if state.road_partners(e, c) < len(e["cities"]) - 1]
        elif kits.has(e, "pochteca"):
            sites = [(x, x) for x in world.get("volcanoes") or ()] + list((world.get("natural_wonders") or {}).items())
            spots = [n for x, name in sites if x in explored and name not in (k.get("sights") or ())
                     for n in mapgen.neighbor_keys(x) if n in explored and n in world["tiles"]
                     and rules.is_land(world["tiles"][n]["terrain"])]
        if e.get("new_lands"):
            reach = state.unit_reach(e, world)
            spots = [x for x in spots if x in reach]
        here = (u["q"], u["r"])
        spots = sorted((x for x in spots if mapgen.unkey(x) != here), key=lambda x: (mapgen.distance(here, mapgen.unkey(x)), x))
        if u.get("kit_goal") in spots and u.get("goal"):
            return True
        for x in spots[:3]:
            if state.send_unit(e, world, u["id"], *mapgen.unkey(x))[0]:
                u["kit_goal"] = x
                return True
        return False

    def _kit_scouts(self, view):
        """How many Scouts more than usual its own kind of Scout is worth."""
        e, kits = self.e, state.kits
        if kits.houses_open(e):
            known = sum(len(self.known_cities(o)) for o in view.others)
            return min(len(e["cities"]), known, 4, kits.has(e, "hanse_merchant").get("most", 99))
        if kits.has(e, "steam_power"):
            return int(bool(state.empire_effects(e).get("scout_roads")) and any(state.road_partners(e, c) < len(e["cities"]) - 1 for c in e["cities"]))
        return sum(bool(kits.has(e, x)) for x in ("camel_caravan", "chasqui", "pochteca", "silk_road"))

    # -- the clinical trial (0.68+ games) --------------------------------------
    def _trial_pick(self):
        """Phase I is done: choose what it unlocks."""
        if state.trial_done(self.e) >= 1 and not state.trial_pick(self.e):
            state.choose_trial_pick(self.e, self._best_pick())

    def _best_pick(self):
        return self.strategy if self.strategy in rules.TRIAL_PICKS else "science"

    def _foxglove_wanted(self):
        """Foxglove tiles this player wants to own: for its Apothecaries, and one for
        the last phase of a Science victory."""
        e = self.e
        if state.trial_pick(e) == "science":
            return rules.TRIAL_NEEDS["science"]
        return int(self.strategy == "science" and state.trial_done(e) >= 1)

    def _claim_foxglove(self, view):
        """Buy the nearest Foxglove tile, or the land on the way to it."""
        e, world = self.e, view.world
        if len(state.open_foxglove(e, world)) >= self._foxglove_wanted():
            return
        price = state.claim_cost(e)
        if state.land_budget(e) < price:
            return
        spots = [k for k in world.get("foxglove") or () if world["tiles"][k].get("owner") is None]
        opts = {k: v for k, v in state.claimable_tiles(e, world, view.others, view.fresh).items()
                if not v["take"] and k not in view.refused}
        best = None
        for s in spots:
            for k, info in opts.items():
                d = mapgen.distance(mapgen.unkey(k), mapgen.unkey(s))
                if d <= 3:
                    row = (d, info["cost"], k)
                    if best is None or row < best:
                        best = row
        if best and best[1] <= state.land_budget(e) and self._claim(view, best[2], why="site"):
            state.note_foxglove(e, world)
            for c in e["cities"]:
                state.reassign_worked(e, world, c)

    def _foxglove_open(self, world):
        """Where a Science player still short of Foxglove could settle beside some."""
        e = self.e
        if self.strategy != "science" or not state.trial_unlocks(e):
            return ()
        tiles = [(mapgen.unkey(k), world["tiles"][k].get("owner")) for k in world.get("foxglove") or ()]
        mine = {mapgen.unkey(k) for k in state.open_foxglove(e, world)}
        reach = sum(1 for at, owner in tiles if at in mine or (owner is None and any(
            mapgen.distance(at, (c["q"], c["r"])) <= 3 for c in e["cities"])))
        return () if reach >= rules.TRIAL_NEEDS["science"] else [at for at, owner in tiles if owner is None]

    def _apothecary_spots(self, world):
        """Foxglove tiles of ours still waiting for an Apothecary."""
        if state.trial_pick(self.e) != "science":
            return []
        return [k for k in state.open_foxglove(self.e, world)
                if world["tiles"][k].get("improvement") != "apothecary"]

    def _keeps(self, k):
        """Foxglove a Science player saves for an Apothecary: nothing else is built there."""
        return (self.strategy == "science" and state.trial_done(self.e) < 2
                and state.on_foxglove(self.e, self._world["tiles"].get(k)))

    def _on_an_island(self):
        """0.64+ games: most of the world is over the water, so Sailing comes early."""
        e = self.e
        if (not e.get("new_lands") or not self._land or "sailing" in e["techs"]["researched"]):
            return False
        if "island" not in self.mem:
            group_of, groups = mapgen.landmasses(self._land["tiles"])
            home = group_of.get(mapgen.key(e["cities"][0]["q"], e["cities"][0]["r"])) if e.get("cities") else None
            self.mem["island"] = (home is not None and
                                  len(groups[home]) < 0.6 * sum(len(g) for g in groups))
        return self.mem["island"]

    def _tile_weights(self):
        """Renown players work the tiles beside wonders: renown is the victory."""
        return {"renown": RENOWN_TILE_WEIGHT} if self.strategy == "renown" else None

    # -- research and production --------------------------------------------
    def research(self):
        tech = self.e["techs"]
        plan = TECHS[self.strategy]
        if self.strategy == "frontier" and self.e.get("territory_frontier"):
            plan = (["surveying"] if self.e.get("survey_branch") else []) + [
                "cartography", "calendar", "masonry", "currency"]
            if self.e.get("gold_land"):
                # Land costs gold: Mints (Currency) turn culture into it.
                plan = [t for t in plan if t != "currency"]
                plan.insert(1 if self.e.get("survey_branch") else 0, "currency")
                # And Banks hold the gold a big empire's upkeep needs (this plan
                # used to leave Banking out, so no Frontier player ever built one).
                # 0.56.4: then Finance (a Stock Exchange's treasury and interest),
                # which it never reached otherwise. Railroads came next, but the
                # Machinery detour cost Frontier bots wins (bots-only 26%).
                plan = plan + ["banking", "finance"]
        if self.e.get("city_projects") and self.strategy == "frontier":
            plan = list(plan) + ["trade"]               # Trade goods
        if self.e.get("city_projects") and self.strategy == "renown":
            plan = list(plan) + ["pageantry"]           # Festival
        if self.strategy == "frontier" and self.e.get("espionage") and state.dear_techs(self.e):
            plan = list(plan) + [rules.SPY_TECH]        # spies at Science and Renown leaders
        if self.strategy == "renown" and self.e.get("espionage") and state.works_game(self.e):
            plan = list(plan) + [rules.SPY_TECH]        # spies to steal Works of Art
        if self.strategy == "frontier" and state.pillage_game(self.e):
            plan = list(plan) + ["tactics"]             # a third charge for every Warrior
        if state.rules_052(self.e):
            # 0.52+: the Opera House has its own tech; Science and Renown players
            # guard against Spies with Counterintelligence.
            if self.strategy == "renown":
                plan = [("music_theory" if t == "printing_press" else t) for t in plan] + ["printing_press"]
        if ((state.rules_052(self.e) or state.spy_missions(self.e)) and self.e.get("espionage")
                and state.trial_phases(self.e) and self.mem.get("rival_spies")):
            # Counterintelligence (its Intelligence Bureau in 0.56+ games) once
            # rivals have Spies: before the Trial's capstone (Science) or the late
            # Printing Press (Renown), as soon as it can (Frontier, against revolts).
            last = {"science": "precision_oncology", "renown": "printing_press"}.get(self.strategy)
            at = plan.index(last) if last in plan else len(plan)
            plan = list(plan[:at]) + [rules.COUNTER_INTEL_TECH_052] + list(plan[at:])
        if self.e.get("improvement_upgrades") and self.strategy in ("frontier", "renown"):
            # Hydraulics: upgraded Farms and Mines once the essentials are in.
            plan = list(plan) + [rules.UPGRADE_TECH]
        if self.strategy == "frontier" and self.e.get("province_objectives"):
            goals = set((self.e.get("province_pair_goals") or {}).values())
            needed = (["currency"] if "market" in goals and
                      "currency" not in tech["researched"] else [])
            needed += (["calendar"] if "watchtower" in goals and
                       "calendar" not in tech["researched"] else [])
            plan = needed + plan
        if self._on_an_island():
            plan = list(plan[:2]) + ["sailing"] + list(plan[2:])
        # Outposts are how Frontier leaders get blocked, and they need a
        # tech. Start on it once a rival is on their way, or it comes too late.
        threat = self.mem.get("threat")
        if ((self.mem.get("prep") or (threat and threat[0] == "frontier"))
                and rules.UNITS["outpost"].get("tech")):
            plan = [rules.UNITS["outpost"]["tech"]] + plan
        # Same reasoning for a Science leader: Espionage is the only answer
        # to research, and it is worth nothing once they have finished.
        if threat and threat[0] in ("science", "renown") and self.e.get("espionage"):
            plan = [rules.SPY_TECH] + plan
        # Wonder techs slot in after this many of the victory's own techs: harder
        # players go for their wonders sooner (easy once its plan is done).
        at = {"hard": 2, "normal": 3}.get(self.mem.get("level"), len(plan))
        plan = plan[:at] + [t for t in self._wonder_techs() if t not in plan[:at]] + plan[at:]
        for t in plan:
            if t not in tech["researched"]:
                if tech.get("target") != t and tech["current"] != t:
                    state.research_towards(self.e, t)
                return
        # Plan finished. Keep steering: left alone, apply_science takes the
        # cheapest available tech, and 42 bots per 24 games drifted into
        # Satellites -- 65 science for map vision a computer player already has.
        spare = [t for t in state.available_techs(self.e) if t not in AI_SKIP_TECHS]
        if spare and (tech["current"] is None or tech["current"] in AI_SKIP_TECHS):
            state.set_research(self.e, min(spare, key=lambda t: rules.TECHS[t]["cost"]))

    def _wonder_site(self, c, wid, world):
        """The site whose neighbours we can work the most of: finished, those
        tiles pay renown (state.tile_renown). None lets queue_item choose."""
        e = self.e
        if not world or not e.get("wonder_sites"):
            return None
        options = state.wonder_site_options(e, world, c, wid)
        if not options:
            return None
        built, building = state.wonder_tiles(e)
        placed, placing = state.building_tiles(e)
        busy = set(built) | set(building) | set(placed) | set(placing) | {
            mapgen.key(x["q"], x["r"]) for x in e["cities"]}

        def workable_beside(k):
            q, r = mapgen.unkey(k)
            n = 0
            for nq, nr in mapgen.neighbors(q, r):
                nk = mapgen.key(nq, nr)
                t = world["tiles"].get(nk)
                if (t and t.get("owner") == e["uid"] and nk not in busy and not t.get("chopped")
                        and any(mapgen.distance((nq, nr), (x["q"], x["r"])) <= rules.CITY_WORK_RADIUS
                                for x in e["cities"])):
                    n += 1
            return n
        # wonder_site_options lists fortified sites first; keep that as the tie-break.
        return max(options, key=lambda k: (not state.on_foxglove(e, world["tiles"][k]), workable_beside(k) + 3 * state.by_obelisk(e, k), -options.index(k)))

    def _wonder_techs(self):
        """Techs the planned wonders need that this player will work towards:
        the wonder's own, and the ones for the buildings its site needs."""
        e = self.e
        taken = set(e.get("wonders") or []) | set(e.get("rival_wonders") or [])
        out = []
        for _kind, wid in self._wonders():
            if wid in taken or not self._wonder_prep(wid):
                continue
            spec = rules.WONDERS[wid]
            need = list((spec.get("placement") or {}).get("adjacent_building") or ())
            for b in list(need):
                need += list((rules.BUILDINGS.get(b, {}).get("placement") or {}).get("on_building") or ())
            for t in [rules.BUILDINGS.get(b, {}).get("tech") for b in need] + [spec.get("tech")]:
                if t and t not in out:
                    out.append(t)
        return out

    def refill(self, view):
        e, world = self.e, view.world
        province_rows = (state.frontier_provinces(e, world, view.others)
                         if e.get("province_frontier") else [])
        for u in [u for u in e["units"] if u["type"] == "settler"]:
            if (self.strategy == "frontier" and
                    ((e.get("province_frontier") and len(e["cities"]) >=
                      (2 * rules.PROVINCES_TO_WIN if e.get("paired_provinces") else rules.PROVINCES_TO_WIN))
                     or (not e.get("province_frontier") and state.land_count(e["uid"], world)
                         >= view.targets.get("frontier", float("inf"))))):
                break
            if view.walk:
                self._walk_settler(view, u)
            elif (spot := city_spot(e, world, (u["q"], u["r"]))) and state.found_city(e, world, *spot)[0]:
                e["units"].remove(u)
        for idx, c in enumerate(e["cities"]):
            if c["queue"] and c["queue"][0]["kind"] == "project":
                # Trade goods is only filler: drop it once something this strategy
                # builds is available. (Only culture buildings and wonders used to
                # count, and Frontier never built Granaries once the Colossus
                # stopped unlocking with Pottery.)
                if any(state.can_build(e, c, k, i, world)[0] for k, i in self._wanted()):
                    state.unqueue_item(e, c, 0)
            # A Scout jumps the capital's queue: 30 production, and a busy capital
            # (settlers, wonders) otherwise never got round to one.
            if idx == 0 and self._wants_scout(view):
                if state.queue_item(e, c, "unit", "scout", world)[0]:
                    to_front(c, "unit", "scout")
                    self.mem["scouts"] = self.mem.get("scouts", 0) + 1
            if c["queue"]:
                continue
            if (e.get("province_objectives") and self.strategy == "frontier" and idx == 0
                    and len(e["cities"]) >= 2 * rules.PROVINCES_TO_WIN
                    and any(p.get("goal") == "farm" and not p.get("objectiveDone")
                            for p in province_rows)
                    and not any(u["type"] == "builder" and u.get("charges", 0) > 0
                                for u in e["units"])):
                if state.queue_item(e, c, "unit", "builder")[0]:
                    self.mem["builders"] = self.mem.get("builders", 0) + 1
                    continue
            # A Builder once the first settler (if any) is on its way.
            farm_goals = (sum(p.get("goal") == "farms" for p in province_rows) +
                          (sum(p.get("goal") == "farm" and not p.get("objectiveDone")
                               for p in province_rows) + 1) // 2)
            province_builders = (max(1, farm_goals)
                                 if e.get("province_frontier") and self.strategy == "frontier" else 0)
            # With Road Building, a fresh Scout is worth its 30 production: the
            # one every empire starts with has worn out (30 steps) long before
            # the tech lands, so without this nobody ever lays a road.
            if (idx == 0 and state.empire_effects(e).get("scout_roads")
                    and self.mem.get("road_scouts", 0) < ROAD_SCOUTS
                    and not any(u["type"] == "scout" for u in e.get("units") or [])
                    and not any(q["id"] == "scout" for city in e["cities"]
                                for q in city.get("queue") or [])):
                if state.queue_item(e, c, "unit", "scout", world)[0]:
                    self.mem["road_scouts"] = self.mem.get("road_scouts", 0) + 1
                    continue
            if idx == 0 and self._wants_warrior(view):
                if state.queue_item(e, c, "unit", rules.CAPTURE_UNIT, world)[0]:
                    self.mem["warriors"] = self.mem.get("warriors", 0) + 1
                    continue
            builder_target = max(BUILDERS[self.strategy], province_builders,
                                 self._heritage_builders(world),
                                 self._repair_builders(world)) + self._upgrade_builders()
            if (USE_BUILDERS and idx == 0 and c["pop"] >= 2 and self.mem["made"] >= min(1, SETTLERS[self.strategy])
                    and self.mem.get("builders", 0) < builder_target):
                if state.queue_item(e, c, "unit", "builder")[0]:
                    self.mem["builders"] = self.mem.get("builders", 0) + 1
                    continue
            needed_cities = (2 * rules.PROVINCES_TO_WIN if e.get("paired_provinces")
                             else rules.PROVINCES_TO_WIN)
            land_needed = (self.strategy != "frontier" or
                           (len(e["cities"]) < needed_cities
                            if e.get("province_frontier") else
                            state.land_count(e["uid"], world) < view.targets.get("frontier", float("inf"))))
            settler_cap = (3 if e.get("territory_frontier") and self.strategy == "frontier" else
                           needed_cities - 1 if e.get("paired_provinces") and self.strategy == "frontier"
                           else self._settler_target())
            if (land_needed and self.mem["made"] < settler_cap
                    and (idx == 0 or self.strategy == "frontier")
                    and c["pop"] >= 2
                    # Renown's capital puts up its Monument before it sends anyone off.
                    and (self.strategy != "renown" or "monument" in (c.get("buildings") or []))):
                if state.queue_item(e, c, "unit", "settler")[0]:
                    self.mem["made"] += 1
                    continue
            if self.strategy == "science":
                # In a science-trial game the project is research, not building:
                # queue it, then point research at it once the tree has given us
                # everything the victory needs.
                if state.science_trial(e):
                    # Researched from the tree once Precision Oncology is in.
                    if e.get("science_focus") != "trial" and state.trial_entry(e) is not None:
                        state.set_science_focus(e, True)
                elif state.queue_item(e, c, "project", rules.SCIENCE_PROJECT, world)[0]:
                    continue
                if idx == 0 and state.trial_phases(e) and state.counter_intel(e) and \
                        self._queue_guard_tower(e, c, world):
                    continue        # 0.46+: a Watchtower by the capital catches Spies
                if self.smart and "library" in c.get("buildings", []) and \
                        self._queue_wonder(e, c, world, prep=True):
                    continue
                if queue_first(e, c, [("building", "library"), ("building", "research_lab"),
                                     ("building", "observatory"), ("building", "hospital"),
                                     ("building", "workshop")], world):
                    continue
                if self._queue_wonder(e, c, world, prep=True):
                    continue
            elif self.strategy == "wonders":
                if any(state.queue_item(e, c, k, i, world)[0] for k, i in self._wonders()):
                    continue
            elif self.strategy == "renown":
                if self.smart and "monument" in c.get("buildings", []) and \
                        self._queue_wonder(e, c, world, prep=True):
                    continue
                if state.works_game(e):
                    if queue_first(e, c, WORKS_CULTURE_BUILDINGS[:2] + self._slot_buildings(c)
                                   + [("building", "library")] + WORKS_CULTURE_BUILDINGS[2:], world):
                        continue
                elif queue_first(e, c, CULTURE_BUILDINGS[:1] + [("building", "library")] + CULTURE_BUILDINGS[1:], world):
                    continue
                if (not state.works_game(e) and self._wants_envoy(view)
                        and state.queue_item(e, c, "unit", "warrior", world)[0]):
                    self.mem["envoys"] = self.mem.get("envoys", 1 if self.mem.get("envoy_built") else 0) + 1
                    continue
                if self._queue_wonder(e, c, world, prep=True):
                    continue
            else:
                if (e.get("territory_frontier") and
                        queue_first(e, c, [("building", "survey_office")], world)):
                    continue
                # Land costs gold: a Mint (beside a Market or a Mine) turns
                # culture into it, so build the Market first if there's no Mine.
                if e.get("gold_land") and queue_first(e, c, [("building", "mint"), ("building", "market")], world):
                    continue
                # Holding a lot of land takes more gold than reviews alone bring in.
                if (e.get("territory_frontier") and idx == 0
                        and queue_first(e, c, [("building", "market"), ("building", "bank"),
                                               ("building", "stock_exchange")], world)):
                    continue
                # Every Bank raises the treasury, so any city with a Market gets one.
                if (e.get("territory_frontier") and idx > 0 and "market" in (c.get("buildings") or [])
                        and queue_first(e, c, [("building", "bank")], world)):
                    continue
                province = next((p for p in province_rows if p["cityId"] == c["id"]), None)
                paired_goal = next((p for p in province_rows
                                    if c["id"] in p.get("cityIds", ()) and p.get("goal") in
                                    ("monument", "watchtower", "market") and
                                    not p.get("objectiveDone")), None)
                if paired_goal:
                    bid = paired_goal["goal"]
                    members = [city for city in e["cities"] if city["id"] in paired_goal["cityIds"]]
                    queued = any(any(q["kind"] == "building" and q["id"] == bid
                                     for q in city.get("queue") or []) for city in members)
                    if not queued and queue_first(e, c, [("building", bid)], world):
                        continue
                if (province and province.get("goal") == "market"
                        and queue_first(e, c, [("building", "market")], world)):
                    continue
                if (province and province.get("goal") == "watchtower" and not province["goalDone"]
                        and queue_first(e, c, [("building", "watchtower")], world)):
                    continue
                if self.smart and self._queue_wonder(e, c, world, prep=True):
                    continue
                towers = sum("watchtower" in (city.get("buildings") or [])
                             or any(q["kind"] == "building" and q["id"] == "watchtower"
                                    for q in city.get("queue") or [])
                             for city in e["cities"])
                # 0.44+: towers reach 2 tiles and upkeep climbs steeply near the
                # target, so a Frontier empire wants one per city or so.
                wanted_towers = (min(5, max(2, len(e["cities"]))) if e.get("prod_par")
                                 else min(3, max(1, (len(e["cities"]) + 1) // 2)))
                if towers < wanted_towers:
                    sites = state.building_site_options(e, world, c, "watchtower")
                    if sites:
                        def covered(site):
                            sq, sr = mapgen.unkey(site)
                            better = 1.0 + (state.beside_wonder(world["tiles"][site], "watchtower").get("boost") or 0.0)
                            return better * sum(1 for k, tile in world["tiles"].items()
                                                if tile.get("owner") == e["uid"]
                                                and mapgen.distance((sq, sr), mapgen.unkey(k))
                                                <= state.watchtower_radius(e))
                        site = max(sites, key=lambda k: (covered(k), k))
                        if state.queue_item(e, c, "building", "watchtower", world, site)[0]:
                            continue
                if queue_first(e, c, [("building", "monument"), ("building", "granary"),
                                      ("building", "amphitheater")], world):
                    continue
                if self._queue_wonder(e, c, world, prep=True):
                    continue
            self._queue_conversion(c)
        self._choose_production_focus()

    # -- scouting and guarding -------------------------------------------------
    def known_cities(self, rival):
        """A rival's cities this player has seen: all it knows of where they are."""
        explored = set(self.e.get("explored") or [])
        return [c for c in rival.get("cities") or []
                if mapgen.key(c["q"], c["r"]) in explored]

    def met(self, rival):
        return bool(self.known_cities(rival))

    def _queued(self, unit_type):
        return any(q["kind"] == "unit" and q["id"] == unit_type
                   for c in self.e["cities"] for q in c.get("queue") or [])

    def _wants_scout(self, view):
        e = self.e
        # One more for every rival past the second: bigger maps, more to find.
        cap = SCOUTS.get(self.strategy, 2) + max(0, len(view.others) - 2) + bool(state.special(e, "voyageur")) + self._kit_scouts(view)
        if any(not self.met(o) for o in view.others if not o.get("dormant")):
            cap += lean(e).get("scouts", 0)
        if self.mem.get("scouts", 0) >= cap:
            return False
        if any(u["type"] == "scout" for u in e.get("units") or []) or self._queued("scout"):
            return False
        # The first goes out straight away; later ones only while someone is unfound.
        return (self.mem.get("scouts", 0) == 0 or self._kit_scouts(view) > 0
                or any(not self.met(o) for o in view.others if not o.get("dormant")))

    def _warrior_max(self):
        return WARRIORS.get(self.strategy, 0)

    def _wants_warrior(self, view):
        e = self.e
        if self.mem.get("warriors", 0) >= self._warrior_max():
            return False
        if state.pillage_game(e) and (view.pillage is None or self.mem.get("level") == "easy"):
            return False        # 0.47+ Warriors only raid, and these players don't
        if any(u["type"] == rules.CAPTURE_UNIT and u.get("charges", 0) > 0
               for u in e.get("units") or []) or self._queued(rules.CAPTURE_UNIT):
            return False
        return any(self.met(o) for o in view.others)

    def work_scouts(self, view):
        """Head a Scout toward a rival it hasn't found; once everyone is found
        it explores on its own (villages, natural wonders)."""
        e = self.e
        cap = e["cities"][0] if e["cities"] else None
        for u in list(e.get("units") or []):
            if u["type"] != "scout":
                continue
            if e.get("country_kit") and self._kit_scout(u, view):
                continue
            hunting = view.player(u.get("hunt")) if u.get("hunt") else None
            if hunting is not None and self.met(hunting):
                u["goal"], u["hunt"] = None, None       # found them: back to exploring
                u["auto"] = True
            if u.get("goal") or cap is None:
                continue
            unmet = [o for o in view.others if not o.get("dormant")
                     and o.get("cities") and not self.met(o)]
            threat = (self.mem.get("threat") or [None, None])[1]
            unmet.sort(key=lambda o: (o["uid"] != threat,
                                      mapgen.distance((cap["q"], cap["r"]),
                                                      (o["cities"][0]["q"], o["cities"][0]["r"])),
                                      o["uid"]))
            if not unmet:
                continue
            home = unmet[0]["cities"][0]
            # Close enough to see the city (Scouts see 2), not onto it.
            ring = [(q, r) for q, r in mapgen.workable_tiles(home["q"], home["r"], 2)
                    if mapgen.distance((q, r), (home["q"], home["r"])) == 2
                    and rules.is_land(view.world["tiles"].get(mapgen.key(q, r), {}).get("terrain", "ocean"))]
            if ring:
                u["goal"] = list(min(ring, key=lambda t: (mapgen.distance((u["q"], u["r"]), t), t)))
                u["hunt"] = unmet[0]["uid"]

    def work_warriors(self, view):
        """Send a Warrior at the nearest rival unit close to our cities; with none
        about, keep it in the city that faces the nearest rival we know of.
        In 0.47+ games Warriors raid instead (_raid)."""
        e, world = self.e, view.world
        guards = [u for u in e.get("units") or []
                  if u["type"] == rules.CAPTURE_UNIT and u.get("charges", 0) > 0]
        if not guards or not e["cities"]:
            return
        if state.pillage_game(e):
            self._raid(view, guards)
            return
        visible = state.visible_tiles(e, world)
        prey = []
        for o in view.others:
            for ru in o.get("units") or []:
                if mapgen.key(ru["q"], ru["r"]) not in visible:
                    continue
                # Only what threatens land: a Scout passing by isn't worth a charge.
                if ru.get("type") not in ("outpost", "settler"):
                    continue
                near = min(mapgen.distance((ru["q"], ru["r"]), (c["q"], c["r"])) for c in e["cities"])
                if near <= GUARD_RADIUS:
                    prey.append((0, near, ru["q"], ru["r"]))
        known = [c for o in view.others for c in self.known_cities(o)]
        for g in guards:
            if prey:
                target = min(prey, key=lambda p: (p[0], mapgen.distance((g["q"], g["r"]), (p[2], p[3])), p))
                g["goal"] = [target[2], target[3]]
            elif known and not g.get("goal"):
                post = min(e["cities"], key=lambda c: (min(mapgen.distance((c["q"], c["r"]), (k["q"], k["r"]))
                                                           for k in known), c["id"]))
                if (g["q"], g["r"]) != (post["q"], post["r"]):
                    g["goal"] = [post["q"], post["r"]]

    def _pillage_targets(self, view):
        """Rival tiles this player has seen that a Warrior could pillage now:
        key -> worth (a wonder going up, then a district, then worked or
        improved land; the player closest to winning counts for more)."""
        e, world = self.e, view.world
        explored = set(e.get("explored") or [])
        threat = (self.mem.get("threat") or [None, None])[1]
        out = {}
        for o in view.others:
            worked = {k for c in o.get("cities") or [] for k in c.get("worked") or []}
            building = set(o.get("wonder_building") or [])
            districts = set(o.get("building_tiles") or [])
            improved = set(o.get("improvements") or {})
            for k in worked | building | districts | improved:
                t = world["tiles"].get(k)
                if (not t or k not in explored or t.get("owner") != o["uid"]
                        or not rules.is_land(t["terrain"])
                        or state.ruined(t) or state.pillage_guard(o, k)):
                    continue
                worth = 3.0 if k in building else 2.0 if k in districts else 1.0
                out[k] = worth + (1.0 if o["uid"] == threat else 0.0)
        return out

    def _raid(self, view, warriors):
        """0.47+: each Warrior heads for the best rival tile within reach and
        pillages it on arrival. Easy players don't raid."""
        e, world = self.e, view.world
        if view.pillage is None or self.mem.get("level") == "easy":
            return
        targets = self._pillage_targets(view)
        taken = set()
        for g in warriors:
            here = mapgen.key(g["q"], g["r"])
            if here in targets and here not in taken and g.get("raided") != e.get("day"):
                ok, _msg, req = state.pillage_tile(e, world, g["id"], view.others)
                if ok:
                    g["raided"] = e.get("day")
                    if not view.pillage(req):
                        state.refund_pillage(e, req)
                    taken.add(here)
                    continue
            if not targets:
                continue
            goal = mapgen.key(*g["goal"]) if g.get("goal") else None
            if goal in targets and goal not in taken:
                taken.add(goal)
                continue                 # on its way already
            pick = max((k for k in targets if k not in taken),
                       key=lambda k: (targets[k] - RAID_DISTANCE_COST *
                                      mapgen.distance((g["q"], g["r"]), mapgen.unkey(k)), k),
                       default=None)
            if pick is None:
                continue
            taken.add(pick)
            q, r = mapgen.unkey(pick)
            if not view.walk:
                # The balance sim drops units where they're going: one raid a day.
                if g.get("raided") == e.get("day"):
                    continue
                g["q"], g["r"] = q, r
                ok, _msg, req = state.pillage_tile(e, world, g["id"], view.others)
                if ok:
                    g["raided"] = e.get("day")
                    if not view.pillage(req):
                        state.refund_pillage(e, req)
                continue
            state.send_unit(e, world, g["id"], q, r)

    def _slot_buildings(self, c):
        """works games: an Archive or Museum for this city once its slots are full."""
        e = self.e
        out = []
        for kind, bid in (("writing", "archive"), ("art", "museum")):
            have = (c.get("buildings") or []).count(bid)
            if have < WORK_BUILDINGS_MAX[bid] and state.free_work_slots(e, c, kind) <= 0:
                out.append(("building", bid))
        return out

    def _buy_works(self, view):
        """works games: culture into an Envoy (while there are cities to visit),
        then Works of Art, then Writing, wherever a slot is free."""
        e, world = self.e, view.world
        if not e.get("cities"):
            return
        if self._wants_envoy(view) and e["resources"].get("culture", 0.0) >= state.envoy_culture(self.e):
            if state.buy_envoy(e, world, e["cities"][0])[0]:
                self.mem["envoys"] = self.mem.get("envoys", 1 if self.mem.get("envoy_built") else 0) + 1
        for _ in range(4):
            bought = False
            for kind in ("art", "writing"):     # the best Work it can afford now, where it's cheapest
                open_ = [c for c in e["cities"] if state.free_work_slots(e, c, kind) > 0]
                city = min(open_, key=lambda c: state.work_cost(e, kind, c), default=None)
                if city and e["resources"].get("culture", 0.0) >= state.work_cost(e, kind, city):
                    bought = state.commission_work(e, city, kind)[0]
                    if bought:
                        break
            if not bought:
                return

    def _envoy_targets(self, view):
        """Cities an Envoy could still visit: our own, and rivals' we have seen."""
        e = self.e
        visited = set(e.get("cultural_missions") or [])
        explored = set(e.get("explored") or [])
        own = [{"uid": e["uid"], "name": c.get("name"), "q": c["q"], "r": c["r"], "foreign": False}
               for c in e.get("cities") or []]
        known = [{"uid": o["uid"], "name": c.get("name"), "q": c["q"], "r": c["r"], "foreign": True}
                 for o in view.others for c in o.get("cities") or []
                 if mapgen.key(c["q"], c["r"]) in explored]
        return [c for c in own + known if f"{c['uid']}:{c['q']},{c['r']}" not in visited]

    def _wants_envoy(self, view):
        made = self.mem.get("envoys", 1 if self.mem.get("envoy_built") else 0)
        if made >= ENVOYS or self._queued("warrior"):
            return False
        if any(u["type"] == "warrior" for u in self.e.get("units") or []):
            return False
        return len(self._envoy_targets(view)) >= 2

    def work_envoys(self, view):
        """Use Cultural Missions at known cities; never route through hidden rival data."""
        e, world = self.e, view.world
        visited = set(e.get("cultural_missions") or [])
        own = [{"uid": e["uid"], "name": c.get("name"), "q": c["q"], "r": c["r"]}
               for c in e.get("cities") or []]
        known_rivals = []
        explored = set(e.get("explored") or [])
        for rival in view.others:
            for c in rival.get("cities") or []:
                if mapgen.key(c["q"], c["r"]) in explored:
                    known_rivals.append({"uid": rival["uid"], "name": c.get("name"),
                                         "q": c["q"], "r": c["r"]})
        targets = [c for c in own + known_rivals
                   if f"{c['uid']}:{c['q']},{c['r']}" not in visited]
        if e.get("new_lands"):
            reach = state.unit_reach(e, world)
            targets = [c for c in targets if mapgen.key(c["q"], c["r"]) in reach]
        for unit in [u for u in e.get("units") or [] if u.get("type") == "warrior"]:
            own = state.kits.unit_option(e, unit, world)
            if own and own["do"] in ("haiku", "film"):
                if own["ok"] and (own["do"] == "film" or state.empire_free_slots(e, "writing") > 0):
                    state.kits.use_unit(e, unit["id"], world)
                    continue
                spot = self._scenery(world, unit, own["do"])
                if spot:
                    if not unit.get("goal"):
                        state.send_unit(e, world, unit["id"], *mapgen.unkey(spot))
                    continue
            if own and own["do"] == "teach":
                if own["ok"] and self.strategy != "renown":   # its missions bring renown
                    state.kits.use_unit(e, unit["id"])
                    continue
                taught = (e.get("kit") or {}).get("scholars") or ()
                if self.strategy == "science":
                    todo = [c for c in e["cities"] if c["id"] not in taught]
                    if todo and not unit.get("goal"):
                        c = min(todo, key=lambda c: mapgen.distance((unit["q"], unit["r"]), (c["q"], c["r"])))
                        state.send_unit(e, world, unit["id"], c["q"], c["r"])
                    continue
            if own and own["do"] == "paint" and not unit.get("spent") and known_rivals and state.empire_free_slots(e, "art") > 0:
                if own["ok"]:
                    state.kits.use_unit(e, unit["id"])
                    continue
                far = [c for c in known_rivals if not e.get("new_lands") or mapgen.key(c["q"], c["r"]) in reach]
                if far:
                    if not unit.get("goal"):
                        c = min(far, key=lambda c: mapgen.distance((unit["q"], unit["r"]), (c["q"], c["r"])))
                        state.send_unit(e, world, unit["id"], c["q"], c["r"])
                    continue
            if state.conduct_cultural_mission(e, world, unit["id"], view.others, {"science": "science", "renown": "renown"}.get(self.strategy, "prod"))[0]:
                continue
            if unit not in e.get("units", []) or unit.get("goal") or not targets:
                continue
            # A rival's city is worth more than our own, so it's worth a few more steps.
            target = min(targets, key=lambda c: mapgen.distance(
                (unit["q"], unit["r"]), (c["q"], c["r"])) - (4 if c["uid"] != e["uid"] else 0))
            state.send_unit(e, world, unit["id"], target["q"], target["r"])

    def _scenery(self, world, unit, do):
        """The nearest tile a Haiku Poet or a Film Crew still has work at, or None."""
        e, kits = self.e, state.kits
        done = e.get("kit") or {}
        if do == "haiku" and (len(done.get("haiku") or ()) >= len(rules.HAIKU_PLACES) or state.empire_free_slots(e, "writing") <= 0):
            return None
        if do == "film" and len(done.get("films") or ()) >= kits.has(e, "film_crew")["most"]:
            return None
        here = (unit["q"], unit["r"])
        reach = state.unit_reach(e, world) if e.get("new_lands") else set(e.get("explored") or ())
        near = sorted((k for k in reach if k in world["tiles"] and mapgen.distance(here, mapgen.unkey(k)) <= 12
                       and rules.is_land(world["tiles"][k]["terrain"]) and world["tiles"][k]["terrain"] != "mountain"),
                      key=lambda k: (mapgen.distance(here, mapgen.unkey(k)), k))
        return next((k for k in near if (kits.haiku_places(e, world, k) if do == "haiku" else kits.film_sight(e, world, k))), None)

    # What each victory turns spare production into, best first.
    CONVERSIONS = {"science": ("scholarships", "trade"), "renown": ("festival", "trade"),
                   "frontier": ("trade",), "wonders": ("trade",)}

    def _queue_conversion(self, c):
        """Spare production: the conversion that serves our victory, if we have it."""
        running = next((q["id"] for q in c.get("queue") or [] if state.is_conversion(q["kind"], q["id"])), None)
        for pid in self.CONVERSIONS.get(self.strategy, ("trade",)):
            if pid == running:
                return
            if state.queue_item(self.e, c, "project", pid)[0]:
                return

    def _upgrade_builders(self):
        """One more Builder once Hydraulics is in and there's something to upgrade."""
        e = self.e
        if not state.empire_effects(e).get("improvement_upgrades"):
            return 0
        done = set(e.get("upgraded") or [])
        waiting = [k for k, imp in (e.get("improvements") or {}).items()
                   if imp in rules.IMPROVEMENT_UPGRADES and k not in done]
        return 1 if waiting else 0

    def _settler_target(self):
        table = SETTLERS_TILE_PRODUCTION if state.tile_production(self.e) else SETTLERS
        return table[self.strategy]

    def _choose_production_focus(self):
        """Put the larger review share where this strategy needs it most."""
        priorities = {
            "science": ("project", "building", "wonder", "settler"),
            "wonders": ("wonder", "settler", "building"),
            "renown": ("building", "wonder", "settler"),
            "frontier": ("settler", "building", "wonder"),
        }[self.strategy]
        cities = self.e.get("cities") or []
        for wanted in priorities:
            for city in cities:
                head = (city.get("queue") or [{}])[0]
                if head.get("kind") == wanted and (wanted != "building" or
                        self.strategy != "renown" or head.get("id") in {x[1] for x in CULTURE_BUILDINGS}):
                    self.e["production_focus"] = city["id"]
                    return
        if cities:
            self.e["production_focus"] = cities[0]["id"]

    def _queue_guard_tower(self, e, c, world):
        """One Watchtower as close to the capital as it will go, once
        Counter-intelligence makes it catch Spies. Returns True if queued."""
        if any(b == "watchtower" for b in (e.get("building_tiles") or {}).values()) or any(
                q["kind"] == "building" and q["id"] == "watchtower"
                for city in e["cities"] for q in city.get("queue") or []):
            return False
        sites = state.building_site_options(e, world, c, "watchtower")
        if not sites:
            return False
        site = min(sites, key=lambda k: (mapgen.distance((c["q"], c["r"]), mapgen.unkey(k)), k))
        return bool(state.queue_item(e, c, "building", "watchtower", world, site)[0])

    def _wanted(self):
        """Everything refill would queue for this strategy, apart from units.

        Each list covers every building its victory is flagged for. They used to
        be partial -- science named 1 of its 3 and frontier 5 of its 9 -- which
        made the balance sims measure how complete a bot's plan was as much as
        how strong its victory is. The Satellite is the one deliberate omission
        (see AI_SKIP_TECHS: bots don't research it).
        """
        if self.strategy == "science":
            return [("project", rules.SCIENCE_PROJECT), ("building", "library"), ("building", "research_lab"),
                    ("building", "observatory"), ("building", "hospital"),
                    ("building", "workshop")] + self._wonders()
        if self.strategy == "wonders":
            return self._wonders()
        if self.strategy == "renown":
            return CULTURE_BUILDINGS + [("building", "library")] + self._wonders()
        return [("building", "survey_office"), ("building", "watchtower"), ("building", "market"),
                ("building", "monument"), ("building", "granary"), ("building", "amphitheater"),
                ("building", "walls"), ("building", "bank"), ("building", "stock_exchange"),
                ("building", "hall_of_records")] + self._wonders()

    def _queue_wonder(self, e, c, world, prep=False):
        """Queue the cheapest wonder that helps this strategy, if one can go up here
        now. One at a time: a second would only split the production.

        Easy and Normal players build a wonder when one is ready and nothing more
        pressing is waiting. Hard players (`prep`) also build the building its site
        needs, so they work towards wonders instead of waiting for them.
        """
        if any(q["kind"] == "wonder" for city in e["cities"] for q in city.get("queue") or []):
            return False
        for kind, wid in self._wonders():
            if state.queue_item(e, c, kind, wid, world, self._wonder_site(c, wid, world))[0]:
                return True
        if not prep:
            return False
        taken = set(e.get("wonders") or []) | set(e.get("rival_wonders") or [])
        researched = set((e.get("techs") or {}).get("researched") or [])
        owned = set(state.all_buildings(e))
        queued = {q["id"] for city in e["cities"] for q in city.get("queue") or []}
        for _kind, wid in self._wonders():
            spec = rules.WONDERS[wid]
            if (wid in taken or not self._wonder_prep(wid)
                    or (spec.get("tech") and spec["tech"] not in researched)):
                continue
            need = (spec.get("placement") or {}).get("adjacent_building") or ()
            if not need or any(b in owned for b in need) or any(b in queued for b in need):
                continue
            # The building the site wants, or what that building stands on first
            # (a Satellite goes up on a Watchtower).
            for b in need:
                under = (rules.BUILDINGS.get(b, {}).get("placement") or {}).get("on_building") or ()
                chain = [("building", b)] + [("building", u) for u in under
                                             if u not in owned and u not in queued]
                if queue_first(e, c, chain, world):
                    return True
        return False

    def wonder_fit(self, wid):
        """0: helps this player's victory, 1: general purpose, 2: neither."""
        if self.strategy in (rules.WONDERS[wid].get("victories") or ()):
            return 0
        return 1 if wid in GENERAL_WONDERS else 2

    def wonder_plan(self):
        """The wonders this player will try for in this game, drawn once."""
        plan = self.mem.get("wonder_plan")
        if plan is None or any(w not in rules.WONDERS for w in plan):
            if self.strategy == "wonders":
                plan = [w for w in rules.WONDERS if state.wonder_in_game(self.e, w)]
            else:
                odds = WONDER_APPETITE.get(self.mem.get("level"), WONDER_APPETITE["normal"])
                rng = random.Random("%s:%s:wonders" % (self.e.get("uid"), self.e.get("eureka_seed")))
                # A wonder this game doesn't have takes no draw, so older games
                # plan exactly as they did.
                plan = [w for w in sorted(rules.WONDERS) if state.wonder_in_game(self.e, w)
                        and rng.random() < odds[self.wonder_fit(w)]]
            self.mem["wonder_plan"] = plan
        return plan

    def _wonders(self):
        """Planned wonders, best fit first, then cheapest."""
        return sorted((("wonder", w) for w in self.wonder_plan()),
                      key=lambda kw: (self.wonder_fit(kw[1]), state.item_cost(self.e, "wonder", kw[1]), kw[1]))

    def _wonder_prep(self, wid):
        """Whether this player works towards a wonder (tech, the building its
        site needs) instead of waiting for one to become possible."""
        level = self.mem.get("level")
        # 0.56.8: never for a last-column wonder (Sydney Opera House, The
        # Pentagon, Transcontinental Railway). Frontier bots, who always plan
        # ahead, detoured down those long tech chains: 26% of wins, not 33%.
        spec = rules.WONDERS.get(wid) or {}
        if spec.get("tech") and rules.tech_depth(spec["tech"]) >= LATE_WONDER_DEPTH:
            return False
        if level == "hard" or self.strategy in PREP_STRATEGIES:
            return True
        return level != "easy" and self.wonder_fit(wid) <= 1     # its own and general purpose

    # -- spending -------------------------------------------------------------
    def spend(self, view):
        """Gold on half-built wonders and fortifying sites; culture on sites (Wonders)
        or land (Frontier)."""
        e = self.e
        self._land_for_citizens(view)
        # Buy a site when the next wonder has nowhere legal to go. _get_sites was
        # written for this and never called, so science and renown bots never
        # owned a matching tile and finished no wonders at all in 14 days --
        # their production drained into Trade goods instead.
        #
        # Frontier buys its land FIRST and only sites a wonder with what is left:
        # culture is that victory's currency, and taking a tile for a wonder
        # ahead of the land cost it 3 of its 4 wins in 14-day games.
        if self.strategy != "frontier":
            self._get_sites(view)
        if self.strategy == "renown":
            self._claim_renown_tiles(view)
        if self.strategy == "frontier":
            for _ in range(MAX_BUYS_PER_TURN):
                provinces_full = (e.get("province_frontier")
                                  and len(e.get("cities") or []) >=
                                      (2 * rules.PROVINCES_TO_WIN if e.get("paired_provinces")
                                       else rules.PROVINCES_TO_WIN)
                                  and sum(p["landDone"] for p in
                                          state.frontier_provinces(e, view.world, view.others))
                                  >= rules.PROVINCES_TO_WIN)
                if ((provinces_full or (not e.get("province_frontier") and
                         state.land_count(e["uid"], view.world) >=
                         view.targets.get("frontier", float("inf"))))
                        or state.land_budget(e) < state.claim_cost(e)
                        or not self._buy_tile(view)):
                    break
            self._get_sites(view)
        self._rush_buy(view)

    def _endgame(self):
        """In the last days of the game: push the victory with everything."""
        e = self.e
        days = int(e.get("target_days") or rules.TARGET_GAME_DAYS)
        return int(e.get("day") or 1) > days - ENDGAME_DAYS

    def _fund_research(self):
        """Science: culture has nowhere better to go than the Helix Institute."""
        e = self.e
        for _ in range(20):
            if not state.can_fund_research(e)[0]:
                return
            state.fund_research(e)

    def _run_experiments(self, view):
        """Science (science_rework games): gold above tonight's upkeep and a
        cushion goes into the Research Labs."""
        e = self.e
        if not state.lab_status(e):
            return
        land = state.land_count(e["uid"], view.world)
        reserve = state.upkeep_fee(land + 1, e.get("frontier_target"), e) + RUSH_CUSHION
        spare = e["resources"].get("gold", 0.0) - reserve
        if spare >= 1:
            state.run_experiments(e, view.world, gold=spare)

    def _rush_buy(self, view):
        """Finish what cities are building with gold above tonight's upkeep and
        a cushion: this victory's buildings and wonders first, never units."""
        e, world = self.e, view.world
        if not state.gold_land(e):
            return
        wanted = set(self._wanted())
        for _ in range(RUSH_BUYS_PER_TURN):
            land = state.land_count(e["uid"], world)
            reserve = state.upkeep_fee(land + 1, e.get("frontier_target"), e)
            if not self._endgame():
                reserve += RUSH_CUSHION
            spare = e["resources"].get("gold", 0.0) - reserve
            options = []
            for c in e["cities"]:
                for q in (c.get("queue") or [])[:2]:
                    if q["kind"] not in ("building", "wonder"):
                        continue
                    cost = state.purchase_cost(e, c, q["kind"], q["id"])
                    if cost is None or cost <= 0 or cost > spare:
                        continue
                    options.append(((q["kind"], q["id"]) not in wanted, cost, c["id"], c, q))
            if not options:
                return
            _w, _cost, _id, c, q = min(options, key=lambda o: o[:3])
            if not state.purchase(e, world, c, q["kind"], q["id"])[0]:
                return

    def _land_for_citizens(self, view):
        """Buy land so every citizen has a tile to work, food first, keeping
        tonight's upkeep in hand."""
        if self.strategy not in CITIZEN_LAND_STRATEGIES:
            return
        e, world = self.e, view.world
        weights = {"food": 2.0, "prod": 1.2, "gold": 1.0}
        effects = state.empire_effects(e)
        for _ in range(CITIZEN_CLAIMS_PER_TURN):
            short = [c for c in e["cities"]
                     if len(state.work_candidates(e, world, c)) < int(c.get("pop", 1)) + CITIZEN_LAND_SPARE]
            if not short:
                return
            opts = state.claimable_tiles(e, world, view.others, view.fresh)
            land = state.land_count(e["uid"], world)
            reserve = state.upkeep_fee(land + 1, e.get("frontier_target"), e) if state.gold_land(e) else 0
            best = None
            for k, info in opts.items():
                if info["take"] or k in view.refused or world["tiles"][k].get("terrain") == "ocean":
                    continue
                q, r = mapgen.unkey(k)
                if not any(mapgen.distance((q, r), (c["q"], c["r"])) <= rules.CITY_WORK_RADIUS for c in short):
                    continue
                if state.land_budget(e) - info["cost"] < reserve:
                    continue
                y = state.tile_output(world["tiles"][k], effects, e)
                score = sum(y.get(x, 0) * w for x, w in weights.items())
                score += state.tile_science(world["tiles"][k]) * state.WORK_WEIGHTS["science"]
                if world["tiles"][k]["terrain"] == "coast" and self._polder_room(world, k):
                    score += 3 * weights["food"] + 3 * weights["prod"]
                rank = (-score, info["cost"], k)
                if best is None or rank < best[0]:
                    best = (rank, k)
            if best is None or not self._claim(view, best[1], why="land"):
                return
            for c in e["cities"]:
                state.reassign_worked(e, world, c)

    def _polder_room(self, world, k):
        """The Netherlands: could shallow water here still become a Polder?"""
        e = self.e
        own = state.special(e, "polder")
        if not own or not any(rules.is_land((world["tiles"].get(n) or {"terrain": "ocean"})["terrain"])
                              for n in mapgen.neighbor_keys(k)):
            return False
        city = state.nearest_own_city(e, k)
        reach = [mapgen.key(*t) for t in mapgen.workable_tiles(city["q"], city["r"], 2)]
        return sum(1 for n in reach if (world["tiles"].get(n) or {}).get("terrain") == "coast"
                   and world["tiles"][n].get("owner") == e["uid"]) < own["per_city"]

    def _use_free_claims(self, view):
        """The United States: the tiles a Land Office gives, on the best land in reach."""
        e, world = self.e, view.world
        for _ in range(int(e.get("free_claims") or 0)):
            effects = state.empire_effects(e)
            opts = [k for k, v in state.claimable_tiles(e, world, view.others, view.fresh).items()
                    if not v["take"] and k not in view.refused and rules.is_land(world["tiles"][k]["terrain"])]
            if not opts or not self._claim(view, max(opts, key=lambda k: (
                    sum(state.tile_output(world["tiles"][k], effects, e).values()), k)), why="land"):
                return
            for c in e["cities"]:
                state.reassign_worked(e, world, c)

    def _claim_renown_tiles(self, view):
        """Buy the land beside our wonders (and natural wonders) that a city can
        work: worked, it pays renown. Spending culture costs no renown."""
        e, world = self.e, view.world
        wonder_keys = set(e.get("wonder_tiles") or {})
        for _ in range(RENOWN_CLAIMS_PER_TURN):
            if state.land_budget(e) < state.claim_cost(e):
                return
            opts = state.claimable_tiles(e, world, view.others, view.fresh)
            best = None
            for k, info in opts.items():
                if info["take"] or k in view.refused:
                    continue
                t = world["tiles"][k]
                renown = state.tile_renown(t, wonder_keys)
                if renown <= 0:
                    continue
                q, r = mapgen.unkey(k)
                if not any(mapgen.distance((q, r), (c["q"], c["r"])) <= rules.CITY_WORK_RADIUS
                           for c in e["cities"]):
                    continue
                rank = (-renown, info["cost"], k)
                if best is None or rank < best[0]:
                    best = (rank, k)
            if best is None or not self._claim(view, best[1], why="renown"):
                return
            for c in e["cities"]:
                state.reassign_worked(e, world, c)

    def _claim(self, view, k, why="land"):
        """Buy or take tile k, and give the culture back if the server says no."""
        e, world = self.e, view.world
        owner = world["tiles"][k].get("owner")
        ok, _msg, info = state.claim_tile(e, world, k, view.others, view.fresh)
        if not ok:
            return False
        if not view.confirm(k, info):
            state.refund_claim(e, info)
            world["tiles"][k]["owner"] = owner
            view.refused.add(k)
            for c in e["cities"]:
                state.reassign_worked(e, world, c)
            return False
        if owner:
            view.took(k, owner, why)
        return True

    def _get_sites(self, view):
        """Buy a matching wonder site near any city when none is already owned."""
        e, world = self.e, view.world
        if not e.get("wonder_sites") or state.land_budget(e) < state.claim_cost(e):
            return
        queued = {q["id"] for c in e["cities"] for q in c["queue"] if q["kind"] == "wonder"}
        researched = set(e["techs"]["researched"])
        wanted = [iid for _kind, iid in self._wonders()
                  if iid not in e["wonders"] and iid not in queued
                  and (not rules.WONDERS[iid].get("tech")
                       or rules.WONDERS[iid]["tech"] in researched)]
        if not wanted:
            return
        if any(state.wonder_site_options(e, world, c, iid)
               for iid in wanted for c in e["cities"]):
            return
        lo, hi = state.wonder_site_range(e)
        claimable = state.claimable_tiles(e, world, view.others, view.fresh)
        opts = []
        for rank, iid in enumerate(wanted):
            for c in e["cities"]:
                for k, info in claimable.items():
                    if (info["take"] or k in view.refused
                            or not lo <= mapgen.distance(mapgen.unkey(k), (c["q"], c["r"])) <= hi
                            or not state.wonder_placement_matches(iid, world["tiles"][k], world, e)):
                        continue
                    opts.append((rank, info["cost"], k))
        if opts:
            self._claim(view, min(opts)[2])

    def _buy_tile(self, view, only_from=None):
        e, world = self.e, view.world
        opts = state.claimable_tiles(e, world, view.others, view.fresh)
        land = {k: v for k, v in opts.items()
                if rules.is_land(world["tiles"][k]["terrain"]) and k not in view.refused}
        if only_from:
            land = {k: v for k, v in land.items() if world["tiles"][k].get("owner") == only_from}
        elif any(not v["take"] for v in land.values()):
            land = {k: v for k, v in land.items() if not v["take"]}
        if not land:
            return False
        if e.get("paired_provinces") and self.strategy == "frontier" and not only_from:
            rows = [p for p in state.frontier_provinces(e, world, view.others) if not p["landDone"]]
            by_id = {c["id"]: c for c in e["cities"]}
            assigned = state.province_tiles(e, world)
            ranked = []
            for p in rows:
                members = [by_id[i] for i in p["cityIds"]]
                owned = set().union(*(assigned.get(i, set()) for i in p["cityIds"]))
                for k, info in land.items():
                    q, r = mapgen.unkey(k)
                    nearest = min(e["cities"], key=lambda c: (
                        mapgen.distance((q, r), (c["q"], c["r"])), e["cities"].index(c)))
                    if nearest["id"] not in p["cityIds"]:
                        continue
                    touching = any(mapgen.key(*n) in owned for n in mapgen.neighbors(q, r))
                    if not touching:
                        continue
                    if not p["connected"]:
                        left_tiles = assigned.get(p["cityIds"][0], set())
                        right_tiles = assigned.get(p["cityIds"][1], set())
                        other = right_tiles if any(mapgen.key(*n) in left_tiles
                                                   for n in mapgen.neighbors(q, r)) else left_tiles
                        bridge = min((mapgen.distance((q, r), mapgen.unkey(ok)) for ok in other),
                                     default=99)
                    else:
                        bridge = min(mapgen.distance((q, r), (c["q"], c["r"])) for c in members)
                    ranked.append((p["connected"], p["land"] if p["connected"] else bridge,
                                   bridge if p["connected"] else p["land"], info["cost"], k))
            k = min(ranked)[-1] if ranked else min(land, key=lambda x: land[x]["cost"])
        else:
            k = min(land, key=lambda k: land[k]["cost"])
        if state.land_budget(e) < land[k]["cost"]:
            return False
        return self._claim(view, k)

    # -- units ----------------------------------------------------------------
    def work_builders(self, view):
        """One job per Builder per turn: walk to it (or be put there in the sim), then do it."""
        e, world = self.e, view.world
        for u in [u for u in e["units"] if u["type"] == "builder"]:
            if u.get("wall") or self._wall_job(view, u):
                continue
            job = self._builder_job(view, u)
            if not job:
                continue
            k, do = job
            q, r = mapgen.unkey(k)
            if (u["q"], u["r"]) != (q, r):
                if not view.walk:
                    u["q"], u["r"] = q, r
                else:
                    if u.get("plan") != [q, r] or not u.get("goal"):
                        u["plan"] = [q, r]
                        if not state.send_unit(e, world, u["id"], q, r)[0]:
                            u["plan"] = None
                            continue
                    if (u["q"], u["r"]) != (q, r):
                        continue
            u["plan"] = None
            state.use_builder(e, world, u["id"], do)

    def _wall_left(self):
        """China: cities the Great Wall doesn't link yet."""
        e = self.e
        if not state.special(e, "great_wall") or len(e["cities"]) < 2 or self.days_left_plain() < 2:
            return 0
        return len(e["cities"]) - max(1, len(state.kits.linked_wall(e)[0]))

    def _wall_job(self, view, u):
        """China: this Builder goes to a city and starts a stretch of wall. True if it does."""
        e, world = self.e, view.world
        if not self._wall_left() or any(x.get("wall") for x in e["units"]) or self._scorched_tiles(world):
            return False
        homes = sorted(e["cities"], key=lambda c: (mapgen.distance((u["q"], u["r"]), (c["q"], c["r"])), c["id"]))
        c = homes[0]
        if (u["q"], u["r"]) != (c["q"], c["r"]):
            if not view.walk:
                u["q"], u["r"] = c["q"], c["r"]
            elif not state.send_unit(e, world, u["id"], c["q"], c["r"])[0] or (u["q"], u["r"]) != (c["q"], c["r"]):
                return bool(u.get("goal"))
        opt = state.kits.unit_option(e, u, world)
        return bool(opt and opt["ok"] and state.kits.use_unit(e, u["id"], world)[0])

    def _tomb_spots(self, world, u=None):
        """Egypt: a tile for a Royal Tomb near each city without one, the poorest free one."""
        e, out = self.e, []
        if not state.special(e, "tomb_builder"):
            return out
        for c in e["cities"]:
            if state.kits.tomb_of(e, world, c):
                continue
            worked, best = set(c.get("worked") or ()), None
            for tq, tr in mapgen.workable_tiles(c["q"], c["r"]):
                k = mapgen.key(tq, tr)
                t = world["tiles"].get(k)
                if (not t or t.get("owner") != e["uid"] or t.get("improvement")
                        or state.nearest_own_city(e, k) is not c
                        or not state.check_improve(e, world, _at(k, u or {"q": 0, "r": 0}), "royal_tomb")[0]):
                    continue
                rank = (k in worked, bool(t.get("resource")), sum(state.tile_output(t, None, e).values()), k)
                best = min(best or rank, rank)
            if best:
                out.append(best[-1])
        return out

    def _heritage_jobs(self, world, u=None):
        """(tile, improvement) for owned tiles a city can work where a Heritage
        Site (or, in works games, a National Park) could go now."""
        e = self.e
        if self.strategy != "renown" or not state.empire_effects(e).get("heritage_sites"):
            return []
        kinds = ("national_park", "heritage") if state.works_game(e) else ("heritage",)
        probe = u or {"q": 0, "r": 0}
        out, seen = [], set()
        for c in e["cities"]:
            for tq, tr in mapgen.workable_tiles(c["q"], c["r"]):
                k = mapgen.key(tq, tr)
                t = world["tiles"].get(k)
                if not t or t.get("owner") != e["uid"] or k in seen:
                    continue
                imp = next((i for i in kinds if state.check_improve(e, world, _at(k, probe), i)[0]), None)
                if imp:
                    seen.add(k)
                    out.append((k, imp))
        return out

    def _heritage_tiles(self, world, u=None):
        return [k for k, _ in self._heritage_jobs(world, u)]

    def _scorched_tiles(self, world):
        """Owned land a volcano scorched or a rival pillaged, which a Builder can repair."""
        e = self.e
        if not e.get("volcanoes") and not state.pillage_game(e):
            return []
        cities = {mapgen.key(c["q"], c["r"]) for c in e["cities"]}
        return [k for k, t in world["tiles"].items()
                if state.ruined(t) and t.get("owner") == e["uid"] and k not in cities]

    def _repair_builders(self, world):
        """Scorched land and no Builder to repair it: build one."""
        if not self._scorched_tiles(world):
            return 0
        return self.mem.get("builders", 0) + (0 if any(
            u["type"] == "builder" for u in self.e["units"]) else 1)

    def _heritage_builders(self, world):
        """A Renown player builds Builders while Heritage Sites and National Parks
        wait for more charges than its Builders have (0.53.4: one at a time left
        most wonder tiles paying culture, not renown)."""
        spots = len(self._heritage_tiles(world))
        if not spots:
            return 0
        charges = sum(u.get("charges", 0) for u in self.e["units"] if u["type"] == "builder")
        queued = sum(1 for c in self.e["cities"] for q in c.get("queue") or []
                     if q["kind"] == "unit" and q["id"] == "builder")
        return self.mem.get("builders", 0) + (1 if charges + 2 * queued < spots else 0)

    def _builder_job(self, view, u):
        """(tile key, what to do): repair scorched land, help a wonder, then chop
        or improve near a city."""
        e, world = self.e, view.world
        # A volcano erupted: repairs are free and bring the land (and any
        # building on it) back, so they come first.
        scorched = self._scorched_tiles(world)
        if scorched:
            return min(scorched, key=lambda k: (mapgen.distance((u["q"], u["r"]), mapgen.unkey(k)), k)), "repair"
        wonder_cities = set()
        for c in e["cities"]:
            for q in c["queue"]:
                if q["kind"] == "wonder":
                    wonder_cities.add(c["id"])
                    k = q.get("site") or mapgen.key(c["q"], c["r"])
                    if state.check_help(e, world, _at(k, u))[0]:
                        return k, "help"

        # The trial's Apothecaries: Phase II waits for them.
        glove = [k for k in self._apothecary_spots(world)
                 if state.check_improve(e, world, _at(k, u), "apothecary")[0]]
        if glove:
            return min(glove, key=lambda k: (mapgen.distance((u["q"], u["r"]), mapgen.unkey(k)), k)), "apothecary"

        # Egypt's tombs, by a Builder that has done nothing else yet.
        if state.special(e, "tomb_builder") and not u.get("spent"):
            tombs = self._tomb_spots(world, u)
            if tombs and (self.strategy == "renown" or self.mem.get("builders", 0) > 1):
                return min(tombs, key=lambda k: (mapgen.distance((u["q"], u["r"]), mapgen.unkey(k)), k)), "royal_tomb"

        # Canada's forests.
        if state.special(e, "wilderness"):
            wild = []
            for c in e["cities"]:
                for tq, tr in mapgen.workable_tiles(c["q"], c["r"]):
                    k = mapgen.key(tq, tr)
                    t = world["tiles"].get(k)
                    if (t and t.get("owner") == e["uid"] and t["terrain"] == "forest" and not t.get("improvement")
                            and state.kits.wild_spot(e, world, k) and state.check_improve(e, world, _at(k, u), "national_park")[0]):
                        near = [world["tiles"][n]["terrain"] for n in mapgen.neighbor_keys(k) if n in world["tiles"]]
                        wild.append((-sum(x in ("forest", "hills", "mountain", "coast", "ocean") for x in near), k))
            if wild:
                return min(wild)[1], "national_park"

        # Renown players put Heritage Sites beside their wonders first.
        heritage = self._heritage_jobs(world, u)
        if heritage:
            return min(heritage, key=lambda j: mapgen.distance((u["q"], u["r"]), mapgen.unkey(j[0])))

        # Province Farm objectives are deliberate Builder jobs, not an
        # accidental side effect of whichever worked tile ranks highest.
        if e.get("province_frontier"):
            assigned = state.province_tiles(e, world)
            for province in state.frontier_provinces(e, world, view.others):
                if province.get("goal") not in ("farms", "farm"):
                    continue
                if ((province.get("goal") == "farms" and province["goalDone"]) or
                        (province.get("goal") == "farm" and province.get("objectiveDone"))):
                    continue
                candidates = []
                targets = set().union(*(assigned.get(cid, set())
                                        for cid in province.get("cityIds", [province["cityId"]])))
                for k in targets:
                    t = world["tiles"].get(k)
                    if t and state.check_improve(e, world, _at(k, u), "farm")[0]:
                        candidates.append((mapgen.distance((u["q"], u["r"]), mapgen.unkey(k)), k))
                if candidates:
                    return min(candidates)[1], "farm"

        # Prepare an improvement that unlocks a wanted building site. Without
        # this, a computer could spend both Builder charges before it researched
        # Workshop, then discover that none of its cities had the required Mine.
        wanted = [iid for kind, iid in self._wanted() if kind == "building"]
        for iid in wanted:
            placement = rules.BUILDINGS[iid].get("placement") or {}
            clauses = tuple(placement.get("adjacent_any") or ()) + tuple(placement.get("adjacent_all") or ())
            improvements = [imp for clause in clauses for imp in tuple(clause.get("improvement") or ())]
            if not improvements:
                continue
            for c in e["cities"]:
                if (iid in (c.get("buildings") or [])
                        or any(q["kind"] == "building" and q["id"] == iid for q in c.get("queue") or [])
                        or state.building_site_options(e, world, c, iid)):
                    continue
                best_site = None
                for tq, tr in mapgen.workable_tiles(c["q"], c["r"]):
                    k = mapgen.key(tq, tr)
                    t = world["tiles"].get(k)
                    if not t or t.get("owner") != e["uid"]:
                        continue
                    for imp in improvements:
                        if not state.check_improve(e, world, _at(k, u), imp)[0]:
                            continue
                        t["improvement"] = imp
                        opens_site = bool(state.building_site_options(e, world, c, iid))
                        t.pop("improvement", None)
                        if opens_site:
                            rank = mapgen.distance((u["q"], u["r"]), (tq, tr))
                            if best_site is None or rank < best_site[0]:
                                best_site = (rank, k, imp)
                if best_site:
                    return best_site[1], best_site[2]
        best = None
        for c in e["cities"]:
            worked = set(c.get("worked") or [])
            for tq, tr in mapgen.workable_tiles(c["q"], c["r"]):
                k = mapgen.key(tq, tr)
                t = world["tiles"].get(k)
                if not t or t.get("owner") != e["uid"]:
                    continue
                dist = mapgen.distance((u["q"], u["r"]), (tq, tr))
                if t["terrain"] == "forest" and state.check_chop(e, world, _at(k, u))[0]:
                    # Chop for a wonder, or a forest nobody works.
                    rank = 3 if c["id"] in wonder_cities else (1 if k not in worked else 0)
                    if rank and (best is None or (rank, -dist) > best[0]):
                        best = ((rank, -dist), k, "chop")
                if t.get("improvement") and state.check_upgrade(e, world, _at(k, u))[0]:
                    rank = 2.5 if k in worked else 0.3      # the Builder trained for upgrades does them
                    if best is None or (rank, -dist) > best[0]:
                        best = ((rank, -dist), k, "upgrade")
                for imp, spec in rules.IMPROVEMENTS.items():
                    if spec.get("renown") or spec.get("resource"):
                        continue        # Heritage Sites and Apothecaries: see above
                    if t["terrain"] == "coast" and state.unit_travel(e, "builder") < 2:
                        continue        # no boats yet to get there
                    if t["terrain"] in spec["terrain"] and state.check_improve(e, world, _at(k, u), imp)[0]:
                        rank = 2 if k in worked else 0.5
                        if t.get("wonder_craft") and imp in ((rules.WONDER_CRAFT.get(t["near_wonder"]) or {}).get("improvement") or ()):
                            rank += 1.0     # worth more here, and then worth working
                        if imp == "terrace":
                            rank += 0.1 + 0.3 * state.peaks_beside(world, k)
                        elif imp == "polder":
                            rank = 2.4
                        elif imp == "camp" and t["terrain"] in ("forest", "tundra") and state.special(e, "siberia"):
                            rank = 2.3          # works without a citizen
                        if best is None or (rank, -dist) > best[0]:
                            best = ((rank, -dist), k, imp)
        return (best[1], best[2]) if best else None

    def _walk_settler(self, view, u):
        e, world = self.e, view.world
        plan = u.get("plan")
        if plan and [u["q"], u["r"]] == list(plan):
            if state.found_city(e, world, *plan)[0]:
                e["units"].remove(u)
                return
            plan = None
        if plan and u.get("goal"):
            t = world["tiles"].get(mapgen.key(*plan))
            if t and not t.get("owner"):
                return          # still on its way, and the spot is still free
        spot = (paired_city_spot(e, world, (u["q"], u["r"])) if e.get("paired_provinces")
                else city_spot(e, world, (u["q"], u["r"]), lo=3, hi=6,
                               nature_weight=3.0 if self.strategy == "renown" else 0.0,
                               foxglove=self._foxglove_open(world)))
        if not spot:
            return
        u["plan"] = list(spot)
        if not state.send_unit(e, world, u["id"], *spot)[0]:
            u["plan"] = None
        elif [u["q"], u["r"]] == u["plan"] and state.found_city(e, world, *spot)[0]:
            e["units"].remove(u)

    def _outpost_to(self, view, q, r):
        """Plant the Outpost at (q, r), walking it there first in a real game."""
        e, world = self.e, view.world
        unit = next(u for u in e["units"] if u["type"] == "outpost")
        if not view.walk:
            unit["q"], unit["r"] = q, r
        elif (unit["q"], unit["r"]) != (q, r):
            if unit.get("plan") != [q, r] or not unit.get("goal"):
                unit["plan"] = [q, r]
                if not state.send_unit(e, world, unit["id"], q, r)[0]:
                    return False
            if (unit["q"], unit["r"]) != (q, r):
                return False
        ok, _why = state.plant_outpost(e, world, unit["id"], view.others)
        if ok:
            view.planted()
        return ok

    def _plant_outpost(self, view, rival):
        """Put an outpost where it reaches the most of the rival's unprotected tiles."""
        world = view.world
        guards = rival.get("cities") or []
        theirs = [k for k, t in world["tiles"].items()
                  if t.get("owner") == rival["uid"] and rules.is_land(t["terrain"])
                  and not state.guard_reason(guards, k) and k not in view.fresh]
        best = None
        # Sorted: set order changes from run to run, which made the sim's results wobble.
        for k in sorted({mapgen.key(*t) for x in theirs for t in mapgen.workable_tiles(*mapgen.unkey(x), 2)}):
            t = world["tiles"].get(k)
            if t is None or t.get("owner") or not rules.is_land(t["terrain"]):
                continue
            q, r = mapgen.unkey(k)
            if any(mapgen.distance((q, r), (c["q"], c["r"])) < rules.OUTPOST_CITY_GAP for c in guards):
                continue
            reach = sum(1 for x in theirs if mapgen.distance((q, r), mapgen.unkey(x)) <= rules.OUTPOST_REACH)
            if best is None or reach > best[0]:
                best = (reach, q, r)
        if best:
            self._outpost_to(view, best[1], best[2])

    def _plant_near(self, view, target):
        """Outpost next to a rival's tile, as far from their cities as the rules need."""
        e, world = self.e, view.world
        tq, tr = mapgen.unkey(target)
        for q, r in mapgen.neighbors(tq, tr):
            t = world["tiles"].get(mapgen.key(q, r))
            if t is None or t.get("owner") or not rules.is_land(t["terrain"]):
                continue
            if view.walk:
                if state.check_outpost(e, world, {"q": q, "r": r}, view.others)[0]:
                    self._outpost_to(view, q, r)
                    return
            elif self._outpost_to(view, q, r):
                return

    def _build_outpost(self, cap):
        e = self.e
        if not any(q["id"] == "outpost" for c in e["cities"] for q in c["queue"]):
            if state.queue_item(e, cap, "unit", "outpost")[0]:
                to_front(cap, "unit", "outpost")

    # -- blocking -------------------------------------------------------------
    def find_threat(self, view, prog):
        # Whether anyone could send Spies at us: Counterintelligence waits for it.
        self.mem["rival_spies"] = any(o.get("espionage") for o in view.others)
        if not self.mem["block"]:
            self.mem["threat"] = None
            return
        self.mem["prep"] = self.strategy in PREP_STRATEGIES and any(
            (prog.get(o["uid"]) or {}).get("frontier", 0) >= PREP_AT for o in view.others)
        mine = max(prog[self.e["uid"]].values())
        best = None
        for other in view.others:
            for kind, value in (prog.get(other["uid"]) or {}).items():
                if value >= BLOCK_AT and value > mine + BLOCK_LEAD and (best is None or value > best[0]):
                    best = (value, kind, other["uid"])
        self.mem["threat"] = [best[1], best[2]] if best else None

    def use_spy(self, view):
        """Spend a finished spy on whoever is furthest along a victory it can touch.

        The threat that prompted the Covert Operation has usually moved on by
        the time it finishes, so this doesn't ask whether Science is still the
        top threat: a spy in hand is production already spent.
        """
        e = self.e
        if view.spy is None:
            return
        if state.walking_spies(e):
            self._walk_spies(view)
            return
        if state.spy_charges(e) < 1:
            return
        # Work down the leaders: a refusal (nothing left to hit on that player)
        # used to hand the spy back and retry the same target every turn, so a
        # second operation could never land anywhere.
        target = view.targets.get("renown") or 0

        def threat_of(p):
            """How close this rival is to a victory a spy can touch."""
            renown = (float(p.get("renown") or 0.0) / target) if target else 0.0
            return max(float(p.get("science_progress") or 0.0), renown)

        order = sorted(view.others, key=threat_of, reverse=True)
        art_mark = self._art_mark(view)
        if art_mark and not (order and float(order[0].get("science_progress") or 0.0) >= ART_SPY_GUARD):
            order = [art_mark] + [p for p in order if p is not art_mark]
        for lead in order:
            if threat_of(lead) < SPY_AT and lead is not art_mark:
                return
            ok, _msg, request = state.send_spy(e, lead["uid"], lead.get("name"))
            if not ok or not request:
                return
            if view.spy(lead["uid"]):
                return
            state.refund_spy(e)

    def _art_mark(self, view):
        """0.49+ (works): the rival with the most Art, when we have a free Art
        slot to bring a piece home to."""
        e = self.e
        if not state.works_game(e) or state.empire_free_slots(e, "art") <= 0:
            return None
        holders = [p for p in view.others if p.get("art")]
        return max(holders, key=lambda p: (len(p["art"]), p["uid"])) if holders else None

    def _art_spies(self, view):
        """Renown (0.49+ works games): a Covert Operation to steal Art, when a
        rival holds some and we have a free Art slot; use_spy sends it."""
        e = self.e
        if (self.strategy != "renown" or not state.works_game(e) or not e.get("espionage")
                or view.spy is None
                or rules.SPY_TECH not in set((e.get("techs") or {}).get("researched") or [])
                or state.spies_in_hand(e) > 0 or self.mem.get("art_spies", 0) >= ART_SPIES
                or not self._art_mark(view)
                or any(q["id"] == rules.SPY_PROJECT for c in e["cities"] for q in c.get("queue") or [])):
            return
        for c in sorted(e["cities"], key=lambda c: -len(c.get("worked") or [])):
            if state.queue_item(e, c, "project", rules.SPY_PROJECT, view.world)[0]:
                to_front(c, "project", rules.SPY_PROJECT)
                self.mem["art_spies"] = self.mem.get("art_spies", 0) + 1
                return

    def _bureau(self, view):
        """0.56+ (spy_missions): an Intelligence Bureau in the capital once a
        rival can send Spies and Counterintelligence is in."""
        e = self.e
        if (not state.spy_missions(e) or view.spy is None
                or state.item_tech(e, "building", "intel_bureau") not in set((e.get("techs") or {}).get("researched") or [])
                or not any(p.get("espionage") for p in view.others)):
            return
        cap = e["cities"][0]
        if "intel_bureau" in (cap.get("buildings") or []) or any(
                q["id"] == "intel_bureau" for q in cap.get("queue") or []):
            return
        queue_first(e, cap, [("building", "intel_bureau")], view.world)

    def _mission_spies(self, view):
        """0.56+ (spy_missions): Spies act on reaching their target. A free one
        steals a Work when a rival holds Art and we have room for it (or the
        leader is racing for Renown), and otherwise sabotages the research of
        whoever is furthest along a victory a spy can touch. Cities with an
        Intelligence Bureau come last."""
        e, world = self.e, view.world
        for a in state.spy_arrivals(e, view.others):
            # "caught" and "empty" are truthy: that Spy is gone.
            if not view.spy(a["to"], a.get("trail"), a.get("mission"), a.get("site")):
                state.refund_spy(e)
        free = state.free_spies(e)
        if not free:
            return
        target = view.targets.get("renown") or 0

        def renown_of(p):
            return (float(p.get("renown") or 0.0) / target) if target else 0.0

        land_target = view.targets.get("frontier") or 0

        def land_of(p):
            land = p.get("frontier_land") if p.get("frontier_land") is not None else p.get("land")
            return (float(land or 0) / land_target) if land_target else 0.0

        def threat_of(p):
            # Frontier too: a revolt sets it back (0.56+).
            return max(float(p.get("science_progress") or 0.0), renown_of(p), land_of(p))

        seen = e.get("explored") or ()
        leads = [p for p in sorted(view.others, key=threat_of, reverse=True)
                 if threat_of(p) >= SPY_AT and state.spy_targets(p, state.works_game(e), seen)]
        art_mark = self._art_mark(view)
        pick = None
        if art_mark and not (leads and float(leads[0].get("science_progress") or 0.0) >= ART_SPY_GUARD):
            rows = [t for t in state.spy_targets(art_mark, True, e.get("explored") or ())
                    if t["mission"] == "work" and t["kind"] != "archive"]
            rows.sort(key=lambda t: (t["bureau"], t["kind"] != "museum"))
            pick = (art_mark, rows[0]) if rows else None
        if pick is None and leads:
            lead = leads[0]
            rows = state.spy_targets(lead, state.works_game(e), e.get("explored") or ())
            if land_of(lead) >= max(renown_of(lead), float(lead.get("science_progress") or 0.0)):
                # Their land: revolt where they hold the most, a Bureau-free city first.
                held = {}
                for k, t in world["tiles"].items():
                    if t.get("owner") == lead["uid"]:
                        c = state.site_city(lead.get("cities"), k)
                        if c:
                            held[c.get("name")] = held.get(c.get("name"), 0) + 1
                revolts = sorted((t for t in rows if t["mission"] == "revolt"),
                                 key=lambda t: (t["bureau"], -held.get(t["city"], 0)))
                pick = (lead, revolts[0]) if revolts else None
            elif renown_of(lead) > float(lead.get("science_progress") or 0.0) and state.works_game(e):
                work = sorted((t for t in rows if t["mission"] == "work"),
                              key=lambda t: (t["bureau"], t["kind"] == "archive", t["kind"] != "museum"))
                pick = (lead, work[0]) if work else None
            if pick is None and land_of(lead) < max(renown_of(lead), float(lead.get("science_progress") or 0.0)):
                sci = [t for t in rows if t["mission"] == "science"]
                pick = (lead, sci[0]) if sci else None
        if pick:
            state.send_spy_mission(e, world, pick[0], pick[1]["mission"], pick[1]["site"])

    def _walk_spies(self, view):
        """0.45+: Spies act on reaching a rival's capital; idle ones set off
        for the capital of whoever is furthest along a victory a spy can touch."""
        e, world = self.e, view.world
        if state.spy_missions(e):
            self._mission_spies(view)
            return
        for a in state.spy_arrivals(e, view.others):
            # "caught" (0.46+: a Watchtower on its route) is truthy: the Spy is gone.
            if not view.spy(a["to"], a.get("trail")):
                state.refund_spy(e)
        target = view.targets.get("renown") or 0

        def threat_of(p):
            renown = (float(p.get("renown") or 0.0) / target) if target else 0.0
            return max(float(p.get("science_progress") or 0.0), renown)

        leads = [p for p in sorted(view.others, key=threat_of, reverse=True)
                 if threat_of(p) >= SPY_AT and state.rival_capital(p)]
        art_mark = self._art_mark(view)
        if art_mark and state.rival_capital(art_mark) and not (
                leads and float(leads[0].get("science_progress") or 0.0) >= ART_SPY_GUARD):
            leads = [art_mark]      # 0.49+: room for a Work of Art, and someone holds one
        if not leads:
            return
        cap = state.rival_capital(leads[0])
        for u in [u for u in e.get("units") or [] if u.get("type") == "spy"]:
            if not u.get("goal") or tuple(u["goal"]) != cap:
                state.send_unit(e, world, u["id"], *cap)

    def _frontier_spies(self, view):
        """Frontier (0.45+): keep a Covert Operation coming while any rival is
        FRONTIER_SPY_AT along a victory a spy can touch; use_spy sends it."""
        e = self.e
        if (self.strategy != "frontier" or not e.get("espionage") or view.spy is None
                or not state.dear_techs(e)
                or rules.SPY_TECH not in set((e.get("techs") or {}).get("researched") or [])
                or state.spies_in_hand(e) > 0
                or int(e.get("spies_built") or 0) >= FRONTIER_SPY_MAX
                or any(q["id"] == rules.SPY_PROJECT for c in e["cities"] for q in c.get("queue") or [])):
            return
        target = view.targets.get("renown") or 0

        def threat_of(p):
            renown = (float(p.get("renown") or 0.0) / target) if target else 0.0
            return max(float(p.get("science_progress") or 0.0), renown)

        if not view.others or max(threat_of(p) for p in view.others) < FRONTIER_SPY_AT:
            return
        # The city that would finish it soonest: the most production.
        for c in sorted(e["cities"], key=lambda c: -len(c.get("worked") or [])):
            if state.queue_item(e, c, "project", rules.SPY_PROJECT, view.world)[0]:
                to_front(c, "project", rules.SPY_PROJECT)
                return

    def act_on_threat(self, view):
        if not self.mem["threat"]:
            return
        kind, uid = self.mem["threat"]
        rival = view.player(uid)
        if rival is None:
            self.mem["threat"] = None
            return
        e, world = self.e, view.world
        cap = e["cities"][0]
        if kind == "renown":
            # Matching their culture was measured to do nothing: rivals hold almost
            # no renown, so the lead rule never binds. A Covert Operation does --
            # it silences their culture buildings for a day.
            if e.get("espionage"):
                if rules.SPY_TECH not in set((e.get("techs") or {}).get("researched") or []):
                    return                       # research() is heading there
                if state.spies_in_hand(e) > 0:
                    return                       # use_spy sends it
                if not any(q["id"] == rules.SPY_PROJECT
                           for c in e["cities"] for q in c.get("queue") or []):
                    for c in e["cities"]:
                        if state.queue_item(e, c, "project", rules.SPY_PROJECT, world)[0]:
                            to_front(c, "project", rules.SPY_PROJECT)
                            break
                return
            for b in ("monument", "amphitheater"):
                if b in cap.get("buildings", []):
                    continue
                if not any(q["id"] == b for q in cap["queue"]):
                    if state.queue_item(e, cap, "building", b)[0]:
                        to_front(cap, "building", b)
                break
        elif kind == "frontier":
            # 0.56+: a Spy can incite a revolt in their land (use_spy sends it).
            if (state.spy_missions(e) and view.spy is not None and e.get("espionage")
                    and rules.SPY_TECH in set((e.get("techs") or {}).get("researched") or [])
                    and state.spies_in_hand(e) == 0
                    and not any(q["id"] == rules.SPY_PROJECT for c in e["cities"] for q in c["queue"])):
                for c in e["cities"]:
                    if state.queue_item(e, c, "project", rules.SPY_PROJECT, world)[0]:
                        break
            # Plant outposts in front of their border; take tiles if you're a neighbour.
            # (Sending a settler toward them to become a neighbour was tried: it cost
            # the blocker more than the Frontier player, whose win rate went up.)
            if view.outposts and _outposts_left(e) and self.met(rival):
                if any(u["type"] == "outpost" for u in e["units"]):
                    self._plant_outpost(view, rival)
                else:
                    self._build_outpost(cap)
            for _ in range(10):
                if state.land_budget(e) < state.claim_cost(e):
                    break
                if not self._buy_tile(view, only_from=uid):
                    break
                self.mem["blocks"] += 1
        elif kind == "science":
            # Research can't be taken, so the only move is a Covert Operation:
            # research Espionage, build one, then send the spy at the leader.
            if not e.get("espionage") or view.spy is None:
                return
            # research() puts Espionage at the front of the plan while the
            # threat stands; nothing to build until it lands.
            if rules.SPY_TECH not in set((e.get("techs") or {}).get("researched") or []):
                return
            if state.spies_in_hand(e) > 0:
                return              # use_spy sends it; this branch only builds
            if not any(q["id"] == rules.SPY_PROJECT for c in e["cities"] for q in c["queue"]):
                for c in e["cities"]:
                    if state.queue_item(e, c, "project", rules.SPY_PROJECT, world)[0]:
                        to_front(c, "project", rules.SPY_PROJECT)
                        break
        elif kind == "wonders":
            # Take a site the leader still needs (from an outpost if not a neighbour).
            fort = set(rival.get("fortified") or [])
            sites = [k for k in rival.get("wonder_building") or [] if k not in fort]
            if sites and view.outposts:
                checks = {k: state.check_claim(e, world, k, view.others, view.fresh, ignore_cost=True)
                          for k in sites if k not in view.refused}
                reach = [k for k, chk in checks.items() if chk[0]]
                if reach:
                    if state.land_budget(e) >= min(checks[k][2] for k in reach):
                        for k in reach:
                            if self._claim(view, k, why="site"):
                                break
                elif _outposts_left(e) and self.met(rival):
                    if any(u["type"] == "outpost" for u in e["units"]):
                        self._plant_near(view, sites[0])
                    else:
                        self._build_outpost(cap)
            # Or finish a wonder the leader still needs before they do: their copy costs more.
            need = [w for w in rules.WONDERS if w not in (rival.get("wonders") or []) and w not in view.firsts]
            if need and not any(q["kind"] == "wonder" for q in cap["queue"]):
                for w in need:
                    if state.queue_item(e, cap, "wonder", w, world)[0]:
                        to_front(cap, "wonder", w)
                        break


# ---------------------------------------------------------------------------
# The planner: computer players seated from 0.62 on
#
# Brain follows a fixed list for each victory, so two games for the same victory
# played out alike. A Planner draws a style when it first plays and then weighs
# everything it could research or build: what it brings its victory over the days
# left, against what it costs. Each player also leans a little its own way
# (Planner.taste), more so on the easier levels. A Brain already in a game stays
# a Brain (seat / brain_for).
# ---------------------------------------------------------------------------

# cities: how many it settles for. like: how much more it thinks of these than
# their worth alone (resources, buildings, wonders and techs). envoys: how many.
STYLES = {
    "science": {
        "big_cities": {"cities": 3, "like": {"food": 1.8, "granary": 1.3, "aqueduct": 1.5, "hospital": 1.5,
                                             "hanging_gardens": 1.6, "sanitation": 1.4, "agriculture": 1.3}},
        "many_cities": {"cities": 5, "like": {"library": 1.3, "observatory": 1.3, "pyramid_of_retention": 1.6,
                                              "great_library": 1.4, "workshop": 1.2}},
        "funded": {"cities": 4, "like": {"research_lab": 5.0, "gold": 1.6, "culture": 1.3, "mint": 1.4, "market": 1.4, "bank": 1.3,
                                         "helix_institute": 1.4, "big_ben": 1.4, "monument": 1.2}},
    },
    "renown": {
        "patron": {"cities": 4, "envoys": 2, "like": {"museum": 1.3, "archive": 1.3, "opera_house": 1.3,
                                                      "sydney_opera_house": 1.5, "printing_press": 1.3}},
        "monuments": {"cities": 4, "envoys": 1, "like": {"the_metronome": 1.6, "grand_forum": 1.5, "hanging_gardens": 1.3,
                                                         "wonder": 1.4, "heritage": 1.6, "workshop": 1.3}},
        "diplomat": {"cities": 5, "envoys": 4, "like": {"rhetoric": 1.8, "diplomacy": 1.8, "consulate": 1.6,
                                                        "amphitheater": 1.2}},
    },
    "frontier": {
        "settler": {"cities": 7, "like": {"pyramid_of_retention": 1.8, "granary": 1.3, "survey_office": 1.2}},
        "merchant": {"cities": 4, "like": {"gold": 1.3, "market": 1.4, "bank": 1.4, "stock_exchange": 1.5, "mint": 1.3,
                                           "big_ben": 1.4, "trade": 1.3}},
        "marches": {"cities": 5, "warriors": 3, "like": {"watchtower": 1.4, "meridian_observatory": 1.6,
                                                         "colossus": 1.4, "workshop": 1.3, "tactics": 1.5}},
    },
}
# 0.70+ games: how a country leans when a computer plays it. goals: the victories its own
# things help most, best first. like: on top of its style's. scouts: more while a rival is
# still unfound, for those whose power counts the rivals they have found.
COUNTRY_LEANS = {
    "Canada": {"goals": ("renown", "frontier"), "like": {"market": 1.3, "currency": 1.2}},
    "China": {"goals": ("renown", "science"), "like": {"library": 1.3, "granary": 1.2}},
    "Egypt": {"goals": ("renown", "science"), "like": {"wonder": 1.4, "monument": 1.3, "food": 1.2}},
    "France": {"goals": ("renown", "science"), "scouts": 1,
               "like": {"museum": 1.6, "heritage": 1.3, "opera_house": 1.2, "drama": 1.2}},
    "Germany": {"goals": ("frontier", "renown"), "scouts": 1, "like": {"workshop": 1.4, "apprenticeship": 1.2}},
    "Greece": {"goals": ("renown", "science"), "scouts": 1, "like": {"library": 1.2}},
    "India": {"goals": ("frontier", "science"), "like": {"food": 1.3, "aqueduct": 2.5}},
    "Iran": {"goals": ("renown", "frontier"), "scouts": 1, "like": {"monument": 1.4}},
    "Italy": {"goals": ("renown", "frontier"), "like": {"monument": 1.3, "rhetoric": 1.3, "diplomacy": 1.2}},
    "Japan": {"goals": ("renown", "science"), "like": {"monument": 1.3}},
    "Korea": {"goals": ("science", "frontier"), "scouts": 1, "like": {"observatory": 1.4, "rhetoric": 1.4}},
    "Mexico": {"goals": ("science", "renown"), "like": {"amphitheater": 1.8, "drama": 1.5}},
    "Morocco": {"goals": ("frontier", "science"), "scouts": 1, "like": {"bank": 1.4, "gold": 1.2}},
    "Netherlands": {"goals": ("frontier", "renown"), "like": {"gold": 1.1}},
    "Norway": {"goals": ("renown", "frontier"), "like": {"monument": 1.3, "archive": 1.3, "printing_press": 1.2}},
    "Peru": {"goals": ("frontier", "science"), "like": {"wonder": 1.2}},
    "Russia": {"goals": ("frontier", "renown"), "like": {"granary": 1.3, "amphitheater": 1.3, "opera_house": 1.2}},
    "Turkey": {"goals": ("frontier", "renown"), "like": {"market": 1.3}},
    "United Kingdom": {"goals": ("renown", "frontier"), "like": {"workshop": 1.3, "railroads": 1.3}},
    "United States": {"goals": ("science", "frontier"), "like": {"survey_office": 1.3, "rhetoric": 1.2}},
}
HOMELAND_PULL = 5.0         # what land that suits its country adds to a spot for a new city, in free tiles


def lean(e):
    return COUNTRY_LEANS.get(e.get("country") or "", {}) if e.get("country_kit") else {}


def goal_for(country, choices, rng=random):
    """A victory for a computer player of this country, from `choices`: more often
    one its own things help with."""
    goals = COUNTRY_LEANS.get(country or "", {}).get("goals") or ()
    return rng.choices(list(choices), [{0: 5, 1: 3}.get(goals.index(v), 1) if v in goals else 1 for v in choices])[0]


def homeland_pull(e, world, q, r):
    """How well a spot for a city suits its country, in free tiles (0.70+ games)."""
    if not e.get("country_kit"):
        return 0.0
    return HOMELAND_PULL * mapgen.suits(world["tiles"], mapgen.key(q, r), e.get("country"))


TASTE = {"easy": 0.45, "normal": 0.25, "hard": 0.12}    # how far a player strays from what pays best
# Hidden help, by victory: (worked tiles, reviews, gold a night), as BOT_YIELD_BOOST,
# BOT_REVIEW_BOOST and BOT_DAILY_GOLD are for a Brain. About half of a Brain's, and
# like its boosts it fades out in longer games (PLAN_HELP_GONE).
PLAN_HELP = {"science": (0.12, 0.10, 0.0), "renown": (0.15, 0.10, 0.0), "frontier": (0.27, 0.10, 30.0)}
# The share of a usual day each level does, in games of 7 days and of 14.
PLAN_REVIEWS = {"easy": (0.64, 0.62), "normal": (0.89, 0.82), "hard": (1.10, 0.95)}


# Frontier needs none past 9 days; the other two keep this much on worked tiles.
PLAN_HELP_GONE = {"science": 14, "renown": 14, "frontier": 10}
PLAN_HELP_LONG = {"renown": 0.22, "science": 0.12}


def plan_help(e, level):
    """(worked tiles, reviews, gold a night) of hidden help for this Planner's game."""
    aim = e["ai"]["strategy"]
    days = int(e.get("target_days") or rules.TARGET_GAME_DAYS)
    gone = PLAN_HELP_GONE[aim]
    fade = max(0.0, min(1.0, (gone - days) / float(gone - 7))) * plan_share(level, e)
    tiles, reviews, gold = PLAN_HELP[aim]
    keeps = PLAN_HELP_LONG.get(aim, 0.0) * plan_share(level, e) if days >= 10 else 0.0
    return max(tiles * fade, keeps), reviews * fade, gold * fade


def plan_share(level, e):
    days = int((e or {}).get("target_days") or rules.TARGET_GAME_DAYS)
    short, long_ = PLAN_REVIEWS[level]
    return short + (long_ - short) * max(0.0, min(1.0, (days - 7) / 7.0))


LATER_PROD = 0.4
FOOD_CAP = 2.5
TILE_WISHES = {"science": {"science": 2.4}, "renown": {"renown": RENOWN_TILE_WEIGHT, "prod": 2.4}, "frontier": {}}
SWITCH_FROM_DAY = 0.55      # of the game: when a player may change its mind about its victory
SWITCH_BELOW = 0.65        # ...if it would end the game short of this much of it
SWITCH_LEAD = 0.25          # ...and this much further along another
LAND_BUILDER_DAYS = 2.5     # (0.71+) no more Builders for its own land this close to the end
PLAN_SKIP_TECHS = {"satellites", "cryptography"}
PLAN_SKIP_BUILDINGS = {"satellite", "intel_bureau"}     # _bureau looks after the second
# (0.68+) how keen players who don't need the trial are on it: mean and spread, as logs.
TRIAL_LEAN = {"renown": (0.2, 0.9), "frontier": (-1.1, 0.9)}
FOXGLOVE_PULL = 5.0         # (0.68+) open land a Foxglove tile is worth to a Science player settling a city
FEE_SHARE = 0.6             # of its daily gold a Frontier player lets land upkeep take before its last push


@functools.lru_cache(maxsize=8192)
def _taste(uid, seed, iid, spread):
    return math.exp(random.Random("%s:%s:taste:%s" % (uid, seed, iid)).gauss(0.0, spread))


def modern(e):
    """Whether this game plays by the rules a Planner knows."""
    return bool(e.get("territory_frontier") and state.works_game(e) and state.spy_missions(e)
                and state.science_rework(e) and state.science_trial(e))


def seat(empire, strategy, level):
    """A new computer player for this empire."""
    kind = Planner if modern(empire) else Brain
    if kind is Planner:
        # A seat taken over from someone who left already has cities.
        out = sum(u.get("type") == "settler" for u in empire.get("units") or [])
        empire.setdefault("ai", {}).update(plan=1, made=max(0, len(empire.get("cities") or []) - 1) + out)
    return kind(empire, strategy, LEVELS[level]["block"], level=level)


def brain_for(empire, level=None):
    """The player already running this empire."""
    kind = Planner if (empire.get("ai") or {}).get("plan") else Brain
    return kind(empire, level=level)


class Planner(Brain):
    """Weighs its choices (see above). Units, spies and blocking are Brain's."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.mem["plan"] = 1
        self._world = self._view = None

    # -- who it is ---------------------------------------------------------------
    def _rng(self, what):
        return random.Random("%s:%s:%s" % (self.e.get("uid"), self.e.get("eureka_seed"), what))

    def taste(self, iid):
        """How this player leans on one item: the same all game."""
        return _taste(self.e.get("uid"), self.e.get("eureka_seed"), iid,
                      TASTE.get(self.mem.get("level"), 0.25)) * self.like(iid)

    def like(self, iid):
        return float(self.style["like"].get(iid, 1.0)) * float((lean(self.e).get("like") or {}).get(iid, 1.0))

    @property
    def style(self):
        kinds = STYLES[self.strategy]
        if self.mem.get("style") not in kinds:
            self.mem["style"] = self._rng("style:%s" % self.strategy).choice(sorted(kinds))
        return kinds[self.mem["style"]]

    def turn(self, view):
        self._land = view.world
        self._world, self._view = view.world, view
        self._maybe_switch(view)
        super().turn(view)

    def _tile_weights(self):
        """What its citizens would rather work."""
        return dict(TILE_WISHES[self.strategy])

    def _maybe_switch(self, view):
        """Once a day, late enough to tell: go for another victory if ours is out of
        reach and that one isn't, going by how fast each is coming along."""
        e = self.e
        day = int(e.get("day") or 1)
        if self.mem.get("looked") == day or day < 1 + SWITCH_FROM_DAY * self._days():
            return
        self.mem["looked"] = day
        now = progress([public_player(e, view.world, view.others)] + view.others, view.targets)[e["uid"]]
        d = max(1.0, self._days() - day + 1.0)
        reach = dict(now)
        cost = sum(rules.tech_base_cost(t, True, state.tech_step(e)) for t in state.tech_path(
            {"techs": {"researched": []}}, rules.SCIENCE_FINAL_TECH)) * state.science_unit(e)
        reach["science"] = now["science"] + 0.9 * d * self.science_a_day() * rules.SCIENCE_TECH_WEIGHT / cost
        if view.targets.get("renown"):
            reach["renown"] = now["renown"] + 2.5 * d * state.works_renown_per_tick(e) * self._ticks() / view.targets["renown"]
        reach["frontier"] = now.get("frontier", 0.0) + (0.10 if self.strategy == "frontier" else 0.04) * d
        mine = reach.get(self.strategy, 0.0)
        best = max(sorted(reach), key=lambda k: reach[k])
        if mine < SWITCH_BELOW and reach[best] > mine + SWITCH_LEAD:
            self.mem.setdefault("was", []).append(self.strategy)
            self.mem["strategy"] = best
            self.mem.pop("goal", None)
            self.mem.pop("price", None)
            e.pop("tile_weights", None)

    # -- how much there is to gain ---------------------------------------------------
    def _days(self):
        return int(self.e.get("target_days") or rules.TARGET_GAME_DAYS)

    def days_left(self):
        e = self.e
        done = min(1.0, e.get("reviews_today", 0) / float(max(1, e["baseline"])))
        return max(1.5, self._days() - int(e.get("day") or 1) + 1 - done)      # games play on until someone wins

    def _ticks(self):
        """Tile payouts in one of its days."""
        return state.tiles_per_day() * level_share(self.mem.get("level"), self.e)

    def science_a_day(self):
        e = self.e
        fx = state.review_effects(e, self._world)
        cards = rules.DAY_WORK_UNITS * level_share(self.mem.get("level"), e) * (1.0 + fx.get("review_mult", 0.0))
        return cards * state.science_speed(e) * (0.9 * (0.95 + fx.get("science_per_correct", 0.0))
                                                 + fx.get("science_per_review", 0.0))

    def _worth(self):
        """What a unit of each resource is worth to this victory (science, renown or
        gold being 1), and the day's yields of every city."""
        e, d = self.e, self.days_left()
        ticks = self._ticks()
        rows = {}
        for c in e["cities"]:
            y = state.tile_tick_yields(e, self._world, c)
            rows[c["id"]] = {k: v * ticks for k, v in y.items()}
            rows[c["id"]]["prod"] += state.city_local_production(c, e)
        prod = float(self.mem.get("price") or 1.0)
        mints = sum("mint" in (c.get("buildings") or []) for c in e["cities"])
        culture = rules.CULTURE_DAILY + 6 + sum(r["culture"] for r in rows.values())
        spare_mint = mints * rules.MINT_CULTURE_PER_DAY > culture
        if self.strategy == "science":
            w = {"sci": 1.0, "gold": max(0.2, 0.8 / rules.LAB_GOLD_PER_SCIENCE), "renown": 0.0,
                 "culture": 0.6 if spare_mint else 0.25 if "helix_institute" in (e.get("wonders") or []) else 0.05}
        elif self.strategy == "renown":
            w = {"sci": 0.4, "gold": 0.5, "renown": 1.0, "culture": min(2.2, 0.28 * d)}
        else:
            w = {"sci": 0.25, "gold": 1.0, "renown": 0.0,
                 "culture": 0.9 * rules.MINT_GOLD_PER_CULTURE_PAR if spare_mint else 0.05}
        # The first things built pay far better than what is left later, so production to
        # come is worth less than production in hand (spot).
        self.spot = prod * min(1.0, d / 3.0)
        w["prod"] = LATER_PROD * self.spot
        for k in ("gold", "culture"):
            w[k] *= self.like(k)
        w["sci"] /= state.science_unit(e)       # double_science games: a point is worth half
        self.w, self.rows, self.culture_a_day = w, rows, culture
        self.sci_unit = (rules.DAY_WORK_UNITS * 0.9 * level_share(self.mem.get("level"), e)
                         * state.science_speed(e))
        return w

    def _food(self, c, extra, d):
        """What `extra` food a day is worth to this city: more citizens, sooner."""
        w = self.w
        citizen = self._ticks() * (1.6 * w["prod"] + 0.7 * w["gold"])
        if "library" in (c.get("buildings") or []):
            citizen += state.library_rates(self.e)[1] * self.sci_unit * w["sci"]
        grown = extra * d / float(state.food_to_grow(int(c.get("pop", 1)) + 2, self.e))
        return self.like("food") * min(grown, FOOD_CAP) * citizen * d / 2.0

    def _fee_saved(self, c):
        """Gold a night a Watchtower by this city saves on land upkeep."""
        e = self.e
        target = e.get("frontier_target")
        if not target:
            return 0.0
        land = state.land_count(e["uid"], self._world)
        if self.strategy == "frontier":
            land = max(land, 0.75 * target)
        near = sum(1 for q, r in mapgen.workable_tiles(c["q"], c["r"], 2)
                   if (self._world["tiles"].get(mapgen.key(q, r)) or {}).get("owner") == e["uid"])
        kept = rules.WATCHTOWER_UPKEEP_DISCOUNT * (max(near, 12) if self.strategy == "frontier" else near)
        return state.upkeep_fee(land, target, e) - state.upkeep_fee(land - kept, target, e)

    def building_gain(self, c, bid, d):
        """What this building in this city brings over d days."""
        if d <= 0.0:
            return 0.0
        e, w, y = self.e, self.w, self.rows[c["id"]]
        fx = rules.BUILDINGS[bid].get("effect") or {}
        pop = int(c.get("pop", 1)) + 1
        out = 0.0
        # Beside a natural wonder it makes more (rules.WONDER_CRAFT), if this city has the land there.
        there = state.wonder_sites(e, self._world, c, bid)
        extra = state.beside_wonder(self._world["tiles"][there[0]], bid) if there else {}
        more = 1.0 + (extra.get("boost") or 0.0)
        if fx.get("local_food_mult"):
            out += self._food(c, y["food"] * fx["local_food_mult"] * more, d)
        if fx.get("local_prod_mult"):
            out += y["prod"] * fx["local_prod_mult"] * more * w["prod"] * d
        if fx.get("gold_mult"):
            out += y["gold"] * fx["gold_mult"] * more * w["gold"] * d
        if bid == "library":
            mult = 1.0 + state.empire_effects(e).get("library_science_mult", 0.0)
            out += (state.library_rates(e)[0] + state.library_rates(e)[1] * pop) * more * mult * self.sci_unit * w["sci"] * d
        if bid in ("observatory", "hospital"):
            base, per = state.city_science_rates(e, bid)
            out += (base + per * pop + (extra.get("science") or 0) * state.science_unit(e)) * self._ticks() * w["sci"] * d
        if bid == "research_lab":
            gold = sum(r["gold"] for r in self.rows.values()) + min(e["resources"].get("gold", 0.0), 150) / d
            labs = sum("research_lab" in (x.get("buildings") or []) for x in e["cities"])
            use = max(0.0, min(rules.LAB_GOLD_PER_DAY, 0.8 * gold - labs * rules.LAB_GOLD_PER_DAY))
            out += use / rules.LAB_GOLD_PER_SCIENCE * state.science_unit(e) * w["sci"] * d
        if fx.get("culture_rate"):
            tiles = y["prod"] / (state.city_production_multiplier(c) or 1.0) / rules.TILE_PROD_MULT / state.prod_unit(e)
            out += tiles * rules.TILE_PROD_MULT * state.building_culture_rate(e, bid) * more * w["culture"] * d
        own = state.special_item(e, "building", bid)
        if fx.get("writing_slots") or fx.get("art_slots"):
            out += self._slots(fx.get("writing_slots", 0), fx.get("art_slots", 0) + own.get("art_slots", 0), d)
        if own:
            out += self._special_gain(c, own, d, pop)
        if bid == "mint":
            mints = sum("mint" in (x.get("buildings") or []) for x in e["cities"])
            idle = self.culture_a_day + e["resources"].get("culture", 0.0) / d - mints * rules.MINT_CULTURE_PER_DAY
            use = max(0.0, min(rules.MINT_CULTURE_PER_DAY, idle))
            keep = w["culture"] if self.strategy == "renown" else 0.05
            out += use * max(0.0, rules.MINT_GOLD_PER_CULTURE_PAR * w["gold"] - keep) * d
        if bid == "healing_temple" and self._temple_site(c):
            mult = 1.0 + state.empire_effects(e).get("renown_mult", 0.0)
            out += (pop / float(rules.TEMPLE_PEOPLE) + (rules.TEMPLE_WINGS if state.trial_done(e) >= 2 else 0)) \
                * self._ticks() * mult * w["renown"] * d
        if fx.get("treasury_bonus"):
            out += self._room_for_gold(fx["treasury_bonus"] * rules.BANK_TREASURY_MULT_PAR) * w["gold"]
        if fx.get("stock_interest"):
            out += fx["stock_interest"] * self._ticks() * 0.5 * state.treasury_limit(e) * w["gold"] * d
        if bid == "watchtower":
            out += self._fee_saved(c) * more * w["gold"] * d
        if bid == "survey_office" and self.strategy == "frontier":
            out += rules.SURVEY_CLAIM_DISCOUNT * 12 * state.claim_cost(e) * w["gold"] + 40
        great = state.special(e, "grand_architects")
        if great:                  # the last few buildings before a city's boost bring it nearer
            have = len(c.get("buildings") or ())
            if great["buildings"] - 4 <= have < great["buildings"]:
                left = great["buildings"] - have
                out += great["boost"] * (y["prod"] * w["prod"] + y["gold"] * w["gold"] + y["culture"] * w["culture"]) * max(0.0, d - left) / left
        return out * self.taste(bid)

    def _best_beside(self, c, bid):
        """The most its country's special building could count beside it in this city."""
        e, world = self.e, self._world
        return max((state.beside_count(e, world, k) for k in (mapgen.key(*t) for t in mapgen.workable_tiles(c["q"], c["r"], 2))
                    if state.check_building_site(e, world, c, k, bid)[0]), default=0)

    def _special_gain(self, c, own, d, pop):
        """What a country's special building brings on top of the usual one (rules.SPECIALS)."""
        e, w, n = self.e, self.w, len(self.e["cities"])
        pays = self._ticks() * d
        beside = self._best_beside(c, own["base"]) if any(
            x in own for x in ("camp_gold", "land_culture", "river_prod", "wood_prod", "farm_prod", "peak_renown", "rate")) else 0
        out = (own.get("river_prod", 0) + own.get("wood_prod", 0) + own.get("farm_prod", 0)) * beside * pays * w["prod"]
        out += own.get("peak_renown", 0) * beside * pays * w["renown"]
        if "rate" in own:
            out += own["rate"] * (beside + 1) * self.rows[c["id"]]["prod"] * w["culture"] * d
        if "growth_science" in own:
            out += own["growth_science"] * min(max(0, 12 - pop), 0.8 * d) * w["sci"]
        elif "science" in own and self.strategy == "renown":
            out += own["science"] * pays * w["sci"] * 0.7
        if "resource_gold" in own:
            out += min(own.get("most", 99), len(state.resource_kinds(e, self._world))) * own["resource_gold"] * pays * w["gold"]
        if "road_gold" in own and n > 1:
            out += own["road_gold"] * max(1, n // 2) * pays * w["gold"]
        if "carry" in own:
            out += own["carry"] * min(5.0, d) * w["prod"]
        if "pair_renown" in own and self.strategy == "renown":
            out += own["pair_renown"] * pays * w["renown"] * 0.7
        if "wonder_cut" in own:
            out += own["wonder_cut"] * 150 * w["prod"]
        if "culture" in own and "amphitheater" not in state.all_buildings(e):
            out += own["culture"] * min(12.0, 1.5 * d) * w["culture"]
        if "claims" in own:
            out += own["claims"] * state.claim_cost(e) * w["gold"]
        if "camp_gold" in own:
            out += own["camp_gold"] * max(beside, 1) * pays * w["gold"]
        if "land_culture" in own:
            out += own["land_culture"] * max(beside, 1) * pays * w["culture"]
        if "each" in own:
            out += own["each"] * 1.5 * pays * (w["sci"] if self.strategy == "science" else w["prod"]) * (self.strategy == "renown" or 0.3)
        if "writing_renown" in own and self.strategy == "renown":
            out += own["writing_renown"] * 1.5 * pays * w["renown"]
        if "around" in own:
            has = state.kits.star_choices(e, self._world)
            if not any("observatory" in (x.get("buildings") or ()) for x in e["cities"]):
                out += 3.0 * max(has.values(), default=0) * pays * w["prod"]
        elif own["id"] == "star_tower":
            out += 25 * state.science_unit(e) * w["sci"]
        return out

    def _slots(self, writing, art, d):
        """What room for more Works is worth: renown they'd earn, less their culture."""
        if self.strategy != "renown":
            return 0.0
        e = self.e
        mult = 1.0 + state.empire_effects(e).get("renown_mult", 0.0)
        # Room already waiting for culture comes first.
        waiting = sum(state.empire_free_slots(e, k) * rules.WORKS[k]["cost"] for k in rules.WORKS)
        waiting = max(0.0, waiting - e["resources"].get("culture", 0.0)) / max(20.0, self.culture_a_day)
        out = 0.0
        for n, kind in ((writing, "writing"), (art, "art")):
            spec = rules.WORKS[kind]
            earn = spec["renown"] * self._ticks() * mult * max(0.0, d - 0.5)
            lean = 1.5 if kind == "art" else 0.75         # Art earns far more for its culture
            out += n * lean * max(0.0, earn - 0.3 * spec["cost"])
        return out / (1.0 + 0.5 * waiting)

    def _room_for_gold(self, extra):
        """What a higher treasury limit is worth: tonight's upkeep near the target
        needs more gold than an ordinary treasury holds."""
        e = self.e
        limit = state.treasury_limit(e)
        if self.strategy == "frontier" and e.get("frontier_target"):
            need = 0.85 * state.fee_at_target(e) + 150
            return max(0.0, min(extra, need - limit)) * 1.2
        full = e["resources"].get("gold", 0.0) / max(1.0, limit)
        return 0.3 * extra if full > 0.8 else 0.0

    def wonder_gain(self, wid, d):
        if d <= 0.0:
            return 0.0
        e, w = self.e, self.w
        fx = rules.WONDERS[wid].get("effect") or {}
        have = state.all_buildings(e)
        out = 0.0
        if fx.get("library_science_mult"):
            out += fx["library_science_mult"] * w["sci"] * d * self.sci_unit * sum(
                state.library_science(c, e) for c in e["cities"])
        if fx.get("free_eurekas"):
            out += 45 * state.science_unit(e) * w["sci"]
        if fx.get("eureka_bonus"):
            out += fx["eureka_bonus"] * 0.5 * self.science_a_day() * d * w["sci"]
        if fx.get("science_per_correct"):
            out += fx["science_per_correct"] * self.sci_unit * w["sci"] * d
        if fx.get("culture_to_sci") and self.strategy == "science":
            out += (self.culture_a_day * d + e["resources"].get("culture", 0.0)) / rules.HELIX_CULTURE_TO_SCI * 0.8
        if fx.get("growth_food_cut"):
            out += sum(self._food(c, self.rows[c["id"]]["food"] / 3.0, d) for c in e["cities"])
        if fx.get("settler_discount"):
            more = self._settler_target() - self.mem["made"]
            out += max(0, more) * 0.45 * state.item_cost(e, "unit", "settler") * w["prod"]
        if fx.get("claim_discount") and self.strategy == "frontier":
            out += fx["claim_discount"] * sum(r["gold"] for r in self.rows.values()) * 0.5 * d
        if fx.get("gold_interest"):
            out += fx["gold_interest"] * 0.6 * state.treasury_limit(e) * d * w["gold"]
        if fx.get("daily_renown"):
            if state.cheap_works(e):
                # The same culture buys more Works, and each keeps paying renown.
                off = fx.get("works_discount", 0.0)
                out += off / (1.0 - off) * 0.4 * self.culture_a_day * d * d / 2.0 * w["renown"]
            else:
                out += (fx["daily_renown"] + 3 * fx.get("streak_renown", 0)) * d * (w["renown"] + 0.5 * w["culture"])
        if fx.get("renown_mult"):
            out += fx["renown_mult"] * self._works_a_day() * d * w["renown"]
        if fx.get("works_slot_bonus"):
            out += self._slots(have.count("archive") + 1, have.count("museum") + have.count("opera_house") + 1, d)
        if fx.get("claim_radius_bonus") and self.strategy == "frontier":
            out += 25 * d
        if self.strategy == "renown":
            # The land beside it pays culture, and renown once Heritage Sites can go there.
            sites = "heritage" in e["techs"]["researched"]
            out += self._ticks() * d * (2.0 if sites else 1.2 * w["culture"]) * 0.8
        return out * self.taste(wid) * self.like("wonder")

    def _works_a_day(self):
        now = state.works_renown_per_tick(self.e) * self._ticks()
        return now + 0.4 * self.culture_a_day * self.days_left() / 2.0

    # -- research --------------------------------------------------------------------
    def _tech_gain(self, tid, d):
        """What finishing this tech brings over d days: its own effect, and the best
        of what it lets us build."""
        e, w = self.e, self.w
        if d <= 0.3:
            return 0.0
        fx = rules.TECHS[tid].get("effect") or {}
        n = len(e["cities"])
        rows = self.rows.values()
        out = 0.0
        if fx.get("food_mult"):
            out += sum(self._food(c, self.rows[c["id"]]["food"] * fx["food_mult"], d) for c in e["cities"])
        if fx.get("river_food"):
            out += sum(self._food(c, self._ticks(), d) for c in e["cities"])
        if fx.get("prod_mult"):
            out += fx["prod_mult"] * sum(r["prod"] for r in rows) * w["prod"] * d
        if fx.get("gold_mult"):
            out += fx["gold_mult"] * sum(r["gold"] for r in rows) * w["gold"] * d
        if fx.get("science_per_mature"):
            out += 0.7 * fx["science_per_mature"] * self.sci_unit * w["sci"] * d
        if fx.get("review_mult"):
            out += fx["review_mult"] * self.science_a_day() * w["sci"] * d
        if fx.get("improvement_bonus"):
            out += len(e.get("improvements") or {}) * self._ticks() * 0.6 * (w["prod"] + w["gold"]) * d
        if fx.get("improvement_upgrades"):
            out += min(3, len(e.get("improvements") or {})) * self._ticks() * (w["prod"] + w["gold"]) * d * 0.6
        if fx.get("renown_mult"):
            out += fx["renown_mult"] * self._works_a_day() * d * w["renown"]
        if fx.get("heritage_sites") and self.strategy == "renown":
            near = sum(1 for t in self._world["tiles"].values()
                       if t.get("owner") == e["uid"] and t.get("near_wonder"))
            out += (2.0 * min(near, 4) + min(2, len(e.get("wonders") or []))) * self._ticks() * d * 0.7
        if fx.get("envoy_renown") and self.strategy == "renown":
            out += self._envoy_max() * (30 + 3 * fx["envoy_renown"])
        if fx.get("builder_charges"):
            out += 25 * w["prod"]
        if fx.get("move_speed") or fx.get("scout_roads"):
            out += 5 * w["prod"] * d
        if tid == "railroads" and state.kits.has(e, "steam_power"):
            steam = state.kits.has(e, "steam_power")
            out += 0.7 * n * min(steam["most"], n - 1) * steam["rail_prod"] * self._ticks() * w["prod"] * max(0.0, d - 0.5)
        if tid == "sailing" and self._on_an_island():
            out += 12 * w["prod"] * d            # rivals, villages and open land are over the water
        if tid == rules.UNITS["warrior"].get("tech") and self.strategy == "renown":
            out += self._envoy_max() * 45
        if tid == rules.UNITS["warrior"].get("tech") and self.strategy == "science" and state.kits.has(e, "royal_scholar"):
            out += 0.7 * n * state.kits.has(e, "royal_scholar")["scholar_science"] * self._ticks() * w["sci"] * max(0.0, d - 1.0)
        if tid == rules.UNITS["warrior"].get("tech") and self.strategy != "renown" and self._films_left(self._world):
            crew = state.special(e, "film_crew")
            out += self._films_left(self._world) * n * self._ticks() * (crew["film_gold"] * w["gold"] + crew["film_culture"] * w["culture"]) * max(0.0, d - 1.5)
        if tid == rules.COUNTER_INTEL_TECH_052 and self.mem.get("rival_spies"):
            out += 70 if self.strategy != "frontier" else 40
        if tid == rules.SPY_TECH and self._view and self._view.spy:
            out += 45 * state.science_unit(e) * w["sci"] + (120 if self.strategy == "renown" else 0)
        if tid == "currency" and state.gold_land(e) and self.strategy != "frontier":
            out += 0.0
        for pid, spec in rules.PROJECTS.items():
            if spec.get("tech") == tid and spec.get("converts"):
                res = {"gold": "gold", "science": "sci", "culture": "culture"}[spec["converts"]]
                out += 0.25 * sum(r["prod"] for r in rows) * state.conversion_rate(e, spec["converts"]) * w[res] * d
        price = self.spot
        for bid, spec in rules.BUILDINGS.items():
            if state.item_tech(e, "building", bid) != tid or bid in PLAN_SKIP_BUILDINGS or not self._exists(bid):
                continue
            cost = state.item_cost(e, "building", bid)
            for c in e["cities"][:1] if spec.get("capital_only") else e["cities"]:
                if bid not in (c.get("buildings") or []) and self._possible(c, bid):
                    out += max(0.0, self.building_gain(c, bid, d - 0.4) - cost * price)
        for wid, spec in rules.WONDERS.items():
            if spec.get("tech") == tid and self._wonder_open(wid):
                cost = state.item_cost(e, "wonder", wid)
                out += 0.6 * max(0.0, self.wonder_gain(wid, d - 1.0) - cost * price)
        return out * self.taste("tech:" + tid) * self.like(tid)

    def _exists(self, bid):
        """In this game's rules at all (the Walls and the Hall of Records aren't)."""
        return not (bid == "walls" and state.pillage_game(self.e)) and state.building_in_game(self.e, bid)

    def _possible(self, c, bid):
        """Whether the land by this city could ever hold it: fresh water is the
        one rule no building or Builder can meet."""
        if (not (rules.BUILDINGS[bid].get("placement") or {}).get("fresh_water")
                or state.special_item(self.e, "building", bid).get("any_land")):
            return True
        for q, r in mapgen.workable_tiles(c["q"], c["r"], 2):
            t = self._world["tiles"].get(mapgen.key(q, r))
            if t and rules.is_land(t["terrain"]) and t.get("river") and t.get("owner") in (None, self.e["uid"]):
                return True
        return False

    def _wonder_open(self, wid):
        e = self.e
        return (state.wonder_in_game(e, wid) and wid not in (e.get("wonders") or [])
                and wid not in (e.get("rival_wonders") or []))

    def research(self):
        e, tech = self.e, self.e["techs"]
        done = tech["researched"]
        if self._world is None:
            return super().research() if not self.mem.get("goal") else None
        final = rules.SCIENCE_FINAL_TECH
        threat = self.mem.get("threat")
        want_spy = bool(threat and threat[0] in ("science", "renown", "frontier") and e.get("espionage")
                        and rules.SPY_TECH not in done)
        goal = self.mem.get("goal")
        if state.trial_unlocks(e):
            if e.get("science_focus") == "trial" and state.trial_entry(e) is not None and not want_spy:
                return
            seen = (state.trial_done(e), state.trial_entry(e) is not None)
            if tuple(self.mem.get("trial_seen") or ()) != seen:
                self.mem["trial_seen"] = list(seen)
                goal = None         # a phase opened or closed: weigh it against the tree
                self.mem["goal"] = None
        if (goal and goal not in done and self.mem.get("known") == len(done) and tech["current"]
                and (not want_spy or goal == rules.SPY_TECH)):
            return
        if self.strategy == "science" and final in done and not state.trial_unlocks(e):
            if e.get("science_focus") != "trial" and state.trial_entry(e) is not None:
                state.set_science_focus(e, True)
            if state.trial_entry(e) is not None:
                return
        self.mem["known"] = len(done)
        goal = rules.SPY_TECH if want_spy else self._best_tech()
        if not goal:
            return
        if goal == "trial":
            state.set_science_focus(e, True)
            return
        if e.get("science_focus") == "trial":
            state.set_science_focus(e, False)
        self.mem["goal"] = goal
        if tech.get("target") != goal and tech["current"] != goal:
            state.research_towards(e, goal)

    def _best_tech(self):
        e, tech = self.e, self.e["techs"]
        self._worth()
        done = set(tech["researched"])
        unit = state.science_unit(e)        # counted in single points, whatever the game pays
        d, pace = self.days_left(), max(5.0, self.science_a_day() / unit)
        dear = state.dear_techs(e)
        core = set(state.tech_path(e, rules.SCIENCE_FINAL_TECH)) if self.strategy == "science" else set()
        banked = dict(tech.get("banked") or {})
        if tech.get("current"):
            banked[tech["current"]] = tech.get("progress", 0.0)

        def cost(t):
            full = rules.tech_base_cost(t, dear, state.tech_step(e)) * state.kits.tech_share(e, t)
            if rules.eureka_id(e, t) in (e.get("eurekas") or []):
                full *= 1.0 - rules.eureka_discount(state.empire_effects(e), dear)
            return max(1.0, full - float(banked.get(t) or 0.0) / unit)
        best = None
        for t in rules.TECHS:
            if t in done or t in PLAN_SKIP_TECHS or (t == "surveying" and not e.get("survey_branch")) or (
                    t in rules.GATED_TECHS and not e.get(rules.GATED_TECHS[t])):
                continue
            path = state.tech_path(e, t)
            if any(p in PLAN_SKIP_TECHS for p in path):
                continue
            spent = gain = 0.0
            for p in path:
                spent += cost(p)
                gain += self._gain_of(p, round(d - spent / pace, 1))
                if p in core:
                    gain += cost(p)          # it had to be paid for anyway
            row = (gain / spent, t)
            if best is None or row > best:
                best = row
        if state.trial_unlocks(e) and state.trial_entry(e) is not None:
            left = max(1.0, state.item_cost(e, "project", rules.SCIENCE_PROJECT)
                       - float(state.trial_entry(e).get("progress") or 0.0)) / unit
            worth = self._trial_gain(round(d - left / pace, 1)) + (left if self.strategy == "science" else 0.0)
            if state.trial_done(e) >= 2:
                worth = 1e9 if self.strategy == "science" else 0.0      # the last phase wins the game
            if worth > 0 and (best is None or (worth / left, "trial") > best):
                best = (worth / left, "trial")
        self._gains = {}
        return best[1] if best else None

    # -- the clinical trial (0.68+ games) ------------------------------------------------
    def _pick_gain(self, pick, d):
        """What Phase I's unlock would bring over d days."""
        e, w = self.e, self.w
        if d <= 0.3:
            return 0.0
        unit, ticks = state.science_unit(e), self._ticks()
        if pick == "science":
            near = self._foxglove_near()
            tile = rules.RESOURCES["foxglove"]["science"] + rules.IMPROVEMENTS["apothecary"]["science"]
            out = min(2, near) * tile * unit * ticks * (d - 0.8) * w["sci"] - 25 * w["prod"]
        elif pick == "renown":
            pop = max([int(c.get("pop", 1)) for c in e["cities"]] or [1])
            mult = 1.0 + state.empire_effects(e).get("renown_mult", 0.0)
            cost = state.item_cost(e, "building", "healing_temple") or 0.0
            pop += min(4.0, 0.7 * d)            # its city goes on growing
            out = pop / float(rules.TEMPLE_PEOPLE) * ticks * mult * max(0.0, d - 0.7) * w["renown"] - 0.4 * cost * self.spot
        else:
            more = max(0, self._settler_target() + 1 - int(self.mem.get("founded") or len(e["cities"]) - 1))
            # Land is what a Frontier player wins by; the others only get its yields.
            mine = self.strategy == "frontier"
            each = state.claim_cost(e) if mine else 0.0
            out = more * (rules.DOCTOR_TILES - 2) * (each + (3.0 if mine else 1.0) * max(0.0, d - 2.0)) * w["gold"]
        return max(0.0, out) * self.taste("pick:" + pick)

    def _foxglove_near(self):
        """Foxglove we own or could reach by buying land."""
        e, world = self.e, self._world
        return sum(1 for k in world.get("foxglove") or ()
                   if world["tiles"][k].get("owner") == e["uid"] or (
                       world["tiles"][k].get("owner") is None and any(
                           mapgen.distance(mapgen.unkey(k), (c["q"], c["r"])) <= 3 for c in e["cities"])))

    def _trial_gain(self, d):
        """What finishing the phase being run brings over d days."""
        e, w, done = self.e, self.w, state.trial_done(self.e)
        if done == 0:
            return max(self._pick_gain(p, d) for p in rules.TRIAL_PICKS) * self._trial_lean()
        if d <= 0.3 or done >= 2:
            return 0.0
        pick, ticks = state.trial_pick(e), self._ticks()
        if pick == "science":
            out = 4 * rules.STATION_SCIENCE * state.science_unit(e) * len(state.apothecaries(e)) * ticks * d * w["sci"]
        elif pick == "renown":
            pops = sorted((int(c.get("pop", 1)) for c in e["cities"]), reverse=True)
            mult = 1.0 + state.empire_effects(e).get("renown_mult", 0.0)
            second = ((pops[1] + 1) / float(rules.TEMPLE_PEOPLE) + rules.TEMPLE_WINGS) * max(0.0, d - 0.8) if len(pops) > 1 else 0.0
            out = (rules.TEMPLE_WINGS * d + second) * ticks * mult * w["renown"]
        else:
            citizen = ticks * (1.6 * w["prod"] + 0.7 * w["gold"])
            more = max(0, self._settler_target() - self.mem["made"]) + sum(u["type"] == "settler" for u in e["units"])
            out = more * (rules.DOCTOR_POP - 1) * citizen * max(0.0, d - 1.0)
        return out * self._trial_lean()

    def _trial_lean(self):
        """How keen this player is on the trial for what it unlocks. Science players
        need it anyway; the rest differ, so some games they leave it alone."""
        if self.strategy == "science":
            return self.taste("trial")
        return math.exp(self._rng("trial").gauss(*TRIAL_LEAN[self.strategy]))

    def _best_pick(self):
        self._worth()
        d = self.days_left()
        if self.strategy == "science" and self._foxglove_near() >= 2:
            return "science"
        if self.strategy == "renown" and self._pick_gain("renown", d) > 0:
            return "renown"
        return max(sorted(rules.TRIAL_PICKS), key=lambda p: self._pick_gain(p, d))

    def _temple_site(self, c):
        """Whether this is the city for the next Healing temple: the biggest without one."""
        e = self.e
        most = 2 if state.trial_done(e) >= 2 else 1
        have = state.temple_cities(e)
        if len(have) >= most or any(q["id"] == "healing_temple" for x in e["cities"] for q in x.get("queue") or []):
            return False
        return c is max((x for x in e["cities"] if x not in have), key=lambda x: int(x.get("pop", 1)), default=None)

    def _gain_of(self, t, d):
        cache = self.__dict__.setdefault("_gains", {})
        if (t, d) not in cache:
            cache[(t, d)] = self._tech_gain(t, d)
        return cache[(t, d)]

    # -- what cities build -------------------------------------------------------------
    def _settler_target(self):
        few = 1 if self._days() <= 7 and self.style["cities"] > 5 else 0
        want = self.style["cities"] - 1 - few
        if self.strategy == "frontier" and self._world and self._view and want <= self.mem["made"] < 9:
            # Cities only reach so far: settle again when the target is out of reach.
            e, day = self.e, int(self.e.get("day") or 1)
            if self.mem.get("room_day") != day:
                self.mem["room_day"] = day
                free = sum(1 for k, v in state.claimable_tiles(e, self._world, self._view.others, ()).items()
                           if not v["take"] and rules.is_land(self._world["tiles"][k]["terrain"]))
                self.mem["room"] = free + state.land_count(e["uid"], self._world)
            if self.mem["room"] < 1.15 * float(self._view.targets.get("frontier") or 0):
                want = self.mem["made"] + 1
        return want

    def _envoy_max(self):
        return int(self.style.get("envoys", ENVOYS)) + any(
            state.special(self.e, x) for x in ("haiku_poet", "film_crew", "karagoz_player"))

    def _needs(self, c, bid):
        """Buildings that must stand first, for one that isn't there yet."""
        if state.special_item(self.e, "building", bid).get("any_land"):
            return []
        place = rules.BUILDINGS[bid].get("placement") or {}
        need = [tuple(place.get("adjacent_building") or ()), tuple(place.get("on_building") or ())]
        need += [tuple(cl.get("building") or ()) for cl in place.get("adjacent_all") or ()]
        either = place.get("adjacent_any") or ()
        if either:
            # "Beside a Market or a Mine": the Mine will do if this city has one.
            land = {i for cl in either for i in cl.get("improvement") or ()}
            made = {(self._world["tiles"].get(mapgen.key(q, r)) or {}).get("improvement")
                    for q, r in mapgen.workable_tiles(c["q"], c["r"], 2)} if land else set()
            if not (land & made):
                need.append(tuple(b for cl in either for b in cl.get("building") or ()))
        return [n for n in need if n]

    def _candidates(self, c):
        """(worth for its cost, kind, id, site) of everything this city could start, best first."""
        e, world = self.e, self._world
        d = self.days_left()
        prod = max(4.0, self.rows[c["id"]]["prod"])
        researched = set(e["techs"]["researched"])
        have = c.get("buildings") or []
        out, blocked = [], []
        for bid, spec in rules.BUILDINGS.items():
            if bid in PLAN_SKIP_BUILDINGS or not self._exists(bid):
                continue
            tech = state.item_tech(e, "building", bid)
            if (tech and tech not in researched) or (bid in have and not state.repeatable(bid)) or (
                    spec.get("capital_only") and not state.is_capital(e, c)):
                continue
            if have.count(bid) >= WORK_BUILDINGS_MAX.get(bid, 1):
                continue
            cost = max(1.0, state.item_cost(e, "building", bid) - state.shelved_progress(c, "building", bid))
            left = d - cost / prod
            if left <= 0:
                continue
            gain = self.building_gain(c, bid, left)
            if gain <= 0 and bid != "aqueduct":
                continue
            missing = next((n for n in self._needs(c, bid) if not any(b in have for b in n)), None)
            if missing and not state.wonder_sites(e, world, c, bid):
                blocked.append((gain, cost, missing))
                continue
            out.append([gain, cost, "building", bid, None])
        # A building that only opens the way to another carries that one's worth too.
        for gain, cost, missing in blocked:
            for row in out:
                if row[3] in missing:
                    row[0] += max(0.0, gain * max(0.0, 1 - row[1] / prod / d) - cost * self.spot * 0.5)
        if not any(q["kind"] == "wonder" for x in e["cities"] for q in x.get("queue") or []):
            owned = set(state.all_buildings(e))
            for wid, spec in rules.WONDERS.items():
                if not self._wonder_open(wid) or (spec.get("tech") and spec["tech"] not in researched):
                    continue
                need = (spec.get("placement") or {}).get("adjacent_building") or ()
                cost = max(1.0, state.item_cost(e, "wonder", wid) - state.shelved_progress(c, "wonder", wid))
                left = d - cost / prod
                if left <= 0:
                    continue
                gain = self.wonder_gain(wid, left)
                if need and not any(b in owned for b in need):
                    for row in out:
                        if row[3] in need:
                            row[0] += 0.4 * max(0.0, gain - cost * self.spot)
                    continue
                out.append([gain, cost, "wonder", wid, None])
        return sorted(([g / k, kind, iid, site] for g, k, kind, iid, site in out if g > 0),
                      key=lambda r: (-r[0], r[2]))

    def _conversion_worth(self):
        """The best spare production can do instead: the bar anything built must clear."""
        done = self.e["techs"]["researched"]
        best = 0.0
        for pid in self.CONVERSIONS[self.strategy]:
            spec = rules.PROJECTS[pid]
            if not spec.get("tech") or spec["tech"] in done:
                res = {"gold": "gold", "science": "sci", "culture": "culture"}[spec["converts"]]
                best = max(best, state.conversion_rate(self.e, spec["converts"]) * self.w[res])
        return best

    def _queue_best(self, c, rows):
        """Start the best thing that has somewhere to stand. Buys the land for one
        that is only short of a site."""
        e, world = self.e, self._world
        for n, (_score, kind, iid, _site) in enumerate(rows):
            site = self._wonder_site(c, iid, world) if kind == "wonder" else None
            if (kind == "building" and state.wonder_near(world, c, iid, 3) and not state.wonder_sites(e, world, c, iid)):
                self._buy_site(c, kind, iid, beside=True)      # it makes more beside that natural wonder
            if not self._covers(c, kind, iid, site) and state.queue_item(e, c, kind, iid, world, site)[0]:
                return True
            if n < 3 and self._buy_site(c, kind, iid):
                site = self._wonder_site(c, iid, world) if kind == "wonder" else None
                if not self._covers(c, kind, iid, site) and state.queue_item(e, c, kind, iid, world, site)[0]:
                    return True
        return False

    def _covers(self, c, kind, iid, site):
        """Whether the only spot left for this is Foxglove being saved."""
        if self.strategy != "science" or not state.trial_unlocks(self.e) or kind not in ("building", "wonder"):
            return False
        site = site or (state.building_site_options(self.e, self._world, c, iid) or [None])[0]
        return bool(site) and self._keeps(site)

    def _buy_site(self, c, kind, iid, beside=False):
        """beside: only land by a natural wonder that makes this building better."""
        e, world, view = self.e, self._world, self._view
        if view is None or state.land_budget(e) < state.claim_cost(e) * (2 if beside else 1):
            return False
        lo, hi = state.wonder_site_range(e) if kind == "wonder" else (1, 3)
        matches = state.wonder_placement_matches if kind == "wonder" else state.building_placement_matches
        best = None
        for k, info in state.claimable_tiles(e, world, view.others, view.fresh).items():
            t = world["tiles"][k]
            if (info["take"] or k in view.refused or info["cost"] > state.land_budget(e)
                    or t.get("natural_wonder") or t.get("improvement")
                    or not lo <= mapgen.distance(mapgen.unkey(k), (c["q"], c["r"])) <= hi
                    or self._keeps(k)
                    or state.nearest_own_city(e, k) is not c or not matches(iid, t, world, e)):
                continue
            better = kind == "building" and bool(state.beside_wonder(t, iid))
            if beside and not better:
                continue
            row = (not better, info["cost"], mapgen.distance(mapgen.unkey(k), (c["q"], c["r"])), k)
            if best is None or row < best:
                best = row
        return bool(best) and self._claim(view, best[3], why="site")

    def refill(self, view):
        self._world, self._view = view.world, view
        e, world = self.e, view.world
        for u in [u for u in e["units"] if u["type"] == "settler"]:
            if view.walk:
                self._walk_settler(view, u)
            elif (spot := city_spot(e, world, (u["q"], u["r"]))) and state.found_city(e, world, *spot)[0]:
                e["units"].remove(u)
        self._worth()
        if (self.strategy == "science" and e.get("science_focus") != "trial" and not state.trial_unlocks(e)
                and state.trial_entry(e) is not None):
            state.set_science_focus(e, True)
        best_seen = []
        for idx, c in enumerate(e["cities"]):
            if c["id"] not in self.rows:
                continue
            idle = bool(c["queue"]) and state.is_conversion(c["queue"][0]["kind"], c["queue"][0]["id"])
            if idx == 0 and self._wants_scout(view):
                if state.queue_item(e, c, "unit", "scout", world)[0]:
                    to_front(c, "unit", "scout")
                    self.mem["scouts"] = self.mem.get("scouts", 0) + 1
            if c["queue"] and not idle:
                continue
            if self._queue_unit(view, idx, c):
                if idle:
                    self._drop_conversion(c)
                continue
            rows = self._candidates(c)
            if rows:
                best_seen.append(rows[0][0])
            bar = self._conversion_worth()
            rows = [r for r in rows if r[0] > bar]
            if rows and self._queue_best(c, rows):
                if idle:
                    self._drop_conversion(c)
                continue
            self._queue_conversion(c)
        if best_seen:
            # What production is worth here: half of what the best use of it pays.
            now = max(self._conversion_worth(), 0.5 * sum(best_seen) / len(best_seen))
            old = self.mem.get("price")
            self.mem["price"] = round(min(6.0, now if old is None else 0.7 * old + 0.3 * now), 4)
        self._choose_production_focus()

    def _drop_conversion(self, c):
        for i, q in enumerate(c["queue"]):
            if state.is_conversion(q["kind"], q["id"]):
                state.unqueue_item(self.e, c, i)
                return

    def _queue_unit(self, view, idx, c):
        """Settlers, Builders and Warriors: when a city should make one of those instead."""
        e, world, mem = self.e, view.world, self.mem
        d = self.days_left()
        start = {"renown": "monument"}.get(self.strategy)
        if (mem["made"] < self._settler_target() and c["pop"] >= 2 and d > 2.0
                and (idx == 0 or self.style["cities"] >= 5)
                and not self._queued("settler") and not any(u["type"] == "settler" for u in e["units"])
                and (not start or start in (e["cities"][0].get("buildings") or []))
                and state.item_cost(e, "unit", "settler") < 0.9 * max(4.0, self.rows[c["id"]]["prod"]) * max(1.0, d - 2.0)):
            if state.queue_item(e, c, "unit", "settler")[0]:
                mem["made"] += 1
                return True
        if idx:
            return self._land_builder(c, d)
        want = max(BUILDERS[self.strategy] + (1 if len(e["cities"]) >= 4 else 0)
                   + (1 if any(x["kind"] == "improvement" or x["id"] in ("wilderness", "elephant_team", "siberia", "great_wall") for x in state.specials(e)) else 0)
                   + (len(self._tomb_spots(world)) if self.strategy == "renown" else 0), self._heritage_builders(world),
                   self._repair_builders(world), self._apothecary_builders(world)) + self._upgrade_builders()
        if USE_BUILDERS and c["pop"] >= 2 and mem["made"] >= 1 and mem.get("builders", 0) < want and d > 1.0:
            if state.queue_item(e, c, "unit", "builder")[0]:
                mem["builders"] = mem.get("builders", 0) + 1
                return True
        if self._wants_warrior(view):
            if state.queue_item(e, c, "unit", rules.CAPTURE_UNIT, world)[0]:
                mem["warriors"] = mem.get("warriors", 0) + 1
                return True
        return self._land_builder(c, d)

    def _land_builder(self, c, d):
        """0.71+ games: another Builder while this city has land it could improve
        and nobody on the way has the charges for it."""
        e, world = self.e, self._world
        if (not USE_BUILDERS or not e.get("long_pace") or c["pop"] < 2 or d <= LAND_BUILDER_DAYS
                or self.mem["made"] < 1):
            return False
        charges = (sum(u.get("charges", 0) for u in e["units"] if u["type"] == "builder")
                   + 2 * sum(q["kind"] == "unit" and q["id"] == "builder" for x in e["cities"] for q in x.get("queue") or []))
        if sum(self._unimproved(x) for x in e["cities"]) - charges < 2 or self._unimproved(c) < 1:
            return False
        if not state.queue_item(e, c, "unit", "builder")[0]:
            return False
        self.mem["builders"] = self.mem.get("builders", 0) + 1
        return True

    def _unimproved(self, c):
        """Tiles this city works that a Builder could improve."""
        e, world, n = self.e, self._world, 0
        for k in c.get("worked") or []:
            t = world["tiles"].get(k)
            if not t or t.get("owner") != e["uid"] or t.get("improvement") or t["terrain"] == "coast":
                continue
            n += any(t["terrain"] in spec["terrain"] and state.check_improve(e, world, _at(k, {"q": 0, "r": 0}), imp)[0]
                     for imp, spec in rules.IMPROVEMENTS.items() if not spec.get("renown") and not spec.get("resource"))
        return n

    def _apothecary_builders(self, world):
        """One more Builder when Foxglove of ours waits and nobody has the charges for it."""
        spots = len(self._apothecary_spots(world))
        charges = sum(u.get("charges", 0) for u in self.e["units"] if u["type"] == "builder")
        return self.mem.get("builders", 0) + (1 if spots > charges else 0) if spots else 0

    def _warrior_max(self):
        most = self.style.get("warriors", WARRIORS.get(self.strategy, 0))
        return most + 2 if state.special(self.e, "raider") else most

    def _wants_envoy(self, view):
        made = self.mem.get("envoys", 0)
        if made >= self._envoy_max() or any(u["type"] == "warrior" for u in self.e.get("units") or []):
            return False
        return len(self._envoy_targets(view)) >= 2

    def _wanted(self):
        """Buildings worth a Builder's trip or gold (Brain's helpers ask)."""
        e = self.e
        out = [("building", b) for b in rules.BUILDINGS if b not in PLAN_SKIP_BUILDINGS and self._exists(b)
               and state.item_tech(e, "building", b) in e["techs"]["researched"] + [None]]
        return out + self._wonders()

    def wonder_plan(self):
        if self._world is None or not hasattr(self, "w"):
            return []
        d = self.days_left()
        out = []
        for wid, spec in rules.WONDERS.items():
            if self._wonder_open(wid) and spec.get("tech") in self.e["techs"]["researched"]:
                cost = state.item_cost(self.e, "wonder", wid)
                worth = self.wonder_gain(wid, max(0.1, d - 1.0)) / cost
                if worth > max(self._conversion_worth(), self.spot * 0.6):
                    out.append((-worth, wid))
        return [w for _s, w in sorted(out)]

    def _wonders(self):
        return [("wonder", w) for w in self.wonder_plan()]

    # -- spending ------------------------------------------------------------------------
    def spend(self, view):
        self._world, self._view = view.world, view
        self._worth()
        self._use_free_claims(view)
        if self.strategy != "frontier":
            super().spend(view)
            return
        self._land_for_citizens(view)
        self._rush_buy(view)
        self._push_frontier(view)
        self._get_sites(view)

    def _gold_to_come(self):
        """Gold the rest of today's reviews should bring."""
        e = self.e
        left = max(0.0, level_share(self.mem.get("level"), e) - e.get("reviews_today", 0) / float(max(1, e["baseline"])))
        return left * sum(r["gold"] for r in self.rows.values()) / max(0.1, level_share(self.mem.get("level"), e))

    def _push_frontier(self, view):
        """Buy land while a day's gold still covers its upkeep with some over; go
        for the target in one push once the gold for all of it is in sight."""
        e, world = self.e, view.world
        target = view.targets.get("frontier") or float("inf")
        income = sum(r["gold"] for r in self.rows.values()) + rules.MINT_CULTURE_PER_DAY * 3 * 0.8 * sum(
            "mint" in (c.get("buildings") or []) for c in e["cities"])
        for _ in range(MAX_BUYS_PER_TURN):
            land = state.land_count(e["uid"], world)
            if land >= target:
                return
            gold, price = e["resources"].get("gold", 0.0), state.claim_cost(e)
            off = state.structure_upkeep_discount(e, world)
            fee = state.upkeep_fee(land + 1 - off, e.get("frontier_target"), e)
            short = target - land
            whole = short * (price + 0.075 * short) + state.upkeep_fee(target - off, e.get("frontier_target"), e)
            push = gold + self._gold_to_come() >= whole
            nearly_full = gold > 0.85 * state.treasury_limit(e)
            if not push and not nearly_full and (fee > FEE_SHARE * income or gold - price < fee - self._gold_to_come()):
                return
            if gold < price or not self._buy_tile(view):
                return

    def _run_experiments(self, view):
        """Later: spend() weighs a building against the Labs first."""

    def _rush_buy(self, view):
        """Gold finishes what pays best for it. Science sends the rest to its Labs."""
        e, world = self.e, view.world
        keep = 0 if self._endgame() else RUSH_CUSHION
        lab = self.w["sci"] * state.science_unit(e) / rules.LAB_GOLD_PER_SCIENCE if self.strategy == "science" and state.lab_status(e) else 0.0
        for _ in range(RUSH_BUYS_PER_TURN):
            land = state.land_count(e["uid"], world) - state.structure_upkeep_discount(e, world)
            spare = e["resources"].get("gold", 0.0) - keep - state.upkeep_fee(land + 1, e.get("frontier_target"), e)
            best = None
            for c in e["cities"]:
                q = next(iter(c.get("queue") or []), None)
                if not q or q["kind"] not in ("building", "wonder") or c["id"] not in self.rows:
                    continue
                cost = state.purchase_cost(e, c, q["kind"], q["id"])
                if not cost or cost > spare:
                    continue
                if q["kind"] == "wonder" and state.item_progress(c, "wonder", q["id"]) < (
                        rules.WONDER_GOLD_MIN_PROGRESS * state.item_cost(e, "wonder", q["id"])):
                    continue
                # Bought now, it works for the days it would have taken to build, too.
                d = self.days_left()
                gain = (self.wonder_gain(q["id"], d) if q["kind"] == "wonder" else self.building_gain(c, q["id"], d))
                worth = gain / cost
                if worth > lab and (best is None or worth > best[0]):
                    best = (worth, c, q)
            if best is None or not state.purchase(e, world, best[1], best[2]["kind"], best[2]["id"])[0]:
                break
            self.refill(view)
        if self.strategy == "science":
            super()._run_experiments(view)
