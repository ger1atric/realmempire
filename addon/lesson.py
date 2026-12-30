"""The two lessons, played in a practice game.

A practice game is a small game of its own against one Easy computer player. It
runs on pretend cards, so nothing in it touches your real reviews or your real
game. Lesson 1 walks through a first day; lesson 2 shows the three ways to win.

This file only knows which step you're on and when it's done. The page
(web/app.js, "lessons") points at things, and text.md holds the words.
"""
import copy

from . import ai, mapgen, rules, state

FIRST = ("city", "scout", "cards1", "earned", "tiles", "research", "land", "upkeep", "settler", "cards2", "found", "win")
# Lesson 1 up to 0.70.0, before the stop on worked tiles.
FIRST_070 = tuple(s for s in FIRST if s != "tiles")
# Lesson 1 up to 0.60.1, for one left half done.
FIRST_060 = ("city", "scout", "cards1", "research", "land", "settler", "cards2", "found", "win")
PLAN = ("grow", "steady", "choose", "plan", "where1", "where2", "where3", "watch")
LESSONS = {1: FIRST, 2: PLAN}
# Steps you finish by reading: the page sends "next". The rest tick themselves off.
READ = {"city", "earned", "tiles", "upkeep", "win"} | set(PLAN)
AIMS = ("science", "renown", "frontier")
CARDS = 25              # what one press of "Answer 25 cards" does
SETTLER_CARDS = 40      # and in the step that waits for a Settler
BASELINE = 100          # a round, ordinary day for the pretend cards


def start(data, n):
    data["lesson"] = {"n": n, "at": 0, "v": 3}


def current(data):
    """The lesson's step, "done" on its closing card, or None outside a lesson."""
    row = data.get("lesson")
    if not row or not data.get("practice"):
        return None
    steps = LESSONS.get(row.get("n")) or ()
    at = int(row.get("at") or 0)
    if row.get("v") != 3:                     # started when the lesson had fewer steps
        old = FIRST_070 if row.get("v") == 2 else FIRST_060
        if row.get("n") == 1:
            at = steps.index(old[at]) if at < len(old) else len(steps)
        row["at"], row["v"] = at, 3
    return steps[at] if at < len(steps) else "done"


def _units(empire, kind):
    return [u for u in empire.get("units") or [] if u.get("type") == kind]


def _queued(empire, kind):
    return any(q.get("kind") == "unit" and q.get("id") == kind
               for c in empire.get("cities") or [] for q in c.get("queue") or [])


def _done(step, empire):
    """Whether the game shows this step has been done."""
    techs = empire.get("techs") or {}
    more_cities = len(empire.get("cities") or []) >= 2
    if step in ("city", "scout"):
        return _queued(empire, "scout") or bool(_units(empire, "scout"))
    if step == "cards1":
        return bool(_units(empire, "scout"))
    if step == "research":
        return bool(techs.get("current") or techs.get("researched"))
    if step == "land":
        return empire.get("tiles_bought", 0) >= 1
    if step == "settler":
        return more_cities or _queued(empire, "settler") or bool(_units(empire, "settler"))
    if step == "cards2":
        return more_cities or bool(_units(empire, "settler"))
    if step == "found":
        return more_cities
    return False


def follow(data):
    """Move past every step that's been done."""
    empire = data.get("empire")
    while empire and current(data) not in (None, "done") and _done(current(data), empire):
        data["lesson"]["at"] += 1
    if empire and current(data) == "land":
        # Never stuck a coin short of the first tile.
        gold = empire["resources"]
        gold["gold"] = max(gold.get("gold", 0.0), float(state.claim_cost(empire)))


def land_tile(empire, world, others):
    """A good first tile to buy: the most food and production, close to the city."""
    city = empire["cities"][0]
    best = None
    for k, info in sorted(state.claimable_tiles(empire, world, others).items()):
        t = world["tiles"][k]
        if info.get("take") or not rules.is_land(t["terrain"]):
            continue
        spec = rules.TERRAIN[t["terrain"]]
        worth = spec.get("food", 0) + spec.get("prod", 0) + (1 if t.get("resource") else 0)
        away = mapgen.distance(mapgen.unkey(k), (city["q"], city["r"]))
        if best is None or (worth, -away) > best[0]:
            best = ((worth, -away), k)
    return best and best[1]


def settle_site(empire, world):
    """Where to send the first Settler: open land it can walk to, already explored."""
    units = _units(empire, "settler")
    if not units:
        return None
    u, city = units[0], empire["cities"][0]
    here = (u["q"], u["r"])
    if mapgen.distance(here, (city["q"], city["r"])) >= rules.CITY_MIN_DISTANCE and can_found(empire, world, here):
        return mapgen.key(*here)
    seen = set(empire.get("explored") or [])
    tiles = {k: t for k, t in world["tiles"].items() if k in seen}
    for _ in range(12):
        spot = ai.city_spot(empire, dict(world, tiles=tiles), (city["q"], city["r"]), lo=3, hi=4)
        if not spot:
            return None
        trial = copy.deepcopy(empire)
        trial_unit = state.find_unit(trial, u["id"])
        trial_unit["moves_left"] = 999
        state.send_unit(trial, world, u["id"], *spot)
        if (trial_unit["q"], trial_unit["r"]) == spot and can_found(trial, world, spot):
            return mapgen.key(*spot)
        tiles.pop(mapgen.key(*spot), None)
    return None


