"""Empire state: cities, build queues, research, day rollover.

Pure dict manipulation -- no anki, no IO -- so the whole game loop can be
simulated headlessly. Persistence lives in __init__.py, sync in net.py.
"""

# Importable both as an add-on package and standalone (headless tests).
try:
    from . import countries
    from . import kits
    from . import mapgen
    from . import rules
    from . import texts
    from . import yields
except ImportError:
    import countries  # noqa: F401
    import kits  # noqa: F401
    import mapgen  # noqa: F401
    import rules  # noqa: F401
    import texts  # noqa: F401
    import yields  # noqa: F401


import operator
import heapq
import functools
import math
import random
import time
import uuid
import zlib


RESOURCES = ("prod", "food", "science", "culture", "gold")


def _gallery_for_held_works(empire):
    """0.56.19: the capital's free Writing and Art slots became the Royal
    Gallery. A capital already holding a Work gets one, so nothing it holds
    loses its place. Once per empire."""
    if empire.get("gallery_checked") or not empire.get("works"):
        return
    empire["gallery_checked"] = True
    cities = empire.get("cities") or []
    if not cities:
        return
    cap = cities[0]
    if "royal_gallery" in (cap.get("buildings") or []):
        return
    if any(w.get("city") == cap.get("id") for w in empire.get("great_works") or []):
        cap.setdefault("buildings", []).append("royal_gallery")


def migrate_empire(empire):
    """Bring an empire saved by an older version up to date. Safe to repeat.

    Faith was folded into gold: whatever faith was left becomes gold with the
    same buying power. Natural wonders found under an old id get the new one."""
    if not empire:
        return empire
    _gallery_for_held_works(empire)
    res = empire.get("resources") or {}
    if "faith" in res:
        res["gold"] = res.get("gold", 0.0) + res.pop("faith") * rules.FAITH_TO_GOLD
    (empire.get("today") or {}).pop("faith", None)
    renamed = {"mount_mnemosyne": "mount_remembrance"}
    found = empire.get("natural_wonders")
    if found:
        empire["natural_wonders"] = list(dict.fromkeys(renamed.get(w, w) for w in found))
    for p in empire.get("popups") or ():
        if p.get("id") in renamed:
            p["id"] = renamed[p["id"]]
    cities = empire.get("cities") or []
    if cities and not any(c["id"] == empire.get("production_focus") for c in cities):
        empire["production_focus"] = cities[0]["id"]
    empire.setdefault("mission_complete", False)
    move_trial_to_research(empire)
    # 0.56.4: Drama's Envoys and Consulates moved to Rhetoric; whoever had Drama has it.
    techs = empire.get("techs")
    if isinstance(techs, dict) and "drama" in (techs.get("researched") or []) \
            and "rhetoric" not in techs["researched"]:
        techs["researched"].append("rhetoric")
    empire.setdefault("unique_wonders", False)
    empire.setdefault("spatial_buildings", False)
    empire.setdefault("building_tiles", {})
    empire.setdefault("wonder_origins", {})
    empire.setdefault("wonder_costs", {})
    empire.setdefault("cultural_missions", [])
    empire.setdefault("province_frontier", False)
    empire.setdefault("paired_provinces", False)
    empire.setdefault("province_objectives", False)
    empire.setdefault("province_pair_goals", {})
    empire.setdefault("territory_frontier", False)
    empire.setdefault("survey_branch", False)
    empire.setdefault("survey_before_carto", False)
    empire.setdefault("tangible_eurekas", False)
    empire.setdefault("challenging_eurekas", False)
    empire.setdefault("random_eurekas", False)
    empire.setdefault("full_eureka_pools", False)
    empire.setdefault("tiered_eurekas", False)
    empire.setdefault("eureka_seed", None)
    empire.setdefault("review_days", [])
    empire.setdefault("target_met_days", [])
    empire.setdefault("espionage", False)
    empire.setdefault("spied", {})        # tech id -> uid of whoever spied on it
    empire.setdefault("spies", 0)         # finished Covert Operations not yet sent
    empire.setdefault("spies_built", 0)
    empire.setdefault("spy_ops_seen", [])
    empire.setdefault("renown_hushed_until", None)
    empire.setdefault("roads", [])
    # The old unit with this id was a Warrior and had no charges. Preserve the
    # unit while upgrading it into the replacement Envoy.
    for unit in empire.get("units") or []:
        if unit.get("type") == "warrior":
            unit.setdefault("charges", rules.UNITS["warrior"]["charges"])
    return empire


def new_empire(uid, name, baseline, start_qr):
    return {
        "uid": uid,
        "name": name,
        "baseline": int(baseline),          # frozen at join
        "joined_at": int(time.time()),
        "trial_science_cost": rules.MISSION_SCIENCE_BASE,   # fixed for the game (0.38+)
        "resources": {r: 0.0 for r in RESOURCES},
        "cities": [],
        "units": [],
        "techs": {"researched": [], "current": None, "progress": 0.0, "banked": {}},
        "eurekas": [],
        "wonders": [],
        "mission_complete": False,
        "paired_provinces": False,
        "province_objectives": False,
        "province_pair_goals": {},
        "territory_frontier": False,
        "survey_branch": False,
        "survey_before_carto": False,
        "tangible_eurekas": False,
        "challenging_eurekas": False,
        "random_eurekas": False,
        "full_eureka_pools": False,
        "tiered_eurekas": False,
        "eureka_seed": None,
        "review_days": [],
        "target_met_days": [],
        "espionage": False,
        "spied": {},
        "spies": 0,
        "spies_built": 0,
        "spy_ops_seen": [],
        "renown_hushed_until": None,
        "roads": [],
        "unique_wonders": False,
        "spatial_buildings": False,
        "building_tiles": {},
        "wonder_origins": {},
        "wonder_costs": {},
        "cultural_missions": [],
        "explored": [],
        "start": list(start_qr),
        "day": 1,
        "last_rollover": int(time.time()),
        "reviews_today": 0,
        "move_reviews_seen": 0,
        "move_progress": 0.0,
        "today": {r: 0.0 for r in RESOURCES},
        "score": 0,
        "session": new_session(),
        "streak": 0,          # days in a row at STREAK_MIN_PACE, in this game only
        "streak_missed": 0,
        "tiles_bought": 0,    # tiles bought or taken with culture; each makes the next dearer
    }


def new_session():
    return {"reviews": 0, "since_lapse": 0, "retention_window": [],
            "leeches_rehabbed": 0, "correct_today": 0,
            "started": int(time.time())}


# ---------------------------------------------------------------------------
# Effects
# ---------------------------------------------------------------------------

def all_buildings(empire):
    out = []
    for c in empire["cities"]:
        out.extend(c.get("buildings", []))
    return out


def empire_effects(empire):
    # Wonders are strategic tools now, not a victory checklist. Every completed
    # copy therefore grants its trait; being second no longer makes it inert.
    effects = yields.collect_effects(all_buildings(empire), empire.get("wonders") or (),
                                     (empire.get("techs") or {}).get("researched") or (),
                                     _found_effects(empire))
    review_boost = float(empire.get("bot_review_boost") or 0.0)
    if review_boost:
        # Computer players' hidden help (ai.BOT_REVIEW_BOOST): reviews pay more.
        effects["review_mult"] = effects.get("review_mult", 0.0) + review_boost
    return _angkor_rules(empire, effects)


def nonbuilding_effects(empire):
    """Empire-wide effects from sources that are not ordinary city buildings."""
    return _angkor_rules(empire, yields.collect_effects(
        (), empire.get("wonders") or (), (empire.get("techs") or {}).get("researched") or (),
        _found_effects(empire)))


# -- what a country does its own way (0.69+ games, rules.SPECIALS) ----------------

# Countries with something that waits for a technology: {country: the technology}.
_LATE = {land: x["from"] for land, own in rules.KITS.items() for x in own if "from" in x}


def specials(empire):
    """Everything this empire's country does its own way: one thing in 0.69 games and for
    the simplest countries, three (rules.KITS) for the others since 0.70."""
    if not (empire or {}).get("country_craft"):
        return ()
    land = empire.get("country")
    if empire.get("country_kit") and land in rules.KITS:
        own, done = rules.KITS[land], (empire.get("techs") or {}).get("researched") or ()
        if land in _LATE and _LATE[land] not in done:
            return [x for x in own if "from" not in x]
        return own
    return (rules.SPECIALS[land],) if land in rules.SPECIALS else ()


def special(empire, what=None):
    """The entry for this empire's country in games that have them, else {}.
    `what`: the one with that id. Without: its building if it has one, else its first."""
    own = specials(empire)
    if what is None:
        return next((x for x in own if x["kind"] == "building"), own[0] if own else {})
    return next((x for x in own if x["id"] == what), {})


def special_item(empire, kind, item_id):
    """The special standing in for this building, unit or improvement here, else {}."""
    return next((x for x in specials(empire) if x["kind"] == kind and x.get("base") == item_id), {})


def item_name(empire, kind, item_id):
    """What this empire calls an item: its country's own name for its special one."""
    spec = special_item(empire, kind, item_id)
    if spec:
        return texts.t("special.%s.name" % spec["id"])
    return ((rules.IMPROVEMENTS if kind == "improvement" else _table(kind)).get(item_id) or {}).get("name", item_id)


def special_words(spec, part="desc"):
    """What a special does: "desc" on its own (the country picker), "extra" to go
    after the usual text of the item it stands in for ("" if that says it all)."""
    key = "special.%s.%s" % ((spec or {}).get("text") or (spec or {}).get("id"), part)
    if not spec or not texts.data().get(key):
        return ""
    more = {"cut": round(100 * spec.get("wonder_cut", 0)), "rate_pct": round(200 * spec.get("rate", 0), 1)}
    more["rate_pct"] = int(more["rate_pct"]) if more["rate_pct"] == int(more["rate_pct"]) else more["rate_pct"]
    return texts.t(key, **dict(rules.IMPROVEMENTS.get(spec.get("base")) or {}, **dict(spec, **dict(more, **kits.words(spec)))))


def special_site(empire, city):
    """The tile this city's special building stands on, or None without one."""
    spec = special(empire)
    if not spec or spec["kind"] != "building" or spec["base"] not in (city.get("buildings") or []):
        return None
    k = city.get("special_site")
    return k if k and (empire.get("building_tiles") or {}).get(k) == spec["base"] else None


def beside_count(empire, world, k):
    """How many of the six tiles around k this empire's special building counts."""
    spec, tiles = special(empire), (world or {}).get("tiles") or {}
    near = [n for n in mapgen.neighbor_keys(k) if n in tiles]
    if "river_prod" in spec:
        return sum(1 for n in near if rules.is_land(tiles[n]["terrain"]) and rules.river_tile(tiles[n]))
    if "wood_prod" in spec:
        return min(spec.get("most", 6), sum(1 for n in near if tiles[n]["terrain"] in ("forest", "tundra")))
    if "peak_renown" in spec:
        return min(spec["most"], sum(1 for n in near if tiles[n]["terrain"] == "mountain"))
    if "farm_prod" in spec:
        return sum(1 for n in near if rules.counts_as(tiles[n].get("improvement")) == "farm"
                   and tiles[n].get("owner") == empire["uid"])
    if "camp_gold" in spec:
        return sum(1 for n in near if tiles[n].get("improvement") == "camp" and tiles[n].get("owner") == empire["uid"])
    if "land_culture" in spec:
        return len({tiles[n]["terrain"] for n in near}) // spec.get("kinds", 1)
    if "rate" in spec:
        placed = empire.get("building_tiles") or {}
        return sum(1 for n in near if n in placed)
    return 0


def resource_kinds(empire, world):
    """The different resources on this empire's land."""
    tiles = (world or {}).get("tiles") or {}
    return {tiles[k]["resource"] for k in _owned(empire["uid"], world) if tiles[k].get("resource")}


def road_partners(empire, city):
    """How many of your other cities a road joins to this one."""
    cities = {mapgen.key(c["q"], c["r"]) for c in empire.get("cities") or []}
    start = mapgen.key(city["q"], city["r"])
    way = set(empire.get("roads") or []) | cities
    seen, todo = {start}, [start]
    while todo:
        for n in mapgen.neighbor_keys(todo.pop()):
            if n in way and n not in seen:
                seen.add(n)
                todo.append(n)
    return len(seen & cities) - 1


def special_city_yields(empire, world, city):
    """What this city's special building adds to one payout of its tiles, and in 0.70 games
    its country's power and what its units left there (kits.city_yields)."""
    out = _building_yields(empire, world, city)
    for res, n in kits.city_yields(empire, world, city).items():
        out[res] = out.get(res, 0) + n
    return out


def _building_yields(empire, world, city):
    spec = special(empire)
    if not spec or spec["kind"] != "building" or spec["base"] not in (city.get("buildings") or []):
        return {}
    k, out = special_site(empire, city), {}
    for key, res in (("river_prod", "prod"), ("wood_prod", "prod"), ("peak_renown", "renown"),
                     ("camp_gold", "gold"), ("land_culture", "culture")):
        if key in spec and k:
            out[res] = spec[key] * beside_count(empire, world, k)
    if "science" in spec:
        out["science"] = spec["science"] if city_works(empire, city, "writing") else 0
    if "resource_gold" in spec:
        out["gold"] = spec["resource_gold"] * min(spec.get("most", 99), len(resource_kinds(empire, world)))
    if "road_gold" in spec:
        out["gold"] = spec["road_gold"] * road_partners(empire, city)
    return out


def _join_by_road(empire, world, city):
    """A new Caravanserai: a road to the nearest of your cities not on one yet."""
    others = sorted((c for c in empire.get("cities") or [] if c is not city),
                    key=lambda c: mapgen.distance((c["q"], c["r"]), (city["q"], city["r"])))
    roads = empire.setdefault("roads", [])
    for c in others:
        path = find_path(world, set(world["tiles"]), (city["q"], city["r"]), (c["q"], c["r"]), roads) if world else None
        if not path or any(not rules.is_land(world["tiles"][mapgen.key(*p)]["terrain"]) for p in path):
            continue
        new = [mapgen.key(*p) for p in path[1:-1] if mapgen.key(*p) not in roads]
        roads.extend(new)
        if new:
            return


def begin_country(empire):
    """What a country starts the game with, once."""
    own = specials(empire)
    if not own or empire.get("country_begun"):
        return
    empire["country_begun"] = True
    done = empire["techs"]["researched"]
    for spec in own:
        done.extend(t for t in spec.get("techs") or () if t not in done)


def note_resources(empire, world, found=()):
    """A Voyageur's finds: gold for each new kind of resource among the tiles just
    seen. Returns messages. What the start showed doesn't count."""
    spec = special(empire, "voyageur")
    if not spec:
        return []
    tiles = world["tiles"]
    seen = empire.get("resources_seen")
    if seen is None:
        seen = empire["resources_seen"] = sorted({tiles[k]["resource"] for k in empire.get("explored") or []
                                                  if k in tiles and tiles[k].get("resource")})
    msgs = []
    for k in sorted(found):
        res = (tiles.get(k) or {}).get("resource")
        if res and res not in seen:
            seen.append(res)
            empire["resources"]["gold"] = empire["resources"].get("gold", 0.0) + spec["find_gold"]
            today = empire.setdefault("today", {x: 0.0 for x in RESOURCES})
            today["gold"] = today.get("gold", 0.0) + spec["find_gold"]
            cap_gold(empire)
            msgs.append(texts.t("special.voyageur.found", resource=texts.small(res), gold=spec["find_gold"]))
    return msgs


def set_improvement(world, k, imp):
    t = world["tiles"][k]
    t["improvement"] = imp
    if imp == "terrace":
        t["peaks"] = peaks_beside(world, k)
    if imp == "national_park":
        kits.mark_wild(world, k)


def peaks_beside(world, k):
    return sum(1 for n in mapgen.neighbor_keys(k) if (world["tiles"].get(n) or {}).get("terrain") == "mountain")


def _found_effects(empire):
    """The natural wonders whose bonus comes from having found them: every one,
    or in 0.64+ games only those that don't pay the land beside them instead."""
    found = empire.get("natural_wonders") or ()
    if empire.get("wonder_craft"):          # 0.69+: Monument Valley's is in _angkor_rules
        return [w for w in found if w not in rules.WONDER_CRAFT and w not in rules.WONDER_FOUND]
    return [w for w in found if w not in rules.WONDER_LAND] if empire.get("wonder_land") else found


def cheap_works(empire):
    """0.63+ games: Angkor Wat makes Works cheaper. Before, it paid culture and
    renown for keeping your streak."""
    return bool((empire or {}).get("cheap_works"))


def _angkor_rules(empire, effects):
    """Keep the half of Angkor Wat's effect that this game uses."""
    for key in (("streak_insurance", "daily_renown", "streak_renown") if cheap_works(empire)
                else ("works_discount",)):
        effects.pop(key, None)
    if (empire or {}).get("wonder_craft") and "skyreach_spire" in (empire.get("natural_wonders") or ()):
        effects["claim_discount"] = (effects.get("claim_discount", 0.0)
                                     + rules.WONDER_FOUND["skyreach_spire"]["claim_discount"])
    return effects


def gold_allowance(empire):
    """Games before 0.41 pay a daily gold allowance with your usual reviews.
    0.41+ games (released with city_projects) don't: gold comes from worked
    tiles, missed cards, Trade goods and Mints, with Markets and Banks on top."""
    return not empire.get("city_projects")


def library_growth(empire):
    """0.41+ games (released with city_projects): Libraries grow with their city."""
    return bool(empire.get("city_projects"))


def science_rework(empire):
    """0.56.24+ games: science buildings make more and the Trial costs more."""
    return bool((empire or {}).get("science_rework"))


def science_unit(empire):
    """0.66+ games (double_science): everything that earns or costs science is
    twice the rules' number, so land beside a natural wonder pays a whole point
    where older games pay half. Research takes as many cards as before. Every
    science amount in rules.py is in single points: multiply by this."""
    return rules.DOUBLE_SCIENCE if (empire or {}).get("double_science") else 1


def land_words(text, empire):
    """What land beside a natural wonder pays, in words: whole points of science
    in double_science games where the text says half."""
    return text.replace("+\u00bd ", "+1 ") if text and science_unit(empire) == 2 else text


def building_science_mult(empire):
    """What science buildings make in this game, against the base rules."""
    return rules.SCIENCE_REWORK_MULT if science_rework(empire) else 1.0


def lab_trades_gold(empire):
    """Whether this game's Research Labs turn gold into science (science_rework)
    rather than make science from reviews."""
    return science_rework(empire)


def city_science_rates(empire, iid):
    """(base, per citizen) science every 10% of your reviews for this building
    in this game: the rules' values, boosted in science_rework games and rounded
    to a clean 0.05 so the description states exactly what it pays."""
    base, per = rules.CITY_SCIENCE_BUILDINGS[iid]
    k = building_science_mult(empire)
    x = science_unit(empire)
    if k == 1.0:
        return base * x, per * x
    clean = lambda v: math.floor(v * k / 0.05 + 0.5 + 1e-9) * 0.05 * x
    return clean(base), clean(per)


def city_building_science(city, empire=None):
    """Science every 10% of your reviews this city's Observatory, Hospital and
    Research Lab add: a base and a share for each citizen (rules.CITY_SCIENCE_BUILDINGS)."""
    pop = int(city.get("pop", 1))
    total = 0.0
    for b in rules.CITY_SCIENCE_BUILDINGS:
        if b == "research_lab" and lab_trades_gold(empire):
            continue                     # its science comes from gold (run_experiments)
        if b in (city.get("buildings") or []):
            base, per = city_science_rates(empire, b)
            total += base + per * pop + (by_wonder(city, b).get("science") or 0) * science_unit(empire)
    return total


def science_per_review_flat(empire):
    """review_effects' science_per_review: the Observatories' and Hospitals' science
    per review at full value, so 10% of your usual reviews pays exactly their
    city_building_science once count_review applies the game's research speed."""
    tenth = sum(city_building_science(c, empire) for c in empire.get("cities") or [])
    return tenth / (rules.DAY_WORK_UNITS * rules.MOVE_TICK_FRACTION * science_speed(empire)) if tenth else 0.0


def library_rates(empire):
    """(base, per citizen) science per correct answer a Library adds in this game."""
    if (empire or {}).get("country_kit"):
        return rules.LIBRARY_SCIENCE_070
    return rules.LIBRARY_SCIENCE_BASE, rules.LIBRARY_SCIENCE_PER_POP


def library_science(city, empire=None):
    """Science per correct answer this city's Library adds (library_growth games)."""
    if "library" not in (city.get("buildings") or []):
        return 0.0
    base, per = library_rates(empire)
    return ((base + per * int(city.get("pop", 1)))
            * wonder_boost(city, "library"))


# -- buildings beside a natural wonder (0.69+ games) ---------------------------

def beside_wonder(tile, building):
    """rules.WONDER_CRAFT's entry for the natural wonder this tile touches, if
    this building is better there; {} if not."""
    if not tile or not tile.get("wonder_craft") or tile.get("natural_wonder"):
        return {}
    spec = rules.WONDER_CRAFT.get(tile.get("near_wonder")) or {}
    return spec if building in (spec.get("building") or ()) else {}


def by_wonder(city, building):
    """The same for a building this city has finished (city["by_wonder"], noted
    when it was built: a city can't see the map)."""
    wid = (city.get("by_wonder") or {}).get(building)
    return (rules.WONDER_CRAFT.get(wid) or {}) if wid else {}


def wonder_boost(city, building):
    """How many times its usual amount this city's building makes."""
    return 1.0 + (by_wonder(city, building).get("boost") or 0.0)


def _note_wonder(city, building, tile):
    spots = dict(city.get("by_wonder") or {})
    spots.pop(building, None)
    if beside_wonder(tile, building):
        spots[building] = tile["near_wonder"]
    if spots or "by_wonder" in city:
        city["by_wonder"] = spots


def wonder_sites(empire, world, city, building):
    """Tiles where this building would be better for standing beside a natural wonder."""
    if not world or not world.get("wonder_craft"):
        return []
    return [k for k, t in _beside_wonders(world)
            if beside_wonder(t, building) and check_building_site(empire, world, city, k, building)[0]]


def wonder_near(world, city, building, reach):
    """Is there a natural wonder this near the city that would make the building better?"""
    return bool(world and world.get("wonder_craft")) and any(
        beside_wonder(t, building) and mapgen.distance(mapgen.unkey(k), (city["q"], city["r"])) <= reach
        for k, t in _beside_wonders(world))


def _beside_wonders(world):
    """(key, tile) of every tile touching a natural wonder. Which ones never changes."""
    keys = world.get("_beside_wonders")
    if keys is None:
        keys = world["_beside_wonders"] = [k for k, t in world["tiles"].items()
                                           if t.get("near_wonder") and not t.get("natural_wonder")]
    return [(k, world["tiles"][k]) for k in keys if k in world["tiles"]]     # the Advisor's map has only what's explored


def city_building_effect(city, key):
    """Additive value of one effect on the buildings in this city."""
    return sum(rules.BUILDINGS.get(b, {}).get("effect", {}).get(key, 0.0)
               * (wonder_boost(city, b) if key in ("local_food_mult", "gold_mult") else 1.0)
               for b in city.get("buildings", []))


def review_effects(empire, world=None):
    """Effects applied to a review or daily stipend.

    Review-economy buildings apply only to the share of reviews routed through
    their city. This makes a second Library, Market, or Hospital useful without
    letting a tiny remote city multiply the output of the whole empire.
    """
    effects = dict(empire_effects(empire))
    if half_past_day(empire):
        effects["full_pace"] = rules.HALF_PAST_DAY_PACE     # 0.54+: everything halves past your usual day
    global_only = nonbuilding_effects(empire)
    cities = empire.get("cities") or []
    growing = library_growth(empire)
    if cities:
        if growing:
            weights = [max(1, int(c.get("pop", 1))) for c in cities]
        else:
            weights = ([city_weight(empire, world, c) for c in cities] if world else
                       [1.0 for _c in cities])
        total = sum(weights) or 1.0
        lib = rules.BUILDINGS["library"]["effect"]["science_per_correct"]
        for key in ("science_per_correct", "gold_mult", "science_per_relearn"):
            local = sum((city_building_effect(c, key)
                         - (lib if growing and key == "science_per_correct"
                            and "library" in (c.get("buildings") or []) else 0.0)) * w
                        for c, w in zip(cities, weights)) / total
            effects[key] = global_only.get(key, 0.0) + local
    if not growing:
        effects.pop("science_per_relearn", None)    # the Hospital's Recovery is 0.41+
    effects["science_per_review"] = science_per_review_flat(empire)
    if growing:
        libraries = sum(library_science(c, empire) for c in cities)
        effects["science_per_correct"] = (effects.get("science_per_correct", 0.0)
                                          + libraries * (1.0 + effects.get("library_science_mult", 0.0)))
        return effects

    library_network = max(0.0, sum(city_building_effect(c, "science_network") for c in cities)
                          - rules.BUILDINGS["library"]["effect"]["science_network"])
    effects["science_per_correct"] = (effects.get("science_per_correct", 0.0)
                                      + min(rules.LIBRARY_NETWORK_CAP, library_network))

    # The Great Library makes every Library you own better. Only the Libraries:
    # an Observatory or the Helix Institute pays the same either way.
    library_mult = effects.get("library_science_mult", 0.0)
    if library_mult and cities:
        per_library = rules.BUILDINGS["library"]["effect"]["science_per_correct"]
        libraries = sum(1 for c in cities if "library" in (c.get("buildings") or []))
        if libraries:
            weights = ([city_weight(empire, world, c) for c in cities] if world else
                       [1.0 for _c in cities])
            total = sum(weights) or 1.0
            share = sum(w for c, w in zip(cities, weights)
                        if "library" in (c.get("buildings") or [])) / total
            effects["science_per_correct"] += (per_library * share * library_mult
                                               + min(rules.LIBRARY_NETWORK_CAP, library_network)
                                               * library_mult)
    return effects


# ---------------------------------------------------------------------------
# Cities
# ---------------------------------------------------------------------------

def found_city(empire, world, q, r, name=None):
    """Returns (ok, message). Enforces terrain and spacing rules."""
    tile = world["tiles"].get(mapgen.key(q, r))
    if not tile:
        return False, texts.t("msg.off_map")
    if not rules.TERRAIN[tile["terrain"]]["settle"]:
        return False, texts.t("msg.city_bad_terrain", terrain=texts.x(tile["terrain"]))
    if tile.get("owner") not in (None, empire["uid"]):
        return False, texts.t("msg.city_owned_land")
    if tile.get("natural_wonder"):
        return False, texts.t("msg.city_natural_wonder")
    for c in empire["cities"]:
        if mapgen.distance((q, r), (c["q"], c["r"])) < rules.CITY_MIN_DISTANCE:
            return False, texts.t("msg.city_too_close", city=c["name"], tiles=rules.CITY_MIN_DISTANCE)

    capital = not empire["cities"]
    city = {
        "id": uuid.uuid4().hex[:8],
        "name": name or countries.next_city_name(empire),
        "q": q, "r": r,
        "pop": (rules.TILE_CAPITAL_START_POP if tile_production(empire) and capital
                else 2 if empire.get("paired_provinces") else
                rules.DOCTOR_POP if doctors(empire) and trial_done(empire) >= 2 else 1)
               + (rules.WONDER_CRAFT.get(tile.get("near_wonder")) or {}).get("newcomers", 0) * bool(tile.get("wonder_craft")),
        "food_stored": 0.0,
        "prod_stored": 0.0,
        "buildings": [],
        "queue": [],
        "shelved": {},   # part-built items keep their production for later
        "worked": [],
    }
    empire["cities"].append(city)
    if not empire.get("production_focus"):
        empire["production_focus"] = city["id"]
    if empire.get("territory_frontier") and not capital:
        # Settlers establish a useful foothold, not a free seven-tile claim.
        claim_tiles(empire, world, city, radius=0)
        neighbours = []
        for nq, nr in mapgen.neighbors(q, r):
            key = mapgen.key(nq, nr)
            nearby = world["tiles"].get(key)
            if (nearby and nearby.get("owner") is None and
                    rules.is_land(nearby["terrain"]) and
                    key not in (empire.get("lapsed") or ()) and
                    not blocked_by_outpost(empire, nearby)):
                values = rules.tile_yields(nearby["terrain"], nearby.get("resource"), None,
                                           nearby.get("yield_var"))
                neighbours.append((-(values.get("food", 0) + values.get("prod", 0)), key))
        for _, key in sorted(neighbours)[:rules.DOCTOR_TILES if doctors(empire) else 2]:
            world["tiles"][key]["owner"] = empire["uid"]
        if doctors(empire):
            empire["trial_cities"] = int(empire.get("trial_cities") or 0) + 1
    else:
        claim_tiles(empire, world, city)
    kits.first_polder(empire, world, city)
    kits.colony(empire, world, city)
    reassign_worked(empire, world, city)
    return True, texts.t("msg.city_founded", city=city["name"])


def blocked_by_outpost(empire, tile):
    """True if another player's outpost stops this empire claiming the tile."""
    return tile.get("zoc") not in (None, empire["uid"])


def claim_tiles(empire, world, city, radius=1):
    # Land lost to upkeep has to be bought back; a growing city doesn't get it free.
    lapsed = set(empire.get("lapsed") or [])
    for q, r in mapgen.workable_tiles(city["q"], city["r"], radius):
        k = mapgen.key(q, r)
        t = world["tiles"].get(k)
        if t and t.get("owner") is None and k not in lapsed and not blocked_by_outpost(empire, t):
            t["owner"] = empire["uid"]


WORK_WEIGHTS = {"food": 1.4, "prod": 1.2, "gold": 1.0, "renown": 1.2, "science": 1.4}
# A city told to favour a yield counts it this many times over.
TILE_FOCUS = ("food", "prod", "gold")
TILE_FOCUS_WEIGHT = 3.0


def worked_elsewhere(empire, city):
    """{tile key: city} for tiles another of your cities is working."""
    out = {}
    for c in empire.get("cities") or []:
        if c is city or c.get("id") == city.get("id"):
            continue
        for k in c.get("worked") or []:
            out[k] = c
    return out


# What a message is about, so the review readout can open the game on it:
# {message text: {"kind": "unit"|"city"|"research"|"tile"|"espionage", ...}}.
_FOCUS = {}


def note_focus(msg, focus):
    """Remember what `msg` is about (see _FOCUS). Returns msg."""
    if msg and focus:
        if len(_FOCUS) > 300:
            _FOCUS.clear()
        _FOCUS[msg] = focus
    return msg


def focus_of(msg):
    return _FOCUS.get(msg) if isinstance(msg, str) else None


def nearest_own_city(empire, k):
    """The city of yours nearest tile k (the earlier-founded one on a tie)."""
    q, r = mapgen.unkey(k)
    best = far = None
    if q >= 500:                                # a looping map
        return min(empire.get("cities") or (), key=lambda c: mapgen.distance((q, r), (c["q"], c["r"])), default=None)
    for c in empire.get("cities") or ():        # mapgen.distance, written out: this runs for every tile you own
        dq, dr = q - c["q"], r - c["r"]
        d = abs(dq) + abs(dq + dr) + abs(dr)
        if far is None or d < far:
            best, far = c, d
    return best


def _same_city(a, b):
    """The same city, or a copy of it (the build forecast works on copies)."""
    return a is not None and b is not None and (a is b or (a.get("id") is not None and a.get("id") == b.get("id")))


def _owned(uid, world):
    """The keys of this player's tiles, in map order."""
    tiles = (world or {}).get("tiles") or {}
    return [k for k, o in zip(tiles, map(_OWNER, tiles.values())) if o == uid]


def city_reach(empire, world, city):
    """Tiles this city can work: everything within CITY_WORK_RADIUS of it, and
    any tile of yours further out that is nearer to it than to your other cities
    (its own land)."""
    keys = {mapgen.key(q, r) for q, r in mapgen.workable_tiles(city["q"], city["r"])}
    uid = empire["uid"]
    for k in _owned(uid, world):
        if k not in keys and _same_city(nearest_own_city(empire, k), city):
            keys.add(k)
    return keys


def cities_reaching(empire, world, k):
    """Your cities that could work tile k (see city_reach)."""
    q, r = mapgen.unkey(k)
    near = nearest_own_city(empire, k)
    return [c for c in empire.get("cities") or []
            if c is near or mapgen.distance((q, r), (c["q"], c["r"])) <= rules.CITY_WORK_RADIUS]


def work_candidates(empire, world, city, include_taken=False):
    """{tile key: how good it is to work} for every tile this city could work.

    The centre is worked for free and districts are busy with what stands on
    them, so neither is in here. A tile one of your other cities is working is
    left out too (one citizen per tile), unless `include_taken`: you can still
    choose it by hand, which moves it to this city.
    """
    out = {}
    effects = empire_effects(empire)
    built, building = wonder_tiles(empire)
    placed, placing = building_tiles(empire)
    wonder_keys = set(built)
    stations = station_tiles(empire)
    # How much each yield is worth when picking tiles. A computer player going
    # for Renown sets its own (ai.Brain) so it works the tiles by its wonders.
    weights = dict(WORK_WEIGHTS, **(empire.get("tile_weights") or {}))
    if city.get("tile_focus") in TILE_FOCUS:
        weights[city["tile_focus"]] *= TILE_FOCUS_WEIGHT
    taken = {} if include_taken else worked_elsewhere(empire, city)
    alone = kits.idle_camps(empire, world, None)        # Russia: these work by themselves
    for k in sorted(city_reach(empire, world, city)):
        q, r = mapgen.unkey(k)
        if ((q, r) == (city["q"], city["r"]) or k in built or k in building
                or k in placed or k in placing or k in taken or k in alone):
            continue
        t = world["tiles"].get(k)
        if not t or t.get("owner") != empire["uid"]:
            continue
        y = tile_output(t, effects, empire)
        out[k] = (y["food"] * weights["food"] + y["prod"] * weights["prod"] + y["gold"] * weights["gold"]
                  + weights["science"] * tile_science(t, stations) + weights["renown"] * tile_renown(t, wonder_keys))
    return out


def locked_tiles(city):
    """Tiles you put a citizen on yourself, oldest first. The city never moves these.
    (Cities managed before 0.58.3 had no list: every tile they worked was yours.)"""
    if city.get("locked") is None:
        return list(city.get("worked") or []) if city.get("hand_worked") else []
    return list(city["locked"])


def reassign_worked(empire, world, city):
    """Put the city's citizens on tiles, plus the centre for free.

    As in Civ: citizens you placed stay where you put them, and the city puts
    the rest on its best tiles (by its focus, if it has one). Nobody is ever
    idle while there is land to work. A lock goes when its tile is lost, and
    the oldest go first if the city shrinks below them.
    """
    scores = work_candidates(empire, world, city)
    pop = max(0, int(city.get("pop", 1)))
    locked = [k for k in locked_tiles(city) if k in scores]
    locked = locked[max(0, len(locked) - pop):]
    if city.get("hand_worked") or city.get("locked") is not None:
        city["locked"] = locked
        city["hand_worked"] = bool(locked or city.get("tile_focus"))
    city["unassigned"] = 0
    rest = sorted((k for k in scores if k not in locked), key=lambda k: (-scores[k], k))
    city["worked"] = locked + rest[:pop - len(locked)]


def work_reason(empire, world, city, key):
    """Why this city can't work tile `key`, in a sentence."""
    name = city.get("name") or texts.x("the city")
    q, r = mapgen.unkey(key)
    if (q, r) == (city["q"], city["r"]):
        return texts.t("city.work_centre", city=name)
    t = world["tiles"].get(key)
    if not t or t.get("owner") != empire["uid"]:
        return texts.t("city.work_not_owned")
    if city not in cities_reaching(empire, world, key):
        other = nearest_own_city(empire, key)
        return texts.t("city.work_other_land", city=name, other=(other or {}).get("name") or texts.x("another city"))
    return texts.t("city.work_built_on")


def set_worked(empire, world, city, key, on):
    """Put a citizen on a tile and keep it there, or let the city choose again.

    The citizen comes from the ones the city placed itself; once you have placed
    them all, from the tile you chose longest ago. Choosing a tile another of
    your cities works moves it to this city, and that city picks another.
    Returns (ok, message); the message is empty when the map says it all.
    """
    name = city.get("name") or texts.x("the city")
    if key not in work_candidates(empire, world, city, include_taken=True):
        return False, work_reason(empire, world, city, key)
    reassign_worked(empire, world, city)       # settle growth or lost tiles first
    locked = locked_tiles(city)
    if not on:
        if key not in locked:
            return False, texts.t("city.work_not_worked", city=name)
        city["locked"] = [k for k in locked if k != key]
        reassign_worked(empire, world, city)
        return True, ""
    if key in locked:
        return False, texts.t("city.work_already", city=name)
    other = worked_elsewhere(empire, city).get(key)
    if other is not None:
        if other.get("hand_worked"):
            other["locked"] = [k for k in locked_tiles(other) if k != key]
        other["worked"] = [k for k in other.get("worked") or [] if k != key]
    city["locked"] = locked + [key]
    reassign_worked(empire, world, city)
    if other is None:
        return True, ""
    reassign_worked(empire, world, other)
    return True, texts.t("city.work_taken", city=name, other=other.get("name") or texts.x("another city"))


def auto_worked(empire, world, city):
    """Let go of every citizen you placed: the city arranges them all again."""
    city["locked"] = []
    reassign_worked(empire, world, city)
    return True, ""


def set_tile_focus(empire, world, city, kind):
    """Have the city favour food, production or gold tiles (None: balanced)."""
    city["locked"] = locked_tiles(city)
    city["tile_focus"] = kind if kind in TILE_FOCUS else None
    reassign_worked(empire, world, city)
    return True, ""


def natural_tile_bonus(t):
    """Extra yield for working a natural wonder's tile, or a tile next to one."""
    if t.get("natural_wonder") in rules.NATURAL_WONDERS:
        if t.get("wonder_room"):         # 0.64+: more tiles, each paying less
            return rules.WONDER_ROOM[t["natural_wonder"]]["tile"]
        return rules.NATURAL_WONDERS[t["natural_wonder"]].get("tile") or {}
    if t.get("near_wonder") in rules.NATURAL_WONDERS:
        if t.get("wonder_land"):
            return wonder_land_bonus(t)
        return rules.NATURAL_WONDERS[t["near_wonder"]].get("near") or {}
    return {}


def wonder_land_bonus(t):
    """0.64+ games: what a tile beside a natural wonder adds (rules.WONDER_LAND).
    The page works it out the same way (wonderLand in app.js)."""
    spec = rules.wonder_land(t).get(t["near_wonder"])
    if not spec:
        return {}               # it rewards finding it
    if spec.get("double"):
        return rules.tile_yields(t["terrain"], None, None, t.get("yield_var"))
    if (("terrain" in spec and t["terrain"] not in spec["terrain"])
            or ("improvement" in spec and rules.counts_as(t.get("improvement")) not in spec["improvement"])
            or (spec.get("standing") and t.get("chopped"))):
        return {}
    return spec.get("give") or {}


def tile_science(t, stations=()):
    """Science a worked tile pays each payout, in single points (see science_unit):
    beside some natural wonders, on Foxglove, from an Apothecary, and beside one
    once its field stations are open (`stations`, from station_tiles)."""
    if t.get("chopped") or pays_nothing(t) or t.get("natural_wonder"):
        return 0.0
    out = float(natural_tile_bonus(t).get("science", 0))
    if t.get("resource") == rules.TRIAL_RESOURCE:
        out += rules.RESOURCES[rules.TRIAL_RESOURCE]["science"]
        if t.get("improvement") == "apothecary":
            out += rules.IMPROVEMENTS["apothecary"]["science"]
    if stations and mapgen.key(t["q"], t["r"]) in stations:
        out += rules.STATION_SCIENCE
    return out


# -- what the trial unlocks (0.68+ games) --------------------------------------

def trial_name(empire):
    """What this game calls the science project: Medical Breakthroughs from 0.68."""
    return texts.t("trial.name") if trial_unlocks(empire) else rules.PROJECTS[rules.SCIENCE_PROJECT]["name"]


def trial_unlocks(empire):
    """0.68+ games: each phase of the trial unlocks something (see trial_need)."""
    return bool((empire or {}).get("trial_unlocks"))


def trial_done(empire):
    """How many phases of the trial are finished (0-3), in 0.68+ games."""
    return int((empire or {}).get("trial_done") or 0)


def trial_pick(empire):
    """What Phase I unlocked: "science" (Apothecary), "renown" (Healing temple) or
    "frontier" (Country doctors); None before it is chosen."""
    return (empire or {}).get("trial_pick") if trial_unlocks(empire) else None


def doctors(empire):
    """Country doctors: new cities claim all the empty land around them."""
    return trial_pick(empire) == "frontier"


def unlocked_by_trial(empire, item_id):
    """False for an item Phase I hasn't unlocked for this empire."""
    pick = rules.TRIAL_UNLOCKS.get(item_id)
    return not pick or trial_pick(empire) == pick


def apothecaries(empire):
    if trial_pick(empire) != "science":
        return []
    return [k for k, imp in (empire.get("improvements") or {}).items() if imp == "apothecary"]


def station_tiles(empire):
    """Tiles beside one of your Apothecaries, once Phase II opens the field stations."""
    if trial_done(empire) < 2:
        return ()
    return {mapgen.key(*n) for k in apothecaries(empire) for n in mapgen.neighbors(*mapgen.unkey(k))}


def temple_cities(empire):
    return [c for c in empire.get("cities") or [] if "healing_temple" in (c.get("buildings") or [])]


def temple_renown(empire, city):
    """Renown this city's Healing temple earns each payout."""
    if "healing_temple" not in (city.get("buildings") or []):
        return 0
    return int(city.get("pop", 1)) // rules.TEMPLE_PEOPLE + (rules.TEMPLE_WINGS if trial_done(empire) >= 2 else 0)


def on_foxglove(empire, tile):
    """Foxglove an Apothecary could stand on: the suggested spots leave it for last."""
    return trial_unlocks(empire) and (tile or {}).get("resource") == rules.TRIAL_RESOURCE


def open_foxglove(empire, world):
    """Your Foxglove tiles that hold an Apothecary or still could (no building, wonder or city on them)."""
    built, building = wonder_tiles(empire)
    placed, placing = building_tiles(empire)
    shut = set(built) | set(building) | set(placed) | set(placing) | {
        mapgen.key(c["q"], c["r"]) for c in empire.get("cities") or ()}
    return [k for k in world.get("foxglove") or ()
            if world["tiles"][k].get("owner") == empire["uid"] and k not in shut]


def trial_phase_cost(empire, phase=None):
    """Science the given phase (the one being run) costs."""
    phase = phase or min(rules.TRIAL_PHASES, trial_done(empire) + 1)
    cost = float(rules.TRIAL_PHASE_COST[phase - 1])
    if phase > 1 and empire.get("long_pace"):
        cost = 5.0 * round(cost * rules.by_length(rules.LONG_TRIAL_071, empire.get("target_days")) / 5.0)
    return cost * science_unit(empire)


def note_foxglove(empire, world):
    """Keep count of the Foxglove tiles you own: Phase III needs one, and research
    is paid without the map to hand."""
    if trial_unlocks(empire) and world:
        tiles, uid = world["tiles"], empire["uid"]
        empire["foxglove_tiles"] = sum(1 for k in world.get("foxglove") or () if tiles[k].get("owner") == uid)


def trial_need(empire, phase=None):
    """What a phase (the one being run) waits for: [{"id", "have", "want", "ok"}]."""
    done = phase - 1 if phase else trial_done(empire)
    researched = (empire.get("techs") or {}).get("researched") or ()
    if done == 0:
        rows = [("tech", int(rules.TRIAL_OPEN_TECH in researched), 1)]
    elif done == 1:
        pick = trial_pick(empire)
        if not pick:
            rows = [("pick", 0, 1)]
        else:
            have = (len(apothecaries(empire)) if pick == "science" else
                    max([int(c.get("pop", 1)) for c in temple_cities(empire)] or [0]) if pick == "renown" else
                    int(empire.get("trial_cities") or 0))
            rows = [(pick, have, rules.TRIAL_NEEDS[pick])]
    else:
        rows = [("tech", int(rules.SCIENCE_FINAL_TECH in researched), 1),
                ("foxglove", min(1, int(empire.get("foxglove_tiles") or 0)), 1)]
    return [{"id": i, "have": min(have, want), "want": want, "ok": have >= want} for i, have, want in rows]


def choose_trial_pick(empire, pick):
    """Pick what Phase I unlocks. Once chosen it stays."""
    if not trial_unlocks(empire) or trial_done(empire) < 1 or pick not in rules.TRIAL_PICKS:
        return False, texts.t("build.not_this_game")
    if trial_pick(empire):
        return False, texts.t("trial.picked_already")
    empire["trial_pick"] = pick
    empire["trial_cities"] = 0
    return True, texts.t("trial.picked", item=texts.t("trial.%s_name" % pick))


def improvement_spec(empire, imp):
    """An improvement's rules in this game (0.52 made the Farm +3 food)."""
    spec = rules.IMPROVEMENTS.get(imp)
    if spec and imp == "heritage" and works_game(empire):
        spec = dict(spec, renown=rules.HERITAGE_RENOWN_049)
    own = special(empire, "polder") if imp == "polder" else {}
    if "food" in own:
        spec = dict(spec, food=own["food"], prod=own["prod"])
    return spec


def craft_kinds(t, spec, empire=None):
    """The yields Craftsmanship adds to on this tile: each one the improvement
    has, or just one of a mixed improvement's (a Homestead's), the same one every
    time for this tile (every game since 0.53.4). The page picks it the same way."""
    kinds = [k for k in ("food", "prod", "gold") if spec.get(k)]
    if len(kinds) > 1:
        kinds = [kinds[(int(t.get("q") or 0) * 7 + int(t.get("r") or 0) * 13) % len(kinds)]]
    return kinds


def tile_output(t, effects=None, empire=None):
    """What a worked tile yields: terrain, resource, improvement and a natural
    wonder's local bonus (river gold is extra). `effects` adds side-tech bonuses
    (Craftsmanship on improvements); `empire` says which game's rules."""
    if t.get("chopped") or pays_nothing(t):
        # Felled ground. The chop paid out in one lump, so the tile itself is
        # spent -- no yield, and check_improve won't let anything be built on it.
        # Scorched ground (a volcano erupted) and pillaged ground pay nothing
        # until they are repaired; nor does a tile a river has flooded today.
        return {"food": 0.0, "prod": 0.0, "gold": 0.0}
    out = rules.tile_yields(t["terrain"], t.get("resource"), t.get("improvement"),
                            t.get("yield_var"))
    for k, v in natural_tile_bonus(t).items():
        if k in out:            # culture and science: tile_wonder_bonus, tile_science
            out[k] += v
    if t.get("volcanic_soil"):
        # Repaired ground is richer than it was: the ash makes it fertile.
        for k, v in (rules.VOLCANO_FERTILE if t.get("fertile") else rules.VOLCANO_SOIL).items():
            out[k] += v
    if t.get("ash_soil"):
        for k, v in rules.ASH_SOIL.items():       # ash from an earlier eruption (0.48+)
            out[k] += v
    if t.get("silt"):
        for k, v in rules.FLOOD_SOIL.items():     # a river has flooded here (0.64+)
            out[k] += v
    up = rules.IMPROVEMENT_UPGRADES.get(t.get("improvement")) if t.get("upgraded") else None
    for k in ("food", "prod", "gold"):
        out[k] += (up or {}).get(k, 0)
    bonus = (effects or {}).get("improvement_bonus", 0)
    if bonus and t.get("improvement") in rules.IMPROVEMENTS:
        for k in craft_kinds(t, rules.IMPROVEMENTS[t["improvement"]], empire):
            out[k] += bonus
    if t.get("improvement") == "terrace":
        out["prod"] += t.get("peaks") or 0
    if (empire or {}).get("country_kit"):
        kits.add_tile(out, t, empire)
    if t.get("improvement") and (empire or {}).get("country_craft"):
        spec = special(empire, "stepwell")
        if spec and rules.counts_as(t["improvement"]) == "farm":
            placed = empire.get("building_tiles") or {}
            if any(placed.get(n) == "aqueduct" for n in mapgen.neighbor_keys(mapgen.key(t["q"], t["r"]))):
                out["prod"] += spec["farm_prod"]
    if t.get("ashfall"):
        for k in ("food", "prod", "gold"):        # ash falling today (0.48+)
            out[k] *= rules.ASH_FALL_MULT
    return out


def chop_amount(empire):
    amount = (rules.CHOP_PRODUCTION + empire_effects(empire).get("chop_bonus", 0.0)) * prod_unit(empire)
    return float(round(amount)) if empire.get("prod_par") else amount     # whole production


def tile_wonder_bonus(t, wonder_keys=(), works=False):
    """(culture, renown) a worked tile pays every payout for standing by wonders:
    beside a natural wonder (or on it), and beside each of your own finished
    wonders (up to two), plus a Heritage Site's or National Park's own renown.

    Works games (0.49+): the standing-by-wonders part is culture, to spend on
    Works and Envoys, until a Heritage Site or National Park turns the whole
    tile into renown. Older games paid it all as renown (their culture counted
    as renown anyway)."""
    near = park = 0.0
    if t.get("wonder_land") and not t.get("natural_wonder"):
        near += 0 if t.get("chopped") else natural_tile_bonus(t).get("culture", 0)
        park = (rules.wonder_land(t).get(t["near_wonder"]) or {}).get("park", 0)
    elif t.get("natural_wonder") or t.get("near_wonder"):
        near += rules.NATURE_TILE_CULTURE
    if wonder_keys:
        beside = sum(1 for n in mapgen.neighbors(t["q"], t["r"]) if mapgen.key(*n) in wonder_keys)
        near += rules.WONDER_TILE_CULTURE * min(beside, rules.WONDER_TILE_CULTURE_MAX)
    site = 0.0
    improved = t.get("improvement") in ("heritage", "national_park") and not t.get("chopped")
    if t.get("improvement") == "heritage" and improved:
        site = rules.HERITAGE_RENOWN_049 if works else rules.IMPROVEMENTS["heritage"]["renown"]
    if t.get("improvement") == "national_park" and improved:
        site = rules.IMPROVEMENTS["national_park"]["renown"] + park + (t.get("wild") or {}).get("renown", 0)
    if works and not improved:
        return near, 0.0
    return 0.0, near + site


def tile_renown(t, wonder_keys=(), works=False):
    """Everything a tile pays for standing by wonders, culture and renown
    together: what computer players and citizen placement weigh it at."""
    return sum(tile_wonder_bonus(t, wonder_keys, works))


def heritage_spot(empire, world, k, imp="heritage"):
    """True if a Heritage Site could go on tile k: beside a natural wonder, or
    beside one of this empire's finished wonders. 0.49+ games (works) split
    them: a Heritage Site beside your own wonder, a National Park beside a
    natural one."""
    t = world["tiles"].get(k)
    if not t or t.get("natural_wonder"):
        return False
    if works_game(empire):
        if imp == "national_park":
            return bool(t.get("near_wonder")) or kits.wild_spot(empire, world, k)
        if imp != "heritage":
            return False
    elif imp != "heritage":
        return False
    elif t.get("near_wonder"):
        return True
    wonders = set(empire.get("wonder_tiles") or {})
    return any(mapgen.key(*n) in wonders for n in mapgen.neighbors(t["q"], t["r"]))


def capital_boost(empire):
    """0.50+ games: the capital's Palace (rules.CAPITAL_PALACE_PROD)."""
    return bool((empire or {}).get("capital_boost"))


def is_capital(empire, city):
    """Is this city the empire's capital (its first)? Matched by id, so a copy
    of the city counts too: the build forecast (hud) plays the coming reviews
    on copies, and an identity check there dropped the Palace from every
    capital's estimate."""
    return _same_city((empire.get("cities") or [None])[0], city)


def palace_prod(empire, city):
    """Production the Palace adds to each payout of this city (its capital only)."""
    if capital_boost(empire) and is_capital(empire, city):
        return rules.CAPITAL_PALACE_PROD
    return 0


def tile_pay(empire, world, k):
    """What the tile box shows for tile k: everything it hands over at each payout,
    in this game's units. Today's ash or flood doesn't count: they pass."""
    t = {x: v for x, v in world["tiles"][k].items() if x not in ("ashfall", "flooded")}
    effects = empire_effects(empire)
    out = tile_output(t, effects, empire)
    twice = 2 if t.get("resource") and t["resource"] == kits.doubled(empire) else 1
    out = {x: v * twice for x, v in out.items()}
    out["science"] = tile_science(t, station_tiles(empire)) * twice
    if not pays_nothing(t):
        if rules.river_tile(t):
            out["gold"] += 1
            out["food"] += effects.get("river_food", 0)
        out["culture"], out["renown"] = tile_wonder_bonus(t, set(empire.get("wonder_tiles") or {}), works_game(empire))
    food, prod = tile_mults(empire)
    out["food"] *= food
    out["prod"] *= prod
    out["science"] *= science_unit(empire)
    return out


def builder_gain(empire, world, k, do):
    """What a Builder's work (an improvement's id, or "upgrade") changes about what
    tile k pays, with every upgrade, wonder and country's power counted in:
    {"food": 6, "culture": -2}. Worked out on a copy."""
    after = dict(world, tiles=dict(world["tiles"]))
    t = after["tiles"][k] = dict(world["tiles"][k])
    if do == "upgrade":
        t["upgraded"] = True
    else:
        t.pop("upgraded", None)
        set_improvement(after, k, do)
        if do in rules.IMPROVEMENT_UPGRADES and special(empire, "locomotive"):
            t["upgraded"] = True            # the United Kingdom's comes upgraded
    was, now = tile_pay(empire, world, k), tile_pay(empire, after, k)
    out = {}
    for x in ("food", "prod", "gold", "science", "culture", "renown"):
        n = round(now.get(x, 0) - was.get(x, 0), 1)
        if n:
            out[x] = int(n) if n == int(n) else n
    return out


def city_tile_yields(empire, world, city):
    """Base income from worked tiles before today's review multiplier."""
    out = {"food": 0.0, "prod": 0.0, "gold": 0.0}
    effects = empire_effects(empire)
    wonder_keys = set(empire.get("wonder_tiles") or {})
    stations = station_tiles(empire)
    renown = wonder_culture = science = 0.0
    double = kits.doubled(empire)
    centre = world["tiles"].get(mapgen.key(city["q"], city["r"]))
    if centre:
        cy = rules.tile_yields(centre["terrain"], centre["resource"], None,
                               centre.get("yield_var"))
        out["food"] += max(cy["food"], 2)   # city centre guarantees 2 food
        out["prod"] += max(cy["prod"], 1) + palace_prod(empire, city)
    alone = kits.idle_camps(empire, world, city)
    for k in list(city.get("worked", [])) + alone if alone else city.get("worked", []):
        t = world["tiles"].get(k)
        if not t:
            continue
        if t.get("owner") not in (None, empire["uid"]):
            continue          # taken by another player since it was assigned
        y = tile_output(t, effects, empire)
        twice = 2 if double and t.get("resource") == double else 1
        for res in out:
            out[res] += y[res] * twice
        if pays_nothing(t):
            continue
        if rules.river_tile(t):
            out["gold"] += 1
            out["food"] += effects.get("river_food", 0)
        c_near, r_near = tile_wonder_bonus(t, wonder_keys, works_game(empire))
        renown += r_near
        science += tile_science(t, stations) * twice
        wonder_culture += c_near
    own = special_city_yields(empire, world, city) if empire.get("country_craft") else {}
    out["prod"] += own.get("prod", 0)
    out["gold"] += own.get("gold", 0)
    renown += own.get("renown", 0)
    out["food"] *= 1.0 + city_building_effect(city, "local_food_mult")
    out["gold"] *= 1.0 + city_building_effect(city, "gold_mult")
    out["renown"] = renown
    out["science"] = science * science_unit(empire) + own.get("science", 0)      # beside some natural wonders (0.64+)
    out["culture"] = wonder_culture + own.get("culture", 0)      # beside wonders, unimproved (Works games)
    return out


def tiles_per_day():
    """How many times a day a worked tile pays at a normal day's reviews."""
    return int(round(1.0 / rules.MOVE_TICK_FRACTION))


def tile_tick_share(tick_index, full_ticks=None):
    """What a tile pays on the `tick_index`-th tick of the day (0-based).

    Full yield up to twice your usual day's reviews (FULL_VALUE_PACE), half for
    ticks past it, and a quarter past QUARTER_PACE times your usual day.
    `full_ticks`: the tick count where half pay starts (tile_shares).
    """
    if tick_index >= int(round(tiles_per_day() * rules.QUARTER_PACE)):
        return rules.QUARTER_SHARE
    full = int(round(full_ticks if full_ticks is not None else tiles_per_day() * rules.FULL_VALUE_PACE))
    return 1.0 if tick_index < full else rules.TILE_YIELD_OVER_TARGET_SHARE


def tile_tick_yields(empire, world, city):
    """What this city's worked tiles hand over each MOVE_TICK_FRACTION of reviews,
    with the city's own production bonus and the empire's gold bonus applied."""
    ty = city_tile_yields(empire, world, city)
    effects = nonbuilding_effects(empire)
    gold_mult = 1.0 + effects.get("gold_mult", 0.0)
    food_mult, prod_mult = tile_mults(empire)
    if tile_production(empire):
        # The empire's food and production bonuses (Machinery, Eurekas) worked
        # on review yields; here tiles are where food and production come from.
        food_mult *= 1.0 + effects.get("food_mult", 0.0)
        prod_mult *= 1.0 + effects.get("prod_mult", 0.0)
    out = {"food": ty["food"] * food_mult,
           "prod": ty["prod"] * prod_mult * city_production_multiplier(city),
           "gold": ty["gold"] * gold_mult,
           "renown": ty["renown"],
           "science": ty["science"],
           # Culture buildings' share of the production, and tiles beside wonders.
           "culture": tile_culture(empire, city, ty["prod"]) + ty.get("culture", 0.0)}
    more = kits.city_boost(empire, city)               # Turkey
    return {k: v * more for k, v in out.items()} if more != 1.0 else out


def tile_culture(empire, city, tile_prod):
    """tile_production games: culture a city's culture buildings make from one
    payout of its tiles (base tile production, before production bonuses)."""
    if not tile_production(empire):
        return 0.0
    # Raw tile production at the 0.40 multiple: prod_par games pay the same
    # culture for half the production (their buildings say twice the rate).
    return (tile_prod * rules.TILE_PROD_MULT * city_culture_rate(city, empire) * rules.TILE_CULTURE_SCALE
            * culture_mult(empire))


def wheel_steps(empire):
    """The Wheel speeds up unit steps only. Before 0.51 worked tiles paid on the
    step tick, so it made them pay 50% more often too (never meant); from 0.54.9
    every game pays tiles on their own tick. (The game's "wheel_steps" flag
    still prices the Trial: every game keeps the price it was made with.)"""
    return True


def tile_tick_size(empire):
    """Reviews per tile payout: MOVE_TICK_FRACTION of your usual day (0.51+
    games), or the step tick, The Wheel and all, before."""
    if not wheel_steps(empire):
        return tick_size(empire)
    return max(1.0, yields.effective_baseline(empire["baseline"]) * rules.MOVE_TICK_FRACTION)


def tile_max_ticks(empire):
    """Tile payouts a day at most: no real limit from 0.56.18 (a quarter each
    past QUARTER_PACE)."""
    return rules.TILE_PAYOUTS_MAX


def quarter_ticks():
    """The tile payout from which everything pays a quarter."""
    return int(round(tiles_per_day() * rules.QUARTER_PACE))


def tile_progress(empire):
    """0.51+ games: tile payouts reached today (fractional)."""
    return min(empire.get("reviews_today", 0) / tile_tick_size(empire), float(tile_max_ticks(empire)))


def tile_ticks_paid(empire):
    """Whole tile payouts already made today (games before tiles_by_card)."""
    if not wheel_steps(empire):
        return int(empire.get("move_ticks_today", 0))
    return int(empire.get("tile_ticks_today", empire.get("move_ticks_today", 0)))


def pay_tile_tick(empire, world, start, end):
    """Give every city the payouts from the `start`-th to the `end`-th tick of
    the day: every MOVE_TICK_FRACTION of your usual reviews, a worked tile hands
    over its whole yield."""
    return pay_tiles(empire, world, sum(tile_tick_share(i, half_full_ticks(empire))
                                        for i in range(start, max(start, end))))


def tile_share_between(start, end, full_ticks=None):
    """Tile payouts owed between two (fractional) points in the day's ticks:
    a tick pays in full up to FULL_VALUE_PACE (or `full_ticks`), at half after it."""
    share, t = 0.0, start
    while t < end - 1e-12:
        nxt = min(end, math.floor(t + 1e-9) + 1.0)
        share += (nxt - t) * tile_tick_share(int(math.floor(t + 1e-9)), full_ticks)
        t = nxt
    return share


def tile_shares(empire, start, end):
    """(food and gold share, production and culture share) of the tile payouts
    between two points in the day's ticks. prod_par games halve production past
    your usual day (PROD_FULL_PACE_PAR)."""
    if not empire.get("prod_par"):
        share = tile_share_between(start, end, half_full_ticks(empire))
        return share, share
    per_day = tiles_per_day() * (1.0 if wheel_steps(empire) else
                                 1.0 + empire_effects(empire).get("move_speed", 0.0))
    return (tile_share_between(start, end, per_day * full_pace(empire)),
            tile_share_between(start, end, per_day * rules.PROD_FULL_PACE_PAR))


def tiles_by_card(empire):
    """0.40+ games pay worked tiles a little on every card (the same total as a
    whole payout every MOVE_TICK_FRACTION of your reviews), not in lumps."""
    return tile_production(empire)


def _whole(city, key, amount):
    """tiles_by_card games pay in whole units: the city keeps the fraction and
    pays it once it rounds up, so 10 production over 100 cards comes as 1
    every 10 cards, never 0.1 a card. Totals are unchanged."""
    carry = city.setdefault("tile_carry", {})
    exact = carry.get(key, 0.0) + amount
    paid = math.floor(exact + 0.5 + 1e-9)
    carry[key] = exact - paid
    return float(paid)


# Computer players only (ai.play_reviews): between two of their turns nothing but
# their own cities changes what a tile pays, so each city's payout is worked out
# once and kept until something it depends on does. None: work it out every time.
_TICKS = None


def remember_ticks(on):
    global _TICKS
    _TICKS = {} if on else None


def _tick_yields(empire, world, city):
    kept = _TICKS
    if kept is None:
        return tile_tick_yields(empire, world, city)
    sig = (tuple(city.get("worked") or ()), city.get("pop"), len(city.get("buildings") or ()),
           len((empire.get("techs") or {}).get("researched") or ()), len(empire.get("wonders") or ()),
           len(empire.get("natural_wonders") or ()), len(empire["cities"]), trial_done(empire), empire.get("day"), kits.sig(empire))
    k = (id(empire), city["id"])
    hit = kept.get(k)
    if hit is None or hit[0] != sig:
        hit = kept[k] = (sig, tile_tick_yields(empire, world, city))
    return hit[1]


def pay_tiles(empire, world, share, prod_share=None):
    """Give every city `share` payouts of its worked-tile yield (`prod_share`
    of its production and the culture made from it, when that differs)."""
    if prod_share is None:
        prod_share = share
    if share <= 0 and prod_share <= 0:
        return []
    msgs = []
    note_foxglove(empire, world)
    whole = tiles_by_card(empire)
    for c in empire.get("cities") or []:
        ty = _tick_yields(empire, world, c)
        # Computer players only (ai.BOT_YIELD_BOOST): food, production and gold,
        # not the culture made from them (that doubled up for Renown).
        boost = 1.0 + float(empire.get("bot_boost") or 0.0)
        got = {k: (ty.get(k) or 0.0) * (prod_share if k in ("prod", "culture") else share)
                  * (boost if k in ("food", "prod", "gold") else 1.0)
               for k in ("food", "prod", "gold", "culture", "renown", "science")}
        if whole:
            got = {k: _whole(c, k, v) for k, v in got.items()}
        c["food_stored"] = c.get("food_stored", 0.0) + got["food"]
        c["prod_stored"] = c.get("prod_stored", 0.0) + got["prod"] - kits.put_away(empire, got["prod"])
        empire["resources"]["gold"] = empire["resources"].get("gold", 0.0) + got["gold"]
        cap_gold(empire)
        if got["culture"]:
            empire["resources"]["culture"] = empire["resources"].get("culture", 0.0) + got["culture"]
            today = empire.setdefault("today", {r: 0.0 for r in RESOURCES})
            today["culture"] = today.get("culture", 0.0) + got["culture"]
            _culture_renown(empire, got["culture"])
        if got["renown"]:
            add_renown(empire, got["renown"])      # tiles by wonders: renown only
        if got["science"]:                         # tiles by natural wonders (0.64+)
            today = empire.setdefault("today", {r: 0.0 for r in RESOURCES})
            today["science"] = today.get("science", 0.0) + got["science"]
            msgs.extend(apply_science(empire, empire["resources"].get("science", 0.0) + got["science"]))
        msgs.extend(advance_queue(empire, world, c, c["prod_stored"]))
        msgs.extend(_check_growth(empire, world, c))
    kits.unload(empire)                # India: what the treasury had no room for
    pay_works(empire, prod_share)      # 0.49+: Works earn Renown at the production pace
    pay_interest(empire, share)        # 0.56.4: a Stock Exchange, at the gold pace
    return msgs


def interest_per_tick(empire, effects=None):
    """Gold one tile payout's interest would bring now: the Stock Exchange's
    rate on the gold held, up to the treasury limit."""
    effects = empire_effects(empire) if effects is None else effects
    # Its own effect: Big Ben's and the Ha Long Bay's gold_interest is paid
    # overnight (yields.overnight_treasury), not with each payout.
    rate = min(effects.get("stock_interest", 0.0), rules.STOCK_INTEREST)
    if rate <= 0:
        return 0.0
    held = min(max(0.0, empire["resources"].get("gold", 0.0)), treasury_limit(empire, effects))
    return held * rate


def pay_interest(empire, share):
    """Pay `share` tile payouts of interest, in whole gold on by-card games."""
    amount = interest_per_tick(empire) * share
    if amount <= 0:
        return 0.0
    if tiles_by_card(empire):
        amount = _whole(empire, "interest", amount)
    if amount:
        empire["resources"]["gold"] = empire["resources"].get("gold", 0.0) + amount
        cap_gold(empire)
        empire["interest_today"] = empire.get("interest_today", 0.0) + amount
    return amount


def tile_production(empire):
    """0.40+ games: food and production come from worked tiles, paced by reviews."""
    return bool(empire.get("tile_production"))


def prod_unit(empire):
    """0.44+ games (prod_par): tiles pay production 1:1, like food and gold, so
    production comes in half the old amounts and everything priced in it is
    halved to match: costs, chops, a city's nightly production, villages. What
    turns production into something else (rush-buying, conversions, culture
    buildings) pays twice as much per point, so a point is worth what two were.
    Wonders cost more besides (WONDER_COST_MULT): they had become cheaper than
    a Library."""
    return rules.PROD_PAR_UNIT if empire.get("prod_par") else 1.0


def convert_to_prod_par(empire):
    """Move a game already being played onto 0.44 production (prod_par), once.

    Everything the empire holds in production is halved with the unit, so a
    half-built Library is still half built and nothing finishes early: saved
    and queued production, shelved progress, a Settler's locked price, and the
    running wonder totals. The Trial takes the 0.44 price.
    """
    if empire.get("prod_par"):
        return
    unit = rules.PROD_PAR_UNIT
    for c in empire.get("cities") or []:
        c["prod_stored"] = c.get("prod_stored", 0.0) * unit
        for q in c.get("queue") or []:
            q["progress"] = q.get("progress", 0.0) * unit
            if "locked_cost" in q:
                q["locked_cost"] = q["locked_cost"] * unit
        c["shelved"] = {k: v * unit for k, v in (c.get("shelved") or {}).items()}
        if (c.get("tile_carry") or {}).get("prod"):
            c["tile_carry"]["prod"] *= unit
    empire["wonder_production"] = empire.get("wonder_production", 0.0) * unit
    empire["wonder_help"] = {k: v * unit for k, v in (empire.get("wonder_help") or {}).items()}
    empire["wonder_costs"] = {k: v * unit for k, v in (empire.get("wonder_costs") or {}).items()}
    empire["trial_science_cost"] = rules.MISSION_SCIENCE_BASE_PAR
    empire["prod_par"] = True


def tile_mults(empire):
    """(food, production) multiples worked tiles pay in this game."""
    if tile_production(empire):
        return rules.TILE_FOOD_MULT, rules.TILE_PROD_MULT * prod_unit(empire)
    return 1.0, 1.0


def scaled_yields(empire, ys):
    """A tile's food/production/gold as it pays in this game (tile_mults)."""
    fm, pm = tile_mults(empire)
    out = dict(ys or {})
    for k, m in (("food", fm), ("prod", pm), ("science", science_unit(empire))):
        if out.get(k):
            v = out[k] * m
            out[k] = int(v) if float(v).is_integer() else round(v, 1)
    return out


def improvement_desc(empire, imp, terrain=None):
    """An improvement's description with what it really pays in this game."""
    spec = improvement_spec(empire, imp)
    if terrain == "coast" and spec.get("sea"):
        spec = rules.improvement_at(imp, terrain)
    text = " ".join((texts.data().get("improvement." + imp) or "").split())
    return texts.fill(text, scaled_yields(empire, spec)) if text else spec.get("desc", "")


def review_shares(empire, world, cities=None):
    """(production shares, food shares) of each review for each city.

    tile_production games: none -- reviews pay food and production only through
    the tiles. Older games split one review between cities by weight, with the
    Focus city tripled.
    """
    cities = empire.get("cities") or [] if cities is None else cities
    if tile_production(empire):
        zeros = [0.0] * len(cities)
        return zeros, zeros
    weights = [city_weight(empire, world, c) for c in cities]
    total = sum(weights) or 1.0
    shares = [w / total for w in weights]
    return shares, shares


def city_weight(empire, world, city):
    """Share of empire review-production this city receives."""
    weight = 1.0 + city_tile_yields(empire, world, city)["prod"]
    if city["id"] == empire.get("production_focus"):
        weight *= rules.PRODUCTION_FOCUS_MULT
    return weight


def city_local_production(city, empire=None):
    """Production a city creates for itself each night, before local bonuses."""
    return ((rules.CITY_PRODUCTION_BASE
             + (int(city.get("pop", 1)) // 2) * rules.CITY_PRODUCTION_PER_2_POP)
            * (prod_unit(empire) if empire else 1.0))


def city_production_multiplier(city):
    """Production bonuses belonging only to this city, such as its Workshop."""
    return 1.0 + sum(rules.BUILDINGS.get(b, {}).get("effect", {}).get("local_prod_mult", 0.0) * wonder_boost(city, b)
                     for b in city.get("buildings", []))


def building_culture_rate(empire, building):
    """Share of production one culture building turns into culture (0.45+ games
    rate the Monument, Amphitheater and Hall of Records a little lower)."""
    rate = rules.BUILDINGS.get(building, {}).get("effect", {}).get("culture_rate", 0.0)
    if rate and dear_techs(empire):
        rate = rules.CULTURE_RATE_045.get(building, rate)
    return rate


def city_culture_rate(city, empire=None):
    """Share of this city's review production that also comes out as culture."""
    rate = sum(building_culture_rate(empire, b) * wonder_boost(city, b) for b in city.get("buildings", []))
    spec = special(empire, "forum")
    if spec and special_site(empire, city):
        rate += spec["rate"] * beside_count(empire, {"tiles": empire["building_tiles"]}, special_site(empire, city))
    return rate


def food_to_grow(pop, empire=None):
    """Food for the next citizen. Tuned flatter than it was: the old curve rose
    faster than a citizen's worth, so cities stalled and food stopped meaning
    anything past the early game. The Hanging Gardens cut it (growth_food_cut)."""
    need = rules.GROWTH_BASE + rules.GROWTH_PER_POP * pop + rules.GROWTH_PER_POP_SQUARED * pop * pop
    if pop > rules.GROWTH_STEEP_FROM:          # every game from 0.54.9 (prod_par games before)
        need *= (1.0 + rules.GROWTH_STEEP_RATE) ** (pop - rules.GROWTH_STEEP_FROM)
    if empire:
        need *= 1.0 - min(0.75, empire_effects(empire).get("growth_food_cut", 0.0))
        need *= rules.country_pace(empire, "growth")
    return int(round(need))


def wonder_in_game(empire, wonder_id):
    """False for a wonder this game's rules don't have (rules.GATED_WONDERS)."""
    flag = rules.GATED_WONDERS.get(wonder_id)
    return not flag or bool(empire.get(flag))


# ---------------------------------------------------------------------------
# Build queue
# ---------------------------------------------------------------------------

def item_cost(empire, kind, item_id):
    """What an item costs this empire right now.

    Wonders scale with game length, and each wonder you already own makes the
    next one dearer, so a runaway leader slows down.
    """
    spec = _table(kind).get(item_id)
    if not spec:
        return None
    cost = float(special_item(empire, kind, item_id).get("cost") or spec["cost"]) if empire.get("country_kit") else float(spec["cost"])
    if kind == "building":
        cost *= kits.kaizen(empire, item_id)
    if kind == "building" and item_id == "research_lab" and lab_trades_gold(empire):
        cost = float(rules.LAB_COST_REWORK)
    if kind == "unit" and item_id == "settler" and empire.get("prod_par"):
        # Each Settler you have makes the next dearer, compounding (the
        # Pyramids of Giza halves the growth); prod_par pricing follows.
        fx = empire_effects(empire)
        growth = rules.SETTLER_GROWTH_PAR * (1.0 - min(0.9, fx.get("settler_growth_cut", 0.0)))
        cost = rules.PAIRED_SETTLER_BASE * (1.0 + growth) ** settlers_held(empire)
        cost *= 1.0 - min(0.75, fx.get("settler_discount", 0.0))
    elif kind == "unit" and item_id == "settler":
        if empire.get("paired_provinces") or empire.get("territory_frontier"):
            cost = rules.PAIRED_SETTLER_BASE + rules.PAIRED_SETTLER_STEP * max(0, len(empire.get("cities", [])) - 1)
        else:
            cost += rules.SETTLER_COST_PER_EXTRA_CITY * max(0, len(empire.get("cities", [])) - 1)
        cost *= 1.0 - min(0.75, empire_effects(empire).get("settler_discount", 0.0))
    if kind == "unit" and empire.get("country_kit") and special_item(empire, "unit", item_id):
        cost *= rules.country_pace(empire, "unit")
    if kind == "wonder":
        days = empire.get("target_days") or rules.WONDER_COST_BASE_DAYS
        cost *= days / float(rules.WONDER_COST_BASE_DAYS)
        owned = len([w for w in empire.get("wonders", []) if w != item_id])
        cost *= 1.0 + rules.WONDER_COST_STEP * owned
        if item_id in (empire.get("rival_wonders") or []):
            cost *= 1.0 + rules.WONDER_COPY_PENALTY   # someone else finished it first
    if kind == "project" and spec.get("victory"):
        days = empire.get("target_days") or rules.TARGET_GAME_DAYS
        if trial_unlocks(empire):
            cost = trial_phase_cost(empire)
        elif science_trial(empire):
            cost = float(empire.get("trial_science_cost") or rules.MISSION_SCIENCE_BASE_BEFORE_038) * science_unit(empire)
            if science_rework(empire):
                cost *= rules.SCIENCE_REWORK_TRIAL_MULT
            cost *= rules._days_factor(days, rules.MISSION_SCIENCE_EXPONENT_045 if dear_techs(empire)
                                       else rules.MISSION_SCIENCE_EXPONENT)
        else:
            cost *= rules._days_factor(days, rules.MISSION_DAYS_EXPONENT)
        cost *= 1.0 - min(0.75, empire_effects(empire).get("mission_discount", 0.0))
    if kind == "project" and spec.get("spy"):
        cost *= 1.0 + rules.SPY_COST_STEP * int(empire.get("spies_built") or 0)
        if dear_techs(empire):
            cost *= rules.SPY_COST_MULT_045
        if any("observatory" in (c.get("buildings") or []) for c in empire.get("cities") or []):
            cost *= 1.0 - rules.SPY_OBSERVATORY_DISCOUNT
    if empire.get("prod_par") and not (kind == "project" and spec.get("victory")):
        # Priced in the 1:1 production of prod_par games (the Trial is science).
        cost *= prod_unit(empire) * (rules.WONDER_COST_MULT if kind == "wonder" else 1.0)
    if kind == "wonder" and rules_052(empire):
        step = rules.WONDER_COST_STEP_052
        return float(step * math.floor(cost / step + 0.5))
    if kind == "project" and spec.get("spy") and spy_missions(empire):
        return float(rules.SPY_COST_056)      # 0.56+: a Spy can do a lot, so it costs a flat 50
    return float(round(cost))


def settlers_held(empire):
    """Settlers this empire has had a use of: cities past the capital, plus
    Settlers on the map and in a queue (so queuing several at once doesn't
    dodge the rising price)."""
    queued = sum(1 for c in empire.get("cities") or [] for q in c.get("queue") or []
                 if q.get("kind") == "unit" and q.get("id") == "settler")
    walking = sum(1 for u in empire.get("units") or [] if u.get("type") == "settler")
    return max(0, len(empire.get("cities") or []) - 1) + walking + queued


def queued_item_cost(empire, entry):
    """Cost of a queued item; a Settler keeps the price shown when queued."""
    cost = float(entry.get("locked_cost", item_cost(empire, entry["kind"], entry["id"])))
    if entry["kind"] == "wonder" and entry.get("site") and by_obelisk(empire, entry["site"]):
        cost = float(round(cost * (1.0 - special(empire)["wonder_cut"])))
    return cost


def by_obelisk(empire, k):
    """Egypt: a wonder on this tile would stand beside one of its Obelisks."""
    if not special(empire, "obelisk"):
        return False
    placed = empire.get("building_tiles") or {}
    return any(placed.get(n) == "monument" for n in mapgen.neighbor_keys(k))


def original_wonders(empire):
    """Wonders this empire finished first, which is what earns their bonus."""
    rivals = set(empire.get("rival_wonders") or [])
    return [w for w in empire.get("wonders", []) if w not in rivals]


def wonder_status(empire):
    """Victory progress: wonders built plus anything part-built."""
    built = list(dict.fromkeys(empire.get("wonders", [])))
    working = []
    for c in empire.get("cities", []):
        for q in c.get("queue", []):
            if q["kind"] == "wonder" and q["id"] not in built:
                working.append({"id": q["id"], "progress": round(q.get("progress", 0.0)),
                                "cost": item_cost(empire, "wonder", q["id"]), "city": c["name"]})
        for key, prog in (c.get("shelved") or {}).items():
            kind, wid = key.split(":", 1)
            if kind == "wonder" and wid not in built and prog > 0:
                working.append({"id": wid, "progress": round(prog), "shelved": True,
                                "cost": item_cost(empire, "wonder", wid), "city": c["name"]})
    best = max((w["progress"] / w["cost"] for w in working if w["cost"]), default=0.0)
    return {
        "built": built,
        "working": sorted(working, key=lambda w: -(w["progress"] / (w["cost"] or 1))),
        "production": round(empire.get("wonder_production", 0.0)),
        # whole wonders plus the best partial one, for a progress bar
        "progress": min(float(rules.WONDER_VICTORY_COUNT), len(built) + min(best, 0.99)),
    }


def has_won(empire):
    return len(set(empire.get("wonders", []))) >= rules.WONDER_VICTORY_COUNT


# ---------------------------------------------------------------------------
# Land: buying tiles with culture and taking them from other players
# ---------------------------------------------------------------------------

def total_land(world):
    return sum(1 for t in world["tiles"].values() if rules.is_land(t["terrain"]))


# A world's land tiles, kept per world (terrain never turns land into sea), so
# counting a player's land is one pass over them, not over every tile with a
# terrain lookup each (about a seventh of a simulated game's time).
_LAND_TILES = {}
_OWNER = operator.itemgetter("owner")


def _land_tiles(world):
    hit = _LAND_TILES.get(id(world))
    if hit is None or hit[0] is not world or hit[1] != len(world["tiles"]):
        if len(_LAND_TILES) >= 16:
            _LAND_TILES.clear()
        hit = _LAND_TILES[id(world)] = (world, len(world["tiles"]),
                                        [t for t in world["tiles"].values() if rules.is_land(t["terrain"])])
    return hit[2]


def land_count(uid, world):
    return list(map(_OWNER, _land_tiles(world))).count(uid)


def public_wonder_tiles(empire):
    built, building = wonder_tiles(empire)
    # wonder_kinds: which wonder stands (or is going up) on each tile, so other
    # players' maps draw its own art instead of a generic marker.
    return {"wonder_tiles": sorted(built), "wonder_building": sorted(building),
            "wonder_kinds": {k: w for k, w in sorted({**building, **built}.items())}}


def public_units(empire):
    """Where this empire's units are, for everyone else's map.

    Position, kind and id only -- never the goal or what it is carrying, so
    seeing a unit tells you it is there, not what it means to do.
    """
    return [{"id": u["id"], "type": u["type"], "q": u["q"], "r": u["r"]}
            for u in (empire.get("units") or [])][:40]


def public_cities(empire):
    """What other players need to know about your cities, including the land they guard."""
    return [{"name": c["name"], "q": c["q"], "r": c["r"], "pop": c["pop"],
             "worked": list(c.get("worked") or []),
             "walls": "walls" in (c.get("buildings") or [])}
            for c in empire.get("cities", [])]


def guard_reason(cities, k, fortified=(), wonders=(), building=(), building_tiles=()):
    """Why a tile can't be taken from the player who owns these cities, or None.

    wonders:  tiles with a finished wonder (safe for good)
    building: tiles a wonder is being built on, which only fortifying protects
    """
    if k in (fortified or ()):
        return texts.t("guard.fortified")
    if k in (wonders or ()):
        return texts.t("guard.wonder")
    if k in (building_tiles or ()):
        return texts.t("guard.building")
    q, r = mapgen.unkey(k)
    walls = rules.BUILDINGS["walls"]["effect"]["guard_radius"]
    near_city = [c for c in cities or [] if mapgen.distance((q, r), (c["q"], c["r"])) <= rules.CITY_GUARD_RADIUS]
    if near_city:
        return texts.t("guard.next_to_city", city=near_city[0].get("name") or texts.x("their city"))
    if k in (building or ()):
        return None       # a wonder being built is only safe if its tile is fortified
    # 0.56.4: a worked tile is no longer safe; the city re-homes its citizen.
    for c in cities or []:
        d = mapgen.distance((q, r), (c["q"], c["r"]))
        if c.get("walls") and d <= walls:
            return texts.t("guard.walls", city=c.get("name") or texts.x("Their city"))
    return None


def gold_land(empire):
    """0.39+ games: land is bought with gold, culture reaches it through a Mint,
    and gold over the treasury limit is lost."""
    return bool(empire.get("gold_land"))


def land_currency(empire):
    """"gold" or "culture": what this game's land is bought with."""
    return "gold" if gold_land(empire) else "culture"


def claim_cost(empire, taking=False):
    """Culture (gold in gold_land games) for the next tile. (Longer games raise
    the Frontier target instead.)"""
    if empire.get("paired_provinces") or empire.get("territory_frontier"):
        cost = rules.PAIRED_CLAIM_BASE + rules.PAIRED_CLAIM_STEP * empire.get("tiles_bought", 0)
    else:
        cost = rules.TILE_CLAIM_BASE + rules.TILE_CLAIM_STEP * empire.get("tiles_bought", 0)
    if taking:
        cost *= rules.TILE_TAKE_MULT
    cost *= 1.0 - min(0.75, empire_effects(empire).get("claim_discount", 0.0))
    if gold_land(empire):
        cost *= (rules.LAND_GOLD_PRICE_PAR if empire.get("prod_par") else
                 rules.LAND_GOLD_PRICE if empire.get("city_projects") else
                 rules.LAND_GOLD_PRICE_040 if tile_production(empire) else rules.LAND_GOLD_PRICE_039)
    return float(math.floor(cost + 0.5))   # round half up: round(8.5) is 8


def claim_radius(empire):
    return rules.CLAIM_RADIUS + int(empire_effects(empire).get("claim_radius_bonus", 0))


def check_claim(empire, world, k, rivals=(), fresh=(), ignore_cost=False, known=None):
    """Can this empire buy (or take) tile k right now? Returns (ok, reason, cost, owner).

    rivals: [{"uid", "name", "cities"}] with cities as from public_cities.
    fresh:  tiles that changed hands too recently to be taken again.
    known:  a dict to keep the reach and price in, when many tiles are checked in a row.
    """
    t = world["tiles"].get(k)
    if t is None:
        return False, texts.t("msg.off_map"), None, None
    me = empire["uid"]
    owner = t.get("owner")
    if owner == me:
        return False, texts.t("claim.own"), None, owner
    if t["terrain"] == "ocean":
        return False, texts.t("claim.ocean"), None, owner
    if not empire.get("cities"):
        return False, texts.t("claim.no_city"), None, owner
    q, r = mapgen.unkey(k)
    taking = owner is not None
    # An outpost reaches into another player's land: their tiles near it can be
    # taken without bordering them, at the normal price.
    reach = taking and any(mapgen.distance((q, r), (o["q"], o["r"])) <= rules.OUTPOST_REACH
                           for o in empire.get("outposts") or [])
    if not reach and not any((world["tiles"].get(mapgen.key(*nb)) or {}).get("owner") == me
                             for nb in mapgen.neighbors(q, r)):
        return False, texts.t("claim.not_adjacent"), None, owner
    known = {} if known is None else known
    radius = known.get("radius")
    if radius is None:
        radius = known["radius"] = claim_radius(empire)
    if not reach and not any(mapgen.distance((q, r), (c["q"], c["r"])) <= radius
                             for c in empire["cities"]):
        return False, texts.t("claim.too_far", tiles=radius), None, owner
    if not taking and blocked_by_outpost(empire, t):
        return False, texts.t("claim.outpost_blocks"), None, owner
    if taking:
        rival = next((p for p in rivals or () if p.get("uid") == owner), None)
        rival = rival or {}
        why = guard_reason(rival.get("cities"), k, rival.get("fortified"),
                           rival.get("wonder_tiles"), rival.get("wonder_building"),
                           rival.get("building_tiles"))
        if why:
            return False, why, None, owner
        if k in (fresh or ()):
            return False, texts.t("claim.fresh"), None, owner
    cost = known.get(taking)
    if cost is None:
        cost = known[taking] = claim_cost(empire, taking)
    if reach:
        cost = float(math.floor(claim_cost(empire) * rules.OUTPOST_TAKE_MULT + 0.5))
    if empire.get("territory_frontier") and any(
            "survey_office" in (c.get("buildings") or []) and
            mapgen.distance((q, r), (c["q"], c["r"])) <= rules.SURVEY_CLAIM_RADIUS
            for c in empire["cities"]):
        cost = float(math.floor(cost * (1.0 - rules.SURVEY_CLAIM_DISCOUNT) + 0.5))
    if not taking and empire.get("free_claims"):
        cost = 0.0                  # a Land Office's (rules.SPECIALS)
    have = land_budget(empire)
    if not ignore_cost and have < cost:
        return False, texts.t("claim.cant_afford_gold" if gold_land(empire) else "claim.cant_afford",
                              cost=round(cost), have=round(have)), cost, owner
    return True, "", cost, owner


def land_budget(empire):
    """What you can put into land: your gold in gold_land games; otherwise your
    culture, plus gold at LAND_GOLD_PER_CULTURE when gold may top it up."""
    if gold_land(empire):
        return empire["resources"].get("gold", 0.0)
    culture = empire["resources"].get("culture", 0.0)
    rate = rules.LAND_GOLD_PER_CULTURE
    return culture + (empire["resources"].get("gold", 0.0) / rate if rate else 0.0)


def claim_tile(empire, world, k, rivals=(), fresh=()):
    """Spend culture on tile k. Returns (ok, message, info) where info records the
    purchase so it can be refunded if the server turns it down."""
    ok, why, cost, owner = check_claim(empire, world, k, rivals, fresh)
    if not ok:
        return False, why, None
    # Gold in gold_land games. Otherwise culture first, and gold covers the
    # rest when it's allowed to (LAND_GOLD_PER_CULTURE).
    res = empire["resources"]
    if gold_land(empire):
        culture_paid, gold_paid = 0.0, cost
    else:
        culture_paid = min(res.get("culture", 0.0), cost)
        gold_paid = (cost - culture_paid) * (rules.LAND_GOLD_PER_CULTURE or 0.0)
    res["culture"] = res.get("culture", 0.0) - culture_paid
    res["gold"] = res.get("gold", 0.0) - gold_paid
    free = bool(not owner and empire.get("free_claims"))
    if free:
        empire["free_claims"] -= 1         # and the next one costs no more for it
        empire["free_claimed"] = empire.get("free_claimed", 0) + 1
    else:
        empire["tiles_bought"] = empire.get("tiles_bought", 0) + 1
    world["tiles"][k]["owner"] = empire["uid"]
    if k in (empire.get("lapsed") or []):
        empire["lapsed"].remove(k)
    for c in cities_reaching(empire, world, k):
        reassign_worked(empire, world, c)
    if owner:
        name = next((p.get("name") for p in rivals or () if p.get("uid") == owner), None) or texts.x("another player")
        msg = texts.t("claim.took", player=name, cost=round(cost), currency=texts.x(land_currency(empire)))
    else:
        msg = texts.t("special.land_office.claimed", left=empire["free_claims"]) if free else texts.t("claim.claimed", cost=round(cost), currency=texts.x(land_currency(empire)))
    return True, msg, {"key": k, "from": owner, "cost": cost, "t": int(time.time()),
                       "culture": culture_paid, "gold": gold_paid, "free": free}


def fortify_cost(empire):
    return rules.FORTIFY_GOLD_BASE + rules.FORTIFY_GOLD_STEP * len(empire.get("fortified") or [])


def check_fortify(empire, world, k):
    """Can this tile be fortified now? (ok, reason, gold cost)"""
    t = world["tiles"].get(k)
    cost = fortify_cost(empire)
    if t is None or t.get("owner") != empire["uid"]:
        return False, texts.t("fortify.not_yours"), cost
    if k in (empire.get("fortified") or []):
        return False, texts.t("fortify.already"), cost
    q, r = mapgen.unkey(k)
    if pillage_game(empire):
        # 0.47+: no Walls building; Masonry lets you fortify any tile of yours.
        if rules.FORTIFY_TECH not in empire["techs"]["researched"]:
            return False, texts.t("fortify.needs_tech", tech=rules.TECHS[rules.FORTIFY_TECH]["name"]), cost
        if any((c["q"], c["r"]) == (q, r) for c in empire.get("cities", [])):
            return False, texts.t("fortify.city"), cost
    else:
        walled = [c for c in empire.get("cities", []) if "walls" in (c.get("buildings") or [])
                  and mapgen.distance((q, r), (c["q"], c["r"])) <= rules.FORTIFY_RADIUS]
        if not walled:
            return False, texts.t("fortify.needs_walls", tiles=rules.FORTIFY_RADIUS), cost
    if empire["resources"].get("gold", 0.0) < cost:
        return False, texts.t("fortify.cant_afford", cost=round(cost), have=round(empire["resources"].get("gold", 0.0))), cost
    return True, "", cost


def fortifiable_tiles(empire, world):
    """Tiles of yours that could be fortified now, cost aside."""
    if pillage_game(empire):
        if rules.FORTIFY_TECH not in empire["techs"]["researched"]:
            return []
        centres = [(c["q"], c["r"], 0) for c in empire.get("cities", [])]
        keys = {k for k, t in world["tiles"].items() if t.get("owner") == empire["uid"]}
        keys -= {mapgen.key(q, r) for q, r, _ in centres}
    else:
        keys = {mapgen.key(q, r) for c in empire.get("cities", []) if "walls" in (c.get("buildings") or [])
                for q, r in mapgen.workable_tiles(c["q"], c["r"], rules.FORTIFY_RADIUS)
                if (world["tiles"].get(mapgen.key(q, r)) or {}).get("owner") == empire["uid"]}
    return sorted(keys - set(empire.get("fortified") or []))


def fortify_tile(empire, world, k):
    ok, why, cost = check_fortify(empire, world, k)
    if not ok:
        return False, why
    empire["resources"]["gold"] -= cost
    empire.setdefault("fortified", []).append(k)
    building = wonder_tiles(empire)[1]
    if k in building:
        return True, texts.t("fortify.done_wonder", cost=round(cost), wonder=rules.WONDERS[building[k]]["name"])
    return True, texts.t("fortify.done", cost=round(cost))


def refund_claim(empire, info):
    # Older saves recorded only the cost, all of it culture.
    culture = info.get("culture", info.get("cost")) or 0.0
    empire["resources"]["culture"] = empire["resources"].get("culture", 0.0) + culture
    empire["resources"]["gold"] = empire["resources"].get("gold", 0.0) + (info.get("gold") or 0.0)
    if info.get("free"):
        empire["free_claims"] = int(empire.get("free_claims") or 0) + 1
        empire["free_claimed"] = max(0, empire.get("free_claimed", 0) - 1)
    else:
        empire["tiles_bought"] = max(0, empire.get("tiles_bought", 0) - 1)


def claimable_tiles(empire, world, rivals=(), fresh=()):
    """Every tile you could buy or take right now if you had the culture: key -> cost."""
    out = {}
    seen, known = set(), {}
    centres = [(c["q"], c["r"], claim_radius(empire)) for c in empire.get("cities", [])]
    centres += [(o["q"], o["r"], rules.OUTPOST_REACH) for o in empire.get("outposts") or []]
    for cq, cr, radius in centres:
        for q, r in mapgen.workable_tiles(cq, cr, radius):
            k = mapgen.key(q, r)
            if k in seen:
                continue
            seen.add(k)
            ok, _why, cost, owner = check_claim(empire, world, k, rivals, fresh, ignore_cost=True, known=known)
            if ok:
                out[k] = {"cost": cost, "take": owner is not None}
    return out


# ---------------------------------------------------------------------------
# Outposts
# ---------------------------------------------------------------------------

def outpost_zone(outposts):
    """Tiles next to these outposts: {key: True}."""
    zone = set()
    for o in outposts or []:
        for q, r in mapgen.workable_tiles(o["q"], o["r"], rules.OUTPOST_RADIUS):
            if (q, r) != (o["q"], o["r"]):
                zone.add(mapgen.key(q, r))
    return zone


def mark_outposts(world, players):
    """Tag each tile next to someone's outpost with that player (tile["zoc"])."""
    for t in world["tiles"].values():
        t.pop("zoc", None)
    for p in players:
        for k in outpost_zone(p.get("outposts")):
            t = world["tiles"].get(k)
            if t is not None and "zoc" not in t:
                t["zoc"] = p["uid"]


def check_outpost(empire, world, unit, rivals=()):
    """Can this Outpost unit be planted where it stands? (ok, reason)"""
    k = mapgen.key(unit["q"], unit["r"])
    t = world["tiles"].get(k)
    if t is None or not rules.is_land(t["terrain"]):
        return False, texts.t("outpost.land_only")
    if t.get("owner") is not None:
        return False, texts.t("outpost.open_only")
    if rules.OUTPOST_MAX is not None and len(empire.get("outposts") or []) >= rules.OUTPOST_MAX:
        return False, texts.t("outpost.max", max=rules.OUTPOST_MAX)
    if blocked_by_outpost(empire, t):
        return False, texts.t("outpost.next_to_other")
    for p in rivals or ():
        for c in p.get("cities") or []:
            if mapgen.distance((unit["q"], unit["r"]), (c["q"], c["r"])) < rules.OUTPOST_CITY_GAP:
                return False, texts.t("outpost.too_close", city=c.get("name") or texts.x("their city"),
                                      tiles=rules.OUTPOST_CITY_GAP)
    return True, ""


def plant_outpost(empire, world, unit_id, rivals=()):
    u = find_unit(empire, unit_id)
    if not u or u["type"] != "outpost":
        return False, texts.t("outpost.not_outpost")
    ok, why = check_outpost(empire, world, u, rivals)
    if not ok:
        return False, why
    k = mapgen.key(u["q"], u["r"])
    world["tiles"][k]["owner"] = empire["uid"]
    empire.setdefault("outposts", []).append({"q": u["q"], "r": u["r"]})
    empire["units"].remove(u)
    for zk in outpost_zone([{"q": u["q"], "r": u["r"]}]):
        t = world["tiles"].get(zk)
        if t is not None and "zoc" not in t:
            t["zoc"] = empire["uid"]
    return True, texts.t("outpost.planted")


def drop_lost_outposts(empire, world):
    """Outposts whose tile someone else now owns are gone."""
    kept = [o for o in empire.get("outposts") or []
            if (world["tiles"].get(mapgen.key(o["q"], o["r"])) or {}).get("owner") == empire["uid"]]
    lost = len(empire.get("outposts") or []) - len(kept)
    empire["outposts"] = kept
    return lost


# ---------------------------------------------------------------------------
# Builders
#
# Each charge is spent on the tile the Builder stands on: an improvement, chopping
# the forest for production, or helping a wonder being built there. What a
# Builder did to a tile is recorded in the empire ("improvements", "chopped") and
# shared with the other players, whose maps apply it with apply_tile_changes.
# ---------------------------------------------------------------------------

def apply_tile_changes(world, players):
    """Put everyone's chopped forests and improvements on this map.
    players: dicts with "chopped" (tile keys) and "improvements" (key -> id)."""
    players = [p for p in players if p]
    for p in players:
        for k in p.get("chopped") or []:
            t = world["tiles"].get(k)
            if t is not None and t["terrain"] == "forest":
                t["terrain"] = rules.CHOP_TO
                t["chopped"] = True
    for p in players:
        for k, imp in (p.get("improvements") or {}).items():
            t = world["tiles"].get(k)
            if (t is not None and not t.get("improvement") and imp in rules.IMPROVEMENTS
                    and t["terrain"] in rules.IMPROVEMENTS[imp]["terrain"]):
                set_improvement(world, k, imp)
    for p in players:
        for k in p.get("upgraded") or []:
            t = world["tiles"].get(k)
            if t is not None and t.get("improvement") in rules.IMPROVEMENT_UPGRADES:
                t["upgraded"] = True


# ---------------------------------------------------------------------------
# Volcanoes (0.42+ games)
# ---------------------------------------------------------------------------

def _paced_share(f, i):
    """A map share (drawn in VOLCANO_ERUPTIONS[i]) moved to the same place in
    VOLCANO_ERUPTIONS_PACED[i]. The maps stay as they are, so every client and
    the server agree on them whatever version made the game."""
    lo, hi = rules.VOLCANO_ERUPTIONS[min(i, len(rules.VOLCANO_ERUPTIONS) - 1)]
    plo, phi = rules.VOLCANO_ERUPTIONS_PACED[min(i, len(rules.VOLCANO_ERUPTIONS_PACED) - 1)]
    t = min(1.0, max(0.0, (f - lo) / (hi - lo))) if hi > lo else 0.0
    return plo + t * (phi - plo)


def eruption_days(fractions, target_days, paced=False):
    """The days a volcano erupts on, from the shares of the game the map gave it.
    Never the first day, and never twice on one day. In games with no last day
    (`paced`, 0.55.4+) both come earlier and the volcano keeps erupting every
    few days after them, up to rules.GAME_CAP_DAYS."""
    total = max(int(target_days or rules.TARGET_GAME_DAYS), rules.VOLCANO_FIRST_DAY)
    days = []
    for i, f in enumerate(fractions):
        share = _paced_share(f, i) if paced else f
        d = max(rules.VOLCANO_FIRST_DAY, int(math.ceil(share * total - 1e-9)))
        if days and d <= days[-1]:
            d = days[-1] + 1
        days.append(d)
    if paced and days:
        gap = max(rules.VOLCANO_REPEAT_MIN, int(round(rules.VOLCANO_REPEAT_SHARE * total)))
        gap += int(round((fractions[0] or 0) * 1000)) % 2      # half the volcanoes a day slower
        while days[-1] + gap <= rules.GAME_CAP_DAYS:
            days.append(days[-1] + gap)
    return days


def eruptions(world, target_days, up_to_day=None, paced=False):
    """[{"volcano": key, "day": d}] in day order, up to and including up_to_day."""
    out = []
    for k, fractions in sorted((world.get("volcanoes") or {}).items()):
        for d in eruption_days(fractions, target_days, paced):
            if up_to_day is None or d <= up_to_day:
                out.append({"volcano": k, "day": d})
    return sorted(out, key=lambda e: (e["day"], e["volcano"]))


def volcano_zone(world, k):
    """The land an eruption of volcano k scorches: the volcanic soil around it."""
    q, r = mapgen.unkey(k)
    return [mapgen.key(*n) for n in mapgen.neighbors(q, r)
            if (world["tiles"].get(mapgen.key(*n)) or {}).get("volcanic_soil")]


def ash_zone(world, k):
    """The land an eruption of volcano k drops ash on: its ring two tiles out
    (0.48+ maps mark it ash_ring; older maps have none)."""
    v = mapgen.unkey(k)
    return [mapgen.key(q, r) for q, r in mapgen.workable_tiles(v[0], v[1], 2)
            if mapgen.distance(v, (q, r)) == 2
            and (world["tiles"].get(mapgen.key(q, r)) or {}).get("ash_ring")]


def _settle_ash(world, day):
    """Ash from an eruption before `day` has settled: the half-yield day is
    over and the ground keeps ASH_SOIL."""
    for k in world.get("volcanoes") or {}:
        for z in ash_zone(world, k):
            t = world["tiles"][z]
            if t.get("ashfall") and t["ashfall"] < day:
                del t["ashfall"]
                t["ash_soil"] = True


def _eruption_safe(players, world=None):
    """City centres and wonders never burn, nor does Mexico's land in 0.70 games."""
    safe = set()
    for p in players:
        if world and (p.get("fireproof") or special(p, "fire_mountains")):
            safe.update(k for v in world["volcanoes"] for k in volcano_zone(world, v)
                        if world["tiles"][k].get("owner") == p.get("uid"))
        safe.update(mapgen.key(c["q"], c["r"]) for c in p.get("cities") or [] if "q" in c)
        safe.update(p.get("wonder_tiles") or ())
    return safe


def apply_eruptions(world, day, target_days, players, paced=False):
    """Scorch the land around every volcano that has erupted by `day`, except
    tiles someone has repaired since. players: dicts with "repaired" (tile key ->
    the day of the eruption it was repaired after), "cities" and "wonder_tiles".
    Safe to call again on a cached map: it sets or clears every zone tile."""
    if not world.get("volcanoes"):
        return
    players = [p for p in players if p]
    repaired = {}
    for p in players:
        for k, d in (p.get("repaired") or {}).items():
            repaired[k] = max(repaired.get(k, 0), int(d or 0))
    hit, ash_last = {}, {}
    for ev in eruptions(world, target_days, day, paced):
        world["tiles"][ev["volcano"]]["erupted"] = ev["day"]
        for k in volcano_zone(world, ev["volcano"]):
            hit[k] = max(hit.get(k, 0), ev["day"])
        for k in ash_zone(world, ev["volcano"]):
            ash_last.setdefault(k, []).append(ev["day"])
    # The ash ring (0.48+): half yield on an eruption's own day, ASH_SOIL after
    # any earlier one. Nothing to repair, so nobody's "repaired" matters here.
    for k in world["volcanoes"]:
        for z in ash_zone(world, k):
            t, days = world["tiles"][z], ash_last.get(z) or []
            if day in days:
                t["ashfall"] = day
            else:
                t.pop("ashfall", None)
            if any(d < day for d in days):
                t["ash_soil"] = True
            else:
                t.pop("ash_soil", None)
    safe = _eruption_safe(players, world)
    for k in world["volcanoes"]:
        for z in volcano_zone(world, k):
            t = world["tiles"][z]
            if z in hit and hit[z] > repaired.get(z, 0) and z not in safe:
                t["scorched"] = hit[z]
            else:
                t.pop("scorched", None)
            if repaired.get(z):
                t["fertile"] = True
            else:
                t.pop("fertile", None)


def next_eruption(world, target_days, k, day, paced=False):
    """The next day volcano k erupts after `day`, or None."""
    later = [d for d in eruption_days((world.get("volcanoes") or {}).get(k) or (), target_days, paced) if d > day]
    return later[0] if later else None


def flood_days(shares, target_days):
    """The days a river floods on, from the shares of the game the map gave it:
    never before FLOOD_FROM of the game has gone, and never twice in two days."""
    total = max(int(target_days or rules.TARGET_GAME_DAYS), 1)
    first = int(math.floor(rules.FLOOD_FROM * total + 1e-9)) + 1
    days = []
    for f in shares:
        d = max(first, rules.FLOOD_FIRST_DAY, int(math.ceil(f * total - 1e-9)))
        if days and d < days[-1] + 2:
            d = days[-1] + 2
        days.append(d)
    return days


def flood_proof(empire, world):
    """Tiles a flood does no harm to: those this empire holds in reach of a city
    with an Aqueduct, and the ground its cities stand on."""
    safe = set()
    for c in (empire or {}).get("cities") or []:
        if "q" not in c:
            continue
        safe.add(mapgen.key(c["q"], c["r"]))
        if rules.FLOOD_BUILDING in (c.get("buildings") or []) or kits.has(empire, "gift_of_the_nile"):
            safe.update(k for k in (mapgen.key(*n) for n in mapgen.workable_tiles(c["q"], c["r"]))
                        if (world["tiles"].get(k) or {}).get("owner") == empire.get("uid"))
    return safe


def apply_floods(world, day, target_days, empire=None, others=True):
    """0.64+ maps: the tiles beside a river pay nothing on the day it floods, and
    FLOOD_SOIL more ever after. Behind an Aqueduct they only gain. Safe to call
    again on a cached map: it sets or clears every tile of every river (or, with
    `others` off, every one no other player owns)."""
    if not world.get("floods"):
        return
    safe = flood_proof(empire, world)
    for river in world["floods"]:
        days = [d for d in flood_days(river["shares"], target_days) if d <= day]
        for k in river["tiles"]:
            t = world["tiles"][k]
            if not others and t.get("owner") not in (None, (empire or {}).get("uid")):
                continue            # players share one map in simulations: theirs is their own to work out
            t.pop("flooded", None)
            t.pop("silt", None)
            if days and (days[-1] < day or len(days) > 1 or k in safe):
                t["silt"] = True
            if days and days[-1] == day and k not in safe:
                t["flooded"] = day


def flood_warning(empire, world):
    """This empire's tiles that a flood will cover tomorrow."""
    if not empire or not world or not world.get("floods"):
        return []
    tomorrow, safe = empire.get("day", 1) + 1, flood_proof(empire, world)
    return sorted({k for river in world["floods"] if tomorrow in flood_days(river["shares"], empire.get("target_days"))
                   for k in river["tiles"] if world["tiles"][k].get("owner") == empire.get("uid") and k not in safe})


def flood(empire, world):
    """Rivers at the start of a day: floods that came, and a warning of one due
    tomorrow. Called at rollover; returns messages."""
    if not world or not world.get("floods"):
        return []
    day, me = empire.get("day", 1), empire["uid"]
    apply_floods(world, day, empire.get("target_days"), empire, others=False)
    msgs, safe = [], flood_proof(empire, world)
    for river in world["floods"]:
        days = flood_days(river["shares"], empire.get("target_days"))
        mine = [k for k in river["tiles"] if world["tiles"][k].get("owner") == me]
        if not mine or (day not in days and day - 1 not in days):
            continue
        for c in empire.get("cities", []):      # citizens leave flooded ground, and come back after
            reassign_worked(empire, world, c)
        wet = [k for k in mine if k not in safe]
        if day not in days:
            continue
        nile = kits.nile(empire, world, mine)
        msgs.append(nile or texts.t("flood.held" if not wet else "flood.came", tiles=len(wet or mine)))
        _popup(empire, {"kind": "flood", "key": (wet or mine)[0], "day": day, "tiles": len(wet), "held": not wet})
    soon = flood_warning(empire, world)
    if soon:
        msgs.append(texts.t("flood.soon", tiles=len(soon)))
    for m in msgs:
        empire.setdefault("eruption_notes", []).append(m)
        del empire["eruption_notes"][:-3]
    return msgs


def _building_city(empire, k, building):
    """The city a building on tile k belongs to: the nearest that has it."""
    q, r = mapgen.unkey(k)
    near = [(mapgen.distance((q, r), (c["q"], c["r"])), i, c) for i, c in enumerate(empire.get("cities", []))
            if building in (c.get("buildings") or [])]
    return min(near)[2] if near else None


def erupt(empire, world):
    """Volcanoes that have erupted by today and this empire hasn't felt yet:
    scorch the land around them and knock out this empire's buildings on it.
    Called at rollover; returns messages."""
    if not empire.get("volcanoes") or not world or not world.get("volcanoes"):
        return []
    seen = empire.setdefault("eruptions_seen", [])
    safe = _eruption_safe([empire], world)
    _settle_ash(world, empire.get("day", 1))
    msgs = []
    for ev in eruptions(world, empire.get("target_days"), empire.get("day", 1), paced_lengths(empire)):
        tag = "%s@%d" % (ev["volcano"], ev["day"])
        if tag in seen:
            continue
        seen.append(tag)
        world["tiles"][ev["volcano"]]["erupted"] = ev["day"]
        ashed = 0
        for k in ash_zone(world, ev["volcano"]):
            t = world["tiles"][k]
            if ev["day"] == empire.get("day", 1):
                t["ashfall"] = ev["day"]
                ashed += t.get("owner") == empire["uid"]
            else:
                t["ash_soil"] = True        # caught up on an earlier day's: it has settled
        burnt, broken = 0, []
        for k in volcano_zone(world, ev["volcano"]):
            if k in safe:
                continue
            t = world["tiles"][k]
            t["scorched"] = ev["day"]
            if t.get("owner") != empire["uid"]:
                continue
            burnt += 1
            building = (empire.get("building_tiles") or {}).get(k)
            city = _building_city(empire, k, building) if building else None
            if city:
                city["buildings"].remove(building)
                city.setdefault("damaged", {})[damage_key(building, k)] = k
                broken.append(item_name(empire, "building", building))
        if burnt:
            _rework_near(empire, world, ev["volcano"])
            msgs.append(texts.t("volcano.erupted_mine_047" if repair_costs_charge(empire)
                                else "volcano.erupted_mine", tiles=burnt) + (
                " " + texts.t("volcano.damaged", buildings=texts.comma().join(broken)) if broken else "") + (
                " " + texts.t("volcano.ash_more", tiles=ashed) if ashed else ""))
        elif ashed:
            msgs.append(texts.t("volcano.erupted_ash", tiles=ashed))
        elif not (world["tiles"][ev["volcano"]].get("owner") is not None
                  or _volcano_seen(empire, world, ev["volcano"])):
            continue
        else:
            msgs.append(texts.t("volcano.erupted"))
        # A popup in the game window and a line on the review screen, so it
        # isn't only in the log.
        _popup(empire, {"kind": "eruption", "key": ev["volcano"], "day": ev["day"],
                        "tiles": burnt, "damaged": broken, "ash": ashed})
        empire.setdefault("eruption_notes", []).append(msgs[-1])
        del empire["eruption_notes"][:-3]
    return msgs


def _volcano_seen(empire, world, k):
    return k in (empire.get("explored") or ())


def check_repair(empire, world, unit):
    """Can this Builder repair the scorched or pillaged tile it stands on? No
    charge used, except in 0.47+ games (repair_costs_charge)."""
    k, t, why = _builder_at(empire, world, unit)
    if why:
        return False, why
    if not ruined(t):
        return False, texts.t("builder.not_scorched")
    return True, ""


def repair_costs_charge(empire):
    """0.47+ games: a repair uses one of the Builder's charges."""
    return pillage_game(empire)


def repair_tile(empire, world, k):
    """Clear the scorch or pillage on tile k and bring back a building on it."""
    t = world["tiles"][k]
    if t.get("scorched"):
        empire.setdefault("repaired", {})[k] = int(t.pop("scorched", 0) or 0)
        t["fertile"] = True
    if t.get("pillaged"):
        pid = str(t.pop("pillaged"))
        if pid != "pending":
            mended = empire.setdefault("mended", [])
            mended.append(pid)
            del mended[:-200]
    fixed = None
    for c in empire.get("cities", []):
        for key, site in list((c.get("damaged") or {}).items()):
            if site == k:
                del c["damaged"][key]
                building = damaged_id(key)
                if building not in c["buildings"] or repeatable(building):
                    c["buildings"].append(building)
                fixed = item_name(empire, "building", building)
    _rework_near(empire, world, k)
    return fixed


# ---------------------------------------------------------------------------
# Pillaging (0.47+ games)
# ---------------------------------------------------------------------------
# A Warrior standing on a rival's tile spends a charge to pillage it. The
# Warrior's owner reports it to the server, which checks it against the
# owner's stored land and lists every pillage not yet repaired for everyone;
# the owner feels it (feel_pillages) on their next sync. Nobody has to be
# online at the same time.

def pillage_game(empire):
    """0.47+ games: Warriors pillage instead of capturing, repairs cost a
    Builder charge, and Walls give way to fortifying any tile with gold."""
    return bool((empire or {}).get("pillage"))


def ruined(t):
    """Scorched by a volcano or pillaged: no yield until a Builder repairs it."""
    return bool(t.get("scorched") or t.get("pillaged"))


def pays_nothing(t):
    """Ruined, or under a river's flood today (it needs no repair)."""
    return ruined(t) or bool(t.get("flooded"))


def apply_pillages(world, pillages, mended=(), pending=()):
    """Mark the tiles pillaged and not repaired yet. pillages: [{"id", "key"}]
    as the server lists them; mended: ids repaired since (the server hears on
    the next sync); pending: tiles our own Warriors pillaged that the server
    hasn't confirmed. Sets or clears every tile, so it's safe on a cached map."""
    mended = {str(m) for m in mended or ()}
    active = {}
    for p in pillages or ():
        if str(p.get("id")) not in mended and p.get("key") in world["tiles"]:
            active[p["key"]] = str(p["id"])
    for k in pending or ():
        if k in world["tiles"]:
            active.setdefault(k, "pending")
    for k, t in world["tiles"].items():
        if k in active:
            t["pillaged"] = active[k]
        elif "pillaged" in t:
            del t["pillaged"]


def pillage_guard(owner, k):
    """Why the owner's tile k can't be pillaged, or None. owner: an empire or a
    public row (cities, fortified, wonder_tiles)."""
    if k in (owner.get("fortified") or ()):
        return texts.t("guard.fortified")
    if k in (owner.get("wonder_tiles") or ()):
        return texts.t("guard.wonder")
    q, r = mapgen.unkey(k)
    if any((c.get("q"), c.get("r")) == (q, r) for c in owner.get("cities") or ()):
        return texts.t("pillage.city")
    return None


def check_pillage(empire, world, unit, rivals=()):
    """Can this Warrior pillage the tile it stands on? (ok, reason, owner uid)"""
    if not pillage_game(empire):
        return False, texts.t("build.not_this_game"), None
    if unit.get("charges", 0) <= 0:
        return False, texts.t("pillage.no_charges"), None
    k = mapgen.key(unit["q"], unit["r"])
    t = world["tiles"].get(k)
    owner = (t or {}).get("owner")
    if t is None or owner in (None, empire["uid"]) or not rules.is_land(t["terrain"]):
        return False, texts.t("pillage.not_rival"), owner
    if ruined(t):
        return False, texts.t("pillage.already"), owner
    row = next((p for p in rivals or () if p.get("uid") == owner), None) or {}
    why = pillage_guard(row, k)
    if why:
        return False, why, owner
    return True, "", owner


def pillage_gold(empire):
    return rules.PILLAGE_GOLD * (special(empire, "raider").get("pillage") or 1)


def pillage_tile(empire, world, unit_id, rivals=()):
    """Spend a Warrior's charge pillaging the rival tile it stands on, for
    PILLAGE_GOLD. Returns (ok, message, request); the request goes to the
    server, and refund_pillage takes it back if the server refuses."""
    u = find_unit(empire, unit_id)
    if not u or u["type"] != rules.CAPTURE_UNIT:
        return False, texts.t("pillage.not_warrior"), None
    ok, why, owner = check_pillage(empire, world, u, rivals)
    if not ok:
        return False, why, None
    k = mapgen.key(u["q"], u["r"])
    before = dict(u)
    gold = float(pillage_gold(empire))
    empire["resources"]["gold"] = empire["resources"].get("gold", 0.0) + gold
    today = empire.setdefault("today", {x: 0.0 for x in RESOURCES})
    today["gold"] = today.get("gold", 0.0) + gold
    cap_gold(empire)
    empire["pillages_done"] = int(empire.get("pillages_done") or 0) + 1
    saga = kits.saga(empire)
    world["tiles"][k]["pillaged"] = "pending"
    name = next((p.get("name") for p in rivals or () if p.get("uid") == owner), None) or "a rival"
    msg = " ".join(x for x in (texts.t("pillage.done", player=name, gold=round(gold)), saga) if x)
    u["charges"] -= 1
    u["goal"] = None
    if u["charges"] <= 0:
        empire["units"].remove(u)
        msg += " " + texts.t("pillage.warrior_gone")
    return True, msg, {"key": k, "to": owner, "unit": before, "gold": gold}


def refund_pillage(empire, req):
    """The server turned a pillage down (someone repaired or fortified it
    first): hand back the gold and the Warrior's charge."""
    res = empire["resources"]
    res["gold"] = max(0.0, res.get("gold", 0.0) - float(req.get("gold") or 0.0))
    empire["pillages_done"] = max(0, int(empire.get("pillages_done") or 0) - 1)
    unit = req.get("unit") or {}
    u = find_unit(empire, unit.get("id")) if unit.get("id") else None
    if u:
        u["charges"] = u.get("charges", 0) + 1
    elif unit.get("id"):
        empire.setdefault("units", []).append(dict(unit, charges=1, goal=None))


def feel_pillages(empire, world, pillages, names=None):
    """Pillages of this empire's land it hasn't felt yet: a district building
    on the tile stops working and a wonder being built there loses its
    production. Returns messages; each also gets a popup."""
    if not pillage_game(empire):
        return []
    felt = empire.setdefault("pillages_felt", [])
    mended = {str(m) for m in empire.get("mended") or ()}
    msgs = []
    for p in pillages or ():
        pid, k = str(p.get("id")), p.get("key")
        if pid in felt or pid in mended or p.get("to") != empire["uid"]:
            continue
        felt.append(pid)
        t = world["tiles"].get(k)
        if t is None or t.get("owner") != empire["uid"]:
            continue
        broken, wonder = [], None
        building = (empire.get("building_tiles") or {}).get(k)
        city = _building_city(empire, k, building) if building else None
        if city:
            city["buildings"].remove(building)
            city.setdefault("damaged", {})[damage_key(building, k)] = k
            broken.append(item_name(empire, "building", building))
        for c in empire.get("cities", []):
            for q in c.get("queue", []):
                if q["kind"] == "wonder" and q.get("site") == k and q.get("progress", 0.0) > 0:
                    q["progress"] = 0.0
                    wonder = rules.WONDERS[q["id"]]["name"]
        _rework_near(empire, world, k)
        who = texts.t("spy.rioters") if p.get("revolt") else (names or {}).get(p.get("by")) or "A rival"
        msg = texts.t("spy.revolt_building" if p.get("revolt") else "pillage.felt", player=who)
        if broken:
            msg += " " + texts.t("pillage.felt_building", building=broken[0])
        if wonder:
            msg += " " + texts.t("pillage.felt_wonder", wonder=wonder)
        msgs.append(msg)
        _popup(empire, {"kind": "pillage", "key": k, "player": who, "damaged": broken,
                        "wonder": wonder, "day": empire.get("day", 1)})
        empire.setdefault("eruption_notes", []).append(msg)
        del empire["eruption_notes"][:-3]
    del felt[:-300]
    return msgs


def warrior_options(empire, world, unit, rivals=()):
    """What a Warrior could do where it stands, for the tile panel (0.47+)."""
    if not pillage_game(empire):
        return []
    t = world["tiles"].get(mapgen.key(unit["q"], unit["r"])) or {}
    if t.get("owner") in (None, empire["uid"]):
        return []
    ok, why, _owner = check_pillage(empire, world, unit, rivals)
    return [{"do": "pillage", "ok": ok, "why": why, "gold": pillage_gold(empire)}]


def _builder_at(empire, world, unit):
    """(key, tile, reason) for a Builder's own tile; reason is None if it can work there."""
    k = mapgen.key(unit["q"], unit["r"])
    t = world["tiles"].get(k)
    if t is None or t.get("owner") != empire["uid"]:
        return k, t, texts.t("builder.not_yours")
    if any((c["q"], c["r"]) == (unit["q"], unit["r"]) for c in empire.get("cities", [])):
        return k, t, texts.t("builder.city")
    return k, t, None


def can_help_wonders(empire):
    return rules.WONDER_HELP_TECH in empire["techs"]["researched"]


def replaces_improvement(empire, t, imp):
    """Works games: a Heritage Site or National Park can go over a Farm, Mine,
    Camp or Homestead (a tile beside a wonder pays culture until one does)."""
    if imp == "apothecary":
        return t.get("improvement") != "apothecary"
    return (works_game(empire) and imp in ("heritage", "national_park")
            and t.get("improvement") not in ("heritage", "national_park", "apothecary"))


def check_improve(empire, world, unit, imp):
    spec = rules.IMPROVEMENTS.get(imp)
    if not spec:
        return False, texts.t("builder.unknown")
    k, t, why = _builder_at(empire, world, unit)
    if why:
        return False, why
    if t.get("natural_wonder"):
        return False, texts.t("builder.natural_wonder")     # 0.56.4: improve the tiles beside it
    if ruined(t):
        return False, texts.t("builder.scorched")
    if t["terrain"] not in spec["terrain"] and not kits.tundra_camp(empire, t, imp):
        return False, texts.t("builder.wrong_terrain", improvement=spec["name"],
                              terrain=(" %s " % texts.x("or")).join(texts.x(k) for k in spec["terrain"]))
    if spec.get("resource") and t.get("resource") != spec["resource"]:
        return False, texts.t("builder.needs_resource", improvement=spec["name"], resource=texts.x(spec["resource"].capitalize()))
    if t.get("chopped"):
        return False, texts.t("builder.chopped_tile")
    if t.get("improvement") and not replaces_improvement(empire, t, imp):
        return False, texts.t("builder.improved", improvement=rules.IMPROVEMENTS[t["improvement"]]["name"])
    built, building = wonder_tiles(empire)
    if k in built or k in building:
        return False, texts.t("builder.wonder_tile")
    if has_building(empire, k):
        return False, texts.t("builder.building_tile")      # nobody works it, so it would never pay
    if not improvement_in_game(empire, imp):
        return False, texts.t("build.not_this_game")
    if imp == "royal_tomb":
        why = kits.tomb_reason(empire, world, unit, k)
        if why:
            return False, why
    if imp == "polder":
        if not any(rules.is_land((world["tiles"].get(n) or {"terrain": "ocean"})["terrain"])
                   for n in mapgen.neighbor_keys(k)):
            return False, texts.t("special.polder.beside")
        most, city = special(empire, "polder")["per_city"], nearest_own_city(empire, k)
        if sum(1 for n, was in (empire.get("improvements") or {}).items()
               if was == "polder" and nearest_own_city(empire, n) is city) >= most:
            return False, texts.t("special.polder.most", count=most)
    need = spec.get("tech")
    if need and imp not in ("heritage", "national_park") and need not in empire["techs"]["researched"]:
        return False, texts.t("builder.needs_tech", improvement=spec["name"], tech=rules.TECHS[need]["name"])
    if imp == "national_park" and kits.wild_spot(empire, world, k):
        return True, ""
    if imp in ("heritage", "national_park"):
        if not empire_effects(empire).get("heritage_sites"):
            return False, texts.t("builder.needs_tech", improvement=spec["name"], tech=rules.TECHS[spec["tech"]]["name"])
        if not heritage_spot(empire, world, k, imp):
            return False, texts.t("builder.%s_spot_049" % imp if works_game(empire) else "builder.heritage_spot")
    return True, ""


def check_upgrade(empire, world, unit):
    """Hydraulics: can this Builder upgrade the improvement it stands on?"""
    k, t, why = _builder_at(empire, world, unit)
    if why:
        return False, why
    if t.get("natural_wonder"):
        return False, texts.t("builder.natural_wonder")
    if has_building(empire, k):
        return False, texts.t("builder.building_tile")
    up = rules.IMPROVEMENT_UPGRADES.get(t.get("improvement"))
    if not up:
        return False, texts.t("builder.nothing_to_upgrade")
    if ruined(t):
        return False, texts.t("builder.scorched")
    if t.get("upgraded"):
        return False, texts.t("builder.upgraded_already", improvement=up["name"])
    if not empire_effects(empire).get("improvement_upgrades"):
        return False, texts.t("builder.upgrade_needs_tech", tech=rules.TECHS[rules.UPGRADE_TECH]["name"])
    return True, ""


def chop_city(empire, unit):
    """The city a chopped forest's production goes to: the nearest in range."""
    near = [(mapgen.distance((unit["q"], unit["r"]), (c["q"], c["r"])), i, c)
            for i, c in enumerate(empire.get("cities", []))]
    near = [x for x in near if x[0] <= rules.CHOP_RANGE]
    return min(near)[2] if near else None


def check_chop(empire, world, unit):
    k, t, why = _builder_at(empire, world, unit)
    if why:
        return False, why
    if t["terrain"] != "forest":
        return False, texts.t("builder.not_forest")
    if t.get("natural_wonder"):
        return False, texts.t("builder.natural_wonder")
    if ruined(t):
        return False, texts.t("builder.scorched")
    if t.get("chopped"):
        return False, texts.t("builder.chopped_tile")
    if t.get("improvement"):
        return False, texts.t("builder.improved", improvement=rules.IMPROVEMENTS[t["improvement"]]["name"])
    if t.get("resource") and rules.CHOP_TO not in rules.RESOURCES[t["resource"]]["terrain"]:
        return False, texts.t("builder.resource", resource=texts.small(t["resource"]))
    built, building = wonder_tiles(empire)
    if k in built or k in building:
        return False, texts.t("builder.wonder_tile")
    if has_building(empire, k):
        return False, texts.t("builder.building_tile")
    if chop_city(empire, unit) is None:
        return False, texts.t("builder.no_city", tiles=rules.CHOP_RANGE)
    return True, ""


def build_here(empire, unit):
    """(city, queue entry) a Builder standing here can help: a building or wonder
    queued on this tile, or, in a city, what that city is building now (not a
    project: conversions, the Trial and Covert Operations aren't built)."""
    k = mapgen.key(unit["q"], unit["r"])
    for c in empire.get("cities", []):
        for q in c.get("queue", []):
            if q["kind"] in ("building", "wonder") and q.get("site") == k and q["id"] not in empire.get("wonders", []):
                return c, q
    for c in empire.get("cities", []):
        if (c["q"], c["r"]) == (unit["q"], unit["r"]):
            head = (c.get("queue") or [None])[0]
            if head and head["kind"] != "project" and not (head["kind"] == "wonder" and head.get("site")):
                return c, head
    return None, None


def build_name(empire, entry):
    return item_name(empire, entry["kind"], entry["id"])


def help_amount(empire, entry):
    """Production one charge adds to this build now: BUILD_HELP_PRODUCTION, or
    whatever the item still needs if that is less."""
    cost = queued_item_cost(empire, entry) or 0.0
    full = float(round(rules.BUILD_HELP_PRODUCTION * prod_unit(empire)))
    return max(0.0, min(full, cost - entry.get("progress", 0.0)))


def check_help(empire, world, unit):
    city, entry = build_here(empire, unit)
    if entry is None:
        return False, texts.t("builder.no_build")
    if not can_help_wonders(empire):
        return False, texts.t("builder.help_needs_tech", tech=rules.TECHS[rules.WONDER_HELP_TECH]["name"])
    if unit.get("helped_wonder"):
        return False, texts.t("builder.one_wonder")
    t = world["tiles"].get(mapgen.key(unit["q"], unit["r"]))
    if t is None or t.get("owner") != empire["uid"]:
        return False, texts.t("builder.not_yours")
    if help_amount(empire, entry) < 1:
        return False, texts.t("builder.helped_enough_item", item=build_name(empire, entry))
    return True, ""


def builder_options(empire, world, unit):
    """What a Builder could do where it stands, for the tile panel:
    [{"do": farm|mine|camp|chop|help, "ok", "why", "amount"}]. Improvements that
    don't suit the terrain aren't listed."""
    t = world["tiles"].get(mapgen.key(unit["q"], unit["r"])) or {}
    if ruined(t):
        # Scorched by a volcano or pillaged: the only job here is the repair
        # (no charge, except in 0.47+ games).
        ok, why = check_repair(empire, world, unit)
        return [{"do": "repair", "ok": ok, "why": why, "amount": None,
                 "free": not repair_costs_charge(empire)}]
    out = []
    # A building or wonder on the tile speaks for itself: no list of what can't go there.
    k = mapgen.key(unit["q"], unit["r"])
    taken = has_building(empire, k) or any(k in group for group in wonder_tiles(empire))
    for imp, spec in () if taken else rules.IMPROVEMENTS.items():
        if t.get("improvement") and empire.get("improvement_upgrades") and not replaces_improvement(empire, t, imp):
            continue        # improved already: what's left is the upgrade (below), or a Heritage Site
        if imp in rules.SPECIAL_IMPROVEMENTS and not improvement_in_game(empire, imp):
            continue        # another country's
        if imp in ("heritage", "national_park") and not heritage_spot(
                empire, world, mapgen.key(unit["q"], unit["r"]), imp):
            continue        # only offered beside a wonder, where it can go
        if t.get("terrain") in spec["terrain"] or kits.tundra_camp(empire, t, imp):
            ok, why = check_improve(empire, world, unit, imp)
            out.append({"do": imp, "ok": ok, "why": why, "amount": None,
                        "gain": builder_gain(empire, world, k, imp) if ok and imp != "royal_tomb" else None,
                        "desc": improvement_desc(empire, imp, t["terrain"]) if spec.get("sea")
                        else kits.park_words(empire, world, k) if imp == "national_park"
                        else kits.tomb_words(empire) if imp == "royal_tomb" else None})
    if t.get("terrain") == "forest" and not taken:
        ok, why = check_chop(empire, world, unit)
        out.append({"do": "chop", "ok": ok, "why": why, "amount": chop_amount(empire),
                    "city": (chop_city(empire, unit) or {}).get("name")})
    if t.get("improvement") in rules.IMPROVEMENT_UPGRADES and empire.get("improvement_upgrades") and not taken:
        ok, why = check_upgrade(empire, world, unit)
        if ok or not t.get("upgraded"):
            up = rules.IMPROVEMENT_UPGRADES[t["improvement"]]
            out.append({"do": "upgrade", "ok": ok, "why": why, "amount": None,
                        "to": up["name"], "gain": builder_gain(empire, world, k, "upgrade") if ok else None})
    city, entry = build_here(empire, unit)
    if entry is not None:
        ok, why = check_help(empire, world, unit)
        out.append({"do": "help", "ok": ok, "why": why, "amount": round(help_amount(empire, entry)),
                    "wonder": build_name(empire, entry)})
    return out


def _use_charge(empire, unit, every=False):
    unit["charges"] = 0 if every else unit.get("charges", 1) - 1
    unit["spent"] = True
    if unit["charges"] <= 0:
        empire["units"].remove(unit)
        return " " + texts.t("builder.used_up")
    return ""


def _rework_near(empire, world, k):
    for c in cities_reaching(empire, world, k):
        reassign_worked(empire, world, c)


def use_builder(empire, world, unit_id, do):
    """Spend one of a Builder's charges. do: an improvement id, "chop", "help",
    "upgrade", or "repair" (scorched or pillaged ground, which costs no charge
    except in 0.47+ games)."""
    u = find_unit(empire, unit_id)
    if not u or u["type"] != "builder":
        return False, texts.t("builder.not_builder")
    k = mapgen.key(u["q"], u["r"])
    if do == "repair":
        ok, why = check_repair(empire, world, u)
        if not ok:
            return False, why
        scorched = bool(world["tiles"][k].get("scorched"))
        fixed = repair_tile(empire, world, k)
        if scorched:
            msg = (texts.t("builder.repaired_building", building=fixed) if fixed
                   else texts.t("builder.repaired"))
        else:
            msg = (texts.t("builder.mended_building", building=fixed) if fixed
                   else texts.t("builder.mended"))
        return True, msg + (
            _use_charge(empire, u) if repair_costs_charge(empire) else "")
    if do == "chop":
        ok, why = check_chop(empire, world, u)
        if not ok:
            return False, why
        t = world["tiles"][k]
        t["terrain"], t["chopped"] = rules.CHOP_TO, True
        empire.setdefault("chopped", []).append(k)
        city = chop_city(empire, u)
        amount = chop_amount(empire)
        city["prod_stored"] = city.get("prod_stored", 0.0) + amount
        done = advance_queue(empire, world, city, city["prod_stored"], from_reviews=False)
        kits.mark_wild_near(world, k)
        _rework_near(empire, world, k)
        msg = texts.t("builder.chopped", production=round(amount), city=city["name"])
        return True, " ".join([msg] + done) + _use_charge(empire, u)
    if do == "help":
        ok, why = check_help(empire, world, u)
        if not ok:
            return False, why
        city, entry = build_here(empire, u)
        amount = help_amount(empire, entry)
        entry["progress"] = entry.get("progress", 0.0) + amount
        if entry["kind"] == "wonder":
            help_done = empire.setdefault("wonder_help", {})
            help_done[entry["id"]] = help_done.get(entry["id"], 0.0) + amount
            empire["wonder_production"] = empire.get("wonder_production", 0.0) + amount
        msg = texts.t("builder.helped_item", production=round(amount), item=build_name(empire, entry))
        if entry["progress"] >= (queued_item_cost(empire, entry) or 0.0) - 1e-6:
            city["queue"].remove(entry)
            msg += " " + _complete(empire, world, city, entry)
        u["helped_wonder"] = True
        return True, msg + _use_charge(empire, u)
    if do == "upgrade":
        ok, why = check_upgrade(empire, world, u)
        if not ok:
            return False, why
        world["tiles"][k]["upgraded"] = True
        done = empire.setdefault("upgraded", [])
        if k not in done:
            done.append(k)
        _rework_near(empire, world, k)
        up = rules.IMPROVEMENT_UPGRADES[world["tiles"][k]["improvement"]]
        return True, texts.t("builder.upgrade_done", improvement=up["name"]) + _use_charge(empire, u)
    ok, why = check_improve(empire, world, u, do)
    if not ok:
        return False, why
    gives = kits.tomb_words(empire) if do == "royal_tomb" else texts.gain_text(builder_gain(empire, world, k, do))
    set_improvement(world, k, do)
    world["tiles"][k].pop("upgraded", None)        # a Heritage Site over an Irrigated Farm, say
    empire.setdefault("improvements", {})[k] = do
    if do in rules.IMPROVEMENT_UPGRADES and special(empire, "locomotive"):
        world["tiles"][k]["upgraded"] = True
        if k not in empire.setdefault("upgraded", []):
            empire["upgraded"].append(k)
    _rework_near(empire, world, k)
    spec = rules.IMPROVEMENTS[do]
    # No one-off harvest: a worked tile already pays its new yield every 10% of
    # your reviews, so the improvement starts earning almost at once.
    msg = texts.t("builder.improved_done", improvement=spec["name"], desc=gives or improvement_desc(empire, do, world["tiles"][k]["terrain"]))
    return True, msg + _use_charge(empire, u, do == "royal_tomb")


# ---------------------------------------------------------------------------
# Land upkeep
# ---------------------------------------------------------------------------

def land_held_by(day_pace, land_target):
    """Land tiles a day at this pace can hold, inverse of upkeep_review_pace.
    Without a review upkeep (UPKEEP_NEEDS_REVIEWS), any pace holds it all."""
    if not rules.UPKEEP_NEEDS_REVIEWS:
        return 10 ** 9
    share = max(0.0, day_pace) / rules.UPKEEP_PACE_AT_TARGET
    return int(math.floor(land_target * share ** (1.0 / rules.UPKEEP_REVIEW_EXPONENT) + 1e-9))


def upkeep_review_pace(land, land_target):
    """Share of a normal review day needed for this effective land count."""
    if not land_target or not rules.UPKEEP_NEEDS_REVIEWS:
        return 0.0
    share = max(0.0, land) / float(land_target)
    return rules.UPKEEP_PACE_AT_TARGET * share ** rules.UPKEEP_REVIEW_EXPONENT


def _par_fee(share):
    """prod_par upkeep at this share of the target: mostly exponential, with a
    straight-line part (UPKEEP_LINEAR_SHARE) so even a small empire pays a little."""
    k, lin = rules.UPKEEP_CURVE_K, rules.UPKEEP_LINEAR_SHARE
    curve = (math.exp(k * share) - 1.0) / (math.exp(k) - 1.0)
    return rules.UPKEEP_GOLD_AT_TARGET_PAR * (lin * share + (1.0 - lin) * curve)


def fee_at_target(empire=None):
    """Gold a night for land equal to the Frontier target in this game."""
    return rules.UPKEEP_GOLD_AT_TARGET_PAR if (empire or {}).get("prod_par") else rules.UPKEEP_GOLD_AT_TARGET


def upkeep_fee(land, land_target, empire=None):
    """Gold a night for this effective land count, on a steep convex curve
    (exponential in prod_par games: see rules.UPKEEP_CURVE_K)."""
    if not land_target:
        return 0
    share = max(0.0, land) / float(land_target)
    # 0.56+: a rival's Spy incited a revolt, so tonight's upkeep costs more.
    surge = 1.0 + float((empire or {}).get("upkeep_surge") or 0.0)
    if (empire or {}).get("prod_par"):
        return int(math.ceil(_par_fee(share) * surge - 1e-9))
    return int(math.ceil(rules.UPKEEP_GOLD_AT_TARGET
                         * share ** rules.UPKEEP_GOLD_EXPONENT * surge - 1e-9))


def watchtower_radius(empire):
    """How far from a Watchtower land gets the upkeep discount."""
    return rules.WATCHTOWER_UPKEEP_RADIUS_PAR if empire.get("prod_par") else rules.WATCHTOWER_UPKEEP_RADIUS


def structure_upkeep_discount(empire, world):
    """Land-count discount supplied by nearby Watchtowers."""
    cities = empire.get("cities", [])
    tower_sites = [mapgen.unkey(k) + (1.0 + (beside_wonder(world["tiles"][k], "watchtower").get("boost") or 0.0),)
                   for k, building in (empire.get("building_tiles") or {}).items()
                   if "watchtower" in rules.stands_on(building) and k in world.get("tiles", {})]
    # Legacy games kept buildings only on their city record.
    if not tower_sites:
        tower_sites = [(c["q"], c["r"], 1.0) for c in cities
                       if "watchtower" in (c.get("buildings") or [])]
    if not tower_sites:
        return 0.0
    radius = watchtower_radius(empire)
    discount = 0.0
    for k, tile in world.get("tiles", {}).items():
        if tile.get("owner") != empire.get("uid") or not rules.is_land(tile.get("terrain")):
            continue
        q, r = mapgen.unkey(k)
        tile_discount = 0.0
        for tower in tower_sites:
            if mapgen.distance((q, r), tower[:2]) <= radius:
                tile_discount += rules.WATCHTOWER_UPKEEP_DISCOUNT * tower[2]
        discount += min(0.75, tile_discount)
    return discount


def walls_upkeep_discount(empire, world):
    """Compatibility name retained for callers from version 0.11."""
    return structure_upkeep_discount(empire, world)


def upkeep_land(empire, world):
    """Effective land charged upkeep after local Watchtower support."""
    return max(0.0, land_count(empire["uid"], world) - structure_upkeep_discount(empire, world))


def frontier_land(empire, world, land=None):
    """Land that counts toward the Frontier Victory: what last night's upkeep
    paid for (land_paid), never more than you own now. Land you can't pay for
    doesn't count, even when time runs out. Before the first night, all of it."""
    land = land_count(empire.get("uid"), world) if land is None else land
    paid = empire.get("land_paid")
    if not empire.get("territory_frontier") or paid is None:
        return land
    return min(land, int(paid))


def land_affordable(gold, land_target, empire=None):
    """Most land tiles this much gold can keep for a night (upkeep_fee, inverted)."""
    if (empire or {}).get("prod_par"):
        lo, hi = 0.0, 4.0                 # _par_fee rises steadily: find its share by halving
        for _ in range(60):
            mid = (lo + hi) / 2.0
            lo, hi = (mid, hi) if _par_fee(mid) <= max(0.0, gold) else (lo, mid)
        return int(math.floor(land_target * lo + 1e-9))
    share = max(0.0, gold) / rules.UPKEEP_GOLD_AT_TARGET
    return int(math.floor(land_target * share ** (1.0 / rules.UPKEEP_GOLD_EXPONENT) + 1e-9))


def upkeep_status(empire, world, land_target):
    """What your land needs today, for the page. None when the game has no Frontier target."""
    if not land_target:
        return None
    land = land_count(empire["uid"], world)
    discount = structure_upkeep_discount(empire, world)
    charged = max(0.0, land - discount)
    need_pace = upkeep_review_pace(charged, land_target)
    baseline = max(empire["baseline"], 1)
    done = empire.get("reviews_today", 0)
    return {"land": land, "needPace": need_pace,
            "needReviews": int(math.ceil(need_pace * baseline - 1e-9)),
            "reviews": done,
            "heldNow": min(land, int(math.floor(land_held_by(done / float(baseline), land_target)
                                                    + discount + 1e-9))),
            "paceAtTarget": rules.UPKEEP_PACE_AT_TARGET,
            "fee": upkeep_fee(charged, land_target, empire), "gold": round(empire["resources"].get("gold", 0.0)),
            "structureDiscount": discount,
            "feeAtTarget": fee_at_target(empire), "target": land_target}


def frontier_ready(empire, world, land_target, land=None):
    """Whether target-sized land is supported by today's review upkeep and, with
    FRONTIER_NEEDS_GOLD, by enough gold on hand for tonight's fee. Without the
    gold check a gold shortfall only lost a few tiles overnight, which cheap land
    replaced at once, so the fee never mattered."""
    if not land_target or (land_count(empire.get("uid"), world) if land is None else land) < land_target:
        return False
    status = upkeep_status(empire, world, land_target)
    if not status or status["reviews"] < status["needReviews"]:
        return False
    return not rules.FRONTIER_NEEDS_GOLD or status["gold"] >= status["fee"]


def province_tiles(empire, world):
    """Assign every connected owned land tile to its nearest city.

    A multi-source walk makes the result deterministic, prevents overlapping
    provinces, and leaves disconnected pockets out until they join a city.
    """
    cities = empire.get("cities") or []
    owned = {k for k, tile in world.get("tiles", {}).items()
             if tile.get("owner") == empire.get("uid") and rules.is_land(tile.get("terrain"))}
    out = {c["id"]: set() for c in cities}
    frontier = []
    for index, city in enumerate(cities):
        k = mapgen.key(city["q"], city["r"])
        if k in owned:
            heapq.heappush(frontier, (0, index, k))
    assigned = {}
    while frontier:
        distance, index, k = heapq.heappop(frontier)
        if k in assigned:
            continue
        assigned[k] = index
        out[cities[index]["id"]].add(k)
        q, r = mapgen.unkey(k)
        for nq, nr in mapgen.neighbors(q, r):
            nk = mapgen.key(nq, nr)
            if nk in owned and nk not in assigned:
                heapq.heappush(frontier, (distance + 1, index, nk))
    return out


def land_connection_distance(world, start, end, max_steps=10):
    """Shortest walk through land, or None when water blocks a city pair."""
    frontier = [(start, 0)]
    seen = {start}
    for (q, r), distance in frontier:
        if (q, r) == end:
            return distance
        if distance >= max_steps:
            continue
        for nq, nr in mapgen.neighbors(q, r):
            near = (nq, nr)
            tile = world["tiles"].get(mapgen.key(nq, nr))
            if near not in seen and tile and rules.is_land(tile["terrain"]):
                seen.add(near)
                frontier.append((near, distance + 1))
    return None


def _province_goal_options(empire, world, city):
    """Feasible regional goals near a city, before all nearby land is owned."""
    nearby = [world["tiles"].get(mapgen.key(q, r))
              for q, r in mapgen.workable_tiles(city["q"], city["r"],
                                                rules.BUILDING_SITE_RANGE[1])]
    nearby = [tile for tile in nearby if tile]
    options = []
    farm_terrain = set(rules.IMPROVEMENTS["farm"]["terrain"])
    if sum(tile.get("owner") == empire.get("uid") and tile.get("terrain") in farm_terrain
           and not tile.get("improvement") for tile in nearby) >= 2:
        options.append("farms")
    # Require two currently usable sites for structure goals. One remains a
    # practical fallback if another building later occupies the first.
    if len(building_site_options(empire, world, city, "watchtower")) >= 2:
        options.append("watchtower")
    if len(building_site_options(empire, world, city, "market")) >= 2:
        options.append("market")
    options.append("population")
    return options


def ensure_province_goal(empire, world, city):
    """Choose once, deterministically, so later map changes do not move the goal."""
    if city.get("province_goal"):
        return city["province_goal"]
    options = _province_goal_options(empire, world, city)
    seed = city["q"] * 37 + city["r"] * 61 + sum(ord(ch) for ch in city["id"])
    city["province_goal"] = options[seed % len(options)]
    return city["province_goal"]


def _province_goal_progress(empire, world, city, tiles, goal):
    if goal == "farms":
        current = sum((world["tiles"].get(k) or {}).get("improvement") == "farm" for k in tiles)
        return current, 2
    if goal in ("market", "watchtower"):
        return (1 if goal in (city.get("buildings") or []) else 0), 1
    return int(city.get("pop") or 1), rules.PROVINCE_POP_TARGET


def frontier_provinces(empire, world, rivals=()):
    """Player-facing Province Frontier status, one row per city."""
    if empire.get("paired_provinces"):
        return paired_frontier_provinces(empire, world, rivals)
    assigned = province_tiles(empire, world)
    fortified = set(empire.get("fortified") or [])
    rival_outposts = [(p.get("name") or texts.x("Rival"), o)
                      for p in rivals or () if p.get("uid") != empire.get("uid")
                      for o in p.get("outposts") or ()]
    rows = []
    for city in empire.get("cities") or []:
        tiles = assigned.get(city["id"], set())
        goal = ensure_province_goal(empire, world, city)
        progress, target = _province_goal_progress(empire, world, city, tiles, goal)
        disputes = []
        for name, outpost in rival_outposts:
            oqr = (int(outpost["q"]), int(outpost["r"]))
            affected = [k for k in tiles
                        if mapgen.distance(mapgen.unkey(k), oqr) <= rules.PROVINCE_DISPUTE_RADIUS]
            exposed = [k for k in affected if k not in fortified]
            if exposed:
                disputes.append({"name": name, "tiles": len(exposed)})
        land_done = len(tiles) >= rules.PROVINCE_LAND_TARGET
        goal_done = progress >= target
        established = land_done and goal_done
        rows.append({
            "cityId": city["id"], "name": city["name"],
            "land": len(tiles), "landTarget": rules.PROVINCE_LAND_TARGET,
            "goal": goal, "goalProgress": min(progress, target), "goalTarget": target,
            "landDone": land_done, "goalDone": goal_done,
            "established": established, "disputed": bool(disputes),
            "disputes": disputes, "secured": established and not disputes,
        })
    return rows


def paired_frontier_provinces(empire, world, rivals=()):
    """Pair neighboring settlements into three non-overlapping regions."""
    cities = empire.get("cities") or []
    assigned = province_tiles(empire, world)
    edges = []
    for i, left in enumerate(cities):
        for j in range(i + 1, len(cities)):
            right = cities[j]
            distance = mapgen.distance((left["q"], left["r"]), (right["q"], right["r"]))
            if (distance <= rules.PAIRED_PROVINCE_MAX_DISTANCE and
                    land_connection_distance(world, (left["q"], left["r"]),
                                             (right["q"], right["r"])) is not None):
                edges.append((distance, i, j))
    # Maximize complete pairs before minimizing distance. A nearest-first
    # greedy match can strand two cities even when all six can be paired.
    distances = {(i, j): d for d, i, j in edges}

    @functools.lru_cache(None)
    def match(mask):
        if not mask:
            return (0, 0, ())
        i = (mask & -mask).bit_length() - 1
        rest = mask ^ (1 << i)
        best = match(rest)
        for j in range(i + 1, len(cities)):
            if not (rest & (1 << j)) or (i, j) not in distances:
                continue
            count, distance, pairs_so_far = match(rest ^ (1 << j))
            candidate = (count + 1, distance - distances[(i, j)], ((i, j),) + pairs_so_far)
            if candidate[:2] > best[:2]:
                best = candidate
        return best

    if len(cities) <= 12:
        indexes = match((1 << len(cities)) - 1)[2]
    else:
        # Avoid exponential matching work in unusually large empires.
        used, indexes = set(), []
        for _distance, i, j in sorted(edges):
            if i not in used and j not in used:
                indexes.append((i, j))
                used.update((i, j))
    pairs = [(cities[i], cities[j]) for i, j in indexes]
    fortified = set(empire.get("fortified") or [])
    rivals_outposts = [(p.get("name") or texts.x("Rival"), o) for p in rivals or ()
                       if p.get("uid") != empire.get("uid") for o in p.get("outposts") or ()]
    rows = []
    for left, right in pairs:
        tiles = assigned.get(left["id"], set()) | assigned.get(right["id"], set())
        goal = None
        goal_progress = goal_target = 0
        if empire.get("province_objectives"):
            pair_key = ":".join(sorted((left["id"], right["id"])))
            saved = empire.setdefault("province_pair_goals", {})
            goal = saved.get(pair_key)
            if not goal:
                choices = []
                farmable = rules.IMPROVEMENTS["farm"]["terrain"]
                if sum((world["tiles"].get(k) or {}).get("terrain") in farmable and
                       (world["tiles"].get(k) or {}).get("improvement") is None and
                       k not in {mapgen.key(c["q"], c["r"]) for c in cities} for k in tiles) >= 2:
                    choices.append("farm")
                for bid in ("monument", "watchtower"):
                    if any(building_site_options(empire, world, city, bid) for city in (left, right)):
                        choices.append(bid)
                if not choices:
                    choices = ["monument"]
                seed = (left["q"] * 37 + left["r"] * 61 + right["q"] * 73 + right["r"] * 97)
                goal = choices[seed % len(choices)]
                saved[pair_key] = goal
            if goal == "farm":
                goal_progress = int(any((world["tiles"].get(k) or {}).get("improvement") == "farm"
                                        for k in tiles))
            else:
                goal_progress = int(any(goal in (city.get("buildings") or [])
                                        for city in (left, right)))
            goal_target = 1
        # The two settlement territories must actually touch through owned
        # land; proximity on the map alone does not establish a region.
        connected = bool(assigned.get(left["id"]) and assigned.get(right["id"])) and any(
            mapgen.key(*n) in assigned[right["id"]]
            for k in assigned[left["id"]] for n in mapgen.neighbors(*mapgen.unkey(k)))
        disputes = []
        for name, outpost in rivals_outposts:
            oqr = (int(outpost["q"]), int(outpost["r"]))
            exposed = [k for k in tiles if k not in fortified and
                       mapgen.distance(mapgen.unkey(k), oqr) <= rules.PROVINCE_DISPUTE_RADIUS]
            if exposed:
                disputes.append({"name": name, "tiles": len(exposed)})
        population = int(left.get("pop") or 1) + int(right.get("pop") or 1)
        land_done = connected and len(tiles) >= rules.PAIRED_PROVINCE_LAND_TARGET
        goal_done = population >= rules.PAIRED_PROVINCE_POP_TARGET
        objective_done = goal_progress >= goal_target
        established = land_done and goal_done and objective_done
        rows.append({"cityId": left["id"], "cityIds": [left["id"], right["id"]],
                     "name": left["name"] + " + " + right["name"],
                     "land": len(tiles), "landTarget": rules.PAIRED_PROVINCE_LAND_TARGET,
                     "population": population, "populationTarget": rules.PAIRED_PROVINCE_POP_TARGET,
                     "goal": goal, "goalProgress": goal_progress, "goalTarget": goal_target,
                     "objectiveDone": objective_done,
                     "connected": connected, "landDone": land_done, "goalDone": goal_done,
                     "established": established, "disputed": bool(disputes),
                     "disputes": disputes, "secured": established and not disputes})
    return rows


def province_frontier_ready(empire, world, land_target, rivals=()):
    """Three secured provinces plus today's ordinary land upkeep."""
    secured = sum(p["secured"] for p in frontier_provinces(empire, world, rivals))
    status = upkeep_status(empire, world, land_target)
    return bool(secured >= rules.PROVINCES_TO_WIN and status
                and status["reviews"] >= status["needReviews"])


def _upkeep_release(empire, world, land, short, keep=()):
    """The land tiles a night's shortfall of `short` releases, in order."""
    me = empire["uid"]
    n = min(int(math.ceil(short * rules.UPKEEP_SHORTFALL_SHARE)),
            max(1, int(land * rules.UPKEEP_MAX_LOSS_SHARE)))
    cities = empire.get("cities", [])
    worked = {k for c in cities for k in c.get("worked", [])}
    keep = set(keep or ())
    options = []
    keep = keep | {mapgen.key(o["q"], o["r"]) for o in empire.get("outposts") or []}
    keep |= set(empire.get("fortified") or [])
    built, building = wonder_tiles(empire)
    keep |= set(built) | set(building)
    built_structures, structures_building = building_tiles(empire)
    keep |= set(built_structures) | set(structures_building)
    for k, t in world["tiles"].items():
        if t.get("owner") != me or not rules.is_land(t["terrain"]) or k in keep:
            continue
        q, r = mapgen.unkey(k)
        near = min((mapgen.distance((q, r), (c["q"], c["r"])) for c in cities), default=99)
        if near <= rules.CITY_GUARD_RADIUS:
            continue
        options.append((k in worked, -near, k))   # unworked, then farthest, go first
    options.sort()
    return [k for _w, _d, k in options[:n]]


def upkeep_at_risk(empire, world, land_target, keep=()):
    """Land tonight's upkeep would release if the day ended now: today's reviews
    so far, the gold on hand. The map flashes these so you can save them."""
    if not land_target:
        return []
    land = land_count(empire["uid"], world)
    discount = structure_upkeep_discount(empire, world)
    charged = max(0.0, land - discount)
    gold = empire["resources"].get("gold", 0.0)
    fee = upkeep_fee(charged, land_target, empire)
    unpaid_tiles = max(0, charged - land_affordable(gold, land_target, empire)) if gold < fee else 0
    pace = empire.get("reviews_today", 0) / float(max(empire["baseline"], 1))
    short = max(charged - land_held_by(pace, land_target), unpaid_tiles)
    return _upkeep_release(empire, world, land, short, keep) if short > 0 else []


def apply_upkeep(empire, world, day_pace, land_target, keep=()):
    """Charge the nightly gold fee and release land that yesterday's reviews or
    today's gold couldn't hold. Returns (lost keys, messages)."""
    if not land_target:
        return [], []
    me = empire["uid"]
    land = land_count(me, world)
    discount = structure_upkeep_discount(empire, world)
    charged = max(0.0, land - discount)
    msgs = []
    fee = upkeep_fee(charged, land_target, empire)
    empire.pop("upkeep_surge", None)        # one night only
    gold = empire["resources"].get("gold", 0.0)
    paid = min(gold, fee)
    empire["resources"]["gold"] = gold - paid
    unpaid_tiles = max(0, charged - land_affordable(gold, land_target, empire)) if paid < fee else 0
    if paid >= 1:
        msgs.append(texts.t("upkeep.paid", gold=round(paid)))
    held_effective = land_held_by(day_pace, land_target)
    # Land tonight's upkeep actually paid for: what yesterday's reviews held and
    # the gold covered. Frontier progress counts only this (see frontier_land).
    gold_held = land_affordable(gold, land_target, empire) if paid < fee else charged
    paid_effective = min(charged, held_effective, gold_held)
    empire["land_paid"] = min(land, int(math.floor(paid_effective + discount + 1e-9)))
    short = max(charged - held_effective, unpaid_tiles)
    if short <= 0:
        empire["land_paid"] = land
        return [], msgs
    cities = empire.get("cities", [])
    lost = _upkeep_release(empire, world, land, short, keep)
    if not lost:
        return [], msgs
    lapsed = empire.setdefault("lapsed", [])
    for k in lost:
        world["tiles"][k]["owner"] = None
        if k not in lapsed:
            lapsed.append(k)
    for c in cities:
        reassign_worked(empire, world, c)
    held = min(land, int(math.floor(held_effective + discount + 1e-9)))
    values = {"count": len(lost), "s": "s" if len(lost) != 1 else "", "held": held, "land": land,
              "gold": round(fee - paid)}
    if held < land and unpaid_tiles:
        msgs.append(texts.t("upkeep.lost_both", **values))
    elif held < land:
        msgs.append(texts.t("upkeep.lost_reviews", **values))
    else:
        msgs.append(texts.t("upkeep.lost_gold", **values))
    return lost, msgs


# ---------------------------------------------------------------------------
# Victory progress (the server mirrors this in server.py)
# ---------------------------------------------------------------------------

def renown_target(minimum, other_renown):
    """Renown needed to win: the minimum, or the lead over the next best
    (rules.renown_lead, by how many players there are), whichever is more."""
    others = list(other_renown)
    return max(float(minimum or 0), rules.renown_lead(len(others) + 1) * max(others or [0.0]))


def victory_progress(science_progress, renown, land, other_renown, targets,
                     frontier_ready=True):
    """Share of the way to each victory, 0..1. A victory the game doesn't use is left out."""
    out = {"science": min(1.0, float(science_progress or 0))}
    if targets.get("renown"):
        need = renown_target(targets["renown"], other_renown)
        out["renown"] = min(1.0, float(renown or 0) / need) if need else 0.0
    if targets.get("frontier"):
        frontier = min(1.0, float(land or 0) / targets["frontier"])
        out["frontier"] = min(0.99, frontier) if frontier >= 1.0 and not frontier_ready else frontier
    return out


def science_status(empire):
    """Research and clinical-trial progress for the Science Victory.

    Research is 75% of the bar and the production project is the final 25%.
    The raw tech costs make the display stable even when individual Eurekas
    change what a player actually has to pay.
    """
    path = tech_path({"techs": {"researched": [], "current": None,
                                "progress": 0.0, "banked": {}}},
                     rules.SCIENCE_FINAL_TECH)
    relevant = set(path)
    price = lambda t: tech_price(empire, t)
    total = float(sum(price(t) for t in path) or 1.0)
    tech = empire.get("techs") or {}
    done = set(tech.get("researched") or [])
    earned = sum(price(t) for t in relevant & done)
    current = tech.get("current")
    if current in relevant and current not in done:
        earned += min(float(tech.get("progress") or 0.0), price(current))
    for tid, amount in (tech.get("banked") or {}).items():
        if tid in relevant and tid not in done and tid != current:
            earned += min(float(amount or 0.0), price(tid))
    tech_fraction = min(1.0, earned / total)

    if trial_unlocks(empire):
        costs = [trial_phase_cost(empire, p) for p in range(1, rules.TRIAL_PHASES + 1)]
        done_phases = trial_done(empire)
        paid = sum(costs[:done_phases]) + (0.0 if empire.get("mission_complete") else
                                           float((empire.get("trial") or {}).get("progress") or 0.0))
        fraction = 1.0 if empire.get("mission_complete") else min(1.0, (earned + paid) / (total + sum(costs)))
        return {"progress": fraction, "tech_fraction": tech_fraction,
                "project_progress": paid, "project_cost": sum(costs), "project_fraction": min(1.0, paid / sum(costs)),
                "city": None, "unlocked": spy_hits_trial(empire), "complete": bool(empire.get("mission_complete")),
                "phase": trial_phase(empire)}
    project_cost = item_cost(empire, "project", rules.SCIENCE_PROJECT) or 1.0
    project_progress = project_cost if empire.get("mission_complete") else 0.0
    city_name = None
    entry = trial_entry(empire)
    if entry is not None:
        project_progress = max(project_progress, float(entry.get("progress") or 0.0))
    for city in empire.get("cities") or []:
        p = item_progress(city, "project", rules.SCIENCE_PROJECT)
        if p > project_progress:
            project_progress, city_name = p, city.get("name")
    project_fraction = min(1.0, project_progress / project_cost)
    fraction = rules.SCIENCE_TECH_WEIGHT * tech_fraction
    if rules.SCIENCE_FINAL_TECH in done:
        fraction = rules.SCIENCE_TECH_WEIGHT + (1.0 - rules.SCIENCE_TECH_WEIGHT) * project_fraction
    if empire.get("mission_complete"):
        fraction = 1.0
    return {"progress": fraction, "tech_fraction": tech_fraction,
            "project_progress": project_progress, "project_cost": project_cost,
            "project_fraction": project_fraction, "city": city_name,
            "unlocked": rules.SCIENCE_FINAL_TECH in done,
            "complete": bool(empire.get("mission_complete")),
            # 0.46+: everyone sees which phase of the Trial a player has reached.
            **({"phase": trial_phase(empire)} if trial_phases(empire) else {})}


# ---------------------------------------------------------------------------
# Espionage
#
# A Covert Operation finishes into a spy you hold until you send it at a rival
# from the Race tab. Sending it doubles the cost of whatever that player is
# researching at that moment, for the rest of the game, so it costs them time
# rather than progress: a Eureka still applies first, and banked progress is
# never taken away. The server picks the target's tech from the empire it holds,
# so a client can't nominate one, and routes the result back in the next sync.
# ---------------------------------------------------------------------------

def is_spied(empire, tech_id):
    return bool(empire.get("espionage")) and tech_id in (empire.get("spied") or {})


def renown_hushed(empire):
    """Whether a rival's Covert Operation is silencing this empire's renown today."""
    until = empire.get("renown_hushed_until")
    return bool(empire.get("espionage")) and until is not None and empire.get("day", 1) < until


def add_renown(empire, amount):
    """Every point of renown goes through here, so no source can slip past a
    Covert Operation. A disrupted empire still earns the culture -- it spends the
    same and still buys land with it -- but the prestige doesn't accrue today."""
    if not amount or renown_hushed(empire):
        return
    empire["renown"] = float(empire.get("renown") or 0.0) + float(amount)


# ---------------------------------------------------------------------------
# Works (0.49+ games, `works`): culture buys Works of Writing and Art, which
# earn Renown while a city has a slot for them (rules.WORKS).
# ---------------------------------------------------------------------------

def works_game(empire):
    """0.49+ games: Renown comes from Works, not from culture itself."""
    return bool((empire or {}).get("works"))


def building_in_game(empire, building_id):
    """False for a building this game's rules don't have (rules.GATED_BUILDINGS,
    RETIRED_BUILDINGS)."""
    flag = rules.GATED_BUILDINGS.get(building_id)
    if flag and not (empire or {}).get(flag):
        return False
    if not unlocked_by_trial(empire, building_id):
        return False
    flag = rules.RETIRED_BUILDINGS.get(building_id)
    return not (flag and (empire or {}).get(flag))


def improvement_in_game(empire, improvement_id):
    if improvement_id == "royal_tomb":
        return bool(special(empire, "tomb_builder"))
    if improvement_id in rules.SPECIAL_IMPROVEMENTS:
        return bool(special(empire, improvement_id))
    flag = rules.GATED_IMPROVEMENTS.get(improvement_id)
    return (not flag or bool((empire or {}).get(flag))) and unlocked_by_trial(empire, improvement_id)


def repeatable(building_id):
    """A city may have several of these, each on its own tile (Archives, Museums)."""
    return bool(rules.BUILDINGS.get(building_id, {}).get("repeatable"))


def damage_key(building_id, k):
    """What a knocked-out building is filed under in city["damaged"]. A city
    can have several of a repeatable building, so those are told apart by tile."""
    return "%s@%s" % (building_id, k) if repeatable(building_id) else building_id


def damaged_id(key):
    """The building a city["damaged"] key stands for."""
    return str(key).split("@", 1)[0]


def _culture_renown(empire, amount):
    """Culture made counts as Renown too, except in works games."""
    if not works_game(empire):
        add_renown(empire, amount)


def culture_mult(empire):
    """What culture buildings' output is multiplied by. renown_mult (Printing
    Press, Colosseum) raised culture and renown together; in works games it
    raises the Renown that Works earn instead (works_renown_per_tick)."""
    if works_game(empire):
        return 1.0
    return 1.0 + empire_effects(empire).get("renown_mult", 0.0)


def great_works(empire):
    return empire.setdefault("great_works", [])


def city_work_slots(empire, city):
    """{"writing": n, "art": n}: the Works this city can hold. Archives,
    Museums and the capital's Royal Gallery give slots (0.56.19: the capital
    had one of each for free before). The Sydney Opera House adds one to each
    building for each kind it holds."""
    bonus = int(empire_effects(empire).get("works_slot_bonus", 0) or 0)
    out = {}
    for kind, spec in rules.WORKS.items():
        n = city_building_effect(city, spec["slot"])
        if bonus:
            n += bonus * sum(1 for b in city.get("buildings", [])
                             if rules.BUILDINGS.get(b, {}).get("effect", {}).get(spec["slot"]))
        if kind == "art" and special(empire, "salon"):
            n += (1 + bonus) * sum(1 for b in city.get("buildings", []) if b == "archive")
        out[kind] = int(n)
    return out


def salon_renown(empire, city):
    """France: a payout's renown for a Work of each kind kept together in a Salon's city."""
    spec = special(empire, "salon")
    if not spec or "archive" not in (city.get("buildings") or []):
        return 0
    return spec["pair_renown"] if city_works(empire, city, "writing") and city_works(empire, city, "art") else 0


def city_works(empire, city, kind=None):
    return [w for w in empire.get("great_works") or []
            if w.get("city") == city["id"] and (kind is None or w["kind"] == kind)]


def waiting_works(empire):
    """Works with no slot yet, waiting for one to open."""
    if not works_game(empire):
        return []
    rehouse_works(empire)
    return [w for w in great_works(empire) if w.get("city") is None]


def houses_waiting(empire, iid):
    """Names of the waiting Works this building would give a slot to."""
    eff = (rules.BUILDINGS.get(iid) or {}).get("effect") or {}
    out = []
    for kind, spec in rules.WORKS.items():
        names = [w["name"] for w in waiting_works(empire) if w["kind"] == kind]
        out += names[:int(eff.get(spec["slot"], 0))]
    return out


def free_work_slots(empire, city, kind):
    return city_work_slots(empire, city)[kind] - len(city_works(empire, city, kind))


def empire_free_slots(empire, kind):
    return sum(max(0, free_work_slots(empire, c, kind)) for c in empire.get("cities") or [])


def city_works_made(empire, city, kind):
    """Works of this kind commissioned in this city. 0.56.10 counts them per city;
    an older save starts from the ones it holds that it made itself."""
    made = (city or {}).get("works_made")
    if made is not None:
        return int(made.get(kind, 0))
    return sum(1 for w in empire.get("great_works") or []
               if w["kind"] == kind and w.get("city") == (city or {}).get("id") and not w.get("stolen_from"))


def work_cost(empire, kind, city=None):
    """Culture for the next Work of this kind in this city (0.56.10): the base
    price in a city that has commissioned none, dearer for each one it has.
    No city: the capital's price. Angkor Wat takes a share off (cheap_works)."""
    spec = rules.WORKS[kind]
    if city is None:
        city = (empire.get("cities") or [None])[0]
    cost = spec["cost"] + spec["cost_step"] * city_works_made(empire, city, kind)
    if cheap_works(empire):
        cost = math.ceil(round(cost * (1.0 - empire_effects(empire).get("works_discount", 0.0)), 6))
    return int(cost)


def work_title(empire, kind, n):
    """The n-th Work of this kind an empire makes, named from a list that
    starts somewhere different for every player."""
    titles = rules.WORK_TITLES[kind]
    start = zlib.crc32(("%s:%s" % (empire.get("uid"), kind)).encode()) % len(titles)
    name = titles[(start + n) % len(titles)]
    return name if n < len(titles) else "%s %s" % (name, "II" if n < 2 * len(titles) else n // len(titles) + 1)


def rehouse_works(empire):
    """Keep every Work in a slot. Works over a city's slots (its Museum was
    knocked out) move to a free slot in another city, or wait unhoused,
    earning nothing, until one opens. Safe to call any time."""
    cities = empire.get("cities") or []
    works = empire.get("great_works") or []
    for kind in rules.WORKS:
        room = {c["id"]: city_work_slots(empire, c)[kind] for c in cities}
        homeless = []
        for w in works:
            if w["kind"] != kind:
                continue
            if room.get(w.get("city"), 0) > 0:
                room[w["city"]] -= 1
            else:
                homeless.append(w)
        for w in homeless:
            w["city"] = next((cid for cid in room if room[cid] > 0), None)
            if w["city"] is not None:
                room[w["city"]] -= 1


def commission_work(empire, city, kind, gold=False):
    """Spend culture on a Work of Writing or Art for this city, or gold with Italy's
    Medici Bank (`gold`). (ok, message)"""
    if not works_game(empire):
        return False, texts.t("build.not_this_game")
    if kind not in rules.WORKS:
        return False, texts.t("build.unknown")
    if free_work_slots(empire, city, kind) <= 0:
        return False, texts.t("works.no_slot_" + kind, city=city["name"])
    cost = work_cost(empire, kind, city)
    if gold:
        cost = kits.work_gold(empire, kind, city)
        if cost is None:
            return False, texts.t("build.not_this_game")
        have = empire["resources"].get("gold", 0.0)
        if have < cost:
            return False, texts.t("buy.cant_afford", cost=cost, have=int(have))
        empire["resources"]["gold"] = have - cost
        return True, make_work(empire, city, kind)
    have = empire["resources"].get("culture", 0.0)
    if have < cost:
        return False, texts.t("works.cant_afford", cost=cost, have=int(have))
    empire["resources"]["culture"] = have - cost
    return True, make_work(empire, city, kind)


def make_work(empire, city, kind, free=False):
    """A new Work for this city, however it was paid for. A free one takes a slot
    anywhere, or waits for one, and leaves the price of the next alone. Returns its message."""
    if free:
        slot = next((c for c in [city] + empire["cities"] if free_work_slots(empire, c, kind) > 0), None)
    here = city.setdefault("works_made", {k: city_works_made(empire, city, k) for k in rules.WORKS})
    here[kind] = int(here.get(kind, 0)) + (not free)
    made = empire.setdefault("works_made", {})
    n = int(made.get(kind, 0))
    made[kind] = n + 1
    work = {"id": "%s:%s%d" % (empire.get("uid"), kind[0], n + 1), "kind": kind,
            "name": work_title(empire, kind, n), "city": (slot or {}).get("id") if free else city["id"], "day": int(empire.get("day", 1))}
    great_works(empire).append(work)
    if free and not slot:
        return texts.t("kit.work_waits", name=work["name"])
    return texts.t("works.made_" + kind, name=work["name"], city=(slot if free else city)["name"],
                   renown=rules.WORKS[kind]["renown"])


def receive_work(empire, work, from_name=None):
    """A Work our Spy brought home. It takes a free slot, or waits for one."""
    if not work or not work.get("id"):
        return None
    if any(w["id"] == work["id"] for w in empire.get("great_works") or []):
        return None
    got = {"id": str(work["id"]), "kind": work.get("kind") or "art", "name": str(work.get("name") or "a Work"),
           "city": None, "day": int(empire.get("day", 1)), "stolen_from": from_name}
    if got["kind"] not in rules.WORKS:
        return None
    great_works(empire).append(got)
    rehouse_works(empire)
    return got


def lose_work(empire, work_id=None, kind="art"):
    """A rival's Spy took a Work: the one named, or our best of that kind."""
    works = empire.get("great_works") or []
    pick = next((w for w in works if w["id"] == work_id), None)
    if pick is None:
        housed = [w for w in works if w["kind"] == kind]
        pick = max(housed, key=lambda w: (w.get("city") is not None, w["id"]), default=None)
    if pick is None:
        return None
    works.remove(pick)
    rehouse_works(empire)
    return pick


def best_art(empire):
    """The Work of Art a thief would take: a housed one first."""
    arts = [w for w in empire.get("great_works") or [] if w["kind"] == "art"]
    return max(arts, key=lambda w: (w.get("city") is not None, w["id"]), default=None)


def works_renown_per_tick(empire):
    """Renown housed Works earn on each tile tick (renown_mult raises it)."""
    if not works_game(empire):
        return 0.0
    base = sum(rules.WORKS[w["kind"]]["renown"] for w in empire.get("great_works") or []
               if w.get("city") is not None and w["kind"] in rules.WORKS)
    base += sum(salon_renown(empire, c) for c in empire.get("cities") or [])
    if trial_pick(empire) == "renown":
        base += sum(temple_renown(empire, c) for c in empire.get("cities") or [])
    return base * (1.0 + empire_effects(empire).get("renown_mult", 0.0))


def city_works_renown_per_tick(empire, city):
    """The part of works_renown_per_tick earned by Works housed in this city."""
    if not works_game(empire):
        return 0.0
    base = sum(rules.WORKS[w["kind"]]["renown"] for w in empire.get("great_works") or []
               if w.get("city") == city["id"] and w["kind"] in rules.WORKS)
    base += salon_renown(empire, city)
    if trial_pick(empire) == "renown":
        base += temple_renown(empire, city)
    return base * (1.0 + empire_effects(empire).get("renown_mult", 0.0))


def pay_works(empire, share):
    """Pay `share` ticks of Works Renown, in whole points on by-card games."""
    amount = works_renown_per_tick(empire) * share
    if amount <= 0:
        return 0.0
    if tiles_by_card(empire):
        amount = _whole(empire, "works_renown", amount)
    if amount:
        add_renown(empire, amount)
        today = empire.setdefault("today", {r: 0.0 for r in RESOURCES})
        today["renown"] = today.get("renown", 0.0) + amount
    return amount


def works_status(empire):
    """What the page needs to show Works, or None outside works games."""
    if not works_game(empire):
        return None
    rehouse_works(empire)
    names = {c["id"]: c["name"] for c in empire.get("cities") or []}
    return {"works": [dict(w, cityName=names.get(w.get("city")),
                           renown=rules.WORKS[w["kind"]]["renown"]) for w in great_works(empire)],
            "cost": {k: work_cost(empire, k) for k in rules.WORKS},
            "costByCity": {c["id"]: {k: work_cost(empire, k, c) for k in rules.WORKS}
                           for c in empire.get("cities") or []},
            "renown": {k: v["renown"] for k, v in rules.WORKS.items()},
            "perTick": works_renown_per_tick(empire),
            "slots": {c["id"]: city_work_slots(empire, c) for c in empire.get("cities") or []},
            "envoyCulture": envoy_culture(empire),
            "envoyReady": rules.UNITS["warrior"].get("tech") in empire["techs"]["researched"]}


def spy_charges(empire):
    """Finished Covert Operations waiting for a target."""
    return int(empire.get("spies") or 0) if empire.get("espionage") else 0


def can_send_spy(empire, uid):
    """Whether a spy can be sent at this player right now, and why not."""
    if not empire.get("espionage"):
        return False, texts.t("spy.not_this_game")
    if spy_charges(empire) < 1:
        return False, texts.t("spy.none_ready")
    if not uid or uid == empire.get("uid"):
        return False, texts.t("spy.no_target")
    return True, ""


def send_spy(empire, uid, name=None):
    """Spend a spy on a rival. Returns (ok, message, request) for the sync."""
    ok, why = can_send_spy(empire, uid)
    if not ok:
        return False, why, None
    empire["spies"] = spy_charges(empire) - 1
    return True, texts.t("spy.sent", player=name or uid), {"to": uid}


def refund_spy(empire):
    """The server turned an operation down; the spy is still in hand (0.45+:
    a Spy back at your capital)."""
    cities = empire.get("cities") or []
    if walking_spies(empire) and cities:
        empire.setdefault("units", []).append({"id": uuid.uuid4().hex[:8], "type": "spy",
                                               "q": cities[0]["q"], "r": cities[0]["r"],
                                               "moves_left": starting_steps(empire, "spy"),
                                               "goal": None, "auto": False})
        return
    empire["spies"] = int(empire.get("spies") or 0) + 1


def tech_surcharge(empire):
    """Science rivals' spies have added to whatever this empire researches next
    (0.45+ games). It stays with research until a tech is finished."""
    return float(empire.get("tech_surcharge") or 0.0)


def tech_step(empire):
    """0.71+ medium and long games: what each step deeper into the tree adds to a tech's price."""
    return rules.by_length(rules.LONG_TECH_STEP_071, empire.get("target_days")) if empire.get("long_pace") else 0.0


def tech_price(empire, tid):
    """A technology's full price in this game, before Insights and Spies."""
    return rules.tech_base_cost(tid, dear_techs(empire), tech_step(empire)) * science_unit(empire) * kits.tech_share(empire, tid)


def current_tech_cost(empire, tid):
    """What finishing `tid` costs this empire: Eureka, spies (a tripled tech in
    older games, a surcharge on the one being researched in 0.45+)."""
    has_eureka = rules.eureka_id(empire, tid) in (empire.get("eurekas") or [])
    discount = rules.eureka_discount(empire_effects(empire), dear_techs(empire))
    cost = rules.tech_cost(tid, has_eureka, discount, spied=is_spied(empire, tid), dear=dear_techs(empire), step=tech_step(empire)) * science_unit(empire) * kits.tech_share(empire, tid)
    if tid == (empire.get("techs") or {}).get("current"):
        cost += tech_surcharge(empire)
    return cost


def walking_spies(empire):
    """0.45+ games: a Covert Operation makes a Spy unit that has to walk to a
    rival's capital, instead of a spy sent from the Race tab."""
    return bool(empire.get("espionage")) and dear_techs(empire)


def spies_in_hand(empire):
    """Spies ready to use: waiting in the Race tab, or walking."""
    return spy_charges(empire) + sum(1 for u in empire.get("units") or [] if u.get("type") == "spy")


def rival_capital(rival):
    """(q, r) of a rival's capital (their first city), or None."""
    cities = rival.get("cities") or []
    return (cities[0]["q"], cities[0]["r"]) if cities else None


def spy_outcome(empire, rival, renown_target):
    """What a Spy reaching this rival's capital would do, by the server's rule
    (server _spy_effect): "art", "renown", "trial", "surcharge", "tech" (games
    before 0.45) or None (nothing to hit; the Spy comes back)."""
    if works_game(empire) and rival.get("art") and empire_free_slots(empire, "art") > 0:
        return "art"
    sci = rival.get("science") or {}
    progress = float(rival.get("science_progress") or sci.get("progress") or 0.0)
    share = float(rival.get("renown") or 0.0) / renown_target if renown_target else 0.0
    if share >= progress:
        return "renown"
    if not dear_techs(empire):
        return "tech"
    if sci.get("unlocked"):
        return None if sci.get("complete") else "trial"
    return "surcharge"


def send_spy_to_capital(empire, world, rival):
    """0.45+: start the nearest free Spy walking to this rival's capital."""
    cap = rival_capital(rival or {})
    if not cap:
        return False, texts.t("spy.no_capital")
    free = [u for u in empire.get("units") or [] if u.get("type") == "spy" and not u.get("goal")]
    if not free:
        return False, texts.t("spy.none_free")
    u = min(free, key=lambda u: (mapgen.distance((u["q"], u["r"]), cap), u["id"]))
    ok, msg = send_unit(empire, world, u["id"], *cap)
    return ok, (texts.t("spy.walking_046" if trial_phases(empire) else "spy.walking", player=rival.get("name") or "a rival") if ok else msg)


def spy_arrivals(empire, rivals=(), busy=()):
    """Spies standing on a rival's capital: they act now. Removes them and
    returns [{"to": uid, "name": name}]. A rival in `busy` already has an
    operation waiting on the server; that Spy waits for the next sync."""
    out, used = [], set(busy)
    caps = {rival_capital(r): r for r in rivals or () if r.get("uid") != empire.get("uid") and rival_capital(r)}
    by_uid = {r["uid"]: r for r in rivals or () if r.get("uid") != empire.get("uid")}
    keep = []
    for u in empire.get("units") or []:
        m = u.get("mission") if u.get("type") == "spy" and spy_missions(empire) else None
        if m:
            # 0.56+: a Spy on a mission acts on reaching its target, nowhere else.
            rival = by_uid.get(m.get("to"))
            if (rival is not None and rival["uid"] not in used
                    and mapgen.key(u["q"], u["r"]) == m.get("site")):
                used.add(rival["uid"])
                out.append({"to": rival["uid"], "name": rival.get("name"),
                            "trail": list(u.get("trail") or [mapgen.key(u["q"], u["r"])]),
                            "mission": m.get("mission"), "site": m.get("site"),
                            "kind": m.get("kind"), "city": m.get("city")})
                continue
            keep.append(u)
            continue
        rival = caps.get((u["q"], u["r"])) if u.get("type") == "spy" else None
        if rival is not None and rival["uid"] not in used:
            used.add(rival["uid"])
            out.append({"to": rival["uid"], "name": rival.get("name"),
                        "trail": list(u.get("trail") or [mapgen.key(u["q"], u["r"])])})
            continue
        keep.append(u)
    if out:
        empire["units"] = keep
    return out


def watch_tiles(building_kinds):
    """Tiles with a Watchtower, from a {tile: building} map."""
    return [k for k, b in (building_kinds or {}).items() if b == "watchtower"]


def spy_watch(building_kinds, missions=False):
    """(tiles, radius) that show rival Spies: Watchtowers, or in 0.56+ games
    (spy_missions) Intelligence Bureaus."""
    if missions:
        return ([k for k, b in (building_kinds or {}).items() if b == "intel_bureau"],
                rules.SPY_BUREAU_REVEAL)
    return watch_tiles(building_kinds), rules.SPY_REVEAL_RADIUS


# -- 0.56+ spy missions ---------------------------------------------------------

def spy_missions(empire):
    """0.56+ games: a Spy is sent on a mission (research, or a Work from a
    building), and Intelligence Bureaus rather than Watchtowers stop Spies."""
    return bool((empire or {}).get("spy_missions"))


def site_city(cities, key):
    """The city a building tile belongs to (of a public cities list): the nearest."""
    try:
        at = mapgen.unkey(key)
    except (ValueError, AttributeError, TypeError):
        return None
    return min(cities or [], key=lambda c: (mapgen.distance(at, (c["q"], c["r"])), c.get("name") or ""),
               default=None)


def bureau_cities(rival):
    """Names of a rival's cities with an Intelligence Bureau, from their public row."""
    cities = rival.get("cities") or []
    out = set()
    for k, b in (rival.get("building_kinds") or {}).items():
        if b == "intel_bureau":
            c = site_city(cities, k)
            if c:
                out.add(c.get("name"))
    return out


def spy_targets(rival, works=True, seen=None):
    """0.56+: where a Spy can go at this rival, from their public row. Research at
    the capital first, then the Palace and each city's Museums and Archives (one
    row per city and kind): [{"mission", "kind", "site", "city", "bureau"}].
    `seen` (the sender's explored tiles): only cities whose tile you've seen, and
    in them only the buildings whose tile you've seen."""
    cities = rival.get("cities") or []
    if not cities:
        return []
    if seen is not None:
        seen = set(seen)
        out = spy_targets(rival, works)
        known = {c.get("name") for c in cities if mapgen.key(c["q"], c["r"]) in seen}
        return [t for t in out if t["city"] in known and (t["kind"] in ("palace", "city") or t["site"] in seen)]
    bureaus = bureau_cities(rival)
    cap = cities[0]
    cap_key = mapgen.key(cap["q"], cap["r"])
    def size(c):
        return int(c.get("pop") or 1)       # shown beside the city's name
    out = [{"mission": "science", "kind": "palace", "site": cap_key, "city": cap.get("name"),
            "bureau": cap.get("name") in bureaus, "pop": size(cap)}]
    # Incite a revolt at any of their cities.
    out += [{"mission": "revolt", "kind": "city", "site": mapgen.key(c["q"], c["r"]), "city": c.get("name"),
             "bureau": c.get("name") in bureaus, "pop": size(c)} for c in cities]
    if not works:
        return out          # no Works in this game: no Work to steal
    out.append({"mission": "work", "kind": "palace", "site": cap_key, "city": cap.get("name"),
                "bureau": cap.get("name") in bureaus, "pop": size(cap)})
    order = {c.get("name"): i for i, c in enumerate(cities)}
    rows = {}
    for k, b in sorted((rival.get("building_kinds") or {}).items()):
        if b not in rules.SPY_WORK_SITES:
            continue
        c = site_city(cities, k)
        if c and (c.get("name"), b) not in rows:
            rows[(c.get("name"), b)] = {"mission": "work", "kind": b, "site": k, "city": c.get("name"),
                                         "bureau": c.get("name") in bureaus, "pop": size(c)}
    out += sorted(rows.values(), key=lambda t: (order.get(t["city"], 99), t["kind"] != "museum"))
    return out


def free_spies(empire):
    """Spies without a mission (at home, or walking where they were sent before
    missions): sending one on a mission re-tasks it."""
    return [u for u in empire.get("units") or [] if u.get("type") == "spy" and not u.get("mission")]


def send_spy_mission(empire, world, rival, mission, site, unit_id=None):
    """0.56+: start the nearest free Spy (or this one, re-tasked) toward one of
    this rival's spy_targets."""
    target = next((t for t in spy_targets(rival or {}, works_game(empire), _explored(empire))
                   if t["mission"] == mission and t["site"] == site), None)
    if not target:
        return False, texts.t("spy.target_gone")
    free = free_spies(empire)
    if unit_id:
        free = [u for u in empire.get("units") or [] if u.get("type") == "spy" and u["id"] == unit_id]
    if not free:
        return False, texts.t("spy.none_free")
    at = mapgen.unkey(site)
    u = min(free, key=lambda u: (mapgen.distance((u["q"], u["r"]), at), u["id"]))
    before = u.get("mission")
    u["mission"] = {"to": rival["uid"], "mission": mission, "site": site,
                    "kind": target["kind"], "city": target["city"]}
    ok, msg = send_unit(empire, world, u["id"], *at)
    if not ok:
        if before:
            u["mission"] = before
        else:
            u.pop("mission", None)
        return False, msg
    return True, texts.t({"science": "spy.mission_science", "revolt": "spy.mission_revolt"}.get(mission, "spy.mission_work"),
                         player=rival.get("name") or "a rival", city=target["city"],
                         building=rules.BUILDINGS[target["kind"]]["name"] if target["kind"] in rules.BUILDINGS
                         else texts.t("spy.palace"))


def revolt_tiles(owned, rival, city_name):
    """0.56+: the land that breaks away when a Spy incites a revolt in this city
    of `rival` (a public row): up to SPY_REVOLT_TILES of `owned` (their tile
    keys) whose nearest city it is and that guard_reason doesn't protect,
    farthest first."""
    cities = rival.get("cities") or []
    city = next((c for c in cities if c.get("name") == city_name), None)
    if not city:
        return []
    keep = {mapgen.key(o["q"], o["r"]) for o in rival.get("outposts") or []}
    picks = []
    for k in sorted(set(owned or ())):
        if k in keep or guard_reason(cities, k, rival.get("fortified"), rival.get("wonder_tiles"),
                                     rival.get("wonder_building"), rival.get("building_tiles")):
            continue
        near = site_city(cities, k)
        if near is not city and (near or {}).get("name") != city_name:
            continue
        picks.append((-mapgen.distance(mapgen.unkey(k), (city["q"], city["r"])), k))
    picks.sort()
    return [k for _d, k in picks[:rules.SPY_REVOLT_TILES]]


def revolt_damage_sites(rival, city_name, taken=()):
    """0.56.7: the districts a revolt in this city of `rival` (a public row)
    damages: up to SPY_REVOLT_BUILDINGS of its building tiles, the dearest
    first, that pillage_guard doesn't protect and that aren't pillaged already
    (`taken`). They stop working until a Builder repairs them, like a pillage."""
    cities = rival.get("cities") or []
    city = next((c for c in cities if c.get("name") == city_name), None)
    if not city:
        return []
    taken = set(taken or ())
    picks = []
    for k, b in sorted((rival.get("building_kinds") or {}).items()):
        if k in taken or b not in rules.BUILDINGS or pillage_guard(rival, k):
            continue
        near = site_city(cities, k)
        if near is not city and (near or {}).get("name") != city_name:
            continue
        picks.append((-rules.BUILDINGS[b].get("cost", 0), k))
    picks.sort()
    return [k for _c, k in picks[:rules.SPY_REVOLT_BUILDINGS]]


def public_works(empire):
    """0.56+: the Works a rival's Spy could take, with the tile of the city
    holding each ("at"); unhoused Works can't be taken."""
    cities = {c["id"]: mapgen.key(c["q"], c["r"]) for c in empire.get("cities") or []}
    return [{"id": w["id"], "name": w["name"], "kind": w["kind"], "at": cities[w["city"]]}
            for w in empire.get("great_works") or [] if w.get("city") in cities][:60]


def work_to_steal(works, cities, kind, city_name):
    """0.56+: what a Spy takes from a rival's building: the best Work held in
    that city (Art before Writing) of the kinds that building holds."""
    city = next((c for c in cities or [] if c.get("name") == city_name), None)
    if not city:
        return None
    at = mapgen.key(city["q"], city["r"])
    kinds = rules.SPY_WORK_SITES.get(kind) or tuple(rules.WORKS)
    held = [w for w in works or [] if w.get("at") == at and w.get("kind") in kinds]
    return max(held, key=lambda w: (rules.WORKS.get(w["kind"], {}).get("renown", 0), str(w["id"])),
               default=None)


def steal_tech(empire, their_techs):
    """0.56+: a Spy that sabotaged a rival's research brings back the cheapest of
    their techs we could research now (not the one under way, never the final
    tech); with none, SPY_TECH_SURCHARGE science toward our research. Messages."""
    tech = empire["techs"]
    theirs = set(their_techs or ())
    pick = [t for t in available_techs(empire)
            if t in theirs and t != tech.get("current") and t != rules.SCIENCE_FINAL_TECH]
    if pick:
        tid = min(pick, key=lambda t: (rules.TECHS[t]["cost"], t))
        tech["researched"].append(tid)
        tech.setdefault("banked", {}).pop(tid, None)
        if tech.get("target") == tid:
            tech["target"] = None
        return [texts.t("spy.tech_stolen", tech=rules.TECHS[tid]["name"])]
    empire.setdefault("resources", {})
    stolen = rules.SPY_TECH_SURCHARGE * science_unit(empire)
    amount = float(empire["resources"].get("science", 0.0)) + stolen
    return [texts.t("spy.science_stolen", science=stolen)] + (apply_science(empire, amount) or [])


def hide_spies(rows, viewer_uid, watchtowers, radius=None):
    """Rows as `viewer_uid` may see them: rival Spies only within
    SPY_REVEAL_RADIUS of one of the viewer's Watchtowers (0.45+ games), or
    `radius` of the tiles given (0.56+: Intelligence Bureaus, spy_watch)."""
    towers = [mapgen.unkey(k) for k in watchtowers or ()]
    reach = rules.SPY_REVEAL_RADIUS if radius is None else radius
    out = []
    for row in rows:
        units = row.get("units") or []
        if row.get("uid") == viewer_uid or not any(u.get("type") == "spy" for u in units):
            out.append(row)
            continue
        # The Pentagon: Bureaus (radius given) never show that player's Spies.
        hidden = radius is not None and "pentagon" in (row.get("wonders") or ())
        seen = [u for u in units if u.get("type") != "spy"
                or (not hidden and any(mapgen.distance((u["q"], u["r"]), t) <= reach for t in towers))]
        out.append(dict(row, units=seen))
    return out


def spy_hits_trial(empire):
    """0.45+ games: a spy at someone whose Clinical Trial is open sets it back."""
    if trial_unlocks(empire):
        # The early phases are open for days: a Spy goes for what they are researching.
        entry = trial_entry(empire)
        return entry is not None and float(entry.get("progress") or 0.0) > 0 and (
            empire.get("science_focus") == "trial" or trial_done(empire) >= 2)
    return dear_techs(empire) and trial_entry(empire) is not None


def apply_spy_ops(empire, ops, world=None):
    """Record operations the server says landed on us. Returns messages."""
    if not empire.get("espionage"):
        return []
    seen = empire.setdefault("spy_ops_seen", [])
    spied = empire.setdefault("spied", {})
    done = set((empire.get("techs") or {}).get("researched") or [])
    msgs = []
    for op in ops or []:
        oid = op.get("id")
        if not oid or oid in seen:
            continue
        seen.append(oid)
        if (op.get("kind") or "tech") == "renown":
            # Silence renown from the day it lands. Older ops carry no kind and
            # are always technology hits.
            days = int(op.get("days") or rules.SPY_RENOWN_DAYS)
            until = max(int(empire.get("renown_hushed_until") or 0),
                        int(empire.get("day", 1)) + days)
            empire["renown_hushed_until"] = until
            msgs.append(texts.t(("spy.hushed_049" if works_game(empire) else "spy.hushed")
                                if days == 1 else "spy.hushed_days", days=days))
            continue
        if op.get("kind") == "revolt":
            # 0.56+: a rival's Spy incited a revolt. tech: "city|tile;tile;..." --
            # those tiles break away (the server dropped them already) and
            # tonight's upkeep costs more.
            city, _sep, keys = str(op.get("tech") or "").partition("|")
            lost = [k for k in keys.split(";") if k]
            if world:
                gone = empire.setdefault("released_today", [])
                for k in lost:
                    t = world.get("tiles", {}).get(k)
                    if t and t.get("owner") == empire.get("uid"):
                        t["owner"] = None
                    if k not in gone:
                        gone.append(k)
                for c in empire.get("cities") or []:
                    reassign_worked(empire, world, c)
            empire["upkeep_surge"] = max(float(empire.get("upkeep_surge") or 0.0), rules.SPY_REVOLT_UPKEEP)
            msgs.append(texts.t("spy.revolt_theirs", city=city or "a city", count=len(lost),
                                s="" if len(lost) == 1 else "s",
                                pct=int(round(rules.SPY_REVOLT_UPKEEP * 100))))
            continue
        if op.get("kind") == "work":
            # 0.56+: a rival's Spy took a Work from one of our buildings (by id only).
            works = empire.get("great_works") or []
            lost = next((w for w in works if w["id"] == op.get("tech")), None)
            if lost:
                works.remove(lost)
                rehouse_works(empire)
                msgs.append(texts.t("spy.work_stolen", name=lost["name"]))
            continue
        if op.get("kind") == "caught" and spy_missions(empire):
            # 0.56+: an Intelligence Bureau stopped a rival's Spy (tech: the city).
            msgs.append(texts.t("spy.caught_bureau_theirs", player=op.get("name") or "a rival",
                                city=op.get("tech") or "a city"))
            continue
        if op.get("kind") == "art":
            # 0.49+ (works): a rival's Spy took a Work of Art.
            lost = lose_work(empire, op.get("tech") or None, "art")
            if lost:
                msgs.append(texts.t("spy.art_stolen", name=lost["name"]))
            continue
        if op.get("kind") == "surcharge" or (op.get("kind") == "trial" and trial_unlocks(empire)
                                             and not spy_hits_trial(empire)):
            extra = float(op.get("science") or rules.SPY_TECH_SURCHARGE) * science_unit(empire)
            empire["tech_surcharge"] = tech_surcharge(empire) + extra
            msgs.append(texts.t("spy.surcharge", science=int(round(extra))))
            continue
        if op.get("kind") == "caught":
            # 0.46+: one of our Watchtowers stopped a rival's Spy.
            msgs.append(texts.t("spy.caught_theirs", player=op.get("name") or "a rival"))
            continue
        if op.get("kind") == "trial":
            entry = trial_entry(empire)
            if entry is not None:
                lost = min(float(entry.get("progress") or 0.0),
                           float(op.get("science") or rules.SPY_TRIAL_SCIENCE) * science_unit(empire))
                entry["progress"] = float(entry.get("progress") or 0.0) - lost
                msgs.append(texts.t("spy.trial_hit", science=int(round(lost)),
                                    item=trial_name(empire)))
            continue
        tech = op.get("tech")
        if not tech or tech not in rules.TECHS or tech in done or tech in spied:
            continue
        spied[tech] = op.get("from")
        msgs.append(texts.t("spy.hit", tech=rules.TECHS[tech]["name"]))
    if len(seen) > 200:
        del seen[:-200]
    return msgs


def spy_status(empire):
    """What the page needs to show espionage, or None when the game has none."""
    if not empire.get("espionage"):
        return None
    spied = empire.get("spied") or {}
    spies = [u for u in empire.get("units") or [] if u.get("type") == "spy"]
    walking = walking_spies(empire)
    return {"ready": (len(free_spies(empire)) if spy_missions(empire)
                      else sum(1 for u in spies if not u.get("goal")) if walking else spy_charges(empire)),
            "walking": walking, "onTheWay": sum(1 for u in spies if u.get("goal")),
            "towersCatch": trial_phases(empire) and not spy_missions(empire),
            "missions": spy_missions(empire),
            # 0.56.4: free slots for a stolen Work (none: it waits unhoused).
            "room": ({k: empire_free_slots(empire, k) for k in rules.WORKS} if works_game(empire) else None),
            # 0.56+: Spies on their way, and where to.
            "away": [dict(u["mission"], unit=u["id"]) for u in spies if u.get("mission")],
            "built": int(empire.get("spies_built") or 0),
            "spied": sorted(spied),
            "hushed": renown_hushed(empire),
            "hushedUntil": empire.get("renown_hushed_until"),
            "researched": bool(rules.SPY_TECH in
                               ((empire.get("techs") or {}).get("researched") or []))}


def shelf_key(kind, item_id):
    return f"{kind}:{item_id}"


def shelved_progress(city, kind, item_id):
    return (city.get("shelved") or {}).get(shelf_key(kind, item_id), 0.0)


def queue_item(empire, city, kind, item_id, world=None, site=None):
    """Queue an item, attaching map-placed buildings and wonders to `site`."""
    ok, msg = can_build(empire, city, kind, item_id, world)
    if not ok:
        return False, msg
    entry = {"kind": kind, "id": item_id}
    if kind == "unit" and item_id == "settler":
        entry["locked_cost"] = item_cost(empire, kind, item_id)
    if kind == "wonder" and empire.get("wonder_sites") and world:
        site = site or (wonder_site_options(empire, world, city, item_id) or [None])[0]
        ok, why = check_wonder_site(empire, world, city, site, item_id) if site else (False, texts.x("Pick a tile to build it on."))
        if not ok:
            return False, why
        entry["site"] = site
    if kind == "building" and empire.get("spatial_buildings") and world:
        site = site or (building_site_options(empire, world, city, item_id) or [None])[0]
        ok, why = check_building_site(empire, world, city, site, item_id) if site else \
            (False, texts.t("site.pick_building"))
        if not ok:
            return False, why
        entry["site"] = site
    shelf = city.setdefault("shelved", {})
    progress = shelf.pop(shelf_key(kind, item_id), 0.0)
    entry["progress"] = progress
    queue = city["queue"]
    if kind == "project" and rules.PROJECTS[item_id].get("victory"):
        queue.insert(0, entry)
    elif is_conversion(kind, item_id):
        # One conversion at a time: a new one replaces the old.
        replaced = next((q["id"] for q in queue if is_conversion(q["kind"], q["id"])), None)
        queue[:] = [q for q in queue if not is_conversion(q["kind"], q["id"])]
        queue.append(entry)
        if replaced and replaced != item_id:
            return True, texts.t("build.conversion_replaced", item=rules.PROJECTS[item_id]["name"],
                                 old=rules.PROJECTS[replaced]["name"])
    elif kind == "project" and rules.PROJECTS[item_id].get("repeat"):
        queue.append(entry)                       # a Covert Operation: last, as before
    else:
        # Trade goods never finishes, so anything real goes ahead of it; behind
        # it, a Settler would never get any production at all.
        at = next((i for i, q in enumerate(queue) if q["kind"] == "project"), len(queue))
        queue.insert(at, entry)
    if entry.get("site"):
        reassign_worked(empire, world, city)      # a wonder's tile can't be worked
    name = item_name(empire, kind, item_id)
    msg = texts.t("build.queued", item=name)
    if progress > 0:
        msg = texts.t("build.queued_kept", item=name, production=round(progress))
    saved = city.get("prod_stored", 0.0)
    if world is not None and saved > 0 and queue[0] is entry and kind != "project":
        # Production saved while the city had nothing to build goes in now,
        # not on the next review, so its progress and gold price are right away.
        done = advance_queue(empire, world, city, saved)
        msg += " " + texts.t("build.used_saved", production=round(saved))
        if done:
            msg += " " + " ".join(done)
    return True, msg


def finish_now(empire, world, city, kind, item_id):
    """Practice games: finish something the moment it's queued. Returns the
    completion message, or None for things that never finish or win the game."""
    spec = _table(kind).get(item_id) or {}
    if kind == "project" and (spec.get("converts") or spec.get("victory")):
        return None
    for i, q in enumerate(city.get("queue") or []):
        if q["kind"] == kind and q["id"] == item_id:
            city["queue"].pop(i)
            return _complete(empire, world, city, q)
    return None


def unqueue_item(empire, city, index):
    """Take something off the list but keep whatever went into it."""
    queue = city.get("queue") or []
    if not 0 <= index < len(queue):
        return False, texts.t("build.not_queued")
    entry = queue.pop(index)
    name = item_name(empire, entry["kind"], entry["id"])
    progress = entry.get("progress", 0.0)
    if progress > 0:
        city.setdefault("shelved", {})[shelf_key(entry["kind"], entry["id"])] = progress
        return True, texts.t("build.removed_kept", item=name, production=round(progress))
    return True, texts.t("build.removed", item=name)


def queue_first(empire, city, index):
    """Move something on the list to the front. What it was ahead of keeps its progress."""
    queue = city.get("queue") or []
    if not 0 <= index < len(queue):
        return False, texts.t("build.not_queued")
    entry = queue[index]
    if is_conversion(entry["kind"], entry["id"]):
        return False, ""            # turning production into something is always last
    queue.insert(0, queue.pop(index))
    return True, texts.t("build.moved_first", item=item_name(empire, entry["kind"], entry["id"]))


def _table(kind):
    return {"building": rules.BUILDINGS, "unit": rules.UNITS,
            "wonder": rules.WONDERS, "project": rules.PROJECTS}[kind]


def wonder_tiles(empire):
    """(finished, being built): tile key -> wonder id for this empire's wonder sites."""
    building = {}
    for c in empire.get("cities", []):
        for q in c.get("queue", []):
            if q["kind"] == "wonder" and q.get("site"):
                building[q["site"]] = q["id"]
    return dict(empire.get("wonder_tiles") or {}), building


def building_tiles(empire):
    """(finished, being built): tile key -> building id for spatial-building games."""
    placing = {}
    for c in empire.get("cities", []):
        for q in c.get("queue", []):
            if q["kind"] == "building" and q.get("site"):
                placing[q["site"]] = q["id"]
    return dict(empire.get("building_tiles") or {}), placing


def has_building(empire, k):
    """A building of yours stands on tile k, or is going up there."""
    return any(k in group for group in building_tiles(empire))


def no_peak_sites(empire):
    """0.45+ games: no building or wonder on a mountain or a volcano (a
    Watchtower may stand on a mountain: placement "peak_ok")."""
    return bool(empire and empire.get("no_peak_sites"))


def is_peak(tile):
    return bool(tile) and (tile.get("terrain") == "mountain" or bool(tile.get("volcano")))


def peak_blocked(empire, tile, spec):
    """Whether the no-peaks rule keeps this building or wonder off this tile."""
    if not (no_peak_sites(empire) and is_peak(tile)):
        return False
    return bool(tile.get("volcano")) or not (spec.get("placement") or {}).get("peak_ok")


def _peak_free_text(prefix, item_id, empire):
    """The site text for a game without peak sites, if this item's differs."""
    if not no_peak_sites(empire):
        return None
    terrains = ((rules.BUILDINGS if prefix == "buildingplace." else rules.WONDERS)
                .get(item_id, {}).get("placement") or {}).get("terrain") or ()
    peak_ok = ((rules.BUILDINGS if prefix == "buildingplace." else rules.WONDERS)
               .get(item_id, {}).get("placement") or {}).get("peak_ok")
    return texts.t(prefix + item_id + "_no_peaks") if "mountain" in terrains and not peak_ok else None


def wonder_placement_desc(item_id, empire=None):
    """Player-facing placement rule for a wonder."""
    spec = rules.WONDERS.get(item_id, {})
    return (_peak_free_text("wonderplace.", item_id, empire)
            or spec.get("placement_desc") or texts.t("wonderplace." + item_id))


def _placement_matches(spec, tile, world=None, empire=None):
    """Shared terrain, water, feature and completed-structure adjacency rules."""
    if not tile or tile.get("terrain") == "ocean":
        return False
    if peak_blocked(empire, tile, spec):
        return False
    placement = spec.get("placement") or {}
    terrains = tuple(placement.get("terrain") or ())
    if terrains and tile.get("terrain") not in terrains:
        return False
    if placement.get("shore"):
        # The waterfront: a coast tile, or land on a river or the shoreline.
        if tile.get("terrain") != "coast":
            if not rules.is_land(tile.get("terrain")):
                return False
            near = [world["tiles"].get(mapgen.key(*n)) for n in mapgen.neighbors(tile["q"], tile["r"])] \
                if world else []
            if not tile.get("river") and not any(t and t.get("terrain") == "coast" for t in near):
                return False
    elif not terrains and not rules.is_land(tile.get("terrain")):
        return False
    if placement.get("river") and not rules.river_tile(tile):
        return False
    if world and placement.get("fresh_water"):
        near = [world["tiles"].get(mapgen.key(*n)) for n in mapgen.neighbors(tile["q"], tile["r"])]
        if not tile.get("river") and not any(t and t.get("terrain") == "mountain" for t in near):
            return False
    if world and placement.get("water_access"):
        near = [world["tiles"].get(mapgen.key(*n)) for n in mapgen.neighbors(tile["q"], tile["r"])]
        if not tile.get("river") and not any(t and t.get("terrain") == "coast" for t in near):
            return False
    stack = tuple(placement.get("on_building") or ())
    if stack and empire and empire.get("spatial_buildings"):
        # Raised on top of an existing structure, so the site is that tile, not
        # one beside it. The terrain rule comes with whatever it stands on.
        # The tile has to hold the base itself, not something already built on
        # it, or a second Satellite would go up on the first.
        here = building_tiles(empire)[0].get(mapgen.key(tile["q"], tile["r"]))
        if here not in stack or tile.get("owner") != empire["uid"]:
            return False
    required = tuple(placement.get("adjacent_building") or ())
    if required and empire and empire.get("spatial_buildings"):
        built = building_tiles(empire)[0]
        adjacent = {mapgen.key(*n) for n in mapgen.neighbors(tile["q"], tile["r"])}
        if not any(k in adjacent and set(rules.stands_on(bid)) & set(required)
                   and (world["tiles"].get(k) or {}).get("owner") == empire["uid"]
                   for k, bid in built.items()):
            return False
    adjacent_any = tuple(placement.get("adjacent_any") or ())
    adjacent_all = tuple(placement.get("adjacent_all") or ())
    if world and (adjacent_any or adjacent_all):
        near = [world["tiles"].get(mapgen.key(*n)) for n in mapgen.neighbors(tile["q"], tile["r"])]
        near = [t for t in near if t]
        built = building_tiles(empire)[0] if empire and empire.get("spatial_buildings") else {}
        cities = {(c["q"], c["r"]) for c in (empire or {}).get("cities", [])}

        def matches_clause(clause):
            dynamic = any(k in clause for k in ("building", "improvement", "city", "border"))
            # Layout audits and legacy, non-spatial games have no completed map
            # structures to inspect. Runtime placement in spatial games enforces
            # every clause.
            if dynamic and not (empire and empire.get("spatial_buildings")):
                return True
            count = 0
            for nt in near:
                nk = mapgen.key(nt["q"], nt["r"])
                if clause.get("terrain") and nt.get("terrain") not in tuple(clause["terrain"]):
                    continue
                if clause.get("resource") and nt.get("resource") not in tuple(clause["resource"]):
                    continue
                if clause.get("improvement") and (rules.counts_as(nt.get("improvement")) not in tuple(clause["improvement"])
                                                  or nt.get("owner") != empire["uid"]):
                    continue
                if clause.get("building") and (
                        not set(rules.stands_on(built.get(nk))) & set(clause["building"])
                        or nt.get("owner") != empire["uid"]):
                    continue
                if clause.get("city") and (nt["q"], nt["r"]) not in cities:
                    continue
                if clause.get("border") and (nt.get("owner") == empire["uid"]
                                             or not rules.is_land(nt.get("terrain"))):
                    continue        # the edge of your land: land beside it that isn't yours
                count += 1
            return count >= int(clause.get("count", 1))

        if adjacent_any and not any(matches_clause(clause) for clause in adjacent_any):
            return False
        if adjacent_all and not all(matches_clause(clause) for clause in adjacent_all):
            return False
    return True


def building_placement_matches(item_id, tile, world=None, empire=None):
    spec = rules.BUILDINGS.get(item_id, {})
    if (beside_wonder(tile, item_id) and rules.is_land(tile.get("terrain")) and tile.get("terrain") != "ocean"
            and not peak_blocked(empire, tile, spec)):
        return True              # beside its natural wonder, any land will do
    if special_item(empire, "building", item_id).get("any_land"):
        return bool(tile) and rules.is_land(tile.get("terrain")) and not peak_blocked(empire, tile, spec)
    return _placement_matches(spec, tile, world, empire)


def wonder_placement_matches(item_id, tile, world=None, empire=None):
    """Whether a tile's terrain features meet this wonder's placement rule."""
    return _placement_matches(rules.WONDERS.get(item_id, {}), tile, world, empire)


def wonder_site_range(empire):
    """(nearest, farthest) a wonder may stand from the city that builds it."""
    return rules.WONDER_SITE_RANGE_PAR if empire.get("prod_par") else rules.WONDER_SITE_RANGE


def check_wonder_site(empire, world, city, k, item_id=None):
    """Can this city build this wonder on tile k? (ok, reason)"""
    t = world["tiles"].get(k) if world else None
    lo, hi = wonder_site_range(empire)
    if t is None or t.get("owner") != empire["uid"]:
        return False, texts.t("site.not_yours")
    if t["terrain"] == "ocean":
        return False, texts.t("site.land_only")
    if peak_blocked(empire, t, rules.WONDERS.get(item_id) or {}):
        return False, texts.t("site.no_peaks")
    if item_id and not wonder_placement_matches(item_id, t, world, empire):
        return False, texts.t("site.requirement", requirement=wonder_placement_desc(item_id, empire))
    if not item_id and not rules.is_land(t["terrain"]):
        return False, texts.t("site.land_only")
    d = mapgen.distance(mapgen.unkey(k), (city["q"], city["r"]))
    if not lo <= d <= hi:
        return False, (texts.t("site.distance_within", max=hi) if lo <= 1
                       else texts.t("site.distance", min=lo, max=hi))
    built, building = wonder_tiles(empire)
    placed, placing = building_tiles(empire)
    if k in built or k in building or k in placed or k in placing:
        return False, texts.t("site.taken")
    if empire.get("spatial_buildings") and (t.get("natural_wonder") or t.get("improvement")):
        return False, texts.t("site.feature_taken")
    if any((c["q"], c["r"]) == mapgen.unkey(k) for c in empire.get("cities", [])):
        return False, texts.t("site.city")
    return True, ""


def wonder_site_options(empire, world, city, item_id=None):
    """Tiles this city could build a particular wonder on, fortified ones first."""
    fort = set(empire.get("fortified") or [])
    out = [mapgen.key(q, r) for q, r in mapgen.workable_tiles(city["q"], city["r"], wonder_site_range(empire)[1])
           if check_wonder_site(empire, world, city, mapgen.key(q, r), item_id)[0]]
    return sorted(out, key=lambda k: (on_foxglove(empire, world["tiles"][k]), k not in fort, k))


def building_placement_desc(item_id, empire=None):
    if special_item(empire, "building", item_id).get("any_land"):
        return texts.t("special.any_land")
    spec = rules.BUILDINGS.get(item_id, {})
    return (_peak_free_text("buildingplace.", item_id, empire)
            or spec.get("placement_desc") or texts.t("buildingplace." + item_id))


def check_building_site(empire, world, city, k, item_id):
    """Can this city put this building on tile k? Anywhere in the city's own
    land (tiles you own within its working radius) that meets the building's
    placement rule, except on a city."""
    t = world["tiles"].get(k) if world else None
    if t is None or t.get("owner") != empire["uid"]:
        return False, texts.t("site.not_yours")
    if (rules.BUILDING_SITE_MAX is not None
            and mapgen.distance(mapgen.unkey(k), (city["q"], city["r"])) > rules.BUILDING_SITE_MAX):
        return False, texts.t("site.not_city", city=city.get("name") or texts.x("the city"), max=rules.BUILDING_SITE_MAX)
    # 0.56.10: the city's own land -- your tiles nearer to it than to your other
    # cities, as for the tiles it works (city_reach) -- however far out.
    if rules.BUILDING_SITE_MAX is None and nearest_own_city(empire, k) is not city:
        return False, texts.t("site.not_city_land", city=city.get("name") or texts.x("the city"))
    if peak_blocked(empire, t, rules.BUILDINGS.get(item_id) or {}):
        return False, texts.t("site.volcano" if t.get("volcano") else "site.no_peaks")
    if not building_placement_matches(item_id, t, world, empire):
        return False, texts.t("site.requirement", requirement=building_placement_desc(item_id, empire))
    wonders = wonder_tiles(empire)
    placed, placing = building_tiles(empire)
    stack = tuple((rules.BUILDINGS.get(item_id, {}).get("placement") or {}).get("on_building") or ())
    # The one tile this may share is the finished structure it stands on. One
    # addition per tile, and not while the thing underneath is still going up.
    on_its_base = placed.get(k) in stack
    if any(k in group for group in wonders + (placing,)) or (k in placed and not on_its_base):
        return False, texts.t("site.taken")
    if not on_its_base and (t.get("natural_wonder") or t.get("improvement")):
        return False, texts.t("site.feature_taken")
    if any((c["q"], c["r"]) == mapgen.unkey(k) for c in empire.get("cities", [])):
        return False, texts.t("site.city")
    return True, ""


def building_site_options(empire, world, city, item_id):
    """Every tile of your land this city could put the building on, the
    game's own pick first: a site whose neighbours stay open for the buildings
    and wonders that must stand beside this one, then the one nearest the city.

    Buildings can go anywhere you own, so the ranking only looks at a site's
    own neighbours; scoring every site against every other tile was fine
    within two tiles of a city but far too slow across a whole empire.
    """
    uid = empire["uid"]
    reach = rules.BUILDING_SITE_MAX
    owned = ([k for k in (mapgen.key(q, r) for q, r in mapgen.workable_tiles(city["q"], city["r"], reach))
              if (world["tiles"].get(k) or {}).get("owner") == uid]
             if reach is not None else _owned(uid, world))
    out = [k for k in owned if check_building_site(empire, world, city, k, item_id)[0]]
    if len(out) < 2:
        return out

    def building_dependencies(spec):
        placement = spec.get("placement") or {}
        needed = set(placement.get("adjacent_building") or ())
        for clause in tuple(placement.get("adjacent_any") or ()) + tuple(placement.get("adjacent_all") or ()):
            needed.update(clause.get("building") or ())
        return needed

    building_supports = [bid for bid, spec in rules.BUILDINGS.items()
                         if bid != item_id and item_id in building_dependencies(spec)]
    wonder_supports = [wid for wid, spec in rules.WONDERS.items()
                       if item_id in building_dependencies(spec)]
    home = (city["q"], city["r"])
    own = special_item(empire, "building", item_id)

    def rank(k):
        useful = 0
        if building_supports or wonder_supports:
            placed = empire.setdefault("building_tiles", {})
            old = placed.get(k)
            placed[k] = item_id
            beside = [mapgen.key(*n) for n in mapgen.neighbors(*mapgen.unkey(k))]
            useful += sum(1 for bid in building_supports
                          if any(check_building_site(empire, world, city, n, bid)[0] for n in beside))
            useful += sum(1 for wid in wonder_supports
                          if any(check_wonder_site(empire, world, city, n, wid)[0] for n in beside))
            if old is None:
                placed.pop(k, None)
            else:
                placed[k] = old
        return (on_foxglove(empire, world["tiles"][k]), not beside_wonder(world["tiles"][k], item_id),
                -beside_count(empire, world, k) if own else 0, -useful, mapgen.distance(mapgen.unkey(k), home), k)
    return sorted(out, key=rank)


def building_site_reason(empire, world, city, item_id):
    if not empire.get("spatial_buildings") or not world:
        return None
    if building_site_options(empire, world, city, item_id):
        return None
    return texts.t("site.building_none", city=city["name"],
                   requirement=building_placement_desc(item_id, empire))


def site_reason(empire, world, city, item_id):
    """Why this city can't build a wonder for want of a site, or None."""
    if not empire.get("wonder_sites") or not world:
        return None
    if wonder_site_options(empire, world, city, item_id):
        return None
    lo, hi = wonder_site_range(empire)
    if lo <= 1:
        return texts.t("site.none_within", max=hi, city=city["name"])
    return texts.t("site.none", min=lo, max=hi, city=city["name"],
                   requirement=wonder_placement_desc(item_id, empire))


def city_projects(empire):
    """0.41+ games: Scholarships and Festival, and each conversion needs its tech."""
    return bool(empire.get("city_projects"))


def is_conversion(kind, item_id):
    """Trade goods, Scholarships, Festival. (The Covert Operation repeats too,
    but finishes into a spy like any other item.)"""
    return kind == "project" and bool((rules.PROJECTS.get(item_id) or {}).get("converts"))


def project_tech(empire, item_id):
    """The tech a project needs here: before 0.41, Trade goods needs none."""
    spec = rules.PROJECTS.get(item_id) or {}
    if spec.get("converts") and not city_projects(empire):
        return None
    return spec.get("tech")


def can_build(empire, city, kind, item_id, world=None):
    spec = _table(kind).get(item_id)
    if not spec:
        return False, texts.t("build.unknown")
    if special_item(empire, kind, item_id):
        spec = dict(spec, name=item_name(empire, kind, item_id))
    if is_conversion(kind, item_id) and item_id != "trade" and not city_projects(empire):
        return False, texts.t("build.not_this_game")
    if kind == "building" and item_id == "survey_office" and not empire.get("territory_frontier"):
        return False, texts.t("build.not_this_game")
    if kind == "building" and item_id == "mint" and not gold_land(empire):
        return False, texts.t("build.not_this_game")
    if kind == "building" and item_id == "walls" and pillage_game(empire):
        return False, texts.t("build.not_this_game")
    if kind == "building" and spec.get("works_only") and not works_game(empire):
        return False, texts.t("build.not_this_game")
    if kind == "building" and spec.get("capital_only") and not is_capital(empire, city):
        return False, texts.t("build.capital_only", item=spec["name"])
    if kind == "building" and not building_in_game(empire, item_id):
        return False, texts.t("build.not_this_game")
    if kind == "unit" and item_id == "warrior" and works_game(empire):
        return False, texts.t("works.envoy_culture", cost=envoy_culture(empire))
    if kind == "project" and spec.get("spy") and not empire.get("espionage"):
        return False, texts.t("build.not_this_game")
    if kind == "unit" and spec.get("from_project"):
        return False, texts.t("build.spy_from_operation")
    if kind == "wonder" and not wonder_in_game(empire, item_id):
        return False, texts.t("build.not_this_game")
    if (kind == "wonder" and empire.get("unique_wonders")
            and item_id in (empire.get("rival_wonders") or [])):
        return False, texts.t("build.wonder_claimed", item=spec["name"])
    req = ("cartography" if kind == "building" and item_id == "survey_office"
           and not empire.get("survey_branch") else
           project_tech(empire, item_id) if kind == "project" else item_tech(empire, kind, item_id))
    if req and req not in empire["techs"]["researched"]:
        return False, texts.t("build.needs_tech", tech=rules.TECHS[req]["name"])
    if kind == "unit" and item_id == "settler" and city.get("pop", 1) < 2:
        return False, texts.t("build.settler_pop")
    if kind == "building" and item_id in city.get("buildings", []) and not repeatable(item_id):
        return False, texts.t("build.have_building", item=spec["name"])
    if kind == "building" and item_id == "healing_temple" and item_id not in city.get("buildings", []):
        most = 2 if trial_done(empire) >= 2 else 1
        going = sum(1 for c in empire.get("cities") or [] if item_id in (c.get("damaged") or {})
                    or (c is not city and any(q["kind"] == "building" and q["id"] == item_id for q in c.get("queue") or [])))
        if len(temple_cities(empire)) + going >= most:
            return False, texts.t("trial.temple_max_%d" % most)
    if kind == "building" and item_id in (city.get("damaged") or {}):
        return False, texts.t("build.damaged_building", item=spec["name"])
    if kind == "building":
        why = building_site_reason(empire, world, city, item_id)
        if why:
            return False, why
    if kind == "wonder" and item_id in empire.get("wonders", []):
        return False, texts.t("build.have_wonder", item=spec["name"])
    if kind == "project" and spec.get("victory"):
        if science_trial(empire):
            # Researched now, from the tech tree, not built in a city.
            return False, texts.t("build.trial_in_research", item=spec["name"])
        if empire.get("mission_complete"):
            return False, texts.t("build.mission_complete", trial=trial_name(empire))
        other = next((c for c in empire.get("cities", []) if c is not city
                      and any(q["kind"] == "project" and q["id"] == item_id
                              for q in c.get("queue") or [])), None)
        if other:
            return False, texts.t("build.other_city", city=other["name"], item=spec["name"])
    if any(q["kind"] == kind and q["id"] == item_id for q in city["queue"]):
        return False, texts.t("build.already_queued", item=spec["name"])
    if kind == "wonder":
        why = site_reason(empire, world, city, item_id)
        if why:
            return False, why
        other = next((c for c in empire.get("cities", []) if c is not city
                      and any(q["kind"] == "wonder" and q["id"] == item_id for q in c["queue"])), None)
        if other:
            return False, texts.t("build.other_city", city=other["name"], item=spec["name"])
    return True, ""


GOLD_PER_PROD = 2.0   # rush-buy rate, Civ-style


def purchase_cost(empire, city, kind, item_id, currency="gold"):
    """Gold needed to finish an item now, discounting progress already made.

    None when it can't be bought: projects never finish. (`currency` is only
    "gold" since faith was folded into gold.)
    """
    spec = _table(kind).get(item_id)
    if not spec or kind == "project":
        return None
    if currency != "gold":
        return None
    progress = shelved_progress(city, kind, item_id)
    cost = item_cost(empire, kind, item_id)
    for q in city["queue"]:
        if q["kind"] == kind and q["id"] == item_id:
            progress = q["progress"]
            cost = queued_item_cost(empire, q)
            break
    rate = GOLD_PER_PROD / prod_unit(empire)
    # Whole gold, so the price shown is the price charged.
    return float(round(max(0.0, (cost - progress)) * rate))


def item_progress(city, kind, item_id):
    for q in city["queue"]:
        if q["kind"] == kind and q["id"] == item_id:
            return q.get("progress", 0.0)
    return shelved_progress(city, kind, item_id)


def purchase(empire, world, city, kind, item_id, currency="gold"):
    """Spend gold to complete an item immediately."""
    if currency != "gold":
        return False, texts.t("buy.gold_only")
    queued = any(q["kind"] == kind and q["id"] == item_id for q in city["queue"])
    if (kind == "wonder" and empire.get("unique_wonders")
            and item_id in (empire.get("rival_wonders") or [])):
        return False, texts.t("build.wonder_claimed", item=rules.WONDERS[item_id]["name"])
    if not queued:
        ok, msg = can_build(empire, city, kind, item_id, world)
        if not ok:
            return False, msg
    elif kind == "wonder" and empire.get("wonder_sites") and world:
        entry = next(q for q in city["queue"] if q["kind"] == kind and q["id"] == item_id)
        if entry.get("site") and (world["tiles"].get(entry["site"]) or {}).get("owner") != empire["uid"]:
            return False, texts.t("buy.site_lost")
    elif kind == "building" and empire.get("spatial_buildings") and world and queued:
        entry = next(q for q in city["queue"] if q["kind"] == kind and q["id"] == item_id)
        if entry.get("site") and (world["tiles"].get(entry["site"]) or {}).get("owner") != empire["uid"]:
            return False, texts.t("buy.site_lost")
    cost = purchase_cost(empire, city, kind, item_id, currency)
    if cost is None:
        if kind == "project":
            return False, texts.t("buy.project")
        return False, texts.t("build.unknown")
    if kind == "wonder":
        need = item_cost(empire, kind, item_id) * rules.WONDER_GOLD_MIN_PROGRESS
        if item_progress(city, kind, item_id) < need:
            return False, texts.t("buy.wonder_too_early", percent=round(rules.WONDER_GOLD_MIN_PROGRESS * 100),
                                  production=round(need - item_progress(city, kind, item_id)))
    have = empire["resources"].get(currency, 0.0)
    if have < cost:
        return False, texts.t("buy.cant_afford", cost=round(cost), have=round(have))
    empire["resources"][currency] = have - cost
    entry = next((q for q in city["queue"] if q["kind"] == kind and q["id"] == item_id),
                 {"kind": kind, "id": item_id})
    if kind == "building" and empire.get("spatial_buildings") and world and not entry.get("site"):
        entry["site"] = (building_site_options(empire, world, city, item_id) or [None])[0]
        if not entry["site"]:
            return False, building_site_reason(empire, world, city, item_id)
    if kind == "wonder" and empire.get("wonder_sites") and world and not entry.get("site"):
        entry["site"] = (wonder_site_options(empire, world, city, item_id) or [None])[0]
        if not entry["site"]:
            return False, site_reason(empire, world, city, item_id)
    city["queue"] = [q for q in city["queue"]
                     if not (q["kind"] == kind and q["id"] == item_id)]
    msg = _complete(empire, world, city, entry)
    return True, msg


def envoy_culture(empire):
    """What an Envoy, or a country's own kind of Envoy, costs in culture."""
    own = empire.get("country_kit") and special_item(empire, "unit", "warrior")
    return int(5 * round(rules.ENVOY_CULTURE_COST * rules.country_pace(empire, "unit") / 5.0)) if own else rules.ENVOY_CULTURE_COST


def buy_envoy(empire, world, city):
    """0.49+ games (works): Envoys are bought with culture, not built."""
    if not works_game(empire):
        return False, texts.t("build.not_this_game")
    spec = rules.UNITS["warrior"]
    if spec.get("tech") and spec["tech"] not in empire["techs"]["researched"]:
        return False, texts.t("build.needs_tech", tech=rules.TECHS[spec["tech"]]["name"])
    cost = envoy_culture(empire)
    have = empire["resources"].get("culture", 0.0)
    if have < cost:
        return False, texts.t("works.cant_afford", cost=cost, have=int(have))
    empire["resources"]["culture"] = have - cost
    return True, _complete(empire, world, city, {"kind": "unit", "id": "warrior"})


def advance_queue(empire, world, city, production, from_reviews=True):
    """Spend production on the head of the queue. Returns completion messages.

    `from_reviews` is False for production that didn't come from studying -- a
    Builder's chop, for one. A victory project won't take it, so the race to
    win is still run on reviews rather than on how many forests you felled.
    """
    done = []
    remaining = production + city.pop("prod_carry", 0.0)
    queue = city["queue"]
    # Saves from before Trade goods sorted last can have it ahead of real items.
    real = [q for q in queue if not is_conversion(q["kind"], q["id"])]
    if real and is_conversion(queue[0]["kind"], queue[0]["id"]):
        queue[:] = real + [q for q in queue if is_conversion(q["kind"], q["id"])]
    while remaining > 0 and city["queue"]:
        head = city["queue"][0]
        if head["kind"] == "wonder" and head["id"] in empire.get("wonders", []):
            # Already finished elsewhere (e.g. bought with gold): keep what went in.
            city["queue"].pop(0)
            remaining += head.get("progress", 0.0)
            continue
        if (head["kind"] == "wonder" and empire.get("unique_wonders")
                and head["id"] in (empire.get("rival_wonders") or [])):
            city["queue"].pop(0)
            remaining += head.get("progress", 0.0) * rules.WONDER_RACE_REFUND
            done.append(texts.t("build.wonder_lost", wonder=rules.WONDERS[head["id"]]["name"]))
            continue
        if (head["kind"] == "wonder" and head.get("site")
                and (world["tiles"].get(head["site"]) or {}).get("owner") != empire["uid"]):
            # Someone took the tile: set the wonder aside with its production and
            # carry on with the rest of the list.
            unqueue_item(empire, city, 0)
            done.append(texts.t("build.wonder_paused", city=city["name"], wonder=rules.WONDERS[head["id"]]["name"]))
            continue
        if (head["kind"] == "building" and head.get("site")
                and (world["tiles"].get(head["site"]) or {}).get("owner") != empire["uid"]):
            unqueue_item(empire, city, 0)
            done.append(texts.t("build.building_paused", city=city["name"],
                                item=item_name(empire, "building", head["id"])))
            continue
        if is_conversion(head["kind"], head["id"]):
            made, msgs = convert_production(empire, city, head["id"], remaining)
            done.extend(msgs)
            head["progress"] = head.get("progress", 0.0) + made
            remaining = 0.0
            break
        if (head["kind"] == "project"
                and (_table("project").get(head["id"]) or {}).get("victory")
                and (science_trial(empire) or not from_reviews)):
            # Chopped or otherwise conjured production: leave it banked. It will
            # go into anything else you queue, just never into the victory.
            break
        cost = queued_item_cost(empire, head) or 9999
        need = max(0.0, cost - head["progress"])
        spend = min(remaining, need)
        head["progress"] += spend
        remaining -= spend
        if head["kind"] == "wonder":
            # The time-limit tiebreak is production actually put into wonders.
            empire["wonder_production"] = empire.get("wonder_production", 0.0) + spend
        if head["progress"] >= cost - 1e-6:
            city["queue"].pop(0)
            done.append(_complete(empire, world, city, head))
            remaining += city.pop("prod_carry", 0.0)          # Germany's Guildhall
        else:
            break
    city["prod_stored"] = remaining
    return done


def conversion_rate(empire, converts):
    """What one point of production makes in a conversion project (before bonuses)."""
    if empire.get("prod_par"):
        return rules.CONVERT_RATES_PAR[converts] * (science_unit(empire) if converts == "science" else 1)
    if converts == "gold":
        return rules.CONVERT_GOLD_PER_PROD if city_projects(empire) else rules.TRADE_GOLD_PER_PROD
    return rules.SCHOLARSHIP_SCIENCE_PER_PROD * science_unit(empire) if converts == "science" else rules.FESTIVAL_CULTURE_PER_PROD


def converted(empire, city, project_id, production):
    """What a conversion project makes of this production in this city, bonuses
    and all. The cards quote this too, so they say exactly what is paid."""
    converts = rules.PROJECTS[project_id]["converts"]
    made = production * conversion_rate(empire, converts)
    if converts == "gold":
        made *= (1.0 + nonbuilding_effects(empire).get("gold_mult", 0.0)
                 + city_building_effect(city, "gold_mult"))
    elif converts == "culture":
        made *= culture_mult(empire)
    return made


def convert_production(empire, city, project_id, production):
    """A conversion project's output for this production: (amount made, messages)."""
    spec = rules.PROJECTS[project_id]
    msgs = []
    today = empire.setdefault("today", {})
    res = empire["resources"]
    made = converted(empire, city, project_id, production)
    if spec["converts"] == "gold":
        res["gold"] = res.get("gold", 0.0) + made
        today["gold"] = today.get("gold", 0.0) + made
        cap_gold(empire)
    elif spec["converts"] == "science":
        today["science"] = today.get("science", 0.0) + made
        msgs = apply_science(empire, res.get("science", 0.0) + made)
    else:
        res["culture"] = res.get("culture", 0.0) + made
        today["culture"] = today.get("culture", 0.0) + made
        _culture_renown(empire, made)
    return made, msgs


def _complete(empire, world, city, entry):
    """Finish a queued item; the message points the review readout at the city."""
    return note_focus(_complete_item(empire, world, city, entry), {"kind": "city", "id": city["id"]})


def _finish_special(empire, world, city, item_id, site):
    """A building is done: what this empire's country makes of it. Returns a message or ""."""
    spec = special(empire)
    if spec.get("carry") and spec["base"] in city["buildings"] and item_id != spec["base"]:
        city["prod_carry"] = city.get("prod_carry", 0.0) + spec["carry"]
    if not special_item(empire, "building", item_id):
        return ""
    if site:
        city["special_site"] = site
    if spec["id"] == "star_tower" and "around" not in spec:
        return " ".join(grant_free_eurekas(empire, 1, "star_tower:%s" % site))
    if spec["id"] == "land_office":
        empire["free_claims"] = int(empire.get("free_claims") or 0) + spec["claims"]
        return texts.t("special.land_office.ready", count=empire["free_claims"])
    if spec["id"] == "caravanserai":
        _join_by_road(empire, world, city)
    return ""


def _complete_item(empire, world, city, entry):
    kind, item_id = entry["kind"], entry["id"]
    (city.get("shelved") or {}).pop(shelf_key(kind, item_id), None)
    if kind == "building":
        city.setdefault("buildings", []).append(item_id)
        if item_id != "watchtower":          # a city can have several: the map says which stand by one
            _note_wonder(city, item_id, ((world or {}).get("tiles") or {}).get(entry.get("site")))
        if entry.get("site"):
            empire.setdefault("building_tiles", {})[entry["site"]] = item_id
            reassign_worked(empire, world, city)
        done = texts.t("build.done_building", city=city["name"], item=item_name(empire, "building", item_id))
        extra = _finish_special(empire, world, city, item_id, entry.get("site"))
        return done + (" " + extra if extra else "")
    if kind == "wonder":
        empire.setdefault("wonder_costs", {})[item_id] = queued_item_cost(empire, entry)
        if item_id not in empire.setdefault("wonders", []):
            empire["wonders"].append(item_id)
        if entry.get("site"):
            empire.setdefault("wonder_tiles", {})[entry["site"]] = item_id
            reassign_worked(empire, world, city)
        empire.setdefault("wonder_origins", {})[item_id] = city["id"]
        # finish_item returns one line, so any Eurekas the wonder grants ride
        # along on the end of it.
        free = int((rules.WONDERS[item_id].get("effect") or {}).get("free_eurekas", 0))
        extra = " ".join(grant_free_eurekas(empire, free, item_id)) if free else ""
        n = len(set(empire["wonders"]))
        values = {"city": city["name"], "wonder": rules.WONDERS[item_id]["name"], "count": n,
                  "target": rules.WONDER_VICTORY_COUNT}
        done = (texts.t("build.done_wonder_copy", **values)
                if item_id in (empire.get("rival_wonders") or []) else
                texts.t("build.done_wonder", **values))
        return done + (" " + extra if extra else "")
    if kind == "project":
        if rules.PROJECTS[item_id].get("victory") == "science":
            empire["mission_complete"] = True
            return texts.t("build.done_mission", city=city["name"], item=rules.PROJECTS[item_id]["name"])
        if rules.PROJECTS[item_id].get("spy"):
            empire["spies_built"] = int(empire.get("spies_built") or 0) + 1
            if walking_spies(empire):
                # 0.45+: a Spy you walk to a rival's capital.
                spy = {"id": uuid.uuid4().hex[:8], "type": "spy", "q": city["q"], "r": city["r"],
                       "moves_left": starting_steps(empire, "spy"), "goal": None, "auto": False}
                empire.setdefault("units", []).append(spy)
                return texts.t("build.done_spy_unit", city=city["name"])
            empire["spies"] = int(empire.get("spies") or 0) + 1
            return texts.t("build.done_spy", city=city["name"])
        return texts.t("build.done_project", city=city["name"], item=rules.PROJECTS[item_id]["name"])
    unit = {
        "id": uuid.uuid4().hex[:8],
        "type": item_id,
        "q": city["q"], "r": city["r"],
        # Movement comes from review ticks. Finishing a unit does not give it a
        # free turn before the player studies again (the Transcontinental
        # Railway does: starting_steps).
        "moves_left": starting_steps(empire, item_id),
        "goal": None,
        # Scouts head off on their own; you can switch this off per unit.
        "auto": rules.UNITS[item_id]["role"] == "explore",
    }
    if "charges" in rules.UNITS[item_id]:
        unit["charges"] = rules.UNITS[item_id]["charges"]
        if item_id == "builder":                       # Bronze Working
            unit["charges"] += int(empire_effects(empire).get("builder_charges", 0)) + special(empire, "elephant_team").get("charges", 0)
        if item_id == "warrior":                       # Envoys: Diplomacy
            unit["charges"] += int(empire_effects(empire).get("envoy_charges", 0))
        if item_id == rules.CAPTURE_UNIT:              # Warriors: Tactics
            unit["charges"] += int(empire_effects(empire).get("warrior_charges", 0))
    if "lifetime_steps" in rules.UNITS[item_id]:
        unit["steps_left"] = unit_lifetime(empire, item_id)
        if special_item(empire, "unit", item_id).get("lasting"):
            unit.pop("steps_left")
    if special_item(empire, "unit", item_id):
        unit["home"] = city["id"]                      # where a Hanse Merchant's trade goes
    empire.setdefault("units", []).append(unit)
    reveal(empire, unit["q"], unit["r"], rules.UNITS[item_id]["sight"])
    if item_id == "settler" and city.get("pop", 1) > 1:
        # The settlers are people: they leave the city that sent them. Without
        # this, expanding cost only production, so a wide empire kept every
        # citizen it had ever grown and its tile income snowballed.
        city["pop"] -= 1
        city["food_stored"] = min(city.get("food_stored", 0.0), food_to_grow(city["pop"], empire))
        reassign_worked(empire, world, city)
        return texts.t("build.done_settler", city=city["name"],
                       item=item_name(empire, "unit", item_id), pop=city["pop"])
    return texts.t("build.done_unit", city=city["name"], item=item_name(empire, "unit", item_id))


# ---------------------------------------------------------------------------
# Research
# ---------------------------------------------------------------------------

def available_techs(empire):
    done = set(empire["techs"]["researched"])
    return [t for t, spec in rules.TECHS.items()
            if (t != "surveying" or empire.get("survey_branch"))
            # A gated tech needs its game's flag; games older than the flag lack it.
            and (t not in rules.GATED_TECHS or empire.get(rules.GATED_TECHS[t]))
            and t not in done and all(r in done for r in tech_reqs(empire, t))]


def tech_reqs(empire, tech_id):
    """Preserve former prerequisites: Cartography's in games made before 0.20,
    Masonry's (Pottery, now Mining) in games made before 0.46."""
    if tech_id == "cartography" and not empire.get("survey_before_carto"):
        return ["sailing"]
    if tech_id == "masonry" and not trial_phases(empire):
        return ["pottery"]
    if tech_id == "acoustics" and not rules_052(empire):
        return ["printing_press"]        # Works games before 0.52: the Opera House's tech
    if tech_id == "printing_press" and works_game(empire) and not rules_052(empire):
        return ["heritage"]              # ...which, like Music Theory now, comes from Heritage
    return rules.TECHS[tech_id]["reqs"]


def tech_path(empire, tech_id):
    """Unresearched techs needed to reach tech_id, prerequisites first."""
    done = set(empire["techs"]["researched"])
    order, seen = [], set()

    def visit(t):
        if t in done or t in seen:
            return
        seen.add(t)
        for req in tech_reqs(empire, t):
            visit(req)
        order.append(t)

    visit(tech_id)
    return order


def _next_on_path(empire, target):
    """Cheapest tech on the way to target that can be started right now."""
    avail = set(available_techs(empire))
    steps = [t for t in tech_path(empire, target) if t in avail]
    if not steps:
        return None
    return min(steps, key=lambda t: rules.TECHS[t]["cost"])


# ---- the player's research list: techs["queue"] holds what comes after techs["current"], in
# the order it will be researched, each after everything it needs. (Computer players set a
# goal instead, techs["target"]; a player's goal from before 0.68 reads as its steps.)

# Medical Breakthroughs' phases can be on it too, as "trial1", "trial2" and "trial3".
# One that still waits for something keeps its place while the next one starts.

def phase_item(phase):
    return "trial%d" % phase


PHASE_ITEMS = {phase_item(n): n for n in range(1, rules.TRIAL_PHASES + 1)}


def _list_reqs(empire, item):
    """What has to be finished before this can start: technologies and phases."""
    phase = PHASE_ITEMS.get(item)
    if not phase:
        return tech_reqs(empire, item)
    tech = {1: rules.TRIAL_OPEN_TECH, rules.TRIAL_PHASES: rules.SCIENCE_FINAL_TECH}.get(phase)
    return ([phase_item(phase - 1)] if phase > 1 else []) + ([tech] if tech else [])


def _list_done(empire):
    return set(empire["techs"]["researched"]) | {phase_item(n) for n in range(1, trial_done(empire) + 1)}


def _list_name(item):
    phase = PHASE_ITEMS.get(item)
    return texts.t("trial.phase", phase=PHASE_NUMERALS[phase]) if phase else rules.TECHS[item]["name"]


def _list_active(empire):
    """What the science is going into: a technology, or a phase."""
    if empire.get("science_focus") == "trial" and trial_unlocks(empire):
        return phase_item(min(rules.TRIAL_PHASES, trial_done(empire) + 1))
    return empire["techs"].get("current")


def _research_steps(empire, item, have=()):
    """This and all it still needs, in the order it would be researched, cheapest
    first; `have` counts as done."""
    done, left = _list_done(empire) | set(have), []

    def visit(t):
        if t not in done and t not in left:
            left.append(t)
            for req in _list_reqs(empire, t):
                visit(req)

    def cost(t):
        return rules.TRIAL_PHASE_COST[PHASE_ITEMS[t] - 1] if t in PHASE_ITEMS else rules.TECHS[t]["cost"]
    visit(item)
    left = [t for t in tech_path(empire, item) if t in left] if item in rules.TECHS else left
    out = []
    while left:
        ready = [t for t in left if all(r in done for r in _list_reqs(empire, t))]
        if not ready:
            return []
        t = min(ready, key=cost)
        left.remove(t)
        done.add(t)
        out.append(t)
    return out


def research_order(empire):
    """What's researched after the current one, in order."""
    tech = empire["techs"]
    skip = _list_done(empire) | {tech.get("current"), _list_active(empire)}
    phases = trial_unlocks(empire) and not empire.get("mission_complete")
    out = [t for t in tech.get("queue") or [] if (t in rules.TECHS or phases and t in PHASE_ITEMS) and t not in skip]
    if tech.get("target"):
        have = [t for t in [tech.get("current")] + out if t]
        out += _research_steps(empire, tech["target"], have)
    return out


def research_plan(empire):
    """research_order for the page: with the science going to a phase, a technology
    that was set aside for it is the next one."""
    tech = empire["techs"].get("current")
    aside = tech and _list_active(empire) != tech
    return ([tech] if aside else []) + research_order(empire)


def _set_order(empire, order):
    empire["techs"]["queue"] = list(order)
    empire["techs"]["target"] = None


def _bank_current(empire):
    """Stop the current technology, keeping the science in it."""
    tech = empire["techs"]
    if tech.get("current") and tech.get("progress", 0.0) > 0:
        tech.setdefault("banked", {})[tech["current"]] = tech["progress"]
    tech["current"], tech["progress"] = None, 0.0


def _tidy_list(empire):
    """A technology set aside for a phase goes back on the list, in first place."""
    order = research_plan(empire)
    if order and order[0] == empire["techs"].get("current"):
        _bank_current(empire)
        _set_order(empire, order)
    return order


def phase_waits(empire, item):
    """What a phase still waits for, in words, or ""."""
    phase = PHASE_ITEMS.get(item)
    if not phase or phase == trial_done(empire) + 1 and trial_entry(empire) is not None:
        return ""
    if phase > trial_done(empire) + 1:
        return texts.t("trial.after", phase=PHASE_NUMERALS[phase - 1])
    n = next((n for n in trial_need(empire) if not n["ok"]), None)
    opens = rules.TRIAL_OPEN_TECH if phase == 1 else rules.SCIENCE_FINAL_TECH
    return texts.t("trial.need_" + n["id"], have=n["have"], want=n["want"], tech=rules.TECHS[opens]["name"]) if n else ""


def _research_refused(empire, tech_id):
    phase = PHASE_ITEMS.get(tech_id)
    if phase:
        if not trial_unlocks(empire) or empire.get("mission_complete"):
            return texts.t("build.not_this_game")
        return texts.t("research.done_already", tech=_list_name(tech_id)) if phase <= trial_done(empire) else ""
    if tech_id not in rules.TECHS:
        return texts.t("research.unknown")
    if tech_id in rules.GATED_TECHS and not empire.get(rules.GATED_TECHS[tech_id]):
        return texts.t("research.locked")
    if tech_id == "surveying" and not empire.get("survey_branch"):
        return texts.t("research.locked")
    if tech_id in empire["techs"]["researched"]:
        return texts.t("research.done_already", tech=rules.TECHS[tech_id]["name"])
    return ""


def list_research(empire, tech_id, now=False):
    """Add a technology or a phase to the end of the list, after whatever it still needs.
    With `now`, or with nothing being researched, it (or the first it needs) starts at once."""
    why = _research_refused(empire, tech_id)
    if why:
        return False, why
    order, was = _tidy_list(empire), _list_active(empire)
    if was and not now:
        order += _research_steps(empire, tech_id, [was] + order)
        _set_order(empire, order)
        return True, ""
    steps = _research_steps(empire, tech_id)
    if not steps:
        return False, texts.t("research.cant_aim", tech=_list_name(tech_id))
    if was == steps[0]:
        msg = texts.t("research.already", tech=_list_name(was))
        _set_order(empire, steps[1:] + [t for t in order if t not in steps])
        return True, msg
    first = steps[0]
    if first in PHASE_ITEMS:
        why = phase_waits(empire, first)
        if why and was:
            return False, why
        msg = why or texts.t("science.focus_on", item=trial_name(empire))
        _set_order(empire, steps + [t for t in ([was] if was else []) + order if t not in steps])
        _bank_current(empire)
        _start_next(empire)
    else:
        if was in PHASE_ITEMS:
            empire["science_focus"] = None
        msg = set_research(empire, first)[1]
        _set_order(empire, steps[1:] + [t for t in ([was] if was else []) + order if t not in steps])
    if len(steps) > 1:
        msg = texts.t("research.heading", tech=_list_name(tech_id), count=len(steps), first=_list_name(first))
    return True, msg


def _start_next(empire):
    """The first on the list that can be started becomes the current one."""
    tech, order = empire["techs"], research_order(empire)
    avail = set(available_techs(empire))
    if trial_unlocks(empire) and trial_entry(empire) is not None:
        avail.add(phase_item(trial_done(empire) + 1))
    pick = next((t for t in order if t in avail), None)
    if pick in PHASE_ITEMS:
        empire["science_focus"] = "trial"
    elif pick:
        tech["current"] = pick
        tech["progress"] = tech.setdefault("banked", {}).pop(pick, 0.0)
    if pick:
        _set_order(empire, [t for t in order if t != pick])
    return pick


def drop_research(empire, tech_id):
    """Take one off the list, with whatever on it needs that one."""
    order, gone = _tidy_list(empire), {tech_id}
    for t in order:
        if any(r in gone for r in _list_reqs(empire, t)):
            gone.add(t)
    was = _list_active(empire)
    _set_order(empire, [t for t in order if t not in gone])
    if was and was == tech_id:
        if was in PHASE_ITEMS:
            empire["science_focus"] = None
        _bank_current(empire)
        _start_next(empire)
    return True, ""


def raise_research(empire, tech_id):
    """Move one a place up; from second place it becomes the current one."""
    order = _tidy_list(empire)
    if tech_id not in order:
        return False, ""
    i = order.index(tech_id)
    above = order[i - 1] if i else _list_active(empire)
    if above and above in _list_reqs(empire, tech_id):
        return False, texts.t("research.needs_first", tech=_list_name(above))
    if i:
        order[i - 1], order[i] = order[i], above
        _set_order(empire, order)
        return True, ""
    if tech_id in PHASE_ITEMS:
        why = phase_waits(empire, tech_id)
        if why:
            return False, why
        _bank_current(empire)
        empire["science_focus"], ok, msg = "trial", True, texts.t("science.focus_on", item=trial_name(empire))
    else:
        if tech_id not in available_techs(empire):
            return False, texts.t("research.locked")
        if above in PHASE_ITEMS:
            empire["science_focus"] = None
        ok, msg = set_research(empire, tech_id)
    if ok:
        _set_order(empire, ([above] if above else []) + order[1:])
    return ok, msg


def clear_research(empire):
    """Empty the list; what's being researched goes on."""
    _tidy_list(empire)
    _set_order(empire, [])


def research_towards(empire, tech_id):
    """Research tech_id, or head for it through its prerequisites if locked."""
    if tech_id not in rules.TECHS:
        return False, texts.t("research.unknown")
    if tech_id in rules.GATED_TECHS and not empire.get(rules.GATED_TECHS[tech_id]):
        return False, texts.t("research.locked")
    if tech_id == "surveying" and not empire.get("survey_branch"):
        return False, texts.t("research.locked")
    tech = empire["techs"]
    name = rules.TECHS[tech_id]["name"]
    if tech_id in tech["researched"]:
        return False, texts.t("research.done_already", tech=name)
    if tech_id in available_techs(empire):
        tech["target"] = None
        return set_research(empire, tech_id)

    path = tech_path(empire, tech_id)
    first = _next_on_path(empire, tech_id)
    if first is None:
        return False, texts.t("research.cant_aim", tech=name)
    tech["target"] = tech_id
    ok, msg = set_research(empire, first)
    return ok, texts.t("research.heading", tech=name, count=len(path), first=rules.TECHS[first]["name"])


def set_research(empire, tech_id):
    """Switch research, keeping the science already spent on the old tech."""
    if tech_id not in available_techs(empire):
        return False, texts.t("research.locked")
    tech = empire["techs"]
    name = rules.TECHS[tech_id]["name"]
    if tech.get("current") == tech_id:
        return True, texts.t("research.already", tech=name)

    banked = tech.setdefault("banked", {})
    if tech.get("current") and tech.get("progress", 0.0) > 0:
        banked[tech["current"]] = tech["progress"]
    tech["current"] = tech_id
    tech["progress"] = banked.pop(tech_id, 0.0)
    if tech["progress"] > 0:
        return True, texts.t("research.switched_kept", tech=name, science=round(tech["progress"]))
    return True, texts.t("research.switched", tech=name)


def spend_saved_science(empire):
    """Put science saved while nothing was being researched into what is now."""
    saved = empire["resources"].get("science", 0.0)
    if saved <= 0 or not (empire["techs"].get("current") or trial_unlocks(empire) and empire.get("science_focus") == "trial"):
        return []
    return apply_science(empire, saved)


def dear_techs(empire):
    """0.45+ games: deeper technologies cost more (rules.tech_base_cost)."""
    return bool((empire or {}).get("dear_techs"))


def trial_phases(empire):
    """0.46+ games: the Trial runs in phases, and Watchtowers with
    Counter-intelligence catch Spies instead of Warriors."""
    return bool((empire or {}).get("trial_phases"))


PHASE_NUMERALS = {1: "I", 2: "II", 3: "III"}


def trial_phase_of(progress, cost):
    """1..TRIAL_PHASES for this much of the Trial done."""
    if not cost or cost <= 0:
        return rules.TRIAL_PHASES
    return min(rules.TRIAL_PHASES, 1 + int(rules.TRIAL_PHASES * float(progress) / float(cost) + 1e-9))


def trial_phase(empire):
    """The furthest phase this empire's Trial has reached (1-3), or None when
    the game has no phases or the Trial isn't open. A Spy setting the Trial
    back doesn't take a phase away."""
    if not trial_phases(empire):
        return None
    if empire.get("mission_complete"):
        return rules.TRIAL_PHASES
    if trial_unlocks(empire):
        done = trial_done(empire)
        started = float((empire.get("trial") or {}).get("progress") or 0.0) > 0
        return min(rules.TRIAL_PHASES, done + 1) if done or started else None
    if trial_entry(empire) is None:
        return None
    return max(1, int(empire.get("trial_phase") or 1))


def _enter_trial_phases(empire, entry):
    """Pay for any phase the Trial has just entered. Returns messages."""
    if not trial_phases(empire) or trial_unlocks(empire):
        return []
    cost = queued_item_cost(empire, entry) or 0
    now = trial_phase_of(float(entry.get("progress") or 0.0), cost)
    best = max(1, int(empire.get("trial_phase") or 1))
    msgs = []
    for phase in range(best + 1, now + 1):
        empire["trial_phase"] = phase
        reward = _trial_phase_reward(empire, phase)
        name = trial_name(empire)
        msgs.append(texts.t("science.phase_entered", item=name, phase=PHASE_NUMERALS[phase]) +
                    (" " + reward if reward else ""))
        _popup(empire, {"kind": "trial_phase", "phase": phase, "reward": reward or "",
                        "day": empire.get("day")})
    return msgs


def _finish_phase(empire, entry):
    """0.68+ games: a phase of the trial is paid for. Returns messages."""
    phase = empire["trial_done"] = trial_done(empire) + 1
    entry["progress"] = 0.0
    name = trial_name(empire)
    if phase >= rules.TRIAL_PHASES:
        empire["mission_complete"] = True
        return [texts.t("science.trial_done", item=name)]
    empire["trial_days"] = dict(empire.get("trial_days") or {}, **{str(phase): int(empire.get("day") or 1)})
    _popup(empire, {"kind": "trial_phase", "phase": phase, "pick": trial_pick(empire) or "",
                    "day": empire.get("day")})
    return [note_focus(texts.t("trial.phase_done", item=name, phase=PHASE_NUMERALS[phase]), {"kind": "research"})]


def _trial_phase_reward(empire, phase):
    """Grant what entering `phase` pays (rules.TRIAL_PHASE_REWARDS). Returns its text."""
    kind, amount = rules.TRIAL_PHASE_REWARDS.get(phase, (None, 0))
    if kind == "gold":
        empire["resources"]["gold"] = empire["resources"].get("gold", 0.0) + amount
        today = empire.setdefault("today", {x: 0.0 for x in RESOURCES})
        today["gold"] = today.get("gold", 0.0) + amount
        cap_gold(empire)
        return texts.t("science.phase_gold", gold=amount)
    if kind == "citizen":
        capital = (empire.get("cities") or [None])[0]
        if capital is None:
            return ""
        # Enough food to grow at once: the capital grows on the next review
        # (growth needs the map, which research doesn't have).
        for _ in range(int(amount)):
            capital["food_stored"] = (capital.get("food_stored", 0.0)
                                      + food_to_grow(capital["pop"], empire))
        return texts.t("science.phase_citizen", city=capital["name"])
    return ""


class Roads(set):
    """An empire's road tiles, with what it costs to step onto one and to go
    along it (Railroads make both cheaper)."""
    onto = rules.ROAD_MOVE_COST
    link = rules.ROAD_LINK_COST


class RailRoads(Roads):
    onto = rules.RAIL_ROAD_MOVE_COST
    link = rules.RAIL_ROAD_LINK_COST


def empire_roads(empire):
    rail = "railroads" in ((empire.get("techs") or {}).get("researched") or ())
    return (RailRoads if rail else Roads)(empire.get("roads") or [])


def lays_road(empire, terrain):
    """Does a road-laying Scout leave a road on this ground? On water it is a
    trade route, and takes Sailing; it joins cities as a road does."""
    return rules.is_land(terrain) or "sailing" in ((empire.get("techs") or {}).get("researched") or ())


def half_past_day(empire):
    """Food, gold and science halve past your usual day, like production,
    culture and Works' renown (rules.HALF_PAST_DAY_PACE): 0.54 games, and every
    game from 0.54.2 (the server says so)."""
    return bool((empire or {}).get("half_past_day"))


def paced_lengths(empire):
    """0.55.4+ games: medium and long games are won later (rules.length_pace)."""
    return bool((empire or {}).get("paced_lengths"))


def science_speed(empire):
    """Research speed for this game's length; slower again in paced games, and
    twice the points in double_science games (science_unit)."""
    days = (empire or {}).get("target_days")
    speed = rules.science_speed(days) * science_unit(empire)
    if (empire or {}).get("country_kit"):
        speed *= rules.science_length_070(days)
    if not paced_lengths(empire):
        return speed
    pace = rules.length_pace(days) * float(empire.get("level_pace") or 1.0)
    return speed / pace ** rules.LENGTH_PACE_SCIENCE_EXP


def half_full_ticks(empire):
    """Tile payouts a day pays in full in games that halve past the usual day
    (None: the old FULL_VALUE_PACE, for tile_tick_share)."""
    return tiles_per_day() * rules.HALF_PAST_DAY_PACE if half_past_day(empire) else None


def full_pace(empire):
    """Share of your usual day that food, gold and science pay in full."""
    return rules.HALF_PAST_DAY_PACE if half_past_day(empire) else rules.FULL_VALUE_PACE


def rules_052(empire):
    """0.52+ games: Counterintelligence and Music Theory are techs of their own,
    and wonders cost a round 5."""
    return bool((empire or {}).get("rules_052"))


def counter_intel_tech(player):
    """The tech that gives Counter-intelligence in this player's game."""
    return rules.COUNTER_INTEL_TECH_052 if rules_052(player) else rules.COUNTER_INTEL_TECH


def counter_intel(player):
    """Whether this player has Counter-intelligence (counter_intel_tech).
    Takes a full empire or a public roster row (whose techs are a list)."""
    techs = (player or {}).get("techs")
    done = techs.get("researched") if isinstance(techs, dict) else techs
    return counter_intel_tech(player) in set(done or ())


def item_tech(empire, kind, item_id):
    """The tech an item needs in this game (0.52 moved the Opera House's)."""
    if rules_052(empire) and (kind, item_id) in rules.ITEM_TECHS_052:
        return rules.ITEM_TECHS_052[(kind, item_id)]
    return (_table(kind).get(item_id) or {}).get("tech")


def catching_tower(trail, watchtowers, used=()):
    """The Watchtower that catches a Spy that walked `trail` (tile keys, in
    order): the first one along the route within SPY_CATCH_RADIUS of it that
    hasn't caught a Spy today (`used`). None when the Spy slipped through."""
    used = set(used or ())
    towers = [(k, mapgen.unkey(k)) for k in sorted(watchtowers or ()) if k not in used]
    if not towers:
        return None
    for step in trail or ():
        try:
            at = mapgen.unkey(step)
        except (ValueError, AttributeError):
            continue
        for k, pos in towers:
            if mapgen.distance(at, pos) <= rules.SPY_CATCH_RADIUS:
                return k
    return None


def science_trial(empire):
    """Whether this game runs the victory project on science instead of production."""
    return bool(empire.get("science_trial"))


def trial_unlocked(empire):
    """Science-trial games: the Trial is open to research once the last tech is in.
    0.68+ games: whenever the phase being run has what it needs (trial_need)."""
    if trial_unlocks(empire):
        return not empire.get("mission_complete") and all(n["ok"] for n in trial_need(empire))
    return (science_trial(empire) and not empire.get("mission_complete")
            and rules.SCIENCE_FINAL_TECH in ((empire.get("techs") or {}).get("researched") or ()))


def trial_entry(empire):
    """The empire's Trial, researched from the tech tree (science-trial games):
    {"kind", "id", "progress"}, or None while it is still locked. Its progress
    belongs to the empire, so nothing done in a city can lose it."""
    if not trial_unlocked(empire):
        return None
    entry = empire.get("trial")
    if not isinstance(entry, dict):
        entry = empire["trial"] = {"kind": "project", "id": rules.SCIENCE_PROJECT, "progress": 0.0}
    return entry


def move_trial_to_research(empire):
    """Science-trial games from before 0.45 queued the Trial in a city. Move
    any science already in it (queued or set aside) to the empire. Safe to repeat."""
    if not science_trial(empire):
        return
    best = 0.0
    for c in empire.get("cities") or []:
        keep = []
        for q in c.get("queue") or []:
            if q["kind"] == "project" and (rules.PROJECTS.get(q["id"]) or {}).get("victory"):
                best = max(best, float(q.get("progress") or 0.0))
            else:
                keep.append(q)
        if len(keep) != len(c.get("queue") or []):
            c["queue"] = keep
        shelf = c.get("shelved") or {}
        for key in [k for k in shelf if k == shelf_key("project", rules.SCIENCE_PROJECT)]:
            best = max(best, float(shelf.pop(key) or 0.0))
    if best > 0:
        entry = empire.get("trial")
        if not isinstance(entry, dict):
            entry = empire["trial"] = {"kind": "project", "id": rules.SCIENCE_PROJECT, "progress": 0.0}
        entry["progress"] = max(float(entry.get("progress") or 0.0), best)


def adopt_science_trial(empire):
    """A computer player that was wrongly building the Trial with production
    (servers before 0.45 never set the flag) moves to the science Trial,
    keeping the same share of it done."""
    if science_trial(empire):
        return
    old = item_cost(empire, "project", rules.SCIENCE_PROJECT) or 1.0
    shares = []
    for c in empire.get("cities") or []:
        for q in c.get("queue") or []:
            if q["kind"] == "project" and q["id"] == rules.SCIENCE_PROJECT:
                shares.append(float(q.get("progress") or 0.0) / old)
        shelf = (c.get("shelved") or {}).get(shelf_key("project", rules.SCIENCE_PROJECT))
        if shelf:
            shares.append(float(shelf) / old)
    empire["science_trial"] = True
    new = item_cost(empire, "project", rules.SCIENCE_PROJECT) or 1.0
    for c in empire.get("cities") or []:
        for q in c.get("queue") or []:
            if q["kind"] == "project" and q["id"] == rules.SCIENCE_PROJECT:
                q["progress"] = min(1.0, max(shares or [0.0])) * new
        (c.get("shelved") or {}).pop(shelf_key("project", rules.SCIENCE_PROJECT), None)
    move_trial_to_research(empire)


def victory_project_entry(empire):
    """(city, entry) of the victory project being worked on, or (None, None).
    Science-trial games keep it with the empire (city None) once unlocked."""
    if science_trial(empire):
        return None, trial_entry(empire)
    for c in empire.get("cities") or []:
        for q in c.get("queue") or []:
            if q["kind"] == "project" and (rules.PROJECTS.get(q["id"]) or {}).get("victory"):
                return c, q
    return None, None


def set_science_focus(empire, on):
    """Point this empire's research at the victory project, or back at the tree."""
    if not science_trial(empire):
        return False, texts.t("build.not_this_game")
    if on:
        city, entry = victory_project_entry(empire)
        if entry is None:
            return False, texts.t("science.trial_locked")
        empire["science_focus"] = "trial"
        return True, texts.t("science.focus_on", item=trial_name(empire))
    empire["science_focus"] = None
    return True, texts.t("science.focus_off")


def apply_science(empire, amount):
    """Returns messages for any techs finished."""
    msgs = []
    tech = empire["techs"]
    opened_trial = listed = False       # listed: the list has moved on to a phase
    if amount > 0 and tech.get("queue") and not tech["current"] and empire.get("science_focus") != "trial":
        _start_next(empire)             # a phase that waited may be ready now
    if amount > 0 and empire.get("science_focus") == "trial" and science_trial(empire):
        city, entry = victory_project_entry(empire)
        if entry is None:
            back = _list_active(empire)
            empire["science_focus"] = None       # nothing to fund any more
            if tech.get("queue") and not tech["current"]:
                _set_order(empire, [back] + research_order(empire))      # it keeps its place until it can go on
                _start_next(empire)
        else:
            cost = queued_item_cost(empire, entry) or 0
            spend = min(amount, max(0.0, cost - entry.get("progress", 0.0)))
            entry["progress"] = entry.get("progress", 0.0) + spend
            amount -= spend
            if city is None:
                msgs.extend(_enter_trial_phases(empire, entry))
            if entry["progress"] >= cost - 1e-6 and trial_unlocks(empire):
                msgs.extend(_finish_phase(empire, entry))
                if tech.get("queue") and not tech["current"]:
                    empire["science_focus"] = None
                    listed = _start_next(empire) in PHASE_ITEMS
                elif trial_entry(empire) is None:
                    empire["science_focus"] = None         # the next phase waits for something
            elif entry["progress"] >= cost - 1e-6:
                empire["science_focus"] = None
                if city is None:
                    empire["mission_complete"] = True
                    msgs.append(texts.t("science.trial_done", item=trial_name(empire)))
                else:
                    city["queue"].remove(entry)
                    msgs.append(_complete(empire, None, city, entry))
    while amount > 0 and tech["current"]:
        tid = tech["current"]
        spec = rules.TECHS[tid]
        has_eureka = rules.eureka_id(empire, tid) in empire.get("eurekas", [])
        discount = rules.eureka_discount(empire_effects(empire), dear_techs(empire))
        cost = current_tech_cost(empire, tid)
        need = cost - tech["progress"]
        spend = min(amount, need)
        tech["progress"] += spend
        amount -= spend
        if tech["progress"] >= cost - 1e-6:
            tech["researched"].append(tid)
            tech.setdefault("banked", {}).pop(tid, None)
            tech["current"] = None
            tech["progress"] = 0.0
            empire.pop("tech_surcharge", None)       # a rival's spy surcharge is paid
            opened_trial = opened_trial or tid == rules.SCIENCE_FINAL_TECH
            msgs.append(note_focus(texts.t("research.finished_eureka" if has_eureka else "research.finished",
                                           tech=spec["name"], percent=int(round(discount * 100))),
                                   {"kind": "research"}))
            target = tech.get("target")
            if target and target in tech["researched"]:
                tech["target"] = target = None
                msgs.append(texts.t("research.goal_reached"))
            # Only your list (or a goal) carries research on; otherwise the science
            # waits for you to pick (see spend_saved_science).
            if tech.get("queue"):
                listed = _start_next(empire) in PHASE_ITEMS
            elif target:
                tech["current"] = _next_on_path(empire, target)
            if not tech["current"] and not listed and available_techs(empire) and not (
                    tid == rules.SCIENCE_FINAL_TECH and trial_entry(empire) is not None):
                msgs.append(texts.t("research.pick_next"))
            if tech["current"]:
                # Pick up any science already banked against the next one.
                tech["progress"] = tech["progress"] or tech["banked"].pop(tech["current"], 0.0)
        else:
            break
    if listed and amount > 0:
        return msgs + apply_science(empire, amount)
    if (not tech["current"] and empire.get("science_focus") != "trial"
            and trial_entry(empire) is not None
            and (opened_trial or not available_techs(empire))):
        # The Trial just opened (or nothing else is left): research goes there
        # rather than sitting unspent. Picking a tech moves it back.
        empire["science_focus"] = "trial"
        msgs.append(texts.t("science.trial_auto", item=trial_name(empire)))
        if amount > 0:
            return msgs + apply_science(empire, amount)
    if amount > 0 and not tech["current"] and not available_techs(empire) and not listed:
        # Nothing left to research: keep counting it rather than letting it pile up unused.
        empire["future_science"] = empire.get("future_science", 0.0) + amount
        amount = 0.0
    empire["resources"]["science"] = max(0.0, amount)
    return msgs


def grant_free_eurekas(empire, count, source=""):
    """Hand over Eurekas for technologies still ahead of this empire.

    Picked with a seed built from the game and the source, so every client and
    the server agree on which ones without having to sync them, and a reload
    can't reroll for a better set.

    Technologies already researched are never offered, and the one being
    researched right now is held back to a last resort: its discount applies to
    what is left of a cost you are already paying down, so it is worth less
    than the same discount on a technology you have yet to start. It is still
    used rather than granting nothing when everything else is spoken for.
    """
    techs = empire.get("techs") or {}
    done = set(techs.get("researched") or [])
    current = techs.get("current")
    have = set(empire.get("eurekas") or [])
    ahead, in_progress = [], []
    for tid in rules.TECHS:
        if tid in done:
            continue
        eid = rules.eureka_id(empire, tid)
        if not eid or eid in have or eid in ahead or eid in in_progress:
            continue
        (in_progress if tid == current else ahead).append(eid)
    seed = "%s:%s:%s" % (empire.get("eureka_seed"), empire.get("uid"), source)
    rng = random.Random(seed)
    # Both lists are shuffled either way, so the draw doesn't change with how
    # many happen to fall in each: every client and the server agree.
    rng.shuffle(ahead)
    rng.shuffle(in_progress)
    out = []
    for eid in (ahead + in_progress)[:max(0, int(count))]:
        line = grant_eureka(empire, eid)
        if line:
            out.append(line)
    return out


def grant_eureka(empire, eureka_id):
    if eureka_id in empire.get("eurekas", []):
        return None
    # A goal met for a tech you already have is worth nothing: don't record it
    # (it would add to your score) or announce "now costs less" for a tech you own.
    done = set((empire.get("techs") or {}).get("researched") or [])
    owners = [tid for tid in rules.TECHS if rules.eureka_id(empire, tid) == eureka_id]
    if owners and all(tid in done for tid in owners):
        return None
    empire.setdefault("eurekas", []).append(eureka_id)
    kits.patent(empire)
    songs = special(empire, "house_of_songs")
    if songs and any("amphitheater" in (c.get("buildings") or []) for c in empire.get("cities") or []):
        empire["resources"]["culture"] = empire["resources"].get("culture", 0.0) + songs["culture"]
        today = empire.setdefault("today", {r: 0.0 for r in RESOURCES})
        today["culture"] = today.get("culture", 0.0) + songs["culture"]
        _culture_renown(empire, songs["culture"])
    for tid, spec in rules.TECHS.items():
        if rules.eureka_id(empire, tid) == eureka_id:
            target = rules.eureka_target(empire, eureka_id)
            values = {"target": target} if target is not None else {}
            percent = int(round(rules.eureka_discount(empire_effects(empire), dear_techs(empire)) * 100))
            return texts.t("research.eureka", eureka=texts.t("eureka." + eureka_id, **values),
                           tech=spec["name"], percent=percent)
    return texts.t("research.eureka", eureka=eureka_id, tech="",
                   percent=int(round(rules.eureka_discount(None, dear_techs(empire)) * 100)))


# ---------------------------------------------------------------------------
# Applying review yields
# ---------------------------------------------------------------------------

def apply_review(empire, world, y):
    """Bank one review's yields into the empire, spreading production over cities."""
    # Production and science are consumed by queues and research the moment they
    # land, so the banked pools always read zero. Track what today's reviews
    # actually generated -- that is the number worth showing the player.
    today = empire.setdefault("today", {r: 0.0 for r in RESOURCES})
    for k, v in y.items():
        today[k] = today.get(k, 0.0) + v

    res = empire["resources"]
    for k in ("science", "culture", "gold"):
        res[k] = res.get(k, 0.0) + y.get(k, 0.0)
    if y.get("gold"):
        cap_gold(empire)

    cities = empire["cities"]
    if not cities:
        res["prod"] += y.get("prod", 0.0)
        res["food"] += y.get("food", 0.0)
        return []

    prod_shares, food_shares = review_shares(empire, world, cities)
    msgs = []
    # Culture buildings turn a share of each city's slice of the REVIEW into
    # culture. Measured in review work units, not production: Workshops and
    # Machinery are already divided out, and dividing out W_PRODUCTION too keeps
    # renown independent of the production rate. Otherwise every point of extra
    # production is also a point of extra renown, and raising production hands
    # the Renown Victory 22 games in 24 (measured) while Science wins none.
    base_prod = y.get("prod", 0.0) / (1.0 + empire_effects(empire).get("prod_mult", 0.0))
    base_units = base_prod / (rules.W_PRODUCTION or 1.0)
    culture = sum(base_units * share * city_culture_rate(c, empire) for c, share in zip(cities, prod_shares))
    culture *= culture_mult(empire)
    if culture:
        res["culture"] = res.get("culture", 0.0) + culture
        today["culture"] = today.get("culture", 0.0) + culture
        _culture_renown(empire, culture)
    review_production_made = 0.0
    review_food_made = 0.0
    for c, share, fshare in zip(cities, prod_shares, food_shares):
        made = y.get("prod", 0.0) * share * city_production_multiplier(c)
        review_production_made += made
        review_food_made += y.get("food", 0.0) * fshare
        c["prod_stored"] = c.get("prod_stored", 0.0) + made
        c["food_stored"] = c.get("food_stored", 0.0) + y.get("food", 0.0) * fshare
        msgs.extend(advance_queue(empire, world, c, c["prod_stored"]))
        msgs.extend(_check_growth(empire, world, c))
    today["prod"] += review_production_made - y.get("prod", 0.0)
    today["food"] += review_food_made - y.get("food", 0.0)
    msgs.extend(apply_science(empire, res["science"]))
    return msgs


def _check_growth(empire, world, city):
    msgs = []
    exams = special(empire, "exam_hall") if "library" in (city.get("buildings") or []) else None
    while city["food_stored"] >= food_to_grow(city["pop"], empire):
        city["food_stored"] -= food_to_grow(city["pop"], empire)
        city["pop"] += 1
        if not empire.get("territory_frontier"):
            growth_radius = (1 if empire.get("paired_provinces") else 1 + city["pop"] // 4)
            claim_tiles(empire, world, city, radius=min(2, growth_radius))
        reassign_worked(empire, world, city)
        msgs.append(texts.t("city.grew", city=city["name"], size=city["pop"]))
        if exams:
            today = empire.setdefault("today", {r: 0.0 for r in RESOURCES})
            today["science"] = today.get("science", 0.0) + exams["growth_science"]
            msgs.append(texts.t("special.exam_hall.grew", city=city["name"], science=exams["growth_science"]))
            msgs.extend(apply_science(empire, empire["resources"].get("science", 0.0) + exams["growth_science"]))
    return msgs


# ---------------------------------------------------------------------------
# Day rollover
# ---------------------------------------------------------------------------

SCIENCE_RATE_MIN_REVIEWS = 10   # shorter days say too little to carry forward


def update_streak(empire, day_pace, effects):
    """Count days in a row this game at STREAK_MIN_PACE or better.

    Angkor Wat lets the streak survive a single missed day."""
    if day_pace >= rules.STREAK_MIN_PACE:
        empire["streak"] = empire.get("streak", 0) + 1
        empire["streak_missed"] = 0
        return True
    empire["streak_missed"] = empire.get("streak_missed", 0) + 1
    if empire["streak_missed"] > int(effects.get("streak_insurance", 0)):
        empire["streak"] = 0
    return False


def rollover(empire, world, streak_days=None, land_target=None, keep_tiles=()):
    """Award daily lump sums, tile income, decay, land upkeep, and top up movement.

    `streak_days` is ignored; culture follows the streak in this game, which
    everyone starts at zero. It stays in the signature for older callers.
    `land_target` is the game's Frontier target (None: no upkeep). Tiles the
    upkeep releases are left in empire["released_today"] for the server.
    """
    effects = empire_effects(empire)
    income_effects = review_effects(empire, world)
    msgs = []

    day_pace = empire.get("reviews_today", 0) / float(max(empire["baseline"], 1))
    empire["last_day_pace"] = day_pace      # computer players match the day you just had
    kept = update_streak(empire, day_pace, effects)
    daily = yields.daily_yields(day_pace, empire["streak"] if kept else 0, income_effects)
    # The gold stipend was paid review by review (see pay_stipend); this only
    # tops it up, e.g. for a Market finished partway through the day.
    paid = empire.pop("stipend_paid", 0.0)
    if gold_allowance(empire):
        empire["resources"]["gold"] += max(0.0, daily["gold"] - paid)
    empire["resources"]["culture"] += daily["culture"]
    wonder_culture = rules.WONDER_CULTURE_PER_DAY * len(set(empire.get("wonders") or []))
    if wonder_culture:
        empire["resources"]["culture"] += wonder_culture
        _culture_renown(empire, wonder_culture)
        msgs.append(texts.t("day.wonder_culture", culture=round(wonder_culture)))
    # Angkor Wat: paid on every day the streak is kept, more as it lengthens.
    wonder_renown = 0.0
    if kept and effects.get("daily_renown"):
        wonder_renown = (effects["daily_renown"] + effects.get("streak_renown", 0.0)
                         * min(empire["streak"], rules.CULTURE_STREAK_CAP))
    if wonder_renown:
        empire["resources"]["culture"] += wonder_renown
        add_renown(empire, wonder_renown)
        msgs.append(texts.t("day.wonder_renown", culture=round(wonder_renown)))
    nature_culture = effects.get("daily_culture", 0.0)      # natural wonders (Great Sand Dunes)
    if nature_culture:
        empire["resources"]["culture"] += nature_culture
        _culture_renown(empire, nature_culture)
    if daily["gold"] >= 1:
        values = {"percent": round(min(day_pace, 1.0) * 100), "streak": empire["streak"],
                  "gold": round(daily["gold"]), "culture": round(daily["culture"])}
        key = "day.summary_streak" if kept and empire["streak"] > 1 else "day.summary"
        # 0.41+ games pay no daily gold (gold_allowance), so the line names culture only.
        msgs.append(texts.t(key if gold_allowance(empire) else key + "_culture", **values))

    for c in empire["cities"]:
        # Worked tiles are paid on the movement tick (pay_tile_tick); a city's
        # own production is a nightly lump and still lands here.
        c["prod_stored"] += city_local_production(c, empire) * city_production_multiplier(c)
        msgs.extend(advance_queue(empire, world, c, c["prod_stored"]))
        msgs.extend(_check_growth(empire, world, c))

    # Upkeep comes after the day's gold and tile income, so those can pay for it.
    lost, upkeep_msgs = apply_upkeep(empire, world, day_pace, land_target, keep_tiles)
    empire["released_today"] = lost
    msgs.extend(upkeep_msgs)

    interest = empire.pop("interest_today", 0.0)        # paid along the day (pay_interest)
    if interest >= 1:
        msgs.append(texts.t("day.interest", gold=round(interest)))
    kept, overflow = yields.overnight_treasury(
        empire["resources"]["gold"], treasury_limit(empire, effects), effects)
    empire["resources"]["gold"] = kept
    empire.pop("minted_today", None)
    empire.pop("funded_today", None)
    empire.pop("lab_gold_today", None)
    if gold_land(empire):
        # Gold over the limit is lost (turning it into culture made a full
        # treasury a second way to buy land).
        wasted = overflow + empire.pop("gold_wasted_today", 0.0)
        if wasted >= 1:
            msgs.append(texts.t("day.treasury_full", gold=round(wasted)))
    elif overflow >= 1:
        gained = overflow * rules.TREASURY_OVERFLOW_CULTURE
        empire["resources"]["culture"] = empire["resources"].get("culture", 0.0) + gained
        msgs.append(texts.t("day.treasury_culture", gold=round(overflow), culture=round(gained)))

    # Saved movement carries over, but a new day does not create free steps.
    # Review ticks below are the only recurring source of movement.
    empire["move_ticks_today"] = 0
    empire["move_progress"] = 0.0
    empire["move_reviews_seen"] = 0
    empire["tile_paid_today"] = 0.0
    empire["tile_ticks_today"] = 0
    msgs.extend(advance_units(empire, world))

    keep_answer_mix(empire)
    empire["day"] += 1
    msgs.extend(kits.new_day(empire, world))
    msgs.extend(erupt(empire, world))
    msgs.extend(flood(empire, world))
    empire["reviews_today"] = 0
    empire["today"] = {r: 0.0 for r in RESOURCES}
    empire["last_rollover"] = int(time.time())
    empire["session"] = new_session()
    empire["score"] = compute_score(empire)
    return msgs


def note_answer(empire, ivl_before, ease, rev_type):
    """Count one counted review into today's answer mix: how many were right,
    and of those how many were on mature cards (or won back after a lapse).
    The science readout forecasts from this mix with today's buildings (hud.
    science_per_scale), so a new Library shows at once, and science from
    Scholarships or a village never passes for science from reviews."""
    mix = empire.setdefault("answers_today", {"n": 0, "right_mature": 0, "right_young": 0, "relearn_right": 0})
    mix["n"] += 1
    if ease > 1:
        mature = ivl_before is not None and ivl_before >= rules.MATURE_IVL
        mix["right_mature" if mature else "right_young"] += 1
        if rev_type == 2:
            mix["relearn_right"] += 1


def keep_answer_mix(empire):
    """At the day's end: carry the finished day's answer mix over, so the
    readout knows how you answer before today has enough of its own. Days too
    short to mean anything leave the old one alone."""
    mix = empire.pop("answers_today", None)
    if mix and mix.get("n", 0) >= SCIENCE_RATE_MIN_REVIEWS:
        empire["answers_last"] = mix
    empire.pop("science_per_scale", None)     # the old measured rate (science / scale), before 0.54.9


def answer_mix(empire, min_today):
    """Today's answer mix once it has `min_today` reviews, else the last full
    day's, else None (no reviews counted yet: the rules' assumptions)."""
    today = empire.get("answers_today") or {}
    if today.get("n", 0) >= min_today:
        return today
    return empire.get("answers_last") or None


def helix_city(empire):
    """The city that built the Helix Institute, or the first one you founded."""
    cities = empire.get("cities") or []
    origin = (empire.get("wonder_origins") or {}).get("helix_institute")
    return next((c for c in cities if c["id"] == origin), cities[0] if cities else None)


def can_fund_research(empire, effects=None):
    """Whether the Institute can be asked to fund work right now. (ok, reason)"""
    effects = empire_effects(empire) if effects is None else effects
    allowance = float(effects.get("culture_to_sci", 0.0) or 0.0)
    if allowance <= 0 or helix_city(empire) is None:
        return False, texts.t("fund.no_institute")
    if float(empire["resources"].get("culture", 0.0)) < allowance:
        return False, texts.t("fund.not_enough", culture=round(allowance))
    if fund_uses_left(empire) == 0:
        return False, texts.t("fund.used_up")
    return True, ""


def fund_uses_left(empire):
    """Times Stanford University can still fund research today (None: no limit)."""
    limit = rules.HELIX_USES_PER_DAY
    if limit is None:
        return None
    return max(0, int(limit) - int(empire.get("funded_today") or 0))


def fund_research(empire, world=None):
    """Turn culture into science at the Institute, when the player asks.

    As often as the treasury allows: the culture was earned and could have gone
    on land instead, so what it buys is the player's call. The science lands
    wherever research is pointed -- the tech being studied, or the victory
    project when that is what you have directed it at.
    """
    effects = empire_effects(empire)
    ok, why = can_fund_research(empire, effects)
    if not ok:
        return False, why
    spent = float(effects.get("culture_to_sci", 0.0))
    made = spent / rules.HELIX_CULTURE_TO_SCI * science_unit(empire)
    empire["resources"]["culture"] -= spent
    empire["funded_today"] = int(empire.get("funded_today") or 0) + 1
    msgs = apply_science(empire, empire["resources"].get("science", 0.0) + made)
    line = texts.t("day.helix_funded", culture=round(spent), science=round(made),
                   city=helix_city(empire)["name"])
    return True, " ".join([line] + [m for m in msgs if m])


def lab_status(empire):
    """What your Research Labs can do right now (science_rework games):
    {"perDay", "left", "gold", "science", "rate", "cityId"} for one press; None
    without a Lab."""
    if not lab_trades_gold(empire):
        return None
    labs = [c for c in empire.get("cities") or [] if "research_lab" in (c.get("buildings") or [])]
    if not labs:
        return None
    per_day = rules.LAB_GOLD_PER_DAY * len(labs)
    left = max(0.0, per_day - float(empire.get("lab_gold_today") or 0.0))
    gold = math.floor(min(left, max(0.0, empire["resources"].get("gold", 0.0))))
    return {"perDay": int(per_day), "left": int(left), "gold": int(gold), "cityId": labs[0]["id"],
            "rate": rules.LAB_GOLD_PER_SCIENCE, "each": science_unit(empire),
            "science": _tidy(gold / rules.LAB_GOLD_PER_SCIENCE * science_unit(empire))}


def _tidy(v):
    """20.0 -> 20, 6.67 -> 6.7: amounts as messages show them."""
    v = round(float(v), 1)
    return int(v) if v.is_integer() else v


def run_experiments(empire, world=None, gold=None):
    """Turn gold into science at your Research Labs, up to today's allowance
    (or `gold`, if less). Returns (ok, message)."""
    st = lab_status(empire)
    if st is None:
        return False, texts.t("lab.none")
    if st["left"] <= 0:
        return False, texts.t("lab.used_up")
    spend = st["gold"] if gold is None else min(st["gold"], math.floor(gold))
    if spend <= 0:
        return False, texts.t("lab.no_gold")
    made = spend / rules.LAB_GOLD_PER_SCIENCE * science_unit(empire)
    empire["resources"]["gold"] -= spend
    empire["lab_gold_today"] = float(empire.get("lab_gold_today") or 0.0) + spend
    msgs = apply_science(empire, empire["resources"].get("science", 0.0) + made)
    line = texts.t("lab.ran", gold=int(spend), science=_tidy(made))
    return True, " ".join([line] + [m for m in msgs if m])


def mint_status(empire, effects=None):
    """What your Mints can do right now: {"perDay", "left", "culture", "gold"}
    with culture/gold for one press; None without a Mint."""
    effects = empire_effects(empire) if effects is None else effects
    per_day = float(effects.get("culture_to_gold", 0.0) or 0.0)
    if per_day <= 0 or not gold_land(empire):
        return None
    left = max(0.0, per_day - empire.get("minted_today", 0.0))
    room = max(0.0, treasury_limit(empire, effects) - empire["resources"].get("gold", 0.0))
    rate = mint_rate(empire)
    culture = min(left, empire["resources"].get("culture", 0.0), room / rate)
    culture = math.floor(culture)
    return {"perDay": round(per_day), "left": round(left), "culture": int(culture),
            "gold": int(culture * rate), "full": room < rate, "rate": rate}


def mint_gold(empire):
    """Turn as much culture into gold as today's Mint allowance, your culture
    and the room in the treasury allow."""
    st = mint_status(empire)
    if st is None:
        return False, texts.t("mint.none")
    if st["left"] <= 0:
        return False, texts.t("mint.used_up", per_day=st["perDay"])
    if st["full"]:
        return False, texts.t("mint.treasury_full")
    if st["culture"] <= 0:
        return False, texts.t("mint.no_culture")
    empire["resources"]["culture"] -= st["culture"]
    empire["resources"]["gold"] = empire["resources"].get("gold", 0.0) + st["gold"]
    empire["minted_today"] = empire.get("minted_today", 0.0) + st["culture"]
    return True, texts.t("mint.done", culture=st["culture"], gold=st["gold"])


def mint_rate(empire):
    """Gold a Mint pays per culture in this game."""
    return rules.MINT_GOLD_PER_CULTURE_PAR if empire.get("prod_par") else rules.MINT_GOLD_PER_CULTURE


def treasury_limit(empire, effects=None):
    """Most gold you can keep overnight. Every Bank increases the limit."""
    effects = effects if effects is not None else empire_effects(empire)
    if effects.get("gold_no_decay"):
        return float("inf")
    if empire.get("prod_par"):
        # Fixed; only Banks raise it, and by more than in older games.
        return rules.TREASURY_BASE_PAR + effects.get("treasury_bonus", 0.0) * rules.BANK_TREASURY_MULT_PAR
    return (rules.TREASURY_BASE + rules.TREASURY_PER_CITY * len(empire.get("cities", []))
            + effects.get("treasury_bonus", 0.0))


def cap_gold(empire, effects=None):
    """Gold over the treasury limit is lost, the moment it comes in. Returns
    how much went; the day's total is reported when the day ends."""
    if not gold_land(empire):
        return 0.0                  # older games: the overflow turns to culture overnight
    limit = treasury_limit(empire, effects)
    gold = empire["resources"].get("gold", 0.0)
    if gold <= limit:
        return 0.0
    empire["resources"]["gold"] = limit
    lost = gold - limit
    empire["gold_wasted_today"] = empire.get("gold_wasted_today", 0.0) + lost
    if empire.get("treasury_full_day") != empire.get("day"):
        # Say so once a day, the first time gold is lost (see treasury_notice).
        empire["treasury_full_day"] = empire.get("day")
        empire["treasury_full_note"] = True
    return lost


def idle_cities(empire):
    """Cities with nothing on their build list."""
    return [c for c in empire.get("cities", []) if not c.get("queue")]


def compute_score(empire):
    s = 0
    s += len(empire["techs"]["researched"]) * 25
    s += len(empire.get("wonders", [])) * 120
    s += sum(c["pop"] for c in empire["cities"]) * 10
    s += len(empire["cities"]) * 20
    s += len(all_buildings(empire)) * 12
    s += int(empire["resources"].get("culture", 0) / 10)
    s += int(empire.get("future_science", 0) / rules.FUTURE_SCIENCE_PER_POINT / science_unit(empire))
    s += len(empire.get("eurekas", [])) * 8
    return s


# ---------------------------------------------------------------------------
# Movement
#
# Units used to jump in a straight line to any tile within range, ignoring the
# terrain in between, and only once a day. Now they follow real routes around
# mountains and water, earn steps as you review, and keep walking towards a
# destination until they get there.
# ---------------------------------------------------------------------------

def _explored(empire):
    return set(empire.get("explored") or [])


def _reveal_into(explored, q, r, radius):
    for tq, tr in mapgen.workable_tiles(q, r, radius):
        explored.add(mapgen.key(tq, tr))


def reveal(empire, q, r, radius):
    explored = _explored(empire)
    _reveal_into(explored, q, r, radius)
    empire["explored"] = sorted(explored)


def visible_tiles(empire, world):
    """Tiles whose changing contents this empire can see right now.

    Exploration is permanent, but visibility is recalculated from current
    units, cities, Outposts, and owned land. This lets the client show terrain
    memory without leaking live rival activity through the fog.
    """
    if not empire or not world:
        return set()
    if empire_effects(empire).get("reveal_map"):
        # Kennedy Space Center: the whole map is in sight, all the time.
        tiles = set(world.get("tiles") or {})
        if len(empire.get("explored") or ()) < len(tiles):
            empire["explored"] = sorted(tiles)
        return tiles
    owned = [k for k, t in world.get("tiles", {}).items() if t.get("owner") == empire.get("uid")]
    visible = set(owned)
    # Your land looks one tile past its own edge, so whatever borders it --
    # the next tile you could buy, a rival moving up -- is always in sight.
    for k in owned:
        q, r = mapgen.unkey(k)
        _reveal_into(visible, q, r, rules.LAND_SIGHT)
    for c in empire.get("cities") or []:
        _reveal_into(visible, c["q"], c["r"], rules.CITY_SIGHT)
    for o in empire.get("outposts") or []:
        _reveal_into(visible, o["q"], o["r"], rules.OUTPOST_SIGHT)
    effects = empire_effects(empire)
    for unit in empire.get("units") or []:
        spec = rules.UNITS.get(unit.get("type")) or {}
        sight = int(spec.get("sight", 0) + effects.get("unit_sight", 0))
        tile = world["tiles"].get(mapgen.key(unit["q"], unit["r"]))
        if tile:
            if tile.get("terrain") == "mountain":
                sight += rules.MOUNTAIN_SIGHT_BONUS
            perk = natural_unit_perk(tile)
            if perk and perk[1].get("kind") == "sight":
                sight += int(perk[1].get("amount", 0))
        _reveal_into(visible, unit["q"], unit["r"], sight)
    return visible


def revealed_land(empire, world):
    """What a Satellite shows: ({tile key: owner uid} for every rival tile,
    the ring of tiles one step outside that territory).

    The ring is what makes it useful to a land player -- it is where their
    border stops and where there is still room to claim next to them.
    """
    if not world or not empire_effects(empire).get("reveal_land"):
        return {}, set()
    me = empire.get("uid")
    land = {k: t["owner"] for k, t in (world.get("tiles") or {}).items()
            if t.get("owner") and t.get("owner") != me}
    ring = set()
    for k in land:
        q, r = mapgen.unkey(k)
        for nq, nr in mapgen.neighbors(q, r):
            nk = mapgen.key(nq, nr)
            if nk in world["tiles"] and nk not in land:
                ring.add(nk)
    return land, ring


def remember_rivals(memory, empire, world, rivals, visible):
    """Update what this player has seen of rival cities and land, and return it.

    memory = {"cities": {key: {"uid", "name", "pop", "day"}},
              "land": {key: [uid, day]}}

    Only tiles in view right now (`visible`) change it. Out of sight, the last
    look stands: a rival's new city or land isn't shown until you see it again.
    """
    memory.setdefault("cities", {})
    memory.setdefault("land", {})
    me = empire.get("uid")
    day = empire.get("day", 1)
    cities = {mapgen.key(c["q"], c["r"]): (p["uid"], c)
              for p in rivals or () if p.get("uid") != me
              for c in p.get("cities") or []}
    if empire_effects(empire).get("reveal_land"):
        # A Satellite watches every border live, so rival land counts as seen and
        # never ages into a last-known guess. The ring around it comes back from
        # revealed_land() separately -- it is terrain you can see, not land you own.
        visible = set(visible) | set(revealed_land(empire, world)[0])
    for k in visible:
        t = world["tiles"].get(k)
        if t is None:
            continue
        owner = t.get("owner")
        if owner and owner != me:
            memory["land"][k] = [owner, day]
        else:
            memory["land"].pop(k, None)
        if k in cities:
            uid, c = cities[k]
            memory["cities"][k] = {"uid": uid, "name": c.get("name"), "pop": c.get("pop"), "day": day}
        else:
            memory["cities"].pop(k, None)
    return memory


class _Sail(int):
    """How far a unit can sail, and the empire's own cities: a harbour works even on a cliff."""
    ports = frozenset()
    ease = ()
    shut = frozenset()        # rivals' Great Walls (0.70+)


def travel_level(empire, effects=None):
    """How far off the land units can go: 0 not at all, 1 along rivers (Sailing).
    0.64+ games (new_lands): 2 shallow water and lakes too (Sailing), 3 deep water
    as well (Cartography). Passed as `rivers` to find_path and _enter_cost."""
    effects = empire_effects(empire) if effects is None else effects
    if not effects.get("river_travel"):
        return 0
    if not empire.get("new_lands"):
        return 1
    level = _Sail(3 if rules.DEEP_SEA_TECH in empire["techs"]["researched"] else 2)
    level.ports = frozenset(mapgen.key(c["q"], c["r"]) for c in empire.get("cities") or ())
    return level


def unit_travel(empire, unit_type, level=None):
    """travel_level for one kind of unit: Canada's Voyageurs and the Netherlands' Builders
    (Polders go on water) cross shallow water from the start."""
    level = travel_level(empire) if level is None else level
    if level < 2 and empire.get("new_lands") and (
            unit_type == "scout" and special(empire, "voyageur")
            or unit_type == "builder" and special(empire, "polder")
            or unit_type == "settler" and special(empire, "fluyt")):
        level = _Sail(2)
        level.ports = frozenset(mapgen.key(c["q"], c["r"]) for c in empire.get("cities") or ())
    ease = special_item(empire, "unit", unit_type).get("ease")
    if ease:                       # rough land these cross as if it were open
        ports, level = getattr(level, "ports", frozenset()), _Sail(level)
        level.ports, level.ease = ports, ease
    if empire.get("rival_walls"):
        ports, ease, level = getattr(level, "ports", frozenset()), getattr(level, "ease", ()), _Sail(level)
        level.ports, level.ease, level.shut = ports, ease, frozenset(empire["rival_walls"])
    return level


def _barred(world, k, came, rivers):
    """No way onto this tile from `came`: a wonder no one can cross, or a cliff between land and sea."""
    cliffs, walls = mapgen.barriers(world)
    if k in walls:
        return True
    if came is None or not cliffs:
        return False
    c = mapgen.key(*came)
    if k not in cliffs and c not in cliffs:
        return False
    tiles = world["tiles"]
    wet, was = tiles[k]["terrain"] in mapgen.WATER, (tiles.get(c) or {}).get("terrain") in mapgen.WATER
    return wet != was and (c if wet else k) in cliffs and (c if wet else k) not in getattr(rivers, "ports", ())


def _water_cost(terrain, rivers):
    """Moves to enter a water tile, or None when this empire can't sail it."""
    if terrain == "coast" and rivers >= 2 or terrain == "ocean" and rivers >= 3:
        return rules.SEA_MOVE_COST
    return None


_REACH = {}      # id(world) -> (world, {(start, travel level): tiles})


def unit_reach(empire, world):
    """Every tile this empire's units could walk or sail to from its capital."""
    if not empire.get("cities"):
        return set()
    level = travel_level(empire)
    c = empire["cities"][0]
    start = mapgen.key(c["q"], c["r"])
    # The ground never changes during a game, so neither does the answer.
    kept = _REACH.get(id(world))
    if kept is None or kept[0] is not world:
        if len(_REACH) >= 16:
            _REACH.clear()
        kept = _REACH[id(world)] = (world, {})
    if (start, level) in kept[1]:
        return kept[1][(start, level)]
    walls = mapgen.barriers(world)[1]        # cliffs never cut a shore off, so they don't matter here
    seen, todo = {start}, [start]
    while todo:
        for k in mapgen.neighbor_keys(todo.pop()):
            t = world["tiles"].get(k)
            if t is None or k in seen or k in walls:
                continue
            if rules.TERRAIN[t["terrain"]]["move"] < 99 or _water_cost(t["terrain"], level):
                seen.add(k)
                todo.append(k)
    seen = kept[1][(start, level)] = frozenset(seen)
    return seen


def _enter_cost(world, explored, qr, roads=(), from_road=False, rivers=False, came=None):
    """Steps to enter a tile, or None if it can't be entered.

    Ground the player hasn't seen is planned as open. That never leaks what is
    under the fog, and it's safe: the next step is always inside sight range,
    so a unit replans before it could walk into anything it can't cross.

    `roads` are this empire's own worn paths. Stepping onto one from open ground
    costs ROAD_MOVE_COST; continuing ALONG it (`from_road`) costs
    ROAD_LINK_COST a tile, so a long road is still cheap. Roads never make
    impassable ground passable. On water they are the trade routes Scouts leave
    once you know Sailing (lays_road).

    `came` is the tile left. On maps with rivers between tiles (0.57+), Sailing
    helps from one riverside tile to the next, not when first reaching the river.
    """
    k = mapgen.key(*qr)
    t = world["tiles"].get(k)
    if t is None:
        return None
    if k not in explored:
        return 1
    if _barred(world, k, came, rivers) or k in getattr(rivers, "shut", ()):
        return None
    cost = rules.TERRAIN[t["terrain"]]["move"]
    if cost >= 99:
        cost = _water_cost(t["terrain"], rivers)
        if cost is not None and from_road and k in roads:      # a trade route; rails don't reach here
            return min(cost, rules.ROAD_LINK_COST)
        return cost
    if t["terrain"] in getattr(rivers, "ease", ()):
        cost = 1
    # Sailing turns a river into a route for every unit, half a step per tile.
    along = "river_sides" not in t or came is None or world["tiles"].get(mapgen.key(*came), {}).get("river")
    if rivers and t.get("river") and along:
        cost = min(cost, rules.RIVER_MOVE_COST)
    if k in roads:                 # never slower than the same tile without its road
        link = getattr(roads, "link", rules.ROAD_LINK_COST)
        onto = getattr(roads, "onto", rules.ROAD_MOVE_COST)
        return min(cost, link) if from_road else min(cost, onto)
    return cost


WATER_TIE = 1e-4       # what a water tile adds when routes are compared: land wins a tie, nothing more
WATER_SHUN = 1000.0    # ...and when looking for the way with the least water
DARK_TIE = 1e-6        # unseen ground loses the ties that are left


def _toward(a, goal):
    """How far a tile is from the goal as the crow flies (squared, in tiles)."""
    dq, dr = goal[0] - a[0], goal[1] - a[1]
    width = (a[0] + 500) // mapgen.LOOP if a[0] >= 500 else 0
    return min(x * x + x * dr + dr * dr for x in ((dq, dq - width, dq + width) if width else (dq,)))


def _straightest(dist, start, goal, step):
    """Of all the equally quick ways, the straightest: from each tile, the next one
    nearest the goal. It depends on nothing but where the unit is and where it's going,
    so a unit never swaps one way for another half way, and the page draws the same
    one before it is sent (reachOf in app.js). `step(tile, came)` is a step's weight."""
    after, todo = {goal: ()}, [goal]
    while todo:
        cur = todo.pop()
        for nb in mapgen.neighbors(*cur):
            d = dist.get(nb)
            if d is None or d >= dist[cur]:
                continue
            c = step(cur, nb)
            if c is not None and abs(d + c - dist[cur]) < 1e-8:
                if nb not in after:
                    after[nb] = []
                    todo.append(nb)
                after[nb].append(cur)
    path = [start]
    while path[-1] != goal:
        path.append(min(after[path[-1]], key=lambda n: (_toward(n, goal), n)))
    return path


def find_path(world, explored, start, goal, roads=(), rivers=False, dry=False):
    """Cheapest route by terrain cost. List of (q, r) including start, or None.
    Between equal routes, the one with less water, then the straightest. `dry` looks for the least water
    and unseen ground first, and the fewest moves after that.

    A* with hex distance as the estimate. Every tile costs at least one step,
    so the estimate never overshoots and the route is still the cheapest one;
    it just stops exploring away from the goal, which matters on large maps
    because this runs while someone is reviewing.
    """
    start, goal = tuple(start), tuple(goal)
    if (mapgen.key(*goal) not in world["tiles"]
            or _enter_cost(world, explored, goal, roads, False, rivers) is None):
        return None
    dist = {start: 0}
    # With free road links the hex-distance estimate would overshoot and the
    # route would no longer be the cheapest, so drop to Dijkstra when the player
    # has roads. The map is ~1100 tiles, so the extra work is not noticeable.
    guess = 0 if (roads or rivers) else 1
    tiles, shun = world["tiles"], WATER_SHUN if dry else WATER_TIE

    def step(nb, cur):
        c = _enter_cost(world, explored, nb, roads, mapgen.key(*cur) in roads, rivers, cur)
        if c is None:
            return None
        k = mapgen.key(*nb)
        if k not in explored:
            return c + (shun + WATER_TIE if dry and rivers else DARK_TIE)      # as good as water, but water wins a tie
        return c + shun if rivers and tiles[k]["terrain"] in mapgen.WATER else c

    heap, last = [(mapgen.distance(start, goal) * guess, 0, start)], float("inf")
    while heap:
        f, d, cur = heapq.heappop(heap)
        if f > last:
            break
        if cur == goal:
            last = f + 1e-8            # and whatever else is just as quick
            continue
        if d > dist[cur]:
            continue
        for nb in mapgen.neighbors(*cur):
            c = step(nb, cur)
            if c is not None and d + c < dist.get(nb, float("inf")):
                dist[nb] = d + c
                heapq.heappush(heap, (d + c + mapgen.distance(nb, goal) * guess, d + c, nb))
    return _straightest(dist, start, goal, step) if goal in dist else None


def path_cost(world, explored, path, roads=(), rivers=False):
    """Steps for a route, charging road links and rivers the way movement does."""
    total = 0
    for i, qr in enumerate(path[1:]):
        on_road = mapgen.key(*path[i]) in roads
        total += _enter_cost(world, explored, qr, roads, on_road, rivers, path[i]) or 0
    return total


def _keeps_to_land(unit, effects):
    """A Scout laying a road to somewhere: one you sent, or on its way to a rival's city.
    One that is only exploring sails as it likes."""
    return bool(effects.get("scout_roads") and unit["type"] == "scout" and unit.get("goal")
                and (not unit.get("auto") or unit.get("road_to") == list(unit["goal"])))


def _wet_dark(world, explored, path):
    """Water tiles and unseen tiles on a route."""
    keys = [mapgen.key(*p) for p in path[1:]]
    return (sum(k in explored and world["tiles"][k]["terrain"] in mapgen.WATER for k in keys),
            sum(k not in explored for k in keys))


def unit_route(world, explored, unit, roads, rivers, effects):
    """(route, moves it may still spend keeping to land or None) for a unit with a goal.

    The quickest way, except that a Scout laying a road goes by land when that takes at
    most LAND_DETOUR times as long and it will live to arrive. The allowance is set
    once per trip (`by_land`), so it neither changes its mind half way nor walks
    further than that when the dark turns out to hide more water.
    """
    here, goal = (unit["q"], unit["r"]), unit["goal"]
    fast = find_path(world, explored, here, goal, roads, rivers)
    if not fast or rivers < 2 or not _keeps_to_land(unit, effects):
        return fast, None
    note = unit.get("by_land")
    left = note[2] if note and note[:2] == list(goal) else None
    wet, dark = _wet_dark(world, explored, fast)
    if not wet:
        return fast, left
    if left is None:
        left = rules.LAND_DETOUR * path_cost(world, explored, fast, roads, rivers)
    if left > 0:
        land = find_path(world, explored, here, goal, roads, rivers, dry=True)
        w, u = _wet_dark(world, explored, land)
        if (w < wet and u <= dark and path_cost(world, explored, land, roads, rivers)
                <= min(left, unit.get("steps_left", left)) + 1e-6):
            return land, left
    return fast, 0


VILLAGE_DETOUR = 6   # an exploring unit goes this many steps out of its way for a village


def note_rival_cities(empire, rivals):
    """Remember where rivals' cities stand (from their public rows), for Scouts
    laying roads toward them (_road_target)."""
    me = empire.get("uid")
    empire["rival_cities"] = sorted({mapgen.key(c["q"], c["r"]) for p in rivals or () if p.get("uid") != me
                                     for c in p.get("cities") or [] if "q" in c and "r" in c})
    kits.note_rivals(empire, rivals)


def _road_target(world, empire, explored, roads, unit):
    """0.56.4: where a road-laying Scout exploring on its own goes first -- the
    nearest rival city you've seen that no road of yours reaches yet (a tile
    beside it). Each city gets one such run (road_targets_done). None if none."""
    done = set(empire.get("road_targets_done") or [])
    here = (unit["q"], unit["r"])
    best = None
    for k in empire.get("rival_cities") or []:
        if k not in explored or k in done:
            continue
        q, r = mapgen.unkey(k)
        beside = [n for n in mapgen.neighbors(q, r) if mapgen.key(*n) in world["tiles"]]
        if any(mapgen.key(*n) in roads for n in beside):
            continue                           # a road already gets there
        steps = [n for n in beside if mapgen.key(*n) in explored
                 and rules.TERRAIN[world["tiles"][mapgen.key(*n)]["terrain"]]["move"] < 99]
        if not steps:
            continue
        spot = min(steps, key=lambda n: (mapgen.distance(here, n), n))
        d = mapgen.distance(here, spot)
        if best is None or d < best[0]:
            best = (d, spot, k)
    if best is None:
        return None
    empire.setdefault("road_targets_done", []).append(best[2])
    return best[1]


def _explore_target(world, explored, unit, rivers=0):
    """Nearest seen tile that borders unseen ground, or a village it has seen on the way.
    A unit that seeks a place (practice games) takes the one nearest that place."""
    seek = unit.get("seek")
    start = (unit["q"], unit["r"])
    dist = {start: 0}
    heap = [(0, start)]
    frontier = near = None
    while heap:
        d, cur = heapq.heappop(heap)
        if d > dist[cur]:
            continue
        if frontier is not None and d > frontier[0] + VILLAGE_DETOUR:
            return frontier[1]
        if cur != start and world["tiles"][mapgen.key(*cur)].get("village"):
            return cur
        if frontier is None and cur != start and any(
                mapgen.key(*nb) in world["tiles"] and mapgen.key(*nb) not in explored
                for nb in mapgen.neighbors(*cur)):
            if not seek:
                frontier = (d, cur)
            else:
                row = (mapgen.distance(cur, tuple(seek)), d, cur)
                near = min(near, row) if near else row
        for nb in mapgen.neighbors(*cur):
            k = mapgen.key(*nb)
            if k not in world["tiles"] or k not in explored:
                continue
            if _barred(world, k, cur, rivers):
                continue
            c = 1 if world["tiles"][k]["terrain"] in getattr(rivers, "ease", ()) else rules.TERRAIN[world["tiles"][k]["terrain"]]["move"]
            if c >= 99:
                c = _water_cost(world["tiles"][k]["terrain"], rivers)
                if c is None:
                    continue
            if d + c < dist.get(nb, float("inf")):
                dist[nb] = d + c
                heapq.heappush(heap, (d + c, nb))
    return frontier[1] if frontier else near[2] if near else None


def find_unit(empire, unit_id):
    return next((u for u in empire.get("units", []) if u["id"] == unit_id), None)


def unit_lifetime(empire, unit_type):
    """Steps a new unit of this type can take in all (Torres del Paine adds to Scouts')."""
    steps = rules.UNITS[unit_type]["lifetime_steps"]
    if unit_type == "scout":
        steps += empire_effects(empire).get("scout_steps", 0) + (rules.QUICK_SCOUT_STEPS if empire.get("new_lands") else 0)
    return int(steps)


def unit_roads(empire, unit, roads=None, effects=None):
    """The road network this unit plans with.

    A road-laying Scout plans as if its own roads weren't there (see
    advance_units), so anything that draws a unit's route has to ask for this
    rather than assume the empire's whole network, or the line won't match
    where the unit goes.
    """
    effects = empire_effects(empire) if effects is None else effects
    if effects.get("scout_roads") and unit["type"] == "scout":
        return ()
    return empire_roads(empire) if roads is None else roads


def planned_path(empire, world, unit, explored=None):
    """The route a unit will actually try to walk, as (q, r) pairs, or None.

    Same inputs advance_units moves on -- roads, river travel and the empire's
    own fog -- so a drawn route and the walked one agree.
    """
    if not unit.get("goal"):
        return None
    if unit.get("wall"):
        return [(unit["q"], unit["r"])] + [mapgen.unkey(k) for k in unit["wall"]]
    effects = empire_effects(empire)
    explored = _explored(empire) if explored is None else explored
    return unit_route(world, explored, unit, unit_roads(empire, unit, effects=effects),
                      unit_travel(empire, unit["type"], travel_level(empire, effects)), effects)[0]


def capture_units(empire, rivals=(), skip=()):
    """Rival units your Warriors have taken. Returns (captures, messages).

    Adjudicated by the Warrior's owner, like a Covert Operation: the capture is
    reported to the server, which tells the loser on their next sync. Each
    Warrior has charges and spends one per unit taken, so it cannot sweep a
    whole army on its own. `skip` holds "uid:unit" keys already taken, which
    can still show in a rival's roster until that rival syncs.
    """
    if pillage_game(empire):
        return [], []           # 0.47+: Warriors pillage tiles instead
    guards = [u for u in (empire.get("units") or [])
              if u["type"] == rules.CAPTURE_UNIT and u.get("charges", 0) > 0]
    if not guards:
        return [], []
    taken, msgs = [], []
    for rival in rivals or ():
        if rival.get("uid") == empire.get("uid"):
            continue
        for ru in rival.get("units") or []:
            if "%s:%s" % (rival.get("uid"), ru.get("id")) in skip:
                continue
            if ru.get("type") == "spy" and trial_phases(empire):
                continue        # 0.46+: Watchtowers catch Spies (catching_tower), not Warriors
            for g in guards:
                if g.get("charges", 0) <= 0:
                    continue
                if mapgen.distance((g["q"], g["r"]), (ru["q"], ru["r"])) > rules.CAPTURE_RADIUS:
                    continue
                g["charges"] -= 1
                taken.append({"uid": rival.get("uid"), "unit": ru.get("id"),
                              "type": ru.get("type"), "q": ru["q"], "r": ru["r"]})
                msgs.append(texts.t("capture.took",
                                    unit=rules.UNITS.get(ru.get("type"), {}).get("name", "unit"),
                                    player=rival.get("name") or "a rival"))
                break
    return taken, msgs


def lose_captured(empire, captures):
    """Drop units another player's Warrior took. Returns messages."""
    ids = {c.get("unit") for c in captures or [] if c.get("uid") == empire.get("uid")}
    if not ids:
        return []
    units = empire.get("units") or []
    lost = [u for u in units if u["id"] in ids]
    if not lost:
        return []
    empire["units"] = [u for u in units if u["id"] not in ids]
    return [texts.t("capture.lost", unit=rules.UNITS.get(u["type"], {}).get("name", "unit"))
            for u in lost]


# Routes being walked: unit id -> (what the route was worked out from, the rest of
# it). quick_units games move every few cards, and working a long route out again
# each step took most of a tenth of a second with a few units on the road.
_ROUTES = {}


def _route(world, explored, u, roads, rivers, keep, effects):
    def work_out():
        way, left = unit_route(world, explored, u, roads, rivers, effects)
        if left is None:
            u.pop("by_land", None)
        else:
            u["by_land"] = list(u["goal"]) + [left]
        return way
    if not keep:
        return work_out()
    here, made = (u["q"], u["r"]), (id(world), tuple(u["goal"]), len(explored), len(roads), rivers)
    old = _ROUTES.get(u["id"])
    if old and old[0] == made and here in old[1][:2]:
        path = old[1][old[1].index(here):]
    else:
        path = work_out()
    if len(_ROUTES) > 200:
        _ROUTES.clear()
    if path:
        _ROUTES[u["id"]] = (made, path)
    return path


def advance_units(empire, world, only=None, max_tiles=None):
    """Walk every unit with somewhere to go as far as its banked steps allow
    (and no more than max_tiles tiles, when given)."""
    msgs = []
    explored = _explored(empire)
    effects = empire_effects(empire)
    roads = empire_roads(empire)
    lays_roads = bool(effects.get("scout_roads"))
    level = travel_level(empire, effects)
    worn_out = []
    quick = quick_units(empire)
    for u in empire.get("units", []):
        if only and u["id"] != only:
            continue
        spec = rules.UNITS[u["type"]]
        # A road-laying Scout routes as if its own roads weren't there. Free
        # travel along them dragged it back onto ground it had already roaded
        # instead of pushing into new country, so the network never grew.
        u_roads = unit_roads(empire, u, roads, effects)
        rivers = unit_travel(empire, u["type"], level)
        called = item_name(empire, "unit", u["type"])
        finds = u["type"] == "scout" and bool(special(empire, "voyageur"))
        if finds:
            note_resources(empire, world)
        if "lifetime_steps" in spec and "steps_left" not in u and not special_item(empire, "unit", u["type"]).get("lasting"):
            u["steps_left"] = unit_lifetime(empire, u["type"])   # made before scouts wore out
        for _guard in range(80 if max_tiles is None else max_tiles):
            if u.get("moves_left", 0) <= 0:
                break
            if u.get("seek") and u.get("auto") and mapgen.key(*u["seek"]) in explored:
                u.pop("seek")                               # found: it waits for orders
                u["goal"], u["auto"] = None, False
                break
            if not u.get("goal") and u.get("auto"):
                # With Road Building, a Scout first lays a road toward each rival
                # city you've seen (units walk faster on roads), then explores.
                target = (_road_target(world, empire, explored, roads, u)
                          if lays_roads and u["type"] == "scout" else None)
                u.pop("by_land", None)
                u.pop("road_to", None)
                if target is None:
                    target = _explore_target(world, explored, u, rivers)
                else:
                    u["road_to"] = list(target)
                if target is None:
                    u["auto"] = False
                    msgs.append(texts.t("unit.explored_all", unit=called))
                    break
                u["goal"] = list(target)
            if not u.get("goal"):
                break
            path = _route(world, explored, u, u_roads, rivers, quick, effects)
            if not path:
                msgs.append(texts.t("unit.blocked", unit=called))
                u["goal"] = None
                break
            if len(path) < 2:
                u["goal"] = None
                break
            nq, nr = path[1]
            cost = _enter_cost(world, explored, (nq, nr), u_roads,
                               mapgen.key(u["q"], u["r"]) in u_roads, rivers, (u["q"], u["r"]))
            if cost is None:
                u["goal"] = None
                break
            if u["moves_left"] < (cost - 1e-9 if quick else cost):
                if quick:
                    u["next_cost"] = cost - 1e-9
                break          # not enough steps banked yet; more come with reviews
            u["from"] = [u["q"], u["r"]]       # which way it faces on the map once it stops
            u["q"], u["r"] = nq, nr
            if u["type"] == "spy" and trial_phases(empire):
                # 0.46+: where a Spy went, for the Watchtower check when it arrives.
                trail = u.setdefault("trail", [])
                trail.append(mapgen.key(nq, nr))
                del trail[:-rules.SPY_TRAIL_CAP]
            if lays_roads and u["type"] == "scout":
                nk = mapgen.key(nq, nr)
                if nk not in roads and lays_road(empire, world["tiles"][nk]["terrain"]):
                    roads.add(nk)
                    empire.setdefault("roads", []).append(nk)
            u["moves_left"] = max(0.0, u["moves_left"] - cost) if quick else u["moves_left"] - cost
            u.pop("next_cost", None)
            if u.get("by_land"):
                u["by_land"][2] = max(0, u["by_land"][2] - cost)
            if "steps_left" in u:
                u["steps_left"] -= cost
            sight = spec["sight"] + int(empire_effects(empire).get("unit_sight", 0))
            tile = world["tiles"][mapgen.key(nq, nr)]
            if tile["terrain"] == "mountain":
                sight += rules.MOUNTAIN_SIGHT_BONUS
            perk = natural_unit_perk(tile)
            if perk and perk[1]["kind"] == "sight":
                sight += perk[1]["amount"]
            _reveal_into(explored, nq, nr, sight)
            if finds:
                msgs.extend(note_resources(empire, world, [mapgen.key(*n) for n in mapgen.workable_tiles(nq, nr, sight)]))
            if perk:
                msgs.extend(_visit_natural_wonder(empire, u, perk[0], perk[1]))
            if tile.get("village"):
                # Whoever reaches it first gets it: settled by grant_village, or by
                # the server in an online game.
                tile["village"] = False
                empire.setdefault("village_arrivals", []).append({"key": mapgen.key(nq, nr), "unit": u["id"]})
            msgs.extend(kits.on_step(empire, world, u, explored))
            if [nq, nr] == list(u["goal"]):
                u["goal"] = None
                if not u.get("auto"):
                    msgs.append(note_focus(texts.t("unit.arrived", unit=called),
                                           {"kind": "unit", "id": u["id"]}))
            if u.get("steps_left", 1) <= 0:
                worn_out.append(u)
                msgs.append(texts.t("unit.worn_out", unit=called))
                break
    for u in worn_out:
        empire["units"].remove(u)
    empire["explored"] = sorted(explored)
    msgs.extend(discover_natural_wonders(empire, world))
    return msgs


def quick_units(empire):
    """Moves come a little with every card (every game; 0.64+ games only before)."""
    return bool(empire)


def step_speed(empire):
    """How often steps come, against one handout every 10% of your usual reviews
    (The Wheel adds its move_speed)."""
    return 1.0 + empire_effects(empire).get("move_speed", 0.0)


def step_cap(empire, unit_type):
    """The most steps a unit can save up."""
    more = empire_effects(empire).get("move_amount", 0.0) if empire else 0.0     # Railroads
    return rules.UNITS[unit_type]["move"] * rules.MOVE_STORE_MULT * (1.0 + more)


def starting_steps(empire, unit_type):
    """Steps a newly built unit starts with: none, or its full store with the
    Transcontinental Railway."""
    return step_cap(empire, unit_type) if empire_effects(empire).get("full_steps_new_units") else 0


def step_amount(empire):
    """How much bigger each step handout is (Railroads)."""
    return ((1.0 + (empire_effects(empire).get("move_amount", 0.0) if empire else 0.0))
            * (rules.QUICK_STEP_MULT if quick_units(empire) else 1.0))


def steps_per_tick(unit_type, empire=None):
    """Steps a unit gets each handout (0.53: 25% more than its per_tick;
    Railroads more again)."""
    return rules.UNITS[unit_type]["per_tick"] * rules.STEP_AMOUNT_MULT * step_amount(empire)


def tick_size(empire):
    """Reviews per step handout: 10% of your usual day, less with The Wheel."""
    speed = step_speed(empire)
    cards = yields.effective_baseline(empire["baseline"]) * rules.MOVE_TICK_FRACTION
    return max(1.0, cards / speed)


def grant_move_ticks(empire, world):
    """Hand out steps every 10% of the player's usual reviews (less with The
    Wheel), then move. Worked tiles pay every 10% of your usual reviews whatever
    the techs, in whole payouts, or card by card in tiles_by_card games."""
    msgs = []
    reviews = empire.get("reviews_today", 0)
    # Units finished by this call's payouts start earning steps from the next
    # handout: a new unit's steps are earned, not handed over on the spot.
    had = {u.get("id") for u in empire.get("units", [])}
    before = {u.get("id"): u.get("moves_left", 0) for u in empire.get("units", [])}
    # Land, in 0.51+ games. (Before, tiles paid on the step tick below, so The
    # Wheel made them pay 50% more often too: half again a day's land income
    # for 25 science, and never meant.)
    split = wheel_steps(empire)
    if split and not empire.get("wheel_steps") and not empire.get("tile_tick_split"):
        # A game moving onto its own tile tick mid-day (0.54.9): what it was
        # paid so far counts as caught up, so it neither stalls nor pays twice.
        empire["tile_tick_split"] = True
        empire["tile_paid_today"] = tile_progress(empire)
        empire["tile_ticks_today"] = int(tile_progress(empire) + 1e-6)
    if split and tiles_by_card(empire):
        reached = tile_progress(empire)
        paid = empire.get("tile_paid_today", float(empire.get("move_ticks_today", 0)))
        if reached > paid:
            msgs = pay_tiles(empire, world, *tile_shares(empire, paid, reached))
            empire["tile_paid_today"] = reached
    elif split:
        reached, paid = int(tile_progress(empire) + 1e-6), tile_ticks_paid(empire)
        if reached > paid:
            msgs = pay_tile_tick(empire, world, paid, reached)
        empire["tile_ticks_today"] = max(reached, paid)   # (kept, so steps don't move it)
    # Reviews since the last look count at today's speed, so The Wheel speeds up
    # the reviews after it is researched. (Counting the whole day again at the
    # new speed handed every unit a burst of steps the moment it finished.)
    if "move_reviews_seen" not in empire:
        # Older saves: start from today's count the old way, so nothing jumps.
        empire["move_reviews_seen"] = reviews
        empire["move_progress"] = max(float(empire.get("move_ticks_today", 0)), reviews / tick_size(empire))
    progress = empire.get("move_progress", 0.0) + (reviews - empire["move_reviews_seen"]) / tick_size(empire)
    empire["move_reviews_seen"] = reviews
    empire["move_progress"] = progress
    if not split and tiles_by_card(empire):
        reached = min(progress, float(tile_max_ticks(empire)))
        paid = empire.get("tile_paid_today", float(empire.get("move_ticks_today", 0)))
        if reached > paid:
            msgs = pay_tiles(empire, world, *tile_shares(empire, paid, reached))
            empire["tile_paid_today"] = reached
    quick = quick_units(empire)
    earned = progress if quick else int(progress + 1e-6)   # summed fractions drift below whole numbers
    given = empire.get("move_ticks_today", 0)
    if earned <= given:
        return msgs
    new = earned - given
    empire["move_ticks_today"] = earned
    if not split and not tiles_by_card(empire):
        msgs = pay_tile_tick(empire, world, given, earned)
    for u in empire.get("units", []):
        if u.get("id") not in had:
            continue
        u["moves_left"] = u.get("moves_left", 0) + steps_per_tick(u["type"], empire) * new

    def store():
        # Only what is left after walking is kept back to the store's size, so a
        # pile of cards from the phone all count for a unit on its way.
        for u in empire.get("units", []):
            if u.get("id") in had:
                u["moves_left"] = min(u["moves_left"], max(step_cap(empire, u["type"]), before.get(u["id"], 0)))
    if quick and not any((u.get("goal") or u.get("auto")) and u.get("moves_left", 0) >= u.get("next_cost", 0)
                         for u in empire.get("units", [])):
        store()
        return msgs            # nobody can take their next step yet: no route to work out
    msgs += advance_units(empire, world)
    store()
    return msgs


def banked_reviews(empire):
    """Reviews already done toward the next handout of steps. Without this a count
    is whole handouts only, so it sits at the same number for a whole tick -- 50-odd
    reviews on a big collection -- and looks broken."""
    if quick_units(empire):
        return 0.0             # already handed over, card by card
    size = tick_size(empire)
    earned = int(empire.get("move_ticks_today", 0))
    progress = empire.get("move_progress", empire.get("reviews_today", 0) / size)
    return max(0.0, progress - earned) * size


def reviews_until_arrival(empire, world, unit):
    """Rough count of further reviews before a unit reaches its destination."""
    if not unit.get("goal"):
        return None
    # Plan the estimate with the real terrain. The unit itself routes through
    # fog as if it were open ground, so an estimate built the same way comes out
    # far too optimistic whenever there's a mountain range in the dark.
    known = set(world["tiles"].keys())
    river_travel = unit_travel(empire, unit["type"])
    roads = unit_roads(empire, unit)
    path = ([(unit["q"], unit["r"])] + [mapgen.unkey(k) for k in unit["wall"]] if unit.get("wall")
            else unit_route(world, known, unit, roads, river_travel, empire_effects(empire))[0])
    if not path:
        return None
    short = path_cost(world, known, path, roads, river_travel) - unit.get("moves_left", 0)
    if short <= 0:
        return 0
    ticks = short / float(steps_per_tick(unit["type"], empire))
    if not quick_units(empire):
        ticks = math.ceil(ticks - 1e-9)
    return int(math.ceil(max(0.0, ticks * tick_size(empire) - banked_reviews(empire))))


def send_unit(empire, world, unit_id, q, r):
    """Give a unit a destination. It goes as far as it can now and keeps going."""
    u = find_unit(empire, unit_id)
    if not u:
        return False, texts.t("unit.gone")
    name = item_name(empire, "unit", u["type"])
    u.pop("wall", None)
    if (u["q"], u["r"]) == (q, r):
        u["goal"] = None
        return True, texts.t("unit.already_there", unit=name)
    if kits.by_rail(empire, u, q, r):
        u["from"], u["q"], u["r"], u["goal"] = [u["q"], u["r"]], q, r, None
        return True, texts.t("unit.arrived", unit=name)
    if not find_path(world, _explored(empire), (u["q"], u["r"]), (q, r),
                     rivers=unit_travel(empire, u["type"]) if empire.get("new_lands") else False):
        return False, texts.t("unit.no_path", unit=name)
    u["goal"] = [q, r]
    u["auto"] = False
    u.pop("by_land", None)
    u.pop("road_to", None)
    advance_units(empire, world, only=unit_id)
    if not u.get("goal"):
        return True, texts.t("unit.arrived", unit=name)
    left = reviews_until_arrival(empire, world, u)
    if left and left > 1:
        return True, texts.t("unit.on_way_eta", unit=name, reviews=left)
    return True, texts.t("unit.on_way", unit=name)


def set_auto_explore(empire, world, unit_id, on):
    u = find_unit(empire, unit_id)
    if not u:
        return False, texts.t("unit.gone")
    name = item_name(empire, "unit", u["type"])
    u["auto"] = bool(on)
    if on:
        u["goal"] = None
        advance_units(empire, world, only=unit_id)
        return True, texts.t("unit.auto_on", unit=name)
    u["goal"] = None
    return True, texts.t("unit.auto_off", unit=name)


def cultural_mission_option(empire, world, unit, rivals=()):
    """Whether this Envoy can conduct a mission on its current city tile."""
    if not unit or unit.get("type") != "warrior":
        return False, texts.t("envoy.not_envoy"), None
    if unit.get("charges", 0) <= 0:
        return False, texts.t("envoy.no_charges"), None

    target = None
    for city in empire.get("cities") or []:
        if (city.get("q"), city.get("r")) == (unit.get("q"), unit.get("r")):
            target = {"uid": empire["uid"], "name": city.get("name") or texts.x("your city"),
                      "q": city["q"], "r": city["r"], "foreign": False}
            break
    if target is None:
        for rival in rivals or ():
            for city in rival.get("cities") or []:
                if (city.get("q"), city.get("r")) == (unit.get("q"), unit.get("r")):
                    target = {"uid": rival.get("uid"), "name": city.get("name") or texts.x("their city"),
                              "q": city["q"], "r": city["r"], "foreign": True}
                    break
            if target:
                break
    if target is None:
        return False, texts.t("envoy.needs_city"), None
    if target["foreign"] and mapgen.key(target["q"], target["r"]) not in visible_tiles(empire, world):
        return False, texts.t("envoy.needs_city"), None

    target["key"] = f"{target['uid']}:{target['q']},{target['r']}"
    if target["key"] in (empire.get("cultural_missions") or []):
        return False, texts.t("envoy.already", city=target["name"]), target
    pay = mission_renown(empire)
    target["renown"] = pay["foreign"] if target["foreign"] else pay["own"]
    return True, "", target


def mission_renown(empire):
    """{"own", "foreign"}: renown a Cultural Mission earns in your city or a rival's."""
    own, foreign = ((rules.ENVOY_OWN_RENOWN_045, rules.ENVOY_FOREIGN_RENOWN_045) if dear_techs(empire)
                    else (rules.ENVOY_OWN_RENOWN, rules.ENVOY_FOREIGN_RENOWN))
    more = kits.ballet(empire)
    return {"own": own + more, "foreign": foreign + int(empire_effects(empire).get("envoy_renown", 0)) + more}


def conduct_cultural_mission(empire, world, unit_id, rivals=(), extra=None):
    """`extra`: what Italy's Polymath brings back as well (kits.mission_extra)."""
    unit = find_unit(empire, unit_id)
    ok, why, target = cultural_mission_option(empire, world, unit, rivals)
    if not ok:
        return False, why
    also = kits.mission_extra(empire, world, unit, extra)
    add_renown(empire, target["renown"])
    empire.setdefault("cultural_missions", []).append(target["key"])
    unit["charges"] -= 1
    values = {"city": target["name"], "renown": target["renown"]}
    msg = " ".join([texts.t("envoy.done_foreign" if target["foreign"] else "envoy.done", **values)] + also)
    if unit["charges"] <= 0:
        empire["units"].remove(unit)
        msg += " " + texts.t("envoy.finished")
    return True, msg


def pay_stipend(empire, world=None):
    """The daily gold stipend, paid a share per review up to your usual amount.

    It used to arrive all at once when the day changed, so gold earned by
    reviewing couldn't be spent until tomorrow. The day's total is unchanged:
    GOLD_DAILY_STIPEND at your usual amount, and rollover pays any shortfall.
    """
    baseline = max(empire["baseline"], 1)
    if empire.get("reviews_today", 0) > baseline or not gold_allowance(empire):
        return 0.0
    gold = (rules.GOLD_DAILY_STIPEND / float(baseline)
            * (1.0 + review_effects(empire, world).get("gold_mult", 0.0)))
    empire["resources"]["gold"] = empire["resources"].get("gold", 0.0) + gold
    cap_gold(empire)
    empire["stipend_paid"] = empire.get("stipend_paid", 0.0) + gold
    today = empire.setdefault("today", {r: 0.0 for r in RESOURCES})
    today["gold"] = today.get("gold", 0.0) + gold
    return gold


def count_review(empire, world, y):
    """Bank one countable review: its yields, then any movement it earned."""
    empire["reviews_today"] = empire.get("reviews_today", 0) + 1
    empire["reviews_total"] = empire.get("reviews_total", 0) + 1   # for the results screen
    days = empire.setdefault("review_days", [])
    if empire["day"] not in days:
        days.append(empire["day"])
    if empire["reviews_today"] >= max(1, empire["baseline"]):
        met = empire.setdefault("target_met_days", [])
        if empire["day"] not in met:
            met.append(empire["day"])
    pay_stipend(empire, world)
    y = add_daily_science(empire, y)
    speed = science_speed(empire)
    if speed != 1.0 and y.get("science"):
        y = dict(y, science=y["science"] * speed)       # short games research faster
    msgs = apply_review(empire, world, y)
    msgs.extend(grant_move_ticks(empire, world))
    return msgs


def add_daily_science(empire, y):
    """Science that comes from doing your usual reviews (the Great Library).

    Paid a share per review up to your usual amount, so it depends on how much of
    your day you've done: not on how many reviews that is, how many you got
    right, or how mature your cards are. Per-review bonuses favoured big days
    and mature decks. Returns the review's yields with the share added.
    """
    daily = empire_effects(empire).get("science_daily", 0.0)
    baseline = max(empire["baseline"], 1)
    if not daily or empire.get("reviews_today", 0) > baseline:
        return y
    y = dict(y)
    y["science"] = y.get("science", 0.0) + daily / float(baseline)
    return y


# ---------------------------------------------------------------------------
# Natural wonders and villages
#
# A natural wonder's bonus goes to everyone who sees it. A village is a one-off
# reward for the first player to move a unit onto it; online, the server decides
# who that was before anyone is paid.
# ---------------------------------------------------------------------------

POPUPS_KEPT = 8


def _popup(empire, entry):
    popups = empire.setdefault("popups", [])
    popups.append(entry)
    del popups[:-POPUPS_KEPT]


def discover_natural_wonders(empire, world):
    """Note natural wonders now in sight that this empire hadn't seen. Returns messages."""
    if world.get("wonder_land"):
        empire["wonder_land"] = True       # which bonus finding one gives (_found_effects)
    if world.get("wonder_craft"):
        empire["wonder_craft"] = True
    found = empire.setdefault("natural_wonders", [])
    sites = world.get("natural_wonders") or {}
    if len(found) >= len(sites):
        return []
    explored = _explored(empire)
    msgs = []
    for k, wid in sorted(sites.items()):
        if wid in found or k not in explored or wid not in rules.NATURAL_WONDERS:
            continue
        found.append(wid)
        spec = rules.NATURAL_WONDERS[wid]
        culture = rules.NATURAL_WONDER_DISCOVERY_CULTURE
        empire["resources"]["culture"] = empire["resources"].get("culture", 0.0) + culture
        _popup(empire, {"kind": "natural_wonder", "id": wid, "key": k, "culture": culture})
        if wid == "cappadocia" and empire.get("wonder_craft"):
            for q, r in [mapgen.unkey(x) for x, w in sites.items() if w == wid]:
                reveal(empire, q, r, rules.WONDER_FOUND[wid]["reveal"])
        msgs.append(texts.t("natural.found", wonder=spec["name"], bonus=(spec.get("craft_desc") if empire.get("wonder_craft") else None)
                            or (land_words(spec.get("land_desc"), empire) if empire.get("wonder_land") else None)
                            or spec.get("desc", ""),
                            culture=culture))
    return msgs


def village_reward(seed, k):
    """What the village at k holds. Fixed by the map, so every copy of the game agrees."""
    rng = random.Random("%s:%s" % (seed, k))
    kinds = sorted(rules.VILLAGE_REWARDS)
    return rng.choices(kinds, [rules.VILLAGE_REWARDS[x][0] for x in kinds])[0]


def nearest_city(empire, q, r):
    cities = empire.get("cities") or []
    return min(cities, key=lambda c: mapgen.distance((q, r), (c["q"], c["r"]))) if cities else None


def grant_village(empire, world, k, unit_id=None):
    """Pay out the village at k to this empire. Returns messages."""
    if k in (empire.get("villages") or []):
        return []
    q, r = mapgen.unkey(k)
    kind = village_reward(world.get("seed"), k)
    unit = find_unit(empire, unit_id) if unit_id else None
    city = nearest_city(empire, q, r)
    explored = _explored(empire)
    if kind == "steps" and not (unit and "steps_left" in unit):
        kind = "gold"                       # only units that wear out can use more steps
    if kind in ("production", "food") and city is None:
        kind = "gold"
    if kind == "map":
        seen = set(explored)
        _reveal_into(seen, q, r, rules.VILLAGE_REWARDS["map"][1])
        if len(seen) - len(explored) < 6:
            kind = "science"                # nothing much left to show
    amount = rules.VILLAGE_REWARDS[kind][1]
    if kind == "production":
        amount = float(round(amount * prod_unit(empire)))
    elif kind == "science":
        amount *= science_unit(empire)

    res = empire["resources"]
    today = empire.setdefault("today", {x: 0.0 for x in RESOURCES})
    msgs = []
    if kind == "gold":
        res["gold"] = res.get("gold", 0.0) + amount
        today["gold"] = today.get("gold", 0.0) + amount
        cap_gold(empire)
    elif kind == "science":
        today["science"] = today.get("science", 0.0) + amount
        msgs.extend(apply_science(empire, res.get("science", 0.0) + amount))
    elif kind == "culture":
        res["culture"] = res.get("culture", 0.0) + amount
        today["culture"] = today.get("culture", 0.0) + amount
        _culture_renown(empire, amount)
    elif kind == "production":
        city["prod_stored"] = city.get("prod_stored", 0.0) + amount
        msgs.extend(advance_queue(empire, world, city, city["prod_stored"]))
    elif kind == "food":
        city["food_stored"] = city.get("food_stored", 0.0) + amount
        msgs.extend(_check_growth(empire, world, city))
    elif kind == "map":
        _reveal_into(explored, q, r, amount)
        empire["explored"] = sorted(explored)
    elif kind == "steps":
        if "steps_left" in unit:                       # Peru's Chasqui never wears out
            unit["steps_left"] += amount

    empire.setdefault("villages", []).append(k)
    values = {"amount": amount, "city": city["name"] if city else "",
              "unit": item_name(empire, "unit", unit["type"]) if unit else ""}
    _popup(empire, {"kind": "village", "reward": kind, "amount": amount, "key": k,
                    "text": texts.t("village." + kind, **values)})
    msgs.insert(0, texts.t("village.found") + " " + texts.t("village." + kind, **values))
    if kind == "map":
        msgs.extend(discover_natural_wonders(empire, world))
    return msgs


def take_villages(empire, world, taken=()):
    """Remove villages already taken (by anyone) from the map."""
    for k in list(taken) + list(empire.get("villages") or []):
        t = world["tiles"].get(k)
        if t is not None:
            t["village"] = False


def natural_unit_perk(tile):
    """(wonder id, unit perk) for a unit standing on or next to a natural wonder, or None."""
    if tile.get("wonder_land"):
        return None             # 0.64+: each wonder does one thing
    wid = tile.get("natural_wonder") or tile.get("near_wonder")
    perk = (rules.NATURAL_WONDERS.get(wid) or {}).get("unit")
    return (wid, perk) if perk else None


def _visit_natural_wonder(empire, unit, wid, perk):
    """A one-off perk for a unit visiting a natural wonder (sight is handled while moving)."""
    kind, amount = perk["kind"], perk["amount"]
    visited = unit.setdefault("visited", [])
    if kind == "sight" or wid in visited:
        return []
    if kind == "steps" and "steps_left" not in unit:
        return []
    # Sequoia Grove's materials replenish Builders, not every unit that uses
    # a charge counter (Envoys use theirs for missions).
    if kind == "charge" and unit.get("type") != "builder":
        return []
    visited.append(wid)
    if kind == "moves":
        unit["moves_left"] = unit.get("moves_left", 0) + amount
    elif kind == "steps":
        if "steps_left" in unit:
            unit["steps_left"] += amount
    elif kind == "charge":
        unit["charges"] += amount
    return [texts.t("naturalunit.got_" + kind, unit=item_name(empire, "unit", unit["type"]),
                    wonder=rules.NATURAL_WONDERS[wid]["name"], amount=amount)]
