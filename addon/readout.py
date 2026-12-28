"""The game outside its own window: its part of Elemental's Live Stats pill, and
the card under the heatmap on the home screen.

Pure, no Anki: both are made from hud.summary(). The game's own review readout
(when Elemental isn't there) is web/review_hud.js.
"""
from html import escape
import re

try:
    from . import rules, texts
except ImportError:
    import rules
    import texts  # noqa: F401

VICTORIES = ("science", "renown", "frontier", "wonders")
# The game's own icon (web/logo.png at 60 px), where no resource symbol fits.
GAME_ICON = ('<i style="width:20px;height:20px;margin:-3px 0;flex:none;background:url(data:image/webp;base64,'
    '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'
    ') center/contain no-repeat"></i>')
# An Insight's bulb, lit once it's found (style.css .bulb).
_BULB = ('<svg width="15" height="15" viewBox="0 0 24 24" fill="%s" stroke="%s" stroke-width="1.9" stroke-linecap="round" '
         'stroke-linejoin="round" aria-hidden="true" style="flex:none"><path d="M12 2.6a6.9 6.9 0 0 0-4 12.5c.7.5 1 1.1 1 1.9h6'
         'c0-.8.3-1.4 1-1.9a6.9 6.9 0 0 0-4-12.5z"/><path fill="none" d="M9.4 19h5.2M10.4 21.4h3.2"/></svg>')
BULB, BULB_OFF = _BULB % ("#ffd04f", "#ffd04f"), _BULB % ("none", "var(--fg3)")
_CLIP = "max-width:%dpx;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"
# The top bar's order: what you hold, then what the cards bring.
YIELDS = (("gold", "review.y_gold"), ("culture", "review.y_culture"), ("renown", "review.y_renown"),
          ("prod", "review.y_prod"), ("food", "review.y_food"), ("science", "review.y_sci"))


def reviews(n):
    return texts.t("review.one_review" if n == 1 else "review.reviews", count="{:,}".format(n))


def _until(n):
    """How long until something is done: "34 reviews", or "soon" (hud.SOON)."""
    return texts.t("review.soon") if n <= 1 else reviews(n)


def victory(kind):
    return texts.t("card.victory_" + kind)


def over_text(over):
    """Who won, in a few words."""
    kind = over["reason"] if over.get("reason") in VICTORIES else None
    key = "review.over_won" if over.get("won") else "review.over_lost"
    return texts.t(key + ("" if kind else "_plain"), player=over.get("winner") or "",
                   victory=victory(kind) if kind else "")


# -- Elemental's Live Stats ---------------------------------------------------

def _row(left, right, tone=""):
    color = {"good": "var(--ok)", "warn": "var(--am)"}.get(tone, "var(--fg)")
    return ('<div class="row" style="margin-top:5px"><span class="label" style="min-width:0;white-space:normal">%s</span>'
            '<span class="label" style="color:%s">%s</span></div>' % (escape(left), color, escape(right)))


def _symbol(icons, key):
    """A resource's symbol, or the game's icon."""
    return ('<i style="width:15px;height:15px;flex:none;background:%s center/contain no-repeat"></i>'
            % escape(icons[key], quote=True)) if icons.get(key) else GAME_ICON


def _pill(summary, message):
    """The game's icon and one line. Other symbols are for news: what has just finished."""
    if message:
        body = '<b style="%s">%s</b>' % (_CLIP % 210, escape(message))
    elif summary.get("over"):
        body = '<b style="%s">%s</b>' % (_CLIP % 210, escape(over_text(summary["over"])))
    else:
        head = summary.get("headline") or {}
        tone = {"warn": ";color:var(--am)", "win": ";color:var(--ok)"}.get(head.get("tone"), "")
        soon = next((b for b in summary.get("builds") or [] if b.get("left") is not None), None)
        if soon and not head.get("tone"):
            # What finishes next, with only its number bold: the panel says "reviews".
            near = soon["left"] <= 1
            body = '<span style="%s">%s</span><b>%s</b>' % (
                _CLIP % 130, escape(soon["name"] if near else texts.t("review.live_next", item=soon["name"])),
                escape(texts.t("review.soon")) if near else "{:,}".format(soon["left"]))
        else:
            body = '<span style="%s%s">%s</span>' % (_CLIP % 190, tone, escape(head.get("text") or ""))
    return GAME_ICON + body


