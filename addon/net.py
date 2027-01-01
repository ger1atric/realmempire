"""Client networking: background sync with an offline queue.

Every call runs off the main thread via Anki's task manager. Reviews are never
lost to a dropped connection -- yields are applied locally first and the empire
blob is pushed on the next successful sync.
"""

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

# Importable both as an add-on package and standalone (headless tests).
try:
    from . import state
except ImportError:
    import state  # noqa: F401

try:
    import requests
except ImportError:      # pragma: no cover - Anki ships requests
    requests = None

VERSION = "0.71.1"
DEFAULT_SERVER = "https://136-67-196-233.sslip.io"
TIMEOUT = (6, 12)        # seconds to connect, and to wait for the answer

# Seconds between automatic syncs. Your own actions (building, research, buying
# land...) and the Sync button sync straight away whatever these say.
SYNC_INTERVAL_IDLE = 90          # the game window is closed (only after an action)
SYNC_INTERVAL_ACTIVE = 180       # the window is open: other players' moves show up within 3 minutes
SYNC_INTERVAL_BACKGROUND = 600   # the window is open but you're in another window
SYNC_INTERVAL_LOBBY = 15         # waiting room: see people join and the game start quickly

# One HTTPS connection is kept open and reused. Opening a new one for every sync
# cost ~4 KB of handshake, more than the game data itself (~1-3 KB compressed).
_session = None
_session_lock = threading.Lock()


def _http():
    global _session
    with _session_lock:
        if _session is None:
            _session = requests.Session()
        return _session


# Some internet providers' filters refuse to look up the server's name (KPN in the
# Netherlands blocks sslip.io). The name holds the server's address, so the game can go
# there without asking. The certificate must still be the one for the name.
_by_address = False


def _address(base_url):
    """(name, address) for a server whose name spells out its address, else None."""
    m = re.fullmatch(r"https://((\d+)-(\d+)-(\d+)-(\d+)\.sslip\.io)", base_url)
    return (m.group(1), ".".join(m.groups()[1:])) if m else None


def _mount(name, address):
    """Have the kept connection check the certificate against the server's name."""
    class ByAddress(requests.adapters.HTTPAdapter):
        def init_poolmanager(self, *args, **kwargs):
            kwargs.update(server_hostname=name, assert_hostname=name)
            super().init_poolmanager(*args, **kwargs)

    http, prefix = _http(), "https://%s/" % address
    with _session_lock:
        if prefix not in http.adapters:
            http.mount(prefix, ByAddress())
    return http


def _request(method, base_url, path, **kwargs):
    """One request to the server: by its name, or straight to its address if that fails."""
    global _by_address
    kwargs.setdefault("timeout", TIMEOUT)
    known = _address(base_url)

    def direct():
        name, address = known
        return _mount(name, address).request(method, "https://%s%s" % (address, path), headers={"Host": name}, **kwargs)

    if known and _by_address:
        try:
            return direct()
        except requests.ConnectionError:
            _by_address = False              # another network, perhaps: try the name again
    try:
        try:
            return _http().request(method, base_url + path, **kwargs)
        except (requests.exceptions.ConnectTimeout, requests.exceptions.SSLError):
            raise
        except requests.ConnectionError:
            # The kept-open connection may have been closed by the server while
            # idle; one retry opens a fresh one.
            return _http().request(method, base_url + path, **kwargs)
    except requests.ConnectionError as exc:
        if not known:
            raise
        try:
            reply = direct()
        except Exception:
            raise exc                        # offline, most likely: say what went wrong first
        _by_address = True
        return reply


# The game's requests wait in a line of their own. Anki's background tasks share one line
# with its own work on your cards, so a slow server used to hold up the next card.
_line = ThreadPoolExecutor(max_workers=1, thread_name_prefix="realm-net")


def run_apart(work, done):
    """Run `work` off the main thread, then `done(future)` on it, unless the profile has closed."""
    from aqt import mw
    profile = getattr(mw.pm, "name", None)

    def here(future):
        if mw.col is not None and getattr(mw.pm, "name", None) == profile:
            done(future)

    _line.submit(work).add_done_callback(lambda future: mw.taskman.run_on_main(lambda: here(future)))


class SyncError(Exception):
    pass


# Set by the add-on: this player's private key, and what to do if the server refuses it.
player_key = lambda: None
key_refused = lambda: None


