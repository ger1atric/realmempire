"""Player-facing text, read from text.md so it can be edited without touching code.

text.md format:
    # Section title          (just for organising; ignored)
    ## some.key              (starts an entry; everything below it is the text)
    Text with {placeholders}.
    <!-- comments are ignored -->

Placeholders are filled in by the code; an entry can drop or reorder them.
Tutorial pages also understand **bold**, "- " list lines and "> " callout lines.

Other languages: lang/<code>.md, in the same format, with the same keys. What one leaves out
stays English. Besides text.md's keys it has
    ## name.<table>.<id>    a building's, unit's, tech's... name (NAME_TABLES)
    ## = Open tech tree     a text written in the code itself, looked up by its English: x() here, X() in app.js
    ## ~yield.food          how this language writes a yield after its number, "a|b" (app.js, yieldWords)
    ## ~say.citizen         the forms of a game word to underline in the tutorial (app.js, explain)
A translation may write {count:tile|tiles}: the first when count is 1, else the second.

Pure Python, no Anki: the server's computer players use state.py, which uses this. The server
never sets a language, and names people typed are never looked up.
"""
import os
import functools
import re
import time

try:
    from . import rules
except ImportError:
    import rules  # noqa: F401

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "text.md")
LANG_DIR = os.path.join(os.path.dirname(PATH), "lang")
LANGS = {"en": "English", "es": "Espa\u00f1ol", "zh": "\u7b80\u4f53\u4e2d\u6587", "de": "Deutsch"}
CHECK_EVERY = 0.5          # seconds between looks at the file's modification time

_PLACEHOLDER = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
_EITHER = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*):([^|{}]*)\|([^{}]*)\}")      # {count:tile|tiles}
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_cache = {"mtime": None, "checked": 0.0, "data": {}, "rules": None}
_missing = set()
_lang = "en"
# Tables whose names a language can change; their English is kept to go back to.
NAME_TABLES = {"building": "BUILDINGS", "tech": "TECHS", "wonder": "WONDERS", "unit": "UNITS", "work": "WORKS",
               "improvement": "IMPROVEMENTS", "upgrade": "IMPROVEMENT_UPGRADES", "project": "PROJECTS",
               "natural": "NATURAL_WONDERS"}


def match(name):
    """Anki's language code (es-ES, zh-CN, de-DE...) as one of ours, or "en"."""
    name = str(name or "").replace("-", "_").lower()
    if name in ("zh_tw", "zh_hk"):          # Traditional Chinese: not translated yet
        return "en"
    return name[:2] if name[:2] in LANGS else "en"


def language():
    return _lang


def use(code):
    """Switch every text and name to this language. True if that changed anything."""
    global _lang
    code = code if code in LANGS else "en"
    if code == _lang:
        return False
    _lang = code
    _cache.update(mtime=None, rules=None)
    data()
    return True


def parse(src):
    """{key: text} from text.md contents."""
    out, key, buf = {}, None, []

    def flush():
        if key is not None:
            out[key] = "\n".join(buf).strip()

    for line in _COMMENT.sub("", src).splitlines():
        if line.startswith("## "):
            flush()
            key, buf = line[3:].strip(), []
        elif line.startswith("# "):
            flush()
            key, buf = None, []
        elif key is not None:
            buf.append(line.rstrip())
    flush()
    return out


def data():
    """All entries, re-read when text.md changes."""
    now = time.monotonic()
    if now - _cache["checked"] >= CHECK_EVERY or _cache["mtime"] is None:
        _cache["checked"] = now
        paths = [PATH] + ([os.path.join(LANG_DIR, _lang + ".md")] if _lang != "en" else [])
        try:
            mtime = tuple(os.stat(p).st_mtime_ns for p in paths)
        except OSError:
            mtime = -1
        if mtime != _cache["mtime"]:
            found = {}
            for p in paths:
                try:
                    with open(p, encoding="utf-8") as f:
                        found.update((k, v) for k, v in parse(f.read()).items() if v or p == PATH)
                except OSError:
                    print("Realm Empires: can't read", os.path.basename(p))
            _cache["data"] = found
            try:
                with open(PATH, encoding="utf-8") as f:
                    _cache["english"] = parse(f.read()) if _lang != "en" else None
            except OSError:
                _cache["english"] = None
            _cache["mtime"] = mtime
            _cache["rules"] = None
            _missing.clear()
    if _cache["rules"] is not rules.BUILDINGS:      # new text, or rules.py was reloaded
        _cache["rules"] = rules.BUILDINGS           # first: apply_to_rules reads texts too (x)
        apply_to_rules(_cache["data"])
    return _cache["data"]


