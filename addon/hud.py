"""The small Realm Empires readout on Anki's review screen.

Pure game logic, no Anki: summary() turns the save into the few numbers worth
glancing at between cards. The page side is web/review_hud.js.

Production per review doesn't depend on the answer, only on how many reviews
you've already done today, and worked tiles pay on a fixed beat of reviews, so
"Library in 23 reviews" is exact (overnight production can only make it sooner). Science does depend on answers, so its
count is an estimate: measured from today once there's enough of today to
measure, otherwise from the last day you finished.

Everything here is quoted in reviews, however far off it is. A percentage
answers a question nobody asks mid-session; a card count is the same unit as
the thing you're about to do.
"""
import math

try:
    from . import rules, state, texts, yields
except ImportError:
    import rules, state, texts, yields  # noqa: F401,E401

MIN_REVIEWS_FOR_SCIENCE = 15   # enough of today to measure a science rate from
# What to assume about answers on the first reviews of a brand new game, when
# there's neither a measured rate today nor a finished day to borrow one from.
ASSUMED_CORRECT = 0.9
ASSUMED_MATURE = 0.7
# Food counts a forgotten card as young (it's back to a short interval), so
# about 37% of an ordinary day's reviews pay young-card food.
ASSUMED_YOUNG_FOOD = 0.37


def _scale(empire, i, effects):
    """Yield scale of the i-th review of the day (see yields.review_yield)."""
    return yields.unit_value(empire["baseline"]) * yields.review_multiplier(
        i, empire["baseline"], effects)


def _plateau_at(empire, effects):
    """Review number from which every further review of the day is worth the
    same: QUARTER_PACE times your usual day (0.56.18; before, the end of full pay)."""
    return int(math.ceil(max(state.full_pace(empire), rules.QUARTER_PACE)
                         * yields.effective_baseline(empire["baseline"])))


def _reviews_for(amount_needed, per_scale, empire, effects):
    """Reviews from now until `per_scale` x scale adds up to amount_needed, or None.

    Counts review by review while the marginal multiplier is still stepping
    down, then finishes with arithmetic: past the last diminishing tier every
    review is worth the same, so a far-off target needs no loop at all.
    """
    if amount_needed <= 0:
        return 0
    if per_scale <= 0:
        return None
    i = empire.get("reviews_today", 0)
    stop = _plateau_at(empire, effects)
    got, n = 0.0, 0
    while got < amount_needed - 1e-9 and i < stop:
        got += per_scale * _scale(empire, i, effects)
        i += 1
        n += 1
    if got < amount_needed - 1e-9:
        step = per_scale * _scale(empire, stop, effects)
        if step <= 0:
            return None
        n += int(math.ceil((amount_needed - got) / step - 1e-9))
    return n


def _science_rate(empire, effects, right_mature, right_young, relearn_right):
    """Science per unit of review scale for answers in these shares (of all
    counted reviews), with today's buildings and wonders (yields.review_yield)."""
    per_correct = effects.get("science_per_correct", 0.0)
    mature = (rules.W_SCIENCE_MATURE_CORRECT + per_correct
              + effects.get("science_per_mature", 0.0))
    young = rules.W_SCIENCE_YOUNG_CORRECT + per_correct
    rate = (right_mature * mature + right_young * young + relearn_right * effects.get("science_per_relearn", 0.0)
            + effects.get("science_per_review", 0.0))
    # The Great Library's daily share works out to a flat addition per scale
    # while you're still inside your usual day (see state.add_daily_science).
    if empire.get("reviews_today", 0) < max(1, empire.get("baseline") or 1):
        rate += effects.get("science_daily", 0.0) / rules.DAY_WORK_UNITS
    return rate * state.science_speed(empire)


def _nominal_science_per_scale(empire, effects):
    """Science per unit of review scale, assuming an ordinary day's answers."""
    return _science_rate(empire, effects, ASSUMED_CORRECT * ASSUMED_MATURE,
                         ASSUMED_CORRECT * (1 - ASSUMED_MATURE), 0.0)


def science_per_scale(empire, effects):
    """Science per unit of review scale from how you answer (today's mix once
    there's enough of it, else your last full day's, else an ordinary day's),
    with the buildings you have now. Only reviews count: science from
    Scholarships or a village isn't part of the forecast."""
    mix = state.answer_mix(empire, MIN_REVIEWS_FOR_SCIENCE)
    if not mix or not mix.get("n"):
        return _nominal_science_per_scale(empire, effects)
    n = float(mix["n"])
    return _science_rate(empire, effects, mix.get("right_mature", 0) / n,
                         mix.get("right_young", 0) / n, mix.get("relearn_right", 0) / n)


def _food_per_scale(empire, effects, nominal=False):
    """Food per unit of review scale: measured from today once there's enough of
    it, else (or when `nominal`) what an ordinary mix of young and mature cards pays."""
    done = empire.get("reviews_today", 0)
    if done >= MIN_REVIEWS_FOR_SCIENCE and not nominal:
        scale = sum(yields.unit_value(empire["baseline"])
                    * yields.review_multiplier(i, empire["baseline"], effects) for i in range(done))
        got = (empire.get("today") or {}).get("food", 0.0)
        if scale > 0 and got > 0:
            return got / scale
    return ((ASSUMED_YOUNG_FOOD * rules.W_FOOD_YOUNG + (1 - ASSUMED_YOUNG_FOOD) * rules.W_FOOD_MATURE)
            * (1.0 + effects.get("review_mult", 0.0)) * (1.0 + effects.get("food_mult", 0.0)))