# News short enough for the pill: the message it stands for, and its symbol (None: the game's
# own; "unit": that unit's, as on the map). The words are text.md's news.* lines, "name | what happened".
NEWS = (("research.finished_eureka", "science"), ("research.finished", "science"), ("research.eureka", "insight"),
        ("research.pick_next", "science"), ("research.goal_reached", "science"), ("science.phase_entered", "science"),
        ("science.trial_done", "science"), ("build.done_mission", "science"),
        ("build.done_building", "prod"), ("build.done_wonder", "prod"), ("build.done_wonder_copy", "prod"),
        ("build.done_settler", "unit"), ("build.done_spy", "unit"), ("build.done_spy_unit", "unit"),
        ("build.done_unit", "unit"),
        ("city.grew", "food"), ("natural.found", "culture"), ("envoy.done", "renown"), ("envoy.done_foreign", "renown"),
        ("unit.arrived", "unit"), ("unit.explored_all", "unit"), ("unit.worn_out", "unit"), ("unit.blocked", "unit"),
        ("capture.took", "unit"), ("capture.lost", "unit"), ("game.day_started", None),
        ("review.target_reached", None), ("review.target_reached_054", None), ("review.target_reached_par", None),
        ("review.full_value_reached", None), ("review.quarter_reached", None), ("review.land_safe", "land"),
        ("upkeep.lost_reviews", "land"), ("upkeep.lost_gold", "land"), ("upkeep.lost_both", "land"),
        ("game.tiles_taken", "land"), ("game.treasury_full_now", "gold"),
        ("rival.trial_started", "science"), ("rival.trial_phase", "science"), ("rival.trial_done", "science"),
        ("spy.hit", "science"), ("spy.work_stolen", "culture"), ("spy.work_taken", "culture"),
        ("village.taken", None), ("pillage.felt", None), ("volcano.erupted_mine", None), ("volcano.erupted_mine_047", None),
        ("volcano.erupted_ash", None), ("volcano.erupted", None),
        ("build.done_project", "prod"))        # last: its line fits the end of others


def _news_words(message):
    """(symbol, name, what happened) for a message, found by its line in text.md; a message
    without a short form gives its first sentence."""
    lines = texts.data()
    for key, icon in NEWS:
        full, short = lines.get(key), lines.get("news." + key)
        if not full or not short:
            continue
        want = re.escape(" ".join(full.split())).replace(r"\ ", " ")
        want = want.replace("the \\{", "(?:the )?\\{")              # names that take no "the" (texts.fill)
        seen = set()

        def slot(m):
            name = m.group(1)
            if name in seen:
                return "(?P=%s)" % name
            seen.add(name)
            if name == "tech":          # a name of its own, whatever stands before it
                return "(?P<tech>%s)" % "|".join(sorted((re.escape(x["name"]) for x in rules.TECHS.values()), key=len, reverse=True))
            return "(?P<%s>%s)" % (name, ".*?" if name == "s" else ".+?")

        want = re.sub(r"\\\{(\w+):(.*?)\\\|(.*?)\\\}", r"(?:\2|\3)", want)      # {count:tile|tiles}
        found = re.match(re.sub(r"\\\{(\w+)\\\}", slot, want), message)
        if found:
            got = {k: v for k, v in found.groupdict().items() if v is not None}
            if any("The %s" % got.get("wonder") == w["name"] for w in rules.WONDERS.values()):
                got["wonder"] = "The " + got["wonder"]
            name, _, rest = texts.fill(short, got).partition("|")
            return icon, name.strip(), rest.strip()
    return None, re.split(r"(?<=[.!?]) (?=[A-Z\u00c0-\u00de\u00a1\u00bf])|(?<=[\u3002\uff01\uff1f])(?=.)", message, maxsplit=1)[0], ""


def _unit_sign(name, signs):
    """A unit's symbol from the map, or None."""
    kind = next((k for k, u in rules.UNITS.items() if u["name"] == name), None)
    if not (signs or {}).get(kind):
        return None
    return ('<svg width="17" height="17" viewBox="0 0 48 48" fill="var(--fg)" fill-rule="evenodd" aria-hidden="true" '
            'style="flex:none">%s</svg>' % "".join('<path d="%s"/>' % escape(d, quote=True) for d in signs[kind]))


