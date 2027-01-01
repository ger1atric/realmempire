"""
Update notes for the What's new page (web/app.js, openNews), newest first. For a new release,
add an entry at the top with the same version as net.VERSION; a release without one shows no page.

Keep them short. "new" and "better" are (title, one line or ""). "balance" is (what, before, after),
or (what, "", what happened). Use the same name for the same number every time: someone who skipped
a version sees both releases as one list, so Doubled and then Halved cancel out.
Units have no daily limit on moves: write about their speed, never "moves a day".
"""

RELEASES = [
    {"version": "0.71.1", "new": [], "balance": [], "better": [
        ("Review counting", "Fixed: past about 2,000 reviews a day, new reviews stopped counting."),
        ("Connection", "The game connects on more networks, and a slow connection no longer holds up your cards."),
        ("Special buildings", "Each one now says which building it replaces."),
        ("Bug fixes", ""),
    ]},
    {"version": "0.71.0", "new": [
        ("Map styles", "Play on a watercolor, parchment, woodblock or night map. Find them in Settings."),
        ("High resolution map", "More realistic buildings, units and land, for faster computers. Also in Settings."),
        ("Trade routes over water", "After Sailing, Scouts that lay roads can also link your cities by sea."),
        ("City spots", "With a Settler selected, the map marks good places for a new city."),
    ], "balance": [
        ("Long games in new games", "", "Last a few days longer"),
        ("Renown and Frontier targets in new games", "", "Higher, mostly in 14-day games"),
        ("Later techs in new 10- and 14-day games", "", "Cost more"),
    ], "better": [
        ("Smarter computer players", "In new games, they use more Builders to improve their land."),
        ("Clearer choices", "Builds, Builder buttons and projects show what you gain."),
        ("Better routes", "Units prefer land, and the preview shows the way they'll go."),
        ("Tutorial improvements", ""),
        ("Bug fixes", ""),
    ]},
    {"version": "0.70.0", "new": [
        ("Three things for every country", "In new games, each of the 20 countries has its own unit, its own building or improvement, and a power."),
        ("A start that suits your country", "In new games, you begin on land your country does well on."),
    ], "balance": [
        ("City growth and unit costs in new games", "", "Differ by country"),
        ("Library science in new games", "", "15% more"),
        ("Foxglove in new games", "", "More of it"),
        ("Research in new 10- and 14-day games", "", "5% slower"),
    ], "better": [
        ("Smarter computer players", "They use their country's strengths."),
        ("Bug fixes", ""),
    ]},
    {"version": "0.69.0", "new": [
        ("Choose your country", "20 countries, each with its own capital and a special building, unit or improvement."),
        ("Free during the beta", "As a thank-you for testing, every country is free for now, and the ones you unlock are yours for life."),
        ("Why some countries will cost money", "Every add-on I've made so far has been free, including features in Elemental that others charge for. Realm Empires is free to play too, but running its server costs money. After the beta, 12 of the 20 countries will be $0.99 each, or $9.99 for all. That helps cover the server and supports further development."),
        ("Looping map", "In new games, go off the east edge and arrive in the west."),
        ("Strategy view", "A flat map that's lighter on weaker devices. Find it in Settings."),
        ("Improved natural wonders", "In new games, their bonuses have been revised to add more depth and strategy."),
    ], "balance": [], "better": [
        ("Settings page", "Every option in one place, in the game's menu."),
        ("While you review", "See when a unit has nothing to do."),
        ("UI improvements", "Builders show the charges they have left, and technologies show everything they improve."),
        ("Bug fixes", ""),
    ]},
    {"version": "0.68.0", "new": [
        ("Medical Breakthroughs", "Adds more strategy to all three paths to victory. Its three phases are spread across the tech tree: Phase I, after Writing, unlocks a science, renown or land bonus. Phase II strengthens it. Phase III, after Chemistry, wins by science. Replaces the Global Clinical Trial in new games."),
        ("Research queue", "Line up technologies in the order you want."),
        ("New languages", "Spanish, Mandarin and German."),
    ], "balance": [
        ("Frontier goal in new games", "", "6% more land"),
        ("Wind Farms", "", "Also on shallow water"),
        ("Steep natural wonders", "", "Can't be crossed"),
        ("Boarding ships at cliffs", "", "Not possible"),
    ], "better": [
        ("Faster map", "Smoother dragging and zooming."),
        ("Tutorial improvements", "The Advisor guides you through a whole game."),
        ("Map improvements", "Improved tiles still show their resource."),
        ("UI improvements", "Full screen, and the window reopens where you left it."),
        ("Bug fixes", ""),
    ]},
    {"version": "0.67.0", "new": [
        ("Build queue", "Line up what each city builds next."),
    ], "balance": [
        ("Unit speed", "", "Halved"),
    ], "better": [
        ("UI improvements", "Cities and research are easier to read."),
        ("Tutorial improvements", ""),
        ("Bug fixes", ""),
    ]},
    {"version": "0.66.0", "new": [
        ("Send feedback", "Report a bug or share an idea from the menu."),
        ("New building looks", ""),
    ], "balance": [
        ("Science costs and income", "", "Doubled"),
        ("Crossing a mountain", "3", "5 moves"),
        ("Craftsmanship Insight", "3", "2 improvements"),
        ("Unit speed", "", "Doubled"),
        ("Daily limit on moves", "", "Removed"),
    ], "better": [
        ("Map improvements", "Natural wonders sit in land that suits them."),
        ("UI improvements", ""),
        ("Bug fixes", ""),
    ]},
    {"version": "0.65.0", "new": [
        ("New home screen", "Start or join a game, and see your past games."),
    ], "balance": [], "better": [
        ("UI improvements", ""),
        ("Bug fixes", ""),
    ]},
    {"version": "0.64.0", "new": [
        ("Sailing", "Cross the sea to reach islands."),
        ("River floods", "A day without yields, then more food."),
        ("Large natural wonders", ""),
    ], "balance": [
        ("Renown and Frontier goals", "", "Set by game length"),
        ("Natural wonders", "", "One bonus each"),
        ("Special resources", "", "Rarer"),
    ], "better": [
        ("Map improvements", "Bigger maps with cliffs, beaches and waterfalls."),
        ("Bug fixes", ""),
    ]},
]

