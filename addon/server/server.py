"""Realm Empires server -- Flask + SQLite.

Deploys the same way as the Realm Battle server (upload, reload web app).
Games are private and joined by code; there is no random matchmaking, because a
7-day game should be played with people you know.
"""

import copy
import hashlib
import hmac
import json
import os
import random
import secrets
import sqlite3
import string
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from flask import Flask, g, jsonify, request

# Computer players play by the add-on's own rules (ai.py, state.py, texts.py + text.md and friends).
# Deployed, those files sit next to this one; inside the add-on they're one level up.
_HERE = os.path.dirname(os.path.abspath(__file__))
for _path in (_HERE, os.path.dirname(_HERE)):
    if os.path.exists(os.path.join(_path, "ai.py")):
        if _path not in sys.path:
            sys.path.insert(0, _path)
        break
try:
    import ai
    import mapgen
    import net as game_net
    import state as game_state
    BOTS_AVAILABLE = True
except ImportError:      # server.py uploaded on its own: everything but computer players works
    BOTS_AVAILABLE = False

app = Flask(__name__)

# Outposts are uncapped in the rules, so bound what a sync carries. Kept here
# rather than read from rules.py, which isn't importable when the server is
# deployed on its own (BOTS_AVAILABLE False).
OUTPOST_SYNC_CAP = 60

DB_PATH = os.environ.get("REALM_EMPIRES_DB", "empires.db")
ADMIN_TOKEN = os.environ.get("REALM_EMPIRES_ADMIN", "change-me")

MIN_CLIENT_VERSION = "0.1.0"
LATEST_CLIENT_VERSION = "0.71.0"
MIN_GAME_DAYS = 7    # 5-day games were dropped: their victories couldn't be balanced
SCALED_MAPS_VERSION = "0.4.0"   # first client that reads map_w / map_h
VICTORIES_VERSION = "0.6.0"     # first client that knows Renown, Frontier and taking tiles

MAX_PLAYERS = 6
DORMANT_SECONDS = 48 * 3600
# Generous ceiling on how fast an empire's score may climb, as a cheat tripwire.
MAX_SCORE_PER_HOUR = 400
# Plus one jump of this size: a day of phone reviews can arrive in one sync
# (a full day is worth up to ~300 points), and a refused sync also holds up
# that player's tile requests.
SCORE_JUMP_ALLOWANCE = 600


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    code TEXT PRIMARY KEY,
    seed INTEGER NOT NULL,
    host TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'lobby',
    max_players INTEGER NOT NULL DEFAULT 2,
    target_days INTEGER NOT NULL DEFAULT 7,
    created_at INTEGER NOT NULL,
    started_at INTEGER
);
CREATE TABLE IF NOT EXISTS players (
    uid TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    baseline INTEGER NOT NULL,
    slot INTEGER NOT NULL,
    empire TEXT,
    score INTEGER NOT NULL DEFAULT 0,
    day INTEGER NOT NULL DEFAULT 1,
    last_seen INTEGER NOT NULL,
    version TEXT,
    PRIMARY KEY (uid, code)
);
CREATE TABLE IF NOT EXISTS claims (
    code TEXT NOT NULL,
    qr TEXT NOT NULL,
    uid TEXT NOT NULL,
    claimed_at INTEGER NOT NULL,
    PRIMARY KEY (code, qr)
);
CREATE TABLE IF NOT EXISTS wonders (
    code TEXT NOT NULL,
    wonder TEXT NOT NULL,
    uid TEXT NOT NULL,
    built_at INTEGER NOT NULL,
    PRIMARY KEY (code, wonder)
);
CREATE TABLE IF NOT EXISTS villages (
    code TEXT NOT NULL,
    qr TEXT NOT NULL,
    uid TEXT NOT NULL,
    taken_at INTEGER NOT NULL,
    PRIMARY KEY (code, qr)
);
CREATE TABLE IF NOT EXISTS bots (
    code TEXT NOT NULL,
    uid TEXT NOT NULL,
    level TEXT NOT NULL,
    empire TEXT NOT NULL,
    last_step INTEGER NOT NULL DEFAULT 0,
    busy_until INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (code, uid)
);
CREATE TABLE IF NOT EXISTS frontier_holds (
    code TEXT NOT NULL,
    uid TEXT NOT NULL,
    since_day INTEGER NOT NULL,
    PRIMARY KEY (code, uid)
);
CREATE TABLE IF NOT EXISTS spy_ops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL,
    from_uid TEXT NOT NULL,
    to_uid TEXT NOT NULL,
    tech TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS spy_ops_target ON spy_ops (code, to_uid);
CREATE TABLE IF NOT EXISTS captures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL,
    from_uid TEXT NOT NULL,
    to_uid TEXT NOT NULL,
    unit TEXT NOT NULL,
    kind TEXT,
    created_at INTEGER NOT NULL,
    delivered INTEGER NOT NULL DEFAULT 0,
    UNIQUE (code, to_uid, unit)
);
CREATE INDEX IF NOT EXISTS captures_target ON captures (code, to_uid, delivered);
CREATE TABLE IF NOT EXISTS pillages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL,
    qr TEXT NOT NULL,
    from_uid TEXT NOT NULL,
    to_uid TEXT NOT NULL,
    token TEXT,
    created_at INTEGER NOT NULL,
    mended INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS player_keys ( -- proof of who is asking: everyone in a game sees everyone's uid
    uid TEXT PRIMARY KEY,
    hash TEXT NOT NULL,                  -- never the key itself
    at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS unlocks (     -- which computers a paid order is open on
    uid TEXT NOT NULL,
    order_id TEXT NOT NULL,
    at INTEGER NOT NULL,                 -- when it was last asked for there
    PRIMARY KEY (uid, order_id)
);
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,                 -- what the shop page is told; never the uid
    uid TEXT NOT NULL,
    wallet TEXT,                         -- the purchase id in the buyer's Anki collection
    countries TEXT NOT NULL,             -- a JSON list
    made_at INTEGER NOT NULL,
    amount INTEGER,                      -- what it costs, in cents
    session TEXT,                        -- the shop's own id for it
    page TEXT,                           -- where to pay
    payment TEXT,                        -- the shop's id for the payment, once it's paid
    asked_at INTEGER,                    -- when we last asked the shop about it
    paid_at INTEGER                      -- set once it's paid
);
CREATE INDEX IF NOT EXISTS orders_uid ON orders (uid, paid_at);
CREATE INDEX IF NOT EXISTS orders_wallet ON orders (wallet);
CREATE TABLE IF NOT EXISTS refunds (
    payment TEXT PRIMARY KEY,            -- what it paid for locks again
    at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS shop_log (    -- messages from the shop that didn't add up
    at INTEGER NOT NULL,
    what TEXT NOT NULL,
    about TEXT
);
CREATE INDEX IF NOT EXISTS pillages_game ON pillages (code, mended);
"""


# Columns added after the first deploy. CREATE TABLE IF NOT EXISTS won't add them
# to a database that already exists on PythonAnywhere, so add any that are missing.
MIGRATIONS = {
    "games": [("map_w", "INTEGER"), ("map_h", "INTEGER"), ("finished_at", "INTEGER"),
              ("win_wonders", "INTEGER"), ("winner", "TEXT"), ("win_reason", "TEXT"),
              ("win_culture", "INTEGER"), ("win_tiles", "INTEGER"), ("wonder_sites", "INTEGER"),
              ("made_with", "TEXT"),      # version of the client that created the game
              ("is_public", "INTEGER NOT NULL DEFAULT 0"),
              ("first_day_end", "INTEGER"),    # when day 2 starts: the host's Anki day change
              ("start_countries", "TEXT"),     # 0.70+: who starts where, set as the game starts (_settle_homelands)
              ("level_pace", "REAL")],         # 0.55.4+: set as the game starts (_pace_by_level)
    "players": [("bot", "TEXT"),      # a computer player's difficulty; NULL for a person
                ("country", "TEXT")],    # 0.69+: the country it plays (country_craft_game)
    # kind: "tech" (the original, and NULL rows), "renown", "surcharge", "trial",
    # or "caught" (0.46+: tech holds the Watchtower's tile, day the target's day).
    "spy_ops": [("kind", "TEXT"), ("day", "INTEGER")],
    "captures": [],
    "pillages": [],
}


def _migrate(conn):
    for table, cols in MIGRATIONS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, kind in cols:
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    conn.commit()


def db():
    if "db" not in g:
        # WAL plus a busy timeout: with more than one server process writing,
        # plain SQLite answers "database is locked" instead of waiting its turn.
        g.db = sqlite3.connect(DB_PATH, timeout=15)
        g.db.execute("PRAGMA journal_mode=WAL")
        g.db.row_factory = sqlite3.Row
        g.db.executescript(SCHEMA)
        _migrate(g.db)
    return g.db


def _map_size(data):
    """Map size chosen by the creating client. Every player must generate the
    same map from the seed, so the server stores it rather than letting each
    client work it out from how many players it happens to know about."""
    try:
        w, h = int(data.get("map_w") or 0), int(data.get("map_h") or 0)
    except (TypeError, ValueError):
        return None, None
    if 12 <= w <= 64 and 12 <= h <= 64:
        return w, h
    return None, None


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def now():
    return int(time.time())


MIN_FIRST_DAY_SECONDS = 6 * 3600   # a match started just before the day change keeps day 1 until the next


def server_match_day(game, at=None):
    """Authoritative match day, from the server clock.

    Days change when the host's Anki day does (4am by default), once the host's
    add-on has told the server when that is: see set_first_day_end. Until then,
    and for older games, each day is 24 hours from the start. Nothing a client
    sends later can move it. Waiting rooms stay on day 0 until the match starts.
    """
    started = game["started_at"] if game is not None else None
    if not started:
        return 0
    t = now() if at is None else at
    first_end = game["first_day_end"] if "first_day_end" in game.keys() else None
    if first_end:
        return 1 if t < first_end else 2 + int((t - first_end) // 86400)
    return max(1, int((t - int(started)) // 86400) + 1)


def set_first_day_end(conn, game, day_cutoff):
    """Line the match's days up with the host's Anki day change, once.

    `day_cutoff` is the host's next Anki day change (a timestamp); only its time
    of day is used. A match that has only just started gets a full first day:
    started less than MIN_FIRST_DAY_SECONDS before the change, day 1 runs to the
    one after. A match already under way switches at its next day change, never
    earlier than the day it's on now, so it can't go back a day.
    """
    started = game["started_at"]
    if not started or game["first_day_end"]:
        return game
    try:
        cutoff = int(day_cutoff)
    except (TypeError, ValueError):
        return game
    t = now()
    if abs(cutoff - t) > 2 * 86400:          # not a plausible "next day change"
        return game
    offset = cutoff % 86400
    first = started - ((started - offset) % 86400) + 86400      # first change after the start
    if t - started < 3600 and first - started < MIN_FIRST_DAY_SECONDS:
        first += 86400
    # Already under way: keep the current day, and change at the next boundary.
    today = server_match_day(game, t)
    while (1 if t < first else 2 + (t - first) // 86400) < today:
        first -= 86400
    conn.execute("UPDATE games SET first_day_end=? WHERE code=?", (first, game["code"]))
    conn.commit()
    return conn.execute("SELECT * FROM games WHERE code=?", (game["code"],)).fetchone()


def make_code(conn):
    alphabet = string.ascii_uppercase.replace("O", "").replace("I", "")
    for _ in range(50):
        code = "".join(random.choice(alphabet) for _ in range(5))
        if not conn.execute("SELECT 1 FROM games WHERE code=?", (code,)).fetchone():
            return code
    raise RuntimeError("could not allocate a game code")


def version_tuple(v):
    try:
        return tuple(int(p) for p in str(v or "0.0.0").split("."))
    except ValueError:
        return (0, 0, 0)


def rules_of(v):
    """Major and minor version: clients that share these play by the same rules."""
    return version_tuple(v)[:2]


def science_game(game):
    """0.9 games replace the Wonder Victory; older games finish by their original rules."""
    return version_tuple(game["made_with"]) >= (0, 9, 0)


def unique_wonder_game(game):
    return version_tuple(game["made_with"]) >= (0, 10, 0)


def spatial_building_game(game):
    """0.11+ games place buildings on tiles and use the expanded biome map."""
    return version_tuple(game["made_with"]) >= (0, 11, 0)


def sustainable_frontier_game(game):
    """0.13+ Frontier wins require today's review upkeep to be covered."""
    return version_tuple(game["made_with"]) >= (0, 13, 0)


def province_frontier_game(game):
    """0.15+ games establish three city provinces instead of one land total."""
    return (0, 15, 0) <= version_tuple(game["made_with"]) < (0, 18, 0)


def paired_province_game(game):
    return (0, 16, 0) <= version_tuple(game["made_with"]) < (0, 18, 0)


def province_objectives_game(game):
    return (0, 17, 0) <= version_tuple(game["made_with"]) < (0, 18, 0)


def territory_frontier_game(game):
    return version_tuple(game["made_with"]) >= (0, 18, 0)


def survey_branch_game(game):
    return version_tuple(game["made_with"]) >= (0, 19, 0)


def survey_before_carto_game(game):
    return version_tuple(game["made_with"]) >= (0, 20, 0)


def tangible_eurekas_game(game):
    return version_tuple(game["made_with"]) >= (0, 21, 0)


def challenging_eurekas_game(game):
    return version_tuple(game["made_with"]) >= (0, 22, 0)


# When the server first generated 0.36 maps. A 0.36 add-on created one game
# (YEDFS) against the 0.35.9 server before then; that server and the add-on
# both built it with the old map, so it must keep that map.
VARIED_TERRAIN_FROM = 1790559000


def varied_terrain_game(game):
    """0.36+ maps: mountain ranges as lines, open highland, tundra beside ranges,
    and tiles that vary a little from their terrain's usual yield. Older games
    keep the map they had."""
    return (version_tuple(game["made_with"]) >= (0, 36, 0)
            and (game["created_at"] or 0) >= VARIED_TERRAIN_FROM)


# When the 0.38 server went live: a game a 0.38 add-on made before then got no
# flag from the older server, so it was built (and must stay) without it.
RESOURCE_RARITY_FROM = 1791220529


def resource_rarity_game(game):
    """0.38+ maps: gems turn up a third as often. Older games keep their map."""
    return (version_tuple(game["made_with"]) >= (0, 38, 0)
            and (game["created_at"] or 0) >= RESOURCE_RARITY_FROM)


# When the 0.57 server goes live (set at deploy). Until then: never.
BORDER_RIVERS_FROM = 1798141937


def border_rivers_game(game):
    """0.57+ maps: rivers run along the sides between tiles (mapgen.generate).
    Older games keep their map."""
    return (version_tuple(game["made_with"]) >= (0, 57, 0)
            and (game["created_at"] or 0) >= BORDER_RIVERS_FROM)


# When the 0.58 server goes live (set at deploy). Until then: never.
MORE_WONDERS_FROM = 1798146778


def more_wonders_game(game):
    """0.58+ maps: more kinds of natural wonder (mapgen.place_features).
    Older games keep their map."""
    return (version_tuple(game["made_with"]) >= (0, 58, 0)
            and (game["created_at"] or 0) >= MORE_WONDERS_FROM)


# When the 0.59 server goes live (set at deploy). Until then: never.
MORE_RESOURCES_FROM = 1798159118


def more_resources_game(game):
    """0.59+ maps: dates, furs, sheep, horses, pearls and oases (mapgen._add_resources).
    Older games keep their map."""
    return (version_tuple(game["made_with"]) >= (0, 59, 0)
            and (game["created_at"] or 0) >= MORE_RESOURCES_FROM)


# When the 0.63 server goes live (set at deploy). Until then: never.
CHEAP_WORKS_FROM = 1798223869


def cheap_works_game(game):
    """0.63+ games: Angkor Wat makes Works cheaper. Older games keep it paying
    for your streak."""
    return (version_tuple(game["made_with"]) >= (0, 63, 0)
            and (game["created_at"] or 0) >= CHEAP_WORKS_FROM)


def double_science_game(game):
    """0.66+ games: everything that earns or costs science is doubled
    (state.science_unit), so natural wonders pay whole points."""
    return version_tuple(game["made_with"]) >= (0, 66, 0)


# When the 0.68 server went live.
TRIAL_UNLOCKS_FROM = 1798389721
TRIAL_UNLOCKS_EARLY = frozenset()     # games already running that were switched over to try it


def trial_unlocks_game(game):
    """0.68+ games: the Trial opens early, its phases unlock things, and the map
    has Foxglove. Older games keep the Trial (and the map) they started with."""
    return ("code" in game.keys() and game["code"] in TRIAL_UNLOCKS_EARLY) or (
        version_tuple(game["made_with"]) >= (0, 68, 0) and (game["created_at"] or 0) >= TRIAL_UNLOCKS_FROM)


FOXGLOVE_FEW = frozenset()            # ...and whose Foxglove was thinned out after it began


def foxglove_few_game(game):
    return "code" in game.keys() and game["code"] in FOXGLOVE_FEW


def foxglove_spread_game(game):
    """0.68+ games: Foxglove falls anywhere. The game switched over early keeps two by every start."""
    return trial_unlocks_game(game) and not ("code" in game.keys() and game["code"] in TRIAL_UNLOCKS_EARLY)


def wonder_ground_game(game):
    """0.66+ games: natural wonders stand in land like the real place's, and a
    river runs through the Grand Canyon (rules.WONDER_GROUND). Older games keep
    the map their seed always made."""
    return version_tuple(game["made_with"]) >= (0, 66, 0) and new_lands_game(game)


# When the 0.64 server went live.
WONDER_LAND_FROM = 1798236902


def wonder_land_game(game):
    """0.64+ games: most natural wonders pay the land beside them (rules.WONDER_LAND)
    instead of everyone who has found them. Older games keep the old bonuses."""
    return (version_tuple(game["made_with"]) >= (0, 64, 0)
            and (game["created_at"] or 0) >= WONDER_LAND_FROM)


# When the 0.69 server went live.
WONDER_CRAFT_FROM = 1798426411


def wonder_craft_game(game):
    """0.69+ games: many natural wonders pay for what you build on the tiles
    touching them (rules.WONDER_CRAFT). Older games keep the bonuses they began with."""
    return (version_tuple(game["made_with"]) >= (0, 69, 0)
            and (game["created_at"] or 0) >= WONDER_CRAFT_FROM)


# When the 0.69 server went live.
COUNTRY_CRAFT_FROM = 1798426411


def country_craft_game(game):
    """0.69+ games: each country has something of its own (rules.SPECIALS), and
    players choose theirs. Older games deal countries that only name cities."""
    return (version_tuple(game["made_with"]) >= (0, 69, 0)
            and (game["created_at"] or 0) >= COUNTRY_CRAFT_FROM)


# When the 0.70 server went live (set at deploy).
COUNTRY_KIT_FROM = 1798474844


def country_kit_game(game):
    """0.70+ games: every country has three things of their own (rules.KITS)."""
    return (version_tuple(game["made_with"]) >= (0, 70, 0)
            and (game["created_at"] or 0) >= COUNTRY_KIT_FROM and country_craft_game(game))


# When the 0.71 server went live (set at deploy).
LONG_PACE_FROM = 1798665367


def long_pace_game(game):
    """0.71+ games: medium and long games last longer (rules.LONG_TECH_STEP_071),
    and computer players keep making Builders while their land waits for one."""
    return (version_tuple(game["made_with"]) >= (0, 71, 0)
            and (game["created_at"] or 0) >= LONG_PACE_FROM)


def _start_countries(game):
    """0.70+ games that have started: the country in each seat, for the map's starts."""
    try:
        kept = game["start_countries"]
    except (KeyError, IndexError):
        return None
    return tuple(json.loads(kept)) if kept else None


def _countries_taken(conn, code, but=None):
    return {r["country"] for r in conn.execute("SELECT uid, country FROM players WHERE code=?", (code,))
            if r["country"] and r["uid"] != but}


COUNTRY_CENTS, ALL_CENTS = 99, 999
COMPUTERS = 5                        # how many computers one purchase is open on at a time
COMPUTER_GONE = 90 * 86400           # one that hasn't asked for this long no longer counts


def open_countries(conn, uid):
    """The countries this player may choose. The one place that decides it: creating,
    joining, dealing, changing and the picker all ask here, never the add-on."""
    return (set(game_state.rules.SPECIALS) - LOCKED_COUNTRIES) | {c for o in _unlocked(conn, uid) for c in json.loads(o["countries"])}


def _unlocked(conn, uid):
    """The paid orders open to this player: not the refunded ones."""
    return conn.execute("SELECT o.* FROM unlocks u JOIN orders o ON o.id=u.order_id LEFT JOIN refunds f ON f.payment=o.payment "
                        "WHERE u.uid=? AND o.paid_at IS NOT NULL AND f.payment IS NULL ORDER BY o.paid_at", (uid,)).fetchall()


def _wallets(data):
    """The purchase ids a client sent: from its Anki collection, so the same on every
    computer that syncs it."""
    sent = data.get("wallets")
    return [w for w in (sent if isinstance(sent, list) else [])[:20]
            if isinstance(w, str) and len(w) == 32 and all(c in "0123456789abcdef" for c in w)]


def _open_here(conn, uid, wallets):
    """Open what these purchase ids paid for on this computer too. True if one of them is
    already open on as many as it may be."""
    full, t = False, now()
    if not wallets:
        return full
    marks = ",".join("?" * len(wallets))
    if not conn.execute("SELECT 1 FROM orders WHERE wallet IN (%s) AND paid_at IS NOT NULL LIMIT 1" % marks, wallets).fetchone():
        return full
    conn.execute("BEGIN IMMEDIATE")
    for order in conn.execute("SELECT o.id FROM orders o LEFT JOIN refunds f ON f.payment=o.payment WHERE o.wallet IN (%s) "
                              "AND o.paid_at IS NOT NULL AND f.payment IS NULL" % marks, wallets).fetchall():
        others = conn.execute("SELECT COUNT(*) FROM unlocks WHERE order_id=? AND uid<>? AND at>?",
                              (order["id"], uid, t - COMPUTER_GONE)).fetchone()[0]
        mine = conn.execute("SELECT at FROM unlocks WHERE order_id=? AND uid=?", (order["id"], uid)).fetchone()
        if mine or others < COMPUTERS:
            if not mine or mine["at"] < t - 86400:
                conn.execute("INSERT OR REPLACE INTO unlocks (uid, order_id, at) VALUES (?,?,?)", (uid, order["id"], t))
        else:
            full = True
    conn.commit()
    return full


def finish_order(conn, order):
    """An order is paid: unlock it for whoever placed it. Safe to repeat (a shop may tell
    us twice). True if it's paid, now or before."""
    row = conn.execute("SELECT * FROM orders WHERE id=?", (order,)).fetchone()
    if not row:
        return False
    if not row["paid_at"]:
        conn.execute("UPDATE orders SET paid_at=? WHERE id=?", (now(), order))
        conn.execute("INSERT INTO unlocks (uid, order_id, at) VALUES (?,?,?)", (row["uid"], order, now()))
    return True


# -- the shop (Stripe Checkout) -------------------------------------------------
# Paying happens on Stripe's own page. Three things talk to it: _open_session (a page
# to pay on), shop_hook (its signed messages) and _ask_shop (in case one got lost).
# The keys live in the server's environment, never in this file. Without both there
# is no shop, so lock nothing.
SHOP_KEY = os.environ.get("REALM_SHOP_KEY", "")
SHOP_SECRET = os.environ.get("REALM_SHOP_SECRET", "")
SHOP_API = os.environ.get("REALM_SHOP_API", "https://api.stripe.com").rstrip("/")
SITE = os.environ.get("REALM_SITE", "https://136-67-196-233.sslip.io").rstrip("/")
SHOP_MANAGED = os.environ.get("REALM_SHOP_MANAGED", "1") != "0"      # Stripe handles sales tax and disputes
SHOP_VERSION = "2025-03-31.basil"
SHOP_TAX_CODE = "txcd_10201000"      # video games
SHOP_TIMEOUT = 8                     # under the add-on's own 12 seconds
HOOK_TOLERANCE = 300                 # how old a signed message may be
PAGE_LASTS = 12 * 3600               # an unpaid page is offered again this long (Stripe closes it after 24 hours)
ORDERS_AN_HOUR = 12


class ShopError(Exception):
    pass


def shop_open():
    return bool(SHOP_KEY and SHOP_SECRET)


# The beta: paid countries unlock for nothing, and stay unlocked once this is taken away.
# SHOP_PAYERS still pay: the player ids of whoever is trying the shop itself.
SHOP_FREE = os.environ.get("REALM_SHOP_FREE", "") == "1"
SHOP_PAYERS = frozenset(u for u in os.environ.get("REALM_SHOP_PAYERS", "").replace(" ", "").split(",") if u)


def shop_free(uid):
    return SHOP_FREE and uid not in SHOP_PAYERS


# Countries not everyone may choose: the paid ones once there's a shop or a beta, else none. Computer
# players may play any. Keep more than six open, so every seat can be dealt one.
LOCKED_COUNTRIES = frozenset(game_state.rules.PAID_COUNTRIES) if BOTS_AVAILABLE and (shop_open() or SHOP_FREE) else frozenset()


def _price(cents):
    return "$%d.%02d" % divmod(cents, 100)


def _shop_call(path, form=None, once=None):
    """One call to Stripe. `once` makes a repeated call count once."""
    head = {"Authorization": "Bearer " + SHOP_KEY, "Stripe-Version": SHOP_VERSION}
    if once:
        head["Idempotency-Key"] = once
    body = urllib.parse.urlencode(form).encode() if form is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(SHOP_API + path, body, head), timeout=SHOP_TIMEOUT) as resp:
            out = json.loads(resp.read())
    except (OSError, ValueError) as exc:         # urllib's own errors are OSErrors
        why = exc
        if isinstance(exc, urllib.error.HTTPError):
            try:
                why = json.loads(exc.read())["error"]["message"]      # Stripe says what's wrong
            except (OSError, ValueError, KeyError, TypeError):
                pass
        app.logger.warning("shop: %s: %s", path.split("?")[0], why)
        raise ShopError(str(exc))
    if not isinstance(out, dict):
        raise ShopError("not an answer")
    return out


