"""What each country does its own way in 0.70+ games (rules.KITS): a unit, a
building or improvement, and a power that belongs to the whole country.

The buildings' plain yields are in state._building_yields with the older specials. Here is
everything that needs a choice, a journey or a memory. All of it lives in empire["kit"].
"""

try:
    from . import mapgen
    from . import rules
    from . import texts
except ImportError:
    import mapgen  # noqa: F401
    import rules  # noqa: F401
    import texts  # noqa: F401

import random


def _state():
    try:
        from . import state
    except ImportError:
        import state
    return state


def has(empire, what):
    """The entry for one of this country's three things, else {}."""
    if not (empire or {}).get("country_kit"):
        return {}
    return next((x for x in rules.KITS.get(empire.get("country")) or () if x["id"] == what), {})


def kit(empire):
    return empire.setdefault("kit", {})


def _day(empire):
    return int(empire.get("day") or 1)


def _rng(empire, *what):
    return random.Random(":".join(str(x) for x in (empire.get("eureka_seed"), empire.get("uid")) + what))


def _pct(x):
    return int(round(100 * x))


def words(spec):
    """Numbers for a special's text that its entry keeps another way."""
    out = {k: _pct(spec[k]) for k in ("cut", "haggle", "more", "grow", "less", "least", "boost") if k in spec}
    for k, v in (spec.get("extra") or {}).items():
        out["extra_" + k] = v
    return out


def sig(empire):
    """What a payout of the tiles depends on here (state._tick_yields)."""
    if not empire.get("country_kit"):
        return None
    k = empire.get("kit") or {}
    return (doubled(empire), (k.get("palace") or {}).get("pick"), len(k.get("houses") or ()), len(k.get("scholars") or ()),
            len(empire.get("met") or ()), len(empire.get("great_works") or ()), len(empire.get("improvements") or ()),
            k.get("wall_sig"), len(k.get("films") or ()), len(empire.get("roads") or ()), len(empire.get("wonders") or ()))


def _earn(empire, res, n, world=None, city=None):
    """Hand over something at once. Returns messages."""
    S = _state()
    today = empire.setdefault("today", {r: 0.0 for r in S.RESOURCES})
    if res == "renown":
        S.add_renown(empire, n)
        return []
    today[res] = today.get(res, 0.0) + n
    if res == "science":
        return S.apply_science(empire, empire["resources"].get("science", 0.0) + n)
    if res == "prod":
        city["prod_stored"] = city.get("prod_stored", 0.0) + n
        return S.advance_queue(empire, world, city, city["prod_stored"], from_reviews=False)
    empire["resources"][res] = empire["resources"].get(res, 0.0) + n
    if res == "gold":
        S.cap_gold(empire)
    return []


# -- rivals ----------------------------------------------------------------------

def note_rivals(empire, rivals):
    """What the public rows say that a power needs: whose city stands where, and what
    their owners have researched."""
    if not empire.get("country_kit"):
        return
    homes, capitals, known, walls = {}, {}, {}, []
    for p in rivals or ():
        if p.get("uid") == empire.get("uid"):
            continue
        spots = [mapgen.key(c["q"], c["r"]) for c in p.get("cities") or [] if c.get("q") is not None]
        homes.update((k, p["uid"]) for k in spots)
        if spots:
            capitals[p["uid"]] = spots[0]
        known[p["uid"]] = list(p.get("known") or ())
        walls.extend(p.get("walls") or ())
    empire["rival_homes"], empire["rival_capitals"] = homes, capitals
    if walls:
        empire["rival_walls"] = sorted(set(walls))
    else:
        empire.pop("rival_walls", None)
    if has(empire, "silk_road"):
        empire["rival_known"] = known
    if has(empire, "hall_of_worthies"):
        empire["worthies"] = sorted({t for ts in known.values() for t in ts})
    _meet(empire, set(empire.get("explored") or ()))


def _meet(empire, explored):
    met = empire.setdefault("met", [])
    for k, uid in (empire.get("rival_homes") or {}).items():
        if uid not in met and k in explored:
            met.append(uid)


def tech_share(empire, tid):
    """Korea: what share of its price a technology costs."""
    spec = has(empire, "hall_of_worthies")
    return 1.0 - spec["cut"] if spec and tid in (empire.get("worthies") or ()) else 1.0


# -- tiles and cities ----------------------------------------------------------------

def add_tile(out, t, empire):
    """This country's own part of what a tile pays."""
    if t.get("wild") and t.get("improvement") == "national_park":
        out["prod"] += t["wild"]["prod"]
        out["food"] += t["wild"]["food"]
    if t.get("improvement") == "polder":
        own = has(empire, "polder")
        for k in ("food", "prod"):
            if k in own:
                out[k] += own[k] - rules.IMPROVEMENTS["polder"][k]
    if t.get("floodplain") and not t.get("silt"):        # flood soil already pays its own
        out["food"] += has(empire, "gift_of_the_nile").get("plain_food", 0)
    if t.get("volcanic_soil") and has(empire, "fire_mountains"):
        for k, v in (rules.VOLCANO_FERTILE if t.get("fertile") else rules.VOLCANO_SOIL).items():
            out[k] += v


def mark_wild(world, k):
    """Canada: what the land around a National Park in a forest adds to it."""
    t = world["tiles"][k]
    t.pop("wild", None)
    if t.get("improvement") != "national_park" or t["terrain"] != "forest" or t.get("near_wonder"):
        return
    t["wild"] = _wild_gain(world, k)


def _wild_gain(world, k):
    near = [world["tiles"][n]["terrain"] for n in mapgen.neighbor_keys(k) if n in world["tiles"]]
    own = next(x for x in rules.KITS["Canada"] if x["id"] == "wilderness")
    return {"prod": own["forest_prod"] * near.count("forest"), "food": own["water_food"] * sum(x in mapgen.WATER for x in near),
            "renown": own["peak_renown"] * (near.count("hills") + near.count("mountain"))}


