"""Static game data for Realm Empires.

Pure data + pure functions only -- this module is imported by both the Anki
client and the Flask server, so it must not import aqt/anki.
"""

import hashlib
import math

# ---------------------------------------------------------------------------
# Tunables
# ---------------------------------------------------------------------------

MATURE_IVL = 21          # days; >= this is "mature", below is "young"
MIN_ANSWER_MS = 1500     # answers faster than this earn nothing (spam guard)
BASELINE_WINDOW_DAYS = 60  # streak and retention history
BASELINE_DAYS = 30       # daily target = median of the days you studied this far back
BASELINE_FLOOR = 20      # reviews/day; keeps new users from a near-zero baseline
DAY_WORK_UNITS = 100.0   # yield produced by exactly one baseline day of reviews

# Marginal value tiers, keyed on (reviews_today / baseline).
# Everything up to twice your usual day is worth full value, so a heavy day of
# due cards is never a bad deal; only past that does a review drop to half.
# (Until 0.37 reviews past 100% were worth half, and past 200% a fifth.)
FULL_VALUE_PACE = 2.0
# 0.56.18: past QUARTER_PACE times your usual day, everything pays a quarter --
# reviews and worked tiles alike (tiles used to stop paying there altogether).
# Unit moves never drop.
QUARTER_PACE = 2.5
QUARTER_SHARE = 0.25
DIMINISHING_TIERS = (
    (FULL_VALUE_PACE, 1.00),   # up to 200% of baseline (your usual day in 0.54+ games)
    (QUARTER_PACE, 0.50),      # up to 250%
    (99.0, QUARTER_SHARE),     # beyond
)

PACE_SOFT_CAP = 2.0      # displayed pace multiplier is clamped here

TARGET_GAME_DAYS = 7     # score victory resolves at end of this day
DORMANT_AFTER_HOURS = 48 # idle players fall back to reduced auto-yield

# Per-review yield weights, in "review equivalents" before normalization.
W_PRODUCTION = 1.0
W_FOOD_YOUNG = 1.0
W_FOOD_MATURE = 0.45     # maintenance-only reviewers still grow, just slower
# Research should move noticeably on an ordinary day without making a Library
# the mandatory first build. Young cards remain worth a little less, but the
# gap is deliberately modest so collection age does not decide the tech race.
W_SCIENCE_MATURE_CORRECT = 1.10
W_SCIENCE_YOUNG_CORRECT = 0.75

# Daily yields
# Gold used to be all-or-nothing on clearing every due card, which punished
# anyone with several decks. It is now a stipend for doing your usual amount,
# measured from the revlog so it works for reviews done on a phone too, and paid
# a share per review as you go. It was 50; with gold for misses (about 7.5 on a
# usual day) taking faith's place, 42 keeps a usual day's gold where it was.
# Left at 50, the extra gold let Wonder players buy wonders sooner (race_sim,
# 2 players with blocking: Wonders 16 -> 22 wins of 48).
GOLD_DAILY_STIPEND = 42.0     # not in 0.41+ games (no_gold_allowance): gold comes from tiles and the rest

# Unspent gold used to shrink 10% every night. Now you keep all of it up to a
# treasury limit. In games where land costs gold (0.39+, `gold_land`) gold over
# the limit is lost as it comes in; older games turn it into culture overnight
# (TREASURY_OVERFLOW_CULTURE), which made a full treasury too strong.
TREASURY_BASE = 150.0
TREASURY_PER_CITY = 50.0
TREASURY_BASE_PAR = 300.0      # 0.44+ (prod_par): a fixed treasury; only Banks raise it
BANK_TREASURY_MULT_PAR = 2.0    # 0.44+: each Bank raises it twice as much (a big treasury holds big land)

FAITH_TO_GOLD = 2.0          # old saves: faith bought at 1 per point of cost, gold at 2
FUTURE_SCIENCE_PER_POINT = 10.0   # science earned after the last tech adds to score
TRADE_GOLD_PER_PROD = 1.0
# city_projects games (0.41+). 108 Monte Carlo games each: Scholarships and
# Festival at any real rate pulled Frontier down to 28-30% (Science and Renown
# now turn spare production into progress; Frontier already had Trade goods).
# Trade goods at 1.5 gold with the other two at 0.10 gave 36/33/31.
CONVERT_GOLD_PER_PROD = 1.5
SCHOLARSHIP_SCIENCE_PER_PROD = 0.10
FESTIVAL_CULTURE_PER_PROD = 0.05      # with no gold allowance, 0.10 had Renown at 40%    # Trade goods: production into gold. Buying is 2:1,
                             # so the round trip loses half and can't be farmed.
# Culture used to come from your Anki review streak, which handed a player with a
# 300-day streak four times the culture of someone new. For the Renown Victory
# it has to be fair, so it now comes from this game only:
#   * a daily amount for doing your usual reviews (scaled like gold)
#   * a small bonus for each day in a row you've kept that up in this game
#   * culture buildings, which turn a share of each city's reviews into culture
CULTURE_DAILY = 10.0
CULTURE_PER_STREAK_DAY = 2.0
CULTURE_STREAK_CAP = 5
TREASURY_OVERFLOW_CULTURE = 0.25  # older games: culture per gold above the treasury limit
STREAK_MIN_PACE = 0.5        # a game day counts toward your streak at half your usual reviews

# Food for the next citizen. The old 15 + 8p + 2p^2 rose faster than a citizen
# was ever worth, so cities stopped growing at 5 and food stopped mattering.
# 0.54.9 (every game): dearer, and steeper from size 5 instead of 7. A city
# reached size 8 by day 4 at a usual day of reviews (day 2 with the old Wheel
# and a big review day); now about day 6. Was 15 + 7p + 1.2p^2, steeper x1.35.
GROWTH_BASE = 20.0
GROWTH_PER_POP = 9.0
GROWTH_PER_POP_SQUARED = 1.5
# Past size GROWTH_STEEP_FROM each citizen costs this much more again,
# compounding, so cities slow down hard around size 8-9 (0.44 prod_par games
# from size 7 at 0.35; every game from 0.54.9).
GROWTH_STEEP_FROM = 5
GROWTH_STEEP_RATE = 0.30


BANK_TREASURY_BONUS = 75.0   # every Bank expands the shared treasury by this much
# 0.56.4: Finance's Stock Exchange, beside a Bank. It raises the treasury like a
# Bank (doubled in 0.44+ games, BANK_TREASURY_MULT_PAR) and pays interest on the
# gold held, up to the limit, with each tile payout (every 10% of your usual
# reviews, at half past your day): about 4% over a usual day, paid for reviewing
# rather than for sitting on gold overnight. More Exchanges raise the limit
# further; the interest does not stack.
STOCK_TREASURY_BONUS = 100.0
STOCK_INTEREST = 0.004
# 0.56.4: Railroads. Every unit gets this much more in each step handout, and
# roads cost less: stepping onto one, then each tile along it.
RAIL_MOVE_AMOUNT = 0.75
RAIL_ROAD_MOVE_COST = 0.5
RAIL_ROAD_LINK_COST = 0.1
MINT_CULTURE_PER_DAY = 15    # culture each Mint can turn into gold a day (0.39+ games)
MINT_GOLD_PER_CULTURE = 6.0  # gold a Mint pays per culture
MINT_GOLD_PER_CULTURE_PAR = 3.0   # 0.44+ (prod_par): at 6 one Mint was ~9 tiles of land a day
WATCHTOWER_UPKEEP_RADIUS = 3
WATCHTOWER_UPKEEP_RADIUS_PAR = 2   # 0.44+ (prod_par): land upkeep is steep, but towers shouldn't erase it
WATCHTOWER_UPKEEP_DISCOUNT = 0.35
# Reviews past your daily target are worth this much more per Aqueduct (each one
# counts) and with Old Faithful, up to OVER_TARGET_BONUS_CAP in all. They used to
# keep reviews at full value 5% longer, which stopped meaning anything once full
# value ran to 200%.
OVER_TARGET_BONUS_CAP = 1.0
LIBRARY_NETWORK_CAP = 0.50    # extra Libraries reward expansion without unbounded science
# 0.41+ games (city_projects): each Library adds science per correct answer that
# grows with its own city, instead of a share of 0.40 by the old review weights
# plus the network bonus. City-wide buildings (Market, Observatory, Hospital)
# also count each city by its size there, not by the Focus weights.
LIBRARY_SCIENCE_BASE = 0.10
LIBRARY_SCIENCE_PER_POP = 0.04
# 0.70+ games (country_kit): (base, per citizen) 15% more. Science won 15% of
# three-player games with countries' powers in play, against 40-45% for the other two.
LIBRARY_SCIENCE_070 = (0.115, 0.046)
# 0.56.23: the Observatory's and Hospital's science grows with their own city:
# (base, per citizen) science every 10% of your reviews, exactly as described,
# on every review and at every game length. Before, a fixed amount was scaled by
# the city's share of the empire, which no description could state plainly.
CITY_SCIENCE_BUILDINGS = {"observatory": (0.1, 0.1), "hospital": (0.1, 0.1), "research_lab": (0.5, 0.2)}

# Worked tiles pay on the movement tick: one tick per MOVE_TICK_FRACTION of
# your usual reviews, so a tile hands over its full yield ten times in a normal
# day. A +1 production tile is +1 production every 10% of your reviews.
#
# This is the whole point of developing land. At the old x2 a day a good tile
# paid 4 production against the 100 a day of reviews pays by itself, so a
# citizen bought with 175 food was a rounding error. Ticks past twice your usual
# amount pay half, and a quarter past QUARTER_PACE, so grinding reviews does
# not run away with it. (They stopped at two and a half days' worth before 0.56.18.)
TILE_YIELD_OVER_TARGET_SHARE = 0.5   # what a tick past FULL_VALUE_PACE pays
# 0.44+ (prod_par): tile production (and the culture made from it) is halved
# past your usual day's reviews, as all reviews were before 0.37. Food and gold
# keep FULL_VALUE_PACE.
PROD_FULL_PACE_PAR = 1.0
# 0.54+ (half_past_day): food, gold and science halve past your usual day too,
# so every resource stops at the same point and a big reviewer's edge is smaller.
HALF_PAST_DAY_PACE = 1.0
# Tile gold pays its face value, like food and production. (It used to be cut to
# a fifth, so a Camp's "+5 gold" paid 1 and citizens rated gold tiles at five
# times what they earned.) Spent, a gold buys half a production.

# Cities add a modest amount of their own production each night. This makes a
# new settlement useful even though review production is shared empire-wide,
# while keeping reviews by far the main source of progress.
CITY_PRODUCTION_BASE = 3.0
# Each citizen was worth half a production a night, so a size-8 city made 4 --
# next to nothing beside a day of reviews, which is why growing felt pointless.
CITY_PRODUCTION_PER_2_POP = 2.0
PRODUCTION_FOCUS_MULT = 3.0   # a focused city gets this much weight in the review split
# 0.40+ (tile_production games): a city's food and production come from the
# tiles its citizens work, paid every MOVE_TICK_FRACTION of your reviews; the
# reviews themselves make none. No shared pool, no Focus: a bigger city works
# more tiles and makes more, and a new city adds to what you make. Tiles pay
# these multiples of their terrain/resource/improvement food and production
# (and show them, so a tile's numbers are what it pays). Culture buildings turn
# a share of their own city's tile production into culture, times
# TILE_CULTURE_SCALE. 108 Monte Carlo games each: production x3 with food x2
# had Frontier winning 67% by day 5-7 (big, fast-growing cities); x2 with food
# x1, the Trial at 560 and land at 7.5x gave 36/31/33 (Frontier/Renown/Science)
# at today's pace.
TILE_FOOD_MULT = 1.0
TILE_PROD_MULT = 2.0
TILE_CULTURE_SCALE = 1.0
# 0.44+ games (prod_par): production at par with food and gold. Tiles pay it
# 1:1 (TILE_PROD_MULT * PROD_PAR_UNIT), and everything priced in production is
# scaled by the same unit (state.prod_unit). Wonders also cost WONDER_COST_MULT
# times as much: at 44-60 they had become cheaper than a Library.
PROD_PAR_UNIT = 0.5
MISSION_SCIENCE_BASE_PAR = 690   # the Trial in prod_par games (science isn't production)
# 0.51+ games (wheel_steps): The Wheel no longer makes tiles pay 50% more often,
# which slowed land and production more than science. 450 games each
# (Frontier/Renown/Science): 0.50 31/34/35; Trial 690 25/33/42; 760 28/38/34
# (a dearer Trial only helps Renown); land target x0.95 with the Trial at 760
# 36/34/30, 700 33/30/37, 720 34/32/34. Renown x0.75-0.78 sank Renown (27-28%).
MISSION_SCIENCE_BASE_051 = 720
# And the targets of 0.51+ games (rules.game_targets, wheel=True): land about
# 5 tiles less (90 / 100 / 110 for 7 / 10 / 14 days), Renown as in 0.50.
RENOWN_TARGET_MULT_051 = 0.70
FRONTIER_TARGET_MULT_051 = 0.95
# 0.56.4: worked land can be taken and cities work all their land, which lifted
# Frontier to ~38% of wins; new games ask for this much more land.
FRONTIER_TARGET_MULT_0564 = 1.04     # 0.56.23: gold-only land upkeep (was 1.00; 1.02 before 0.56.10, 1.04 before 0.56.8)
# 0.56.4: Heritage Sites +1 and National Parks +2 (were +3 / +5) slowed Renown
# to ~22% of wins; new games need this much of the renown they did.
RENOWN_TARGET_MULT_0564 = 1.06     # 0.56.15: Art +6 renown (was +4); was 1.00 (0.88 before 0.56.10)
# 0.64+ games (new_lands): bigger maps, seas and quicker units changed the race;
# these three replace the two above and MISSION_SCIENCE_BASE_051.
# By length (days, multiplier), set from 100-120 simulated games each: goals of
# 1500 / 95 at 10 days, 2700 / 140 at 14, and 600 / 95 at 7 against Normal
# computer players (800 / 100 without any). Land speeds up late in a game, so one
# multiplier for every length gave Frontier 54-62% of the 7- and 14-day games.
RENOWN_TARGET_MULT_064 = ((7, 1.3), (10, 1.22), (14, 1.065))
FRONTIER_TARGET_MULT_064 = ((7, 1.12), (10, 0.895), (14, 1.115))
FRONTIER_TARGET_MULT_068 = 1.06      # 0.68: Country doctors (was MC 39/31/30 without it)
FRONTIER_TARGET_MULT_069 = 1.04     # and in 0.69+ games: natural wonders help Frontier more, Renown and Science less
MISSION_SCIENCE_BASE_064 = 720
# What a conversion project makes per point of production in prod_par games.
# Doubling the old rates with the unit made Trade goods 3 gold a point: an
# idle big city made ~900 gold a day, against land at ~12 a tile.
CONVERT_RATES_PAR = {"gold": 0.5, "science": 0.1, "culture": 0.1}
# Settlers in prod_par games: each one you have (cities past the capital,
# Settlers on the map or queued) makes the next this much dearer, compounding.
# The Pyramids of Giza halves the growth (settler_growth_cut).
SETTLER_GROWTH_PAR = 0.60
WONDER_COST_MULT = 3.0
# The capital starts this big in tile_production games, so the first day works
# a few tiles instead of crawling along on one (at size 1 it made 29
# production a day; 127 with review production). Settled cities start at 1.
TILE_CAPITAL_START_POP = 2
# 0.50+ games (capital_boost): day 1 was slow -- a capital made about 3
# production every 10% of your reviews (1 on a poor site), so a Monument took
# most of the first day. The Palace on the capital's own tile adds this much
# each payout, so even a poor site makes at least 4. (0.50.0-0.50.2 gave +2 and
# 10 production saved at the start; the user preferred all of it inherent.)
CAPITAL_PALACE_PROD = 3
SETTLER_COST_PER_EXTRA_CITY = 10.0
CITY_SIGHT = 2               # cities keep their surroundings currently visible
LAND_SIGHT = 1               # owned land shows the tiles bordering it
OUTPOST_SIGHT = 2            # your planted Outposts also act as watch posts

# ---------------------------------------------------------------------------
# Terrain
# ---------------------------------------------------------------------------

# key -> (food, production, gold, movement_cost, can_settle)
TERRAIN = {
    "ocean":     {"food": 0, "prod": 0, "gold": 0, "move": 99, "settle": False},
    "coast":     {"food": 1, "prod": 0, "gold": 1, "move": 99, "settle": False},
    "desert":    {"food": 0, "prod": 0, "gold": 0, "move": 1,  "settle": True},
    "tundra":    {"food": 1, "prod": 0, "gold": 0, "move": 1,  "settle": True},
    "marsh":     {"food": 2, "prod": 0, "gold": 1, "move": 2,  "settle": True},
    "savanna":   {"food": 1, "prod": 1, "gold": 1, "move": 1,  "settle": True},
    "badlands":  {"food": 0, "prod": 1, "gold": 1, "move": 2,  "settle": True},
    "plains":    {"food": 1, "prod": 1, "gold": 0, "move": 1,  "settle": True},
    "grassland": {"food": 2, "prod": 0, "gold": 0, "move": 1,  "settle": True},
    "forest":    {"food": 1, "prod": 1, "gold": 0, "move": 2,  "settle": True},
    "hills":     {"food": 0, "prod": 2, "gold": 0, "move": 2,  "settle": True},
    # Open upland: the high ground that isn't rugged. Hills used to take the
    # whole elevation band, which put a 112-tile average block of them on every
    # map; this takes the part of it that is far from any ridge, so hills are
    # left as foothills around the mountains.
    "highland":  {"food": 1, "prod": 1, "gold": 0, "move": 1,  "settle": True},
    # Slow to cross rather than a wall: big impassable blocks made large maps
    # frustrating. Units standing on one see further (see MOUNTAIN_SIGHT_BONUS).
    "mountain":  {"food": 0, "prod": 0, "gold": 0, "move": 5,  "settle": False},
}

# Bonus resources dropped onto compatible terrain.
RESOURCES = {
    "wheat":  {"terrain": ("plains", "grassland", "savanna"), "food": 1},
    "cattle": {"terrain": ("grassland", "savanna"),          "food": 1},
    "stone":  {"terrain": ("hills", "plains", "badlands"),  "prod": 1},
    "iron":   {"terrain": ("hills", "mountain", "badlands"), "prod": 2},
    # Gems were the only resource forests could have, so they were a fifth of
    # all resources; 0.38+ maps keep a third of them (`rarity`).
    "gems":   {"terrain": ("hills", "forest", "badlands"),  "gold": 3, "rarity": 0.33},
    "fish":   {"terrain": ("coast",),              "food": 1},
    "reeds":  {"terrain": ("marsh",),              "food": 1, "gold": 1},
    # 0.59+ maps only (mapgen._add_resources, more_resources), so `added` keeps
    # them out of the draw older maps are made with.
    "dates":  {"terrain": ("desert",),             "food": 2, "added": True},
    "furs":   {"terrain": ("tundra", "forest"),    "gold": 2, "added": True},
    "sheep":  {"terrain": ("highland", "hills"),   "food": 1, "gold": 1, "added": True},
    "horses": {"terrain": ("plains", "highland"),  "prod": 1, "gold": 1, "added": True},
    "pearls": {"terrain": ("coast",),              "gold": 2, "added": True},
    # A pool in open desert: a few to a map, never two close together.
    "oasis":  {"terrain": ("desert",),             "food": 3, "added": True, "placed": True},
    # 0.68+ maps (trial_unlocks): two in reach of every start, a few more elsewhere
    # (mapgen._place_foxglove). Science in single points (state.science_unit doubles it).
    "foxglove": {"terrain": ("grassland", "plains", "forest", "hills", "highland"),
                 "science": 0.5, "added": True, "placed": True},
}
FOXGLOVE_SPREAD_BASE = 10        # Foxglove tiles on any map, so small ones have plenty...
FOXGLOVE_SPREAD_PER = 130        # ...and one more for this many land tiles, anywhere
# 0.70+ maps (countries on suited starts): more of it. Players who owned a single tile
# could not build the two Apothecaries Phase II asks for.
FOXGLOVE_SPREAD_070 = (12, 50)   # tiles on any map, and one more for this many land tiles
FOXGLOVE_SPREAD_GAP_070 = 3
FOXGLOVE_SPREAD_GAP = 4          # ...at least this far apart
# The practice game's map, and the one online game switched over early, place them by these:
FOXGLOVE_NEAR = 2                # this many within FOXGLOVE_REACH tiles of every start
FOXGLOVE_REACH = 3
FOXGLOVE_LAND_PER = 70           # and one more for this many land tiles, away from the starts
FOXGLOVE_FEW_PER = 150           # ...or this many, in a game whose map was thinned (server FOXGLOVE_FEW)
FOXGLOVE_GAP = 5
# How 0.59+ maps mix them in: a resource tile that could hold a new one becomes
# one with MIX_SWAP; land that never had resources (desert, tundra, highland)
# gets them with MIX_NEW; and MIX_DROP of the others go, so a map has about as
# many resources as before.
RESOURCE_MIX_SWAP = 0.35
RESOURCE_MIX_NEW = 0.055
RESOURCE_MIX_DROP = 0.22
RESOURCE_MIX_THIN = {"forest": 0.02}   # forests keep so few gems that furs get a chance of their own
# 0.64+ maps (new_lands): these new ones (furs, pearls, horses...) are special
# finds, about half as common; the everyday ones stay as they were.
RESOURCE_MIX_SWAP_064 = 0.15
RESOURCE_MIX_NEW_064 = 0.028
RESOURCE_MIX_DROP_064 = 0.30
RESOURCE_MIX_THIN_064 = {"forest": 0.008}
OASIS_DESERT_PER = 45            # one per this many desert tiles, at least one where one fits
OASIS_GAP = 5