def _open_session(order, countries, cents):
    """A page to pay for this order on. Stripe is told the order and what it's for,
    never who is buying."""
    name = countries[0] if len(countries) == 1 else "%d countries" % len(countries)
    form = {
        "mode": "payment", "client_reference_id": order,
        "line_items[0][quantity]": 1,
        "line_items[0][price_data][currency]": "usd",
        "line_items[0][price_data][unit_amount]": cents,
        "line_items[0][price_data][product_data][name]": "Realm Empires: " + name,
        "line_items[0][price_data][product_data][tax_code]": SHOP_TAX_CODE,
        "success_url": SITE + "/shop/done", "cancel_url": SITE + "/shop/back"}
    if SHOP_MANAGED:
        form["managed_payments[enabled]"] = "true"
    return _shop_call("/v1/checkout/sessions", form, once=order)


def _shop_note(conn, what, about=None):
    app.logger.warning("shop: %s (%s)", what, about)
    conn.execute("INSERT INTO shop_log (at, what, about) VALUES (?,?,?)", (now(), what, str(about or "")[:200]))


def _settle(conn, session):
    """What Stripe says about a page: unlock its order if it's paid and everything
    matches what we asked for. The caller commits."""
    row = conn.execute("SELECT * FROM orders WHERE id=?", (str(session.get("client_reference_id") or ""),)).fetchone()
    if not row:
        _shop_note(conn, "no such order", session.get("id"))
        return False
    if session.get("payment_status") != "paid":      # a slow way to pay: another message follows
        return False
    wrong = ("page" if not row["session"] or session.get("id") != row["session"] else
             "currency" if session.get("currency") != "usd" else
             "amount" if session.get("amount_subtotal") != row["amount"] else
             "mode" if bool(session.get("livemode")) != ("_live_" in SHOP_KEY) else
             "payment" if not isinstance(session.get("payment_intent"), str) else None)
    if wrong:
        _shop_note(conn, "wrong " + wrong, session.get("id"))
        return False
    conn.execute("UPDATE orders SET payment=? WHERE id=?", (session["payment_intent"], row["id"]))
    return finish_order(conn, row["id"])


def _ask_shop(conn, uid):
    """Ask Stripe about this player's unpaid orders, in case its message never came.
    Often while they're likely to be paying, seldom after that."""
    t = now()
    rows = conn.execute(
        "SELECT id, session FROM orders WHERE uid=? AND paid_at IS NULL AND session IS NOT NULL AND made_at>? "
        "AND (asked_at IS NULL OR asked_at <= ? - CASE WHEN made_at > ? THEN 15 ELSE 600 END) ORDER BY made_at DESC LIMIT 2",
        (uid, t - 3 * 86400, t, t - 1800)).fetchall()
    for row in rows:
        conn.execute("UPDATE orders SET asked_at=? WHERE id=?", (t, row["id"]))
        conn.commit()                                # never hold the database while we wait
        try:
            session = _shop_call("/v1/checkout/sessions/" + urllib.parse.quote(row["session"], safe=""))
        except ShopError:
            return
        conn.execute("BEGIN IMMEDIATE")
        _settle(conn, session)
        conn.commit()


def _signed(body, header):
    """Did Stripe send this, just now? (Its scheme: HMAC-SHA256 over "time.body".)"""
    parts = [p.strip().split("=", 1) for p in str(header or "").split(",") if "=" in p]
    at = next((v for k, v in parts if k == "t"), "")
    if not SHOP_SECRET or not (at.isascii() and at.isdigit()) or abs(now() - int(at)) > HOOK_TOLERANCE:
        return False
    want = hmac.new(SHOP_SECRET.encode(), at.encode() + b"." + body, hashlib.sha256).hexdigest()
    return any(k == "v1" and hmac.compare_digest(want.encode(), v.encode()) for k, v in parts)


def _pick_country(conn, game, slot, wanted=None, uid=None):
    """The country for this seat: the one asked for if it's open to them and nobody has
    it, else the next one the match deals. None in games that only name cities."""
    if not country_craft_game(game):
        return None
    taken = _countries_taken(conn, game["code"], uid)
    mine = open_countries(conn, uid) if uid else set(game_state.rules.SPECIALS)      # no uid: a computer player
    if wanted in mine and wanted not in taken:
        return wanted
    left = [c for c in game_state.countries.dealt(game["seed"], True) if c not in taken]
    return next((c for c in left if c in mine), left[0])


def seat_country(game, row):
    """A seated player's country (stored in the games that let you choose)."""
    return (row["country"] if country_craft_game(game) else None) or game_state.countries.country_for(game["seed"], row["slot"])


# When the 0.64 server went live.
NEW_LANDS_FROM = 1798236902


def new_lands_game(game):
    """0.64+ games: bigger maps with seas, islands, bent ranges and climate; units
    twice as quick; Sailing puts them to sea; rivers flood. Older games keep the
    map their seed always made."""
    return (version_tuple(game["made_with"]) >= (0, 64, 0)
            and (game["created_at"] or 0) >= NEW_LANDS_FROM)


def _new_lands_now(data):
    return version_tuple(data.get("version")) >= (0, 64, 0) and time.time() >= NEW_LANDS_FROM


# When the 0.69 server went live.
LOOP_FROM = 1798426411


def _loop_now(data):
    """0.69+ games: the map's east and west sides join. A game's own map size says
    whether it does (wider than tall: mapgen.generate), so nothing else is stored."""
    return version_tuple(data.get("version")) >= (0, 69, 0) and time.time() >= LOOP_FROM


def trial_science_cost(game):
    """The Global Clinical Trial's science price for this game: 0.38 and 0.39
    raised it, 0.40 lowered it, and every game keeps the price of the version
    that made it."""
    r = game_state.rules
    if new_lands_game(game):
        return r.MISSION_SCIENCE_BASE_064
    if wheel_steps_game(game):
        return r.MISSION_SCIENCE_BASE_051
    if prod_par_game(game):
        return r.MISSION_SCIENCE_BASE_PAR
    if improvement_upgrades_game(game):
        return r.MISSION_SCIENCE_BASE
    if tile_production_game(game):
        return r.MISSION_SCIENCE_BASE_040
    if gold_land_game(game):
        return r.MISSION_SCIENCE_BASE_039
    return r.MISSION_SCIENCE_BASE_038 if resource_rarity_game(game) else r.MISSION_SCIENCE_BASE_BEFORE_038


# When the 0.39 server went live: a game a 0.39 add-on made before then got no
# flag from the older server, so it keeps culture-for-land.
GOLD_LAND_FROM = 1791436783


def gold_land_game(game):
    """0.39+ games: land costs gold, Mints turn culture into gold, and gold over
    the treasury limit is lost. Older games keep buying land with culture."""
    return (version_tuple(game["made_with"]) >= (0, 39, 0)
            and (game["created_at"] or 0) >= GOLD_LAND_FROM)


# When the 0.40 server went live (set at deploy): a game a 0.40 add-on made
# before then got no flag from the older server, so it keeps the shared pool.
TILE_PRODUCTION_FROM = 1791480435


def tile_production_game(game):
    """0.40+ games: every city makes its own production from reviews; no Focus."""
    return (version_tuple(game["made_with"]) >= (0, 40, 0)
            and (game["created_at"] or 0) >= TILE_PRODUCTION_FROM)


# When the 0.41 server went live (set at deploy).
IMPROVEMENT_UPGRADES_FROM = 1791651025


def improvement_upgrades_game(game):
    """0.41+ games: Hydraulics, and Builders upgrading Farms, Mines, Camps and Homesteads."""
    return (version_tuple(game["made_with"]) >= (0, 41, 0)
            and (game["created_at"] or 0) >= IMPROVEMENT_UPGRADES_FROM)


# When the 0.42 server went live (set at deploy).
VOLCANOES_FROM = 1791746699


# When the 0.43 server went live (set at deploy).
MORE_VOLCANOES_FROM = 1791748072


# When the 0.48 server went live (set at deploy): eruptions drop ash two tiles out.
ASH_FALL_FROM = 1792018730


# When the 0.44 server went live (set at deploy).
PROD_PAR_FROM = 1791830134


def prod_par_game(game):
    """0.44+ games: production at par with food and gold (tiles pay it 1:1),
    with costs and production lumps halved to match and wonders dearer. Games
    with tile production (0.40+) already going when 0.44 went live move over
    too; each empire is converted once (state.convert_to_prod_par)."""
    if tile_production_game(game) and (game["created_at"] or 0) < PROD_PAR_FROM:
        return True
    return (version_tuple(game["made_with"]) >= (0, 44, 0)
            and (game["created_at"] or 0) >= PROD_PAR_FROM)


# When the 0.45 server went live (set at deploy).
NO_PEAK_SITES_FROM = 1791954959


def no_peak_sites_game(game):
    """0.45+ games: no buildings or wonders on mountains or volcanoes."""
    return (version_tuple(game["made_with"]) >= (0, 45, 0)
            and (game["created_at"] or 0) >= NO_PEAK_SITES_FROM)


def dear_techs_game(game):
    """0.45+ games: deeper technologies cost more (same release, same cut-off)."""
    return no_peak_sites_game(game)


# When the 0.46 server went live (set at deploy).
TRIAL_PHASES_FROM = 1791997457


def trial_phases_game(game):
    """0.46+ games: the Trial runs in phases; Watchtowers with Precision
    Oncology catch Spies, and Warriors no longer do."""
    return (version_tuple(game["made_with"]) >= (0, 46, 0)
            and (game["created_at"] or 0) >= TRIAL_PHASES_FROM)


# When the 0.47 server went live (set at deploy).
PILLAGE_FROM = 1792002545


def pillage_game(game):
    """0.47+ games: Warriors pillage rival tiles instead of capturing units,
    repairs cost a Builder charge, and Masonry fortifies tiles (no Walls)."""
    return (version_tuple(game["made_with"]) >= (0, 47, 0)
            and (game["created_at"] or 0) >= PILLAGE_FROM)


# When the 0.52 server went live (set at deploy).
RULES_052_FROM = 1792079184


def rules_052_game(game):
    """0.52+ games: Counterintelligence and Music Theory are techs of their own,
    and wonders cost a round 5."""
    return (version_tuple(game["made_with"]) >= (0, 52, 0)
            and (game["created_at"] or 0) >= RULES_052_FROM)


# When the 0.55.4 server went live (set at deploy).
PACED_LENGTHS_FROM = 1792214573

def spy_missions_game(game):
    """From 0.56, every game with walking Spies (0.45+, dear_techs): Spies go on
    missions (research, or a Work from a building) and Intelligence Bureaus, not
    Watchtowers, catch and reveal them."""
    return dear_techs_game(game)


# When the 0.56.24 server went live (set at deploy).
SCIENCE_REWORK_FROM = 1794162032


def science_rework_game(game):
    """0.56.24+ games: science buildings make 25% more and the Clinical Trial
    costs 25% more (rules.SCIENCE_REWORK_MULT)."""
    return (version_tuple(game["made_with"]) >= (0, 56, 24)
            and (game["created_at"] or 0) >= SCIENCE_REWORK_FROM)


def paced_lengths_game(game):
    """0.55.4+ games: medium and long games are won later (rules.length_pace).
    The creating add-on sends the paced targets; this paces research and bots."""
    return (version_tuple(game["made_with"]) >= (0, 55, 4)
            and (game["created_at"] or 0) >= PACED_LENGTHS_FROM)


def level_pace_of(game):
    """0.55.4+ games: how much further every victory is against the computer
    players seated when the game started (rules.level_pace); 1.0 before that."""
    return (game["level_pace"] or 1.0) if paced_lengths_game(game) else 1.0


def _game_starts(conn, code):
    """The game leaves its waiting room: everything settled by who is in it."""
    _pace_by_level(conn, code)
    _settle_homelands(conn, code)