def park_words(empire, world, k):
    """What a National Park in this forest would give, or None where it's the usual kind."""
    if not wild_spot(empire, world, k):
        return None
    S, gain = _state(), _wild_gain(world, k)
    gain["renown"] += rules.IMPROVEMENTS["national_park"].get("renown", 0)
    pays = S.scaled_yields(empire, gain)
    return (texts.t("kit.join") + " ").join(texts.t("kit.adds_" + k, amount=pays[k]) for k in ("prod", "food", "renown") if pays[k])


def mark_wild_near(world, k):
    for n in mapgen.neighbor_keys(k):
        if n in world["tiles"]:
            mark_wild(world, n)


def wild_spot(empire, world, k):
    """Canada: could a National Park go in this forest, away from any natural wonder?"""
    spec, t = has(empire, "wilderness"), world["tiles"].get(k) or {}
    if not spec or t.get("terrain") != "forest" or t.get("near_wonder") or t.get("natural_wonder"):
        return False
    S = _state()
    city = S.nearest_own_city(empire, k)
    return bool(city) and sum(
        1 for n, was in (empire.get("improvements") or {}).items()
        if was == "national_park" and n != k and not (world["tiles"].get(n) or {}).get("near_wonder")
        and S.nearest_own_city(empire, n) is city) < spec["per_city"]


def first_polder(empire, world, city):
    """The Netherlands: a city founded by the sea begins with a Polder."""
    if not has(empire, "fluyt"):
        return
    tiles = world["tiles"]
    spots = [k for k in mapgen.neighbor_keys(mapgen.key(city["q"], city["r"])) if k in tiles
             and tiles[k]["terrain"] == "coast" and tiles[k].get("owner") in (None, empire["uid"])
             and not tiles[k].get("improvement") and not tiles[k].get("natural_wonder")]
    if spots:
        k = min(spots, key=lambda x: (not tiles[x].get("resource"), x))
        tiles[k]["owner"] = empire["uid"]
        _state().set_improvement(world, k, "polder")
        empire.setdefault("improvements", {})[k] = "polder"


def doubled(empire):
    """Korea: the resource a Star Tower has every tile paying double for, or None."""
    if not has(empire, "star_tower"):
        return None
    pick = ((empire.get("kit") or {}).get("star") or {}).get("pick")
    return pick if pick and any("observatory" in (c.get("buildings") or ()) for c in empire["cities"]) else None


def city_yields(empire, world, city):
    """What a power, and units that settled there, add to one payout of this city."""
    if not empire.get("country_kit") or empire.get("country") not in rules.KITS:
        return {}
    S, out, k = _state(), {}, empire.get("kit") or {}
    met, buildings = len(empire.get("met") or ()), city.get("buildings") or ()

    def add(res, n):
        if n:
            out[res] = out.get(res, 0) + n
    tour, palace = has(empire, "grand_tour"), has(empire, "grand_palais")
    if tour or palace:
        arts = len(S.city_works(empire, city, "art"))
        if tour:
            add("gold", arts * tour["tour_gold"] * min(met, tour["most"]))
        if palace and "museum" in buildings:
            add((k.get("palace") or {}).get("pick") or rules.PALACE_PICKS[0], palace["each"] * arts)
    league = has(empire, "hanseatic_league")
    if league:
        add("prod", league["league_prod"] * min(met, league["most"]))
    if city["id"] in (k.get("houses") or {}):
        own = has(empire, "hanse_merchant")
        add("gold", own.get("house_gold", 0))
    if city["id"] in (k.get("scholars") or ()):
        add("science", has(empire, "royal_scholar").get("scholar_science", 0))
    tomb = has(empire, "tomb_builder")
    if tomb and tomb_of(empire, world, city):
        add("renown", tomb_pays(empire))
    if has(empire, "great_wall") and k.get("wall"):
        linked, sections = linked_wall(empire)
        if sections:
            per = has(empire, "great_wall")["section_culture"] * (2 if wall_whole(empire, linked) else 1)
            add("culture", per * sum(1 for w in sections if S.nearest_own_city(empire, w)["id"] == city["id"]))
    film = has(empire, "film_crew")
    if film:
        add("culture", film["film_culture"] * len(k.get("films") or ()))
        add("gold", film["film_gold"] * len(k.get("films") or ()))
    steam = has(empire, "steam_power")
    if steam and steam["from"] in empire["techs"]["researched"]:
        add("prod", steam["rail_prod"] * min(steam["most"], S.road_partners(empire, city)))
    if "monument" in buildings:
        add("renown", has(empire, "stave_church").get("writing_renown", 0) * len(S.city_works(empire, city, "writing")))
    return out


# -- units -------------------------------------------------------------------------

def on_step(empire, world, unit, explored):
    """A unit has just moved: what its country makes of where it stands. Returns messages."""
    if not empire.get("country_kit"):
        return []
    _meet(empire, explored)
    msgs, own = [], {x["base"]: x["id"] for x in rules.KITS.get(empire.get("country")) or () if x["kind"] == "unit"}
    here, me = mapgen.key(unit["q"], unit["r"]), own.get(unit["type"])
    if unit.get("wall"):
        msgs += _lay(empire, world, unit, here)
    k = kit(empire)
    if has(empire, "silk_road"):
        msgs += _silk_road(empire, unit)
    if me == "camel_caravan" and here in (empire.get("rival_homes") or {}) and here not in k.setdefault("caravans", []):
        k["caravans"].append(here)
        soon = k.get("traders") or {}
        k["traders"] = {"day": _day(empire) + 1, "n": 1 + (soon.get("n", 0) if soon.get("day") == _day(empire) + 1 else 0)}
        msgs.append(texts.t("kit.caravan"))
    if me == "pochteca":
        msgs += _pochteca(empire, world, unit)
    if me == "chasqui":
        city = next((c for c in empire["cities"] if (c["q"], c["r"]) == (unit["q"], unit["r"])), None)
        seen = k.setdefault("runs", {})
        if city and seen.get(city["id"]) != _day(empire):
            seen[city["id"]] = _day(empire)
            got = _store(empire, has(empire, "chasqui")["carries"])
            if got >= 1:
                msgs.append(texts.t("kit.chasqui", city=city["name"], prod=round(got)))
    return msgs


