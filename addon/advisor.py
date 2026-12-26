"""The Advisor: one next move for your own empire, and why.

It asks the computer players' planner (ai.Brain) what it would do in your seat,
on a copy of your empire that knows only what you have seen, and says so in
plain words. It never changes your game: "Do it" sends the same command your
own click would.

Three modes, kept with the save as data["advisor_mode"]:
  "full"  a next move, and warnings
  "warn"  only warnings
  "off"   nothing
No mode yet means the player hasn't been asked.
"""
import copy
import random

from . import ai, mapgen, rules, state, texts

MODES = ("full", "warn", "off")
AIMS = ("science", "renown", "frontier")
RIVAL_NEAR = 60         # percent of a victory at which a rival is worth a warning
RIVAL_CLOSE = 80        # an ignored warning comes back here
PER_DAY = 3             # suggestions in one game day, then it leaves you to it
# How many game days each kind of advice comes up on. After that you know it.
DAYS = {"build": 4, "research": 4, "goal": 3, "land": 2, "explore": 2, "builder": 2,
        "work": 3, "buy_envoy": 2, "envoy": 2, "aim": 2}
AIM_DAY = 3             # when it first asks which win you're after
TILES = 5               # land pointed out at a time
CITIES_FIRST = 4        # settling is the advice until about this many cities
_cache = {}


def _the(name):
    """"a Library", "an Archive"."""
    return ("an " if name[:1].upper() in "AEIOU" else "a ") + name


def _spec(kind, iid):
    return {"unit": rules.UNITS, "building": rules.BUILDINGS, "wonder": rules.WONDERS,
            "project": rules.PROJECTS}.get(kind, {}).get(iid) or {}


def _why(key, short=""):
    """advice.why.<key> from text.md, else the thing's own short line."""
    if texts.data().get("advice.why." + key):
        return texts.t("advice.why." + key)
    return (short.rstrip(".") + ".") if short else ""


def _the_wonder(name):
    """"the Colosseum", but "Big Ben" and "The Pentagon"."""
    bare = name.startswith("The ") or name in ("Angkor Wat", "Big Ben", "Stanford University", "Kennedy Space Center")
    return name if bare else "the " + name


def _tech_why(tid, empire):
    told = _why("tech." + tid, (rules.TECHS.get(tid) or {}).get("short") or "")
    if told:
        return told
    opens = ([_the(s["name"]) for i, s in rules.BUILDINGS.items()
              if s.get("tech") == tid and state.building_in_game(empire, i)]
             + [_the(s["name"]) for s in rules.UNITS.values() if s.get("tech") == tid]
             + [_the_wonder(s["name"]) for i, s in rules.WONDERS.items()
                if s.get("tech") == tid and state.wonder_in_game(empire, i)])
    return texts.t("advice.unlocks", item=opens[0]) if opens else ""


def _known(empire, world, rivals):
    """A copy of the world and the rivals with only what this player has seen."""
    seen = set(empire.get("explored") or [])
    tiles = {k: dict(t) for k, t in world["tiles"].items() if k in seen}
    others = []
    for r in rivals:
        r = dict(r)
        r["cities"] = [c for c in r.get("cities") or [] if mapgen.key(c["q"], c["r"]) in seen]
        r["units"] = []
        others.append(r)
    return dict(world, tiles=tiles), others


