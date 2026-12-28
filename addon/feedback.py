"""Send feedback: a bug report or an idea, to the developer's private tracker
(the same free Cloudflare Worker Elemental's Feedback page uses).

What's sent: the message, its kind, a random id made for this alone (it only limits
how often one install can send), and the details list, which the form shows word for
word. Never cards, decks, review counts, player names, city names or join codes.
"""

import json
import os
import platform
import re
import sys
import traceback
import uuid

from . import net

URL = "https://heatmap-feedback.crowdstats-worker.workers.dev/feedback"
TIMEOUT = 15
MAX_MESSAGE = 4000
KINDS = ("bug", "idea", "other")

_ID_PATH = os.path.join(os.path.dirname(__file__), "user_files", "feedback_id")
_errors = []        # the last few errors, already cleaned
_actions = []       # the last ten things done in the game window

# Not something the player did, or already said elsewhere in the list.
_QUIET = {"refresh", "dismiss_popup", "results_seen", "map_picture", "set_name", "copy_code",
          "list_public_games", "tutorial_done", "debug"}
# The only parts of an action worth reading. Names, codes and player ids stay out.
_ARGS = ("kind", "id", "do", "mission", "what", "mode", "focus", "level", "lesson")
_WORD = re.compile(r"^[a-z0-9_]{1,40}$")


# -- what happened lately ------------------------------------------------------

def _clean(text):
    """No folder paths (they hold the computer's user name), no addresses, one line."""
    text = re.sub(r"(?:https?|file)://\S+", "(address)", str(text))
    home = os.path.expanduser("~")
    if len(home) > 1:
        text = text.replace(home, "~")
    text = re.sub(r"(?:[A-Za-z]:)?[\\/~](?:[^\\/\n'\":]*[\\/])+", "", text)
    return " ".join(text.split())[:160]


def _remember(line):
    if line in _errors:
        _errors.remove(line)
    _errors.append(line)
    del _errors[:-3]


def print_error():
    """traceback.print_exc(), and keep a short note of it for a report."""
    traceback.print_exc()
    try:
        kind, exc, tb = sys.exc_info()
        if kind is None:
            return
        frames = traceback.extract_tb(tb)
        at = f" at {os.path.basename(frames[-1].filename)}:{frames[-1].lineno}" if frames else ""
        _remember(f"{kind.__name__}: {_clean(exc)}{at}")
    except Exception:
        pass


def note_action(cmd):
    try:
        name = str(cmd.get("action") or "")
        if name in _QUIET or not _WORD.match(name):
            return
        words = [name.replace("_", " ")]
        for key in _ARGS:
            value = cmd.get(key)
            if isinstance(value, (str, int)) and not isinstance(value, bool) and _WORD.match(str(value)):
                words.append(str(value).replace("_", " "))
        if isinstance(cmd.get("q"), int) and isinstance(cmd.get("r"), int):
            words.append(f"({cmd['q']},{cmd['r']})")
        _actions.append(" ".join(words))
        del _actions[:-10]
    except Exception:
        pass


# -- the details list ----------------------------------------------------------

def _anki():
    try:
        from anki.buildinfo import version
    except Exception:
        version = "?"
    system = {"Darwin": "macOS"}.get(platform.system(), platform.system())
    release = platform.mac_ver()[0] if system == "macOS" else platform.release()
    return f"{version}, {system} {release}".strip()


def _addons():
    out = []
    try:
        from aqt import mw
        mine = mw.addonManager.addonFromModule(__name__)
        for meta in mw.addonManager.all_addon_meta():
            if meta.dir_name != mine:
                name = (meta.human_name() or meta.dir_name).strip()[:60]
                out.append(name if meta.enabled else f"{name} (off)")
    except Exception:
        pass
    return sorted(out, key=str.lower)[:80]


def _nameless(text, data):
    """An error can quote a name: take out every one this game knows, and its join code."""
    people = [data] + list(data.get("rivals") or [])
    names = [data.get("code"), data.get("uid")] + [p.get("name") for p in people]
    names += [p.get("uid") for p in people]
    names += [c.get("name") for c in (data.get("empire") or {}).get("cities") or []]
    for name in sorted({str(n) for n in names if n and len(str(n)) > 1}, key=len, reverse=True):
        text = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", "(name)", text)
    return text


# What a game's map was made with. Its seed alone isn't enough to make it again.
_MAP_RULES = ("expanded_biomes", "varied_terrain", "resource_rarity", "border_rivers", "more_wonders",
              "more_resources", "wonder_land", "wonder_craft", "country_craft", "country_kit", "new_lands", "wonder_ground", "trial_unlocks", "foxglove_spread")


def details(kind, data, size, view):
    """[[name, value], ...]: exactly what is sent, in the order it's shown."""
    rows = [["Game", f"Realm Empires {net.VERSION}"], ["Anki", _anki()]]
    if kind != "bug":
        return rows
    view = view if isinstance(view, dict) else {}
    status, empire = data.get("status"), data.get("empire") or {}
    if status in ("lobby", "active", "finished"):
        what = "Practice" if data.get("practice") else "Sandbox" if data.get("sandbox") else "Online"
        parts = [what, f"{data.get('max_players') or 2} players", f"{data.get('target_days')} days"]
        parts.append(f"day {empire.get('day', 1)}" if status == "active" else
                     "waiting room" if status == "lobby" else "finished")
        rows.append(["This game", ", ".join(parts)])
        if data.get("seed") is not None:
            rows.append(["Map", f"Seed {data['seed']}, {size[0]} by {size[1]}, slot {data.get('slot')}, "
                                f"volcanoes {int(data.get('volcanoes') or 0)}"])
            on = [r.replace("_", " ") for r in _MAP_RULES if data.get(r)]
            rows.append(["Map rules", ", ".join(on) or "None"])
        if view.get("selected"):
            rows.append(["Selected", _clean(view["selected"])])
        rows.append(["Last actions", ", ".join(_actions) or "None"])
    else:
        rows.append(["This game", "None open"])
    for line in (view.get("errors") or [])[-3:]:
        _remember("Page: " + _clean(line))
    rows.append(["Last errors", _nameless("; ".join(_errors), data) or "None"])
    if view.get("screen"):
        rows.append(["Window", _clean(view["screen"])])
    rows.append(["Other add-ons", ", ".join(_addons()) or "None"])
    return rows


# -- sending -------------------------------------------------------------------

def _install_id():
    try:
        with open(_ID_PATH, encoding="utf-8") as fh:
            return str(uuid.UUID(fh.read().strip()))
    except Exception:
        value = str(uuid.uuid4())
        try:
            os.makedirs(os.path.dirname(_ID_PATH), exist_ok=True)
            with open(_ID_PATH, "w", encoding="utf-8") as fh:
                fh.write(value)
        except OSError:
            pass
        return value


def send(kind, message, rows):
    """Blocking; run off the main thread. "" when it was sent, else "many" or "failed"."""
    payload = {"app": "realm", "install": _install_id(), "kind": kind if kind in KINDS else "other",
               "message": str(message).strip()[:MAX_MESSAGE], "version": net.VERSION}
    if rows:
        payload["diag"] = dict(rows)
    try:
        reply = net.requests.post(
            os.environ.get("REALM_FEEDBACK_URL") or URL, timeout=TIMEOUT,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": f"RealmEmpires/{net.VERSION}"})
        return "" if reply.status_code == 200 else "many" if reply.status_code == 429 else "failed"
    except Exception:
        return "failed"