def _silk_road(empire, unit):
    S, out = _state(), []
    done = kit(empire).setdefault("silk", [])
    for uid, spot in (empire.get("rival_capitals") or {}).items():
        if uid in done or mapgen.distance((unit["q"], unit["r"]), mapgen.unkey(spot)) > 1:
            continue
        tech = empire["techs"]
        theirs = set((empire.get("rival_known") or {}).get(uid) or ())
        pick = [t for t in S.available_techs(empire) if t in theirs and t != tech.get("current") and t != rules.SCIENCE_FINAL_TECH]
        if not pick:
            continue                    # nothing to learn there yet: it can come back
        done.append(uid)
        tid = min(pick, key=lambda t: (rules.TECHS[t]["cost"], t))
        tech["researched"].append(tid)
        tech.setdefault("banked", {}).pop(tid, None)
        if tech.get("target") == tid:
            tech["target"] = None
        out.append(texts.t("kit.silk", tech=rules.TECHS[tid]["name"]))
    return out


def _pochteca(empire, world, unit):
    S, out, at = _state(), [], (unit["q"], unit["r"])
    done = kit(empire).setdefault("sights", [])
    sites = [(k, k) for k in world.get("volcanoes") or ()] + list((world.get("natural_wonders") or {}).items())
    for spot, name in sites:
        if name in done or mapgen.distance(at, mapgen.unkey(spot)) > 1:
            continue
        done.append(name)
        out += S.grant_free_eurekas(empire, 1, "pochteca:%s" % name)
    return out


def _at_rival_city(empire, unit):
    return mapgen.key(unit["q"], unit["r"]) in (empire.get("rival_homes") or {})


# -- the free countries' --------------------------------------------------------------

def _wall_pairs(empire):
    """How the wall joins the cities: [(city id, city id, the sections between)], from
    the capital outward, each city joined once by the shortest stretch."""
    k = kit(empire)
    cities = {mapgen.key(c["q"], c["r"]): c["id"] for c in empire["cities"]}
    walls, out, done = set(k.get("wall") or ()), [], set()
    for start in cities:
        if start in done:
            continue
        done.add(start)
        group = [start]
        while True:
            came, todo, hit = {g: None for g in group}, list(group), None
            while todo and hit is None:
                nxt = []
                for x in todo:
                    for n in mapgen.neighbor_keys(x):
                        if n in came or n not in walls and n not in cities:
                            continue
                        if n in cities and (n in done or x in cities):       # side by side needs no wall
                            continue
                        came[n] = x
                        if n in cities:
                            hit = n
                            break
                        nxt.append(n)
                    if hit:
                        break
                todo = nxt
            if hit is None:
                break
            between, x = [], came[hit]
            while x is not None and x not in cities:
                between.append(x)
                x = came[x]
            out.append((cities[x], cities[hit], between))
            done.add(hit)
            group.append(hit)
    return out


_WALLS = {}


def linked_wall(empire):
    """(ids of the cities the wall links, the sections that do it)."""
    k = empire.get("kit") or {}
    now = (tuple(k.get("wall") or ()), tuple(c["id"] for c in empire["cities"]))
    kept = _WALLS.get(empire["uid"])
    if kept and kept[0] == now:
        return kept[1]
    pairs = _wall_pairs(empire) if now[0] else []
    out = ({x for a, b, _ in pairs for x in (a, b)}, sorted({w for _, _, path in pairs for w in path}))
    if len(_WALLS) > 200:
        _WALLS.clear()
    _WALLS[empire["uid"]] = (now, out)
    return out


def wall_whole(empire, linked):
    """Does one wall link all the cities, enough of them?"""
    return len(linked) >= has(empire, "great_wall")["all_cities"] and len(linked) == len(empire["cities"]) == 1 + sum(
        1 for _ in _wall_pairs(empire))


def wall_route(empire, world, unit):
    """(city it would lead to, tiles from here to there), from one of your cities, or (None, None)."""
    here = _own_city_at(empire, unit)
    if not here:
        return None, None
    S, tiles = _state(), world["tiles"]
    pairs = _wall_pairs(empire)
    joined, grew = {here["id"]}, True
    while grew:
        grew = False
        for a, b, _ in pairs:
            if (a in joined) != (b in joined):
                joined |= {a, b}
                grew = True
    mine = {mapgen.key(c["q"], c["r"]) for c in empire["cities"]}
    known = set(empire.get("explored") or ())
    # Land, seen, and not a rival's: what a wall can stand on.
    ground = {k for k in known if k in tiles and rules.is_land(tiles[k]["terrain"])
              and tiles[k].get("owner") in (None, empire["uid"]) and not tiles[k].get("natural_wonder")} | mine
    out = None
    for c in empire["cities"]:
        if c["id"] in joined:
            continue
        if out and mapgen.distance((here["q"], here["r"]), (c["q"], c["r"])) >= len(out[1]):
            continue
        path = S.find_path(_Ground(world, ground), ground, (here["q"], here["r"]), (c["q"], c["r"]))
        if path and (out is None or len(path) - 1 < len(out[1])):
            out = (c, [mapgen.key(*p) for p in path[1:]])
    return out or (None, None)


class _Ground(dict):
    """A map with only the tiles a wall may cross."""
    def __init__(self, world, ground):
        dict.__init__(self, world, tiles={k: world["tiles"][k] for k in ground})


def _lay(empire, world, unit, here):
    """An Imperial Engineer at work: a section where it stands, then on to the next tile."""
    path = unit["wall"]
    if here != path[0]:
        return []                          # going round something: still on its way
    path.pop(0)
    walls = kit(empire).setdefault("wall", [])
    if here not in walls and not _own_city_at(empire, unit):
        walls.append(here)
        kit(empire)["wall_sig"] = len(walls)
    if path:
        unit["goal"] = list(mapgen.unkey(path[0]))
        return []
    unit.pop("wall")
    linked, sections = linked_wall(empire)
    spec = has(empire, "great_wall")
    whole = wall_whole(empire, linked)
    return [texts.t("kit.wall_whole" if whole else "kit.wall_linked", city=(_own_city_at(empire, unit) or {}).get("name") or "",
                    culture=len(sections) * spec["section_culture"] * (2 if whole else 1))]