def _science_to_next(empire):
    """Science until the tech being researched is done, or None."""
    tech = empire.get("techs") or {}
    tid = tech.get("current")
    if not tid:
        return None
    cost = state.current_tech_cost(empire, tid)
    return max(0.0, cost - tech.get("progress", 0.0))


FORECAST_HORIZON = 4000   # reviews the build forecast steps through before estimating the rest


def _build_forecast(empire, world, effects, whole=False):
    """{city id: reviews until its current item is done (or None)}. `whole`
    follows each city's list down instead: {(city id, place): reviews}.

    Plays the coming reviews the way the game pays them, on copies of the
    cities: each city's share of every review (Workshops, Machinery and
    Sanitation included), its worked tiles handing over their yield every
    MOVE_TICK_FRACTION of your usual reviews, and citizens born on the way,
    who work another tile and shift the share between cities. Food per review
    assumes an ordinary mix of young and mature cards. Overnight production
    isn't counted; it can only make an item sooner.
    """
    cities = [dict(c, worked=list(c.get("worked") or [])) for c in empire.get("cities") or []]
    by_card = state.tiles_by_card(empire)
    need = {}
    for c in cities:
        owed = -c.get("prod_stored", 0.0)
        for place, item in enumerate(c.get("queue") or []):
            if whole:
                spec = state._table(item["kind"]).get(item["id"]) or {}
                if spec.get("converts") or (spec.get("victory") and state.science_trial(empire)):
                    break           # never finishes on production, so nothing behind it moves
            elif place or item["kind"] == "project":
                break
            owed += (state.queued_item_cost(empire, item) or 0) - item.get("progress", 0.0)
            need[(c["id"], place) if whole else c["id"]] = owed
    # Tiles pay whole points (state._whole): the fraction the city holds counts,
    # and a point is paid once half of it is in.
    held = {c["id"]: (c.get("tile_carry") or {}).get("prod", 0.0) + 0.5 if by_card else 0.0 for c in cities}
    left = {k: 0 for k, n in need.items() if n <= 1e-6}
    if not cities or len(left) == len(need):
        return left
    unit = yields.unit_value(empire["baseline"])
    got = held
    food = {c["id"]: c.get("food_stored", 0.0) + ((c.get("tile_carry") or {}).get("food", 0.0) + 0.5
                                                  if by_card else 0.0) for c in cities}
    # Research runs alongside on a copy, through the game's own apply_science, so
    # techs finishing on the way count (Machinery adds production), and so does the cheapest tech it moves on to.
    researching = not (empire.get("science_focus") == "trial" and state.science_trial(empire))
    tech = empire.get("techs") or {}
    e = dict(empire, techs=dict(tech, researched=list(tech.get("researched") or []),
                                banked=dict(tech.get("banked") or {})),
             resources=dict(empire.get("resources") or {}, science=0.0),
             trial=dict(empire["trial"]) if isinstance(empire.get("trial"), dict) else None,      # the list may move on to a phase
             popups=list(empire.get("popups") or []))
    science_rate = science_per_scale(empire, effects) + _tile_science_rate(empire, world, effects)
    science = 0.0
    science_need = _science_to_next(e)

    def refresh():
        return (state.review_shares(e, world, cities),
                [state.tile_tick_yields(e, world, c) if world else {"food": 0.0, "prod": 0.0}
                 for c in cities],
                [state.city_production_multiplier(c) for c in cities])

    def rates():
        review_mult = 1.0 + effects.get("review_mult", 0.0)
        return (rules.W_PRODUCTION * review_mult * (1.0 + effects.get("prod_mult", 0.0)),
                _food_per_scale(e, effects), effects.get("over_target_bonus", 0.0),
                state.tile_tick_size(e), state.tile_max_ticks(e))
    shares, tiles, local = refresh()
    # With nothing but whole points coming in, half a point owed takes a whole one.
    lumps = by_card and not any(shares[0])
    if lumps:
        need = {k: math.ceil(v - 1e-6) for k, v in need.items()}
    prod_scale, food_scale, bonus, size, last_tick = rates()
    flat_tick = state.quarter_ticks()        # from here every payout is a quarter

    ticks_done = state.tile_ticks_paid(empire)
    paid = empire.get("tile_paid_today", float(empire.get("move_ticks_today", 0)))
    i = start = empire.get("reviews_today", 0)
    # Tile payouts reached so far (see state.grant_move_ticks): later reviews add
    # at today's pace (before 0.51 The Wheel sped tiles up too).
    progress = i / size if state.wheel_steps(empire) else empire.get("move_progress", i / size)
    plateau = max(_plateau_at(empire, effects), int(math.ceil(flat_tick * size)))
    n = 0
    while len(left) < len(need) and n < FORECAST_HORIZON and i < plateau + FORECAST_HORIZON:
        if researching and science_need is not None:
            science += science_rate * _scale(e, i, effects)
            if science >= science_need:
                state.apply_science(e, science)
                science = e["resources"]["science"] = 0.0
                science_need = _science_to_next(e)
                effects = state.review_effects(e, world)
                progress, start = progress + (i - start) / size, i    # a new pace counts from here
                prod_scale, food_scale, bonus, size, last_tick = rates()
                plateau = max(_plateau_at(e, effects), int(math.ceil(flat_tick * size)))
                shares, tiles, local = refresh()
        mult = yields.review_multiplier(i, empire["baseline"], effects) * unit
        i += 1
        n += 1
        for k, c in enumerate(cities):
            got[c["id"]] += prod_scale * mult * shares[0][k] * local[k]
            food[c["id"]] += food_scale * mult * shares[1][k]
        if by_card:
            reached = min(progress + (i - start) / size, float(last_tick))
            pay, pay_prod = state.tile_shares(e, paid, reached) if reached > paid else (0.0, 0.0)
            paid = max(paid, reached)
            for k, c in enumerate(cities):
                got[c["id"]] += tiles[k]["prod"] * pay_prod
                food[c["id"]] += tiles[k]["food"] * pay
        ticks = min(int(i / size + 1e-9), last_tick)
        while not by_card and ticks_done < ticks:
            pay = state.tile_tick_share(ticks_done, state.half_full_ticks(e))
            for k, c in enumerate(cities):
                got[c["id"]] += tiles[k]["prod"] * pay
                food[c["id"]] += tiles[k]["food"] * pay
            ticks_done += 1
        grew = False
        for c in cities:
            while food[c["id"]] >= state.food_to_grow(c["pop"], e):
                food[c["id"]] -= state.food_to_grow(c["pop"], e)
                c["pop"] += 1
                state.reassign_worked(e, world, c)
                grew = True
        if grew:
            shares, tiles, local = refresh()
        for k, needed in need.items():
            if k not in left and got[k[0] if whole else k] >= needed - 1e-9:
                left[k] = n
    if len(left) < len(need) and i >= plateau:
        # Far off: past QUARTER_PACE every review and every tile payout pays a
        # quarter, so finish with arithmetic (ignoring any further growth).
        mult = yields.review_multiplier(i, empire["baseline"], effects) * unit
        for k, c in enumerate(cities):
            step = (prod_scale * mult * shares[0][k] * local[k]
                    + tiles[k]["prod"] * rules.QUARTER_SHARE / size)
            for at, needed in need.items():
                if at not in left and step > 0 and (at[0] if whole else at) == c["id"]:
                    left[at] = n + int(math.ceil((needed - got[c["id"]]) / step - 1e-9))
    return left


