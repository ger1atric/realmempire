"""Deterministic hex map generation.

Client and server both run this from the same seed, so the server only has to
store an integer instead of 400 tiles. Pure stdlib -- no numpy.

Coordinates are axial (q, r); tiles are keyed "q,r" for JSON friendliness.
"""

# Importable both as an add-on package and standalone (headless tests).
try:
    from . import rules
except ImportError:
    import rules  # noqa: F401


import heapq
import math
import functools
import random


# The original fixed map. Games created before maps scaled with player count
# still regenerate from these, so they must never change.
DEFAULT_W = 24
DEFAULT_H = 16
LEGACY_SIZE = (DEFAULT_W, DEFAULT_H)

# Square maps that grow with the player count, about 320 tiles per player.
# Equal rows and columns come out slightly wider than tall on screen, because a
# hex column is narrower than a hex row is tall -- which suits the map pane.
MAP_SIDE_BY_PLAYERS = {2: 26, 3: 31, 4: 36, 5: 40, 6: 44}
# 0.64+ games (new_lands): about 30% more tiles, nearly all of it sea and islands.
MAP_SIDE_NEW_LANDS = {2: 30, 3: 35, 4: 41, 5: 46, 6: 50}


# 0.69+ games: about as many tiles, but wider, and joined east to west (LOOP).
MAP_SIZE_LOOP = {2: (40, 24), 3: (48, 26), 4: (56, 30), 5: (64, 34), 6: (68, 36)}


def size_for_players(players, new_lands=False, loop=False):
    if loop:
        return MAP_SIZE_LOOP[max(2, min(int(players or 2), 6))]
    sides = MAP_SIDE_NEW_LANDS if new_lands else MAP_SIDE_BY_PLAYERS
    side = sides[max(2, min(int(players or 2), max(sides)))]
    return side, side

# Target share of the map for each band. Classification uses percentiles of the
# actual noise rather than fixed cutoffs, so no seed can produce a map with one
# mountain on it or no dry land.
P_OCEAN = 0.30
P_MOUNTAIN = 0.06
P_HILLS = 0.16
P_HILL_OF_HIGH = 0.45  # of the non-mountain high ground; the rest is open highland
P_DESERT = 0.16      # of remaining land, driest first
P_FOREST = 0.28      # of remaining land, wettest first
P_GRASSLAND = 0.34   # of remaining land, next wettest

NEIGHBORS = ((1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1))


# Asked for millions of times a simulated game, always about the same few
# thousand tiles.
@functools.lru_cache(maxsize=65536)
def key(q, r):
    return f"{q},{r}"


@functools.lru_cache(maxsize=65536)
def unkey(k):
    q, r = k.split(",")
    return int(q), int(r)


# A looping map (0.69+) joins its east and west sides. Its tiles' q carries the map's
# width: LOOP x width is added to it, so everything that works from two tiles alone
# (neighbors, distance) knows where the join is. No older map has a q near LOOP.
LOOP = 1000


def on_map(q, r):
    """The tile really at (q, r): on a looping map, past one side is the other side."""
    if q < 500:
        return q, r
    width = (q + 500) // LOOP
    col = q - LOOP * width + (r - (r & 1)) // 2
    return (q, r) if 0 <= col < width else (q - col + col % width, r)


def neighbors(q, r):
    if q < 500:
        return [(q + dq, r + dr) for dq, dr in NEIGHBORS]
    return [on_map(q + dq, r + dr) for dq, dr in NEIGHBORS]


@functools.lru_cache(maxsize=65536)
def neighbor_keys(k):
    """The keys of the six tiles around tile k."""
    return tuple(key(*n) for n in neighbors(*unkey(k)))


def distance(a, b):
    (q1, r1), (q2, r2) = a, b
    dq, dr = q1 - q2, r1 - r2
    d = (abs(dq) + abs(dq + dr) + abs(dr)) // 2
    if q1 < 500:
        return d
    width = (q1 + 500) // LOOP
    dq += width if dq + dr / 2.0 < 0 else -width        # the other way round
    return min(d, (abs(dq) + abs(dq + dr) + abs(dr)) // 2)


# ---------------------------------------------------------------------------
# Value noise
# ---------------------------------------------------------------------------

class _Noise:
    """Seeded multi-octave value noise over a coarse lattice."""

    def __init__(self, seed, octaves=3, scale=1.0, loop=0):
        """loop: how many times as wide as tall the map is, when its sides join."""
        self.octaves, self.loop = [], loop
        if loop:
            for o in range(octaves):
                rng = random.Random(seed * 977 + o * 131)
                rows = max(2, int(round(2 ** (o + 2) * scale / loop ** .5)))
                cols = max(3, int(round(rows * loop)))
                self.octaves.append(((cols, rows), [[rng.random() for _ in range(cols)] for _ in range(rows + 1)], 0.5 ** o))
            return
        for o in range(octaves):
            rng = random.Random(seed * 977 + o * 131)
            # scale 1.0 reproduces the original lattice exactly
            size = int(round(2 ** (o + 2) * scale)) + 1
            grid = [[rng.random() for _ in range(size)] for _ in range(size)]
            self.octaves.append((size, grid, 0.5 ** o))

    @staticmethod
    def _smooth(t):
        return t * t * (3 - 2 * t)

    def at(self, x, y):
        """x, y in [0, 1]."""
        total, norm = 0.0, 0.0
        if self.loop:
            for (cols, rows), grid, amp in self.octaves:
                gx, gy = x * cols, min(max(y, 0.0), 1.0) * rows
                x0, y0 = math.floor(gx), min(int(gy), rows - 1)
                tx, ty = self._smooth(gx - x0), self._smooth(gy - y0)
                a, b = x0 % cols, (x0 + 1) % cols
                top = grid[y0][a] * (1 - tx) + grid[y0][b] * tx
                bot = grid[y0 + 1][a] * (1 - tx) + grid[y0 + 1][b] * tx
                total += (top * (1 - ty) + bot * ty) * amp
                norm += amp
            return total / norm
        for size, grid, amp in self.octaves:
            gx, gy = x * (size - 1), y * (size - 1)
            x0, y0 = int(gx), int(gy)
            x1, y1 = min(x0 + 1, size - 1), min(y0 + 1, size - 1)
            tx, ty = self._smooth(gx - x0), self._smooth(gy - y0)
            top = grid[y0][x0] * (1 - tx) + grid[y0][x1] * tx
            bot = grid[y1][x0] * (1 - tx) + grid[y1][x1] * tx
            total += (top * (1 - ty) + bot * ty) * amp
            norm += amp
        return total / norm


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------

def generate(seed, width=DEFAULT_W, height=DEFAULT_H, players=2, expanded_biomes=False,
             varied_terrain=False, resource_rarity=False, volcanoes=False, border_rivers=False,
             more_wonders=False, more_resources=False, wonder_land=False, new_lands=False,
             wonder_ground=False, foxglove=False, wonder_craft=False, countries=None):
    """Build a map from its seed. Every flag must match how the game was made:
    changing what a seed produces would reshape matches already in progress.

    varied_terrain (0.36+ games): open highland splits the hill band, tundra
    reaches down beside mountain ranges, and tiles vary a little in yield.
    resource_rarity (0.38+ games): some resources (gems) turn up less often.
    volcanoes: 0 none; 1 the 0.42 count; 2 (0.43+ games) one more (place_volcanoes);
    3 (0.48+ games) also an ash ring two tiles out, and further from starts.
    True counts as 1.
    border_rivers (0.57+ games): rivers run along the sides between tiles
    (_carve_border_rivers) instead of through them.
    more_wonders (0.58+ games): natural wonders also come from the `added` kinds.
    more_resources (0.59+ games): dates, furs, sheep, horses, pearls and oases
    are mixed in (_add_resources).
    wonder_land (0.64+ games): the same map, but tiles beside a natural wonder pay
    by rules.WONDER_LAND (state.wonder_land_bonus).
    wonder_craft (0.69+ games): the same map, but by rules.WONDER_CRAFT.
    wonder_ground (0.66+ games): natural wonders stand in land like the real
    place's (rules.WONDER_GROUND), and a river runs through the Grand Canyon.
    foxglove (0.68+ games): Foxglove tiles, spread anywhere; "near" puts two of them by every start (_place_foxglove).
    countries (0.70+ games): the country in each seat (None for an empty one). The land is
    the same, but each starts where it suits them (rules.HOMELANDS).
    A new_lands map wider than it is tall (0.69+ games) joins east to west: see LOOP.
    new_lands (0.64+ games): seas, gulfs and islands anywhere on the map, bending
    ranges with passes, forest on their windy side and desert behind (see NEW LANDS).
    """
    rng = random.Random(seed)
    legacy = (width, height) == LEGACY_SIZE
    side = max(width, height)
    # Elevation keeps its broad shape so bigger maps are still one main
    # continent rather than a scatter of islands; extra octaves add local detail.
    loop = width / float(height) if new_lands and width > height else 0
    if loop:
        side = math.sqrt(width * height)
    extra = 0 if side <= 24 else (1 if side <= 36 else 2)
    elev_n = _Noise(seed, 4 + extra, loop=loop)
    # Moisture scales with the map, so deserts and forests stay a sensible
    # number of tiles across instead of stretching into huge single blobs.
    moist_n = _Noise(seed + 7919, 3, scale=1.0 if legacy else side / 24.0, loop=loop)
    ridge_n = None if legacy else _Noise(seed + 104729, 2, scale=side / 10.0, loop=loop)

    raw = []
    coastline = (_LoopCoastline(seed, players, loop) if loop else _Coastline(seed, players)) if new_lands else None
    for row in range(height):
        for col in range(width):
            # offset -> axial
            q = col - (row - (row & 1)) // 2 + (LOOP * width if loop else 0)
            r = row
            nx, ny = col / (float(width) if loop else width - 1.0), row / (height - 1.0)

            elev = elev_n.at(nx, ny)
            # Pull elevation down near the border so the landmass is a continent.
            edge = min(nx, 1 - nx, ny, 1 - ny) * 2.2
            elev = (coastline.shape(elev, nx, ny) if coastline else
                    elev * min(1.0, 0.30 + 1.20 * min(edge, 1.0)))

            entry = {
                "q": q, "r": r, "col": col, "row": row,
                "elev": elev, "moist": moist_n.at(nx, ny),
                "polar": abs(ny - 0.5) * 2.0,
            }
            if coastline:
                entry["polar"] += .5 * ((coastline.rim.at(nx, ny) if loop else coastline.rim.at(ny, nx)) - .5)     # the cold reaches unevenly
            if ridge_n is not None:
                # Ridged noise peaks along lines, so mountains form chains.
                entry["ridge"] = 1.0 - abs(2.0 * ridge_n.at(nx, ny) - 1.0)
            raw.append(entry)

    _classify_all(raw, ranges=ridge_n is not None, highland=varied_terrain,
                  spines=(random.Random(seed + 2147483647)
                          if varied_terrain and ridge_n is not None else None),
                  new_lands=new_lands)

    tiles = {}
    for t in raw:
        tiles[key(t["q"], t["r"])] = {
            "q": t["q"], "r": t["r"], "col": t["col"], "row": t["row"],
            "terrain": t["terrain"],
            "elev": round(t["elev"], 3),
            "moist": round(t["moist"], 3),
            "resource": None,
            "river": False,
            "owner": None,
            "improvement": None,
            "natural_wonder": None,
            "near_wonder": None,
            "village": False,
        }
        if t.get("pass"):
            tiles[key(t["q"], t["r"])]["pass"] = True

    _mark_coast(tiles)
    if new_lands:
        _widen_shallows(tiles, seed)
    if varied_terrain:
        _dig_lakes(tiles, random.Random(seed + 8191), LAKE_LAND_PER_LAKE * (2 if new_lands else 1))
    segments = None
    if border_rivers:
        segments = _carve_border_rivers(tiles, random.Random(seed + 611953),
                                        max(BORDER_RIVERS_MIN, round(width * height / BORDER_RIVERS_PER)))
    else:
        _carve_rivers(tiles, rng, count=5 if legacy else max(5, round(width * height / 130)))
    if expanded_biomes:
        _add_biomes(tiles, random.Random(seed + 170141), alpine=varied_terrain)
    _scatter_resources(tiles, rng, random.Random(seed + 7919) if resource_rarity else None)
    if more_resources:
        _add_resources(tiles, random.Random(seed + 433494437), rare=new_lands)
    if varied_terrain:
        _vary_yields(tiles, random.Random(seed + 524287))
    if legacy:
        starts = _pick_starts(tiles, rng, players, width, height)
    elif new_lands:
        starts = (_suited_starts(tiles, players, countries, seed) if countries and any(countries) else None) or _pick_starts_new_lands(tiles, players)
        _join_starts(tiles, starts)
    else:
        starts = _pick_starts_scaled(tiles, players)

    world = {
        "seed": seed, "width": width, "height": height,
        "tiles": tiles, "starts": starts,
    }
    if segments is not None:
        world["rivers"] = segments
    if new_lands:
        world["new_lands"] = True
    if wonder_ground and new_lands:
        world["wonder_ground"] = True
    place_features(world, players, more_wonders=more_wonders)
    if wonder_land:
        world["wonder_land"] = True
        for t in tiles.values():
            if t["near_wonder"] or t["natural_wonder"]:
                t["wonder_land"] = True
                if wonder_craft:
                    t["wonder_craft"] = True
        if wonder_craft:
            world["wonder_craft"] = True
    if countries and new_lands:
        world["countries"] = list(countries)
    if volcanoes:
        place_volcanoes(world, players, int(volcanoes))
    if new_lands:
        _set_floods(world)
    if foxglove:
        _place_foxglove(world, random.Random(seed + 2971215073), foxglove in ("near", "few"),
                        rules.FOXGLOVE_FEW_PER if foxglove == "few" else rules.FOXGLOVE_LAND_PER, plenty=bool(countries))
    return world


def _place_foxglove(world, rng, near_starts=False, land_per=rules.FOXGLOVE_LAND_PER, plenty=False):
    """0.68+ maps: Foxglove tiles well apart, wherever they fall, so some players
    have to go and find theirs. `near_starts`: FOXGLOVE_NEAR in reach of every
    start first, the same for everyone, then one more for every `land_per` land tiles
    (`plenty`: 0.70+ maps, where more of it is spread; a bigger number leaves out the last of them and moves none). Placed last, from its own
    stream, so the rest of the map is as it would be without them."""
    tiles, starts = world["tiles"], [tuple(s) for s in world["starts"]]
    spec = rules.RESOURCES["foxglove"]
    order = sorted(tiles)
    rng.shuffle(order)
    taken = set()

    def fits(k, plain=True):
        t = tiles[k]
        return (k not in taken and t["terrain"] in spec["terrain"] and not t["natural_wonder"]
                and not t.get("volcano") and not t.get("village") and not t.get("pass")
                and tuple(unkey(k)) not in starts and not (plain and t["resource"]))

    def put(k):
        tiles[k]["resource"] = "foxglove"
        taken.add(k)

    for s in starts if near_starts else ():
        have = 0
        for reach, plain in ((rules.FOXGLOVE_REACH, True), (rules.FOXGLOVE_REACH, False),
                             (rules.FOXGLOVE_REACH + 1, True), (rules.FOXGLOVE_REACH + 2, False)):
            near = [k for k in order if have < rules.FOXGLOVE_NEAR
                    and 1 < distance(unkey(k), s) <= reach and fits(k, plain)]
            for k in near:
                if have >= rules.FOXGLOVE_NEAR:
                    break
                # Two tiles apart where there is room, so each can have its own Apothecary land.
                if plain and any(distance(unkey(k), unkey(o)) < 2 for o in taken):
                    continue
                put(k)
                have += 1
    land = sum(1 for t in tiles.values() if rules.is_land(t["terrain"]))
    base, per = rules.FOXGLOVE_SPREAD_070 if plenty else (rules.FOXGLOVE_SPREAD_BASE, rules.FOXGLOVE_SPREAD_PER)
    more = (round(land / float(land_per)) if near_starts
            else base + round(land / float(per)))
    clear, gap = (rules.FOXGLOVE_REACH + 1, rules.FOXGLOVE_GAP) if near_starts else (0, rules.FOXGLOVE_SPREAD_GAP_070 if plenty else rules.FOXGLOVE_SPREAD_GAP)
    for k in order:
        if more <= 0:
            break
        if (fits(k) and all(distance(unkey(k), s) > clear for s in starts)
                and all(distance(unkey(k), unkey(o)) >= gap for o in taken)):
            put(k)
            more -= 1
    world["foxglove"] = sorted(taken)


def _pct(sorted_vals, fraction):
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(len(sorted_vals) * fraction)))
    return sorted_vals[idx]