def tomb_of(empire, world, city):
    """The tile of this city's Royal Tomb while it stands, or None."""
    S, tiles = _state(), (world or {}).get("tiles") or {}
    return next((k for k, imp in (empire.get("improvements") or {}).items() if imp == "royal_tomb"
                 and (tiles.get(k) or {}).get("owner") == empire["uid"] and not S.ruined(tiles[k])
                 and S.nearest_own_city(empire, k)["id"] == city["id"]), None)


def tomb_pays(empire):
    spec = has(empire, "tomb_builder")
    return spec["tomb_renown"] + spec["per_wonder"] * len(set(empire.get("wonders") or ()))


def tomb_reason(empire, world, unit, k):
    """Why a Royal Tomb can't go here, or ""."""
    S = _state()
    city = S.nearest_own_city(empire, k)
    if any(imp == "royal_tomb" and n != k and S.nearest_own_city(empire, n) is city
           for n, imp in (empire.get("improvements") or {}).items()):
        return texts.t("kit.tomb_here", city=city["name"])
    return texts.t("kit.tomb_fresh") if unit.get("spent") else ""


def tomb_words(empire):
    return texts.t("kit.tomb_pays", renown=tomb_pays(empire))


def nile(empire, world, mine):
    """Egypt: a river has flooded these tiles of yours. A message, or "" for anyone else."""
    if not has(empire, "gift_of_the_nile"):
        return ""
    S, grown = _state(), []
    near = {S.nearest_own_city(empire, k)["id"] for k in mine}
    for c in empire["cities"]:
        if c["id"] in near:
            c["pop"] = c.get("pop", 1) + 1
            S.reassign_worked(empire, world, c)
            grown.append(c["name"])
    return texts.t("kit.nile", cities=texts.comma().join(grown))


def colony(empire, world, city):
    """Greece: a city a Colonist founds by the sea begins with a Monument."""
    if not has(empire, "colonist") or len(empire["cities"]) < 2:
        return
    kit(empire).setdefault("colonies", []).append(city["id"])
    S, tiles, k0 = _state(), world["tiles"], mapgen.key(city["q"], city["r"])
    if not any((tiles.get(n) or {}).get("terrain") in mapgen.WATER for n in mapgen.neighbor_keys(k0)):
        return
    spots = [k for k in mapgen.neighbor_keys(k0) if k in tiles and tiles[k].get("owner") == empire["uid"]
             and rules.is_land(tiles[k]["terrain"]) and tiles[k]["terrain"] != "mountain"
             and not tiles[k].get("volcano") and not tiles[k].get("natural_wonder")]
    if spots:
        fits = [k for k in spots if S.check_building_site(empire, world, city, k, "monument")[0]]
        # Its poorest land.
        k = min(fits or spots, key=lambda x: (bool(tiles[x].get("resource")), sum(S.tile_output(tiles[x], None, empire).values()), x))
        empire.setdefault("building_tiles", {})[k] = "monument"
        city["buildings"].append("monument")


def games_renown(empire):
    spec = has(empire, "olympic_games")
    here = {c["id"] for c in empire["cities"]}
    return (spec["games_renown"] + spec["per_rival"] * len(empire.get("met") or ())
            + spec["per_colony"] * len(here & set((empire.get("kit") or {}).get("colonies") or ())))


def games_open(empire):
    """The next day the Games can be held."""
    last = (empire.get("kit") or {}).get("games")
    return 1 if last is None else last + has(empire, "olympic_games")["every"]


def hold_games(empire):
    spec = has(empire, "olympic_games")
    if not spec:
        return False, texts.t("build.unknown")
    if _day(empire) < games_open(empire):
        return False, texts.t("kit.games_wait", day=games_open(empire))
    have = empire["resources"].get("gold", 0.0)
    if have < spec["stake"]:
        return False, texts.t("kit.too_little_gold", need=spec["stake"], have=int(have))
    empire["resources"]["gold"] = have - spec["stake"]
    n = games_renown(empire)
    kit(empire)["games"] = _day(empire)
    _earn(empire, "renown", n)
    return True, texts.t("kit.games_held", renown=n)


def haiku_places(empire, world, k):
    """The kinds of scenery this tile has that no haiku has been written about yet."""
    tiles, done = world["tiles"], (empire.get("kit") or {}).get("haiku") or ()
    t = tiles.get(k) or {}
    if not rules.is_land(t.get("terrain") or "ocean"):
        return []
    near = [(tiles.get(n) or {}).get("terrain") for n in mapgen.neighbor_keys(k)]
    has_ = {"mountain": t["terrain"] == "mountain" or "mountain" in near, "coast": "coast" in near,
            "forest": t["terrain"] == "forest", "river": rules.river_tile(t)}
    return [x for x in rules.HAIKU_PLACES if has_[x] and x not in done]


def kaizen(empire, building):
    """Japan: what share of its price a building costs, for the ones you already have."""
    spec = has(empire, "kaizen")
    if not spec:
        return 1.0
    n = sum((c.get("buildings") or ()).count(building) for c in empire["cities"])
    return 1.0 - min(spec["least"], spec["less"] * n)


def ballet(empire):
    """Russia: more renown from each mission, for your stages."""
    spec = has(empire, "ballet_company")
    return min(spec["most"], spec["per_stage"] * sum((c.get("buildings") or ()).count(b) for c in empire["cities"]
                                                     for b in ("amphitheater", "opera_house"))) if spec else 0


def tundra_camp(empire, t, imp):
    """Russia: Camps can go on tundra too."""
    return imp == "camp" and t.get("terrain") == "tundra" and bool(has(empire, "siberia"))


def idle_camps(empire, world, city):
    """Russia: the Camps in forest and tundra that work by themselves: this city's, or
    (city None) all of them."""
    if not has(empire, "siberia"):
        return ()
    S, tiles = _state(), world["tiles"]
    return [k for k, imp in (empire.get("improvements") or {}).items() if imp == "camp" and k in tiles
            and tiles[k]["terrain"] in ("forest", "tundra") and tiles[k].get("owner") == empire["uid"]
            and not tiles[k].get("chopped") and k not in (empire.get("building_tiles") or ())
            and (city is None or S.nearest_own_city(empire, k)["id"] == city["id"])]


