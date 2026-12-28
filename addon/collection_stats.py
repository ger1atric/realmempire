"""Reads the Anki collection to derive baselines and eureka triggers.

This is the only module that touches revlog directly. Everything it returns is
plain data, so yields.py stays pure and testable.
"""

# Importable both as an add-on package and standalone (headless tests).
try:
    from . import mapgen, rules
except ImportError:
    import mapgen  # noqa: F401
    import rules  # noqa: F401


import time

START_SIGHT = 3     # the ring around the capital every game starts with in view


def explored_count(game):
    """Tiles explored since the game began: the ring already in view around
    the starting capital doesn't count towards an exploring Eureka."""
    explored = set(game.get("explored") or [])
    start = game.get("start")
    if start:
        explored -= {mapgen.key(q, r) for q, r in mapgen.workable_tiles(start[0], start[1], START_SIGHT)}
    return len(explored)


def _pool_goal_met(eid, game, session, buildings):
    """Evaluate the per-tech alternative goals introduced in 0.24 games."""
    kind, value = rules.EUREKA_POOL_GOALS[eid]
    cities = game.get("cities") or []
    units = game.get("units") or []
    improvements = [rules.counts_as(i) for i in (game.get("improvements") or {}).values()]
    researched = (game.get("techs") or {}).get("researched") or []
    if kind == "pace":
        return game.get("reviews_today", 0) >= rules.eureka_target(game, eid)
    if kind == "accuracy_pace":
        needed = rules.eureka_target(game, eid)
        window = (session.get("retention_window") or [])[-needed:]
        return len(window) >= needed and sum(window) / float(needed) >= value[1]
    if kind == "improvement":
        item, count = value
        return improvements.count(item) >= count
    if kind == "improvements":
        return len(improvements) >= value
    if kind == "unit":
        item, count = value
        return sum(u.get("type") == item for u in units) >= count
    if kind == "units":
        return len(units) >= value
    if kind == "techs":
        return len(researched) >= value
    if kind == "city_pop":
        return any(c.get("pop", 0) >= value for c in cities)
    if kind == "cities":
        return len(cities) >= value
    if kind == "claims":
        return game.get("tiles_bought", 0) + game.get("free_claimed", 0) >= value
    if kind == "explored":
        return explored_count(game) >= value
    if kind == "resource":
        item, amount = value
        return (game.get("resources") or {}).get(item, 0) >= amount
    if kind == "today_resource":
        return (game.get("today") or {}).get(value[0], 0) >= rules.eureka_target(game, eid)
    if kind == "buildings":
        return len(buildings) >= value
    if kind == "building":
        item, count = value
        return buildings.count(item) >= count
    if kind == "building_all":
        return all(item in buildings for item in value)
    # 0.37 goals
    if kind == "run":
        return session.get("since_lapse", 0) >= value
    if kind == "streak":
        return int(game.get("streak") or 0) >= value
    if kind == "target_days":
        return len(game.get("target_met_days") or []) >= value
    if kind == "natural_wonders":
        return len(game.get("natural_wonders") or []) >= value
    if kind == "wonders":
        return len(set(game.get("wonders") or [])) >= value
    if kind == "chopped":
        return len(game.get("chopped") or []) >= value
    # 0.47 goals
    if kind == "pillaged":
        return int(game.get("pillages_done") or 0) >= value
    if kind == "fortified":
        return len(game.get("fortified") or []) >= value
    if kind == "treasury_full":
        limit = ((rules.TREASURY_BASE_PAR if game.get("prod_par")
                  else rules.TREASURY_BASE + rules.TREASURY_PER_CITY * len(cities))
                 + rules.BANK_TREASURY_BONUS * buildings.count("bank")
                 * (rules.BANK_TREASURY_MULT_PAR if game.get("prod_par") else 1.0))
        return (game.get("resources") or {}).get("gold", 0) >= limit - 0.5
    raise ValueError("Unknown Eureka goal kind: " + kind)


_COUNTABLE_TYPES = "(0, 1, 2)"   # learn, review, relearn -- never cram/manual


def _cutoff(col):
    """Seconds timestamp of the next day rollover."""
    try:
        return col.sched.day_cutoff
    except AttributeError:
        return int(time.time())


def daily_counts(col, days=rules.BASELINE_WINDOW_DAYS):
    """{days_ago: review_count} for the trailing window. 0 == today."""
    cutoff = _cutoff(col)
    start_ms = (cutoff - days * 86400) * 1000
    rows = col.db.all(
        f"""select cast((? - id/1000) / 86400 as int) as days_ago, count()
            from revlog
            where id > ? and type in {_COUNTABLE_TYPES} and time >= ?
            group by days_ago""",
        cutoff, start_ms, rules.MIN_ANSWER_MS,
    )
    return {int(d): int(n) for d, n in rows if d is not None and d >= 0}