# ---------------------------------------------------------------------------
# Buildings -- effects are rule-benders, not just multipliers.
# `effect` keys are interpreted by yields.apply_building_effects().
# ---------------------------------------------------------------------------

# Descriptions of buildings, wonders, projects and eurekas live in text.md
# (texts.apply_to_rules), so they can be edited without touching code.
BUILDINGS = {
    "granary": {
        "name": "Granary", "cost": 60, "tech": "pottery",
        # Beside the city works too: a Farm needs a Builder first, which made
        # the first building of the game wait on a 50-production unit.
        "placement": {"adjacent_any": ({"city": True},
                                       {"improvement": ("farm",)},
                                       {"resource": ("wheat", "cattle")})},
        "effect": {"local_food_mult": 0.20},
    },
    "library": {
        "name": "Library", "cost": 90, "tech": "writing",
        "victories": ("science",),
        "placement": {"adjacent_any": ({"terrain": ("mountain",), "count": 1},
                                       {"terrain": ("forest",), "count": 2})},
        "effect": {"science_per_correct": 0.40, "science_network": 0.25},
    },
    "workshop": {
        "name": "Workshop", "cost": 90, "tech": "apprenticeship",
        "placement": {"adjacent_all": ({"improvement": ("mine",)},)},
        "effect": {"local_prod_mult": 0.25},
    },
    "aqueduct": {
        "name": "Aqueduct", "cost": 120, "tech": "engineering",
        "placement": {"fresh_water": True},
        "effect": {"over_target_bonus": 0.20, "local_food_mult": 0.25},
    },
    "market": {
        "name": "Market", "cost": 90, "tech": "currency",
        "victories": ("frontier",),
        "placement": {"water_access": True},
        "effect": {"gold_mult": 0.30},
    },
    "bank": {
        "name": "Bank", "cost": 150, "tech": "banking",
        "victories": ("frontier",),
        "placement": {"water_access": True, "adjacent_building": ("market",)},
        "effect": {"treasury_bonus": BANK_TREASURY_BONUS, "gold_mult": 0.15},
    },
    # 0.39+ (gold_land games): land costs gold, and a Mint is how culture
    # reaches it. Each Mint lets you turn more culture into gold a day.
    "mint": {
        "name": "Mint", "cost": 70, "tech": "currency",
        "victories": ("frontier",),
        # Coins from trade or from metal: beside a Market or one of your Mines.
        "placement": {"adjacent_any": ({"building": ("market",)}, {"improvement": ("mine",)})},
        "effect": {"culture_to_gold": MINT_CULTURE_PER_DAY},
    },
    "monument": {
        "name": "Monument", "cost": 45, "tech": None,
        "victories": ("renown", "frontier"),
        # 0.56.4: any open land in the city's reach (it was beside the city only).
        "placement": {},
        "effect": {"culture_rate": 0.15},
    },
    "amphitheater": {
        "name": "Amphitheater", "cost": 100, "tech": "drama",
        "victories": ("renown", "frontier"),
        "placement": {"adjacent_all": ({"building": ("monument",)},)},
        "effect": {"culture_rate": 0.30},
    },
    "stock_exchange": {
        "name": "Stock Exchange", "cost": 200, "tech": "finance",
        "victories": ("frontier",),
        "placement": {"adjacent_building": ("bank",)},
        "effect": {"treasury_bonus": STOCK_TREASURY_BONUS, "gold_mult": 0.10, "stock_interest": STOCK_INTEREST},
    },
    "hall_of_records": {
        "name": "Hall of Records", "cost": 150, "tech": "philosophy",
        "victories": ("renown", "frontier"),
        "placement": {"adjacent_all": ({"building": ("library",)},
                                         {"building": ("monument", "amphitheater")})},
        "effect": {"culture_rate": 0.40},
    },
    # 0.49+ games (works, GATED_BUILDINGS): where Works are kept. A city may
    # have several of each ("repeatable"), every one on its own tile, and the
    # Hall of Records is gone (the Museum takes its place).
    "archive": {
        "name": "Archive", "cost": 80, "tech": "literacy", "repeatable": True,
        "victories": ("renown",),
        "placement": {"adjacent_any": ({"city": True},
                                       {"building": ("monument", "library", "archive")})},
        "effect": {"culture_rate": 0.10, "writing_slots": 2},
    },
    # 0.56.19 (Works games): the capital's slot for one Writing and one Art,
    # which every capital used to have for free. Works stay out of sight for
    # anyone who never builds one of these, an Archive or a Museum.
    "royal_gallery": {
        "name": "Royal Gallery", "cost": 60, "tech": None, "capital_only": True, "works_only": True,
        "victories": ("renown",),
        "placement": {"adjacent_all": ({"city": True},)},
        "effect": {"writing_slots": 1, "art_slots": 1},
    },
    # 0.68+ games (trial_unlocks): Phase I's Renown pick. One per empire, two after Phase II.
    "healing_temple": {
        "name": "Healing temple", "cost": 60, "tech": None,
        "victories": ("renown",),
        "placement": {"adjacent_all": ({"city": True},)},
        "effect": {},
    },
    "museum": {
        "name": "Museum", "cost": 120, "tech": "philosophy", "repeatable": True,
        "victories": ("renown",),
        "placement": {"adjacent_any": ({"building": ("monument", "amphitheater", "archive", "museum")},)},
        "effect": {"culture_rate": 0.15, "art_slots": 2},
    },
    "opera_house": {
        "name": "Opera House", "cost": 150, "tech": "printing_press",
        "victories": ("renown",),
        "placement": {"adjacent_all": ({"building": ("amphitheater",)},)},
        # 0.56.4: also holds a Work of each kind (Works games; slots go unused before).
        "effect": {"culture_rate": 0.35, "art_slots": 1, "writing_slots": 1},
    },
    "hospital": {
        "name": "Hospital", "cost": 130, "tech": "medicine",
        "victories": ("science",),
        "placement": {"fresh_water": True, "adjacent_building": ("aqueduct",)},
        # Its science grows with its city (CITY_SCIENCE_BUILDINGS); before 0.56.23 it was
        # Recovery, extra science for forgotten cards won back.
        "effect": {"local_food_mult": 0.15},
    },
    # Not in 0.47+ games (pillage), where Masonry lets you fortify any tile instead.
    "walls": {
        "name": "Walls", "cost": 80, "tech": "masonry",
        "victories": ("frontier",),
        "placement": {"terrain": ("plains", "hills", "badlands", "forest"),
                      "adjacent_all": ({"city": True},)},
        "effect": {"guard_radius": 2},
    },
    "watchtower": {
        "name": "Watchtower", "cost": 70, "tech": "calendar",
        "victories": ("frontier",),
        # A lookout: the one building that may stand on a mountain in 0.45+
        # games, where peaks are otherwise left bare (never on a volcano).
        "placement": {"terrain": ("hills", "mountain", "badlands", "forest"), "peak_ok": True},
        "effect": {"reveal_frontier": True},
    },
    # 0.56+ games (spy_missions): Spies sent to this city are caught half the
    # time, and rival Spies near it show on the map. Takes over from the
    # Watchtower, which keeps to Frontier there.
    "intel_bureau": {
        "name": "Intelligence Bureau", "cost": 70, "tech": "counter_intelligence",
        "victories": ("science", "renown"),
        "placement": {"adjacent_any": ({"city": True}, {"building": ("consulate", "watchtower")})},
        "effect": {"spy_catch": 0.5},
    },
    "survey_office": {
        "name": "Survey Office", "cost": 65, "tech": "surveying",
        "victories": ("frontier",),
        # Beside the city, a Watchtower, or land you don't own yet (the edge of yours).
        "placement": {"adjacent_any": ({"city": True}, {"building": ("watchtower",)}, {"border": True})},
        "effect": {},
    },
    "satellite": {
        "name": "Satellite", "cost": 70, "tech": "satellites",
        "victories": ("frontier",),
        # Goes up on the Watchtower itself, which is the ground station: the dish
        # shares the tower's tile rather than taking a second one beside it, and
        # inherits the tower's terrain rule for free. Priced as an addition to
        # something already standing, not as a building in its own right -- it
        # carries no yield, and by the time it is available the player has spent
        # a tower (70), Astronomy and Espionage, and 65 science on the tech.
        "placement": {"on_building": ("watchtower",)},
        "effect": {"reveal_land": True},
    },
    "observatory": {
        # Cheapest of the three victory-intel buildings, because it is the one
        # whose yield mostly evaporates. science_per_correct is weighted by the
        # city's share of empire production (review_effects), and Libraries have
        # already pushed that stat high, so the +0.15 is worth ~10% more science
        # to a one-city empire but only ~2% to a two-city one. What you are
        # really buying is the window on the science race, plus the Covert
        # Operation discount -- and it sits behind Astronomy and a Library.
        "name": "Observatory", "cost": 50, "tech": "astronomy",
        "victories": ("science",),
        # Next to a Library, on any ground. The old rule also wanted a mountain
        # or two hills touching the same tile, which left only 43% of cities
        # that could site a Library able to site this at all.
        "placement": {"adjacent_building": ("library",)},
        "effect": {"reveal_science": True},
    },
    # 0.56.23: a late science building any number of players can build, one a city,
    # opened with the Clinical Trial (Chemistry, id precision_oncology) so it speeds the Trial up. It
    # gives a Science player who missed Stanford University (one per game) science
    # that keeps growing with the city (CITY_SCIENCE_BUILDINGS).
    "research_lab": {
        "name": "Research Lab", "cost": 120, "tech": "precision_oncology",
        "victories": ("science",),
        "placement": {"adjacent_building": ("library",)},
        "effect": {},
    },
    "consulate": {
        "name": "Consulate", "cost": 90, "tech": "rhetoric",
        "victories": ("renown",),
        "placement": {"adjacent_any": ({"building": ("monument", "market")},)},
        "effect": {"reveal_renown": True, "culture_rate": 0.05},
    },
}

# ---------------------------------------------------------------------------
# Tech tree. `eureka` is a study-behavior trigger worth 40% of the cost.
#
# Broad and shallow-to-deep like Civ: most techs unlock one thing, early techs
# are cheap, and the core buildings (Granary, Library, Walls, Market) come first.
# Side techs (`effect`, merged with building effects) give small economy bonuses.
# Stronger upgrades sit deeper, e.g. Architecture lets Builders help wonders.
#
# Balance: tuned in race_sim against the old 13-tech tree. What mattered, found
# the hard way:
#   * Renown's victory is a knife edge. A Library at 70 science (instead of 130)
#     compounds into earlier culture buildings, and Renown won 28 of 48 two-player
#     games. The Library is back at 130 (Literacy); the Great Library moved down.
#   * Everyone needs the Colossus at Pottery: it's what other strategies build
#     early, and moving it behind Sailing tilted every pairing.
#   * Side techs are dearer than they look on their own (50-80): at 25-35 the
#     computer players' leftover science drifted into them.
# Cumulative science now: Granary / Colossus 30, Great Library / Walls 70,
# Angkor Wat / Pyramids 100, Outposts / Market 120, Library 130, Amphitheater 240,
# Oracle / Builders helping wonders (Architecture) 210, Big Ben 280,
# Hall of Records 540.
# ---------------------------------------------------------------------------

EUREKA_DISCOUNT = 0.40
EUREKA_DISCOUNT_045 = 0.30     # 0.45+ games (dear_techs): 50% with the Oracle of Delphi

TECHS = {
    # -- Ancient --------------------------------------------------------------
    "pottery": {"name": "Pottery", "cost": 15, "reqs": [],
                "eureka": {"id": "reviews_today_10"}},
    "agriculture": {"name": "Agriculture", "cost": 20, "reqs": [],
                    "effect": {"food_mult": 0.10},
                    "eureka": {"id": "city_size_3"}},
    "mining": {"name": "Mining", "cost": 20, "reqs": [],
               "effect": {"chop_bonus": 10},
               "eureka": {"id": "correct_today_15"}},
    # Rivers stop being scenery and become routes: every unit you own crosses a
    # river tile for half a step. Unlike roads this rides the shared map, so it
    # rewards holding Sailing rather than the player who laid the path.
    "sailing": {"name": "Sailing", "cost": 10, "reqs": ["pottery"],
                "victories": ("science", "renown", "frontier"),
                "effect": {"unit_sight": 1, "river_travel": True},
                "eureka": {"id": "explored_60"}},
    "writing": {"name": "Writing", "cost": 15, "reqs": ["pottery"],
                "eureka": {"id": "decks_touched_3"}},
    # 0.46+: from Mining (stonework), so Construction and Bronze Working no
    # longer sit behind Pottery. Older games keep Pottery (state.tech_reqs).
    "masonry": {"name": "Masonry", "cost": 15, "reqs": ["mining"],
                "eureka": {"id": "settle_second_city"}},
    "animal_husbandry": {"name": "Craftsmanship", "cost": 25, "reqs": ["agriculture"],
                         "effect": {"improvement_bonus": 1},
                         "eureka": {"id": "improvement_built"}},
    # Units earn steps faster. (It used to give Scouts more steps in all; extra
    # range for Scouts now comes from natural wonders like Torres del Paine.)
    # Scouts wear a path as they explore, and only you can use it: the roads
    # live in your own empire and are never sent to anyone else. It pays off
    # later, when a Settler or an Outpost follows the lanes your scouts made.
    "road_building": {"name": "Road Building", "cost": 30, "reqs": ["the_wheel"],
                      "victories": ("science", "renown", "frontier"),
                      "effect": {"scout_roads": True},
                      "eureka": {"id": "roads_explored_60"}},
    "the_wheel": {"name": "The Wheel", "cost": 25, "reqs": ["mining"],
                  "victories": ("science", "renown", "frontier"),
                  "effect": {"move_speed": 0.5},
                  "eureka": {"id": "chopped_forest"}},
    # -- Classical -------------------------------------------------------------
    # Outposts: the way to block Frontier and Wonder players from a distance.
    # At 100 science after Writing blockers got there too late (Wonder players
    # reached the victory 3x as often), so it stays at 120 in all.
    "surveying": {"name": "Surveying", "cost": 20, "reqs": ["sailing"]},
    "cartography": {"name": "Cartography", "cost": 30, "reqs": ["surveying"],
                    "eureka": {"id": "explored_80"}},
    "literacy": {"name": "Literacy", "cost": 25, "reqs": ["writing"],
                 "eureka": {"id": "techs_researched_4"}},
    "mysticism": {"name": "Mysticism", "cost": 15, "reqs": ["writing"],
                  "eureka": {"id": "monument_built"}},
    "construction": {"name": "Construction", "cost": 15, "reqs": ["masonry"],
                     "eureka": {"id": "walls_built"}},
    "currency": {"name": "Currency", "cost": 25, "reqs": ["writing"],
                 "eureka": {"id": "gold_100"}},
    # Bronze tools: every Builder made afterwards gets another charge.
    "bronze_working": {"name": "Bronze Working", "cost": 15, "reqs": ["masonry"],
                       "victories": ("science", "renown", "frontier"),
                       "effect": {"builder_charges": 1},
                       "eureka": {"id": "city_size_4"}},
    # 0.47+ games (pillage): every Warrior made afterwards gets another charge.
    "tactics": {"name": "Tactics", "cost": 30, "reqs": ["bronze_working"],
                "victories": ("frontier",),
                "effect": {"warrior_charges": 1},
                "eureka": {"id": "tactics_pillage"}},
    "irrigation": {"name": "Irrigation", "cost": 30, "reqs": ["animal_husbandry"],
                   "effect": {"river_food": 1},
                   "eureka": {"id": "city_size_5"}},
    "calendar": {"name": "Surveillance", "cost": 15, "reqs": ["mysticism"],
                 "eureka": {"id": "target_days_2"}},
    # 0.56.4: Drama split in two. Drama keeps the stage (Amphitheater, Grand
    # Forum); Rhetoric, the column after, takes the outward side (Envoys,
    # Consulates). Each costs less than the old Drama's 35; games that had
    # Drama are given Rhetoric.
    "drama": {"name": "Drama", "cost": 25, "reqs": ["literacy", "mysticism"],
              "eureka": {"id": "culture_50"}},
    "rhetoric": {"name": "Rhetoric", "cost": 20, "reqs": ["drama"],
                 "eureka": {"id": "rhetoric_culture_40"}},
    "apprenticeship": {"name": "Apprenticeship", "cost": 25, "reqs": ["bronze_working", "mining"],
                       "eureka": {"id": "buildings_4"}},
    "trade": {"name": "Trade", "cost": 35, "reqs": ["currency"],
              "effect": {"gold_mult": 0.10},
              "eureka": {"id": "treasury_full"}},
    "mathematics": {"name": "Mathematics", "cost": 45, "reqs": ["currency"],
                    "victories": ("science",),
                    "effect": {"science_per_mature": 0.25},
                    "eureka": {"id": "retention_90_baseline"}},
    # -- Medieval --------------------------------------------------------------
    "astronomy": {"name": "Astronomy", "cost": 30, "reqs": ["calendar"],
                  "eureka": {"id": "no_lapse_baseline"}},
    # Off the victory path, so spending science here is a real choice. It hangs
    # off Surveillance (id "calendar"), already the watching line (it unlocks
    # the Watchtower). Behind Astronomy the beeline cost 135 science and the spy
    # landed after the Science player had already won.
    "espionage": {"name": "Espionage", "cost": 35, "reqs": ["calendar"],
                  "eureka": {"id": "espionage_watchtower_built"}},
    # Where the observation line and the intelligence line meet: every rival's
    # border on your map, permanently, and their Frontier standing with it. Off
    # the victory path like Espionage, and worth the detour mainly to a land
    # player, who needs to know where there is still room and who is closest.
    "satellites": {"name": "Satellites", "cost": 65, "reqs": ["astronomy", "espionage"],
                   "victories": ("frontier",),
                   "eureka": {"id": "satellites_claims_20"}},
    "economics": {"name": "Economics", "cost": 35, "reqs": ["trade"],
                  "eureka": {"id": "market_built"}},
    # 0.56.20: 40 -> 30 (65 -> 50 in 0.45+ games). It gates Machinery, Wind
    # Power and Sanitation, so its price was a toll on the whole late tree.
    "engineering": {"name": "Engineering", "cost": 30, "reqs": ["construction", "apprenticeship"],
                    "eureka": {"id": "three_cities"}},
    "philosophy": {"name": "Philosophy", "cost": 60, "reqs": ["drama", "mathematics"],
                   "eureka": {"id": "library_amphitheater_built"}},
    "architecture": {"name": "Architecture", "cost": 15, "reqs": ["construction", "mysticism"],
                     "victories": ("science", "renown", "frontier"),
                     "eureka": {"id": "wonder_started"}},
    # Renown's own branch: Envoys that go further, and Builders that turn the
    # land beside wonders into Heritage Sites.
    # 37: a column later behind Rhetoric (0.56.4), the same 65 as before in 0.45+ games.
    "diplomacy": {"name": "Diplomacy", "cost": 37, "reqs": ["rhetoric", "currency"],
                  "victories": ("renown",),
                  "effect": {"envoy_charges": 1, "envoy_renown": 10},
                  "eureka": {"id": "diplomacy_envoy_built"}},
    # 0.41+ (city_projects games): cities can hold a Festival.
    "pageantry": {"name": "Pageantry", "cost": 35, "reqs": ["drama"],
                  "victories": ("renown",),
                  "eureka": {"id": "pageantry_amphitheater"}},
    # 0.41+ (improvement_upgrades games): Builders can upgrade a Farm, Mine,
    # Camp or Homestead (IMPROVEMENT_UPGRADES).
    "hydraulics": {"name": "Hydraulics", "cost": 30, "reqs": ["irrigation", "construction"],
                   "effect": {"improvement_upgrades": True},
                   "eureka": {"id": "hydraulics_five_improvements"}},
    "heritage": {"name": "Heritage", "cost": 35, "reqs": ["architecture"],
                 "victories": ("renown",),
                 "effect": {"heritage_sites": True},
                 "eureka": {"id": "heritage_two_improvements"}},
    "machinery": {"name": "Machinery", "cost": 45, "reqs": ["engineering"],
                  "victories": ("science", "renown", "frontier"),
                  "effect": {"prod_mult": 0.10},
                  "eureka": {"id": "queue_cleared"}},
    # Culture buildings make more culture and renown (like the Colosseum, and
    # adds to it). A late target for Renown players, and one rivals race for to
    # keep up with them.
    "printing_press": {"name": "Printing Press", "cost": 75, "reqs": ["machinery"],
                       "victories": ("renown", "frontier"),
                       "effect": {"renown_mult": 0.20},
                       "eureka": {"id": "printing_two_amphitheaters"}},
    # -- Renaissance -----------------------------------------------------------
    "medicine": {"name": "Medicine", "cost": 55, "reqs": ["philosophy"],
                 "eureka": {"id": "reviews_150pct_day"}},
    "banking": {"name": "Banking", "cost": 60, "reqs": ["economics", "mathematics"],
                "eureka": {"id": "gold_300"}},
    # Sanitation used to widen the full-value band by 15%, which only helped
    # someone doing more than their usual reviews. Now it's a boost for everyone.
    # 0.56.4: the land player's late techs, beside Sanitation. Railroads speeds
    # every unit, roads most of all; Finance's Stock Exchange grows the treasury.
    # 0.56.20: 65 -> 40 (125 -> 75 in 0.45+ games), about Machinery's price; at
    # 125 it cost as much as Sanitation and most players skipped it.
    "railroads": {"name": "Railroads", "cost": 40, "reqs": ["machinery", "road_building"],
                  "victories": ("frontier",),
                  "effect": {"move_amount": RAIL_MOVE_AMOUNT, "rail_roads": True},
                  "eureka": {"id": "rail_units_3"}},
    # 0.56.4: late but cheap. Builders put Wind Farms on highlands.
    # 0.56.18: beside Machinery (both need Engineering) rather than after it.
    # 0.56.20: 30 -> 20 (50 -> 35 in 0.45+ games).
    "wind_power": {"name": "Wind Power", "cost": 20, "reqs": ["engineering"],
                   "eureka": {"id": "wind_improvements_5"}},
    "finance": {"name": "Finance", "cost": 60, "reqs": ["banking"],
                "victories": ("frontier",),
                "eureka": {"id": "finance_bank"}},
    "sanitation": {"name": "Sanitation", "cost": 70, "reqs": ["medicine", "engineering"],
                   "victories": ("science", "renown", "frontier"),
                   "effect": {"review_mult": 0.25},
                    "eureka": {"id": "city_size_8"}},
    # The Science Victory's capstone. Its four prerequisites pull together 20
    # earlier technologies; Agriculture, Sailing and Architecture remain useful
    # optional branches rather than arbitrary victory taxes.
    "precision_oncology": {"name": "Chemistry", "cost": 80,   # shown as Chemistry since 0.56.23 (id kept)
                           "reqs": ["medicine", "engineering", "banking", "astronomy"],
                           "eureka": {"id": "techs_researched_18"}},
    # 0.52+ games (rules_052): Precision Oncology's Counter-intelligence on its
    # own, beside Espionage, so anyone can guard against Spies rather than only
    # the player about to win Science.
    "counter_intelligence": {"name": "Counterintelligence", "cost": 30, "reqs": ["espionage"],
                             "victories": ("science", "renown"),
                             "eureka": {"id": "counter_watchtowers_2"}},
    # 0.52+: the Opera House's own tech (it was Printing Press's), after the
    # Philosophy that gives Museums.
    # 0.56.4: from Heritage (was Philosophy), in Diplomacy's column.
    "music_theory": {"name": "Music Theory", "cost": 45, "reqs": ["heritage"],
                     "eureka": {"id": "music_amphitheaters_2"}},
    # 0.56.4: a column after Counterintelligence and Music Theory, for their wonders.
    "cryptography": {"name": "Cryptography", "cost": 30, "reqs": ["counter_intelligence"],
                     "eureka": {"id": "crypto_spy"}},
    "acoustics": {"name": "Acoustics", "cost": 30, "reqs": ["music_theory"],
                  "eureka": {"id": "acoustics_opera"}},
}