def city_boost(empire, city):
    """Turkey: a city with many buildings makes more of everything."""
    spec = has(empire, "grand_architects")
    return 1.0 + spec["boost"] if spec and len(city.get("buildings") or ()) >= spec["buildings"] else 1.0


def by_rail(empire, unit, q, r):
    """The United Kingdom: can this Locomotive be in that city at once?"""
    S = _state()
    if unit["type"] != "builder" or not S.special(empire, "locomotive"):
        return False
    start, goal = mapgen.key(unit["q"], unit["r"]), mapgen.key(q, r)
    cities = {mapgen.key(c["q"], c["r"]) for c in empire["cities"]}
    way = set(empire.get("roads") or ()) | cities
    if goal not in cities or start not in way:
        return False
    seen, todo = {start}, [start]
    while todo:
        for n in mapgen.neighbor_keys(todo.pop()):
            if n in way and n not in seen:
                seen.add(n)
                todo.append(n)
    return goal in seen


def patent(empire):
    """The United States: gold for an Insight."""
    spec = has(empire, "patents")
    if spec:
        _earn(empire, "gold", spec["patent_gold"])


def film_sight(empire, world, k):
    """A wonder beside this tile (or on it) that no film has been shot of: its id, or None."""
    done, own = (empire.get("kit") or {}).get("films") or (), empire.get("wonder_tiles") or {}
    natural = world.get("natural_wonders") or {}
    for n in [k] + list(mapgen.neighbor_keys(k)):
        name = natural.get(n) or own.get(n)
        if name and name not in done:
            return name
    return None


def _own_city_at(empire, unit):
    return next((c for c in empire["cities"] if (c["q"], c["r"]) == (unit["q"], unit["r"])), None)


def unit_option(empire, unit, world=None):
    """What this country's own unit can do where it stands: {"do", "ok", "why", ...} or None."""
    spec = _state().special_item(empire, "unit", unit["type"])
    what, k = spec.get("id"), empire.get("kit") or {}
    if not empire.get("country_kit"):
        return None
    if what == "hanse_merchant":
        city, tech = _house_city(empire, unit), spec.get("tech")
        why = (texts.t("build.needs_tech", tech=rules.TECHS[tech]["name"]) if tech and tech not in empire["techs"]["researched"] else "") or ("" if _at_rival_city(empire, unit) else texts.t("kit.needs_rival_city")) or (
            texts.t("kit.house_here") if mapgen.key(unit["q"], unit["r"]) in (k.get("houses") or {}).values() else "") or (
            "" if city else texts.t("kit.houses_full"))
        return {"do": "trade_house", "ok": not why, "why": why, "city": (city or {}).get("name"),
                "gold": spec["house_gold"]}
    if what == "court_painter":
        why = texts.t("kit.painter_used") if unit.get("spent") else "" if _at_rival_city(empire, unit) else texts.t("kit.needs_rival_city")
        return {"do": "paint", "ok": not why, "why": why}
    if what == "royal_scholar":
        city = _own_city_at(empire, unit)
        why = texts.t("kit.needs_own_city") if not city else texts.t("kit.scholar_here") if city["id"] in (k.get("scholars") or ()) else ""
        return {"do": "teach", "ok": not why, "why": why, "city": (city or {}).get("name"), "science": spec["scholar_science"]}
    here = mapgen.key(unit["q"], unit["r"])
    if what == "imperial_engineer" and world:
        if unit.get("wall"):
            return None
        city, path = wall_route(empire, world, unit)
        why = ("" if city else texts.t("kit.wall_start") if not _own_city_at(empire, unit)
               else texts.t("kit.wall_none" if len(empire["cities"]) > 1 else "kit.wall_two"))
        return {"do": "wall", "ok": not why, "why": why, "city": (city or {}).get("name"), "count": len(path or ()) - 1}
    if what == "haiku_poet" and world:
        places = haiku_places(empire, world, here)
        done = k.get("haiku") or ()
        why = "" if places else texts.t("kit.haiku_done") if len(done) == len(rules.HAIKU_PLACES) else texts.t(
            "kit.haiku_where", places=texts.comma().join(texts.t("kit.at_" + x) for x in rules.HAIKU_PLACES if x not in done))
        return {"do": "haiku", "ok": not why, "why": why, "place": texts.t("kit.about_" + places[0]) if places else None}
    if what == "film_crew" and world:
        name = film_sight(empire, world, here)
        why = texts.t("kit.films_full", count=spec["most"]) if len(k.get("films") or ()) >= spec["most"] else "" if name else texts.t("kit.film_where")
        return {"do": "film", "ok": not why, "why": why, "culture": spec["film_culture"], "gold": spec["film_gold"]}
    return None


def houses_open(empire):
    """Germany: may its merchants open trading houses yet?"""
    spec = has(empire, "hanse_merchant")
    return bool(spec) and (not spec.get("tech") or spec["tech"] in empire["techs"]["researched"])


def _house_city(empire, unit):
    """The city a trading house would serve: the one that trained the merchant, or the
    nearest without one."""
    houses = (empire.get("kit") or {}).get("houses") or {}
    free = [c for c in empire["cities"] if c["id"] not in houses]
    if len(houses) >= has(empire, "hanse_merchant").get("most", 99):
        return None
    return min(free, key=lambda c: (c["id"] != unit.get("home"), mapgen.distance((c["q"], c["r"]), (unit["q"], unit["r"])), c["id"]), default=None)


def _near_city(empire, unit):
    return min(empire["cities"], key=lambda c: (mapgen.distance((c["q"], c["r"]), (unit["q"], unit["r"])), c["id"]))