def _news(message, icons, signs=None, color=None):
    """The whole pill, while something has just happened."""
    icon, name, rest = _news_words(message)
    mark = _unit_sign(name, signs) if icon == "unit" else None
    mark = mark or (BULB if icon == "insight" else _symbol(icons, icon))
    tint = ' style="color:%s"' % escape(color, quote=True) if color else ""       # another player's name
    return '%s<span class="news"><b%s>%s</b>%s</span>' % (mark, tint, escape(name), "&ensp;" + escape(rest) if rest else "")


def live_stats(summary, message, icons, fills=False, signs=None, color=None):
    """{"pill", "panel"} for Elemental, or None with no game on. `message` is news,
    shown for a few seconds: in the whole pill where Elemental can do that (`fills`),
    otherwise in place of the game's own text; `icons` are CSS url(...)s."""
    if not summary:
        return None
    out = {"pill": _pill(summary, None if fills else message), "panel": ""}
    if fills and message:
        out["news"] = _news(message, icons, signs, color)
    if summary.get("over"):
        return out
    day = (texts.t("review.day", day=summary["day"], days=summary["days"]) if summary.get("days")
           else texts.t("review.day_open", day=summary["day"]))
    rows = ['<div class="row"><b>%s</b><span class="sub">%s</span></div>'
            % (escape(texts.t("review.title")), escape(day))]
    if message:
        rows.append('<div class="sub" style="margin-top:5px;white-space:normal">%s</div>' % escape(message))
    # Idle cities come first, then what finishes soonest; three is enough at a glance.
    for b in (summary.get("builds") or [])[:3]:
        if b.get("idle"):
            rows.append(_row(b["city"], texts.t("review.nothing_to_build"), "warn"))
        else:
            rows.append(_row(b["name"], _until(b["left"]) if b.get("left") is not None else ""))
    res = summary.get("research")
    if res and res.get("none"):
        rows.append(_row(texts.t("review.research"), texts.t("review.pick_research"), "warn"))
    elif res:
        rows.append(_row(res["name"], _until(res["left"]) if res.get("left") is not None else ""))
        hint = res.get("insight")
        if hint and not hint["found"]:                # how to make it cheaper, until you have
            rows.append('<div class="sub" style="display:flex;gap:6px;margin-top:3px;white-space:normal">%s<span>%s</span></div>'
                        % (BULB_OFF, escape(hint["text"])))
    for u in summary.get("idleUnits") or []:
        rows.append(_row(u["name"], texts.t("review.unit_waiting" if u["count"] == 1 else "review.units_waiting",
                                            count=u["count"]), "warn"))
    for u in summary.get("units") or []:
        rows.append(_row(u["name"], texts.t("review.arrives_soon") if u["left"] <= 1 else
                         texts.t("review.arrives_in", reviews=reviews(u["left"]))))
    race = summary.get("race") or {}
    if race.get("mine"):
        rows.append(_row(texts.t("review.live_mine", victory=victory(race["mine"]["kind"])), "%d%%" % race["mine"]["pct"]))
    if race.get("leader"):
        rows.append(_row(race["leader"]["name"], texts.t("review.live_theirs", victory=victory(race["leader"]["kind"]),
                                                         pct=race["leader"]["pct"])))
    land = summary.get("land")
    if land:
        if land["short"] > 0:
            rows.append(_row(texts.t("review.land"), texts.t("review.to_keep", reviews=reviews(land["short"])), "warn"))
        elif land["goldShort"] > 0:
            rows.append(_row(texts.t("review.land"), texts.t("review.gold_short", gold=land["goldShort"]), "warn"))
        else:
            rows.append(_row(texts.t("review.land"), texts.t("review.safe"), "good"))
    out["panel"] = "".join(rows)
    tick = summary.get("perTick")
    if tick:
        cells = []
        for key, name in YIELDS:
            v = tick.get(key) or 0
            icon = ('<i style="width:14px;height:14px;flex:none;background:%s center/contain no-repeat"></i>'
                    % escape(icons[key], quote=True) if icons.get(key) else escape(texts.t(name)))
            tint = ' style="color:var(--am)"' if key in (tick.get("half") or ()) else ""
            cells.append('<span style="display:flex;align-items:center;gap:5px"%s>%s<span%s>+%d</span></span>'
                         % (' title="%s"' % escape(texts.t(name), quote=True), icon, tint, int(v + 0.5)))
        out["panel"] += ('<div class="label" style="margin-top:11px">%s</div><div style="display:grid;'
                         'grid-template-columns:repeat(3,auto);justify-content:space-between;gap:7px 0;margin-top:7px">%s</div>'
                         % (escape(texts.t("review.live_next_cards", cards=tick["cards"])), "".join(cells)))
    return out


