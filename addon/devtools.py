"""Debug tools: play and test the game without doing reviews.

Only reachable when debug mode is on (user_files/debug_on; see debug_enabled in
__init__.py), and checked here in
Python rather than just hidden in the page. Using these in a real online game
marks your empire, and the other players see that on the Rivals tab.

Every system can be driven from here: reviews of any mix, day rollovers, gold
and other resources, cities and buildings, research and eurekas, units and
fog, rival players and their land, and save snapshots to jump back to.

Anki-specific pieces (the real collection, the save file, the world cache) are
passed in through `env` so this module stays testable without Anki.
"""

import json
import os
import random
import time
import uuid

# Importable both as an add-on package and standalone (headless tests).
try:
    from . import ai, mapgen, net, rules, state, yields
except ImportError:
    import ai, mapgen, net, rules, state, yields  # noqa: F401,E401

SANDBOX_CODE = "SANDBX"
RIVAL_PREFIX = "sbx-"
SANDBOX_AI_LEVEL = "easy"        # sandbox opponents play like the server's easy bots
# Rules a sandbox opponent must share with you: copied off your empire.
_GAME_FLAGS = ("target_days", "wonder_sites", "unique_wonders", "spatial_buildings",
               "province_frontier", "paired_provinces", "province_objectives",
               "territory_frontier", "survey_branch", "survey_before_carto",
               "tangible_eurekas", "challenging_eurekas", "random_eurekas",
               "full_eureka_pools", "tiered_eurekas", "gold_land", "tile_production", "improvement_upgrades", "city_projects", "volcanoes", "prod_par", "no_peak_sites", "dear_techs", "trial_phases", "pillage", "works", "capital_boost", "wheel_steps", "rules_052", "half_past_day", "paced_lengths", "science_rework", "cheap_works", "double_science", "trial_unlocks", "wonder_land", "wonder_craft", "country_craft", "new_lands", "spy_missions", "espionage", "eureka_seed", "frontier_target",
               "science_trial")


class DebugError(Exception):
    pass


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _empire(data):
    empire = data.get("empire")
    if not empire:
        raise DebugError("Start a game or a sandbox first.")
    return empire


def _world(data, env):
    world = env["get_world"](data)
    if world is None:
        raise DebugError("There is no map yet.")
    return world


def _city(empire, city_id):
    cities = empire.get("cities") or []
    if not cities:
        raise DebugError("You have no cities.")
    for c in cities:
        if c["id"] == city_id:
            return c
    return cities[0]


def _tile(world, args, required=True):
    q, r = args.get("q"), args.get("r")
    if q is None or r is None:
        if required:
            raise DebugError("Click a tile on the map first.")
        return None
    t = world["tiles"].get(mapgen.key(int(q), int(r)))
    if t is None and required:
        raise DebugError("That tile is off the map.")
    return t