def _settle_homelands(conn, code):
    """0.70+ games: now that every country is known, each gets a start on land that suits it
    (mapgen._suited_starts). Computer players begin again there; people's add-ons do the
    same when they hear of it (homelands in __init__.py)."""
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    if not BOTS_AVAILABLE or not game or not country_kit_game(game) or not game["map_w"] or game["start_countries"]:
        return
    rows = conn.execute("SELECT * FROM players WHERE code=?", (code,)).fetchall()
    seats = [None] * int(game["max_players"])
    for r in rows:
        if 0 <= r["slot"] < len(seats):
            seats[r["slot"]] = seat_country(game, r)
    conn.execute("UPDATE games SET start_countries=? WHERE code=?", (json.dumps(seats), code))
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    conn.execute("DELETE FROM claims WHERE code=?", (code,))
    conn.execute("UPDATE players SET empire=NULL WHERE code=? AND bot IS NULL", (code,))
    for r in rows:
        kept = r["bot"] and conn.execute("SELECT empire FROM bots WHERE code=? AND uid=?", (code, r["uid"])).fetchone()
        if kept:
            aim = (json.loads(kept["empire"]).get("ai") or {}).get("strategy") or _pick_strategy(conn, code, r["country"])
            e, public = _new_bot(game, r["uid"], r["name"], r["slot"], r["country"], r["baseline"], aim, r["bot"])
            conn.execute("UPDATE bots SET empire=? WHERE code=? AND uid=?", (json.dumps(e), code, r["uid"]))
            conn.execute("UPDATE players SET empire=? WHERE code=? AND uid=?", (json.dumps(public), code, r["uid"]))
            _record_claims(conn, code, r["uid"], public)


def _at_old_start(game, slot, empire):
    """An empire begun before its country's start was settled: its add-on hasn't heard yet."""
    if not _start_countries(game) or not empire.get("cities"):
        return False
    starts = _base_world(game)["starts"]
    first = empire["cities"][0]
    return [first.get("q"), first.get("r")] != list(starts[slot % len(starts)])


def _pace_by_level(conn, code):
    """As a 0.55.4+ game starts: games against Easy computer players are won later
    and against Hard ones sooner. Scales the Renown and Frontier targets the
    creating add-on sent (as rules.game_targets would); research reads level_pace."""
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    if not BOTS_AVAILABLE or not game or game["level_pace"] is not None or not paced_lengths_game(game):
        return      # no computer players here: 1.0
    levels = [r["bot"] for r in conn.execute(
        "SELECT bot FROM players WHERE code=? AND bot IS NOT NULL", (code,))]
    pace = ai.rules.level_pace(levels, game["target_days"], long_pace_game(game))
    culture, tiles = game["win_culture"], game["win_tiles"]
    if culture:
        culture = int(max(100, 100 * round(culture * pace ** ai.rules.LENGTH_PACE_RENOWN_EXP / 100.0)))
    if tiles:
        tiles = int(max(5, 5 * round(tiles * pace ** ai.rules.LENGTH_PACE_FRONTIER_EXP / 5.0)))
    conn.execute("UPDATE games SET level_pace=?, win_culture=?, win_tiles=? WHERE code=?",
                 (pace, culture, tiles, code))


# When the 0.54 server went live (set at deploy).
HALF_PAST_DAY_FROM = 1792131571


def half_past_day_game(game):
    """Food, gold and science halve past your usual day, like production and
    culture: 0.54 games from HALF_PAST_DAY_FROM, and every game from 0.54.2."""
    return True


# When the 0.51 server went live (set at deploy).
WHEEL_STEPS_FROM = 1792045210


def wheel_steps_game(game):
    """0.51+ games: The Wheel speeds up unit steps only, not tile payouts, and
    the Trial is priced to match."""
    return (version_tuple(game["made_with"]) >= (0, 51, 0)
            and (game["created_at"] or 0) >= WHEEL_STEPS_FROM)


# When the 0.50 server went live (set at deploy).
CAPITAL_BOOST_FROM = 1792024278


def capital_boost_game(game):
    """0.50+ games: the capital's Palace adds production to every payout."""
    return (version_tuple(game["made_with"]) >= (0, 50, 0)
            and (game["created_at"] or 0) >= CAPITAL_BOOST_FROM)


# When the 0.49 server went live (set at deploy).
WORKS_FROM = 1792018285


def works_game(game):
    """0.49+ games: culture buys Works of Writing and Art, which earn Renown
    from slots in Archives and Museums; culture buildings make no Renown of
    their own, and Spies can steal Art."""
    return (version_tuple(game["made_with"]) >= (0, 49, 0)
            and (game["created_at"] or 0) >= WORKS_FROM)


def volcanoes_game(game):
    """Volcano level: 1 in 0.42 games (volcanoes erupt twice a game; Builders
    repair the land), 2 in 0.43+ games (one more volcano a map), 3 in 0.48+
    games (an ash ring two tiles out, volcanoes further from starts), else 0."""
    if (version_tuple(game["made_with"]) >= (0, 48, 0)
            and (game["created_at"] or 0) >= ASH_FALL_FROM):
        return 3
    if (version_tuple(game["made_with"]) >= (0, 43, 0)
            and (game["created_at"] or 0) >= MORE_VOLCANOES_FROM):
        return 2
    return int(version_tuple(game["made_with"]) >= (0, 42, 0)
               and (game["created_at"] or 0) >= VOLCANOES_FROM)


def city_projects_game(game):
    """0.41+ games: Scholarships and Festival, and conversion projects need techs."""
    return improvement_upgrades_game(game)      # same release, same cut-off


def science_trial_game(game):
    """0.36+ games run the victory project on science you direct into it.
    Older games keep the production project they were started with."""
    return version_tuple(game["made_with"]) >= (0, 36, 0)


def random_eurekas_game(game):
    return version_tuple(game["made_with"]) >= (0, 23, 0)


def full_eureka_pools_game(game):
    return version_tuple(game["made_with"]) >= (0, 24, 0)


# Set when the 0.37 server went live, so a game a 0.37 add-on made against the
# older server (which sent no flag) keeps the Eureka goals it started with.
TIERED_EUREKAS_FROM = 1791004332


def tiered_eurekas_game(game):
    """0.37+ Eureka goals: harder, and scaled to where each tech sits in the tree."""
    return (version_tuple(game["made_with"]) >= (0, 37, 0)
            and (game["created_at"] or 0) >= TIERED_EUREKAS_FROM)


def espionage_game(game):
    """0.35+ games have Espionage and the Covert Operation."""
    return version_tuple(game["made_with"]) >= (0, 35, 0)


KEYED = ("/countries", "/buy", "/country")      # nobody does these without a key


def _key_ok(conn, uid, key, must=False):
    """Is this really them? A player's first key is kept (as a hash) and asked for ever
    after. Add-ons from before keys send none, and play on until they update."""
    given = hashlib.sha256(key.encode()).hexdigest() if isinstance(key, str) and 32 <= len(key) <= 128 else None
    row = conn.execute("SELECT hash FROM player_keys WHERE uid=?", (uid,)).fetchone()
    if not row and given:
        conn.execute("INSERT OR IGNORE INTO player_keys (uid, hash, at) VALUES (?,?,?)", (uid, given, now()))
        conn.commit()
        row = conn.execute("SELECT hash FROM player_keys WHERE uid=?", (uid,)).fetchone()
    if not row:
        return not must
    return bool(given) and hmac.compare_digest(given, row["hash"])


@app.before_request
def check_player():
    """Every request that says who it's from proves it here, before anything else."""
    if request.method != "POST" or request.path == "/shop/hook":
        return None
    data = request.get_json(silent=True) or {}       # as require() reads it: nothing there names nobody
    if not isinstance(data, dict):
        return jsonify(error="not a request"), 400
    uid = data.get("uid")
    if uid is None:
        return None
    if not isinstance(uid, str) or len(uid) > 64:
        return jsonify(error="not a player"), 400
    if not _key_ok(db(), uid, data.get("key"), request.path in KEYED):
        return jsonify(error="The server couldn't confirm it's you. Try again, or leave your game to start fresh.", why="wrong_key"), 403
    return None


def require(*fields):
    data = request.get_json(silent=True) or {}
    missing = [f for f in fields if not data.get(f)]
    return data, missing


# ---------------------------------------------------------------------------
# Lobby
# ---------------------------------------------------------------------------

FINISHED_KEEP_SECONDS = 14 * 86400
PUBLIC_LOBBY_KEEP_SECONDS = 24 * 3600
# A game no person has synced for this long is over, and is removed with its
# computer players. Games only move when a person syncs, so an abandoned one
# would otherwise sit on the same day forever, taking up a seat.
ABANDONED_SECONDS = 7 * 86400
DEFAULT_WIN_WONDERS = 5   # first to finish this many different wonders wins


def _stored_empire(row):
    try:
        return json.loads(row["empire"]) if row["empire"] else {}
    except ValueError:
        return {}


# ---------------------------------------------------------------------------
# Victories. Mirrors state.victory_progress in the add-on; keep the two in step.
# ---------------------------------------------------------------------------

RENOWN_LEAD = 1.5      # renown must be at least this many times every other active player's
# ...less with more players (someone is always close behind). Mirrors
# rules.RENOWN_LEAD_BY_PLAYERS, which the add-on uses: change both together.
RENOWN_LEAD_BY_PLAYERS = {4: 1.35, 5: 1.25, 6: 1.2}


def renown_lead(players):
    return RENOWN_LEAD_BY_PLAYERS.get(min(int(players or 2), 6), RENOWN_LEAD)
WONDER_TARGET_FALLBACK = 5
PROVINCES_TO_WIN = 3   # mirrors rules.PROVINCES_TO_WIN for no-bot deployments


def _hex_distance(a, b):
    if BOTS_AVAILABLE:
        return mapgen.distance(a, b)             # knows the way round a looping map
    dq, dr = a[0] - b[0], a[1] - b[1]
    return (abs(dq) + abs(dq + dr) + abs(dr)) // 2


def _unkey(qr):
    try:
        q, r = str(qr).split(",")
        return int(q), int(r)
    except ValueError:
        return None


def _progress(conn, game, rows):
    """{uid: {victory: share 0..1}} for every player in the game."""
    wonders = game["win_wonders"] or DEFAULT_WIN_WONDERS
    t = now()
    claims = {}
    for c in conn.execute("SELECT uid, COUNT(*) n FROM claims WHERE code=? GROUP BY uid",
                          (game["code"],)):
        claims[c["uid"]] = c["n"]
    info = {}
    for r in rows:
        e = _stored_empire(r)
        info[r["uid"]] = {
            "wonders": max(float(e.get("victory_progress") or 0), float(len(set(e.get("wonders") or [])))),
            "renown": float(e.get("renown") or 0),
            # Land is counted by the client (the server can't tell land from water),
            # but never more than the tiles the server says they hold.
            "land": min(int(e.get("land_tiles") or 0), claims.get(r["uid"], 0)),
            # Land last night's upkeep paid for (0.34+ clients); older ones don't send it.
            "frontier_land": (min(int(e.get("land_tiles") or 0), claims.get(r["uid"], 0),
                                  int(e["frontier_land"]))
                              if e.get("frontier_land") is not None else None),
            # Computer players only move when a person syncs, so they're never "away".
            "active": bool(r["bot"]) or (t - r["last_seen"]) <= DORMANT_SECONDS,
            "wonder_production": int(e.get("wonder_production") or 0),
            "science_progress": float(e.get("science_progress") or 0),
            "frontier_provinces": int(e.get("frontier_provinces") or 0),
            "frontier_ready": bool(e.get("frontier_ready", True)),
        }
    out = {}
    for uid, p in info.items():
        prog = ({"science": min(1.0, p["science_progress"])} if science_game(game)
                else {"wonders": min(1.0, p["wonders"] / wonders)})
        if game["win_culture"]:
            others = [o["renown"] for u, o in info.items() if u != uid and o["active"]]
            need = max(float(game["win_culture"]), renown_lead(len(others) + 1) * max(others or [0.0]))
            prog["renown"] = min(1.0, p["renown"] / need) if need else 0.0
        if game["win_tiles"]:
            # Land counts once today's upkeep is covered (reviews and tonight's
            # gold); until then only what last night's upkeep paid for.
            land = (p["land"] if p["frontier_land"] is None or p["frontier_ready"]
                    else p["frontier_land"])
            frontier = (min(1.0, p["frontier_provinces"] / float(PROVINCES_TO_WIN))
                        if province_frontier_game(game) else
                        min(1.0, land / float(game["win_tiles"])))
            if frontier >= 1.0 and sustainable_frontier_game(game) and not p["frontier_ready"]:
                frontier = 0.99
            prog["frontier"] = frontier
        out[uid] = (prog, p)
    return out


def _check_result(conn, game):
    """(winner uid, reason) if the game has just been decided, else (None, None)."""
    rows = conn.execute("SELECT uid, day, empire, last_seen, bot FROM players WHERE code=?",
                        (game["code"],)).fetchall()
    if not rows:
        return None, None
    prog = _progress(conn, game, rows)
    first = "science" if science_game(game) else "wonders"
    # Frontier is won the moment you own the land target with today's review
    # upkeep done and tonight's gold upkeep on hand (frontier_ready). It used to
    # have to survive a night as well; frontier_holds is no longer written.
    for kind in (first, "renown", "frontier"):
        for r in rows:
            if prog[r["uid"]][0].get(kind, 0) >= 1.0 - 1e-9:
                return r["uid"], kind
    # 0.55.4+ games run until someone wins, up to the cap; older ones end at their length.
    last = game_state.rules.GAME_CAP_DAYS if paced_lengths_game(game) else game["target_days"]
    if max(r["day"] for r in rows) > last:
        return _closest(rows, prog), "time"
    return None, None


def _closest(rows, prog):
    """Closest to any victory, then total progress, then production into wonders."""
    def key(r):
        p, extra = prog[r["uid"]]
        return (round(max(p.values()), 4), round(sum(p.values()), 4), extra["wonder_production"])
    return max(rows, key=key)["uid"]


def _end_idle(conn, game):
    """A 0.55.4+ game no person has played for IDLE_END_DAYS: the closest player
    wins, and the game is kept like any finished one (older games are deleted)."""
    rows = conn.execute("SELECT uid, day, empire, last_seen, bot FROM players WHERE code=?",
                        (game["code"],)).fetchall()
    if not rows:
        return False
    conn.execute("UPDATE games SET status='finished', finished_at=?, winner=?, win_reason=?"
                 " WHERE code=?", (now(), _closest(rows, _progress(conn, game, rows)), "idle", game["code"]))
    return True


def _remove_player(conn, code, uid):
    """Take a person out of an unfinished game. Computer players don't keep a
    game going once every person has left, so the last person out ends it."""
    game = conn.execute("SELECT status, host FROM games WHERE code=?", (code,)).fetchone()
    conn.execute("DELETE FROM players WHERE code=? AND uid=?", (code, uid))
    conn.execute("DELETE FROM claims WHERE code=? AND uid=?", (code, uid))
    people = conn.execute("SELECT COUNT(*) c FROM players WHERE code=? AND bot IS NULL",
                          (code,)).fetchone()["c"]
    if people == 0:
        for table in GAME_TABLES:
            conn.execute(f"DELETE FROM {table} WHERE code=?", (code,))
    elif game and game["status"] == "lobby" and game["host"] == uid:
        successor = conn.execute(
            "SELECT uid FROM players WHERE code=? AND bot IS NULL ORDER BY slot LIMIT 1",
            (code,)).fetchone()
        if successor:
            conn.execute("UPDATE games SET host=? WHERE code=?", (successor["uid"], code))


def _leave(conn, code, uid, full=None):
    """A person leaves an unfinished game: a computer player takes over their
    empire if the game is under way and other people are still in it."""
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    if not (game and _replace_with_bot(conn, game, uid, full)):
        _remove_player(conn, code, uid)


def _replace_with_bot(conn, game, uid, full=None):
    """Hand a leaving person's empire to a computer player, so a game under way
    carries on for everyone else. Returns True if it did.

    `full` is the empire from the person's own save (sent with /leave). Without
    it the empire is rebuilt from what the server holds, which keeps the cities,
    land, techs and wonders but not queues, stores or research in progress.
    """
    code = game["code"]
    if not BOTS_AVAILABLE or game["status"] != "active" or not game["map_w"]:
        return False
    row = conn.execute("SELECT * FROM players WHERE code=? AND uid=? AND bot IS NULL",
                       (code, uid)).fetchone()
    people = conn.execute("SELECT COUNT(*) c FROM players WHERE code=? AND bot IS NULL AND uid!=?",
                          (code, uid)).fetchone()["c"]
    if not row or not people:
        return False
    try:
        if not (isinstance(full, dict) and full.get("uid") == uid
                and isinstance(full.get("cities"), list) and full["cities"]
                and isinstance(full.get("techs"), dict)):
            full = _empire_from_public(game, row)
        if not full or not full.get("cities"):
            return False
        e = game_state.migrate_empire(full)
        e["uid"] = uid
        e["name"] = row["name"]
        e["baseline"] = int(row["baseline"] or e.get("baseline") or 100)
        e.pop("popups", None)
        e.pop("eruption_notes", None)
        e.pop("debug_used", None)
        e.pop("ai", None)
        level = ai.DEFAULT_LEVEL
        ai.seat(e, _leaver_strategy(conn, game, uid), level)
    except Exception:
        app.logger.exception("couldn't hand %s in %s to a computer player", uid, code)
        return False
    conn.execute("UPDATE players SET bot=?, last_seen=? WHERE code=? AND uid=?",
                 (level, now(), code, uid))
    conn.execute("INSERT OR REPLACE INTO bots (code, uid, level, empire, last_step, busy_until)"
                 " VALUES (?,?,?,?,0,0)", (code, uid, level, json.dumps(e)))
    return True


def _leaver_strategy(conn, game, uid):
    """The victory the leaving person was closest to, if they were anywhere near one."""
    rows = conn.execute("SELECT uid, day, empire, last_seen, bot FROM players WHERE code=?",
                        (game["code"],)).fetchall()
    try:
        prog = _progress(conn, game, rows).get(uid, ({}, {}))[0]
    except Exception:
        prog = {}
    kinds = {k: v for k, v in prog.items() if k in ("science", "wonders", "renown", "frontier")}
    if kinds and max(kinds.values()) >= 0.15:
        return max(kinds, key=kinds.get)
    return _pick_strategy(conn, game["code"])