# -- The home screen card -------------------------------------------------------

# Research depends on how you answer, so it's only promised with some room to spare.
RESEARCH_ROOM = 1.1
NAMED = 3       # how many things today's cards name before "and 2 more"


def _timed(key, name, left):
    """A line whose "90 reviews" is bold: the page splits the text at {bold}."""
    if left <= 1:
        return {"text": "{who} {bold}".replace("{who}", name), "bold": texts.t("review.soon")}
    return {"text": texts.t(key, item=name, reviews="{bold}"), "bold": reviews(left)}


def _listed(names):
    """"Settler", "Settler and Agriculture", "Settler, Library, Bank and 2 more"."""
    seen = []
    for n in names:
        if n not in seen:
            seen.append(n)
    names = [n if names.count(n) == 1 else texts.t("card.times", item=n, count=names.count(n)) for n in seen]
    if len(names) == 1:
        return names[0]
    if len(names) > NAMED:
        head, last = names[:NAMED], texts.t("card.more", count=len(names) - NAMED)
    else:
        head, last = names[:-1], names[-1]
    return texts.t("card.and", items=texts.comma().join(head), last=last)


def _coming(summary):
    """[(reviews it's sure to be done by, line)] for what's being built and researched, soonest first."""
    out = [(b["left"], b["name"], _timed("card.build", b["name"], b["left"]))
           for b in summary.get("builds") or [] if b.get("left") is not None]
    res = summary.get("research") or {}
    if res.get("left") is not None:
        out.append((res["left"] * RESEARCH_ROOM, res["name"], _timed("card.research", res["name"], res["left"])))
    return sorted(out, key=lambda x: x[0])


def _today(due, coming, reviewed):
    """What the cards still due today will finish, or None when that's nothing."""
    if due is None:
        return None
    if due <= 0:
        return {"text": "{bold}", "bold": texts.t("card.done")} if reviewed else None
    names = [name for left, name, _line in coming if left <= due]
    if not names:
        return None
    return {"text": "{bold} " + _listed(names),
            "bold": texts.t("card.today_one" if due == 1 else "card.today", count="{:,}".format(due))}


def card(status, summary, code=None, due=None):
    """What the home card shows (web/deck_preview.js). With no game on, it's the way in.
    `due` is how many cards Anki has left for today (None: not known)."""
    out = {"title": texts.t("review.title"), "side": "", "lines": [], "race": [], "open": texts.t("card.open")}
    if status == "lobby":
        out["lines"].append({"text": texts.t("card.waiting")})
        if code:
            out["lines"].append({"text": texts.t("card.code", code=code)})
        return out
    if not summary:
        out["lines"].append({"text": texts.t("card.start")})
        return dict(out, play=texts.t("card.play"))
    if summary.get("over"):
        out["lines"].append({"text": over_text(summary["over"])})
        out["open"] = texts.t("review.over_open")
        return out
    side = [texts.t("review.day", day=summary["day"], days=summary["days"]) if summary.get("days")
            else texts.t("review.day_open", day=summary["day"])]
    # What needs you first, then what today's cards will finish, then what's next.
    head = summary.get("headline") or {}
    if head.get("tone") in ("warn", "win"):
        out["lines"].append({"text": head["text"], "tone": head["tone"]})
    if (summary.get("research") or {}).get("none"):
        out["lines"].append({"text": texts.t("review.nothing_researching"), "tone": "warn"})
    coming = _coming(summary)
    today = _today(due, coming, summary.get("reviews"))
    if today:
        out["lines"].append(today)
    out["lines"] += [line for _left, _name, line in coming]
    out["lines"] = out["lines"][:2]
    race = summary.get("race") or {}
    mine, lead = race.get("mine"), race.get("leader")
    if mine:
        side.append(texts.t("card.mine", victory=victory(mine["kind"]), pct=mine["pct"]))
        out["race"].append({"pct": mine["pct"], "you": True})
        if lead:        # only what your buildings and techs let you see (hud.race)
            side.append(texts.t("card.theirs" if lead["kind"] == mine["kind"] else "card.theirs_other",
                                player=lead["name"], victory=victory(lead["kind"]), pct=lead["pct"]))
            out["race"].append({"pct": lead["pct"], "who": lead["name"]})
    out["side"] = " \u00b7 ".join(side)
    return out