# "the {wonder}" with a name that brings its own article ("The Pentagon").
_DOUBLE_THE = re.compile(r"\b([Tt]he) The\b")


# Names that never take one: "You finished Big Ben", not "the Big Ben".
_NO_THE = re.compile(r"\b[Tt]he (?=(?:Medical Breakthroughs|Angkor Wat|Big Ben|Stanford University|Kennedy Space Center)\b)")


@functools.lru_cache(maxsize=4096)
def _plain(text):
    """The text on one line, and whether it has anything to fill in."""
    text = " ".join(line.strip() for line in text.splitlines() if line.strip())
    return (text, True) if "{" in text else (_NO_THE.sub("", _DOUBLE_THE.sub(r"\1", text)), False)


def _one(value):
    return str(value) in ("1", "1.0", "", "y")        # {s} and {ies} come as "" and "y" for one


def fill(text, values):
    if "|" in text:
        text = _EITHER.sub(lambda m: (m.group(2) if _one(values[m.group(1)]) else m.group(3))
                           if m.group(1) in values else m.group(0), text)
    out = _PLACEHOLDER.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)
    return _NO_THE.sub("", _DOUBLE_THE.sub(r"\1", out))


def t(key, **values):
    """One line of text with its placeholders filled in."""
    text = data().get(key)
    if text is None:
        if key not in _missing:
            _missing.add(key)
            print(f"Realm Empires: text.md has no entry for {key}")
        return f"[{key}]"
    text, gaps = _plain(text)
    return fill(text, values) if gaps else text


def x(english, **values):
    """A text written in the code, in the player's language if it has it."""
    text = data().get("= " + english) or english if _lang != "en" else english
    return fill(" ".join(text.split()), values) if values else text


def small(name):
    """A resource inside a sentence: "wheat"; other languages write it as its name."""
    return name if _lang == "en" else x(name.capitalize())


def comma():
    """What goes between the names in a list."""
    return "\u3001" if _lang == "zh" else ", "


def the(name):
    """"the Colosseum", but "Big Ben" and "The Pentagon"; other languages do without."""
    if _lang != "en" or name.startswith("The "):
        return name
    return _NO_THE.sub("", "the " + name)


def _apply_names(entries):
    for prefix, table in NAME_TABLES.items():
        for item_id, spec in getattr(rules, table, {}).items():
            if "name" in spec:
                english = spec.setdefault("name_en", spec["name"])
                spec["name"] = entries.get("name.%s.%s" % (prefix, item_id)) or english