# The page came after 0.67.0, so a save that has never recorded a version starts from here.
BEFORE = "0.66.0"


def _number(version):
    try:
        return tuple(int(n) for n in str(version).split("."))
    except ValueError:
        return (0,)


def since(seen, now):
    """The releases after `seen`, up to `now`, as one: {"version", "new", "balance", "better"},
    or None when there's nothing to tell."""
    fresh = [r for r in RELEASES if _number(seen) < _number(r["version"]) <= _number(now)]
    if not fresh:
        return None
    out = {"version": fresh[0]["version"], "balance": []}
    for part in ("new", "better"):
        lines = {}
        for r in fresh:
            for title, text in r[part]:
                lines[title] = lines.get(title) or text
        # "Bug fixes" closes the list, whichever release it came from.
        out[part] = sorted(([t, x] for t, x in lines.items()), key=lambda line: line[0] == "Bug fixes")
    rows = {}
    for r in reversed(fresh):                       # oldest first: the first "before", the last "after"
        for what, before, after in r["balance"]:
            first, last = rows.get(what, (before, None))
            undone = {last, after} == {"Doubled", "Halved"}
            rows[what] = (after, after) if undone else (first, after)
    order = [b[0] for r in fresh for b in r["balance"]]
    for what in dict.fromkeys(order):
        before, after = rows[what]
        if before != after:
            out["balance"].append([what, before, after])
    return out


def unseen(data, now):
    """What this player hasn't been shown yet. Someone new has nothing to catch up on."""
    seen = data.get("news_seen")
    if not seen:
        old_hand = data.get("tutorial_seen") or data.get("history") or data.get("code") or data.get("name")
        if not old_hand:
            data["news_seen"] = now
            return None
        seen = BEFORE
    return since(seen, now)