def _classify_all(raw, ranges=False, highland=False, spines=None, new_lands=False):
    """Assign terrain by percentile so the mix is stable across seeds.

    With `ranges`, the highest ground is split between mountains and hills by a
    ridge pattern instead of by height alone. Height alone put every mountain in
    one solid block at the peak of the continent; this gives chains of mountains
    with hills between them.
    """
    elevs = sorted(t["elev"] for t in raw)
    sea_level = _pct(elevs, P_OCEAN_NEW_LANDS if new_lands else P_OCEAN)
    mountain_line = _pct(elevs, 1.0 - P_MOUNTAIN)
    hill_line = _pct(elevs, 1.0 - P_MOUNTAIN - P_HILLS)

    ridge_line = highland_line = None
    if spines is not None:
        # Mountains no longer come from height: height only draws the coast,
        # and ranges are walked across the land as lines (see _raise_ranges).
        for t in raw:
            t["terrain"] = "ocean" if t["elev"] <= sea_level else None
        (_raise_bent_ranges if new_lands else _raise_ranges)(raw, spines)
        land = [t for t in raw if t["terrain"] is None]
    elif ranges:
        # Within the high ground, ridge lines alone pick the mountains. Weighting
        # by height as well pulled them back into one block at the summit
        # (tuned: largest block on a 6-player map went from 72 tiles to 14).
        high = [t for t in raw if t["elev"] >= hill_line]
        share = P_MOUNTAIN / (P_MOUNTAIN + P_HILLS)
        ridges = sorted(t["ridge"] for t in high)
        ridge_line = _pct(ridges, 1.0 - share)
        # Split what's left of the high ground by ruggedness too. Taking the
        # whole band as hills gave one block averaging 112 tiles, a sixth of the
        # world; this keeps hills on the broken ground near the ridges and lays
        # open highland over the smooth part.
        highland_line = (_pct(ridges, (1.0 - share) * (1.0 - P_HILL_OF_HIGH))
                         if highland else float("-inf"))

    if spines is None:
        land = []
    for t in (raw if spines is None else ()):
        if t["elev"] <= sea_level:
            t["terrain"] = "ocean"
        elif ranges and t["elev"] >= hill_line:
            if t["ridge"] >= ridge_line:
                t["terrain"] = "mountain"
            elif t["ridge"] >= highland_line:
                t["terrain"] = "hills"
            else:
                t["terrain"] = "highland"

        elif not ranges and t["elev"] >= mountain_line:
            t["terrain"] = "mountain"
        elif not ranges and t["elev"] >= hill_line:
            t["terrain"] = "hills"
        else:
            t["terrain"] = None
            land.append(t)

    # Flat land splits by moisture percentile, with cold poles overriding.
    moists = sorted(t["moist"] for t in land)
    dry_line = _pct(moists, P_DESERT)
    grass_line = _pct(moists, 1.0 - P_FOREST - P_GRASSLAND)
    forest_line = _pct(moists, 1.0 - P_FOREST)

    for t in land:
        if t["polar"] > 0.88:
            t["terrain"] = "tundra"
        elif t["moist"] <= dry_line:
            t["terrain"] = "desert"
        elif t["moist"] >= forest_line:
            t["terrain"] = "forest"
        elif t["moist"] >= grass_line:
            t["terrain"] = "grassland"
        else:
            t["terrain"] = "plains"


RANGE_PASS_CHANCE = 0.10   # a step of a range left as hills: a pass through it
RANGE_THICKEN_CHANCE = 0.30  # a step that also raises a peak beside the line
RANGE_TURN = 0.28          # radians of drift per step; low keeps ranges long and straight
RANGE_LIFT = {"mountain": 0.30, "hills": 0.16, "highland": 0.08}