def queue_left(empire, world):
    """{city id: [reviews until each thing on its list is done, None if it never is]}"""
    if not any(c.get("queue") for c in empire.get("cities") or []):
        return {}
    forecast = _build_forecast(empire, world, state.review_effects(empire, world), whole=True)
    return {c["id"]: [None if left is None else max(1, left) for left in
                      (forecast.get((c["id"], i)) for i in range(len(c.get("queue") or [])))]
            for c in empire["cities"]}


def builds(empire, world):
    """What each city is making, soonest first."""
    cities = empire.get("cities") or []
    if not cities:
        return []
    forecast = _build_forecast(empire, world, state.review_effects(empire, world))
    out = []
    for c in cities:
        head = (c.get("queue") or [None])[0]
        if head is None:
            out.append({"city": c["name"], "cityId": c["id"], "name": None, "idle": True})
            continue
        if head["kind"] == "project":
            continue
        spec = state._table(head["kind"]).get(head["id"], {})
        left = forecast.get(c["id"])
        if left is not None:
            left = max(1, left)     # it finishes during a review, so at least the next one
        out.append({"city": c["name"], "cityId": c["id"], "name": spec.get("name", head["id"]),
                    "kind": head["kind"], "left": left})
    return sorted(out, key=lambda b: (not b.get("idle"), b.get("left") is None, b.get("left") or 0))


def _tile_science_rate(empire, world, effects):
    """Science the worked tiles pay (0.64+: beside some natural wonders), as an
    amount per unit of review scale, to add to science_per_scale."""
    if not world or not (empire.get("wonder_land") or state.trial_unlocks(empire)):
        return 0.0
    tick = sum(state.tile_tick_yields(empire, world, c).get("science", 0.0) for c in empire.get("cities") or [])
    scale = _scale(empire, 0, effects)
    return tick / float(state.tile_tick_size(empire)) / scale if tick and scale > 0 else 0.0