# Before 0.21, these Eurekas used collection history, vague conditions, or
# milestones that could not help the tech they were attached to. Existing games
# retain their original research costs and progress when clients update.
LEGACY_EUREKAS = {
    "pottery": "reviews_session_50",
    "mining": "reviews_session_100",
    "literacy": "library_built",
    "mysticism": "study_off_day",
    "calendar": "review_before_6am",
    "philosophy": "streak_7",
    "medicine": "leeches_rehabbed_5",
}

EUREKAS_021 = {
    "literacy": "science_today_20",
    "calendar": "study_days_2",
    "philosophy": "study_days_3",
    "medicine": "reviews_total_250",
}

EUREKAS_022 = {
    "mathematics": "retention_90_200",
    "astronomy": "no_lapse_100",
}

EUREKA_POOLS_023 = {
    "cartography": ("explored_80", "tiles_bought_5"),
    "calendar": ("target_days_2", "reviews_150pct_day_calendar"),
    "philosophy": ("library_amphitheater_built", "philosophy_buildings_4"),
}

# In 0.24+ every technology draws one of two distinct, thematic goals. IDs are
# unique to a technology, even when two goals inspect the same game statistic:
# finishing one goal must never discount an unrelated technology. The seed is
# shared by everyone in a match, so opponents receive the same draw.
EUREKA_POOLS = {
    "pottery": ("pottery_pace_tenth", "pottery_accuracy_tenth"),
    "agriculture": ("city_size_3", "agriculture_farm_built"),
    "mining": ("mining_pace_fifteen", "mining_mine_built"),
    "sailing": ("explored_60", "sailing_scout_built"),
    "writing": ("writing_retention_half", "writing_techs_3"),
    "masonry": ("settle_second_city", "masonry_builder_built"),
    "animal_husbandry": ("improvement_built", "animal_city_3"),
    "the_wheel": ("chopped_forest", "wheel_two_units"),
    "road_building": ("roads_explored_60", "roads_two_units"),
    "surveying": ("survey_claims_3", "survey_explored_35"),
    "cartography": EUREKA_POOLS_023["cartography"],
    "literacy": ("techs_researched_4", "literacy_two_cities"),
    "mysticism": ("monument_built", "mysticism_culture_25"),
    "construction": ("walls_built", "construction_two_buildings"),
    "currency": ("gold_100", "currency_two_cities"),
    "bronze_working": ("city_size_4", "bronze_mine_built"),
    "tactics": ("tactics_pillage", "tactics_two_warriors"),
    "irrigation": ("city_size_5", "irrigation_two_farms"),
    "hydraulics": ("hydraulics_five_improvements", "hydraulics_size_6"),
    "pageantry": ("pageantry_amphitheater", "pageantry_culture_200"),
    "calendar": EUREKA_POOLS_023["calendar"],
    "drama": ("culture_50", "drama_two_monuments"),
    "rhetoric": ("rhetoric_culture_40", "rhetoric_two_cities"),
    "apprenticeship": ("buildings_4", "apprenticeship_two_mines"),
    "trade": ("treasury_full", "trade_market_built"),
    "mathematics": ("retention_90_baseline", "mathematics_library_built"),
    "astronomy": ("no_lapse_baseline", "astronomy_explore_100"),
    "espionage": ("espionage_watchtower_built", "espionage_techs_8"),
    "satellites": ("satellites_claims_20", "satellites_explored_140"),
    "economics": ("market_built", "economics_gold_150"),
    "engineering": ("three_cities", "engineering_workshop_built"),
    "philosophy": EUREKA_POOLS_023["philosophy"],
    "architecture": ("wonder_started", "architecture_five_buildings"),
    "machinery": ("machinery_three_improvements", "machinery_workshop_built"),
    "medicine": ("reviews_150pct_day", "medicine_retention_92_baseline"),
    "banking": ("banking_gold_150", "banking_two_markets"),
    "sanitation": ("city_size_8", "sanitation_hospital_built"),
    "railroads": ("rail_units_3", "rail_claims_15"),
    "wind_power": ("wind_improvements_5", "wind_two_mines"),
    "cryptography": ("crypto_spy", "crypto_techs_14"),
    "acoustics": ("acoustics_opera", "acoustics_culture_200"),
    "finance": ("finance_bank", "finance_gold_250"),
    "printing_press": ("printing_two_amphitheaters", "printing_culture_120"),
    "diplomacy": ("diplomacy_envoy_built", "diplomacy_culture_100"),
    "heritage": ("heritage_two_improvements", "heritage_culture_80"),
    "precision_oncology": ("oncology_science_150", "oncology_hospital_observatory"),
}

# Secondary goals and the few replaced primary goals use a compact condition
# vocabulary. Existing pre-0.24 Eurekas continue through their old trigger code.
EUREKA_POOL_GOALS = {
    "pottery_pace_tenth": ("pace", 0.10),
    "pottery_accuracy_tenth": ("accuracy_pace", (0.10, 0.90)),
    "agriculture_farm_built": ("improvement", ("farm", 1)),
    "mining_pace_fifteen": ("pace", 0.15),
    "mining_mine_built": ("improvement", ("mine", 1)),
    "sailing_scout_built": ("unit", ("scout", 1)),
    "writing_retention_half": ("accuracy_pace", (0.50, 0.90)),
    "writing_techs_3": ("techs", 3),
    "masonry_builder_built": ("unit", ("builder", 1)),
    "animal_city_3": ("city_pop", 3),
    "wheel_two_units": ("units", 2),
    "roads_explored_60": ("explored", 60),
    "roads_two_units": ("units", 2),
    "survey_claims_3": ("claims", 3),
    "survey_explored_35": ("explored", 35),
    "literacy_two_cities": ("cities", 2),
    "mysticism_culture_25": ("resource", ("culture", 25)),
    "construction_two_buildings": ("buildings", 2),
    "currency_two_cities": ("cities", 2),
    "bronze_mine_built": ("improvement", ("mine", 1)),
    "tactics_pillage": ("pillaged", 1),
    "tactics_two_warriors": ("unit", ("sentry", 2)),
    "irrigation_two_farms": ("improvement", ("farm", 2)),
    "drama_two_monuments": ("building", ("monument", 2)),
    "rhetoric_culture_40": ("resource", ("culture", 40)),
    "rhetoric_two_cities": ("cities", 2),
    "apprenticeship_two_mines": ("improvement", ("mine", 2)),
    "trade_market_built": ("building", ("market", 1)),
    "mathematics_library_built": ("building", ("library", 1)),
    "astronomy_explore_100": ("explored", 100),
    "espionage_watchtower_built": ("building", ("watchtower", 1)),
    "espionage_techs_8": ("techs", 8),
    "satellites_claims_20": ("claims", 20),
    "satellites_explored_140": ("explored", 140),
    "economics_gold_150": ("resource", ("gold", 150)),
    "engineering_workshop_built": ("building", ("workshop", 1)),
    "architecture_five_buildings": ("buildings", 5),
    "machinery_three_improvements": ("improvements", 3),
    "machinery_workshop_built": ("building", ("workshop", 1)),
    "medicine_retention_92_baseline": ("accuracy_pace", (1.00, 0.92)),
    "banking_gold_150": ("resource", ("gold", 150)),
    "banking_two_markets": ("building", ("market", 2)),
    "sanitation_hospital_built": ("building", ("hospital", 1)),
    "printing_two_amphitheaters": ("building", ("amphitheater", 2)),
    "printing_culture_120": ("resource", ("culture", 120)),
    "diplomacy_envoy_built": ("unit", ("warrior", 1)),
    "diplomacy_culture_100": ("resource", ("culture", 100)),
    "heritage_two_improvements": ("improvements", 2),
    "heritage_culture_80": ("resource", ("culture", 80)),
    "oncology_science_150": ("today_resource", ("science", 150)),
    "oncology_hospital_observatory": ("building_all", ("hospital", "observatory")),
}


# 0.37+: a harder set, scaled to where each tech sits in the tree. Measured in
# simulated games, too many of the 0.24 goals were already met the moment
# their tech could be researched (a size-5 city for Craftsmanship, 140 tiles
# explored for Satellites), and Astronomy's run of a whole day's cards in a row
# was close to impossible. Study goals climb with depth (a run of 15 correct,
# then 20, 30, 40; a quarter of your usual reviews up to one and a half days'
# worth), and game goals ask for something you have to set out to do.
EUREKA_POOLS_037 = {
    "pottery": ("pottery_quarter_day", "pottery_run_15"),
    "agriculture": ("agriculture_size_3", "agriculture_farm"),
    "mining": ("mining_third_day", "mining_mine"),
    "sailing": ("sailing_explore_40", "sailing_natural_wonder"),
    "masonry": ("masonry_two_cities", "masonry_builder"),
    "writing": ("writing_accuracy_half", "writing_run_20"),
    "animal_husbandry": ("husbandry_camp", "husbandry_three_improvements"),
    "the_wheel": ("wheel_chop", "wheel_three_units"),
    "bronze_working": ("bronze_two_mines", "bronze_two_chops"),
    "tactics": ("tactics_pillage", "tactics_two_warriors"),
    "construction": ("construction_walls", "construction_three_buildings"),
    "currency": ("currency_gold_150", "currency_three_cities"),
    "irrigation": ("irrigation_farms", "irrigation_target_2"),
    "literacy": ("literacy_library", "literacy_accuracy"),
    "mysticism": ("mysticism_monument", "mysticism_streak_3"),
    "road_building": ("roads_two_scouts", "roads_three_units"),
    "hydraulics": ("hydraulics_five_improvements", "hydraulics_size_6"),
    "pageantry": ("pageantry_amphitheater", "pageantry_culture_200"),
    "surveying": ("survey_claims_4", "survey_explore_100"),
    "apprenticeship": ("apprentice_four_buildings", "apprentice_four_improvements"),
    "architecture": ("architecture_wonder", "architecture_five_buildings_t"),
    "calendar": ("calendar_target_3", "calendar_pace_150"),
    "cartography": ("carto_explore_180", "carto_claims_8"),
    "drama": ("drama_culture_100", "drama_monuments"),
    "rhetoric": ("rhetoric_culture_80", "rhetoric_three_cities"),
    "mathematics": ("math_accuracy_full", "math_library_and_market"),
    "trade": ("trade_treasury", "trade_market"),
    "astronomy": ("astronomy_run_30", "astronomy_explore_220"),
    "diplomacy": ("diplomacy_envoy", "diplomacy_culture_150"),
    "economics": ("economics_market", "economics_gold_300"),
    "engineering": ("engineering_four_cities", "engineering_workshop"),
    "espionage": ("espionage_watchtower", "espionage_pace_125"),
    "heritage": ("heritage_four_improvements", "heritage_culture_150"),
    "philosophy": ("philosophy_library_amphitheater", "philosophy_six_buildings"),
    # 0.56.4: was 350 gold, more than the 300 treasury holds before a Bank (Banking's own building).
    "banking": ("banking_treasury", "banking_four_cities"),
    "machinery": ("machinery_five_improvements", "machinery_four_units"),
    "medicine": ("medicine_run_40", "medicine_accuracy_92"),
    "satellites": ("satellites_claims", "satellites_explore_300"),
    "precision_oncology": ("oncology_science_day", "oncology_hospital_and_observatory"),
    "printing_press": ("printing_three_amphitheaters", "printing_culture_200"),
    "sanitation": ("sanitation_hospital", "sanitation_size_10"),
    "counter_intelligence": ("counter_watchtowers_2", "counter_techs_12"),
    "music_theory": ("music_amphitheaters_2", "music_culture_150"),
    "railroads": ("rail_units_5", "rail_claims_30"),
    "wind_power": ("wind_improvements_8", "wind_three_mines"),
    "cryptography": ("crypto_two_spies", "crypto_techs_16"),
    "acoustics": ("acoustics_two_operas", "acoustics_culture_250"),
    "finance": ("finance_two_banks", "finance_gold_400"),
}

EUREKA_POOL_GOALS.update({
    "counter_watchtowers_2": ("building", ("watchtower", 2)),
    "counter_techs_12": ("techs", 12),
    "music_amphitheaters_2": ("building", ("amphitheater", 2)),
    "music_culture_150": ("resource", ("culture", 150)),
    "pottery_quarter_day": ("pace", 0.25),
    "pottery_run_15": ("run", 15),
    "agriculture_size_3": ("city_pop", 3),
    "agriculture_farm": ("improvement", ("farm", 1)),
    "mining_third_day": ("pace", 0.33),
    "mining_mine": ("improvement", ("mine", 1)),
    "sailing_explore_40": ("explored", 40),
    "sailing_natural_wonder": ("natural_wonders", 1),
    "masonry_two_cities": ("cities", 2),
    "masonry_builder": ("unit", ("builder", 1)),
    "writing_accuracy_half": ("accuracy_pace", (0.50, 0.90)),
    "writing_run_20": ("run", 20),
    "husbandry_camp": ("improvement", ("camp", 1)),
    "husbandry_three_improvements": ("improvements", 2),     # was 3: rarely met before the tech was bought
    "wheel_chop": ("chopped", 1),
    "wheel_three_units": ("units", 3),
    "bronze_two_mines": ("improvement", ("mine", 2)),
    "bronze_two_chops": ("chopped", 2),
    "construction_walls": ("building", ("walls", 1)),
    "construction_fortify": ("fortified", 1),      # construction_walls in 0.47+ games (no Walls)
    "construction_three_buildings": ("buildings", 3),
    "currency_gold_150": ("resource", ("gold", 150)),
    "currency_three_cities": ("cities", 3),
    "irrigation_farms": ("improvement", ("farm", 2)),
    "irrigation_target_2": ("target_days", 2),
    "hydraulics_five_improvements": ("improvements", 5),
    "hydraulics_size_6": ("city_pop", 6),
    "pageantry_amphitheater": ("building", ("amphitheater", 1)),
    "pageantry_culture_200": ("resource", ("culture", 200)),
    "literacy_library": ("building", ("library", 1)),
    "literacy_accuracy": ("accuracy_pace", (0.75, 0.90)),
    "mysticism_monument": ("building", ("monument", 1)),
    "mysticism_streak_3": ("streak", 3),
    "roads_two_scouts": ("unit", ("scout", 2)),
    "roads_three_units": ("units", 3),
    "survey_claims_4": ("claims", 4),
    "survey_explore_100": ("explored", 100),
    "apprentice_four_buildings": ("buildings", 4),
    "apprentice_four_improvements": ("improvements", 4),
    "architecture_wonder": ("wonders", 1),
    "architecture_five_buildings_t": ("buildings", 5),
    "calendar_target_3": ("target_days", 3),
    "calendar_pace_150": ("pace", 1.50),
    "carto_explore_180": ("explored", 180),
    "carto_claims_8": ("claims", 8),
    "drama_culture_100": ("resource", ("culture", 100)),
    "drama_monuments": ("building", ("monument", 2)),
    "crypto_spy": ("unit", ("spy", 1)),
    "crypto_techs_14": ("techs", 14),
    "crypto_two_spies": ("unit", ("spy", 2)),
    "crypto_techs_16": ("techs", 16),
    "acoustics_opera": ("building", ("opera_house", 1)),
    "acoustics_culture_200": ("resource", ("culture", 200)),
    "acoustics_two_operas": ("building", ("opera_house", 2)),
    "acoustics_culture_250": ("resource", ("culture", 250)),
    "wind_improvements_5": ("improvements", 5),
    "wind_two_mines": ("improvement", ("mine", 2)),
    "wind_improvements_8": ("improvements", 8),
    "wind_three_mines": ("improvement", ("mine", 3)),
    "rail_units_3": ("units", 3),
    "rail_claims_15": ("claims", 15),
    "rail_units_5": ("units", 5),
    "rail_claims_30": ("claims", 30),
    "finance_bank": ("building", ("bank", 1)),
    "finance_gold_250": ("resource", ("gold", 250)),
    "finance_two_banks": ("building", ("bank", 2)),
    "finance_gold_400": ("resource", ("gold", 400)),
    "rhetoric_culture_80": ("resource", ("culture", 80)),
    "rhetoric_three_cities": ("cities", 3),
    "math_accuracy_full": ("accuracy_pace", (1.00, 0.90)),
    "math_library_and_market": ("building_all", ("library", "market")),
    "trade_treasury": ("treasury_full", None),
    "banking_treasury": ("treasury_full", None),
    "trade_market": ("building", ("market", 1)),
    "astronomy_run_30": ("run", 30),
    "astronomy_explore_220": ("explored", 220),
    "diplomacy_envoy": ("unit", ("warrior", 1)),
    "diplomacy_culture_150": ("resource", ("culture", 150)),
    "economics_market": ("building", ("market", 1)),
    "economics_gold_300": ("resource", ("gold", 300)),
    "engineering_four_cities": ("cities", 4),
    "engineering_workshop": ("building", ("workshop", 1)),
    "espionage_watchtower": ("building", ("watchtower", 1)),
    "espionage_pace_125": ("pace", 1.25),
    "heritage_four_improvements": ("improvements", 4),
    "heritage_culture_150": ("resource", ("culture", 150)),
    "philosophy_library_amphitheater": ("building_all", ("library", "amphitheater")),
    "philosophy_six_buildings": ("buildings", 6),
    "banking_gold_350": ("resource", ("gold", 350)),
    "banking_four_cities": ("cities", 4),
    "machinery_five_improvements": ("improvements", 5),
    "machinery_four_units": ("units", 4),
    "medicine_run_40": ("run", 40),
    "medicine_accuracy_92": ("accuracy_pace", (1.00, 0.92)),
    "satellites_claims": ("claims", 20),
    "satellites_explore_300": ("explored", 300),
    "oncology_science_day": ("today_resource", ("science", 150)),
    "oncology_hospital_and_observatory": ("building_all", ("hospital", "observatory")),
    "printing_three_amphitheaters": ("building", ("amphitheater", 3)),
    "printing_culture_200": ("resource", ("culture", 200)),
    "sanitation_hospital": ("building", ("hospital", 1)),
    "sanitation_size_10": ("city_pop", 10),
})
assert set(EUREKA_POOLS_037) == set(TECHS), "every tech needs its 0.37 Eureka goals"


def match_eureka(seed, tech_id, pools=None):
    options = (pools or EUREKA_POOLS)[tech_id]
    digest = hashlib.sha256((str(seed) + ":" + tech_id).encode("utf-8")).digest()
    return options[int.from_bytes(digest[:4], "big") % len(options)]


def reviews_for_medicine_eureka(baseline):
    """150% of the baseline frozen when the player joined the game."""
    return (3 * max(1, int(baseline)) + 1) // 2


def eureka_target(empire, eureka_id):
    """A player's exact review threshold for a baseline-scaled goal."""
    baseline = max(1, int(empire.get("baseline") or 1))
    if eureka_id in ("reviews_150pct_day", "reviews_150pct_day_calendar"):
        return reviews_for_medicine_eureka(baseline)
    if eureka_id in ("retention_90_baseline", "no_lapse_baseline"):
        return baseline
    goal = EUREKA_POOL_GOALS.get(eureka_id)
    if goal and goal[0] in ("pace", "accuracy_pace"):
        fraction = goal[1][0] if goal[0] == "accuracy_pace" else goal[1]
        return max(1, math.ceil(fraction * baseline))
    if goal and goal[0] == "today_resource":
        item, amount = goal[1]
        return amount * (DOUBLE_SCIENCE if item == "science" and empire.get("double_science") else 1)
    return None


# A building raised on top of another instead of beside it. The tile goes on
# counting as what it stands on, so a Watchtower carrying a Satellite still
# supports the Royal Observatory next door and still discounts land upkeep.
BUILDING_STANDS_ON = {"satellite": "watchtower"}