def use_unit(empire, unit_id, world=None):
    """Do what unit_option offers. (ok, message)"""
    S = _state()
    unit = S.find_unit(empire, unit_id)
    opt = unit_option(empire, unit, world) if unit else None
    if not opt:
        return False, texts.t("unit.gone")
    if not opt["ok"]:
        return False, opt["why"]
    k, here = kit(empire), mapgen.key(unit["q"], unit["r"])
    if opt["do"] == "wall":
        city, path = wall_route(empire, world, unit)
        unit["wall"], unit["goal"], unit["auto"] = path, list(mapgen.unkey(path[0])), False
        more = S.advance_units(empire, world, only=unit_id)
        return True, " ".join([texts.t("kit.wall_begun", city=city["name"])] + more)
    if opt["do"] in ("haiku", "film"):
        if opt["do"] == "haiku":
            k.setdefault("haiku", []).append(haiku_places(empire, world, here)[0])
            msg = S.make_work(empire, _near_city(empire, unit), "writing", free=True)
        else:
            k.setdefault("films", []).append(film_sight(empire, world, here))
            msg = texts.t("kit.film_done", culture=opt["culture"], gold=opt["gold"])
        unit["charges"] = unit.get("charges", 1) - 1
        if unit["charges"] <= 0:
            empire["units"].remove(unit)
            msg += " " + texts.t("envoy.finished")
        return True, msg
    if opt["do"] == "trade_house":
        k.setdefault("houses", {})[_house_city(empire, unit)["id"]] = mapgen.key(unit["q"], unit["r"])
        msg = texts.t("kit.house_open", city=opt["city"], gold=opt["gold"])
    elif opt["do"] == "paint":
        msg = S.make_work(empire, empire["cities"][0], "art", free=True)
    else:
        k.setdefault("scholars", []).append(_own_city_at(empire, unit)["id"])
        msg = texts.t("kit.scholar_settled", city=opt["city"], science=opt["science"])
    empire["units"].remove(unit)
    return True, msg


def mission_extra(empire, world, unit, extra):
    """What a mission brings as well: Italy's Polymath, Turkey's Karagöz Player. Returns messages."""
    S = _state()
    unit["spent"] = True
    show = has(empire, "karagoz_player")
    if show:
        n = kit(empire)["shows"] = kit(empire).get("shows", 0) + 1
        _earn(empire, "culture", show["show_culture"])
        out = [texts.t("kit.show", culture=show["show_culture"])]
        return out + [S.make_work(empire, _near_city(empire, unit), "writing", free=True)] if n % show["shows"] == 0 else out
    gives = has(empire, "polymath").get("extra")
    if not gives:
        return []
    extra = extra if extra in gives else "renown"
    city = next((c for c in empire["cities"] if c["id"] == unit.get("home")), empire["cities"][0])
    return [texts.t("kit.polymath_" + extra, amount=gives[extra], city=city["name"])] + _earn(empire, extra, gives[extra], world, city)


# -- powers -----------------------------------------------------------------------

def saga(empire):
    """Norway: every third pillage is written down. Returns a message or ""."""
    spec, n = has(empire, "sagas"), int(empire.get("pillages_done") or 0)
    if not spec or n % spec["every"] or n <= kit(empire).get("saga_at", 0):
        return ""
    kit(empire)["saga_at"] = n
    return _state().make_work(empire, empire["cities"][0], "writing", free=True)


def work_gold(empire, kind, city):
    """Italy: a Work's price in gold, or None."""
    spec = has(empire, "medici_bank")
    return int(_state().work_cost(empire, kind, city) * spec["gold_per_culture"]) if spec else None


def _pick(empire, name, value):
    """A choice that holds until it's changed, once a day at most."""
    rec = kit(empire).get(name) or {}
    if rec.get("pick") and rec["pick"] != value and rec.get("day") == _day(empire):
        return False, texts.t("kit.tomorrow")
    if rec.get("pick") != value:
        kit(empire)[name] = {"pick": value, "day": _day(empire)}
    return True, ""


def pick_palace(empire, value):
    if not has(empire, "grand_palais") or value not in rules.PALACE_PICKS:
        return False, texts.t("build.unknown")
    return _pick(empire, "palace", value)


def star_choices(empire, world):
    """Resources a Star Tower could look for: {kind: worked tiles of yours that have it}."""
    out = {}
    for t in world["tiles"].values():
        if t.get("resource"):
            out.setdefault(t["resource"], 0)
    for c in empire["cities"]:
        for k in c.get("worked") or ():
            res = (world["tiles"].get(k) or {}).get("resource")
            if res:
                out[res] += 1
    return out


def pick_star(empire, world, value):
    spec = has(empire, "star_tower")
    if not spec or value not in star_choices(empire, world):
        return False, texts.t("build.unknown")
    if not any("observatory" in (c.get("buildings") or ()) for c in empire["cities"]):
        return False, texts.t("kit.needs_tower")
    ok, why = _pick(empire, "star", value)
    if not ok:
        return ok, why
    S = _state()
    explored = S._explored(empire)
    for t in world["tiles"].values():
        if t.get("resource") == value:
            S._reveal_into(explored, t["q"], t["r"], spec["around"])
    empire["explored"] = sorted(k for k in explored if k in world["tiles"])
    _meet(empire, explored)
    return True, " ".join([texts.t("kit.star", resource=texts.small(value))] + S.discover_natural_wonders(empire, world))


# Morocco's Souk. What a point of each is worth in gold, for a fair price to better.
_WORTH = {"gold": 1.0, "prod": 2.0, "science": 3.0, "culture": 3.0}
_DEALS = (("gold", "prod"), ("gold", "culture"), ("gold", "science"), ("culture", "gold"))


def souk_offers(empire):
    """Today's traders: [{"i", "give", "pay", "get", "gain", "city", "haggled", "gone"}]."""
    spec = has(empire, "souk")
    if not spec or not empire.get("cities"):
        return []
    day, k = _day(empire), empire.get("kit") or {}
    met = k.get("souk") or {}
    met = met if met.get("day") == day else {}
    more = k.get("traders") or {}
    out = []
    for i in range(1 + (more.get("n", 0) if more.get("day") == day else 0)):
        rng = _rng(empire, "souk", day, i)
        give, get = rng.choice(_DEALS)
        size = (40 + 10 * len(empire["cities"])) * rng.uniform(0.8, 1.2)
        pay = max(5, 5 * int(round(size / _WORTH[give] / 5)))
        gain = pay * _WORTH[give] * 1.5 / _WORTH[get]
        haggled = i in (met.get("haggled") or ())
        gain *= 1.0 + (spec["more"] if haggled else 0)
        city = rng.choice(sorted(empire["cities"], key=lambda c: c["id"])[:12])
        out.append({"i": i, "give": give, "pay": pay, "get": get, "gain": int(round(gain)),
                    "city": city["name"], "cityId": city["id"], "haggled": haggled, "gone": i in (met.get("gone") or ()),
                    "could": int(round(gain * (1 if haggled else 1 + spec["more"])))})
    return out


