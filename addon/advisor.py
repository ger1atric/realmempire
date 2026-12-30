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
    if texts.language() != "en":
        return name
    return ("an " if name[:1].upper() in "AEIOU" else "a ") + name


def _spec(kind, iid):
    return {"unit": rules.UNITS, "building": rules.BUILDINGS, "wonder": rules.WONDERS,
            "project": rules.PROJECTS}.get(kind, {}).get(iid) or {}


def _why(key, short=""):
    """advice.why.<key> from text.md, else the thing's own short line."""
    if texts.data().get("advice.why." + key):
        return texts.t("advice.why." + key)
    return (short.rstrip(".\u3002") + ("\u3002" if texts.language() == "zh" else ".")) if short else ""


def _the_wonder(name):
    """"the Colosseum", but "Big Ben" and "The Pentagon"."""
    return texts.the(name)


def _tech_why(tid, empire):
    told = _why("tech." + tid, (rules.TECHS.get(tid) or {}).get("short") or "")
    if told:
        return told
    opens = ([_the(state.item_name(empire, "building", i)) for i, s in rules.BUILDINGS.items()
              if s.get("tech") == tid and state.building_in_game(empire, i)]
             + [_the(state.item_name(empire, "unit", i)) for i, s in rules.UNITS.items() if s.get("tech") == tid]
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
    return dict(world, tiles=tiles, foxglove=[k for k in world.get("foxglove") or () if k in seen]), others


class _Plan:
    """What the planner would do next, read off a copy."""

    def __init__(self, empire, world, rivals, fresh, targets, aim):
        self.real = empire
        self.world, self.others = _known(empire, world, rivals)
        self.e = copy.deepcopy(empire)
        self.e["popups"] = []
        for c in self.e["cities"]:
            c["prod_stored"] = 0.0      # saved production would finish an item as it's planned, leaving nothing to suggest
        self.e.pop("ai", None)
        self.bought = []
        self.beside = None              # what that wonder has to stand next to
        self.held = None                # a tile kept for the wonder a practice game is on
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
                why = _why("improve." + do) or texts.t("advice.improve_why")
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
    return next(iter(city_spots(plan.real, plan.world, u, 1)), None)


SPOT_REACH = (6, 10)        # how far from the Settler to look, and again if that finds nothing
SPOT_APART = 3              # marked spots are at least this far from each other
SPOT_WALK = 0.35            # what each move there takes off a spot's worth, in free tiles


def city_spots(empire, world, unit, n=3):
    """The best places for this Settler's city that it can get to, best first, as (q, r).

    Only from ground the player has seen. A spot is worth the free land around it, more
    where that land pays well, has resources, a river or a natural wonder, or suits the
    country, and less the longer the walk."""
    seen = set(empire.get("explored") or ())
    # The page asks on every refresh; the answer only changes with one of these.
    made = (id(world), empire["uid"], n, unit["q"], unit["r"], len(seen), len(empire["techs"]["researched"]),
            tuple((c["q"], c["r"]) for c in empire["cities"]), len(empire.get("roads") or ()), len(empire.get("rival_walls") or ()),
            hash(tuple(t.get("owner") for t in world["tiles"].values())))
    old = _SPOTS.get(unit["id"])
    if old and old[0] == made:
        return list(old[1])
    if len(_SPOTS) > 50:
        _SPOTS.clear()
    spots = _city_spots(empire, world, unit, n, seen)
    _SPOTS[unit["id"]] = (made, spots)
    return list(spots)


_SPOTS = {}


def _city_spots(empire, world, unit, n, seen):
    tiles = {k: world["tiles"][k] for k in seen if k in world["tiles"]}
    seen_world, uid = dict(world, tiles=tiles), empire["uid"]
    reach = state.unit_reach(empire, world) if empire.get("new_lands") else None
    here, worth = (unit["q"], unit["r"]), {}

    def value(k):
        if k not in worth:
            t = tiles.get(k)
            if not t or t.get("owner") or rules.TERRAIN[t["terrain"]]["move"] >= 99 and t["terrain"] != "coast":
                worth[k] = 0.0
            else:
                pays = sum(rules.tile_yields(t["terrain"], t.get("resource"), None, t.get("yield_var")).values())
                worth[k] = ((0.6 if rules.is_land(t["terrain"]) else 0.0) + 0.25 * pays + (0.6 if t.get("resource") else 0.0)
                            + (0.25 if t.get("river") else 0.0) + (0.8 if state.tile_renown(t) > 0 else 0.0))
        return worth[k]

    for far in SPOT_REACH:
        found = []
        for q, r in mapgen.workable_tiles(here[0], here[1], far):
            k = mapgen.key(q, r)
            t = tiles.get(k)
            if (not t or not rules.TERRAIN[t["terrain"]]["settle"] or t.get("owner") not in (None, uid)
                    or t.get("natural_wonder") or t.get("resource") == rules.TRIAL_RESOURCE      # keep Foxglove for an Apothecary
                    or reach is not None and k not in reach and (q, r) != here
                    or any(mapgen.distance((q, r), (c["q"], c["r"])) < rules.CITY_MIN_DISTANCE for c in empire["cities"])):
                continue
            score = sum(value(mapgen.key(*p)) for p in mapgen.workable_tiles(q, r, 2))
            if t.get("wonder_craft"):
                score += 1.0 + 2.0 * (rules.WONDER_CRAFT.get(t["near_wonder"]) or {}).get("newcomers", 0)
            score += ai.homeland_pull(empire, seen_world, q, r)
            found.append((score - SPOT_WALK * mapgen.distance(here, (q, r)), k, (q, r)))
        found.sort(key=lambda f: (-f[0], f[1]))
        travel, roads, known = state.unit_travel(empire, unit["type"]), state.empire_roads(empire), state._explored(empire)
        # The walk itself is worked out for the likeliest few only.
        picked, tried = [], 0
        for score, k, at in found:
            if tried >= 4 * n or len(picked) >= 2 * n:
                break
            if any(mapgen.distance(at, p[2]) < SPOT_APART for p in picked):
                continue
            tried += 1
            path = [here] if at == here else state.find_path(world, known, here, at, roads, travel)
            if path:
                extra = state.path_cost(world, known, path, roads, travel) - mapgen.distance(here, at)
                picked.append((score - SPOT_WALK * max(0, extra), k, at))
        picked.sort(key=lambda f: (-f[0], f[1]))
        if picked:
            return [p[2] for p in picked[:n]]
    return []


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
        about = "%s.%s" % (kind, iid)
        if iid == "settler" and texts.data().get("advice.why.unit.settler_%d" % len(empire["cities"])):
            about += "_%d" % len(empire["cities"])
        name = state.item_name(empire, kind, iid) if kind in ("building", "unit") else spec.get("name") or iid
        cmd = {"action": "queue", "cityId": city["id"], "kind": kind, "id": iid}
        if site:
            cmd["site"] = site
        icon = {"settler": "land", "scout": "land"}.get(iid) or {"wonder": "renown"}.get(kind) or "prod"
        title = texts.t("advice.make" if kind == "project" else "advice.build",
                        item=name if kind == "project" else _the_wonder(name) if kind == "wonder" else _the(name), city=city["name"])
        why, spot = _why(about, spec.get("short") or ""), plan.world["tiles"].get(site)
        if kind == "building" and state.beside_wonder(spot, iid):
            why = "%s %s." % (why, texts.t("natural.gain", wonder=rules.NATURAL_WONDERS[spot["near_wonder"]]["name"],
                                           bonus=texts.t("naturalgain." + iid)))
        out.append(_move("build", icon, title, why, [cmd],
                         city=city["id"], item="%s:%s" % (kind, iid),
                         tiles=[site] if site else [], label=texts.t("advice.here", item=name) if site else ""))
    return out


# What an idle city can always use, for when the planner has no idea for it.
FALLBACK = {"science": ("library", "research_lab", "observatory", "hospital"),
            "renown": ("monument", "royal_gallery", "amphitheater", "museum", "archive"),
            "frontier": ("survey_office", "watchtower", "market", "bank")}
FALLBACK_ANY = ("library", "granary", "workshop", "monument", "market", "hospital", "amphitheater", "watchtower")


def _fill_idle(plan, idle, aim):
    """Something for every idle city, so none is passed over without a word."""
    projects = sorted(rules.PROJECTS, key=lambda p: p != {"renown": "festival", "frontier": "trade"}.get(aim, "scholarships"))
    for city in plan.e["cities"]:
        if city["id"] not in idle or city.get("queue"):
            continue
        for kind, iid in ([("building", b) for b in FALLBACK.get(aim, ()) + FALLBACK_ANY if b in rules.BUILDINGS]
                          + [("project", p) for p in projects]
                          + [("building", b) for b in rules.BUILDINGS] + [("unit", "builder"), ("unit", "scout")]):
            if state.queue_item(plan.e, city, kind, iid, plan.world)[0]:
                break


def _first_use(plan, empire, first, goal):
    """The first building on the way to this goal that the plan wants, in words."""
    wanted = [i for kind, i in plan.brain._wanted()
              if kind == "building" and state.building_in_game(empire, i)]
    for t in state.tech_path(empire, goal):
        opens = next((i for i in wanted if _spec("building", i).get("tech") == t), None)
        if opens:
            item = state.item_name(empire, "building", opens)
            return (texts.t("advice.unlocks", item=texts.the(item)) if t == first else
                    texts.t("advice.leads_to", tech=rules.TECHS[t]["name"], item=texts.the(item)))
    return ""


def _research_moves(plan, empire, aim, available):
    tech, planned = empire["techs"], plan.e["techs"]
    if empire.get("science_focus") == "trial" or not available:
        return []
    goal = planned.get("target") or planned.get("current")
    if not tech.get("current") and not goal:
        goal = min(available, key=lambda t: rules.TECHS[t].get("cost", 0))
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
    if aim == "science" and not state.research_order(empire) and "literacy" in tech["researched"] \
            and rules.SCIENCE_FINAL_TECH not in tech["researched"] + [tech.get("current")]:
        final = rules.SCIENCE_FINAL_TECH
        return [_move("goal", "sci", texts.t("advice.goal", tech=rules.TECHS[final]["name"]),
                      texts.t("advice.goal_why"), [{"action": "research", "id": final, "how": "add"}], tech=final)]
    return []


def _trial_moves(plan, empire, aim):
    """0.68+ games: what Phase I should unlock, or research for the phase that's open."""
    if not state.trial_unlocks(empire) or empire.get("mission_complete"):
        return []
    if state.trial_done(empire) >= 1 and not state.trial_pick(empire):
        pick = aim if aim in rules.TRIAL_PICKS else "science"
        return [_move("trial_pick", "sci", texts.t("advice.trial_pick"),
                      texts.t("advice.trial_pick_why", item=texts.t("trial.%s_name" % pick)),
                      [{"action": "trial_pick", "pick": pick}], prize=True)]
    n = state.trial_done(empire) + 1
    if (empire.get("science_focus") == "trial" or state.trial_entry(empire) is None
            or empire["techs"].get("current") and state.phase_item(n) in state.research_order(empire)):
        return []
    return [_move("trial", "sci", texts.t("advice.trial", phase=state.PHASE_NUMERALS[n]), texts.t("advice.trial_why_%d" % n),
                  [{"action": "science_focus", "on": True}], trial=True)]


def _foxglove_moves(plan, empire):
    """The next tile to buy for the Foxglove the trial waits for."""
    before = len(plan.bought)
    plan.brain._claim_foxglove(plan.view)
    out = []
    for k, _cost in plan.bought[before:]:
        q, r = mapgen.unkey(k)
        here = plan.world["tiles"][k].get("resource") == rules.TRIAL_RESOURCE
        out.append(_move("site", "land", texts.t("advice.foxglove_here" if here else "advice.foxglove"),
                         texts.t("advice.foxglove_why" if state.trial_done(empire) < 2 else "advice.foxglove_why_3"),
                         [{"action": "claim_tile", "q": q, "r": r}], tiles=[k], label=texts.t("advice.land_label"), land=True))
    del plan.bought[before:]
    return out


def _phase_moves(plan, empire, aim, idle, phase):
    """What a goal about the trial still needs, first things first."""
    if state.trial_done(empire) + 1 < phase:
        phase = state.trial_done(empire) + 1
    ready = _trial_moves(plan, empire, aim)
    if ready or empire.get("science_focus") == "trial":
        return ready
    waits = {n["id"] for n in state.trial_need(empire) if not n["ok"]}
    if "tech" in waits:
        return _goal_research(empire, rules.TRIAL_OPEN_TECH if phase == 1 else rules.SCIENCE_FINAL_TECH)
    if "renown" in waits and not state.temple_cities(empire):
        _plan_item(plan, empire, idle, "building", "healing_temple")
    if "frontier" in waits and not any(u["type"] == "settler" for u in empire.get("units") or []):
        _plan_item(plan, empire, idle, "unit", "settler")
    if "foxglove" in waits:
        return _foxglove_moves(plan, empire)
    if "science" in waits:
        want = rules.TRIAL_NEEDS["science"] - len(state.apothecaries(empire))
        spots = plan.brain._apothecary_spots(plan.world)
        building = [u for u in empire.get("units") or [] if u["type"] == "builder"] or [
            q for c in empire["cities"] for q in c.get("queue") or [] if q["id"] == "builder"]
        if spots and not building:
            _plan_item(plan, empire, idle, "unit", "builder")
        if len(spots) < want:
            return _foxglove_moves(plan, empire)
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


def _land_moves(plan, empire, world, land_target, aim, most=TILES):
    """Land the planner would buy, less anything tonight's upkeep needs."""
    if not state.gold_land(empire):
        return []
    plan.brain.spend(plan.view)
    gold = empire["resources"].get("gold", 0.0)
    held = state.land_count(empire["uid"], world) - state.structure_upkeep_discount(empire, world)
    keep, spent = [], 0.0
    for k, cost in plan.bought:
        if k == plan.held:
            continue
        spent += cost
        if gold - spent < state.upkeep_fee(max(0.0, held + len(keep) + 1), land_target, empire):
            break
        keep.append(k)
    keep = keep[:most]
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
                 empire["techs"].get("current"), empire["techs"].get("target"), empire["techs"].get("queue"), len(empire["techs"]["researched"]),
                 empire.get("science_focus"), empire.get("trial_done"), empire.get("trial_pick"), empire.get("foxglove_tiles"),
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
            now = goal(data, empire, world, rows, targets) if data.get("practice") else {}
            wonder = _wonder_moves(plan, empire, aim, idle) if now.get("id") == "wonder" else []
            units = _unit_moves(plan, empire)
            works = _work_moves(plan, empire) if aim == "renown" else []
            plan.brain.research()
            research = _research_moves(plan, empire, aim, state.available_techs(empire))
            if state.trial_unlocks(empire):
                trial = _trial_moves(plan, empire, aim)
                if trial and (trial[0]["kind"] == "trial_pick" or plan.e.get("science_focus") == "trial"):
                    research = trial
            plan.brain.refill(plan.view)
            if data.get("practice"):
                step = wonder + _goal_moves(plan, empire, now["id"], idle)
                site = [m for m in step if m["kind"] == "site"]
                research = [m for m in step if m not in site] or research
                spy = _spy_moves(empire, rivals) if now["spy"] else []
                if now["spy"] and rules.SPY_TECH in [empire["techs"].get("current")] + state.research_order(empire):
                    research = []               # you've chosen it: the rest carries on after
                _fill_idle(plan, idle, aim)
            build = _build_moves(plan, empire, idle)
            land = _land_moves(plan, empire, world, land_target, aim, 12 if data.get("practice") else TILES)
        finally:
            random.setstate(dice)
        settle = [m for m in units if m["kind"] in ("found", "settle")]
        others = [m for m in units if m not in settle]
        ask = [_move("aim", "renown", texts.t("advice.pick_title"), texts.t("advice.pick_why"))] \
            if not aim and ((empire.get("day") or 1) >= AIM_DAY or (data.get("practice") and len(empire["cities"]) > 1)) else []
        if data.get("practice"):
            land = site + land
            for m in build + step:              # what the goal itself needs comes round sooner
                kind, _, iid = (m["show"].get("item") or "").partition(":")
                m["goal"] = m in step or kind == "wonder" or iid == GOAL_BUILDS.get(now["id"], now["id"] == "wonder" and plan.beside)
        if aim == "frontier" and data.get("practice"):
            land, research = [], land + research
        moves = (settle + ask + build + research + works + others + land + spy if data.get("practice") else
                 settle + ask + build + research + works + others + land)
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


# What a goal needs: something to build, or a technology.
GOAL_BUILDS = {"library": "library", "libraries": "library", "monument": "monument",
               "gallery": "royal_gallery", "survey": "survey_office", "market": "market"}

# The wonders a practice game heads for, best first: ones the goals after it put to use.
GOAL_WONDERS = {"science": ("great_library", "oracle_of_recall", "helix_institute"),
                "renown": ("the_metronome", "hanging_gardens"),
                "frontier": ("colossus", "hanging_gardens", "pyramid_of_retention")}
# A goal that makes use of a wonder says so, once you have it.
TRIAL_GOALS = {"phase1": 1, "phase2": 2, "trial": 3}
GOAL_USES = {"libraries": "great_library", "oncology": "oracle_of_recall", "gallery": "the_metronome", "half": "colossus"}

LAND_BUILDS = (("building", "market"), ("building", "bank"), ("building", "mint"), ("project", "trade"))


def _goal_research(empire, tech, what=""):
    """Research toward this technology, unless it's done or already on its way."""
    techs = empire["techs"]
    if not tech or tech in techs["researched"]:
        return []
    ahead = [t for t in [techs.get("current")] + state.research_order(empire) if t]
    path = state.tech_path(empire, tech)
    if tech in ahead or techs.get("current") in path:
        return []
    first, name = path[0], rules.TECHS[tech]["name"]
    why = texts.t("advice.unlocks", item=what) if what else _tech_why(tech, empire)
    if first != tech:
        why = texts.t("advice.starts_with", tech=rules.TECHS[first]["name"]) + " " + why
    return [_move("research", "sci", texts.t("advice.research_goal", tech=name), why,
                  [{"action": "research", "id": tech}], tech=tech)]


def _free(empire):
    """Cities with room for something new: nothing to build, or only turning production into something."""
    return [c["id"] for c in sorted(empire["cities"], key=lambda c: bool(c.get("queue")))
            if not c.get("queue") or state.is_conversion(c["queue"][0]["kind"], c["queue"][0]["id"])]


def _plan_item(plan, empire, idle, kind, iid, site_for=None):
    """Put this in the plan for a city that's free. True if one took it."""
    for cid in _free(empire):
        city = next((c for c in plan.e["cities"] if c["id"] == cid), None)
        if not city or (kind == "building" and iid in (city.get("buildings") or [])):
            continue
        was, city["queue"] = city.get("queue") or [], []
        if state.queue_item(plan.e, city, kind, iid, plan.world, site_for and site_for(city))[0]:
            idle.add(cid)
            return True
        city["queue"] = was
    return False


def _aim_wonders(empire, aim):
    return [w for w in empire.get("wonders") or [] if aim in (rules.WONDERS.get(w) or {}).get("victories", ())]


def _open_wonders(empire, aim):
    """Wonders that suit this way to win and are still there to build, best first."""
    taken = set(empire.get("wonders") or []) | set(empire.get("rival_wonders") or [])
    first = GOAL_WONDERS.get(aim, ())
    rest = [w for w, s in rules.WONDERS.items() if aim in s["victories"] and w not in first]
    return [w for w in first + tuple(rest) if w not in taken and state.wonder_in_game(empire, w)]


def _wonder_moves(plan, empire, aim, idle):
    """The next step to a wonder that suits your way to win: its technology, what
    it stands beside, a tile for it, or the wonder itself."""
    queued = [q for c in empire["cities"] for q in c.get("queue") or []]
    if any(q["kind"] == "wonder" for q in queued):
        return []
    owned, techs = set(state.all_buildings(empire)), empire["techs"]["researched"]
    lo, hi = state.wonder_site_range(plan.e)
    for wid in _open_wonders(empire, aim):
        spec = rules.WONDERS[wid]
        name = _the_wonder(spec["name"])
        beside = (spec.get("placement") or {}).get("adjacent_building") or ()
        if beside and not owned & set(beside):
            if any(q["id"] in beside for q in queued):
                return []
            need = plan.beside = beside[0]
            tech = state.item_tech(empire, "building", need)
            if tech and tech not in techs:
                return _goal_research(empire, tech, _the(state.item_name(empire, "building", need)))
            if _plan_item(plan, empire, idle, "building", need):
                return []
            if any(state.building_site_options(plan.e, plan.world, c, need) for c in plan.e["cities"]):
                return []                                       # as soon as a city is free
            continue
        sites = [c for c in plan.e["cities"] if state.wonder_site_options(plan.e, plan.world, c, wid)]
        tile = None
        if not sites:
            tile = min(((info["cost"], k) for k, info in state.claimable_tiles(
                plan.e, plan.world, plan.others, plan.view.fresh).items()
                if not info["take"] and not plan.world["tiles"][k].get("natural_wonder")
                and not plan.world["tiles"][k].get("improvement")
                and any(lo <= mapgen.distance(mapgen.unkey(k), (c["q"], c["r"])) <= hi for c in plan.e["cities"])
                and state.wonder_placement_matches(wid, plan.world["tiles"][k], plan.world, plan.e)), default=None)
            if tile is None:
                continue
        tech = state.item_tech(empire, "wonder", wid)
        known = not tech or tech in techs
        if sites:
            # Until a city is free for it, nothing else goes on its tile.
            if not known or not _plan_item(plan, empire, idle, "wonder", wid,
                                           lambda c: plan.brain._wonder_site(c, wid, plan.world)):
                plan.held = plan.brain._wonder_site(sites[0], wid, plan.world)
                plan.world["tiles"][plan.held]["owner"] = None
            return [] if known else _goal_research(empire, tech, name)
        if not known:
            return _goal_research(empire, tech, name)
        cost, k = tile
        if empire["resources"].get("gold", 0.0) < cost:
            return []
        q, r = mapgen.unkey(k)
        return [_move("site", "land", texts.t("advice.site", item=name),
                      texts.t("advice.site_why", building=_the(state.item_name(empire, "building", beside[0]))) if beside else "",
                      [{"action": "claim_tile", "q": q, "r": r}], tiles=[k], label=texts.t("advice.land_label"), land=True)]
    return []


def _goal_moves(plan, empire, gid, idle):
    """What the goal still needs: the research that opens it, as a move, or its
    building put in the plan for a city with nothing to do."""
    if gid in TRIAL_GOALS and state.trial_unlocks(empire):
        return _phase_moves(plan, empire, plan.brain.strategy, idle, TRIAL_GOALS[gid])
    if gid in ("half", "frontier"):             # land is won with gold
        for city in plan.e["cities"]:
            if city["id"] in idle:
                was, city["queue"] = city.get("queue") or [], []
                if not any(state.queue_item(plan.e, city, k, i, plan.world)[0] for k, i in LAND_BUILDS):
                    city["queue"] = was
    iid = GOAL_BUILDS.get(gid)
    tech = "trade" if gid in ("half", "frontier") else ("rhetoric" if gid == "envoy" else rules.SCIENCE_FINAL_TECH if gid == "oncology" else
            state.item_tech(empire, "building", iid) if iid else None)
    if tech and tech not in empire["techs"]["researched"]:
        return _goal_research(empire, tech, _the(state.item_name(empire, "building", iid)) if iid else "")
    kind = "building"
    if gid == "city3" and not any(u["type"] == "settler" for u in empire.get("units") or []):
        kind, iid = "unit", "settler"
    if iid and not any(q["id"] == iid for c in empire["cities"] for q in c.get("queue") or []):
        for city in plan.e["cities"]:
            if city["id"] in idle and iid not in (city.get("buildings") or []):
                was, city["queue"] = city.get("queue") or [], []
                if state.queue_item(plan.e, city, kind, iid, plan.world)[0]:
                    break
                city["queue"] = was
    return []


def _spy_moves(empire, rivals):
    """The next step to a Spy mission: the technology, the Spy, their city, the mission."""
    spies = [u for u in empire.get("units") or [] if u.get("type") == "spy"]
    if any(u.get("mission") for u in spies):
        return []
    if spies:
        u = spies[0]
        for r in rivals:
            to = next((t for t in state.spy_targets(r, state.works_game(empire), empire.get("explored") or ())
                       if t["mission"] == "science"), None)
            if to:
                return [_move("spy", "sci", texts.t("advice.spy_send"), texts.t("advice.spy_send_why"),
                              [{"action": "spy_mission", "uid": r["uid"], "mission": "science", "site": to["site"],
                                "unitId": u["id"]}], spies=True)]
        if u.get("auto") or not rivals:
            return []
        return [_move("spy", "land", texts.t("advice.spy_look"), texts.t("advice.spy_look_why", name=rivals[0].get("name") or ""),
                      [{"action": "auto_explore", "unitId": u["id"], "on": True}],
                      tiles=[mapgen.key(u["q"], u["r"])], label=rules.UNITS["spy"]["name"], unit=u["id"])]
    if any(q["id"] == rules.SPY_PROJECT for c in empire["cities"] for q in c.get("queue") or []):
        return []
    if rules.SPY_TECH not in empire["techs"]["researched"]:
        if empire.get("science_focus") == "trial":
            return []                           # the trial comes first
        return [dict(m, kind="spy") for m in _goal_research(empire, rules.SPY_TECH)]
    city = next((c for c in empire["cities"] if c["id"] in _free(empire)[:1]), None)
    if not city:
        return []
    return [_move("spy", "prod", texts.t("advice.spy_train", city=city["name"]), texts.t("advice.spy_train_why"),
                  [{"action": "queue", "cityId": city["id"], "kind": "project", "id": rules.SPY_PROJECT}],
                  city=city["id"], item="project:" + rules.SPY_PROJECT)]


def _have(empire, building):
    return sum(building in (c.get("buildings") or []) for c in empire["cities"])


def _last_phase(empire):
    """How much of Phase III is done, in percent."""
    if empire.get("mission_complete"):
        return 100
    if state.trial_done(empire) < 2:
        return 0
    return int(100 * float((empire.get("trial") or {}).get("progress") or 0.0) / state.trial_phase_cost(empire, 3))


def goals(data, empire, world, rows, targets):
    """The practice game as a list of goals, first to last: [(id, have, need)].
    The last one is the win."""
    cities, aim = len(empire["cities"]), data.get("advisor_aim")
    # 0.68+ games: Phase I is worth it whatever you're after; a science player needs Phase II too.
    new, phase = state.trial_unlocks(empire), state.trial_done(empire)
    first = [("phase1", int(phase >= 1 and bool(state.trial_pick(empire))), 1)] if new else []
    each = max(1, min(3, cities))
    out = [("city2", cities, 2), ("aim", int(aim in AIMS), 1), ("city3", cities, 3)]
    # With every one that suits you taken, there's nothing to wait for.
    wonder = ("wonder", int(bool(_aim_wonders(empire, aim) or not _open_wonders(empire, aim))), 1)
    if aim == "science":
        path = state.tech_path({"techs": {"researched": [], "current": None, "progress": 0.0, "banked": {}}},
                               rules.SCIENCE_FINAL_TECH)
        sci = state.science_status(empire)
        out += [("library", _have(empire, "library"), 1)] + first + [wonder,
                ("libraries", _have(empire, "library"), each)] + ([("phase2", int(phase >= 2), 1)] if new else []) + [
                ("oncology", len(set(path) & set(empire["techs"]["researched"])), len(path)),
                ("trial", _last_phase(empire) if new else int(100 * sci["project_fraction"]) if sci["unlocked"] else 0, 100)]
    elif aim == "renown":
        need = state.renown_target(targets.get("renown"), [r.get("renown") or 0 for r in rows if not r.get("you")])
        out += [("monument", _have(empire, "monument"), min(2, each))] + first + [wonder,
                ("gallery", int(bool(_have(empire, "royal_gallery") or empire.get("great_works"))), 1),
                ("envoy", len(empire.get("cultural_missions") or []), 1),
                ("renown", int(empire.get("renown") or 0), int(-(-need // 1)))]
    elif aim == "frontier":
        land, need = state.land_count(empire["uid"], world), int(targets.get("frontier") or 0)
        out += [("survey", _have(empire, "survey_office"), 1)] + first + [wonder,
                ("market", _have(empire, "market"), 1),
                ("half", land, -(-need // 2)), ("frontier", land, need)]
    return out


def goal(data, empire, world, rows, targets):
    """The goal a practice game is on. "done" names the last one reached, until
    the next cards are answered. A goal once reached stays reached. "spy": the
    extra one is open too, near the end: nothing waits for it."""
    rows = goals(data, empire, world, rows, targets)
    log = data.setdefault("practice_goals", {"past": []})
    turn = [empire.get("day") or 1, empire.get("reviews_today", 0)]
    if log.get("turn") != turn:
        log.update(turn=turn, done=None)
    for gid, have, need in rows[:-1]:
        if have >= need and gid not in log["past"]:
            log["past"].append(gid)
            log["done"] = gid
    at = next((i for i, r in enumerate(rows) if r[0] not in log["past"]), len(rows) - 1)
    gid, have, need = rows[at]
    # Without a way to win yet, the rest can't be counted: as many as each of them has.
    total = len(rows) if data.get("advisor_aim") in AIMS else 9 if state.trial_unlocks(empire) else 8
    done = next((r for r in rows if r[0] == log.get("done")), None)
    return {"id": gid, "at": at + 1, "total": total, "have": min(have, need), "need": need,
            "why": gid + "_used" if GOAL_USES.get(gid) in (empire.get("wonders") or []) else gid,
            "done": done and done[0], "doneNeed": done[2] if done else 0,
            "spy": bool(state.spy_missions(empire) and len(rows) > 3 and at >= len(rows) - 2
                        and not log.get("spied") and not log.get("no_spy"))}


NEW_AHEAD = 3               # how many turns' wait something new skips


def practice_pick(data, empire, moves):
    """The one suggestion for now in a practice game. There's always one while
    something waits on you. One you leave alone goes to the back of the line each
    time you answer cards, so you hear about something else next."""
    log = data.get("practice_log")
    if not isinstance(log, dict):
        log = data["practice_log"] = {"seen": {}, "skip": []}
    day, bought = empire.get("day") or 1, empire.get("tiles_bought", 0)
    if log.get("day") != day:
        log.update(day=day, skip=[], bought=bought)
    turn, keys = [day, empire.get("reviews_today", 0)], [_key(m) for m in moves]
    if log.get("turn") != turn:
        if log.get("last") in keys:
            log["n"] = log.get("n", 0) + 1
            log["seen"][log["last"]] = log["n"]             # the one heard longest ago comes next
        log.update(turn=turn, last=None)
    # Dealt with: starts afresh. Something new goes near the front of the line, not
    # ahead of everything, or a run of new things would keep the old ones waiting for good.
    log["seen"] = {k: log["seen"].get(k, log.get("n", 0) - NEW_AHEAD) for k in keys}
    left = [m for m in moves if _key(m) not in log["skip"]
            and not (m["kind"] == "land" and bought > log.get("bought", 0)              # land once a day,
                     and data.get("advisor_aim") != "frontier")]                       # unless it's the plan
    m = (next((x for x in left if _key(x) == log.get("last")), None)
         or min(left, key=lambda x: log["seen"][_key(x)] - NEW_AHEAD * bool(x.get("goal")), default=None))
    log["last"] = _key(m) if m else None
    return [dict(m, key=log["last"])] if m else []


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
    elif what in ("later", "ignore") and str(cmd.get("key") or "").startswith("spy:") and data.get("practice"):
        data.setdefault("practice_goals", {"past": []})["no_spy"] = True        # it was only ever an extra
        _cache.clear()
    elif what in ("later", "ignore") and cmd.get("key") and data.get("practice"):
        data.setdefault("practice_log", {"seen": {}, "skip": []})["skip"].append(str(cmd["key"]))
    elif what == "ignore" and cmd.get("key"):
        data["advisor_ignored"] = ((data.get("advisor_ignored") or []) + [str(cmd["key"])])[-20:]
    elif what == "later" and cmd.get("key") and isinstance(data.get("advisor_log"), dict):
        data["advisor_log"].setdefault("skip", []).append(str(cmd["key"]))
    elif what == "day1":
        data["advisor_day1"] = False