def compute_baseline(col):
    """Median reviews on the days you studied in the last BASELINE_DAYS full days, floored.

    A median, so one huge catch-up day doesn't raise it. Days off are left out:
    counting them as zero would give someone who studies three days a week a
    near-floor target and huge earnings on the days they do study. It's frozen at
    join time by the caller, so it can't move during a game.
    """
    counts = daily_counts(col, days=rules.BASELINE_DAYS + 1)
    active = sorted(n for days_ago, n in counts.items() if 1 <= days_ago <= rules.BASELINE_DAYS and n > 0)
    if not active:
        return rules.BASELINE_FLOOR
    mid = len(active) // 2
    median = active[mid] if len(active) % 2 else (active[mid - 1] + active[mid]) / 2.0
    return max(int(round(median)), rules.BASELINE_FLOOR)


def reviews_today(col):
    return daily_counts(col, days=1).get(0, 0)


def streak_days(col):
    """Consecutive days with at least one review, ending today or yesterday."""
    counts = daily_counts(col)
    start = 0 if counts.get(0, 0) > 0 else 1
    streak = 0
    d = start
    while counts.get(d, 0) > 0:
        streak += 1
        d += 1
    return streak


def baseline_retention(col, window_days=rules.BASELINE_WINDOW_DAYS):
    """Pass rate on mature cards over the window, as a fraction.

    lastIvl is compared directly, not with abs(): negative values are learning
    steps in seconds and must not count as mature."""
    cutoff = _cutoff(col)
    start_ms = (cutoff - window_days * 86400) * 1000
    row = col.db.first(
        f"""select count(), sum(case when ease > 1 then 1 else 0 end)
            from revlog
            where id > ? and type in {_COUNTABLE_TYPES} and time >= ?
              and lastIvl >= ?""",
        start_ms, rules.MIN_ANSWER_MS, rules.MATURE_IVL,
    )
    total, passed = (row or (0, 0))
    if not total:
        return 0.0
    return (passed or 0) / float(total)


def due_counts(col):
    """(new, learn, review) due today across the whole collection.

    sched.counts() only covers the currently selected deck, which silently
    ignored every other deck the player has.
    """
    try:
        tree = col.sched.deck_due_tree()
        return tree.new_count, tree.learn_count, tree.review_count
    except Exception:
        return 0, 0, 0


def due_queue_cleared(col):
    """True when no due reviews are left anywhere. New cards don't count --
    they're optional, and counting them made this far harder with more decks."""
    _new, learn, review = due_counts(col)
    return learn + review == 0


def decks_touched_today(col):
    cutoff = _cutoff(col)
    start_ms = (cutoff - 86400) * 1000
    rows = col.db.list(
        f"""select distinct c.did from revlog r join cards c on c.id = r.cid
            where r.id > ? and r.type in {_COUNTABLE_TYPES}""",
        start_ms,
    )
    return len(rows or [])


def leech_count(col):
    try:
        return len(col.find_cards("tag:leech"))
    except Exception:
        return 0


def max_revlog_id(col):
    return int(col.db.scalar("select coalesce(max(id), 0) from revlog") or 0)


def reviews_since(col, after_ms, limit=50000):
    """Raw revlog rows after a timestamp, oldest first: (id, card id, ease, ivl,
    lastIvl, time, type).

    This is how reviews done on a phone or on AnkiWeb reach the game: they never
    fire a desktop hook, they just appear in the revlog once the collection syncs.
    The limit is only a safety net: it used to be 4000, and anyone doing more
    than ~2000 reviews a day had their newest reviews left uncounted.
    """
    return col.db.all(
        "select id, cid, ease, ivl, lastIvl, time, type from revlog"
        " where id > ? order by id limit ?",
        int(after_ms), int(limit),
    )


