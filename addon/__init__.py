"""Realm Empires -- a several-day, Civ-style strategy game powered by your reviews.

Every honest review builds your empire. Production comes from doing the work,
science from remembering it, food from young cards, gold from clearing your
queue. Yields are normalized to your own review baseline, so the size of your
collection doesn't decide the winner.
"""

import datetime
import json
import os
import pickle
import secrets
import time
import uuid

from aqt import gui_hooks, mw
from aqt.qt import *
from aqt.utils import showInfo, showWarning, openLink
from aqt.webview import AnkiWebView

# The debug tools live in devtools.py, not debug.py: `from aqt.qt import *`
# above also defines a debug() function, and `from . import debug` resolves
# to that existing name instead of importing the module.
from . import advisor, collection_stats, devtools, feedback, hud, lesson, look, mapgen, net, readout, rules, state, texts, updates, yields

ADDON_DIR = os.path.dirname(__file__)
# Your city, the one-player mode, isn't finished: released add-ons come without its files.
if os.path.exists(os.path.join(ADDON_DIR, "city_window.py")):
    from . import city_window
else:
    city_window = None      # not set first: `from . import` would then keep the None
SAVE_NAME = "realm_empires_save.json"

_sync_manager = None
_open_window = None
WINDOW_KEY = "realmEmpiresGeometry"     # in Anki's profile; Anki's "Reset Window Sizes" clears it


# ---------------------------------------------------------------------------
# Config + persistence
# ---------------------------------------------------------------------------

def get_config():
    try:
        return mw.addonManager.getConfig(__name__) or {}
    except Exception:
        return {}


# Debug tools are switched on by an empty file, not an add-on setting, so
# players browsing Tools > Add-ons > Config can't stumble on them. user_files
# survives add-on updates. (REALM_EMPIRES_DEBUG=1 does the same for scripts.)
DEBUG_FLAG = os.path.join(ADDON_DIR, "user_files", "debug_on")


def debug_enabled():
    """On only when user_files/debug_on exists (or REALM_EMPIRES_DEBUG=1)."""
    return os.path.exists(DEBUG_FLAG) or os.environ.get("REALM_EMPIRES_DEBUG") == "1"


def _migrate_debug_setting():
    """Move an old "debug" config entry to the flag file, and drop it from the
    config so the setting no longer shows in the add-on's Config screen."""
    try:
        config = mw.addonManager.getConfig(__name__)
    except Exception:
        return
    if not config or "debug" not in config:
        return
    if config.pop("debug"):
        os.makedirs(os.path.dirname(DEBUG_FLAG), exist_ok=True)
        open(DEBUG_FLAG, "a").close()
    try:
        mw.addonManager.writeConfig(__name__, config)
    except Exception:
        pass


def debug_env():
    """The Anki-side pieces devtools.py needs, handed over so it stays testable."""
    def baseline():
        try:
            return collection_stats.compute_baseline(mw.col)
        except Exception:
            return rules.BASELINE_FLOOR

    def streak():
        try:
            return collection_stats.streak_days(mw.col)
        except Exception:
            return 0

    def reset_world_cache():
        reset_worlds()

    return {
        "get_world": get_world, "begin_empire": begin_empire, "log": log, "texts": texts,
        "track_session": _track_session, "check_eurekas": _check_eurekas,
        "blank_save": blank_save, "reset_world_cache": reset_world_cache,
        "baseline": baseline, "streak": streak,
        "snapshot_dir": os.path.join(ADDON_DIR, "debug_snapshots"),
        "leave_game": leave_game,
        "finish_game": finish_game, "check_victory": check_victory, "standings": standings,
        "fresh_claims": fresh_claims,
        "record_released": record_released,
    }


def chosen_language():
    """The language picked in the game, or "auto" for Anki's own."""
    code = get_config().get("language") or "auto"
    return code if code in texts.LANGS else "auto"


def apply_language():
    """Speak the chosen language everywhere. True if that changed anything."""
    code = chosen_language()
    if code == "auto":
        try:
            import anki.lang
            code = texts.match(anki.lang.current_lang)
        except Exception:
            code = "en"
    return texts.use(code)


def set_language(code):
    """Save a language picked in the game and show it straight away."""
    config = dict(get_config())
    config["language"] = code if code in texts.LANGS else "auto"
    mw.addonManager.writeConfig(__name__, config)
    apply_language()
    push_hud()


def server_url():
    return get_config().get("server_url") or net.DEFAULT_SERVER


def save_path():
    try:
        return os.path.join(mw.pm.profileFolder(), SAVE_NAME)
    except Exception:
        return os.path.join(ADDON_DIR, SAVE_NAME)


def blank_save():
    return {
        "uid": uuid.uuid4().hex,
        "name": "",
        "code": None,
        "seed": None,
        "slot": None,
        "status": "none",       # none | lobby | active | finished
        "public_game": False,
        "target_days": rules.TARGET_GAME_DAYS,
        "empire": None,
        "world_deltas": {},     # qr -> {"owner":..., "improvement":...}
        "rivals": [],
        "claims": {},
        "wonders_taken": {},
        # Rival cities and land as you last saw them (never synced).
        "seen": {"cities": {}, "land": {}},
        "log": [],
        "last_day_key": None,
        # Online games use the match day returned by the server. It is the
        # number of 24-hour periods since the server started the match.
        "server_day_key": None,
        "tutorial_seen": False,
        "news_seen": None,      # the newest version whose What's new page was shown (updates.py)
        # Reviews are scored from the revlog, not from the answer hook, so that
        # studying on a phone or on AnkiWeb counts once it syncs.
        "game_start_ms": 0,
        "processed_ids": [],
        "counted_cards": {},    # revlog id -> card id for scored reviews (to spot undos)
        "undo_credits": {},     # card id -> revlog id of an undone review
        # Fixed when the game is created and shared by the server, so every
        # player regenerates exactly the same map. None means an older game on
        # the original 24x16 map.
        "max_players": None,
        "map_w": None,
        "map_h": None,
        # Victory targets, fixed when the game is made. None means that victory
        # isn't used (games made before Renown and Frontier existed).
        "win_culture": None,
        "win_tiles": None,
        "wonder_sites": False,  # wonders are built on a tile near the city (games made from 0.6.0)
        "science_victory": False,  # fixed by the server; 0.9+ games replace Wonder Victory
        "unique_wonders": False,   # 0.10+ games: first player to finish owns each wonder
        "spatial_buildings": False, # 0.11+ games: buildings occupy map tiles
        "expanded_biomes": False,   # 0.11+ maps add marsh, savanna and badlands
        "varied_terrain": False,    # 0.36+ maps: highland, alpine tundra, varied tile yields
        "resource_rarity": False,   # 0.38+ maps: gems turn up a third as often
        "border_rivers": False,     # 0.57+ maps: rivers run along the sides of tiles
        "more_wonders": False,      # 0.58+ maps: more kinds of natural wonder
        "wonder_ground": False,     # 0.66+ games: land that suits each natural wonder (rules.WONDER_GROUND)
        "new_lands": False,         # 0.64+ games: seas and islands, quick units, sailing, floods
        "wonder_land": False,       # 0.64+ games: most natural wonders pay the land beside them
        "wonder_craft": False,      # 0.69+ games: many pay for what you build beside them (rules.WONDER_CRAFT)
        "country_craft": False,     # 0.69+ games: each country has something of its own (rules.SPECIALS)
        "country_kit": False,       # 0.70+ games: each has three things (rules.KITS)
        "long_pace": False,         # 0.71+ games: medium and long games last longer (rules.LONG_TECH_STEP_071)
        "start_countries": None,    # 0.70+ games: the country in each seat, whose land suits it (homelands)
        "country": None,            # ...and the one you play
        "more_resources": False,    # 0.59+ maps: dates, furs, sheep, horses, pearls and oases
        "sustainable_frontier": False, # 0.13+ Frontier needs today's review upkeep covered
        "province_frontier": False,    # 0.15+ Frontier uses three city provinces
        "paired_provinces": False,      # 0.16+ two settlements per province
        "province_objectives": False,   # 0.17+ one local task per paired province
        "territory_frontier": False,    # 0.18+ Frontier returns to territorial control
        "survey_branch": False,         # 0.19+ Survey Office has its own research branch
        "survey_before_carto": False,   # 0.20+ Surveying leads into Cartography
        "tangible_eurekas": False,      # 0.21+ concrete in-game Eureka goals
        "challenging_eurekas": False,   # 0.22+ harder mid/late Eureka goals
        "random_eurekas": False,        # 0.23+ match-wide Eureka options
        "full_eureka_pools": False,     # 0.24+ every tech has two possible goals
        "tiered_eurekas": False,        # 0.37+ harder goals, scaled to the tech's depth
        "gold_land": False,             # 0.39+ land costs gold; Mints turn culture into gold
        "tile_production": False,       # 0.40+ food and production come from worked tiles (no Focus)
        "improvement_upgrades": False,  # 0.41+ Hydraulics: Builders upgrade improvements
        "city_projects": False,         # 0.41+ Scholarships/Festival; conversions need techs
        "volcanoes": 0,                 # volcano level: 1 in 0.42 games, 2 (one more) in 0.43+, 3 (ash ring) in 0.48+
        "prod_par": False,              # 0.44+ production at par with food and gold; costs to match
        "no_peak_sites": False,         # 0.45+ no buildings or wonders on mountains or volcanoes
        "dear_techs": False,            # 0.45+ deeper technologies cost more
        "trial_phases": False,          # 0.46+ Trial phases; Watchtowers catch Spies
        "pillage": False,               # 0.47+ Warriors pillage; fortify any tile; repairs cost a charge
        "works": False,                 # 0.49+ culture buys Works; Renown comes from them
        "capital_boost": False,         # 0.50+ the capital's Palace (+production every payout)
        "wheel_steps": False,           # 0.51+ The Wheel speeds up unit steps only, not tile payouts
        "rules_052": False,             # 0.52+ Counterintelligence and Music Theory techs; wonders cost a round 5
        "half_past_day": False,         # food, gold and science halve past your usual day too (every game from 0.54.2)
        "paced_lengths": False,         # 0.55.4+ medium and long games are won later (rules.length_pace)
        "foxglove_few": False,           # a running game whose Foxglove was thinned out (server FOXGLOVE_FEW)
        "foxglove_spread": False,        # 0.68+: Foxglove falls anywhere; without it, two by every start (mapgen._place_foxglove)
        "trial_unlocks": False,          # 0.68+: the Trial opens early and its phases unlock things (state.trial_unlocks)
        "double_science": False,         # 0.66+: every science amount and price is doubled (state.science_unit)
        "cheap_works": False,            # 0.63+: Angkor Wat makes Works cheaper (it paid for your streak)
        "science_rework": False,         # 0.56.24+: science buildings make 25% more, the Trial costs 25% more
        "level_pace": 1.0,              # 0.55.4+: and later against Easy computer players (rules.level_pace)
        "spy_missions": False,          # 0.56+: Spies go on missions; Intelligence Bureaus catch them
        # Pillages not repaired yet, as the server lists them: [{"id", "key", "by", "to"}].
        "pillages": [],
        # Tiles our Warriors pillaged that the server hasn't confirmed: token -> request.
        "pending_pillages": {},
        "espionage": False,             # 0.35+ Espionage and the Covert Operation
        "frontier_holds": {},
        # Spies sent this session that the server hasn't confirmed: uid -> name,
        # so a refused operation can hand the spy back.
        "pending_spies": {},
        # Tiles bought with culture that the server hasn't confirmed yet, so they
        # can be refunded if someone else got there first.
        "pending_tiles": {},
        "released_tiles": [],   # land lost to upkeep that the server hasn't dropped yet
        "fresh_claims": [],     # tiles that changed hands too recently to take
        "claim_times": {},      # sandbox only: game day each tile last changed hands
        "villages_taken": {},   # village tile -> uid of whoever got there first (from the server)
        "pending_villages": {}, # villages our units reached that the server hasn't settled: key -> unit id
    }


def load_save():
    path = save_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            merged = blank_save()
            merged.update(data)
            state.migrate_empire(merged.get("empire"))
            if merged.get("practice_game"):
                state.migrate_empire(merged["practice_game"].get("empire"))
            devtools.upgrade_practice(merged)
            devtools.upgrade_practice(merged.get("practice_game"))
            return merged
        except Exception:
            print("Realm Empires: save was unreadable, starting fresh")
            feedback.print_error()
    return blank_save()


PURCHASES = "realm_empires_purchases"       # in the collection, so Anki's own sync carries it


def purchase_ids(add=()):
    """The random ids this player's purchases were made with. Kept in the Anki collection,
    so they follow it to every computer it syncs to, and in the save too: if two computers
    each bought something before a sync, the collection keeps only one side's."""
    data, synced = real_data(), []
    try:
        synced = mw.col.get_config(PURCHASES, None) or []
    except Exception:                        # no collection open right now
        pass
    kept = data.get("purchases") or []
    ids = list(dict.fromkeys(w for w in [*synced, *kept, *add] if isinstance(w, str)))
    if ids != kept:
        data["purchases"] = ids
        flush()
    if ids != synced:
        try:
            mw.col.set_config(PURCHASES, ids)
        except Exception:
            pass
    return ids


def write_save(data):
    path = save_path()
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
    except Exception:
        print("Realm Empires: could not write save")
        feedback.print_error()


_save_cache = None


def real_data():
    """Your real game (online, or a debug sandbox): what reviews, syncing and
    the review-screen readout always work on, even while you practise."""
    global _save_cache
    if _save_cache is None:
        _save_cache = load_save()
        if not _save_cache.get("key"):          # a save from before keys, or a new one
            _save_cache["key"] = secrets.token_hex(32)
            flush()
    return _save_cache


def _key_refused():
    """The server knows this player by another key (an old copy of the save, say)."""
    real_data()["key_refused"] = True


net.player_key = lambda: (_save_cache or {}).get("key")
net.key_refused = _key_refused


def _start_afresh(data):
    """Refused, and in no game: carry on as a new player. Purchases follow the collection."""
    if data.pop("key_refused", None) and not data.get("code"):
        data["uid"], data["key"] = uuid.uuid4().hex, secrets.token_hex(32)
        flush()


def save_data():
    """The game the window shows: a practice game while one is open (kept inside
    the real save, so the real game carries on untouched), else your real game."""
    data = real_data()
    return data.get("practice_game") or data


def practicing():
    return bool(real_data().get("practice_game"))


def flush():
    if _save_cache is not None:
        write_save(_save_cache)


# ---------------------------------------------------------------------------
# World reconstruction
# ---------------------------------------------------------------------------

_world_cache = {}   # (seed, size, flags, sandbox) -> map; at most a real game's and a practice one's


def reset_worlds():
    _world_cache.clear()


_held = None        # (save, map) while one state is put together: nothing changes in between


def get_world(data=None):
    """Rebuild the map from its seed, then re-apply persisted tile changes."""
    data = data or save_data()
    if _held is not None and _held[0] is data:
        return _held[1]
    seed = data.get("seed")
    if seed is None:
        return None
    size = map_params(data)
    expanded = bool(data.get("expanded_biomes"))
    varied = bool(data.get("varied_terrain"))
    rarity = bool(data.get("resource_rarity"))
    volcanoes = int(data.get("volcanoes") or 0)
    borders = bool(data.get("border_rivers"))
    more = bool(data.get("more_wonders"))
    stock = bool(data.get("more_resources"))
    nature = bool(data.get("wonder_land"))
    craft = bool(data.get("wonder_craft"))
    lands = bool(data.get("new_lands"))
    ground = bool(data.get("wonder_ground"))
    glove = data.get("trial_unlocks") and (
        True if data.get("foxglove_spread") else "few" if data.get("foxglove_few") else "near") or False
    key = (seed, size, expanded, varied, rarity, volcanoes, borders, more, stock, nature, craft, lands, ground, glove, bool(data.get("sandbox")), tuple(data.get("start_countries") or ()))
    world = _world_cache.get(key)
    if world is None:
        if len(_world_cache) >= 3:
            _world_cache.clear()
        width, height, players = size
        world = _world_cache[key] = mapgen.generate(seed, width, height, players=players,
                                                    expanded_biomes=expanded, varied_terrain=varied,
                                                    resource_rarity=rarity, volcanoes=volcanoes,
                                                    border_rivers=borders, more_wonders=more,
                                                    more_resources=stock, wonder_land=nature, wonder_craft=craft,
                                                    new_lands=lands, wonder_ground=ground,
                                                    foxglove=glove, countries=tuple(data.get("start_countries") or ()) or None)
    for qr, delta in (data.get("world_deltas") or {}).items():
        tile = world["tiles"].get(qr)
        if tile:
            tile.update({k: v for k, v in delta.items() if k != "improvement"})
    # Farms, mines and chopped forests: ours and everyone else's.
    state.apply_tile_changes(world, [data.get("empire")] + list(data.get("rivals") or []))
    # Land around a volcano that has erupted, unless someone has repaired it.
    state.apply_eruptions(world, (data.get("empire") or {}).get("day", 1), data.get("target_days"),
                          [data.get("empire")] + list(data.get("rivals") or []),
                          paced=bool(data.get("paced_lengths")))
    state.apply_floods(world, (data.get("empire") or {}).get("day", 1), data.get("target_days"), data.get("empire"))
    # Pillaged land, until its owner's Builder repairs it (0.47+).
    if data.get("pillage") or data.get("pillages"):
        state.apply_pillages(world, data.get("pillages"), (data.get("empire") or {}).get("mended"),
                             [r["key"] for r in (data.get("pending_pillages") or {}).values()])
    _apply_rival_claims(data, world)
    # Villages anyone has already reached are gone.
    state.take_villages(data.get("empire") or {}, world,
                        list(data.get("villages_taken") or {}) + list(data.get("pending_villages") or {}))
    # Open land next to anyone's outpost can only be claimed by that player.
    me = data.get("uid")
    players = [{"uid": p["uid"], "outposts": p.get("outposts")}
               for p in data.get("rivals") or [] if p["uid"] != me]
    players.append({"uid": me, "outposts": (data.get("empire") or {}).get("outposts")})
    state.mark_outposts(world, players)
    return world


def _apply_rival_claims(data, world):
    """Mark land other players own, so you can't settle, claim or work it.

    Claims from the server used to be stored and drawn but never applied, so
    locally you could found a city on a rival's land.
    """
    me = data.get("uid")
    claims = data.get("claims") or {}
    my_cities = {mapgen.key(c["q"], c["r"])
                 for c in ((data.get("empire") or {}).get("cities") or [])}
    # A tile you just bought stays yours until the server answers.
    my_cities |= set(data.get("pending_tiles") or {})
    for k, t in world["tiles"].items():
        owner = t.get("owner")
        if owner and owner != me and claims.get(k) != owner:
            t["owner"] = None          # a rival's claim that no longer exists
    for k, uid in claims.items():
        t = world["tiles"].get(k)
        # The server decides who claimed a tile first, so its answer wins --
        # except under one of your own cities, which is never taken away.
        if t is not None and uid != me and k not in my_cities:
            t["owner"] = uid


def map_params(data):
    """(width, height, players) to regenerate this game's map with.

    Games created before maps scaled keep their original 24x16 map and the old
    way of counting players, so their terrain and start positions never shift.
    """
    if data.get("map_w") and data.get("map_h"):
        return (int(data["map_w"]), int(data["map_h"]),
                int(data.get("max_players") or 2))
    return (mapgen.DEFAULT_W, mapgen.DEFAULT_H,
            max(2, len(data.get("rivals") or []) or 2))


def record_world_deltas(data, world):
    """Persist only the tiles that differ from a freshly generated map."""
    deltas = {}
    me = data.get("uid")
    for qr, tile in world["tiles"].items():
        # Rival ownership comes from claims each time; only persist our own land.
        # (Improvements live in the empire and are re-applied by get_world.)
        if tile.get("owner") == me:
            deltas[qr] = {"owner": me}
    data["world_deltas"] = deltas


def log(data, message):
    if not message:
        return
    entries = data.setdefault("log", [])
    entries.append({"t": int(time.time()), "m": message})
    del entries[:-200]


def log_all(data, messages):
    for m in messages or []:
        log(data, m)


# ---------------------------------------------------------------------------
# Day rollover
# ---------------------------------------------------------------------------