def research(empire, world=None):
    # Research pointed at the victory project reports the project, not the tech
    # behind it: the project is where the science is actually going.
    if empire.get("science_focus") == "trial" and state.science_trial(empire):
        _city, entry = state.victory_project_entry(empire)
        if entry is not None:
            cost = state.queued_item_cost(empire, entry) or 0
            effects = state.empire_effects(empire)
            left = _reviews_for(cost - entry.get("progress", 0.0),
                                science_per_scale(empire, effects) + _tile_science_rate(empire, world, effects),
                                empire, effects)
            return {"name": state.trial_name(empire),
                    "left": max(1, left) if left is not None else None}
    tech = empire.get("techs") or {}
    tid = tech.get("current")
    if not tid:
        # Nothing picked (science is being saved): the readout says so in blue.
        return {"none": True} if state.available_techs(empire) else None
    spec = rules.TECHS[tid]
    cost = state.current_tech_cost(empire, tid)
    progress = tech.get("progress", 0.0)
    out = {"name": spec["name"], "left": None}
    effects = state.empire_effects(empire)
    left = _reviews_for(cost - progress, science_per_scale(empire, effects)
                        + _tile_science_rate(empire, world, effects), empire, effects)
    out["left"] = max(1, left) if left is not None else None
    eid = rules.eureka_id(empire, tid)
    if eid:             # what makes it cheaper, or that you already have
        target = rules.eureka_target(empire, eid)
        out["insight"] = {"found": eid in (empire.get("eurekas") or []),
                          "text": texts.t("eureka." + eid, **({"target": target} if target is not None else {}))}
    return out


def units(empire, world):
    out = []
    for u in empire.get("units") or []:
        if not u.get("goal") or u.get("auto"):
            continue
        left = state.reviews_until_arrival(empire, world, u)
        if left is not None:
            out.append({"name": state.item_name(empire, "unit", u["type"]), "left": left})
    return sorted(out, key=lambda x: x["left"])[:3]


IDLE_KINDS = ("settler", "builder", "scout", "spy")       # the ones with a job to do; guards may stand


def idle_units(empire, staying=None):
    """Units with a job to do that are going nowhere and weren't told to stay (the
    game page's unitWaits): [{"name", "id", "count"}], one for each kind."""
    out = {}
    for u in empire.get("units") or []:
        kind = u.get("type")
        if (kind not in IDLE_KINDS or u.get("goal") or u.get("auto") or u.get("mission")
                or (kind == "spy" and not state.spy_missions(empire))
                or (staying or {}).get(u["id"]) == state.mapgen.key(u["q"], u["r"])):
            continue
        row = out.setdefault(kind, {"name": state.item_name(empire, "unit", kind), "id": u["id"], "count": 0})
        row["count"] += 1
    return [out[k] for k in IDLE_KINDS if k in out]


def land(empire, world, land_target):
    up = state.upkeep_status(empire, world, land_target)
    if not up:
        return None
    return {"tiles": up["land"], "short": max(0, up["needReviews"] - up["reviews"]),
            "goldShort": max(0, int(round(up["fee"] - up["gold"])))}


def race(rows, empire):
    """Your closest victory plus only rival progress unlocked by intel buildings."""
    def best(r, kinds=None):
        v = r.get("victories") or {}
        if kinds is not None:
            v = {kind: value for kind, value in v.items() if kind in kinds}
        if not v:
            return None
        kind = max(v, key=v.get)
        return {"kind": kind, "pct": int(round(100 * v[kind]))}
    me = next((r for r in rows if r.get("you")), None)
    others = [r for r in rows if not r.get("you")]
    if not me:
        return None
    out = {"mine": best(me), "rank": me.get("rank"), "players": len(rows)}
    built = set(state.all_buildings(empire))
    visible = {kind for kind, building in {
        "science": "observatory", "renown": "consulate", "frontier": "watchtower",
    }.items() if building in built}
    # Some techs show rivals' land without a Watchtower (as the Race tab counts it).
    effects = state.empire_effects(empire)
    if effects.get("reveal_land") or effects.get("reveal_map"):
        visible.add("frontier")
    # Legacy Wonder Victory was never hidden behind an intelligence building.
    if any("wonders" in (r.get("victories") or {}) for r in rows):
        visible.add("wonders")
    candidates = [(best(r, visible), r) for r in others]
    candidates = [(progress, r) for progress, r in candidates if progress]
    if candidates:
        progress, lead = max(candidates, key=lambda item: item[0]["pct"])
        out["leader"] = dict(progress, name=lead.get("name") or texts.x("Player"))
    return out


SOON = 1        # an estimate this short only means "soon": a missed card pays no science, so it can wait at 1


def _reviews_text(n):
    """"12 reviews" / "1 review", the same wording the panel uses."""
    return texts.t("review.one_review" if n == 1 else "review.reviews", count="{:,}".format(n))


NEAR_WIN = 0.85     # 0.56.11: past this share of a victory, the headline is what's left to win


def _share_now(pt, key):
    """The share of full pay `key` is paid at now, from per_tick's tags."""
    if key not in (pt.get("half") or ()):
        return 1.0
    return rules.QUARTER_SHARE if pt.get("quarter") else rules.TILE_YIELD_OVER_TARGET_SHARE