def stands_on(building_id):
    """Every structure a tile holding `building_id` counts as, itself included."""
    out = []
    while building_id and building_id not in out:
        out.append(building_id)
        building_id = BUILDING_STANDS_ON.get(building_id)
    return tuple(out)


def eureka_id(empire, tech_id):
    eid = _eureka_id(empire, tech_id)
    if empire.get("pillage") and eid in ("construction_walls", "walls_built"):
        return "construction_fortify"      # 0.47+ games have no Walls building
    return eid


def _eureka_id(empire, tech_id):
    spec = TECHS[tech_id]
    if not empire.get("tangible_eurekas") and tech_id in LEGACY_EUREKAS:
        return LEGACY_EUREKAS[tech_id]
    if not empire.get("challenging_eurekas") and tech_id in EUREKAS_021:
        return EUREKAS_021[tech_id]
    if not empire.get("random_eurekas"):
        if tech_id in EUREKAS_022:
            return EUREKAS_022[tech_id]
        return (spec.get("eureka") or {}).get("id")
    if empire.get("tiered_eurekas"):
        return match_eureka(empire.get("eureka_seed"), tech_id, EUREKA_POOLS_037)
    if empire.get("full_eureka_pools"):
        return match_eureka(empire.get("eureka_seed"), tech_id)
    if tech_id in ("pottery", "mining"):
        return None
    if tech_id in EUREKA_POOLS_023:
        return match_eureka(empire.get("eureka_seed"), tech_id, EUREKA_POOLS_023)
    return (spec.get("eureka") or {}).get("id")

# The Helix Institute turns standing into funded work: each night it spends
# culture from the treasury and hands the production to the city that built it.
# A percentage off the trial was the old effect and could never pay for itself
# (see the Laboratory), whereas this gives a Science player somewhere to put the
# culture they accumulate and never spend -- about 335 by day 7 and 832 by day
# 14, against a trial costing 180 and 414. The nightly cap stops a hoarded pile
# being dumped into the trial in one go.
HELIX_CULTURE_PER_DAY = 60     # culture the Institute spends per use
HELIX_CULTURE_TO_SCI = 4.0     # culture per point of science (0.56.24: was 2; unlimited uses at 2 let a Science
                               # player's idle culture decide the race: 38% of bot wins, 12% for those without it)
# Times a day Stanford University can turn culture into science (None: as often as
# you have the culture). Unlimited, a Science player's otherwise idle culture made
# Science win 38% of bot games and Science players without it win 12%.
HELIX_USES_PER_DAY = None
# 0.56.24 games (science_rework): science changes resource with the era. The Library
# keeps the base rules; the Observatory and Hospital make 25% more from reviews
# (rounded to a clean 0.05); the Research Lab makes nothing from reviews and turns
# gold into science instead, LAB_GOLD_PER_DAY a Lab a day, at LAB_COST_REWORK
# production; Stanford University keeps culture. The Trial costs 10% more (25% left
# Science at 25% of bot wins, the normal price at 39%; 10% gives 35/33/32).
SCIENCE_REWORK_MULT = 1.25
SCIENCE_REWORK_TRIAL_MULT = 1.10
LAB_GOLD_PER_DAY = 60          # gold each Research Lab can turn into science a day
LAB_GOLD_PER_SCIENCE = 3.0
LAB_COST_REWORK = 240

# ---------------------------------------------------------------------------
# Wonders
#
# Everyone can build every wonder and every completed copy grants its trait.
# First completion is still recorded for the map and history, but no longer
# controls the permanent bonus.
# ---------------------------------------------------------------------------

WONDER_VICTORY_COUNT = 5        # legacy target for games created before 0.9
WONDER_COST_BASE_DAYS = 7       # wonder costs are tuned for this game length and scale with it
WONDER_COST_STEP = 0.08         # each wonder you already own makes your next one this much dearer
# Wonder costs were halved: at full price about half a wonder got built in a
# 7-day game, too late to matter.
WONDER_GOLD_MIN_PROGRESS = 0.5  # gold can only finish a wonder that's at least this far built
WONDER_COPY_PENALTY = 0.0      # copies remain useful now that wonders support, rather than decide, victories
WONDER_CULTURE_PER_DAY = 0.0   # only Renown-oriented wonders create renown
# Renown from the ground around wonders: a worked tile next to a natural wonder
# (or the wonder's own tile), or next to one of your finished wonders, pays this
# much renown every time tiles pay (each 10% of your reviews). Renown only, not
# spendable culture: as culture, Frontier bots turned it into land.
# 0.25 (about 2.5 renown a day for each such tile worked). At 1.0, once Renown
# bots bought and worked these tiles (about 5 each) they won 22 of 40 simulated
# games, some by day 6 of 14; at 0.5, 24. With land at 2 + 0.05 below, the
# three victories split 12 / 15 / 13 of 40 (Frontier / Renown / Science).
# Whole numbers since 0.38 (decimals read oddly on the map), with the renown
# target raised to match: see PROVINCE_OBJECTIVES_RENOWN_TARGET_MULT.
NATURE_TILE_CULTURE = 1
WONDER_TILE_CULTURE = 1         # per finished wonder beside the tile, up to two
WONDER_TILE_CULTURE_MAX = 2
WONDER_RACE_REFUND = 1.0       # a simultaneous loser gets all invested production back

# Wonder sites. A wonder can be built by any city, on a tile that city can use:
# owned, 2-3 tiles away, and matching the wonder's placement rule. The varied
# rules reward settling in different terrain without reserving pre-placed sites
# for particular players. Because only 5 of 6 wonders are needed, one awkward
# constraint never makes the victory impossible.
#
# While a wonder is being built, a rival who takes its tile puts it on hold (its
# production is kept); fortifying the tile is the only protection, not Walls or
# working it. A finished wonder's tile is safe for good.
# A city's buildings go in its own land: tiles you own that it can work, so
# within 2 of it (where two cities' land overlaps, either may build there).
# BUILDING_SITE_RANGE is only used by the old province objectives. Wonders keep
# their 2-3 tile rule.
BUILDING_SITE_RANGE = (1, 2)
BUILDING_SITE_MAX = None        # 0.56.10: any tile of the city's own land (was 2 tiles, CITY_WORK_RADIUS)
WONDER_SITE_RANGE = (2, 3)
WONDER_SITE_RANGE_PAR = (1, 3)   # 0.44+ (prod_par): anywhere in the city's reach; the adjacency rules are hard enough

WONDERS = {
    "great_library": {
        "name": "Great Library", "cost": 49, "tech": "literacy",
        "victories": ("science",),
        "placement": {"terrain": ("plains", "grassland", "savanna"),
                      "adjacent_building": ("library",)},
        # Science for doing your usual reviews, the same for every deck. It was
        # +0.2 per correct review: about 18 a day, but more for big days.
        # Named for the Library, so it works like one: it makes every Library you
        # own better, instead of paying a flat daily amount unrelated to them.
        # The three Eurekas are the library's collected knowledge, granted once.
        "effect": {"library_science_mult": 0.30, "free_eurekas": 3},
    },
    "pyramid_of_retention": {
        "name": "Pyramids of Giza", "cost": 53, "tech": "construction",
        "victories": ("frontier",),
        "placement": {"terrain": ("desert", "badlands", "plains", "hills"),
                      "adjacent_building": ("granary",)},
        "effect": {"settler_discount": 0.15, "settler_growth_cut": 0.5},
    },
    # 0.44+ games (GATED_WONDERS): an early wonder for growth. Next to a Farm,
    # it makes every city need a quarter less food for its next citizen.
    "hanging_gardens": {
        "name": "Hanging Gardens", "cost": 46, "tech": "agriculture",
        "victories": ("frontier", "renown"),
        "placement": {"terrain": ("grassland", "plains", "savanna", "marsh"),
                      "adjacent_any": ({"improvement": ("farm",)},)},
        "effect": {"growth_food_cut": 0.25},
    },
    "the_metronome": {
        "name": "Angkor Wat", "cost": 47, "tech": "mysticism",
        "victories": ("renown",),
        "placement": {"terrain": ("forest", "marsh"),
                      "adjacent_building": ("monument", "amphitheater")},
        # Pays every day the streak is kept (half your usual reviews), and more
        # the longer it runs: daily_renown + streak_renown per streak day, up to
        # CULTURE_STREAK_CAP days. The old flat 8 only on full-target days was
        # about 30 renown in a 7-day game, and nothing on a day you fell short.
        # Games from 0.63 (cheap_works) use only works_discount: Works cost that
        # share less culture. Older games use only the streak part
        # (state._angkor_rules).
        "effect": {"streak_insurance": 1, "daily_renown": 5, "streak_renown": 3, "works_discount": 1.0 / 3},
    },
    "colossus": {
        "name": "Colossus", "cost": 44, "tech": "pottery",
        "victories": ("frontier",),
        # The waterfront, not only the water: a coast tile, or land on a river
        # or the shoreline. Coast alone left 55% of capitals with no site in
        # range at all; this gives 90% of them one (about 8 tiles each).
        "placement": {"shore": True, "adjacent_building": ("granary",)},
        "effect": {"claim_discount": 0.15},
    },
    "oracle_of_recall": {
        "name": "Oracle of Delphi", "cost": 51, "tech": "mysticism",
        "victories": ("science",),
        "placement": {"terrain": ("hills", "mountain", "forest"), "adjacent_building": ("library",)},
        "effect": {"eureka_bonus": 0.20},
    },
    "big_ben": {
        "name": "Big Ben", "cost": 60, "tech": "economics",
        "victories": ("renown", "frontier"),
        "placement": {"river": True, "adjacent_building": ("market",)},
        "effect": {"gold_interest": 0.05},
    },
    "helix_institute": {
        "name": "Stanford University", "cost": 56, "tech": "medicine",   # 0.56.4: was the Helix Institute (id kept)
        "victories": ("science",),
        # Anchored on the Library, like the Observatory, so the science path
        # clusters into one district. It used to want a Hospital, which sits
        # behind an Aqueduct and two fresh-water gates: 306 production of
        # plumbing, and only 6% of capitals could reach the Institute at all.
        "placement": {"adjacent_building": ("library",)},
        "effect": {"science_per_correct": 0.15, "culture_to_sci": HELIX_CULTURE_PER_DAY},
    },
    "grand_forum": {
        "name": "Colosseum", "cost": 54, "tech": "drama",
        "victories": ("renown",),
        "placement": {"terrain": ("plains", "grassland", "savanna"),
                      "adjacent_building": ("amphitheater",)},
        "effect": {"renown_mult": 0.15},
    },
    # The whole map, live: every tile is in sight, so rival borders, cities
    # and units show as they change without a unit anywhere near them. The
    # Satellite's upgrade -- it shows rival borders; this shows everything --
    # so it needs one beside it and the same tech. Priced like the other
    # wonders; the Watchtower and Satellite underneath are the real cost.
    "mappa_mundi": {
        "name": "Kennedy Space Center", "cost": 48, "tech": "satellites",
        "victories": ("frontier",),
        "placement": {"adjacent_building": ("satellite",)},
        "effect": {"reveal_map": True},
    },
    # 0.56.4: late wonders for the new techs.
    # Works games (GATED_WONDERS): every Archive, Museum and Opera House holds
    # one more Work of each kind it holds (state.city_work_slots).
    "sydney_opera_house": {
        "name": "Sydney Opera House", "cost": 62, "tech": "acoustics",
        "victories": ("renown",),
        "placement": {"water_access": True, "adjacent_building": ("opera_house",)},
        "effect": {"works_slot_bonus": 1},
    },
    # Spy-mission games: rival Intelligence Bureaus neither catch your Spies
    # (server _take_mission) nor show them (state.hide_spies).
    "pentagon": {
        "name": "The Pentagon", "cost": 58, "tech": "cryptography",
        "victories": ("science", "renown", "frontier"),
        "placement": {"adjacent_building": ("intel_bureau",)},
        "effect": {"spy_bureau_immune": True},
    },
    # Every unit you build starts with its full store of steps (state.starting_steps).
    "transcontinental_railway": {
        "name": "Transcontinental Railway", "cost": 64, "tech": "railroads",
        "victories": ("frontier",),
        "placement": {"terrain": ("plains", "grassland", "savanna", "desert"),
                      "adjacent_building": ("workshop",)},
        "effect": {"full_steps_new_units": True},
    },
    "meridian_observatory": {
        "name": "Royal Observatory", "cost": 52, "tech": "cartography",
        "victories": ("frontier",),
        "placement": {"terrain": ("hills", "mountain", "badlands"),
                      "adjacent_building": ("watchtower",)},
        "effect": {"claim_radius_bonus": 1},
    },
}

# ---------------------------------------------------------------------------
# Units (soft conflict only -- nothing here can capture a city)
# ---------------------------------------------------------------------------

# move      base used to size the unit's saved-step limit (move * MOVE_STORE_MULT)
# per_tick  steps gained every MOVE_TICK_FRACTION of your usual daily reviews
# sight     how far the unit reveals around every tile it passes through
# lifetime_steps  steps it can take in all before it's gone. With sight 2, a Scout
#           reveals about 115 new tiles over its lifetime: roughly a fifth of a
#           2-player map and less than a tenth of a 6-player one. Without a limited
#           lifetime and sight radius, one Scout could expose most of the map.
UNITS = {
    "settler": {"name": "Settler", "cost": 80, "move": 2, "per_tick": 1, "sight": 2,
                "victories": ("frontier",),
                "tech": None, "role": "settle"},
    "builder": {"name": "Builder", "cost": 50, "move": 2, "per_tick": 1, "sight": 2,
                "tech": None, "role": "improve", "charges": 2},
    "scout":   {"name": "Scout",   "cost": 30, "move": 3, "per_tick": 2, "sight": 2,
                "tech": None, "role": "explore", "lifetime_steps": 30},
    # Kept under the legacy "warrior" id so units in existing saves become
    # Envoys instead of turning into unknown/broken units after the update.
    "warrior": {"name": "Envoy", "cost": 60, "move": 2, "per_tick": 1, "sight": 2,
                "victories": ("renown",),
                "tech": "rhetoric", "role": "envoy", "charges": 3},
    # Display name "Warrior"; the id "warrior" was taken years ago by the Envoy,
    # which is a renown unit and not a fighter. Escorts the Frontier path: it
    # takes rival units that come within CAPTURE_RADIUS, twice, then it is spent.
    "sentry": {
        # 0.56.23: 45 -> 60 (every game); at 45 it cost less than a Builder and
        # cheap Warriors were spammed for pillaging.
        "name": "Warrior", "cost": 60, "move": 2, "per_tick": 1, "sight": 2,
        "victories": ("frontier",), "tech": "bronze_working", "role": "capture",
        "charges": 2,
    },
    "outpost": {"name": "Outpost", "cost": 35, "move": 3, "per_tick": 1, "sight": 2,
                "victories": ("frontier",),
                "tech": "cartography", "role": "outpost"},
    # 0.45+ games: what a Covert Operation finishes into (never built directly).
    # Fast but short-sighted; it acts when it steps onto a rival's capital, and
    # other players only see it within SPY_REVEAL_RADIUS of their Watchtowers,
    # where a Warrior can catch it.
    "spy": {"name": "Spy", "cost": 0, "move": 3, "per_tick": 2, "sight": 1,
            "tech": "espionage", "role": "spy", "from_project": True},
}

# Movement is earned by reviewing, like everything else: a normal day of reviews
# is ten handouts (QUICK_STEP_MULT says how big), and there is no daily limit.
MOVE_TICK_FRACTION = 0.10
TILE_PAYOUTS_MAX = 1000      # tile payouts a day: no real limit (a quarter each past QUARTER_PACE)
RIVER_MOVE_COST = 0.5        # a river tile, once Sailing teaches you to use them
SIM_MORE_RESOURCES = 1       # tools/race_sim plays 0.59 maps (0 for the first seven resources)
SIM_LOOP = 1                 # tools/race_sim plays 0.69 maps, joined east to west (0 for maps with edges)
SIM_NEW_LANDS = 1            # tools/race_sim plays 0.64 land, sailing, floods and quick units (0 for before)
SIM_WONDER_GROUND = 1        # tools/race_sim plays 0.66 maps (0 for wonders on any land)
SIM_WONDER_LAND = 1          # tools/race_sim plays 0.64 wonder bonuses (0 for the ones before)
SIM_MORE_WONDERS = 1         # tools/race_sim plays 0.58 maps (0 for the first 12 natural wonders)
SIM_BORDER_RIVERS = 1        # tools/race_sim plays 0.57 maps (0 for rivers through tiles)
# 0.57+ maps run rivers along the sides of tiles. A tile beside one on any side is
# "beside a river" (sites, fresh water, Sailing); a "river tile" (gold, Irrigation,
# Big Ben) has water on this many. There are then as many as there were before.
RIVER_TILE_SIDES = 2
ROAD_MOVE_COST = 1           # stepping ONTO your road from open ground
ROAD_LINK_COST = 0.25        # ...and each tile along it once you are on it (0.53: it
                             # was 0, so a whole network crossed for one step)
# 0.53 (every game): movement felt slow before The Wheel, so each handout gives
# 25% more steps (1.25, Scouts 2.5). Bigger handouts rather than more of them:
# in games before 0.51 worked tiles pay on the same beat, and more frequent
# handouts would have raised their income too. Paid for by roads (ROAD_LINK_COST).
STEP_AMOUNT_MULT = 1.25
# Every game: moves go by your own average, so a usual day of reviews is the same
# number of moves for everyone (25; Scouts and Spies 50), a little with every card,
# and they never stop. 0.66 paid twice this, which left The Wheel, roads and
# Railroads with nothing to do: the speed is worked up to instead. (Before, a day stopped at 25 handouts, and 0.64 games gave
# big reviewers extra: at 1,000 cards a day the moves ran out after 375.)
QUICK_STEP_MULT = 2.0
QUICK_SCOUT_STEPS = 24       # more steps in a Scout's life there: about as many days
# Sailing takes any unit over shallow water and lakes there; this tech, over deep water.
SEA_MOVE_COST = 1
# A Scout laying a road keeps to land while that takes at most this many times the
# moves of the quickest way: a road over water is a gap every later unit pays for.
LAND_DETOUR = 1.5
DEEP_SEA_TECH = "cartography"
MOVE_STORE_MULT = 8          # a unit can bank up to move * this many steps
MOUNTAIN_SIGHT_BONUS = 1     # extra sight for a unit standing on a mountain

# Envoys may conduct one mission at each city. Foreign missions pay more because
# reaching a rival city requires exploration and review-earned travel.
# Raised from 8 / 12 for 0.36: a whole Envoy (3 missions, 60 production) was
# worth at most 36 renown, 7% of a 10-day target, so it barely helped.
# Lowered from 20 / 35 (and Diplomacy's +15 to +10): with Diplomacy one Envoy
# could bring in 200 renown, nearly half a 7-day target. At 15 / 25 Renown won
# 34% of 360 simulated games instead of 38%, at the same renown target.
ENVOY_OWN_RENOWN = 15
ENVOY_FOREIGN_RENOWN = 25
# 0.45+ games (dear_techs): Envoys are worth more and culture buildings a little
# less, so Renown leans on missions (and the roads to reach rivals) more than tiles.
ENVOY_OWN_RENOWN_045 = 20
ENVOY_FOREIGN_RENOWN_045 = 35
CULTURE_RATE_045 = {"monument": 0.125, "amphitheater": 0.25, "hall_of_records": 0.35}

# ---------------------------------------------------------------------------
# Works (0.49+ games, `works`). Culture is a currency: it buys Works of Writing
# and Art (and Envoys), and Renown comes from what it buys, not from culture
# itself. A Work earns Renown on every tile tick (each 10% of your usual
# reviews) while it has a slot: Archives hold Writing, Museums hold Art, and
# the capital holds one of each. Ticks pay at the tile production pace: in
# full up to your usual day's reviews, half past it. Whole numbers on the
# scale tiles pay (a tile 1-2, an improved one 3-7), so a Work of Art earns
# 40 Renown on a usual day. Each Work you own makes the next of its kind dearer.
WORKS = {
    "writing": {"name": "Writing", "cost": 60, "cost_step": 15, "renown": 2, "slot": "writing_slots"},
    "art": {"name": "Art", "cost": 120, "cost_step": 30, "renown": 6, "slot": "art_slots"},     # 0.56.15: was 4
}
CAPITAL_WORK_SLOTS = {"writing_slots": 1, "art_slots": 1}   # before 0.56.19; now the Royal Gallery's
ENVOY_CULTURE_COST = 80          # an Envoy bought outright with culture
# Builders' Renown improvements, paid per tick while a citizen works the tile.
# 0.49+ splits the old Heritage Site in two: a Heritage Site beside one of your
# own finished wonders, a National Park beside a natural wonder.
# 0.56.4: +1 and +2 (they were +3 and +5): several sites on one wonder's
# ring added up to a lot of renown a payout.
HERITAGE_RENOWN_049 = 1
NATIONAL_PARK_RENOWN = 2
# A Spy at a rival's capital steals their best Work of Art when the rival's
# nearest victory is Renown and the thief has a free Art slot (else it
# silences their Renown, as before). Once a day per victim.
SPY_ART_PER_DAY = 1
# The Renown target for works games, times the 0.48 one (re-set from the MC).
RENOWN_TARGET_MULT_049 = 0.70    # 600 / 1000 / 1500. 0.50 (Palace +3): MC 31/34/35 (0.65 gave 31/37/32). Before the Palace 0.65 gave 33/29/38 (1.0: 37/12/51)
SIM_WORKS = 1       # tools/race_sim plays works games (0 for the 0.48 rules)
SIM_WHEEL_STEPS = 1  # tools/race_sim plays 0.51 Wheel games (0 for the 0.50 rules)
SIM_RULES_052 = 1    # tools/race_sim plays 0.52 games (0 for the 0.51 rules)
SIM_HALF_PAST_DAY = 1    # tools/race_sim plays 0.54 games (0 for the 0.53 rules)
# Names for Works, dealt in order from the game seed.
WORK_TITLES = {
    "writing": ["The Long Remembering", "Notes on the River", "A Ledger of Stars", "The Quiet Almanac",
                "Letters from the Ford", "On Forgetting", "The Salt Road Chronicle", "Verses for the Harvest",
                "The Lamplighter's Diary", "A Treatise on Tides", "The Book of Small Hours",
                "Songs of the Hill Country", "The Cartographer's Daughter", "Marginalia", "The Hundred Days"],
    "art": ["The Weaver at Dawn", "Storm over the Delta", "Portrait of a Scholar", "The Green Fresco",
            "Bronze Horse", "The Ash Garden", "Still Life with Lamps", "The Harbour at Night",
            "Mosaic of the Four Winds", "The Sleeping Lion", "Bridge in Autumn", "The Gilded Map",
            "Dancer in Blue", "The Old Orchard", "Marble Muse"],
}