def _raise_ranges(raw, rng):
    """Walk mountain ranges across the land as winding lines, then lay hills
    and highland along their flanks.

    Height used to pick the mountains, and height is always greatest in the
    middle of the continent (the edge falloff that makes it one landmass), so
    every range sat in one central block: mountains were twice as likely as
    land in general to be in the middle third of the map. Here height only
    decides the coast. Ranges start anywhere inland and run until they reach
    the sea or their length, with the odd pass and a peak or two beside the
    line; hills hug a range and highland lies one step further out. Shares of
    mountain, hills and highland are the same as before.
    """
    by = {(t["q"], t["r"]): t for t in raw}
    land = [k for k in sorted(by) if by[k]["terrain"] is None]
    if not land:
        return
    n = len(raw)
    side = max(t["col"] for t in raw) + 1
    want_m = round(n * P_MOUNTAIN)
    want_h = round(n * P_HILLS * P_HILL_OF_HIGH)
    want_hl = round(n * P_HILLS * (1.0 - P_HILL_OF_HIGH))

    def is_land(k):
        return k in by and by[k]["terrain"] is None

    def heading_of(dq, dr):
        x, y = 3 ** 0.5 * (dq + dr / 2.0), 1.5 * dr
        m = (x * x + y * y) ** 0.5
        return x / m, y / m

    steps = [(d, heading_of(*d)) for d in NEIGHBORS]
    inland = [k for k in land if all(is_land((k[0] + dq, k[1] + dr)) for dq, dr in NEIGHBORS)]
    peaks, passes = set(), set()
    for _attempt in range(400):
        if len(peaks) >= want_m:
            break
        q, r = rng.choice(inland or land)
        angle = rng.uniform(0, 6.2832)
        for _step in range(rng.randint(max(6, side // 4), max(10, side // 2))):
            (passes if rng.random() < RANGE_PASS_CHANCE else peaks).add((q, r))
            if rng.random() < RANGE_THICKEN_CHANCE:
                dq, dr = rng.choice(NEIGHBORS)
                if is_land((q + dq, r + dr)):
                    peaks.add((q + dq, r + dr))
            if len(peaks) >= want_m:
                break
            angle += rng.gauss(0.0, RANGE_TURN)
            hx, hy = math.cos(angle), math.sin(angle)
            ahead = [((q + d[0], r + d[1]), v[0] * hx + v[1] * hy) for d, v in steps
                     if is_land((q + d[0], r + d[1]))]
            ahead = [a for a in ahead if a[1] > 0.5]
            if not ahead:
                break                      # reached the sea: the range ends there
            q, r = max(ahead, key=lambda a: a[1])[0]
    passes -= peaks
    for k in peaks:
        by[k]["terrain"] = "mountain"

    # Flanks: ragged bands by distance from the nearest peak.
    dist = {k: 0 for k in peaks}
    frontier = sorted(peaks)
    while frontier:
        nxt = []
        for q, r in frontier:
            for dq, dr in NEIGHBORS:
                k = (q + dq, r + dr)
                if is_land(k) and k not in dist:
                    dist[k] = dist[(q, r)] + 1
                    nxt.append(k)
        frontier = nxt
    flank = sorted((dist[k] - (0.6 if k in passes else 0.0) + rng.random() * 1.3, k)
                   for k in land if k in dist and dist[k] > 0 and by[k]["terrain"] is None)
    for i, (score, k) in enumerate(flank):
        if i < want_h and score < 3.2:
            by[k]["terrain"] = "hills"
        elif i < want_h + want_hl and score < 5.0:
            by[k]["terrain"] = "highland"
        else:
            break
    for t in raw:
        t["elev"] += RANGE_LIFT.get(t["terrain"], 0.0)   # so rivers run off the ranges


ALPINE_CHANCE = 0.30     # of eligible tiles beside a range
ALPINE_POLAR = 0.34      # ...and only this far from the equator or beyond


def _alpine_tundra(tiles, rng, max_row):
    """Cold ground high in the ranges, as well as at the poles.

    Polar tundra alone put it on 1.3% of the map, so a whole biome was a
    curiosity most games never showed. Mountains are cold too: this gives the
    tiles touching a range a chance of turning tundra, away from the equator,
    which keeps it uncommon but reliably present and puts it where it reads as
    altitude rather than latitude.
    """
    cold = []
    for k in sorted(tiles):
        t = tiles[k]
        if t["terrain"] not in ("highland", "hills", "plains", "grassland"):
            continue
        if abs(t["row"] / max_row - 0.5) * 2.0 < ALPINE_POLAR:
            continue
        near = [tiles.get(key(*n), {}).get("terrain") for n in neighbors(t["q"], t["r"])]
        if "mountain" in near:
            cold.append(t)
    for t in cold:
        if rng.random() < ALPINE_CHANCE:
            t["terrain"] = "tundra"


def _mark_coast(tiles):
    # Decide the whole set before mutating -- otherwise each new coast tile
    # makes its ocean neighbour qualify too and the label floods the map.
    coastal = [
        k for k, t in tiles.items()
        if t["terrain"] == "ocean" and any(
            tiles.get(key(*n), {}).get("terrain", "ocean") not in ("ocean", "coast")
            for n in neighbors(t["q"], t["r"])
        )
    ]
    for k in coastal:
        tiles[k]["terrain"] = "coast"


LAKE_LAND_PER_LAKE = 120    # one lake per this many land tiles
LAKE_SIZE = (3, 10)          # tiles in one lake
LAKE_FROM_SEA = 3            # a lake starts at least this far from the ocean, so it isn't a bay
LAKE_GAP = 5                 # and this far from another lake, so they don't join into a sea
LAKE_ROUGHNESS = 1.4         # randomness in how a lake grows: 0 is a neat hexagon, higher is ragged


def _dig_lakes(tiles, rng, land_per_lake=LAKE_LAND_PER_LAKE):
    """Small inland lakes in the lowlands, so the continent isn't one open plain.

    A lake is shallow water (the same terrain as the coast), so units walk
    round it, cities can work it, and it counts as waterfront. Lakes grow as
    rounded, ragged blobs: each new tile is the neighbour touching the most
    lake so far, give or take LAKE_ROUGHNESS. (Long thin lakes were tried and
    read as rivers.) Tiles are marked `lake` so the map can tell them from the sea.
    """
    land = [t for k, t in sorted(tiles.items()) if rules.is_land(t["terrain"])]
    if not land:
        return
    sea = [(t["q"], t["r"]) for t in tiles.values() if t["terrain"] in ("ocean", "coast")]
    low = sorted(t["elev"] for t in land)
    lowland = low[int(len(low) * 0.6)]          # the lower 60% of the land

    def far_from(points, q, r, d):
        return all(distance((q, r), p) >= d for p in points)

    def near_sea(d):
        """Every place closer than d to the sea."""
        steps = [(q, r) for q in range(1 - d, d) for r in range(1 - d, d) if distance((0, 0), (q, r)) < d]
        return {on_map(q + a, r + b) for q, r in sea for a, b in steps}
    shore, beside = near_sea(LAKE_FROM_SEA), near_sea(2)
    options = [t for t in land if t["elev"] <= lowland and t["terrain"] not in ("mountain", "hills")
               and (t["q"], t["r"]) not in shore]
    rng.shuffle(options)
    want = max(2, len(land) // land_per_lake)
    centres, dug = [], set()
    for start in options:
        if len(centres) >= want:
            break
        if not far_from(centres, start["q"], start["r"], LAKE_GAP):
            continue

        def touches_other(q, r):
            return any(n in dug for n in neighbors(q, r)) or (q, r) in dug
        if touches_other(start["q"], start["r"]):
            continue
        size = rng.randint(*LAKE_SIZE)
        lake = [(start["q"], start["r"])]
        while len(lake) < size:
            inside = set(lake)
            edge = {}
            for q, r in lake:
                for nq, nr in neighbors(q, r):
                    if (nq, nr) in inside or (nq, nr) in edge:
                        continue
                    t = tiles.get(key(nq, nr))
                    if (t is None or not rules.is_land(t["terrain"]) or t["terrain"] == "mountain"
                            or (nq, nr) in beside or touches_other(nq, nr)):
                        continue
                    touching = sum(n in inside for n in neighbors(nq, nr))
                    edge[(nq, nr)] = touching + rng.random() * LAKE_ROUGHNESS
            if not edge:
                break
            lake.append(max(sorted(edge), key=lambda qr: edge[qr]))
        if len(lake) < LAKE_SIZE[0]:
            continue
        for q, r in lake:
            t = tiles[key(q, r)]
            t["terrain"], t["lake"] = "coast", True
        dug.update(lake)
        centres.append((start["q"], start["r"]))


def _carve_rivers(tiles, rng, count=5):
    """Walk downhill from wet high ground; tiles along the path get a river.

    Sources are drawn only from damp highlands, and a river that wanders into
    desert usually dries up rather than running through it -- otherwise every
    map ends up with waterways crossing its driest ground.
    """
    land = [t for t in tiles.values() if t["terrain"] not in ("ocean", "coast")]
    if not land:
        return
    moists = sorted(t["moist"] for t in land)
    wet_enough = moists[int(len(moists) * 0.45)]

    peaks = sorted(
        (t for t in tiles.values()
         if t["terrain"] in ("mountain", "hills") and t["moist"] >= wet_enough),
        key=lambda t: -t["elev"],
    )
    if not peaks:
        return

    for _ in range(count):
        cur = rng.choice(peaks[:max(1, len(peaks) // 3)])
        seen = set()
        for _step in range(18):
            k = key(cur["q"], cur["r"])
            if k in seen:
                break
            seen.add(k)
            if cur["terrain"] in ("ocean", "coast"):
                break
            # Dry ground usually swallows the river.
            if cur["terrain"] == "desert" and rng.random() < 0.8:
                break
            if cur["terrain"] == "tundra" and rng.random() < 0.5:
                break
            cur["river"] = True
            opts = [tiles[key(*n)] for n in neighbors(cur["q"], cur["r"])
                    if key(*n) in tiles and key(*n) not in seen]
            if not opts:
                break
            nxt = min(opts, key=lambda t: t["elev"])
            # Where the water goes next, so the map can draw one joined-up river.
            # Recorded only; it draws no random numbers, so maps are unchanged.
            flow = cur.setdefault("river_to", [])
            if key(nxt["q"], nxt["r"]) not in flow:
                flow.append(key(nxt["q"], nxt["r"]))
            cur = nxt


# Border rivers (0.57+): a map gets one for every BORDER_RIVERS_PER tiles.
BORDER_RIVERS_PER = 190
BORDER_RIVERS_MIN = 5
BORDER_RIVER_LENGTH = 24         # sides a river runs along, at most
BORDER_RIVER_SHORTEST = 4        # shorter ones are dropped
BORDER_RIVER_SIDES = 3           # one river never wraps more sides of a tile than this


def _corners(q, r):
    """The six corners of a tile, each named by the three tiles that meet there."""
    ns = neighbors(q, r)
    return [tuple(sorted(((q, r), ns[i], ns[(i + 1) % 6]))) for i in range(6)]


def _corner_steps(corner):
    """[(next corner, (tile, tile))]: along each of the three sides that meet at
    a corner, and the two tiles that side runs between."""
    out = []
    for i in range(3):
        a, b = [corner[j] for j in range(3) if j != i]
        third = [n for n in neighbors(*a) if n in neighbors(*b) and n != corner[i]][0]
        out.append((tuple(sorted((a, b, third))), (a, b)))
    return out


def _carve_border_rivers(tiles, rng, count):
    """Rivers along the sides between tiles. Each walks downhill from corner to
    corner, from damp high ground until it meets the sea, a lake or another river.

    Returns [[tile key, tile key, water]]: the two tiles each stretch runs between,
    and how many stretches have drained into it, itself included (its width on the
    map). Every land tile beside one is a `river` tile with `river_sides`, how many of
    its sides have water (see rules.river_tile).
    """
    sea = ("ocean", "coast")
    land = [t for t in tiles.values() if t["terrain"] not in sea]
    if not land:
        return []
    moists = sorted(t["moist"] for t in land)
    wet_enough = moists[int(len(moists) * 0.45)]
    peaks = sorted((t for t in land if t["terrain"] in ("mountain", "hills") and t["moist"] >= wet_enough),
                   key=lambda t: (-t["elev"], t["row"], t["col"]))
    if not peaks:
        return []

    def at(corner):
        return [tiles.get(key(*p)) for p in corner]

    onward = {}                 # corner -> (next corner, the two tiles beside the stretch)
    ends = set()                # corners where a river already ends or passes
    made = 0
    for _ in range(count * 6):
        if made >= count:
            break
        top = rng.choice(peaks[:max(1, len(peaks) // 2)])
        cur = rng.choice(_corners(top["q"], top["r"]))
        if cur in ends or None in at(cur) or any(t["terrain"] in sea for t in at(cur)):
            continue
        path, seen, met, wraps = [], {cur}, False, {}
        while len(path) < BORDER_RIVER_LENGTH:
            opts = []
            for nxt, (a, b) in _corner_steps(cur):
                around = at(nxt)
                if nxt in seen or None in around or max(wraps.get(a, 0), wraps.get(b, 0)) >= BORDER_RIVER_SIDES:
                    continue
                opts.append((sum(t["elev"] for t in around), nxt, (a, b)))
            if not opts:
                break
            _elev, nxt, sides = min(opts)
            path.append((cur, nxt, sides))
            for p in sides:
                wraps[p] = wraps.get(p, 0) + 1
            seen.add(nxt)
            cur = nxt
            around = [t["terrain"] for t in at(cur)]
            if any(t in sea for t in around) or cur in ends:
                met = True
                break
            # Dry ground usually swallows a river.
            if around.count("desert") >= 2 and rng.random() < 0.4:
                break
        if len(path) < BORDER_RIVER_SHORTEST and not (met and cur in ends and len(path) > 2):
            continue
        for a, b, sides in path:
            onward[a] = (b, sides)
        ends |= seen
        made += 1

    water = {}
    for corner in onward:       # each stretch counts for everything downstream of it
        cur = corner
        while cur in onward:
            water[cur] = water.get(cur, 0) + 1
            cur = onward[cur][0]
    out = []
    for corner in sorted(onward):
        a, b = onward[corner][1]
        out.append([key(*a), key(*b), water[corner]])
        for k in (key(*a), key(*b)):
            if tiles[k]["terrain"] not in sea:
                tiles[k]["river"] = True
                tiles[k]["river_sides"] = tiles[k].get("river_sides", 0) + 1
    return out


def _add_biomes(tiles, rng, alpine=False):
    """Add smaller transitional biomes without changing legacy maps.

    Marsh follows wet lowlands, savanna breaks up warm plains, and badlands
    appears where deserts meet high ground. A separate random stream keeps
    feature placement deterministic and independent of resources.
    """
    max_row = max((t["row"] for t in tiles.values()), default=1) or 1
    if alpine:
        _alpine_tundra(tiles, rng, max_row)
    original = {k: t["terrain"] for k, t in tiles.items()}
    for k in sorted(tiles):
        t = tiles[k]
        nearby = [original.get(key(*n)) for n in neighbors(t["q"], t["r"])]
        if t["terrain"] == "grassland" and (t.get("river") or t["moist"] >= 0.68):
            if rng.random() < (0.46 if t.get("river") else 0.22):
                t["terrain"] = "marsh"
        elif t["terrain"] == "plains" and abs(t["row"] / max_row - 0.5) * 2.0 < 0.68:
            if rng.random() < 0.28:
                t["terrain"] = "savanna"
        elif t["terrain"] == "desert" and any(x in ("hills", "mountain") for x in nearby):
            if rng.random() < 0.55:
                t["terrain"] = "badlands"

    # Percentile terrain guarantees broad bands; give each new biome a small
    # floor as well so a valid site type never disappears on an unlucky seed.
    land_n = sum(1 for t in tiles.values() if rules.is_land(t["terrain"]))
    floor = max(3, land_n // 55)
    fallbacks = {
        "marsh": sorted((t for t in tiles.values() if t["terrain"] == "grassland"),
                        key=lambda t: (-t["moist"], t["row"], t["col"])),
        "savanna": sorted((t for t in tiles.values() if t["terrain"] == "plains"),
                          key=lambda t: (t["moist"], t["row"], t["col"])),
        "badlands": sorted((t for t in tiles.values() if t["terrain"] == "desert"),
                           key=lambda t: (-t["elev"], t["row"], t["col"])),
    }
    for biome, candidates in fallbacks.items():
        need = floor - sum(1 for t in tiles.values() if t["terrain"] == biome)
        for t in candidates[:max(0, need)]:
            t["terrain"] = biome


def _vary_yields(tiles, rng):
    """Give some tiles a small twist on their terrain's usual yield.

    Each terrain leans its own way (forests toward production, deserts toward
    gold), so two grasslands are no longer interchangeable and picking which
    tiles to work is a real choice. Stored on the tile as `yield_var`.
    """
    for k in sorted(tiles):
        t = tiles[k]
        options = rules.YIELD_VARIANTS.get(t["terrain"])
        if not options:
            continue
        roll = rng.random() * sum(w for w, _ in options)
        for weight, delta in options:
            roll -= weight
            if roll < 0:
                if delta:
                    t["yield_var"] = dict(delta)
                break


def _scatter_resources(tiles, rng, rarity_rng=None, density=0.11):
    """`rarity_rng` (0.38+ maps) keeps a resource with its `rarity` chance. It is
    a separate stream, so the main one -- and everything placed after the
    resources -- is the same as without it."""
    for t in tiles.values():
        if rng.random() > density:
            continue
        options = [name for name, spec in rules.RESOURCES.items()
                   if t["terrain"] in spec["terrain"] and not spec.get("added")]
        if options:
            name = rng.choice(options)
            if rarity_rng is not None and rarity_rng.random() > rules.RESOURCES[name].get("rarity", 1.0):
                continue
            t["resource"] = name


def _add_resources(tiles, rng, rare=False):
    """0.59+ maps: mix the `added` resources in among the first seven. Its own
    random stream, so the rest of the map is as it would be without them.
    rare (0.64+ maps): about half as many of the new ones."""
    swap, fresh, drop, thin = ((rules.RESOURCE_MIX_SWAP_064, rules.RESOURCE_MIX_NEW_064,
                                rules.RESOURCE_MIX_DROP_064, rules.RESOURCE_MIX_THIN_064) if rare else
                               (rules.RESOURCE_MIX_SWAP, rules.RESOURCE_MIX_NEW,
                                rules.RESOURCE_MIX_DROP, rules.RESOURCE_MIX_THIN))
    new = {}
    for name, spec in rules.RESOURCES.items():
        if spec.get("added") and not spec.get("placed"):
            for terrain in spec["terrain"]:
                new.setdefault(terrain, []).append(name)
    first = {terrain for spec in rules.RESOURCES.values() if not spec.get("added")
             for terrain in spec["terrain"]}
    for t in tiles.values():
        options = new.get(t["terrain"])
        if t["resource"]:
            if options and rng.random() < swap:
                t["resource"] = rng.choice(options)
            elif rng.random() < drop:
                t["resource"] = None
        elif options and rng.random() < (fresh if t["terrain"] not in first
                                         else thin.get(t["terrain"], 0)):
            t["resource"] = rng.choice(options)
    # Oases: in the middle of the desert first, away from rivers and the sea.
    desert = [k for k, t in tiles.items() if t["terrain"] == "desert"]
    rng.shuffle(desert)
    around = {k: [tiles.get(key(*n)) for n in neighbors(*unkey(k))] for k in desert}
    spots = [k for k in desert if not tiles[k]["river"]
             and all(n and n["terrain"] not in ("ocean", "coast", "mountain") and n["resource"] != "oasis"
                     for n in around[k])
             and sum(n["terrain"] == "desert" for n in around[k]) >= 3]
    spots.sort(key=lambda k: -sum(n["terrain"] == "desert" for n in around[k]))
    placed = []
    for k in spots:
        if len(placed) >= max(1, round(len(desert) / float(rules.OASIS_DESERT_PER))):
            break
        if all(distance(unkey(k), unkey(o)) >= rules.OASIS_GAP for o in placed):
            tiles[k]["resource"] = "oasis"
            placed.append(k)


def _score_start(tiles, t):
    """Prefer fertile, varied, well-watered spots."""
    if not rules.TERRAIN[t["terrain"]]["settle"]:
        return -1
    score = 0.0
    kinds = set()
    for n in neighbors(t["q"], t["r"]):
        nt = tiles.get(key(*n))
        if not nt:
            continue
        y = rules.tile_yields(nt["terrain"], nt["resource"])
        score += y["food"] * 1.5 + y["prod"] * 1.2 + y["gold"]
        kinds.add(nt["terrain"])
        if nt["river"]:
            score += 1.0
    score += len(kinds) * 0.8
    if t["river"]:
        score += 3.0
    return score


def _pick_starts(tiles, rng, players, width, height):
    """Greedy spread: best remaining spot that isn't near an existing start."""
    min_gap = max(5, int(min(width, height) * 0.55))
    scored = sorted(
        ((_score_start(tiles, t), t) for t in tiles.values()),
        key=lambda p: -p[0],
    )
    starts = []
    for score, t in scored:
        if score <= 0:
            break
        pos = (t["q"], t["r"])
        if all(distance(pos, s) >= min_gap for s in starts):
            starts.append(pos)
            if len(starts) == players:
                break
    # Relax the spacing if the continent is too cramped for everyone.
    gap = min_gap
    while len(starts) < players and gap > 2:
        gap -= 1
        for score, t in scored:
            if score <= 0:
                break
            pos = (t["q"], t["r"])
            if pos in starts:
                continue
            if all(distance(pos, s) >= gap for s in starts):
                starts.append(pos)
                if len(starts) == players:
                    break
    return [list(s) for s in starts]


def landmasses(tiles):
    """Groups of tiles a unit can walk between. Only water splits them."""
    passable = {k for k, t in tiles.items() if rules.TERRAIN[t["terrain"]]["move"] < 99}
    group_of, groups = {}, []
    for k in passable:
        if k in group_of:
            continue
        gid = len(groups)
        stack, members = [k], []
        group_of[k] = gid
        while stack:
            cur = stack.pop()
            members.append(cur)
            q, r = unkey(cur)
            for nq, nr in neighbors(q, r):
                nk = key(nq, nr)
                if nk in passable and nk not in group_of:
                    group_of[nk] = gid
                    stack.append(nk)
        groups.append(members)
    return group_of, groups


def _pick_starts_scaled(tiles, players):
    """Spread starts evenly, all on one landmass so nobody is stranded.

    Units can't cross water, so a start on a small island would be a lost game
    from turn one. Starts come from the biggest landmass, spaced by how much of
    it each player would get, relaxing only if that can't fit everyone.
    """
    group_of, groups = landmasses(tiles)
    if not groups:
        return []
    main = max(range(len(groups)), key=lambda g: len(groups[g]))
    main_size = len(groups[main])

    candidates = sorted(
        ((_score_start(tiles, t), t) for k, t in tiles.items()
         if group_of.get(k) == main),
        key=lambda p: -p[0],
    )
    candidates = [(s, t) for s, t in candidates if s > 0]

    gap = max(5, int(math.sqrt(main_size / float(players)) * 0.9))
    while gap >= 3:
        starts = []
        for score, t in candidates:
            pos = (t["q"], t["r"])
            if all(distance(pos, s) >= gap for s in starts):
                starts.append(pos)
                if len(starts) == players:
                    return [list(s) for s in starts]
        gap -= 1
    return [list(s) for s in starts]


def _wonder_group(world, wid, spec, order, near_main, clear, wonders):
    """0.64+ maps: tiles for a natural wonder. Three make a triangle and four a
    diamond, so the picture on them has its whole shape. Ground with nothing else on
    it comes first; then a resource gives way; then up to half may be other land."""
    tiles, size = world["tiles"], (rules.WONDER_ROOM.get(wid) or spec).get("size", 1)
    shapes = rules.WONDER_SHAPES.get(size) or ([((0, 0),)] if size == 1 else
                                               [((0, 0), d) for d in ((1, 0), (0, 1), (1, -1))])
    sea = "coast" in spec["terrain"]
    warm = world["height"] * 0.3

    def around(k):
        return [tiles.get(key(*n)) for n in neighbors(*unkey(k))]

    def fits(k, step):
        t = tiles.get(k)
        if (t is None or not near_main(k) or t.get("pass") or (t["resource"] and step < 1)
                or t["terrain"] == "ocean" or (t["terrain"] == "coast") != sea
                or (t["terrain"] == "mountain" and "mountain" not in spec["terrain"])
                or (t["river"] and spec.get("large"))
                or (sea and t.get("lake") and step < 2)
                or ((spec.get("warm") or wid in rules.WONDER_WARM) and not warm < t["row"] < world["height"] - warm)):
            return False
        return clear(k, rules.NATURAL_WONDER_START_GAP, wonders, rules.NATURAL_WONDER_GAP)

    # 0.66+ maps: of the places it could stand, one where the land around already suits it.
    ground = rules.WONDER_GROUND.get(wid) if world.get("wonder_ground") else None

    def suits(group):
        """How well the land around suits it, up to 1.5: the ring, then half for the one beyond."""
        rings, seen = [], set(group)
        for _ in range(2):
            last = rings[-1] if rings else group
            ring = {key(*n) for g in last for n in neighbors(*unkey(g))} - seen
            seen |= ring
            rings.append(sorted(ring))
        total = 0.0
        for ring, weight, more in ((rings[0], 1.0, ground["ok"]), (rings[1], 0.5, ground["ok"] + ground["far"])):
            here = [tiles[n]["terrain"] for n in ring if n in tiles]
            got = sum(1.0 if t in ground["like"] else 0.5 if t in more else
                      -1.0 if ground.get("dry") and t in ("coast", "ocean") else 0.0 for t in here)
            total += weight * got / max(1, len(here))
        return total

    for step in range(3):
        best = None
        for k in order:
            q, r = unkey(k)
            if not fits(k, step) or tiles[k]["terrain"] not in spec["terrain"]:
                continue
            for shape in shapes:
                group = [key(*on_map(q + a, r + b)) for a, b in shape]
                right = sum(1 for g in group if (tiles.get(g) or {}).get("terrain") in spec["terrain"])
                if right < (len(group) if step < 2 else (len(group) + 1) // 2) or not all(fits(g, step) for g in group):
                    continue
                if spec.get("river") and not any(tiles[g]["river"] for g in group):
                    continue
                ring = [n for g in group for n in around(g)]
                if any(n is None for n in ring):          # not cut off by the edge of the map
                    continue
                if spec.get("large") and not sea and step < 2 and sum(n["terrain"] in ("coast", "ocean") for n in ring) > 3:
                    continue
                if ground is None:
                    return group
                score = round(suits(group), 1)
                if best is None or score > best[0]:
                    best = (score, group)
        if best:
            return best[1]
    return None


def _suit_ground(world, wid, group, rng):
    """0.66+ maps: land beside a natural wonder that doesn't belong there becomes
    land that does, and some of the land beyond it, so it doesn't end in a line."""
    tiles, ground = world["tiles"], rules.WONDER_GROUND.get(wid)
    if not ground:
        return
    starts = [tuple(s) for s in world["starts"]]
    fine, seen, last = set(ground["like"] + ground["ok"]), set(group), group
    for out, choices in ((1, ground["make"]), (2, ground["blend"])):
        ring = sorted({key(*n) for g in last for n in neighbors(*unkey(g))} - seen)
        seen |= set(ring)
        last = ring
        if out == 2:
            fine |= set(ground["far"])
        for k in ring:
            t = tiles.get(k)
            if (t is None or t["terrain"] in ("coast", "ocean") or t["terrain"] in fine or t.get("pass")
                    or any(distance(unkey(k), s) < rules.WONDER_GROUND_START_GAP for s in starts)):
                continue
            t["terrain"] = rng.choice(choices)
            t.pop("yield_var", None)                # a twist on the old ground
            if t["resource"] and t["terrain"] not in rules.RESOURCES[t["resource"]]["terrain"]:
                t["resource"] = None


def _wonder_river(world, group, through):
    """0.66+ maps: a natural wonder's river, on to the sea, a lake or another river.

    through: it comes from a few sides upstream and runs through the middle of a
    four-tile wonder, along the sides its tiles share (the Grand Canyon). Without
    it, it starts at the wonder's southern corner (the pool under Iguazu Falls)."""
    tiles, sea = world["tiles"], ("ocean", "coast")
    segments = world.get("rivers")
    if segments is None or (through and len(group) != 4):
        return
    mine = {tuple(unkey(k)) for k in group}

    def at(corner):
        return [tiles.get(key(*p)) for p in corner]
    # Corners any river already touches, and what water it carries there.
    old = {}
    for a, b, _w in segments:
        qa, qb = tuple(unkey(a)), tuple(unkey(b))
        for c in _corners(*qa):
            if qb in c:
                old[c] = True
    held = mine

    def walk(start, avoid, uphill):
        """Cheapest way over the land's sides from `start`: down to water, or a few sides up."""
        heap, dist, back, tick = [(0.0, 0, start)], {start: 0.0}, {}, 0
        far = []
        while heap:
            d, _n, cur = heapq.heappop(heap)
            if d > dist[cur]:
                continue
            here = at(cur)
            if cur != start and not uphill and (cur in old or any(t["terrain"] in sea for t in here)):
                return cur, back, d
            steps, c = 0, cur
            while c in back:
                c, steps = back[c][0], steps + 1
            if uphill and steps >= 5:
                far.append((-sum(t["elev"] for t in here), cur))
                continue
            if steps >= 30:
                continue
            height = sum(t["elev"] for t in here)
            for nxt, side in _corner_steps(cur):
                around = at(nxt)
                if (nxt in avoid or None in around or set(side) <= held or (uphill and (nxt in old or any(t["terrain"] in sea for t in around)))
                        or any(tiles[key(*p)].get("natural_wonder") for p in side if p not in held)):
                    continue
                climb = (sum(t["elev"] for t in around) - height) * (-1 if uphill else 1)
                nd = d + (3.0 if set(side) & held else 1.0) + max(0.0, climb) * 6
                if nd < dist.get(nxt, float("inf")):
                    dist[nxt] = nd
                    back[nxt] = (cur, side)
                    tick += 1
                    heapq.heappush(heap, (nd, tick, nxt))
        return (min(far)[1], back, 0.0) if far else None

    def trace(found):
        cur, back, _d = found
        out = []
        while cur in back:
            out.append(back[cur][1])
            cur = back[cur][0]
        return out[::-1]
    if through:
        middle = [c for p in sorted(mine) for c in _corners(*p) if set(c) <= mine]
        middle = sorted(set(middle))
        if len(middle) != 2:
            return
        # The two inside corners, and a way out of the group from each: straight across.
        first, last = middle
        doors = {}
        for c, other in ((first, last), (last, first)):
            doors[c] = [(n, side) for n, side in _corner_steps(c) if n != other and set(side) <= mine]
        link = next(side for n, side in _corner_steps(first) if n == last)
        best = None
        for a, b in ((first, last), (last, first)):
            for into, side_in in doors[a]:
                for out, side_out in doors[b]:
                    if set(side_in) == set(side_out):
                        continue
                    down = walk(out, {a, b, into}, False)
                    if down is None:
                        continue
                    if best is None or down[2] < best[0]:
                        best = (down[2], a, b, into, side_in, out, side_out, down)
        if best is None:
            return
        _d, a, b, into, side_in, out, side_out, down = best
        lower = trace(down)
        used, cur = {a, b, into, out}, down[0]
        while cur in down[1]:
            used.add(cur)
            cur = down[1][cur][0]
        up = walk(into, used, True)
        upper = trace(up)[::-1] if up else []
        course, water = upper + [side_in, link, side_out] + lower, max(1, rules.CANYON_WATER - len(upper))
    else:
        edge = [c for p in sorted(mine) for c in _corners(*p) if not set(c) <= mine and None not in at(c)]
        if not edge:
            return
        start = max(edge, key=lambda c: (sum(p[1] for p in c), -abs(sum(2 * p[0] + p[1] for p in c) / 3.0
                                         - sum(2 * p[0] + p[1] for p in mine) / float(len(mine)))))
        down = walk(start, set(), False)
        if down is None:
            return
        course, water = trace(down), rules.FALLS_WATER
    have = {frozenset((x, y)) for x, y, _w in segments}
    for side in course:
        ka, kb = key(*side[0]), key(*side[1])
        if frozenset((ka, kb)) in have:
            continue
        have.add(frozenset((ka, kb)))
        segments.append([ka, kb, water])
        water += 1
        for k in (ka, kb):
            if tiles[k]["terrain"] not in sea:
                tiles[k]["river"] = True
                tiles[k]["river_sides"] = tiles[k].get("river_sides", 0) + 1


def place_features(world, players=2, more_wonders=False):
    """Natural wonders and villages. They draw from their own random stream, so
    adding them left every existing map's terrain, rivers and starts unchanged."""
    tiles, starts = world["tiles"], [tuple(s) for s in world["starts"]]
    rng = random.Random(world["seed"] * 7349 + 90001)
    group_of, groups = landmasses(tiles)
    main = max(range(len(groups)), key=lambda g: len(groups[g])) if groups else None
    if world.get("new_lands"):
        # Islands are part of the world there: Sailing reaches them.
        group_of = {k: main for k in group_of}
        groups = {main: list(group_of)}
    order = sorted(tiles)           # a fixed order, so every client picks the same tiles
    rng.shuffle(order)

    def near_main(k):
        # Coasts can't be walked on, but one beside the main landmass can be seen.
        if group_of.get(k) == main:
            return True
        q, r = unkey(k)
        return any(group_of.get(key(*n)) == main for n in neighbors(q, r))

    def clear(k, gap_starts, others, gap):
        pos = unkey(k)
        return (all(distance(pos, s) >= gap_starts for s in starts)
                and all(distance(pos, unkey(o)) >= gap for o in others))

    wonders = {}                    # every tile of every natural wonder -> its id
    kinds = sorted(w for w, spec in rules.NATURAL_WONDERS.items() if (more_wonders or not spec.get("added"))
                   and (world.get("new_lands") or not spec.get("large")))
    count = min(len(kinds), rules.NATURAL_WONDERS_MAX,
                rules.NATURAL_WONDERS_BASE + max(1, int(players or 2)))
    rng.shuffle(kinds)
    placed = 0
    for wid in kinds:
        if placed >= count:
            break
        spec = rules.NATURAL_WONDERS[wid]
        size = int(spec.get("size", 1))

        def fits(k):
            t = tiles.get(k)
            return (t is not None and t["terrain"] in spec["terrain"] and not t["resource"]
                    and near_main(k) and (t["river"] or not spec.get("river"))
                    and clear(k, rules.NATURAL_WONDER_START_GAP, wonders, rules.NATURAL_WONDER_GAP))

        if world.get("new_lands"):
            best = _wonder_group(world, wid, spec, order, near_main, clear, wonders)
            if best:
                for k in best:
                    t = tiles[k]
                    t.update(natural_wonder=wid, resource=None)
                    if spec.get("ground") or t["terrain"] not in spec["terrain"]:
                        t["terrain"] = spec.get("ground") or tiles[best[0]]["terrain"]
                    if wid in rules.WONDER_ROOM:
                        t["wonder_room"] = True
                    wonders[k] = wid
                if world.get("wonder_ground"):
                    _suit_ground(world, wid, best, random.Random("%s ground %s" % (world["seed"], wid)))
                    if wid == "grand_canyon":
                        _wonder_river(world, best, True)
                    elif wid == "iguazu_falls":
                        _wonder_river(world, best, False)
                placed += 1
            continue

        # A wonder several tiles big grows from one tile into neighbours that also
        # fit. The full size is preferred; a smaller one is better than none.
        best = None
        for k in order:
            if not fits(k):
                continue
            group = [k]
            while len(group) < size:
                grow = sorted({key(*n) for g in group for n in neighbors(*unkey(g))
                               if key(*n) not in group and fits(key(*n))})
                if not grow:
                    break
                group.append(grow[0])
            if best is None or len(group) > len(best):
                best = group
            if len(group) == size:
                break
        if best:
            for k in best:
                tiles[k]["natural_wonder"] = wid
                wonders[k] = wid
            placed += 1
    # Tiles next to a natural wonder get its `near` bonus when worked.
    for k, wid in wonders.items():
        for n in neighbors(*unkey(k)):
            nk = key(*n)
            if nk in tiles and nk not in wonders:
                tiles[nk]["near_wonder"] = wid

    villages = []
    want = max(3, round(len(groups[main]) / float(rules.VILLAGE_LAND_PER))) if groups else 0
    for k in order:
        if len(villages) >= want:
            break
        t = tiles[k]
        if (t["terrain"] in rules.VILLAGE_TERRAIN and group_of.get(k) == main
                and not t["natural_wonder"]
                and clear(k, rules.VILLAGE_START_GAP, villages + list(wonders), rules.VILLAGE_GAP)):
            t["village"] = True
            villages.append(k)
    world["natural_wonders"] = wonders
    world["villages"] = sorted(villages)


def place_volcanoes(world, players=2, level=2):
    """Turn a few mountains into volcanoes. Their own random stream, after
    everything else, so the rest of the map is the same as without them.

    world["volcanoes"]: tile key -> the share of the game at which each eruption
    comes (state.eruption_days turns that into days). The land next to one has
    volcanic soil."""
    tiles, starts = world["tiles"], [tuple(s) for s in world["starts"]]
    rng = random.Random(world["seed"] * 6151 + 70001)
    group_of, groups = landmasses(tiles)
    main = max(range(len(groups)), key=lambda g: len(groups[g])) if groups else None
    if world.get("new_lands"):
        group_of = {k: main for k in group_of}
    order = sorted(tiles)
    rng.shuffle(order)
    base = rules.VOLCANOES_BASE if level >= 2 else rules.VOLCANOES_BASE_042
    gap = rules.VOLCANO_GAP if level >= 2 else rules.VOLCANO_GAP_042
    start_gap = (rules.VOLCANO_START_GAP_048 if level >= rules.VOLCANO_LEVEL_ASH else
                 rules.VOLCANO_START_GAP if level >= 2 else rules.VOLCANO_START_GAP_042)
    count = base + max(1, int(players or 2)) // rules.VOLCANO_PLAYERS_PER
    taken = list(world.get("natural_wonders") or {})
    volcanoes = {}

    def land_around(k):
        return [key(*n) for n in neighbors(*unkey(k))
                if key(*n) in tiles and rules.is_land(tiles[key(*n)]["terrain"])]

    homes = [s for s, c in zip(starts, world.get("countries") or ())
             if any(row[0] == "volcano" for row in rules.HOMELANDS.get(c) or ())]
    # The first stands near whoever's land should have one (0.70+ maps).
    rounds = [("mountain", homes), ("hills", homes)] if homes else []
    for terrain, near in rounds + [("mountain", None), ("hills", None)]:       # hills only if a map has no free mountain
        for k in order:
            if len(volcanoes) >= (1 if near else count):
                break
            if near and not any(distance(unkey(k), s) <= 5 for s in near):
                continue
            t = tiles[k]
            pos = unkey(k)
            if (t["terrain"] != terrain or t["natural_wonder"] or t["near_wonder"] or t["village"]
                    or group_of.get(k) != main or len(land_around(k)) < 4
                    or any(distance(pos, s) < start_gap for s in starts)
                    or any(distance(pos, unkey(o)) < gap
                           for o in taken + list(volcanoes))):
                continue
            volcanoes[k] = [round(rng.uniform(lo, hi), 3) for lo, hi in rules.VOLCANO_ERUPTIONS]
    for k in volcanoes:
        tiles[k]["volcano"] = True
        for n in land_around(k):
            if not tiles[n].get("volcano"):
                tiles[n]["volcanic_soil"] = True
    if level >= rules.VOLCANO_LEVEL_ASH:
        # The ash ring: land two tiles out (volcanoes are VOLCANO_GAP apart, so
        # rings never overlap). No random draws, so placement above is unchanged.
        for k in volcanoes:
            v = unkey(k)
            for q, r in workable_tiles(v[0], v[1], 2):
                n = key(q, r)
                if (distance(v, (q, r)) == 2 and n in tiles and rules.is_land(tiles[n]["terrain"])
                        and not tiles[n].get("volcano")):
                    tiles[n]["ash_ring"] = True
    world["volcanoes"] = volcanoes


def workable_tiles(center_q, center_r, radius=rules.CITY_WORK_RADIUS):
    out = []
    for dq in range(-radius, radius + 1):
        for dr in range(max(-radius, -dq - radius), min(radius, -dq + radius) + 1):
            out.append(on_map(center_q + dq, center_r + dr))
    return out


# ---------------------------------------------------------------------------
# NEW LANDS (0.64+ games)
# ---------------------------------------------------------------------------

P_OCEAN_NEW_LANDS = 0.44     # the map is 30% bigger: about as much land each as before
SEAS = (1, 2, 2, 3)          # inland seas on a 4-player map (one fewer on small maps)
SEA_ISLAND_CHANCE = 0.65     # ...with an island in the middle
GULFS = (1, 2, 2, 3)         # long gulfs reaching in from the edge
CHANNEL_CHANCE = 0.55        # a map cut through by a channel: big lands with sea between
OFFSHORE = (6, 10)           # small islands out at sea
PASS_EVERY = (3, 6)          # peaks between passes along a range
RAIN_SHADOW = 0.30           # how much drier the ground just behind a range is
WINDWARD_RAIN = 0.16         # ...and how much wetter in front of it
START_SHARE_MIN = 0.72       # an island only gets a start if it holds this much of a fair share


def _bump(d, w):
    return math.exp(-(d / w) ** 2)


class _Coastline:
    """What pulls the land up and down: seas, gulfs, channels and islands drawn
    for each seed, so every map is its own mix rather than one of a few kinds."""

    def __init__(self, seed, players):
        rng = random.Random(seed * 5 + 27644437)
        self.bend = _Noise(seed + 31337, 3, scale=1.0)
        self.rim = _Noise(seed + 49999, 2, scale=1.6)
        small = int(players or 2) <= 2
        self.seas = []
        for _ in range(max(1, rng.choice(SEAS) - small)):
            for _try in range(12):
                x, y, w = rng.uniform(.2, .8), rng.uniform(.2, .8), rng.uniform(.10, .165)
                if all(math.hypot(x - a, y - b) > w + c + .06 for a, b, c, _d, _e in self.seas):
                    self.seas.append((x, y, w, rng.uniform(.8, 1.25), rng.random() < SEA_ISLAND_CHANCE))
                    break
        self.gulfs = [(rng.randrange(4), rng.uniform(.18, .82), rng.uniform(.30, .52), rng.uniform(.035, .06))
                      for _ in range(rng.choice(GULFS))]
        self.channel = None
        if not small and rng.random() < CHANNEL_CHANCE:
            self.channel = (rng.uniform(0, math.pi), rng.uniform(-.1, .1), rng.uniform(4, 8),
                            rng.uniform(0, 6.28), rng.uniform(.05, .075))
        self.isles = [(rng.uniform(.07, .93), rng.uniform(.07, .93), rng.uniform(.028, .05))
                      for _ in range(rng.randint(*OFFSHORE))]

    def shape(self, elev, nx, ny):
        wob = self.bend.at(nx, ny) - .5
        rim = min(nx, 1 - nx, ny, 1 - ny)
        # How far the sea reaches in from the edge wanders, so no shore runs straight along it.
        reach = .075 + .30 * (self.rim.at(nx, ny) - .5)
        e = elev * .55 + .30 * min(1.0, max(0.0, rim * 2.6 + wob * .55) * 1.7) + wob * .35
        e -= .60 * _bump(max(0.0, rim - reach), .045)
        for x, y, w, squash, isle in self.seas:
            dx, dy = nx - x, ny - y
            e -= 1.0 * _bump(math.hypot(dx * squash, dy / squash) + wob * .28, w)
            if isle:
                e += 1.25 * _bump(math.hypot(dx, dy), .042)
        for side, at, depth, w in self.gulfs:
            along, inward = ((nx, ny), (nx, 1 - ny), (ny, nx), (ny, 1 - nx))[side]
            if inward < depth:
                e -= .75 * _bump(along - at - wob * .5 * inward / depth, w + .04 * (1 - inward / depth))
        if self.channel:
            turn, off, waves, phase, w = self.channel
            u = (nx - .5) * math.cos(turn) + (ny - .5) * math.sin(turn)
            v = -(nx - .5) * math.sin(turn) + (ny - .5) * math.cos(turn)
            e -= 1.0 * _bump(v - off - .05 * math.sin(u * waves + phase) - wob * .35, w)
        for x, y, w in self.isles:
            if e < .30:                                  # only where there's sea to stand in
                e += .75 * _bump(math.hypot(nx - x, ny - y), w)
        if rim < .03:
            e -= .5
        return e


class _LoopCoastline:
    """The same for a map whose sides join: ice and sea to the north and south, and one
    or two oceans that run from one to the other, so there is a world to sail round."""

    def __init__(self, seed, players, wide):
        rng = random.Random(seed * 5 + 27644437)
        self.wide = wide
        self.bend = _Noise(seed + 31337, 3, loop=wide)
        self.rim = _Noise(seed + 49999, 2, scale=1.6, loop=wide)
        small = int(players or 2) <= 3
        first = rng.uniform(-.03, .03)         # the main ocean lies where the sides join
        self.oceans = [(first, rng.uniform(.10, .13), rng.uniform(0, 6.28))]
        if not small or rng.random() < .5:
            self.oceans.append((first + rng.uniform(.38, .62), rng.uniform(.06, .10), rng.uniform(0, 6.28)))
        self.seas = [(rng.random(), rng.uniform(.28, .72), rng.uniform(.10, .16), rng.random() < SEA_ISLAND_CHANCE)
                     for _ in range(max(1, rng.choice(SEAS) - small))]
        self.gulfs = [(rng.randrange(2), rng.random(), rng.uniform(.30, .50), rng.uniform(.035, .06))
                      for _ in range(rng.choice(GULFS))]
        self.isles = [(rng.random(), rng.uniform(.13, .87), rng.uniform(.035, .06))
                      for _ in range(rng.randint(*OFFSHORE) + 3)]

    def _across(self, a, b):
        """How far apart two places are, the short way round, in map heights."""
        return abs((a - b + .5) % 1.0 - .5) * self.wide

    def shape(self, elev, nx, ny):
        wob = self.bend.at(nx, ny) - .5
        rim = min(ny, 1 - ny)
        e = elev * .60 + .30 * min(1.0, max(0.0, rim * 2.6 + wob * .55) * 1.7) + wob * .35
        e -= .60 * _bump(max(0.0, rim - .05 - .20 * (self.rim.at(nx, ny) - .5)), .042)
        for x, w, turn in self.oceans:
            e -= .72 * _bump(self._across(nx, x + .10 * math.sin(ny * 5 + turn) / self.wide) + wob * .3, w * self.wide)
        for x, y, w, isle in self.seas:
            d = math.hypot(self._across(nx, x), ny - y)
            e -= .85 * _bump(d + wob * .28, w)
            if isle:
                e += 1.1 * _bump(d, .05)
        for side, at, depth, w in self.gulfs:
            inward = 1 - ny if side else ny
            if inward < depth:
                e -= .70 * _bump(self._across(nx, at) - abs(wob) * .4 * inward / depth, w + .04 * (1 - inward / depth))
        for x, y, w in self.isles:
            if e < .30:                                  # only where there's sea to stand in
                e += .75 * _bump(math.hypot(self._across(nx, x), ny - y), w)
        if rim < .04:                                    # the ice: water all along the top and bottom
            e -= .9
        return e


def _raise_bent_ranges(raw, rng):
    """Ranges that bend, swell and thin out, broken by passes; then the climate:
    wet where the wind meets a range, dry behind it."""
    by = {(t["q"], t["r"]): t for t in raw}
    land = [k for k in sorted(by) if by[k]["terrain"] is None]
    if not land:
        return
    n, side = len(land) / (1.0 - P_OCEAN), max(t["col"] for t in raw) + 1
    if raw[0]["q"] >= 500:
        side = int(len(raw) ** .5)               # a looping map is wider than tall
    want_m = round(n * P_MOUNTAIN)
    want_h = round(n * P_HILLS * P_HILL_OF_HIGH)
    want_hl = round(n * P_HILLS * (1.0 - P_HILL_OF_HIGH))

    def is_land(k):
        return k in by and by[k]["terrain"] is None

    def xy(k):
        return 3 ** .5 * (k[0] + k[1] / 2.0), 1.5 * k[1]

    def at(x, y):
        r = y / 1.5
        q = x / 3 ** .5 - r / 2
        return on_map(*min(((round(q) + i, round(r) + j) for i in (-1, 0, 1) for j in (-1, 0, 1)),
                           key=lambda k: ((xy(k)[0] - x) ** 2 + (xy(k)[1] - y) ** 2, k)))

    inland = [k for k in land if all(is_land(n) for n in neighbors(*k))]
    peaks, passes, middles = set(), set(), []
    for go in range(300):
        if len(peaks) >= want_m:
            break
        k = rng.choice(inland or land)
        if middles and min(distance(k, m) for m in middles) < max(4, side // 6):
            continue
        x, y = xy(k)
        angle, curve = rng.uniform(0, 6.2832), rng.choice((-1, 1)) * rng.uniform(.03, .13)
        length = rng.randint(side // 4, side // 2) if go % 3 else rng.randint(side // 2, int(side * .75))
        gap, run = rng.randint(*PASS_EVERY), 0
        for step in range(length):
            here = at(x, y)
            if not is_land(here):
                break
            middles.append(here)
            swell = math.sin(math.pi * (step + 1) / (length + 1))
            if run >= gap:
                run, gap = 0, rng.randint(*PASS_EVERY)
                passes.add(here)
            else:
                run += 1
                peaks.add(here)
                for beside in neighbors(*here):
                    if is_land(beside) and 2 <= run < gap and rng.random() < .10 + .32 * swell:
                        peaks.add(beside)
            if len(peaks) >= want_m:
                break
            angle += curve + rng.gauss(0, .16)
            x, y = x + math.cos(angle) * 1.72, y + math.sin(angle) * 1.72
    for k in sorted(passes):        # a pass is open ground with peaks on two sides and a way through
        peaks.discard(k)
        ring = [n in peaks for n in neighbors(*k)]
        if sum(ring[i] != ring[i - 1] for i in range(6)) < 4:
            passes.discard(k)
    for k in peaks:
        by[k]["terrain"] = "mountain"
    for k in passes:
        by[k]["terrain"], by[k]["pass"] = "highland", True
    dist, frontier = {k: 0 for k in peaks | passes}, sorted(peaks | passes)
    while frontier:
        nxt = []
        for q, r in frontier:
            for k in neighbors(q, r):
                if is_land(k) and k not in dist:
                    dist[k] = dist[(q, r)] + 1
                    nxt.append(k)
        frontier = nxt
    flank = sorted((dist[k] + rng.random() * 1.5, k) for k in land
                   if dist.get(k) and by[k]["terrain"] is None)
    for i, (score, k) in enumerate(flank):
        if i < want_h and score < 3.2:
            by[k]["terrain"] = "hills"
        elif i < want_h + want_hl and score < 5.0:
            by[k]["terrain"] = "highland"
    wind = rng.choice((-1, 1))      # one wind for the whole map
    for (q, r), t in by.items():
        t["moist"] = .62 * t["moist"] + .19
        for d in range(1, 7):
            if on_map(q - wind * d, r) in peaks or on_map(q - wind * d, r + 1) in peaks:
                t["moist"] -= RAIN_SHADOW * (1 - d / 8.0)
                break
        for d in range(1, 5):
            if on_map(q + wind * d, r) in peaks:
                t["moist"] += WINDWARD_RAIN * (1 - d / 6.0)
                break
    for t in raw:
        t["elev"] += RANGE_LIFT.get(t["terrain"], 0.0)   # so rivers run off the ranges


def _widen_shallows(tiles, seed):
    """Shallow water reaches a tile further out along some coasts, so islands
    near them can be reached with Sailing alone."""
    width = max(t["col"] for t in tiles.values()) or 1
    height = max(t["row"] for t in tiles.values()) or 1
    loop = min(t["q"] for t in tiles.values()) >= 500
    shelf = _Noise(seed + 15485863, 2, scale=2.0, loop=(width + 1.0) / (height + 1) if loop else 0)
    width += loop
    out = [k for k, t in tiles.items() if t["terrain"] == "ocean"
           and any(tiles.get(key(*n), {}).get("terrain") == "coast" for n in neighbors(t["q"], t["r"]))
           and shelf.at(t["col"] / width, t["row"] / height) > .54]
    for k in out:
        tiles[k]["terrain"] = "coast"


def _pick_starts_new_lands(tiles, players):
    """Starts spread over every land big enough to share: each player goes where
    there is most land left for them, so some begin on an island of their own."""
    _group_of, groups = landmasses(tiles)
    groups = sorted((sorted(g) for g in groups), key=lambda g: (-len(g), g[0]))
    fair = sum(len(g) for g in groups) / float(players)
    seats = [0] * len(groups)
    for _ in range(players):
        best = max(range(len(groups)), key=lambda i: (len(groups[i]) / (seats[i] + 1.0), -i))
        seats[best] += 1
    # Too small to share fairly: that player goes to the biggest land instead.
    for i in range(1, len(groups)):
        while seats[i] and len(groups[i]) / float(seats[i]) < START_SHARE_MIN * fair:
            seats[i] -= 1
            seats[0] += 1
    starts = []
    for group, seat in zip(groups, seats):
        if not seat:
            continue
        spots = sorted(((_score_start(tiles, tiles[k]), k) for k in group), key=lambda p: (-p[0], p[1]))
        spots = [unkey(k) for score, k in spots if score > 0]
        gap = max(6, int(math.sqrt(len(group) / float(seat)) * 0.9))
        while gap >= 3:
            here = []
            for pos in spots:
                if all(distance(pos, s) >= gap for s in here) and all(distance(pos, s) >= min(gap, 8) for s in starts):
                    here.append(pos)
                    if len(here) == seat:
                        break
            if len(here) == seat:
                break
            gap -= 1
        starts += here
    order = random.Random(len(tiles) * 31 + sum(q * 7 + r for q, r in starts))
    order.shuffle(starts)           # which seat gets which land is luck, not join order
    return [list(s) for s in starts]


def _homeland(tiles, k):
    """What lies around a spot, for rules.HOMELANDS: tiles its city could work count
    whole and the ring beyond half."""
    out = {}
    q, r = unkey(k)
    kinds, goods = set(), set()

    def add(what, n):
        out[what] = out.get(what, 0.0) + n

    for pos in workable_tiles(q, r, rules.CITY_WORK_RADIUS + 1):
        t = tiles.get(key(*pos))
        if not t:
            continue
        far = distance((q, r), pos)
        n = 1.0 if far <= rules.CITY_WORK_RADIUS else 0.5
        terrain = t["terrain"]
        add(terrain, n)
        if terrain in ("coast", "ocean"):
            add("water", n if terrain == "coast" else 0.0)
            if far == 1 and terrain == "coast":
                out["port"] = 1.0
        else:
            kinds.add(terrain)
        if terrain in ("grassland", "plains"):
            add("open", n)
        if terrain in ("hills", "mountain"):
            add("peaks", n)
        if terrain in ("highland", "savanna", "badlands"):
            add("dry", n)
        if t["river"] and terrain not in ("coast", "ocean"):
            add("river", n)
            if terrain in rules.FLOODPLAIN:
                add("flood", n)
            if terrain == "desert":
                add("nile", n)
        if t["resource"] and n == 1.0:
            goods.add(t["resource"])
    out["kinds"], out["goods"] = float(len(kinds)), float(len(goods))
    return out


def _suited(has, country):
    want = rules.HOMELANDS.get(country) or ()
    return sum(w * min(1.0, has.get(what, 0.0) / n) for what, w, n in want) / (sum(w for _what, w, _n in want) or 1.0)


def suits(tiles, k, country):
    """0 to 1: how well the land around a spot suits a country (rules.HOMELANDS)."""
    return _suited(_homeland(tiles, k), country) if country in rules.HOMELANDS else 0.0


def _land_worth(tiles, k):
    """What starting here has been worth (rules.LAND_WORTH)."""
    q, r = unkey(k)
    each, out = rules.LAND_WORTH, 0.0
    for pos in workable_tiles(q, r, rules.CITY_WORK_RADIUS):
        t = tiles.get(key(*pos))
        if t:
            out += each.get(t["terrain"], 0.0) + (each["resource"] if t["resource"] else 0.0)
            if t["river"] and t["terrain"] not in ("coast", "ocean"):
                out += each["river"]
    for pos in workable_tiles(q, r, 6):
        t = tiles.get(key(*pos))
        if t and t["terrain"] not in ("coast", "ocean"):
            out += each["land"]
    return out


def _suited_starts(tiles, players, countries, seed):
    """0.70+ maps: a start for each seat on land like its country's own, spread over the
    lands and as far apart as ever. Empty seats just take good ground."""
    seats_of = list(countries)[:players] + [None] * max(0, players - len(countries))
    plain = _pick_starts_new_lands(tiles, players)
    if len(plain) < players:
        return None
    group_of, groups = landmasses(tiles)
    room, scores, worths = {}, [], []
    for s in plain:
        k = key(*s)
        room[group_of[k]] = room.get(group_of[k], 0) + 1
        scores.append(_score_start(tiles, tiles[k]))
        worths.append(_land_worth(tiles, k))
    usual, fair = sum(scores) / len(scores), sum(worths) / len(worths)
    floors = [rules.HOMELAND_FLOOR.get(c, rules.HOMELAND_FLOOR_USUAL) * usual for c in seats_of]
    spots = []
    for g in room:
        for k in groups[g]:
            score = _score_start(tiles, tiles[k])
            if score >= min(floors):
                spots.append((k, unkey(k), g, score, _land_worth(tiles, k) - fair, _homeland(tiles, k)))
    lists = []
    for c, floor in zip(seats_of, floors):
        rows = [(round(rules.HOMELAND_WEIGHT * _suited(has, c) - max(0.0, abs(rich - rules.HOMELAND_TILT.get(c, 0.0)) - rules.LAND_WORTH_SLACK), 4), k, pos, g)
                for k, pos, g, score, rich, has in spots if score >= floor]
        rows.sort(key=lambda p: (-p[0], p[1]))
        lists.append(rows)
    gaps = {g: max(6, int(math.sqrt(len(groups[g]) / float(n)) * 0.9)) for g, n in room.items()}
    rng = random.Random(seed * 13 + 86028121)
    best = None
    for less in range(0, 6):
        for _ in range(24):
            order = list(range(players))
            rng.shuffle(order)
            left, taken, total = dict(room), {}, []
            for i in order:
                for value, _k, pos, g in lists[i]:
                    gap = max(4, gaps[g] - less)
                    if left[g] > 0 and all(distance(pos, p) >= (gap if h == g else min(gap, 8)) for p, h in taken.values()):
                        taken[i] = (pos, g)
                        left[g] -= 1
                        total.append(value)
                        break
                else:
                    break
            if len(total) == players:
                worth = sum(total) + players * min(total)
                if best is None or worth > best[0]:
                    best = (worth, [list(taken[i][0]) for i in range(players)])
        if best:
            return best[1]
    return None


def _join_starts(tiles, starts):
    """Sailing alone always reaches every player: where only deep water would, the
    shortest way across becomes shallow."""
    import heapq
    if len(starts) < 2:
        return
    first = key(*starts[0])
    dist, back, heap = {first: 0}, {}, [(0, first)]
    while heap:
        d, k = heapq.heappop(heap)
        if d > dist[k]:
            continue
        for n in neighbors(*unkey(k)):
            nk = key(*n)
            if nk in tiles:
                nd = d + (1 if tiles[nk]["terrain"] == "ocean" else 0)
                if nd < dist.get(nk, 1e9):
                    dist[nk], back[nk] = nd, k
                    heapq.heappush(heap, (nd, nk))
    for s in starts[1:]:
        k = key(*s)
        while k in back:
            if tiles[k]["terrain"] == "ocean":
                tiles[k]["terrain"] = "coast"
            k = back[k]


CLIFFS = ("hills", "highland")     # ground that meets the sea as a cliff
WATER = ("coast", "ocean")
_barriers = []


def barriers(world):
    """(cliffs, walls) on 0.64+ maps: high tiles by the water, where no unit can board or
    land, and the natural wonders none can cross. Never cuts anything off: a cliff opens
    where a land has no low shore on that water, and a wonder where it would split its land."""
    if not world.get("new_lands"):
        return _NO_BARRIERS
    tiles = world["tiles"]
    for held, out in _barriers:
        if held is tiles:
            return out
    out = _find_barriers(tiles)
    _barriers.insert(0, (tiles, out))
    del _barriers[4:]
    return out


_NO_BARRIERS = (frozenset(), frozenset())


def _find_barriers(tiles):
    near = {k: [n for n in (key(*p) for p in neighbors(t["q"], t["r"])) if n in tiles] for k, t in tiles.items()}

    def spread(start, inside):
        seen, todo = {start}, [start]
        while todo:
            for n in near[todo.pop()]:
                if n in inside and n not in seen:
                    seen.add(n)
                    todo.append(n)
        return seen
    land = {k for k, t in tiles.items() if t["terrain"] not in WATER}
    sites = {}
    for k in sorted(land):
        if tiles[k].get("natural_wonder") in rules.WONDER_WALLS:
            sites.setdefault(tiles[k]["natural_wonder"], set()).add(k)
    walls = set()
    for wid in sorted(sites):
        rest = spread(min(sites[wid]), land) - sites[wid]
        if rest and len(spread(min(rest), rest)) == len(rest):
            land -= sites[wid]
            walls |= sites[wid]
    lands, shallows = {}, {}
    for group, ids in ((land, lands), ({k for k, t in tiles.items() if t["terrain"] == "coast"}, shallows)):
        for k in sorted(group):
            if k not in ids:
                for m in spread(k, group):
                    ids[m] = k
    low, high = set(), {}
    for k in land:
        for n in near[k]:
            if n in shallows:
                if tiles[k]["terrain"] in CLIFFS:
                    high.setdefault(k, set()).add((lands[k], shallows[n]))
                else:
                    low.add((lands[k], shallows[n]))
    return frozenset(k for k, pairs in high.items() if pairs <= low), frozenset(walls)


def _set_floods(world):
    """world["floods"]: each river's floodplain (the low, open land beside it), and the shares of the game at
    which it floods (state.flood_days). Its own random stream."""
    rng = random.Random(world["seed"] * 3571 + 86028121)
    beside = {}
    for a, b, _water in world.get("rivers") or []:
        beside.setdefault(a, set()).add(b)
        beside.setdefault(b, set()).add(a)
    world["floods"], seen = [], set()
    for k in sorted(beside):
        if k in seen:
            continue
        river, todo = set(), [k]
        while todo:
            cur = todo.pop()
            if cur not in river:
                river.add(cur)
                todo.extend(beside[cur] - river)
        seen |= river
        land = sorted(t for t in river if world["tiles"][t]["terrain"] in rules.FLOODPLAIN
                      and not world["tiles"][t].get("natural_wonder") and not world["tiles"][t].get("volcano"))
        for t in land:
            world["tiles"][t]["floodplain"] = True
        shares = [round(rng.uniform(*rules.FLOOD_SHARES[0]), 3)]
        if rng.random() < rules.FLOOD_TWICE_CHANCE:
            shares.append(round(rng.uniform(*rules.FLOOD_SHARES[1]), 3))
        if land:
            world["floods"].append({"tiles": land, "shares": shares})