class _Plan:
    """What the planner would do next, read off a copy."""

    def __init__(self, empire, world, rivals, fresh, targets, aim):
        self.real = empire
        self.world, self.others = _known(empire, world, rivals)
        self.e = copy.deepcopy(empire)
        self.e["popups"] = []
        self.e.pop("ai", None)
        self.bought = []
        self.view = ai.View(self.world, self.others, targets, fresh=fresh,
                            confirm=lambda k, info: self.bought.append((k, info["cost"])) or True)
        self.brain = ai.Brain(self.e, aim, block=False, level="easy")
        units = [u.get("type") for u in empire.get("units") or []] + [
            q["id"] for c in empire["cities"] for q in c.get("queue") or [] if q["kind"] == "unit"]
        improved = len(empire.get("improvements") or {}) + len(empire.get("chopped") or [])
        self.brain.mem.update(
            made=len(empire["cities"]) - 1 + units.count("settler"),
            # One Scout, early on; and never a Warrior, which is a plan of its own.
            scouts=0 if empire.get("day", 1) <= 2 and len(empire.get("explored") or []) < 90
            and "scout" not in units else 99,
            warriors=99, road_scouts=99,
            builders=units.count("builder") + (improved + 1) // 2,
            envoys=units.count("warrior") + (len(empire.get("cultural_missions") or []) + 2) // 3)


def _move(kind, icon, title, why, do=(), **show):
    return {"kind": kind, "icon": icon, "title": title, "why": why, "do": list(do), "show": show}


def _unit_moves(plan, empire):
    """Units standing about with nothing to do."""
    out, tiles = [], plan.world["tiles"]
    for u in empire.get("units") or []:
        if u.get("goal") or u.get("auto"):
            continue
        here = mapgen.key(u["q"], u["r"])
        if u["type"] == "settler":
            near = min(mapgen.distance((u["q"], u["r"]), (c["q"], c["r"])) for c in empire["cities"])
            if near >= rules.CITY_MIN_DISTANCE and _can_found(plan, u):
                out.append(_move("found", "land", texts.t("advice.found"), texts.t("advice.found_why"),
                                 [{"action": "found_city", "q": u["q"], "r": u["r"]}],
                                 tiles=[here], label=texts.t("advice.found_label"), unit=u["id"]))
                continue
            spot = _settle_spot(plan, u)
            if spot:
                out.append(_move("settle", "land", texts.t("advice.settle"), texts.t("advice.settle_why"),
                                 [{"action": "move_unit", "unitId": u["id"], "q": spot[0], "r": spot[1]}],
                                 tiles=[mapgen.key(*spot)], label=texts.t("advice.settle_label"), unit=u["id"]))
        elif u["type"] == "scout":
            out.append(_move("explore", "land", texts.t("advice.explore"), texts.t("advice.explore_why"),
                             [{"action": "auto_explore", "unitId": u["id"], "on": True}],
                             tiles=[here], label=texts.t("advice.scout_label"), unit=u["id"]))
        elif u["type"] == "builder" and u.get("charges", 1) > 0:
            job = plan.brain._builder_job(plan.view, state.find_unit(plan.e, u["id"]))
            if not job:
                continue
            k, do = job
            name = (rules.IMPROVEMENTS.get(do) or {}).get("name")
            if name:
                title = texts.t("advice.improve_here" if k == here else "advice.improve", item=_the(name))
                why = texts.t("advice.improve_why")
            else:
                title = texts.t("advice.builder_here" if k == here else "advice.builder_go")
                why = _why("builder." + do) or texts.t("advice.improve_why")
            q, r = mapgen.unkey(k)
            out.append(_move("builder", "prod", title, why,
                             [{"action": "use_builder", "unitId": u["id"], "do": do} if k == here else
                              {"action": "move_unit", "unitId": u["id"], "q": q, "r": r}],
                             tiles=[k], label=name or "", unit=u["id"]))
        elif u["type"] == "warrior" and u.get("charges", 1) > 0:
            targets = plan.brain._envoy_targets(plan.view)
            if not targets:
                continue
            t = min(targets, key=lambda c: mapgen.distance((u["q"], u["r"]), (c["q"], c["r"]))
                    - (4 if c["foreign"] else 0))
            k = mapgen.key(t["q"], t["r"])
            out.append(_move("envoy", "renown", texts.t("advice.envoy_here" if k == here else "advice.envoy",
                                                        city=t["name"] or ""), texts.t("advice.envoy_why"),
                             [{"action": "cultural_mission", "unitId": u["id"]} if k == here else
                              {"action": "move_unit", "unitId": u["id"], "q": t["q"], "r": t["r"]}],
                             tiles=[k], label=t["name"] or "", unit=u["id"]))
    return [m for m in out if all(k in tiles for k in m["show"]["tiles"])]


def _can_found(plan, u):
    world = dict(plan.world, tiles={k: dict(t) for k, t in plan.world["tiles"].items()})
    try:
        return bool(state.found_city(copy.deepcopy(plan.real), world, u["q"], u["r"])[0])
    except Exception:
        return False


def _settle_spot(plan, u):
    tiles = dict(plan.world["tiles"])
    for _ in range(6):
        spot = ai.city_spot(plan.real, dict(plan.world, tiles=tiles), (u["q"], u["r"]), lo=3, hi=6)
        if not spot:
            return None
        trial = copy.deepcopy(plan.real)
        if state.send_unit(trial, plan.world, u["id"], *spot)[0]:
            return spot
        tiles.pop(mapgen.key(*spot), None)
    return None


def _build_moves(plan, empire, idle):
    out = []
    # The planner fills one city at a time, so a city with work keeps it.
    for city in empire["cities"]:
        if city["id"] not in idle:
            continue
        mine = next((c for c in plan.e["cities"] if c["id"] == city["id"]), None)
        item = next(iter((mine or {}).get("queue") or []), None)
        if not item:
            continue
        kind, iid, site = item["kind"], item["id"], item.get("site") or item.get("tile")
        spec = _spec(kind, iid)
        name = spec.get("name") or iid
        cmd = {"action": "queue", "cityId": city["id"], "kind": kind, "id": iid}
        if site:
            cmd["site"] = site
        icon = {"settler": "land", "scout": "land"}.get(iid) or {"wonder": "renown"}.get(kind) or "prod"
        title = texts.t("advice.make" if kind == "project" else "advice.build",
                        item=name if kind == "project" else _the_wonder(name) if kind == "wonder" else _the(name), city=city["name"])
        out.append(_move("build", icon, title, _why("%s.%s" % (kind, iid), spec.get("short") or ""), [cmd],
                         city=city["id"], item="%s:%s" % (kind, iid),
                         tiles=[site] if site else [], label=texts.t("advice.here", item=name) if site else ""))
    return out


def _first_use(plan, empire, first, goal):
    """The first building on the way to this goal that the plan wants, in words."""
    wanted = [i for kind, i in plan.brain._wanted()
              if kind == "building" and state.building_in_game(empire, i)]
    for t in state.tech_path(empire, goal):
        opens = next((i for i in wanted if _spec("building", i).get("tech") == t), None)
        if opens:
            item = _spec("building", opens)["name"]
            return (texts.t("advice.unlocks", item="the " + item) if t == first else
                    texts.t("advice.leads_to", tech=rules.TECHS[t]["name"], item="the " + item))
    return ""


def _research_moves(plan, empire, aim, available):
    tech, planned = empire["techs"], plan.e["techs"]
    if empire.get("science_focus") == "trial" or not available:
        return []
    goal = planned.get("target") or planned.get("current")
    if not tech.get("current") and goal:
        first = planned.get("current") or goal
        name = rules.TECHS[first]["name"]
        why = _first_use(plan, empire, first, goal)
        if not why:
            why = _tech_why(first, empire)
            if goal != first:
                why = texts.t("advice.on_the_way", goal=rules.TECHS[goal]["name"]) + " " + _tech_why(goal, empire)
        return [_move("research", "sci", texts.t("advice.research", tech=name), why.strip(),
                      [{"action": "research", "id": goal}], tech=first)]
    if aim == "science" and not tech.get("target") and "literacy" in tech["researched"] \
            and rules.SCIENCE_FINAL_TECH not in tech["researched"] + [tech.get("current")]:
        final = rules.SCIENCE_FINAL_TECH
        return [_move("goal", "sci", texts.t("advice.goal", tech=rules.TECHS[final]["name"]),
                      texts.t("advice.goal_why"), [{"action": "research", "id": final}], tech=final)]
    return []


def _work_moves(plan, empire):
    if not state.works_game(empire):
        return []
    before = {(w.get("city"), w.get("kind"), i) for i, w in enumerate(empire.get("great_works") or [])}
    envoys = sum(u.get("type") == "warrior" for u in empire.get("units") or [])
    plan.brain._buy_works(plan.view)
    out = []
    if sum(u.get("type") == "warrior" for u in plan.e.get("units") or []) > envoys:
        city = empire["cities"][0]
        out.append(_move("buy_envoy", "culture", texts.t("advice.buy_envoy"), texts.t("advice.buy_envoy_why"),
                         [{"action": "buy_envoy", "cityId": city["id"]}], city=city["id"], works=True))
    new = [w for i, w in enumerate(plan.e.get("great_works") or [])
           if (w.get("city"), w.get("kind"), i) not in before]
    if new:
        w = new[0]
        city = next((c for c in empire["cities"] if c["id"] == w.get("city")), empire["cities"][0])
        out.append(_move("work", "culture",
                         texts.t("advice.buy_" + w["kind"], city=city["name"]), texts.t("advice.work_why"),
                         [{"action": "commission_work", "cityId": city["id"], "kind": w["kind"]}],
                         city=city["id"], works=True))
    return out


def _land_moves(plan, empire, world, land_target, aim):
    """Land the planner would buy, less anything tonight's upkeep needs."""
    if not state.gold_land(empire):
        return []
    plan.brain.spend(plan.view)
    gold = empire["resources"].get("gold", 0.0)
    held = state.land_count(empire["uid"], world) - state.structure_upkeep_discount(empire, world)
    keep, spent = [], 0.0
    for k, cost in plan.bought:
        spent += cost
        if gold - spent < state.upkeep_fee(max(0.0, held + len(keep) + 1), land_target, empire):
            break
        keep.append(k)
    keep = keep[:TILES]
    if not keep:
        return []
    cmds = [{"action": "claim_tile", "q": q, "r": r} for q, r in map(mapgen.unkey, keep)]
    title = texts.t("advice.land_one") if len(keep) == 1 else texts.t("advice.land", count=len(keep))
    return [_move("land", "land", title, texts.t("advice.land_why_frontier" if aim == "frontier"
                                                 else "advice.land_why"), cmds,
                  tiles=keep, label=texts.t("advice.land_label"), land=True)]


def _gold_to_come(empire):
    """Gold the rest of a usual day should bring, going by today's cards so far."""
    done, usual = empire.get("reviews_today", 0), max(1, empire["baseline"])
    if done >= usual:
        return 0.0
    if done < usual * 0.1:
        return float("inf")         # too early in the day to say
    return (empire.get("today") or {}).get("gold", 0.0) / done * (usual - done)


def _warnings(data, empire, world, rows, intel, land_target):
    out = []
    status = state.upkeep_status(empire, world, land_target)
    if status:
        short = status["fee"] - empire["resources"].get("gold", 0.0)
        losing = state.upkeep_at_risk(empire, world, land_target, data.get("pending_tiles") or {}) if short > 0 else []
        if losing and short > _gold_to_come(empire):        # not if the rest of today's cards cover it
            out.append(dict(_move("upkeep", "gold",
                                  texts.t("advice.upkeep_one" if len(losing) == 1 else "advice.upkeep",
                                          count=len(losing)),
                                  texts.t("advice.upkeep_why", gold=int(-(-short // 1))),
                                  tiles=losing[:12], label=""), warn=True))
    ignored = data.get("advisor_ignored") or []
    worst = None
    for r in rows:
        if r.get("you") or r.get("dormant"):
            continue
        for kind, share in (r.get("victories") or {}).items():
            pct = int(round(100 * share))
            if kind not in AIMS or not intel.get(kind) or pct < RIVAL_NEAR:
                continue
            key = "%s:%s:%d" % (r["uid"], kind, RIVAL_CLOSE if pct >= RIVAL_CLOSE else RIVAL_NEAR)
            if key in ignored or (worst and worst[0] >= pct):
                continue
            worst = (pct, r, kind, key)
    if worst:
        pct, r, kind, key = worst
        spies = rules.SPY_TECH in empire["techs"]["researched"]
        why = texts.t("advice.rival_" + kind)
        if kind != "frontier" and empire.get("espionage") and not spies:
            why += " " + texts.t("advice.need_spies")
        show = ({"race": True} if kind == "frontier" or not empire.get("espionage") else
                {"spies": True} if spies else {"tech": rules.SPY_TECH})
        out.append(dict(_move("rival", {"science": "sci", "renown": "renown", "frontier": "land"}[kind],
                              texts.t("advice.rival", name=r["name"], pct=pct, victory=texts.t("advice.aim." + kind)),
                              why, **show), warn=True, key=key))
    return out


def _signature(data, empire, world, mode, aim, rows):
    res = empire["resources"]
    return repr((id(data), empire.get("uid"), data.get("code"), data.get("seed"), mode, aim, empire.get("day"), empire.get("reviews_today"),
                 [int(res.get(k, 0)) for k in ("gold", "culture", "science")],
                 empire["techs"].get("current"), empire["techs"].get("target"), len(empire["techs"]["researched"]),
                 empire.get("science_focus"),
                 [(c["id"], c["pop"], len(c.get("buildings") or []), [(q["kind"], q["id"]) for q in c.get("queue") or []])
                  for c in empire["cities"]],
                 [(u["id"], u["q"], u["r"], u.get("goal"), u.get("auto"), u.get("charges")) for u in empire.get("units") or []],
                 state.land_count(empire["uid"], world), len(empire.get("great_works") or []),
                 len(empire.get("explored") or []), len(empire.get("improvements") or {}),
                 [(r["uid"], [int(100 * v) for v in (r.get("victories") or {}).values()]) for r in rows],
                 data.get("advisor_ignored")))


def advise(data, empire, world, rivals, fresh, rows, intel, land_target, targets):
    """{"moves": [...], "warn": [...]} for the card. Quick, and kept until something changes."""
    mode, aim = data.get("advisor_mode"), data.get("advisor_aim")
    if mode not in ("full", "warn") or not empire.get("cities"):
        return {"moves": [], "warn": []}
    sig = _signature(data, empire, world, mode, aim, rows)
    if _cache.get("sig") == sig:
        return _cache["out"]
    warn = _warnings(data, empire, world, rows, intel, land_target)
    moves = []
    if mode == "full":
        dice = random.getstate()
        random.seed(1)                      # the same advice until something changes
        try:
            plan = _Plan(empire, world, rivals, fresh, targets, aim or "science")
            idle = {c["id"] for c in state.idle_cities(empire)}
            units = _unit_moves(plan, empire)
            works = _work_moves(plan, empire) if aim == "renown" else []
            plan.brain.research()
            research = _research_moves(plan, empire, aim, state.available_techs(empire))
            plan.brain.refill(plan.view)
            build = _build_moves(plan, empire, idle)
            land = _land_moves(plan, empire, world, land_target, aim)
        finally:
            random.setstate(dice)
        settle = [m for m in units if m["kind"] in ("found", "settle")]
        others = [m for m in units if m not in settle]
        ask = [_move("aim", "renown", texts.t("advice.pick_title"), texts.t("advice.pick_why"))] \
            if not aim and (empire.get("day") or 1) >= AIM_DAY else []
        moves = settle + ask + build + research + works + others + land
    out = {"moves": moves, "warn": warn}
    _cache.update(sig=sig, out=out)
    return out


def _key(m):
    """What a suggestion is about, whatever it says: this city's next build, this unit."""
    about = m["show"].get("unit") or m["show"].get("city") or ""
    if m["kind"] == "builder":                  # each tile is a new idea
        about += ":" + ",".join(m["show"].get("tiles") or [])
    return "%s:%s" % (m["kind"], about)


def pick(data, empire, moves):
    """The one suggestion worth making now, or none. Keeps count in the save, so it
    says a few things a day and stops repeating what the player has seen."""
    day = empire.get("day") or 1
    log = data.get("advisor_log")
    if not isinstance(log, dict):
        log = data["advisor_log"] = {"kinds": {}}
    if log.get("day") != day:
        log.update(day=day, said=0, last=None, skip=[])
    kinds = log["kinds"]

    def fresh(m):
        days = kinds.get(m["kind"]) or []
        return _key(m) not in log["skip"] and (day in days or len(days) < DAYS.get(m["kind"], 999))

    left = [m for m in moves if fresh(m)]
    m = next((x for x in left if _key(x) == log["last"]), None)     # stays until it's settled
    if m is None:
        m = left[0] if left and log["said"] < PER_DAY else None
        log["last"] = _key(m) if m else None
        if m:
            log["said"] += 1
            if day not in kinds.setdefault(m["kind"], []):
                kinds[m["kind"]].append(day)
    return [dict(m, key=_key(m))] if m else []


def first_day(empire):
    """The first day's list, for a player's first look at a real game."""
    techs = empire["techs"]
    busy = any(c.get("queue") for c in empire["cities"])
    made = len(empire["cities"]) > 1 or bool(state.all_buildings(empire)) or bool(empire.get("units"))
    return [{"id": "research", "done": bool(techs.get("current") or techs.get("researched"))},
            {"id": "build", "done": busy or made},
            {"id": "review", "done": empire.get("reviews_today", 0) >= 10},
            {"id": "land", "done": empire.get("tiles_bought", 0) >= 1}]


def command(data, cmd):
    """Settings from the card: how much advice, what to aim for, or skip a warning."""
    what = cmd.get("what")
    if what == "mode" and cmd.get("mode") in MODES:
        data["advisor_mode"] = cmd["mode"]
    elif what == "aim" and cmd.get("aim") in AIMS:
        data["advisor_aim"] = cmd["aim"]
    elif what == "ignore" and cmd.get("key"):
        data["advisor_ignored"] = ((data.get("advisor_ignored") or []) + [str(cmd["key"])])[-20:]
    elif what == "later" and cmd.get("key") and isinstance(data.get("advisor_log"), dict):
        data["advisor_log"].setdefault("skip", []).append(str(cmd["key"]))
    elif what == "day1":
        data["advisor_day1"] = False