def souk(empire, world, i, haggle=False):
    offer = next((o for o in souk_offers(empire) if o["i"] == i and not o["gone"]), None)
    if not offer:
        return False, texts.t("kit.trader_gone")
    k, day, spec = kit(empire), _day(empire), has(empire, "souk")
    if (k.get("souk") or {}).get("day") != day:
        k["souk"] = {"day": day, "haggled": [], "gone": []}
    if haggle:
        if offer["haggled"]:
            return False, texts.t("kit.haggled_already")
        if _rng(empire, "haggle", day, i).random() < spec["haggle"]:
            k["souk"]["haggled"].append(i)
            return True, texts.t("kit.haggle_won")
        k["souk"]["gone"].append(i)
        return True, texts.t("kit.haggle_lost")
    have = empire["resources"].get(offer["give"], 0.0)
    if have < offer["pay"]:
        return False, texts.t("kit.too_little_" + offer["give"], need=offer["pay"], have=int(have))
    empire["resources"][offer["give"]] = have - offer["pay"]
    k["souk"]["gone"].append(i)
    city = next(c for c in empire["cities"] if c["id"] == offer["cityId"])
    more = _earn(empire, offer["get"], offer["gain"], world, city)
    return True, " ".join([texts.t("kit.souk_done")] + more)


def tulip_prices(empire, days=None):
    """The price of a bulb each day so far: the same for a whole game, whoever asks."""
    rng, price, rising, out = random.Random("tulips:%s" % empire.get("eureka_seed")), 10.0, True, [10]
    for _ in range(1, days or _day(empire)):
        if price >= 20 and rng.random() < 0.35 + 0.03 * (price - 20):
            price *= rng.uniform(0.35, 0.5)            # the fever breaks
            rising = False
        else:
            if rng.random() < 0.3:
                rising = not rising
            price *= rng.uniform(1.1, 1.4) if rising else rng.uniform(0.75, 0.95)
        price = min(40.0, max(4.0, price))
        out.append(int(round(price)))
    return out