class Client:
    """Stateless-ish HTTP wrapper. All methods block; call them off-thread."""

    def __init__(self, base_url=None):
        self.base_url = (base_url or DEFAULT_SERVER).rstrip("/")
        self.last_error = None
        self.last_success = 0

    def _post(self, path, payload):
        if requests is None:
            raise SyncError("requests is unavailable")
        payload = dict(payload or {})
        payload["version"] = VERSION
        payload["key"] = player_key()
        try:
            resp = _request("POST", self.base_url, path, json=payload)
        except Exception as exc:
            self.last_error = str(exc)
            raise SyncError(f"could not reach the server: {exc}")

        if resp.status_code == 426:
            raise SyncError("This version of Realm Empires is out of date. "
                            "Update the add-on to keep playing.")
        try:
            data = resp.json()
        except ValueError:
            raise SyncError(f"server returned {resp.status_code}")
        if resp.status_code >= 400:
            if data.get("why") == "wrong_key" and payload["key"]:
                key_refused()
            raise SyncError(data.get("error") or f"server returned {resp.status_code}")

        self.last_error = None
        self.last_success = int(time.time())
        return data

    def health(self):
        if requests is None:
            raise SyncError("requests is unavailable")
        try:
            return _request("GET", self.base_url, "/health").json()
        except Exception as exc:
            raise SyncError(str(exc))

    def create(self, uid, name, baseline, players=2, days=7, map_w=None, map_h=None,
               win_wonders=None, win_culture=None, win_tiles=None, wonder_sites=False,
               bots=0, bot_level=None, start=False, public=False, country=None):
        return self._post("/create", {"uid": uid, "name": name, "baseline": baseline,
                                      "players": players, "days": days,
                                      "map_w": map_w, "map_h": map_h,
                                      "win_wonders": win_wonders,
                                      "win_culture": win_culture, "win_tiles": win_tiles,
                                      "wonder_sites": bool(wonder_sites),
                                      "bots": int(bots or 0), "bot_level": bot_level,
                                      "start": bool(start), "public": bool(public), "country": country})

    def public_games(self, uid):
        return self._post("/public_games", {"uid": uid})

    def add_bot(self, uid, code, level):
        return self._post("/add_bot", {"uid": uid, "code": code, "level": level})

    def remove_bot(self, uid, code, bot):
        return self._post("/remove_bot", {"uid": uid, "code": code, "bot": bot})

    def join(self, uid, name, baseline, code, country=None):
        return self._post("/join", {"uid": uid, "name": name,
                                    "baseline": baseline, "code": code, "country": country})

    def countries(self, uid, code=None, wallets=None):
        return self._post("/countries", {"uid": uid, "code": code, "wallets": wallets or []})

    def country(self, uid, code, country):
        return self._post("/country", {"uid": uid, "code": code, "country": country})

    def buy(self, uid, item, wallets=None):
        return self._post("/buy", {"uid": uid, "item": item, "wallets": wallets or []})

    def start(self, uid, code):
        return self._post("/start", {"uid": uid, "code": code})

    def sync(self, uid, code, empire=None, tile_requests=None, released_tiles=None,
             village_claims=None, day_cutoff=None, spy_requests=None, captures=None,
             pillage_requests=None, mended=None):
        return self._post("/sync", {"uid": uid, "code": code, "empire": empire,
                                    "tile_requests": tile_requests or [],
                                    "released_tiles": released_tiles or [],
                                    "village_claims": village_claims or [],
                                    "spy_requests": spy_requests or [],
                                    "captures": captures or [],
                                    "pillage_requests": pillage_requests or [],
                                    "mended": mended or [],
                                    "day_cutoff": day_cutoff})

    def leave(self, uid, code, empire=None):
        # The whole empire, so a computer player can carry it on for everyone else.
        return self._post("/leave", {"uid": uid, "code": code, "empire": empire})


class SyncManager:
    """Owns the sync cadence and survives the network being down.

    `on_update(payload)` and `on_error(message)` are invoked on the main thread.
    """

    def __init__(self, client, get_state, on_update=None, on_error=None):
        self.client = client
        self.get_state = get_state
        self.on_update = on_update or (lambda _p: None)
        self.on_error = on_error or (lambda _m: None)
        self.active = False      # the game window is open
        self.mode = "active"     # with the window open: "active", "background" or "lobby"
        self._in_flight = False
        self._last_attempt = 0
        self._pending = False
        self._failures = 0

    def interval(self):
        if not self.active:
            return SYNC_INTERVAL_IDLE
        return {"lobby": SYNC_INTERVAL_LOBBY, "background": SYNC_INTERVAL_BACKGROUND}.get(
            self.mode, SYNC_INTERVAL_ACTIVE)

    def due(self):
        backoff = min(self._failures, 5) * 30
        return (time.time() - self._last_attempt) >= self.interval() + backoff

    def request_sync(self, force=False):
        """Ask for a sync. Coalesces if one is already running or not yet due."""
        if self._in_flight:
            self._pending = True
            return False
        if not force and not self.due():
            return False
        state = self.get_state()
        if not state or not state.get("code") or not state.get("uid"):
            return False
        self._in_flight = True
        self._last_attempt = time.time()
        self._run(state)
        return True

    # -- overridden in tests; uses Anki's task manager in the add-on ---------
    def _run(self, state):
        def work():
            try:
                return ("ok", self.client.sync(state["uid"], state["code"],
                                               state.get("empire"),
                                               state.get("tile_requests"),
                                               state.get("released_tiles"),
                                               state.get("village_claims"),
                                               state.get("day_cutoff"),
                                               state.get("spy_requests"),
                                               state.get("captures"),
                                               state.get("pillage_requests"),
                                               state.get("mended")))
            except SyncError as exc:
                return ("err", str(exc))
            except Exception as exc:                      # never kill the thread
                return ("err", f"unexpected sync failure: {exc}")

        def done(future):
            self._in_flight = False
            try:
                kind, payload = future.result()
            except Exception as exc:
                kind, payload = "err", str(exc)
            if kind == "ok":
                self._failures = 0
                self.on_update(payload)
            else:
                self._failures += 1
                self.on_error(payload)
            if self._pending:
                self._pending = False
                self.request_sync(force=True)

        run_apart(work, done)


