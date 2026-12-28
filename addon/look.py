"""How the game looks right now: dark or light, and the photo behind the lobby, which
comes from the Elemental add-on's theme. The game's own page has no accent colour
(style.css). The accent here is for what sits on Elemental's pages: the home card
and the review readout.

Elemental offers itself as `mw.elemental` (companions.py there). Add-ons load in
any order, so it is looked up each time instead of once at startup.
"""
import json
import re
import traceback

DEFAULT_ACCENT = {True: "#8199f7", False: "#3657d6"}      # dark, light
_SURFACE = {True: "#0e1013", False: "#ffffff"}
# app.js PLAYER_COLORS: yours, then the other seats.
PLAYER_COLORS = ("#f0b23a", "#4da3ff", "#e2685f", "#57c98a", "#b98cf0", "#f07ab8")
_READABLE = 4.5                                           # contrast for small text (WCAG AA)


def elemental():
    """Elemental's bridge, or None when it isn't installed (or is too old to have one)."""
    from aqt import mw
    return getattr(mw, "elemental", None)


def _luminance(rgb):
    lin = [(c / 255 / 12.92) if c / 255 <= 0.03928 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _contrast(a, b):
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def readable(color, night):
    """The colour, moved toward white (dark mode) or black (light mode) only as far
    as text in it needs to be read."""
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        return DEFAULT_ACCENT[night]
    rgb, back, end = _rgb(color), _rgb(_SURFACE[night]), 255 if night else 0
    for step in range(21):
        mixed = tuple(round(c + (end - c) * step / 20) for c in rgb)
        if _contrast(mixed, back) >= _READABLE:
            return "#%02x%02x%02x" % mixed
    return DEFAULT_ACCENT[night]


def player_color(uid, me, rivals):
    """A player's colour on the map (app.js colorForUid), readable as text."""
    slots = {p["uid"]: (int(p.get("slot") or 0) + 1) % len(PLAYER_COLORS) for p in rivals or [] if p["uid"] != me}
    at = slots.get(uid, 0)
    if not at:              # the sixth seat came round to your own colour: it takes the one nobody has
        at = next((k for k in range(1, len(PLAYER_COLORS)) if k not in slots.values()), 1)
    return readable(PLAYER_COLORS[at], _anki_night())


def _anki_night():
    try:
        from aqt.theme import theme_manager
        return bool(theme_manager.night_mode)
    except Exception:
        return False


def current():
    """{"mode": "dark"/"light", "accent": "#rrggbb", "photo": CSS image or "", "position": ...}"""
    night, theme = _anki_night(), {}
    try:
        bridge = elemental()
        if bridge is not None:
            theme = bridge.theme() or {}
    except Exception:
        traceback.print_exc()
    return {"mode": "dark" if night else "light",
            "accent": readable(theme.get("accent"), night) if theme.get("accent") else DEFAULT_ACCENT[night],
            "photo": theme.get("photo") or "",
            "position": theme.get("position") or "center"}


def script(look):
    """JavaScript that puts a look on the game's page. Safe to run again with a new one."""
    data = json.dumps(look).replace("</", "<\\/")
    return ("(function(L){var r=document.documentElement;r.setAttribute('data-t',L.mode);"
            "r.style.setProperty('--photo',L.photo||'none');"
            "r.style.setProperty('--photo-at',L.position);"
            "if(window.RE&&RE.redraw)RE.redraw();})(" + data + ");")