# Builders spend a charge on the tile they stand on: improve it, chop its forest,
# or help build a wonder there. Improvements and chopped forests belong to the
# tile, not the player, so a tile that's taken keeps its farm.
# Tile yields are small next to reviews (a usual day is ~100 production), so an
# improvement's bonus is a few points a day, not the +1 of a terrain difference.
IMPROVEMENTS = {
    "farm": {"name": "Farm", "terrain": ("grassland", "plains", "savanna", "marsh"), "food": 3},
    "mine": {"name": "Mine", "terrain": ("hills", "badlands"), "prod": 3},
    "camp": {"name": "Camp", "terrain": ("forest", "savanna"), "gold": 3},
    # A little of everything, for the in-between ground.
    # Shown as the Homestead; the id stays so saved games keep their tiles.
    "plantation": {"name": "Homestead", "terrain": ("marsh", "savanna"),
                   "food": 1, "prod": 1, "gold": 1},
    # Renown rather than a yield, and only beside a wonder (see check_improve).
    "heritage": {"name": "Heritage Site", "tech": "heritage", "renown": 1,
                 "terrain": ("grassland", "plains", "savanna", "marsh", "forest", "hills",
                             "highland", "desert", "badlands", "tundra")},
    # 0.49+ games (works): the Heritage Site's twin beside a natural wonder.
    "national_park": {"name": "National Park", "tech": "heritage", "renown": NATIONAL_PARK_RENOWN,
                      "terrain": ("grassland", "plains", "savanna", "marsh", "forest", "hills",
                                  "highland", "desert", "badlands", "tundra")},
    # 0.56.4: Wind Power's improvement, for the highlands nothing else improved.
    # 0.64+ games (new_lands): the one thing a Builder can make at sea.
    "fishing": {"name": "Fishing Boats", "tech": "sailing", "terrain": ("coast",), "food": 2},
    # At sea (new_lands) it pays less: there is far more shallow water than highland.
    # 0.68+ games, once Phase I of the trial unlocks it: over anything on a Foxglove tile.
    "apothecary": {"name": "Apothecary", "resource": "foxglove", "science": 1.0,
                   "terrain": ("grassland", "plains", "forest", "hills", "highland")},
    "wind_farm": {"name": "Wind Farm", "tech": "wind_power", "terrain": ("highland", "coast"), "prod": 7,
                  "sea": {"prod": 4}},
    # Peru's and the Netherlands' own (SPECIALS). A Terrace Farm also pays 1 production
    # for each mountain beside it (the tile's "peaks", state.set_improvement).
    "terrace": {"name": "Terrace Farm", "terrain": ("hills",), "food": 3},
    "polder": {"name": "Polder", "terrain": ("coast",), "food": 3, "prod": 3},
    # Egypt's (0.70+): one for each city, and nobody has to work it (kits.city_yields).
    "royal_tomb": {"name": "Royal Tomb", "terrain": ("grassland", "plains", "savanna", "marsh", "forest", "hills",
                                                     "highland", "desert", "badlands", "tundra")},
}
# Hydraulics (improvement_upgrades games): a Builder can spend a charge to
# upgrade one of these on your land. The tile keeps its improvement (so it
# still counts as a Farm for Granaries and Eurekas) and adds these yields.
IMPROVEMENT_UPGRADES = {
    "farm": {"name": "Irrigated Farm", "food": 2},
    "mine": {"name": "Deep Mine", "prod": 2},
    "camp": {"name": "Lodge", "gold": 2},
    "plantation": {"name": "Farmstead", "food": 1, "prod": 1, "gold": 1},
    "terrace": {"name": "Irrigated Terrace", "food": 2},
}
UPGRADE_TECH = "hydraulics"
# 0.53.4 (every game): a Farm pays +3 food like a Mine's +3 production and a
# Camp's +3 gold (it was 5: the strongest improvement by two; 0.52 games had it
# first). 450 games: 34/31/36 Frontier/Renown/Science against 34/32/34 at 5.
# Techs that exist only in games with this flag (hidden from older games' trees).
GATED_TECHS = {"hydraulics": "improvement_upgrades", "pageantry": "city_projects", "tactics": "pillage",
               "counter_intelligence": "spy_missions", "music_theory": "rules_052",
               "cryptography": "spy_missions", "acoustics": "works"}   # 0.56: every spy-missions game
# Wonders that exist only in games with this flag.
GATED_WONDERS = {"hanging_gardens": "prod_par", "sydney_opera_house": "works", "pentagon": "spy_missions"}
# Buildings that exist only in games with this flag, and ones those games drop.
GATED_BUILDINGS = {"archive": "works", "museum": "works", "opera_house": "works",
                   "intel_bureau": "spy_missions", "healing_temple": "trial_unlocks"}
RETIRED_BUILDINGS = {"hall_of_records": "works"}
GATED_IMPROVEMENTS = {"national_park": "works", "fishing": "new_lands", "apothecary": "trial_unlocks"}
# What Phase I of the trial unlocks (0.68+): {item: the pick it comes with}.
TRIAL_UNLOCKS = {"apothecary": "science", "healing_temple": "renown"}
# Two chops returned 40 against a Builder costing 50, so chopping was a loss
# unless you had Mining. At 35 it is a real alternative to improving the tile.
# 0.53.1: 80 (40 in prod_par games, 45 with Mining). 22 was less than a city
# made in a day, so felling a forest felt like nothing.
CHOP_PRODUCTION = 80.0     # production a chopped forest gives the nearest city...
CHOP_RANGE = 3             # ...which has to be this close
CHOP_TO = "plains"         # what's left of the forest
# A Builder is temporary (2 charges). With this tech one of them, never both, can
# go into whatever is being built where it stands (state.build_here): a
# building's or wonder's site, or a city's current build. It used to help only
# wonders, for what a chop pays, which made Architecture a stand-in for forests
# (0.53.1). Now a flat BUILD_HELP_PRODUCTION, whatever the forests.
WONDER_HELP_TECH = "architecture"
BUILD_HELP_PRODUCTION = 60.0     # 30 in prod_par games (state.prod_unit)

# 0.36+ games run the trial on science rather than production: you direct your
# research into it instead of building it, so the science victory turns on when
# you stop teching rather than on how much production you can pile up.
#
# Priced by measurement, not by modelling the economy -- the model was wrong
# twice. Reasoning from earned science over-counted badly, because science_speed
# already multiplies a short game's science by 10/7 so the tech tree can finish,
# and pricing off the boosted figure handed that multiplier to the victory too:
# base 300 gave a 7-day split of 15/6/3.
#
# Swept instead. 7-day games: 300 -> 15/6/3, 450 -> 10/7/7, 600 -> 6/7/11.
# 14-day games are flat -- every price from 600 to 636 gives 7/12/5 -- so the
# curve wants to be nearly level, not the 1.2 the production trial uses.
# base 500 exponent 0.3 costs 500 at 7 days and 616 at 14, and reads 8/7/9
# (spread 2, the best measured) and 7/12/5.
# 0.38 made Libraries easier to place (any land beside a mountain or two
# forests) and Science went to 44% of 108 games; 600 brought it back to
# 33/31/35 (Frontier/Renown/Science). Each empire keeps the price it started
# with, so games already under way stay at 500. 0.39's gold-for-land games
# took Frontier's overflow culture away and Science led again (28/31/41 with
# land at 5x); 660 brought it to 30/34/36. 0.40's tile production sped the
# production victories up. With land at 7.5x and the capital starting at size
# 2: 560 gave Science 41%, 700 gave 25%, 620 gave 36/31/32. 0.41 games
# (upgrades, conversions, growing Libraries, no gold allowance, land at 6x,
# Festival at 0.05) at 620 gave 31/36/32.
MISSION_SCIENCE_BASE = 620
MISSION_SCIENCE_BASE_040 = 620
MISSION_SCIENCE_BASE_039 = 660
MISSION_SCIENCE_BASE_038 = 600
MISSION_SCIENCE_BASE_BEFORE_038 = 500
MISSION_SCIENCE_EXPONENT = 0.3
MISSION_SCIENCE_EXPONENT_045 = 0.0   # 0.45+ games (dear_techs): the techs grow dearer, the Trial doesn't

# City projects. Trade goods repeats forever; the clinical trial completes once.
PROJECTS = {
    # Conversions: a city with nothing better to build turns its production
    # into gold, science or culture. One at a time, always last in the list.
    # In 0.41+ games (city_projects) each needs a tech, one per victory path;
    # earlier games have Trade goods from the start and nothing else.
    "trade": {"name": "Trade goods", "cost": 0, "repeat": True, "converts": "gold",
              "tech": "trade"},
    "scholarships": {"name": "Scholarships", "cost": 0, "repeat": True, "converts": "science",
                     "tech": "mathematics", "victories": ("science",)},
    "festival": {"name": "Festival", "cost": 0, "repeat": True, "converts": "culture",
                 "tech": "pageantry", "victories": ("renown",)},
    # A single city can no longer carry this: at 160 it was one city's week of
    # production. Laboratories in other cities bring it back in reach, so the
    # Science Victory now wants an empire rather than one big capital. The cost
    # scales with game length (x1.43 at 10 days, x2 at 14), which is what keeps
    # Laboratories optional in a short match and necessary in a long one.
    # 420 made the victory unreachable (Science finished 0 of 24); 160 with
    # Laboratories available made it too easy (12 of 24). At 260 it finishes
    # 6 of 24 and the three-way spread is 3.
    "global_clinical_trial": {"name": "Global Clinical Trial", "cost": 180,
                              "victories": ("science",),
                              "tech": "precision_oncology", "victory": "science"},
    # Finishing one gives a spy to send at a rival from the Race tab. Repeatable,
    # but each one costs more, so a blocker can't sit on a rival indefinitely.
    # An Observatory anywhere in the empire makes it cheaper: the intel line
    # still pays off, without gating the whole thing behind 100 production.
    # Shown as the Spy (it trains one); the id stays so saved games keep their queues.
    "covert_operation": {"name": "Spy", "cost": 60, "repeat": True,
                         "tech": "espionage", "spy": True},
}

# Natural wonders: landmarks placed on the map, most of them several tiles big.
#   effect    everyone who sees one gets this for the rest of the game (about half
#             a side tech each), so they reward exploring without being a race
#   tile      extra yield from working one of its tiles
#   near      extra yield from working a tile next to it, to make it worth settling by
#   unit      a unit that visits (stands on or next to it): "sight" while there, or
#             once per unit "moves" (steps now), "steps" (a Scout lasts longer) or
#             "charge" (a Builder gets another charge)
#   added     only in 0.58+ games
#   size      tiles it covers; `terrain` is where each can be, `river` needs a river
# Tile yields are daily and small next to reviews (an improvement is +3), so a
# wonder tile is worth about an improvement and a half.
NATURAL_WONDERS = {
    "mount_remembrance": {"name": "Matterhorn", "terrain": ("mountain",), "size": 2,
                        "effect": {"science_per_mature": 0.15},
                        "tile": {"gold": 2}, "near": {"prod": 1, "gold": 1},
                        "unit": {"kind": "sight", "amount": 2}},
    "old_faithful":    {"name": "Old Faithful", "terrain": ("plains", "grassland"), "size": 1,
                        "effect": {"over_target_bonus": 0.20},
                        "tile": {"food": 2, "gold": 3}, "near": {"food": 1},
                        "unit": {"kind": "moves", "amount": 4}},
    "evergreen_grove": {"name": "Sequoia Grove", "terrain": ("forest",), "size": 2,
                        "effect": {"food_mult": 0.05},
                        "tile": {"food": 2, "prod": 2}, "near": {"food": 1},
                        "unit": {"kind": "charge", "amount": 1}},
    "lodestone_crag":  {"name": "Devils Tower", "terrain": ("hills",), "size": 2,
                        "effect": {"prod_mult": 0.05},
                        "tile": {"prod": 3}, "near": {"prod": 1}},
    "coral_reef":      {"name": "Great Barrier Reef", "terrain": ("coast",), "size": 3,
                        "effect": {"gold_mult": 0.05},
                        "tile": {"food": 2, "gold": 2}, "near": {"food": 1}},
    "skyreach_spire":  {"name": "Monument Valley", "terrain": ("desert", "hills"), "size": 1,
                        "effect": {"unit_sight": 1},
                        "tile": {"prod": 2, "gold": 2}, "near": {"gold": 1},
                        "unit": {"kind": "sight", "amount": 3}},
    "aurora_fields":   {"name": "Torres del Paine", "terrain": ("tundra", "plains"), "size": 2,
                        "effect": {"scout_steps": 10},
                        "tile": {"food": 1, "gold": 3}, "near": {"gold": 1},
                        "unit": {"kind": "steps", "amount": 8}},
    "golden_falls":    {"name": "Huanglong Pools", "terrain": ("hills", "forest", "grassland"), "size": 1,
                        "effect": {"gold_mult": 0.05},
                        "tile": {"gold": 4}, "near": {"food": 1, "gold": 1}},
    "singing_dunes":   {"name": "Great Sand Dunes", "terrain": ("desert",), "size": 3,
                        "effect": {"daily_culture": 3},
                        "tile": {"prod": 1, "gold": 2}, "near": {"gold": 1}},
    "crystal_caverns": {"name": "Zhangjiajie Pillars", "terrain": ("hills", "mountain"), "size": 1,
                        "effect": {"improvement_bonus": 1},
                        "tile": {"prod": 2, "gold": 3}, "near": {"prod": 1},
                        "unit": {"kind": "sight", "amount": 2}},
    "moonlit_lagoon":  {"name": "Ha Long Bay", "terrain": ("coast",), "size": 2,
                        "effect": {"gold_interest": 0.02},
                        "tile": {"food": 2, "gold": 2}, "near": {"food": 1},
                        "unit": {"kind": "moves", "amount": 3}},
    "thundering_rapids": {"name": "Yosemite Falls", "terrain": ("plains", "grassland", "forest", "hills"),
                          "river": True, "size": 2,
                          "effect": {"river_food": 1},
                          "tile": {"food": 2, "prod": 2}, "near": {"food": 1}},
    # 0.58+ games only (mapgen.place_features, more_wonders): older maps are
    # rebuilt from their seed, so the kinds they draw from must never change.
    "grand_canyon":    {"name": "Grand Canyon", "terrain": ("badlands", "desert"), "size": 3, "added": True,
                        "effect": {"unit_sight": 1},
                        "tile": {"prod": 1, "gold": 2}, "near": {"gold": 1},
                        "unit": {"kind": "sight", "amount": 2}},
    "uluru":           {"name": "Uluru", "terrain": ("desert", "savanna"), "size": 2, "added": True,
                        "effect": {"daily_culture": 3},
                        "tile": {"prod": 2, "gold": 2}, "near": {"prod": 1}},
    "mount_fuji":      {"name": "Mount Fuji", "terrain": ("hills", "forest", "highland"), "size": 3, "added": True,
                        "effect": {"daily_culture": 3},
                        "tile": {"food": 1, "gold": 2}, "near": {"food": 1},
                        "unit": {"kind": "sight", "amount": 2}},
    "giants_causeway": {"name": "Giant's Causeway", "terrain": ("coast",), "size": 1, "added": True,
                        "effect": {"prod_mult": 0.05},
                        "tile": {"food": 2, "prod": 2}, "near": {"prod": 1}},
    "baobab_avenue":   {"name": "Avenue of the Baobabs", "terrain": ("savanna",), "size": 2, "added": True,
                        "effect": {"food_mult": 0.05},
                        "tile": {"food": 3, "gold": 1}, "near": {"food": 1},
                        "unit": {"kind": "charge", "amount": 1}},
    "perito_moreno":   {"name": "Perito Moreno Glacier", "terrain": ("tundra",), "size": 2, "added": True,
                        "effect": {"river_food": 1},
                        "tile": {"food": 2, "gold": 2}, "near": {"food": 1}},
    "cappadocia":      {"name": "Cappadocia", "terrain": ("badlands", "plains"), "size": 2, "added": True,
                        "effect": {"scout_steps": 10},
                        "tile": {"prod": 2, "gold": 2}, "near": {"gold": 1},
                        "unit": {"kind": "steps", "amount": 8}},
    "blue_hole":       {"name": "Great Blue Hole", "terrain": ("coast",), "size": 1, "added": True,
                        "effect": {"gold_interest": 0.02},
                        "tile": {"food": 1, "gold": 3}, "near": {"gold": 1},
                        "unit": {"kind": "moves", "amount": 3}},
    # 0.64+ games only (new_lands): the big ones, three tiles in a triangle or four
    # in a diamond. `ground` is what their tiles become.
    "crater_lake":     {"name": "Crater Lake", "terrain": ("hills", "forest", "highland"), "ground": "highland",
                        "size": 3, "added": True, "large": True, "tile": {"food": 1, "gold": 1}},
    "bora_bora":       {"name": "Bora Bora", "terrain": ("coast",), "ground": "coast",
                        "size": 3, "added": True, "large": True, "tile": {"food": 1, "gold": 1}},
    "iguazu_falls":    {"name": "Iguazu Falls", "terrain": ("forest", "grassland", "savanna"), "ground": "grassland",
                        "size": 3, "added": True, "large": True, "warm": True, "tile": {"food": 1, "prod": 1}},
    "rainbow_mountains": {"name": "Rainbow Mountains", "terrain": ("desert", "badlands", "hills", "plains"), "ground": "desert",
                        "size": 4, "added": True, "large": True, "tile": {"prod": 1, "gold": 1}},
    "salt_flats":      {"name": "Uyuni Salt Flats", "terrain": ("desert", "plains", "savanna", "tundra"), "ground": "plains",
                        "size": 4, "added": True, "large": True, "tile": {"prod": 1, "gold": 1}},
    "eye_of_sahara":   {"name": "Eye of the Sahara", "terrain": ("desert", "savanna", "plains"), "ground": "desert",
                        "size": 4, "added": True, "large": True, "tile": {"gold": 2}},
}
# 0.64+ games: sheer rock, ice and deep water no unit can cross (mapgen.barriers).
WONDER_WALLS = frozenset(("mount_remembrance", "lodestone_crag", "crystal_caverns", "uluru", "mount_fuji", "aurora_fields",
                          "perito_moreno", "crater_lake", "grand_canyon", "thundering_rapids"))