def _empire_from_public(game, row):
    """A playable empire rebuilt from the trimmed one a client syncs."""
    pub = _stored_empire(row)
    if not pub.get("cities"):
        return None
    uid = row["uid"]
    world = _game_world(game)
    for k in pub.get("claimed_tiles") or []:
        if k in world["tiles"]:
            world["tiles"][k]["owner"] = uid
    first = pub["cities"][0]
    e = game_state.new_empire(uid, row["name"], row["baseline"] or 100, (first["q"], first["r"]))
    e["target_days"] = game["target_days"]
    e["trial_science_cost"] = trial_science_cost(game)
    e["country_craft"], e["country_kit"] = country_craft_game(game), country_kit_game(game)
    e["long_pace"] = long_pace_game(game)
    e["country"] = seat_country(game, row)
    e["country_begun"] = True
    for c in pub["cities"]:
        n = len(e["cities"])
        game_state.found_city(e, world, c["q"], c["r"], c.get("name"))
        if len(e["cities"]) > n:
            city = e["cities"][-1]
            city["pop"] = max(1, int(c.get("pop") or 1))
            if c.get("walls"):
                city["buildings"].append("walls")
    if not e["cities"]:
        return None
    capital = e["cities"][0]
    e["techs"]["researched"] = list(pub.get("techs") or [])
    e["wonders"] = list(pub.get("wonders") or [])
    e["eurekas"] = list(pub.get("eurekas") or [])
    e["building_tiles"] = dict(pub.get("building_kinds") or {})
    for kind in set(e["building_tiles"].values()):
        if kind in ai.rules.BUILDINGS and kind not in capital["buildings"]:
            capital["buildings"].append(kind)
    e["wonder_tiles"] = {k: w for k, w in (pub.get("wonder_kinds") or {}).items()
                         if k in (pub.get("wonder_tiles") or ())}
    e["resources"]["culture"] = float(pub.get("culture") or 0)
    e["renown"] = float(pub.get("renown") or 0)
    e["improvements"] = dict(pub.get("improvements") or {})
    e["upgraded"] = [str(k) for k in (pub.get("upgraded") or [])][:300]
    e["repaired"] = {str(k): int(v or 0) for k, v in dict(pub.get("repaired") or {}).items()}
    e["chopped"] = list(pub.get("chopped") or [])
    e["fortified"] = list(pub.get("fortified") or [])
    e["outposts"] = [dict(o) for o in pub.get("outposts") or []]
    e["day"] = int(row["day"] or 1)
    e["wonder_production"] = float(pub.get("wonder_production") or 0)
    open_techs = game_state.available_techs(e)
    if open_techs:
        game_state.set_research(e, min(open_techs, key=lambda t: ai.rules.TECHS[t].get("cost", 0)))
    return e


def _other_games(conn, uid, code=None):
    """Unfinished games this person sits in, apart from `code`."""
    return [r["code"] for r in conn.execute(
        "SELECT p.code FROM players p JOIN games g ON g.code=p.code"
        " WHERE p.uid=? AND p.bot IS NULL AND g.status!='finished' AND p.code!=?",
        (uid, code or ""))]


def _purge_abandoned(conn):
    """One game per person, and no games nobody plays.

    A person seated in several unfinished games (from before the one-game rule,
    or a leave that never reached the server) keeps the one they synced last.
    Then any unfinished game no person has synced for ABANDONED_SECONDS goes.
    """
    seats = {}
    for r in conn.execute("SELECT p.uid, p.code, p.last_seen FROM players p JOIN games g"
                          " ON g.code=p.code WHERE p.bot IS NULL AND g.status!='finished'"):
        seats.setdefault(r["uid"], []).append((r["last_seen"] or 0, r["code"]))
    for uid, games in seats.items():
        keep = max(games)[1]
        for _seen, code in games:
            if code != keep:
                _leave(conn, code, uid)
    cutoff = now() - ABANDONED_SECONDS
    idle_cutoff = now() - game_state.rules.IDLE_END_DAYS * 86400
    for g in conn.execute("SELECT * FROM games WHERE status IN ('active', 'lobby')").fetchall():
        last = conn.execute("SELECT MAX(last_seen) m FROM players WHERE code=? AND bot IS NULL",
                            (g["code"],)).fetchone()["m"]
        if (g["status"] == "active" and paced_lengths_game(g) and last is not None
                and last < idle_cutoff and _end_idle(conn, g)):
            continue
        if last is None or last < cutoff:
            for table in GAME_TABLES:
                conn.execute(f"DELETE FROM {table} WHERE code=?", (g["code"],))


def _purge_finished(conn):
    """Delete old results and abandoned public waiting rooms."""
    cutoff = now() - FINISHED_KEEP_SECONDS
    old = [r["code"] for r in conn.execute(
        "SELECT code FROM games WHERE status='finished' AND finished_at IS NOT NULL"
        " AND finished_at < ?", (cutoff,))]
    for code in old:
        for table in GAME_TABLES:
            conn.execute(f"DELETE FROM {table} WHERE code=?", (code,))
    stale = [r["code"] for r in conn.execute(
        "SELECT code FROM games WHERE status='lobby' AND is_public=1 AND created_at < ?",
        (now() - PUBLIC_LOBBY_KEEP_SECONDS,))]
    for code in stale:
        for table in GAME_TABLES:
            conn.execute(f"DELETE FROM {table} WHERE code=?", (code,))
    _purge_abandoned(conn)


GAME_TABLES = ("games", "players", "claims", "wonders", "villages", "bots", "frontier_holds",
               "spy_ops", "captures", "pillages")


@app.route("/create", methods=["POST"])
def create():
    data, missing = require("uid", "name", "baseline")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    if version_tuple(data.get("version")) < version_tuple(MIN_CLIENT_VERSION):
        return jsonify(error="client_outdated", latest=LATEST_CLIENT_VERSION), 426

    conn = db()
    _purge_finished(conn)
    if data.get("public"):
        waiting = conn.execute(
            "SELECT g.code FROM games g JOIN players p ON p.code=g.code"
            " WHERE p.uid=? AND g.status='lobby' AND g.is_public=1 LIMIT 1",
            (data["uid"],)).fetchone()
        if waiting:
            return jsonify(error="You already have a public game waiting."), 409
    code = make_code(conn)
    seed = random.randint(1, 2 ** 31 - 1)
    players = max(2, min(int(data.get("players", 2)), MAX_PLAYERS))
    days = max(MIN_GAME_DAYS, min(int(data.get("days", 7)), 21))

    map_w, map_h = _map_size(data)
    if map_w and BOTS_AVAILABLE and _new_lands_now(data):
        map_w, map_h = mapgen.size_for_players(players, True, _loop_now(data))     # the client is told the size back
    try:
        win_wonders = max(1, min(int(data.get("win_wonders") or DEFAULT_WIN_WONDERS), 12))
    except (TypeError, ValueError):
        win_wonders = DEFAULT_WIN_WONDERS
    win_culture = _bounded_int(data.get("win_culture"), 50, 100000)
    win_tiles = _bounded_int(data.get("win_tiles"), 10, 5000)
    conn.execute(
        "INSERT INTO games (code, seed, host, max_players, target_days, created_at, map_w, map_h,"
        " win_wonders, win_culture, win_tiles, wonder_sites, made_with, is_public)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (code, seed, data["uid"], players, days, now(), map_w, map_h, win_wonders,
         win_culture, win_tiles, 1 if data.get("wonder_sites") else 0, data.get("version"),
         1 if data.get("public") else 0),
    )
    _seat(conn, code, data, slot=0)
    status = "lobby"
    bots = _bounded_int(data.get("bots"), 0, players - 1) or 0
    if bots:
        if not BOTS_AVAILABLE or not map_w:
            conn.rollback()
            return jsonify(error="This server can't run computer players."), 501
        game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
        for _ in range(bots):
            _seat_bot(conn, game, data.get("bot_level"), int(data["baseline"]))
        # Everyone else is a computer, so there's nobody to wait for.
        if data.get("start") and bots == players - 1:
            conn.execute("UPDATE games SET status='active', started_at=? WHERE code=?", (now(), code))
            _game_starts(conn, code)
            win_culture, win_tiles = conn.execute(
                "SELECT win_culture, win_tiles FROM games WHERE code=?", (code,)).fetchone()
            status = "active"
    conn.commit()
    return jsonify(code=code, seed=seed, slot=0, max_players=players, target_days=days,
                   server_day_key=1 if status == "active" else 0,
                   start_countries=_start_countries(conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()),
                   map_w=map_w, map_h=map_h, win_culture=win_culture, win_tiles=win_tiles,
                   wonder_sites=bool(data.get("wonder_sites")),
                   science_victory=version_tuple(data.get("version")) >= (0, 9, 0), status=status,
                   unique_wonders=version_tuple(data.get("version")) >= (0, 10, 0),
                   spatial_buildings=version_tuple(data.get("version")) >= (0, 11, 0),
                   expanded_biomes=version_tuple(data.get("version")) >= (0, 11, 0),
                   varied_terrain=version_tuple(data.get("version")) >= (0, 36, 0),
                   resource_rarity=version_tuple(data.get("version")) >= (0, 38, 0),
                   border_rivers=(version_tuple(data.get("version")) >= (0, 57, 0)
                                  and time.time() >= BORDER_RIVERS_FROM),
                   more_wonders=(version_tuple(data.get("version")) >= (0, 58, 0)
                                 and time.time() >= MORE_WONDERS_FROM),
                   more_resources=(version_tuple(data.get("version")) >= (0, 59, 0)
                                   and time.time() >= MORE_RESOURCES_FROM),
                   sustainable_frontier=version_tuple(data.get("version")) >= (0, 13, 0),
                   province_frontier=(0, 15, 0) <= version_tuple(data.get("version")) < (0, 18, 0),
                   paired_provinces=(0, 16, 0) <= version_tuple(data.get("version")) < (0, 18, 0),
                   province_objectives=(0, 17, 0) <= version_tuple(data.get("version")) < (0, 18, 0),
                   territory_frontier=version_tuple(data.get("version")) >= (0, 18, 0),
                   survey_branch=version_tuple(data.get("version")) >= (0, 19, 0),
                   survey_before_carto=version_tuple(data.get("version")) >= (0, 20, 0),
                   tangible_eurekas=version_tuple(data.get("version")) >= (0, 21, 0),
                   challenging_eurekas=version_tuple(data.get("version")) >= (0, 22, 0),
                   random_eurekas=version_tuple(data.get("version")) >= (0, 23, 0),
                   full_eureka_pools=version_tuple(data.get("version")) >= (0, 24, 0),
                   tiered_eurekas=version_tuple(data.get("version")) >= (0, 37, 0),
                   gold_land=version_tuple(data.get("version")) >= (0, 39, 0),
                   tile_production=version_tuple(data.get("version")) >= (0, 40, 0),
                   improvement_upgrades=version_tuple(data.get("version")) >= (0, 41, 0),
                   city_projects=version_tuple(data.get("version")) >= (0, 41, 0),
                   volcanoes=(3 if version_tuple(data.get("version")) >= (0, 48, 0) else
                              2 if version_tuple(data.get("version")) >= (0, 43, 0) else
                              int(version_tuple(data.get("version")) >= (0, 42, 0))),
                   prod_par=version_tuple(data.get("version")) >= (0, 44, 0),
                   no_peak_sites=version_tuple(data.get("version")) >= (0, 45, 0),
                   dear_techs=version_tuple(data.get("version")) >= (0, 45, 0),
                   trial_phases=version_tuple(data.get("version")) >= (0, 46, 0),
                   pillage=version_tuple(data.get("version")) >= (0, 47, 0),
                   works=version_tuple(data.get("version")) >= (0, 49, 0),
                   wonder_land=(version_tuple(data.get("version")) >= (0, 64, 0)
                                and time.time() >= WONDER_LAND_FROM),
                   wonder_craft=(version_tuple(data.get("version")) >= (0, 69, 0)
                                 and time.time() >= WONDER_CRAFT_FROM),
                   country_craft=(version_tuple(data.get("version")) >= (0, 69, 0)
                                  and time.time() >= COUNTRY_CRAFT_FROM),
                   country_kit=(version_tuple(data.get("version")) >= (0, 70, 0)
                                and time.time() >= max(COUNTRY_KIT_FROM, COUNTRY_CRAFT_FROM)),
                   long_pace=version_tuple(data.get("version")) >= (0, 71, 0) and time.time() >= LONG_PACE_FROM,
                   new_lands=_new_lands_now(data),
                   wonder_ground=version_tuple(data.get("version")) >= (0, 66, 0) and _new_lands_now(data),
                   capital_boost=version_tuple(data.get("version")) >= (0, 50, 0),
                   wheel_steps=version_tuple(data.get("version")) >= (0, 51, 0),
                   rules_052=version_tuple(data.get("version")) >= (0, 52, 0),
                   half_past_day=True,     # every game from 0.54.2 (half_past_day_game)
                   paced_lengths=version_tuple(data.get("version")) >= (0, 55, 4),
                   science_rework=version_tuple(data.get("version")) >= (0, 56, 24),
                   cheap_works=(version_tuple(data.get("version")) >= (0, 63, 0)
                                and time.time() >= CHEAP_WORKS_FROM),
                   double_science=version_tuple(data.get("version")) >= (0, 66, 0),
                   trial_unlocks=(version_tuple(data.get("version")) >= (0, 68, 0)
                                  and time.time() >= TRIAL_UNLOCKS_FROM),
                   foxglove_spread=(version_tuple(data.get("version")) >= (0, 68, 0)
                                    and time.time() >= TRIAL_UNLOCKS_FROM),
                   spy_missions=version_tuple(data.get("version")) >= (0, 45, 0),   # spy_missions_game
                   public=bool(data.get("public")),
                   host=data["uid"], players=_roster(conn, code))


def _lobby_response(conn, game, uid, slot):
    """The common create/join response for an existing waiting room."""
    return dict(code=game["code"], seed=game["seed"], slot=slot,
                server_day_key=server_match_day(game),
                status=game["status"], max_players=game["max_players"],
                target_days=game["target_days"], players=_roster(conn, game["code"]),
                map_w=game["map_w"], map_h=game["map_h"],
                win_culture=game["win_culture"], win_tiles=game["win_tiles"],
                wonder_sites=bool(game["wonder_sites"]), science_victory=science_game(game),
                unique_wonders=unique_wonder_game(game),
                spatial_buildings=spatial_building_game(game),
                expanded_biomes=spatial_building_game(game),
                varied_terrain=varied_terrain_game(game),
                resource_rarity=resource_rarity_game(game),
                border_rivers=border_rivers_game(game),
                more_wonders=more_wonders_game(game),
                more_resources=more_resources_game(game), wonder_land=wonder_land_game(game), wonder_craft=wonder_craft_game(game),
                country_craft=country_craft_game(game), country_kit=country_kit_game(game), long_pace=long_pace_game(game), start_countries=_start_countries(game),
                new_lands=new_lands_game(game), wonder_ground=wonder_ground_game(game),
                sustainable_frontier=sustainable_frontier_game(game),
                province_frontier=province_frontier_game(game),
                paired_provinces=paired_province_game(game),
                province_objectives=province_objectives_game(game),
                territory_frontier=territory_frontier_game(game),
                survey_branch=survey_branch_game(game),
                survey_before_carto=survey_before_carto_game(game),
                tangible_eurekas=tangible_eurekas_game(game),
                challenging_eurekas=challenging_eurekas_game(game),
                random_eurekas=random_eurekas_game(game),
                full_eureka_pools=full_eureka_pools_game(game),
                tiered_eurekas=tiered_eurekas_game(game),
                gold_land=gold_land_game(game),
                tile_production=tile_production_game(game),
                improvement_upgrades=improvement_upgrades_game(game),
                city_projects=city_projects_game(game),
                volcanoes=volcanoes_game(game),
                prod_par=prod_par_game(game),
                no_peak_sites=no_peak_sites_game(game),
                dear_techs=dear_techs_game(game),
                trial_phases=trial_phases_game(game),
                pillage=pillage_game(game),
                works=works_game(game),
                capital_boost=capital_boost_game(game),
                wheel_steps=wheel_steps_game(game),
                rules_052=rules_052_game(game),
                half_past_day=half_past_day_game(game),
                paced_lengths=paced_lengths_game(game),
                science_rework=science_rework_game(game),
                cheap_works=cheap_works_game(game),
                double_science=double_science_game(game),
                trial_unlocks=trial_unlocks_game(game), foxglove_spread=foxglove_spread_game(game),
                foxglove_few=foxglove_few_game(game),
                level_pace=level_pace_of(game),
                spy_missions=spy_missions_game(game),
                espionage=espionage_game(game),
                public=bool(game["is_public"]), host=game["host"])


@app.route("/public_games", methods=["POST"])
def public_games():
    data, missing = require("uid")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    conn = db()
    _purge_finished(conn)
    games = []
    rows = conn.execute(
        "SELECT g.*, COUNT(p.uid) AS seats,"
        " SUM(CASE WHEN p.bot IS NULL THEN 1 ELSE 0 END) AS people,"
        " SUM(CASE WHEN p.bot IS NOT NULL THEN 1 ELSE 0 END) AS bots"
        " FROM games g JOIN players p ON p.code=g.code"
        " WHERE g.status='lobby' AND g.is_public=1"
        " GROUP BY g.code HAVING COUNT(p.uid) < g.max_players"
        " ORDER BY g.created_at ASC LIMIT 30"
    ).fetchall()
    for game in rows:
        if rules_of(game["made_with"]) != rules_of(data.get("version")):
            continue
        host = conn.execute("SELECT name FROM players WHERE code=? AND uid=?",
                            (game["code"], game["host"])).fetchone()
        games.append({"code": game["code"], "host": host["name"] if host else "Player",
                      "players": game["max_players"], "days": game["target_days"],
                      "seats": game["seats"], "people": game["people"],
                      "bots": game["bots"]})
    conn.commit()
    return jsonify(games=games)


@app.route("/quick_match", methods=["POST"])
def quick_match():
    data, missing = require("uid", "name", "baseline")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    if version_tuple(data.get("version")) < version_tuple(MIN_CLIENT_VERSION):
        return jsonify(error="client_outdated", latest=LATEST_CLIENT_VERSION), 426
    players = max(2, min(int(data.get("players", 2)), MAX_PLAYERS))
    days = max(MIN_GAME_DAYS, min(int(data.get("days", 7)), 21))
    map_w, map_h = _map_size(data)
    if not map_w:
        return jsonify(error="invalid map size"), 400
    if BOTS_AVAILABLE and _new_lands_now(data):
        map_w, map_h = mapgen.size_for_players(players, True, _loop_now(data))

    conn = db()
    conn.execute("BEGIN IMMEDIATE")
    _purge_finished(conn)
    # Reopening Quick Match should return the public lobby this player already holds.
    game = conn.execute(
        "SELECT g.* FROM games g JOIN players p ON p.code=g.code"
        " WHERE p.uid=? AND g.status='lobby' AND g.is_public=1"
        " ORDER BY g.created_at LIMIT 1", (data["uid"],)).fetchone()
    slot = None
    if game:
        slot = conn.execute("SELECT slot FROM players WHERE code=? AND uid=?",
                            (game["code"], data["uid"])).fetchone()["slot"]
    else:
        candidates = conn.execute(
            "SELECT g.* FROM games g WHERE g.status='lobby' AND g.is_public=1"
            " AND g.max_players=? AND g.target_days=? ORDER BY g.created_at",
            (players, days)).fetchall()
        game = next((g for g in candidates
                     if rules_of(g["made_with"]) == rules_of(data.get("version"))
                     and conn.execute("SELECT COUNT(*) c FROM players WHERE code=?",
                                      (g["code"],)).fetchone()["c"] < players), None)
        if game:
            slot = _free_slot(conn, game["code"], players)
            _seat(conn, game["code"], data, slot)
        else:
            code, seed = make_code(conn), random.randint(1, 2 ** 31 - 1)
            win_culture = _bounded_int(data.get("win_culture"), 50, 100000)
            win_tiles = _bounded_int(data.get("win_tiles"), 10, 5000)
            conn.execute(
                "INSERT INTO games (code, seed, host, max_players, target_days, created_at,"
                " map_w, map_h, win_wonders, win_culture, win_tiles, wonder_sites, made_with, is_public)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                (code, seed, data["uid"], players, days, now(), map_w, map_h,
                 DEFAULT_WIN_WONDERS, win_culture, win_tiles, 1, data.get("version")))
            _seat(conn, code, data, 0)
            slot = 0
            game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()

    seated = conn.execute("SELECT COUNT(*) c FROM players WHERE code=?",
                          (game["code"],)).fetchone()["c"]
    if seated >= game["max_players"] and game["status"] == "lobby":
        conn.execute("UPDATE games SET status='active', started_at=? WHERE code=?",
                     (now(), game["code"]))
        _game_starts(conn, game["code"])
        game = conn.execute("SELECT * FROM games WHERE code=?", (game["code"],)).fetchone()
    conn.commit()
    return jsonify(**_lobby_response(conn, game, data["uid"], slot))