def apply_to_rules(entries):
    """Descriptions of buildings, wonders, projects, units, improvements and eurekas come from text.md."""
    _apply_names(entries)
    for prefix, table in (("building.", rules.BUILDINGS), ("wonder.", rules.WONDERS),
                          ("project.", rules.PROJECTS)):
        for item_id, spec in table.items():
            values = {}
            for k, v in (spec.get("effect") or {}).items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    values[k] = v
                    values[k + "_pct"] = int(round(v * 100))
            if item_id == "helix_institute":
                values["rate"] = int(rules.HELIX_CULTURE_TO_SCI)      # culture per science (__init__.building_desc)
            if prefix == "building." and item_id == "mint":
                values["gold"] = int(rules.MINT_GOLD_PER_CULTURE)   # games before 0.44 (__init__.building_desc)
            if prefix == "building." and item_id == "bank":
                values["treasury"] = int(rules.BANK_TREASURY_BONUS)   # games before 0.44
            if prefix == "building." and item_id == "stock_exchange":
                values["treasury"] = int(rules.STOCK_TREASURY_BONUS)  # games before 0.44
                values["interest"] = round(rules.STOCK_INTEREST * 100, 1)
            if prefix == "building." and item_id == "watchtower":
                values["radius"] = rules.WATCHTOWER_UPKEEP_RADIUS    # games before 0.44
                values["pct"] = int(round(rules.WATCHTOWER_UPKEEP_DISCOUNT * 100))
            spec["desc"] = fill(" ".join((entries.get(prefix + item_id) or "").split()), values)
            if prefix in ("wonder.", "building."):
                spec["short"] = " ".join((entries.get("short." + item_id) or "").split())
                placement_prefix = "wonderplace." if prefix == "wonder." else "buildingplace."
                spec["placement_desc"] = " ".join(
                    (entries.get(placement_prefix + item_id) or "").split())
    for item_id, spec in rules.UNITS.items():
        spec["desc"] = fill(" ".join((entries.get("unitdesc." + item_id) or "").split()), spec)
    for item_id, spec in rules.IMPROVEMENTS.items():
        spec["desc"] = fill(" ".join((entries.get("improvement." + item_id) or "").split()), spec)
    for item_id, spec in rules.TECHS.items():
        values = {}
        for k, v in (spec.get("effect") or {}).items():
            values[k] = v
            values[k + "_pct"] = int(round(v * 100))
        spec["desc"] = fill(" ".join((entries.get("techbonus." + item_id) or "").split()), values)
        spec["desc_en"] = (_cache.get("english") or {}).get("techbonus." + item_id)     # the page picks its picture by it
        # A short version for the tech tree card, where the full sentence won't fit.
        spec["short"] = fill(" ".join((entries.get("techshort." + item_id) or "").split()), values)
    for item_id, spec in rules.NATURAL_WONDERS.items():
        values = {}
        for k, v in (spec.get("effect") or {}).items():
            values[k] = v
            values[k + "_pct"] = int(round(v * 100))
        spec["desc"] = fill(" ".join((entries.get("naturalbonus." + item_id) or "").split()), values)
        spec["about"] = " ".join((entries.get("naturaldesc." + item_id) or "").split())
        spec["tile_desc"] = yields_text(spec.get("tile"))
        spec["near_desc"] = yields_text(spec.get("near"))
        # 0.64+ games: what the land beside it pays (rules.WONDER_LAND).
        beside = " ".join((entries.get("naturalland." + item_id) or "").split())
        if beside:
            spec["land_near"] = beside
            spec["land_desc"] = fill(" ".join((entries.get("natural.land") or "").split()), {"bonus": beside})
        # 0.69+ games (rules.WONDER_CRAFT): the bonus, and what to say on a tile beside it.
        craft = " ".join((entries.get("naturalcraft." + item_id) or "").split())
        if craft:
            land = rules.WONDER_CRAFT.get(item_id) or {}
            worked = "give" in land or "park" in land
            spec["craft_desc"] = (fill(" ".join((entries.get("natural.land") or "").split()), {"bonus": craft})
                                  if worked else craft)
            spec["craft_near"] = craft if worked else " ".join((entries.get("naturalbeside." + item_id) or "").split())
        unit = spec.get("unit")
        spec["unit_desc"] = (fill(" ".join((entries.get("naturalunit." + unit["kind"]) or "").split()), unit)
                             if unit else "")
    for spec in rules.TECHS.values():
        eureka = spec.get("eureka")
        if eureka:
            eureka["desc"] = " ".join((entries.get("eureka." + eureka["id"]) or "").split())


def yields_text(ys):
    """{"food": 2, "gold": 1} -> "+2 food, +1 gold"."""
    names = (("food", x("food")), ("prod", x("production")), ("gold", x("gold")))
    return ", ".join("+%s %s" % (ys[k], name) for k, name in names if (ys or {}).get(k))


def gain_text(ys):
    """{"renown": 3, "culture": -2} -> "+3 renown, -2 culture"."""
    names = (("food", "food"), ("prod", "production"), ("gold", "gold"), ("science", "science"),
             ("culture", "culture"), ("renown", "renown"))
    return ", ".join("%s%s %s" % ("+" if ys[k] > 0 else "-", abs(ys[k]), x(name)) for k, name in sorted(names, key=lambda x: (ys.get(x[0]) or 0) < 0) if ys.get(k))


def placeholders(text):
    return set(_PLACEHOLDER.findall(text or ""))
