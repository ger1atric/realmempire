"""Player-facing text, read from text.md so it can be edited without touching code.

text.md format:
    # Section title          (just for organising; ignored)
    ## some.key              (starts an entry; everything below it is the text)
    Text with {placeholders}.
    <!-- comments are ignored -->

Placeholders are filled in by the code; an entry can drop or reorder them.
Tutorial pages also understand **bold**, "- " list lines and "> " callout lines.

Pure Python, no Anki: the server's computer players use state.py, which uses this.
"""
import os
import re
import time

try:
    from . import rules
except ImportError:
    import rules  # noqa: F401

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "text.md")
CHECK_EVERY = 0.5          # seconds between looks at the file's modification time

_PLACEHOLDER = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_cache = {"mtime": None, "checked": 0.0, "data": {}, "rules": None}
_missing = set()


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
        try:
            mtime = os.stat(PATH).st_mtime_ns
        except OSError:
            mtime = -1
        if mtime != _cache["mtime"]:
            try:
                with open(PATH, encoding="utf-8") as f:
                    _cache["data"] = parse(f.read())
            except OSError:
                _cache["data"] = {}
            _cache["mtime"] = mtime
            _cache["rules"] = None
            _missing.clear()
    if _cache["rules"] is not rules.BUILDINGS:      # new text, or rules.py was reloaded
        apply_to_rules(_cache["data"])
        _cache["rules"] = rules.BUILDINGS
    return _cache["data"]


# "the {wonder}" with a name that brings its own article ("The Pentagon").
_DOUBLE_THE = re.compile(r"\b([Tt]he) The\b")


# Names that never take one: "You finished Big Ben", not "the Big Ben".
_NO_THE = re.compile(r"\b[Tt]he (?=(?:Angkor Wat|Big Ben|Stanford University|Kennedy Space Center)\b)")


def fill(text, values):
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
    return fill(" ".join(line.strip() for line in text.splitlines() if line.strip()), values)


def apply_to_rules(entries):
    """Descriptions of buildings, wonders, projects, units, improvements and eurekas come from text.md."""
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
        unit = spec.get("unit")
        spec["unit_desc"] = (fill(" ".join((entries.get("naturalunit." + unit["kind"]) or "").split()), unit)
                             if unit else "")
    for spec in rules.TECHS.values():
        eureka = spec.get("eureka")
        if eureka:
            eureka["desc"] = " ".join((entries.get("eureka." + eureka["id"]) or "").split())


def yields_text(ys):
    """{"food": 2, "gold": 1} -> "+2 food, +1 gold"."""
    names = (("food", "food"), ("prod", "production"), ("gold", "gold"))
    return ", ".join("+%s %s" % (ys[k], name) for k, name in names if (ys or {}).get(k))


def placeholders(text):
    return set(_PLACEHOLDER.findall(text or ""))