def _bounded_int(value, lo, hi):
    """An optional whole number from a client, or None if missing or out of range."""
    try:
        v = int(value)
    except (TypeError, ValueError):
        return None
    return v if lo <= v <= hi else None


def _seat(conn, code, data, slot):
    """Seat a person in a game. One game at a time: joining one leaves the rest."""
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    country = _pick_country(conn, game, slot, data.get("country"), data["uid"]) if BOTS_AVAILABLE else None
    conn.execute(
        "INSERT OR REPLACE INTO players"
        " (uid, code, name, baseline, slot, empire, score, day, last_seen, version, country)"
        " VALUES (?,?,?,?,?,NULL,0,1,?,?,?)",
        (data["uid"], code, data["name"][:24], int(data["baseline"]), slot,
         now(), data.get("version"), country),
    )
    for other in _other_games(conn, data["uid"], code):
        _leave(conn, other, data["uid"])


@app.route("/join", methods=["POST"])
def join():
    data, missing = require("uid", "name", "baseline", "code")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    if version_tuple(data.get("version")) < version_tuple(MIN_CLIENT_VERSION):
        return jsonify(error="client_outdated", latest=LATEST_CLIENT_VERSION), 426

    conn = db()
    # Seat selection and insertion must be one transaction or two simultaneous
    # public joins can be handed the same final slot.
    conn.execute("BEGIN IMMEDIATE")
    code = data["code"].strip().upper()
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    if not game:
        return jsonify(error="no such game"), 404
    # Clients older than scaled maps would silently generate the old 24x16 map
    # and play on a different board from everyone else.
    if game["map_w"] and version_tuple(data.get("version")) < version_tuple(SCALED_MAPS_VERSION):
        return jsonify(error="client_outdated", latest=LATEST_CLIENT_VERSION), 426
    # Older clients can't see Renown or Frontier, or have their land taken correctly.
    if ((game["win_culture"] or game["win_tiles"])
            and version_tuple(data.get("version")) < version_tuple(VICTORIES_VERSION)):
        return jsonify(error="client_outdated", latest=LATEST_CLIENT_VERSION), 426
    # Everyone plays by the rules of the version that made the game (0.7.0 took
    # faith out and put Outposts behind Cartography, for example).
    if rules_of(data.get("version")) < rules_of(game["made_with"]):
        return jsonify(error="client_outdated", latest=game["made_with"]), 426

    seated = conn.execute(
        "SELECT slot FROM players WHERE code=? AND uid=? AND bot IS NULL", (code, data["uid"])
    ).fetchone()
    if seated:
        slot = seated["slot"]
        conn.execute("UPDATE players SET last_seen=?, version=? WHERE code=? AND uid=?",
                     (now(), data.get("version"), code, data["uid"]))
    else:
        if game["status"] != "lobby":
            return jsonify(error="game already started"), 409
        taken = conn.execute("SELECT COUNT(*) c FROM players WHERE code=?",
                             (code,)).fetchone()["c"]
        if taken >= game["max_players"]:
            return jsonify(error="game is full"), 409
        slot = _free_slot(conn, code, game["max_players"])
        _seat(conn, code, data, slot)
    seated_count = conn.execute("SELECT COUNT(*) c FROM players WHERE code=?",
                                (code,)).fetchone()["c"]
    if game["is_public"] and game["status"] == "lobby" and seated_count >= game["max_players"]:
        conn.execute("UPDATE games SET status='active', started_at=? WHERE code=?", (now(), code))
        _game_starts(conn, code)
        game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    conn.commit()

    return jsonify(**_lobby_response(conn, game, data["uid"], slot))


def _free_slot(conn, code, max_players):
    """Lowest start position nobody holds. (Counting players handed out a seat
    that was still taken whenever someone before you had left.)"""
    used = {r["slot"] for r in conn.execute("SELECT slot FROM players WHERE code=?", (code,))}
    return next((s for s in range(max_players) if s not in used), len(used))


def _roster(conn, code):
    rows = conn.execute(
        "SELECT uid, name, slot, score, day, last_seen, baseline, empire, bot, country"
        " FROM players WHERE code=? ORDER BY slot", (code,)
    ).fetchall()
    t = now()
    # Units a Warrior has taken stay in their owner's stored empire until the
    # owner next syncs; leave them out so nobody can take the same one again.
    captured = {(c["to_uid"], c["unit"]) for c in
                conn.execute("SELECT to_uid, unit FROM captures WHERE code=?", (code,))}
    out = []
    for r in rows:
        try:
            empire = json.loads(r["empire"]) if r["empire"] else {}
        except ValueError:
            empire = {}
        out.append({
            "uid": r["uid"], "name": r["name"], "slot": r["slot"],
            "score": r["score"], "day": r["day"], "baseline": r["baseline"],
            "dormant": not r["bot"] and (t - r["last_seen"]) > DORMANT_SECONDS,
            "bot": r["bot"], "country": r["country"],
            "seconds_since_seen": t - r["last_seen"],
            # The map draws rival cities from here; without them you could see a
            # rival's borders but never the cities inside them.
            # Walls tell other players which of this land they can't take (worked tiles are no longer safe).
            "cities": [{"name": c.get("name"), "q": c.get("q"), "r": c.get("r"),
                        "pop": c.get("pop"), "worked": list(c.get("worked") or [])[:40],
                        "walls": bool(c.get("walls"))}
                       for c in (empire.get("cities") or [])][:40],
            "culture": int(empire.get("culture") or 0),
            "renown": int(empire.get("renown") or 0),
            # 0.49+ (works): the Art a Spy could take, so rivals can aim at it.
            "art": [{"id": str(w.get("id")), "name": str(w.get("name"))}
                    for w in (empire.get("art") or []) if isinstance(w, dict)][:40],
            # Whether they could send Spies (computer players wait for it before
            # researching Counterintelligence). People's rows list techs, bots' hold a dict.
            "espionage": game_state.rules.SPY_TECH in set(
                (empire.get("techs") or {}).get("researched") or [] if isinstance(empire.get("techs"), dict)
                else empire.get("techs") or []),
            "outposts": [{"q": o.get("q"), "r": o.get("r")} for o in (empire.get("outposts") or [])][:OUTPOST_SYNC_CAP],
            # Units are public: an Outpost walking to its site can be intercepted.
            "units": [{"id": str(u.get("id")), "type": str(u.get("type")),
                       "q": u.get("q"), "r": u.get("r")}
                      for u in (empire.get("units") or []) if isinstance(u, dict)
                      and (r["uid"], str(u.get("id"))) not in captured][:40],
            "fortified": [str(k) for k in (empire.get("fortified") or [])][:60],
            # Farms, mines, camps and chopped forests, drawn on everyone's map.
            "improvements": {str(k): str(v) for k, v in
                             list((empire.get("improvements") or {}).items())[:300]}
                            if isinstance(empire.get("improvements"), dict) else {},
            "chopped": [str(k) for k in (empire.get("chopped") or [])][:300],
            "upgraded": [str(k) for k in (empire.get("upgraded") or [])][:300],
            "repaired": {str(k): int(v or 0) for k, v in
                         list((empire.get("repaired") or {}).items())[:200]}
                        if isinstance(empire.get("repaired"), dict) else {},
            "building_tiles": [str(k) for k in (empire.get("building_tiles") or [])][:200],
            # What stands on those tiles, so everyone's map draws the right art.
            "building_kinds": {str(k): str(v) for k, v in
                               list((empire.get("building_kinds") or {}).items())[:200]}
                              if isinstance(empire.get("building_kinds"), dict) else {},
            "wonder_kinds": {str(k): str(v) for k, v in
                             list((empire.get("wonder_kinds") or {}).items())[:24]}
                            if isinstance(empire.get("wonder_kinds"), dict) else {},
            "wonder_tiles": [str(k) for k in (empire.get("wonder_tiles") or [])][:12],
            "wonder_building": [str(k) for k in (empire.get("wonder_building") or [])][:12],
            "land_tiles": int(empire.get("land_tiles") or 0),
            "frontier_land": (int(empire["frontier_land"])
                              if empire.get("frontier_land") is not None else None),
            "debug": bool(empire.get("debug_used")),
            "techs": len(empire.get("techs") or []),
            **_kit_row(empire),
            "wonders": list(dict.fromkeys(empire.get("wonders") or []))[:12],
            "wonder_production": int(empire.get("wonder_production") or 0),
            "victory_progress": float(empire.get("victory_progress") or 0),
            "working": empire.get("working"),
            "science_progress": float(empire.get("science_progress") or 0),
            "science": empire.get("science") or {},
            "frontier_provinces": int(empire.get("frontier_provinces") or 0),
            "frontier_ready": bool(empire.get("frontier_ready", True)),
        })
    return out


def _kit_row(empire):
    """0.70+ games: what a rival's own things need to know of this player. People's
    empires say it themselves (net.public_empire); a computer player's is worked out."""
    if not (empire.get("country_kit") or empire.get("known")):
        return {}
    techs = empire.get("techs") or []
    return {"known": [str(t) for t in (techs.get("researched") or [] if isinstance(techs, dict) else techs)][:120],
            "fireproof": bool(empire.get("fireproof") or game_state.special(empire, "fire_mountains")),
            "walls": [str(k)[:12] for k in empire.get("walls") or (empire.get("kit") or {}).get("wall") or ()][:200]}


def _roster_for(conn, code, uid):
    """The roster as `uid` may see it: rival Spies only near their Watchtowers."""
    rows = _roster(conn, code)
    me = next((r for r in rows if r["uid"] == uid), None)
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    tiles, radius = game_state.spy_watch((me or {}).get("building_kinds"), bool(game) and spy_missions_game(game))
    return game_state.hide_spies(rows, uid, tiles, radius)


@app.route("/start", methods=["POST"])
def start():
    data, missing = require("uid", "code")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    conn = db()
    code = data["code"].strip().upper()
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    if not game:
        return jsonify(error="no such game"), 404
    if game["host"] != data["uid"]:
        return jsonify(error="only the host can start"), 403
    if game["is_public"]:
        return jsonify(error="public games start automatically when full"), 409
    if game["status"] != "lobby":
        return jsonify(error="already started"), 409
    conn.execute("UPDATE games SET status='active', started_at=? WHERE code=?",
                 (now(), code))
    _game_starts(conn, code)
    conn.commit()
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    return jsonify(ok=True, status="active", host=game["host"], start_countries=_start_countries(game),
                   server_day_key=server_match_day(game), players=_roster(conn, code))


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------

@app.route("/sync", methods=["POST"])
def sync():
    data, missing = require("uid", "code")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400

    conn = db()
    code = data["code"].strip().upper()
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    if not game:
        return jsonify(error="no such game"), 404
    me = conn.execute("SELECT * FROM players WHERE code=? AND uid=?",
                      (code, data["uid"])).fetchone()
    if not me or me["bot"]:
        return jsonify(error="not in this game"), 403

    empire = data.get("empire")
    if empire and _at_old_start(game, me["slot"], empire):
        empire = None
    if empire:
        score = int(empire.get("score", 0))
        elapsed_h = max((now() - me["last_seen"]) / 3600.0, 1 / 60.0)
        gained = score - me["score"]
        if gained > MAX_SCORE_PER_HOUR * elapsed_h + SCORE_JUMP_ALLOWANCE:
            return jsonify(error="score_rejected",
                           detail="score climbed faster than the game allows"), 409
        conn.execute(
            "UPDATE players SET empire=?, score=?, day=?, last_seen=?, version=?"
            " WHERE code=? AND uid=?",
            (json.dumps(empire)[:400000], score, int(empire.get("day", 1)),
             now(), data.get("version"), code, data["uid"]),
        )
        _record_claims(conn, code, data["uid"], empire)
        _record_wonders(conn, code, data["uid"], empire)
    else:
        conn.execute("UPDATE players SET last_seen=? WHERE code=? AND uid=?",
                     (now(), code, data["uid"]))
    if (game["status"] == "active" and data.get("day_cutoff") is not None
            and data["uid"] == game["host"]):
        game = set_first_day_end(conn, game, data.get("day_cutoff"))
    released = _release_tiles(conn, code, data["uid"], data.get("released_tiles") or [])
    tile_results = _take_tiles(conn, code, data["uid"], data.get("tile_requests") or [])
    village_results = _take_villages(conn, game, data["uid"], data.get("village_claims") or [])
    spy_results = _take_spies(conn, game, data["uid"], data.get("spy_requests") or [])
    _record_captures(conn, code, data["uid"], data.get("captures") or [])
    _mend_pillages(conn, code, data["uid"], data.get("mended") or [])
    pillage_results = _take_pillages(conn, game, data["uid"], data.get("pillage_requests") or [])
    conn.commit()
    _advance_bots(conn, game)

    status = game["status"]
    winner, reason = game["winner"], game["win_reason"]
    if status == "active":
        w, why = _check_result(conn, game)
        if w:
            conn.execute("UPDATE games SET status='finished', finished_at=?, winner=?, win_reason=?"
                         " WHERE code=?", (now(), w, why, code))
            conn.commit()
            status, winner, reason = "finished", w, why

    return jsonify(
        status=status, seed=game["seed"], target_days=game["target_days"],
        server_day_key=server_match_day(game), server_time=now(),
        max_players=game["max_players"], map_w=game["map_w"], map_h=game["map_h"],
        winner=winner, win_reason=reason, win_wonders=game["win_wonders"] or DEFAULT_WIN_WONDERS,
        players=_roster_for(conn, code, data["uid"]),
        claims=_claim_map(conn, code),
        fresh_claims=_fresh_claims(conn, code),
        tile_results=tile_results,
        released=released,
        espionage=espionage_game(game),
        science_trial=science_trial_game(game),
        spy_results=spy_results,
        spy_ops=_spy_ops_for(conn, code, data["uid"]),
        captures=_captures_for(conn, code, data["uid"]),
        win_culture=game["win_culture"], win_tiles=game["win_tiles"],
        wonder_sites=bool(game["wonder_sites"]),
        science_victory=science_game(game),
        unique_wonders=unique_wonder_game(game),
        spatial_buildings=spatial_building_game(game),
        expanded_biomes=spatial_building_game(game),
        varied_terrain=varied_terrain_game(game),
        resource_rarity=resource_rarity_game(game),
        border_rivers=border_rivers_game(game),
        more_wonders=more_wonders_game(game),
        more_resources=more_resources_game(game), wonder_land=wonder_land_game(game), wonder_craft=wonder_craft_game(game),
        country_craft=country_craft_game(game), country_kit=country_kit_game(game), long_pace=long_pace_game(game), start_countries=_start_countries(game),
                new_lands=new_lands_game(game), wonder_ground=wonder_ground_game(game),
        sustainable_frontier=sustainable_frontier_game(game),
        province_frontier=province_frontier_game(game),
        paired_provinces=paired_province_game(game),
        province_objectives=province_objectives_game(game),
        territory_frontier=territory_frontier_game(game),
        survey_branch=survey_branch_game(game),
        survey_before_carto=survey_before_carto_game(game),
        tangible_eurekas=tangible_eurekas_game(game),
        challenging_eurekas=challenging_eurekas_game(game),
        random_eurekas=random_eurekas_game(game),
        full_eureka_pools=full_eureka_pools_game(game),
        tiered_eurekas=tiered_eurekas_game(game),
        gold_land=gold_land_game(game),
        tile_production=tile_production_game(game),
        improvement_upgrades=improvement_upgrades_game(game),
        city_projects=city_projects_game(game),
        volcanoes=volcanoes_game(game),
        prod_par=prod_par_game(game),
        no_peak_sites=no_peak_sites_game(game),
        dear_techs=dear_techs_game(game),
        trial_phases=trial_phases_game(game),
        pillage=pillage_game(game),
        works=works_game(game),
        capital_boost=capital_boost_game(game),
        wheel_steps=wheel_steps_game(game),
        rules_052=rules_052_game(game),
        half_past_day=half_past_day_game(game),
        paced_lengths=paced_lengths_game(game),
        science_rework=science_rework_game(game),
        cheap_works=cheap_works_game(game),
        double_science=double_science_game(game),
        trial_unlocks=trial_unlocks_game(game), foxglove_spread=foxglove_spread_game(game),
        foxglove_few=foxglove_few_game(game),
        level_pace=level_pace_of(game),
        spy_missions=spy_missions_game(game),
        pillage_results=pillage_results,
        pillages=_pillages_for(conn, code),
        frontier_holds={r["uid"]: r["since_day"] for r in conn.execute(
            "SELECT uid, since_day FROM frontier_holds WHERE code=?", (code,))},
        public=bool(game["is_public"]),
        wonders=_wonder_map(conn, code),
        villages=_village_map(conn, code),
        village_results=village_results,
        host=game["host"],
        latest_version=LATEST_CLIENT_VERSION,
    )


OUTPOST_REACH = 1   # mirrors rules.OUTPOST_REACH