def _reviews_until(empire, amount, per_payout, cards, share_now=1.0, today_only=False):
    """Reviews until tile and Works income of `per_payout` a payout (every
    `cards` reviews, as per_tick reports it now, at `share_now` of full pay)
    adds up to `amount`. Counted a card at a time, as by-card games pay it (in
    lumps each payout before 0.40): the full rate up to your usual day (twice
    it before 0.54), half after, a quarter past QUARTER_PACE times it.
    `today_only` is kept for callers; everything is reachable today now that
    payouts never stop. None if it can't be reached."""
    if amount <= 0:
        return 0
    if share_now is True:
        share_now = rules.TILE_YIELD_OVER_TARGET_SHARE      # older callers passed "halved now"
    if not per_payout or per_payout <= 0 or not cards or not share_now:
        return None
    base = max(1, int(empire.get("baseline") or 1))
    full_until = base * (1.0 if state.half_past_day(empire) else rules.FULL_VALUE_PACE)
    quarter_from = base * rules.QUARTER_PACE
    full = per_payout / float(share_now) / float(cards)                         # a card's worth at the full rate
    by_card = state.tiles_by_card(empire)
    i, n, got = int(empire.get("reviews_today", 0)), 0, 0.0
    while got < amount - 1e-9:
        i += 1
        n += 1
        rate = full * (1.0 if i <= full_until else
                       rules.TILE_YIELD_OVER_TARGET_SHARE if i <= quarter_from else rules.QUARTER_SHARE)
        if by_card:
            got += rate
        elif i % int(cards) == 0:
            got += rate * cards
        if n > 60 * base:
            return None
    return n


def _carried(empire, own_key, city_key):
    """The fraction of a point already earned but not yet paid: by-card games pay
    in whole units and keep the rest (state._whole), on the empire (Works'
    renown, interest) and on each city (tile yields). Counting it lets a
    countdown move on every card instead of every few."""
    total = float(((empire.get("tile_carry") or {}).get(own_key) or 0.0)) if own_key else 0.0
    if city_key:
        total += sum(float(((c.get("tile_carry") or {}).get(city_key) or 0.0)) for c in empire.get("cities") or [])
    return total


def _science_left(empire):
    """Science still to research for the Science Victory: every tech left on the
    way to its final tech, then the Trial where it is researched (science_trial)."""
    tech = empire.get("techs") or {}
    banked = tech.get("banked") or {}
    left = 0.0
    for t in state.tech_path(empire, rules.SCIENCE_FINAL_TECH):
        paid = tech.get("progress", 0.0) if t == tech.get("current") else banked.get(t, 0.0)
        left += max(0.0, state.current_tech_cost(empire, t) - float(paid or 0.0))
    if state.trial_unlocks(empire) and not empire.get("mission_complete"):
        left += sum(state.trial_phase_cost(empire, n) for n in range(state.trial_done(empire) + 1, rules.TRIAL_PHASES + 1))
        left = max(0.0, left - float((empire.get("trial") or {}).get("progress") or 0.0))
    elif state.science_trial(empire) and not empire.get("mission_complete"):
        entry = state.trial_entry(empire)
        cost = (state.queued_item_cost(empire, entry) if entry else
                state.item_cost(empire, "project", rules.SCIENCE_PROJECT)) or 0.0
        left += max(0.0, cost - float((entry or {}).get("progress") or 0.0))
    return left


def near_win(empire, world, rows, targets, land_target, per_tick_out):
    """What's left of your closest victory once it is NEAR_WIN done, else None:
    {"kind", "text"}, counted in reviews where it can be. Frontier at its target
    counts what tonight's upkeep still needs: its reviews, and the reviews that
    earn the gold it costs."""
    me = next((r for r in rows or () if r.get("you")), None)
    v = (me or {}).get("victories") or {}
    if not v:
        return None
    kind = max(v, key=v.get)
    if v[kind] < NEAR_WIN:
        return None
    targets = targets or {}
    pt = per_tick_out or {}
    cards = pt.get("cards") or 0
    if kind == "renown" and targets.get("renown"):
        left = max(0, int(math.ceil(targets["renown"] - float(empire.get("renown") or 0.0))))
        exact = targets["renown"] - float(empire.get("renown") or 0.0) - _carried(empire, "works_renown", "renown")
        n = _reviews_until(empire, exact, pt.get("renown"), cards, _share_now(pt, "renown"))
        if n:
            return {"kind": kind, "text": texts.t("review.head_win_in", victory=texts.t("review.win_renown"),
                                                  reviews=_reviews_text(n))}
        return {"kind": kind, "text": texts.t("review.head_win_renown", renown=left)}
    if kind == "frontier" and land_target:
        up = state.upkeep_status(empire, world, land_target)
        if not up:
            return None
        gold_land = state.gold_land(empire)
        if up["land"] < land_target:
            tiles = land_target - up["land"]
            bought = int(empire.get("tiles_bought", 0))
            cost = sum(state.claim_cost(dict(empire, tiles_bought=bought + i)) for i in range(tiles))
            have = float((empire.get("resources") or {}).get("gold" if gold_land else "culture", 0.0))
            res = "gold" if gold_land else "culture"
            have += _carried(empire, "interest" if gold_land else None, res)
            n = _reviews_until(empire, cost - have, pt.get(res), cards, _share_now(pt, res))
            if n is not None:
                return {"kind": kind, "text": texts.t("review.head_win_land_in", tiles=tiles,
                                                      reviews=_reviews_text(max(n, 1)) if n else texts.t("review.now"))}
            return {"kind": kind, "text": texts.t("review.head_win_land", tiles=tiles)}
        upkeep = max(0, up["needReviews"] - up["reviews"])
        gold = max(0.0, up["fee"] - up["gold"])
        earn = (_reviews_until(empire, gold - _carried(empire, "interest", "gold"), pt.get("gold"), cards,
                               _share_now(pt, "gold"), today_only=True) if gold > 0 else 0)
        if not upkeep and not gold:
            return {"kind": kind, "text": texts.t("review.head_win_land_ready")}
        if earn is None:      # no gold coming in from reviews: say what's missing
            return {"kind": kind, "text": texts.t("review.head_win_land_hold",
                                                  needs=texts.comma().join(([_reviews_text(upkeep)] if upkeep else [])
                                                                  + [texts.t("review.gold", gold=int(round(gold)))]))}
        return {"kind": kind, "text": texts.t("review.head_win_tonight", reviews=_reviews_text(max(upkeep, earn)))}
    if kind == "science":
        effects = state.empire_effects(empire)
        n = _reviews_for(_science_left(empire), science_per_scale(empire, effects), empire, effects)
        if n and n <= SOON:
            return {"kind": kind, "text": texts.t("review.head_win_soon", victory=texts.t("review.win_science"))}
        if n:
            return {"kind": kind, "text": texts.t("review.head_win_in", victory=texts.t("review.win_science"),
                                                  reviews=_reviews_text(n))}
        return {"kind": kind, "text": texts.t("review.head_win_science", pct=int(round(100 * v[kind])))}
    return None