# 0.64+ games: wonders that show better with more room, and what each of their
# tiles pays there. More tiles, so each pays less: about the same in all.
WONDER_ROOM = {
    "mount_remembrance": {"size": 3, "tile": {"gold": 1}},
    "skyreach_spire":  {"size": 3, "tile": {"prod": 1, "gold": 1}},
    "crystal_caverns": {"size": 3, "tile": {"gold": 2}},
    "golden_falls":    {"size": 3, "tile": {"gold": 2}},
    "blue_hole":       {"size": 3, "tile": {"gold": 2}},
    "aurora_fields":   {"size": 3, "tile": {"food": 1, "gold": 2}},
    "evergreen_grove": {"size": 3, "tile": {"food": 1, "prod": 2}},
    "cappadocia":      {"size": 3, "tile": {"prod": 1, "gold": 2}},
    "perito_moreno":   {"size": 4, "tile": {"food": 1, "gold": 1}},
    "moonlit_lagoon":  {"size": 4, "tile": {"food": 1, "gold": 1}},
    "grand_canyon":    {"size": 4, "tile": {"gold": 2}},
    "coral_reef":      {"size": 4, "tile": {"food": 2, "gold": 1}},
    "singing_dunes":   {"size": 4, "tile": {"gold": 2}},
}
# 0.66+ maps (wonder_ground): the land each one belongs in, as in the real place.
#   like   what it looks for beside it, most of all   ok    also fine beside it
#   make   what other land beside it becomes          far   also fine two tiles out
#   blend  what other land two tiles out may become, so the change is gradual
# Water and starts are left as they are. dry: keeps away from the sea.
WONDER_GROUND = {
    "mount_remembrance": {"like": ("mountain", "hills", "highland"), "ok": ("tundra", "forest"), "make": ("hills", "highland", "forest"),
                          "far": ("grassland", "plains"), "blend": ("highland", "forest"), "dry": True},
    "old_faithful":    {"like": ("forest", "grassland", "plains"), "ok": ("highland", "hills"), "make": ("forest", "grassland"),
                        "far": ("mountain", "marsh", "tundra"), "blend": ("grassland", "forest", "plains"), "dry": True},
    "evergreen_grove": {"like": ("forest",), "ok": ("hills", "mountain"), "make": ("forest",),
                        "far": ("grassland", "highland", "marsh"), "blend": ("forest", "grassland"), "dry": True},
    "lodestone_crag":  {"like": ("highland", "plains", "forest"), "ok": ("grassland", "hills", "mountain"), "make": ("highland", "plains", "forest"),
                        "far": ("savanna", "badlands"), "blend": ("plains", "highland"), "dry": True},
    "coral_reef":      {"like": ("coast", "ocean"), "ok": ("forest", "grassland", "savanna", "plains"), "make": ("forest", "savanna"),
                        "far": ("hills", "highland", "desert", "marsh", "mountain"), "blend": ("savanna", "forest")},
    "skyreach_spire":  {"like": ("desert", "badlands"), "ok": (), "make": ("desert", "badlands"),
                        "far": ("plains", "savanna", "hills", "highland", "mountain"), "blend": ("desert", "savanna", "badlands"), "dry": True},
    "aurora_fields":   {"like": ("tundra", "mountain", "hills"), "ok": ("highland", "plains"), "make": ("tundra", "highland", "plains"),
                        "far": ("forest", "grassland"), "blend": ("tundra", "plains")},
    "golden_falls":    {"like": ("forest", "hills", "mountain"), "ok": ("highland",), "make": ("forest", "forest", "hills"),
                        "far": ("grassland", "marsh", "tundra"), "blend": ("forest", "grassland"), "dry": True},
    "singing_dunes":   {"like": ("desert",), "ok": ("mountain",), "make": ("desert",),
                        "far": ("badlands", "plains", "savanna", "hills", "highland"), "blend": ("desert", "plains"), "dry": True},
    "crystal_caverns": {"like": ("forest", "hills"), "ok": ("mountain",), "make": ("forest", "hills"),
                        "far": ("grassland", "highland", "marsh"), "blend": ("forest",), "dry": True},
    "moonlit_lagoon":  {"like": ("coast", "ocean"), "ok": ("forest", "hills"), "make": ("forest", "hills"),
                        "far": ("grassland", "marsh", "highland", "mountain"), "blend": ("forest", "grassland")},
    "thundering_rapids": {"like": ("forest", "hills", "mountain"), "ok": ("highland",), "make": ("forest", "forest", "hills"),
                          "far": ("grassland", "tundra", "marsh"), "blend": ("forest", "grassland"), "dry": True},
    "grand_canyon":    {"like": ("badlands",), "ok": ("desert",), "make": ("badlands", "badlands", "desert"),
                        "far": ("highland", "plains", "savanna", "hills", "mountain"), "blend": ("desert", "badlands", "plains"), "dry": True},
    "uluru":           {"like": ("desert", "savanna"), "ok": (), "make": ("desert", "savanna"),
                        "far": ("plains", "badlands"), "blend": ("savanna", "desert"), "dry": True},
    "mount_fuji":      {"like": ("forest", "grassland"), "ok": ("hills",), "make": ("forest", "grassland"),
                        "far": ("highland", "mountain", "marsh", "plains"), "blend": ("forest", "grassland")},
    "giants_causeway": {"like": ("coast", "ocean", "grassland"), "ok": ("hills", "highland"), "make": ("grassland",),
                        "far": ("plains", "forest", "marsh", "mountain"), "blend": ("grassland", "highland")},
    "baobab_avenue":   {"like": ("savanna",), "ok": (), "make": ("savanna",),
                        "far": ("plains", "desert"), "blend": ("savanna", "plains"), "dry": True},
    "perito_moreno":   {"like": ("tundra", "mountain", "coast", "ocean"), "ok": (), "make": ("tundra",),
                        "far": ("highland", "hills", "forest"), "blend": ("tundra",)},
    "cappadocia":      {"like": ("badlands", "plains"), "ok": (), "make": ("badlands", "plains"),
                        "far": ("desert", "highland", "hills", "savanna", "mountain"), "blend": ("plains", "badlands"), "dry": True},
    "blue_hole":       {"like": ("coast", "ocean"), "ok": ("forest", "grassland", "savanna"), "make": ("forest", "savanna"),
                        "far": ("plains", "marsh", "desert", "hills", "highland"), "blend": ("forest", "grassland")},
    "crater_lake":     {"like": ("forest", "mountain", "hills"), "ok": (), "make": ("forest", "forest", "hills"),
                        "far": ("grassland", "highland", "tundra"), "blend": ("forest", "highland"), "dry": True},
    "bora_bora":       {"like": ("coast", "ocean"), "ok": ("forest", "grassland"), "make": ("forest",),
                        "far": ("savanna", "plains", "marsh", "hills", "highland", "desert"), "blend": ("forest",)},
    "iguazu_falls":    {"like": ("forest",), "ok": ("marsh",), "make": ("forest",),
                        "far": ("grassland", "savanna"), "blend": ("forest", "grassland"), "dry": True},
    "rainbow_mountains": {"like": ("badlands", "highland", "mountain"), "ok": ("hills",), "make": ("badlands", "highland"),
                          "far": ("plains", "desert", "tundra"), "blend": ("plains", "highland"), "dry": True},
    "salt_flats":      {"like": ("desert", "badlands", "mountain"), "ok": ("highland",), "make": ("desert", "desert", "badlands"),
                        "far": ("plains", "hills", "tundra", "savanna"), "blend": ("desert", "plains"), "dry": True},
    "eye_of_sahara":   {"like": ("desert",), "ok": (), "make": ("desert",),
                        "far": ("badlands", "savanna", "plains"), "blend": ("desert", "savanna"), "dry": True},
}
WONDER_GROUND_START_GAP = 3      # the land this close to a start is never changed
FALLS_WATER = 7                  # the river that leaves Iguazu's pool, as wide as this
CANYON_WATER = 9                 # a map river runs through the Grand Canyon, this wide where it enters
WONDER_WARM = ("coral_reef", "blue_hole", "bora_bora")     # not in the icy north or south
# The shapes three and four tiles take there: a triangle, a diamond.
WONDER_SHAPES = {
    3: (((0, 0), (1, 0), (0, 1)), ((0, 0), (1, 0), (1, -1))),
    4: (((0, 0), (1, 0), (0, 1), (1, 1)), ((0, 0), (1, 0), (1, -1), (2, -1)), ((0, 0), (0, 1), (1, -1), (1, 0))),
}
# 0.64+ games (wonder_land): these pay whoever works the land beside them, in
# place of an empire-wide bonus for finding them, and no longer all pay +1 culture.
# The kinds left out (Matterhorn, Old Faithful, Monument Valley, Cappadocia) stay
# rewards for exploring. Each does one thing: no `near` or `unit` extras. Tiles beside one, as mapgen marks them:
#   give     what a tile that counts pays, each payout
#   terrain / improvement   only on this ground, or under this improvement
#   standing                not once its forest is felled
#   double   the bare land's own yield again
#   park     what a National Park adds in renown
# An improvement is +3, so nothing here is more than 2 in all (the rings on 120
# maps were counted: river tiles, camps and mines beside a wonder are too rare to use).
DOUBLE_SCIENCE = 2           # 0.66+ games: state.science_unit
SIM_DOUBLE_SCIENCE = 1       # tools/race_sim plays 0.66 games (0 for single points)
# Science pays half a point a tile (a whole one in double_science games): a city can work eight or more of
# them, and a whole point each was a third more science early in a game.
WONDER_LAND = {
    "grand_canyon":    {"give": {"science": 0.5}},
    "coral_reef":      {"give": {"science": 0.5}},
    "thundering_rapids": {"give": {"prod": 1, "science": 0.5}},
    "blue_hole":       {"give": {"science": 0.5}},
    "crystal_caverns": {"give": {"culture": 1}},
    "uluru":           {"give": {"culture": 2}},
    "mount_fuji":      {"give": {"culture": 1}, "park": 1},
    "aurora_fields":   {"double": True},
    "lodestone_crag":  {"give": {"prod": 1}, "terrain": ("mountain", "highland")},
    "evergreen_grove": {"give": {"prod": 1}, "terrain": ("forest",), "standing": True},
    "baobab_avenue":   {"give": {"gold": 1}, "improvement": ("farm",)},
    "perito_moreno":   {"give": {"food": 1}, "terrain": ("tundra", "coast", "ocean")},
    "singing_dunes":   {"give": {"food": 1, "gold": 1}, "terrain": ("desert",)},
    "golden_falls":    {"give": {"food": 1}},
    "moonlit_lagoon":  {"give": {"gold": 1}, "terrain": ("coast", "ocean")},
    "giants_causeway": {"give": {"prod": 1}, "terrain": ("coast", "ocean")},
    # the big ones: nine or ten tiles around them, so one thing each
    "crater_lake":     {"give": {"science": 0.5}},
    "bora_bora":       {"give": {"gold": 1}},
    "iguazu_falls":    {"give": {"food": 1}},
    "rainbow_mountains": {"give": {"culture": 1}},
    "salt_flats":      {"give": {"prod": 1}},
    "eye_of_sahara":   {"give": {"culture": 1}},
}
# 0.69+ games (wonder_craft): this table instead. Many now pay for what you build
# on a tile touching them. As above, and:
#   building     these buildings are better there, and may stand there whatever
#                their usual site rule (state.beside_wonder): `boost` is how much
#                more of what they make, `science` a flat amount every payout
#   newcomers    extra citizens a city founded beside it starts with
# Monument Valley and Cappadocia reward finding them: WONDER_FOUND.
WONDER_CRAFT = dict(WONDER_LAND, **{
    "grand_canyon":    {"building": ("library",), "boost": 0.5},
    "eye_of_sahara":   {"building": ("observatory",), "science": 2},
    "uluru":           {"building": ("monument",), "boost": 1.0},
    "golden_falls":    {"building": ("aqueduct", "hospital"), "boost": 0.6},
    "iguazu_falls":    {"building": ("workshop",), "boost": 0.6},
    "moonlit_lagoon":  {"building": ("market",), "boost": 0.5},
    "lodestone_crag":  {"building": ("watchtower",), "boost": 1.0},
    "coral_reef":      {"give": {"science": 1}, "improvement": ("fishing",)},
    "bora_bora":       {"give": {"gold": 3}, "improvement": ("fishing",)},
    "giants_causeway": {"give": {"prod": 2}, "improvement": ("fishing", "wind_farm")},
    "baobab_avenue":   {"give": {"gold": 2}, "improvement": ("farm",)},
    "rainbow_mountains": {"give": {"gold": 2}, "improvement": ("mine",)},
    "mount_fuji":      {"give": {"culture": 2}, "improvement": ("farm",)},
    "thundering_rapids": {"park": 2},
    "crater_lake":     {"newcomers": 1},
})
WONDER_FOUND = {
    "skyreach_spire":  {"claim_discount": 0.10},     # for the rest of the game
    "cappadocia":      {"reveal": 10},               # tiles around it, once
}
# 0.69+ games (country_craft): what each country does its own way. A special building
# is still its `base` everywhere in the code and in saves, with its own name, text and
# extra effect (state.special); `any_land` drops the base's placement rule. Terrace
# Farms and Polders are improvements of their own. Countries not here sit those games out.
SPECIALS = {
    "Greece": {"id": "academy", "kind": "building", "base": "library", "any_land": True, "science": 1},
    "Korea": {"id": "star_tower", "kind": "building", "base": "observatory"},
    "China": {"id": "exam_hall", "kind": "building", "base": "library", "growth_science": 30},
    "India": {"id": "stepwell", "kind": "building", "base": "aqueduct", "any_land": True, "farm_prod": 1},
    "Germany": {"id": "guildhall", "kind": "building", "base": "workshop", "carry": 10},
    "United Kingdom": {"id": "textile_mill", "kind": "building", "base": "workshop", "any_land": True, "river_prod": 1},
    "France": {"id": "salon", "kind": "building", "base": "archive", "art_slots": 1, "pair_renown": 2},
    "Egypt": {"id": "obelisk", "kind": "building", "base": "monument", "wonder_cut": 0.20},
    "Italy": {"id": "forum", "kind": "building", "base": "monument", "rate": 0.015},      # shown as 3% (prod_par)
    "Japan": {"id": "shrine", "kind": "building", "base": "monument", "peak_renown": 1, "most": 3},
    "Mexico": {"id": "house_of_songs", "kind": "building", "base": "amphitheater", "culture": 15},
    "Russia": {"id": "bathhouse", "kind": "building", "base": "granary", "wood_prod": 1},
    "United States": {"id": "land_office", "kind": "building", "base": "survey_office", "claims": 2},
    "Norway": {"id": "raider", "kind": "unit", "base": "sentry", "pillage": 2},
    "Turkey": {"id": "grand_bazaar", "kind": "building", "base": "market", "resource_gold": 1},
    "Morocco": {"id": "caravanserai", "kind": "building", "base": "bank", "road_gold": 2},
    "Peru": {"id": "terrace", "kind": "improvement", "base": "terrace"},
    "Netherlands": {"id": "polder", "kind": "improvement", "base": "polder", "per_city": 2},
    "Canada": {"id": "voyageur", "kind": "unit", "base": "scout", "find_gold": 10},
    "Iran": {"id": "courier", "kind": "unit", "base": "scout", "techs": ("the_wheel", "road_building")},
}

# 0.70+ games: the land each country starts on (mapgen._suited_starts). Each line is what
# it wants, how much that matters, and how many such tiles near the capital are plenty.
# "port": the capital itself is by the sea. "kinds" and "goods": different kinds of land, and
# different resources. "volcano": one stands a few tiles off.
HOMELANDS = {
    "Canada": (("forest", 3.0, 8), ("tundra", 0.5, 3), ("water", 1.0, 3), ("peaks", 0.8, 3)),
    "China": (("river", 2.0, 6), ("open", 1.5, 8), ("hills", 1.0, 3)),
    "Egypt": (("nile", 2.0, 3), ("desert", 1.8, 5), ("flood", 2.2, 5)),
    "France": (("open", 2.5, 9), ("river", 1.5, 4), ("forest", 0.5, 3)),
    "Germany": (("forest", 2.5, 6), ("hills", 1.0, 3), ("river", 1.0, 4)),
    "Greece": (("port", 2.0, 1), ("water", 2.0, 5), ("hills", 1.2, 4)),
    "India": (("open", 1.5, 7), ("river", 2.0, 5), ("marsh", 1.0, 2), ("savanna", 0.7, 3)),
    "Iran": (("kinds", 3.0, 7), ("desert", 1.0, 3), ("highland", 1.0, 3)),
    "Italy": (("port", 1.5, 1), ("water", 1.5, 4), ("hills", 1.3, 4), ("open", 0.8, 5)),
    "Japan": (("mountain", 2.0, 3), ("port", 1.5, 1), ("water", 1.5, 5), ("forest", 0.7, 4)),
    "Korea": (("peaks", 2.0, 5), ("port", 1.0, 1), ("water", 1.0, 4), ("forest", 0.7, 4)),
    "Mexico": (("volcano", 1.0, 1), ("mountain", 1.5, 2), ("dry", 2.0, 5)),
    "Morocco": (("desert", 2.5, 5), ("port", 1.0, 1), ("water", 1.0, 3), ("mountain", 0.7, 2)),
    "Netherlands": (("port", 2.0, 1), ("water", 2.5, 6), ("grassland", 1.2, 5), ("marsh", 0.6, 2)),
    "Norway": (("port", 2.0, 1), ("water", 1.5, 5), ("mountain", 1.5, 3), ("forest", 0.8, 4), ("tundra", 0.7, 3)),
    "Peru": (("mountain", 2.0, 3), ("hills", 2.5, 5), ("highland", 1.0, 3)),
    "Russia": (("tundra", 2.5, 5), ("forest", 2.0, 6)),
    "Turkey": (("goods", 2.5, 5), ("port", 0.8, 1), ("water", 0.8, 3), ("peaks", 0.8, 3)),
    "United Kingdom": (("river", 2.2, 6), ("port", 1.5, 1), ("water", 1.2, 4), ("grassland", 1.0, 5)),
    "United States": (("plains", 2.5, 7), ("river", 1.5, 4), ("forest", 0.5, 3)),
}
HOMELAND_WEIGHT = 14.0           # how much suiting matters, against the land's worth being off
HOMELAND_FLOOR = {"Egypt": 0.50, "Russia": 0.55, "Morocco": 0.60}    # the least a start's own ring may
HOMELAND_FLOOR_USUAL = 0.75                                          # pay, as a share of an ordinary one
# What a tile near the capital has been worth to its player (measured over simulated games,
# against plains), so every homeland is worth about the same. "land": each land tile within 6.
LAND_WORTH = {"forest": 1.65, "hills": 2.0, "mountain": 1.1, "coast": 0.55, "ocean": -1.1, "desert": 0.35,
              "tundra": 0.05, "marsh": 0.65, "savanna": 1.05, "badlands": 1.8, "grassland": -0.25,
              "highland": 0.6, "river": 0.7, "resource": 0.9, "land": 0.14}
LAND_WORTH_SLACK = 1.0           # a difference this small is nothing
HOMELAND_TILT = {"Russia": -4.0, "Canada": -2.0, "Germany": -1.5}     # strong powers on slightly leaner land

# 0.70+ games (country_kit): every country has three things of its own instead: a unit, a
# building or improvement, and a power that belongs to the whole country (kits.py). Same
# shape as SPECIALS; kind "power" has no base. "from": a technology it waits for.
HAIKU_PLACES = ("mountain", "coast", "forest", "river")     # Japan: one Writing at each
KITS = {
    "Canada": [
        {"id": "voyageur", "kind": "unit", "base": "scout", "find_gold": 10},
        {"id": "trading_post", "kind": "building", "base": "market", "any_land": True, "camp_gold": 2},
        {"id": "wilderness", "kind": "power", "per_city": 1, "forest_prod": 1, "water_food": 1, "peak_renown": 1}],
    "France": [
        {"id": "court_painter", "kind": "unit", "base": "warrior"},
        {"id": "grand_palais", "kind": "building", "base": "museum", "any_land": True, "each": 5},
        {"id": "grand_tour", "kind": "power", "tour_gold": 2, "most": 3}],
    "Germany": [
        {"id": "hanse_merchant", "kind": "unit", "base": "scout", "house_gold": 3},
        {"id": "guildhall", "kind": "building", "base": "workshop", "carry": 10},
        {"id": "hanseatic_league", "kind": "power", "league_prod": 1, "most": 3}],
    "India": [
        {"id": "elephant_team", "kind": "unit", "base": "builder", "charges": 1, "ease": ("forest", "hills", "marsh", "badlands")},
        {"id": "stepwell", "kind": "building", "base": "aqueduct", "any_land": True, "farm_prod": 2},
        {"id": "spice_fleet", "kind": "power", "stake": 100}],
    "Iran": [
        {"id": "courier", "kind": "unit", "base": "scout", "techs": ("the_wheel", "road_building")},
        {"id": "paradise_garden", "kind": "building", "base": "monument", "land_culture": 1},
        {"id": "silk_road", "kind": "power"}],
    "Italy": [
        {"id": "polymath", "kind": "unit", "base": "warrior", "extra": {"renown": 25, "science": 50, "prod": 50}},
        {"id": "forum", "kind": "building", "base": "monument", "rate": 0.025},
        {"id": "medici_bank", "kind": "power", "gold_per_culture": 2}],
    "Korea": [
        {"id": "royal_scholar", "kind": "unit", "base": "warrior", "scholar_science": 5},
        {"id": "star_tower", "text": "star_tower_070", "kind": "building", "base": "observatory", "any_land": True, "around": 1},
        {"id": "hall_of_worthies", "kind": "power", "cut": 0.40}],
    "Mexico": [
        {"id": "pochteca", "kind": "unit", "base": "scout"},
        {"id": "house_of_songs", "kind": "building", "base": "amphitheater", "culture": 15},
        {"id": "fire_mountains", "kind": "power"}],
    "Morocco": [
        {"id": "camel_caravan", "kind": "unit", "base": "scout"},
        {"id": "caravanserai", "kind": "building", "base": "bank", "road_gold": 3},
        {"id": "souk", "kind": "power", "haggle": 0.70, "more": 0.60}],
    "Netherlands": [
        {"id": "fluyt", "kind": "unit", "base": "settler"},
        {"id": "polder", "kind": "improvement", "base": "polder", "per_city": 2, "food": 2, "prod": 2},
        {"id": "tulip_market", "kind": "power", "most": 20}],
    "Norway": [
        {"id": "raider", "kind": "unit", "base": "sentry", "pillage": 2},
        {"id": "stave_church", "kind": "building", "base": "monument", "writing_renown": 2},
        {"id": "sagas", "kind": "power", "every": 3}],
    "Peru": [
        {"id": "chasqui", "kind": "unit", "base": "scout", "ease": ("mountain",), "carries": 16, "lasting": True},
        {"id": "terrace", "kind": "improvement", "base": "terrace"},
        {"id": "storehouses", "kind": "power", "grow": 0.15, "limit": 300}],
    # The eight free ones. Their building is the one they had in 0.69 (SPECIALS).
    "China": [
        {"id": "imperial_engineer", "kind": "unit", "base": "builder"},
        SPECIALS["China"],
        {"id": "great_wall", "kind": "power", "section_culture": 1, "all_cities": 3}],
    "Egypt": [
        {"id": "tomb_builder", "kind": "unit", "base": "builder", "tomb_renown": 3, "per_wonder": 2},
        SPECIALS["Egypt"],
        {"id": "gift_of_the_nile", "kind": "power", "plain_food": 1}],
    "Greece": [
        {"id": "colonist", "kind": "unit", "base": "settler"},
        SPECIALS["Greece"],
        {"id": "olympic_games", "kind": "power", "stake": 50, "every": 3, "games_renown": 60, "per_rival": 10, "per_colony": 5}],
    "Japan": [
        {"id": "haiku_poet", "kind": "unit", "base": "warrior"},
        SPECIALS["Japan"],
        {"id": "kaizen", "kind": "power", "less": 0.10, "least": 0.40}],
    "Russia": [
        {"id": "ballet_company", "kind": "unit", "base": "warrior", "per_stage": 10, "most": 30},
        SPECIALS["Russia"],
        {"id": "siberia", "kind": "power"}],
    "Turkey": [
        {"id": "karagoz_player", "kind": "unit", "base": "warrior", "show_culture": 20, "shows": 4},
        SPECIALS["Turkey"],
        {"id": "grand_architects", "kind": "power", "buildings": 8, "boost": 0.20}],
    "United Kingdom": [
        {"id": "locomotive", "kind": "unit", "base": "builder", "from": "railroads"},
        SPECIALS["United Kingdom"],
        {"id": "steam_power", "kind": "power", "from": "railroads", "rail_prod": 3, "most": 3}],
    "United States": [
        {"id": "film_crew", "kind": "unit", "base": "warrior", "film_culture": 1, "film_gold": 1, "most": 4},
        SPECIALS["United States"],
        {"id": "patents", "kind": "power", "patent_gold": 40}],
}