def day_key():
    """Identifies the current Anki day, so rollover follows the user's cutoff."""
    try:
        return int(mw.col.sched.day_cutoff)
    except Exception:
        return int(time.time() // 86400)


def record_original_wonders(data):
    """Note wonders this player finished before anyone else, so the bonus is theirs.

    The server has the final say for online games (first to report wins); this
    keeps a sandbox, or an online game between syncs, consistent in the meantime.
    """
    empire = data.get("empire") or {}
    taken = data.setdefault("wonders_taken", {})
    for w in empire.get("wonders", []):
        taken.setdefault(w, data.get("uid"))
    empire["rival_wonders"] = sorted(w for w, uid in taken.items() if uid != data.get("uid"))


def reconcile_unique_wonders(data, empire):
    """Honor the server's first finisher and refund simultaneous losers."""
    if not empire or not data.get("unique_wonders"):
        return []
    mine = data.get("uid")
    lost = {w for w, owner in (data.get("wonders_taken") or {}).items()
            if owner and owner != mine}
    if not lost:
        return []
    cities = empire.get("cities") or []
    by_id = {c.get("id"): c for c in cities}
    origins = empire.setdefault("wonder_origins", {})
    costs = empire.setdefault("wonder_costs", {})
    refunds = {}

    for wid in list(empire.get("wonders") or []):
        if wid not in lost:
            continue
        empire["wonders"].remove(wid)
        city = by_id.get(origins.pop(wid, None)) or (cities[0] if cities else None)
        if city:
            refunds[city["id"]] = refunds.get(city["id"], 0.0) + costs.pop(
                wid, state.item_cost(empire, "wonder", wid) or 0.0)
    tiles = empire.get("wonder_tiles") or {}
    empire["wonder_tiles"] = {k: w for k, w in tiles.items() if w not in lost}

    for city in cities:
        kept = []
        for q in city.get("queue") or []:
            if q.get("kind") == "wonder" and q.get("id") in lost:
                refunds[city["id"]] = refunds.get(city["id"], 0.0) + \
                    float(q.get("progress") or 0.0) * rules.WONDER_RACE_REFUND
            else:
                kept.append(q)
        city["queue"] = kept
        for key, progress in list((city.get("shelved") or {}).items()):
            kind, wid = key.split(":", 1)
            if kind == "wonder" and wid in lost:
                refunds[city["id"]] = refunds.get(city["id"], 0.0) + \
                    float(progress or 0.0) * rules.WONDER_RACE_REFUND
                del city["shelved"][key]

    messages = []
    for city_id, amount in refunds.items():
        city = by_id.get(city_id)
        if city and amount > 0:
            city["prod_stored"] = city.get("prod_stored", 0.0) + amount
            messages.append(texts.t("build.wonder_race_refund", city=city["name"],
                                    production=round(amount)))
    return messages


def victory_targets(data):
    """What each victory needs in this game. Renown and Frontier are None in
    games made before they existed, which leaves those victories out."""
    first = "science" if data.get("science_victory") else "wonders"
    frontier = rules.PROVINCES_TO_WIN if data.get("province_frontier") else data.get("win_tiles")
    return {first: 1 if first == "science" else rules.WONDER_VICTORY_COUNT,
            "renown": data.get("win_culture"), "frontier": frontier}


def trial_view(empire):
    """0.68+ games: the trial's three phases for the strip on the tech tree."""
    if not state.trial_unlocks(empire):
        return {}
    done, entry = state.trial_done(empire), state.trial_entry(empire)
    phases = []
    for n in range(1, rules.TRIAL_PHASES + 1):
        now = n == done + 1
        phases.append({
            "cost": round(state.trial_phase_cost(empire, n)),
            "progress": round(float((empire.get("trial") or {}).get("progress") or 0.0)) if now else 0,
            "day": (empire.get("trial_days") or {}).get(str(n)),
            "need": state.trial_need(empire) if now else state.trial_need(empire, n) if n == rules.TRIAL_PHASES else [],
        })
    return {"unlocks": True, "done": rules.TRIAL_PHASES if empire.get("mission_complete") else done,
            "pick": state.trial_pick(empire) or "", "open": entry is not None, "phases": phases}


def trial_display(empire, given):
    """0.68+ games: Foxglove and the Apothecary at the science they pay here."""
    unit = state.science_unit(empire)
    res, imps = dict(given["resources"]), dict(given["improvements"])
    glove, shop = res[rules.TRIAL_RESOURCE], imps["apothecary"]
    res[rules.TRIAL_RESOURCE] = dict(glove, science=_whole_num(glove["science"] * unit))
    imps["apothecary"] = dict(shop, science=_whole_num(shop["science"] * unit))
    return {"resources": res, "improvements": imps, "stationScience": _whole_num(rules.STATION_SCIENCE * unit),
            "trialOpenTech": rules.TRIAL_OPEN_TECH}


def _whole_num(x):
    """5.0 -> 5, 2.5 -> 2.5."""
    return int(x) if float(x).is_integer() else round(x, 1)


def _with_extra(empire, kind, iid, desc):
    """The usual description, and what this country's own version does on top (rules.SPECIALS)."""
    more = state.special_words(state.special_item(empire, kind, iid), "extra")
    stop = "。" if texts.language() == "zh" else ". "
    return (desc.rstrip(".。") + stop + more) if more and desc else more or desc


def building_desc(empire, iid):
    """A building's description as it works in this game."""
    return _with_extra(empire, "building", iid, _building_desc(empire, iid))


def _building_desc(empire, iid):
    spec = rules.BUILDINGS[iid]
    if empire and iid in ("observatory", "research_lab"):
        return city_science_desc(empire, iid)
    if empire and state.library_growth(empire):
        if iid == "library":
            return library_desc(empire)
        if iid == "hospital":
            return hospital_desc(empire)
    if empire and empire.get("prod_par"):
        unit = state.prod_unit(empire)
        rate = state.building_culture_rate(empire, iid)
        if rate:
            # The same culture for half the production: twice the share of it.
            pct = int(round(rate * 100 / unit))
            if iid in ("archive", "museum", "opera_house"):
                eff = spec.get("effect") or {}
                return texts.t("building." + iid, culture_rate_pct=pct,
                               writing_slots=int(eff.get("writing_slots", 0)), art_slots=int(eff.get("art_slots", 0)))
            if state.works_game(empire) and iid in ("monument", "amphitheater", "hall_of_records"):
                return texts.t("building.culture_049", culture_rate_pct=pct)
            return texts.t("building." + iid, culture_rate_pct=pct)
        if iid == "bank":
            return texts.t("building.bank", treasury=int(rules.BANK_TREASURY_BONUS * rules.BANK_TREASURY_MULT_PAR))
        if iid == "stock_exchange":
            return texts.t("building.stock_exchange",
                           treasury=int(rules.STOCK_TREASURY_BONUS * rules.BANK_TREASURY_MULT_PAR),
                           interest=round(rules.STOCK_INTEREST * 100, 1))
        if iid == "watchtower":
            return texts.t("building.watchtower", radius=state.watchtower_radius(empire),
                           pct=int(round(rules.WATCHTOWER_UPKEEP_DISCOUNT * 100)))
        if iid == "mint":
            return texts.t("building.mint", culture_to_gold=rules.MINT_CULTURE_PER_DAY,
                           gold=_whole_num(state.mint_rate(empire)))
    return spec.get("desc", "")


def wonder_desc(empire, iid):
    """A wonder's description as it works in this game."""
    if state.dear_techs(empire) and iid == "oracle_of_recall":
        bonus = rules.WONDERS[iid]["effect"]["eureka_bonus"]
        return texts.t("wonder.oracle_of_recall_045", base=int(round(rules.EUREKA_DISCOUNT_045 * 100)),
                       pct=int(round((rules.EUREKA_DISCOUNT_045 + bonus) * 100)))
    if iid == "helix_institute" and empire and empire.get("prod_par"):
        return texts.t("wonder.helix_institute_10", rate=_whole_num(rules.HELIX_CULTURE_TO_SCI / state.science_unit(empire)),
                       science=sci_tenth(empire, rules.WONDERS[iid]["effect"]["science_per_correct"]))
    if state.cheap_works(empire) and iid == "the_metronome":
        return texts.t("wonder.the_metronome_063", pct=int(round(rules.WONDERS[iid]["effect"]["works_discount"] * 100)))
    if state.works_game(empire) and iid == "grand_forum":
        # 0.49+: renown_mult raises what Works earn, not culture (state.culture_mult).
        return texts.t("wonder.grand_forum_049",
                       pct=int(round(rules.WONDERS[iid]["effect"]["renown_mult"] * 100)))
    if empire and empire.get("prod_par") and iid == "pyramid_of_retention":
        fx = rules.WONDERS[iid]["effect"]
        return texts.t("wonder.pyramid_of_retention_par", pct=int(round(fx["settler_discount"] * 100)))
    return rules.WONDERS[iid].get("desc", "")


def prod_par_display(empire, buildings, techs):
    """prod_par games (0.44+): descriptions in its production (see state.prod_unit)."""
    if not (empire and empire.get("prod_par")):
        return {}
    buildings = {k: dict(spec, desc=building_desc(empire, k),
                         placement_desc=state.building_placement_desc(k, empire))
                 for k, spec in buildings.items()}
    wonders = {k: dict(spec, desc=wonder_desc(empire, k), placement_desc=state.wonder_placement_desc(k, empire))
               for k, spec in rules.WONDERS.items()}
    if state.cheap_works(empire):
        wonders["the_metronome"]["short"] = texts.t("short.the_metronome_063")
    techs = dict(techs)
    if "mining" in techs:
        bonus = _whole_num(rules.TECHS["mining"]["effect"]["chop_bonus"] * state.prod_unit(empire))
        techs["mining"] = dict(techs["mining"], desc=texts.t("techbonus.mining", chop_bonus=bonus),
                               short=texts.t("techshort.mining", chop_bonus=bonus))
    if state.wheel_steps(empire) and "the_wheel" in techs:
        pct = int(round(rules.TECHS["the_wheel"]["effect"]["move_speed"] * 100))
        techs["the_wheel"] = dict(techs["the_wheel"], desc=texts.t("techbonus.the_wheel_051", move_speed_pct=pct),
                                  short=texts.t("techshort.the_wheel_051", move_speed_pct=pct))
    if state.works_game(empire) and "heritage" in techs:
        techs["heritage"] = dict(techs["heritage"], desc=texts.t("techbonus.heritage_049"),
                                 short=texts.t("techshort.heritage_049"))
    if state.works_game(empire) and "printing_press" in techs:
        pct = int(round(rules.TECHS["printing_press"]["effect"]["renown_mult"] * 100))
        techs["printing_press"] = dict(techs["printing_press"], desc=texts.t(
            "techbonus.printing_press_052" if state.rules_052(empire) else "techbonus.printing_press_049", pct=pct),
            short=texts.t("techshort.printing_press_049", pct=pct))
    # Victory tags as these rules have them (the tech tree and build list show
    # them; computer players read rules.py's own, which stay as they were).
    if "animal_husbandry" in techs:
        bonus = rules.TECHS["animal_husbandry"]["effect"]["improvement_bonus"]
        techs["animal_husbandry"] = dict(techs["animal_husbandry"],
                                         desc=texts.t("techbonus.animal_husbandry_052", improvement_bonus=bonus))
    if state.rules_052(empire):
        for (kind, iid), tech in rules.ITEM_TECHS_052.items():
            if kind == "building" and iid in buildings:
                buildings[iid] = dict(buildings[iid], tech=tech)

    if empire.get("gold_land") and state.works_game(empire):
        for table, fixes in ((buildings, VICTORY_TAGS_049["buildings"]), (techs, VICTORY_TAGS_049["techs"]),
                             (wonders, VICTORY_TAGS_049["wonders"])):
            for k, tags in fixes.items():
                if k in table:
                    table[k] = dict(table[k], victories=tags)
    return {"buildings": buildings, "techs": techs, "wonders": wonders}


# Gold buys land and culture buys Works (0.49+ gold_land games), so culture no
# longer helps Frontier and gold no longer helps Renown. Masonry fortifies
# tiles (Walls are gone in pillage games), and Trade goods make gold for land.
VICTORY_TAGS_049 = {
    "buildings": {"amphitheater": ("renown",)},
    "techs": {"printing_press": ("renown",), "masonry": ("frontier",), "trade": ("frontier",)},
    "wonders": {"big_ben": ("frontier",)},
}


def tile_display(empire, techs):
    """What you see is what you get: in games where tiles pay a multiple of
    their food and production (state.tile_mults, 0.40+), the descriptions of
    improvements, natural wonders, Craftsmanship and Hydraulics state what a
    tile really pays. The page's own tile maths keeps using the raw numbers
    (it applies the same multiples), so only the words change here.
    Returns the rule tables to send instead, or {} for a game paid at 1x."""
    if state.tile_mults(empire) == (1.0, 1.0):
        return {}

    def scaled(ys):
        return state.scaled_yields(empire, ys)

    improvements = {k: dict(state.improvement_spec(empire, k), desc=state.improvement_desc(empire, k))
                    for k in rules.IMPROVEMENTS}
    natural = {
        k: dict(spec, tile_desc=texts.yields_text(scaled(spec.get("tile"))),
                near_desc=texts.yields_text(scaled(spec.get("near"))))
        for k, spec in rules.NATURAL_WONDERS.items()}
    # Craftsmanship (id animal_husbandry; and Zhangjiajie Pillars): +1 on each yield an improvement has.
    bonus = rules.TECHS["animal_husbandry"]["effect"]["improvement_bonus"]
    each = scaled({"food": bonus, "prod": bonus, "gold": bonus})
    husbandry = texts.t("techbonus.improvement_bonus_tiles_052", **each)
    if "crystal_caverns" in natural:
        natural["crystal_caverns"]["desc"] = husbandry
    up = {k: scaled(v) for k, v in rules.IMPROVEMENT_UPGRADES.items()}
    techs = dict(techs)
    if "animal_husbandry" in techs:
        techs["animal_husbandry"] = dict(techs["animal_husbandry"], desc=husbandry,
                                         short=texts.t("techshort.improvement_bonus_tiles", **each))
    # Reviews make no food or production in these games: Agriculture works on
    # the food from tiles, and Sanitation only adds to what reviews still give.
    for tid, keys in (("agriculture", ("techbonus.agriculture_tiles", None)),
                      ("sanitation", ("techbonus.sanitation_tiles", "techshort.sanitation_tiles"))):
        if tid in techs:
            fx = {k + "_pct": int(round(v * 100)) for k, v in (rules.TECHS[tid].get("effect") or {}).items()}
            techs[tid] = dict(techs[tid], desc=texts.t(keys[0], **fx),
                              **({"short": texts.t(keys[1], **fx)} if keys[1] else {}))
    if "hydraulics" in techs:
        techs["hydraulics"] = dict(techs["hydraulics"], desc=texts.t(
            "techbonus.hydraulics_tiles", farm=up["farm"].get("food"), mine=up["mine"].get("prod"),
            camp=up["camp"].get("gold"), food=up["plantation"].get("food"),
            prod=up["plantation"].get("prod"), gold=up["plantation"].get("gold")))
    return {"improvements": improvements, "naturalWonders": natural, "techs": techs}


def spy_project_desc(empire):
    """What training a Spy does in this game."""
    if state.spy_missions(empire):
        return texts.t("project.covert_operation_056")
    if state.walking_spies(empire):
        return texts.t("project.covert_operation_walking")
    return rules.PROJECTS["covert_operation"].get("desc", "")


def unit_desc(empire, uid):
    return _with_extra(empire, "unit", uid, _unit_desc(empire, uid))


def _unit_desc(empire, uid):
    """A unit's description as it works in this game (0.46+ Spies and Warriors,
    0.47+ Warriors that pillage)."""
    spec = rules.UNITS.get(uid) or {}
    if state.pillage_game(empire) and uid == "sentry":
        return texts.t("unitdesc.sentry_047", gold=state.pillage_gold(empire))
    if state.spy_missions(empire) and uid == "spy":
        return texts.t("unitdesc.spy_056")
    if state.trial_phases(empire) and uid in ("spy", "sentry"):
        return texts.t("unitdesc.%s_046" % uid)
    return spec.get("desc", "")


def new_lands_display(empire, given):
    """0.64+ games: what Sailing, Cartography, an Aqueduct and a Scout do there."""
    techs, builds, units = dict(given["techs"]), dict(given["buildings"]), dict(given["units"])
    for t in ("sailing", rules.DEEP_SEA_TECH):
        if t in techs:
            techs[t] = dict(techs[t], desc=texts.t("techbonus.%s_064" % t), short=texts.t("techshort.%s_064" % t))
    if "road_building" in techs:
        techs["road_building"] = dict(techs["road_building"], desc=texts.t("techbonus.road_building_064"))
    if rules.FLOOD_BUILDING in builds:
        b = builds[rules.FLOOD_BUILDING]
        builds[rules.FLOOD_BUILDING] = dict(b, desc=b.get("desc", "") + " " + texts.t("building.aqueduct_064"))
    units["scout"] = dict(units["scout"], desc=_with_extra(empire, "unit", "scout", texts.t(
        "unitdesc.scout", **dict(rules.UNITS["scout"], lifetime_steps=state.unit_lifetime(empire, "scout")))))
    return {"techs": techs, "buildings": builds, "units": units, "floodSoil": rules.FLOOD_SOIL}


def specials_table(kits=True):
    """What each country does its own way, for the page: names and texts by country.
    `kits`: three things for the countries that have them (0.70+ games)."""
    def row(spec):
        return {"id": spec["id"], "kind": spec["kind"], "base": spec.get("base"),
                "name": texts.t("special.%s.name" % spec["id"]), "desc": state.special_words(spec), "from": spec.get("from"),
                "extra": state.special_words(spec, "extra"), "ease": spec.get("ease"), "farmProd": spec.get("farm_prod"),
                "sails": spec["id"] in ("voyageur", "fluyt") or None}
    return {land: {"own": [row(x) for x in (kits and rules.KITS.get(land)) or [spec]],
                   "paid": land in rules.PAID_COUNTRIES} for land, spec in rules.SPECIALS.items()}


def special_display(empire, given):
    """Your country's own building or unit under its own name (rules.SPECIALS). The usual
    name and text stay beside it: other players' are still the usual ones."""
    out = {"specials": specials_table(bool((empire or {}).get("country_kit")))}
    for spec in state.specials(empire):
        if spec["kind"] not in ("building", "unit"):
            continue
        table = spec["kind"] + "s"
        have = out.get(table) or given[table]
        old = have[spec["base"]]
        usual = _building_desc(empire, spec["base"]) if spec["kind"] == "building" else _unit_desc(empire, spec["base"])
        new = dict(old, name=state.item_name(empire, spec["kind"], spec["base"]), usual={"name": old["name"], "desc": usual})
        if spec["kind"] == "building":
            new["placement_desc"] = state.building_placement_desc(spec["base"], empire)
        out[table] = dict(have, **{spec["base"]: new})
    return out


def per_tenth(per_review):
    """A per-review amount as what it makes over 10% of your usual reviews, the
    way the page counts every other yield (that stretch is worth
    DAY_WORK_UNITS * MOVE_TICK_FRACTION reviews of value)."""
    return _whole_num(round(per_review * rules.DAY_WORK_UNITS * rules.MOVE_TICK_FRACTION, 2))


def sci_tenth(empire, per_review):
    """Science a per-review amount makes over 10% of your usual reviews at this
    game's research pace (state.science_speed: faster in short games, slower in
    long ones), so descriptions quote what you actually get."""
    if not empire:
        return per_tenth(per_review)
    return _whole_num(round(per_review * rules.DAY_WORK_UNITS * rules.MOVE_TICK_FRACTION
                            * state.science_speed(empire), 1))


def library_desc(empire=None):
    """The Library's description in games where it grows with its city."""
    return texts.t("building.library_growth", base=sci_tenth(empire, state.library_rates(empire)[0]),
                   per=sci_tenth(empire, state.library_rates(empire)[1]))


def hospital_desc(empire=None):
    return city_science_desc(empire, "hospital")


def city_science_desc(empire, iid):
    """The Observatory's, Hospital's or Research Lab's description: science that
    grows with its city, or, for a Lab in a science_rework game, gold into science."""
    if iid == "research_lab" and state.lab_trades_gold(empire):
        if state.science_unit(empire) > 1:
            return texts.t("building.research_lab_gold_066", gold=rules.LAB_GOLD_PER_DAY, science=state.science_unit(empire),
                           rate=_whole_num(rules.LAB_GOLD_PER_SCIENCE))
        return texts.t("building.research_lab_gold", gold=rules.LAB_GOLD_PER_DAY,
                       rate=_whole_num(rules.LAB_GOLD_PER_SCIENCE))
    base, per = state.city_science_rates(empire, iid)
    two = lambda v: _whole_num(v) if abs(round(v, 1) - v) < 1e-9 else round(v + 1e-9, 2)   # 0.15 stays 0.15
    return texts.t("building." + iid + "_city", base=two(base), per=two(per))


def wonder_craft_display(natural):
    """0.69+ games: many natural wonders pay for what you build beside them
    (rules.WONDER_CRAFT)."""
    out = {}
    for k, v in natural.items():
        spec = rules.WONDER_CRAFT.get(k) or {}
        words = v.get("craft_desc")
        built = "building" in spec or "newcomers" in spec
        out[k] = dict(v, near={}, unit_desc="", land=k in rules.WONDER_CRAFT,
                      desc=words or v.get("land_desc") or v.get("desc"),
                      near_desc=(v.get("craft_near") if words else v.get("land_near")) or "",
                      built=built,           # the note on its tiles isn't about working them
                      how=("building" if "building" in spec else "city" if "newcomers" in spec else
                           "improvement" if "improvement" in spec or set(spec) == {"park"} else
                           "land" if spec else "once" if "reveal" in (rules.WONDER_FOUND.get(k) or {}) else ""))
    return out


def craft_text(tile, building):
    """"Beside Grand Canyon: 50% more science", or None: what a building gains on this tile."""
    if not state.beside_wonder(tile, building):
        return None
    return texts.t("natural.gain", wonder=rules.NATURAL_WONDERS[tile["near_wonder"]]["name"],
                   bonus=texts.t("naturalgain." + building))


def wonder_land_display(natural, lands=False, unit=1, craft=False):
    """0.64+ games: most natural wonders pay the land beside them (rules.WONDER_LAND)."""
    # lands: new_lands maps, where some have more tiles that each pay less.
    natural = {k: dict(v, **(rules.WONDER_ROOM.get(k, {}) if lands else {})) for k, v in natural.items()}
    # unit: double_science games pay whole points of science where others pay half (state.science_unit).
    land = {k: dict(v, give=dict(v["give"], science=v["give"]["science"] * unit)) if "science" in (v.get("give") or {}) else v
            for k, v in (rules.WONDER_CRAFT if craft else rules.WONDER_LAND).items()}
    whole = lambda s: state.land_words(s, {"double_science": unit > 1})
    if craft:
        return {"wonderLand": land,
                "naturalWonders": {k: dict(v, desc=whole(v["desc"]), near_desc=whole(v["near_desc"]))
                                   for k, v in wonder_craft_display(natural).items()}}
    return {"wonderLand": land,
            "naturalWonders": {k: dict(v, desc=whole(v["land_desc"]), near_desc=whole(v["land_near"]), unit_desc="", land=True)
                               if k in rules.WONDER_LAND else dict(v, near={}, near_desc="", unit_desc="")
                               for k, v in natural.items()}}


def science_display(empire, rules_payload):
    """Science amounts in descriptions at this game's research pace, per 10% of
    your reviews (they were per-review figures at full speed)."""
    out = {}
    techs = dict(rules_payload.get("techs") or {})
    if "mathematics" in techs:
        sci = sci_tenth(empire, rules.TECHS["mathematics"]["effect"]["science_per_mature"])
        techs["mathematics"] = dict(techs["mathematics"], desc=texts.t("techbonus.mathematics_sci", science=sci),
                                    short=texts.t("techshort.mathematics_sci", science=sci))
        out["techs"] = techs
    natural = dict(rules_payload.get("naturalWonders") or {})
    if "mount_remembrance" in natural:
        sci = sci_tenth(empire, rules.NATURAL_WONDERS["mount_remembrance"]["effect"]["science_per_mature"])
        natural["mount_remembrance"] = dict(natural["mount_remembrance"],
                                            desc=texts.t("naturalbonus.mount_remembrance_sci", science=sci))
        out["naturalWonders"] = natural
    buildings = dict(rules_payload.get("buildings") or {})
    if "observatory" in buildings:
        buildings["observatory"] = dict(buildings["observatory"], desc=building_desc(empire, "observatory"))
        out["buildings"] = buildings
    return out


def trial_cost_for(data):
    """The Trial's science price for this game: games keep the price of the
    version that made them (server.trial_science_cost says the same)."""
    if data.get("new_lands"):
        return rules.MISSION_SCIENCE_BASE_064
    if data.get("wheel_steps"):
        return rules.MISSION_SCIENCE_BASE_051
    if data.get("prod_par"):
        return rules.MISSION_SCIENCE_BASE_PAR
    if not data.get("resource_rarity"):
        return rules.MISSION_SCIENCE_BASE_BEFORE_038
    if not data.get("gold_land"):
        return rules.MISSION_SCIENCE_BASE_038
    if not data.get("tile_production"):
        return rules.MISSION_SCIENCE_BASE_039
    if not data.get("improvement_upgrades"):
        return rules.MISSION_SCIENCE_BASE_040
    return rules.MISSION_SCIENCE_BASE


def game_went_live(data):
    """A game leaving its lobby: count reviews from now, not from when it was
    created or joined. Reviews done while waiting used to be scored all at once
    when the game started, so a host who studied in the lobby began with a
    grown capital and Eurekas before anyone else had played."""
    if data.get("status") == "lobby":
        data["game_start_ms"] = int(time.time() * 1000)


def align_game_rules(data, empire):
    """After a sync: what the empire fixed at its start from the game's flags
    (the Trial price, a tile_production capital's size) matches the flags the
    server holds. Games made by 0.39-0.40.0 add-ons started without some of
    them (_adopt_game didn't copy gold_land or tile_production)."""
    if not data.get("rivals") and not data.get("code"):
        return
    empire["trial_science_cost"] = trial_cost_for(data)
    cities = empire.get("cities") or []
    if (data.get("tile_production") and not empire.get("start_size_checked")
            and empire.get("day", 1) == 1 and len(cities) == 1
            and cities[0].get("pop", 1) < rules.TILE_CAPITAL_START_POP):
        cities[0]["pop"] = rules.TILE_CAPITAL_START_POP
        world = get_world(data)
        if world:
            state.reassign_worked(empire, world, cities[0])
    if data.get("tile_production"):
        empire["start_size_checked"] = True


def upkeep_target(data):
    target = data.get("win_tiles")
    return (round(target * rules.PAIRED_UPKEEP_TARGET_MULT)
            if target and data.get("paired_provinces") else target)


WIN_LINES = ("science", "wonders", "renown", "frontier")


def finish_game(data, winner_uid, reason):
    if data.get("status") == "finished":
        return
    data["status"] = "finished"
    data["winner"] = winner_uid
    data["win_reason"] = reason
    data.pop("staying", None)
    data.pop("results_seen", None)       # the review readout announces it until you look
    rows = standings(data)
    name = next((r["name"] for r in rows if r["uid"] == winner_uid), texts.x("Someone"))
    if reason in WIN_LINES:
        n = rules.WONDER_VICTORY_COUNT if reason == "wonders" else data.get("win_tiles")
        key = ("game.won_frontier_provinces"
               if reason == "frontier" and data.get("province_frontier") else "game.won_" + reason)
        log(data, texts.t(key, player=name, count=n, trial=state.trial_name(data.get("empire"))))
    else:
        log(data, texts.t("game.won_time", player=name))
    remember_game(data)


HISTORY_KEEP = 100


def remember_game(data):
    """Add a finished game to the list on the home page, once."""
    code = data.get("code")
    if data.get("status") != "finished" or not code or data.get("sandbox") or data.get("practice"):
        return
    past = data.setdefault("history", [])
    if any(g.get("code") == code for g in past):
        return
    try:
        rows = standings(data)
        me = next(r for r in rows if r.get("you"))
        past.append({"code": code, "at": int(time.time()), "country": me.get("country"),
                     "rank": me["rank"], "players": len(rows),
                     "won": data.get("winner") == me["uid"], "reason": data.get("win_reason")})
        del past[:-HISTORY_KEEP]
    except Exception:
        feedback.print_error()


def check_victory(data):
    """End the game the moment anyone reaches a victory. You're checked first."""
    if data.get("status") != "active" or not data.get("empire"):
        return False
    record_original_wonders(data)
    rows = standings(data)
    rows.sort(key=lambda r: not r["you"])
    for r in rows:
        if data.get("practice") and not r["you"]:
            continue                    # a practice game is yours to finish
        for kind in victory_targets(data):
            if (r.get("victories") or {}).get(kind, 0) >= 1.0 - 1e-9:
                finish_game(data, r["uid"], kind)
                return True
    return False


def _do_rollover(data, world):
    """Close out one game day and start the next."""
    empire = data["empire"]
    msgs = state.rollover(empire, world, land_target=upkeep_target(data),
                          keep_tiles=data.get("pending_tiles") or {})
    record_released(data)
    log_all(data, [texts.t("game.day_started", day=empire["day"])] + msgs)
    # 0.55.4+ games run until someone wins, up to the cap; older ones end at their length.
    last = (rules.GAME_CAP_DAYS if state.paced_lengths(empire)
            else data.get("target_days", rules.TARGET_GAME_DAYS))
    if (not check_victory(data) and data.get("status") == "active"
            and not data.get("territory_frontier") and empire["day"] > last):
        rows = standings(data)
        finish_game(data, rows[0]["uid"] if rows else data.get("uid"), "time")
    return msgs


def maybe_rollover(data):
    """Bring the empire onto its authoritative day.

    Sandboxes follow Anki's local rollover. Online games follow only the match
    day returned by the server, so opening Anki can never advance time.
    """
    empire = data.get("empire")
    if not empire or data.get("status") != "active" or data.get("practice"):
        return []                        # a practice game's days pass when you say so
    if not data.get("sandbox"):
        key = data.get("server_day_key")
        if key is None:
            return []                    # wait for an authoritative sync
        try:
            target = max(1, int(key))
        except (TypeError, ValueError):
            return []
        current = int(empire.get("day") or 1)
        if current > target:
            # Repair saves inflated by the former startup/cutoff bug. Daily
            # rewards cannot be safely reconstructed, but the match clock and
            # end condition must return to the shared server day.
            empire["day"] = target
            message = "Match day corrected to Day %d using server time." % target
            log(data, message)
            return [message]
        if current == target:
            return []
        world = get_world(data)
        if world is None:
            return []
        msgs = []
        while empire.get("day", 1) < target and data.get("status") == "active":
            msgs.extend(_do_rollover(data, world))
        record_world_deltas(data, world)
        return msgs

    key = day_key()
    if data.get("last_day_key") is None:
        data["last_day_key"] = key
        return []
    if key == data["last_day_key"]:
        return []

    world = get_world(data)
    if world is None:
        return []
    msgs = _do_rollover(data, world)
    data["last_day_key"] = key
    record_world_deltas(data, world)
    return msgs


# ---------------------------------------------------------------------------
# Scoring reviews from the revlog
# ---------------------------------------------------------------------------

LOOKBACK_SECONDS = 48 * 3600   # how far back a late sync can still bring reviews
UNDO_CREDIT_SECONDS = 3600     # an undone review's re-answer within this long earns nothing


def process_new_reviews(data, limit=50000):
    """Score every review not yet counted, wherever it was done.

    The answer hook only fires for cards reviewed on this desktop while Anki is
    open. Reading the revlog instead means phone and AnkiWeb reviews count as
    soon as the collection syncs. A 48-hour lookback catches reviews that sync
    in late, and the id list stops anything being counted twice.

    Undo deletes the revlog entry and answering again writes a new one, which
    used to count the card twice. A counted entry that disappears leaves a credit
    on its card, and the card's next answer uses the credit up instead of
    earning again. (What the first answer earned isn't taken back: it may
    already have finished a building.)
    """
    empire = data.get("empire")
    if not empire or data.get("status") != "active" or data.get("practice"):
        return []                        # practice games run on pretend cards
    world = get_world(data)
    if world is None:
        return []

    now_ms = int(time.time() * 1000)
    window_start = max(int(data.get("game_start_ms") or 0),
                       now_ms - LOOKBACK_SECONDS * 1000)
    try:
        rows = collection_stats.reviews_since(mw.col, window_start, limit)
    except Exception:
        feedback.print_error()
        return []

    counted_cards = data.setdefault("counted_cards", {})   # revlog id -> card id, scored reviews
    credits = data.setdefault("undo_credits", {})          # card id -> undone revlog id
    present = {r[0] for r in rows}
    if len(rows) < limit:
        for rid_s, cid in list(counted_cards.items()):
            if int(rid_s) > window_start and int(rid_s) not in present:
                credits[str(cid)] = int(rid_s)             # undone
                del counted_cards[rid_s]
    for cid_s, rid in list(credits.items()):
        if rid < now_ms - UNDO_CREDIT_SECONDS * 1000:
            del credits[cid_s]
    if not rows:
        return []

    seen = set(data.get("processed_ids") or [])
    cutoff = collection_stats._cutoff(mw.col)
    msgs = []
    counted = 0

    for rid, cid, ease, ivl, last_ivl, time_ms, rtype in rows:
        if rid in seen:
            continue
        seen.add(rid)
        undone = credits.get(str(cid))
        if undone is not None and 0 <= rid - undone <= UNDO_CREDIT_SECONDS * 1000:
            # The same card answered again after an undo: it has already earned.
            del credits[str(cid)]
            counted_cards[str(rid)] = cid
            continue

        day_of_review = collection_stats.day_key_for(cutoff, rid)
        if (data.get("sandbox") and data.get("last_day_key") is not None
                and day_of_review > data["last_day_key"]):
            _do_rollover(data, world)
            data["last_day_key"] = day_of_review

        effects = state.review_effects(empire, world)
        y = yields.review_yield(last_ivl, ivl, ease, time_ms, rtype,
                                empire["baseline"], empire.get("reviews_today", 0),
                                effects)
        if any(y.values()):
            counted += 1
            counted_cards[str(rid)] = cid
            state.note_answer(empire, last_ivl, ease, rtype)
            msgs.extend(state.count_review(empire, world, y))
            _track_session(empire, ease, rtype)

    # Keep only the ids still inside the lookback window.
    data["processed_ids"] = sorted(i for i in seen if i > window_start)
    data["counted_cards"] = {k: v for k, v in counted_cards.items() if int(k) > window_start}

    if counted:
        msgs.extend(settle_discoveries(data, world))
        msgs.extend(_check_eurekas(data, empire))
        empire["score"] = state.compute_score(empire)
        record_world_deltas(data, world)
        log_all(data, msgs)
        check_victory(data)
    return msgs


# ---------------------------------------------------------------------------
# Review hook
# ---------------------------------------------------------------------------

def on_card_answered(reviewer, card, ease):
    """Desktop review finished: nudge the revlog scan so the map updates now.

    The scan itself is what scores it, so a review counts exactly once whether
    it happened here, on a phone, or on AnkiWeb.
    """
    try:
        data = real_data()
        if data.get("status") != "active" or not data.get("empire"):
            return
        before = _hud_marks(data)
        maybe_rollover(data)
        msgs = process_new_reviews(data)
        _hud_events.extend(msgs)
        _hud_events.extend(_hud_milestones(data, before))
        flush()
        _refresh_window()
    except Exception:
        # A game bug must never break someone's reviews.
        print("Realm Empires: error while scoring a review")
        feedback.print_error()


def on_sync_finished():
    """A sync may have brought in reviews done on another device."""
    try:
        data = real_data()
        if data.get("status") != "active":
            return
        maybe_rollover(data)
        before = (data.get("empire") or {}).get("reviews_today", 0)
        process_new_reviews(data)
        after = (data.get("empire") or {}).get("reviews_today", 0)
        if after > before:
            gained = after - before
            _tell([texts.t("game.synced_reviews", count=gained, s="s" if gained != 1 else "")], own=True)
        flush()
        _refresh_window()
    except Exception:
        feedback.print_error()


def _track_session(empire, ease, rev_type):
    session = empire.setdefault("session", state.new_session())
    session["reviews"] = session.get("reviews", 0) + 1
    if ease == 1:
        session["since_lapse"] = 0
    else:
        session["since_lapse"] = session.get("since_lapse", 0) + 1
        session["correct_today"] = session.get("correct_today", 0) + 1
    window = session.setdefault("retention_window", [])
    window.append(1 if ease > 1 else 0)
    del window[:-max(400, int(empire.get("baseline") or 0))]
    if rev_type == 2 and ease > 1:
        session["leeches_rehabbed"] = session.get("leeches_rehabbed", 0) + 1


def _check_eurekas(data, empire):
    msgs = []
    try:
        found = collection_stats.check_eurekas(mw.col, empire.get("session", {}), empire)
    except Exception:
        return msgs
    for eid in found:
        msg = state.grant_eureka(empire, eid)
        if msg:
            msgs.append(msg)
    return msgs


def on_undo():
    """Anki undid something. If it was a review, the next scan sees its revlog entry
    gone and gives the card an undo credit (see process_new_reviews)."""
    try:
        data = real_data()
        if data.get("status") == "active" and data.get("empire"):
            process_new_reviews(data)
            flush()
    except Exception:
        feedback.print_error()


# ---------------------------------------------------------------------------
# Natural wonders and villages
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Lessons and practice games (lesson.py), and the Advisor (advisor.py)
# ---------------------------------------------------------------------------

def lesson_env(data):
    """What a practice game can do for you: pretend cards, a Scout sent off, the next day."""
    def play_reviews(n):
        first = (data.get("lesson") or {}).get("n") == 1
        devtools.run("reviews", {"n": n, "seed": 3 if first else None}, data, debug_env())
        world = get_world(data)
        log_all(data, settle_discoveries(data, world))
        record_world_deltas(data, world)

    return {"reviews": play_reviews,
            "explore": lambda uid: state.set_auto_explore(data["empire"], get_world(data), uid, True),
            "next_day": lambda: devtools.run("end_day", {}, data, debug_env())}


def next_done(empire, world):
    """{"name", "kind", "left"} of what finishes next, or {} with nothing on the way."""
    soon = [dict(b, kind="build") for b in hud.builds(empire, world) if b.get("left") is not None][:1]
    tech = {} if soon else hud.research(empire, world) or {}
    if tech.get("left") is not None:
        soon = [dict(tech, kind="research")]
    return {k: soon[0][k] for k in ("name", "kind", "left")} if soon else {}


def advisor_view(data, empire, world):
    """The Advisor's card for the page, or None where there isn't one."""
    if (not empire or not world or not empire.get("cities") or data.get("status") != "active"
            or lesson.current(data)):
        return None
    out = {"mode": data.get("advisor_mode"), "aim": data.get("advisor_aim"), "moves": [], "warn": []}
    if out["mode"] not in advisor.MODES:
        return out                          # not asked yet: the page asks
    try:
        rows = standings(data)
        out.update(advisor.advise(data, empire, world, rival_info(data), fresh_claims(data), rows,
                                  race_intel(data, empire), upkeep_target(data), victory_targets(data)))
    except Exception:
        feedback.print_error()               # advice is never worth a broken page
    if (out["mode"] == "full" and empire.get("day") == 1 and not data.get("practice")
            and data.get("advisor_day1", True)):
        rows = advisor.first_day(empire)
        out["day1"] = rows if not all(r["done"] for r in rows) else None
    if data.get("practice") and out["mode"] == "full":
        # A whole game, walked through: the goal you're on, and always one next move.
        # A warning is one of the moves, so it never hides the rest.
        out["goal"] = advisor.goal(data, empire, world, standings(data), victory_targets(data))
        first = [m for m in out["warn"] if m["kind"] == "upkeep"]
        out["moves"] = advisor.practice_pick(data, empire, first + out["moves"] + [m for m in out["warn"] if m not in first])
        out["warn"] = []
    elif out.get("day1"):
        out["hints"], out["moves"] = out["moves"], []       # the list is enough for a first day
    elif out["warn"]:
        out["moves"] = []                                   # one thing at a time
    else:
        out["moves"] = advisor.pick(data, empire, out["moves"])
    return out


def race_intel(data, empire):
    """Which victories' progress this player can see for the others."""
    built = set(state.all_buildings(empire))
    over = data.get("status") == "finished"
    effects = state.empire_effects(empire)
    return {"science": over or "observatory" in built, "renown": over or "consulate" in built,
            "frontier": (over or "watchtower" in built or bool(effects.get("reveal_land"))
                         or bool(effects.get("reveal_map")))}


def move_snapshot(empire, unit_id):
    """Everything a move can change that Undo puts back: the unit, the roads a
    Scout lays, and enough to tell whether the move showed anything new."""
    u = state.find_unit(empire, unit_id)
    if not u:
        return None
    return {"unit": json.loads(json.dumps(u)), "roads": list(empire.get("roads") or []),
            "explored": len(empire.get("explored") or []),
            "reviews": empire.get("reviews_today", 0),
            "ticks": empire.get("move_ticks_today", 0)}


def move_undoable(empire, before):
    """A move can be taken back unless it reached a village (a claim the server
    settles). One that revealed new ground can be taken back too, but its steps
    stay spent -- see undo_move -- so what it saw was paid for."""
    before["revealed"] = len(empire.get("explored") or []) > before["explored"]
    return not empire.get("village_arrivals")


def undo_move(empire, before):
    """Put the unit back as it was before the last move. Returns a message."""
    if not before:
        return texts.t("undo.nothing")
    if (empire.get("reviews_today", 0) != before["reviews"]
            or empire.get("move_ticks_today", 0) != before["ticks"]):
        return texts.t("undo.too_late")
    old = before["unit"]
    for i, u in enumerate(empire.get("units") or []):
        if u.get("id") == old.get("id"):
            name = rules.UNITS[old["type"]]["name"]
            if before.get("revealed"):
                # It saw new ground: back it goes, but the steps were walked.
                old["moves_left"] = u.get("moves_left", 0)
                if "steps_left" in u:
                    old["steps_left"] = u["steps_left"]
                empire["units"][i] = old
                empire["roads"] = before["roads"]
                return texts.t("undo.done_spent", unit=name)
            empire["units"][i] = old
            empire["roads"] = before["roads"]
            return texts.t("undo.done", unit=name)
    return texts.t("undo.nothing")


def settle_discoveries(data, world):
    """Natural wonders now in sight, and villages our units walked onto. Returns messages.

    A sandbox pays a village out straight away. Online, the first player the
    server hears from gets it, so the reward waits for the next sync (which
    starts now).
    """
    empire = data.get("empire")
    if not empire or world is None:
        return []
    if data.get("sandbox"):
        _spy_arrivals(data)
        if data.get("pending_spies"):
            results = devtools.spy_results(data, world)
            _settle_spies(data, empire, results)
            if data.get("practice") and any(r.get("ok") or r.get("reason") in ("caught", "empty") for r in results):
                data.setdefault("practice_goals", {"past": []})["spied"] = True
    msgs = state.discover_natural_wonders(empire, world)
    arrivals = empire.pop("village_arrivals", None) or []
    if not arrivals:
        return msgs
    if data.get("sandbox"):
        for a in arrivals:
            msgs.extend(state.grant_village(empire, world, a["key"], a.get("unit")))
        return msgs
    pending = data.setdefault("pending_villages", {})
    for a in arrivals:
        pending.setdefault(a["key"], a.get("unit"))
    msgs.append(texts.t("village.waiting"))
    try:
        get_sync_manager().request_sync(force=True)
    except Exception:
        feedback.print_error()
    return msgs


def _settle_villages(data, empire, results):
    """The server's answer on villages our units reached: the reward, or someone beat us to it."""
    pending = data.setdefault("pending_villages", {})
    settled = [k for k in results if k in pending]
    if not settled:
        return
    world = get_world(data)
    for k in settled:
        unit = pending.pop(k)
        if results[k] == "ok":
            msgs = state.grant_village(empire, world, k, unit)
        else:
            msgs = [texts.t("village.taken")]
        log_all(data, msgs)
        if msgs:
            state.note_focus(msgs[0], {"kind": "tile", "key": k})
        _hud_events.extend(msgs[:1])
    empire["score"] = state.compute_score(empire)
    record_world_deltas(data, world)


def _spy_arrivals(data):
    """0.45+: Spies that have reached a rival's capital act on this sync."""
    empire = data.get("empire") or {}
    if not state.walking_spies(empire):
        return
    pending = data.setdefault("pending_spies", {})
    for a in state.spy_arrivals(empire, rival_info(data), busy=pending):
        pending[a["to"]] = a.get("name") or a["to"]
        if a.get("trail"):
            data.setdefault("pending_spy_trails", {})[a["to"]] = a["trail"]
        if a.get("mission"):
            # 0.56+: what it came to do, sent with the request (_sync_request).
            data.setdefault("pending_spy_missions", {})[a["to"]] = {
                k: a.get(k) for k in ("mission", "site", "kind", "city")}
        log(data, texts.t("spy.arrived", player=a.get("name") or "a rival"))


def _settle_pillages(data, empire, results):
    """The server's answer on tiles our Warriors pillaged. A refused one (the
    owner fortified or repaired it first) hands back the gold and the charge."""
    pending = data.setdefault("pending_pillages", {})
    for row in results or []:
        req = pending.pop(str(row.get("token")), None)
        if req is None or row.get("ok"):
            continue
        state.refund_pillage(empire, req)
        msg = texts.t("pillage.refused", reason=row.get("reason") or "")
        log(data, msg)
        _hud_events.append(msg)


def pillage(data, world, unit_id):
    """Pillage the tile a Warrior stands on. Online, the server confirms it on
    the next sync (which starts now); a sandbox books it straight away."""
    empire = data["empire"]
    ok, msg, req = state.pillage_tile(empire, world, unit_id, rival_info(data))
    if not ok:
        return False, msg
    if data.get("sandbox"):
        devtools.book_pillage(data, data["uid"], req)
    else:
        token = "%s-%d" % (req["key"], int(time.time() * 1000))
        data.setdefault("pending_pillages", {})[token] = req
        try:
            get_sync_manager().request_sync(force=True)
        except Exception:
            feedback.print_error()
    return True, msg


def _spy_building_name(kind):
    """What a 0.56+ spy target is called: a building's name, or the Palace."""
    return rules.BUILDINGS[kind]["name"] if kind in rules.BUILDINGS else texts.t("spy.palace")


def _settle_spies(data, empire, results):
    """The server's answer on spies we sent. A refused operation hands the spy
    back, so a player never loses one to a rival who left the game. Every message
    here points the review readout at the Espionage window."""
    before = len(_hud_events)
    try:
        _settle_spies_rows(data, empire, results)
    finally:
        news = _hud_events[before:]
        for m in news:
            state.note_focus(m, {"kind": "espionage"})
        if news and state.spy_missions(empire):
            # 0.56.4: what your Spies did, as a popup in the game.
            state._popup(empire, {"kind": "spy", "mine": True, "lines": list(news)})


def _settle_spies_rows(data, empire, results):
    pending = data.setdefault("pending_spies", {})
    for row in results or []:
        uid = row.get("to")
        if uid not in pending:
            continue
        name = pending.pop(uid)
        (data.get("pending_spy_trails") or {}).pop(uid, None)
        mission = (data.get("pending_spy_missions") or {}).pop(uid, None) or {}
        if row.get("ok") and row.get("kind") == "work" and row.get("work"):
            # 0.56+: our Spy brought a Work home from their building.
            got = state.receive_work(empire, row["work"], name or uid)
            if got:
                msg = texts.t("spy.work_taken", name=got["name"], player=name or uid)
                if got.get("city") is None:
                    msg += " " + texts.t("spy.work_no_room")    # it waits, earning nothing
                log(data, msg)
                _hud_events.append(msg)
            continue
        if row.get("ok") and row.get("kind") == "revolt":
            # 0.56+: we stirred up a revolt in one of their cities.
            msg = texts.t("spy.revolt_mine", city=row.get("city") or mission.get("city") or "",
                          player=name or uid, count=int(row.get("tiles") or 0),
                          s="" if int(row.get("tiles") or 0) == 1 else "s")
            if int(row.get("buildings") or 0):
                msg += " " + texts.t("spy.revolt_mine_buildings", count=int(row["buildings"]),
                                     s="" if int(row["buildings"]) == 1 else "s")
            log(data, msg)
            _hud_events.append(msg)
            continue
        if row.get("ok") and row.get("their_techs") is not None:
            # 0.56+: we sabotaged their research and learned one of their techs.
            msgs = state.steal_tech(empire, row["their_techs"])
            log_all(data, msgs)
            _hud_events.extend(msgs[:1])
            continue
        if row.get("reason") == "empty":
            # 0.56+: nothing there to take, and the Spy is spent.
            msg = texts.t("spy.empty_lost", player=name or uid, city=row.get("city") or mission.get("city") or "",
                          building=_spy_building_name(row.get("kind") or mission.get("kind")))
            log(data, msg)
            _hud_events.append(msg)
            continue
        if row.get("reason") == "caught" and row.get("city"):
            msg = texts.t("spy.caught_bureau_mine", player=name or uid, city=row["city"])
            log(data, msg)
            _hud_events.append(msg)
            continue
        if row.get("ok"):
            if row.get("kind") == "art" and row.get("work"):
                # 0.49+: our Spy came home with a Work of Art.
                got = state.receive_work(empire, row["work"], name or uid)
                if got:
                    msg = texts.t("spy.art_taken", name=got["name"], player=name or uid)
                    log(data, msg)
                    _hud_events.append(msg)
            continue
        if row.get("reason") == "caught":
            # 0.46+: a Watchtower on its route caught it. It's gone.
            msg = texts.t("spy.caught_mine", player=name or uid)
            log(data, msg)
            _hud_events.append(msg)
            continue
        state.refund_spy(empire)
        msg = texts.t("spy.refused", player=name or uid)
        log(data, msg)
        _hud_events.append(msg)


# ---------------------------------------------------------------------------
# Sync plumbing
# ---------------------------------------------------------------------------

def leave_game(data):
    """Drop the current game and go back to the home screen.

    Sandboxes never touched the server, so they're just cleared. Online games
    tell the server in the background; the local game is gone either way, so a
    network failure here isn't worth an error. A game under way gets the whole
    empire, which a computer player takes over.
    """
    real = real_data()
    if data is not real and data is real.get("practice_game"):
        real.pop("practice_game", None)
        reset_worlds()
        flush()
        return
    code, uid = data.get("code"), data.get("uid")
    if code and not data.get("sandbox"):
        client = net.Client(server_url())
        empire = (json.loads(json.dumps(data["empire"]))
                  if data.get("status") == "active" and data.get("empire") else None)

        def work():
            try:
                client.leave(uid, code, empire)
            except Exception:
                pass

        net.run_apart(work, lambda _future: None)
    clear_game(data)
    reset_worlds()
    flush()


def clear_game(data):
    """Back to a save with no game in it, keeping who you are."""
    remember_game(data)                  # one that ended before the home page listed them
    keep = {k: data.get(k) for k in ("uid", "name", "tutorial_seen", "news_seen", "advisor_mode", "practice_game", "history", "purchases", "key", "key_refused")}
    fresh = dict(blank_save(), **{k: v for k, v in keep.items() if v is not None})
    data.update(fresh)                   # never without its key: a request may be reading it right now
    for k in [k for k in data if k not in fresh]:
        del data[k]
    _start_afresh(data)


def standings(data):
    """Everyone in the game ranked by how close they are to a victory.

    Rows are remembered in the save, so a player who leaves after the game ends
    stays on the table instead of vanishing from it.
    """
    me = data.get("uid")
    empire = data.get("empire") or {}
    rows = {r["uid"]: dict(r) for r in (data.get("final_standings") or [])}
    for p in data.get("rivals") or []:
        if p["uid"] == me:
            continue
        cities = p.get("cities") or []
        rows[p["uid"]] = {
            "uid": p["uid"], "name": p.get("name") or texts.x("Player"),
            "country": state.countries.country_from_cities(cities),
            "score": int(p.get("score") or 0), "cities": len(cities),
            "pop": sum(int(c.get("pop") or 0) for c in cities), "techs": p.get("techs"),
            "wonders": list(dict.fromkeys(p.get("wonders") or [])),
            "wonder_production": round(p.get("wonder_production") or 0),
            "progress": max(float(p.get("victory_progress") or 0),
                            float(len(set(p.get("wonders") or [])))),
            "working": p.get("working"),
            "science_progress": float(p.get("science_progress") or 0),
            "science": p.get("science") or {},
            "culture": round(p.get("culture") or 0), "renown": round(p.get("renown") or 0),
            "art": len(p.get("art") or []),
            # What a Spy reaching their capital would do, and ours heading there.
            "spyOutcome": (state.spy_outcome(empire, p, data.get("win_culture"))
                           if empire.get("espionage") else None),
            "spiesHeading": sum(1 for u in empire.get("units") or [] if u.get("type") == "spy"
                                and u.get("goal") and cities
                                and tuple(u["goal"]) == (cities[0].get("q"), cities[0].get("r"))),
            # 0.56+: where a Spy could go at this player (the Espionage section).
            **({"spyTargets": state.spy_targets(p, state.works_game(empire), empire.get("explored") or ())}
               if state.spy_missions(empire) else {}),
            "land": int(p.get("land_tiles") or 0), "outposts": len(p.get("outposts") or []),
            "frontier_land": p.get("frontier_land"),
            "frontier_provinces": int(p.get("frontier_provinces") or 0),
            "frontier_ready": bool(p.get("frontier_ready")),
            "dormant": bool(p.get("dormant")),
            "simulated": p["uid"].startswith(devtools.RIVAL_PREFIX),
            "computer": p.get("bot"),
            "debug": bool(p.get("debug")), "you": False,
        }
    if empire:
        empire["score"] = state.compute_score(empire)
        ws = state.wonder_status(empire)
        ss = state.science_status(empire)
        world = get_world(data)
        provinces = (state.frontier_provinces(empire, world, rival_info(data))
                     if world and data.get("province_frontier") else [])
        rows[me] = {
            "uid": me, "name": data.get("name") or empire.get("name") or texts.x("You"),
            "country": empire.get("country") or state.countries.country_from_cities(empire.get("cities")),
            "score": empire["score"], "cities": len(empire.get("cities", [])),
            "pop": sum(c["pop"] for c in empire.get("cities", [])),
            "techs": len(empire["techs"]["researched"]),
            "wonders": ws["built"], "wonder_production": ws["production"],
            "progress": ws["progress"], "working": ws["working"][0] if ws["working"] else None,
            "science_progress": ss["progress"], "science": ss,
            "culture": round(empire["resources"].get("culture", 0)),
            "renown": round(empire.get("renown", 0)),
            "outposts": len(empire.get("outposts") or []),
            "land": state.land_count(me, world) if world else int((rows.get(me) or {}).get("land") or 0),
            "frontier_land": state.frontier_land(empire, world) if world else None,
            "frontier_provinces": sum(p["secured"] for p in provinces),
            "frontier_ready": ((state.province_frontier_ready(
                                    empire, world, upkeep_target(data), rival_info(data))
                                if data.get("province_frontier") else
                                state.frontier_ready(empire, world, upkeep_target(data)))
                               if world and data.get("sustainable_frontier") else True),
            "dormant": False,
            "simulated": False, "debug": bool(empire.get("debug_used")), "you": True,
        }
    targets = victory_targets(data)
    for r in rows.values():
        # Players who've stopped playing don't count against your Renown lead.
        others = [o.get("renown") or 0 for o in rows.values()
                  if o["uid"] != r["uid"] and not o.get("dormant")]
        primary = r.get("science_progress") if data.get("science_victory") else \
            (float(r.get("progress") or 0) / rules.WONDER_VICTORY_COUNT)
        ready = r.get("frontier_ready", True) if data.get("sustainable_frontier") else True
        paid_land = r.get("frontier_land")
        # All your land counts once today's upkeep is covered; until then only
        # what last night's upkeep paid for (as on the server).
        frontier_value = (r.get("frontier_provinces") if data.get("province_frontier")
                          else r.get("land") if paid_land is None or ready
                          else min(r.get("land") or 0, paid_land))
        r["victories"] = state.victory_progress(primary, r.get("renown"),
                                                frontier_value, others, targets, ready)
        if not data.get("science_victory"):
            r["victories"]["wonders"] = r["victories"].pop("science")
        if targets.get("renown"):
            r["renown_target"] = round(state.renown_target(targets["renown"], others))
        r["best"] = max(r["victories"].values())
    # Closest to any victory first; then total progress; then wonder production.
    key = lambda r: (round(r["best"], 4), round(sum(r["victories"].values()), 4),
                     r.get("wonder_production") or 0)
    out = sorted(rows.values(), key=key, reverse=True)
    for r in out:
        r["rank"] = 1 + sum(1 for o in out if key(o) > key(r))   # full ties share a place
    winner = data.get("winner")
    if winner:
        # The winner is fixed when the game ends (a later sync can't reorder it).
        out.sort(key=lambda r: r["uid"] != winner)
        for r in out:
            r["rank"] = 1 if r["uid"] == winner else max(2, r["rank"])
    data["final_standings"] = out
    return out


def new_game_targets(players, days, map_w, map_h):
    """Renown and Frontier targets for a new game.

    The server picks the seed, so the land is counted on a probe map of the same
    size. Terrain is split by percentile, so every seed has the same amount of land.
    """
    land = state.total_land(mapgen.generate(1, map_w, map_h, players=players))
    version = tuple(int(n) for n in net.VERSION.split(".")[:3])
    return rules.game_targets(land, players, days, lands=version >= (0, 64, 0), trial=version >= (0, 68, 0), craft=version >= (0, 69, 0),
                              long_pace=version >= (0, 71, 0))     # as server.new_lands_game


def _my_country(uid, players):
    """The country the server has you down for (0.69+ games), or None."""
    return next((p.get("country") for p in players or () if p.get("uid") == uid), None)


def countries_open():
    """Whether new games made with this version let you choose a country."""
    return tuple(int(n) for n in net.VERSION.split(".")[:3]) >= (0, 69, 0)


def homelands(data, payload):
    """0.70+ games: as a game starts, the server says who plays which country, and each
    starts on land that suits it. An empire founded in the waiting room moves there."""
    seats = payload.get("start_countries")
    if not seats or data.get("start_countries") == list(seats):
        return False
    data["start_countries"] = list(seats)
    data["world_deltas"], data["claims"] = {}, {}
    reset_worlds()
    old = data.get("empire") or {}
    first = (old.get("cities") or [None])[0]
    starts = (get_world(data) or {}).get("starts") or [[0, 0]]
    if first and [first["q"], first["r"]] == list(starts[(data.get("slot") or 0) % len(starts)]):
        return False
    if not old:
        return False
    data["country"] = _my_country(data.get("uid"), payload.get("players")) or data.get("country")
    begin_empire(data, old.get("baseline") or rules.BASELINE_FLOOR, data.get("name"))
    return True


def begin_empire(data, baseline, name):
    """Found the player's capital at their start position and set up a new empire."""
    world = get_world(data)
    if world is None:
        return None
    slot = data.get("slot") or 0
    starts = world["starts"]
    start = starts[slot % len(starts)] if starts else [0, 0]
    empire = state.new_empire(data["uid"], name, baseline, start)
    empire["target_days"] = data.get("target_days") or rules.TARGET_GAME_DAYS
    empire["trial_science_cost"] = trial_cost_for(data)
    empire["wonder_sites"] = bool(data.get("wonder_sites"))
    empire["unique_wonders"] = bool(data.get("unique_wonders"))
    empire["spatial_buildings"] = bool(data.get("spatial_buildings"))
    empire["province_frontier"] = bool(data.get("province_frontier"))
    empire["paired_provinces"] = bool(data.get("paired_provinces"))
    empire["province_objectives"] = bool(data.get("province_objectives"))
    empire["territory_frontier"] = bool(data.get("territory_frontier"))
    empire["survey_branch"] = bool(data.get("survey_branch"))
    empire["survey_before_carto"] = bool(data.get("survey_before_carto"))
    empire["tangible_eurekas"] = bool(data.get("tangible_eurekas"))
    empire["challenging_eurekas"] = bool(data.get("challenging_eurekas"))
    empire["random_eurekas"] = bool(data.get("random_eurekas"))
    empire["full_eureka_pools"] = bool(data.get("full_eureka_pools"))
    empire["tiered_eurekas"] = bool(data.get("tiered_eurekas"))
    empire["gold_land"] = bool(data.get("gold_land"))
    empire["tile_production"] = bool(data.get("tile_production"))
    empire["improvement_upgrades"] = bool(data.get("improvement_upgrades"))
    empire["city_projects"] = bool(data.get("city_projects"))
    empire["volcanoes"] = int(data.get("volcanoes") or 0)
    empire["prod_par"] = bool(data.get("prod_par"))
    empire["no_peak_sites"] = bool(data.get("no_peak_sites"))
    empire["dear_techs"] = bool(data.get("dear_techs"))
    empire["trial_phases"] = bool(data.get("trial_phases"))
    empire["pillage"] = bool(data.get("pillage"))
    empire["works"] = bool(data.get("works"))
    empire["capital_boost"] = bool(data.get("capital_boost"))
    empire["wheel_steps"] = bool(data.get("wheel_steps"))
    empire["rules_052"] = bool(data.get("rules_052"))
    empire["half_past_day"] = bool(data.get("half_past_day"))
    empire["paced_lengths"] = bool(data.get("paced_lengths"))
    empire["science_rework"] = bool(data.get("science_rework"))
    empire["cheap_works"] = bool(data.get("cheap_works"))
    empire["double_science"] = bool(data.get("double_science"))
    empire["trial_unlocks"] = bool(data.get("trial_unlocks"))
    empire["new_lands"] = bool(data.get("new_lands"))
    empire["level_pace"] = float(data.get("level_pace") or 1.0)
    empire["spy_missions"] = bool(data.get("spy_missions"))
    empire["espionage"] = bool(data.get("espionage"))
    empire["eureka_seed"] = data.get("seed")
    empire["frontier_target"] = (upkeep_target(data)
                                  if data.get("sustainable_frontier") else None)
    # Every seat in the match is dealt a different real country; its cities
    # take their names from that country, capital first.
    empire["country_craft"] = bool(data.get("country_craft"))
    empire["country_kit"] = bool(data.get("country_kit"))
    empire["long_pace"] = bool(data.get("long_pace"))
    empire["country"] = ((data.get("country") if empire["country_craft"] else None)
                         or state.countries.country_for(data.get("seed"), slot, empire["country_craft"]))
    state.begin_country(empire)
    ok, msg = state.found_city(empire, world, start[0], start[1])
    empire["explored"] = sorted({mapgen.key(*t) for t in
                                 mapgen.workable_tiles(start[0], start[1],
                                                       collection_stats.START_SIGHT)})
    data["empire"] = empire
    data["seen"] = {"cities": {}, "land": {}}
    data["last_day_key"] = day_key()
    # Only reviews from here on count; the player's back catalogue does not.
    data["game_start_ms"] = int(time.time() * 1000)
    data["processed_ids"] = []
    data["counted_cards"], data["undo_credits"] = {}, {}
    data["villages_taken"], data["pending_villages"] = {}, {}
    record_world_deltas(data, world)
    log(data, msg)
    log(data, texts.t("game.target", reviews=baseline))
    return empire


def sync_state():
    data = real_data()
    if not data.get("code") or not data.get("empire") or data.get("sandbox"):
        return None
    world = get_world(data)
    _spy_arrivals(data)
    empire = net.public_empire(data["empire"], world, rival_info(data))
    _sent_claims.update(code=data["code"], tiles=set(empire["claimed_tiles"]))
    return {
        "uid": data["uid"],
        "code": data["code"],
        "empire": empire,
        "tile_requests": [dict(info, key=k) for k, info in (data.get("pending_tiles") or {}).items()],
        "released_tiles": list(data.get("released_tiles") or []),
        "village_claims": sorted(data.get("pending_villages") or {}),
        "spy_requests": [dict({"to": uid}, **({"trail": (data.get("pending_spy_trails") or {})[uid]}
                                              if uid in (data.get("pending_spy_trails") or {}) else {}),
                              # 0.56+: the mission and its target
                              **({k: (data.get("pending_spy_missions") or {})[uid].get(k)
                                  for k in ("mission", "site")}
                                 if uid in (data.get("pending_spy_missions") or {}) else {}),
                              # 0.49+: room to bring a Work of Art home
                              **({"art_room": state.empire_free_slots(data["empire"], "art") > 0}
                                 if state.works_game(data["empire"]) else {}))
                         for uid in sorted(data.get("pending_spies") or {})],
        "captures": list(data.get("pending_captures") or []),
        "pillage_requests": [{"token": tok, "key": r["key"], "to": r["to"]}
                             for tok, r in sorted((data.get("pending_pillages") or {}).items())],
        "mended": list(data["empire"].get("mended") or [])[-50:],
        # When this Anki's next day starts. The host's sets when the match's days change.
        "day_cutoff": _anki_day_cutoff(),
    }


def _anki_day_cutoff():
    try:
        return int(mw.col.sched.day_cutoff) if mw and mw.col else None
    except Exception:
        return None


_snapshot_cache = {"t": 0.0, "data": None}   # collection stats for the lobby screen
_sent_claims = {"code": None, "tiles": set()}   # the land the last sync reported as ours


def on_sync_update(payload):
    data = real_data()
    if payload.get("start_countries"):
        homelands(data, payload)
    empire = data.get("empire")
    me = data.get("uid")
    world = get_world(data) if empire else None
    mine_before = ({k for k, t in world["tiles"].items() if t.get("owner") == me}
                   if world else set())

    was_person = {p["uid"] for p in data.get("rivals") or [] if not p.get("bot")}
    was_phase = {p["uid"]: (p.get("science") or {}).get("phase") or 0
                 for p in data.get("rivals") or []}
    data["rivals"] = payload.get("players", [])
    if data.get("empire"):
        state.note_rival_cities(data["empire"], data["rivals"])
    trial_notes = _rival_trial_notes(data, was_phase)
    for p in data["rivals"]:
        if p.get("bot") and p["uid"] in was_person and p["uid"] != me:
            log(data, texts.t("rival.taken_over", player=p.get("name") or "A player"))
    data["claims"] = payload.get("claims", {})
    data["wonders_taken"] = payload.get("wonders", {})
    data["fresh_claims"] = payload.get("fresh_claims") or []
    if payload.get("server_day_key") is not None:
        data["server_day_key"] = payload["server_day_key"]
    if "villages" in payload:
        data["villages_taken"] = payload.get("villages") or {}
    done = set(payload.get("released") or [])
    if done:
        data["released_tiles"] = [k for k in data.get("released_tiles") or [] if k not in done]
    for field in ("win_culture", "win_tiles", "wonder_sites", "host", "science_victory",
                  "unique_wonders", "spatial_buildings", "expanded_biomes",
                  "varied_terrain", "resource_rarity", "border_rivers", "more_wonders", "more_resources", "wonder_land", "wonder_craft", "country_craft", "country_kit", "new_lands", "wonder_ground", "foxglove_spread",
                  "sustainable_frontier"):
        if payload.get(field):
            data[field] = payload[field]
    if "province_frontier" in payload:
        data["province_frontier"] = bool(payload["province_frontier"])
    if "paired_provinces" in payload:
        data["paired_provinces"] = bool(payload["paired_provinces"])
    if "province_objectives" in payload:
        data["province_objectives"] = bool(payload["province_objectives"])
    if "territory_frontier" in payload:
        data["territory_frontier"] = bool(payload["territory_frontier"])
    if "survey_branch" in payload:
        data["survey_branch"] = bool(payload["survey_branch"])
    if "survey_before_carto" in payload:
        data["survey_before_carto"] = bool(payload["survey_before_carto"])
    if "tangible_eurekas" in payload:
        data["tangible_eurekas"] = bool(payload["tangible_eurekas"])
    if "challenging_eurekas" in payload:
        data["challenging_eurekas"] = bool(payload["challenging_eurekas"])
    if "random_eurekas" in payload:
        data["random_eurekas"] = bool(payload["random_eurekas"])
    if "full_eureka_pools" in payload:
        data["full_eureka_pools"] = bool(payload["full_eureka_pools"])
    if "tiered_eurekas" in payload:
        data["tiered_eurekas"] = bool(payload["tiered_eurekas"])
    if "gold_land" in payload:
        data["gold_land"] = bool(payload["gold_land"])
    if "tile_production" in payload:
        data["tile_production"] = bool(payload["tile_production"])
    if "improvement_upgrades" in payload:
        data["improvement_upgrades"] = bool(payload["improvement_upgrades"])
    if "city_projects" in payload:
        data["city_projects"] = bool(payload["city_projects"])
    if "volcanoes" in payload:
        data["volcanoes"] = int(payload["volcanoes"] or 0)
    if "prod_par" in payload:
        data["prod_par"] = bool(payload["prod_par"])
    if "no_peak_sites" in payload:
        data["no_peak_sites"] = bool(payload["no_peak_sites"])
    if "dear_techs" in payload:
        data["dear_techs"] = bool(payload["dear_techs"])
    if "trial_phases" in payload:
        data["trial_phases"] = bool(payload["trial_phases"])
    if "pillage" in payload:
        data["pillage"] = bool(payload["pillage"])
    if "works" in payload:
        data["works"] = bool(payload["works"])
    if "capital_boost" in payload:
        data["capital_boost"] = bool(payload["capital_boost"])
    if "wheel_steps" in payload:
        data["wheel_steps"] = bool(payload["wheel_steps"])
    if "rules_052" in payload:
        data["rules_052"] = bool(payload["rules_052"])
    if "half_past_day" in payload:
        data["half_past_day"] = bool(payload["half_past_day"])
    if "paced_lengths" in payload:
        data["paced_lengths"] = bool(payload["paced_lengths"])
    if "science_rework" in payload:
        data["science_rework"] = bool(payload["science_rework"])
    if "cheap_works" in payload:
        data["cheap_works"] = bool(payload["cheap_works"])
    if "double_science" in payload:
        data["double_science"] = bool(payload["double_science"])
    if "trial_unlocks" in payload:
        data["trial_unlocks"] = bool(payload["trial_unlocks"])
    if "foxglove_few" in payload:
        data["foxglove_few"] = bool(payload["foxglove_few"])
    if payload.get("level_pace"):
        data["level_pace"] = float(payload["level_pace"])
    if "spy_missions" in payload:
        data["spy_missions"] = bool(payload["spy_missions"])
    if "pillages" in payload:
        data["pillages"] = [p for p in payload["pillages"] or [] if isinstance(p, dict)]
    if "science_trial" in payload:
        data["science_trial"] = bool(payload["science_trial"])
    if "espionage" in payload:
        data["espionage"] = bool(payload["espionage"])
    if "frontier_holds" in payload:
        data["frontier_holds"] = payload["frontier_holds"] or {}
    if "public" in payload:
        data["public_game"] = bool(payload["public"])
    if empire and data.get("wonder_sites"):
        empire["wonder_sites"] = True
    if empire and data.get("spatial_buildings"):
        empire["spatial_buildings"] = True
    if empire and data.get("sustainable_frontier"):
        empire["frontier_target"] = upkeep_target(data)
    if empire and data.get("province_frontier"):
        empire["province_frontier"] = True
    if empire and data.get("paired_provinces"):
        empire["paired_provinces"] = True
    if empire and data.get("province_objectives"):
        empire["province_objectives"] = True
    if empire and data.get("territory_frontier"):
        empire["territory_frontier"] = True
    if empire and data.get("survey_branch"):
        empire["survey_branch"] = True
    if empire and data.get("survey_before_carto"):
        empire["survey_before_carto"] = True
    if empire and data.get("tangible_eurekas"):
        empire["tangible_eurekas"] = True
    if empire and data.get("challenging_eurekas"):
        empire["challenging_eurekas"] = True
    if empire and data.get("random_eurekas"):
        empire["random_eurekas"] = True
        empire["eureka_seed"] = data.get("seed")
    if empire and data.get("full_eureka_pools"):
        empire["full_eureka_pools"] = True
    if empire and data.get("tiered_eurekas"):
        empire["tiered_eurekas"] = True
    if empire and data.get("gold_land"):
        empire["gold_land"] = True
    if empire and data.get("tile_production"):
        empire["tile_production"] = True
    if empire and data.get("improvement_upgrades"):
        empire["improvement_upgrades"] = True
    if empire and data.get("city_projects"):
        empire["city_projects"] = True
    if empire and data.get("volcanoes"):
        empire["volcanoes"] = int(data["volcanoes"])
    if empire and data.get("prod_par") and not empire.get("prod_par"):
        # A game already being played moved to 0.44 production: convert once.
        state.convert_to_prod_par(empire)
        log(data, texts.t("game.prod_par_converted"))
    if empire and data.get("no_peak_sites"):
        empire["no_peak_sites"] = True
    if empire and data.get("dear_techs"):
        empire["dear_techs"] = True
    if empire and data.get("trial_phases"):
        empire["trial_phases"] = True
    if empire and data.get("trial_unlocks"):
        empire["trial_unlocks"] = True
    if empire and data.get("pillage"):
        empire["pillage"] = True
    if empire and data.get("works"):
        empire["works"] = True
    if empire and data.get("capital_boost"):
        empire["capital_boost"] = True
    if empire and data.get("wheel_steps"):
        empire["wheel_steps"] = True
    if empire and data.get("rules_052"):
        empire["rules_052"] = True
    if empire and data.get("half_past_day"):
        empire["half_past_day"] = True
    if empire and data.get("science_rework"):
        empire["science_rework"] = True
    if empire and data.get("cheap_works"):
        empire["cheap_works"] = True
    if empire and data.get("paced_lengths"):
        empire["paced_lengths"] = True
        empire["level_pace"] = float(data.get("level_pace") or 1.0)
    if empire and data.get("spy_missions"):
        empire["spy_missions"] = True
    if empire and data.get("espionage"):
        empire["espionage"] = True
    if empire and data.get("science_trial"):
        empire["science_trial"] = True
    if empire:
        align_game_rules(data, empire)
        empire["rival_wonders"] = sorted(
            w for w, uid in data["wonders_taken"].items() if uid != me)
        log_all(data, reconcile_unique_wonders(data, empire))
        empire["target_days"] = payload.get("target_days") or empire.get("target_days")
        _settle_tile_requests(data, empire, payload.get("tile_results") or {})
        _settle_villages(data, empire, payload.get("village_results") or {})
        _settle_spies(data, empire, payload.get("spy_results") or [])
        _settle_pillages(data, empire, payload.get("pillage_results") or [])
        struck = state.apply_spy_ops(empire, payload.get("spy_ops") or [], get_world(data))
        log_all(data, struck)
        if struck and state.spy_missions(empire):
            # 0.56.4: what rivals' Spies did to you (or your Bureau stopped), as a popup.
            state._popup(empire, {"kind": "spy", "mine": False, "lines": list(struck)})
        record_released(data)       # 0.56+: land a rival's revolt broke away
        log_all(data, state.lose_captured(empire, payload.get("captures") or []))
        # The server has this sync's captures now (INSERT OR IGNORE keeps a
        # retried sync idempotent), so stop resending them and look for new ones.
        data["pending_captures"] = []
        done = data.setdefault("captured_units", [])
        taken, lines = state.capture_units(empire, rival_info(data), skip=set(done))
        if taken:
            data["pending_captures"] = taken
            done.extend("%s:%s" % (c["uid"], c["unit"]) for c in taken)
            del done[:-200]
            log_all(data, lines)
    status = payload.get("status")
    if status == "finished" and data.get("status") != "finished":
        finish_game(data, payload.get("winner") or me, payload.get("win_reason") or "time")
    elif status and status != data.get("status"):
        if status == "active":
            game_went_live(data)
        data["status"] = status
        log(data, texts.t("game.status", status=texts.x(status)))
    rolled = bool(maybe_rollover(data))
    data["target_days"] = payload.get("target_days", data.get("target_days"))
    # Adopt the game's map size if this save doesn't have it yet.
    if payload.get("map_w") and not data.get("map_w"):
        data["map_w"], data["map_h"] = payload["map_w"], payload["map_h"]
        data["max_players"] = payload.get("max_players") or data.get("max_players")
        reset_worlds()
    elif empire and world is not None:
        _drop_refused_land(data, empire)
        _note_lost_tiles(data, empire, mine_before)
        if state.drop_lost_outposts(empire, get_world(data)):
            log(data, texts.t("game.outpost_lost"))
    if empire and world is not None and data.get("pillage"):
        felt = state.feel_pillages(empire, get_world(data), data.get("pillages"),
                                   {p["uid"]: p.get("name") for p in data.get("rivals") or []})
        log_all(data, felt)
    notes = eruption_notice(data) + trial_notes
    if notes and getattr(mw, "state", None) == "review":
        _hud_events.extend(notes)            # push_hud below shows them
    flush()
    if rolled:
        # Publish the corrected/new-day empire immediately; otherwise rivals
        # could see the former day until the next background sync.
        get_sync_manager().request_sync(force=True)
    _refresh_window()
    if notes:
        _tell(notes)
    push_hud()


# Whose news a message is, so their name shows in their colour: {message: {"who", "color"}}.
_news_of = {}


def _news_event(message):
    """A message for a page: its text, what it's about and whose it is."""
    about = dict(_news_of.get(message) or {})
    if state.focus_of(message):
        about["focus"] = state.focus_of(message)
    return dict(about, text=message) if about else message


def _tell(notes, own=False):
    """A message in the game's window when it's open, else over Anki's. `own`: what
    came of something you did; otherwise news from other players, which the review
    screen has its own place for and a practice game leaves out."""
    try:
        win = _open_window
        if win is not None and win.isVisible() and not win.isMinimized() and (own or not practicing()):
            win.web.eval("window.RE && RE.tell(%s, %s);" % (json.dumps([_news_event(m) for m in notes]), json.dumps(own)))
        elif own or getattr(mw, "state", None) != "review":
            _show_notice(notes, OWN_SECONDS if own else NOTICE_SECONDS)
    except Exception:
        feedback.print_error()


_notice = None
NOTICE_SECONDS, OWN_SECONDS = 8, 4


def _notice_html(notes):
    """The notes as rich text: the game's icon, then a line each, names in their colours."""
    from html import escape
    lines = []
    for m in notes:
        about, text = _news_of.get(m) or {}, escape(m)
        if about:
            who = escape(about["who"])
            text = text.replace(who, '<b style="color:%s">%s</b>' % (about["color"], who), 1)
        lines.append(text)
    return ('<table cellspacing="0" cellpadding="0"><tr><td style="vertical-align:middle;padding-right:10px">'
            '<img src="%s" width="24" height="24"></td><td style="vertical-align:middle">%s</td></tr></table>'
            % (escape(os.path.join(ADDON_DIR, "web", "logo.png"), quote=True), "<br>".join(lines)))


def _show_notice(notes, seconds=NOTICE_SECONDS):
    """A small notice in the game's look at the bottom of Anki's window; a click closes it."""
    global _notice
    _hide_notice()
    if not mw.isVisible() or mw.isMinimized():
        return
    dark = look.current()["mode"] == "dark"
    box = QWidget(mw, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
    box.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)       # for the round corners
    lab = QLabel(_notice_html(notes), box)
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setStyleSheet("QLabel { background: %s; color: %s; border: 1px solid %s; border-radius: 12px; "
                      "padding: 10px 16px 10px 12px; font-size: 13px; }"
                      % (("#0e1013", "#f0f1f3", "#2b2e33") if dark else ("#fbfbfa", "#1a1e26", "#d9dce1")))
    lab.adjustSize()
    box.mousePressEvent = lambda _event: _hide_notice()        # the label passes clicks on
    box.resize(lab.size())
    box.move(mw.mapToGlobal(QPoint((mw.width() - box.width()) // 2, mw.height() - box.height() - 28)))
    box.show()
    _notice = box
    QTimer.singleShot(seconds * 1000, lambda: _hide_notice(box))


def _hide_notice(which=None):
    global _notice
    if _notice is None or (which is not None and which is not _notice):
        return
    old, _notice = _notice, None
    try:
        old.hide()
        old.deleteLater()
    except RuntimeError:
        pass            # went with its window


def _rival_trial_notes(data, was_phase):
    """0.46+: rivals who started the Trial or entered a new phase since the
    last sync. Logged here; returned for the review screen or a toast."""
    out = []
    item = state.trial_name(data.get("empire"))
    for p in data.get("rivals") or []:
        if p["uid"] == data.get("uid") or p["uid"] not in was_phase:
            continue                     # someone new to us: nothing to compare with
        sci = p.get("science") or {}
        phase, before = int(sci.get("phase") or 0), int(was_phase[p["uid"]] or 0)
        if phase <= before or sci.get("complete"):
            continue
        name = p.get("name") or "A rival"
        msg = (texts.t("rival.trial_started", player=name, item=item) if phase == 1 else
               texts.t("rival.trial_done", player=name, item=item,
                       phase=state.PHASE_NUMERALS.get(phase - 1, phase - 1)) if data.get("trial_unlocks") else
               texts.t("rival.trial_phase", player=name, item=item,
                       phase=state.PHASE_NUMERALS.get(phase, phase)))
        log(data, msg)
        out.append(msg)
        if len(_news_of) > 40:
            _news_of.clear()
        _news_of[msg] = {"who": name, "color": look.player_color(p["uid"], data.get("uid"), data["rivals"])}
    return out


def _settle_tile_requests(data, empire, results):
    """The server's answer on tiles bought with culture: keep them or refund."""
    pending = data.setdefault("pending_tiles", {})
    for k, verdict in results.items():
        info = pending.pop(k, None)
        if info is None or verdict == "ok":
            continue
        state.refund_claim(empire, info)
        (data.get("world_deltas") or {}).pop(k, None)
        log(data, texts.t("game.claim_refused", reason=verdict, cost=round(info.get("cost", 0)),
                          currency=texts.x("gold" if not info.get("culture") and info.get("gold") else "culture")))


def _drop_refused_land(data, empire):
    """Land this sync reported as ours that the server didn't give us stops being ours.

    A bought tile the server turned down used to stay ours on this map: we kept
    working it, counted it towards Frontier, and reported it again every sync,
    so the server handed it over for free once whatever blocked it was gone.
    """
    sent = _sent_claims["tiles"] if _sent_claims["code"] == data.get("code") else set()
    _sent_claims["tiles"] = set()
    if not sent:
        return
    me = data.get("uid")
    claims = data.get("claims") or {}
    world = get_world(data)
    keep = set(data.get("pending_tiles") or {}) | set(data.get("released_tiles") or [])
    keep |= {mapgen.key(c["q"], c["r"]) for c in empire.get("cities", [])}
    keep |= {mapgen.key(o["q"], o["r"]) for o in empire.get("outposts") or []}
    dropped = False
    for k in sent - keep:
        t = world["tiles"].get(k)
        if t is None or t.get("owner") != me or claims.get(k) == me:
            continue
        t["owner"] = claims.get(k)          # a rival's, or nobody's
        (data.get("world_deltas") or {}).pop(k, None)
        dropped = dropped or t["owner"] is None
    if dropped:
        for c in empire.get("cities", []):
            state.reassign_worked(empire, world, c)
        record_world_deltas(data, world)


def _note_lost_tiles(data, empire, mine_before):
    """Tell the player about land another player took, and re-work their cities."""
    world = get_world(data)
    me = data.get("uid")
    lost = [k for k in mine_before if world["tiles"][k].get("owner") not in (None, me)]
    if not lost:
        return
    names = {p["uid"]: p.get("name") or texts.x("Another player") for p in data.get("rivals") or []}
    by = {}
    for k in lost:
        by.setdefault(world["tiles"][k]["owner"], []).append(k)
    for uid, keys in by.items():
        msg = texts.t("game.tiles_taken", player=names.get(uid, texts.x("Another player")), count=len(keys),
                      s="s" if len(keys) != 1 else "")
        log(data, msg)
        _hud_events.append(msg)
    for c in empire.get("cities", []):
        state.reassign_worked(empire, world, c)
    record_world_deltas(data, world)


def record_released(data):
    """Land the upkeep let go: drop our claim on it, and tell the server next sync."""
    empire = data.get("empire") or {}
    lost = empire.pop("released_today", None) or []
    claims = data.setdefault("claims", {})
    deltas = data.get("world_deltas") or {}
    for k in lost:
        if claims.get(k) == data.get("uid"):
            del claims[k]
        # get_world re-applies saved tiles, so without this the next redraw
        # would hand the land straight back.
        deltas.pop(k, None)
    if lost and not data.get("sandbox"):
        queue = data.setdefault("released_tiles", [])
        queue.extend(k for k in lost if k not in queue)


def rival_info(data):
    """Other players' cities, for working out which of their tiles can be taken."""
    return [{"uid": p["uid"], "name": p.get("name"), "cities": p.get("cities") or [],
             "fortified": p.get("fortified") or [], "wonder_tiles": p.get("wonder_tiles") or [],
             "wonder_building": p.get("wonder_building") or [],
             "building_tiles": p.get("building_tiles") or [],
             "building_kinds": p.get("building_kinds") or {},      # 0.56+: spy targets
             "units": p.get("units") or []}
            for p in data.get("rivals") or [] if p["uid"] != data.get("uid")]


def fresh_claims(data):
    """Tiles that changed hands too recently to be taken."""
    if data.get("sandbox"):
        # Sandboxes skip days on demand, so the cooldown there is "until tomorrow".
        day = (data.get("empire") or {}).get("day", 1)
        return {k for k, d in (data.get("claim_times") or {}).items() if d >= day}
    return set(data.get("fresh_claims") or [])


def claim_tile(data, world, k):
    """Buy or take tile k with culture. Online, the server confirms it on the next sync."""
    empire = data["empire"]
    ok, msg, info = state.claim_tile(empire, world, k, rival_info(data), fresh_claims(data))
    if not ok:
        return False, msg
    if data.get("sandbox"):
        if info["from"]:
            data.setdefault("claims", {})[k] = data["uid"]
            devtools.count_rival_land(data, world)
        data.setdefault("claim_times", {})[k] = empire.get("day", 1)
    else:
        data.setdefault("pending_tiles", {})[k] = info
    return True, msg


GONE_ERRORS = ("no such game", "not in this game")


def on_sync_error(message):
    data = real_data()
    if (message in GONE_ERRORS and data.get("code") and not data.get("sandbox")
            and data.get("status") in ("lobby", "active")):
        # The server removed this game (nobody played it for a week, or you
        # joined another one elsewhere): go home rather than fail every sync.
        leave_game(data)
        log(data, texts.t("game.gone"))
        flush()
        _refresh_window()
        return
    data["last_sync_error"] = message
    _refresh_window()


def get_sync_manager():
    global _sync_manager
    if _sync_manager is None:
        _sync_manager = net.SyncManager(
            net.Client(server_url()), sync_state, on_sync_update, on_sync_error)
    _sync_manager.client.base_url = server_url().rstrip("/")
    return _sync_manager


def _refresh_window():
    if _open_window is not None:
        try:
            _open_window.push_state()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Live reload while developing (debug mode only)
# ---------------------------------------------------------------------------

# Game logic modules, in dependency order. They hold no Anki state of their own,
# so reloading them in place swaps in new code for everything that calls them.
# __init__.py itself (hooks, the window class) still needs an Anki restart.
RELOADABLE = ("rules", "texts", "yields", "mapgen", "collection_stats", "state", "hud", "look", "readout", "net", "devtools", "lesson", "advisor")


def dev_file_times():
    """Modification times of the add-on's Python and web files."""
    out = {}
    for folder, exts in ((ADDON_DIR, (".py",)),
                         (os.path.join(ADDON_DIR, "web"), (".js", ".css", ".html"))):
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if name.endswith(exts):
                path = os.path.join(folder, name)
                try:
                    out[path] = os.stat(path).st_mtime_ns
                except OSError:
                    pass
    try:
        out[texts.PATH] = os.stat(texts.PATH).st_mtime_ns     # text.md: pushed to the page on save
    except OSError:
        pass
    return out


def dev_reload(changed):
    """Reload game modules touched by `changed` (paths). Returns (reloaded, errors, restart).

    Everything from the first changed module onward is reloaded, because later
    modules can capture values from earlier ones when they load (default
    arguments that read rules, for example)."""
    import importlib
    names = {os.path.splitext(os.path.basename(p))[0] for p in changed if p.endswith(".py")}
    restart = "__init__" in names
    first = next((i for i, n in enumerate(RELOADABLE) if n in names), None)
    reloaded, errors = [], []
    if first is not None:
        for name in RELOADABLE[first:]:
            try:
                importlib.reload(globals()[name])
                reloaded.append(name)
            except Exception as exc:          # a half-saved file: keep going, try again on the next save
                errors.append(f"{name}.py: {exc}")
        apply_language()
        reset_worlds()
    return reloaded, errors, restart


# ---------------------------------------------------------------------------
# Game window
# ---------------------------------------------------------------------------

class EmpireWindow(QDialog):
    _creating = False       # a Create request is on its way (a second click waits for it)

    def __init__(self, parent=None):
        # A plain window, not a dialog: only those get full screen and maximize buttons.
        super().__init__(parent or mw, Qt.WindowType.Window)
        self.setWindowTitle("Realm Empires")
        self.setMinimumSize(820, 560)
        self._restore_place()

        self.web = AnkiWebView(self)
        self.web.onEsc = self._on_escape
        self.web.set_bridge_command(self.on_bridge, self)
        self._public_games = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.web)

        # The map and rules tables never change mid-game; they are sent once and
        # cached client-side so the 5-second refresh stays small.
        self._static_seed = None
        self._load_page()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(5000)
        # Opening the window always fetches the latest; after that the timer paces it.
        QTimer.singleShot(300, lambda: get_sync_manager().request_sync(force=True))

        # Debug mode: pick up edits to the game code and page as they're saved.
        self._dev_timer = None
        if debug_enabled():
            self._dev_times = dev_file_times()
            self._dev_timer = QTimer(self)
            self._dev_timer.timeout.connect(self._dev_poll)
            self._dev_timer.start(1000)

    # -- size, position and full screen -------------------------------------
    def _restore_place(self):
        """Open the way the window was last left, full screen included."""
        self.resize(1180, 780)
        try:
            place = mw.pm.profile.get(WINDOW_KEY)
            if place:
                self.restoreGeometry(place)      # Qt brings it back if its screen is gone
        except Exception:
            pass

    def save_place(self):
        try:
            mw.pm.profile[WINDOW_KEY] = self.saveGeometry()
        except Exception:
            pass

    def _on_escape(self):
        """Anki closes a window on Escape. Here it shuts what is open in the game
        first, then leaves full screen, and only then closes."""
        def after(used):
            if used or _open_window is not self:
                return
            if self.isFullScreen():
                self.setWindowState(self.windowState() & ~Qt.WindowState.WindowFullScreen)
                self._free_main_window()
            else:
                self.close()

        self.web.evalWithCallback("!!(window.RE && RE.escUsed)", after)

    def _free_main_window(self):
        """On Windows and Linux, Anki's full screen shortcut also hides the main
        window's menu bar, whichever window it was used in: bring it back."""
        try:
            if getattr(mw, "fullscreen", False) and not mw.isFullScreen():
                mw.fullscreen = False
                mw.show_menubar()
        except Exception:
            pass

    # -- page ---------------------------------------------------------------
    def _load_page(self):
        with open(os.path.join(ADDON_DIR, "web", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        for name in ("style.css", "terrain.js", "structures.js", "pictures.js", "map3d.js", "models3d.js", "wonders3d.js", "cities3d.js", "world3d.js", "app.js"):
            with open(os.path.join(ADDON_DIR, "web", name), encoding="utf-8") as fh:
                token = "/*__%s__*/" % name.split(".")[0].upper()
                html = html.replace(token, fh.read())
        html = html.replace("__LANDS__", "/_addons/%s/web/lands.webp" % mw.addonManager.addonFromModule(__name__))
        html = html.replace("__HOME_MAP__", "/_addons/%s/web/home_map.jpg" % mw.addonManager.addonFromModule(__name__))
        self._look = look.current()
        html = html.replace("/*__LOOK__*/", look.script(self._look) + (
            "" if get_config().get("map_3d", True) else ";window.RE_MAP3D=false;")
            + ";window.RE_MAPSTYLE=%s;" % json.dumps(map_style())
            + ("window.RE_HIRES=%s;" % hires_files() if map_style() == "hires" else "")
            + ("" if city_window else "window.RE_NO_CITY=1;"))
        self.web.stdHtml(html, context=self)
        QTimer.singleShot(120, self.push_state)

    def refresh_look(self):
        """Follow Anki's dark mode and Elemental's theme when they change."""
        now = look.current()
        if now != self._look:
            self._look = now
            self.web.eval(look.script(now))

    def _dev_poll(self):
        now = dev_file_times()
        changed = [p for p, t in now.items() if self._dev_times.get(p) != t]
        self._dev_times = now
        if not changed:
            return
        reloaded, errors, restart = dev_reload(changed)
        web = [p for p in changed if os.path.dirname(p).endswith("web")]
        self._static_seed = None
        if web:
            self._load_page()
        else:
            self.push_state()
        notes = []
        if reloaded:
            notes.append("reloaded " + ", ".join(reloaded))
        if web:
            notes.append("reloaded the page")
        if texts.PATH in changed:
            notes.append("updated text from text.md")
        if errors:
            notes.append("couldn't reload " + "; ".join(errors))
        if restart:
            notes.append("__init__.py changed: restart Anki for that part")
        if notes:
            _tell(["Realm Empires dev: " + "; ".join(notes)], own=True)

    def _tick(self):
        self.refresh_look()
        data = save_data()
        changed = bool(maybe_rollover(data))
        changed = bool(process_new_reviews(data)) or changed
        if data.get("sandbox") and data.get("sandbox_bots") and data.get("status") == "active":
            # Sandbox opponents are real computer players, played here instead of
            # on the server: keep them level with the reviews you've done.
            try:
                def played():
                    return [(e.get("day"), e.get("reviews_today")) for e in data["sandbox_bots"].values()]
                before = played()
                log_all(data, devtools.step_ai_rivals(data, debug_env()))
                if played() != before:
                    check_victory(data)
                    changed = True
            except Exception:
                feedback.print_error()
        real = real_data()
        if real is not data:
            # Practising: your real game still changes day and scores your reviews.
            changed = bool(maybe_rollover(real)) or changed
            changed = bool(process_new_reviews(real)) or changed
        if changed:
            flush()
        mgr = get_sync_manager()
        mgr.active = True
        if real.get("status") == "lobby":
            mgr.mode = "lobby"
        elif self.isActiveWindow():
            mgr.mode = "active"
        else:
            mgr.mode = "background"
        mgr.request_sync()
        # Working out the page's state holds the window up for a moment, so only when
        # something is new. Once a minute in any case, but not in the middle of a drag.
        seen, now = self._pushed, self._mark()
        if seen is None or now != seen[0]:
            self.push_state()
        elif time.time() - seen[1] > 60 and QApplication.mouseButtons() == Qt.MouseButton.NoButton:
            self.push_state()

    _countries = None   # what the picker last heard from the server
    _pushed = None      # what the page last heard: (mark, when)

    def _mark(self):
        """Changes when anything the page shows may have."""
        real = real_data()
        try:
            return (pickle.dumps(save_data(), 5), real.get("status"), EmpireWindow._net_jobs > 0,
                    repr(self._public_games), repr(self._countries), server_url())
        except Exception:
            return time.time()

    # -- state --------------------------------------------------------------
    def build_state(self, include_static=True):
        global _held
        data = save_data()
        world = get_world(data)
        _held = (data, world)
        try:
            return EmpireWindow._build_state(self, data, world, include_static)
        finally:
            _held = None

    def _build_state(self, data, world, include_static):
        empire = data.get("empire")
        payload = {
            "status": data.get("status", "none"),
            "code": data.get("code"),
            "uid": data.get("uid"),
            "name": data.get("name"),
            "targetDays": data.get("target_days", rules.TARGET_GAME_DAYS),
            "rivals": data.get("rivals", []),
            "host": data.get("host"),
            "maxPlayers": data.get("max_players"),
            "claims": data.get("claims", {}),
            "wondersTaken": data.get("wonders_taken", {}),
            "log": (data.get("log") or [])[-40:],
            "syncError": data.get("last_sync_error"),
            "serverUrl": server_url(),
            "tutorialSeen": bool(data.get("tutorial_seen")),
            "resultsSeen": bool(data.get("results_seen")),
            "news": updates.unseen(real_data(), net.VERSION),
            "settings": settings_view(data),
            "debug": debug_enabled(),
            "sandbox": bool(data.get("sandbox")),
            "practice": bool(data.get("practice")),
            "focusUnit": data.pop("focus_unit", None),
            # Practising during a real game: the bar offers the way back to it.
            "parkedGame": (data is not real_data()
                           and real_data().get("status") in ("lobby", "active")),
            # Sandbox opponents' day (they can be simulated ahead of you) and how
            # many days the Simulate rivals button has played in all.
            "sandboxRivals": ({"day": max(e.get("day", 1) for e in data["sandbox_bots"].values()),
                               "simulated": data.get("rival_days_simulated", 0)}
                              if data.get("sandbox") and data.get("sandbox_bots") else None),
            "publicGame": bool(data.get("public_game")),
            "publicGames": None if self._public_games is None else list(self._public_games),
            "countries": self._countries,
            "netBusy": EmpireWindow._net_jobs > 0,
        }
        if payload["debug"]:
            payload["snapshots"] = devtools.list_snapshots(debug_env())
        if payload["status"] == "finished" and empire:
            payload["results"] = {
                "standings": standings(data),
                "winner": data.get("winner"),
                "reason": data.get("win_reason") or "time",
                "provinceFrontier": bool(data.get("province_frontier")),
                "pairedProvinces": bool(data.get("paired_provinces")),
                "provinceObjectives": bool(data.get("province_objectives")),
                "territoryFrontier": bool(data.get("territory_frontier")),
                "target": rules.WONDER_VICTORY_COUNT,
                "targets": victory_targets(data),
                "sandbox": bool(data.get("sandbox")),
                "code": data.get("code"),
                "targetDays": data.get("target_days"),
                "daysPlayed": max(1, min(empire.get("day", 1) - 1,
                                         data.get("target_days") or empire.get("day", 1))),
                "me": {
                    "reviews": empire.get("reviews_total", 0),
                    "cities": len(empire.get("cities", [])),
                    "pop": sum(c["pop"] for c in empire.get("cities", [])),
                    "techs": len(empire["techs"]["researched"]),
                    "buildings": len(state.all_buildings(empire)),
                    "wonders": [rules.WONDERS[w]["name"] for w in empire.get("wonders", [])
                                if w in rules.WONDERS],
                    "eurekas": len(empire.get("eurekas", [])),
                    "naturalWonders": len(empire.get("natural_wonders") or []),
                    "villages": len(empire.get("villages") or []),
                    "culture": round(empire["resources"].get("culture", 0)),
                    "land": state.land_count(data.get("uid"), world) if world else 0,
                },
            }
        if include_static:
            # Games started before 0.19 retain Cartography's original Survey
            # Office unlock, and never display the new Surveying branch.
            texts.data()
            survey_branch = bool(data.get("survey_branch"))
            buildings = rules.BUILDINGS if survey_branch else {
                **rules.BUILDINGS,
                "survey_office": {**rules.BUILDINGS["survey_office"], "tech": "cartography"},
            }
            if empire and state.library_growth(empire):
                buildings = dict(buildings, library=dict(buildings["library"], desc=library_desc(empire)),
                                 hospital=dict(buildings["hospital"], desc=hospital_desc(empire)))
            techs = (rules.TECHS if data.get("survey_before_carto") else {
                key: ({**spec, "reqs": ["sailing"]} if key == "cartography" else spec)
                for key, spec in rules.TECHS.items()
                if survey_branch or key != "surveying"
            })
            techs = {k: v for k, v in techs.items()
                     if k not in rules.GATED_TECHS or data.get(rules.GATED_TECHS[k])}
            if not data.get("trial_phases") and "masonry" in techs:
                techs = dict(techs, masonry={**techs["masonry"], "reqs": ["pottery"]})   # before 0.46
            if not data.get("rules_052") and "acoustics" in techs:
                techs = dict(techs, acoustics={**techs["acoustics"], "reqs": ["printing_press"]})   # before 0.52
            if not data.get("rules_052") and data.get("works") and "printing_press" in techs:
                techs = dict(techs, printing_press={**techs["printing_press"], "reqs": ["heritage"]})   # its Opera House
            if not data.get("tangible_eurekas"):
                techs = {
                    key: ({**spec, "eureka": {
                        "id": rules.LEGACY_EUREKAS[key],
                        "desc": texts.data().get("eureka." + rules.LEGACY_EUREKAS[key], ""),
                    }} if key in rules.LEGACY_EUREKAS else spec)
                    for key, spec in techs.items()
                }
            elif not data.get("challenging_eurekas"):
                techs = {
                    key: ({**spec, "eureka": {
                        "id": rules.EUREKAS_021[key],
                        "desc": texts.data().get("eureka." + rules.EUREKAS_021[key], ""),
                    }} if key in rules.EUREKAS_021 else spec)
                    for key, spec in techs.items()
                }
            elif empire:
                shown_techs = {}
                for key, spec in techs.items():
                    eureka_id = rules.eureka_id(empire, key)
                    target = rules.eureka_target(empire, eureka_id)
                    shown_techs[key] = {
                        **spec,
                        "eureka": ({"id": eureka_id,
                                    "desc": texts.t("eureka." + eureka_id, target=target)}
                                   if eureka_id else None),
                    }
                techs = shown_techs
            payload["rules"] = {
                "buildings": buildings,
                "units": rules.UNITS,
                # Wonders this game has (the Hanging Gardens are 0.44+).
                "wonders": {k: v for k, v in rules.WONDERS.items()
                            if not empire or state.wonder_in_game(empire, k)},
                "techs": techs,
                "spySurcharge": rules.SPY_TECH_SURCHARGE * state.science_unit(empire),
                "spyRevoltTiles": rules.SPY_REVOLT_TILES,
                "spyRevoltUpkeep": int(round(rules.SPY_REVOLT_UPKEEP * 100)),
                # 0.47+ games (pillage): a revolt also damages districts.
                "spyRevoltBuildings": rules.SPY_REVOLT_BUILDINGS if data.get("pillage") else 0,
                "terrain": rules.TERRAIN,
                "resources": rules.RESOURCES,
                "improvements": {k: (dict(state.improvement_spec(empire, k), desc=state.improvement_desc(empire, k))
                                     if state.improvement_spec(empire, k) != rules.IMPROVEMENTS[k]
                                     else rules.IMPROVEMENTS[k]) for k in rules.IMPROVEMENTS},
                # 0.52+: Craftsmanship adds to one of a Homestead's yields (state.craft_kinds).
                "craftOneKind": True,
                "improvementUpgrades": rules.IMPROVEMENT_UPGRADES,
                "volcanoSoil": rules.VOLCANO_SOIL,
                "volcanoFertile": rules.VOLCANO_FERTILE,
                "naturalWonders": rules.NATURAL_WONDERS,
                "countries": state.countries.COUNTRIES,
                "riverTileSides": rules.RIVER_TILE_SIDES,
                "wonderHelpTech": rules.WONDER_HELP_TECH,
                # What one Builder charge puts into a build (state.help_amount).
                "buildHelp": round(rules.BUILD_HELP_PRODUCTION * state.prod_unit(empire)) if empire else None,
                # Before 0.41: Trade goods needs no tech, and there's nothing else to convert into.
                "projects": (rules.PROJECTS if data.get("city_projects") else {
                    k: (dict(v, tech=None) if k == "trade" else v)
                    for k, v in rules.PROJECTS.items() if k not in ("scholarships", "festival")}),
                "goldStipend": rules.GOLD_DAILY_STIPEND,
                "landGoldPerCulture": rules.LAND_GOLD_PER_CULTURE,
                "futureSciencePerPoint": rules.FUTURE_SCIENCE_PER_POINT * state.science_unit(empire),
                "scienceFinalTech": rules.SCIENCE_FINAL_TECH,
                "scienceProject": rules.SCIENCE_PROJECT,
                "cityMinDistance": rules.CITY_MIN_DISTANCE,
                "tileRenown": {"nature": rules.NATURE_TILE_CULTURE, "wonder": rules.WONDER_TILE_CULTURE,
                                "wonderMax": rules.WONDER_TILE_CULTURE_MAX},
                "workRadius": rules.CITY_WORK_RADIUS,
                "text": texts.data(),
                "thumbed": thumb_done(),
                "language": {"now": texts.language(), "chosen": chosen_language(), "all": texts.LANGS},
                "updates": updates.RELEASES,
            }
            if empire:
                payload["rules"].update(tile_display(empire, payload["rules"]["techs"]))
                payload["rules"].update(prod_par_display(empire, payload["rules"]["buildings"],
                                                         payload["rules"]["techs"]))
                payload["rules"].update(science_display(empire, payload["rules"]))
                if data.get("wonder_land"):
                    payload["rules"].update(wonder_land_display(payload["rules"]["naturalWonders"], bool(data.get("new_lands")), state.science_unit(empire),
                                                                bool(data.get("wonder_craft"))))
                if state.walking_spies(empire) and "covert_operation" in (payload["rules"].get("projects") or {}):
                    projects = dict(payload["rules"]["projects"])
                    projects["covert_operation"] = dict(projects["covert_operation"], desc=spy_project_desc(empire))
                    payload["rules"]["projects"] = projects
                if state.trial_phases(empire):
                    # 0.46+: Precision Oncology's Counter-intelligence; Spies and
                    # Warriors described as they now work.
                    techs = dict(payload["rules"]["techs"])
                    fin = state.counter_intel_tech(empire)
                    if fin in techs and not state.spy_missions(empire):    # 0.56+: it unlocks the Bureau
                        techs[fin] = dict(techs[fin], desc=texts.t("techbonus.precision_oncology_046"),
                                          short=texts.t("techshort.precision_oncology_046"))
                    payload["rules"]["techs"] = techs
                    payload["rules"]["units"] = {k: dict(v, desc=unit_desc(empire, k))
                                                 for k, v in rules.UNITS.items()}
                if state.pillage_game(empire):
                    # 0.47+: no Walls building (Masonry fortifies tiles instead), and
                    # none this game's rules retired (the Hall of Records in Works games).
                    payload["rules"]["buildings"] = {k: v for k, v in payload["rules"]["buildings"].items()
                                                     if k != "walls" and state.building_in_game(empire, k)}
                    techs = dict(payload["rules"]["techs"])
                    if rules.FORTIFY_TECH in techs:
                        techs[rules.FORTIFY_TECH] = dict(techs[rules.FORTIFY_TECH],
                                                         desc=texts.t("techbonus.masonry_047"),
                                                         short=texts.t("techshort.masonry_047"))
                    payload["rules"]["techs"] = techs
                    payload["rules"]["units"] = {k: dict(v, desc=unit_desc(empire, k))
                                                 for k, v in payload["rules"]["units"].items()}
                    payload["rules"]["pillageGold"] = rules.PILLAGE_GOLD
                if state.trial_unlocks(empire):
                    payload["rules"].update(trial_display(empire, payload["rules"]))
                if int(empire.get("volcanoes") or 0) >= rules.VOLCANO_LEVEL_ASH:
                    # 0.48+: eruptions drop ash two tiles out.
                    payload["rules"]["ashSoil"] = rules.ASH_SOIL
                    payload["rules"]["ashFallMult"] = rules.ASH_FALL_MULT
                if state.dear_techs(empire):
                    # 0.45+: deeper techs cost more; the page reads its prices from here.
                    payload["rules"]["techs"] = {
                        k: dict(spec, cost=state.tech_price(empire, k))
                        for k, spec in payload["rules"]["techs"].items()}
            if data.get("new_lands"):
                payload["rules"].update(new_lands_display(empire, payload["rules"]))
            if data.get("country_craft") and empire:
                payload["rules"].update(special_display(empire, payload["rules"]))
            elif countries_open():
                payload["rules"]["specials"] = specials_table()          # to choose from
        # Only the lobby shows it (your daily target). It took ~0.4s on a 60k-card
        # collection, mostly counting leeches, and the open window redraws every 5s.
        payload["snapshot"] = self._snapshot() if payload["status"] == "none" else {}
        if payload["status"] == "none":
            payload["history"] = list(reversed(data.get("history") or []))

        if empire:
            payload["empire"] = empire
            visible = state.visible_tiles(empire, world) if world else set()
            payload["visibleTiles"] = sorted(visible)
            if world:
                seen = data.get("seen") or {}
                data["seen"] = state.remember_rivals(seen, empire, world, data.get("rivals"), visible)
            payload["seen"] = data.get("seen") or {"cities": {}, "land": {}}
            # Your own roads. Never sent to anyone else (see net.public_empire),
            # because nobody else can use them.
            payload["roads"] = list(empire.get("roads") or [])
            payload["lesson"] = lesson.view(data, empire, world, rival_info(data)) if data.get("practice") else None
            payload["advisor"] = advisor_view(data, empire, world)
            payload["practiceDay"] = lesson.day_view(data) if data.get("practice") and not payload["lesson"] else None
            if payload["lesson"]:
                empire["popups"] = []             # nothing pops up over a lesson
            undo = data.get("undo_move")
            if undo and (empire.get("reviews_today", 0) != undo["reviews"]
                         or empire.get("move_ticks_today", 0) != undo["ticks"]):
                data.pop("undo_move", None)       # reviews since: the move stands
                undo = None
            payload["undoMove"] = (state.item_name(empire, "unit", undo["unit"]["type"]) if undo else None)
            # Land tonight's upkeep would let go if the day ended now; the map
            # flashes it red until enough reviews or gold save it.
            payload["upkeepRisk"] = (state.upkeep_at_risk(empire, world, upkeep_target(data),
                                                          data.get("pending_tiles") or {})
                                     if world and data.get("status") == "active" and not payload["lesson"] else [])
            # A Satellite outlines every rival border and the ring just outside it.
            # The ring is explored, not owned: you see the ground, not their units.
            sat_land, sat_ring = state.revealed_land(empire, world) if world else ({}, set())
            payload["revealed"] = {"land": sat_land, "ring": sorted(sat_ring)}
            if sat_land:
                seen_tiles = set(empire.get("explored") or [])
                empire["explored"] = sorted(seen_tiles | set(sat_land) | sat_ring)
            payload["kit"] = state.kits.view(empire, world)
            payload["pace"] = yields.pace(empire.get("reviews_today", 0),
                                          empire["baseline"])
            payload["available"] = state.available_techs(empire)
            payload["researchOrder"] = state.research_plan(empire)
            payload["techSurcharge"] = round(state.tech_surcharge(empire))
            payload["eurekaDiscount"] = rules.eureka_discount(state.empire_effects(empire),
                                                              state.dear_techs(empire))
            payload["spiedTechs"] = sorted(empire.get("spied") or {}) if empire.get("espionage") else []
            payload["spyTechMult"] = rules.SPY_TECH_MULT
            payload["effects"] = state.empire_effects(empire)
            left = hud.queue_left(empire, world) if world else {}
            payload["cityInfo"] = [self._city_info(empire, world, c, left.get(c["id"]))
                                   for c in empire["cities"]]
            # What each culture building makes now, for its tile's hover.
            payload["districtYields"] = hud.district_yields(empire, world) if world else {}
            # 0.56.11: which cities still have a Cultural Mission ("uid:q,r" done) and what one earns.
            payload["missions"] = {"done": list(empire.get("cultural_missions") or []),
                                   "renown": state.mission_renown(empire)}
            payload["unitInfo"] = self._unit_info(data, empire, world)
            payload["nextDone"] = next_done(empire, world)
            # Cards until the tech being studied is learned (None while science goes to the Trial).
            tech = hud.research(empire, world) or {}
            current = empire["techs"].get("current")
            payload["techLeft"] = tech.get("left") if current and tech.get("name") == rules.TECHS[current]["name"] else None
            payload["race"] = {
                "target": rules.WONDER_VICTORY_COUNT,
                "scienceVictory": bool(data.get("science_victory")),
                "sustainableFrontier": bool(data.get("sustainable_frontier")),
                "provinceFrontier": bool(data.get("province_frontier")),
                "pairedProvinces": bool(data.get("paired_provinces")),
                "provinceObjectives": bool(data.get("province_objectives")),
                "territoryFrontier": bool(data.get("territory_frontier")),
                "provinceTarget": rules.PROVINCES_TO_WIN,
                "uniqueWonders": bool(data.get("unique_wonders")),
                "targets": victory_targets(data),
                "renownLead": rules.renown_lead(len([p for p in data.get("rivals") or []
                                                     if not p.get("dormant")]) or data.get("max_players")),
                "copyPenalty": rules.WONDER_COPY_PENALTY,
                "wonderCulture": rules.WONDER_CULTURE_PER_DAY,
                "takeMult": rules.TILE_TAKE_MULT,
                "players": standings(data),
                "firsts": data.get("wonders_taken") or {},
                # 0.55.4+ games have no last day to count down to (they run until someone wins).
                "daysLeft": (0 if state.paced_lengths(empire)
                             else max(0, (data.get("target_days") or 0) - empire.get("day", 1) + 1)),
                "goldMinProgress": rules.WONDER_GOLD_MIN_PROGRESS,
                "intel": race_intel(data, empire),
                "spy": state.spy_status(empire),
                "spyPending": sorted(data.get("pending_spies") or {}),
            }
            if world:
                payload["land"] = self._land_info(data, empire, world)
            limit = state.treasury_limit(empire)
            payload["treasuryLimit"] = None if limit == float("inf") else round(limit)
            # Today's gold allowance (state.pay_stipend): what's come in so far,
            # out of the whole day's at your usual reviews, bonuses included.
            payload["goldAllowance"] = None if not state.gold_allowance(empire) else {
                "paid": round(empire.get("stipend_paid", 0.0)),
                "total": round(rules.GOLD_DAILY_STIPEND
                               * (1.0 + state.review_effects(empire, world).get("gold_mult", 0.0)))}
            payload["staying"] = data.get("staying") or {}
            payload["idleCities"] = [c["id"] for c in state.idle_cities(empire)]
            trial_city, trial_entry = state.victory_project_entry(empire)
            payload["scienceTrial"] = {
                "on": bool(state.science_trial(empire)),
                "focused": empire.get("science_focus") == "trial",
                # Open to research (science-trial games keep it with the empire).
                "queued": trial_entry is not None,
                "name": state.trial_name(empire),
                "progress": (round(trial_entry.get("progress", 0.0)) if trial_entry else
                             round(state.item_cost(empire, "project", rules.SCIENCE_PROJECT))
                             if empire.get("mission_complete") else 0),
                "cost": round(state.queued_item_cost(empire, trial_entry) if trial_entry else
                              state.item_cost(empire, "project", rules.SCIENCE_PROJECT)),
                "left": tech.get("left") if empire.get("science_focus") == "trial" and trial_entry else None,
                "complete": bool(empire.get("mission_complete")),
                "phase": state.PHASE_NUMERALS.get(state.trial_phase(empire)) or "",
                **trial_view(empire),
            }
            payload["stations"] = sorted(state.station_tiles(empire))
            payload["mint"] = state.mint_status(empire)
            payload["lab"] = state.lab_status(empire)
            payload["works"] = state.works_status(empire)
            if payload["works"]:
                # Works pay at the production pace (state.pay_works): half past
                # your usual day, like the tiles' production.
                _share, prod_share = hud.next_tile_shares(empire)
                payload["works"]["paceShare"] = prod_share
            payload["perTick"] = hud.per_tick(empire, world) if world else None
            payload["halfPastDay"] = state.half_past_day(empire)    # 0.54+: everything halves at once
            payload["pacedLengths"] = state.paced_lengths(empire)   # 0.55.4+: no last day, the length is a pace
            # What tiles pay in this game, so the map shows a tile's real yield.
            payload["tileMult"] = dict(zip(("food", "prod"), state.tile_mults(empire)))
            fund_ok, fund_why = state.can_fund_research(empire)
            fund_culture = state.empire_effects(empire).get("culture_to_sci", 0.0)
            fund_city = state.helix_city(empire) if fund_culture else None
            payload["fund"] = fund_city and {
                "cityId": fund_city["id"], "city": fund_city["name"], "ok": fund_ok, "why": fund_why,
                "culture": round(fund_culture),
                "science": round(fund_culture / rules.HELIX_CULTURE_TO_SCI * state.science_unit(empire)),
                "left": state.fund_uses_left(empire),
            }
            payload["movement"] = {
                "reviewsPerStep": round(state.tick_size(empire) / state.steps_per_tick("settler", empire)),
                "perDay": int(round(10 * state.steps_per_tick("settler", empire) * state.step_speed(empire))),
                # What the page needs to show how far a unit can go and when it arrives.
                "tickSize": state.tick_size(empire),
                "banked": state.banked_reviews(empire),
                "perTick": {t: state.steps_per_tick(t, empire) for t in rules.UNITS},
                "roadOnto": state.empire_roads(empire).onto,
                "roadLink": state.empire_roads(empire).link,
                "seaLink": rules.ROAD_LINK_COST,
                "river": rules.RIVER_MOVE_COST,
                "landDetour": rules.LAND_DETOUR,
                "byCard": state.quick_units(empire),
                "sail": state.travel_level(empire) if data.get("new_lands") else 0,
                "scoutMoves": state.unit_lifetime(empire, "scout"),
            }
        if world and world.get("new_lands"):
            # Where no unit can go: over these wonders, or between the sea and these cliffs.
            cliffs, walls = mapgen.barriers(world)
            ports = {mapgen.key(c["q"], c["r"]) for c in (empire or {}).get("cities") or ()}
            theirs = set((empire or {}).get("rival_walls") or ())           # China's Great Wall
            payload["cliffs"], payload["walls"] = sorted(cliffs - ports), sorted(walls | theirs)
            payload["greatWall"] = sorted(theirs | set(((empire or {}).get("kit") or {}).get("wall") or ()))
        if world and world.get("floods"):
            payload["flooded"] = [k for k, t in world["tiles"].items() if t.get("flooded")]
            payload["silt"] = [k for k, t in world["tiles"].items() if t.get("silt")]
            payload["floodSoon"] = state.flood_warning(empire, world) if empire else []
        if world:
            # Villages nobody has reached yet. Sent every time: they disappear.
            payload["villages"] = [k for k in world.get("villages") or [] if world["tiles"][k].get("village")]
            if data.get("pillage"):
                # Pillaged land (0.47+): tile -> uid of who did it ("" if unknown),
                # sent every time. "pending" is our own, not confirmed yet.
                by = {str(p.get("id")): p.get("by") for p in data.get("pillages") or []}
                by["pending"] = data.get("uid")
                payload["pillaged"] = {k: (by.get(str(t["pillaged"])) or "")
                                       for k, t in world["tiles"].items() if t.get("pillaged")}
            if world.get("volcanoes"):
                # Scorched land changes with eruptions and repairs: sent every time.
                payload["scorched"] = {k: t["scorched"] for k, t in world["tiles"].items() if t.get("scorched")}
                payload["fertile"] = [k for k, t in world["tiles"].items() if t.get("fertile")]
                # The ash ring (0.48+): falling today, or settled into +food.
                payload["ashfall"] = [k for k, t in world["tiles"].items() if t.get("ashfall")]
                payload["ashSoil"] = [k for k, t in world["tiles"].items() if t.get("ash_soil")]
                # Only what has happened: when a volcano erupts next is kept from
                # the page, so nobody can plan around it.
                payload["volcanoes"] = {k: {"last": world["tiles"][k].get("erupted")}
                                        for k in world["volcanoes"]}
            if include_static:
                # Only what the page draws: elevation and moisture are
                # generation internals and nearly doubled the payload.
                payload["map"] = {
                    "width": world["width"], "height": world["height"],
                    "tiles": {k: {"q": t["q"], "r": t["r"], "col": t["col"],
                                  "row": t["row"], "terrain": t["terrain"],
                                  "resource": t["resource"], "river": t["river"],
                                  "owner": t.get("owner"), "improvement": t.get("improvement"),
                                  "upgraded": bool(t.get("upgraded")),
                                  "chopped": bool(t.get("chopped")),
                                  "natural_wonder": t.get("natural_wonder"),
                                  "near_wonder": t.get("near_wonder"),
                                  **({"wonder_land": True} if t.get("wonder_land") else {}),
                                  **({"volcano": True} if t.get("volcano") else {}),
                                  **({"pass": True} if t.get("pass") else {}),
                                  **({"lake": True} if t.get("lake") else {}),
                                  **({"floodplain": True} if t.get("floodplain") else {}),
                                  **({"volcanic_soil": True} if t.get("volcanic_soil") else {}),
                                  **({"ash_ring": True} if t.get("ash_ring") else {}),
                                  **({"yield_var": t["yield_var"]} if t.get("yield_var") else {}),
                                  **({"river_sides": t["river_sides"]} if t.get("river_sides") else {}),
                                  **({"flow": t["river_to"]} if t.get("river_to") else {})}
                              for k, t in world["tiles"].items()},
                    # 0.57+ maps: [tile, tile, water] for each side a river runs along.
                    **({"rivers": world["rivers"]} if "rivers" in world else {}),
                }
            else:
                # Only the mutable half of the map needs resending.
                payload["tileOwners"] = {
                    k: t.get("owner") for k, t in world["tiles"].items() if t.get("owner")
                }
                payload["tileChanges"] = {
                    k: {"terrain": t["terrain"], "improvement": t.get("improvement"), "chopped": True if t.get("chopped") else False,
                        "upgraded": bool(t.get("upgraded")), **({"peaks": t["peaks"]} if t.get("peaks") else {})}
                    for k, t in world["tiles"].items() if t.get("improvement") or t.get("chopped")
                }
        return payload

    def _snapshot(self):
        now = time.time()
        if _snapshot_cache["data"] is None or now - _snapshot_cache["t"] > 60:
            try:
                _snapshot_cache["data"] = collection_stats.snapshot(mw.col)
            except Exception:
                _snapshot_cache["data"] = {}
            _snapshot_cache["t"] = now
        return _snapshot_cache["data"]

    def _next_payout(self, empire, world, city):
        if not world:
            return {}
        ty = state.tile_tick_yields(empire, world, city)
        share, prod_share = hud.next_tile_shares(empire)
        shares = {"food": share, "prod": prod_share, "gold": share, "culture": prod_share, "renown": share}
        out = {k: ty.get(k, 0.0) * sh for k, sh in shares.items()}
        out["half"] = [k for k, sh in shares.items() if 0 < sh < 1]     # paid at half (the ½ tag)
        # Renown also comes from the Works housed here, at the production pace
        # (state.pay_works), as the top bar counts it.
        works = state.city_works_renown_per_tick(empire, city)
        if works:
            out["renown"] += works * prod_share
            if 0 < prod_share < 1 and "renown" not in out["half"]:
                out["half"].append("renown")
        # And the science its Library and other science buildings add.
        out["science"] = hud.city_science(empire, world, city) + ty.get("science", 0.0) * share
        if out["science"] and "science" in hud.half_keys(empire, world):
            out["half"].append("science")
        return out

    def _city_info(self, empire, world, city, left=None):
        local = state.city_local_production(city, empire)
        mult = state.city_production_multiplier(city)
        reach = sorted(state.work_candidates(empire, world, city, include_taken=True)) if world else []
        elsewhere = state.worked_elsewhere(empire, city)
        workable = [k for k in reach if k not in elsewhere]
        movable = [k for k in reach if k in elsewhere]
        return {
            "id": city["id"],
            # Worked tiles pay this much every MOVE_TICK_FRACTION of your reviews.
            "tileTick": state.tile_tick_yields(empire, world, city) if world else {},
            # What the next payout pays, as the top bar counts it (half production
            # and culture past your usual day), and how many cards away.
            "tileNext": self._next_payout(empire, world, city),
            "payoutCards": max(1, int(round(state.tile_tick_size(empire)))),
            "palace": state.palace_prod(empire, city),   # 0.50+: the capital's Palace
            "tileTickPercent": int(round(rules.MOVE_TICK_FRACTION * 100)),
            "tilePayoutsPerDay": round(state.tiles_per_day() * (1.0 if state.wheel_steps(empire) else
                                       1.0 + state.empire_effects(empire).get("move_speed", 0.0))),
            "localProduction": local,
            "productionMultiplier": mult,
            "focused": (not state.tile_production(empire)
                        and city["id"] == empire.get("production_focus")),
            "canFocus": not state.tile_production(empire),
            "growthNeed": state.food_to_grow(city["pop"], empire),
            # Which tiles this city's citizens may be put on, so the map can
            # offer them. The centre and any district are already left out.
            "workable": workable,
            "movable": movable,       # worked by another of your cities: can move here
            "locked": state.locked_tiles(city),
            "tileFocus": city.get("tile_focus"),
            "queueCosts": [state.queued_item_cost(empire, q) for q in city["queue"]],
            "queueLeft": left or [],         # cards until each is done
            # Site rules differ by wonder. Keep them per city as well: every
            # owned city may build a wonder if it has a matching nearby tile.
            "wonderSites": ({iid: state.wonder_site_options(empire, world, city, iid)
                             for iid in rules.WONDERS}
                            if empire.get("wonder_sites") and world else None),
            "buildingSites": ({iid: state.building_site_options(empire, world, city, iid)
                                for iid in rules.BUILDINGS}
                               if empire.get("spatial_buildings") and world else None),
            # 0.69+: of those, the ones a natural wonder makes better.
            "wonderBeside": ({iid: keys for iid in rules.BUILDINGS
                              if (keys := state.wonder_sites(empire, world, city, iid))}
                             if empire.get("spatial_buildings") and world else {}),
            "specialBest": self._special_best(empire, world, city),
            "buildable": self._buildable(empire, city),
        }

    def _special_best(self, empire, world, city):
        """{building: tiles} where your country's own building would count the most beside it."""
        spec = state.special(empire)
        if not world or spec.get("kind") != "building":
            return {}
        counts = {k: state.beside_count(empire, world, k)
                  for k in state.building_site_options(empire, world, city, spec["base"])}
        most = max(counts.values(), default=0)
        return {spec["base"]: [k for k, n in counts.items() if n == most]} if most else {}

    def _land_info(self, data, empire, world):
        """Every tile near your cities you could buy or take, and why not for the rest."""
        rivals, fresh = rival_info(data), fresh_claims(data)
        tiles = {}
        seen = set()
        centres = [(c["q"], c["r"], rules.CLAIM_RADIUS + 1) for c in empire.get("cities", [])]
        centres += [(o["q"], o["r"], rules.OUTPOST_REACH) for o in empire.get("outposts") or []]
        for cq, cr, radius in centres:
            for q, r in mapgen.workable_tiles(cq, cr, radius):
                k = mapgen.key(q, r)
                if k in seen or k not in world["tiles"]:
                    continue
                seen.add(k)
                ok, why, cost, owner = state.check_claim(empire, world, k, rivals, fresh,
                                                         ignore_cost=True)
                if ok:
                    tiles[k] = {"ok": True, "cost": cost, "take": owner is not None}
                elif owner != empire["uid"]:
                    tiles[k] = {"ok": False, "why": why}
        fortifiable = state.fortifiable_tiles(empire, world)
        return {
            "upkeep": state.upkeep_status(empire, world, upkeep_target(data)),
            "provinces": (state.frontier_provinces(empire, world, rivals)
                          if data.get("province_frontier") else []),
            "provinceTarget": rules.PROVINCES_TO_WIN,
            "fortifyCost": state.fortify_cost(empire),
            "fortifiable": fortifiable,
            "tiles": tiles,
            "claimCost": min((v["cost"] for v in tiles.values()
                              if v.get("ok") and not v.get("take")),
                             default=state.claim_cost(empire)),
            "takeCost": min((v["cost"] for v in tiles.values()
                             if v.get("ok") and v.get("take")),
                            default=state.claim_cost(empire, taking=True)),
            "pending": sorted(data.get("pending_tiles") or {}),
            "owned": state.land_count(empire["uid"], world),
            "claimRadius": rules.CLAIM_RADIUS,
            "takeCooldownHours": rules.TAKE_COOLDOWN_HOURS,
        }

    def _unit_info(self, data, empire, world):
        explored = set(empire.get("explored") or [])
        out = {}
        for u in empire.get("units", []):
            info = {"eta": None, "path": []}
            if u["type"] == "settler" and empire.get("cities") and not data.get("lesson"):
                info["spots"] = [mapgen.key(*s) for s in advisor.city_spots(empire, world, u)]
            if u["type"] == "builder":
                info["options"] = state.builder_options(empire, world, u)
            elif u["type"] == rules.CAPTURE_UNIT:
                info["options"] = state.warrior_options(empire, world, u, rival_info(data))
            elif u["type"] == "warrior":
                ok, why, target = state.cultural_mission_option(
                    empire, world, u, rival_info(data))
                info["mission"] = {
                    "ok": ok, "why": why,
                    "city": target.get("name") if target else None,
                    "renown": target.get("renown") if target else None,
                    "foreign": bool(target and target.get("foreign")),
                    "extra": state.special(empire, "polymath").get("extra"),
                }
            own = state.kits.unit_option(empire, u, world)
            if own:
                info["own"] = own

            if u.get("goal"):
                path = state.planned_path(empire, world, u, explored)
                if path:
                    info["path"] = [mapgen.key(*p) for p in path]
                info["eta"] = state.reviews_until_arrival(empire, world, u)
            out[u["id"]] = info
        return out

    def _buildable(self, empire, city):
        out = []
        world = get_world()
        base = hud.per_tick_raw(empire, world, nominal=True) if world else None
        prod_next = (state.tile_tick_yields(empire, world, city)["prod"] * hud.next_tile_shares(empire)[1]
                     if world else 0.0)
        for kind, table in (("unit", rules.UNITS), ("building", rules.BUILDINGS),
                            ("wonder", rules.WONDERS), ("project", rules.PROJECTS)):
            for iid, spec in table.items():
                if kind == "building" and iid == "survey_office" and not empire.get("territory_frontier"):
                    continue
                if kind == "building" and iid == "mint" and not state.gold_land(empire):
                    continue
                if kind == "building" and iid == "walls" and state.pillage_game(empire):
                    continue        # 0.47+: fortify tiles with gold instead
                if kind == "building" and spec.get("works_only") and not state.works_game(empire):
                    continue
                if kind == "building" and spec.get("capital_only") and not state.is_capital(empire, city):
                    continue        # the Royal Gallery: the capital's list only
                if kind == "building" and not state.building_in_game(empire, iid):
                    continue        # 0.49+ Archives and Museums; the Hall of Records before
                if kind == "wonder" and not state.wonder_in_game(empire, iid):
                    continue
                if (state.is_conversion(kind, iid) and iid != "trade"
                        and not state.city_projects(empire)):
                    continue
                if kind == "project" and spec.get("victory") and state.science_trial(empire):
                    continue        # researched from the tech tree, not built
                if kind == "unit" and spec.get("from_project"):
                    continue        # a Spy comes from a Covert Operation

                ok, why = state.can_build(empire, city, kind, iid, get_world())
                # 0.49+: Envoys are bought with culture, never queued.
                culture_buy = kind == "unit" and iid == "warrior" and state.works_game(empire)
                if culture_buy:
                    need = spec.get("tech")
                    ok = not need or need in empire["techs"]["researched"]
                    why = "" if ok else texts.t("build.needs_tech", tech=rules.TECHS[need]["name"])
                # Unlocked, but there's no tile it can go on yet: the page shows
                # these apart from what still needs a tech.
                no_site = bool(not ok and why and kind in ("building", "wonder") and why == (
                    state.building_site_reason(empire, get_world(), city, iid) if kind == "building"
                    else state.site_reason(empire, get_world(), city, iid)))
                out.append({
                    "kind": kind, "id": iid, "name": state.item_name(empire, kind, iid),
                    "cost": state.item_cost(empire, kind, iid), "ok": ok, "why": why,
                    "noSite": no_site,
                    "progress": state.item_progress(city, kind, iid),
                    "desc": (building_desc(empire, iid) if kind == "building" else
                             wonder_desc(empire, iid) if kind == "wonder" else
                             unit_desc(empire, iid) if kind == "unit" else
                             spy_project_desc(empire) if spec.get("spy") else
                             texts.t("project.%s_rate" % iid, amount=_whole_num(round(state.converted(empire, city, iid, 10.0), 1)))
                             if state.is_conversion(kind, iid) else spec.get("desc", "")),
                    # The Spy is a project (it repeats, and the Spy walks out) but reads as a unit.
                    **({"section": "unit"} if kind == "project" and spec.get("spy") else {}),
                    "victories": list(spec.get("victories") or ()),
                    "placement": (state.wonder_placement_desc(iid, empire) if kind == "wonder" else
                                  state.building_placement_desc(iid, empire)
                                  if kind == "building" and empire.get("spatial_buildings") else ""),
                    "beside": (craft_text(world["tiles"][there[0]], iid) if kind == "building" and world
                               and (there := state.wonder_sites(empire, world, city, iid)) else None),
                    "gold": state.purchase_cost(empire, city, kind, iid),
                    # Trade goods and the like keep a tally of what they made, not production waiting.
                    "saved": 0 if state.is_conversion(kind, iid) else state.shelved_progress(city, kind, iid),
                    # Retained for legacy-game UI; unique-wonder games disable copies entirely.
                    "copy": kind == "wonder" and iid in (empire.get("rival_wonders") or []),
                    # Already have it: no point previewing where it could go.
                    "repeatable": kind == "building" and state.repeatable(iid),
                    "culture": state.envoy_culture(empire) if culture_buy else None,
                    # 0.56.4: the waiting Works it would give a slot to.
                    "houses": state.houses_waiting(empire, iid) if kind == "building" else [],
                    "built": ((iid in (city.get("buildings") or []) or iid in (city.get("damaged") or {}))
                              and not state.repeatable(iid) if kind == "building" else
                              iid in (empire.get("wonders") or []) if kind == "wonder" else False),
                })
                # What it would add in this city now, per 10% of your reviews.
                if kind in ("building", "wonder") and not out[-1]["built"] and base:
                    out[-1]["gain"] = hud.build_gain(empire, world, city, kind, iid, base)
                # And what this city's next payout of production would turn into.
                if state.is_conversion(kind, iid) and prod_next and state.tile_production(empire):
                    out[-1]["gain"] = {spec["converts"]: round(state.converted(empire, city, iid, prod_next), 1)}
        return out

    def push_state(self):
        data = save_data()
        seed = data.get("seed")
        if seed is not None:       # Korea: prices follow what rivals know
            seed = (seed, len((data.get("empire") or {}).get("worthies") or ()))
        static = self._static_seed != seed or seed is None
        try:
            st = self.build_state(include_static=static)
            focus = take_focus()
            if focus:
                st["uiFocus"] = focus      # opened from the review readout: go to it
            payload = json.dumps(st)
        except Exception:
            feedback.print_error()
            return
        self._static_seed = seed
        self._pushed = (self._mark(), time.time())
        self.web.eval(f"window.RE && RE.setState({payload});")

    # -- bridge -------------------------------------------------------------
    def on_bridge(self, message):
        if not message.startswith("re:"):
            return None
        try:
            cmd = json.loads(message[3:])
        except ValueError:
            return None
        if cmd.get("action") == "map_picture":
            save_map_picture(save_data(), cmd.get("image"))
            return None
        if cmd.get("action") == "open_city":
            if city_window:
                city_window.show()
            return None
        if str(cmd.get("action")).startswith("feedback_"):
            self._feedback(cmd)         # nothing in the game changes: no new state to draw
            return None
        feedback.note_action(cmd)
        try:
            self._dispatch(cmd)
        except Exception as exc:
            feedback.print_error()
            self._toast(texts.x("Something went wrong: {error}", error=exc))
        self.push_state()
        return None

    def _feedback(self, cmd):
        """The report form: what its details list says, and sending it."""
        def tell(reply):
            try:
                self.web.eval(f"window.RE && RE.feedback({json.dumps(reply)});")
            except Exception:
                pass                    # the window was closed meanwhile

        try:
            data, kind = save_data(), cmd.get("kind")
            # Sending uses the very list the form was given, even if something happened since.
            asked = getattr(self, "_report_rows", None)
            if cmd["action"] == "feedback_send" and asked and asked[0] == kind:
                rows = asked[1]
            else:
                rows = feedback.details(kind, data, map_params(data), cmd.get("view"))
                self._report_rows = (kind, rows)
        except Exception:
            feedback.print_error()
            kind, rows = cmd.get("kind"), []
        if cmd["action"] == "feedback_info":
            return tell({"kind": kind, "rows": rows})
        if cmd["action"] == "feedback_send":
            message = str(cmd.get("message") or "")
            shown = rows if cmd.get("details") else None

            def done(future):
                try:
                    error = future.result()
                except Exception:
                    error = "failed"
                tell({"sent": not error, "error": error})
            net.run_apart(lambda: feedback.send(kind, message, shown), done)

    def _toast(self, message):
        log(save_data(), message)
        if lesson.current(save_data()):
            return                      # the lesson's own card is doing the talking
        if message:
            _tell([message], own=True)

    def _dispatch(self, cmd):
        action = cmd.get("action")
        data = save_data()
        empire = data.get("empire")
        world = get_world(data)

        if action == "debug":
            return self._debug(cmd)
        if action == "refresh":
            get_sync_manager().request_sync(force=True)
            return
        if action == "tutorial_done":
            data["tutorial_seen"] = True
            flush()
            return
        if action == "news_seen":
            real_data()["news_seen"] = net.VERSION
            flush()
            return
        if action == "practice_start":
            return self._practice_start(cmd.get("name") or data.get("name") or texts.x("Player"),
                                        2 if cmd.get("lesson") == 2 else 1, bool(cmd.get("fresh")))
        if action == "practice":
            if cmd.get("what") == "end" and practicing():
                leave_game(save_data())
                if not cmd.get("quiet"):
                    self._toast(texts.t("practice.ended_back" if real_data().get("status") in
                                        ("lobby", "active") else "practice.ended"))
            self.push_state()
            return
        if action == "lesson":
            if practicing() and empire:
                lesson.command(data, cmd, lesson_env(data))
                empire["score"] = state.compute_score(empire)
                check_victory(data)
                flush()
            self.push_state()
            return
        if action == "advisor":
            advisor.command(data, cmd)
            if cmd.get("what") == "mode":
                real_data()["advisor_mode"] = data.get("advisor_mode")      # asked once, for every game
            flush()
            self.push_state()
            return
        if action == "create_game":
            return self._create_game(int(cmd.get("players", 2)),
                                     int(cmd.get("days", rules.TARGET_GAME_DAYS)),
                                     cmd.get("name") or texts.x("Player"),
                                     int(cmd.get("bots") or 0), cmd.get("level"),
                                     bool(cmd.get("public")), cmd.get("country"))
        if action == "set_name":
            name = " ".join(str(cmd.get("name") or "").split())[:24]
            if name:
                data["name"] = name
                flush()
            self.push_state()
            return
        if action == "language":
            set_language(cmd.get("code"))
            self._static_seed = None        # the rules carry the text: send them again
            self.push_state()
            return
        if action == "setting":
            name, value = cmd.get("name"), cmd.get("value")
            if name == "review":
                set_hud_on(bool(value))
            elif name == "corner":
                set_hud_corner(value)
            elif name == "home":
                set_home_card(value)
            self.push_state()
            return
        if action == "map_view":
            config = dict(get_config())
            config["map_3d"] = not cmd.get("strategy")
            mw.addonManager.writeConfig(__name__, config)
            return
        if action == "map_style":
            if cmd.get("style") in MAP_STYLES:
                config = dict(get_config())
                config["map_style"] = cmd["style"]
                mw.addonManager.writeConfig(__name__, config)
            return
        if action == "hires":
            self.web.eval("window.RE.hires(%s)" % hires_files())
            return
        if action == "thumbs_up":
            thumbs_up()
            self.push_state()
            return
        if action == "copy_code":
            if data.get("code"):
                QApplication.clipboard().setText(data["code"])
            return
        if action == "list_public_games":
            return self._list_public_games()
        if action == "add_bot":
            return self._change_bots("add", cmd.get("level"))
        if action == "remove_bot":
            return self._change_bots("remove", cmd.get("bot"))
        if action == "join_game":
            return self._join_game(cmd.get("code", ""), cmd.get("name") or "Player", cmd.get("country"))
        if action == "list_countries":
            return self._list_countries(cmd.get("code"), bool(cmd.get("quiet")))
        if action == "buy_country":
            return self._buy_country(cmd.get("item"))
        if action == "choose_country":
            return self._choose_country(cmd.get("country"))
        if action == "start_game":
            return self._start_game()
        if action == "leave_game":
            return self._leave_game()
        if action == "stay":
            # Units told to stay where they are (id -> tile), so nothing asks about them.
            told = cmd.get("units") if isinstance(cmd.get("units"), dict) else {}
            data["staying"] = {u["id"]: told[u["id"]] for u in (empire or {}).get("units") or []
                               if told.get(u["id"]) == mapgen.key(u["q"], u["r"])}
            flush()
            push_hud()
            return
        if action == "results_seen":
            if not data.get("results_seen"):
                data["results_seen"] = True
                flush()
                push_hud()
            return
        if action == "dismiss_popup":
            if empire and empire.get("popups"):
                empire["popups"].pop(0)
                flush()
            return

        if not empire or data.get("status") != "active":
            self._toast(texts.t("game.over") if data.get("status") == "finished"
                        else texts.t("game.not_started"))
            return

        # Doing anything else ends the chance to take back the last move.
        undo = data.pop("undo_move", None)
        if action == "undo_move":
            self._toast(undo_move(empire, undo))
        elif action == "found_city":
            ok, msg = state.found_city(empire, world, int(cmd["q"]), int(cmd["r"]),
                                       cmd.get("name"))
            if ok:
                self._consume_settler(empire, int(cmd["q"]), int(cmd["r"]))
            self._toast(msg)
        elif action == "focus_city":
            city = self._city(empire, cmd.get("cityId"))
            if city and not state.tile_production(empire):
                empire["production_focus"] = city["id"]
                self._toast(texts.t("city.focused", city=city["name"]))
        elif action == "set_worked":
            city = self._city(empire, cmd.get("cityId"))
            if city and world:
                said = state.set_worked(empire, world, city, mapgen.key(int(cmd["q"]), int(cmd["r"])),
                                        bool(cmd.get("on")))[1]
                if said:
                    self._toast(said)
        elif action == "auto_worked":
            city = self._city(empire, cmd.get("cityId"))
            if city and world:
                state.auto_worked(empire, world, city)
        elif action == "tile_focus":
            city = self._city(empire, cmd.get("cityId"))
            if city and world:
                state.set_tile_focus(empire, world, city, cmd.get("focus"))
        elif action == "use_builder":
            self._toast(state.use_builder(empire, world, cmd.get("unitId"), cmd.get("do"))[1])
        elif action == "pillage":
            self._toast(pillage(data, world, cmd.get("unitId"))[1])
        elif action == "science_focus":
            if cmd.get("on") and state.trial_unlocks(empire) and state.trial_entry(empire) is not None:
                msg = state.list_research(empire, state.phase_item(state.trial_done(empire) + 1), now=True)[1]
                self._toast(" ".join([msg] + [m for m in state.spend_saved_science(empire) if m]))
            else:
                self._toast(state.set_science_focus(empire, bool(cmd.get("on")))[1])
        elif action == "trial_pick":
            self._toast(state.choose_trial_pick(empire, str(cmd.get("pick") or ""))[1])
        elif action == "fund_research":
            self._toast(state.fund_research(empire, world)[1])
        elif action == "mint_gold":
            self._toast(state.mint_gold(empire)[1])
        elif action == "run_experiments":
            self._toast(state.run_experiments(empire, world)[1])
        elif action == "commission_work":
            city = self._city(empire, cmd.get("cityId"))
            if city:
                self._toast(state.commission_work(empire, city, cmd.get("kind"), gold=bool(cmd.get("gold")))[1])
        elif action == "buy_envoy":
            city = self._city(empire, cmd.get("cityId"))
            if city:
                ok, msg = state.buy_envoy(empire, world, city)
                self._toast(texts.t("works.envoy_bought", cost=state.envoy_culture(empire)) if ok else msg)
        elif action == "plant_outpost":
            self._toast(state.plant_outpost(empire, world, cmd.get("unitId"), rival_info(data))[1])
        elif action == "queue":
            city = self._city(empire, cmd.get("cityId"))
            if city:
                ok, msg = state.queue_item(empire, city, cmd["kind"], cmd["id"], world, cmd.get("site"))
                self._toast(msg)
        elif action == "unqueue":
            city = self._city(empire, cmd.get("cityId"))
            if city:
                self._toast(state.unqueue_item(empire, city,
                                               int(cmd.get("index", -1)))[1])
                state.reassign_worked(empire, world, city)
        elif action == "queue_first":
            city = self._city(empire, cmd.get("cityId"))
            if city:
                msg = state.queue_first(empire, city, int(cmd.get("index", -1)))[1]
                if msg:
                    self._toast(msg)
        elif action == "purchase":
            city = self._city(empire, cmd.get("cityId"))
            if city:
                self._toast(state.purchase(empire, world, city, cmd["kind"], cmd["id"],
                                           cmd.get("currency", "gold"))[1])
        elif action == "research":
            old = empire.get("science_focus") == "trial" and not state.trial_unlocks(empire)     # the trial isn't on the list there
            add = cmd.get("how") == "add" and not old
            ok, msg = state.list_research(empire, cmd["id"], now=not add)
            if ok and old:
                empire["science_focus"] = None      # picking a tech moves research back to the tree
            if ok:
                msg = " ".join([msg] + [m for m in state.spend_saved_science(empire) if m])
            if msg:
                self._toast(msg)
        elif action in ("research_up", "research_drop"):
            ok, msg = (state.raise_research if action == "research_up" else state.drop_research)(empire, cmd.get("id"))
            if ok and (state.trial_unlocks(empire) or empire.get("science_focus") != "trial"):
                msg = " ".join([msg] + [m for m in state.spend_saved_science(empire) if m]).strip()
            if msg:
                self._toast(msg)
        elif action == "clear_goal":
            state.clear_research(empire)
        elif action == "move_unit":
            before = move_snapshot(empire, cmd.get("unitId"))
            # Lesson 1: the Settler arrives at once, so the lesson isn't spent waiting.
            walker = state.find_unit(empire, cmd.get("unitId")) if (data.get("lesson") or {}).get("n") == 1 else None
            banked = walker.get("moves_left", 0) if walker else 0
            if walker:
                walker["moves_left"] = 999
            ok, msg = state.send_unit(empire, world, cmd.get("unitId"), int(cmd["q"]), int(cmd["r"]))
            if walker and state.find_unit(empire, walker["id"]):
                walker["moves_left"] = banked
            self._toast(msg)
            if ok and before and move_undoable(empire, before):
                data["undo_move"] = before
        elif action == "auto_explore":
            u = state.find_unit(empire, cmd.get("unitId"))
            if u and u["type"] == "spy" and data.get("practice"):
                # Practice: it goes looking for a rival's city, and stops once it sees one.
                caps = [c for c in map(state.rival_capital, rival_info(data)) if c]
                u["seek"] = list(min(caps, key=lambda c: mapgen.distance((u["q"], u["r"]), c))) if caps else None
            self._toast(state.set_auto_explore(empire, world, cmd.get("unitId"),
                                               bool(cmd.get("on")))[1])
        elif action == "cultural_mission":
            self._toast(state.conduct_cultural_mission(
                empire, world, cmd.get("unitId"), rival_info(data), cmd.get("extra"))[1])
        elif action == "kit":
            said = state.kits.act(empire, world, cmd)[1]          # a country's own unit or power (0.70+)
            if said:
                self._toast(said)
        elif action == "stop_unit":
            u = state.find_unit(empire, cmd.get("unitId"))
            if u:
                u["goal"], u["auto"] = None, False
                self._toast(texts.t("unit.stopped", unit=state.item_name(save_data()["empire"], "unit", u["type"])))
        elif action == "fortify_tile":
            self._toast(state.fortify_tile(empire, world, mapgen.key(int(cmd["q"]), int(cmd["r"])))[1])
        elif action == "claim_tile":
            self._toast(claim_tile(data, world, mapgen.key(int(cmd["q"]), int(cmd["r"])))[1])
        elif action == "send_spy":
            self._send_spy(data, empire, cmd)
        elif action == "spy_mission":
            # 0.56+: a Spy sets off on a mission picked in the Espionage section.
            rival = next((r for r in rival_info(data) if r["uid"] == str(cmd.get("uid") or "")), None)
            ok, msg = state.send_spy_mission(empire, get_world(data), rival, str(cmd.get("mission") or ""),
                                             str(cmd.get("site") or ""), cmd.get("unitId") or None)
            self._toast(msg)
        else:
            return

        log_all(data, settle_discoveries(data, world))
        empire["score"] = state.compute_score(empire)
        record_world_deltas(data, world)
        check_victory(data)
        note = treasury_notice(data)
        if note:
            self._toast(note)
        flush()
        get_sync_manager().request_sync(force=True)

    def _send_spy(self, data, empire, cmd):
        """Spend a spy on a rival. The server decides which tech it hits, so
        nothing is applied here beyond holding the request until it answers.
        0.45+: the nearest free Spy sets off for their capital instead."""
        uid = str(cmd.get("uid") or "")
        if state.walking_spies(empire):
            rival = next((r for r in rival_info(data) if r["uid"] == uid), None)
            self._toast(state.send_spy_to_capital(empire, get_world(data), rival)[1])
            return
        name = next((r.get("name") for r in standings(data) if r.get("uid") == uid), None)
        ok, msg, request = state.send_spy(empire, uid, name)
        if ok and request:
            data.setdefault("pending_spies", {})[uid] = name or uid
        self._toast(msg)

    # -- practice game ----------------------------------------------------------
    # A small local game against one Easy computer, on pretend cards (lesson.py).
    # It is the sandbox underneath (nothing reaches the server), opened to everyone.
    # Always the same map, picked for learning: a river capital with farmland,
    # forest, a marsh and stone close by, sites in its first land for a Library,
    # Granary and Watchtower, and two natural wonders four tiles out.
    PRACTICE_SEED = 1332

    def _practice_start(self, name, n=1, fresh=False):
        real = real_data()
        real["tutorial_seen"] = True
        if real.get("practice_game") and fresh:
            real.pop("practice_game")
            reset_worlds()
        if real.get("practice_game"):
            lesson.start(real["practice_game"], n)
            real["practice_game"]["status"] = "active"
            flush()
            self.push_state()
            return
        # A game of its own inside the save: your real game (if any) carries on
        # underneath, scoring your reviews and syncing as usual.
        data = {"uid": real.get("uid"), "name": real.get("name") or name}
        real["practice_game"] = data
        devtools.sandbox_new(data, debug_env(), {"players": 2, "days": rules.TARGET_GAME_DAYS, "name": name,
                                                 "seed": self.PRACTICE_SEED, "no_volcanoes": True,
                                                 "baseline": lesson.BASELINE})
        data.update({"practice": True, "tutorial_seen": True, "advisor_mode": "full"})
        for bot in (data.get("sandbox_bots") or {}).values():
            bot["baseline"] = lesson.BASELINE
        data["empire"]["resources"]["gold"] = 12.0      # the first tile, and a little for its upkeep
        lesson.start(data, n)
        data["log"] = []        # the test game's own first line
        log(data, texts.t("practice.started"))
        flush()
        self.push_state()

    def _debug(self, cmd):
        if not debug_enabled():
            self._toast("Debug mode is off. Turn it on in the add-on's config.")
            return
        data = save_data()
        try:
            msg = devtools.run(cmd.get("op"), cmd.get("args") or {}, data, debug_env())
        except devtools.DebugError as exc:
            self._toast(str(exc))
            return
        world = get_world(data)
        empire = data.get("empire")
        if empire and world:
            log_all(data, settle_discoveries(data, world))
            empire["score"] = state.compute_score(empire)
            record_world_deltas(data, world)
            check_victory(data)
        log(data, "[debug] " + msg)
        _tell([msg], own=True)
        flush()
        if not data.get("sandbox"):
            get_sync_manager().request_sync(force=True)

    def _city(self, empire, city_id):
        for c in empire["cities"]:
            if c["id"] == city_id:
                return c
        self._toast(texts.t("city.gone"))
        return None

    def _consume_settler(self, empire, q, r):
        for u in empire.get("units", []):
            if u["type"] == "settler" and (u["q"], u["r"]) == (q, r):
                empire["units"].remove(u)
                return
        for u in empire.get("units", []):
            if u["type"] == "settler":
                empire["units"].remove(u)
                return

    # -- lobby actions ------------------------------------------------------
    def _baseline(self):
        try:
            return collection_stats.compute_baseline(mw.col)
        except Exception:
            return rules.BASELINE_FLOOR

    _net_jobs = 0             # requests a button is waiting for

    def _run_net(self, fn, on_ok, label, on_fail=None, quiet=False):
        EmpireWindow._net_jobs += 1

        def work():
            try:
                return ("ok", fn())
            except net.SyncError as exc:
                return ("err", texts.x(str(exc)))
            except Exception as exc:
                return ("err", texts.x(label + " failed: {error}", error=exc))

        def done(future):
            try:
                kind, payload = future.result()
            except Exception as exc:
                kind, payload = "err", str(exc)
            EmpireWindow._net_jobs = max(0, EmpireWindow._net_jobs - 1)
            if kind == "ok":
                on_ok(payload)
            else:
                _start_afresh(real_data())
                if on_fail:
                    on_fail()
                if not quiet:
                    self._toast(payload)
            self.push_state()

        net.run_apart(work, done)

    def _adopt_game(self, data, resp, baseline, name, days, targets, joined=False):
        """Store a create, code-join, or browse-join response."""
        if data.get("code") and data["code"] != resp["code"]:
            # A second answer for another game (a double-clicked Create): start
            # it from a clean save. Its land, claims and log used to carry over,
            # so the new game began owning the first game's starting tiles.
            clear_game(data)
        data.update({
            "code": resp["code"], "seed": resp["seed"], "slot": resp["slot"],
            "status": resp.get("status") or "lobby", "name": name,
            "host": resp.get("host") or data.get("uid"),
            "rivals": resp.get("players") or [],
            "target_days": resp.get("target_days", days),
            "win_culture": resp.get("win_culture") or targets.get("renown"),
            "win_tiles": resp.get("win_tiles") or targets.get("frontier"),
            "wonder_sites": bool(resp.get("wonder_sites", True)),
            "science_victory": bool(resp.get("science_victory", True)),
            "unique_wonders": bool(resp.get("unique_wonders", True)),
            "spatial_buildings": bool(resp.get("spatial_buildings", True)),
            "expanded_biomes": bool(resp.get("expanded_biomes", True)),
            "varied_terrain": bool(resp.get("varied_terrain", False)),
            "resource_rarity": bool(resp.get("resource_rarity", False)),
            "border_rivers": bool(resp.get("border_rivers", False)),
            "more_wonders": bool(resp.get("more_wonders", False)),
            "more_resources": bool(resp.get("more_resources", False)),
            "wonder_land": bool(resp.get("wonder_land", False)),
            "wonder_craft": bool(resp.get("wonder_craft", False)),
            "country_craft": bool(resp.get("country_craft", False)),
            "country_kit": bool(resp.get("country_kit", False)),
            "long_pace": bool(resp.get("long_pace", False)),
            "start_countries": resp.get("start_countries"),
            "country": _my_country(data.get("uid"), resp.get("players")),
            "new_lands": bool(resp.get("new_lands", False)),
            "wonder_ground": bool(resp.get("wonder_ground", False)),
            "foxglove_spread": bool(resp.get("foxglove_spread", False)),
            "foxglove_few": bool(resp.get("foxglove_few", False)),
            "sustainable_frontier": bool(resp.get("sustainable_frontier", False)),
            "province_frontier": bool(resp.get("province_frontier", False)),
            "paired_provinces": bool(resp.get("paired_provinces", False)),
            "province_objectives": bool(resp.get("province_objectives", False)),
            "territory_frontier": bool(resp.get("territory_frontier", False)),
            "survey_branch": bool(resp.get("survey_branch", False)),
            "survey_before_carto": bool(resp.get("survey_before_carto", False)),
            "tangible_eurekas": bool(resp.get("tangible_eurekas", False)),
            "challenging_eurekas": bool(resp.get("challenging_eurekas", False)),
            "random_eurekas": bool(resp.get("random_eurekas", False)),
            "full_eureka_pools": bool(resp.get("full_eureka_pools", False)),
            "tiered_eurekas": bool(resp.get("tiered_eurekas", False)),
            "gold_land": bool(resp.get("gold_land", False)),
            "tile_production": bool(resp.get("tile_production", False)),
            "improvement_upgrades": bool(resp.get("improvement_upgrades", False)),
            "city_projects": bool(resp.get("city_projects", False)),
            "volcanoes": int(resp.get("volcanoes") or 0),
            "prod_par": bool(resp.get("prod_par", False)),
            "no_peak_sites": bool(resp.get("no_peak_sites", False)),
            "dear_techs": bool(resp.get("dear_techs", False)),
            "trial_phases": bool(resp.get("trial_phases", False)),
            "works": bool(resp.get("works", False)),
            "capital_boost": bool(resp.get("capital_boost", False)),
            "wheel_steps": bool(resp.get("wheel_steps", False)),
            "rules_052": bool(resp.get("rules_052", False)),
            "half_past_day": bool(resp.get("half_past_day", False)),
            "paced_lengths": bool(resp.get("paced_lengths", False)),
            "science_rework": bool(resp.get("science_rework", False)),
            "cheap_works": bool(resp.get("cheap_works", False)),
            "double_science": bool(resp.get("double_science", False)),
            "trial_unlocks": bool(resp.get("trial_unlocks", False)),
            "level_pace": float(resp.get("level_pace") or 1.0),
            "spy_missions": bool(resp.get("spy_missions", False)),
            "pillage": bool(resp.get("pillage", False)),
            "espionage": bool(resp.get("espionage", False)),
            "public_game": bool(resp.get("public")),
            "max_players": resp.get("max_players"),
            "map_w": resp.get("map_w"), "map_h": resp.get("map_h"),
            "server_day_key": resp.get("server_day_key"),
        })
        reset_worlds()
        begin_empire(data, baseline, name)
        log(data, texts.t("game.joined", code=resp["code"]) if joined
            else texts.t("game.created", code=resp["code"]))
        flush()

    def _create_game(self, players, days, name, bots=0, level=None, public=False, country=None):
        data = save_data()
        if EmpireWindow._creating or data.get("code"):
            return            # one game at a time: a second click made a second game
        EmpireWindow._creating = True
        baseline = self._baseline()
        client = net.Client(server_url())
        bots = max(0, min(bots, players - 1))

        def ok(resp):
            EmpireWindow._creating = False
            self._adopt_game(data, resp, baseline, name, days, targets)
            if bots and not any(p.get("bot") for p in resp.get("players") or []):
                log(data, texts.t("game.no_bots"))
            if data["status"] == "active":
                log(data, texts.t("game.started_vs_computer"))
            flush()

        map_w, map_h = mapgen.size_for_players(players)
        targets = new_game_targets(players, days, map_w, map_h)

        def create():
            try:
                return client.create(data["uid"], name, baseline, players, days,
                                     map_w, map_h, rules.WONDER_VICTORY_COUNT,
                                     targets["renown"], targets["frontier"], True,
                                     bots=bots, bot_level=level, start=bots == players - 1,
                                     public=public, country=country)
            except Exception:
                EmpireWindow._creating = False
                raise

        self._run_net(create, ok, "Creating the game")

    def _list_public_games(self):
        data = save_data()
        client = net.Client(server_url())
        self._public_games = None

        def ok(resp):
            self._public_games = resp.get("games") or []

        def fail():
            self._public_games = []

        self._run_net(lambda: client.public_games(data["uid"]), ok, "Finding public games", fail)

    def _change_bots(self, how, arg):
        """Add a computer player (arg: difficulty) or remove one (arg: its uid)."""
        data = save_data()
        if not data.get("code") or data.get("status") != "lobby":
            return
        client = net.Client(server_url())

        def ok(resp):
            data["rivals"] = resp.get("players") or data.get("rivals") or []
            data["host"] = resp.get("host") or data.get("host")
            if resp.get("status") == "active":
                game_went_live(data)
                homelands(data, resp)
                data["status"] = "active"
                log(data, texts.t("game.started"))
            flush()

        if how == "add":
            fn = lambda: client.add_bot(data["uid"], data["code"], arg)
        else:
            fn = lambda: client.remove_bot(data["uid"], data["code"], arg)
        self._run_net(fn, ok, "Changing the computer players")

    def _buy_country(self, item):
        """Open the page to pay on. The country unlocks once the server hears it's paid."""
        uid, client = real_data()["uid"], net.Client(server_url())        # never a practice game's own
        wallets = purchase_ids() or purchase_ids([uuid.uuid4().hex])

        def ok(resp):
            if str(resp.get("url") or "").startswith("https://"):
                openLink(resp["url"])
            elif resp.get("free"):               # the beta: it's open already
                self._list_countries((self._countries or {}).get("for"), True)

        self._run_net(lambda: client.buy(uid, item, wallets), ok, "Opening the shop")

    def _list_countries(self, code, quiet=False):
        """What the picker needs from the server: countries closed to you, and those
        taken in the game you're joining. `for`: which game this answers for."""
        data = real_data()
        client, wallets = net.Client(server_url()), purchase_ids()
        code = str(code or "").strip().upper()
        if not quiet:       # asked again while a purchase is open: keep what's shown
            self._countries = None

        def ok(resp):
            self._countries = dict(resp, **{"for": code})
            if set(resp.get("wallets") or []) - set(wallets):
                purchase_ids(resp["wallets"])
            if resp.get("full") and not quiet:
                self._toast(texts.t("land.full"))

        def fail():
            if not quiet:
                self._countries = {"for": code, "error": True}

        def ask():
            try:
                return client.countries(data["uid"], code or None, wallets)
            except net.SyncError as exc:
                if str(exc) == "no such game":
                    raise net.SyncError(texts.t("join.wrong_code"))
                if str(exc) == "server returned 404":        # a server from before 0.69 has no countries
                    if code:
                        return {"choose": False}
                    raise net.SyncError("The game server doesn't have countries yet.")
                raise

        self._run_net(ask, ok, "Finding the countries", fail, quiet)

    def _choose_country(self, country):
        """Play another country: only while the game waits for players."""
        data = save_data()
        if data.get("status") != "lobby" or country == data.get("country"):
            return
        client = net.Client(server_url())

        def ok(resp):
            data["rivals"] = resp.get("players") or data.get("rivals") or []
            data["country"] = _my_country(data.get("uid"), data["rivals"])
            baseline = (data.get("empire") or {}).get("baseline") or self._baseline()
            data["world_deltas"], data["claims"] = {}, {}
            reset_worlds()
            begin_empire(data, baseline, data.get("name"))       # nothing has happened yet: found it anew
            flush()

        self._run_net(lambda: client.country(data["uid"], data["code"], country), ok, "Choosing a country")

    def _join_game(self, code, name, country=None):
        data = save_data()
        baseline = self._baseline()
        client = net.Client(server_url())

        def ok(resp):
            players = resp.get("max_players") or 2
            days = resp.get("target_days") or rules.TARGET_GAME_DAYS
            map_w = resp.get("map_w") or mapgen.size_for_players(players)[0]
            map_h = resp.get("map_h") or mapgen.size_for_players(players)[1]
            self._adopt_game(data, resp, baseline, name, days,
                             new_game_targets(players, days, map_w, map_h), joined=True)
            if country and data.get("country_craft") and data.get("country") != country:
                self._toast(texts.t("country.was_taken", country=texts.x(country), yours=texts.x(data["country"])))

        def ask():
            try:
                return client.join(data["uid"], name, baseline, code.strip().upper(), country)
            except net.SyncError as exc:
                if str(exc) == "no such game":
                    raise net.SyncError(texts.t("join.wrong_code"))
                raise

        self._run_net(ask, ok, "Joining the game")

    def _start_game(self):
        data = save_data()
        client = net.Client(server_url())

        def ok(resp):
            game_went_live(data)
            homelands(data, resp)
            data["status"] = "active"
            if resp.get("server_day_key") is not None:
                data["server_day_key"] = resp["server_day_key"]
            log(data, texts.t("game.started"))
            flush()

        self._run_net(lambda: client.start(data["uid"], data["code"]), ok, "Starting")

    def _leave_game(self):
        leave_game(save_data())

    # -- lifecycle ----------------------------------------------------------
    def reject(self):
        global _open_window
        self.save_place()
        if self.isFullScreen():
            self._free_main_window()
        self._timer.stop()
        if self._dev_timer is not None:
            self._dev_timer.stop()
        mgr = get_sync_manager()
        mgr.active = False
        _open_window = None
        refresh_home_card()
        try:
            self.web.cleanup()
        except Exception:
            pass
        flush()
        super().reject()


# ---------------------------------------------------------------------------
# Review screen readout (hud.py + web/review_hud.js)
# ---------------------------------------------------------------------------

HUD_CORNERS = ("bottom-left", "bottom-right", "top-left", "top-right")
HUD_DEFAULT_CORNER = "bottom-left"   # away from the answer side of most card layouts
_hud_events = []          # news since the readout last updated
_hud_hidden = False       # "Hide" was clicked; back when Anki restarts
NEWS_SECONDS = 5          # how long news stays in Elemental's Live Stats
_live_news = []           # news waiting for Live Stats; the first is on show
_live_timer = None


def hud_corner():
    """Where the readout goes, or None when it's switched off in the config."""
    value = get_config().get("review_hud", HUD_DEFAULT_CORNER)
    if value is True:
        return HUD_DEFAULT_CORNER
    if not value or value == "off":
        return None
    return value if value in HUD_CORNERS else HUD_DEFAULT_CORNER


def set_hud_corner(corner):
    """Save a corner picked from the readout itself or in Settings, then move it there."""
    if corner not in HUD_CORNERS:
        return
    config = dict(get_config())
    config["review_hud"] = corner
    mw.addonManager.writeConfig(__name__, config)
    push_hud()


def hud_spot():
    """The corner Settings shows: where the readout is, or was when it was switched off."""
    was = get_config().get("review_corner")
    return hud_corner() or (was if was in HUD_CORNERS else HUD_DEFAULT_CORNER)


MAP_STYLES = ("original", "hires", "watercolor", "parchment", "woodblock", "night")


def hires_files():
    """The high resolution map's painter and models, as text for the page."""
    with open(os.path.join(ADDON_DIR, "web", "hires.js"), encoding="utf-8") as fh:
        return json.dumps(fh.read()).replace("</", "<\\/")


def map_style():
    """How the 3D map is painted: a look only."""
    style = get_config().get("map_style")
    return style if style in MAP_STYLES else "original"


def set_hud_on(on):
    """The readout on or off, from Settings. It comes back to the corner it had."""
    global _hud_hidden
    spot, config = hud_spot(), dict(get_config())
    config["review_corner"], config["review_hud"] = spot, spot if on else "off"
    mw.addonManager.writeConfig(__name__, config)
    _hud_hidden = False
    del _live_news[:]
    try:
        if getattr(mw, "state", None) != "review" or getattr(mw, "reviewer", None) is None:
            return
        bridge = _live_stats_bridge()
        if bridge is not None:
            bridge.refresh_live_stats()
        # A card is up behind the game: take the readout off it, or put it on.
        mw.reviewer.web.eval("if (window.REHud) { REHud.remove(); delete window.REHud; }")
        if on:
            script = _hud_script()
            if script:
                mw.reviewer.web.eval(script)
                push_hud()
    except Exception:
        feedback.print_error()


def set_home_card(on):
    """The game's card on Anki's home screen, on or off."""
    config = dict(get_config())
    config["home_card"] = bool(on)
    mw.addonManager.writeConfig(__name__, config)
    refresh_home_card()


def settings_view(data):
    """What the Settings page shows, apart from the language and the map."""
    try:
        bridge = look.elemental()
        inside = bridge is not None and bool(bridge.live_stats_on())
    except Exception:
        inside = False
    return {"review": bool(hud_corner()) and not _hud_hidden, "corner": hud_spot(),
            "inside": inside,           # Elemental's pill carries it: no corner to pick
            "home": get_config().get("home_card", True) is not False,
            "advisor": data.get("advisor_mode")}


def _hud_marks(data):
    empire = data.get("empire") or {}
    world = get_world(data)
    up = state.upkeep_status(empire, world, upkeep_target(data)) if empire and world else None
    return {"reviews": empire.get("reviews_today", 0), "day": empire.get("day"),
            "land_need": up["needReviews"] if up else 0}


def treasury_notice(data):
    """The first time today gold went to waste: a line for the log, and the
    message to show (on the review screen or as a toast). None otherwise."""
    empire = data.get("empire") or {}
    if not empire.pop("treasury_full_note", None):
        return None
    msg = texts.t("game.treasury_full_now", limit=round(state.treasury_limit(empire)))
    log(data, msg)
    return msg


def eruption_notice(data):
    """Eruptions not announced yet (they're in the log already): lines for
    the review screen or a toast."""
    return (data.get("empire") or {}).pop("eruption_notes", None) or []


def _hud_milestones(data, before):
    empire = data.get("empire") or {}
    out = eruption_notice(data)
    note = treasury_notice(data)
    if note:
        out.append(note)
    if before["day"] is not None and empire.get("day", before["day"]) > before["day"]:
        out.append(texts.t("game.day_started", day=empire["day"]))
        return out
    after = {"reviews": empire.get("reviews_today", 0), "usual": empire.get("baseline", 0),
             "prod_par": bool(empire.get("prod_par")), "half_past_day": state.half_past_day(empire)}
    return out + hud.milestones(before, after, before["land_need"])


def hud_summary(data):
    empire = data.get("empire")
    if empire and data.get("status") == "finished" and not data.get("results_seen"):
        # The game is over: the readout says who won until you've seen the results.
        winner = data.get("winner")
        row = next((r for r in standings(data) if r.get("uid") == winner), None)
        reason = data.get("win_reason") or "time"
        return {"over": {"won": bool(winner) and winner == data.get("uid"),
                         "winner": (row or {}).get("name") or "",
                         "reason": reason}}
    if not empire or data.get("status") != "active":
        return None
    world = get_world(data)
    if world is None:
        return None
    return hud.summary(empire, world, standings(data), upkeep_target(data),
                       data.get("target_days") or rules.TARGET_GAME_DAYS, victory_targets(data),
                       data.get("staying"))


def _live_stats_bridge():
    """Elemental's bridge while its Live Stats pill is on: the game joins that one
    pill instead of showing its own. None otherwise."""
    try:
        bridge = look.elemental()
        if bridge is not None and bridge.live_stats_on():
            bridge.add_live_stats("realm_empires", live_stats_part)
            return bridge
    except Exception:
        feedback.print_error()
    return None


def live_stats_part():
    """The game's part of Elemental's Live Stats (it asks on every redraw)."""
    if _hud_hidden or not hud_corner():
        return None
    message = _live_news[0] if _live_news else None
    fills = getattr(look.elemental(), "VERSION", 1) >= 2          # its pill can be all news
    return readout.live_stats(hud_summary(real_data()), message, _yield_icons(), fills, _unit_signs(),
                              (_news_of.get(message) or {}).get("color"))


def _next_live_news():
    """The news on show has had its time: on to the next, or back to normal."""
    del _live_news[:1]
    bridge = _live_stats_bridge()
    if bridge is None or getattr(mw, "state", None) != "review":
        del _live_news[:]
    if _live_news:
        _live_timer.start(NEWS_SECONDS * 1000)
    if bridge is not None:
        bridge.refresh_live_stats()


def _push_live_stats(bridge):
    global _live_timer
    fresh = not _live_news
    _live_news.extend(_hud_events)
    del _hud_events[:]
    # A burst of news shows its latest few, not a backlog; the one on show stays.
    if len(_live_news) > 4:
        _live_news[1:] = _live_news[-3:]
    if _live_news and fresh:
        if _live_timer is None:
            _live_timer = QTimer(mw)
            _live_timer.setSingleShot(True)
            _live_timer.timeout.connect(_next_live_news)
        _live_timer.start(NEWS_SECONDS * 1000)
    bridge.refresh_live_stats()


def push_hud():
    """Refresh the readout if the review screen is up."""
    try:
        corner = hud_corner()
        if (_hud_hidden or not corner or getattr(mw, "state", None) != "review"
                or getattr(mw, "reviewer", None) is None):
            del _hud_events[:]
            return
        bridge = _live_stats_bridge()
        if bridge is not None:
            _push_live_stats(bridge)
            mw.reviewer.web.eval("window.REHud && REHud.update(null);")     # one pill, not two
            return
        summary = hud_summary(real_data())
        # Each message with what it's about, so clicking it opens the game there.
        events = [_news_event(m) for m in _hud_events]
        del _hud_events[:]
        text = {k: v for k, v in texts.data().items() if k.startswith("review.") or k in ("= Science|victory", "= Wonders", "= Renown", "= Frontier", "= top left", "= top right", "= bottom left", "= bottom right")}
        mw.reviewer.web.eval("window.REHud && REHud.update(%s, %s, %s, %s, %s);"
                             % (json.dumps(summary), json.dumps(events), json.dumps(corner), json.dumps(text),
                                json.dumps(look.current()["accent"])))
    except Exception:
        # The readout must never get in the way of reviewing.
        feedback.print_error()


_icons = None


def _yield_icons():
    """The game page's resource icons (style.css), so the review readout draws
    the same ones: {"prod": 'url("data:...")', ...}."""
    global _icons
    if _icons is not None and not debug_enabled():
        return _icons
    import re
    try:
        with open(os.path.join(ADDON_DIR, "web", "style.css"), encoding="utf-8") as f:
            css = f.read()
    except OSError:
        return {}
    out = {}
    for m in re.finditer(r'\.y-(gold|prod|culture|food|sci|renown|land) \.ydot \{[^}]*?(url\("data:[^"]+"\))', css):
        out["science" if m.group(1) == "sci" else m.group(1)] = m.group(2)
    _icons = out
    return out


_signs = None


def _unit_signs():
    """The map's symbol for each unit, as the paths app.js draws (on a 48 grid)."""
    global _signs
    if _signs is None:
        import re
        _signs = {}
        try:
            with open(os.path.join(ADDON_DIR, "web", "app.js"), encoding="utf-8") as f:
                block = re.search(r"var UNIT_SIGNS = \{(.*?)\n  \};", f.read(), re.S)
            for m in re.finditer(r"(\w+): (\[[^\]]*\])", block.group(1) if block else ""):
                _signs[m.group(1)] = json.loads(m.group(2))
        except (OSError, ValueError):
            feedback.print_error()
    return _signs


def _hud_script():
    """The readout's code for the review page, or "" if it can't be read."""
    try:
        with open(os.path.join(ADDON_DIR, "web", "review_hud.js"), encoding="utf-8") as f:
            return "window.RE_HUD_ICONS = " + json.dumps(_yield_icons()) + ";\n" + f.read()
    except OSError:
        feedback.print_error()
        return ""


def on_webview_will_set_content(web_content, context):
    from aqt.reviewer import Reviewer
    if isinstance(context, Reviewer) and not _hud_hidden and hud_corner():
        script = _hud_script()
        if script:
            web_content.body += "<script>" + script + "</script>"


def _map_picture_path():
    return os.path.join(os.path.dirname(save_path()), "realm_empires_map.json")


def save_map_picture(data, image):
    """The game window's picture of your map, for the home card."""
    if not isinstance(image, str) or not image.startswith("data:image/jpeg;base64,") or len(image) > 400000:
        return
    try:
        with open(_map_picture_path(), "w", encoding="utf-8") as f:
            json.dump({"code": data.get("code"), "image": image, "wide": True}, f)
    except OSError:
        feedback.print_error()


def _map_picture(data):
    """Your map as you last saw it, or the bundled picture before this game has one."""
    try:
        with open(_map_picture_path(), encoding="utf-8") as f:
            saved = json.load(f)
        if saved.get("wide") and saved.get("code") == data.get("code") and str(saved.get("image")).startswith("data:image/jpeg;base64,"):
            return saved["image"]
    except (OSError, ValueError, AttributeError):
        pass
    return "/_addons/%s/web/card_map.jpg" % mw.addonManager.addonFromModule(__name__)


def _cards_due():
    """Cards left today across your decks, as the deck list counts them, or None."""
    try:
        tree = getattr(getattr(mw.deckBrowser, "_render_data", None), "tree", None)
        if tree is None:
            tree = mw.col.sched.deck_due_tree()
        return sum(d.new_count + d.learn_count + d.review_count for d in tree.children)
    except Exception:
        return None         # the card just doesn't say what today brings


# A thumbs up on AnkiWeb: a link in the game, and a line under the home card for a
# day at a time (after a week, then every three) until it's clicked or closed.
THUMB_URL = "https://ankiweb.net/shared/review/303879458"
THUMB_KEY = "realmEmpiresThumb"
THUMB_WAIT, THUMB_EVERY = 7, 21


def thumb_done():
    try:
        return bool((mw.pm.profile.get(THUMB_KEY) or {}).get("done"))
    except Exception:
        return False


def thumb_day(today=None):
    """Whether the home screen asks today. The first call starts the count."""
    try:
        today = today or datetime.date.today()
        kept = mw.pm.profile.get(THUMB_KEY)
        if not isinstance(kept, dict) or not kept.get("from"):
            mw.pm.profile[THUMB_KEY] = dict(kept or {}, **{"from": today.isoformat()})
            return False
        days = (today - datetime.date.fromisoformat(kept["from"])).days - THUMB_WAIT
        return not kept.get("done") and days >= 0 and days % THUMB_EVERY == 0
    except Exception:
        return False


def thumbs_up(open_page=True):
    """Clicked (opens the rating page) or closed: don't ask again."""
    try:
        mw.pm.profile[THUMB_KEY] = dict(mw.pm.profile.get(THUMB_KEY) or {}, done=True)
    except Exception:
        pass
    if open_page:
        openLink(THUMB_URL)


def home_card():
    """What the card on the home screen shows, or None: switched off."""
    if get_config().get("home_card", True) is False:
        return None
    data = real_data()
    out = readout.card(data.get("status"), hud_summary(data), data.get("code"), _cards_due())
    now, dark = look.current(), None
    bridge = look.elemental()
    if bridge is not None:
        dark = bool(bridge.theme().get("home_night"))       # Elemental's "Always dark" home
        now["accent"] = look.readable(bridge.theme().get("accent"), dark)
    if out.get("play"):
        web = "/_addons/%s/web/" % mw.addonManager.addonFromModule(__name__)
        return dict(out, accent=now["accent"], dark=dark, map=web + "start_map.jpg", logo=web + "logo.png")
    if data.get("status") in ("lobby", "active", "finished") and city_window and city_window.exists():
        out["city"] = texts.t("home.city")                  # both kinds of game: a way into each
    ask = {"text": texts.t("thumb.ask"), "button": texts.t("thumb.button"), "close": texts.x("Close")} if thumb_day() else None
    return dict(out, accent=now["accent"], dark=dark, map=_map_picture(data), ask=ask)


def _home_card_js():
    return 'REDeckPreview.mount(%s, "#realm-empires-deck-slot");' % json.dumps(home_card()).replace("</", "<\\/")


def on_deck_browser_will_render_content(_deck_browser, content):
    """The game's card, below Elemental's heatmap (whichever add-on goes first,
    Elemental keeps what's already in content.stats under its own)."""
    try:
        with open(os.path.join(ADDON_DIR, "web", "deck_preview.js"), encoding="utf-8") as f:
            script = f.read()
        content.stats = ((content.stats or "") + '<div id="realm-empires-deck-slot"></div><script>' + script +
                         "\n" + _home_card_js() + "</script>")
    except Exception:
        # The deck browser must remain usable even if the card cannot load.
        feedback.print_error()


def refresh_home_card():
    """The game window closed: show what changed on the home screen behind it."""
    try:
        if getattr(mw, "state", None) == "deckBrowser":
            mw.deckBrowser.web.eval("window.REDeckPreview && " + _home_card_js())
    except Exception:
        feedback.print_error()


def on_js_message(handled, message, context):
    global _hud_hidden
    if not isinstance(message, str) or not message.startswith("realm_empires:"):
        return handled
    cmd = message.split(":", 1)[1]
    if cmd == "open":
        open_window()
    elif cmd == "city" and city_window:
        city_window.show()
    elif cmd.startswith("focus:"):
        # The readout was clicked on a message: open the game on what it's about.
        try:
            focus = json.loads(cmd.split(":", 1)[1])
        except ValueError:
            focus = None
        open_window(focus if isinstance(focus, dict) else None)
    elif cmd.startswith("thumb:"):
        thumbs_up(cmd == "thumb:up")
        refresh_home_card()
    elif cmd == "results":
        open_window()        # a finished game opens on its results screen
    elif cmd.startswith("corner:"):
        set_hud_corner(cmd.split(":", 1)[1])
    elif cmd == "hide_hud":
        _hud_hidden = True
        _show_notice([texts.t("review.hidden")], OWN_SECONDS)
    return (True, None)


_pending_focus = None     # what the next push_state should centre the game on


def take_focus():
    global _pending_focus
    f, _pending_focus = _pending_focus, None
    return f


def open_window(focus=None):
    global _open_window, _pending_focus
    _pending_focus = focus
    if _open_window is not None:
        if _open_window.isMinimized():
            _open_window.setWindowState(_open_window.windowState() & ~Qt.WindowState.WindowMinimized)
        _open_window.raise_()
        _open_window.activateWindow()
        if focus:
            _open_window.push_state()
        return
    if mw.col is None:
        showWarning(texts.x("Open a collection first."))
        return
    _open_window = EmpireWindow(mw)
    _open_window.show()


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

def on_profile_open():
    global _save_cache, _sync_manager
    apply_language()
    _migrate_debug_setting()
    _save_cache = None
    _sync_manager = None
    EmpireWindow._net_jobs = 0         # answers for the last profile are dropped (net.run_apart)
    reset_worlds()
    data = real_data()
    if not data.get("name"):
        data["name"] = os.path.basename(str(mw.pm.name or "Player"))[:24]
    maybe_rollover(data)
    process_new_reviews(data)
    flush()


def _install_menu():
    # main_window_did_init fires after add-ons load, but guard anyway so an
    # add-on reload can't leave two copies in the Tools menu.
    if getattr(mw, "_realm_empires_action", None) is not None:
        return
    action = QAction("Realm Empires...", mw)
    action.setShortcut(QKeySequence("Ctrl+Shift+E"))
    action.triggered.connect(open_window)
    mw.form.menuTools.addAction(action)
    mw._realm_empires_action = action
    if city_window:
        yours = QAction("Realm Empires: Your City...", mw)
        yours.triggered.connect(lambda *_a: city_window.show())
        mw.form.menuTools.addAction(yours)


gui_hooks.reviewer_did_answer_card.append(on_card_answered)
gui_hooks.reviewer_did_show_question.append(lambda _card: push_hud())
gui_hooks.webview_will_set_content.append(on_webview_will_set_content)
try:
    gui_hooks.deck_browser_will_render_content.remove(on_deck_browser_will_render_content)
except ValueError:
    pass
gui_hooks.deck_browser_will_render_content.append(on_deck_browser_will_render_content)
mw.addonManager.setWebExports(__name__, r"web/((card|home|start)_map\.jpg|logo\.png|lands\.webp|city/\w+\.webp)")
gui_hooks.webview_did_receive_js_message.append(on_js_message)
gui_hooks.sync_did_finish.append(on_sync_finished)
gui_hooks.state_did_undo.append(lambda *_a: on_undo())
if city_window:
    gui_hooks.sync_did_finish.append(city_window.nudge)
    gui_hooks.state_did_undo.append(city_window.nudge)
    gui_hooks.profile_will_close.append(city_window.shut)
gui_hooks.profile_did_open.append(on_profile_open)
gui_hooks.profile_will_close.append(flush)
gui_hooks.profile_will_close.append(lambda: _open_window is not None and _open_window.save_place())
gui_hooks.main_window_did_init.append(_install_menu)
gui_hooks.theme_did_change.append(lambda: _open_window is not None and _open_window.refresh_look())