def headline(s):
    """The one line the collapsed readout shows."""
    win = s.get("win")
    if win:
        return {"text": win["text"], "tone": "win",
                "focus": {"kind": "research"} if win["kind"] == "science" else None}
    ld = s.get("land")
    if ld and ld["short"] > 0:
        return {"text": texts.t("review.head_land", reviews=ld["short"]), "tone": "warn"}
    idle = [b for b in s["builds"] if b.get("idle")]
    if idle:
        return {"text": texts.t("review.head_idle", city=idle[0]["city"]), "tone": "warn",
                "focus": {"kind": "city", "id": idle[0].get("cityId")}}
    waiting = s.get("idleUnits") or []
    if waiting and not (s.get("research") or {}).get("none"):        # choosing research comes first
        n = sum(u["count"] for u in waiting)
        first = waiting[0]
        return {"text": texts.t("review.head_unit", unit=first["name"]) if n == 1 else
                texts.t("review.head_units", count=n), "tone": "warn",
                "focus": {"kind": "unit", "id": first["id"]}}
    soon = [b for b in s["builds"] if b.get("left") is not None]
    if soon:
        b = soon[0]
        return {"text": texts.t("review.head_soon", item=b["name"]) if b["left"] <= SOON else
                texts.t("review.head_build", item=b["name"],
                                reviews=_reviews_text(b["left"])), "tone": "",
                "focus": {"kind": "city", "id": b.get("cityId")}}
    r = s.get("research")
    if r and r.get("name") and r.get("left") is not None:
        return {"text": texts.t("review.head_soon", item=r["name"]) if r["left"] <= SOON else
                texts.t("review.head_research", tech=r["name"],
                                reviews=_reviews_text(r["left"])), "tone": "", "focus": {"kind": "research"}}
    if not s["days"]:                     # 0.55.4+ games have no last day
        return {"text": texts.t("review.head_day_open", day=s["day"]), "tone": ""}
    return {"text": texts.t("review.head_day", day=s["day"], days=s["days"]), "tone": ""}


def _tick_scale(empire, effects):
    """(cards in the next tick, their summed review scale at today's pace)."""
    cards = max(1, int(round(state.tile_tick_size(empire))))
    done = empire.get("reviews_today", 0)
    scale = sum(_scale(empire, i, effects) for i in range(done, done + cards))
    return cards, scale * (1.0 + effects.get("review_mult", 0.0))


DISTRICT_KINDS = ("food", "prod", "gold", "science", "culture")


def district_yields(empire, world):
    """{tile key: {food, prod, gold, science, culture}} what each of your
    buildings and wonders adds to the next payout (every MOVE_TICK_FRACTION of
    your reviews): the next payout as it is, less the same payout without it.
    One rule for every building and every game: a Granary's food, a Market's
    gold, a Library's science, a Monument's culture, a wonder's bonus. Buildings
    that don't touch these (a Watchtower, a Survey Office) aren't listed."""
    cities = empire.get("cities") or []
    if not world or not cities:
        return {}
    # Science by the rules (an ordinary day's answers), not today's measured
    # rate: that's what you already earned, so it can't tell with from without.
    base = per_tick_raw(empire, world, nominal=True)
    out = {}
    # Shown per 10% of your reviews, like every other tile number. In games
    # before 0.51 The Wheel makes payouts come more often (state.tile_tick_size),
    # so a payout there is a shorter stretch of reviews.
    per_tenth = _per_tenth(empire)

    def without(k, kind, iid):
        e = dict(empire)
        if kind == "building":
            owners = [c for c in cities if iid in (c.get("buildings") or [])]
            if not owners:
                return None
            q, r = state.mapgen.unkey(k)
            own = min(owners, key=lambda c: state.mapgen.distance((q, r), (c["q"], c["r"])))
            e["cities"] = [dict(c, buildings=[b for b in c["buildings"]]) if c is own else c for c in cities]
            target = next(c for c in e["cities"] if c["id"] == own["id"])
            target["buildings"].remove(iid)
            e["building_tiles"] = {kk: v for kk, v in (empire.get("building_tiles") or {}).items() if kk != k}
        else:
            wonders = list(empire.get("wonders") or [])
            if iid not in wonders:
                return None
            wonders.remove(iid)
            e["wonders"] = wonders
        return per_tick_raw(e, world, nominal=True)

    for table, kind in (((empire.get("building_tiles") or {}), "building"), ((empire.get("wonder_tiles") or {}), "wonder")):
        for k, iid in table.items():
            alt = without(k, kind, iid)
            if alt is None:
                continue
            diff = {r: round((base[r] - alt[r]) * per_tenth, 1) for r in DISTRICT_KINDS}
            diff = {r: v for r, v in diff.items() if abs(v) >= 0.1}
            if diff:
                out[k] = diff
    return out


