"""Review -> yield engine.

Pure functions, no anki/aqt imports, so this can be unit-tested headlessly and
re-used by the server for sanity checks.

Design notes
------------
* Every review earns production regardless of ease. Pressing "Again" honestly
  must never cost you resources, or the game teaches people to lie to Anki.
* Yields are normalized against the player's own frozen baseline, so a
  50-review/day collection and a 400-review/day collection both earn
  DAY_WORK_UNITS for a normal day's work.
* Food comes mostly from young cards, but mature reviews still trickle food
  (W_FOOD_MATURE) so a maintenance-only player is never hard-stuck at zero.
"""

# Importable both as an add-on package and standalone (headless tests).
try:
    from . import rules
except ImportError:
    import rules  # noqa: F401



# ---------------------------------------------------------------------------
# Pacing
# ---------------------------------------------------------------------------

def effective_baseline(baseline):
    return max(float(baseline or 0), float(rules.BASELINE_FLOOR))


def marginal_multiplier(reviews_done_today, baseline, over_target_bonus=0.0, full_pace=None):
    """Value multiplier for the *next* review of the day.

    Full value up to FULL_VALUE_PACE times your baseline (`full_pace` in 0.54+
    games: your usual day), then half, then a quarter past QUARTER_PACE.
    `over_target_bonus` (Aqueducts, Old Faithful) adds to every review past
    your baseline.
    """
    base = effective_baseline(baseline)
    ratio = (reviews_done_today + 1) / base
    mult = rules.DIMINISHING_TIERS[-1][1]
    for n, (threshold, tier) in enumerate(rules.DIMINISHING_TIERS):
        if n == 0 and full_pace is not None:
            threshold = full_pace           # where full value ends in this game
        if ratio <= threshold:
            mult = tier
            break
    if ratio > 1.0 and over_target_bonus:
        mult *= 1.0 + min(over_target_bonus, rules.OVER_TARGET_BONUS_CAP)
    return mult


def review_multiplier(reviews_done_today, baseline, effects):
    """marginal_multiplier with the bonus and full-value pace from `effects`
    (state.review_effects)."""
    effects = effects or {}
    return marginal_multiplier(reviews_done_today, baseline, effects.get("over_target_bonus", 0.0),
                               effects.get("full_pace"))


def pace(reviews_today, baseline):
    """Displayed 'you are at N x pace' figure, clamped for sanity."""
    base = effective_baseline(baseline)
    return min(reviews_today / base, rules.PACE_SOFT_CAP)


def unit_value(baseline):
    """Yield of one review at full multiplier, in day-work units."""
    return rules.DAY_WORK_UNITS / effective_baseline(baseline)


# ---------------------------------------------------------------------------
# Per-review yields
# ---------------------------------------------------------------------------

EMPTY = {"prod": 0.0, "food": 0.0, "science": 0.0, "gold": 0.0, "culture": 0.0}


def is_countable(rev_type, time_ms):
    """Only real study counts: learn (0), review (1), relearn (2).

    Everything at 3 and above is cramming, a manual reschedule or a set-due,
    none of which is studying. Spam-fast answers pay nothing either.
    """
    if rev_type is None or rev_type >= 3:
        return False
    if time_ms is not None and time_ms < rules.MIN_ANSWER_MS:
        return False
    return True


def review_yield(ivl_before, ivl_after, ease, time_ms, rev_type,
                 baseline, reviews_done_today, effects=None):
    """Yields for a single review. Returns a dict of resource -> float."""
    out = dict(EMPTY)
    if not is_countable(rev_type, time_ms):
        return out

    effects = effects or {}
    unit = unit_value(baseline)
    mult = review_multiplier(reviews_done_today, baseline, effects)
    scale = unit * mult * (1.0 + effects.get("review_mult", 0.0))    # Sanitation

    # Production: every honest review, any ease.
    out["prod"] = rules.W_PRODUCTION * scale * (1.0 + effects.get("prod_mult", 0.0))

    # Food: young cards feed growth; mature reviews still trickle.
    young = ivl_after is not None and ivl_after < rules.MATURE_IVL
    out["food"] = ((rules.W_FOOD_YOUNG if young else rules.W_FOOD_MATURE) * scale
                   * (1.0 + effects.get("food_mult", 0.0)))

    # Observatories and Hospitals: science on every review, right or wrong.
    if effects.get("science_per_review"):
        out["science"] += effects["science_per_review"] * scale

    # Science: only correct answers on cards that were already mature.
    # Negative intervals are learning steps measured in seconds, not days. abs()
    # used to turn a 10-minute step (-600) into "600 days", so every learning and
    # relearning review was scored as a mature card.
    was_mature = ivl_before is not None and ivl_before >= rules.MATURE_IVL
    if ease > 1:
        correct_bonus = effects.get("science_per_correct", 0.0)
        if was_mature:
            bonus = effects.get("science_per_mature", 0.0)
            out["science"] += (rules.W_SCIENCE_MATURE_CORRECT + correct_bonus + bonus) * scale
        else:
            # A young collection has no mature cards to draw on; without this the
            # tech tree is simply unreachable for a new user.
            out["science"] += (rules.W_SCIENCE_YOUNG_CORRECT + correct_bonus) * scale
        if rev_type == 2 and effects.get("science_per_relearn"):
            # Hospital (Recovery): a forgotten card won back is worth more.
            out["science"] += effects["science_per_relearn"] * scale

    # Missed cards paid gold before 0.56.21; gold now comes from land, Trade
    # goods and Mints only.
    return out