def can_found(empire, world, spot):
    """Whether a city can be founded here, tried on copies so nothing changes."""
    trial_world = dict(world, tiles={k: dict(t) for k, t in world["tiles"].items()})
    try:
        return bool(state.found_city(copy.deepcopy(empire), trial_world, *spot)[0])
    except Exception:
        return False


def _held(empire):
    """What the first city has put in and saved, and what the empire has. Two of
    these, before and after some cards, give what the cards earned."""
    city = empire["cities"][0]
    return {"prod": city.get("prod_stored", 0.0) + sum(q.get("progress", 0.0) for q in city.get("queue") or []),
            "food": city.get("food_stored", 0.0),
            "science": (empire.get("today") or {}).get("science", 0.0),
            "gold": empire["resources"].get("gold", 0.0),
            "pop": city["pop"], "queue": [state.queued_item_cost(empire, q) or 0 for q in city.get("queue") or []]}


def _earned(empire, before):
    after = _held(empire)
    got = {k: after[k] - before[k] for k in ("prod", "food", "science", "gold")}
    got["prod"] += sum(before["queue"][:len(before["queue"]) - len(after["queue"])])      # what got finished
    got["food"] += sum(state.food_to_grow(p, empire) for p in range(before["pop"], after["pop"]))
    return {k: max(0, int(round(v))) for k, v in got.items()}


def cards(data):
    return SETTLER_CARDS if current(data) == "cards2" else CARDS


def view(data, empire, world, others):
    """What the page needs to show the step, or None outside a lesson."""
    follow(data)
    step = current(data)
    if not step:
        return None
    row = data["lesson"]
    out = {"n": row["n"], "step": step, "at": row.get("at", 0), "total": len(LESSONS[row["n"]]),
           "aim": row.get("aim"), "capital": empire["cities"][0]["id"] if empire.get("cities") else None,
           "cards": cards(data)}
    if step == "earned":
        out["earned"] = dict(row.get("earned") or {}, need=state.food_to_grow(empire["cities"][0]["pop"], empire))
    if world and step == "land":
        out["tile"] = land_tile(empire, world, others)
    if world and step == "found":
        out["tile"] = settle_site(empire, world)
        out["unit"] = next((u["id"] for u in _units(empire, "settler")), None)
    return out


def day_view(data):
    """How far into today a practice game is: the cards so far, a usual day, and
    what a card pays now. "tell" is there until the player has been told it dropped."""
    empire = data["empire"]
    done, usual = empire.get("reviews_today", 0), max(1, int(empire["baseline"]))
    level = 2 if done >= usual * rules.QUARTER_PACE else 1 if done >= usual else 0
    told = data.get("practice_told") or [0, 0]
    out = {"done": done, "usual": usual, "day": empire.get("day") or 1, "level": level}
    if level > (told[1] if told[0] == out["day"] else 0):
        out["tell"] = level
    return out


def command(data, cmd, env):
    """One press inside a practice game. Returns a message for the log, or None.
    env: reviews(n) and next_day(), which play pretend cards and end the day."""
    what, row, empire = cmd.get("what"), data.get("lesson"), data.get("empire")
    if what == "cards":
        count, before = cards(data), _held(empire)
        env["reviews"](count)
        if row and current(data) == "cards1":
            row["earned"] = dict(_earned(empire, before), count=count)
        for u in _units(empire, "scout"):
            if row and row.get("n") == 1 and not u.get("goal"):
                env["explore"](u["id"])           # the first Scout sets off by itself
    elif what == "day" and not (row and row.get("n") == 1):
        env["next_day"]()
    elif what == "start" and cmd.get("n") in LESSONS:
        start(data, cmd["n"])
    elif what == "told":
        now = day_view(data)
        data["practice_told"] = [now["day"], now["level"]]
    elif what == "stop":
        data["lesson"] = None
    elif row and what == "next" and (current(data) in READ) and cmd.get("step") in (None, current(data)):
        row["at"] = int(row.get("at") or 0) + 1
    elif row and what == "back" and row.get("n") == 2:
        row["at"] = max(0, int(row.get("at") or 0) - 1)
    elif row and what == "aim" and cmd.get("aim") in AIMS:
        row["aim"] = cmd["aim"]
        data["advisor_aim"] = cmd["aim"]          # the Advisor carries on with the plan you picked
        row["at"] = PLAN.index("plan")
    follow(data)