def tulip_room(empire, price):
    """How many tulips' gold the treasury still has room for."""
    return int(max(0.0, _state().treasury_limit(empire) - empire["resources"].get("gold", 0.0)) // price)


def tulips(empire, n):
    """Buy n bulbs, or sell -n."""
    spec, k = has(empire, "tulip_market"), kit(empire)
    if not spec or not n:
        return False, texts.t("build.unknown")
    price, held = tulip_prices(empire)[-1], int(k.get("tulips") or 0)
    gold = empire["resources"].get("gold", 0.0)
    if n > 0:
        n = min(n, spec["most"] - held, int(gold // price))
        if n <= 0:
            return False, texts.t("kit.tulips_full" if held >= spec["most"] else "kit.tulips_poor")
        empire["resources"]["gold"] = gold - n * price
        k["tulips"] = held + n
        k["tulips_paid"] = k.get("tulips_paid", 0) + n * price
        return True, texts.t("kit.tulips_bought", count=n, gold=n * price)
    n = min(-n, held, tulip_room(empire, price))
    if n <= 0:
        return False, texts.t("kit.tulips_room" if held else "kit.tulips_none")
    k["tulips_paid"] = k.get("tulips_paid", 0) * (held - n) / float(held)
    k["tulips"] = held - n
    _earn(empire, "gold", n * price)
    return True, texts.t("kit.tulips_sold", count=n, gold=n * price)


def send_fleet(empire, route):
    spec = has(empire, "spice_fleet")
    if not spec or route not in rules.SPICE_VOYAGES:
        return False, texts.t("build.unknown")
    if kit(empire).get("fleet"):
        return False, texts.t("kit.fleet_away")
    if empire["resources"].get("gold", 0.0) < spec["stake"]:
        return False, texts.t("kit.too_little_gold", need=spec["stake"], have=int(empire["resources"].get("gold", 0.0)))
    empire["resources"]["gold"] -= spec["stake"]
    _pay, days, risk = rules.SPICE_VOYAGES[route]
    kit(empire)["fleet"] = {"route": route, "back": _day(empire) + days,
                            "lost": _rng(empire, "fleet", _day(empire)).random() < risk}
    return True, texts.t("kit.fleet_sent", day=_day(empire) + days)


def unload(empire):
    """Gold a fleet brought home, as the treasury has room for it."""
    fleet = (empire.get("kit") or {}).get("fleet") or {}
    if not fleet.get("cargo"):
        return
    S = _state()
    room = max(0.0, S.treasury_limit(empire) - empire["resources"].get("gold", 0.0))
    paid = min(room, fleet["cargo"])
    if paid > 0:
        _earn(empire, "gold", paid)
        fleet["cargo"] -= paid
    if fleet["cargo"] < 1:
        empire["kit"].pop("fleet")


def _store(empire, amount):
    """Production into Peru's Storehouses. Returns how much fitted."""
    spec = has(empire, "storehouses")
    st = kit(empire).setdefault("store", {"share": 10, "amount": 0.0, "sent": 0})
    got = max(0.0, min(amount, spec["limit"] - st["amount"])) if spec else 0.0
    st["amount"] += got
    return got


def put_away(empire, made):
    """Peru: the part of this production that goes to the Storehouses."""
    if made <= 0 or not has(empire, "storehouses"):
        return 0.0
    share = ((empire.get("kit") or {}).get("store") or {}).get("share", 10)
    return _store(empire, made * share / 100.0) if share else 0.0


def set_share(empire, share):
    if not has(empire, "storehouses") or share not in rules.STORE_SHARES:
        return False, texts.t("build.unknown")
    _store(empire, 0)
    kit(empire)["store"]["share"] = share
    return True, ""


def spend_store(empire, world, city):
    if not has(empire, "storehouses") or not city:
        return False, texts.t("build.unknown")
    _store(empire, 0)
    st = kit(empire)["store"]
    if st["sent"] == _day(empire):
        return False, texts.t("kit.sent_today")
    amount = int(st["amount"])
    if amount < 1:
        return False, texts.t("kit.store_empty")
    st["amount"] -= amount
    st["sent"] = _day(empire)
    return True, " ".join([texts.t("kit.store_sent", prod=amount, city=city["name"])] + _earn(empire, "prod", amount, world, city))


def new_day(empire, world):
    """A day has begun. Returns messages."""
    if not empire.get("country_kit"):
        return []
    msgs, k = [], empire.get("kit") or {}
    fleet = k.get("fleet") or {}
    if fleet and "cargo" not in fleet and fleet["back"] <= _day(empire):
        if fleet["lost"]:
            k.pop("fleet")
            msgs.append(texts.t("kit.fleet_lost"))
        else:
            fleet["cargo"] = float(rules.SPICE_VOYAGES[fleet["route"]][0])
            msgs.append(texts.t("kit.fleet_home", gold=int(fleet["cargo"])))
            unload(empire)
    spec = has(empire, "storehouses")
    if spec and k.get("store"):
        k["store"]["amount"] = min(float(spec["limit"]), k["store"]["amount"] * (1.0 + spec["grow"]))
    return msgs


# -- the page ------------------------------------------------------------------------

def act(empire, world, cmd):
    """A button on one of the country's cards. (ok, message)"""
    do = cmd.get("do")
    if do == "unit":
        return use_unit(empire, cmd.get("unitId"), world)
    if do == "games":
        return hold_games(empire)
    if do == "palace":
        return pick_palace(empire, cmd.get("pick"))
    if do == "star":
        return pick_star(empire, world, cmd.get("pick"))
    if do == "souk":
        return souk(empire, world, int(cmd.get("i") or 0), bool(cmd.get("haggle")))
    if do == "tulips":
        return tulips(empire, int(cmd.get("n") or 0))
    if do == "fleet":
        return send_fleet(empire, cmd.get("route"))
    if do == "share":
        return set_share(empire, int(cmd.get("share") or 0))
    if do == "store":
        return spend_store(empire, world, next((c for c in empire["cities"] if c["id"] == cmd.get("cityId")), None))
    return False, texts.t("build.unknown")


def _power(empire):
    """The country's power for the page: its name and what it does."""
    spec = next(x for x in rules.KITS[empire["country"]] if x["kind"] == "power")
    return {"id": spec["id"], "name": texts.t("special.%s.name" % spec["id"]), "desc": _state().special_words(spec)}


def view(empire, world):
    """What the page shows on the country's cards, or None outside these games."""
    if not empire.get("country_kit") or empire.get("country") not in rules.KITS:
        return None
    k, day = empire.get("kit") or {}, _day(empire)
    out = {"met": len(empire.get("met") or ()), "day": day, "power": _power(empire)}
    if has(empire, "grand_palais"):
        rec = k.get("palace") or {}
        out["palace"] = {"pick": rec.get("pick") or rules.PALACE_PICKS[0], "open": rec.get("day") != day,
                         "picks": list(rules.PALACE_PICKS), "each": has(empire, "grand_palais")["each"],
                         "ready": any("museum" in (c.get("buildings") or ()) for c in empire["cities"])}
    if has(empire, "star_tower") and world:
        rec = k.get("star") or {}
        out["star"] = {"pick": rec.get("pick"), "open": rec.get("day") != day,
                       "choices": star_choices(empire, world),
                       "ready": any("observatory" in (c.get("buildings") or ()) for c in empire["cities"])}
    if has(empire, "souk"):
        out["souk"] = {"offers": souk_offers(empire)}
    if has(empire, "tulip_market"):
        prices = tulip_prices(empire)
        out["tulips"] = {"prices": prices, "room": tulip_room(empire, prices[-1]), "held": int(k.get("tulips") or 0),
                         "paid": round(k.get("tulips_paid") or 0), "most": has(empire, "tulip_market")["most"]}
    if has(empire, "spice_fleet"):
        fleet = k.get("fleet")
        out["fleet"] = {"gold": int(empire["resources"].get("gold", 0)), "stake": has(empire, "spice_fleet")["stake"], "voyages": rules.SPICE_VOYAGES,
                        "away": {"route": fleet["route"], "day": fleet["back"],
                                 "cargo": round(fleet.get("cargo") or 0)} if fleet else None}
    if has(empire, "storehouses"):
        st, spec = k.get("store") or {"share": 10, "amount": 0, "sent": 0}, has(empire, "storehouses")
        out["store"] = {"share": st["share"], "shares": rules.STORE_SHARES, "amount": int(st["amount"]), "limit": spec["limit"],
                        "grow": _pct(spec["grow"]), "open": st["sent"] != day}
    if has(empire, "olympic_games"):
        spec = has(empire, "olympic_games")
        out["games"] = {"stake": spec["stake"], "renown": games_renown(empire), "day": games_open(empire), "open": games_open(empire) <= day,
                        "gold": int(empire["resources"].get("gold", 0))}
    if has(empire, "great_wall"):
        linked, sections = linked_wall(empire)
        whole = wall_whole(empire, linked)
        out["wall"] = {"tiles": list(k.get("wall") or ()), "sections": len(sections), "whole": whole,
                       "culture": len(sections) * has(empire, "great_wall")["section_culture"] * (2 if whole else 1)}
    if has(empire, "haiku_poet"):
        out["haiku"] = list(k.get("haiku") or ())
    if has(empire, "film_crew"):
        out["films"] = {"made": len(k.get("films") or ()), "most": has(empire, "film_crew")["most"]}
    if has(empire, "steam_power"):
        spec = has(empire, "steam_power")
        out["rail"] = {"ready": spec["from"] in empire["techs"]["researched"]}
    out["nile"], out["alone"] = bool(has(empire, "gift_of_the_nile")), bool(has(empire, "siberia"))
    out["soil"], out["double"] = bool(has(empire, "fire_mountains")), doubled(empire)
    if has(empire, "hanseatic_league"):
        out["league"] = has(empire, "hanseatic_league")["league_prod"] * min(out["met"], has(empire, "hanseatic_league")["most"])
    if has(empire, "medici_bank"):
        out["bank"] = {"rate": has(empire, "medici_bank")["gold_per_culture"]}
    return out