def add_yields(acc, delta):
    for k, v in delta.items():
        acc[k] = acc.get(k, 0.0) + v
    return acc


# ---------------------------------------------------------------------------
# Daily lump sums
# ---------------------------------------------------------------------------

def daily_yields(day_pace, streak_days, effects=None):
    """What a finished day of reviews is worth, worked out at rollover.

    Culture is awarded then. The gold here is the day's total, which is paid a
    share per review as you go (state.pay_stipend); rollover pays any remainder.

    `day_pace` is the finished day's reviews divided by the player's usual
    amount. Gold and culture scale with it up to 1.0, so a half day earns half
    and nobody needs to empty every deck to get paid. `streak_days` is the
    streak in this game (see state.update_streak), not the Anki streak, so a
    long-time user doesn't start ahead.
    """
    effects = effects or {}
    out = dict(EMPTY)

    share = max(0.0, min(float(day_pace or 0.0), 1.0))
    out["gold"] = (rules.GOLD_DAILY_STIPEND * share
                   * (1.0 + effects.get("gold_mult", 0.0)))
    out["culture"] = (rules.CULTURE_DAILY * share
                      + rules.CULTURE_PER_STREAK_DAY * min(int(streak_days or 0),
                                                           rules.CULTURE_STREAK_CAP))
    return out


def overnight_treasury(gold, limit, effects=None):
    """Settle the treasury overnight. Returns (gold kept, gold over the limit).

    Gold up to the limit stays; the rest is lost. A Bank removes the limit;
    Big Ben adds interest.
    """
    effects = effects or {}
    gold *= 1.0 + effects.get("gold_interest", 0.0)
    if effects.get("gold_no_decay") or gold <= limit:
        return gold, 0.0
    return limit, gold - limit


# ---------------------------------------------------------------------------
# Building effect aggregation
# ---------------------------------------------------------------------------

ADDITIVE = {"over_target_bonus", "prod_mult", "gold_mult", "science_per_mature", "science_per_correct",
            "science_per_relearn", "gold_interest", "free_eureka_techs",
            "lapse_to_eureka_per_day", "streak_insurance", "culture_rate",
            "settler_discount", "settler_growth_cut", "growth_food_cut", "claim_discount", "daily_renown", "streak_renown", "renown_mult", "works_discount",
            "mission_discount", "claim_radius_bonus", "treasury_bonus", "local_food_mult",
            "science_network", "science_daily", "library_science_mult", "free_eurekas", "review_mult", "move_speed", "builder_charges",
            "culture_to_prod", "envoy_charges", "envoy_renown", "culture_to_gold",
            "eureka_bonus",
            # from side techs
            "food_mult", "chop_bonus", "improvement_bonus", "scout_steps", "river_food", "unit_sight",
            # from natural wonders
            "daily_culture"}
MAX_OF = {"guard_radius", "stock_interest"}     # more Stock Exchanges: the limit grows, the rate does not
FLAGS = {"gold_no_decay", "spy_bureau_immune", "full_steps_new_units",
         "reveal_rivals", "reveal_frontier", "reveal_science", "reveal_renown",
         "reveal_land", "reveal_map", "scout_roads", "river_travel",
         "shared_trade_route", "heritage_sites", "improvement_upgrades"}


# The same sources always merge to the same totals, and the merge ran some
# 200,000 times a simulated game (a third of its time). Kept per exact list of
# sources (in order, so float sums come out identical); callers get a copy.
_EFFECTS_CACHE = {}
_EFFECTS_CACHE_MAX = 4096


def clear_effects_cache():
    """For anything that changes the rules' effects while running."""
    _EFFECTS_CACHE.clear()


def collect_effects(building_ids, wonder_ids=(), tech_ids=(), natural_ids=()):
    """Merge every owned building, wonder, researched tech and discovered natural
    wonder effect into one dict."""
    key = (tuple(building_ids), tuple(wonder_ids), tuple(tech_ids), tuple(natural_ids))
    hit = _EFFECTS_CACHE.get(key)
    if hit is None:
        if len(_EFFECTS_CACHE) >= _EFFECTS_CACHE_MAX:
            _EFFECTS_CACHE.clear()
        hit = _EFFECTS_CACHE[key] = _merge_effects(*key)
    return dict(hit)


def _merge_effects(building_ids, wonder_ids, tech_ids, natural_ids):
    effects = {}
    sources = [rules.BUILDINGS.get(b, {}).get("effect", {}) for b in building_ids]
    sources += [rules.WONDERS.get(w, {}).get("effect", {}) for w in wonder_ids]
    sources += [rules.TECHS.get(t, {}).get("effect", {}) for t in tech_ids]
    sources += [rules.NATURAL_WONDERS.get(n, {}).get("effect", {}) for n in natural_ids]
    for src in sources:
        for k, v in src.items():
            if k in FLAGS:
                effects[k] = effects.get(k, False) or bool(v)
            elif k in MAX_OF:
                effects[k] = max(effects.get(k, 0), v)
            else:
                effects[k] = effects.get(k, 0.0) + v
    return effects