def _outposts_of(conn, code, uid):
    row = conn.execute("SELECT empire FROM players WHERE code=? AND uid=?", (code, uid)).fetchone()
    out = []
    for o in (_stored_empire(row).get("outposts") or []) if row else []:
        try:
            out.append((int(o["q"]), int(o["r"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _outpost_zone(conn, code, uid):
    """Open tiles next to other players' outposts, which this player can't claim."""
    zone = set()
    for row in conn.execute("SELECT empire FROM players WHERE code=? AND uid != ?", (code, uid)):
        for o in _stored_empire(row).get("outposts") or []:
            try:
                q, r = int(o["q"]), int(o["r"])
            except (KeyError, TypeError, ValueError):
                continue
            if BOTS_AVAILABLE:
                zone.update(mapgen.neighbor_keys(f"{q},{r}"))
                continue
            for dq, dr in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, -1), (-1, 1)):
                zone.add(f"{q + dq},{r + dr}")
    return zone


def _record_claims(conn, code, uid, empire):
    """First claim on a tile wins; later claimants simply don't get it. Open land
    next to another player's outpost can't be claimed at all."""
    tiles = empire.get("claimed_tiles") or []
    blocked = _outpost_zone(conn, code, uid)
    # 0.56+: land a rival's revolt broke away today stays free, though this
    # player's client may still list it until it hears of the revolt.
    for r in conn.execute("SELECT tech FROM spy_ops WHERE code=? AND to_uid=? AND kind='revolt'"
                          " AND created_at > ?", (code, uid, now() - 86400)):
        blocked |= {k for k in str(r["tech"] or "").partition("|")[2].split(";") if k}
    outposts = {f"{o.get('q')},{o.get('r')}" for o in empire.get("outposts") or []}
    t = now()
    for qr in tiles[:2000]:
        if str(qr) in blocked and str(qr) not in outposts:
            continue
        conn.execute(
            "INSERT OR IGNORE INTO claims (code, qr, uid, claimed_at) VALUES (?,?,?,?)",
            (code, str(qr), uid, t),
        )


TAKE_COOLDOWN_SECONDS = 24 * 3600   # a tile that just changed hands can't be taken again
CITY_GUARD_RADIUS = 1               # tiles right next to a city can never be taken
WALLS_GUARD_RADIUS = 2


def _guard(conn, code, owner, qr):
    """Why the owner's tile can't be taken, or None. Same rules as state.guard_reason."""
    row = conn.execute("SELECT empire FROM players WHERE code=? AND uid=?", (code, owner)).fetchone()
    pos = _unkey(qr)
    if not row or pos is None:
        return None
    stored = _stored_empire(row)
    if qr in [str(k) for k in stored.get("fortified") or []]:
        return "it's fortified."
    if qr in [str(k) for k in stored.get("wonder_tiles") or []]:
        return "a finished wonder stands there."
    if qr in [str(k) for k in stored.get("building_tiles") or []]:
        return "a district building stands there."
    cities = stored.get("cities") or []
    for c in cities:
        try:
            if _hex_distance(pos, (int(c["q"]), int(c["r"]))) <= CITY_GUARD_RADIUS:
                return "it's right next to one of their cities."
        except (KeyError, TypeError, ValueError):
            continue
    if qr in [str(k) for k in stored.get("wonder_building") or []]:
        return None     # a wonder being built is only protected by fortifying its tile
    for c in cities:
        try:
            d = _hex_distance(pos, (int(c["q"]), int(c["r"])))
        except (KeyError, TypeError, ValueError):
            continue
        if c.get("walls") and d <= WALLS_GUARD_RADIUS:
            return "a city with Walls protects it."
    return None


def _take_tiles(conn, code, uid, requests):
    """Settle tiles a player bought with culture. First to report an open tile gets
    it; a tile another player owns changes hands only if nothing protects it.
    Returns {qr: "ok" | reason}; the client refunds anything that isn't ok."""
    results = {}
    t = now()
    mine = {r["qr"] for r in conn.execute("SELECT qr FROM claims WHERE code=? AND uid=?", (code, uid))}
    blocked = _outpost_zone(conn, code, uid)
    for req in requests[:200]:
        qr = str(req.get("key") or "")
        pos = _unkey(qr)
        if pos is None:
            continue
        row = conn.execute("SELECT uid, claimed_at FROM claims WHERE code=? AND qr=?",
                           (code, qr)).fetchone()
        was = req.get("from")
        if row is None and qr in blocked:
            results[qr] = "another player's outpost is next to it."
        elif row is None:
            conn.execute("INSERT INTO claims (code, qr, uid, claimed_at) VALUES (?,?,?,?)",
                         (code, qr, uid, t))
            results[qr] = "ok"
        elif row["uid"] == uid:
            results[qr] = "ok"          # already theirs, e.g. recorded earlier in this sync
        elif row["uid"] != was:
            results[qr] = "another player claimed it first."
        elif row["claimed_at"] > t - TAKE_COOLDOWN_SECONDS:
            results[qr] = "it changed hands in the last day."
        elif (not any(_hex_distance(pos, n) == 1 for n in filter(None, map(_unkey, mine)))
              and not any(_hex_distance(pos, o) <= OUTPOST_REACH for o in _outposts_of(conn, code, uid))):
            results[qr] = "it isn't next to your land or one of your outposts any more."
        else:
            why = _guard(conn, code, row["uid"], qr)
            if why:
                results[qr] = why
            else:
                conn.execute("UPDATE claims SET uid=?, claimed_at=? WHERE code=? AND qr=?",
                             (uid, t, code, qr))
                results[qr] = "ok"
        if results.get(qr) == "ok":
            mine.add(qr)
    conn.commit()
    return results


def _release_tiles(conn, code, uid, keys):
    """Land a player's upkeep let go becomes unclaimed. Echoed back so the client
    stops resending it. Only the player's own claims can be released."""
    keys = [str(k) for k in keys[:500]]
    for k in keys:
        conn.execute("DELETE FROM claims WHERE code=? AND qr=? AND uid=?", (code, k, uid))
    return keys


def _fresh_claims(conn, code):
    rows = conn.execute("SELECT qr FROM claims WHERE code=? AND claimed_at > ?",
                        (code, now() - TAKE_COOLDOWN_SECONDS)).fetchall()
    return [r["qr"] for r in rows]


def _record_wonders(conn, code, uid, empire):
    """One of each wonder per game, globally -- first to report it owns it."""
    for w in (empire.get("wonders") or [])[:50]:
        conn.execute(
            "INSERT OR IGNORE INTO wonders (code, wonder, uid, built_at) VALUES (?,?,?,?)",
            (code, str(w), uid, now()),
        )


def _village_keys(game):
    """The game's village tiles, or None if the map can't be generated here."""
    if not BOTS_AVAILABLE or not game["map_w"] or not game["map_h"]:
        return None
    return set(_base_world(game).get("villages") or [])


def _take_villages(conn, game, uid, keys):
    """First player to report reaching a village gets it. Returns {qr: "ok" | "taken"}."""
    real = _village_keys(game)
    results = {}
    for qr in [str(k) for k in (keys or [])[:50]]:
        if real is not None and qr not in real:
            results[qr] = "taken"       # not a village: nothing to give
            continue
        conn.execute("INSERT OR IGNORE INTO villages (code, qr, uid, taken_at) VALUES (?,?,?,?)",
                     (game["code"], qr, uid, now()))
        row = conn.execute("SELECT uid FROM villages WHERE code=? AND qr=?", (game["code"], qr)).fetchone()
        results[qr] = "ok" if row and row["uid"] == uid else "taken"
    return results


def _researched(conn, code, uid):
    """Technologies `uid` already has. A computer player's whole empire lives in
    the bots table; people send up the list in their public empire."""
    bot = conn.execute("SELECT empire FROM bots WHERE code=? AND uid=?", (code, uid)).fetchone()
    if bot:
        return list((_stored_empire(bot).get("techs") or {}).get("researched") or [])
    row = conn.execute("SELECT empire FROM players WHERE code=? AND uid=?", (code, uid)).fetchone()
    return list(_stored_empire(row).get("techs") or []) if row else []


def _spy_target_tech(conn, code, uid):
    """The technology a spy sent at `uid` lands on: the dearest one they still
    need for the Science Victory.

    Hitting whatever they happened to be researching sounded better and played
    worse -- half the time that is a 15-science tech and the operation is wasted.
    Aiming at the science track is also what makes the spy a counter to Science
    rather than a general tax. Returns None when they have the whole path, which
    is a miss: the spy is handed back rather than spent.
    """
    done = set(_researched(conn, code, uid))
    # Techs a spy already doubled: hitting one twice would do nothing, so the
    # next operation aims at the dearest one still untouched.
    spied = {r["tech"] for r in conn.execute(
        "SELECT tech FROM spy_ops WHERE code=? AND to_uid=?", (code, uid))}
    stub = {"techs": {"researched": sorted(done), "current": None, "progress": 0.0, "banked": {}}}
    remaining = [t for t in game_state.tech_path(stub, ai.rules.SCIENCE_FINAL_TECH)
                 if t not in done and t not in spied]
    if not remaining:
        return None
    return max(remaining, key=lambda t: (ai.rules.TECHS[t]["cost"], t))


def _spy_effect(conn, game, uid, art_room=False):
    """What a spy sent at `uid` does: hit the science track, or silence renown.

    Picked from whichever victory they are closest to, the same way the tech
    itself is picked, so the player just aims the spy and the server decides.
    Returns (kind, tech) with tech None for a renown disruption, or (None, None)
    when there is nothing worth doing -- then the spy is handed back.
    """
    code = game["code"]
    row = conn.execute("SELECT empire, bot FROM players WHERE code=? AND uid=?",
                       (code, uid)).fetchone()
    if not row:
        return None, None
    bot = conn.execute("SELECT empire FROM bots WHERE code=? AND uid=?", (code, uid)).fetchone()
    empire = _stored_empire(bot) if bot else _stored_empire(row)
    renown = float(empire.get("renown") or 0.0)
    science = float((empire.get("science") or {}).get("progress")
                    or empire.get("science_progress") or 0.0)
    if bot and isinstance(empire.get("techs"), dict):
        # A computer player's stored empire is the whole thing, without the
        # public science figure: before 0.45 every spy at a bot read 0 here and
        # silenced Renown, even at a bot racing for Science.
        science = float(game_state.science_status(game_state.migrate_empire(empire))["progress"])
    renown_share = renown / float(game["win_culture"]) if game["win_culture"] else 0.0
    if works_game(game) and art_room:
        # 0.49+: take their best Work of Art home, once a day per victim,
        # whichever victory they are nearest.
        art = (game_state.best_art(game_state.migrate_empire(empire)) if bot
               else max(empire.get("art") or [], key=lambda w: (w.get("housed", True), w.get("id")),
                        default=None))
        recent = conn.execute(
            "SELECT 1 FROM spy_ops WHERE code=? AND to_uid=? AND kind='art'"
            " AND created_at > ?", (code, uid, now() - 86400)).fetchone()
        if art and not recent:
            return "art", art
    if renown_share >= science:
        # Don't spend a spy on someone already disrupted.
        hushed = conn.execute(
            "SELECT 1 FROM spy_ops WHERE code=? AND to_uid=? AND kind='renown'"
            " AND created_at > ?", (code, uid, now() - 86400)).fetchone()
        if hushed:
            return None, None
        return "renown", None
    if dear_techs_game(game):
        # 0.45+: every spy costs its target SPY_TECH_SURCHARGE science -- on the
        # tech they research next, or off the Clinical Trial once that is open.
        complete = empire.get("mission_complete") or (empire.get("science") or {}).get("complete")
        if ai.rules.SCIENCE_FINAL_TECH in set(_researched(conn, code, uid)):
            return ("trial", None) if not complete else (None, None)
        return "surcharge", None
    tech = _spy_target_tech(conn, code, uid)
    return ("tech", tech) if tech else (None, None)


def _record_captures(conn, code, uid, captures):
    """File what this player's Warriors took. The loser is told on their sync.

    UNIQUE (code, to_uid, unit) makes a replayed sync idempotent: a client that
    retries after a dropped connection can't take the same unit twice.
    """
    for c in (captures or [])[:20]:
        to, unit = str(c.get("uid") or ""), str(c.get("unit") or "")
        if not to or not unit or to == uid:
            continue
        seated = conn.execute("SELECT 1 FROM players WHERE code=? AND uid=?",
                              (code, to)).fetchone()
        if not seated:
            continue
        conn.execute("INSERT OR IGNORE INTO captures "
                     "(code, from_uid, to_uid, unit, kind, created_at) VALUES (?,?,?,?,?,?)",
                     (code, uid, to, unit, str(c.get("type") or ""), now()))


def _captures_for(conn, code, uid):
    """Units this player has lost and not yet been told about."""
    rows = conn.execute("SELECT id, unit, kind FROM captures "
                        "WHERE code=? AND to_uid=? AND delivered=0", (code, uid)).fetchall()
    if rows:
        conn.execute("UPDATE captures SET delivered=1 WHERE code=? AND to_uid=? AND delivered=0",
                     (code, uid))
        # This runs while the response is being built, after sync's own commit,
        # so it has to commit itself or the loser is told the same news forever.
        conn.commit()
    return [{"uid": uid, "unit": r["unit"], "type": r["kind"]} for r in rows]


def _take_spies(conn, game, uid, requests):
    """Send spies at rivals. The server picks the tech, so a client can't.

    Returns [{"to", "ok", "tech"}] in request order; a refused operation hands
    the spy back to the player who sent it.
    """
    out = []
    if not espionage_game(game):
        return [{"to": r.get("to"), "ok": False, "reason": "not_this_game"}
                for r in (requests or [])[:5]]
    code = game["code"]
    for req in (requests or [])[:5]:
        to = str(req.get("to") or "")
        if not to or to == uid:
            out.append({"to": to, "ok": False, "reason": "no_target"})
            continue
        seated = conn.execute("SELECT 1 FROM players WHERE code=? AND uid=?", (code, to)).fetchone()
        if not seated:
            out.append({"to": to, "ok": False, "reason": "not_in_game"})
            continue
        if spy_missions_game(game):
            out.append(_take_mission(conn, game, uid, to, req))
            continue
        tower = _spy_caught_by(conn, game, uid, to, req.get("trail"))
        if tower:
            out.append({"to": to, "ok": False, "reason": "caught", "tower": tower})
            continue
        kind, tech = _spy_effect(conn, game, to, bool(req.get("art_room")))
        work = None
        if kind == "art":
            work = {"id": str(tech.get("id")), "name": str(tech.get("name") or "a Work of Art"), "kind": "art"}
            tech = work["id"]
        if not kind:
            out.append({"to": to, "ok": False, "reason": "nothing_to_hit"})
            continue
        if kind == "tech":
            already = conn.execute("SELECT 1 FROM spy_ops WHERE code=? AND to_uid=? AND tech=?",
                                   (code, to, tech)).fetchone()
            if already:
                out.append({"to": to, "ok": False, "reason": "already_spied"})
                continue
        conn.execute("INSERT INTO spy_ops (code, from_uid, to_uid, tech, kind, created_at)"
                     " VALUES (?,?,?,?,?,?)", (code, uid, to, tech or "", kind, now()))
        out.append(dict({"to": to, "ok": True, "kind": kind, "tech": tech},
                        **({"work": work} if work else {})))
    return out


def _has_wonder(conn, code, uid, wonder):
    """Whether `uid` (a person or a computer player) has finished this wonder."""
    if conn.execute("SELECT 1 FROM wonders WHERE code=? AND wonder=? AND uid=?", (code, wonder, uid)).fetchone():
        return True
    for table in ("players", "bots"):
        row = conn.execute("SELECT empire FROM %s WHERE code=? AND uid=?" % table, (code, uid)).fetchone()
        if row and wonder in (_stored_empire(row).get("wonders") or ()):
            return True
    return False


def _take_mission(conn, game, uid, to, req):
    """0.56+ (spy_missions): a Spy from `uid` carries out its mission at `to`.

    The target must be one of state.spy_targets for `to` (research at their
    capital by default). An Intelligence Bureau in that city catches it half the
    time. A Work is the best held in that city that the building holds; none
    there and the Spy is lost ("empty"). Research is sabotaged as before and the
    result carries `to`'s techs, so the sender learns one (state.steal_tech).
    Refusals that hand the Spy back: no_target, stolen_today, nothing_to_hit.
    """
    code = game["code"]
    row = conn.execute("SELECT empire, day FROM players WHERE code=? AND uid=?", (code, to)).fetchone()
    victim = _stored_empire(row) if row else {}
    cities = victim.get("cities") or []
    if not cities:
        return {"to": to, "ok": False, "reason": "no_target"}
    mission = req.get("mission") or "science"
    site = str(req.get("site") or mapgen.key(cities[0]["q"], cities[0]["r"]))
    target = next((t for t in game_state.spy_targets(victim, works_game(game))
                   if t["mission"] == mission and t["site"] == site), None)
    if not target:
        return {"to": to, "ok": False, "reason": "no_target"}
    if mission == "work":
        recent = conn.execute(
            "SELECT 1 FROM spy_ops WHERE code=? AND to_uid=? AND kind='work' AND created_at > ?",
            (code, to, now() - 86400)).fetchone()
        if recent:
            return {"to": to, "ok": False, "reason": "stolen_today"}
    if target["bureau"] and not _has_wonder(conn, code, uid, "pentagon") \
            and random.random() < ai.rules.SPY_BUREAU_CATCH:
        conn.execute("INSERT INTO spy_ops (code, from_uid, to_uid, tech, kind, day, created_at)"
                     " VALUES (?,?,?,?,?,?,?)", (code, uid, to, target["city"] or "", "caught",
                                                 int(row["day"] or 1), now()))
        return {"to": to, "ok": False, "reason": "caught", "city": target["city"]}
    if mission == "revolt":
        # Their unguarded land around that city breaks away now (their client
        # lets it go on its next sync; _record_claims won't take it back) and
        # tonight's upkeep costs more.
        row_pub = next((p for p in _roster(conn, code) if p["uid"] == to), {})
        owned = [r["qr"] for r in conn.execute("SELECT qr FROM claims WHERE code=? AND uid=?", (code, to))]
        tiles = game_state.revolt_tiles(owned, row_pub, target["city"])
        for k in tiles:
            conn.execute("DELETE FROM claims WHERE code=? AND qr=? AND uid=?", (code, k, to))
        conn.execute("INSERT INTO spy_ops (code, from_uid, to_uid, tech, kind, created_at)"
                     " VALUES (?,?,?,?,?,?)", (code, uid, to, "%s|%s" % (target["city"] or "", ";".join(tiles)),
                                               "revolt", now()))
        # 0.56.7: rioters damage the city's dearest districts, recorded as
        # pillages so every map shows them and a Builder repairs them.
        broken = []
        if pillage_game(game):
            taken = {r["qr"] for r in conn.execute("SELECT qr FROM pillages WHERE code=? AND mended=0", (code,))}
            for k in game_state.revolt_damage_sites(row_pub, target["city"], taken):
                conn.execute("INSERT INTO pillages (code, qr, from_uid, to_uid, token, created_at)"
                             " VALUES (?,?,?,?,?,?)", (code, k, uid, to, "revolt:%d" % now(), now()))
                broken.append(k)
        return {"to": to, "ok": True, "kind": "revolt", "tech": None, "city": target["city"], "tiles": len(tiles),
                "buildings": len(broken)}
    if mission == "work":
        work = game_state.work_to_steal(victim.get("works"), cities, target["kind"], target["city"])
        if not work:
            return {"to": to, "ok": False, "reason": "empty", "city": target["city"], "kind": target["kind"]}
        conn.execute("INSERT INTO spy_ops (code, from_uid, to_uid, tech, kind, created_at)"
                     " VALUES (?,?,?,?,?,?)", (code, uid, to, str(work["id"]), "work", now()))
        return {"to": to, "ok": True, "kind": "work", "tech": str(work["id"]),
                "work": {"id": str(work["id"]), "name": str(work.get("name") or "a Work"),
                         "kind": work.get("kind") or "art"}}
    complete = victim.get("mission_complete") or (victim.get("science") or {}).get("complete")
    techs = [str(t) for t in victim.get("techs") or []] if isinstance(victim.get("techs"), list) else []
    if ai.rules.SCIENCE_FINAL_TECH in set(techs):
        kind = None if complete else "trial"
    else:
        kind = "surcharge"
    if not kind:
        return {"to": to, "ok": False, "reason": "nothing_to_hit"}
    conn.execute("INSERT INTO spy_ops (code, from_uid, to_uid, tech, kind, created_at)"
                 " VALUES (?,?,?,?,?,?)", (code, uid, to, "", kind, now()))
    return {"to": to, "ok": True, "kind": kind, "tech": None, "their_techs": techs[:120]}


def _spy_caught_by(conn, game, uid, to, trail):
    """0.46+: the Watchtower of `to` that catches a Spy from `uid` which walked
    `trail`, or None. Needs Precision Oncology (Counter-intelligence); each
    tower catches one Spy a day (the target's day). Books the catch, which
    the target hears about through _spy_ops_for."""
    if not trial_phases_game(game) or not isinstance(trail, list) or spy_missions_game(game):
        return None         # 0.56+: Intelligence Bureaus catch Spies instead (_take_mission)
    code = game["code"]
    row = conn.execute("SELECT empire, day FROM players WHERE code=? AND uid=?", (code, to)).fetchone()
    if not row:
        return None
    target = _stored_empire(row)
    if not game_state.counter_intel(target):
        return None
    day = int(row["day"] or 1)
    used = {r["tech"] for r in conn.execute(
        "SELECT tech FROM spy_ops WHERE code=? AND to_uid=? AND kind='caught' AND day=?",
        (code, to, day))}
    steps = [str(k) for k in trail[-ai.rules.SPY_TRAIL_CAP:]]
    tower = game_state.catching_tower(steps, game_state.watch_tiles(target.get("building_kinds")), used)
    if tower:
        conn.execute("INSERT INTO spy_ops (code, from_uid, to_uid, tech, kind, day, created_at)"
                     " VALUES (?,?,?,?,?,?,?)", (code, uid, to, tower, "caught", day, now()))
    return tower


PILLAGE_SYNC_CAP = 400


def _take_pillages(conn, game, uid, requests):
    """Book tiles a player's Warriors pillaged. A tile changes nothing if it
    isn't a rival's any more, is pillaged already, or its owner has fortified it
    (or it's a city or a finished wonder) since. Returns [{"token", "ok", "reason"}];
    the client hands back the gold and the charge for anything not ok. A retried
    sync finds its own token and gets "ok" again."""
    reqs = [r for r in requests or [] if isinstance(r, dict)][:10]
    if not pillage_game(game):
        return [{"token": str(r.get("token")), "ok": False, "reason": "not in this game."} for r in reqs]
    code = game["code"]
    out = []
    for req in reqs:
        token, qr = str(req.get("token") or "")[:80], str(req.get("key") or "")
        if not token or _unkey(qr) is None:
            continue
        if conn.execute("SELECT 1 FROM pillages WHERE code=? AND from_uid=? AND token=?",
                        (code, uid, token)).fetchone():
            out.append({"token": token, "ok": True})
            continue
        claim = conn.execute("SELECT uid FROM claims WHERE code=? AND qr=?", (code, qr)).fetchone()
        owner = claim["uid"] if claim else None
        why = None
        if owner is None or owner == uid:
            why = "it isn't a rival's land any more."
        elif conn.execute("SELECT 1 FROM pillages WHERE code=? AND qr=? AND mended=0",
                          (code, qr)).fetchone():
            why = "it's already pillaged."
        else:
            row = conn.execute("SELECT empire FROM players WHERE code=? AND uid=?", (code, owner)).fetchone()
            why = game_state.pillage_guard(_stored_empire(row), qr) if row else None
        if why:
            out.append({"token": token, "ok": False, "reason": why})
            continue
        conn.execute("INSERT INTO pillages (code, qr, from_uid, to_uid, token, created_at)"
                     " VALUES (?,?,?,?,?,?)", (code, qr, uid, owner, token, now()))
        out.append({"token": token, "ok": True})
    return out


def _mend_pillages(conn, code, uid, ids):
    """Pillages a player's Builders repaired, on land that is theirs."""
    mine = {r["qr"] for r in conn.execute("SELECT qr FROM claims WHERE code=? AND uid=?", (code, uid))}
    for pid in list(ids or [])[-50:]:
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            continue
        row = conn.execute("SELECT qr FROM pillages WHERE code=? AND id=? AND mended=0",
                           (code, pid)).fetchone()
        if row and row["qr"] in mine:
            conn.execute("UPDATE pillages SET mended=1 WHERE id=?", (pid,))


def _pillages_for(conn, code):
    """Every pillage not repaired yet: everyone's map shows them, and each
    owner's client feels its own (state.feel_pillages)."""
    return [{"id": str(r["id"]), "key": r["qr"], "by": r["from_uid"], "to": r["to_uid"],
             **({"revolt": True} if str(r["token"] or "").startswith("revolt:") else {})}
            for r in conn.execute("SELECT id, qr, from_uid, to_uid, token FROM pillages"
                                  " WHERE code=? AND mended=0 ORDER BY id DESC LIMIT ?",
                                  (code, PILLAGE_SYNC_CAP))]


def _spy_ops_for(conn, code, uid):
    """Operations aimed at this player. Clients keep the ids they have applied,
    so resending is harmless and a client that was away never misses one."""
    rows = conn.execute("SELECT id, from_uid, tech, kind FROM spy_ops WHERE code=? AND to_uid=?"
                        " ORDER BY id", (code, uid)).fetchall()
    names = {r["uid"]: r["name"] for r in conn.execute(
        "SELECT uid, name FROM players WHERE code=?", (code,))} if any(
        r["kind"] == "caught" for r in rows) else {}
    return [{"id": r["id"], "from": r["from_uid"], "tech": r["tech"],
             "kind": r["kind"] or "tech",
             **({"name": names.get(r["from_uid"])} if r["kind"] == "caught" else {}),
             "days": ai.rules.SPY_RENOWN_DAYS,
             "science": (ai.rules.SPY_TECH_SURCHARGE if r["kind"] == "surcharge"
                         else ai.rules.SPY_TRIAL_SCIENCE)} for r in rows]


def _village_map(conn, code):
    rows = conn.execute("SELECT qr, uid FROM villages WHERE code=?", (code,)).fetchall()
    return {r["qr"]: r["uid"] for r in rows}


def _claim_map(conn, code):
    rows = conn.execute("SELECT qr, uid FROM claims WHERE code=?", (code,)).fetchall()
    return {r["qr"]: r["uid"] for r in rows}


def _wonder_map(conn, code):
    rows = conn.execute("SELECT wonder, uid FROM wonders WHERE code=?", (code,)).fetchall()
    return {r["wonder"]: r["uid"] for r in rows}


# ---------------------------------------------------------------------------
# Computer players
#
# A computer player is an ordinary seat in the players table, so everyone sees
# it exactly as they see a person. Its whole empire lives in the bots table and
# it plays with ai.Brain, the same brain as tools/race_sim.py. Nothing runs in
# the background: whenever a person syncs, the game's computer players catch up.
#
# Difficulty is relative (ai.bot_pace): a computer player does a share of the
# people's reviews (Easy 65%, Normal 80%, Hard 125%). Through the day it keeps
# level with how far the people have got through their usual reviews, and when a
# day ends it settles up on how much they did that day.
# ---------------------------------------------------------------------------

BOT_PREFIX = "cpu-"
BOT_STEP_SECONDS = 10            # catch a game's computer players up at most this often
BOT_PACE_DAYS_KEPT = 6           # how many days of people's paces a computer player remembers
BOT_MAX_REVIEWS_PER_STEP = 2500  # keeps one sync quick after a long absence
BOT_BUSY_SECONDS = 60            # another server process leaves a bot alone this long

_base_worlds = {}


def _base_world(game):
    """The game's map as generated, once per process. Don't change it: copy it."""
    expanded = spatial_building_game(game)
    varied = varied_terrain_game(game)
    rarity = resource_rarity_game(game)
    volcanoes = volcanoes_game(game)
    borders = border_rivers_game(game)
    more = more_wonders_game(game)
    stock = more_resources_game(game)
    nature = wonder_land_game(game)
    craft = wonder_craft_game(game)
    lands = new_lands_game(game)
    ground = wonder_ground_game(game)
    glove = True if foxglove_spread_game(game) else "few" if foxglove_few_game(game) else "near" if trial_unlocks_game(game) else False
    k = (game["seed"], game["map_w"], game["map_h"], game["max_players"], expanded, varied, rarity, volcanoes, borders, more, stock, nature, craft, lands, ground, glove, _start_countries(game))
    if k not in _base_worlds:
        if len(_base_worlds) > 32:
            _base_worlds.clear()
        _base_worlds[k] = mapgen.generate(game["seed"], game["map_w"], game["map_h"],
                                          players=game["max_players"], expanded_biomes=expanded,
                                          varied_terrain=varied, resource_rarity=rarity,
                                          volcanoes=volcanoes, border_rivers=borders, more_wonders=more,
                                          more_resources=stock, wonder_land=nature, wonder_craft=craft, new_lands=lands, wonder_ground=ground,
                                          foxglove=glove, countries=_start_countries(game))
    return _base_worlds[k]


def _game_world(game):
    """A fresh copy of the game's map."""
    return copy.deepcopy(_base_world(game))


def _game_targets(game):
    targets = {("science" if science_game(game) else "wonders"): \
                (1 if science_game(game) else game["win_wonders"] or DEFAULT_WIN_WONDERS),
            "renown": game["win_culture"], "frontier": game["win_tiles"]}
    if province_frontier_game(game):
        targets["province_frontier"] = ai.rules.PROVINCES_TO_WIN
    if paired_province_game(game):
        targets["frontier"] = round(game["win_tiles"] * ai.rules.PAIRED_UPKEEP_TARGET_MULT)
    return targets


def _public_rows(roster, uid, missions=False):
    """Everyone but `uid`, shaped like ai.public_player (rival Spies only where
    `uid`'s Watchtowers, or 0.56+ Intelligence Bureaus, can see them, as for a person)."""
    me = next((r for r in roster if r["uid"] == uid), None)
    tiles, radius = game_state.spy_watch((me or {}).get("building_kinds"), missions)
    roster = game_state.hide_spies(roster, uid, tiles, radius)
    return [{
        "uid": p["uid"], "name": p["name"], "cities": p["cities"], "fortified": p["fortified"],
        "wonder_tiles": p["wonder_tiles"], "wonder_building": p["wonder_building"],
        "building_tiles": p["building_tiles"],
        "building_kinds": p.get("building_kinds") or {},     # 0.56+: spy targets and Bureaus
        "outposts": p["outposts"], "wonders": p["wonders"], "renown": p["renown"],
        "art": p.get("art") or [],
        "espionage": bool(p.get("espionage")),
        "units": p.get("units") or [],
        "improvements": p["improvements"], "chopped": p["chopped"],
        "upgraded": p.get("upgraded") or [],
        "repaired": p.get("repaired") or {},
        "land": p["land_tiles"], "dormant": p["dormant"],
        **{k: p[k] for k in ("known", "fireproof", "walls") if k in p},
        **({"frontier_land": p["frontier_land"]} if p.get("frontier_land") is not None else {}),
        "wonder_progress": max(p["victory_progress"], float(len(set(p["wonders"])))),
        "science_progress": p.get("science_progress", 0.0), "science": p.get("science") or {},
        "frontier_provinces": int(p.get("frontier_provinces") or 0),
        "frontier_ready": bool(p.get("frontier_ready", True)),
    } for p in roster if p["uid"] != uid]


def _pick_strategy(conn, code, country=None):
    """Spread a game's computer players across the victories."""
    game = conn.execute("SELECT made_with FROM games WHERE code=?", (code,)).fetchone()
    choices = ai.rules.VICTORIES if game and science_game(game) else ("wonders", "renown", "frontier")
    used = [(json.loads(r["empire"]).get("ai") or {}).get("strategy")
            for r in conn.execute("SELECT empire FROM bots WHERE code=?", (code,))]
    fewest = min(used.count(v) for v in choices)
    return ai.goal_for(country, [v for v in choices if used.count(v) == fewest])


def _seat_bot(conn, game, level, baseline):
    code = game["code"]
    level = level if level in ai.LEVELS else ai.DEFAULT_LEVEL
    uid = BOT_PREFIX + "".join(random.choice("0123456789abcdef") for _ in range(12))
    slot = _free_slot(conn, code, game["max_players"])
    # Named for the country its seat is dealt, whose cities it will found.
    country = _pick_country(conn, game, slot)
    name = game_state.countries.leader_of(country or game_state.countries.country_for(game["seed"], slot))
    e, public = _new_bot(game, uid, name, slot, country, baseline,
                         _pick_strategy(conn, code, country if country_kit_game(game) else None), level)
    conn.execute(
        "INSERT INTO players (uid, code, name, baseline, slot, empire, score, day, last_seen, version, bot, country)"
        " VALUES (?,?,?,?,?,?,0,1,?,?,?,?)",
        (uid, code, name, baseline, slot, json.dumps(public), now(), LATEST_CLIENT_VERSION, level, country))
    conn.execute("INSERT INTO bots (code, uid, level, empire) VALUES (?,?,?,?)",
                 (code, uid, level, json.dumps(e)))
    _record_claims(conn, code, uid, public)
    return uid


def _new_bot(game, uid, name, slot, country, baseline, aim, level):
    """A computer player at its start: (its empire, what others see of it)."""
    world = _game_world(game)
    start = world["starts"][slot % len(world["starts"])]
    e = game_state.new_empire(uid, name, baseline, start)
    e["target_days"] = game["target_days"]
    e["trial_science_cost"] = trial_science_cost(game)
    e["wonder_sites"] = bool(game["wonder_sites"])
    e["unique_wonders"] = unique_wonder_game(game)
    e["spatial_buildings"] = spatial_building_game(game)
    e["province_frontier"] = province_frontier_game(game)
    e["paired_provinces"] = paired_province_game(game)
    e["province_objectives"] = province_objectives_game(game)
    e["territory_frontier"] = territory_frontier_game(game)
    e["survey_branch"] = survey_branch_game(game)
    e["survey_before_carto"] = survey_before_carto_game(game)
    e["tangible_eurekas"] = tangible_eurekas_game(game)
    e["challenging_eurekas"] = challenging_eurekas_game(game)
    e["random_eurekas"] = random_eurekas_game(game)
    e["full_eureka_pools"] = full_eureka_pools_game(game)
    e["tiered_eurekas"] = tiered_eurekas_game(game)     # missing before 0.45
    e["gold_land"] = gold_land_game(game)
    e["tile_production"] = tile_production_game(game)
    e["improvement_upgrades"] = improvement_upgrades_game(game)
    e["city_projects"] = city_projects_game(game)
    e["volcanoes"] = volcanoes_game(game)
    e["prod_par"] = prod_par_game(game)
    e["no_peak_sites"] = no_peak_sites_game(game)
    e["dear_techs"] = dear_techs_game(game)
    e["trial_phases"] = trial_phases_game(game)
    e["pillage"] = pillage_game(game)
    e["works"] = works_game(game)
    e["capital_boost"] = capital_boost_game(game)
    e["wheel_steps"] = wheel_steps_game(game)
    e["rules_052"] = rules_052_game(game)
    e["half_past_day"] = half_past_day_game(game)
    e["paced_lengths"] = paced_lengths_game(game)
    e["science_rework"] = science_rework_game(game)
    e["cheap_works"] = cheap_works_game(game)
    e["double_science"] = double_science_game(game)
    e["trial_unlocks"] = trial_unlocks_game(game)
    e["wonder_land"] = wonder_land_game(game)
    e["wonder_craft"] = wonder_craft_game(game)
    e["new_lands"] = new_lands_game(game)
    e["level_pace"] = level_pace_of(game)
    e["spy_missions"] = spy_missions_game(game)
    e["espionage"] = espionage_game(game)
    # 0.36+: the Trial is paid for with science. Servers before 0.45 never told
    # their computer players, so they tried to build it and never could.
    e["science_trial"] = science_trial_game(game)
    e["eureka_seed"] = game["seed"]
    e["frontier_target"] = (round(game["win_tiles"] * ai.rules.PAIRED_UPKEEP_TARGET_MULT)
                            if paired_province_game(game) else game["win_tiles"])
    e["country_craft"], e["country_kit"] = country_craft_game(game), country_kit_game(game)
    e["long_pace"] = long_pace_game(game)
    e["country"] = country or game_state.countries.country_for(game["seed"], slot)
    game_state.begin_country(e)
    game_state.found_city(e, world, start[0], start[1])
    game_state.set_research(e, "pottery")
    ai.seat(e, aim, level)
    return e, game_net.public_empire(e, world)


def _advance_bots(conn, game):
    """Catch this game's computer players up to now. Safe to call on every sync."""
    if not BOTS_AVAILABLE or game["status"] != "active":
        return
    code, t = game["code"], now()
    due = conn.execute("SELECT uid FROM bots WHERE code=? AND last_step<=? AND busy_until<?",
                       (code, t - BOT_STEP_SECONDS, t)).fetchall()
    if not due:
        return
    # Computer players keep to the people's calendar: a new day starts for them
    # once any person in the game has reached it.
    people_day = conn.execute("SELECT MAX(day) d FROM players WHERE code=? AND bot IS NULL",
                              (code,)).fetchone()["d"] or 1
    for b in due:
        claimed = conn.execute("UPDATE bots SET busy_until=? WHERE code=? AND uid=? AND busy_until<?",
                               (t + BOT_BUSY_SECONDS, code, b["uid"], t))
        conn.commit()
        if claimed.rowcount != 1:
            continue        # another server process got to it first
        try:
            _step_bot(conn, game, b["uid"], people_day)
        except Exception:
            conn.rollback()
            app.logger.exception("computer player %s in %s failed", b["uid"], code)
        conn.execute("UPDATE bots SET busy_until=0, last_step=? WHERE code=? AND uid=?",
                     (now(), code, b["uid"]))
        conn.commit()


def _people_paces(conn, code):
    """(uid, day, share of usual reviews done today, last day's share) for active people."""
    t = now()
    out = []
    for r in conn.execute("SELECT uid, day, baseline, empire, last_seen FROM players"
                          " WHERE code=? AND bot IS NULL", (code,)):
        if t - r["last_seen"] > DORMANT_SECONDS:
            continue
        e = _stored_empire(r)
        base = float(max(int(r["baseline"] or 0), 1))
        last = e.get("last_day_pace")
        out.append((r["uid"], int(r["day"] or 1), float(e.get("reviews_today") or 0) / base,
                    float(last) if isinstance(last, (int, float)) else None))
    return out


def _note_paces(mem, paces, people_day):
    """Remember each person's pace per game day. A day's final pace, which clients
    send once their day has ended, replaces what was seen during it."""
    seen = mem.setdefault("paces", {})
    for uid, day, today, last in paces:
        days = seen.setdefault(uid, {})
        days[str(day)] = max(days.get(str(day), 0.0), today)
        if last is not None and day > 1:
            days[str(day - 1)] = last
    for days in seen.values():
        for k in [k for k in days if int(k) < people_day - BOT_PACE_DAYS_KEPT]:
            del days[k]


def _pace_on(mem, day):
    vals = [days[str(day)] for days in (mem.get("paces") or {}).values() if str(day) in days]
    return sum(vals) / len(vals) if vals else None


def _step_bot(conn, game, uid, people_day):
    code = game["code"]
    row = conn.execute("SELECT level, empire FROM bots WHERE code=? AND uid=?", (code, uid)).fetchone()
    if row is None:
        return
    e = game_state.migrate_empire(json.loads(row["empire"]))
    others = _public_rows(_roster(conn, code), uid, spy_missions_game(game))

    # The map as it stands: the server's claims decide who owns what, except
    # under the computer player's own cities (as for a person's client).
    world = _game_world(game)
    game_state.apply_tile_changes(world, others + [e])
    game_state.apply_eruptions(world, e.get("day", 1), game["target_days"], others + [e],
                               paced=paced_lengths_game(game))
    game_state.apply_floods(world, e.get("day", 1), game["target_days"], e)
    pillages = _pillages_for(conn, code) if pillage_game(game) else []
    game_state.apply_pillages(world, pillages, e.get("mended"))
    cities = {mapgen.key(c["q"], c["r"]) for c in e["cities"]}
    for k, owner in _claim_map(conn, code).items():
        if k in world["tiles"] and k not in cities:
            world["tiles"][k]["owner"] = owner
    for k in cities:
        world["tiles"][k]["owner"] = uid
    game_state.mark_outposts(world, [{"uid": p["uid"], "outposts": p["outposts"]} for p in others]
                             + [{"uid": uid, "outposts": e.get("outposts")}])
    game_state.drop_lost_outposts(e, world)
    # Units a person's Warrior took from this computer player since its last turn.
    game_state.lose_captured(e, _captures_for(conn, code, uid))
    for c in e["cities"]:
        game_state.reassign_worked(e, world, c)
    game_state.take_villages(e, world, _village_map(conn, code))
    firsts = _wonder_map(conn, code)
    e["rival_wonders"] = sorted(w for w, owner in firsts.items() if owner != uid)
    e["wonder_sites"] = bool(game["wonder_sites"])
    e["unique_wonders"] = unique_wonder_game(game)
    e["spatial_buildings"] = spatial_building_game(game)
    e["province_frontier"] = province_frontier_game(game)
    e["paired_provinces"] = paired_province_game(game)
    e["province_objectives"] = province_objectives_game(game)
    e["territory_frontier"] = territory_frontier_game(game)
    e["survey_branch"] = survey_branch_game(game)
    e["survey_before_carto"] = survey_before_carto_game(game)
    e["tangible_eurekas"] = tangible_eurekas_game(game)
    e["challenging_eurekas"] = challenging_eurekas_game(game)
    e["random_eurekas"] = random_eurekas_game(game)
    e["full_eureka_pools"] = full_eureka_pools_game(game)
    e["tiered_eurekas"] = tiered_eurekas_game(game)     # missing before 0.45
    e["gold_land"] = gold_land_game(game)
    e["tile_production"] = tile_production_game(game)
    e["improvement_upgrades"] = improvement_upgrades_game(game)
    e["city_projects"] = city_projects_game(game)
    e["volcanoes"] = volcanoes_game(game)
    if prod_par_game(game) and not e.get("prod_par"):
        game_state.convert_to_prod_par(e)    # a live game moved to 0.44 production
    e["no_peak_sites"] = no_peak_sites_game(game)
    e["dear_techs"] = dear_techs_game(game)
    e["trial_phases"] = trial_phases_game(game)
    e["pillage"] = pillage_game(game)
    e["works"] = works_game(game)
    e["capital_boost"] = capital_boost_game(game)
    e["wheel_steps"] = wheel_steps_game(game)
    e["rules_052"] = rules_052_game(game)
    e["half_past_day"] = half_past_day_game(game)
    e["paced_lengths"] = paced_lengths_game(game)
    e["science_rework"] = science_rework_game(game)
    e["cheap_works"] = cheap_works_game(game)
    e["double_science"] = double_science_game(game)
    e["trial_unlocks"] = trial_unlocks_game(game)
    e["wonder_land"] = wonder_land_game(game)
    e["wonder_craft"] = wonder_craft_game(game)
    e["country_craft"], e["country_kit"] = country_craft_game(game), country_kit_game(game)
    e["long_pace"] = long_pace_game(game)
    e["new_lands"] = new_lands_game(game)
    e["level_pace"] = level_pace_of(game)
    e["spy_missions"] = spy_missions_game(game)
    e["trial_science_cost"] = trial_science_cost(game)   # the game's price, as people's clients have it
    if science_trial_game(game) and not e.get("science_trial"):
        game_state.adopt_science_trial(e)    # same share done, now paid in science
    e["espionage"] = espionage_game(game)
    e["eureka_seed"] = game["seed"]
    game_state.apply_spy_ops(e, _spy_ops_for(conn, code, uid), world)
    game_state.feel_pillages(e, world, pillages, {p["uid"]: p.get("name") for p in others})

    def confirm(k, info):
        # The same path as a person's tile request, so the same rules apply.
        return _take_tiles(conn, code, uid, [info]).get(k) == "ok"

    def spy(target_uid, trail=None, mission=None, site=None):
        # A computer player runs inside the server, so it books the operation
        # the same way a person's request does, through _take_spies. "caught"
        # and 0.56+ "empty" (truthy) tell it the Spy is gone, not to be handed back.
        req = dict({"to": target_uid}, **({"trail": trail} if trail else {}))
        if mission:
            req.update(mission=mission, site=site)
        if works_game(game):
            req["art_room"] = game_state.empire_free_slots(e, "art") > 0
        result = _take_spies(conn, game, uid, [req])
        if result and result[0].get("reason") in ("caught", "empty"):
            return result[0]["reason"]
        if result and result[0].get("work"):
            game_state.receive_work(e, result[0]["work"], target_uid)
        if result and result[0].get("ok") and result[0].get("their_techs") is not None:
            game_state.steal_tech(e, result[0]["their_techs"])
        return bool(result and result[0].get("ok"))

    def pillage(req):
        # Booked the way a person's is, so the same checks apply.
        token = "bot-%s-%s" % (req["key"], now())
        result = _take_pillages(conn, game, uid, [{"token": token, "key": req["key"], "to": req["to"]}])
        return bool(result and result[0].get("ok"))

    view = ai.View(world, others, _game_targets(game), fresh=_fresh_claims(conn, code),
                   firsts=firsts, confirm=confirm, spy=spy,
                   pillage=pillage if pillage_game(game) else None)
    level = row["level"]
    brain = ai.brain_for(e, level)     # older bots didn't store their level
    mem = e["ai"]
    _note_paces(mem, _people_paces(conn, code), people_day)
    budget = BOT_MAX_REVIEWS_PER_STEP
    while e["day"] < people_day and budget > 0:
        # A day the people have finished: the bot's whole day (its level's share
        # of its usual reviews), however much the people did.
        pace = 1.0
        quota = ai.daily_reviews(e, level, pace)
        budget -= ai.play_reviews(brain, view, quota, limit=budget)
        if e["reviews_today"] < quota:
            break
        ai.end_day(brain, view)
        _release_tiles(conn, code, uid, e.pop("released_today", None) or [])
    if e["day"] >= people_day and budget > 0:
        # Today: keep level with how far the people have got so far.
        ai.play_reviews(brain, view, ai.daily_reviews(e, level, _pace_on(mem, e["day"]) or 0.0),
                        limit=budget)

    # Villages its units walked onto: the same first-come rule as for people.
    for a in e.pop("village_arrivals", None) or []:
        if _take_villages(conn, game, uid, [a["key"]]).get(a["key"]) == "ok":
            game_state.grant_village(e, world, a["key"], a.get("unit"))
    game_state.discover_natural_wonders(e, world)
    # Its Warriors take rival units in reach, reported the way a person's are.
    taken, _lines = game_state.capture_units(e, others)
    _record_captures(conn, code, uid, taken)
    _mend_pillages(conn, code, uid, e.get("mended") or [])
    e.pop("popups", None)           # nobody to show them to
    e.pop("eruption_notes", None)

    e["score"] = game_state.compute_score(e)
    public = game_net.public_empire(e, world, others)
    conn.execute("UPDATE players SET empire=?, score=?, day=?, last_seen=? WHERE code=? AND uid=?",
                 (json.dumps(public), e["score"], e["day"], now(), code, uid))
    _record_claims(conn, code, uid, public)
    _record_wonders(conn, code, uid, public)
    conn.execute("UPDATE bots SET empire=? WHERE code=? AND uid=?", (json.dumps(e), code, uid))
    conn.commit()


def _host_lobby(data):
    """(conn, game, error response) for a host-only change to a game still in its lobby."""
    conn = db()
    code = str(data.get("code") or "").strip().upper()
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    if not game:
        return conn, None, (jsonify(error="no such game"), 404)
    if game["host"] != data.get("uid"):
        return conn, None, (jsonify(error="Only whoever made the game can change the players."), 403)
    if game["status"] != "lobby":
        return conn, None, (jsonify(error="The game has already started."), 409)
    return conn, game, None


@app.route("/add_bot", methods=["POST"])
def add_bot():
    data, missing = require("uid", "code")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    if not BOTS_AVAILABLE:
        return jsonify(error="This server can't run computer players."), 501
    conn, game, err = _host_lobby(data)
    if err:
        return err
    if not game["map_w"]:
        return jsonify(error="This game is too old for computer players."), 409
    taken = conn.execute("SELECT COUNT(*) c FROM players WHERE code=?", (game["code"],)).fetchone()["c"]
    if taken >= game["max_players"]:
        return jsonify(error="The game is full."), 409
    host = conn.execute("SELECT baseline FROM players WHERE code=? AND uid=?",
                        (game["code"], data["uid"])).fetchone()
    _seat_bot(conn, game, data.get("level"), host["baseline"] if host else 100)
    seated = conn.execute("SELECT COUNT(*) c FROM players WHERE code=?",
                          (game["code"],)).fetchone()["c"]
    if game["is_public"] and seated >= game["max_players"]:
        conn.execute("UPDATE games SET status='active', started_at=? WHERE code=?",
                     (now(), game["code"]))
        _game_starts(conn, game["code"])
    conn.commit()
    return jsonify(ok=True, status="active" if game["is_public"] and seated >= game["max_players"] else "lobby",
                   start_countries=_start_countries(conn.execute("SELECT * FROM games WHERE code=?", (game["code"],)).fetchone()),
                   host=game["host"], players=_roster(conn, game["code"]))


@app.route("/countries", methods=["POST"])
def list_countries():
    """0.69+, for the picker: the countries closed to this player, and with a game's
    code, who already has which."""
    data, missing = require("uid")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    conn = db()
    code = str(data.get("code") or "").strip().upper()
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone() if code else None
    if code and not game:
        return jsonify(error="no such game"), 404
    taken = {}
    if game and country_craft_game(game):
        taken = {r["country"]: r["name"] for r in conn.execute(
            "SELECT uid, name, country FROM players WHERE code=?", (code,)) if r["country"] and r["uid"] != data["uid"]}
    if LOCKED_COUNTRIES and shop_open():
        _ask_shop(conn, data["uid"])
    full = _open_here(conn, data["uid"], _wallets(data))
    locked = sorted(set(game_state.rules.SPECIALS) - open_countries(conn, data["uid"]))
    out = dict(locked=locked, taken=taken, choose=bool(country_craft_game(game)) if game else True)
    if LOCKED_COUNTRIES:
        # Purchase ids open here: the add-on keeps them in the collection.
        out["wallets"] = sorted({o["wallet"] for o in _unlocked(conn, data["uid"]) if o["wallet"]})
        out["full"] = full
        free = shop_free(data["uid"])
        out["shop"] = {"price": _price(COUNTRY_CENTS), "all": _price(ALL_CENTS), "free": free} if free or shop_open() else None
    return jsonify(**out)


@app.route("/buy", methods=["POST"])
def buy_country():
    """Start buying one country, or every one still locked: the page to pay on."""
    data, missing = require("uid", "item")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    conn = db()
    conn.execute("BEGIN IMMEDIATE")
    locked = set(game_state.rules.SPECIALS) - open_countries(conn, data["uid"])
    want = sorted(locked) if data["item"] == "all" else [data["item"]] if data["item"] in locked else []
    free = shop_free(data["uid"])
    if not (free or shop_open()) or not want:
        return jsonify(error="That can't be bought right now."), 409
    if free:                                         # an order like any other, already settled
        order = secrets.token_urlsafe(18)
        conn.execute("INSERT INTO orders (id, uid, wallet, countries, made_at, amount) VALUES (?,?,?,?,?,0)",
                     (order, data["uid"], (_wallets(data) or [None])[0], json.dumps(want), now()))
        finish_order(conn, order)
        conn.commit()
        return jsonify(ok=True, free=True)
    cents, t = ALL_CENTS if len(want) > 1 else COUNTRY_CENTS, now()
    # Asked again: the same page, so nobody pays twice for one thing.
    old = conn.execute("SELECT page FROM orders WHERE uid=? AND countries=? AND amount=? AND paid_at IS NULL AND page IS NOT NULL "
                       "AND made_at>? ORDER BY made_at DESC", (data["uid"], json.dumps(want), cents, t - PAGE_LASTS)).fetchone()
    if old:
        return jsonify(url=old["page"])
    if conn.execute("SELECT COUNT(*) FROM orders WHERE uid=? AND made_at>?", (data["uid"], t - 3600)).fetchone()[0] >= ORDERS_AN_HOUR:
        return jsonify(error="That can't be bought right now."), 429
    order = secrets.token_urlsafe(18)
    conn.execute("INSERT INTO orders (id, uid, wallet, countries, made_at, amount) VALUES (?,?,?,?,?,?)",
                 (order, data["uid"], (_wallets(data) or [None])[0], json.dumps(want), t, cents))
    conn.commit()
    try:
        session = _open_session(order, want, cents)
        page, sid = session["url"], session["id"]
    except (ShopError, KeyError):
        return jsonify(error="The shop can't be reached right now. Try again in a minute."), 502
    conn.execute("UPDATE orders SET session=?, page=? WHERE id=?", (sid, page, order))
    conn.commit()
    return jsonify(url=page)


@app.route("/shop/hook", methods=["POST"])
def shop_hook():
    """Stripe's messages: an order was paid, or refunded. They may come twice, late or
    out of order. Anything but a 200 makes Stripe send it again."""
    body = request.get_data()
    if not _signed(body, request.headers.get("Stripe-Signature")):
        return jsonify(error="bad signature"), 400
    try:
        event = json.loads(body)
        kind, about = str(event["type"]), event["data"]["object"]
        about["id"]
    except (ValueError, KeyError, TypeError):
        return jsonify(error="not an event"), 400
    conn = db()
    conn.execute("BEGIN IMMEDIATE")
    if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        _settle(conn, about)
    elif kind == "charge.refunded" and about.get("refunded") is True and about.get("payment_intent"):      # all of it
        conn.execute("INSERT OR IGNORE INTO refunds (payment, at) VALUES (?,?)", (str(about["payment_intent"]), now()))
    conn.commit()
    return jsonify(ok=True)


# The page the browser lands on after paying, or after turning back.
SHOP_WORDS = {
    "en": ("Payment complete", "Go back to Anki. Your purchase unlocks there in a few seconds.",
           "Nothing was charged", "Go back to Anki to try again."),
    "es": ("Pago completado", "Vuelve a Anki. Tu compra se desbloquea allí en unos segundos.",
           "No se ha cobrado nada", "Vuelve a Anki para intentarlo de nuevo."),
    "zh": ("付款完成", "请回到 Anki。你购买的内容会在几秒内解锁。", "没有扣款", "请回到 Anki 重试。"),
    "de": ("Zahlung abgeschlossen", "Geh zurück zu Anki. Dein Kauf wird dort in wenigen Sekunden freigeschaltet.",
           "Es wurde nichts abgebucht", "Geh zurück zu Anki, um es noch einmal zu versuchen."),
}


@app.route("/shop/<which>", methods=["GET"])
def shop_page(which):
    if which not in ("done", "back"):
        return jsonify(error="not found"), 404
    lang = request.accept_languages.best_match(list(SHOP_WORDS)) or "en"
    title, line = SHOP_WORDS[lang][0 if which == "done" else 2:][:2]
    return ('<!doctype html><html lang="%s"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>Realm Empires</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#000;'
            'color:#fff;font:16px/1.5 -apple-system,"Segoe UI",sans-serif;text-align:center}main{padding:24px}'
            'h1{font-size:26px;margin:0 0 8px}p{margin:0;color:#a8a8ad}</style><main><h1>%s</h1><p>%s</p></main></html>'
            % (lang, title, line))


@app.route("/country", methods=["POST"])
def choose_country():
    """0.69+: change your country while the game waits for players."""
    data, missing = require("uid", "code", "country")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    conn = db()
    conn.execute("BEGIN IMMEDIATE")
    code = str(data["code"]).strip().upper()
    game = conn.execute("SELECT * FROM games WHERE code=?", (code,)).fetchone()
    row = conn.execute("SELECT slot FROM players WHERE code=? AND uid=? AND bot IS NULL", (code, data["uid"])).fetchone()
    if not game or not row:
        return jsonify(error="no such game"), 404
    if game["status"] != "lobby" or not country_craft_game(game):
        return jsonify(error="The game has already started."), 409
    if data["country"] not in game_state.rules.SPECIALS:
        return jsonify(error="No such country."), 400
    if data["country"] not in open_countries(conn, data["uid"]):
        return jsonify(error="That country isn't open to you."), 403
    if data["country"] in _countries_taken(conn, code, data["uid"]):
        return jsonify(error="Someone else has that country."), 409
    conn.execute("UPDATE players SET country=? WHERE code=? AND uid=?", (data["country"], code, data["uid"]))
    conn.commit()
    return jsonify(ok=True, host=game["host"], status=game["status"], players=_roster(conn, code))


@app.route("/remove_bot", methods=["POST"])
def remove_bot():
    data, missing = require("uid", "code", "bot")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    conn, game, err = _host_lobby(data)
    if err:
        return err
    code, bot = game["code"], str(data["bot"])
    conn.execute("DELETE FROM players WHERE code=? AND uid=? AND bot IS NOT NULL", (code, bot))
    conn.execute("DELETE FROM bots WHERE code=? AND uid=?", (code, bot))
    conn.execute("DELETE FROM claims WHERE code=? AND uid=?", (code, bot))
    conn.commit()
    return jsonify(ok=True, host=game["host"], players=_roster(conn, code))


@app.route("/leave", methods=["POST"])
def leave():
    data, missing = require("uid", "code")
    if missing:
        return jsonify(error=f"missing: {', '.join(missing)}"), 400
    conn = db()
    code = data["code"].strip().upper()
    game = conn.execute("SELECT status, host FROM games WHERE code=?", (code,)).fetchone()
    if game and game["status"] == "finished":
        # Keep finished players so everyone's results table stays complete.
        # Old finished games are cleared out by _purge_finished instead.
        return jsonify(ok=True)
    _leave(conn, code, data["uid"], data.get("empire"))
    conn.commit()
    return jsonify(ok=True)


@app.route("/health", methods=["GET"])
def health():
    return jsonify(ok=True, latest_version=LATEST_CLIENT_VERSION, time=now())


@app.route("/reset", methods=["GET"])
def reset():
    if request.args.get("token") != ADMIN_TOKEN:
        return jsonify(error="forbidden"), 403
    conn = db()
    for table in GAME_TABLES:
        conn.execute(f"DELETE FROM {table}")
    conn.commit()
    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(debug=True, port=5001)