def _num(args, name, default, lo=None, hi=None, cast=float):
    try:
        v = cast(args.get(name, default))
    except (TypeError, ValueError):
        v = cast(default)
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def _frac(args, name, default):
    return _num(args, name, default, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Sandbox games
# ---------------------------------------------------------------------------

def sandbox_new(data, env, args):
    """A local game with no server: you plus simulated rivals, already started."""
    players = _num(args, "players", 2, 2, 6, int)
    days = _num(args, "days", rules.TARGET_GAME_DAYS, 1, 60, int)
    name = (args.get("name") or data.get("name") or "Player")[:24]
    baseline = _num(args, "baseline", env["baseline"](), rules.BASELINE_FLOOR, 5000, int)
    seed = _num(args, "seed", random.randint(1, 2 ** 31 - 1), 1, 2 ** 31 - 1, int)

    keep = {k: data.get(k) for k in ("uid", "key", "name", "tutorial_seen", "news_seen", "advisor_mode", "history", "purchases")}
    data.clear()
    data.update(env["blank_save"]())
    data.update({k: v for k, v in keep.items() if v is not None})
    lands = not args.get("no_volcanoes")      # the practice game keeps its own small land
    map_w, map_h = mapgen.size_for_players(players, lands, lands and not args.get("edges"))
    data.update({
        "new_lands": lands, "wonder_ground": lands,
        "foxglove_spread": lands,         # the practice game has two by the start
        "country_craft": lands,           # the practice game has enough to learn
        "country_kit": lands,
        "long_pace": lands,
        "country": args.get("country") if lands else None,
        "sandbox": True, "code": SANDBOX_CODE, "seed": seed, "slot": 0, "wonder_sites": True,
        "science_victory": True, "unique_wonders": True,
        "spatial_buildings": True, "expanded_biomes": True, "varied_terrain": True,
        "resource_rarity": True, "border_rivers": True, "more_wonders": True, "wonder_land": True, "wonder_craft": True,
        "more_resources": True,
        "espionage": True, "science_trial": True,
        # Frontier as a game made now plays it: land you must keep up, and the
        # Survey branch of the tech tree.
        "sustainable_frontier": True, "territory_frontier": True,
        "survey_branch": True, "survey_before_carto": True,
        # This version's Eureka goals, as in a game made now.
        "tangible_eurekas": True, "challenging_eurekas": True, "random_eurekas": True,
        "full_eureka_pools": True, "tiered_eurekas": True, "gold_land": True,
        "tile_production": True, "improvement_upgrades": True, "city_projects": True,
        # Volcanoes, except in the practice game (it has enough to learn).
        "volcanoes": 0 if args.get("no_volcanoes") else rules.VOLCANO_LEVEL_ASH,
        "prod_par": True, "no_peak_sites": True, "dear_techs": True, "trial_phases": True,
        "pillage": True, "works": True, "capital_boost": True, "wheel_steps": True, "rules_052": True, "half_past_day": True, "paced_lengths": True, "science_rework": True, "cheap_works": True, "double_science": True, "trial_unlocks": True, "spy_missions": True,
        "status": "active", "name": name, "target_days": days,
        "max_players": players, "map_w": map_w, "map_h": map_h,
    })
    if lands:
        mine = data["country"] or state.countries.country_for(seed, 0, True)
        data["start_countries"] = [mine] + [state.countries.country_for(seed, s, True, (mine,)) for s in range(1, players)]
    env["reset_world_cache"]()
    env["begin_empire"](data, baseline, name)
    world = _world(data, env)
    # The same targets a real game of this size gets (they used to be easier here).
    targets = rules.game_targets(state.total_land(world), players, days, lands=lands, trial=lands, craft=lands, long_pace=lands)
    data["win_culture"], data["win_tiles"] = targets["renown"], targets["frontier"]
    data["empire"]["frontier_target"] = data["win_tiles"]

    data["rivals"] = [{
        "uid": data["uid"], "name": name, "slot": 0, "score": 0, "day": 1,
        "baseline": baseline, "dormant": False, "cities": [], "debug": False,
    }]
    data["claims"] = {}
    data["wonders_taken"] = {}
    data["sandbox_bots"] = {}
    data["empire"]["science_trial"] = True
    for slot in range(1, players):
        _add_ai_rival(data, env, world, slot)
    _sync_self_into_roster(data)
    env["log"](data, f"Sandbox started: {players} players, {map_w}x{map_h} map, "
                     f"{days} days. Nothing here reaches the server.")
    return f"Sandbox ready: {players} players on a {map_w}x{map_h} map."


_CURRENT_FRONTIER = ("sustainable_frontier", "territory_frontier", "survey_branch", "survey_before_carto",
                     "gold_land", "tile_production", "improvement_upgrades", "city_projects")


def upgrade_practice(data):
    """Practice games started before they had this version's rules get them
    now. Nothing in a practice game counts, so changing its rules is fine."""
    if not (data and data.get("practice") and data.get("empire")):
        return
    if all(data.get(flag) for flag in _CURRENT_FRONTIER):
        return
    empires = [data["empire"]] + list((data.get("sandbox_bots") or {}).values())
    for flag in _CURRENT_FRONTIER:
        data[flag] = True
        for e in empires:
            e[flag] = True
    for e in empires:
        e["frontier_target"] = e.get("frontier_target") or data.get("win_tiles")


def _add_rival(data, world, slot):
    starts = world["starts"]
    if slot >= len(starts):
        raise DebugError("No free start position left on this map.")
    q, r = starts[slot]
    uid = f"{RIVAL_PREFIX}{slot}"
    # Seeded from the sandbox so the same seed gives the same rivals every time.
    rrng = random.Random(f"{data.get('seed')}-{slot}")
    rival = {
        "uid": uid, "slot": slot,
        "name": state.countries.leader_of(state.countries.country_for(data.get("seed"), slot)),
        "score": 0, "day": data["empire"]["day"], "baseline": rrng.choice([60, 150, 300, 500]),
        "dormant": False, "debug": False,
        "cities": [{"name": state.countries.COUNTRIES[
                        state.countries.country_for(data.get("seed"), slot)][0],
                    "q": q, "r": r, "pop": 1}],
        # Each simulated rival goes for one victory at its own speed, roughly a
        # player reviewing at 0.7x to 1.3x their usual pace, and dabbles in the others.
        "wonders": [], "wonder_production": 0, "working": None, "victory_progress": 0.0,
        "science_progress": 0.0, "science": {"tech_fraction": 0.0, "unlocked": False,
                                               "project_progress": 0,
                                               "project_cost": rules.PROJECTS[rules.SCIENCE_PROJECT]["cost"]},
        "strength": round(rrng.uniform(0.7, 1.3), 2),
        "focus": rrng.choice(rules.VICTORIES),
        "culture": 0, "renown": 0, "land_tiles": 0, "outposts": [],
    }
    data["rivals"].append(rival)
    _claim(data, world, uid, q, r, 1)
    count_rival_land(data, world)
    return rival


# ---------------------------------------------------------------------------
# Sandbox opponents: the real computer players
# ---------------------------------------------------------------------------
#
# Sandbox rivals used to be a dice roll: cities appeared, land was claimed in
# rings for free, and nothing ever walked the map, so you never saw a scout or
# a settler and a Frontier rival won far faster than any real one. Now each is
# a full empire played by ai.Brain, the same code the server runs, kept level
# with your own reviews the way the server keeps its bots level with people.

def _ai_bots(data):
    return data.setdefault("sandbox_bots", {})


def _add_ai_rival(data, env, world, slot, strategy=None, level=None):
    starts = world["starts"]
    if slot >= len(starts):
        raise DebugError("No free start position left on this map.")
    q, r = starts[slot]
    uid = f"{RIVAL_PREFIX}{slot}"
    me = data["empire"]
    level = level if level in ai.LEVELS else SANDBOX_AI_LEVEL
    craft = bool(me.get("country_craft"))
    country = state.countries.country_for(data.get("seed"), slot, craft, (me["country"],) if craft else ())
    e = state.new_empire(uid, state.countries.leader_of(country), me["baseline"], (q, r))
    for flag in _GAME_FLAGS:
        if flag in me:
            e[flag] = me[flag]
    e["frontier_target"] = e.get("frontier_target") or data.get("win_tiles")
    e["day"] = me.get("day", 1)
    e["country"] = country
    e["country_kit"] = bool(me.get("country_kit"))
    e["long_pace"] = bool(me.get("long_pace"))
    state.begin_country(e)
    state.found_city(e, world, q, r)
    state.set_research(e, "pottery")
    # Frontier first: it is the one that settles and explores, so even a
    # two-player sandbox has settlers and scouts to watch.
    order = ("frontier", "renown", "science")
    strategy = strategy or order[(slot - 1) % len(order)]
    ai.seat(e, strategy, level)
    _ai_bots(data)[uid] = e
    data["rivals"] = [p for p in data.get("rivals") or [] if p["uid"] != uid]
    data["rivals"].append(_roster_row(e, world, slot, level))
    if data.get("empire"):
        state.note_rival_cities(data["empire"], data["rivals"])
    _record_ai_land(data, e, world)
    return e


def _roster_row(e, world, slot, level):
    """A sandbox opponent as the server's roster would show it (server._roster)."""
    pub = net.public_empire(e, world)
    return {
        "uid": e["uid"], "name": e["name"], "slot": slot, "score": e.get("score", 0),
        "day": e.get("day", 1), "baseline": e["baseline"], "dormant": False, "bot": level,
        "cities": [{"name": c.get("name"), "q": c.get("q"), "r": c.get("r"), "pop": c.get("pop"),
                    "worked": list(c.get("worked") or [])[:40], "walls": bool(c.get("walls"))}
                   for c in pub.get("cities") or []][:40],
        "culture": int(pub.get("culture") or 0), "renown": int(pub.get("renown") or 0),
        "outposts": list(pub.get("outposts") or []),
        "units": list(pub.get("units") or [])[:40],
        "fortified": list(pub.get("fortified") or [])[:60],
        "improvements": dict(pub.get("improvements") or {}),
        "chopped": list(pub.get("chopped") or []),
        "upgraded": list(pub.get("upgraded") or []),
        "repaired": dict(pub.get("repaired") or {}),
        "building_tiles": list(pub.get("building_tiles") or []),
        "building_kinds": dict(pub.get("building_kinds") or {}),
        "wonder_kinds": dict(pub.get("wonder_kinds") or {}),
        "wonder_tiles": list(pub.get("wonder_tiles") or [])[:12],
        "wonder_building": list(pub.get("wonder_building") or [])[:12],
        "land_tiles": int(pub.get("land_tiles") or 0),
        "frontier_land": pub.get("frontier_land"),
        "debug": False, "techs": len(pub.get("techs") or []),
        "wonders": list(dict.fromkeys(pub.get("wonders") or []))[:12],
        "wonder_production": int(pub.get("wonder_production") or 0),
        "victory_progress": float(pub.get("victory_progress") or 0),
        "working": pub.get("working"),
        "science_progress": float(pub.get("science_progress") or 0),
        "science": pub.get("science") or {},
        "frontier_provinces": int(pub.get("frontier_provinces") or 0),
        "frontier_ready": bool(pub.get("frontier_ready", True)),
    }


def _record_ai_land(data, e, world):
    """Write an opponent's land into the sandbox's claims, as the server records
    a player's claimed tiles, so your map and everyone else's agree."""
    uid = e["uid"]
    claims = data.setdefault("claims", {})
    times = data.setdefault("claim_times", {})
    day = (data.get("empire") or {}).get("day", 1)
    held = {k for k, t in world["tiles"].items() if t.get("owner") == uid}
    for k in [k for k, v in claims.items() if v == uid and k not in held]:
        del claims[k]
    for k in held:
        if claims.get(k) != uid:
            claims[k] = uid
            times[k] = day


PRACTICE_WAIT = 0.7         # how near a win the practice game's computer player gets


def step_ai_rivals(data, env, extra_days=0):
    """Bring every sandbox opponent level with you. Safe to call often.

    A day you have finished is played to the end: each opponent's whole day (its
    level's share of its usual reviews), whatever you did. Today is played up to
    the share of your usual reviews you have done so far.

    extra_days: the Simulate rivals button. Each opponent also plays that many
    whole days at its usual pace, running ahead of you; an opponent that is
    ahead waits for your days to catch up before it plays again.
    """
    bots = data.get("sandbox_bots") or {}
    me = data.get("empire")
    if not bots or not me or data.get("status") != "active":
        return []
    if data.get("practice") and any(v >= PRACTICE_WAIT for r in env["standings"](data) if not r.get("you")
                                    for v in (r.get("victories") or {}).values()):
        return []                       # close behind you, but it never ends your lesson
    world = env["get_world"](data)
    paces = data.setdefault("sandbox_paces", {})
    base = float(max(me.get("baseline", 1), 1))
    today = me.get("day", 1)
    paces[str(today)] = max(paces.get(str(today), 0.0), me.get("reviews_today", 0) / base)
    if isinstance(me.get("last_day_pace"), (int, float)) and today > 1:
        paces[str(today - 1)] = me["last_day_pace"]
    targets = {"science": 1, "renown": data.get("win_culture"), "frontier": data.get("win_tiles")}
    firsts = data.setdefault("wonders_taken", {})
    taken_villages = data.setdefault("villages_taken", {})
    msgs = []
    _prune_pillages(data)
    names = {p["uid"]: p.get("name") for p in data.get("rivals") or []}
    names[data.get("uid")] = me.get("name")
    for uid in sorted(bots):
        e = state.migrate_empire(bots[uid])
        bots[uid] = e
        if e.get("day", 1) > today and not extra_days:
            continue                      # simulated ahead of you: wait for your days
        level = (e.get("ai") or {}).get("level") or SANDBOX_AI_LEVEL
        others = [ai.public_player(me, world)] + [ai.public_player(o, world)
                                                  for ou, o in sorted(bots.items()) if ou != uid]

        def confirm(k, info, uid=uid):
            # The same outcome the server gives a tile request: yours if legal.
            if info.get("from") == data.get("uid"):
                (data.get("world_deltas") or {}).pop(k, None)
                data.setdefault("_lost_tiles", []).append(k)
            data.setdefault("claims", {})[k] = uid
            data.setdefault("claim_times", {})[k] = me.get("day", 1)
            return True

        e["rival_wonders"] = sorted(w for w, owner in firsts.items() if owner != uid)
        state.drop_lost_outposts(e, world)
        for c in e["cities"]:
            state.reassign_worked(e, world, c)
        state.feel_pillages(e, world, data.get("pillages"), names)
        view = ai.View(world, others, targets, fresh=env["fresh_claims"](data),
                       firsts=firsts, confirm=confirm, spy=lambda _uid, _trail=None, *_mission: False,
                       pillage=lambda req, uid=uid: book_pillage(data, uid, req))
        brain = ai.brain_for(e, level)
        while e["day"] < today:
            quota = ai.daily_reviews(e, level, 1.0)     # a finished day: the bot's whole day
            ai.play_reviews(brain, view, quota)
            ai.end_day(brain, view)
            e.pop("released_today", None)
        if extra_days:
            for _ in range(extra_days):
                ai.play_reviews(brain, view, ai.daily_reviews(e, level, 1.0))
                ai.end_day(brain, view)
                e.pop("released_today", None)
        elif e["day"] == today:
            ai.play_reviews(brain, view, ai.daily_reviews(e, level, paces.get(str(today), 0.0)))
        for a in e.pop("village_arrivals", None) or []:
            if a["key"] not in taken_villages:
                taken_villages[a["key"]] = uid
                state.grant_village(e, world, a["key"], a.get("unit"))
        state.discover_natural_wonders(e, world)
        e.pop("popups", None)
        e.pop("eruption_notes", None)
        e["score"] = state.compute_score(e)
        for w in e.get("wonders") or []:
            firsts.setdefault(w, uid)
        _record_ai_land(data, e, world)
        slot = next((p.get("slot") for p in data.get("rivals") or [] if p["uid"] == uid), 0)
        row = _roster_row(e, world, slot, level)
        data["rivals"] = [row if p["uid"] == uid else p for p in data.get("rivals") or []]
    if me:
        state.note_rival_cities(me, data.get("rivals") or [])
    _sandbox_captures(data, env, bots, me)
    msgs.extend(state.feel_pillages(me, world, data.get("pillages"), names))
    lost = data.pop("_lost_tiles", None)
    if lost:
        for c in me.get("cities", []):
            state.reassign_worked(me, world, c)
        if state.drop_lost_outposts(me, world):
            msgs.append("A rival took the tile under one of your outposts, so it's gone.")
        msgs.append(f"A rival took {len(lost)} of your tile{'s' if len(lost) != 1 else ''}.")
    return msgs


def book_pillage(data, uid, req):
    """A pillage in a sandbox: everyone is in the one save, so it stands at once
    (online the server checks it, then lists it for everyone)."""
    pills = data.setdefault("pillages", [])
    n = data["pillage_seq"] = int(data.get("pillage_seq") or 0) + 1
    pills.append({"id": "s%d" % n, "key": req["key"], "by": uid, "to": req["to"]})
    return True


def spy_results(data, world):
    """What the Spies that have arrived do in a sandbox, by the server's rules
    (server._take_mission): the rival feels it at once, and the answer comes back
    in the server's shape."""
    out, bots, me = [], data.get("sandbox_bots") or {}, data["empire"]
    works = state.works_game(me)
    for uid in sorted(data.get("pending_spies") or {}):
        e, m = bots.get(uid), (data.get("pending_spy_missions") or {}).get(uid) or {}
        row = next((p for p in data.get("rivals") or [] if p["uid"] == uid), {})
        target = next((t for t in state.spy_targets(row, works)
                       if t["mission"] == m.get("mission") and t["site"] == m.get("site")), None)
        if not e or not target:
            out.append({"to": uid, "ok": False, "reason": "no_target"})
            continue
        n = data["spy_seq"] = int(data.get("spy_seq") or 0) + 1
        op, res, city = {"id": "s%d" % n, "from": data["uid"]}, {"to": uid, "ok": True}, target["city"]
        if (target["bureau"] and "pentagon" not in (me.get("wonders") or [])
                and random.random() < rules.SPY_BUREAU_CATCH):
            out.append({"to": uid, "ok": False, "reason": "caught", "city": city})
            continue
        if m["mission"] == "revolt":
            tiles = state.revolt_tiles([k for k, t in world["tiles"].items() if t.get("owner") == uid], row, city)
            op.update(kind="revolt", tech="%s|%s" % (city or "", ";".join(tiles)))
            broken = state.revolt_damage_sites(row, city, {p["key"] for p in data.get("pillages") or []})
            for k in broken:
                book_pillage(data, data["uid"], {"key": k, "to": uid})
            res.update(kind="revolt", city=city, tiles=len(tiles), buildings=len(broken))
        elif m["mission"] == "work":
            work = state.work_to_steal(state.public_works(e), row.get("cities"), target["kind"], city)
            if not work:
                out.append({"to": uid, "ok": False, "reason": "empty", "city": city, "kind": target["kind"]})
                continue
            op.update(kind="work", tech=work["id"])
            res.update(kind="work", work=work)
        else:
            techs = list(e["techs"]["researched"])
            op["kind"] = "trial" if rules.SCIENCE_FINAL_TECH in techs else "surcharge"
            res.update(kind=op["kind"], their_techs=techs)
        state.apply_spy_ops(e, [op], world)
        _record_ai_land(data, e, world)
        out.append(res)
    return out


def _prune_pillages(data):
    """Drop pillages someone has repaired (the server does this online)."""
    mended = set()
    for e in [data.get("empire") or {}] + list((data.get("sandbox_bots") or {}).values()):
        mended.update(str(m) for m in e.get("mended") or ())
    if mended:
        data["pillages"] = [p for p in data.get("pillages") or [] if str(p.get("id")) not in mended]


def _sandbox_captures(data, env, bots, me):
    """Warriors take units in reach, yours and the opponents' alike (online the
    server passes these on; here everyone is in the one save)."""
    people = {data["uid"]: me, **bots}

    def row(e):
        return {"uid": e["uid"], "name": e.get("name"), "units": state.public_units(e)}

    for uid, e in sorted(people.items()):
        taken, lines = state.capture_units(e, [row(o) for ou, o in sorted(people.items()) if ou != uid])
        if not taken:
            continue
        if uid == data["uid"]:
            for m in lines:
                env["log"](data, m)
        for victim in {t["uid"] for t in taken}:
            msgs = state.lose_captured(people[victim], taken)
            if victim == data["uid"]:
                for m in msgs:
                    env["log"](data, m)


def count_rival_land(data, world):
    counts = {}
    for k, uid in (data.get("claims") or {}).items():
        t = world["tiles"].get(k)
        if t is not None and rules.is_land(t["terrain"]):
            counts[uid] = counts.get(uid, 0) + 1
    for rv in _sim_rivals(data):
        rv["land_tiles"] = counts.get(rv["uid"], 0)


def _claim(data, world, uid, q, r, radius):
    """Give a rival the unowned tiles around a point."""
    claims = data.setdefault("claims", {})
    taken = 0
    day = (data.get("empire") or {}).get("day", 1)
    for tq, tr in mapgen.workable_tiles(q, r, radius):
        k = mapgen.key(tq, tr)
        t = world["tiles"].get(k)
        if t is None or k in claims or t.get("owner") == data["uid"] or t.get("zoc") not in (None, uid):
            continue
        claims[k] = uid
        data.setdefault("claim_times", {})[k] = day
        taken += 1
    return taken


def _sync_self_into_roster(data):
    empire = data.get("empire") or {}
    for p in data.get("rivals") or []:
        if p["uid"] == data.get("uid"):
            p.update({"score": empire.get("score", 0), "day": empire.get("day", 1),
                      "cities": [{"name": c["name"], "q": c["q"], "r": c["r"], "pop": c["pop"]}
                                 for c in empire.get("cities", [])]})


def _sim_rivals(data):
    """The old dice-roll rivals (sandboxes made before the real computer players)."""
    bots = data.get("sandbox_bots") or {}
    return [p for p in data.get("rivals") or []
            if p["uid"].startswith(RIVAL_PREFIX) and p["uid"] not in bots]


def add_rival(data, env, args):
    _empire(data)
    if not data.get("sandbox"):
        raise DebugError("Simulated rivals only work in a sandbox game.")
    world = _world(data, env)
    used = {p["slot"] for p in data.get("rivals") or []}
    slot = next((s for s in range(len(world["starts"])) if s not in used), None)
    if slot is None:
        raise DebugError("The map has no free start positions. Start a bigger sandbox.")
    rival = _add_ai_rival(data, env, world, slot)
    return f"Added {rival['name']} ({rival['ai']['strategy']})."


def rival_turns(data, env, args):
    """Move every simulated rival forward: growth, land, new cities, culture, wonders."""
    _empire(data)
    world = _world(data, env)
    days = _num(args, "days", 1, 1, 30, int)
    rng = random.Random(args.get("seed"))
    rivals = _sim_rivals(data)
    if not rivals and data.get("sandbox_bots"):
        data["rival_days_simulated"] = data.get("rival_days_simulated", 0) + days
        step_ai_rivals(data, env)                      # level with you first
        for m in step_ai_rivals(data, env, extra_days=days):
            env["log"](data, m)
        env["log"](data, f"Rivals played {days} day{'s' if days != 1 else ''} ahead (debug).")
        if env["check_victory"](data) or data.get("status") == "finished":
            winner = next((p["name"] for p in data.get("rivals") or []
                           if p["uid"] == data.get("winner")), "Someone")
            return f"{winner} won the game."
        ahead = max(e.get("day", 1) for e in data["sandbox_bots"].values())
        return (f"Rivals played {days} day{'s' if days != 1 else ''}; they're on day {ahead}. "
                f"They wait until your days catch up.")
    if not rivals:
        raise DebugError("There are no simulated rivals. Start a sandbox first.")
    for _ in range(days):
        for rv in rivals:
            if rv.get("dormant"):
                continue
            focus = rv.get("focus") or "science"
            rv["score"] += rng.randint(40, 90)
            rv["day"] = rv.get("day", 1) + 1
            wide = focus == "frontier"
            for c in rv["cities"]:
                if rng.random() < 0.6:
                    c["pop"] += 1
                _claim(data, world, rv["uid"], c["q"], c["r"],
                       min(3, (2 if wide else 1) + c["pop"] // 3))
            if len(rv["cities"]) < (8 if wide else 5) and rng.random() < (0.6 if wide else 0.35):
                spot = _rival_city_spot(data, world, rv, rng)
                if spot:
                    rv["cities"].append({"name": f"{rv['name']} {len(rv['cities']) + 1}",
                                         "q": spot[0], "r": spot[1], "pop": 1})
                    _claim(data, world, rv["uid"], spot[0], spot[1], 1)
                    env["log"](data, f"{rv['name']} founded a new city.")
            # Culture climbs like a player's culture buildings do, faster when it's the goal.
            # Renown is the part that comes from culture buildings and wonders.
            day = rv["day"]
            strength = rv.get("strength", 1.0) * rng.uniform(0.85, 1.15)
            rv["culture"] = round(rv.get("culture", 0) + strength * (25 + 8 * day)
                                  * (1.0 if focus == "renown" else 0.35))
            rv["renown"] = round(rv.get("renown", 0) + strength * (6 + 6 * day)
                                 * (1.0 if focus == "renown" else 0.3)
                                 + rules.WONDER_CULTURE_PER_DAY * len(rv.get("wonders") or []))
            gain = strength * ((1.0 / max(3, data.get("target_days") or 7))
                               if focus == "science" else 0.035)
            rv["science_progress"] = min(1.0, rv.get("science_progress", 0.0) + gain)
            frac = rv["science_progress"]
            mission_cost = rules.PROJECTS[rules.SCIENCE_PROJECT]["cost"]
            rv["science"] = {"tech_fraction": min(1.0, frac / rules.SCIENCE_TECH_WEIGHT),
                             "unlocked": frac >= rules.SCIENCE_TECH_WEIGHT,
                             "project_progress": round(max(0.0, frac - rules.SCIENCE_TECH_WEIGHT)
                                                       / (1.0 - rules.SCIENCE_TECH_WEIGHT) * mission_cost),
                             "project_cost": mission_cost, "complete": frac >= 1.0}
            if focus != "frontier":
                _rival_plant_outpost(data, env, world, rv, rng)
            if wide:
                _rival_take_tiles(data, env, world, rv, rng)
            _rival_build_wonders(data, env, rv, rng, 1.0 if focus == "wonders" else 0.4)
        count_rival_land(data, world)
        if env["check_victory"](data) or data.get("status") == "finished":
            winner = next((p["name"] for p in data.get("rivals") or []
                           if p["uid"] == data.get("winner")), "Someone")
            return f"{winner} won the game."
    return f"Simulated {days} day(s) for {len(rivals)} rival(s)."


def _rival_plant_outpost(data, env, world, rv, rng):
    """A rival who isn't going for land plants outposts in front of your border once
    you're halfway to the Frontier Victory."""
    rows = env["standings"](data)
    me = next((r for r in rows if r["you"]), None)
    if not me or (me.get("victories") or {}).get("frontier", 0) < 0.5 or rng.random() > 0.4:
        return False
    outposts = rv.setdefault("outposts", [])
    if rules.OUTPOST_MAX is not None and len(outposts) >= rules.OUTPOST_MAX:
        return False
    empire, uid = data["empire"], data["uid"]
    claims = data.setdefault("claims", {})
    options = []
    for k, t in world["tiles"].items():
        if t.get("owner") or k in claims or not rules.is_land(t["terrain"]) or t.get("zoc"):
            continue
        q, r = mapgen.unkey(k)
        if not any((world["tiles"].get(mapgen.key(*nb)) or {}).get("owner") == uid for nb in mapgen.neighbors(q, r)):
            continue
        if any(mapgen.distance((q, r), (c["q"], c["r"])) < rules.OUTPOST_CITY_GAP for c in empire["cities"]):
            continue
        options.append((q, r))
    if not options:
        return False
    q, r = rng.choice(options)
    outposts.append({"q": q, "r": r})
    claims[mapgen.key(q, r)] = rv["uid"]
    data.setdefault("claim_times", {})[mapgen.key(q, r)] = empire.get("day", 1)
    env["log"](data, f"{rv['name']} planted an outpost at the edge of your land.")
    return True


def _rival_take_tiles(data, env, world, rv, rng):
    """A Frontier rival takes up to two of your unprotected border tiles a day."""
    empire = data["empire"]
    me = data["uid"]
    claims = data.setdefault("claims", {})
    day = empire.get("day", 1)
    guards = state.public_cities(empire)
    fortified = set(empire.get("fortified") or [])
    built, building = state.wonder_tiles(empire)
    fresh = {k for k, d in (data.get("claim_times") or {}).items() if d >= day}
    options = []
    for k, t in world["tiles"].items():
        if t.get("owner") != me or k in fresh or state.guard_reason(guards, k, fortified, built, building):
            continue
        q, r = mapgen.unkey(k)
        if not any(claims.get(mapgen.key(*nb)) == rv["uid"] for nb in mapgen.neighbors(q, r)):
            continue
        if any(mapgen.distance((q, r), (c["q"], c["r"])) <= rules.CLAIM_RADIUS for c in rv["cities"]):
            options.append(k)
    rng.shuffle(options)
    took = options[:rng.randint(0, 2)]
    for k in took:
        claims[k] = rv["uid"]
        data.setdefault("claim_times", {})[k] = day
        world["tiles"][k]["owner"] = rv["uid"]
        (data.get("world_deltas") or {}).pop(k, None)
    if took:
        for c in empire.get("cities", []):
            state.reassign_worked(empire, world, c)
        if state.drop_lost_outposts(empire, world):
            env["log"](data, f"{rv['name']} took the tile under one of your outposts, so it's gone.")
        env["log"](data, f"{rv['name']} took {len(took)} of your tile{'s' if len(took) != 1 else ''} "
                         f"with culture.")
    return len(took)


def _rival_build_wonders(data, env, rv, rng, effort=1.0):
    """One day of wonder production for a simulated rival, using the real costs."""
    taken = data.setdefault("wonders_taken", {})
    target = rules.WONDER_VICTORY_COUNT
    fake = {"target_days": data.get("target_days"), "wonders": rv.setdefault("wonders", []),
            "rival_wonders": [w for w, uid in taken.items() if uid != rv["uid"]]}
    budget = effort * rng.uniform(0.8, 1.2) * rv.get("strength", 1.0) * (80 + 10 * len(rv["cities"]))
    while budget > 0 and len(rv["wonders"]) < target:
        if not rv.get("working"):
            left = [w for w in rules.WONDERS if w not in rv["wonders"]
                    and (not data.get("unique_wonders") or w not in taken)]
            if not left:
                break
            w = rng.choice(left)
            rv["working"] = {"id": w, "progress": 0, "cost": state.item_cost(fake, "wonder", w),
                             "city": rv["cities"][0]["name"]}
        job = rv["working"]
        spend = min(budget, job["cost"] - job["progress"])
        job["progress"] += spend
        rv["wonder_production"] = rv.get("wonder_production", 0) + spend
        budget -= spend
        if job["progress"] >= job["cost"] - 1e-6:
            rv["wonders"].append(job["id"])
            first = taken.setdefault(job["id"], rv["uid"]) == rv["uid"]
            env["log"](data, f"{rv['name']} finished the {rules.WONDERS[job['id']]['name']}"
                             f"{'' if first else ' (a copy)'}. "
                             f"That's {len(rv['wonders'])} of {target}.")
            rv["working"] = None
    best = (rv["working"]["progress"] / rv["working"]["cost"]) if rv.get("working") else 0.0
    rv["victory_progress"] = min(float(target), len(rv["wonders"]) + min(best, 0.99))


def _rival_city_spot(data, world, rival, rng):
    home = rival["cities"][0]
    claims = data.get("claims") or {}
    options = []
    for tq, tr in mapgen.workable_tiles(home["q"], home["r"], 7):
        k = mapgen.key(tq, tr)
        t = world["tiles"].get(k)
        if (t is None or not rules.TERRAIN[t["terrain"]]["settle"] or t.get("owner")
                or claims.get(k) not in (None, rival["uid"])):
            continue
        if all(mapgen.distance((tq, tr), (c["q"], c["r"])) >= 4 for c in rival["cities"]):
            options.append((tq, tr))
    return rng.choice(options) if options else None


def rival_set(data, env, args):
    _empire(data)
    uid = args.get("uid")
    rv = next((p for p in data.get("rivals") or [] if p["uid"] == uid), None)
    if rv is None or uid == data.get("uid"):
        raise DebugError("Pick a rival.")
    if not data.get("sandbox"):
        raise DebugError("Rivals in an online game come from the server.")
    if "score" in args and args["score"] not in (None, ""):
        rv["score"] = _num(args, "score", rv["score"], 0, 10 ** 6, int)
    if args.get("toggle_dormant"):
        rv["dormant"] = not rv.get("dormant")
    if args.get("wonder"):
        w = args["wonder"]
        if w not in rules.WONDERS:
            raise DebugError("Unknown wonder.")
        if w not in rv.setdefault("wonders", []):
            rv["wonders"].append(w)
            if (rv.get("working") or {}).get("id") == w:
                rv["working"] = None
        data.setdefault("wonders_taken", {}).setdefault(w, uid)
        rv["victory_progress"] = float(min(rules.WONDER_VICTORY_COUNT, len(rv["wonders"])))
    if args.get("culture") not in (None, ""):
        rv["culture"] = _num(args, "culture", rv.get("culture", 0), 0, 10 ** 6, int)
    if args.get("renown") not in (None, ""):
        rv["renown"] = _num(args, "renown", rv.get("renown", 0), 0, 10 ** 6, int)
    if args.get("focus") in rules.VICTORIES:
        rv["focus"] = args["focus"]
    if args.get("claim"):
        world = _world(data, env)
        t = _tile(world, args)
        _claim(data, world, uid, t["q"], t["r"], _num(args, "radius", 1, 0, 5, int))
        count_rival_land(data, world)
    env["check_victory"](data)
    return f"Updated {rv['name']}."


# ---------------------------------------------------------------------------
# Reviews and time
# ---------------------------------------------------------------------------

def _synthetic(rng, young, correct, relearn, fast, cram):
    """One fake revlog-shaped review: (last_ivl, ivl, ease, time_ms, type)."""
    ease = 3 if rng.random() < correct else 1
    time_ms = 800 if rng.random() < fast else rng.randint(3000, 15000)
    if rng.random() < cram:
        return 30, 45, ease, time_ms, 3
    if rng.random() < relearn:
        return -600, (1 if ease > 1 else -600), ease, time_ms, 2
    if rng.random() < young:
        last = rng.randint(1, rules.MATURE_IVL - 1)
    else:
        last = rng.randint(rules.MATURE_IVL, 240)
    ivl = 1 if ease == 1 else int(last * 2.5) + 1
    return last, ivl, ease, time_ms, 1


def reviews(data, env, args):
    """Run fake reviews through exactly the same scoring as real ones."""
    empire = _empire(data)
    world = _world(data, env)
    n = _num(args, "n", empire["baseline"], 1, 20000, int)
    rng = random.Random(args.get("seed"))
    mix = (_frac(args, "young", 0.3), _frac(args, "correct", 0.9),
           _frac(args, "relearn", 0.05), _frac(args, "fast", 0.0), _frac(args, "cram", 0.0))

    before = dict(empire.get("today") or {})
    reviews_before = empire.get("reviews_today", 0)
    eurekas_before = set(empire.get("eurekas") or [])
    msgs = []
    for _ in range(n):
        last, ivl, ease, time_ms, rtype = _synthetic(rng, *mix)
        y = yields.review_yield(last, ivl, ease, time_ms, rtype, empire["baseline"],
                                empire.get("reviews_today", 0), state.review_effects(empire, world))
        if any(y.values()):
            state.note_answer(empire, last, ease, rtype)
            msgs.extend(state.count_review(empire, world, y))
            env["track_session"](empire, ease, rtype)
    env["check_eurekas"](data, empire)
    msgs.extend(step_ai_rivals(data, env))
    for m in msgs:
        env["log"](data, m)
    env["check_victory"](data)

    after = empire.get("today") or {}
    gained = {k: round(after.get(k, 0) - before.get(k, 0), 1) for k in after}
    counted = empire.get("reviews_today", 0) - reviews_before
    new_eurekas = sorted(set(empire.get("eurekas") or []) - eurekas_before)
    return (f"{n} fake reviews, {counted} counted. Gained "
            + ", ".join(f"{v:g} {k}" for k, v in gained.items() if v)
            + (f". Insights: {', '.join(new_eurekas)}" if new_eurekas else "") + ".")


def end_day(data, env, args):
    """Close the day now, as if Anki's day had changed."""
    empire = _empire(data)
    world = _world(data, env)
    if args.get("streak") not in (None, ""):
        # the streak in this game, before today's reviews are counted
        empire["streak"] = _num(args, "streak", 0, 0, 3650, int)
    msgs = state.rollover(empire, world, land_target=data.get("win_tiles"),
                          keep_tiles=data.get("pending_tiles") or {})
    env["record_released"](data)
    env["log"](data, env["texts"].t("game.day_started", day=empire["day"]) + ("" if data.get("practice") else " (debug)"))
    for m in msgs:
        env["log"](data, m)
    if data.get("sandbox") and args.get("rivals", True) and data.get("status") == "active":
        if _sim_rivals(data):
            rival_turns(data, env, {"days": 1, "seed": args.get("seed")})
        for m in step_ai_rivals(data, env):
            env["log"](data, m)
    if (not env["check_victory"](data) and data.get("status") == "active" and not data.get("practice")
            and empire["day"] > data.get("target_days", rules.TARGET_GAME_DAYS)):
        rows = env["standings"](data)
        env["finish_game"](data, rows[0]["uid"] if rows else data.get("uid"), "time")
    return f"Now day {empire['day']}."


def skip_days(data, env, args):
    """Several whole days: reviews (optional), then the rollover, repeated."""
    empire = _empire(data)
    days = _num(args, "days", 1, 1, 60, int)
    per_day = _num(args, "reviews_per_day", empire["baseline"], 0, 20000, int)
    for i in range(days):
        if data.get("status") == "finished":
            break
        if per_day:
            reviews(data, env, dict(args, n=per_day,
                                    seed=None if args.get("seed") is None else args["seed"] + i))
        end_day(data, env, dict(args, seed=None if args.get("seed") is None else args["seed"] + i))
    return f"Skipped ahead to day {empire['day']}."


def set_game(data, env, args):
    empire = _empire(data)
    if args.get("day") not in (None, ""):
        empire["day"] = _num(args, "day", empire["day"], 1, 1000, int)
    if args.get("target_days") not in (None, ""):
        data["target_days"] = _num(args, "target_days", data.get("target_days", 7), 1, 1000, int)
    if args.get("status") == "finished" and data.get("status") != "finished":
        rows = env["standings"](data)
        env["finish_game"](data, rows[0]["uid"] if rows else data.get("uid"), "time")
    elif args.get("status") == "active":
        rows = env["standings"](data)
        done = [r for r in rows if max((r.get("victories") or {}).values() or [0]) >= 1.0 - 1e-9]
        if done:
            raise DebugError(f"{done[0]['name']} has already reached a victory, so the game "
                             f"would end again straight away. Start a new sandbox.")
        data["status"] = "active"
        data.pop("winner", None)
        data.pop("win_reason", None)
    if args.get("baseline") not in (None, ""):
        empire["baseline"] = _num(args, "baseline", empire["baseline"],
                                  rules.BASELINE_FLOOR, 5000, int)
    if args.get("reviews_today") not in (None, ""):
        empire["reviews_today"] = _num(args, "reviews_today", 0, 0, 100000, int)
    return (f"Day {empire['day']} of {data.get('target_days')}, {data.get('status')}, "
            f"usual reviews {empire['baseline']}.")


# ---------------------------------------------------------------------------
# Resources, cities, building
# ---------------------------------------------------------------------------

def add_resources(data, env, args):
    empire = _empire(data)
    res = empire["resources"]
    for k in ("gold", "culture"):
        res[k] = max(0.0, res.get(k, 0.0) + _num(args, k, 0))
    empire["renown"] = max(0.0, empire.get("renown", 0.0) + _num(args, "renown", 0))
    msgs = []
    sci = _num(args, "science", 0)
    if sci:
        msgs = state.apply_science(empire, res.get("science", 0.0) + sci)
        for m in msgs:
            env["log"](data, m)
    return "Resources updated" + (f"; {len(msgs)} tech(s) finished." if msgs else ".")


def city_set(data, env, args):
    empire = _empire(data)
    world = _world(data, env)
    city = _city(empire, args.get("city_id"))
    if args.get("pop") not in (None, ""):
        city["pop"] = _num(args, "pop", city["pop"], 1, 60, int)
        state.claim_tiles(empire, world, city, radius=min(2, 1 + city["pop"] // 4))
        state.reassign_worked(empire, world, city)
    if args.get("food") not in (None, ""):
        city["food_stored"] = _num(args, "food", 0, 0, 10 ** 6)
    if args.get("prod") not in (None, ""):
        city["prod_stored"] = _num(args, "prod", 0, 0, 10 ** 6)
    msgs = state.advance_queue(empire, world, city, city.get("prod_stored", 0.0))
    msgs += state._check_growth(empire, world, city)
    for m in msgs:
        env["log"](data, m)
    return f"{city['name']}: size {city['pop']}."


def finish_builds(data, env, args):
    """Complete the first item on every city's build list."""
    empire = _empire(data)
    world = _world(data, env)
    done = []
    for city in empire.get("cities", []):
        queue = [q for q in city["queue"] if q["kind"] != "project"]
        if not queue:
            continue
        entry = queue[0]
        city["queue"].remove(entry)
        done.append(state._complete(empire, world, city, entry))
    for m in done:
        env["log"](data, m)
    return f"Finished {len(done)} item(s)." if done else "Nothing was being built."


def grant_item(data, env, args):
    """Put a building, wonder or unit in a city directly, ignoring tech and cost."""
    empire = _empire(data)
    world = _world(data, env)
    city = _city(empire, args.get("city_id"))
    kind, item = args.get("kind"), args.get("id")
    table = {"building": rules.BUILDINGS, "wonder": rules.WONDERS, "unit": rules.UNITS}.get(kind)
    if not table or item not in table:
        raise DebugError("Pick something to add.")
    if kind == "building" and item in city.get("buildings", []) and not state.repeatable(item):
        raise DebugError("That city already has it.")
    if kind == "wonder" and item in empire.get("wonders", []):
        raise DebugError("You already have that wonder.")
    msg = state._complete(empire, world, city, {"kind": kind, "id": item})
    env["log"](data, msg)
    return msg


def found_city_anywhere(data, env, args):
    empire = _empire(data)
    world = _world(data, env)
    t = _tile(world, args)
    if any((c["q"], c["r"]) == (t["q"], t["r"]) for c in empire["cities"]):
        raise DebugError("There is already a city there.")
    city = {
        "id": uuid.uuid4().hex[:8], "name": args.get("name") or f"City {len(empire['cities']) + 1}",
        "q": t["q"], "r": t["r"], "pop": 1, "food_stored": 0.0, "prod_stored": 0.0,
        "buildings": [], "queue": [], "shelved": {}, "worked": [],
    }
    empire["cities"].append(city)
    data.get("claims", {}).pop(mapgen.key(t["q"], t["r"]), None)
    t["owner"] = empire["uid"]
    state.claim_tiles(empire, world, city)
    state.reassign_worked(empire, world, city)
    return f"Founded {city['name']} at {t['q']},{t['r']} (rules ignored)."


# ---------------------------------------------------------------------------
# Research
# ---------------------------------------------------------------------------

def research(data, env, args):
    empire = _empire(data)
    tech = empire["techs"]
    op = args.get("what")
    if op == "grant":
        tid = args.get("id")
        if tid not in rules.TECHS:
            raise DebugError("Pick a tech.")
        for t in state.tech_path(empire, tid):
            if t not in tech["researched"]:
                tech["researched"].append(t)
                tech.setdefault("banked", {}).pop(t, None)
        if tech.get("current") in tech["researched"]:
            tech["current"], tech["progress"] = None, 0.0
        if tech.get("target") in tech["researched"]:
            tech["target"] = None
        if not tech.get("current"):
            nxt = state.available_techs(empire)
            tech["current"] = min(nxt, key=lambda t: rules.TECHS[t]["cost"]) if nxt else None
        return f"Researched {rules.TECHS[tid]['name']} and everything before it."
    if op == "all":
        tech["researched"] = list(rules.TECHS)
        tech.update(current=None, progress=0.0, target=None, banked={})
        return "Researched every tech."
    if op == "reset":
        tech.update(researched=[], current="pottery", progress=0.0, target=None, banked={})
        return "Research reset."
    if op == "eureka":
        eid = args.get("id")
        valid = {s["eureka"]["id"] for s in rules.TECHS.values() if s.get("eureka")}
        if eid not in valid:
            raise DebugError("Pick an Insight.")
        msg = state.grant_eureka(empire, eid)
        return msg or "You already had that Insight."
    if op == "all_eurekas":
        for s in rules.TECHS.values():
            if s.get("eureka"):
                state.grant_eureka(empire, s["eureka"]["id"])
        return "Granted every Insight."
    if op == "clear_eurekas":
        empire["eurekas"] = []
        return "Insights cleared."
    raise DebugError("Unknown research action.")


# ---------------------------------------------------------------------------
# Units and the map
# ---------------------------------------------------------------------------

def spawn_unit(data, env, args):
    empire = _empire(data)
    world = _world(data, env)
    utype = args.get("type")
    if utype not in rules.UNITS:
        raise DebugError("Pick a unit type.")
    t = _tile(world, args, required=False)
    if t is None:
        cap = _city(empire, None)
        q, r = cap["q"], cap["r"]
    else:
        q, r = t["q"], t["r"]
    spec = rules.UNITS[utype]
    unit = {"id": uuid.uuid4().hex[:8], "type": utype, "q": q, "r": r,
            "moves_left": 0, "goal": None, "auto": spec["role"] == "explore"}
    if "charges" in spec:
        unit["charges"] = spec["charges"]
    if "lifetime_steps" in spec:
        unit["steps_left"] = state.unit_lifetime(empire, utype)
    empire.setdefault("units", []).append(unit)
    state.reveal(empire, q, r, spec["sight"])
    return f"Spawned a {spec['name']} at {q},{r}."


def units(data, env, args):
    empire = _empire(data)
    world = _world(data, env)
    op = args.get("what")
    if op == "steps":
        n = _num(args, "n", 10, 0, 1000, int)
        for u in empire.get("units", []):
            u["moves_left"] = u.get("moves_left", 0) + n   # ignores the storage cap on purpose
        msgs = state.advance_units(empire, world)
        for m in msgs:
            env["log"](data, m)
        return f"Gave every unit {n} steps."
    if op == "teleport":
        u = state.find_unit(empire, args.get("unit_id"))
        if not u:
            raise DebugError("Select a unit first.")
        t = _tile(world, args)
        u["q"], u["r"], u["goal"] = t["q"], t["r"], None
        state.reveal(empire, t["q"], t["r"], rules.UNITS[u["type"]]["sight"])
        return f"Moved the {rules.UNITS[u['type']]['name']} to {t['q']},{t['r']}."
    if op == "remove":
        before = len(empire.get("units", []))
        empire["units"] = [u for u in empire.get("units", []) if u["id"] != args.get("unit_id")]
        return "Unit removed." if len(empire["units"]) < before else "Select a unit first."
    raise DebugError("Unknown unit action.")


def fog(data, env, args):
    empire = _empire(data)
    world = _world(data, env)
    if args.get("what") == "reveal":
        empire["explored"] = sorted(world["tiles"])
        return "Revealed the whole map."
    explored = set()
    for c in empire.get("cities", []):
        explored.update(mapgen.key(*t) for t in mapgen.workable_tiles(c["q"], c["r"], 3))
    for u in empire.get("units", []):
        explored.update(mapgen.key(*t) for t in
                        mapgen.workable_tiles(u["q"], u["r"], rules.UNITS[u["type"]]["sight"]))
    empire["explored"] = sorted(explored)
    return "Fog put back, except around your cities and units."


def claim_for_me(data, env, args):
    empire = _empire(data)
    world = _world(data, env)
    t = _tile(world, args)
    radius = _num(args, "radius", 1, 0, 5, int)
    n = 0
    for tq, tr in mapgen.workable_tiles(t["q"], t["r"], radius):
        k = mapgen.key(tq, tr)
        tile = world["tiles"].get(k)
        if tile is None:
            continue
        data.get("claims", {}).pop(k, None)
        tile["owner"] = empire["uid"]
        n += 1
    for c in empire.get("cities", []):
        state.reassign_worked(empire, world, c)
    count_rival_land(data, world)
    return f"Claimed {n} tiles for you."


# ---------------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------------

def _snap_dir(env):
    path = env["snapshot_dir"]
    os.makedirs(path, exist_ok=True)
    return path


def list_snapshots(env):
    try:
        names = [f[:-5] for f in os.listdir(_snap_dir(env)) if f.endswith(".json")]
    except OSError:
        return []
    return sorted(names, reverse=True)[:30]


def snapshot(data, env, args):
    label = "".join(ch for ch in (args.get("label") or "") if ch.isalnum() or ch in "-_")[:24]
    name = time.strftime("%Y%m%d-%H%M%S") + (f"-{label}" if label else "")
    with open(os.path.join(_snap_dir(env), name + ".json"), "w", encoding="utf-8") as fh:
        json.dump({k: v for k, v in data.items() if k != "key"}, fh)       # the player's own, never shared
    return f"Saved snapshot {name}."


def restore(data, env, args):
    name = os.path.basename(args.get("name") or "")
    path = os.path.join(_snap_dir(env), name + ".json")
    if not name or not os.path.exists(path):
        raise DebugError("Pick a snapshot.")
    with open(path, encoding="utf-8") as fh:
        saved = json.load(fh)
    mine = {k: data[k] for k in ("uid", "key") if data.get(k)}
    data.clear()
    data.update(saved)
    data.update(mine)
    env["reset_world_cache"]()
    return f"Restored {name}."


def leave(data, env, args):
    # Same path as the Leave button, so an online game is told about it too.
    env["leave_game"](data)
    return "Left the game."


# ---------------------------------------------------------------------------

OPS = {
    "sandbox_new": sandbox_new, "add_rival": add_rival, "rival_turns": rival_turns,
    "rival_set": rival_set, "reviews": reviews, "end_day": end_day,
    "skip_days": skip_days, "set_game": set_game, "add_resources": add_resources,
    "city_set": city_set, "finish_builds": finish_builds, "grant_item": grant_item,
    "found_city": found_city_anywhere, "research": research, "spawn_unit": spawn_unit,
    "units": units, "fog": fog, "claim": claim_for_me, "snapshot": snapshot,
    "restore": restore, "leave": leave,
}

# Ops that don't change the game itself, so they don't mark an online game.
UNMARKED = {"snapshot", "restore", "leave", "sandbox_new"}


def run(op, args, data, env):
    fn = OPS.get(op)
    if fn is None:
        raise DebugError(f"Unknown debug action: {op}")
    msg = fn(data, env, args or {})
    empire = data.get("empire")
    if empire and data.get("sandbox"):
        # Same bookkeeping a server sync does for wonders other players own.
        empire["rival_wonders"] = sorted(
            w for w, uid in (data.get("wonders_taken") or {}).items() if uid != data.get("uid"))
    if empire and op not in UNMARKED and not data.get("sandbox"):
        empire["debug_used"] = True
    if data.get("sandbox"):
        if empire:
            empire["score"] = state.compute_score(empire)
            world = env["get_world"](data)
            if world:
                count_rival_land(data, world)
        _sync_self_into_roster(data)
    return msg