def public_empire(empire, world=None, rivals=()):
    """Trim an empire down to what the server needs. Keeps sync payloads small."""
    claimed = []
    if world:
        uid = empire.get("uid")
        claimed = [k for k, t in world.get("tiles", {}).items() if t.get("owner") == uid]
    science = state.science_status(empire)
    frontier_target = empire.get("frontier_target")
    provinces = (state.frontier_provinces(empire, world, rivals)
                 if world and empire.get("province_frontier") else [])
    return {
        "uid": empire.get("uid"),
        "name": empire.get("name"),
        "score": empire.get("score", 0),
        "day": empire.get("day", 1),
        "baseline": empire.get("baseline"),
        "reviews_today": empire.get("reviews_today", 0),
        "last_day_pace": empire.get("last_day_pace"),
        "cities": state.public_cities(empire),
        "techs": empire.get("techs", {}).get("researched", []),
        # Server-only: what a spy sent at this player would double. It is not
        # copied into the rows other clients receive (see _public_rows).
        "researching": empire.get("techs", {}).get("current"),
        "wonders": empire.get("wonders", []),
        # 0.70+ (country_kit): rivals' powers may ask what you have researched.
        **({"country_kit": True, "country": empire.get("country"), "fireproof": bool(state.special(empire, "fire_mountains")),
            "walls": list((empire.get("kit") or {}).get("wall") or ())[:200]}
           if empire.get("country_kit") else {}),
        "eurekas": empire.get("eurekas", []),
        "claimed_tiles": claimed,
        "culture": round(empire.get("resources", {}).get("culture", 0.0)),
        "renown": round(empire.get("renown", 0.0)),
        # 0.49+ (works): Works held, and the Art a rival's Spy could take.
        **({"works_held": len(empire.get("great_works") or []),
            "art": [{"id": w["id"], "name": w["name"], "housed": w.get("city") is not None}
                    for w in empire.get("great_works") or [] if w.get("kind") == "art"][:40]}
           if state.works_game(empire) else {}),
        # 0.56+ (spy_missions), server-only: the Works a Spy could take, by city.
        **({"works": state.public_works(empire)} if state.spy_missions(empire) else {}),
        "outposts": [{"q": o["q"], "r": o["r"]} for o in empire.get("outposts") or []][:state.rules.OUTPOST_SYNC_CAP],
        # Units are visible to everyone now: an Outpost walking to its site can
        # be intercepted, which only works if the other side can see it coming.
        "units": state.public_units(empire),
        "fortified": list(empire.get("fortified") or [])[:60],
        # What Builders did to tiles, so everyone's map shows it.
        "improvements": dict(list((empire.get("improvements") or {}).items())[:300]),
        "upgraded": list(empire.get("upgraded") or [])[:300],
        # Land a volcano scorched that this player's Builders have repaired.
        "repaired": dict(list((empire.get("repaired") or {}).items())[:200]),
        "chopped": list(empire.get("chopped") or [])[:300],
        "building_tiles": sorted((empire.get("building_tiles") or {}).keys())[:200],
        # Which building is on each of those tiles, for other players' maps.
        "building_kinds": dict(sorted((empire.get("building_tiles") or {}).items())[:200]),
        **state.public_wonder_tiles(empire),
        "land_tiles": state.land_count(empire.get("uid"), world) if world else 0,
        "frontier_land": state.frontier_land(empire, world) if world else 0,
        "debug_used": bool(empire.get("debug_used")),
        "wonder_production": round(empire.get("wonder_production", 0.0)),
        "victory_progress": state.wonder_status(empire)["progress"],
        "working": (state.wonder_status(empire)["working"] or [None])[0],
        "science_progress": science["progress"],
        "science": science,
        "frontier_provinces": sum(p["secured"] for p in provinces),
        "frontier_ready": ((state.province_frontier_ready(empire, world, frontier_target, rivals)
                            if empire.get("province_frontier") else
                            state.frontier_ready(empire, world, frontier_target))
                           if world and frontier_target else True),
    }