def city_science(empire, world, city, base=None):
    """Science this city's own buildings (a Library, an Observatory...) add to
    the next payout: the next payout as it is, less the same without them.
    `base` is per_tick_raw(empire, world, nominal=True), if you have it."""
    mine = [b for b in city.get("buildings") or []
            if b in rules.CITY_SCIENCE_BUILDINGS
            or any("science" in k for k in (rules.BUILDINGS.get(b, {}).get("effect") or {}))]
    if not world or not mine:
        return 0.0
    base = base or per_tick_raw(empire, world, nominal=True)
    e = dict(empire)
    e["cities"] = [dict(c, buildings=[b for b in c.get("buildings") or [] if b not in mine])
                   if c is city else c for c in empire.get("cities") or []]
    return max(0.0, base["science"] - per_tick_raw(e, world, nominal=True)["science"])


def _per_tenth(empire):
    """Payouts to one tenth of your usual reviews: 1, or more in games before
    0.51 where The Wheel makes payouts come more often."""
    size = state.tile_tick_size(empire)
    return (yields.effective_baseline(empire["baseline"]) * rules.MOVE_TICK_FRACTION / size) if size else 1.0


def build_gain(empire, world, city, kind, iid, base=None):
    """{food, prod, gold, science, culture}: what building `iid` in `city` (or
    wonder `iid`) would add to your next payout, per 10% of your reviews (the
    hover's district_yields, the other way round). Nothing listed when it
    touches none of them. `base` is per_tick_raw(empire, world), if you have it."""
    if not world:
        return {}
    base = base or per_tick_raw(empire, world, nominal=True)
    e = dict(empire)
    if kind == "building":
        there = state.wonder_sites(empire, world, city, iid)       # the site offered first
        spot = {iid: world["tiles"][there[0]]["near_wonder"]} if there else {}
        e["cities"] = [dict(c, buildings=list(c.get("buildings") or []) + [iid],
                            by_wonder=dict(c.get("by_wonder") or {}, **spot)) if c is city else c
                       for c in empire.get("cities") or []]
        if state.special_item(empire, "building", iid):
            site = (state.building_site_options(empire, world, city, iid) or [None])[0]
            if site:
                e["building_tiles"] = dict(empire.get("building_tiles") or {}, **{site: iid})
                for c in e["cities"]:
                    if c.get("id") == city.get("id"):
                        c["special_site"] = site
    elif kind == "wonder":
        e["wonders"] = list(empire.get("wonders") or []) + [iid]
    else:
        return {}
    alt = per_tick_raw(e, world, nominal=True)
    tenth = _per_tenth(empire)
    gain = {r: round((alt[r] - base[r]) * tenth, 1) for r in DISTRICT_KINDS}
    return {r: v for r, v in gain.items() if abs(v) >= 0.1}


def next_tile_shares(empire):
    """(food and gold share, production and culture share) the next tile payout
    pays: 1 normally, half past your usual day, a quarter past QUARTER_PACE
    times it (nothing once tile_max_ticks run out, which a day never reaches)."""
    given = int(empire.get("tile_paid_today", 0) if state.tiles_by_card(empire)
                else state.tile_ticks_paid(empire))
    if given >= state.tile_max_ticks(empire):
        return 0.0, 0.0
    return state.tile_shares(empire, given, given + 1)