# How the countries are kept even without touching what they can do (0.70+ games), from
# simulated games with a country in every seat. unit: the price of its own unit, against the
# usual one's. growth: the food a new citizen takes, against everyone else's.
COUNTRY_PACE = {
    "Canada": {"growth": 1.33, "unit": 1.50},
    "China": {"growth": 1.12, "unit": 0.90},
    "Egypt": {"growth": 1.00, "unit": 0.90},
    "France": {"growth": 0.73, "unit": 0.70},
    "Germany": {"growth": 1.26, "unit": 1.25},
    "Greece": {"growth": 0.86, "unit": 0.80},
    "India": {"growth": 0.78, "unit": 0.85},
    "Iran": {"growth": 1.22, "unit": 1.25},
    "Italy": {"growth": 0.88, "unit": 0.85},
    "Japan": {"growth": 1.01, "unit": 0.95},
    "Korea": {"growth": 0.95, "unit": 0.75},
    "Mexico": {"growth": 0.86, "unit": 0.70},
    "Morocco": {"growth": 0.84, "unit": 0.60},
    "Netherlands": {"growth": 1.28, "unit": 1.10},
    "Norway": {"growth": 1.01, "unit": 1.10},
    "Peru": {"growth": 0.99, "unit": 0.80},
    "Russia": {"growth": 1.26, "unit": 1.50},
    "Turkey": {"growth": 1.19, "unit": 1.10},
    "United Kingdom": {"growth": 0.78, "unit": 0.80},
    "United States": {"growth": 0.98, "unit": 0.80},
}


def country_pace(empire, what):
    """A country's own share of a usual price: "unit" or "growth"."""
    if not empire or not empire.get("country_kit"):
        return 1.0
    return (COUNTRY_PACE.get(empire.get("country")) or {}).get(what, 1.0)
# India's Spice Fleet: the voyage -> gold it brings home, days away, chance a storm takes it.
SPICE_VOYAGES = {"near": (120, 1, 0.0), "far": (160, 2, 0.15), "unknown": (250, 4, 0.35)}
STORE_SHARES = (0, 10, 20, 30)       # Peru: percent of all production put away
PALACE_PICKS = ("gold", "science", "prod")
SIM_COUNTRY_KIT = 1          # tools/race_sim plays 0.70 games (0 for one special each)
SIM_HOMELANDS = 1            # ...each starting on land that suits it

# The countries that cost money once there's a shop (server.py); the simplest eight are
# free. The picker lists the free ones first.
PAID_COUNTRIES = ("Canada", "France", "Germany", "India", "Iran", "Italy", "Korea", "Mexico",
                  "Morocco", "Netherlands", "Norway", "Peru")
SPECIAL_IMPROVEMENTS = ("terrace", "polder", "royal_tomb")
IMPROVEMENT_COUNTS_AS = {"terrace": "farm"}      # a Terrace Farm is a Farm to buildings, wonders and Insights
SIM_COUNTRY_CRAFT = 1        # tools/race_sim deals SPECIALS (0 for countries that only name cities)


def counts_as(improvement):
    return IMPROVEMENT_COUNTS_AS.get(improvement, improvement)


SIM_WONDER_CRAFT = 1         # tools/race_sim plays 0.69 games (0 for WONDER_LAND)


def wonder_land(tile):
    """The table of what natural wonders pay the land beside them in this tile's game."""
    return WONDER_CRAFT if tile.get("wonder_craft") else WONDER_LAND


NATURAL_WONDERS_BASE = 2         # a map has this many plus one per player (at most NATURAL_WONDERS_MAX)
NATURAL_WONDERS_MAX = 8          # there are more kinds than this, so maps differ in which appear
NATURAL_WONDER_START_GAP = 4     # never this close to where a player starts
NATURAL_WONDER_GAP = 6           # or to each other
NATURAL_WONDER_DISCOVERY_CULTURE = 10  # inspiration reward; spendable, but not Renown

# Volcanoes (0.42+ games): mountains that erupt twice a game (more in games with
# no last day: VOLCANO_ERUPTIONS_PACED below). The land around
# one is rich (volcanic soil), but an eruption scorches it: scorched tiles pay
# nothing and buildings on them stop working until a Builder repairs them, which
# costs no charge. Eruption days are fixed by the map, so every player sees the
# same ones.
VOLCANOES_BASE = 2               # a map has this many plus one per VOLCANO_PLAYERS_PER players
VOLCANOES_BASE_042 = 1           # 0.42 games (volcano level 1): one fewer
VOLCANO_PLAYERS_PER = 3
VOLCANO_START_GAP = 2            # never this close to where a player starts (never beside one)
VOLCANO_START_GAP_042 = 4        # 0.42 games (volcano level 1)
VOLCANO_GAP = 6                  # or to each other or a natural wonder
VOLCANO_GAP_042 = 7              # 0.42 games (volcano level 1)
VOLCANO_SOIL = {"food": 1}       # land next to a volcano, when it isn't scorched
VOLCANO_FERTILE = {"food": 2, "prod": 1}   # instead, once a Builder has repaired it (fresh ash)
VOLCANO_ERUPTIONS = ((0.25, 0.55), (0.6, 0.95))   # each eruption's day, as a share of the game
VOLCANO_FIRST_DAY = 2            # nothing erupts on the first day
# 0.55.4+ games (paced_lengths) have no last day, and most finish before their
# length (around day 6 of 7, 8 of 10 and 12 of 14 against Normal players). The
# map's two shares are squeezed into these windows so both eruptions come
# before a usual finish; after that each volcano erupts again every
# VOLCANO_REPEAT_SHARE of the length (at least VOLCANO_REPEAT_MIN days, plus a
# day for half of them) for as long as the game runs.
VOLCANO_ERUPTIONS_PACED = ((0.2, 0.4), (0.45, 0.7))
VOLCANO_REPEAT_SHARE = 0.35
VOLCANO_REPEAT_MIN = 3
# 0.48+ games (volcano level 3): an eruption also drops ash on the land two
# tiles out. That ring yields ASH_FALL_MULT on the day of the eruption, then
# recovers by itself and keeps ASH_SOIL for the rest of the game. Volcanoes sit
# further from starts so a capital's own ring never burns.
VOLCANO_LEVEL_ASH = 3
VOLCANO_START_GAP_048 = 3
ASH_FALL_MULT = 0.5
ASH_SOIL = {"food": 1}

# 0.64+ maps (new_lands): each river floods once or twice a game, never in the
# first FLOOD_FROM of it. The low, open land beside it (FLOODPLAIN, marked on the map
# from the start) pays nothing that day and FLOOD_SOIL more from then on. A city with an Aqueduct keeps its tiles working and gets the food.
FLOODPLAIN = frozenset(("grassland", "plains", "savanna", "desert", "marsh"))
FLOOD_FROM = 0.4
FLOOD_FIRST_DAY = 3
FLOOD_SHARES = ((0.42, 0.62), (0.70, 0.92))
FLOOD_TWICE_CHANCE = 0.5
FLOOD_SOIL = {"food": 1}
FLOOD_BUILDING = "aqueduct"

# Villages: the first player to move a unit onto one gets a one-off reward and the
# village is gone for everyone. Amounts are about a third of a usual day's worth.
VILLAGE_LAND_PER = 60            # one village per this many tiles of the main landmass
VILLAGE_START_GAP = 4
VILLAGE_GAP = 4
VILLAGE_TERRAIN = ("plains", "grassland", "forest", "hills", "desert", "tundra",
                   "marsh", "savanna", "badlands")
VILLAGE_REWARDS = {              # kind: (weight, amount)
    "gold":       (3, 30),
    "science":    (3, 25),
    "culture":    (2, 20),
    "production": (2, 25),       # into the nearest city's build
    "food":       (2, 25),       # into the nearest city
    "map":        (2, 5),        # reveals the land within this many tiles
    "steps":      (1, 12),       # the unit that found it can walk this much further
}

CITY_MIN_DISTANCE = 3    # hexes between your own cities

# Outposts: a cheap unit you walk out and plant on open land at the edge of
# another player's territory. You get the tile; their unprotected tiles next to
# it can be taken with culture without bordering them, and at a lower price;
# and nobody else can claim the open land next to it. It's how you slow a
# Frontier player from far away. (Just walling off open land was tried first and
# did nothing: by the time someone is close to Frontier their land is already
# claimed, so the blocker only lost the production.)
# No cap on planted outposts: each one is a unit you paid 35 production for and
# then walked into place, and every tile it takes costs culture at an escalating
# price, so the economy limits them without a rule needing to.
OUTPOST_MAX = None            # planted outposts per player; None means no limit
OUTPOST_SYNC_CAP = 60         # most we publish to other players, to bound a sync
OUTPOST_RADIUS = 1            # open land this close to an outpost is off limits to other players
# Espionage. A spy triples the cost of the dearest technology its target still
# needs for the Science Victory, for the rest of the game. Tuned against the
# three-way win split with every other blocking knob held still: at x2 with an
# 80-production operation the split was 10/7/7 over 24 seven-day games and
# 16/4/4 over 24 fourteen-day ones; these numbers give 8/8/8 and 11/8/5. The
# cheaper operation matters as much as the multiplier -- bots were building
# them faster than they found targets worth spending them on.
SPY_TECH = "espionage"
SPY_PROJECT = "covert_operation"
SPY_TECH_MULT = 3.0
SPY_COST_STEP = 0.5           # each Covert Operation after the first costs this much more
SPY_COST_MULT_045 = 0.8       # 0.45+ games (dear_techs): a Covert Operation costs a little less
SPY_TRIAL_SCIENCE = 50        # 0.45+: science a spy takes off a rival's open Clinical Trial
SPY_TECH_SURCHARGE = 50       # 0.45+: or adds to the tech they research next (instead of tripling one)
SPY_REVEAL_RADIUS = 2         # 0.45+: a Watchtower shows rival Spies this close to it
# 0.46+ games (trial_phases): Warriors no longer catch Spies -- players are rarely
# online together, so nobody could react to one walking past. Instead Precision
# Oncology gives Counter-intelligence: each Watchtower catches the first Spy a
# day whose route came within SPY_CATCH_RADIUS of it, with nobody watching.
COUNTER_INTEL_TECH = "precision_oncology"
COUNTER_INTEL_TECH_052 = "counter_intelligence"     # 0.52+ games (rules_052)
# 0.52+: items whose tech moved (state.item_tech); older games keep rules.py's.
ITEM_TECHS_052 = {("building", "opera_house"): "music_theory"}
WONDER_COST_STEP_052 = 5        # 0.52+: wonder prices to a round 5
SPY_CATCH_RADIUS = 2
SPY_TRAIL_CAP = 80            # tiles of a Spy's route kept for the check
# The Global Clinical Trial runs in three equal phases; everyone is told when a
# player enters the next one, and entering it pays (once, kept if a Spy later
# sets the Trial back).
TRIAL_PHASES = 3
TRIAL_PHASE_REWARDS = {2: ("citizen", 1), 3: ("gold", 75)}
# 0.68+ games (trial_unlocks): Phase I opens early, and finishing it unlocks one
# thing you pick. Phase II needs that put to use and makes it stronger. Phase III
# needs the last tech and a Foxglove tile, and wins the game.
TRIAL_OPEN_TECH = "writing"
TRIAL_PHASE_COST = (60, 125, 550)      # science for each phase, in single points
TRIAL_PICKS = ("science", "renown", "frontier")
TRIAL_NEEDS = {"science": 2, "renown": 5, "frontier": 2}   # Apothecaries, citizens in the temple's city, new cities
TRIAL_RESOURCE = "foxglove"
STATION_SCIENCE = 0.5            # single points, on tiles beside an Apothecary after Phase II
TEMPLE_PEOPLE = 2                # a Healing temple earns 1 renown a payout for this many citizens
TEMPLE_WINGS = 2                 # and this much more after Phase II
DOCTOR_TILES = 4                 # empty tiles a new city claims with Country doctors (2 without)
DOCTOR_POP = 3                   # citizens it starts with after Phase II
SIM_TRIAL_UNLOCKS = 1            # tools/race_sim plays 0.68 games (0 for the trial before)
SPY_OBSERVATORY_DISCOUNT = 0.30   # off a Covert Operation run from a city with an Observatory
# Against a Renown leader the operation silences their culture buildings instead:
# renown earned during the day it lands is cancelled. A Renown player finishes
# about 21 short of the target and earns ~40 a day, so one landing decides a game
# without ever taking away renown already banked.
SPY_RENOWN_DAYS = 1               # game days a disrupted player earns no renown
# 0.56+ games (spy_missions): a Spy is sent on a mission. Sabotage research at a
# rival's capital (SPY_TECH_SURCHARGE on their research, or off an open Trial) and
# learn one of their techs; or steal the best Work from one of their Museums,
# Archives or their Palace (the capital), losing the Spy if it holds none. An
# Intelligence Bureau catches SPY_BUREAU_CATCH of the Spies sent to its city and
# shows rival Spies within SPY_BUREAU_REVEAL of it; Watchtowers do neither there.
SPY_BUREAU_CATCH = 0.5
SPY_BUREAU_REVEAL = 3
SPY_WORK_SITES = {"museum": ("art",), "archive": ("writing",),
                  "opera_house": ("art", "writing")}   # the capital's Palace: any Work
# Incite a revolt (Frontier's counter): up to SPY_REVOLT_TILES of a rival's
# unguarded land around one city breaks away, and their land upkeep costs
# SPY_REVOLT_UPKEEP more that night.
SPY_COST_056 = 50        # production for every Spy in spy_missions games (no rise, no discount)
SPY_REVOLT_TILES = 5
SPY_REVOLT_UPKEEP = 0.5
SPY_REVOLT_BUILDINGS = 2     # 0.56.7: districts of that city damaged, until a Builder repairs them
SIM_SPY_MISSIONS = 1     # tools/race_sim plays 0.56 games (0 for the 0.55 spy rules)

# Reach 1 only ever grazed a developed neighbour: an outpost has to stand on
# open land, so against someone who owns out to their third ring the nearest
# legal spot is the fourth, and a reach of 1 touched just their outermost ring
# -- 2 tiles per outpost, 4 in a game. Reach 2 bites into the ring behind it.
# This only ever applies to tiles a rival already owns (check_claim gates it on
# `taking`); open land still needs the normal adjacency and claim radius.
# A Warrior takes any rival unit that ends a move this close to it. Radius 1
# rather than the same tile: two units can pass without ever sharing a hex, and
# an interception you cannot position for is not counterplay. Capturing costs a
# charge, so one Warrior stops two units and no more.
CAPTURE_RADIUS = 1
CAPTURE_UNIT = "sentry"

# 0.47+ games (pillage): Warriors raid instead of capturing -- nobody has to be
# online for it. A Warrior standing on a rival's tile can spend a charge to
# pillage it: the tile yields nothing and a district building on it stops
# working until the owner's Builder repairs it (one charge), and a wonder being
# built there loses all its production. City centres, finished wonders and
# fortified tiles can't be pillaged. Walls are no longer a building: from
# FORTIFY_TECH any tile of yours can be fortified with gold, one at a time.
PILLAGE_GOLD = 25             # to the Warrior's owner, for each tile pillaged
FORTIFY_TECH = "masonry"

OUTPOST_REACH = 2             # other players' tiles this close to your outpost can be taken...
OUTPOST_TAKE_MULT = 2.0       # ...at this multiple of the claim price (normally TILE_TAKE_MULT)
OUTPOST_CITY_GAP = 3          # can't be planted closer than this to another player's city

# ---------------------------------------------------------------------------
# Land: buying tiles with culture, and taking them from other players
# ---------------------------------------------------------------------------

TILE_CLAIM_BASE = 8.0      # culture for your first extra tile
TILE_CLAIM_STEP = 0.5      # every tile you've bought makes the next one this much dearer
TILE_TAKE_MULT = 2.5       # a tile another player owns costs this many times as much
CLAIM_RADIUS = 3           # you can buy tiles up to this far from one of your cities
CITY_GUARD_RADIUS = 1      # the tiles right around a city can never be taken

# Fortifying: permanent protection you pay for, one tile at a time. The tile must
# be yours and within FORTIFY_RADIUS of one of your cities with Walls. Each
# fortified tile makes the next dearer, so it protects what matters (wonder
# sites, a key border) rather than a whole Frontier empire.
FORTIFY_RADIUS = 3
FORTIFY_GOLD_BASE = 40.0
FORTIFY_GOLD_STEP = 20.0
TAKE_COOLDOWN_HOURS = 24   # a tile that just changed hands can't be taken again until then

# Land upkeep: holding land takes reviews. Both requirements use convex power
# curves: small territories remain manageable, while approaching or exceeding
# the Frontier target gets increasingly expensive. It's checked overnight. Land
# you couldn't hold goes back to unclaimed, outer unworked tiles first, and has to
# be bought back with culture. Tiles right next to a city are never lost.
# Land also costs gold every night, with a steeper curve than reviews, so it
# falls on big empires. A flat
# per-tile fee mostly slowed Wonder and Renown players, who spend their gold,
# while land players just paid it out of an unused treasury. Trade goods can turn
# production into gold to cover it. Tiles you can't pay for lapse the same way as
# tiles your reviews couldn't hold.
UPKEEP_GOLD_AT_TARGET = 200.0   # gold a night for land equal to the Frontier target: more than twice a day of
                                # review gold (about 50), so holding it takes Markets, Banks or Trade goods.
                                # 200 with land counting only once paid for left Frontier winning 11 of 48.
UPKEEP_PACE_AT_TARGET = 1.20    # unprotected target land needs more than a normal review day
FRONTIER_NEEDS_GOLD = True      # the victory also needs tonight's gold upkeep on hand, not only today's reviews
UPKEEP_REVIEW_EXPONENT = 2.00
# 0.56.23 (every game): land is held by gold alone. Reviews no longer keep tiles;
# a night you can't pay the fee releases what the gold couldn't cover.
UPKEEP_NEEDS_REVIEWS = False
UPKEEP_GOLD_EXPONENT = 2.20
# 0.44+ (prod_par): an exponential curve. A small empire (a player going for
# another victory) pays about what it did, but land near the Frontier target
# costs far more than the treasury holds: Watchtowers (and Banks) bring it back
# under. fee = AT * (e^(K*share) - 1) / (e^K - 1); share 0.25 -> ~10, 0.5 -> ~45.
UPKEEP_GOLD_AT_TARGET_PAR = 520.0
UPKEEP_CURVE_K = 4.0   # 5 made the last 10 tiles before the target cost +187 a night
UPKEEP_LINEAR_SHARE = 0.20    # this share of the curve is a straight line, so the first tiles cost something
UPKEEP_SHORTFALL_SHARE = 0.25   # each night you lose this share of the tiles you couldn't hold
UPKEEP_MAX_LOSS_SHARE = 0.10    # but never more than this share of all your land

# ---------------------------------------------------------------------------
# Renown and Frontier Victories
#
# Renown: earn more renown than a minimum AND 1.5x as much as anyone else.
# Renown is the culture your culture buildings and wonders have made all game.
# It isn't spent, and the daily culture for reviewing, the streak bonus and gold
# overflow don't count. It used to be the culture you were holding, which made
# blocking free: anyone could stop a Renown player by not spending the culture
# every player earns anyway. Now blocking takes culture buildings or wonders,
# which still pay you back in culture to spend.
#
# Frontier: own a set number of land tiles. The number is a share of the land
# per player, so it means the same on every map size. Taking a rival's tile is a
# double swing, which is what makes it a contest.
# ---------------------------------------------------------------------------

RENOWN_LEAD = 1.5               # your renown must be at least this many times everyone else's
# With more players someone is always close behind, so the lead a Renown win
# needs shrinks as the table grows (players in the game -> lead). The server
# keeps its own copy of this table (server.py); change both together.
# Measured: in 6-player games Renown players ended only 1.1x ahead of the next
# best, so at 1.5x the rule alone kept them from winning.
RENOWN_LEAD_BY_PLAYERS = {4: 1.35, 5: 1.25, 6: 1.2}


def renown_lead(players):
    """Times every other player's renown you need, in a game of this many players."""
    return RENOWN_LEAD_BY_PLAYERS.get(min(int(players or 2), 6), RENOWN_LEAD)
RENOWN_MIN_PER_DAY = 46.0       # and at least this much per day of a 7-day game (renown, not culture held).
                                # At 50, Renown players ended 7-day games at 260-300 of 350 while rivals had
                                # under 60: the minimum, not the lead, was stopping them.