def day_key_for(cutoff, revlog_id):
    """Which Anki day a revlog entry belongs to, as that day's cutoff second."""
    days_ago = int((cutoff - revlog_id / 1000.0) // 86400)
    if days_ago < 0:
        days_ago = 0
    return cutoff - days_ago * 86400


def snapshot(col):
    """Everything the game needs in one pass, for the status bar and sync."""
    return {
        "baseline": compute_baseline(col),
        "reviews_today": reviews_today(col),
        "streak": streak_days(col),
        "retention": baseline_retention(col),
        "queue_cleared": due_queue_cleared(col),
        "decks_today": decks_touched_today(col),
        "leeches": leech_count(col),
        "taken_at": int(time.time()),
    }


# ---------------------------------------------------------------------------
# Eureka detection
# ---------------------------------------------------------------------------

def check_eurekas(col, session, game):
    """Return the set of eureka ids newly satisfied.

    `session` holds counters reset per study session; `game` is the player's
    saved game state (for things like cities founded).
    """
    got = set()
    have = set(game.get("eurekas", []))

    def fire(eid, cond):
        if eid not in have and cond:
            got.add(eid)

    revised = bool(game.get("tangible_eurekas"))
    challenging = bool(game.get("challenging_eurekas"))
    randomized = bool(game.get("random_eurekas"))
    cities = game.get("cities") or []
    buildings = [b for c in cities for b in (c.get("buildings") or [])]
    if revised:
        if not randomized:
            fire("reviews_today_10", session.get("reviews", 0) >= 10)
            fire("correct_today_15", session.get("correct_today", 0) >= 15)
        if challenging:
            fire("techs_researched_4", len((game.get("techs") or {}).get("researched") or []) >= 4)
            fire("target_days_2", len(game.get("target_met_days") or []) >= 2)
            fire("library_amphitheater_built", "library" in buildings and "amphitheater" in buildings)
            fire("reviews_150pct_day", game.get("reviews_today", 0) >=
                 rules.reviews_for_medicine_eureka(game.get("baseline", 1)))
            if randomized:
                fire("tiles_bought_5", game.get("tiles_bought", 0) >= 5)
                fire("reviews_150pct_day_calendar", game.get("reviews_today", 0) >=
                     rules.reviews_for_medicine_eureka(game.get("baseline", 1)))
                fire("philosophy_buildings_4", len(buildings) >= 4)
        else:
            fire("science_today_20", (game.get("today") or {}).get("science", 0) >= 20)
            fire("study_days_2", len(game.get("review_days") or []) >= 2)
            fire("study_days_3", len(game.get("review_days") or []) >= 3)
            fire("reviews_total_250", game.get("reviews_total", 0) >= 250)
    else:
        fire("reviews_session_50", session.get("reviews", 0) >= 50)
        fire("streak_7", streak_days(col) >= 7)
        fire("review_before_6am", time.localtime().tm_hour < 6 and session.get("reviews", 0) > 0)
        fire("leeches_rehabbed_5", session.get("leeches_rehabbed", 0) >= 5)
        fire("reviews_session_100", session.get("reviews", 0) >= 100)
        fire("library_built", "library" in buildings)
    fire("decks_touched_3", decks_touched_today(col) >= 3)
    fire("queue_cleared", due_queue_cleared(col))
    if randomized:
        fire("no_lapse_baseline", session.get("since_lapse", 0) >= max(1, game.get("baseline", 1)))
    else:
        fire("no_lapse_100", session.get("since_lapse", 0) >= 100)
    fire("settle_second_city", len(game.get("cities", [])) >= 2)
    fire("city_size_4", any(c.get("pop", 0) >= 4 for c in game.get("cities", [])))
    fire("explored_80", explored_count(game) >= 80)
    limit = (rules.TREASURY_BASE_PAR if game.get("prod_par")
             else rules.TREASURY_BASE + rules.TREASURY_PER_CITY * len(game.get("cities", [])))
    fire("treasury_full", game.get("resources", {}).get("gold", 0) >= limit - 0.5)

    gold = (game.get("resources") or {}).get("gold", 0)
    if revised:
        fire("monument_built", "monument" in buildings)
    fire("explored_60", explored_count(game) >= 60)
    fire("improvement_built", bool(game.get("improvements")))
    fire("chopped_forest", bool(game.get("chopped")))
    fire("walls_built", "walls" in buildings)
    fire("market_built", "market" in buildings)
    fire("buildings_4", len(buildings) >= 4)
    fire("three_cities", len(cities) >= 3)
    fire("gold_100", gold >= 100)
    fire("gold_300", gold >= 300)
    fire("culture_50", (game.get("resources") or {}).get("culture", 0) >= 50)
    for size in (3, 5, 8):
        fire("city_size_%d" % size, any(c.get("pop", 0) >= size for c in cities))
    fire("wonder_started", any(q.get("kind") == "wonder" for c in cities for q in c.get("queue") or []))
    fire("techs_researched_18", len((game.get("techs") or {}).get("researched") or []) >= 18)

    ret_n = session.get("retention_window", [])
    if randomized:
        window = max(1, int(game.get("baseline", 1)))
        fire("retention_90_baseline",
             len(ret_n) >= window and sum(ret_n[-window:]) / float(window) >= 0.90)
    else:
        fire("retention_90_200",
             len(ret_n) >= 200 and sum(ret_n[-200:]) / 200.0 >= 0.90)

    if not revised:
        # Retain the original weekday-history trigger only for older games.
        counts = daily_counts(col)
        if counts.get(0, 0) > 0:
            by_weekday = {}
            cutoff = _cutoff(col)
            for days_ago, n in counts.items():
                wd = time.localtime(cutoff - days_ago * 86400).tm_wday
                by_weekday.setdefault(wd, []).append(n)
            avgs = {wd: sum(v) / len(v) for wd, v in by_weekday.items() if v}
            if len(avgs) >= 5:
                today_wd = time.localtime(cutoff).tm_wday
                ranked = sorted(avgs, key=lambda w: avgs[w])
                fire("study_off_day", today_wd in ranked[:max(1, len(ranked) // 3)])

    # Do not grant an unselected pool option, or show a blank-tech popup for it.
    active = {rules.eureka_id(game, tid) for tid in rules.TECHS}
    if game.get("full_eureka_pools") or game.get("tiered_eurekas"):
        for eid in active & rules.EUREKA_POOL_GOALS.keys():
            fire(eid, _pool_goal_met(eid, game, session, buildings))
    return got & active