def per_tick_raw(empire, world, nominal=False):
    """What the next MOVE_TICK_FRACTION of your usual reviews will bring in all:
    {"cards", "prod", "food", "science", "gold", "culture"}.

    The reviews' own yield at the rate they'll be paid from here (so it drops
    past twice your usual day), plus one payout from every worked tile, plus
    the gold stipend still due today. Science and gold depend on your answers,
    so those use the same estimates as the rest of the readout.
    """
    effects = state.review_effects(empire, world)
    cards, scale = _tick_scale(empire, effects)
    done = empire.get("reviews_today", 0)
    cities = empire.get("cities") or []
    shares, food_shares = state.review_shares(empire, world, cities) if world else ([], [])
    prod = rules.W_PRODUCTION * scale * (1.0 + effects.get("prod_mult", 0.0))
    out = {"cards": cards,
           "prod": prod * (sum(sh * state.city_production_multiplier(c) for sh, c in zip(shares, cities))
                           if cities else 1.0),
           "food": _food_per_scale(empire, effects, nominal) * scale * (sum(food_shares) if cities else 1.0),
           "science": (_nominal_science_per_scale(empire, effects) if nominal
                       else science_per_scale(empire, effects)) * scale,
           "gold": 0.0,
           "culture": scale * sum(sh * state.city_culture_rate(c, empire) for sh, c in zip(shares, cities))
                      * (1.0 + effects.get("renown_mult", 0.0))}
    baseline = max(1, int(empire.get("baseline") or 1))
    stipend_cards = max(0, min(cards, baseline - done))
    out["gold"] += (rules.GOLD_DAILY_STIPEND / float(baseline) * stipend_cards
                    * (1.0 if state.gold_allowance(empire) else 0.0)
                    * (1.0 + effects.get("gold_mult", 0.0)))
    share, prod_share = next_tile_shares(empire)
    if world and (share or prod_share):
        for c in cities:
            ty = state.tile_tick_yields(empire, world, c)
            out["food"] += ty["food"] * share
            out["prod"] += ty["prod"] * prod_share
            out["gold"] += ty["gold"] * share
            out["culture"] += ty.get("culture", 0.0) * prod_share
            out["science"] += ty.get("science", 0.0) * share      # by natural wonders (0.64+)
        out["gold"] += state.interest_per_tick(empire) * share     # a Stock Exchange
    return out


def half_keys(empire, world=None):
    """Resources the next payout or review pays at half (the page's ½ tag):
    production and culture past your usual day in prod_par games, everything
    past it in 0.54+ games, and food, gold and science past twice it before."""
    share, prod_share = next_tile_shares(empire)
    effects = state.review_effects(empire, world)
    reviews_half = yields.marginal_multiplier(empire.get("reviews_today", 0), empire["baseline"],
                                              0.0, effects.get("full_pace")) < 1.0
    half = []
    if 0 < prod_share < 1:
        half += ["prod", "culture", "renown"]
    if 0 < share < 1:
        half += ["food"]
    if (0 < share < 1) or reviews_half:
        half += ["gold"]
    if reviews_half:
        half += ["science"]
    return half


def quarter_now(empire, world=None):
    """Whether the next cards pay a quarter (past QUARTER_PACE times your usual
    day): the page shows ¼ instead of ½ on what's reduced."""
    share, prod_share = next_tile_shares(empire)
    effects = state.review_effects(empire, world)
    mult = yields.marginal_multiplier(empire.get("reviews_today", 0), empire["baseline"],
                                      0.0, effects.get("full_pace"))
    return mult <= rules.QUARTER_SHARE + 1e-9 or 0 < share <= rules.QUARTER_SHARE + 1e-9


def per_tick(empire, world):
    """per_tick_raw, rounded for the page, with the resources paid at half."""
    out = {k: (v if k == "cards" else round(v, 1)) for k, v in per_tick_raw(empire, world).items()}
    out["half"] = half_keys(empire, world)
    out["quarter"] = quarter_now(empire, world)
    if state.works_game(empire):
        # Renown at the next payout, as the top bar counts it: the Works (paid at
        # the production share) and worked tiles -- Heritage Sites, National Parks,
        # tiles by wonders -- at the tile share (state.pay_tiles).
        share, prod_share = next_tile_shares(empire)
        tiles = sum(state.tile_tick_yields(empire, world, c).get("renown", 0.0)
                    for c in empire.get("cities") or []) if world else 0.0
        out["renown"] = round(state.works_renown_per_tick(empire) * prod_share + tiles * share, 1)
    return out


def summary(empire, world, rows, land_target, target_days, targets=None, staying=None):
    s = {
        "day": empire.get("day", 1),
        "days": None if state.paced_lengths(empire) else target_days,   # 0.55.4+: no last day
        "reviews": empire.get("reviews_today", 0), "usual": empire.get("baseline", 0),
        "builds": builds(empire, world)[:4],
        "research": research(empire, world),
        "units": units(empire, world),
        "idleUnits": idle_units(empire, staying),
        "land": land(empire, world, land_target),
        "race": race(rows, empire),
        "perTick": per_tick(empire, world) if world else None,
        "halfPastDay": state.half_past_day(empire),     # 0.54+: everything halves at once
    }
    s["win"] = near_win(empire, world, rows, targets, land_target, s["perTick"])
    s["headline"] = headline(s)
    return s


def milestones(before, after, land_need):
    """Notices for thresholds a batch of reviews just crossed."""
    out = []
    usual = after.get("usual") or 0
    if usual and before["reviews"] < usual <= after["reviews"]:
        out.append(texts.t("review.target_reached_054" if after.get("half_past_day") else
                           "review.target_reached_par" if after.get("prod_par") else "review.target_reached"))
    full = int(math.ceil(usual * rules.FULL_VALUE_PACE))
    if usual and not after.get("half_past_day") and before["reviews"] < full <= after["reviews"]:
        out.append(texts.t("review.full_value_reached"))
    quarter = int(math.ceil(usual * rules.QUARTER_PACE))
    if usual and before["reviews"] < quarter <= after["reviews"]:
        out.append(texts.t("review.quarter_reached"))
    if land_need and before["reviews"] < land_need <= after["reviews"]:
        out.append(texts.t("review.land_safe"))
    return out