FRONTIER_TILES = 69             # land tiles needed in a 7-day game
# Land is bought with culture only. (Gold topping it up was tried: it made
# Frontier too easy to finish without a gold economy.)
LAND_GOLD_PER_CULTURE = None    # gold that stands in for 1 culture when buying land (None: culture only)
# 0.39+ (gold_land games): land is bought with gold only, at this many gold for
# each culture the tile would have cost. 108 games with the Trial at 660:
# 5 -> 30/34/36 (Frontier/Renown/Science); 6 left Frontier at 24%. 0.40
# (tile_production) games pay 7.5: wide empires out-produce there, and at
# 5.5 Frontier won 41%.
# 0.41 games pay 6: without the daily gold allowance Frontier fell to 26%.
LAND_GOLD_PRICE = 6.0
LAND_GOLD_PRICE_PAR = 3.0      # 0.44+ (prod_par): dearer wonders, Trade goods and the Mint pay less gold, steep upkeep
LAND_GOLD_PRICE_040 = 7.5
LAND_GOLD_PRICE_039 = 5.0
FRONTIER_MAX_SHARE = 0.4        # but never more than this share of the land per player
PROVINCES_TO_WIN = 3            # Province Frontier (0.15+) replaces one large land total
PROVINCE_LAND_TARGET = 12       # connected tiles assigned to one city
PAIRED_PROVINCE_LAND_TARGET = 24
PAIRED_PROVINCE_POP_TARGET = 6
PAIRED_PROVINCE_MAX_DISTANCE = 6
PAIRED_PROVINCE_GOALS = ("farm", "monument", "watchtower")
# Raised from 0.75 for 0.36: with Frontier's target raised, Renown won 58% of
# simulated games (often by day 5-6 of 7). At 1.25 the three victories split
# about evenly over 7-, 10- and 14-day games (Renown 29%, Science 35%,
# Frontier 35% of 48); at 1.5 Renown almost never won a 10-day game.
# 1.40 with Diplomacy and Heritage Sites: at 1.25 they took Renown from 33% to
# 44% of 360 games; 1.40 puts it back at 34% (Frontier 24%, Science 42%).
# 2.0 for 0.38, when tiles beside wonders and Heritage Sites went to a whole
# renown each (from 0.25 / 0.5): at 1.40 Renown won 51% of simulated games.
PROVINCE_OBJECTIVES_RENOWN_TARGET_MULT = 2.4  # 0.45: computer players now buy land for their citizens; retuned with them (MC 34/30/36) (was 2.0)
# 0.48: Renown had grown to win 45% (MC 23/45/32), most in long games.
RENOWN_TARGET_MULT_048 = 1.15    # on every length: 900 / 1400 / 2100 (MC 29/36/33 with the tilt below)
RENOWN_TARGET_TILT_048 = 0.0     # extra for longer games: x (days / 7) ** this
FRONTIER_TARGET_TILT_048 = -0.13  # Frontier's land target x (days / 7) ** this: 95 / 105 / 115 (-0.25 overshot: 36/33/29)
PAIRED_SETTLER_BASE = 40.0
PAIRED_SETTLER_STEP = 2.0
# Land for Frontier games (0.18+). Was 1.5 + 0.05 a tile, and Frontier won all
# 8 simulated 6-player 10-day games. 3 + 0.08 ended that while Frontier bots
# still spent wonder-tile culture on land; once that became renown only
# (tile_renown), 3 + 0.08 left Frontier 5 wins of 40, so it eased back to
# 2 + 0.05 (12 of 40). 4.5 + 0.15 left Frontier no wins anywhere.
PAIRED_CLAIM_BASE = 2.0
PAIRED_CLAIM_STEP = 0.05
PAIRED_UPKEEP_TARGET_MULT = 1.40
SURVEY_CLAIM_DISCOUNT = 0.20
SURVEY_CLAIM_RADIUS = 3
# Raised from 0.80 for 0.36: tiles now pay every 10% of reviews, land pays for
# itself far faster, and at 0.80 Frontier won every 6-player test game by day
# 6-7 of 10. At 1.3 (110 tiles in a 10-day game) it wins about a quarter of
# 10- and 14-day games, on days 7-10. 1.5 left it no 7-day wins at all.
# 1.40 once Frontier was won the moment the target is held with upkeep covered,
# rather than after surviving a night: at 1.30 that took it to 46% of 360
# simulated games; 1.40 gives Frontier 32%, Renown 31%, Science 37%.
# 1.60 for 0.38, when tile gold began paying its face value: Frontier players
# had gold to spare, and a dearer nightly fee hardly slowed them.
TERRITORY_FRONTIER_TARGET_MULT = 1.377  # 0.45 (was 1.60): 95 / 110 / 125 tiles for 7 / 10 / 14 days
PROVINCE_DISPUTE_RADIUS = 2     # a rival Outpost this close contests the province
PROVINCE_POP_TARGET = 4
LAND_TERRAIN_EXCLUDE = ("ocean", "coast")
VICTORIES = ("science", "renown", "frontier")
SCIENCE_FINAL_TECH = "precision_oncology"
SCIENCE_PROJECT = "global_clinical_trial"
SCIENCE_TECH_WEIGHT = 0.75


# Both targets grow faster than the game length: culture buildings and cities
# compound, so a 14-day game at a straight-line target finished around day 11.
# 0.65 (was 0.8) for 0.36: with the Renown target at 1.25x, Renown won 0 of 32
# simulated 10- and 14-day games; 0.65 keeps 7-day games the same and takes
# the 14-day target from 701 to 631.
RENOWN_DAYS_EXPONENT = 1.25      # 0.45 (was 0.65): long games had Renown winning 60-75%. (at 0.8: 322 in 7 days, 430 in 10.) 1.4 left 10-day Renown winning 2 of 48;
                                 # with faster science in short games Renown culture comes sooner, so short
                                 # games need the higher per-day minimum and long ones a gentler climb
# 0.7 made the target grow faster than a land player can claim: they reached
# 96% of it in 7-day games but only 91% in 14-day ones, and the victory needs
# 100%. Sitting that close to a hard threshold meant any interference at all
# decided the game -- blocking moved a Frontier player's final land by half a
# tile at 10 days and its wins from 12 of 24 to 2. At 0.6 the 10-day spread
# across the three victories falls from 13 to 3 and 14-day is unchanged; 7-day
# games are pinned at 69 tiles by the formula either way.
# The trial grows faster than the calendar. A flat base could not satisfy both
# ends: 7- and 10-day games need 180 or less for Science to finish at all, while
# 14-day games need 200+ before Science stops running away (15 of 24 at 320).
# At 1.2 the trial is 180 / 276 / 413 across 7 / 10 / 14 days -- carryable by one
# capital in a short match, and wanting Laboratories in a long one, which is
# also the only place they are reachable (Medicine lands on day 5 of 14).
MISSION_DAYS_EXPONENT = 1.2

FRONTIER_DAYS_EXPONENT = 0.40    # 0.45 (was 0.6): Frontier fell behind in long games


def _days_factor(target_days, exponent):
    days = max(1, int(target_days or TARGET_GAME_DAYS))
    return (days / float(TARGET_GAME_DAYS)) ** exponent


# The Science Victory's research path is the same length in every game, so a
# short game didn't leave time to finish it. Short games earn science faster:
# 10/7 as much in 7 days (and 10/days below that). The speed-up used to stop
# dead at 10 days while the victory project kept getting dearer, which made
# 10-day games the tightest of all: in 1,500 Monte Carlo games Science won only
# 7-12% of 10-day games with 3+ players (0.2-0.4x its fair share) against a
# fair showing at 7 and 14. Now it tapers through these points (days, speed),
# straight lines between, 1.0 from the last one on. The 10-day speed was swept
# with tools/montecarlo.py (500 games each, 2-6 players): 1.0 -> Science 12% of
# games, 1.15 -> 25%, 1.2 -> 31% (0.93x fair), 1.25 -> 37%, 1.35 -> 48%.
SCIENCE_FULL_SPEED_DAYS = 10
SCIENCE_SPEED_POINTS = ((7, 10.0 / 7), (10, 1.2), (14, 1.0))

# 0.55.4+ games (paced_lengths): medium and long games are won later, about
# day 7-10 of 10 and 12-14 of 14 (they were won around day 7-8 and 9). Every
# victory is that much further away: the Renown and Frontier targets (fixed
# when the game is made) and research speed. 7-day games are unchanged.
LENGTH_PACE_POINTS = ((7, 1.0), (10, 1.15), (14, 1.4))
LENGTH_PACE_FRONTIER_EXP = 0.45  # the land target grows by pace ** this (land gets dear fast)
LENGTH_PACE_RENOWN_EXP = 1.6     # the renown target by pace ** this (renown speeds up as a game goes on)
LENGTH_PACE_SCIENCE_EXP = 0.85   # research is slower by pace ** this
# And by difficulty: games against Easy computer players are won later, against
# Hard ones sooner. A game's level_pace is set when it starts, from the levels of
# the computer players seated (their average; 1.0 with none), and multiplies the
# length pace above for every victory alike, so win rates are unchanged.
LEVEL_PACE = {"easy": 1.20, "normal": 1.0, "hard": 0.85}
# 0.56.10: short games (up to SHORT_GAME_DAYS) have their own, so they finish
# near day 7 against Easy, 6 against Normal and 4-5 against Hard.
SHORT_GAME_DAYS = 7
SHORT_LEVEL_PACE = {"easy": 1.15, "normal": 0.85, "hard": 0.68}
SIM_PACED_LENGTHS = 1    # tools/race_sim plays 0.55.4 games (0 for the 0.55.3 rules)
SIM_CHEAP_WORKS = 1       # tools/race_sim plays 0.63 games (0: Angkor Wat pays for your streak)
SIM_SCIENCE_REWORK = 1    # tools/race_sim plays 0.56.24 games (0 for the 0.56.23 rules)
# 0.55.4+ games (paced_lengths) don't end at their length: they run until
# someone wins, up to GAME_CAP_DAYS, or until no person has played for
# IDLE_END_DAYS. Either way the closest player then wins.
GAME_CAP_DAYS = 21
IDLE_END_DAYS = 7
SIM_GAME_CAP_DAYS = 21   # tools/race_sim: 21 plays open-ended games (0.55.4+) to day 21; 0 ends a game at its length


def by_length(points, target_days):
    """The value for a game this long, from (days, value) points; straight lines between."""
    days = max(1, int(target_days or TARGET_GAME_DAYS))
    if days <= points[0][0]:
        return points[0][1]
    for (d0, v0), (d1, v1) in zip(points, points[1:]):
        if days <= d1:
            return v0 + (v1 - v0) * (days - d0) / float(d1 - d0)
    return points[-1][1]


def length_pace(target_days):
    """How much further every victory is in a game this long (paced_lengths)."""
    days = max(1, int(target_days or TARGET_GAME_DAYS))
    pts = LENGTH_PACE_POINTS
    if days <= pts[0][0]:
        return pts[0][1]
    for (d0, p0), (d1, p1) in zip(pts, pts[1:]):
        if days <= d1:
            return p0 + (p1 - p0) * (days - d0) / float(d1 - d0)
    return pts[-1][1]


def level_pace(levels, target_days=None, long_pace=False):
    """How much further every victory is against these computer players (a level
    or a list of them; the average of their LEVEL_PACE, or SHORT_LEVEL_PACE in
    a short game; 1.0 with none). `long_pace`: 0.71+ games, whose long ones need less
    of it against Easy (LONG_EASY_PACE_071), or some reach GAME_CAP_DAYS."""
    if isinstance(levels, str):
        levels = [levels]
    short = target_days is not None and int(target_days or 0) <= SHORT_GAME_DAYS
    table = SHORT_LEVEL_PACE if short else LEVEL_PACE
    if long_pace and not short:
        table = dict(table, easy=by_length(LONG_EASY_PACE_071, target_days))
    paces = [table.get(lv, 1.0) for lv in (levels or ())]
    return sum(paces) / len(paces) if paces else 1.0


def science_speed(target_days):
    days = max(1, int(target_days or TARGET_GAME_DAYS))
    points = SCIENCE_SPEED_POINTS
    if days <= points[0][0]:
        return max(points[0][1], SCIENCE_FULL_SPEED_DAYS / float(days))
    for (d0, s0), (d1, s1) in zip(points, points[1:]):
        if days <= d1:
            return s0 + (s1 - s0) * (days - d0) / float(d1 - d0)
    return points[-1][1]


# 0.70+ games (country_kit): research by game length, on top of the above. With the better
# Library and more Foxglove, Science won 40-42% of 10- and 14-day games and 29% of 7-day ones.
SCIENCE_LENGTH_070 = ((7, 1.02), (10, 0.95), (14, 0.955))


# 0.71+ games (long_pace): medium and long games had crept shorter (a 14-day game ended
# around day 10 against Normal players), so every victory is further away again.
# (days, how much): the targets are that much higher, each step deeper into the tech
# tree adds that much to a tech's price (the first techs keep theirs, so a game starts
# as fast as ever), and the Trial's later phases cost that many times more.
LONG_TECH_STEP_071 = ((7, 0.0), (10, 0.08), (14, 0.285))
LONG_TRIAL_071 = ((7, 1.0), (10, 1.1), (14, 1.65))
RENOWN_TARGET_MULT_071 = ((7, 1.0), (10, 1.12), (14, 2.1))
FRONTIER_TARGET_MULT_071 = ((7, 1.10), (10, 1.21), (14, 1.36))
LONG_EASY_PACE_071 = ((10, 1.20), (14, 1.07))
SIM_LONG_PACE = 1            # tools/race_sim plays 0.71 games (0 for the lengths and Builders before)


def science_length_070(target_days):
    days = max(1, int(target_days or TARGET_GAME_DAYS))
    pts = SCIENCE_LENGTH_070
    if days <= pts[0][0]:
        return pts[0][1]
    for (d0, s0), (d1, s1) in zip(pts, pts[1:]):
        if days <= d1:
            return s0 + (s1 - s0) * (days - d0) / float(d1 - d0)
    return pts[-1][1]


def renown_minimum(target_days):
    return round(RENOWN_MIN_PER_DAY * TARGET_GAME_DAYS * _days_factor(target_days, RENOWN_DAYS_EXPONENT))


def frontier_target(land_tiles, players, target_days=TARGET_GAME_DAYS):
    """Land tiles for the Frontier Victory. Maps are sized for about the same land
    per player, so this is a fixed count; the share only caps it on maps with
    less land per player than usual (the old 24x16 map)."""
    per_player = land_tiles / max(2, int(players or 2))
    tiles = min(FRONTIER_TILES, FRONTIER_MAX_SHARE * per_player)
    return max(20, round(tiles * _days_factor(target_days, FRONTIER_DAYS_EXPONENT)))


def game_targets(land_tiles, players, target_days=TARGET_GAME_DAYS, works=True, wheel=True, paced=True,
                 level_pace=1.0, lands=False, trial=False, craft=False, long_pace=False):
    """Renown and Frontier targets for a new game. The add-on sends these to the
    server when it creates a game; the sandbox and the simulators use the same.
    `paced`: 0.55.4+ games, where longer games are won later (length_pace), and
    games against Easy computer players later still (level_pace). `lands`: 0.64+ games. `trial`: 0.68+ games.
    `craft`: 0.69+ games. `long_pace`: 0.71+ games, longer again."""
    pace = length_pace(target_days) * level_pace if paced else 1.0
    # Renown is a round number (to the nearest 100): 800, 1200, 1800 for 7, 10, 14 days
    # before 0.48; RENOWN_TARGET_MULT_048 and RENOWN_TARGET_TILT_048 raise it, more
    # for longer games (targets are fixed when a game is made, so only new ones change).
    renown = (renown_minimum(target_days) * PROVINCE_OBJECTIVES_RENOWN_TARGET_MULT * RENOWN_TARGET_MULT_048
              * (max(1, int(target_days or TARGET_GAME_DAYS)) / float(TARGET_GAME_DAYS)) ** RENOWN_TARGET_TILT_048)
    if works:       # 0.49+ games: Renown comes from Works (see WORKS)
        renown *= RENOWN_TARGET_MULT_051 if wheel else RENOWN_TARGET_MULT_049
    renown *= pace ** LENGTH_PACE_RENOWN_EXP
    if paced:
        renown *= by_length(RENOWN_TARGET_MULT_064, target_days) if lands else RENOWN_TARGET_MULT_0564
    land_mult = ((FRONTIER_TARGET_MULT_051 if wheel else 1.0) * pace ** LENGTH_PACE_FRONTIER_EXP
                 * ((by_length(FRONTIER_TARGET_MULT_064, target_days) if lands else FRONTIER_TARGET_MULT_0564) if paced else 1.0))
    if trial:
        land_mult *= FRONTIER_TARGET_MULT_068
    if craft:
        land_mult *= FRONTIER_TARGET_MULT_069
    if long_pace:
        renown *= by_length(RENOWN_TARGET_MULT_071, target_days)
        land_mult *= by_length(FRONTIER_TARGET_MULT_071, target_days)
    return {"renown": int(max(100, 100 * round(renown / 100.0))),
            # And land to the nearest 5: 95, 110, 125 before 0.48; FRONTIER_TARGET_TILT_048
            # (below 0) eases the longer games and leaves 7 days alone.
            "frontier": int(max(5, 5 * round(frontier_target(land_tiles, players, target_days)
                                             * TERRITORY_FRONTIER_TARGET_MULT
                                             * (max(1, int(target_days or TARGET_GAME_DAYS))
                                                / float(TARGET_GAME_DAYS)) ** FRONTIER_TARGET_TILT_048
                                             * land_mult / 5.0)))}


def river_tile(tile):
    """Whether this tile earns what river tiles earn. On older maps the river runs
    through the tile (no `river_sides`), so every one does."""
    return bool(tile.get("river")) and tile.get("river_sides", RIVER_TILE_SIDES) >= RIVER_TILE_SIDES


def is_land(terrain):
    return terrain not in LAND_TERRAIN_EXCLUDE
CITY_WORK_RADIUS = 2     # tiles a city can work


def eureka_discount(effects=None, dear=False):
    """Share of a tech's cost a Eureka takes off (more with the Oracle of Delphi).
    0.45+ games (dear: pricier techs) take less off."""
    base = EUREKA_DISCOUNT_045 if dear else EUREKA_DISCOUNT
    return min(0.9, base + (effects or {}).get("eureka_bonus", 0.0))


# 0.45+ games ("dear_techs"): a technology costs more the deeper it sits in the
# tree, so a fast player can't race through to Precision Oncology in a few days.
# The first techs keep their price; each step deeper adds DEAR_TECH_STEP.
DEAR_TECH_STEP = 0.15           # Precision Oncology 80 -> 150; the path to it 675 -> ~1035


def tech_depth(tech_id, _memo={}):
    """Steps from the roots of the tree (Pottery, Agriculture, Mining are 0)."""
    if tech_id not in _memo:
        reqs = TECHS[tech_id].get("reqs") or ()
        _memo[tech_id] = 0 if not reqs else 1 + max(tech_depth(r) for r in reqs)
    return _memo[tech_id]


def tech_base_cost(tech_id, dear=False, step=0.0):
    """A tech's price before Eurekas and spies. `step`: 0.71+ long games (LONG_TECH_STEP_071)."""
    base = TECHS[tech_id]["cost"]
    if not dear:
        return base
    # Kept to round numbers (multiples of 5), like the prices it replaces.
    deep = tech_depth(tech_id)
    return max(5, 5 * int(round(base * (1.0 + DEAR_TECH_STEP * deep) * (1.0 + step * max(0, deep - 1)) / 5.0)))


def tech_cost(tech_id, has_eureka, discount=EUREKA_DISCOUNT, spied=False, dear=False, step=0.0):
    """What this tech costs. A Eureka takes a share off; a rival's spy doubles
    what is left, so a Eureka is still worth having on a spied tech."""
    base = tech_base_cost(tech_id, dear, step)
    cost = round(base * (1.0 - discount)) if has_eureka else base
    return round(cost * SPY_TECH_MULT) if spied else cost


def unlocked_by(tech_id):
    """Everything a tech makes buildable, read straight off the items' own tech
    field. A hand-kept list here drifted out of date and named things that
    never existed."""
    out = []
    for kind, table in (("building", BUILDINGS), ("unit", UNITS), ("wonder", WONDERS),
                        ("project", PROJECTS)):
        for iid, spec in table.items():
            if spec.get("tech") == tech_id:
                out.append((kind, iid))
    return out


# How a tile can differ from its terrain's usual yield (varied_terrain maps):
# (weight, change). About half of each terrain is standard; the rest gets +1
# in what that terrain is known for, or trades one yield for another, so the
# average tile is only a quarter of a point richer.
YIELD_VARIANTS = {
    "grassland": [(55, {}), (20, {"food": 1}), (15, {"food": -1, "prod": 1}), (10, {"gold": 1})],
    "plains":    [(50, {}), (20, {"prod": 1}), (15, {"food": 1}), (15, {"prod": -1, "gold": 1})],
    "savanna":   [(55, {}), (15, {"food": 1}), (15, {"gold": 1}), (15, {"gold": -1, "prod": 1})],
    "forest":    [(50, {}), (25, {"prod": 1}), (15, {"food": -1, "gold": 1}), (10, {"food": 1})],
    "marsh":     [(55, {}), (20, {"food": 1}), (15, {"gold": 1}), (10, {"food": -1, "prod": 1})],
    "hills":     [(50, {}), (25, {"prod": 1}), (15, {"prod": -1, "food": 1}), (10, {"gold": 1})],
    "highland":  [(50, {}), (20, {"food": 1}), (20, {"prod": 1}), (10, {"gold": 1})],
    "desert":    [(50, {}), (25, {"gold": 1}), (15, {"prod": 1}), (10, {"food": 1})],
    "badlands":  [(50, {}), (25, {"prod": 1}), (25, {"gold": 1})],
    "tundra":    [(55, {}), (25, {"prod": 1}), (20, {"food": 1})],
    "coast":     [(60, {}), (25, {"food": 1}), (15, {"gold": 1})],
}


def improvement_at(improvement, terrain):
    """An improvement's rules on this terrain: a Wind Farm pays less at sea."""
    spec = IMPROVEMENTS.get(improvement or "")
    return dict(spec, **spec["sea"]) if spec and spec.get("sea") and terrain == "coast" else spec


def tile_yields(terrain, resource=None, improvement=None, variant=None):
    """Yields for a map tile, including any bonus resource and improvement,
    and the tile's own twist on its terrain (`yield_var`) where it has one."""
    base = TERRAIN[terrain]
    out = {"food": base["food"], "prod": base["prod"], "gold": base["gold"]}
    for extra in (RESOURCES.get(resource or ""), improvement_at(improvement, terrain), variant):
        for k in ("food", "prod", "gold"):
            out[k] += (extra or {}).get(k, 0)
    for k in out:
        out[k] = max(0, out[k])
    return out
