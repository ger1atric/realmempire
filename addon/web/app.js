/* Realm Empires -- webview front end.
   Python owns all game rules; this file renders state and sends intents back. */
(function () {
  "use strict";

  var S = null;             // last state pushed from Python
  var view = { x: 0, y: 0, scale: 1, inited: false };
  var selected = null;      // {q, r}
  var selectedUnit = null;  // unit id
  var landMode = false;     // outline tiles you can buy with culture
  // Yields view: every explored tile shows what it makes, for planning. Remembered.
  var yieldView = false;
  try { yieldView = localStorage.getItem("re.yieldView") === "1"; } catch (e) {}
  var pickSite = null;      // {cityId, kind, id, name}: choosing a building/wonder tile
  var activeCity = null;
  var openCity = null;      // the city the Cities tab shows in full; "none": all folded
  var buildFilter = "all";     // which kind of item a city's build list shows
  var showLocked = false;      // whether it also lists what can't be built yet
  var workCity = null;      // city id: its citizens show as heads on the map, to click
  var heads = [];           // those heads on screen: {x, y, r, k}
  var hotHead = null;       // the tile of the one under the pointer
  var HEX = 26;

  var TERRAIN_COLOR = {
    ocean: "#16324f", coast: "#1d4b70", desert: "#c9b072", tundra: "#9aa8a6",
    marsh: "#4f8068", savanna: "#b5a94e", badlands: "#a66f4f",
    plains: "#b7bf6a", grassland: "#6fa74a", forest: "#2f6b3f",
    hills: "#8a7f52", highland: "#93a066", mountain: "#6d6a68"
  };
  var PLAYER_COLORS = ["#f0b23a", "#4da3ff", "#e2685f", "#57c98a", "#b98cf0", "#f07ab8"];

  function send(obj) { pycmd("re:" + JSON.stringify(obj)); }
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function esc(s) { return String(s == null ? "" : s); }
  function num(v, d) { return (v || 0).toFixed(d === undefined ? 0 : d); }

  // -- geometry -------------------------------------------------------------
  function hexCenter(col, row) {
    var w = Math.sqrt(3) * HEX;
    return { x: w * (col + 0.5 * (row & 1)), y: 1.5 * HEX * row };
  }
  // A looping map on the flat map: how wide one time round is (0: this map has edges), and
  // where the copy of a tile nearest to a place is. The window never shows a whole lap, so
  // each tile shows once: the copy nearest the middle of the part being drawn.
  var lapOf = { map: null, w: 0 }, flatMid = 0;
  function lap() {
    var m = S && S.map;
    if (!m) return 0;
    if (lapOf.map !== m) { var k; for (k in m.tiles) break; lapOf = { map: m, w: k && parseInt(k, 10) >= 500 ? Math.sqrt(3) * HEX * m.width : 0 }; }
    return lapOf.w;
  }
  function nearX(x, to) { var L = lap(); return L ? x + L * Math.round((to - x) / L) : x; }
  function hexNear(t, to) { var c = hexCenter(t.col, t.row); c.x = nearX(c.x, to); return c; }
  function hexAt(t) { return hexNear(t, flatMid); }
  function midX() { return (openWidth($("map")) / 2 - view.x) / view.scale; }      // the middle of what's on screen
  function hexPath(ctx, cx, cy, size) {
    ctx.beginPath();
    for (var i = 0; i < 6; i++) {
      var a = Math.PI / 180 * (60 * i - 90);
      var px = cx + size * Math.cos(a), py = cy + size * Math.sin(a);
      i ? ctx.lineTo(px, py) : ctx.moveTo(px, py);
    }
    ctx.closePath();
  }
  function tileAt(px, py) {
    if (!S || !S.map) return null;
    if (V3) return tileAt3(px, py);
    var best = null, bestD = Infinity;
    var wx = (px - view.x) / view.scale, wy = (py - view.y) / view.scale;
    for (var k in S.map.tiles) {
      var t = S.map.tiles[k], c = hexNear(t, wx);
      var d = (c.x - wx) * (c.x - wx) + (c.y - wy) * (c.y - wy);
      if (d < bestD) { bestD = d; best = t; }
    }
    return bestD <= HEX * HEX * 1.2 ? best : null;
  }

  // -- rendering ------------------------------------------------------------
  // Terrain is drawn as a small glyph on top of the fill; colour alone was not
  // enough to tell hills from desert from plains at a glance.
  // Terrain art lives in web/terrain.js, which gives each biome three
  // arrangements and picks one from the tile's own coordinates, so a stretch of
  // forest stops being the same stamp repeated.
  function drawGlyph(ctx, t, cx, cy, s, key) {
    if (window.TERRAIN_ART) {
      window.TERRAIN_ART.draw(ctx, t, key || (t.q + "," + t.r), cx, cy, s);
    }
  }

  // A Builder's work replaces the terrain glyph, so an improved tile reads as
  // improved at a glance: rows of crops, a mine entrance in the hill, a tent
  // among the trees, a cottage and its garden. Upgraded (Hydraulics) ones grow
  // a detail of their own: irrigation ditches, a winding tower, a log cabin, a
  // barn. A chopped forest shows stumps on its new plains.
  function drawImprovement(ctx, kind, cx, cy, s, upgraded) {
    ctx.save();
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    var line = Math.max(1.1, s * 0.06);
    function poly(pts, fill, stroke, lw) {
      ctx.beginPath();
      pts.forEach(function (p, i) { if (i) ctx.lineTo(p[0], p[1]); else ctx.moveTo(p[0], p[1]); });
      ctx.closePath();
      if (fill) { ctx.fillStyle = fill; ctx.fill(); }
      if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw || line; ctx.stroke(); }
    }
    // A gabled building: walls, a roof with an overhang, a door and a window.
    function house(x, y, w, h, wall, roof, opts) {
      opts = opts || {};
      var rh = h * (opts.roofH || 0.75);
      poly([[x - w / 2, y], [x + w / 2, y], [x + w / 2, y - h], [x - w / 2, y - h]], wall, "#3a2a18", line * 0.8);
      poly([[x - w / 2 - w * 0.12, y - h], [x + w / 2 + w * 0.12, y - h], [x, y - h - rh]], roof, "#3a2a18", line * 0.8);
      if (opts.chimney) {
        poly([[x + w * 0.18, y - h - rh * 0.35], [x + w * 0.32, y - h - rh * 0.2], [x + w * 0.32, y - h - rh * 0.75], [x + w * 0.18, y - h - rh * 0.75]],
             "#7a4a36", "#3a2a18", line * 0.6);
      }
      if (opts.door !== false) {
        ctx.fillStyle = opts.doorColor || "#5a3a1e";
        ctx.fillRect(x - w * 0.12, y - h * 0.62, w * 0.24, h * 0.62);
      }
      if (opts.window) {
        ctx.fillStyle = "#f2d27a";
        ctx.fillRect(x + w * 0.2, y - h * 0.72, w * 0.18, h * 0.28);
      }
    }
    function tree(x, y, size, fill) {
      ctx.fillStyle = fill || "#1c4529";
      ctx.beginPath();
      ctx.moveTo(x - size * 0.42, y); ctx.lineTo(x, y - size); ctx.lineTo(x + size * 0.42, y);
      ctx.closePath(); ctx.fill();
    }
    if (kind === "terrace") {
      // Steps cut into the hill, each with its row of crops.
      [[0.6, 0.36, "#8fae52"], [0.46, 0.2, "#a5bf5c"], [0.32, 0.04, "#d9bd62"], [0.18, -0.12, "#8fae52"]].forEach(function (w) {
        var y = cy + s * w[1], h = s * 0.13;
        poly([[cx - s * w[0], y], [cx + s * w[0], y], [cx + s * (w[0] - 0.05), y - h], [cx - s * (w[0] - 0.05), y - h]], "#b8a584", "#4a3b24", line * 0.6);
        poly([[cx - s * (w[0] - 0.05), y - h], [cx + s * (w[0] - 0.05), y - h], [cx + s * (w[0] - 0.09), y - h - s * 0.05], [cx - s * (w[0] - 0.09), y - h - s * 0.05]], w[2], "#4a3b24", line * 0.5);
      });
      if (upgraded) poly([[cx - s * 0.03, cy - s * 0.24], [cx + s * 0.03, cy - s * 0.24], [cx + s * 0.05, cy + s * 0.36], [cx - s * 0.05, cy + s * 0.36]], "#6db8dc");
      ctx.restore();
      return;
    }
    if (kind === "royal_tomb") {
      // A steep pyramid with a gilded tip and its chapel in front.
      poly([[cx - s * 0.46, cy + s * 0.32], [cx, cy - s * 0.52], [cx + s * 0.16, cy + s * 0.36]], "#ecd6a2", "#5a4526", line * 0.7);
      poly([[cx + s * 0.16, cy + s * 0.36], [cx, cy - s * 0.52], [cx + s * 0.46, cy + s * 0.24]], "#bf9f66", "#5a4526", line * 0.7);
      poly([[cx - s * 0.1, cy - s * 0.33], [cx, cy - s * 0.52], [cx + s * 0.1, cy - s * 0.34], [cx + s * 0.035, cy - s * 0.31]], "#f2c14a", "#5a4526", line * 0.5);
      poly([[cx - s * 0.24, cy + s * 0.42], [cx + s * 0.02, cy + s * 0.42], [cx + s * 0.02, cy + s * 0.18], [cx - s * 0.24, cy + s * 0.18]], "#f3e2b8", "#5a4526", line * 0.6);
      poly([[cx - s * 0.15, cy + s * 0.42], [cx - s * 0.07, cy + s * 0.42], [cx - s * 0.07, cy + s * 0.27], [cx - s * 0.15, cy + s * 0.27]], "#3a2c1c");
      ctx.restore();
      return;
    }
    if (kind === "polder") {
      // Land inside a dike on the water, with ditches, flowers and a mill.
      var rim = [], bed = [], n, a;
      for (n = 0; n < 6; n++) { a = Math.PI / 6 + n * Math.PI / 3; rim.push([cx + Math.cos(a) * s * 0.74, cy + s * 0.08 + Math.sin(a) * s * 0.52]); bed.push([cx + Math.cos(a) * s * 0.62, cy + s * 0.08 + Math.sin(a) * s * 0.42]); }
      poly(rim, "#c9b88e", "#4a3b24", line * 0.7);
      poly(bed, "#7fae4c");
      [["#d6524a", -0.1], ["#f0c454", 0.06], ["#e884a0", 0.22]].forEach(function (w) {
        poly([[cx - s * 0.44, cy + s * w[1]], [cx + s * 0.1, cy + s * w[1]], [cx + s * 0.1, cy + s * (w[1] + 0.08)], [cx - s * 0.44, cy + s * (w[1] + 0.08)]], w[0]);
      });
      house(cx + s * 0.28, cy + s * 0.2, s * 0.22, s * 0.3, "#9a7a58", "#5c4232", { roofH: 0.3 });
      ctx.strokeStyle = "#f4f0e6"; ctx.lineWidth = line * 1.3;
      [0.5, 0.5 + Math.PI / 2].forEach(function (b) {
        var x = Math.cos(b) * s * 0.26, y = Math.sin(b) * s * 0.26;
        ctx.beginPath(); ctx.moveTo(cx + s * 0.28 - x, cy - s * 0.14 - y); ctx.lineTo(cx + s * 0.28 + x, cy - s * 0.14 + y); ctx.stroke();
      });
      ctx.restore();
      return;
    }
    if (kind === "farm") {
      // A field seen at an angle: furrowed bands narrowing toward the back,
      // ripe wheat in front and young green rows behind, a split-rail fence
      // along the near edge and a haystack at the far corner. Irrigated, a
      // channel runs up the middle and water lines the rows.
      var fb = cy - s * 0.16, ff = cy + s * 0.40;              // back and front edges
      var bw = s * 0.36, fw = s * 0.62;                         // their half-widths
      var ink = "rgba(58,40,16,.85)", hair = Math.max(0.6, line * 0.42);
      function at(t, u) {                                       // t: back->front, u: -1..1 across
        var y = fb + (ff - fb) * t, hw = bw + (fw - bw) * t;
        return [cx + u * hw, y];
      }
      function band(t0, t1, u0, u1, fill) {
        poly([at(t0, u0), at(t0, u1), at(t1, u1), at(t1, u0)], fill);
      }
      function seg(a, b) { ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke(); }
      // A soft shadow grounds the field on its tile.
      ctx.fillStyle = "rgba(0,0,0,.16)";
      ctx.beginPath(); ctx.ellipse(cx, ff + s * 0.03, fw * 0.98, s * 0.06, 0, 0, 6.283); ctx.fill();
      // Bands, deeper toward the viewer, so the field has depth.
      [[0, 0.2, "#86b84e"], [0.2, 0.4, "#9ac65a"], [0.4, 0.6, "#ecd06a"],
       [0.6, 0.8, "#e7c862"], [0.8, 1, "#e2c25a"]].forEach(function (b) { band(b[0], b[1], -1, 1, b[2]); });
      // A lighter crest on each band where the furrow catches the light.
      [[0.0, "rgba(255,255,255,.14)"], [0.2, "rgba(255,255,255,.14)"], [0.4, "rgba(255,246,200,.35)"],
       [0.6, "rgba(255,246,200,.3)"], [0.8, "rgba(255,246,200,.25)"]].forEach(function (b) {
        band(b[0], b[0] + 0.06, -1, 1, b[1]);
      });
      // Furrows running back to front, splaying with the view.
      ctx.strokeStyle = "rgba(90,70,30,.22)"; ctx.lineWidth = hair;
      [-0.66, -0.33, 0, 0.33, 0.66].forEach(function (u) { seg(at(0, u), at(1, u)); });
      // Ears of wheat across the ripe bands: short strokes, denser near the front.
      ctx.strokeStyle = "rgba(196,150,52,.7)"; ctx.lineWidth = hair;
      [[0.5, 6], [0.7, 7], [0.9, 8]].forEach(function (r) {
        for (var k = 0; k < r[1]; k++) {
          var p = at(r[0], -0.9 + 1.8 * (k + 0.5) / r[1]);
          seg([p[0] - s * 0.008, p[1] + s * 0.03], [p[0] + s * 0.01, p[1] - s * 0.025]);
        }
      });
      if (upgraded) {
        band(0, 1, -0.08, 0.08, "#4a9ad8");                     // the channel
        band(0, 1, -0.08, -0.03, "rgba(255,255,255,.35)");       // light on the water
        ctx.strokeStyle = "rgba(74,154,216,.85)"; ctx.lineWidth = hair;
        [0.2, 0.4, 0.6, 0.8].forEach(function (t) { seg(at(t, -1), at(t, 1)); });
      }
      poly([at(0, -1), at(0, 1), at(1, 1), at(1, -1)], null, ink, line * 0.6);   // field edge
      // Split-rail fence along the near edge.
      ctx.strokeStyle = "#7a5a32"; ctx.lineWidth = Math.max(0.7, line * 0.55);
      var f0 = at(1, -1), f1 = at(1, 1);
      seg([f0[0], f0[1] - s * 0.05], [f1[0], f1[1] - s * 0.05]);
      for (var fp = 0; fp <= 6; fp++) {
        var q = at(1, -1 + fp / 3);
        seg([q[0], q[1] + s * 0.005], [q[0], q[1] - s * 0.08]);
      }
      // Haystack at the far corner, with its own shadow and binding.
      var hx2 = cx + s * 0.40, hy2 = fb + s * 0.04;
      ctx.fillStyle = "rgba(0,0,0,.16)";
      ctx.beginPath(); ctx.ellipse(hx2 + s * 0.02, hy2 + s * 0.01, s * 0.15, s * 0.035, 0, 0, 6.283); ctx.fill();
      var hay = ctx.createLinearGradient(hx2 - s * 0.14, 0, hx2 + s * 0.14, 0);
      hay.addColorStop(0, "#f2d77a"); hay.addColorStop(1, "#c99a3a");
      ctx.fillStyle = hay; ctx.strokeStyle = ink; ctx.lineWidth = line * 0.55;
      ctx.beginPath();
      ctx.moveTo(hx2 - s * 0.14, hy2);
      ctx.bezierCurveTo(hx2 - s * 0.15, hy2 - s * 0.18, hx2 - s * 0.06, hy2 - s * 0.26, hx2, hy2 - s * 0.26);
      ctx.bezierCurveTo(hx2 + s * 0.06, hy2 - s * 0.26, hx2 + s * 0.15, hy2 - s * 0.18, hx2 + s * 0.14, hy2);
      ctx.closePath(); ctx.fill(); ctx.stroke();
      ctx.strokeStyle = "rgba(120,84,28,.55)"; ctx.lineWidth = hair;
      ctx.beginPath();
      ctx.moveTo(hx2 - s * 0.13, hy2 - s * 0.07); ctx.quadraticCurveTo(hx2, hy2 - s * 0.04, hx2 + s * 0.13, hy2 - s * 0.07);
      ctx.moveTo(hx2 - s * 0.10, hy2 - s * 0.16); ctx.quadraticCurveTo(hx2, hy2 - s * 0.13, hx2 + s * 0.10, hy2 - s * 0.16);
      ctx.stroke();
    } else if (kind === "mine") {
      // A weathered outcrop with a timbered entrance cut into it: a lantern
      // glowing at the mouth, rails running out toward you on their sleepers,
      // and a heap of ore beside them.
      var ink2 = "rgba(38,34,28,.9)", hair2 = Math.max(0.6, line * 0.42);
      var base2 = cy + s * 0.36;
      ctx.fillStyle = "rgba(0,0,0,.18)";                        // ground shadow
      ctx.beginPath(); ctx.ellipse(cx, base2 + s * 0.02, s * 0.50, s * 0.06, 0, 0, 6.283); ctx.fill();
      // The outcrop: two rounded shoulders and a higher crag between.
      function rockPath() {
        ctx.beginPath();
        ctx.moveTo(cx - s * 0.48, base2);
        ctx.quadraticCurveTo(cx - s * 0.44, cy + s * 0.06, cx - s * 0.30, cy - s * 0.01);
        ctx.quadraticCurveTo(cx - s * 0.21, cy - s * 0.19, cx - s * 0.07, cy - s * 0.21);
        ctx.quadraticCurveTo(cx + s * 0.04, cy - s * 0.27, cx + s * 0.15, cy - s * 0.20);
        ctx.quadraticCurveTo(cx + s * 0.30, cy - s * 0.11, cx + s * 0.35, cy + s * 0.04);
        ctx.quadraticCurveTo(cx + s * 0.47, cy + s * 0.12, cx + s * 0.48, base2);
        ctx.closePath();
      }
      var rg = ctx.createLinearGradient(cx - s * 0.4, cy - s * 0.25, cx + s * 0.4, cy + s * 0.3);
      rg.addColorStop(0, "#a49b8a"); rg.addColorStop(0.55, "#7d7566"); rg.addColorStop(1, "#5c554a");
      rockPath(); ctx.fillStyle = rg; ctx.fill();
      // Facets and cracks, kept faint so the silhouette leads.
      ctx.save(); rockPath(); ctx.clip();
      ctx.fillStyle = "rgba(255,255,255,.10)";
      poly([[cx - s * 0.24, cy - s * 0.15], [cx - s * 0.07, cy - s * 0.21], [cx - s * 0.10, cy + s * 0.06], [cx - s * 0.27, cy + s * 0.10]], "rgba(255,255,255,.10)");
      poly([[cx + s * 0.15, cy - s * 0.20], [cx + s * 0.35, cy + s * 0.04], [cx + s * 0.28, cy + s * 0.18], [cx + s * 0.12, cy + s * 0.04]], "rgba(0,0,0,.12)");
      ctx.strokeStyle = "rgba(40,34,26,.35)"; ctx.lineWidth = hair2;
      ctx.beginPath();
      ctx.moveTo(cx - s * 0.07, cy - s * 0.20); ctx.lineTo(cx - s * 0.10, cy - s * 0.04); ctx.lineTo(cx - s * 0.05, cy + s * 0.04);
      ctx.moveTo(cx + s * 0.15, cy - s * 0.19); ctx.lineTo(cx + s * 0.13, cy - s * 0.04);
      ctx.moveTo(cx - s * 0.36, cy + s * 0.14); ctx.lineTo(cx - s * 0.26, cy + s * 0.20);
      ctx.stroke();
      ctx.restore();
      rockPath(); ctx.strokeStyle = ink2; ctx.lineWidth = line * 0.6; ctx.stroke();
      // The entrance: a dark mouth fading into the rock, posts and a lintel.
      var ew = s * 0.28, eh = s * 0.30, ey = base2;
      var mouth = ctx.createLinearGradient(0, ey - eh, 0, ey);
      mouth.addColorStop(0, "#0d0b08"); mouth.addColorStop(1, "#2a231a");
      poly([[cx - ew / 2, ey], [cx - ew / 2 + s * 0.02, ey - eh], [cx + ew / 2 - s * 0.02, ey - eh], [cx + ew / 2, ey]], mouth);
      // Lantern glow inside the mouth.
      var lx2 = cx + ew / 2 - s * 0.045, ly2 = ey - eh + s * 0.08;
      var glow = ctx.createRadialGradient(lx2, ly2, 0, lx2, ly2, s * 0.13);
      glow.addColorStop(0, "rgba(255,206,110,.75)"); glow.addColorStop(1, "rgba(255,206,110,0)");
      ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(lx2, ly2, s * 0.13, 0, 6.283); ctx.fill();
      ctx.fillStyle = "#ffe08a"; ctx.beginPath(); ctx.arc(lx2, ly2, s * 0.028, 0, 6.283); ctx.fill();
      // Timbers: posts and lintel with a lighter top edge.
      function timber(x0, y0, x1, y1, w) {
        ctx.strokeStyle = "#6a4420"; ctx.lineWidth = w + line * 0.5; seg2(x0, y0, x1, y1);
        ctx.strokeStyle = "#b8803f"; ctx.lineWidth = w; seg2(x0, y0, x1, y1);
      }
      function seg2(a, b, c2, d2) { ctx.beginPath(); ctx.moveTo(a, b); ctx.lineTo(c2, d2); ctx.stroke(); }
      var tw = Math.max(1.2, line * 0.9);
      timber(cx - ew / 2, ey, cx - ew / 2 + s * 0.015, ey - eh, tw);
      timber(cx + ew / 2, ey, cx + ew / 2 - s * 0.015, ey - eh, tw);
      timber(cx - ew / 2 - s * 0.05, ey - eh, cx + ew / 2 + s * 0.05, ey - eh, tw * 1.15);
      // Rails toward the viewer, on sleepers that widen with the perspective.
      for (var sl = 0; sl < 3; sl++) {
        var sy = ey + s * 0.03 + sl * s * 0.045, half = s * (0.085 + sl * 0.025);
        ctx.strokeStyle = "#5a3e22"; ctx.lineWidth = Math.max(0.7, line * 0.55);
        seg2(cx - half, sy, cx + half, sy);
      }
      ctx.strokeStyle = "#454b53"; ctx.lineWidth = Math.max(0.7, line * 0.5);
      seg2(cx - s * 0.06, ey, cx - s * 0.12, ey + s * 0.15);
      seg2(cx + s * 0.06, ey, cx + s * 0.12, ey + s * 0.15);
      if (upgraded) {
        // A winding tower over a deeper shaft: an A-frame headframe and its wheel.
        var hx = cx + s * 0.42, hb = cy + s * 0.30, ht = cy - s * 0.30;
        timber(hx - s * 0.14, hb, hx, ht, Math.max(1, line * 0.7));
        timber(hx + s * 0.14, hb, hx, ht, Math.max(1, line * 0.7));
        timber(hx - s * 0.085, hb - (hb - ht) * 0.42, hx + s * 0.085, hb - (hb - ht) * 0.42, Math.max(1, line * 0.6));
        ctx.strokeStyle = ink2; ctx.lineWidth = line * 0.6;
        ctx.fillStyle = "#c9a05a";
        ctx.beginPath(); ctx.arc(hx, ht, s * 0.085, 0, 6.283); ctx.fill(); ctx.stroke();
        ctx.lineWidth = hair2;
        for (var sp = 0; sp < 4; sp++) {                         // spokes
          var ang = sp * Math.PI / 4;
          seg2(hx - Math.cos(ang) * s * 0.075, ht - Math.sin(ang) * s * 0.075, hx + Math.cos(ang) * s * 0.075, ht + Math.sin(ang) * s * 0.075);
        }
        // An ore cart on the rails, loaded.
        var kx = cx - s * 0.36, ky = ey + s * 0.10;
        ctx.fillStyle = "rgba(0,0,0,.18)";
        ctx.beginPath(); ctx.ellipse(kx, ky + s * 0.02, s * 0.11, s * 0.025, 0, 0, 6.283); ctx.fill();
        poly([[kx - s * 0.11, ky - s * 0.12], [kx + s * 0.11, ky - s * 0.12], [kx + s * 0.08, ky - s * 0.02], [kx - s * 0.08, ky - s * 0.02]],
             "#646a72", ink2, line * 0.55);
        ctx.fillStyle = "rgba(255,255,255,.18)"; ctx.fillRect(kx - s * 0.10, ky - s * 0.115, s * 0.2, s * 0.02);
        ctx.fillStyle = "#c9a05a";
        ctx.beginPath(); ctx.arc(kx - s * 0.03, ky - s * 0.14, s * 0.038, 0, 6.283); ctx.arc(kx + s * 0.04, ky - s * 0.13, s * 0.033, 0, 6.283); ctx.fill();
        ctx.fillStyle = "#22262b";
        ctx.beginPath(); ctx.arc(kx - s * 0.05, ky, s * 0.026, 0, 6.283); ctx.arc(kx + s * 0.05, ky, s * 0.026, 0, 6.283); ctx.fill();
      } else {
        // A heap of ore by the entrance, glints of metal in it.
        var ox = cx - s * 0.38, oy = ey + s * 0.06;
        ctx.fillStyle = "rgba(0,0,0,.18)";
        ctx.beginPath(); ctx.ellipse(ox, oy + s * 0.01, s * 0.15, s * 0.03, 0, 0, 6.283); ctx.fill();
        var og = ctx.createLinearGradient(ox - s * 0.14, oy - s * 0.18, ox + s * 0.14, oy);
        og.addColorStop(0, "#8a8274"); og.addColorStop(1, "#57514a");
        ctx.fillStyle = og; ctx.strokeStyle = ink2; ctx.lineWidth = line * 0.5;
        ctx.beginPath(); ctx.moveTo(ox - s * 0.14, oy);
        ctx.quadraticCurveTo(ox - s * 0.02, oy - s * 0.22, ox + s * 0.14, oy); ctx.closePath(); ctx.fill(); ctx.stroke();
        ctx.fillStyle = "#e8c464";
        [[-0.04, -0.07, 0.022], [0.04, -0.04, 0.018], [-0.08, -0.025, 0.015]].forEach(function (g) {
          ctx.beginPath(); ctx.arc(ox + s * g[0], oy + s * g[1], s * g[2], 0, 6.283); ctx.fill();
        });
      }
    } else if (kind === "camp") {
      tree(cx - s * 0.34, cy + s * 0.20, s * 0.42);
      tree(cx - s * 0.08, cy + s * 0.34, s * 0.50);
      if (upgraded) {
        // A log cabin: stacked logs under a plank roof, a lit window.
        var lx = cx + s * 0.24, ly = cy + s * 0.32, lw = s * 0.42, lh = s * 0.26;
        poly([[lx - lw / 2, ly], [lx + lw / 2, ly], [lx + lw / 2, ly - lh], [lx - lw / 2, ly - lh]], "#8a5a30", "#3a2412", line * 0.8);
        ctx.strokeStyle = "rgba(40,24,10,.6)"; ctx.lineWidth = line * 0.55;
        for (var lg = 1; lg < 4; lg++) {
          ctx.beginPath(); ctx.moveTo(lx - lw / 2, ly - lh * lg / 4); ctx.lineTo(lx + lw / 2, ly - lh * lg / 4); ctx.stroke();
        }
        poly([[lx - lw / 2 - lw * 0.1, ly - lh], [lx + lw / 2 + lw * 0.1, ly - lh], [lx + lw * 0.32, ly - lh * 1.85], [lx - lw * 0.32, ly - lh * 1.85]],
             "#5a3a1e", "#3a2412", line * 0.8);
        ctx.fillStyle = "#f2d27a"; ctx.fillRect(lx + lw * 0.1, ly - lh * 0.72, lw * 0.2, lh * 0.38);
        ctx.fillStyle = "#3a2412"; ctx.fillRect(lx - lw * 0.32, ly - lh * 0.7, lw * 0.22, lh * 0.7);
        // smoke from the chimney
        ctx.fillStyle = "rgba(230,230,230,.55)";
        ctx.beginPath(); ctx.arc(lx + lw * 0.3, ly - lh * 2.15, s * 0.05, 0, 6.283); ctx.arc(lx + lw * 0.4, ly - lh * 2.5, s * 0.04, 0, 6.283); ctx.fill();
      } else {
        var tx = cx + s * 0.26, ty = cy + s * 0.30, tw2 = s * 0.30, th2 = s * 0.40;
        ctx.fillStyle = "#e9dcb4"; ctx.strokeStyle = "#4a3a22"; ctx.lineWidth = line;
        ctx.beginPath();
        ctx.moveTo(tx - tw2, ty); ctx.lineTo(tx, ty - th2); ctx.lineTo(tx + tw2, ty);
        ctx.closePath(); ctx.fill(); ctx.stroke();
        ctx.fillStyle = "#4a3a22";
        ctx.beginPath();
        ctx.moveTo(tx - tw2 * 0.32, ty); ctx.lineTo(tx, ty - th2 * 0.5); ctx.lineTo(tx + tw2 * 0.32, ty);
        ctx.closePath(); ctx.fill();
      }
    } else if (kind === "apothecary") {
      // Beds of foxglove either side of a path, and a small glasshouse.
      poly([[cx - s * 0.05, cy - s * 0.42], [cx + s * 0.05, cy - s * 0.42], [cx + s * 0.05, cy + s * 0.42], [cx - s * 0.05, cy + s * 0.42]], "#d6ccb8", "rgba(38,34,28,.5)", line * 0.4);
      [[-0.27, -0.2], [-0.27, 0.22], [0.27, 0.22]].forEach(function (b) {
        poly([[cx + (b[0] - 0.17) * s, cy + (b[1] - 0.13) * s], [cx + (b[0] + 0.17) * s, cy + (b[1] - 0.13) * s], [cx + (b[0] + 0.17) * s, cy + (b[1] + 0.13) * s], [cx + (b[0] - 0.17) * s, cy + (b[1] + 0.13) * s]], "#4f7d3a", "rgba(38,34,28,.8)", line * 0.5);
        for (var f = 0; f < 6; f++) { ctx.fillStyle = f % 2 ? "#ce54a8" : "#e880be"; ctx.beginPath(); ctx.ellipse(cx + (b[0] - 0.11 + (f % 3) * 0.11) * s, cy + (b[1] - 0.05 + (f > 2 ? 0.1 : 0)) * s, s * 0.03, s * 0.055, 0, 0, 6.283); ctx.fill(); }
      });
      poly([[cx + s * 0.1, cy - s * 0.08], [cx + s * 0.1, cy - s * 0.24], [cx + s * 0.27, cy - s * 0.36], [cx + s * 0.44, cy - s * 0.24], [cx + s * 0.44, cy - s * 0.08]], "#cee8f0", "rgba(38,34,28,.8)", line * 0.5);
    } else if (kind === "plantation") {
      // The Homestead: a cottage with its fenced kitchen garden. Upgraded to a
      // Farmstead it gains a red barn and a grain silo.
      function garden(gx, gy, gw, gh) {
        ctx.fillStyle = "#7a5a32";
        ctx.fillRect(gx - gw / 2, gy - gh, gw, gh);
        ctx.fillStyle = "#4f9a4a";
        [[0.2, 0.3], [0.5, 0.3], [0.8, 0.3], [0.2, 0.72], [0.5, 0.72], [0.8, 0.72]].forEach(function (pt) {
          ctx.beginPath(); ctx.arc(gx - gw / 2 + gw * pt[0], gy - gh + gh * pt[1], s * 0.045, 0, 6.283); ctx.fill();
        });
        ctx.strokeStyle = "#e8dcc0"; ctx.lineWidth = line * 0.7;        // picket fence
        ctx.strokeRect(gx - gw / 2, gy - gh, gw, gh);
        for (var f = 0; f <= 4; f++) {
          var fx2 = gx - gw / 2 + gw * f / 4;
          ctx.beginPath(); ctx.moveTo(fx2, gy); ctx.lineTo(fx2, gy - s * 0.06); ctx.stroke();
        }
      }
      if (upgraded) {
        // Back row first: the cottage at the left, the silo at the right.
        house(cx - s * 0.30, cy - s * 0.02, s * 0.30, s * 0.22, "#efe2c4", "#a8553a", { chimney: true, window: true });
        var sx = cx + s * 0.44;
        poly([[sx - s * 0.085, cy + s * 0.22], [sx + s * 0.085, cy + s * 0.22], [sx + s * 0.085, cy - s * 0.30], [sx - s * 0.085, cy - s * 0.30]],
             "#c9c4b4", "#4a463c", line * 0.7);
        ctx.fillStyle = "#8a8678"; ctx.strokeStyle = "#4a463c"; ctx.lineWidth = line * 0.7;
        ctx.beginPath(); ctx.arc(sx, cy - s * 0.30, s * 0.085, Math.PI, 0); ctx.fill(); ctx.stroke();
        // Front row: the garden and the red barn.
        garden(cx - s * 0.30, cy + s * 0.42, s * 0.36, s * 0.22);
        var bx = cx + s * 0.16, by = cy + s * 0.40;
        house(bx, by, s * 0.38, s * 0.30, "#a83a2c", "#5a2a1e", { roofH: 0.55, door: false });
        ctx.fillStyle = "#e8dcc0";
        ctx.fillRect(bx - s * 0.075, by - s * 0.19, s * 0.15, s * 0.19);
        ctx.strokeStyle = "#a83a2c"; ctx.lineWidth = line * 0.6;          // barn door cross
        ctx.beginPath();
        ctx.moveTo(bx - s * 0.075, by); ctx.lineTo(bx + s * 0.075, by - s * 0.19);
        ctx.moveTo(bx + s * 0.075, by); ctx.lineTo(bx - s * 0.075, by - s * 0.19);
        ctx.stroke();
      } else {
        garden(cx - s * 0.30, cy + s * 0.36, s * 0.44, s * 0.30);
        house(cx + s * 0.22, cy + s * 0.30, s * 0.38, s * 0.30, "#efe2c4", "#a8553a", { chimney: true, window: true });
        ctx.fillStyle = "rgba(230,230,230,.55)";                          // chimney smoke
        ctx.beginPath(); ctx.arc(cx + s * 0.32, cy - s * 0.30, s * 0.045, 0, 6.283); ctx.arc(cx + s * 0.38, cy - s * 0.40, s * 0.035, 0, 6.283); ctx.fill();
      }
    } else if (kind === "heritage") {
      // Old stone columns on a plinth, one of them broken: a site worth keeping.
      var stone = "#e4d8b8", edge = "#6a5a3a";
      var base = cy + s * 0.38, colW = s * 0.13, gap = s * 0.25;
      ctx.fillStyle = stone; ctx.strokeStyle = edge; ctx.lineWidth = line;
      ctx.beginPath(); ctx.rect(cx - s * 0.5, base - s * 0.1, s, s * 0.1); ctx.fill(); ctx.stroke();
      [[-1, 0.62], [0, 0.62], [1, 0.36]].forEach(function (col) {
        var x = cx + col[0] * gap, h = s * col[1];
        ctx.beginPath(); ctx.rect(x - colW / 2, base - s * 0.1 - h, colW, h); ctx.fill(); ctx.stroke();
      });
      var top = base - s * 0.1 - s * 0.62;
      ctx.beginPath();
      ctx.rect(cx - gap - colW * 0.9, top - s * 0.1, gap + colW * 1.8, s * 0.1);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#e8c24a";
      ctx.beginPath(); ctx.arc(cx + gap, top + s * 0.02, s * 0.08, 0, Math.PI * 2); ctx.fill();
    } else if (kind === "national_park") {
      // A park gate: two log posts under a carved beam, pines either side.
      tree(cx - s * 0.42, cy + s * 0.30, s * 0.44);
      tree(cx + s * 0.44, cy + s * 0.34, s * 0.40);
      var pw = s * 0.22, pb = cy + s * 0.42, ph = s * 0.52, post = s * 0.07;
      [-1, 1].forEach(function (side) {
        var px = cx + side * pw;
        poly([[px - post / 2, pb], [px + post / 2, pb], [px + post / 2, pb - ph], [px - post / 2, pb - ph]],
             "#8a5a30", "#3a2412", line * 0.8);
      });
      var beamY = pb - ph;
      poly([[cx - pw * 1.45, beamY + s * 0.02], [cx + pw * 1.45, beamY + s * 0.02],
            [cx + pw * 1.3, beamY - s * 0.10], [cx - pw * 1.3, beamY - s * 0.10]], "#a06a38", "#3a2412", line * 0.8);
      // The sign hanging under the beam.
      poly([[cx - pw * 0.7, beamY + s * 0.08], [cx + pw * 0.7, beamY + s * 0.08],
            [cx + pw * 0.7, beamY + s * 0.22], [cx - pw * 0.7, beamY + s * 0.22]], "#4f7a3a", "#2a3a1e", line * 0.6);
      ctx.fillStyle = "#e8dcc0";
      ctx.beginPath(); ctx.moveTo(cx - pw * 0.3, beamY + s * 0.19); ctx.lineTo(cx, beamY + s * 0.11);
      ctx.lineTo(cx + pw * 0.3, beamY + s * 0.19); ctx.closePath(); ctx.fill();
    } else if (kind === "fishing") {
      // Two small boats under sail, and a line of floats.
      [[-0.2, 0.12, 1], [0.22, -0.08, 0.8]].forEach(function (b) {
        var bx = cx + b[0] * s, by = cy + b[1] * s, k = s * 0.24 * b[2];
        poly([[bx - k, by], [bx + k, by], [bx + k * 0.62, by + k * 0.5], [bx - k * 0.62, by + k * 0.5]], "#8c623e", "rgba(38,34,28,.9)", line * 0.5);
        poly([[bx, by - k * 1.5], [bx + k * 0.85, by - k * 0.15], [bx, by - k * 0.15]], "#f4eede", "rgba(38,34,28,.9)", line * 0.5);
      });
      ctx.fillStyle = "#ec6e3e";
      [-0.1, 0.04, 0.18, 0.32].forEach(function (f) { ctx.beginPath(); ctx.arc(cx + f * s, cy + s * 0.36, s * 0.035, 0, 6.283); ctx.fill(); });
    } else if (kind === "wind_farm") {
      // One wind turbine seen from the front, on a grassy knoll: a tapering
      // tower lit from the left with faint panel seams and a service door, a
      // round hub, and three even paddle blades with red tips. Warm ink and
      // off-whites, like the Mine and the Farm.
      var ink3 = "rgba(38,34,28,.9)", lw3 = line * 0.5, hair3 = Math.max(0.5, line * 0.32);
      var base3 = cy + s * 0.40, hub3 = [cx, cy - s * 0.18];
      ctx.fillStyle = "rgba(0,0,0,.18)";                                     // ground shadow
      ctx.beginPath(); ctx.ellipse(cx, base3 + s * 0.035, s * 0.36, s * 0.06, 0, 0, 6.283); ctx.fill();
      // The knoll: a low mound of turf, darker toward its foot, with tufts.
      function knoll() {
        ctx.beginPath();
        ctx.moveTo(cx - s * 0.36, base3 + s * 0.03);
        ctx.quadraticCurveTo(cx - s * 0.24, base3 - s * 0.11, cx, base3 - s * 0.115);
        ctx.quadraticCurveTo(cx + s * 0.24, base3 - s * 0.11, cx + s * 0.36, base3 + s * 0.03);
        ctx.closePath();
      }
      var kg = ctx.createLinearGradient(0, base3 - s * 0.12, 0, base3 + s * 0.03);
      kg.addColorStop(0, "#8fa25a"); kg.addColorStop(1, "#5f7236");
      knoll(); ctx.fillStyle = kg; ctx.fill(); ctx.strokeStyle = ink3; ctx.lineWidth = lw3; ctx.stroke();
      ctx.strokeStyle = "rgba(48,64,24,.75)"; ctx.lineWidth = hair3;
      ctx.beginPath();
      [[-0.26, 0.0], [-0.16, -0.045], [0.17, -0.045], [0.27, 0.0]].forEach(function (g) {
        var gx = cx + g[0] * s, gy = base3 + g[1] * s;
        ctx.moveTo(gx - s * 0.015, gy); ctx.lineTo(gx - s * 0.025, gy - s * 0.035);
        ctx.moveTo(gx, gy); ctx.lineTo(gx, gy - s * 0.045);
        ctx.moveTo(gx + s * 0.015, gy); ctx.lineTo(gx + s * 0.027, gy - s * 0.033);
      });
      ctx.stroke();
      // Footing and tower.
      var foot3 = base3 - s * 0.095;
      poly([[cx - s * 0.10, foot3 + s * 0.012], [cx + s * 0.10, foot3 + s * 0.012],
            [cx + s * 0.08, foot3 - s * 0.03], [cx - s * 0.08, foot3 - s * 0.03]], "#b7ae9c", ink3, lw3);
      var tb3 = foot3 - s * 0.03, tw3 = s * 0.068, tt3 = s * 0.033;
      var tg = ctx.createLinearGradient(cx - tw3, 0, cx + tw3, 0);
      tg.addColorStop(0, "#fbf8f1"); tg.addColorStop(0.45, "#efe9dd"); tg.addColorStop(1, "#c9c1b0");
      poly([[cx - tw3, tb3], [cx + tw3, tb3], [cx + tt3, hub3[1]], [cx - tt3, hub3[1]]], tg, ink3, lw3);
      ctx.strokeStyle = "rgba(40,34,26,.28)"; ctx.lineWidth = hair3;           // panel seams
      ctx.beginPath();
      [0.30, 0.56, 0.80].forEach(function (f) {
        var y = tb3 + (hub3[1] - tb3) * f, hw = tw3 + (tt3 - tw3) * f;
        ctx.moveTo(cx - hw + lw3 * 0.6, y); ctx.lineTo(cx + hw - lw3 * 0.6, y);
      });
      ctx.stroke();
      var dw = s * 0.034, dh = s * 0.075;                                      // service door
      ctx.fillStyle = "#6b5a44";
      ctx.beginPath(); ctx.moveTo(cx - dw / 2, tb3); ctx.lineTo(cx - dw / 2, tb3 - dh + dw / 2);
      ctx.arc(cx, tb3 - dh + dw / 2, dw / 2, Math.PI, 0); ctx.lineTo(cx + dw / 2, tb3); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = ink3; ctx.lineWidth = hair3; ctx.stroke();
      // Blades: a straight trailing edge, a gently bowed leading edge, a shaded
      // trailing half, a spar line and red at the tip.
      function blade(a, len) {
        var ux = Math.cos(a), uy = Math.sin(a), px = -uy, py = ux;
        function at(t, w) { return [hub3[0] + ux * len * t + px * s * w, hub3[1] + uy * len * t + py * s * w]; }
        var r0 = at(0.12, 0.060), r1 = at(0.12, -0.036), bulge = at(0.36, 0.115), tip = at(1, 0.012), back = at(0.52, -0.030);
        function shape() {
          ctx.beginPath();
          ctx.moveTo(r1[0], r1[1]); ctx.lineTo(r0[0], r0[1]);
          ctx.quadraticCurveTo(bulge[0], bulge[1], tip[0], tip[1]);
          ctx.quadraticCurveTo(back[0], back[1], r1[0], r1[1]);
          ctx.closePath();
        }
        shape(); ctx.fillStyle = "#f8f4ec"; ctx.fill();
        ctx.save(); shape(); ctx.clip();
        var s0 = at(0.0, 0.012), s1 = at(1.1, 0.012), s2 = at(1.1, -0.2), s3 = at(0.0, -0.2);
        ctx.beginPath(); ctx.moveTo(s0[0], s0[1]); ctx.lineTo(s1[0], s1[1]); ctx.lineTo(s2[0], s2[1]); ctx.lineTo(s3[0], s3[1]);
        ctx.closePath(); ctx.fillStyle = "rgba(60,48,30,.13)"; ctx.fill();       // the trailing half in shade
        var t0 = at(0.70, 0.2), t1 = at(0.70, -0.2), t2 = at(1.1, -0.2), t3 = at(1.1, 0.2);
        ctx.beginPath(); ctx.moveTo(t0[0], t0[1]); ctx.lineTo(t1[0], t1[1]); ctx.lineTo(t2[0], t2[1]); ctx.lineTo(t3[0], t3[1]);
        ctx.closePath(); ctx.fillStyle = "#c9553f"; ctx.fill();
        var sp0 = at(0.16, 0.022), sp1 = at(0.74, 0.016);
        ctx.strokeStyle = "rgba(40,34,26,.30)"; ctx.lineWidth = hair3;
        ctx.beginPath(); ctx.moveTo(sp0[0], sp0[1]); ctx.lineTo(sp1[0], sp1[1]); ctx.stroke();
        ctx.restore();
        shape(); ctx.strokeStyle = ink3; ctx.lineWidth = lw3; ctx.stroke();
      }
      [-1.92, 0.17, 2.27].forEach(function (a) { blade(a, s * 0.42); });
      var hg = ctx.createRadialGradient(hub3[0] - s * 0.025, hub3[1] - s * 0.025, s * 0.005, hub3[0], hub3[1], s * 0.075);
      hg.addColorStop(0, "#fffdf8"); hg.addColorStop(1, "#cbc3b2");
      ctx.beginPath(); ctx.arc(hub3[0], hub3[1], s * 0.07, 0, 6.283);          // hub
      ctx.fillStyle = hg; ctx.fill(); ctx.strokeStyle = ink3; ctx.lineWidth = lw3; ctx.stroke();
      ctx.beginPath(); ctx.arc(hub3[0], hub3[1], s * 0.022, 0, 6.283);
      ctx.fillStyle = "#9c937f"; ctx.fill();
    }
    ctx.restore();
  }

  // A volcano, drawn like the terrain around it (no outlines; shadowed left,
  // lit right): a flared cone with a glowing crater, lava down its lit side and
  // a drifting wisp of smoke. After an eruption it glows brighter, a second
  // flow opens and the plume turns dark and fire-lit.
  function drawVolcano(ctx, cx, cy, s, info) {
    var hot = !!(info && info.last);
    ctx.save();
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    function blob(x, y, rx, ry, fill) { ctx.beginPath(); ctx.ellipse(x, y, rx, ry, 0, 0, 6.283); ctx.fillStyle = fill; ctx.fill(); }
    var by = cy + s * .46, bw = s * .70, ty = cy - s * .16, rw = s * .16;
    function cone() {
      ctx.beginPath();
      ctx.moveTo(cx - bw, by);
      ctx.quadraticCurveTo(cx - s * .34, cy + s * .14, cx - rw, ty);
      ctx.lineTo(cx + rw, ty);
      ctx.quadraticCurveTo(cx + s * .34, cy + s * .14, cx + bw, by);
      ctx.closePath();
    }
    // Ash-dark ground at the foot, as the mountains' mottle.
    blob(cx, by - s * .02, s * .62, s * .10, "rgba(40,33,31,.30)");
    // The cone: flared at the foot, shadowed left, lit right (as terrain peaks are).
    cone(); ctx.fillStyle = "#4a3e39"; ctx.fill();
    ctx.save(); cone(); ctx.clip();
    ctx.beginPath();
    ctx.moveTo(cx + rw * .1, ty - 1);
    ctx.lineTo(cx + s, ty - 1); ctx.lineTo(cx + s, by + 1);
    ctx.lineTo(cx + s * .05, by + 1);
    ctx.quadraticCurveTo(cx + s * .02, cy + s * .14, cx + rw * .1, ty - 1);
    ctx.closePath();
    ctx.fillStyle = "#675850"; ctx.fill();
    // Gullies down the flanks, and a band of old lava rock near the foot.
    ctx.strokeStyle = "rgba(34,27,25,.40)"; ctx.lineWidth = Math.max(0.8, s * .028);
    [[-.10, -.08, -.22, .14, -.40, .44], [.12, -.06, .26, .16, .44, .44], [-.03, .0, -.06, .22, -.12, .46]].forEach(function (g) {
      ctx.beginPath(); ctx.moveTo(cx + g[0] * s, cy + g[1] * s);
      ctx.quadraticCurveTo(cx + g[2] * s, cy + g[3] * s, cx + g[4] * s, cy + g[5] * s); ctx.stroke();
    });
    blob(cx - s * .30, by - s * .03, s * .14, s * .04, "rgba(30,24,22,.35)");
    blob(cx + s * .36, by - s * .04, s * .12, s * .035, "rgba(30,24,22,.30)");
    // Lava: a glowing flow down the lit side (two after an eruption).
    function flow(pts, w) {
      ctx.beginPath(); ctx.moveTo(cx + pts[0] * s, cy + pts[1] * s);
      for (var i = 2; i < pts.length; i += 4)
        ctx.quadraticCurveTo(cx + pts[i] * s, cy + pts[i + 1] * s, cx + pts[i + 2] * s, cy + pts[i + 3] * s);
      ctx.strokeStyle = hot ? "rgba(255,110,30,.30)" : "rgba(200,70,30,.22)"; ctx.lineWidth = w * 2.4; ctx.stroke();
      ctx.strokeStyle = hot ? "#ff7a22" : "#b8461f"; ctx.lineWidth = w; ctx.stroke();
      ctx.strokeStyle = hot ? "#ffd36a" : "#e8803c"; ctx.lineWidth = w * .38; ctx.stroke();
    }
    flow([.05, -.14, .15, .02, .11, .16, .07, .30, .20, .44], s * .055);
    if (hot) flow([-.07, -.14, -.15, -.02, -.21, .12, -.27, .24, -.25, .36], s * .045);
    ctx.restore();
    // The crater: a dark rim around a glowing pool.
    blob(cx, ty, rw * 1.08, rw * .38, "#2c2321");
    var pool = ctx.createRadialGradient(cx, ty, 0, cx, ty, rw * .8);
    pool.addColorStop(0, hot ? "#ffe08a" : "#f29a4a"); pool.addColorStop(1, hot ? "#ff5a1a" : "#a8361a");
    blob(cx, ty + rw * .03, rw * .80, rw * .23, pool);
    if (hot) {
      var glow = ctx.createRadialGradient(cx, ty, 0, cx, ty, s * .42);
      glow.addColorStop(0, "rgba(255,140,50,.45)"); glow.addColorStop(1, "rgba(255,140,50,0)");
      ctx.fillStyle = glow; ctx.fillRect(cx - s * .45, ty - s * .45, s * .9, s * .7);
    }
    // Smoke: puffs rising and drifting off, each with a lit top (like the trees'
    // light and dark leaves). Fuller and darker after an eruption.
    var puffs = hot ? [[.02, -.32, .12], [.10, -.45, .14], [.22, -.56, .14], [.35, -.63, .12], [.46, -.67, .09]]
                    : [[.03, -.30, .08], [.10, -.41, .09], [.19, -.50, .085], [.29, -.56, .07]];
    puffs.forEach(function (p, i) {
      var x = cx + p[0] * s, y = cy + p[1] * s, r = p[2] * s;
      var base = hot ? "rgba(74,66,64," + (.92 - i * .1) + ")" : "rgba(150,144,140," + (.78 - i * .12) + ")";
      var lit = hot ? "rgba(112,102,98," + (.9 - i * .12) + ")" : "rgba(198,192,188," + (.72 - i * .12) + ")";
      blob(x, y, r, r * .86, base);
      blob(x - r * .28, y - r * .26, r * .58, r * .48, lit);
    });
    if (hot) {   // the fire below lights the bottom of the plume
      var under = ctx.createRadialGradient(cx, ty - s * .12, 0, cx, ty - s * .12, s * .22);
      under.addColorStop(0, "rgba(255,150,60,.55)"); under.addColorStop(1, "rgba(255,150,60,0)");
      ctx.fillStyle = under; ctx.fillRect(cx - s * .3, ty - s * .4, s * .6, s * .45);
    }
    ctx.restore();
  }

  // The Trial phase popup's picture: three vials on a rack, filled up to the
  // phase just entered, the newest one glowing.
  function drawTrialArt(ctx, cx, cy, phase) {
    ctx.save();
    var glow = ctx.createRadialGradient(cx, cy, 6, cx, cy, 70);
    glow.addColorStop(0, "rgba(92,230,214,.28)");
    glow.addColorStop(1, "rgba(92,230,214,0)");
    ctx.fillStyle = glow;
    ctx.fillRect(cx - 85, cy - 62, 170, 124);
    // rack
    ctx.fillStyle = "#6b4f33";
    ctx.fillRect(cx - 58, cy + 30, 116, 8);
    ctx.fillStyle = "#4d3823";
    ctx.fillRect(cx - 54, cy + 38, 8, 14);
    ctx.fillRect(cx + 46, cy + 38, 8, 14);
    for (var i = 0; i < 3; i++) {
      var x = cx - 36 + i * 36, top = cy - 34, bottom = cy + 30, w = 18;
      var filled = i + 1 <= phase, fresh = i + 1 === phase;
      // liquid
      if (filled) {
        var lvl = top + 16;
        var g = ctx.createLinearGradient(0, lvl, 0, bottom);
        g.addColorStop(0, fresh ? "#7ff5e6" : "#3fb8a8");
        g.addColorStop(1, fresh ? "#2a9d8f" : "#1f6f66");
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.moveTo(x - w / 2 + 2, lvl);
        ctx.lineTo(x + w / 2 - 2, lvl);
        ctx.lineTo(x + w / 2 - 2, bottom - 8);
        ctx.arc(x, bottom - 8, w / 2 - 2, 0, Math.PI);
        ctx.closePath();
        ctx.fill();
        if (fresh) {
          ctx.fillStyle = "rgba(255,255,255,.75)";
          [[-3, lvl + 10, 2.2], [3, lvl + 22, 1.6], [-1, lvl + 32, 1.3]].forEach(function (b) {
            ctx.beginPath(); ctx.arc(x + b[0], b[1], b[2], 0, Math.PI * 2); ctx.fill();
          });
        }
      }
      // glass
      ctx.strokeStyle = fresh ? "#c9fff8" : "rgba(220,235,245,.75)";
      ctx.lineWidth = fresh ? 2.2 : 1.6;
      ctx.beginPath();
      ctx.moveTo(x - w / 2, top);
      ctx.lineTo(x - w / 2, bottom - 8);
      ctx.arc(x, bottom - 8, w / 2, Math.PI, 0, true);
      ctx.lineTo(x + w / 2, top);
      ctx.stroke();
      // lip
      ctx.beginPath();
      ctx.moveTo(x - w / 2 - 3, top); ctx.lineTo(x + w / 2 + 3, top);
      ctx.stroke();
      // numeral
      ctx.fillStyle = filled ? "#e9fffb" : "rgba(220,235,245,.5)";
      ctx.font = "bold 11px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(["I", "II", "III"][i], x, top - 6);
    }
    ctx.restore();
  }

  // The eruption popup's picture: a volcano mid-eruption on its tile, with a
  // lava fountain, an ash plume rising out of the frame and falling embers.
  function drawEruptionArt(ctx, cx, cy, s) {
    ctx.save();
    var glow = ctx.createRadialGradient(cx, cy - s * 0.35, s * 0.05, cx, cy - s * 0.2, s * 1.2);
    glow.addColorStop(0, "rgba(255,120,40,.5)"); glow.addColorStop(1, "rgba(255,120,40,0)");
    ctx.fillStyle = glow; ctx.fillRect(cx - s * 1.6, cy - s * 1.3, s * 3.2, s * 2.6);
    // The tile: charred ground.
    hexPath(ctx, cx, cy, s);
    var ground = ctx.createLinearGradient(0, cy - s, 0, cy + s);
    ground.addColorStop(0, "#3a2a24"); ground.addColorStop(1, "#1c1412");
    ctx.fillStyle = ground; ctx.fill();
    ctx.strokeStyle = "rgba(255,130,60,.8)"; ctx.lineWidth = 2; ctx.stroke();
    ctx.save();
    hexPath(ctx, cx, cy, s - 1); ctx.clip();
    // Ember cracks across the ground.
    ctx.strokeStyle = "rgba(255,110,40,.7)"; ctx.lineWidth = 1.2; ctx.lineCap = "round";
    [[-0.75, 0.55, -0.45, 0.62, -0.3, 0.8], [0.4, 0.6, 0.62, 0.52, 0.8, 0.66], [-0.2, 0.75, 0.05, 0.86, 0.3, 0.8]]
      .forEach(function (c) {
        ctx.beginPath(); ctx.moveTo(cx + c[0] * s, cy + c[1] * s);
        ctx.quadraticCurveTo(cx + c[2] * s, cy + c[3] * s, cx + c[4] * s, cy + c[5] * s); ctx.stroke();
      });
    // The cone.
    var base = cy + s * 0.62, top = cy - s * 0.18, rim = s * 0.2;
    ctx.beginPath();
    ctx.moveTo(cx - s * 0.95, base);
    ctx.quadraticCurveTo(cx - s * 0.45, cy + s * 0.2, cx - rim, top);
    ctx.lineTo(cx + rim, top);
    ctx.quadraticCurveTo(cx + s * 0.45, cy + s * 0.2, cx + s * 0.95, base);
    ctx.closePath();
    var cone = ctx.createLinearGradient(cx - s, 0, cx + s, 0);
    cone.addColorStop(0, "#6a554c"); cone.addColorStop(0.45, "#4a3c36"); cone.addColorStop(1, "#2c221e");
    ctx.fillStyle = cone; ctx.fill();
    ctx.strokeStyle = "#1a1210"; ctx.lineWidth = 1.5; ctx.stroke();
    // Lava running down: one long winding flow, one short tongue.
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    function flow(pts, w) {
      ctx.beginPath(); ctx.moveTo(cx + pts[0] * s, cy + pts[1] * s);
      for (var i = 2; i < pts.length; i += 4) {
        ctx.quadraticCurveTo(cx + pts[i] * s, cy + pts[i + 1] * s, cx + pts[i + 2] * s, cy + pts[i + 3] * s);
      }
      ctx.strokeStyle = "rgba(255,110,30,.35)"; ctx.lineWidth = w * 2.2; ctx.stroke();
      ctx.strokeStyle = "#ff7a22"; ctx.lineWidth = w; ctx.stroke();
      ctx.strokeStyle = "#ffd36a"; ctx.lineWidth = w * 0.35; ctx.stroke();
    }
    flow([0.06, -0.16, 0.16, 0.0, 0.1, 0.14, 0.04, 0.28, 0.2, 0.4, 0.34, 0.5, 0.3, 0.6], s * 0.055);
    flow([-0.08, -0.15, -0.16, -0.02, -0.24, 0.1, -0.3, 0.2, -0.28, 0.28], s * 0.045);
    ctx.restore();
    // The crater, glowing.
    ctx.beginPath();
    ctx.ellipse(cx, top, rim, rim * 0.36, 0, 0, 6.283);
    ctx.fillStyle = "#ffb347"; ctx.fill();
    ctx.strokeStyle = "#1a1210"; ctx.lineWidth = 1.2; ctx.stroke();
    // The ash plume, billowing up and out of the tile: dark puffs, lit
    // orange from the fire underneath.
    [[0, -0.4, 0.17], [-0.16, -0.56, 0.19], [0.17, -0.6, 0.2], [0, -0.74, 0.22],
     [-0.3, -0.84, 0.19], [0.3, -0.86, 0.2], [0.04, -0.96, 0.2], [-0.12, -1.08, 0.15], [0.2, -1.08, 0.14]]
      .forEach(function (b) {
        var x = cx + b[0] * s, y = cy + b[1] * s, r = b[2] * s;
        var g = ctx.createRadialGradient(x - r * 0.3, y - r * 0.35, r * 0.1, x, y, r);
        g.addColorStop(0, "#7c726c"); g.addColorStop(0.7, "#544a46"); g.addColorStop(1, "#3c3431");
        ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283); ctx.fillStyle = g; ctx.fill();
      });
    var lit = ctx.createRadialGradient(cx, cy - s * 0.3, 0, cx, cy - s * 0.3, s * 0.42);
    lit.addColorStop(0, "rgba(255,150,60,.6)"); lit.addColorStop(1, "rgba(255,150,60,0)");
    ctx.fillStyle = lit; ctx.fillRect(cx - s * 0.5, cy - s * 0.75, s, s * 0.6);
    // The lava fountain and flying embers.
    ctx.fillStyle = "#ffcf5a";
    [[0, -0.3, 0.06], [-0.08, -0.38, 0.045], [0.09, -0.36, 0.05], [-0.5, -0.4, 0.035], [0.52, -0.32, 0.035],
     [-0.62, -0.08, 0.03], [0.66, -0.12, 0.03], [0.38, -0.55, 0.03], [-0.42, -0.62, 0.025]]
      .forEach(function (e) {
        ctx.beginPath(); ctx.arc(cx + e[0] * s, cy + e[1] * s, e[2] * s, 0, 6.283); ctx.fill();
      });
    ctx.fillStyle = "#ff7a2a";
    [[-0.3, -0.24, 0.035], [0.28, -0.22, 0.035], [0.72, 0.1, 0.025], [-0.74, 0.12, 0.025]]
      .forEach(function (e) {
        ctx.beginPath(); ctx.arc(cx + e[0] * s, cy + e[1] * s, e[2] * s, 0, 6.283); ctx.fill();
      });
    ctx.restore();
  }

  // Ground an eruption scorched: charred black with cracks of embers. It covers
  // whatever stood there, which comes back when a Builder repairs it.
  function drawScorched(ctx, cx, cy, s, key, detail) {
    // Ground a volcano has burnt: charred black, still hot at its heart, split
    // by glowing lava cracks, with burnt stumps, embers and drifting smoke.
    var h = 0;
    for (var i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) | 0;
    function rnd() { h = (h * 1103515245 + 12345) | 0; return ((h >>> 8) & 0xffff) / 65536; }
    ctx.save();
    hexPath(ctx, cx, cy, s - 0.6);
    var char = ctx.createRadialGradient(cx, cy, s * 0.05, cx, cy, s);
    char.addColorStop(0, "rgba(22,14,12,.92)"); char.addColorStop(1, "rgba(44,30,24,.82)");
    ctx.fillStyle = char; ctx.fill();
    if (detail) {
      ctx.clip();
      var heat = ctx.createRadialGradient(cx, cy + s * 0.05, 0, cx, cy + s * 0.05, s * 0.75);
      heat.addColorStop(0, "rgba(255,80,20,.38)"); heat.addColorStop(1, "rgba(255,80,20,0)");
      ctx.fillStyle = heat; ctx.fillRect(cx - s, cy - s, s * 2, s * 2);
      ctx.lineCap = "round"; ctx.lineJoin = "round";
      // Lava cracks: a wide soft glow, then a bright core, each with a fork.
      var cracks = [];
      for (var c = 0; c < 3; c++) {
        var x = cx + (rnd() - 0.5) * s * 0.8, y = cy + (rnd() - 0.5) * s * 0.7, pts = [[x, y]];
        for (var j = 0; j < 4; j++) { x += (rnd() - 0.5) * s * 0.34; y += (rnd() - 0.35) * s * 0.24; pts.push([x, y]); }
        cracks.push(pts);
        var fk = pts[2], fx2 = fk[0] + (rnd() - 0.5) * s * 0.3, fy2 = fk[1] + rnd() * s * 0.2;
        cracks.push([fk, [fx2, fy2]]);
      }
      [[s * 0.11, "rgba(255,70,20,.30)"], [s * 0.055, "rgba(255,120,40,.85)"], [s * 0.022, "#ffe08a"]].forEach(function (pass) {
        ctx.strokeStyle = pass[1]; ctx.lineWidth = Math.max(0.8, pass[0]);
        cracks.forEach(function (pts) {
          ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
          for (var q = 1; q < pts.length; q++) ctx.lineTo(pts[q][0], pts[q][1]);
          ctx.stroke();
        });
      });
      // Burnt stumps, a glow still at their tips.
      for (var t = 0; t < 2; t++) {
        var sx = cx + (rnd() - 0.5) * s * 0.9, sy = cy + (rnd() - 0.1) * s * 0.6, sh = s * (0.10 + rnd() * 0.06);
        ctx.strokeStyle = "#140c0a"; ctx.lineWidth = Math.max(1.2, s * 0.05);
        ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(sx + s * 0.01, sy - sh); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(sx, sy - sh * 0.55); ctx.lineTo(sx + s * 0.05, sy - sh * 0.8); ctx.stroke();
        ctx.fillStyle = "#ff8a30";
        ctx.beginPath(); ctx.arc(sx + s * 0.01, sy - sh, Math.max(0.7, s * 0.018), 0, 6.283); ctx.fill();
      }
      // Embers.
      for (var e = 0; e < 7; e++) {
        ctx.fillStyle = rnd() < 0.5 ? "rgba(255,160,60,.95)" : "rgba(255,220,120,.9)";
        ctx.beginPath();
        ctx.arc(cx + (rnd() - 0.5) * s * 1.1, cy + (rnd() - 0.5) * s * 0.95, Math.max(0.6, s * (0.015 + rnd() * 0.02)), 0, 6.283);
        ctx.fill();
      }
      // Smoke drifting off the hot ground.
      var mx = cx + (rnd() - 0.5) * s * 0.4;
      [[0, -0.30, 0.20, .30], [0.10, -0.52, 0.16, .24], [0.22, -0.70, 0.12, .18]].forEach(function (p) {
        ctx.fillStyle = "rgba(150,140,135," + p[3] + ")";
        ctx.beginPath(); ctx.ellipse(mx + p[0] * s, cy + p[1] * s, p[2] * s, p[2] * s * 0.7, 0, 0, 6.283); ctx.fill();
      });
    }
    ctx.restore();
  }

  // Ground a rival's Warrior pillaged (0.47+): burnt and trampled, broken
  // planks and a toppled fence, a fire still going under a tall column of
  // smoke. Whatever stood there comes back once it's repaired.
  function drawPillaged(ctx, cx, cy, s, key, centred) {
    var h = 11;
    for (var i = 0; i < key.length; i++) h = (h * 29 + key.charCodeAt(i)) | 0;
    function rnd() { h = (h * 1103515245 + 12345) | 0; return ((h >>> 8) & 0xffff) / 65536; }
    ctx.save();
    hexPath(ctx, cx, cy, s - 0.6);
    ctx.fillStyle = "rgba(66,34,20,.62)"; ctx.fill();
    ctx.save(); ctx.clip();
    for (var p = 0; p < 3; p++) {                                         // burn patches
      ctx.fillStyle = "rgba(18,10,6,.55)";
      ctx.beginPath();
      ctx.ellipse(cx + (rnd() - 0.5) * s * 0.9, cy + (rnd() - 0.4) * s * 0.7, s * (0.16 + rnd() * 0.12),
                  s * (0.08 + rnd() * 0.06), rnd() * 3, 0, 6.283);
      ctx.fill();
    }
    ctx.lineCap = "round";
    for (var d = 0; d < 4; d++) {                                         // broken planks
      var x = cx + (rnd() - 0.5) * s * 0.9, y = cy + (rnd() - 0.2) * s * 0.7, a = rnd() * Math.PI, l = s * (0.09 + rnd() * 0.06);
      ctx.strokeStyle = "rgba(26,14,8,.9)"; ctx.lineWidth = Math.max(1.4, s * 0.065);
      ctx.beginPath(); ctx.moveTo(x - Math.cos(a) * l, y - Math.sin(a) * l); ctx.lineTo(x + Math.cos(a) * l, y + Math.sin(a) * l); ctx.stroke();
      ctx.strokeStyle = "#8a5a30"; ctx.lineWidth = Math.max(0.8, s * 0.035);
      ctx.beginPath(); ctx.moveTo(x - Math.cos(a) * l * .9, y - Math.sin(a) * l * .9); ctx.lineTo(x + Math.cos(a) * l * .6, y + Math.sin(a) * l * .6); ctx.stroke();
    }
    var fx0 = cx - s * 0.45, fy0 = cy - s * 0.05;                         // a toppled fence
    ctx.strokeStyle = "rgba(26,14,8,.9)"; ctx.lineWidth = Math.max(1, s * 0.04);
    ctx.beginPath(); ctx.moveTo(fx0, fy0); ctx.lineTo(fx0 + s * 0.26, fy0 + s * 0.10); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(fx0 + s * 0.02, fy0 + s * 0.06); ctx.lineTo(fx0 + s * 0.27, fy0 + s * 0.16); ctx.stroke();
    [0.05, 0.17].forEach(function (f) {
      ctx.beginPath(); ctx.moveTo(fx0 + s * f, fy0 + s * f * 0.4 - s * 0.03); ctx.lineTo(fx0 + s * (f + 0.04), fy0 + s * f * 0.4 + s * 0.09); ctx.stroke();
    });
    ctx.restore();
    // The fire and its smoke, off to one side so a unit or building on the
    // tile doesn't hide it.
    var fx = centred ? cx : cx + s * 0.38, fy = centred ? cy + s * 0.3 : cy + s * 0.48,
        f = centred ? s * 0.42 : s * 0.24;
    var glow = ctx.createRadialGradient(fx, fy - f * 0.5, 0, fx, fy - f * 0.5, f * 1.6);
    glow.addColorStop(0, "rgba(255,120,40,.45)"); glow.addColorStop(1, "rgba(255,120,40,0)");
    ctx.save(); hexPath(ctx, cx, cy, s - 0.6); ctx.clip();               // the glow stays on its tile
    ctx.fillStyle = glow;
    ctx.beginPath(); ctx.arc(fx, fy - f * 0.5, f * 1.6, 0, 6.283); ctx.fill();
    ctx.restore();
    [[0.10, -1.6, 0.46, .62], [-0.22, -2.35, 0.40, .52], [0.18, -3.05, 0.34, .42], [-0.05, -3.65, 0.27, .32]].forEach(function (q) {
      ctx.fillStyle = "rgba(92,86,84," + q[3] + ")";
      ctx.beginPath(); ctx.arc(fx + q[0] * f, fy + q[1] * f, q[2] * f, 0, 6.283); ctx.fill();
    });
    function flame(w, ht, fill) {
      ctx.beginPath();
      ctx.moveTo(fx - f * w, fy);
      ctx.quadraticCurveTo(fx - f * w * 1.2, fy - f * ht * 0.6, fx - f * w * 0.25, fy - f * ht * 0.8);
      ctx.quadraticCurveTo(fx - f * 0.05, fy - f * ht * 0.9, fx, fy - f * ht);
      ctx.quadraticCurveTo(fx + f * w * 0.4, fy - f * ht * 0.7, fx + f * w * 0.55, fy - f * ht * 0.85);
      ctx.quadraticCurveTo(fx + f * w * 1.2, fy - f * ht * 0.5, fx + f * w, fy);
      ctx.closePath(); ctx.fillStyle = fill; ctx.fill();
    }
    flame(0.70, 1.55, "#e8461c");
    flame(0.50, 1.20, "#ff8a2a");
    flame(0.26, 0.75, "#ffe07a");
    ctx.fillStyle = "#ffd36a";                                              // sparks
    [[-0.5, -1.9], [0.45, -2.1], [0.1, -2.6]].forEach(function (k) {
      ctx.beginPath(); ctx.arc(fx + k[0] * f, fy + k[1] * f, Math.max(0.6, f * 0.06), 0, 6.283); ctx.fill();
    });
    ctx.restore();
  }

  // The pillage popup's picture: the pillaged tile, big.
  function drawPillageArt(ctx, cx, cy, s) {
    ctx.save();
    var glow = ctx.createRadialGradient(cx, cy, s * 0.1, cx, cy, s * 1.3);
    glow.addColorStop(0, "rgba(255,120,40,.35)"); glow.addColorStop(1, "rgba(255,120,40,0)");
    ctx.fillStyle = glow; ctx.fillRect(cx - s * 1.6, cy - s * 1.3, s * 3.2, s * 2.6);
    hexPath(ctx, cx, cy, s);
    ctx.fillStyle = "#5b6b3a"; ctx.fill();
    ctx.strokeStyle = "rgba(255,130,60,.8)"; ctx.lineWidth = 2; ctx.stroke();
    drawPillaged(ctx, cx, cy, s, "popup", true);
    ctx.restore();
  }

  // Volcanic soil: a few dark flecks, so the rich ground round a volcano shows.
  function drawSoil(ctx, cx, cy, s, key) {
    var h = 7;
    for (var i = 0; i < key.length; i++) h = (h * 37 + key.charCodeAt(i)) | 0;
    function rnd() { h = (h * 1103515245 + 12345) | 0; return ((h >>> 8) & 0xffff) / 65536; }
    ctx.save();
    ctx.fillStyle = "rgba(60,30,24,.45)";
    for (var j = 0; j < 6; j++) {
      ctx.beginPath(); ctx.arc(cx + (rnd() - 0.5) * s * 1.1, cy + (rnd() - 0.5) * s, Math.max(0.8, s * 0.035), 0, 6.283); ctx.fill();
    }
    ctx.restore();
  }

  // Ash falling on the ring two tiles out (0.48+), the day of an eruption: a
  // grey veil with a drifting band and flakes. It clears by itself the next day.
  function drawAshfall(ctx, cx, cy, s, key, detail) {
    ctx.save();
    hexPath(ctx, cx, cy, s - 0.6);
    ctx.fillStyle = "rgba(128,128,134,.55)"; ctx.fill();
    if (detail) {
      ctx.clip();
      var h = 5;
      for (var i = 0; i < key.length; i++) h = (h * 41 + key.charCodeAt(i)) | 0;
      function rnd() { h = (h * 1103515245 + 12345) | 0; return ((h >>> 8) & 0xffff) / 65536; }
      // A soft darker band of ash cloud across the tile.
      ctx.fillStyle = "rgba(70,70,76,.30)";
      ctx.beginPath();
      ctx.ellipse(cx + (rnd() - 0.5) * s * 0.3, cy - s * 0.25, s * 0.9, s * 0.22, -0.2, 0, 6.283);
      ctx.fill();
      // Flakes: soft round ones, a few caught drifting sideways.
      ctx.fillStyle = "rgba(232,232,236,.85)";
      for (var f = 0; f < 10; f++) {
        ctx.beginPath();
        ctx.arc(cx + (rnd() - 0.5) * s * 1.5, cy + (rnd() - 0.45) * s * 1.4,
                Math.max(0.8, s * (0.022 + rnd() * 0.022)), 0, 6.283);
        ctx.fill();
      }
      ctx.strokeStyle = "rgba(232,232,236,.6)"; ctx.lineCap = "round";
      ctx.lineWidth = Math.max(0.8, s * 0.03);
      for (var d = 0; d < 3; d++) {
        var x = cx + (rnd() - 0.5) * s * 1.3, y = cy + (rnd() - 0.4) * s * 1.2, l = s * 0.07;
        ctx.beginPath(); ctx.moveTo(x, y); ctx.quadraticCurveTo(x + l, y + l * 0.2, x + l * 1.4, y + l * 0.9); ctx.stroke();
      }
    }
    ctx.restore();
  }

  // Ash that has settled (0.48+): grey flecks, like the soil beside a volcano.
  function drawAshSoil(ctx, cx, cy, s, key) {
    var h = 13;
    for (var i = 0; i < key.length; i++) h = (h * 43 + key.charCodeAt(i)) | 0;
    function rnd() { h = (h * 1103515245 + 12345) | 0; return ((h >>> 8) & 0xffff) / 65536; }
    ctx.save();
    ctx.fillStyle = "rgba(70,70,78,.42)";
    for (var j = 0; j < 7; j++) {
      ctx.beginPath(); ctx.arc(cx + (rnd() - 0.5) * s * 1.1, cy + (rnd() - 0.5) * s, Math.max(0.8, s * 0.032), 0, 6.283); ctx.fill();
    }
    ctx.fillStyle = "rgba(215,215,222,.45)";
    for (var j2 = 0; j2 < 4; j2++) {
      ctx.beginPath(); ctx.arc(cx + (rnd() - 0.5) * s * 1.1, cy + (rnd() - 0.5) * s, Math.max(0.7, s * 0.025), 0, 6.283); ctx.fill();
    }
    ctx.restore();
  }

  function drawStumps(ctx, cx, cy, s) {
    ctx.save();
    [[-0.30, 0.02], [0.28, 0.16], [-0.04, 0.36]].forEach(function (p) {
      var x = cx + p[0] * s, y = cy + p[1] * s, w = s * 0.11;
      ctx.fillStyle = "#7a5230";
      ctx.fillRect(x - w, y - w * 0.4, w * 2, w * 1.1);
      ctx.fillStyle = "#d8b27a";
      ctx.beginPath(); ctx.ellipse(x, y - w * 0.4, w, w * 0.45, 0, 0, 6.283); ctx.fill();
    });
    ctx.restore();
  }

  // Rivers are drawn from where the water comes in to where it goes, so the
  // pieces on neighbouring tiles meet at the shared edge and read as one river.
  // `flow` (from mapgen) lists the tiles each river tile drains into.
  var riverCache = { map: null, inflow: null, outflow: null };
  function riverLinks() {
    if (S.map.rivers) return { inflow: {}, outflow: {}, sides: S.map.rivers };      // between tiles (0.57+ maps)
    if (riverCache.map !== S.map) {
      var tiles = S.map.tiles, out = {};
      for (var rk in tiles) {
        if (!tiles[rk].river) continue;
        // Water leaves toward another river tile or the sea; where a river dries
        // up on land it just ends in its tile.
        out[rk] = (tiles[rk].flow || []).filter(function (to) {
          var n = tiles[to];
          return n && (n.river || n.terrain === "coast" || n.terrain === "ocean");
        });
      }
      // Rivers that cross each other's paths leave shortcuts: a link straight
      // to a tile the water already reaches through a neighbour, or the same
      // pair linked both ways. Drawn, they look like tangles and odd side
      // streams, so they're left out. Every river tile stays connected.
      var clean = {};
      Object.keys(out).forEach(function (u) {
        clean[u] = out[u].filter(function (w) {
          return !out[u].some(function (v) { return v !== w && (out[v] || []).indexOf(w) !== -1; });
        });
      });
      Object.keys(clean).forEach(function (u) {
        clean[u] = clean[u].filter(function (w) {
          return !(u > w && (clean[w] || []).indexOf(u) !== -1);
        });
      });
      // A river that wanders out of a dip can run in a ring around a tile. Any
      // link that would close a loop is left out, so each river system draws
      // as a branching tree.
      var root = {};
      function find(x) {
        while (root[x] && root[x] !== x) { root[x] = root[root[x]] || root[x]; x = root[x]; }
        return x;
      }
      Object.keys(clean).sort().forEach(function (u) {
        clean[u] = clean[u].filter(function (w) {
          if (!tiles[w].river) return true;      // rivers meeting the sea don't form a loop
          var a = find(u), b = find(w);
          if (a === b) return false;
          root[a] = b;
          return true;
        });
      });
      var inflow = {};
      Object.keys(clean).forEach(function (u) {
        clean[u].forEach(function (w) { (inflow[w] = inflow[w] || []).push(u); });
      });
      riverCache = { map: S.map, inflow: inflow, outflow: clean };
    }
    return riverCache;
  }

  function riverEdge(cx, cy, k) {
    // The midpoint between two neighbouring hex centres lies on their shared edge.
    var n = S.map.tiles[k];
    if (!n) return null;
    var nc = hexNear(n, cx);
    if (Math.abs(nc.x - cx) > 3 * HEX) return null;        // the far side of a looping map
    return { x: (cx + nc.x) / 2, y: (cy + nc.y) / 2 };
  }

  // The six axial neighbours of a "q,r" key, matching mapgen.neighbors.
  function neighborKeys(k) {
    var p = k.split(","), q = +p[0], r = +p[1];
    if (q >= 500) {
      // A looping map: q carries its width, and the east side joins the west (mapgen.on_map).
      return [[1, 0], [1, -1], [0, -1], [-1, 0], [-1, 1], [0, 1]].map(function (d) {
        var rr = r + d[1], w = Math.round(q / 1000), half = (rr - (rr & 1)) / 2, col = ((q + d[0] - w * 1000 + half) % w + w) % w;
        return (w * 1000 + col - half) + "," + rr;
      });
    }
    return [(q + 1) + "," + r, (q + 1) + "," + (r - 1), q + "," + (r - 1),
            (q - 1) + "," + r, (q - 1) + "," + (r + 1), q + "," + (r + 1)];
  }

  // How many tiles from a to b ({q, r} each), the short way round on a looping map.
  function tilesApart(a, b) {
    function d(q) { return (Math.abs(q) + Math.abs(a.r - b.r) + Math.abs(q + a.r - b.r)) / 2; }
    var q = a.q - b.q, w = a.q >= 500 ? Math.round(a.q / 1000) : 0;
    return w ? Math.min(d(q), d(q - w), d(q + w)) : d(q);
  }

  // Roads join up like rivers: an arm from the tile centre out to each shared
  // edge, so a track runs continuously across tiles instead of appearing as
  // loose dots. A lone road tile keeps a small hub so it still reads as one.
  function atSeaTile(t) { return !!t && (t.terrain === "coast" || t.terrain === "ocean"); }
  // A trade route over water: a dashed lane instead of a track.
  function drawLane(ctx, key, cx, cy, s, roads) {
    var ends = neighborKeys(key).filter(function (nk) { return roads[nk]; })
      .map(function (nk) { return riverEdge(cx, cy, nk); }).filter(Boolean);
    ctx.save();
    ctx.lineCap = "round";
    ctx.strokeStyle = "rgba(255,255,255,.8)";
    ctx.lineWidth = Math.max(1.2, s * 0.07);
    ctx.setLineDash([s * 0.13, s * 0.17]);
    ctx.beginPath();
    if (ends.length === 2) { ctx.moveTo(ends[0].x, ends[0].y); ctx.quadraticCurveTo(cx, cy, ends[1].x, ends[1].y); }
    else ends.forEach(function (e) { ctx.moveTo(cx, cy); ctx.lineTo(e.x, e.y); });
    if (!ends.length) { ctx.moveTo(cx - s * 0.2, cy); ctx.lineTo(cx + s * 0.2, cy); }
    ctx.stroke();
    ctx.restore();
  }

  function drawRoad(ctx, key, cx, cy, s, roads) {
    if (atSeaTile(S.map.tiles[key])) { drawLane(ctx, key, cx, cy, s, roads); return; }
    var arms = [];
    neighborKeys(key).forEach(function (nk) {
      if (!roads[nk]) return;
      var e = riverEdge(cx, cy, nk);
      if (e) arms.push({ x: e.x, y: e.y, a: Math.atan2(e.y - cy, e.x - cx) });
    });

    // Join the two most OPPOSITE arms into one through-curve, then repeat, and
    // run anything left over into the middle as a spur. Pairing them in
    // neighbour order instead made a road double back on itself: two arms 60
    // degrees apart became a wide hairpin, and a third arm hung off separately.
    var left = arms.slice(), pairs = [], spurs = [];
    while (left.length >= 2) {
      var bi = 0, bj = 1, widest = -1;
      for (var i = 0; i < left.length; i++) {
        for (var j = i + 1; j < left.length; j++) {
          var d = Math.abs(left[i].a - left[j].a);
          if (d > Math.PI) d = 2 * Math.PI - d;
          if (d > widest) { widest = d; bi = i; bj = j; }
        }
      }
      pairs.push([left[bi], left[bj]]);
      left.splice(bj, 1);
      left.splice(bi, 1);
    }
    spurs = left;

    var w = Math.max(1.4, s * 0.12);
    ctx.save();
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    // A dark casing under a lighter track, the way rivers are drawn.
    [["rgba(38,26,12,.5)", w * 1.9], ["rgba(226,201,150,.9)", w]].forEach(function (pass) {
      ctx.strokeStyle = pass[0];
      ctx.lineWidth = pass[1];
      ctx.beginPath();
      if (!arms.length) {
        ctx.moveTo(cx - s * 0.12, cy);
        ctx.lineTo(cx + s * 0.12, cy);
      }
      // Control point at the tile centre: opposite arms come out straight, a
      // turn bends once, and nothing ever loops back on itself.
      pairs.forEach(function (p) {
        ctx.moveTo(p[0].x, p[0].y);
        ctx.quadraticCurveTo(cx, cy, p[1].x, p[1].y);
      });
      // A spur has to end ON the through-curve, not at the tile centre: a
      // quadratic with its control at the centre passes through
      // (A + 2C + B) / 4, so aiming at the centre left a visible gap and the
      // junction read as two roads that miss each other.
      spurs.forEach(function (e) {
        var j = pairs.length
          ? { x: (pairs[0][0].x + 2 * cx + pairs[0][1].x) / 4,
              y: (pairs[0][0].y + 2 * cy + pairs[0][1].y) / 4 }
          : { x: cx, y: cy };
        ctx.moveTo(e.x, e.y);
        ctx.quadraticCurveTo((e.x + j.x) / 2, (e.y + j.y) / 2, j.x, j.y);
      });
      ctx.stroke();
    });
    ctx.restore();
  }

  // The Great Wall: from the tile's middle to each neighbour the wall goes on to, or a
  // city it ends at, with a tower where it stands.
  function drawWall(ctx, key, cx, cy, s, walls, cities) {
    var ends = neighborKeys(key).filter(function (nk) { return walls[nk] || cities[nk]; })
      .map(function (nk) { return riverEdge(cx, cy, nk); }).filter(Boolean);
    ctx.save();
    [["#4a443c", s * 0.24, []], ["#c9c0ae", s * 0.17, []], ["#8b8273", s * 0.17, [s * 0.06, s * 0.09]]].forEach(function (p) {
      ctx.strokeStyle = p[0]; ctx.lineWidth = p[1]; ctx.setLineDash(p[2]);
      ctx.beginPath();
      ends.forEach(function (e) { ctx.moveTo(cx, cy); ctx.lineTo(e.x, e.y); });
      ctx.stroke();
    });
    ctx.setLineDash([]);
    ctx.fillStyle = "#c9c0ae"; ctx.strokeStyle = "#4a443c"; ctx.lineWidth = Math.max(1, s * 0.04);
    ctx.fillRect(cx - s * 0.17, cy - s * 0.2, s * 0.34, s * 0.34); ctx.strokeRect(cx - s * 0.17, cy - s * 0.2, s * 0.34, s * 0.34);
    ctx.restore();
  }

  function drawRiver(ctx, t, k, cx, cy, s) {
    var links = riverLinks();
    var ins = (links.inflow[k] || []).map(function (from) { return riverEdge(cx, cy, from); })
      .filter(Boolean);
    var outs = (links.outflow[k] || []).map(function (to) { return riverEdge(cx, cy, to); })
      .filter(Boolean);
    // Every piece meets at the centre, heading the same way there: the way the
    // water flows through this tile, from where it comes in to where it goes.
    // So a fork reads as one river splitting in two and a confluence as two
    // joining, rather than a stream with a stub off its side. Each piece leaves
    // or reaches its edge square to it, so it lines up with the next tile's.
    function mean(ps) {
      return ps.reduce(function (m, p) { return { x: m.x + p.x / ps.length, y: m.y + p.y / ps.length }; },
                       { x: 0, y: 0 });
    }
    var from = ins.length ? mean(ins) : { x: cx, y: cy };
    var to = outs.length ? mean(outs) : { x: cx, y: cy };
    var dx = to.x - from.x, dy = to.y - from.y, len = Math.sqrt(dx * dx + dy * dy);
    if (len < 0.01) { dx = 1; dy = 0; len = 1; }
    var d = { x: dx / len, y: dy / len }, r = s * 0.32, k = 0.45;
    var arms = [];
    ins.forEach(function (e) {
      arms.push([e, { x: e.x + (cx - e.x) * k, y: e.y + (cy - e.y) * k },
                 { x: cx - d.x * r, y: cy - d.y * r }, { x: cx, y: cy }]);
    });
    outs.forEach(function (e) {
      arms.push([{ x: cx, y: cy }, { x: cx + d.x * r, y: cy + d.y * r },
                 { x: e.x + (cx - e.x) * k, y: e.y + (cy - e.y) * k }, e]);
    });
    var w = Math.max(1.6, s * 0.105);
    ctx.save();
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    [["rgba(12,40,64,.55)", w * 1.9], ["rgba(96,196,255,.95)", w]].forEach(function (pass) {
      ctx.strokeStyle = pass[0];
      ctx.lineWidth = pass[1];
      ctx.beginPath();
      if (!arms.length) {
        // No flow recorded: a short wave, as rivers were drawn before.
        for (var i = -1; i <= 1; i += 0.25) {
          var wx = cx + i * s * 0.40, wy = cy + Math.sin(i * 4.2) * s * 0.065;
          i === -1 ? ctx.moveTo(wx, wy) : ctx.lineTo(wx, wy);
        }
      }
      arms.forEach(function (a) {
        ctx.moveTo(a[0].x, a[0].y);
        ctx.bezierCurveTo(a[1].x, a[1].y, a[2].x, a[2].y, a[3].x, a[3].y);
      });
      ctx.stroke();
    });
    if (!ins.length && outs.length) {
      // A spring where the river rises.
      ctx.fillStyle = "rgba(150,220,255,.95)";
      ctx.beginPath(); ctx.arc(cx, cy, w * 1.1, 0, 6.283); ctx.fill();
    }
    ctx.restore();
  }

  // 0.57+ maps: rivers run along the sides of tiles, wider the more water has joined.
  function drawSideRivers(ctx, s, shown) {
    var at = {};
    S.map.rivers.forEach(function (r) {
      var a = S.map.tiles[r[0]], b = S.map.tiles[r[1]];
      if (!a || !b || !(shown(r[0]) || shown(r[1]))) return;
      var p = hexAt(a), n = hexNear(b, p.x), mx = (p.x + n.x) / 2, my = (p.y + n.y) / 2;
      // A side is as long as a tile's radius, square to the line between the two centres.
      var ux = -(n.y - p.y) / Math.sqrt(3) / 2, uy = (n.x - p.x) / Math.sqrt(3) / 2;
      var e = { x: mx, y: my, f: r[2], w: s * (0.075 + 0.1 * Math.min(1, Math.sqrt((r[2] - 1) / 22))) };
      [[mx + ux, my + uy], [mx - ux, my - uy]].forEach(function (c) {
        var k = Math.round(c[0] / s * 8) + "," + Math.round(c[1] / s * 8);
        (at[k] = at[k] || { x: c[0], y: c[1], e: [] }).e.push(e);
      });
    });
    ctx.save();
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    [["rgba(12,40,64,.55)", 1.8], ["rgba(96,196,255,.95)", 1]].forEach(function (pass) {
      ctx.strokeStyle = pass[0];
      for (var k in at) {
        var c = at[k], es = c.e.sort(function (x, y) { return y.f - x.f; }), out = es[0];
        (es.length > 1 ? es.slice(1) : [null]).forEach(function (e) {
          ctx.beginPath(); ctx.lineWidth = Math.max(1.4, (e || out).w) * pass[1];
          ctx.moveTo((e || c).x, (e || c).y);
          if (e) ctx.quadraticCurveTo(c.x, c.y, out.x, out.y); else ctx.lineTo(out.x, out.y);
          ctx.stroke();
        });
      }
    });
    ctx.restore();
  }

  // "hills (river)": earns what river tiles earn. "hills (by a river)": water on one side only.
  function riverTile(t) { return !!t.river && !(t.river_sides < (S.rules.riverTileSides || 2)); }
  function terrainName(t) {
    return X(t.volcano ? "volcano" : t.terrain) + (t.river ? " | " + T(riverTile(t) ? "map.river" : "map.by_river") : "") + (t.floodplain ? " \u00b7 " + T("map.floodplain") : "");
  }

  var RESOURCE_STYLE = {
    wheat: "#f3d24a", cattle: "#d08a5c", stone: "#c6cbd1",
    iron: "#9fb0c4", gems: "#d17ae8", fish: "#59d3e8", reeds: "#9edb82",
    dates: "#e8873c", furs: "#e2a06a", sheep: "#f3efe4", horses: "#d9b382", pearls: "#f4d3e0", oasis: "#6fd08c", foxglove: "#f28fd4"
  };

  function drawResource(ctx, name, cx, cy, s) {
    var col = RESOURCE_STYLE[name] || "#ffe9a8";
    var x = cx + s * 0.44, y = cy - s * 0.44, r = Math.max(3.2, s * 0.15);
    ctx.save();
    ctx.beginPath(); ctx.arc(x, y, r + 1.8, 0, 6.283);
    ctx.fillStyle = "rgba(8,12,18,.85)"; ctx.fill();
    ctx.fillStyle = col; ctx.strokeStyle = col;
    function shape(pts) {        // points in units of r around the badge's middle
      ctx.beginPath();
      pts.forEach(function (p, i) { if (i) ctx.lineTo(x + p[0] * r, y + p[1] * r); else ctx.moveTo(x + p[0] * r, y + p[1] * r); });
      ctx.closePath(); ctx.fill();
    }
    function dark() { ctx.fillStyle = ctx.strokeStyle = "rgba(8,12,18,.8)"; }
    if (name === "gems") {
      shape([[-0.6, -0.75], [0.6, -0.75], [1, -0.2], [0, 1], [-1, -0.2]]);
      dark(); ctx.lineWidth = r * 0.14;
      ctx.beginPath(); ctx.moveTo(x - r, y - r * 0.2); ctx.lineTo(x + r, y - r * 0.2);
      ctx.moveTo(x - r * 0.35, y - r * 0.2); ctx.lineTo(x, y + r); ctx.lineTo(x + r * 0.35, y - r * 0.2); ctx.stroke();
    } else if (name === "foxglove") {          // a sprig: three bells on a green stem
      ctx.save();ctx.translate(x - r * .04, y); ctx.scale(r * 1.06, r * 1.06);var P="#f28fd4";ctx.strokeStyle="#7fd069";ctx.lineCap="round";ctx.lineWidth=.2;ctx.beginPath();ctx.moveTo(-.5,1.0);ctx.bezierCurveTo(-.74,.1,-.56,-.72,.1,-.98);ctx.stroke();
 [[-.46,.0,-.62,.8],[-.24,-.56,-.5,.68],[.12,-.92,-.4,.5]].forEach(function(q){ctx.save();ctx.translate(q[0],q[1]);ctx.rotate(q[2]-.2);ctx.scale(q[3],q[3]);ctx.beginPath();ctx.moveTo(-.26,.02);ctx.bezierCurveTo(-.36,.45,-.34,.75,-.54,1.12);ctx.quadraticCurveTo(-.27,1.34,0,1.18);ctx.quadraticCurveTo(.27,1.34,.54,1.12);ctx.bezierCurveTo(.34,.75,.36,.45,.26,.02);ctx.quadraticCurveTo(0,-.2,-.26,.02);ctx.fillStyle=P;ctx.fill();ctx.lineWidth=.12;ctx.strokeStyle="rgba(8,12,18,.9)";ctx.stroke();ctx.restore()});ctx.restore()
    } else if (name === "iron") {              // two bars
      shape([[-0.45, -0.7], [0.45, -0.7], [0.7, -0.05], [-0.7, -0.05]]);
      shape([[-0.75, 0.1], [0.75, 0.1], [1, 0.75], [-1, 0.75]]);
    } else if (name === "stone") {             // three blocks
      ctx.fillRect(x - r * 0.46, y - r * 0.75, r * 0.92, r * 0.68);
      ctx.fillRect(x - r * 0.97, y + r * 0.05, r * 0.92, r * 0.7);
      ctx.fillRect(x + r * 0.05, y + r * 0.05, r * 0.92, r * 0.7);
    } else if (name === "wheat") {             // an ear
      ctx.lineWidth = Math.max(0.8, r * 0.18);
      ctx.beginPath(); ctx.moveTo(x, y + r); ctx.lineTo(x, y - r * 0.5); ctx.stroke();
      [[0, -0.75, 0], [-0.4, -0.35, -0.6], [0.4, -0.35, 0.6], [-0.4, 0.2, -0.6], [0.4, 0.2, 0.6]].forEach(function (p) {
        ctx.beginPath(); ctx.ellipse(x + p[0] * r, y + p[1] * r, r * 0.22, r * 0.38, p[2], 0, 6.283); ctx.fill();
      });
    } else if (name === "fish") {
      ctx.beginPath(); ctx.ellipse(x - r * 0.2, y, r * 0.78, r * 0.48, 0, 0, 6.283); ctx.fill();
      shape([[0.35, 0], [1, -0.55], [0.85, 0], [1, 0.55]]);
      dark(); ctx.beginPath(); ctx.arc(x - r * 0.55, y - r * 0.1, r * 0.12, 0, 6.283); ctx.fill();
    } else if (name === "cattle") {            // a head with horns
      shape([[-0.5, -0.4], [0.5, -0.4], [0.36, 0.7], [0.15, 0.95], [-0.15, 0.95], [-0.36, 0.7]]);
      shape([[-0.45, -0.35], [-1, -0.2], [-0.5, 0.05]]); shape([[0.45, -0.35], [1, -0.2], [0.5, 0.05]]);
      ctx.strokeStyle = "#f1e6d2"; ctx.lineWidth = Math.max(0.8, r * 0.2);
      [-1, 1].forEach(function (d) {
        ctx.beginPath(); ctx.moveTo(x + d * r * 0.35, y - r * 0.42);
        ctx.quadraticCurveTo(x + d * r * 0.85, y - r * 0.45, x + d * r * 0.75, y - r * 0.98); ctx.stroke();
      });
    } else if (name === "dates") {             // a hanging bunch under two leaves
      ctx.lineWidth = r * 0.16;
      ctx.beginPath(); ctx.moveTo(x, y - r); ctx.lineTo(x, y - r * 0.3); ctx.stroke();
      [[-0.62, -0.2, 0.5], [0.62, -0.2, -0.5], [0, -0.28, 0], [-0.36, 0.33, 0.25], [0.36, 0.33, -0.25], [0, 0.8, 0]].forEach(function (p) {
        ctx.beginPath(); ctx.ellipse(x + p[0] * r, y + p[1] * r, r * 0.23, r * 0.34, p[2], 0, 6.283); ctx.fill();
      });
      ctx.fillStyle = "#7cc96b";
      [-1, 1].forEach(function (d) { ctx.beginPath(); ctx.ellipse(x + d * r * 0.42, y - r * 0.86, r * 0.46, r * 0.16, d * 0.3, 0, 6.283); ctx.fill(); });
    } else if (name === "furs") {              // a stretched pelt
      shape([[0, -1], [0.26, -0.72], [0.9, -0.85], [0.62, -0.25], [0.5, 0.1], [0.85, 0.75], [0.3, 0.6], [0, 1], [-0.3, 0.6], [-0.85, 0.75], [-0.5, 0.1], [-0.62, -0.25], [-0.9, -0.85], [-0.26, -0.72]]);
      dark(); ctx.lineWidth = r * 0.13; ctx.beginPath(); ctx.moveTo(x, y - r * 0.5); ctx.lineTo(x, y + r * 0.45); ctx.stroke();
    } else if (name === "sheep") {             // a dark face in a woolly head
      [[0, -0.55, 0.44], [-0.5, -0.35, 0.4], [0.5, -0.35, 0.4], [-0.62, 0.1, 0.34], [0.62, 0.1, 0.34], [0, -0.1, 0.5]].forEach(function (p) {
        ctx.beginPath(); ctx.arc(x + p[0] * r, y + p[1] * r, p[2] * r, 0, 6.283); ctx.fill();
      });
      ctx.fillStyle = "#4a3f3b"; ctx.beginPath(); ctx.ellipse(x, y + r * 0.34, r * 0.36, r * 0.62, 0, 0, 6.283); ctx.fill();
      [-1, 1].forEach(function (d) { ctx.beginPath(); ctx.ellipse(x + d * r * 0.52, y + r * 0.12, r * 0.24, r * 0.13, d * 0.4, 0, 6.283); ctx.fill(); });
      ctx.fillStyle = col; [-1, 1].forEach(function (d) { ctx.beginPath(); ctx.arc(x + d * r * 0.15, y + r * 0.22, r * 0.08, 0, 6.283); ctx.fill(); });
    } else if (name === "horses") {            // a horse's head and neck
      shape([[-0.12, -0.98], [0.04, -0.72], [0.36, -0.52], [0.86, 0.08], [0.72, 0.36], [0.44, 0.34], [0.12, 0.08], [0.02, 0.3], [0.26, 0.98], [-0.8, 0.98], [-0.72, 0.2], [-0.46, -0.45]]);
      dark(); ctx.beginPath(); ctx.arc(x + r * 0.2, y - r * 0.3, r * 0.1, 0, 6.283); ctx.fill();
      ctx.lineWidth = r * 0.14; ctx.beginPath(); ctx.moveTo(x - r * 0.12, y - r * 0.62); ctx.quadraticCurveTo(x - r * 0.52, y - r * 0.1, x - r * 0.5, y + r * 0.7); ctx.stroke();
    } else if (name === "pearls") {            // a pearl in an open shell
      ctx.beginPath(); ctx.moveTo(x - r * 0.95, y + r * 0.2);
      for (var pi = 0; pi < 5; pi++) {
        var pa = Math.PI + (pi + 1) * Math.PI / 5, pm = pa - Math.PI / 10;
        ctx.quadraticCurveTo(x + Math.cos(pm) * r * 1.22, y + r * 0.2 + Math.sin(pm) * r * 1.3, x + Math.cos(pa) * r * 0.95, y + r * 0.2 + Math.sin(pa) * r);
      }
      ctx.closePath(); ctx.fill();
      ctx.beginPath(); ctx.moveTo(x - r * 0.95, y + r * 0.36); ctx.quadraticCurveTo(x, y + r * 1.35, x + r * 0.95, y + r * 0.36); ctx.closePath(); ctx.fill();
      dark(); ctx.beginPath(); ctx.arc(x, y + r * 0.22, r * 0.46, 0, 6.283); ctx.fill();
      ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(x, y + r * 0.22, r * 0.34, 0, 6.283); ctx.fill();
    } else if (name === "oasis") {             // a palm over water
      ctx.lineWidth = Math.max(0.9, r * 0.2);
      ctx.beginPath(); ctx.moveTo(x - r * 0.12, y + r * 0.5); ctx.quadraticCurveTo(x - r * 0.1, y - r * 0.1, x + r * 0.08, y - r * 0.5); ctx.stroke();
      [[-1, -0.05], [-0.72, -0.85], [0.75, -0.95], [1, -0.15]].forEach(function (p) {
        ctx.beginPath(); ctx.moveTo(x + r * 0.08, y - r * 0.52); ctx.quadraticCurveTo(x + p[0] * r * 0.5, y + (p[1] - 0.35) * r * 0.9, x + p[0] * r * 0.92, y + p[1] * r);
        ctx.quadraticCurveTo(x + p[0] * r * 0.4, y + (p[1] - 0.02) * r * 0.55, x + r * 0.08, y - r * 0.52); ctx.fill();
      });
      ctx.fillStyle = "#59d3e8"; ctx.beginPath(); ctx.ellipse(x, y + r * 0.7, r * 0.85, r * 0.24, 0, 0, 6.283); ctx.fill();
    } else if (name === "reeds") {             // two cattails
      ctx.lineWidth = Math.max(0.8, r * 0.16);
      [[-0.32, -0.55], [0.36, -0.2]].forEach(function (p) {
        ctx.beginPath(); ctx.moveTo(x + p[0] * r, y + r); ctx.lineTo(x + p[0] * r, y + (p[1] - 0.45) * r); ctx.stroke();
        ctx.beginPath(); ctx.ellipse(x + p[0] * r, y + p[1] * r + r * 0.1, r * 0.2, r * 0.42, 0, 0, 6.283); ctx.fill();
      });
    } else {
      ctx.beginPath(); ctx.arc(x, y, r * 0.9, 0, 6.283); ctx.fill();
    }
    ctx.restore();
  }

  // -- natural wonder art --------------------------------------------------------
  // Each natural wonder has its own picture, drawn once over all the tiles it
  // covers that you've seen. `k` is about half the picture's height in pixels.
  function artPoly(ctx, x, y, k, pts) {
    ctx.beginPath();
    pts.forEach(function (p, i) {
      if (i) ctx.lineTo(x + p[0] * k, y + p[1] * k); else ctx.moveTo(x + p[0] * k, y + p[1] * k);
    });
    ctx.closePath();
  }

  function artFill(ctx, color) { ctx.fillStyle = color; ctx.fill(); ctx.stroke(); }



  function artEllipse(ctx, x, y, rx, ry) {
    ctx.beginPath(); ctx.ellipse(x, y, rx, ry, 0, 0, 6.283);
  }

  function artPine(ctx, px, py, h) {
    ctx.fillStyle = "#5a3b1f";
    ctx.fillRect(px - h * 0.05, py - h * 0.14, h * 0.1, h * 0.14);
    [[0, 0.36, 0.42, "#1b5640"], [0.26, 0.3, 0.4, "#22684c"], [0.5, 0.22, 0.38, "#2f845f"]].forEach(function (t) {
      var b = py - h * 0.1 - h * t[0];
      ctx.beginPath();
      ctx.moveTo(px - h * t[1], b); ctx.lineTo(px, b - h * t[2]); ctx.lineTo(px + h * t[1], b); ctx.closePath();
      artFill(ctx, t[3]);
    });
  }


  // Shading and small details shared by the natural wonders below. Light
  // comes from the upper left, as for the wonders in structures.js.
  function artShade(ctx, color) { ctx.fillStyle = color; ctx.fill(); }
  function artP(ctx, x, y, k, pts, color) { artPoly(ctx, x, y, k, pts); artFill(ctx, color); }
  function artS(ctx, x, y, k, pts, color) { artPoly(ctx, x, y, k, pts); artShade(ctx, color); }
  function artShadow(ctx, x, y, rx, ry) {
    artEllipse(ctx, x, y, rx, ry); ctx.fillStyle = "rgba(0,0,0,.24)"; ctx.fill();
  }
  // A two-tone pine: each tier lit on the left and shaded on the right.
  function artPineLit(ctx, px, py, h) {
    ctx.fillStyle = "#5a3b1f";
    ctx.fillRect(px - h * 0.05, py - h * 0.16, h * 0.1, h * 0.16);
    ctx.strokeRect(px - h * 0.05, py - h * 0.16, h * 0.1, h * 0.16);
    [[0, 0.38, 0.44, "#2a7350", "#1b5640"], [0.27, 0.31, 0.4, "#33845c", "#22684c"],
     [0.52, 0.23, 0.38, "#3f9a69", "#2b7a54"]].forEach(function (t) {
      var b = py - h * 0.12 - h * t[0], top = b - h * t[2];
      ctx.beginPath(); ctx.moveTo(px - h * t[1], b); ctx.lineTo(px, top); ctx.lineTo(px + h * t[1], b); ctx.closePath();
      artFill(ctx, t[3]);
      ctx.beginPath(); ctx.moveTo(px, top); ctx.lineTo(px + h * t[1], b); ctx.lineTo(px, b); ctx.closePath();
      artShade(ctx, t[4]);
    });
  }
  function artPuff(ctx, x, y, r, fill) {         // a cloud of steam or spray, outlined
    ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283); ctx.fillStyle = fill; ctx.fill(); ctx.stroke();
  }

  // One picture per natural wonder, each drawn after the real place, to match
  // the models in wonders3d.js. The flat map, panels and pop-ups use these.
  var NATURAL_ART = {
    // The Matterhorn: a bent stone pyramid, lit on one face, over low foothills.
    mount_remembrance: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.95, k * 0.12);
      artP(ctx, x, y, k, [[-0.98, 0.62], [-0.66, 0.12], [-0.4, 0.3], [-0.2, 0.62]], "#8d8983");
      artP(ctx, x, y, k, [[0.3, 0.62], [0.62, 0.16], [0.78, 0.26], [0.98, 0.62]], "#77736f");
      artP(ctx, x, y, k, [[-0.62, 0.64], [-0.3, 0.02], [-0.1, -0.5], [0.06, -0.92], [0.2, -0.66], [0.3, -0.24], [0.66, 0.64]], "#a39d95");
      artS(ctx, x, y, k, [[0.06, -0.92], [0.2, -0.66], [0.3, -0.24], [0.66, 0.64], [0.1, 0.64], [0.02, -0.2]], "rgba(40,38,46,.42)");
      artP(ctx, x, y, k, [[0.06, -0.92], [-0.1, -0.5], [-0.22, -0.18], [-0.1, -0.26], [-0.04, -0.06], [0.03, -0.3], [0.1, -0.12],
                          [0.16, -0.38], [0.25, -0.44], [0.2, -0.66]], "#f3f6fb");
      artS(ctx, x, y, k, [[0.06, -0.92], [0.2, -0.66], [0.25, -0.44], [0.16, -0.38], [0.1, -0.12], [0.03, -0.3]], "rgba(110,130,165,.38)");
      artP(ctx, x, y, k, [[-0.34, 0.26], [-0.14, 0.18], [-0.02, 0.36], [-0.12, 0.62], [-0.3, 0.5]], "#e6edf5");      // glacier
      artPineLit(ctx, x - k * 0.7, y + k * 0.66, k * 0.32);
      artPineLit(ctx, x + k * 0.72, y + k * 0.67, k * 0.28);
    },
    // A geyser: a column of steam and water rising from a turquoise pool on
    // stepped mineral terraces.
    old_faithful: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.7, k * 0.1);
      artEllipse(ctx, x, y + k * 0.5, k * 0.72, k * 0.17); artFill(ctx, "#d6783c");          // the hot spring's rings
      artEllipse(ctx, x, y + k * 0.42, k * 0.56, k * 0.14); artFill(ctx, "#efc14e");
      artEllipse(ctx, x, y + k * 0.36, k * 0.38, k * 0.1); artFill(ctx, "#5fb0a0");
      artEllipse(ctx, x, y + k * 0.35, k * 0.22, k * 0.055); artFill(ctx, "#2f86c4");
      var g = ctx.createLinearGradient(x, y - k, x, y + k * 0.35);
      g.addColorStop(0, "#ffffff"); g.addColorStop(1, "rgba(180,232,250,.95)");
      ctx.beginPath();
      ctx.moveTo(x - k * 0.1, y + k * 0.34);
      ctx.quadraticCurveTo(x - k * 0.26, y - k * 0.2, x - k * 0.07, y - k * 0.7);
      ctx.lineTo(x + k * 0.07, y - k * 0.7);
      ctx.quadraticCurveTo(x + k * 0.26, y - k * 0.2, x + k * 0.1, y + k * 0.34);
      ctx.closePath(); ctx.fillStyle = g; ctx.fill(); ctx.stroke();
      ctx.save(); ctx.strokeStyle = "rgba(120,200,230,.7)";
      [-0.04, 0.04].forEach(function (d) {
        ctx.beginPath(); ctx.moveTo(x + d * k, y + k * 0.3); ctx.lineTo(x + d * 1.5 * k, y - k * 0.6); ctx.stroke();
      });
      ctx.restore();
      [[-0.24, -0.72, 0.17], [0.22, -0.78, 0.19], [0.0, -0.9, 0.21], [-0.38, -0.55, 0.11], [0.36, -0.6, 0.12]]
        .forEach(function (p) { artPuff(ctx, x + p[0] * k, y + p[1] * k, p[2] * k, "#f8fcff"); });
      ctx.fillStyle = "#bfefff";
      [[-0.45, -0.25, 0.045], [0.48, -0.32, 0.045], [0.4, 0.02, 0.035], [-0.38, 0.08, 0.035]].forEach(function (p) {
        ctx.beginPath(); ctx.arc(x + p[0] * k, y + p[1] * k, p[2] * k, 0, 6.283); ctx.fill();
      });
    },
    // Giant sequoias: red trunks far thicker than the pines at their feet.
    evergreen_grove: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.95, k * 0.12);
      artEllipse(ctx, x, y + k * 0.56, k * 0.92, k * 0.13); artFill(ctx, "#7a6a3e");
      [[-0.52, 0.5, 1.12, 0.09], [0.54, 0.52, 1.2, 0.1], [0.0, 0.6, 1.5, 0.13]].forEach(function (t) {
        var tx = x + t[0] * k, ty = y + t[1] * k, h = t[2] * k, w = t[3] * k;
        ctx.beginPath(); ctx.moveTo(tx - w * 1.5, ty); ctx.lineTo(tx - w * 0.8, ty - h * 0.14); ctx.lineTo(tx - w * 0.4, ty - h * 0.9);
        ctx.lineTo(tx + w * 0.4, ty - h * 0.9); ctx.lineTo(tx + w * 0.8, ty - h * 0.14); ctx.lineTo(tx + w * 1.5, ty); ctx.closePath();
        artFill(ctx, "#a85a38");
        ctx.beginPath(); ctx.moveTo(tx + w * 0.2, ty); ctx.lineTo(tx + w * 0.1, ty - h * 0.9); ctx.lineTo(tx + w * 0.4, ty - h * 0.9);
        ctx.lineTo(tx + w * 0.8, ty - h * 0.14); ctx.lineTo(tx + w * 1.5, ty); ctx.closePath(); artShade(ctx, "rgba(60,20,8,.3)");
        [[-0.09, 0.5, 0.12], [0.1, 0.56, 0.12], [-0.08, 0.68, 0.12], [0.08, 0.76, 0.11], [0, 0.9, 0.1], [0, 1.0, 0.065]].forEach(function (f, i) {
          artEllipse(ctx, tx + f[0] * h, ty - f[1] * h, f[2] * h * 1.15, f[2] * h * 0.72); artFill(ctx, i % 2 ? "#3f7f4a" : "#2f6a40");
        });
      });
      artPineLit(ctx, x - k * 0.24, y + k * 0.68, k * 0.34);
      artPineLit(ctx, x + k * 0.27, y + k * 0.69, k * 0.3);
      artPineLit(ctx, x - k * 0.8, y + k * 0.66, k * 0.3);
    },
    // Devils Tower: a flat-topped stump of rock columns on a wooded slope.
    lodestone_crag: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.98, k * 0.11);
      artP(ctx, x, y, k, [[-0.98, 0.62], [-0.5, 0.26], [0.5, 0.26], [0.98, 0.62]], "#8ea05a");
      artP(ctx, x, y, k, [[-0.6, 0.4], [-0.44, 0.14], [0.44, 0.14], [0.6, 0.4], [0.2, 0.46], [-0.3, 0.45]], "#a79b7f");
      artP(ctx, x, y, k, [[-0.46, 0.22], [-0.33, -0.3], [-0.28, -0.76], [-0.1, -0.82], [0.16, -0.8], [0.29, -0.74], [0.34, -0.3], [0.46, 0.22]], "#b8ad92");
      artS(ctx, x, y, k, [[0.08, -0.81], [0.16, -0.8], [0.29, -0.74], [0.34, -0.3], [0.46, 0.22], [0.14, 0.24]], "rgba(50,44,34,.32)");
      ctx.save(); ctx.strokeStyle = "rgba(60,52,38,.5)";
      [-0.72, -0.5, -0.28, -0.06, 0.16, 0.38, 0.6, 0.8].forEach(function (u) {
        ctx.beginPath(); ctx.moveTo(x + u * k * 0.28, y - k * 0.76); ctx.quadraticCurveTo(x + u * k * 0.31, y - k * 0.2, x + u * k * 0.46, y + k * 0.21); ctx.stroke();
      });
      ctx.restore();
      artP(ctx, x, y, k, [[-0.28, -0.76], [-0.1, -0.84], [0.16, -0.82], [0.29, -0.74], [0.08, -0.7], [-0.14, -0.7]], "#a9ac74");
      [[-0.78, 0.66, 0.34], [-0.5, 0.68, 0.3], [0.56, 0.68, 0.32], [0.82, 0.66, 0.28]].forEach(function (p) { artPineLit(ctx, x + p[0] * k, y + p[1] * k, p[2] * k); });
    },
    // The Great Barrier Reef from the air: pale reef and a sand cay in blue water.
    coral_reef: function (ctx, x, y, k) {
      artEllipse(ctx, x, y + k * 0.1, k * 0.98, k * 0.56); artFill(ctx, "#2f86b8");
      ctx.save(); artEllipse(ctx, x, y + k * 0.1, k * 0.98, k * 0.56); ctx.clip();
      [[[-0.9, 0.0], [-0.55, -0.26], [-0.1, -0.3], [0.2, -0.12], [0.02, 0.06], [-0.3, 0.02], [-0.6, 0.22]],
       [[0.12, 0.2], [0.4, -0.06], [0.82, -0.1], [0.94, 0.12], [0.6, 0.3], [0.34, 0.44]],
       [[-0.52, 0.4], [-0.14, 0.24], [0.12, 0.42], [-0.12, 0.6], [-0.42, 0.58]]].forEach(function (r) {
        artPoly(ctx, x, y, k, r); ctx.strokeStyle = "#8fe0dc"; ctx.lineWidth = Math.max(2, k * 0.14); ctx.stroke();
        ctx.fillStyle = "#6fcfc8"; ctx.fill();
      });
      [["#e58a72", -0.5, -0.1], ["#e8c56a", -0.22, -0.18], ["#d9737e", 0.0, -0.08], ["#e8c56a", 0.5, 0.08], ["#e58a72", 0.72, 0.06],
       ["#d9737e", 0.38, 0.26], ["#a88fc4", -0.7, 0.04], ["#e58a72", -0.2, 0.42], ["#e8c56a", -0.36, 0.48], ["#a88fc4", 0.58, 0.2]].forEach(function (c) {
        artEllipse(ctx, x + c[1] * k, y + c[2] * k, k * 0.075, k * 0.045); ctx.fillStyle = c[0]; ctx.fill();
      });
      ctx.restore();
      artEllipse(ctx, x - k * 0.34, y - k * 0.1, k * 0.2, k * 0.09); artFill(ctx, "#f2dfae");
      artEllipse(ctx, x - k * 0.34, y - k * 0.14, k * 0.1, k * 0.055); artFill(ctx, "#4f9450");
    },
    // Monument Valley: two buttes with their spires, and a third in front.
    skyreach_spire: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.95, k * 0.11);
      artEllipse(ctx, x, y + k * 0.54, k * 0.95, k * 0.15); artFill(ctx, "#cf7f4c");
      function butte(bx, by, w, h) {
        artP(ctx, x, y, k, [[bx - w * 1.75, by], [bx - w, by - h * 0.36], [bx + w, by - h * 0.36], [bx + w * 1.75, by]], "#b9613a");
        artP(ctx, x, y, k, [[bx - w, by - h * 0.34], [bx - w * 0.9, by - h * 0.72], [bx - w * 0.86, by - h], [bx + w * 0.84, by - h * 0.98],
                            [bx + w * 0.9, by - h * 0.7], [bx + w, by - h * 0.34]], "#d97c4c");
        artS(ctx, x, y, k, [[bx + w * 0.2, by - h * 0.99], [bx + w * 0.84, by - h * 0.98], [bx + w * 0.9, by - h * 0.7], [bx + w, by - h * 0.34],
                            [bx + w * 1.75, by], [bx + w * 0.3, by]], "rgba(90,30,14,.3)");
        ctx.save(); ctx.strokeStyle = "rgba(110,44,20,.5)";
        [0.52, 0.72, 0.86].forEach(function (u) { ctx.beginPath(); ctx.moveTo(x + (bx - w * 0.92) * k, y + (by - h * u) * k); ctx.lineTo(x + (bx + w * 0.9) * k, y + (by - h * u) * k); ctx.stroke(); });
        ctx.restore();
      }
      butte(-0.42, 0.46, 0.24, 1.2); butte(-0.08, 0.44, 0.045, 0.78);
      butte(0.5, 0.46, 0.2, 0.96); butte(0.22, 0.45, 0.04, 0.6);
      butte(0.12, 0.62, 0.11, 0.44);
    },
    // Torres del Paine: three granite towers over snow, with a lake below.
    aurora_fields: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.98, k * 0.1);
      [[-0.32, 0.13, -0.48], [0.36, 0.12, -0.4], [0.02, 0.15, -0.88]].forEach(function (t) {
        artP(ctx, x, y, k, [[t[0] - t[1] * 1.3, 0.3], [t[0] - t[1], t[2] + 0.36], [t[0] - t[1] * 0.3, t[2]], [t[0] + t[1] * 0.4, t[2] + 0.05],
                            [t[0] + t[1] * 1.05, t[2] + 0.4], [t[0] + t[1] * 1.3, 0.3]], "#c4ab92");
        artS(ctx, x, y, k, [[t[0] + t[1] * 0.1, t[2] + 0.02], [t[0] + t[1] * 0.4, t[2] + 0.05], [t[0] + t[1] * 1.05, t[2] + 0.4],
                            [t[0] + t[1] * 1.3, 0.3], [t[0] + t[1] * 0.2, 0.3]], "rgba(60,44,40,.36)");
      });
      artP(ctx, x, y, k, [[-0.98, 0.42], [-0.72, -0.06], [-0.5, 0.12], [-0.3, 0.0], [-0.02, 0.1], [0.24, -0.02], [0.5, 0.1], [0.76, -0.1], [0.98, 0.42]], "#8f8a86");
      artP(ctx, x, y, k, [[-0.72, -0.06], [-0.84, 0.14], [-0.7, 0.1], [-0.52, 0.24], [-0.3, 0.12], [0, 0.22], [0.24, 0.1], [0.5, 0.22], [0.72, 0.06], [0.86, 0.14],
                          [0.76, -0.1], [0.5, 0.1], [0.24, -0.02], [-0.02, 0.1], [-0.3, 0.0], [-0.5, 0.12]], "#f1f5fa");
      artP(ctx, x, y, k, [[-0.98, 0.4], [-0.4, 0.32], [0.4, 0.33], [0.98, 0.4], [0.92, 0.62], [-0.92, 0.62]], "#a7a05c");
      artEllipse(ctx, x, y + k * 0.49, k * 0.58, k * 0.1); artFill(ctx, "#48b0c4");
      ctx.save(); ctx.strokeStyle = "rgba(255,255,255,.6)";
      [[-0.3, 0.47, -0.06], [0.05, 0.52, 0.32]].forEach(function (l) { ctx.beginPath(); ctx.moveTo(x + l[0] * k, y + l[1] * k); ctx.lineTo(x + l[2] * k, y + l[1] * k); ctx.stroke(); });
      ctx.restore();
    },
    // Huanglong: turquoise pools with golden rims, stepping down a wooded slope.
    golden_falls: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.9, k * 0.11);
      artP(ctx, x, y, k, [[-0.95, 0.62], [-0.72, -0.12], [-0.3, -0.52], [0.3, -0.52], [0.72, -0.12], [0.95, 0.62]], "#4f8a4a");
      artP(ctx, x, y, k, [[-0.62, 0.62], [-0.42, 0.0], [-0.18, -0.48], [0.18, -0.48], [0.42, 0.0], [0.62, 0.62]], "#ecd49a");
      artPineLit(ctx, x - k * 0.5, y - k * 0.12, k * 0.42); artPineLit(ctx, x + k * 0.5, y - k * 0.12, k * 0.38);
      [[0, -0.4, 0.15], [-0.13, -0.24, 0.15], [0.15, -0.22, 0.14], [-0.02, -0.05, 0.17], [-0.28, 0.0, 0.13], [0.28, 0.02, 0.14],
       [-0.17, 0.18, 0.18], [0.17, 0.2, 0.17], [-0.36, 0.38, 0.17], [0.0, 0.4, 0.18], [0.36, 0.4, 0.17]].forEach(function (p, i) {
        var px = x + p[0] * k, py = y + p[1] * k, r = p[2] * k;
        ctx.beginPath(); ctx.moveTo(px - r, py); ctx.lineTo(px - r * 0.8, py + r * 0.72); ctx.lineTo(px + r * 0.8, py + r * 0.72); ctx.lineTo(px + r, py); ctx.closePath(); artFill(ctx, "#d9a648");
        artEllipse(ctx, px, py, r, r * 0.42); artFill(ctx, "#f2d488");
        artEllipse(ctx, px, py, r * 0.8, r * 0.3); ctx.fillStyle = i % 2 ? "#6fd0d0" : "#45b4cc"; ctx.fill();
      });
      artPineLit(ctx, x - k * 0.76, y + k * 0.6, k * 0.4); artPineLit(ctx, x + k * 0.78, y + k * 0.6, k * 0.36);
    },
    // The Great Sand Dunes: sharp crests, lit on one side, with snow peaks far behind.
    singing_dunes: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.98, k * 0.1);
      artP(ctx, x, y, k, [[-0.86, 0.2], [-0.5, -0.4], [-0.3, -0.14], [0.02, -0.52], [0.3, -0.16], [0.52, -0.36], [0.88, 0.2]], "#8d93a4");
      [[-0.5, -0.4, 0.1], [0.02, -0.52, 0.12], [0.52, -0.36, 0.09]].forEach(function (p) {
        artP(ctx, x, y, k, [[p[0], p[1]], [p[0] - p[2], p[1] + p[2] * 1.5], [p[0], p[1] + p[2] * 1.1], [p[0] + p[2], p[1] + p[2] * 1.4]], "#f1f5fa");
      });
      [[-0.98, 0.3, -0.36, -0.12, 0.42, 0.36], [-0.2, 0.36, 0.44, -0.06, 0.98, 0.34], [-0.98, 0.62, -0.08, 0.12, 0.98, 0.62]].forEach(function (d) {
        ctx.beginPath(); ctx.moveTo(x + d[0] * k, y + d[1] * k);
        ctx.quadraticCurveTo(x + (d[0] * 0.4 + d[2] * 0.6) * k, y + (d[3] + 0.14) * k, x + d[2] * k, y + d[3] * k);
        ctx.quadraticCurveTo(x + (d[4] * 0.45 + d[2] * 0.55) * k, y + (d[3] + 0.18) * k, x + d[4] * k, y + d[5] * k);
        ctx.lineTo(x + d[4] * k, y + 0.62 * k); ctx.lineTo(x + d[0] * k, y + 0.62 * k); ctx.closePath(); artFill(ctx, "#edc986");
        ctx.beginPath(); ctx.moveTo(x + d[2] * k, y + d[3] * k);
        ctx.quadraticCurveTo(x + (d[4] * 0.45 + d[2] * 0.55) * k, y + (d[3] + 0.18) * k, x + d[4] * k, y + d[5] * k); ctx.lineTo(x + d[4] * k, y + 0.62 * k);
        ctx.quadraticCurveTo(x + (d[2] + 0.3) * k, y + (d[3] + 0.4) * k, x + d[2] * k, y + d[3] * k); ctx.closePath(); artShade(ctx, "rgba(150,96,40,.36)");
      });
    },
    // Zhangjiajie: tall thin pillars of sandstone, pines on top, mist between.
    crystal_caverns: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.9, k * 0.11);
      [[-0.66, 0.5, 0.11, 0.62], [0.66, 0.5, 0.11, 0.7], [-0.36, 0.5, 0.12, 1.02], [0.4, 0.5, 0.12, 1.1], [0.02, 0.52, 0.14, 1.3], [-0.16, 0.6, 0.09, 0.62], [0.22, 0.6, 0.09, 0.5]].forEach(function (p, i) {
        var t = p[1] - p[3], w = p[2];
        artP(ctx, x, y, k, [[p[0] - w * 1.15, p[1]], [p[0] - w * 0.92, p[1] - p[3] * 0.5], [p[0] - w, t + 0.06], [p[0] - w * 0.6, t], [p[0] + w * 0.6, t], [p[0] + w, t + 0.06],
                            [p[0] + w * 0.9, p[1] - p[3] * 0.45], [p[0] + w * 1.15, p[1]]], i % 2 ? "#c9a27e" : "#bb9370");
        artS(ctx, x, y, k, [[p[0] + w * 0.15, t], [p[0] + w * 0.6, t], [p[0] + w, t + 0.06], [p[0] + w * 0.9, p[1] - p[3] * 0.45], [p[0] + w * 1.15, p[1]], [p[0] + w * 0.2, p[1]]], "rgba(70,40,24,.3)");
        ctx.save(); ctx.strokeStyle = "rgba(90,56,34,.42)";
        [0.3, 0.52, 0.74].forEach(function (u) { ctx.beginPath(); ctx.moveTo(x + (p[0] - w * 0.9) * k, y + (p[1] - p[3] * u) * k); ctx.lineTo(x + (p[0] + w * 0.85) * k, y + (p[1] - p[3] * u + 0.015) * k); ctx.stroke(); });
        ctx.restore();
        artPineLit(ctx, x + p[0] * k, y + (t + 0.03) * k, k * 0.26);
      });
      ctx.fillStyle = "rgba(244,248,252,.62)";
      [[-0.5, 0.3, 0.3], [0.44, 0.24, 0.32], [0, 0.4, 0.36]].forEach(function (m) { artEllipse(ctx, x + m[0] * k, y + m[1] * k, m[2] * k, k * 0.055); ctx.fill(); });
      artEllipse(ctx, x, y + k * 0.58, k * 0.9, k * 0.1); artFill(ctx, "#4f8a4a");
    },
    // Ha Long Bay: green-topped limestone islands and a boat with a red sail.
    moonlit_lagoon: function (ctx, x, y, k) {
      artEllipse(ctx, x, y + k * 0.3, k * 0.98, k * 0.36); artFill(ctx, "#4fb0b4");
      [[-0.56, 0.2, 0.2, 0.66], [0.5, 0.16, 0.22, 0.84], [-0.08, 0.14, 0.24, 1.02], [0.8, 0.32, 0.12, 0.4], [-0.32, 0.4, 0.13, 0.42]].forEach(function (p) {
        var w = p[2], h = p[3], b = p[1];
        artEllipse(ctx, x + p[0] * k, y + b * k, w * 1.25 * k, 0.05 * k); ctx.fillStyle = "rgba(255,255,255,.5)"; ctx.fill();
        artP(ctx, x, y, k, [[p[0] - w * 0.94, b], [p[0] - w, b - h * 0.5], [p[0] - w * 0.7, b - h * 0.86], [p[0] - w * 0.1, b - h], [p[0] + w * 0.5, b - h * 0.92],
                            [p[0] + w * 0.96, b - h * 0.55], [p[0] + w * 0.9, b]], "#c9c4b4");
        artS(ctx, x, y, k, [[p[0] + w * 0.2, b - h * 0.6], [p[0] + w * 0.96, b - h * 0.55], [p[0] + w * 0.9, b], [p[0] + w * 0.15, b]], "rgba(50,54,58,.28)");
        artP(ctx, x, y, k, [[p[0] - w, b - h * 0.52], [p[0] - w * 0.7, b - h * 0.88], [p[0] - w * 0.1, b - h * 1.03], [p[0] + w * 0.5, b - h * 0.95], [p[0] + w * 0.97, b - h * 0.56],
                            [p[0] + w * 0.5, b - h * 0.64], [p[0] + w * 0.1, b - h * 0.5], [p[0] - w * 0.4, b - h * 0.66]], "#5d9a4e");
      });
      artP(ctx, x, y, k, [[0.12, 0.46], [0.5, 0.46], [0.44, 0.54], [0.18, 0.54]], "#6d4630");
      artP(ctx, x, y, k, [[0.3, 0.44], [0.3, 0.12], [0.48, 0.2], [0.5, 0.42]], "#c9583a");
      artP(ctx, x, y, k, [[0.27, 0.44], [0.27, 0.2], [0.14, 0.28], [0.14, 0.43]], "#b44c32");
    },
    // The Grand Canyon: a river between stepped walls of layered rock.
    grand_canyon: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.98, k * 0.1);
      artP(ctx, x, y, k, [[-0.98, -0.2], [-0.6, -0.42], [0.55, -0.42], [0.98, -0.2], [0.98, 0.62], [-0.98, 0.62]], "#d9b27a");
      [[0.52, "#d08a58"], [0.4, "#b9623d"], [0.28, "#a04e34"], [0.17, "#7f3d2d"]].forEach(function (b) {
        var w = b[0];
        artP(ctx, x, y, k, [[-0.1 - w * 0.6, -0.42], [0.02 - w, -0.1], [0.12 - w, 0.2], [-0.1 - w * 1.2, 0.62], [-0.1 + w * 1.2, 0.62], [0.12 + w, 0.2], [0.02 + w, -0.1], [-0.1 + w * 0.6, -0.42]], b[1]);
      });
      artP(ctx, x, y, k, [[-0.13, -0.42], [-0.03, -0.1], [0.06, 0.2], [-0.2, 0.62], [0.02, 0.62], [0.19, 0.2], [0.07, -0.1], [-0.07, -0.42]], "#4aa6c0");
      artP(ctx, x, y, k, [[-0.5, 0.36], [-0.47, 0.02], [-0.33, 0.02], [-0.3, 0.36]], "#c87850");
      artS(ctx, x, y, k, [[-0.4, 0.02], [-0.33, 0.02], [-0.3, 0.36], [-0.4, 0.36]], "rgba(60,24,14,.35)");
    },
    // Uluru: one long red rock, grooved by rain, on red sand.
    uluru: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.98, k * 0.1);
      artEllipse(ctx, x, y + k * 0.42, k * 0.98, k * 0.24); artFill(ctx, "#dc9a62");
      artP(ctx, x, y, k, [[-0.86, 0.42], [-0.74, 0.04], [-0.52, -0.2], [-0.2, -0.3], [0.24, -0.29], [0.54, -0.2], [0.76, 0.02], [0.88, 0.42]], "#c4623c");
      artS(ctx, x, y, k, [[0.24, -0.29], [0.54, -0.2], [0.76, 0.02], [0.88, 0.42], [0.36, 0.42]], "rgba(70,20,14,.34)");
      ctx.save(); ctx.strokeStyle = "rgba(92,32,20,.55)";
      [-0.6, -0.42, -0.24, -0.06, 0.12, 0.3, 0.5, 0.66].forEach(function (u) { ctx.beginPath(); ctx.moveTo(x + u * 0.9 * k, y - k * (0.2 - Math.abs(u) * 0.22)); ctx.lineTo(x + u * 1.06 * k, y + k * 0.36); ctx.stroke(); });
      ctx.restore();
      [[-0.78, 0.52], [-0.3, 0.56], [0.5, 0.55], [0.84, 0.5]].forEach(function (p) { artEllipse(ctx, x + p[0] * k, y + p[1] * k, k * 0.1, k * 0.06); artFill(ctx, "#8a9550"); });
    },
    // Mount Fuji: a blue cone with a ragged snow cap, blossom at its foot.
    mount_fuji: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.98, k * 0.1);
      artEllipse(ctx, x, y + k * 0.44, k * 0.98, k * 0.2); artFill(ctx, "#7fae58");
      artP(ctx, x, y, k, [[-0.92, 0.42], [-0.5, 0.08], [-0.22, -0.46], [-0.1, -0.8], [0.1, -0.8], [0.22, -0.46], [0.5, 0.08], [0.92, 0.42]], "#7c86a8");
      artS(ctx, x, y, k, [[0.02, -0.8], [0.1, -0.8], [0.22, -0.46], [0.5, 0.08], [0.92, 0.42], [0.2, 0.42]], "rgba(30,34,66,.32)");
      artP(ctx, x, y, k, [[-0.1, -0.8], [0.1, -0.8], [0.22, -0.46], [0.36, -0.18], [0.24, -0.24], [0.2, -0.02], [0.1, -0.26], [0.0, -0.06], [-0.09, -0.26], [-0.2, -0.0], [-0.23, -0.24], [-0.36, -0.18], [-0.22, -0.46]], "#f5f8fc");
      [[-0.72, 0.5], [-0.5, 0.55], [0.6, 0.54]].forEach(function (p) { artPuff(ctx, x + p[0] * k, y + (p[1] - 0.06) * k, k * 0.11, "#f3b8cc"); });
      artPineLit(ctx, x + k * 0.82, y + k * 0.58, k * 0.34); artPineLit(ctx, x - k * 0.22, y + k * 0.62, k * 0.3);
    },
    // The Giant's Causeway: six-sided columns stepping down into the sea.
    giants_causeway: function (ctx, x, y, k) {
      artEllipse(ctx, x, y + k * 0.34, k * 0.98, k * 0.34); artFill(ctx, "#4fa8bc");
      [[-0.3, 0.02, 0.72], [0.0, 0.02, 0.86], [0.3, 0.04, 0.6], [-0.45, 0.16, 0.5], [-0.15, 0.17, 0.6], [0.15, 0.18, 0.52], [0.45, 0.18, 0.36],
       [-0.3, 0.31, 0.3], [0.0, 0.32, 0.34], [0.3, 0.33, 0.24], [0.6, 0.32, 0.14], [-0.15, 0.46, 0.14], [0.15, 0.47, 0.12]].forEach(function (c, i) {
        var w = 0.15, t = c[1] - c[2] + 0.1, b = c[1] + 0.08;
        artP(ctx, x, y, k, [[c[0] - w, t], [c[0] - w, b], [c[0] - w * 0.5, b + 0.06], [c[0] + w * 0.5, b + 0.06], [c[0] + w, b], [c[0] + w, t]], "#7d7a7c");
        artS(ctx, x, y, k, [[c[0] + w * 0.5, t + 0.06], [c[0] + w * 0.5, b + 0.06], [c[0] + w, b], [c[0] + w, t]], "rgba(24,24,32,.4)");
        artP(ctx, x, y, k, [[c[0] - w, t], [c[0] - w * 0.5, t - 0.06], [c[0] + w * 0.5, t - 0.06], [c[0] + w, t], [c[0] + w * 0.5, t + 0.06], [c[0] - w * 0.5, t + 0.06]], i < 3 ? "#9aa86c" : "#b4b0ac");
      });
    },
    // The Avenue of the Baobabs: thick bare trunks with flat crowns, along a dirt road.
    baobab_avenue: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.98, k * 0.1);
      artEllipse(ctx, x, y + k * 0.4, k * 0.98, k * 0.24); artFill(ctx, "#c3b562");
      artP(ctx, x, y, k, [[-0.1, 0.18], [0.1, 0.18], [0.34, 0.63], [-0.34, 0.63]], "#c98552");
      [[-0.3, 0.26, 0.72], [0.32, 0.26, 0.76], [-0.68, 0.46, 1.1], [0.68, 0.46, 1.16]].forEach(function (t) {
        var h = t[2], w = h * 0.11, top = t[1] - h * 0.74;
        [[-0.26, 0.02], [0.26, 0.0], [0, -0.1]].forEach(function (c) {
          ctx.save(); ctx.lineWidth = Math.max(1, k * 0.05 * h); ctx.strokeStyle = "#a58268"; ctx.beginPath(); ctx.moveTo(x + t[0] * k, y + (top + 0.04) * k); ctx.lineTo(x + (t[0] + c[0] * h) * k, y + (top + (c[1] - 0.08) * h) * k); ctx.stroke(); ctx.restore();
        });
        artP(ctx, x, y, k, [[t[0] - w * 1.2, t[1]], [t[0] - w, top + 0.08], [t[0] - w * 0.4, top], [t[0] + w * 0.4, top], [t[0] + w, top + 0.08], [t[0] + w * 1.2, t[1]]], "#c09a7e");
        artS(ctx, x, y, k, [[t[0] + w * 0.2, top], [t[0] + w * 0.4, top], [t[0] + w, top + 0.08], [t[0] + w * 1.2, t[1]], [t[0] + w * 0.3, t[1]]], "rgba(60,34,24,.32)");
        [[-0.26, 0.0], [0.26, -0.02], [0, -0.13]].forEach(function (c) { artEllipse(ctx, x + (t[0] + c[0] * h) * k, y + (top + (c[1] - 0.09) * h) * k, k * 0.17 * h, k * 0.075 * h); artFill(ctx, "#7fa04a"); });
      });
    },
    // Perito Moreno: a jagged wall of blue ice over a lake.
    perito_moreno: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.98, k * 0.1);
      artP(ctx, x, y, k, [[-0.9, -0.1], [-0.56, -0.62], [-0.3, -0.3], [0.1, -0.78], [0.42, -0.32], [0.64, -0.56], [0.94, -0.1]], "#8b8f9c");
      artP(ctx, x, y, k, [[0.1, -0.78], [-0.05, -0.58], [0.06, -0.62], [0.13, -0.5], [0.26, -0.55]], "#f1f5fa");
      artP(ctx, x, y, k, [[-0.56, -0.62], [-0.68, -0.44], [-0.55, -0.5], [-0.44, -0.46]], "#f1f5fa");
      artP(ctx, x, y, k, [[-0.98, 0.3], [-0.98, -0.12], [-0.84, -0.24], [-0.72, -0.12], [-0.56, -0.26], [-0.4, -0.12], [-0.22, -0.28], [-0.06, -0.14], [0.12, -0.28], [0.28, -0.12], [0.46, -0.26], [0.62, -0.12], [0.8, -0.24], [0.98, -0.1], [0.98, 0.3]], "#e4f1f8");
      artS(ctx, x, y, k, [[-0.98, 0.3], [-0.98, 0.0], [0.98, 0.02], [0.98, 0.3]], "rgba(96,176,220,.55)");
      ctx.save(); ctx.strokeStyle = "rgba(50,120,170,.55)";
      [-0.84, -0.64, -0.4, -0.2, 0.02, 0.24, 0.44, 0.64, 0.84].forEach(function (u, i) { ctx.beginPath(); ctx.moveTo(x + u * k, y - k * (0.1 - (i % 2) * 0.08)); ctx.lineTo(x + (u + 0.03) * k, y + k * 0.28); ctx.stroke(); });
      ctx.restore();
      artP(ctx, x, y, k, [[-0.98, 0.3], [0.98, 0.3], [0.9, 0.58], [-0.9, 0.58]], "#4db3c8");
      [[-0.5, 0.42, 0.11], [0.2, 0.46, 0.13], [0.62, 0.38, 0.08]].forEach(function (p) { artP(ctx, x, y, k, [[p[0] - p[2], p[1] + 0.04], [p[0] - p[2] * 0.4, p[1] - 0.07], [p[0] + p[2] * 0.5, p[1] - 0.05], [p[0] + p[2], p[1] + 0.04]], "#eef7fb"); });
    },
    // Cappadocia: stone cones with doors and windows, and a balloon.
    cappadocia: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.62, k * 0.96, k * 0.1);
      artEllipse(ctx, x, y + k * 0.46, k * 0.96, k * 0.18); artFill(ctx, "#e3c795");
      [[-0.32, 0.36, 0.2, 0.98, 1], [0.26, 0.36, 0.19, 0.84, 1], [-0.68, 0.46, 0.17, 0.66, 0], [0.64, 0.46, 0.18, 0.7, 1], [-0.04, 0.54, 0.19, 0.7, 0]].forEach(function (c) {
        var w = c[2], h = c[3], b = c[1], t = b - h;
        artP(ctx, x, y, k, [[c[0] - w * 1.15, b], [c[0] - w * 0.8, b - h * 0.45], [c[0] - w * 0.3, t + 0.08], [c[0], t], [c[0] + w * 0.3, t + 0.08], [c[0] + w * 0.8, b - h * 0.45], [c[0] + w * 1.15, b]], "#e2c497");
        artS(ctx, x, y, k, [[c[0], t], [c[0] + w * 0.3, t + 0.08], [c[0] + w * 0.8, b - h * 0.45], [c[0] + w * 1.15, b], [c[0] + w * 0.25, b]], "rgba(96,58,30,.3)");
        if (c[4]) artP(ctx, x, y, k, [[c[0] - w * 0.55, t + 0.1], [c[0] - w * 0.42, t - 0.02], [c[0], t - 0.07], [c[0] + w * 0.42, t - 0.02], [c[0] + w * 0.55, t + 0.1]], "#8b6a56");
        ctx.fillStyle = "#4a3329";
        [[-0.3, 0.2], [0.22, 0.34], [-0.1, 0.5]].forEach(function (d) { ctx.fillRect(x + (c[0] + d[0] * w - 0.022) * k, y + (b - h * d[1] - 0.04) * k, k * 0.044, k * 0.08); });
      });
      artP(ctx, x, y, k, [[0.5, -0.5], [0.58, -0.36], [0.66, -0.36], [0.74, -0.5]], "#c94f3f");
      artEllipse(ctx, x + k * 0.62, y - k * 0.6, k * 0.16, k * 0.17); artFill(ctx, "#d95b48");
      artEllipse(ctx, x + k * 0.62, y - k * 0.6, k * 0.06, k * 0.17); artFill(ctx, "#f4ead6");
      ctx.fillStyle = "#6d4630"; ctx.fillRect(x + k * 0.585, y - k * 0.3, k * 0.07, k * 0.06);
    },
    // The Great Blue Hole: a dark round deep inside a pale ring of reef.
    blue_hole: function (ctx, x, y, k) {
      artEllipse(ctx, x, y + k * 0.1, k * 0.98, k * 0.6); artFill(ctx, "#4fb4c4");
      artEllipse(ctx, x, y + k * 0.1, k * 0.76, k * 0.45); artFill(ctx, "#cfe0b4");
      artEllipse(ctx, x, y + k * 0.1, k * 0.6, k * 0.34); artFill(ctx, "#2f86ae");
      artEllipse(ctx, x, y + k * 0.11, k * 0.5, k * 0.27); ctx.fillStyle = "#12386f"; ctx.fill();
      [[-0.66, -0.06], [0.62, -0.1], [0.5, 0.38]].forEach(function (p) { artEllipse(ctx, x + p[0] * k, y + p[1] * k, k * 0.13, k * 0.06); artFill(ctx, "#f0e0b4"); artEllipse(ctx, x + p[0] * k, y + (p[1] - 0.03) * k, k * 0.07, k * 0.05); artFill(ctx, "#6d9a4c"); });
      artP(ctx, x, y, k, [[-0.42, 0.52], [-0.1, 0.52], [-0.15, 0.6], [-0.36, 0.6]], "#f4f4f0");
      artP(ctx, x, y, k, [[-0.26, 0.5], [-0.26, 0.2], [-0.1, 0.46]], "#ffffff");
    },
    // Yosemite: a long white fall off granite cliffs, joining the river below.
    thundering_rapids: function (ctx, x, y, k) {
      artShadow(ctx, x, y + k * 0.64, k * 0.98, k * 0.1);
      artP(ctx, x, y, k, [[-0.98, 0.3], [-0.98, -0.36], [-0.6, -0.5], [-0.1, -0.46], [0.2, -0.5], [0.34, -0.82], [0.56, -0.9], [0.74, -0.72], [0.8, -0.4], [0.98, -0.32], [0.98, 0.3]], "#b9b3a8");
      artS(ctx, x, y, k, [[0.2, -0.5], [0.34, -0.82], [0.4, -0.84], [0.36, -0.2], [0.42, 0.3], [0.18, 0.3]], "rgba(60,58,62,.3)");
      artS(ctx, x, y, k, [[-0.4, -0.48], [-0.1, -0.46], [-0.14, 0.3], [-0.36, 0.3]], "rgba(60,58,62,.24)");
      ctx.save(); ctx.strokeStyle = "rgba(70,68,72,.4)";
      [-0.86, -0.72, -0.5, 0.06, 0.52, 0.64, 0.86].forEach(function (u, i) { ctx.beginPath(); ctx.moveTo(x + u * k, y - k * (0.3 - (i % 2) * 0.1)); ctx.lineTo(x + (u + 0.02) * k, y + k * 0.24); ctx.stroke(); });
      ctx.restore();
      artP(ctx, x, y, k, [[-0.98, 0.24], [-0.4, 0.2], [0.4, 0.22], [0.98, 0.24], [0.98, 0.62], [-0.98, 0.62]], "#7fae4e");
      artP(ctx, x, y, k, [[-0.98, 0.42], [-0.4, 0.38], [0.2, 0.46], [0.98, 0.4], [0.98, 0.56], [0.2, 0.6], [-0.4, 0.52], [-0.98, 0.56]], "#4aa6c8");
      artP(ctx, x, y, k, [[-0.3, 0.26], [-0.12, 0.26], [-0.08, 0.44], [-0.3, 0.42]], "#4aa6c8");
      artP(ctx, x, y, k, [[-0.25, -0.48], [-0.17, -0.48], [-0.12, 0.26], [-0.3, 0.26]], "#f4fafd");
      ctx.save(); ctx.strokeStyle = "rgba(130,180,205,.7)";
      [-0.23, -0.19].forEach(function (u) { ctx.beginPath(); ctx.moveTo(x + u * k, y - k * 0.44); ctx.lineTo(x + (u * 1.4 + 0.08) * k, y + k * 0.22); ctx.stroke(); });
      ctx.strokeStyle = "rgba(8,12,18,.25)";
      [[-0.3, 0.27, 0.06], [-0.21, 0.3, 0.075], [-0.12, 0.27, 0.06]].forEach(function (p) { artPuff(ctx, x + p[0] * k, y + p[1] * k, p[2] * k, "#f8fcff"); });
      ctx.restore();
      [[-0.8, 0.4, 0.36], [-0.56, 0.37, 0.3], [0.2, 0.4, 0.32], [0.62, 0.38, 0.38], [0.86, 0.4, 0.3]].forEach(function (p) { artPineLit(ctx, x + p[0] * k, y + p[1] * k, p[2] * k); });
      artPineLit(ctx, x - k * 0.78, y - k * 0.38, k * 0.24); artPineLit(ctx, x + k * 0.04, y - k * 0.44, k * 0.24);
    }
  };

  // Big enough to fill its tiles: a lone tile is about 1.8 hexes of picture.
  function naturalArtSize(tiles) { return HEX * (0.92 + 0.34 * (tiles - 1)); }

  var naturalPics = {};
  function drawNaturalArt(ctx, id, x, y, k) {
    var art = NATURAL_ART[id];
    if (!art) {                    // the big ones: their picture
      var im = naturalPics[id] || (naturalPics[id] = modelPic(id));
      if (!im) return;
      if (!im.complete) { im.onload = function () { if (S && S.map) draw(); }; return; }
      var iw = k * 2.3, ih = iw * im.naturalHeight / Math.max(1, im.naturalWidth);
      ctx.drawImage(im, x - iw / 2, y - ih * 0.58, iw, ih);
      return;
    }
    ctx.save();
    ctx.lineJoin = "round";
    ctx.strokeStyle = "rgba(8,12,18,.55)";
    ctx.lineWidth = Math.max(1, k * 0.04);
    art(ctx, x, y, k);
    ctx.restore();
  }

  // Tile centres of each natural wonder, worked out once per map.
  var naturalCache = { map: null, list: [] };
  function naturalTiles() {
    if (naturalCache.map !== S.map) {
      var by = {};
      for (var nk in S.map.tiles) {
        var nt = S.map.tiles[nk];
        if (nt.natural_wonder) (by[nt.natural_wonder] = by[nt.natural_wonder] || []).push(nk);
      }
      naturalCache = { map: S.map, list: Object.keys(by).map(function (id) { return { id: id, keys: by[id] }; }) };
    }
    return naturalCache.list;
  }

  // One picture per wonder, over the part of it you've seen.
  function drawNaturalWonders(ctx, known, visible, vx0, vy0, vx1, vy1) {
    naturalTiles().forEach(function (w) {
      var keys = w.keys.filter(function (k) { return known[k] || !S.empire; });
      var pts = keys.map(function (k, i) { return i ? hexNear(S.map.tiles[k], this.x) : hexAt(S.map.tiles[k]); }, keys[0] && hexAt(S.map.tiles[keys[0]]));
      if (!pts.length) return;
      var x = 0, y = 0;
      pts.forEach(function (p) { x += p.x; y += p.y; });
      x /= pts.length; y /= pts.length;
      if (x < vx0 - HEX * 2 || x > vx1 + HEX * 2 || y < vy0 - HEX * 2 || y > vy1 + HEX * 2) return;
      ctx.save();
      if (S.empire && !keys.some(function (k) { return visible[k]; })) ctx.globalAlpha = 0.42;
      drawNaturalArt(ctx, w.id, x, y, naturalArtSize(pts.length));
      ctx.restore();
    });
  }

  // A village: a cluster of three thatched huts, the nearest one biggest.
  var VILLAGE_HUTS = [   // x, ground line, size (in units of the tile), roof colour
    [-2.3, 0.2, 1.0, "#9a5f28"], [2.4, -0.1, 0.95, "#a8692b"], [0.1, 2.4, 1.3, "#c07a33"]
  ];

  function drawVillage(ctx, cx, cy, s) {
    var u = s * 0.14, x0 = cx, y0 = cy + u * 0.4;
    ctx.save();
    ctx.beginPath(); ctx.ellipse(x0, y0 + u * 2.4, u * 4.6, u * 1.3, 0, 0, 6.283);
    ctx.fillStyle = "rgba(8,12,18,.4)"; ctx.fill();
    ctx.lineWidth = Math.max(0.8, s * 0.03); ctx.strokeStyle = "#3a2a16"; ctx.lineJoin = "round";
    VILLAGE_HUTS.forEach(function (h) {
      var k = u * h[2], x = x0 + h[0] * u, y = y0 + h[1] * u, w = 2.5 * k, ht = 1.6 * k;
      ctx.fillStyle = "#e8d6a8";
      ctx.beginPath(); ctx.rect(x - w / 2, y - ht, w, ht); ctx.fill(); ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(x - w / 2 - 0.5 * k, y - ht + 0.2 * k); ctx.lineTo(x, y - ht - 1.8 * k);
      ctx.lineTo(x + w / 2 + 0.5 * k, y - ht + 0.2 * k); ctx.closePath();
      ctx.fillStyle = h[3]; ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#3a2a16";
      ctx.fillRect(x - 0.32 * k, y - 0.95 * k, 0.64 * k, 0.95 * k);
    });
    ctx.restore();
  }

  // The village huts as a small SVG, for the village popup.
  function villageSvg() {
    var out = "";
    [[5.9, 11.4, 1.75, "#9a5f28"], [12.3, 11, 1.65, "#a8692b"], [9, 16.9, 2.2, "#c07a33"]].forEach(function (h) {
      var x = h[0], y = h[1], k = h[2], w = 2.5 * k, ht = 1.6 * k;
      function f(v) { return v.toFixed(2); }
      out += '<rect x="' + f(x - w / 2) + '" y="' + f(y - ht) + '" width="' + f(w) + '" height="' + f(ht) +
             '" fill="#e8d6a8" stroke="#3a2a16" stroke-width=".7"/>' +
             '<path d="M' + f(x - w / 2 - 0.5 * k) + ' ' + f(y - ht + 0.2 * k) + ' L' + f(x) + ' ' + f(y - ht - 1.8 * k) +
             ' L' + f(x + w / 2 + 0.5 * k) + ' ' + f(y - ht + 0.2 * k) + ' Z" fill="' + h[3] +
             '" stroke="#3a2a16" stroke-width=".7" stroke-linejoin="round"/>' +
             '<rect x="' + f(x - 0.32 * k) + '" y="' + f(y - 0.95 * k) + '" width="' + f(0.64 * k) + '" height="' +
             f(0.95 * k) + '" fill="#3a2a16"/>';
    });
    return out;
  }

  // Tiles a city's citizens are working. Drawn as a light wash plus a pip in
  // the top-left, opposite the resource icon so the two never collide.
  // Wonder site: a small gold star in the top-right of the tile.
  function drawSite(ctx, cx, cy, s, done) {
    var x = cx + s * .36, y = cy - s * .40, R = s * .19, r = R * .45;
    ctx.beginPath();
    for (var i = 0; i < 10; i++) {
      var a = -Math.PI / 2 + i * Math.PI / 5, rad = i % 2 ? r : R;
      ctx.lineTo(x + Math.cos(a) * rad, y + Math.sin(a) * rad);
    }
    ctx.closePath();
    if (done) { ctx.fillStyle = "#ffd24a"; ctx.fill(); ctx.strokeStyle = "#0b1018"; ctx.lineWidth = 1.2; }
    else { ctx.fillStyle = "rgba(11,16,24,.75)"; ctx.fill(); ctx.strokeStyle = "#ffd24a"; ctx.lineWidth = 1.6; }
    ctx.stroke();
  }

  // One picture per structure (web/structures.js), centred and filling the tile.
  // A site still being built is drawn as a pale outline of what is coming, so
  // you can see what a rival is putting up as well as that they are building.
  // A unit's badge: a white symbol on a dark disc ringed in its owner's colour,
  // the same style as the building signs. The selected one is inverted.
  // Horse, wagon, hard hat, helmet, scroll, watchtower, eye: solid shapes on a 48 grid. A
  // later piece (the wagon's wheels) is drawn over the first with a gap around it.
  var UNIT_SIGNS = {
    settler: ["M3.500 11C6.500 6.500 10 6.800 13.500 8.200 20 5.300 28 5.300 34.500 8.200 38 6.800 41.500 6.500 44.500 11 43.500 17 42 22 40.500 26.500H7.500C6 22 4.500 17 3.500 11Z", "M4.500 28.700H43.500V33H4.500Z", "M13.500 29.500a8 8 0 0 1 0 16 8 8 0 0 1 0-16ZM13.500 34.200a3.300 3.300 0 0 0 0 6.600 3.300 3.300 0 0 0 0-6.600Z", "M34.500 29.500a8 8 0 0 1 0 16 8 8 0 0 1 0-16ZM34.500 34.200a3.300 3.300 0 0 0 0 6.600 3.300 3.300 0 0 0 0-6.600Z"],
    builder: ["M8 30C8 19 14 11.500 19 10V24H21.500V8.500H26.500V24H29V10C34 11.500 40 19 40 30ZM3.500 32.500H44.500V38.500H3.500Z"],
    scout: ["M25.500 3.500L30 10C38 12.500 43 21 43 31.500 43 36.500 42.300 41 41.500 45H18.500C18.500 38.500 21.500 34.500 25.500 30.200 22.500 31 19.800 31 17.600 30.200 15.700 32.800 13.200 34.600 10.200 35.200 7 35.300 4.800 32.700 5.200 29.600 6.500 24 10 18.500 14.300 14.200 17.300 11.300 20.500 9.700 23 9.200ZM19.500 16.600a2.100 2.100 0 1 0 0 4.200 2.100 2.100 0 1 0 0-4.200ZM31.500 15.500C36 20.500 37.500 28 36.300 41L38.600 41C40.300 29.500 38.600 19.500 31.500 15.500Z"],
    warrior: ["M11 5H37.500C41 5 43 7.500 43 10.500V15H36V37.500C36 41 33.700 43.500 30.500 43.500H10C6.700 43.500 5 41 5 38V34H12V11.500C12 9 11.800 7 11 5ZM17.500 14.500V17.800H30.500V14.500ZM17.500 21.500V24.800H30.500V21.500ZM17.500 28.500V31.800H25V28.500Z"],
    sentry: ["M24 11C33.500 11 39.500 17 39.500 26V37.500L27 45.500V34L35.500 29.500V24.500L26.300 27.300 24 36 21.700 27.300 12.500 24.500V29.500L21 34V45.500L8.500 37.500V26C8.500 17 14.500 11 24 11ZM8 13.500C10 5.500 17 2 24 2S38 5.500 40 13.500C36 9.500 30.500 7.700 24 7.700S12 9.500 8 13.500Z"],
    outpost: ["M12 3.500H17V7H21.500V3.500H26.500V7H31V3.500H36V15H33L36.500 45H28V37C28 31.500 20 31.500 20 37V45H11.500L15 15H12Z"],
    spy: ["M3 24C9 14 16 10 24 10S39 14 45 24C39 34 32 38 24 38S9 34 3 24ZM24 15a9 9 0 1 0 0 18 9 9 0 1 0 0-18ZM24 19.800a4.200 4.200 0 1 1 0 8.400 4.200 4.200 0 1 1 0-8.400Z"]
  };
  var unitPaths = {};
  // Your Builder's charges: a small number at the foot of its symbol (whose radius is r).
  // How many units share a tile is the other number, at the top in your colour.
  function drawCharges(ctx, cx, cy, r, n) {
    if (!n) return;
    var u = r / 12, x = cx + 9.6 * u, y = cy + 9.4 * u;
    ctx.save();
    ctx.beginPath(); ctx.arc(x, y, 6.2 * u, 0, 6.283); ctx.fillStyle = "#0a0d12"; ctx.fill();
    ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.1 * u; ctx.stroke();
    ctx.fillStyle = "#fff"; ctx.font = "bold " + 8.6 * u + "px system-ui, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(String(n), x, y + .5 * u);
    ctx.restore();
  }
  function drawUnit(ctx, type, cx, cy, s, colour, selected) {
    var r = Math.max(9, s * 0.46), k;
    ctx.save();
    ctx.beginPath(); ctx.arc(cx, cy, r, 0, 6.283);
    ctx.fillStyle = selected ? "#fff" : "rgba(10,13,18,.88)"; ctx.fill();
    ctx.strokeStyle = colour; ctx.lineWidth = Math.max(1.6, r * 0.14); ctx.stroke();
    if (UNIT_SIGNS[type]) {
      var signs = unitPaths[type] || (unitPaths[type] = UNIT_SIGNS[type].map(function (d) { return new Path2D(d); }));
      k = r * 1.22 / 48;
      ctx.translate(cx, cy); ctx.scale(k, k); ctx.translate(-24, -24);
      ctx.fillStyle = selected ? "#10141b" : "#fff"; ctx.strokeStyle = selected ? "#fff" : "#0a0d12"; ctx.lineWidth = 2.4;
      signs.forEach(function (sign, n) { if (n > 1) ctx.stroke(sign); ctx.fill(sign, "evenodd"); });
    } else {
      ctx.fillStyle = selected ? "#0b1018" : "#fff";
      ctx.font = "bold " + Math.round(r * 1.1) + "px system-ui";
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      var spec = (S.rules.units || {})[type];
      ctx.fillText((spec ? spec.name : type).charAt(0).toUpperCase(), cx, cy + 0.5);
    }
    ctx.restore();
  }

  // A picture of the game's own 3D model (web/pictures.js), or null.
  // `uid`: whose it is (yours when left out): countries build some things their own way.
  function modelPic(id, uid) {
    var pics = window.MODEL_PICS || {}, own = specialsOf(uid || (S && S.empire && S.empire.uid)).filter(function (x) { return x.base === id; })[0];
    var src = (own && pics[own.id]) || pics[id] || pics[STAND[id]];
    if (!src) return null;
    var im = el("img"); im.src = src; im.alt = ""; im.draggable = false;
    return im;
  }

  var BUILDING_ART_SCALE = 1.55;
  function drawStructure(ctx, kind, id, cx, cy, s, done) {
    var set = (window.STRUCTURE_ART || {})[kind === "wonder" ? "wonders" : "buildings"] || {};
    var art = id && set[id];
    ctx.save();
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.lineWidth = Math.max(0.9, s * 0.037);
    if (!art) {                                   // a rival's, or an id we have no art for
      ctx.strokeStyle = done ? "#17202b" : "rgba(232,237,243,.9)";
      ctx.fillStyle = done ? "#e8edf3" : "rgba(11,16,24,.72)";
      var w = s * .46, h = s * .38, y = cy + s * .10;
      ctx.beginPath(); ctx.rect(cx - w / 2, y - h / 2, w, h); ctx.fill(); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(cx - w * .62, y - h / 2); ctx.lineTo(cx, y - h * 1.15);
      ctx.lineTo(cx + w * .62, y - h / 2); ctx.closePath(); ctx.fill(); ctx.stroke();
      ctx.restore();
      return;
    }
    if (!done) { ctx.globalAlpha = 0.45; ctx.setLineDash([s * .10, s * .07]); }
    ctx.strokeStyle = "rgba(8,12,18,.78)";
    // A building's tile isn't worked, so its art fills the tile (it was 0.86
    // and hard to tell apart at map zoom); nudged up so the steps clear the
    // bottom edge.
    if (kind === "wonder") art(ctx, cx, cy + s * 0.02, s * 0.98);
    else art(ctx, cx, cy - artMiddle(id, art) * s, s * BUILDING_ART_SCALE);
    ctx.restore();
  }

  // How far below its anchor a building's drawing is centred, as a share of
  // the tile size. Buildings are drawn from a common ground line, so short
  // ones (a Library, a Hospital) sat low on the tile; measured once from the
  // drawing itself so each is centred, whatever its height.
  var ART_MIDDLE = {};
  function artMiddle(id, art) {
    if (ART_MIDDLE[id] != null) return ART_MIDDLE[id];
    var size = 60, n = 240, mid = 0;
    try {
      var cv = document.createElement("canvas"); cv.width = cv.height = n;
      var c = cv.getContext("2d");
      c.lineJoin = "round"; c.lineCap = "round"; c.lineWidth = size * 0.037;
      c.strokeStyle = "rgba(8,12,18,.78)";
      art(c, n / 2, n / 2, size * BUILDING_ART_SCALE);
      var d = c.getImageData(0, 0, n, n).data, top = n, bottom = -1;
      for (var y = 0; y < n; y++) {
        for (var x = 0; x < n; x++) {
          if (d[(y * n + x) * 4 + 3] > 40) { if (y < top) top = y; bottom = y; break; }
        }
      }
      if (bottom >= 0) mid = ((top + bottom) / 2 - n / 2) / size;
    } catch (e) { mid = 0.04; }          // can't measure here: the old nudge
    ART_MIDDLE[id] = mid;
    return mid;
  }

  function drawBuildingSite(ctx, cx, cy, s, done, id) {
    drawStructure(ctx, "building", id, cx, cy, s, done);
  }

  // Fortified tile: a small gatehouse in the bottom-left (structures.js), its
  // pennant in the owner's colour. Bottom-left keeps it clear of the citizen
  // and resource badges up top and a pillage fire in the bottom-right.
  function drawFort(ctx, cx, cy, s, colour) {
    var art = ((window.STRUCTURE_ART || {}).marks || {}).fort;
    if (!art) return;
    ctx.save();
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    ctx.lineWidth = Math.max(0.8, s * 0.037);
    ctx.strokeStyle = "rgba(8,12,18,.78)";
    art(ctx, cx - s * .36, cy + s * .30, s, colour);
    ctx.restore();
  }

  // Wonder tiles on the map: key -> {name, done, uid}. Names are known for your
  // own; other players' only say whether a wonder is finished or being built.
  function wonderTileMap() {
    var out = {};
    if (S.empire) {
      Object.keys(S.empire.wonder_tiles || {}).forEach(function (k) {
        var wid = S.empire.wonder_tiles[k];
        out[k] = { name: wonderName(wid), id: wid, done: true, uid: S.empire.uid };
      });
      (S.empire.cities || []).forEach(function (c) {
        (c.queue || []).forEach(function (q) {
          if (q.kind === "wonder" && q.site) {
            out[q.site] = { name: wonderName(q.id), id: q.id, done: false, uid: S.empire.uid, step: buildStep(c, q) };
          }
        });
      });
    }
    (S.rivals || []).forEach(function (p) {
      if (S.empire && p.uid === S.empire.uid) return;
      // wonder_kinds says which wonder it is (0.36+); older clients send only the tiles.
      var kinds = p.wonder_kinds || {};
      function rival(k, done) {
        var id = kinds[k] || null;
        return { name: id ? wonderName(id) : null, id: id, done: done, uid: p.uid };
      }
      (p.wonder_tiles || []).forEach(function (k) { out[k] = rival(k, true); });
      (p.wonder_building || []).forEach(function (k) { out[k] = rival(k, false); });
    });
    return out;
  }

  // How far your city has got with something on its list, in fifths (0 to 4):
  // the map shows it that tall.
  function buildStep(c, q) {
    var i = c.queue.indexOf(q), ci = (S.cityInfo || []).filter(function (x) { return x.id === c.id; })[0] || {};
    var cost = (ci.queueCosts || [])[i] || ((S.rules[q.kind + "s"] || {})[q.id] || {}).cost || 1;
    return Math.max(0, Math.min(4, Math.floor(5 * (q.progress || 0) / cost)));
  }

  function buildingTileMap() {
    var out = {};
    if (S.empire) {
      Object.keys(S.empire.building_tiles || {}).forEach(function (k) {
        var id = S.empire.building_tiles[k], spec = buildingOf(id, S.empire.uid);
        out[k] = { name: spec.name || id, id: id, sp: spec.sp, done: true, uid: S.empire.uid };
        if (id === "healing_temple" && S.scienceTrial && S.scienceTrial.done >= 2) out[k].wings = 1;
      });
      (S.empire.cities || []).forEach(function (c) {
        (c.queue || []).forEach(function (q) {
          if (q.kind === "building" && q.site) {
            var spec = buildingOf(q.id, S.empire.uid);
            out[q.site] = { name: spec.name || q.id, id: q.id, sp: spec.sp, done: false, uid: S.empire.uid, step: buildStep(c, q) };
          }
        });
      });
    }
    (S.rivals || []).forEach(function (p) {
      if (S.empire && p.uid === S.empire.uid) return;
      var kinds = p.building_kinds || {};
      (p.building_tiles || []).forEach(function (k) {
        var id = kinds[k] || null, spec = id ? buildingOf(id, p.uid) : {};
        out[k] = { name: id ? (spec.name || id) : null, id: id, sp: spec.sp, done: true, uid: p.uid };
      });
    });
    return out;
  }

  // Player text comes from text.md (sent with the rules). T fills {placeholders}.
  // "short", "medium", "long" for the lobby's lengths; any other (a sandbox
  // set by hand) by its days.
  function lengthName(days) {
    var key = "game.length_" + days;
    return ((S && S.rules && S.rules.text) || {})[key] != null ? T(key) : X("{days}-day", { days: days });
  }

  function T(key, vars) {
    var s = ((S && S.rules && S.rules.text) || {})[key];
    if (s == null) return "[" + key + "]";
    return fillText(s, vars);
  }
  // A text written here in the code, in the player's language if it has it (lang/*.md, "## = ...").
  function X(english, vars) {
    var s = ((S && S.rules && S.rules.text) || {})["= " + english] || english.split("|")[0];      // "Science|victory": a note telling apart what English writes alike
    return vars ? fillText(s, vars) : s;
  }
  // The same for a whole table of labels: each is looked up as it's read.
  function said(table) {
    var out = {};
    Object.keys(table).forEach(function (k) { Object.defineProperty(out, k, { enumerable: true, get: function () { return X(table[k]); } }); });
    return out;
  }
  function comma() { return langNow() === "zh" ? "\u3001" : ", "; }
  function stop() { return langNow() === "zh" ? "\u3002" : "."; }
  function cap(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : ""; }
  function langNow() { return ((S && S.rules && S.rules.language) || {}).now || "en"; }
  function fillText(s, vars) {
    // {count:tile|tiles}: the first for one, else the second.
    if (vars) s = s.replace(/\{([a-zA-Z_][a-zA-Z0-9_]*):([^|{}]*)\|([^{}]*)\}/g, function (m, k, one, many) {
      return vars[k] == null ? m : /^(1|1\.0|y|)$/.test(String(vars[k])) ? one : many;
    });
    return s.replace(/\s*\n\s*/g, " ").replace(/\{([a-zA-Z_][a-zA-Z0-9_]*)\}/g, function (m, k) {
      return vars && vars[k] != null ? vars[k] : k === "trial" ? (S.scienceTrial || {}).name || S.rules.text["trial.name"] : m;
    }).replace(/\b([Tt]he) The\b/g, "$1")      // "the {wonder}" for "The Pentagon"
      .replace(/\b[Tt]he (?=(?:Medical Breakthroughs|Angkor Wat|Big Ben|Stanford University|Kennedy Space Center)\b)/g, "");   // and for names that take no "the"
  }

  // Tutorial markup: blank lines split paragraphs, "- " lines make a list,
  // "> " lines make a callout, **bold** is bold.
  function markup(key) {
    var raw = ((S && S.rules && S.rules.text) || {})[key] || "";
    function inline(t) {
      return t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
              .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
    }
    var html = "", list = [], para = [], note = [];
    function flush() {
      if (para.length) html += "<p>" + inline(para.join(" ")) + "</p>";
      if (list.length) html += "<ul>" + list.map(function (l) { return "<li>" + inline(l) + "</li>"; }).join("") + "</ul>";
      if (note.length) html += "<div class='callout'>" + inline(note.join(" ")) + "</div>";
      para = []; list = []; note = [];
    }
    raw.split("\n").forEach(function (line) {
      var l = line.trim();
      if (!l) { flush(); return; }
      if (l.indexOf("- ") === 0) { if (para.length || note.length) flush(); list.push(l.slice(2)); }
      else if (l.indexOf("> ") === 0) { if (para.length || list.length) flush(); note.push(l.slice(2)); }
      else { if (list.length || note.length) flush(); para.push(l); }
    });
    flush();
    return html;
  }

  // Static page text: data-text sets the text, data-tip-text sets the tooltip.
  var pageText = null;
  function applyStaticText() {
    // The words written in index.html itself, kept in English to translate from each time.
    if (!pageText) {
      pageText = [];
      var walk = document.createTreeWalker($("re-root") || document.body, NodeFilter.SHOW_TEXT), tn;
      while ((tn = walk.nextNode())) if (/[A-Za-z]{2}/.test(tn.data) && !tn.parentNode.closest("[data-text],script,style,.sandbox-section,.debug-btn")) pageText.push({ n: tn, s: tn.data });
      ["aria-label", "data-tip", "placeholder", "title"].forEach(function (a) {
        document.querySelectorAll("[" + a + "]").forEach(function (n) { pageText.push({ n: n, a: a, s: n.getAttribute(a) }); });
      });
    }
    pageText.forEach(function (p) {
      var bare = p.s.trim(), now = p.s.replace(bare, function () { return X(bare); });
      if (p.a) p.n.setAttribute(p.a, now); else p.n.data = now;
    });
    document.documentElement.lang = langNow();
    document.querySelectorAll("[data-text]").forEach(function (n) { n.textContent = T(n.getAttribute("data-text")); });
    document.querySelectorAll("[data-tip-text]").forEach(function (n) {
      n.setAttribute("data-tip", T(n.getAttribute("data-tip-text")));
    });
  }

  function wonderTileText(w) {
    var mine = S.empire && w.uid === S.empire.uid;
    var name = w.name || T("map.a_wonder");
    return T(mine ? "map.wonder_building_mine" : "map.wonder_building_theirs", { wonder: name });
  }

  function sitePicks() {
    if (!pickSite) return null;
    var ci = (S.cityInfo || []).filter(function (i) { return i.id === pickSite.cityId; })[0];
    if (!ci) return [];
    var sites = pickSite.kind === "building" ? ci.buildingSites : ci.wonderSites;
    if (!sites) return [];
    // Older games sent one shared list. Newer games send one list per wonder
    // because terrain and river requirements differ.
    if (Array.isArray(sites)) return sites;
    return sites[pickSite.id] || [];
  }

  // Of those, the ones beside a natural wonder that makes this building better.
  function bestPicks() {
    var ci = pickSite && pickSite.kind === "building" && (S.cityInfo || []).filter(function (i) { return i.id === pickSite.cityId; })[0];
    if (!ci) return [];
    return (ci.wonderBeside || {})[pickSite.id] || (ci.specialBest || {})[pickSite.id] || [];
  }

  // Good places for a city, best first, while a Settler is picked (advisor.city_spots).
  function citySpots() {
    var u = pickedUnit();
    return u && u.type === "settler" && ((S.unitInfo || {})[u.id] || {}).spots || [];
  }
  // The tile it's being sent to, or already walking to, has the route's own flag.
  function flagged(k) {
    var u = pickedUnit();
    return march && march.k ? march.k === k : !!(u && u.goal && u.goal[0] + "," + u.goal[1] === k);
  }
  function citySpotLine(box, k) {
    var i = citySpots().indexOf(k);
    if (i >= 0) box.appendChild(el("div", "muted tile-note", T(i ? "tile.city_spot" : "tile.city_spot_best")));
  }
  // A pin standing on the tile (its point at 0,0) with a small walled city on it; gold for the best spot.
  function drawCityMark(ctx, r, best) {
    var g, k = r / 12;
    ctx.save(); ctx.scale(k, k);
    ctx.beginPath(); ctx.ellipse(0, 0, 6, 2.2, 0, 0, 6.283); ctx.fillStyle = "rgba(6,9,14,.4)"; ctx.fill();
    function pin(o) {
      ctx.beginPath(); ctx.moveTo(0, -o * 1.6);
      ctx.bezierCurveTo(-2.6, -7, -14 + o, -11.5, -14 + o, -22);
      ctx.arc(0, -22, 14 - o, Math.PI, 0);
      ctx.bezierCurveTo(14 - o, -11.5, 2.6, -7, 0, -o * 1.6); ctx.closePath();
    }
    pin(0); g = ctx.createLinearGradient(0, -36, 0, 0);
    g.addColorStop(0, "#fff0b8"); g.addColorStop(0.45, "#f0bd4a"); g.addColorStop(1, "#a86f16");
    ctx.fillStyle = g; ctx.fill(); ctx.strokeStyle = "rgba(6,9,14,.7)"; ctx.lineWidth = 1; ctx.stroke();
    pin(2); g = ctx.createLinearGradient(0, -34, 0, -6);
    if (best) { g.addColorStop(0, "#ffd873"); g.addColorStop(1, "#c98a1f"); } else { g.addColorStop(0, "#2a3240"); g.addColorStop(1, "#0c1016"); }
    ctx.fillStyle = g; ctx.fill();
    // the city: a tall building between two lower ones, their windows cut out
    ctx.translate(0, -21.6);
    var ink = best ? "#1c1406" : "#fff3cf", gap = best ? "#eab64a" : "#151b25";
    ctx.fillStyle = ink;
    function shape(p) { ctx.beginPath(); p.forEach(function (q, i) { if (i) ctx.lineTo(q[0], q[1]); else ctx.moveTo(q[0], q[1]); }); ctx.closePath(); ctx.fill(); }
    shape([[-2.9, 6.2], [-2.9, -5.2], [0, -8.4], [2.9, -5.2], [2.9, 6.2]]);
    shape([[-8.2, 6.2], [-8.2, -0.4], [-3.7, -2.6], [-3.7, 6.2]]);
    shape([[8.2, 6.2], [8.2, 1.2], [5.95, -0.8], [3.7, 1.2], [3.7, 6.2]]);
    ctx.fillStyle = gap;
    [[-1.7, -4], [0.5, -4], [-1.7, -1.3], [0.5, -1.3], [-7, 1], [-5.2, 1], [-7, 3.5], [-5.2, 3.5], [5.3, 2.6]].forEach(function (w) { ctx.fillRect(w[0], w[1], 1.25, 1.5); });
    ctx.fillRect(-0.95, 2.4, 1.9, 3.8);
    ctx.restore();
  }

  // What a player's country does its own way (rules.SPECIALS, rules.KITS): a list.
  function specialsOf(uid) {
    var table = S && S.rules && S.rules.specials, land = null;
    if (!table || !S.empire || !S.empire.country_craft) return [];
    if (uid === S.empire.uid) land = S.empire.country;
    else (S.rivals || []).forEach(function (p) { if (p.uid === uid) land = p.country; });
    return (table[land] || {}).own || [];
  }
  // The one standing in for this unit, building or improvement, or null.
  function specialOf(uid, kind, base) {
    return specialsOf(uid).filter(function (x) {
      if (x.kind !== kind || x.base !== base) return false;
      if (!x.from) return true;                    // else once they know the technology it waits for
      var knows = uid === S.empire.uid ? (S.empire.techs || {}).researched : ((S.rivals || []).filter(function (p) { return p.uid === uid; })[0] || {}).techs;
      return Array.isArray(knows) && knows.indexOf(x.from) >= 0;
    })[0] || null;
  }
  function hasSpecial(uid, id) { return specialsOf(uid).some(function (x) { return x.id === id; }); }
  function unitAs(type, uid) { var own = specialOf(uid, "unit", type); return own && own.id; }
  // A building by its owner's name for it: { name, desc, sp } (sp: the special standing in for it).
  function buildingOf(id, uid) {
    var spec = (S.rules.buildings || {})[id] || {}, sp = specialOf(uid, "building", id);
    if (S.empire && uid === S.empire.uid) return { name: spec.name, desc: spec.desc, sp: sp && sp.id };
    var usual = spec.usual || spec;
    return { name: sp ? sp.name : usual.name, desc: sp ? (usual.desc || "") + " " + sp.extra : usual.desc, sp: sp && sp.id };
  }

  // "Replaces the Monument.", for your country's own building; null for any other.
  function replacesLine(kind, id) {
    var usual = kind === "building" && ((S.rules.buildings || {})[id] || {}).usual;
    return usual ? el("div", "replaces", T("build.replaces", { building: usual.name })) : null;
  }

  // A citizen at work: a small person (head and shoulders) on a round badge
  // in the tile's top-left corner. Clearer than the plain dot it replaced.
  function drawCitizen(ctx, cx, cy, s, hollow) {
    var r = Math.max(5, s * 0.24);
    var px = cx - s * 0.42, py = cy - s * 0.42;
    ctx.beginPath();
    ctx.arc(px, py, r, 0, 6.283);
    ctx.fillStyle = hollow ? "rgba(10,15,22,.45)" : "rgba(10,15,22,.85)";
    ctx.fill();
    ctx.lineWidth = Math.max(1, s * 0.05);
    ctx.strokeStyle = hollow ? "rgba(244,248,255,.75)" : "#f4f8ff";
    if (hollow) ctx.setLineDash([r * 0.55, r * 0.4]);
    ctx.stroke();
    ctx.setLineDash([]);
    // The person: a head, and shoulders cut off by the badge's lower edge.
    ctx.save();
    ctx.beginPath();
    ctx.arc(px, py, r - ctx.lineWidth * 0.6, 0, 6.283);
    ctx.clip();
    ctx.fillStyle = hollow ? "rgba(244,248,255,.55)" : "#f4f8ff";
    ctx.beginPath();
    ctx.arc(px, py - r * 0.24, r * 0.3, 0, 6.283);
    ctx.fill();
    ctx.beginPath();
    ctx.ellipse(px, py + r * 0.68, r * 0.6, r * 0.5, 0, 0, 6.283);
    ctx.fill();
    ctx.restore();
  }

  // 0.56.11: Cultural Missions. {done, renown} for the city of `uid` at q,r.
  function missionAt(uid, q, r) {
    var m = S.missions || {}, mine = S.empire && uid === S.empire.uid;
    var done = (m.done || []).indexOf(uid + ":" + q + "," + r) !== -1;
    return { done: done, renown: ((m.renown || {})[mine ? "own" : "foreign"]) || 0 };
  }
  function envoySelected() {
    if (!(selectedUnit && S.empire)) return false;
    var u = (S.empire.units || []).filter(function (x) { return x.id === selectedUnit; })[0];
    return !!(u && ((S.rules.units || {})[u.type] || {}).role === "envoy");
  }
  // A small pill centred above the city, clear of its circle and its name:
  // gold with the renown it pays while open, slate with a tick once done.
  function drawMissionBadge(ctx, cx, cy, m) {
    var h = Math.max(11, HEX * 0.30), y = cy - HEX * 0.44 - h * 0.62;
    var label = m.done ? "" : "+" + m.renown;
    ctx.save();
    ctx.globalAlpha = 1;
    ctx.font = "700 " + Math.round(h * 0.66) + "px system-ui";
    var w = m.done ? h * 1.25 : Math.max(h * 1.6, ctx.measureText(label).width + h * 0.7);
    function pill() {
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(cx - w / 2, y - h / 2, w, h, h / 2);
      else ctx.rect(cx - w / 2, y - h / 2, w, h);
    }
    ctx.shadowColor = "rgba(0,0,0,.45)"; ctx.shadowBlur = Math.max(2, h * 0.25); ctx.shadowOffsetY = 1;
    pill(); ctx.fillStyle = m.done ? "#55606f" : "#e6bd55"; ctx.fill();
    ctx.shadowColor = "transparent";
    ctx.lineWidth = 1; ctx.strokeStyle = m.done ? "rgba(255,255,255,.25)" : "rgba(60,40,5,.55)"; pill(); ctx.stroke();
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    if (m.done) {
      ctx.strokeStyle = "#eef2f7"; ctx.lineWidth = Math.max(1.3, h * 0.13); ctx.lineCap = "round"; ctx.lineJoin = "round";
      ctx.beginPath(); ctx.moveTo(cx - h * 0.22, y + h * 0.02); ctx.lineTo(cx - h * 0.05, y + h * 0.18); ctx.lineTo(cx + h * 0.24, y - h * 0.16);
      ctx.stroke();
    } else {
      ctx.fillStyle = "#2b1e05";
      ctx.fillText(label, cx, y + 0.5);
    }
    ctx.restore();
  }

  // While a city's open: a head on every tile it could work. Clicking one puts a
  // citizen there. White is the city's own choice, gold with a lock is yours.
  function drawHead(ctx, k, kind, x, y, r) {
    var hot = hotHead === k, m = ctx.getTransform(), dark = "#11151c";
    heads.push(V3 ? { k: k, x: m.a * x + m.e, y: m.d * y + m.f, r: m.a * (r + 3) } : { k: k, x: x, y: y, r: r + 3 });   // the flat map's are where they are on the land
    var face = kind === "locked" ? "#f0c24b" : kind === "on" ? "#f4f8ff" : "rgba(17,21,28,.72)";
    var ink = kind === "free" || kind === "other" ? "#f4f8ff" : dark;
    ctx.save();
    ctx.translate(x, y);
    if (hot) ctx.scale(1.14, 1.14);
    ctx.globalAlpha = hot || kind === "on" || kind === "locked" ? 1 : 0.78;
    ctx.beginPath(); ctx.arc(0, 0, r, 0, 6.283);
    ctx.fillStyle = face; ctx.fill();
    ctx.lineWidth = r * 0.16;
    ctx.strokeStyle = kind === "free" || kind === "other" ? "#f4f8ff" : dark;
    if (kind === "free") ctx.setLineDash([r * 0.42, r * 0.3]);
    ctx.stroke(); ctx.setLineDash([]);
    ctx.save();
    ctx.beginPath(); ctx.arc(0, 0, r * 0.88, 0, 6.283); ctx.clip();
    ctx.fillStyle = ink;
    ctx.beginPath(); ctx.arc(0, -r * 0.24, r * 0.3, 0, 6.283); ctx.fill();
    ctx.beginPath(); ctx.ellipse(0, r * 0.68, r * 0.58, r * 0.5, 0, 0, 6.283); ctx.fill();
    ctx.restore();
    if (kind === "locked") {
      ctx.translate(r * 0.8, r * 0.62);
      ctx.beginPath(); ctx.arc(0, -r * 0.16, r * 0.2, Math.PI, 0);
      ctx.lineWidth = r * 0.32; ctx.strokeStyle = dark; ctx.stroke();
      ctx.beginPath(); ctx.rect(-r * 0.4, -r * 0.2, r * 0.8, r * 0.62); ctx.fillStyle = dark; ctx.fill();
      ctx.beginPath(); ctx.arc(0, -r * 0.16, r * 0.2, Math.PI, 0);
      ctx.lineWidth = r * 0.13; ctx.strokeStyle = "#fff"; ctx.stroke();
      ctx.beginPath(); ctx.rect(-r * 0.29, -r * 0.12, r * 0.58, r * 0.43); ctx.fillStyle = "#fff"; ctx.fill();
    }
    ctx.restore();
  }
  // {tile: "locked" | "on" | "free" | "other"} for the open city; "other" is worked by another city of yours.
  function headKinds() {
    var out = {}, ci = workCity && workCityInfo();
    if (!ci) return out;
    var c = S.empire.cities.filter(function (x) { return x.id === workCity; })[0] || {};
    (ci.workable || []).forEach(function (k) { out[k] = "free"; });
    (ci.movable || []).forEach(function (k) { out[k] = "other"; });
    (c.worked || []).forEach(function (k) { out[k] = "on"; });
    (ci.locked || []).forEach(function (k) { out[k] = "locked"; });
    return out;
  }
  function headAt(px, py) {
    var best = null, d0 = 1;
    if (!V3) { px = (px - view.x) / view.scale; py = (py - view.y) / view.scale; }
    heads.forEach(function (h) {
      var d = Math.hypot(px - h.x, py - h.y) / h.r;
      if (d <= d0) { d0 = d; best = h; }
    });
    return best && best.k;
  }
  function setHot(k) {
    if (k === hotHead) return;
    hotHead = k;
    $("map").style.cursor = k ? "pointer" : "";
    draw();
  }
  function clickHead(k) {
    var kind = headKinds()[k];
    if (kind) send({ action: "set_worked", cityId: workCity, q: S.map.tiles[k].q, r: S.map.tiles[k].r, on: kind !== "locked" });
  }

  function drawWorked(ctx, cx, cy, s) {
    ctx.save();
    hexPath(ctx, cx, cy, s - 0.6);
    ctx.fillStyle = "rgba(255,255,255,.14)";
    ctx.fill();
    drawCitizen(ctx, cx, cy, s, false);
    ctx.restore();
  }

  // What a tile pays, as the top bar's own icons, with the number on the icon when it is more than 1.
  // Each has a solid dark edge, so it shows on any land.
  // [yield, width of its drawing in the 16-unit box, its size: the solid gear looks bigger than the rest]
  var YIELD_ICONS = [["food", 9, 1.05], ["prod", 14.8, 0.86], ["gold", 12.4, 0.92], ["culture", 10.8, 1], ["science", 11.6, 1], ["renown", 15.6, 0.95]];
  var yieldPics = {};
  function yieldPic(kind) {
    if (yieldPics[kind]) return yieldPics[kind].pic;
    var hold = yieldPics[kind] = { pic: null }, box = el("span", "ymap y-" + (kind === "science" ? "sci" : kind)), dot = el("i", "ydot"), im = new Image();
    box.style.cssText = "position:absolute;visibility:hidden"; box.appendChild(dot); document.body.appendChild(box);
    var url = /^url\("(.*)"\)$/.exec(getComputedStyle(dot).backgroundImage);
    box.remove();
    im.onload = function () {          // 128 px for the icon, 16 around it for the edge
      var c = document.createElement("canvas"), e = document.createElement("canvas"), x = c.getContext("2d"), y = e.getContext("2d"), a;
      c.width = c.height = e.width = e.height = 160;
      y.drawImage(im, 16, 16, 128, 128); y.globalCompositeOperation = "source-in"; y.fillStyle = "#11151c"; y.fillRect(0, 0, 160, 160);
      for (a = 0; a < 24; a++) x.drawImage(e, Math.cos(a * 0.2618) * 11, Math.sin(a * 0.2618) * 11);
      x.drawImage(im, 16, 16, 128, 128);
      hold.pic = c;
      draw();
    };
    if (url) im.src = url[1].replace(/\\"/g, '"');
    return null;
  }
  // "\u00bd" or "1\u00bd" for the half points land beside a natural wonder pays; "" for anything else.
  function halfOf(kind, n) {
    if (kind !== "science" && kind !== "culture" && kind !== "renown" || !(n > 0) || n % 1 !== 0.5) return "";
    return (n > 1 ? Math.floor(n) : "") + "\u00bd";
  }
  // Centred on x,y; h is the height of an icon, room the width there is.
  function drawYields(ctx, t, x, y, h, room, again) {
    if (!again) h *= 1.14;
    var out = tileSummary(t), gap = h * 0.26, w = 0, list = [];
    YIELD_ICONS.forEach(function (k) {
      var half = halfOf(k[0], out[k[0]]), n = Math.round(out[k[0]] || 0);
      if (n < 1 && !half) return;
      list.push({ kind: k[0], text: half || (n > 1 ? String(n) : ""), w: k[1] / 16 * h * k[2], size: k[2], at: half ? 1.12 : 0.98, font: "800 " + h * (half ? 0.84 : 0.66) + "px system-ui, sans-serif" });
    });
    if (!list.length) return;
    ctx.save();
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.lineJoin = "round"; ctx.imageSmoothingQuality = "high";
    list.forEach(function (e, i) {
      ctx.font = e.font;
      e.all = e.w + (e.text ? ctx.measureText(e.text).width * 0.45 + (e.at - 0.98) * e.w : 0);
      w += e.all + (i ? gap : 0);
    });
    if (w > room * 1.01) { ctx.restore(); drawYields(ctx, t, x, y, h * room / w, room, true); return; }
    x -= w / 2;
    list.forEach(function (e) {
      var pic = yieldPic(e.kind), u = h * 1.25 * e.size;
      if (pic) ctx.drawImage(pic, x + e.w / 2 - u / 2, y - u / 2, u, u);
      if (e.text) {
        ctx.font = e.font;
        ctx.strokeStyle = "#11151c"; ctx.lineWidth = h * 0.18; ctx.strokeText(e.text, x + e.w * e.at, y + h * 0.3);
        ctx.fillStyle = "#fff"; ctx.fillText(e.text, x + e.w * e.at, y + h * 0.3);
      }
      x += e.all + gap;
    });
    ctx.restore();
  }

  function mapPixelSize() {
    return { w: Math.sqrt(3) * HEX * (S.map.width + 1),
             h: 1.5 * HEX * (S.map.height + 1) };
  }

  // Scale at which the whole map fits in the pane. Also the zoom-out limit.
  function fitScale(canvas) {
    var m = mapPixelSize();
    return Math.max(Math.min(canvas.width / m.w, canvas.height / m.h), lap() ? canvas.width / (0.88 * lap()) : 0);
  }

  // The panel floats over the map's right side: the width left of it, so "the
  // middle" is the middle of what you can see.
  function openWidth(canvas) {
    var panel = $("panel"), full = canvas.clientWidth;
    if (!panel || !full || !panel.offsetWidth) return canvas.width;
    return canvas.width * Math.max(0.4, panel.offsetLeft / full);
  }

  // The home card's picture: a wide strip of land around your capital. On the 3-D
  // map the camera steps over there for one frame, without units, borders or labels,
  // and back before anything is shown. The flat map gives a strip of what's on screen.
  var pictureAt = 0, PIC_W = 1100, PIC_H = 220;
  function sendMapPicture() {
    var canvas = $("map"), now = Date.now(), seat = S.empire && (S.empire.cities || [])[0];
    if (now - pictureAt < 20000 || S.practice || S.status !== "active" || !view.inited || !canvas.width || !seat) return;
    if (V3 ? V3.W.left() || V3.R.cam.dist > 28 : landMode || pickSite || workCity || yieldView || view.scale < 0.42) return;
    pictureAt = now;
    try {
      var out = document.createElement("canvas"), pen = out.getContext("2d"), w, h;
      out.width = PIC_W; out.height = PIC_H;
      if (V3) {
        var g = V3.canvas, cam = V3.R.cam, was = [cam.x, cam.z, cam.dist, cam.pitch];
        // The most built-up city, aimed at the middle of its buildings. A young town is
        // aimed at itself, and closer; a big one gets more room.
        var own = [], t = null, mid = null, near = -1;
        [V3.btiles, V3.wtiles].forEach(function (m) {
          for (var k in m) if (m[k].uid === S.empire.uid && V3.W.tiles[k]) own.push(V3.W.tiles[k]);
        });
        S.empire.cities.forEach(function (c) {
          var p = V3.W.tiles[c.q + "," + c.r], n = 0, x = 0, z = 0;
          if (!p) return;
          var L = V3.R.wide;
          own.forEach(function (o) { var ox = L ? o.x + L * Math.round((p.x - o.x) / L) : o.x; if (Math.hypot(ox - p.x, o.z - p.z) < 6) { n++; x += ox; z += o.z; } });
          if (n > near) { near = n; t = p; mid = n ? { x: x / n, z: z / n } : p; }
        });
        if (!t) return;
        var big = Math.min(1, near / 8), d = 8 + 6 * big;
        t = { x: t.x + (mid.x - t.x) * big, z: t.z + (mid.z - t.z) * big };
        var back = Math.max(1, 1.73 * g.height / g.width);     // a narrow window: step back to fit as much in
        try {
          cam.x = t.x - 0.2 * d; cam.z = t.z + 0.083 * d; cam.dist = d * back; cam.pitch = 0.43;
          V3.R.draw(true);
          w = Math.min(g.width, g.height * 1.73); h = w * PIC_H / PIC_W;
          pen.drawImage(g, (g.width - w) / 2, g.height * (0.5 - (0.155 - 0.03 * big) / back) - h / 2, w, h, 0, 0, PIC_W, PIC_H);
        } finally {
          cam.x = was[0]; cam.z = was[1]; cam.dist = was[2]; cam.pitch = was[3];
          V3.R.draw();
        }
      } else {
        var open = openWidth(canvas);
        w = open * 0.9; h = w * PIC_H / PIC_W;
        pen.drawImage(canvas, (open - w) / 2, (canvas.height - h) / 2, w, h, 0, 0, PIC_W, PIC_H);
      }
      send({ action: "map_picture", image: out.toDataURL("image/jpeg", 0.84) });
    } catch (e) {}
  }

  function fitView(canvas) {
    // The first draw can land before the canvas has been laid out. Fitting to a
    // zero-sized canvas gives scale 0 and an invisible map, so stay uninitialised
    // and let the next draw do it properly.
    if (!S || !S.map || !canvas.width || !canvas.height) return;
    var capital = S.empire && S.empire.cities && S.empire.cities[0];
    var ct = capital && S.map.tiles[capital.q + "," + capital.r];
    var dpr = window.devicePixelRatio || 1;
    if (ct) {
      // Big maps are unreadable when fitted whole, so open on your capital with
      // about 14 hexes across, the way a Civ game starts.
      var wanted = canvas.width / (Math.sqrt(3) * HEX * 14);
      view.scale = Math.max(fitScale(canvas), Math.min(1.6 * dpr, wanted));
      var c = hexCenter(ct.col, ct.row);
      view.x = openWidth(canvas) / 2 - c.x * view.scale;
      view.y = canvas.height / 2 - c.y * view.scale;
    } else {
      var m = mapPixelSize();
      var open = openWidth(canvas);
      view.scale = lap() ? fitScale(canvas) : Math.min(open / m.w, canvas.height / m.h, 1.6 * dpr);
      view.x = (open - m.w * view.scale) / 2;
      view.y = (canvas.height - m.h * view.scale) / 2;
    }
    view.inited = true;
  }

  function colorForUid(uid) {
    if (!uid) return null;
    if (S.empire && uid === S.empire.uid) return PLAYER_COLORS[0];
    var rivals = S.rivals || [];
    for (var i = 0; i < rivals.length; i++) {
      if (rivals[i].uid !== uid) continue;
      var at = (rivals[i].slot + 1) % PLAYER_COLORS.length;
      if (at) return PLAYER_COLORS[at];
      // The sixth seat came round to your own color: it takes the one nobody has.
      return PLAYER_COLORS.filter(function (c, k) {
        return k && !rivals.some(function (r) { return r.uid !== S.uid && (r.slot + 1) % PLAYER_COLORS.length === k; });
      })[0] || PLAYER_COLORS[1];
    }
    return "#8899aa";
  }

  function fogMaps() {
    var explored = {}, visible = {}, known = {};
    if (!S || !S.empire || viewFinalMap) {
      if (S && S.map) Object.keys(S.map.tiles).forEach(function (k) {
        explored[k] = visible[k] = known[k] = 1;
      });
      return { explored: explored, visible: visible, known: known };
    }
    (S.empire.explored || []).forEach(function (k) { explored[k] = known[k] = 1; });
    (S.visibleTiles || []).forEach(function (k) { visible[k] = known[k] = 1; });
    return { explored: explored, visible: visible, known: known };
  }

  // Land tonight's upkeep would release if the day ended now pulses red. It is
  // drawn on its own canvas over the map, once per display frame, and only the
  // at-risk tiles: redrawing the whole map for each frame made it stutter. The
  // loop stops as soon as nothing is at risk.
  var riskFrame = null;
  function riskPulse(on) {
    if (on && !riskFrame) riskFrame = requestAnimationFrame(drawRisk);
    if (!on) {
      if (riskFrame) cancelAnimationFrame(riskFrame);
      riskFrame = null;
      clearRisk();
    }
  }

  function riskCanvas() {
    var c = $("riskLayer"), base = $("map");
    if (!c || !base) return null;
    if (c.width !== base.width || c.height !== base.height) {
      c.width = base.width; c.height = base.height;
    }
    return c;
  }

  function clearRisk() {
    var c = riskCanvas();
    if (c) c.getContext("2d").clearRect(0, 0, c.width, c.height);
  }

  function drawRisk(now) {
    riskFrame = null;
    var risk = (S && S.upkeepRisk) || [];
    var c = riskCanvas();
    if (!risk.length || !c || !S.map) { clearRisk(); return; }
    var ctx = c.getContext("2d");
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, c.width, c.height);
    if (!V3) ctx.setTransform(view.scale, 0, 0, view.scale, view.x, view.y);
    // A smooth breath, about one every 1.6 seconds.
    var pulse = 0.5 - 0.5 * Math.cos((now || 0) * 2 * Math.PI / 1600);
    var fill = "rgba(230, 40, 40, " + (0.12 + 0.36 * pulse).toFixed(3) + ")";
    var line = "rgba(255, 90, 90, " + (0.45 + 0.55 * pulse).toFixed(3) + ")";
    risk.forEach(function (k) {
      var rt = S.map.tiles[k];
      if (!rt) return;
      if (V3) {
        if (!V3.W.tiles[k] || !ring3(ctx, V3.W.tiles[k], 0.05)) return;
      } else {
        var rc = hexNear(rt, midX());
        hexPath(ctx, rc.x, rc.y, HEX - 1.5);
      }
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.strokeStyle = line;
      ctx.lineWidth = 2;
      ctx.stroke();
    });
    riskFrame = requestAnimationFrame(drawRisk);
  }

  // -- the tilted map --------------------------------------------------------
  // map3d.js draws, world3d.js builds the scene from S, and this part is the bridge:
  // the camera, what lies over the land (badges, names, outlines, routes) and clicks.
  // The land is on its own canvas (#map3d) under #map, which stays clear and carries
  // everything flat. Without WebGL2 (or with "map_3d": false) the flat map draws as before.
  var V3 = null;            // null: not tried yet; false: use the flat map
  var resets3 = 0;
  var no3d = false;         // this computer can't draw it well: "3D view" can't be picked

  // Signs for buildings and wonders on the zoomed-out map, on a 24 x 24 grid:
  // what it mostly gives (its colour), then its lines. A trailing "!" fills the shape.
  var SIGN_COLORS = { food: "#8fd672", science: "#79b8f5", gold: "#f3c84e", culture: "#c39af5", prod: "#f39a62", guard: "#ee8379", scout: "#a9bdd3" };
  var SIGNS = {
    granary: ["food", "M12 21V8M12 12c-3 0-4.500-1.500-4.500-4 3 0 4.500 1.500 4.500 4zM12 12c3 0 4.500-1.500 4.500-4-3 0-4.500 1.500-4.500 4zM12 17c-3 0-4.500-1.500-4.500-4 3 0 4.500 1.500 4.500 4zM12 17c3 0 4.500-1.500 4.500-4-3 0-4.500 1.500-4.500 4zM12 8c-1.600-1.600-1.600-3.400 0-5 1.600 1.600 1.600 3.400 0 5z"],
    library: ["science", "M12 7c-2-1.600-5-2-8-1.700v12.500c3-.3 6 .2 8 1.700 2-1.500 5-2 8-1.700V5.300C17 5 14 5.400 12 7zM12 7v12.500"],
    workshop: ["prod", "M5 20l8.500-8.500M10 6.500l4-3 6.500 6.500-3 4z"],
    aqueduct: ["food", "M3 6h18M3 10h18M5 10v10M12 10v10M19 10v10M5 16a3.500 3.500 0 0 1 7 0M12 16a3.500 3.500 0 0 1 7 0"],
    market: ["gold", "M4 10l1.500-5h13L20 10M4 10a2.600 2.600 0 0 0 5.300 0 2.600 2.600 0 0 0 5.400 0 2.600 2.600 0 0 0 5.300 0M5.500 13v7h13v-7"],
    bank: ["gold", "M3.500 9.500L12 4l8.500 5.500zM6 10v7M10 10v7M14 10v7M18 10v7M3.500 20h17"],
    mint: ["gold", "M12 4a8 8 0 1 0 .01 0zM12 8.500a3.500 3.500 0 1 0 .01 0z"],
    monument: ["culture", "M10 18L11 6l1-3 1 3 1 12M6 21h12M8 18h8"],
    amphitheater: ["culture", "M3 7a9 11 0 0 0 18 0M7.500 7a4.500 6 0 0 0 9 0M3 7h4.500M16.500 7H21M9 21h6"],
    stock_exchange: ["gold", "M4 4v16h16M7.500 15l4-4.500 3 2.500L20 6.500M15.500 6.500H20V11"],
    hall_of_records: ["culture", "M7 3.500h11v14.500a2.500 2.500 0 0 1-2.500 2.500H6A2.500 2.500 0 0 0 8 18V3.500M11 8h4.500M11 12h4.500"],
    archive: ["culture", "M4 4.500h16v5H4zM5.500 9.500V20h13V9.500M9.500 13.500h5"],
    royal_gallery: ["culture", "M3.500 5h17v14h-17zM6.500 16l4-5 3 3.500 2-2 2.500 3.500M15.500 8.500h.01"],
    museum: ["culture", "M8 3.500h8M9.500 3.500c0 3-4 4-4 8.500 0 4 3 6 4 8h5c1-2 4-4 4-8 0-4.500-4-5.500-4-8.500M6 11h12M6.500 15h11"],
    opera_house: ["culture", "M9 17.500V5l10-2v12.500M9 17.500a2.700 2.700 0 1 1-5.400 0 2.700 2.700 0 0 1 5.400 0zM19 15.500a2.700 2.700 0 1 1-5.400 0 2.700 2.700 0 0 1 5.400 0z"],
    hospital: ["food", "M9.500 4h5v5.500H20v5h-5.500V20h-5v-5.500H4v-5h5.500z!"],
    healing_temple: ["culture", "M3.500 9.500L12 4l8.500 5.500zM6 10v8M18 10v8M3.500 20.500h17M12 12v6M9 15h6"],
    walls: ["guard", "M4 20V5h3.500v3h3V5h3v3h3V5H20v15zM9.500 20v-4a2.500 2.500 0 0 1 5 0v4"],
    watchtower: ["scout", "M2.500 12C5 7.500 8.500 5.500 12 5.500s7 2 9.500 6.500c-2.500 4.500-6 6.500-9.500 6.500S5 16.500 2.500 12zM12 9a3 3 0 1 0 .01 0z"],
    intel_bureau: ["guard", "M3 11h18M6.500 11L8 5h8l1.500 6M7.500 14a2.700 2.700 0 1 0 .01 0zM16.500 14a2.700 2.700 0 1 0 .01 0zM10.200 16.500h3.600"],
    survey_office: ["scout", "M12 3.500a8.500 8.500 0 1 0 .01 0zM15.500 8.500l-2 5-5 2 2-5z"],
    satellite: ["scout", "M5 9a8 8 0 0 0 10 10zM10 14l5-5M15 9h.01M14 4a6 6 0 0 1 6 6M8 18l-2 3h7"],
    observatory: ["science", "M4 13.500L16 6l2.500 4L6 17zM17 4.500l3.500 5.500M11.500 14.500L8 21M12.500 14l4 7"],
    research_lab: ["science", "M9 3.500h6M10 3.500v6L4.500 19a1.200 1.200 0 0 0 1 1.500h13a1.200 1.200 0 0 0 1-1.500L14 9.500v-6M7.500 15h9"],
    consulate: ["scout", "M6 21V4M6 4.500c4-2 7 2 12 0v9c-5 2-8-2-12 0"],
    great_library: ["", "M12 7c-2-1.600-5-2-8-1.700v12.500c3-.3 6 .2 8 1.700 2-1.500 5-2 8-1.700V5.300C17 5 14 5.400 12 7zM12 7v12.500"],
    pyramid_of_retention: ["", "M2.500 19.500L11.500 5l9.500 14.500zM11.500 5l3 14.500"],
    hanging_gardens: ["", "M4 20h16M6 20v-5h12v5M8.500 15v-4.500h7V15M12 10.500V7M12 7c-3 0-4-1.500-4-3.500 3 0 4 1.500 4 3.500zM12 7c3 0 4-1.500 4-3.500-3 0-4 1.500-4 3.500z"],
    the_metronome: ["", "M3 20h18M5 20v-6l1.500-3L8 14v6M9.500 20V9L12 3.500 14.500 9v11M16 20v-6l1.500-3 1.500 3v6"],
    colossus: ["", "M12 6.500a2 2 0 1 0-.01 0zM12 7v7M12 14l-3 7M12 14l3 7M12 9l5.500-4.500M12 9l-4 4.500M17.500 4.500V2.500"],
    oracle_of_recall: ["", "M4 9c2-3.500 5-5 8-5s6 1.500 8 5zM6 9.500V18M12 9.500V18M18 9.500V18M3.500 20.500h17"],
    big_ben: ["", "M8.500 21V8L12 3l3.500 5v13zM12 9.500a2.500 2.500 0 1 0 .01 0zM6.500 21h11"],
    helix_institute: ["", "M2.500 9.500L12 5l9.500 4.500L12 14zM6.500 11.500V16c3 2.500 8 2.500 11 0v-4.500M21.500 9.500V15"],
    grand_forum: ["", "M3.500 8a8.500 3 0 1 0 17 0 8.500 3 0 1 0-17 0zM3.500 8v9a8.500 3.500 0 0 0 17 0V8M8 13.500v3.500M12 14.200v3.500M16 13.500v3.500"],
    mappa_mundi: ["", "M12 2.500c3 2.500 4 5.500 4 9v5H8v-5c0-3.500 1-6.500 4-9zM8 12l-3 4v3l3-2.500M16 12l3 4v3l-3-2.500M12 9.500h.01M12 19v2.500"],
    sydney_opera_house: ["", "M2.500 18.500h19M4 18.500C4 13 6 9.500 10 7.500c.5 4 0 8-2 11M9.500 18.500c.5-6.500 3-11 7-13.500.8 5 .3 9.500-2.500 13.500M15.500 18.500c.5-3.500 2-6 5-7.500.3 3-.2 5.500-1.500 7.500"],
    pentagon: ["", "M12 3l9 6.700-3.400 10.600H6.400L3 9.700zM12 8.500l4 3-1.500 4.700h-5L8 11.500z"],
    transcontinental_railway: ["", "M6.500 4h11v11.500h-11zM6.500 10h11M9.500 13h.01M14.500 13h.01M8.500 15.500L5.500 21M15.500 15.500l3 5.500M7.500 18.500h9"],
    meridian_observatory: ["", "M4 14a8 8 0 0 1 16 0zM3 17.500h18M12 6l3.500-3M10 14l3-8"]
  };
  function drawSign(ctx, id, wonder, r, done) {
    var s = SIGNS[id], col = wonder ? "#ffd76a" : s ? SIGN_COLORS[s[0]] : "#cfd6e0", k = r * 1.36 / 24, d, fill;
    ctx.beginPath(); ctx.arc(0, 0, r, 0, 6.283); ctx.fillStyle = wonder ? "#ffd76a" : "rgba(10,13,18,.88)"; ctx.fill();
    ctx.strokeStyle = wonder ? "rgba(10,13,18,.88)" : col; ctx.lineWidth = r * 0.13;
    if (!done) ctx.setLineDash([r * 0.42, r * 0.3]);
    ctx.stroke(); ctx.setLineDash([]);
    if (!s) return;
    d = s[1]; fill = d.slice(-1) === "!"; if (fill) d = d.slice(0, -1);
    ctx.save(); ctx.scale(k, k); ctx.translate(-12, -12); ctx.lineCap = ctx.lineJoin = "round"; ctx.lineWidth = 2.1;
    ctx.strokeStyle = ctx.fillStyle = wonder ? "#1c1606" : "#fff";
    var p = SIGNS[id][2] || (SIGNS[id][2] = new Path2D(d));
    if (fill) ctx.fill(p); ctx.stroke(p); ctx.restore();
  }

  // ---------- the overview map in the corner ----------
  // The land you know, whose it is, the cities, and what's on screen now. Drawn once
  // for each new state; only the frame moves with the camera.
  var OV_COLORS = { ocean: "#1d4f82", coast: "#3f9fb4", grassland: "#7fae48", plains: "#b9b25c", desert: "#e0c98a", tundra: "#d3d8d3", savanna: "#c4ab4e",
    badlands: "#cf8752", marsh: "#6d9a63", forest: "#447a38", hills: "#94a85a", highland: "#a4ab74", mountain: "#8b857d" };
  // The same map in the painted styles' colours, with a pen line along the shore.
  var OV_STYLES = {
    watercolor: { paper: "#f6f1e4", fog: "rgba(246,241,228,.42)", pen: "rgba(70,60,80,.45)", wide: 0.2,
      colors: { ocean: "#4f86c6", coast: "#7cc6d6", grassland: "#a3cf6e", plains: "#d9d07f", desert: "#f0dcaa", tundra: "#e6eae4", savanna: "#dcc678",
        badlands: "#e3a77c", marsh: "#93bf92", forest: "#6fa862", hills: "#b7cc82", highland: "#c6c79a", mountain: "#aba7a6" } },
    parchment: { paper: "#e6d3a8", fog: "rgba(230,211,168,.45)", pen: "rgba(62,36,18,.85)", wide: 0.34,
      colors: { ocean: "#cfcfb0", coast: "#a9c2ae", grassland: "#c3c98a", plains: "#e0c57c", desert: "#ecd9ab", tundra: "#dcd8c2", savanna: "#d0ab6b",
        badlands: "#d29a70", marsh: "#9fb893", forest: "#98a873", hills: "#c4c083", highland: "#cdb68a", mountain: "#a8957a" } },
    woodblock: { paper: "#efe3c4", fog: "rgba(239,227,196,.45)", pen: "rgba(22,27,42,.85)", wide: 0.3,
      colors: { ocean: "#33597c", coast: "#8db7bd", grassland: "#9db27a", plains: "#d8bd72", desert: "#ead2a0", tundra: "#cfd4c6", savanna: "#cda562",
        badlands: "#c9805c", marsh: "#79a08e", forest: "#76966a", hills: "#a6b67a", highland: "#bda981", mountain: "#7f8a99" } },
    night: { paper: "#0f1626", fog: "rgba(10,15,28,.55)", pen: "rgba(150,180,220,.45)", wide: 0.2,
      colors: { ocean: "#0d1f3f", coast: "#1c4060", grassland: "#2f4f45", plains: "#5a5a45", desert: "#6e6650", tundra: "#5f6b7c", savanna: "#5e5540",
        badlands: "#664a42", marsh: "#2b4c4a", forest: "#203f3a", hills: "#3d5548", highland: "#4d544f", mountain: "#59606e" } }
  };
  var OV_W = 210, OV_H = 126;
  var ov = { state: null, pic: null, shut: false };
  try { ov.shut = localStorage.getItem("re_overview") === "0"; } catch (err) {}
  function overview() {
    var box = $("overview"), c = $("overviewMap");
    if (!box || !V3 || !S.map) { if (box) { box.hidden = true; $("overviewBtn").hidden = true; $("mapDock").classList.add("shut"); } return; }
    var W = V3.W, dpr = window.devicePixelRatio || 1, sw, sh, k, bx, i0, L = V3.R.wide, mid = 0;
    var fold = $("overviewBtn");
    var small = window.innerWidth < 760 || window.innerHeight < 480;      // no room for the picture
    box.hidden = ov.shut || small; fold.hidden = small; $("mapDock").classList.toggle("shut", box.hidden); fold.className = "ghost dock-ib" + (ov.shut ? " shut" : "");
    fold.setAttribute("data-tip", X(ov.shut ? "Show map" : "Hide map"));
    if (box.hidden) return;
    // Cropped to the land you know, but never closer than 16 tiles or so.
    if (ov.boxOf !== S || ov.final !== viewFinalMap) {
      bx = [1e9, 1e9, -1e9, -1e9];
      // A looping map is drawn with your capital in the middle.
      if (L) { var hub = S.empire && ((S.empire.cities || [])[0] || (S.empire.units || [])[0]), ho = hub && W.tiles[hub.q + "," + hub.r]; mid = ho ? ho.x : L / 2; }
      for (i0 in V3.known) { var wo = W.tiles[i0], wx = wo && (L ? wo.x + L * Math.round((mid - wo.x) / L) : wo.x); if (wo) bx = [Math.min(bx[0], wx), Math.min(bx[1], wo.z), Math.max(bx[2], wx), Math.max(bx[3], wo.z)]; }
      if (bx[0] > bx[2]) bx = [0, 0, W.w, W.d];
      [[0, 27], [1, 19]].forEach(function (m) { var g = (m[1] - (bx[m[0] + 2] - bx[m[0]])) / 2; if (g > 0) { bx[m[0]] -= g; bx[m[0] + 2] += g; } });
      // Always the same shape, so the panel stays put as you explore.
      sw = Math.max(bx[2] - bx[0] + 4, (bx[3] - bx[1] + 4) * OV_W / OV_H); sh = sw * OV_H / OV_W;
      ov.box = [(bx[0] + bx[2] - sw) / 2, (bx[1] + bx[3] - sh) / 2, (bx[0] + bx[2] + sw) / 2, (bx[1] + bx[3] + sh) / 2]; ov.boxOf = S;
    }
    sw = ov.box[2] - ov.box[0]; sh = ov.box[3] - ov.box[1]; k = OV_W / sw;
    var w = Math.round(sw * k * dpr), h = Math.round(sh * k * dpr), q = k * dpr;
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; c.style.width = w / dpr + "px"; c.style.height = h / dpr + "px"; ov.state = null; }
    ov.k = k;
    if (ov.state !== S || ov.final !== viewFinalMap) {
      ov.state = S; ov.final = viewFinalMap;
      var pic = ov.pic = document.createElement("canvas"), x = pic.getContext("2d"), own = {}, key, o, t, i;
      pic.width = w; pic.height = h;
      var sty = OV_STYLES[V3.R.look];
      if (sty) { x.fillStyle = sty.paper; x.fillRect(0, 0, w, h); }
      x.setTransform(q, 0, 0, q, -ov.box[0] * q, -ov.box[1] * q);
      // Each tile once, or twice where a looping map shows it at both ends.
      function each(o, fn) { if (!L) return fn(); for (var s = Math.ceil((ov.box[0] - 2 - o.x) / L); o.x + s * L < ov.box[2] + 2; s++) { x.save(); x.translate(s * L, 0); fn(); x.restore(); } }
      function hex(o, r) { x.beginPath(); for (var a = 0; a < 6; a++) x.lineTo(o.x + r * Math.sin(a * 1.0472), o.z + r * Math.cos(a * 1.0472)); x.closePath(); }
      for (key in V3.known) {
        o = W.tiles[key]; t = S.map.tiles[key]; if (!o) continue;
        each(o, function () {
          hex(o, 1.06); x.fillStyle = (sty ? sty.colors : OV_COLORS)[t.terrain] || "#999"; x.fill();
          if (!V3.live[key]) { x.fillStyle = sty ? sty.fog : "rgba(24,32,44,.38)"; x.fill(); }
        });
        var ow = V3.st && V3.st.owner(key); if (ow) own[key] = ow.c;
      }
      for (key in own) { o = W.tiles[key]; each(o, function () { hex(o, 1.06); x.globalAlpha = 0.4; x.fillStyle = own[key]; x.fill(); x.globalAlpha = 1; }); }
      if (sty) {
        var wet = function (n) { var y = n && S.map.tiles[n.k]; return y && (y.terrain === "ocean" || y.terrain === "coast"); };
        x.lineWidth = sty.wide; x.lineCap = "round"; x.strokeStyle = sty.pen;
        for (key in V3.known) { o = W.tiles[key]; if (!o || wet(o)) continue;
          each(o, function () { o.n.forEach(function (n) { if (!n || !wet(n) || !V3.known[n.k]) return;
            var mx = (o.x + n.x) / 2, mz = (o.z + n.z) / 2, dx = (n.x - o.x) / 1.732, dz = (n.z - o.z) / 1.732;
            x.beginPath(); x.moveTo(mx - dz * 0.5, mz + dx * 0.5); x.lineTo(mx + dz * 0.5, mz - dx * 0.5); x.stroke(); }); }); }
      }
      // a line where someone's land ends
      x.lineWidth = 0.42; x.lineCap = "round";
      for (key in own) { o = W.tiles[key]; x.strokeStyle = own[key];
        each(o, function () { o.n.forEach(function (n) { if (n && own[n.k] === own[key]) return; if (!n) return;
          var mx = (o.x + n.x) / 2, mz = (o.z + n.z) / 2, dx = (n.x - o.x) / 1.732, dz = (n.z - o.z) / 1.732;
          x.beginPath(); x.moveTo(mx - dz * 0.5 - dx * 0.15, mz + dx * 0.5 - dz * 0.15); x.lineTo(mx + dz * 0.5 - dx * 0.15, mz - dx * 0.5 - dz * 0.15); x.stroke(); }); }); }
      for (key in V3.wtiles) { o = W.tiles[key]; if (o && V3.known[key] && (V3.live[key] || (S.empire && V3.wtiles[key].uid === S.empire.uid))) {
        each(o, function () { x.save(); x.translate(o.x, o.z); x.rotate(0.785); x.fillStyle = "#ffd76a"; x.strokeStyle = "#12161d"; x.lineWidth = 0.4; x.beginPath(); x.rect(-0.95, -0.95, 1.9, 1.9); x.fill(); x.stroke(); x.restore(); }); } }
      for (key in V3.city) { o = W.tiles[key]; if (!o) continue; i = V3.city[key];
        each(o, function () { x.beginPath(); x.arc(o.x, o.z, i.cap ? 1.75 : 1.3, 0, 6.283); x.fillStyle = colorForUid(i.uid) || "#ccc"; x.fill(); x.strokeStyle = "#fff"; x.lineWidth = 0.5; x.stroke(); }); }
    }
    var ctx = c.getContext("2d"), R = V3.R, u = openWidth($("map")) / Math.max(1, $("map").width), P = [[0, 0], [u, 0], [u, 1], [0, 1]].map(function (p) { return R.ground(p[0], p[1]); });
    ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.clearRect(0, 0, w, h); ctx.drawImage(ov.pic, 0, 0);
    if (P.every(Boolean)) {
      ctx.beginPath();
      var from = L ? Math.floor((ov.box[0] - Math.max(P[1][0], P[0][0])) / L) : 0, to = L ? Math.ceil((ov.box[2] - P[0][0]) / L) : 0;
      for (var lp = from; lp <= to; lp++) { P.forEach(function (p, j) { ctx[j ? "lineTo" : "moveTo"]((p[0] + lp * L - ov.box[0]) * q, (p[1] - ov.box[1]) * q); }); ctx.closePath(); }
      ctx.lineJoin = "round"; ctx.fillStyle = "rgba(255,255,255,.12)"; ctx.fill();
      ctx.strokeStyle = "rgba(8,12,18,.5)"; ctx.lineWidth = 3 * dpr; ctx.stroke(); ctx.strokeStyle = "rgba(255,255,255,.92)"; ctx.lineWidth = 1.3 * dpr; ctx.stroke();
    }
  }
  function overviewGo(e) {
    if (!V3) return;
    var r = $("overviewMap").getBoundingClientRect(), W = V3.W,
        x = (e.clientX - r.left) / ov.k + ov.box[0],
        a = aim3(V3.R.wide ? x : Math.max(0, Math.min(W.w, x)), Math.max(0, Math.min(W.d, (e.clientY - r.top) / ov.k + ov.box[1])));
    V3.R.cam.x = a.x; V3.R.cam.z = a.z; V3.moved = performance.now(); drawSoon3();
  }
  function bindOverview() {
    var c = $("overviewMap"), held = false;
    c.addEventListener("mousedown", function (e) { held = true; e.preventDefault(); overviewGo(e); });
    window.addEventListener("mousemove", function (e) { if (held) overviewGo(e); });
    window.addEventListener("mouseup", function () { held = false; });
    $("overviewBtn").onclick = function () { ov.shut = !ov.shut; try { localStorage.setItem("re_overview", ov.shut ? "0" : "1"); } catch (err) {} draw(); renderTileInfo(); };
  }

  var grabs = [];
  var hits3 = [];           // badges and names on screen: {x, y, w, h, k}, for clicks

  function map3d() {
    if (V3 !== null) return V3;
    V3 = false;
    try {
      if (window.RE_MAP3D === false || !window.M3 || !M3.World) return V3;
      pickPainter();
      var c = $("map3d"), R = c && M3.create(c);
      // A software renderer would crawl: those computers keep the flat map.
      no3d = !R || (/swiftshader|llvmpipe|software|basic render/i.test(R.info()) && window.RE_MAP3D !== "force");
      if (no3d) return V3;
      if (R.photo) { if (!R.paints()) throw new Error("no float pictures"); R.ready(); }
      R.setLook(window.RE_MAPSTYLE);
      V3 = { R: R, W: M3.World(R), canvas: c, state: null, map: null, spots: [], units: [], frame: null, city: {} };
      if (!c.heard) {
        // The computer can take the graphics card back (after sleep, say). The flat map
        // stands in until it returns; after a few times in one sitting it stays.
        c.addEventListener("webglcontextlost", function (e) { if (c.gone) return; e.preventDefault(); resets3++; if (fineMap() && resets3 > 2) window.RE_MAPSTYLE = "original"; drop3d("the graphics card was reset"); });
        c.addEventListener("webglcontextrestored", function () {
          if (resets3 > 4 || c.gone || window.RE_MAP3D === false) return;
          V3 = null; view.inited = false;
          if (S && S.map && $("game").classList.contains("visible")) draw();
        });
        c.heard = true; resets3 = resets3 || 1;
      }
      $("mapWrap").classList.add("tilted");
      helper3(V3);
    } catch (err) {
      if (window.M3 && M3 === painters.fine) return plainAgain(err);
      drop3d(err);
    }
    return V3;
  }
  // High resolution has its own painter and models. They're big, so they come along only
  // once that's picked in Settings.
  var painters = { usual: null, fine: null };
  function fineMap() { return window.RE_MAPSTYLE === "hires"; }
  function pickPainter() {
    painters.usual = painters.usual || window.M3;
    if (fineMap() && !painters.fine && window.RE_HIRES) {
      var s = document.createElement("script");
      s.textContent = window.RE_HIRES;
      document.head.appendChild(s); s.remove();
      if (window.M3 !== painters.usual) painters.fine = window.M3;
    }
    window.M3 = fineMap() && painters.fine || painters.usual;
  }
  // This computer couldn't draw it: the usual map again.
  function plainAgain(why) {
    if (window.console) console.warn("Realm Empires: usual map (" + why + ")");
    window.RE_MAPSTYLE = "original";
    send({ action: "map_style", style: "original" });
    freshCanvas(); V3 = null;
    if (!$("settings").hidden) setTimeout(renderSettings, 0);
    return map3d();
  }
  // Give the graphics card its memory back; a fresh canvas waits for next time.
  function freshCanvas() {
    var old = $("map3d"), gl;
    old.gone = true;
    gl = old.getContext("webgl2"); gl = gl && gl.getExtension("WEBGL_lose_context");
    old.parentNode.replaceChild(old.cloneNode(false), old);
    if (gl) gl.loseContext();
  }
  // From one painter to the other, on the same spot.
  function swapPainter() {
    if (!V3) { if (V3 === null) pickPainter(); return; }
    var c = V3.R.cam, at = { x: c.x, z: c.z, dist: c.dist, pitch: c.pitch, yaw: c.yaw };
    if (V3.frame) cancelAnimationFrame(V3.frame);
    clearTimeout(V3.rest); clearTimeout(V3.ahead);
    if (helper3.last) { helper3.last.terminate(); helper3.last = null; }
    freshCanvas(); V3 = null; view.inited = false; ov.state = null;
    if (!(S && S.map)) return;
    draw();
    if (V3) { for (var k in at) V3.R.cam[k] = at[k]; drawSoon3(); }
  }
  // The land is built beside the page, so moving the map never waits for it. Where that
  // can't be had, the page builds it itself, a little each frame.
  // High resolution is much more to build, so there a few helpers share it. Whichever built most
  // of the land does what changes later; the others stop once everything is built (rest).
  function helper3(v) {
    var all = [], url, last;
    var ready = 0, many = M3 !== painters.fine ? 1 : Math.max(1, Math.min(3, Math.floor((navigator.hardwareConcurrency || 2) / 2) - 1));
    if (helper3.last) helper3.last.terminate();
    helper3.last = null;
    last = {
      many: many > 1,
      terminate: function () { all.forEach(function (w) { w.terminate(); }); all = []; },
      rest: function () {
        var best = all.reduce(function (a, b) { return b.built > a.built ? b : a; });
        all.forEach(function (w) { if (w !== best) w.terminate(); });
        all = [best]; last.rested = true; v.W.few();
      }
    };
    // What the map looks like goes to all of them, a block to build to the least busy.
    function post(m) {
      try {
        if (m.id === undefined && !m.figs) { all.forEach(function (w) { w.postMessage(m); }); return; }
        var free = all.reduce(function (a, b) { return b.busy < a.busy ? b : a; });
        free.busy++;
        free.postMessage(m);
      } catch (err) { setTimeout(off, 0); }
    }
    function off() {
      last.terminate();
      if (helper3.last === last) helper3.last = null;
      if (v.figs) { v.figs = false; v.sel = undefined; }
      if (V3 === v) { v.W.help(null); drawSoon3(); }
    }
    try {
      var src = M3 === painters.fine ? [window.RE_HIRES] : ["MAP3D", "MODELS3D", "WONDERS3D", "CITIES3D", "WORLD3D"].map(function (n) { return $("src" + n).textContent; });
      url = URL.createObjectURL(new Blob(["var window=self;", src.join("\n;\n"), "\n;onmessage=function(serve){return function(e){serve(e.data)}}(M3.serve(function(m,give){postMessage(m,give)}));postMessage({ready:1});"], { type: "text/javascript" }));
      helper3.last = last;
      for (var i = 0; i < many; i++) hire(i);
    } catch (err) { off(); }
    function hire(i) {
      var w = all[i] = new Worker(url);
      w.busy = w.built = 0;
      w.onerror = off;
      w.onmessage = function (e) {
        if (V3 !== v || helper3.last !== last) return;
        if (e.data.ready) {
          if (++ready < many) return;
          URL.revokeObjectURL(url);
          last.begun = true;
          v.W.help(post, v.map, many);
          drawSoon3();
          return;
        }
        w.busy--;
        if (e.data.figs) { v.figs = false; v.sel = undefined; } else w.built++;
        if (v.W.take(e.data)) drawSoon3();
      };
    }
  }
  // Something went wrong: back to the flat map.
  function drop3d(why) {
    if (why && window.console) console.warn("Realm Empires: flat map (" + why + ")");
    if (V3 && V3.frame) cancelAnimationFrame(V3.frame);
    V3 = false; hits3 = []; view.inited = false;
    if (helper3.last) { helper3.last.terminate(); helper3.last = null; }
    $("mapWrap").classList.remove("tilted");
    if ($("overview")) { $("overview").hidden = $("overviewBtn").hidden = true; $("mapDock").classList.add("shut"); }
    if (S && S.map) draw();
  }
  // Before a map has been drawn (on the start page) only the choice says which it'll be.
  function flatMap() { return V3 === null ? window.RE_MAP3D === false : !V3; }

  function styled(k) { return V3.R.look === k && V3.R.paints(); }
  function inked() { return styled("parchment") || styled("woodblock"); }     // drawn with a pen, roads and all

  // Picked in Settings: how the 3D map is painted. The same land and rules in each.
  function setMapStyle(v) {
    var was = fineMap();
    window.RE_MAPSTYLE = v;
    send({ action: "map_style", style: v });
    if (fineMap() !== was) {
      if (fineMap() && !window.RE_HIRES) send({ action: "hires" });      // its files; then window.RE.hires
      else swapPainter();
      return;
    }
    if (!V3) return;
    V3.R.setLook(v); ov.state = null;
    if (V3.st && (V3.st.lamps !== styled("night") || V3.st.inked !== inked())) V3.state = null;      // lamps put up by the roads, or taken away
    drawSoon3();
  }

  // Picked in Settings: the tilted map or the flat one, on the same spot, straight away.
  function setStrategy(on) {
    if (on === flatMap()) return;
    send({ action: "map_view", strategy: on });
    window.RE_MAP3D = !on;
    var c = $("map"), t = c && c.width && S && S.map && view.inited && tileAt(openWidth(c) / 2, c.height / 2), old = $("map3d"), gl;
    if (panFrame) { cancelAnimationFrame(panFrame); panFrame = null; }
    if (on && V3) {
      // Give the graphics card its memory back; a fresh canvas waits for next time.
      old.gone = true;
      gl = old.getContext("webgl2"); gl = gl && gl.getExtension("WEBGL_lose_context");
      drop3d();
      old.parentNode.replaceChild(old.cloneNode(false), old);
      if (gl) gl.loseContext();
    } else if (!on) { V3 = null; view.inited = false; if (S && S.map) draw(); }
    if (!t || !view.inited) return;
    if (V3 && V3.W.tiles[t.q + "," + t.r]) {
      var o = V3.W.tiles[t.q + "," + t.r], a = aim3(o.x, o.z);
      V3.R.cam.x = a.x; V3.R.cam.z = a.z;
    } else {
      var h = hexCenter(t.col, t.row);
      view.x = openWidth(c) / 2 - h.x * view.scale; view.y = c.height / 2 - h.y * view.scale;
    }
    draw();
  }

  // Lower when close, higher when far, like the Civ camera.
  function pitch3(d) { return 0.545 + 0.42 * Math.max(0, Math.min(1, (d - 6) / 40)); }
  function maxDist3() {
    var most = Math.max(28, Math.min(78, S.map.width * 1.9)), L = V3.R.wide, c = V3.canvas;
    if (!L || !c.height) return most;
    // Never so far out that a looping map shows the same place twice.
    var half = V3.R.cam.fov / 2;
    function across(d) { var p = pitch3(d), top = p - half; return 2 * Math.tan(half) * c.width / c.height * d * Math.sin(p) / Math.sin(top) * Math.cos(half); }
    while (most > 20 && across(most) > L * 0.88) most -= 0.5;
    return most;
  }
  function setDist3(d) {
    var cam = V3.R.cam;
    cam.dist = Math.max(6, Math.min(maxDist3(), d));
    cam.pitch = pitch3(cam.dist);
  }
  function keepIn3() {
    var cam = V3.R.cam;
    if (V3.R.wide) { if (cam.dist > maxDist3()) setDist3(cam.dist); }       // the window may have been made wider
    else cam.x = Math.max(0, Math.min(V3.W.w, cam.x));
    cam.z = Math.max(0, Math.min(V3.W.d + 2, cam.z));
  }
  // Where the camera must look for a map point to sit mid-screen, left of the panel.
  function aim3(x, z) {
    var R = V3.R, cam = R.cam, x0 = cam.x, z0 = cam.z, canvas = $("map");
    var u = openWidth(canvas) / Math.max(1, canvas.width) / 2;
    x += R.lap(x);                 // the short way round
    cam.x = x; cam.z = z;
    for (var i = 0; i < 4; i++) {
      R.matrices();
      var g = R.ground(u, 0.53);
      if (!g) break;
      cam.x += x - g[0]; cam.z += z - g[1];
    }
    var out = { x: cam.x, z: cam.z };
    cam.x = x0; cam.z = z0; R.matrices();
    return out;
  }
  function fit3() {
    var capital = S.empire && S.empire.cities && S.empire.cities[0];
    var o = capital && V3.W.tiles[capital.q + "," + capital.r];
    var u = !o && S.empire && (S.empire.units || [])[0];        // before the first city: your units
    if (u) o = V3.W.tiles[u.q + "," + u.r];
    setDist3(o && !viewFinalMap ? 17 : S.map.width * 1.5);
    var a = o && !viewFinalMap ? aim3(o.x, o.z) : aim3(V3.W.w / 2, V3.W.d / 2);
    V3.R.cam.x = a.x; V3.R.cam.z = a.z;
  }

  // Hand the scene what each tile shows now. The same rules as the flat map: rivals'
  // things only where you can see now (or as last seen), your own anywhere.
  // Each country builds its cities in its own way on the 3-D map. A country is known by its city names.
  var cityLands = null;
  function cityLand(name) {
    if (!cityLands) {
      cityLands = {};
      var all = (S.rules && S.rules.countries) || {};
      for (var land in all) all[land].forEach(function (n, i) { if (!cityLands[n]) cityLands[n] = { land: land, cap: i === 0 }; });
    }
    return Object.prototype.hasOwnProperty.call(cityLands, name) ? cityLands[name] : null;
  }
  function sync3() {
    var W = V3.W, uid = S.empire && S.empire.uid, fog = fogMaps(), known = fog.known, live = fog.visible;
    function set(list) { var o = {}; (list || []).forEach(function (k) { o[k] = 1; }); return o; }
    function mineOrSeen(m) { var o = {}; for (var k in m) if (live[k] || (uid && m[k].uid === uid)) o[k] = m[k]; return o; }
    var city = {}, forts = {}, outposts = {}, busy = {}, units = [];
    if (S.seen && S.seen.cities && !viewFinalMap) for (var sk in S.seen.cities) if (!live[sk] && known[sk]) {
      var mc = S.seen.cities[sk];
      city[sk] = { uid: mc.uid, pop: mc.pop, name: mc.name, old: true };
    }
    (S.rivals || []).forEach(function (p) {
      if (uid && p.uid === uid) return;
      (p.cities || []).forEach(function (c) { var k = c.q + "," + c.r; if (live[k]) city[k] = { uid: p.uid, pop: c.pop, name: c.name, c: c }; });
      (p.fortified || []).forEach(function (k) { if (live[k]) forts[k] = p.uid; });
      (p.outposts || []).forEach(function (o) { var k = o.q + "," + o.r; if (live[k]) outposts[k] = p.uid; });
      (p.units || []).forEach(function (u) { var k = u.q + "," + u.r; if (S.map.tiles[k] && live[k]) { busy[k] = 1; units.push({ k: k, type: u.type, as: unitAs(u.type, p.uid), color: colorForUid(p.uid), mine: false, count: 1, way: cameFrom(p.uid + u.id, k) }); } });
    });
    if (S.empire) {
      (S.empire.cities || []).forEach(function (c) { city[c.q + "," + c.r] = { uid: uid, pop: c.pop, name: c.name, c: c }; });
      (S.empire.fortified || []).forEach(function (k) { forts[k] = uid; });
      (S.empire.outposts || []).forEach(function (o) { outposts[o.q + "," + o.r] = uid; });
    }
    var lands = {};
    if (S.empire && S.empire.country) lands[uid] = S.empire.country;
    for (var ck in city) { var known1 = cityLand(city[ck].name); if (known1 && !lands[city[ck].uid]) lands[city[ck].uid] = known1.land; }
    var seat = S.empire && (S.empire.cities || [])[0];
    for (ck in city) {
      var of = cityLand(city[ck].name), home = lands[city[ck].uid];
      city[ck].land = home || null;
      city[ck].cap = city[ck].uid === uid ? !!seat && ck === seat.q + "," + seat.r : !!(of && of.cap && of.land === home);
    }
    V3.city = city; V3.live = live; V3.known = known; V3.others = units;
    var seenLand = (S.seen && S.seen.land) || {}, shown = (S.revealed && S.revealed.land) || {}, claims = S.claims || {};
    V3.btiles = buildingTileMap(); V3.wtiles = wonderTileMap();
    (S.empire && S.empire.units || []).forEach(function (u) { busy[u.q + "," + u.r] = 1; });
    W.update(V3.st = {
      known: known, live: live, city: city, bld: mineOrSeen(V3.btiles), won: mineOrSeen(V3.wtiles), damaged: damagedSites(),
      lamps: styled("night"), inked: inked(), roads: set(S.roads), wall: set(S.greatWall), rails: !!(S.empire && S.empire.techs && S.empire.techs.researched.indexOf('railroads') >= 0), villages: set(S.villages), forts: forts, outposts: outposts, busy: busy, color: colorForUid, land: function (u) { return lands[u] || null; },
      river: riverLinks(), naturals: naturalTiles(), scorched: S.scorched || {}, volcanoes: S.volcanoes || {},
      pillaged: (function () { var o = {}; for (var k in S.pillaged || {}) o[k] = 1; return o; })(),
      cliffs: S.cliffs ? set(S.cliffs) : null, flooded: set(S.flooded), silt: set(S.silt), stations: set(S.stations), fertile: set(S.fertile), ashfall: set(S.ashfall), ashSoil: set(S.ashSoil),
      owner: function (k) {
        var t = S.map.tiles[k], o = live[k] ? t.owner || claims[k] : null;
        if (o) return { c: colorForUid(o), kind: "now" };
        if (shown[k]) return { c: colorForUid(shown[k]), kind: "now" };
        if (!live[k] && seenLand[k]) return { c: colorForUid(seenLand[k][0]), kind: "old" };
        return null;
      }
    });
    V3.state = S; V3.final = viewFinalMap; V3.sel = undefined;
  }

  // Which way a unit faces: along its route, or the way it last came.
  function headed(u) {
    var path = ((S.unitInfo || {})[u.id] || {}).path || [];
    return path.length > 1 ? [path[0], path[1]] : u.from ? [u.from[0] + "," + u.from[1], u.q + "," + u.r] : null;
  }
  var lastAt = {};           // rivals' units: where each was seen last, and the tile before that
  function cameFrom(id, k) {
    var m = lastAt[id];
    if (!m) lastAt[id] = m = { k: k, from: null };
    else if (m.k !== k) { m.from = m.k; m.k = k; }
    return m.from ? [m.from, k] : null;
  }

  // Your units: one figure per tile, the selected one if it's there.
  function units3() {
    var list = [], stacks = {};
    ((S.empire && S.empire.units) || []).forEach(function (u) { (stacks[u.q + "," + u.r] = stacks[u.q + "," + u.r] || []).push(u); });
    Object.keys(stacks).forEach(function (k) {
      if (!S.map.tiles[k]) return;
      var l = stacks[k].slice().sort(function (a, b) { return a.id < b.id ? -1 : 1; });
      var top = l.filter(function (u) { return u.id === selectedUnit; })[0] || l[0];
      list.push({ k: k, type: top.type, as: unitAs(top.type, S.empire.uid), color: PLAYER_COLORS[0], mine: true, count: l.length, sel: top.id === selectedUnit, way: headed(top), charges: top.type === "builder" ? top.charges : 0 });
    });
    V3.units = list.concat(V3.others);
    // High resolution: new figures are made by a helper. They step in once it has them.
    if (V3.W.sculpt && V3.W.sculpt(V3.units)) { V3.figs = true; V3.units = V3.stood || []; V3.sel = selectedUnit; return; }
    if (V3.figs) { V3.units = V3.stood || []; V3.sel = selectedUnit; return; }
    V3.spots = V3.W.units(V3.units);
    V3.stood = V3.units;
    V3.sel = selectedUnit;
  }

  function draw3d() {
    var canvas = $("map"), g = V3.canvas, dpr = window.devicePixelRatio || 1, rect = canvas.getBoundingClientRect();
    var w = Math.round(rect.width * dpr), h = Math.round(rect.height * dpr);
    if (!w || !h) return;
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    // Very large windows: the land a little softer than the text, so panning stays smooth.
    var f = Math.min(1, Math.sqrt(6.5e6 / (w * h))), gw = Math.round(w * f), gh = Math.round(h * f);
    if (g.width !== gw || g.height !== gh) { g.width = gw; g.height = gh; V3.drew = 0; }
    var fresh = V3.map !== S.map;
    if (fresh) {
      V3.W.setMap(S.map); V3.map = S.map; view.inited = false; V3.units = V3.stood = []; V3.spots = []; V3.figs = false;
      if (helper3.last && helper3.last.rested) { V3.W.help(null); helper3(V3); }      // another game: all of them again
    }
    if (fresh || V3.state !== S || V3.final !== viewFinalMap) sync3();
    if (!view.inited) { fit3(); view.inited = true; }
    // High resolution: the figures are made here, so they wait until the helpers are at work.
    if (V3.sel !== selectedUnit && !(V3.R.photo && helper3.last && !helper3.last.begun)) units3();
    keepIn3();
    V3.W.level(V3.R.cam.dist);
    var cam = V3.R.cam, moving = performance.now() - (V3.moved || 0) < 160,
        more;
    pace3(moving);
    V3.R.matrices();
    more = V3.W.work(fresh ? 160 : moving ? 6 : 14, cam.x, cam.z, moving && !fresh);
    // High resolution, while pieces of a still map are coming in: a few pictures a second will
    // do, so the time goes to the building.
    if (V3.W.left() && !moving && V3.R.photo && V3.drew && performance.now() - V3.drew < 180) {
      clearTimeout(V3.rest);
      V3.rest = setTimeout(function () { V3 && drawSoon3(); }, 190);
    } else { V3.R.draw(); V3.drew = performance.now(); }
    over3();
    overview();
    if (more) drawSoon3();         // the rest of the map, a few blocks each frame, then it stops
    else aheadSoon3();
  }
  // Moving, on a computer that can't keep up: the land is drawn a little softer until it
  // rests. Judged by how long each frame has to wait, so where it's smooth nothing changes.
  function pace3(moving) {
    var v = V3, now = performance.now(), gap = now - (v.asked || now);

    clearTimeout(v.rest);
    if (!moving) { v.R.soft = 1; v.gaps = []; return; }
    v.rest = setTimeout(function () { if (V3 === v) drawSoon3(); }, 190);       // sharp again
    if (gap > 250) { v.gaps = []; return; }
    (v.gaps = v.gaps || []).push(gap);
    if (v.gaps.length < 8) return;
    var mid = v.gaps.slice().sort(function (a, b) { return a - b; })[4];
    v.gaps = [];
    if (mid > 24) { v.slow = Math.min(2, (v.slow || 0) + 1); v.R.soft = v.slow > 1 ? 0.62 : 0.78; }
    else if (v.R.soft === 1) v.slow = 0;
  }
  // Once the map has been still for a moment: get the other zoom level's blocks ready, then stop.
  function aheadSoon3() {
    if (!V3) return;
    clearTimeout(V3.ahead);
    var v = V3;
    v.ahead = setTimeout(function step() {
      if (V3 !== v || !$("game").classList.contains("visible")) return;
      try { if (v.W.ahead(6)) v.ahead = setTimeout(step, 24); else if (helper3.last && helper3.last.many && !helper3.last.rested && V3.state && !v.W.left()) helper3.last.rest(); } catch (err) { drop3d(err); }
    }, 350);
  }
  function drawSoon3() {
    if (!V3 || V3.frame) return;
    V3.asked = performance.now();
    V3.frame = requestAnimationFrame(function () {
      V3.frame = null;
      if (S && S.map && $("game").classList.contains("visible")) draw();
    });
  }

  // A tile's outline as a path on the flat canvas.
  function ring3(ctx, o, inset) {
    var R = V3.R, c = ctx.canvas, i = 0, near = false;
    ctx.beginPath();
    V3.W.ring(o, inset).forEach(function (p) {
      var s = R.project(p), x = s[0] * c.width, y = s[1] * c.height;
      if (s[2] > 0 && x > -90 && x < c.width + 90 && y > -90 && y < c.height + 90) near = true;
      if (i++) ctx.lineTo(x, y); else ctx.moveTo(x, y);
    });
    ctx.closePath();
    return near;
  }

  // Where a unit can go: moves to each tile and the way there, by the same rules it walks by
  // (state._enter_cost). Ground you haven't seen counts as open, as it does for the unit.
  var reachMade = null;
  function reachOf(u) {
    var mv = S.movement || {}, st = u.q + "," + u.r;
    if (reachMade && reachMade.S === S && reachMade.id === u.id && reachMade.st === st) return reachMade;
    var seen = {}, roads = {}, tiles = S.map.tiles, d = {}, heap, rivers = (S.effects || {}).river_travel, sail = mv.sail || 0, walls = {}, cliffs = {},
        own = S.empire && specialOf(S.empire.uid, "unit", u.type) || {}, ease = own.ease || [];
    if (own.sails || (u.type === "builder" && S.empire && hasSpecial(S.empire.uid, "polder"))) sail = Math.max(sail, 2);      // state.unit_travel
    rivers = rivers || sail >= 2;
    (S.walls || []).forEach(function (k) { walls[k] = 1; });
    (S.cliffs || []).forEach(function (k) { cliffs[k] = 1; });
    function atSea(k) { var y = (tiles[k] || {}).terrain; return y === "coast" || y === "ocean"; }
    ((S.empire && S.empire.explored) || []).forEach(function (k) { seen[k] = 1; });
    // A Scout that lays roads plans as if they weren't there.
    var lays = !!(S.effects || {}).scout_roads && u.type === "scout";
    if (!lays) (S.roads || []).forEach(function (k) { roads[k] = 1; });
    function push(e) { var i = heap.push(e) - 1; while (i) { var p = (i - 1) >> 1; if (heap[p][0] <= e[0]) break; heap[i] = heap[p]; i = p; } heap[i] = e; }
    function pop() {
      var top = heap[0], e = heap.pop(), n = heap.length, i = 0;
      if (!n) return top;
      for (;;) { var c = 2 * i + 1; if (c >= n) break; if (c + 1 < n && heap[c + 1][0] < heap[c][0]) c++; if (heap[c][0] >= e[0]) break; heap[i] = heap[c]; i = c; }
      heap[i] = e;
      return top;
    }
    function cost(k, came) {
      if (!seen[k]) return 1;
      if (walls[k] || (cliffs[k] ? atSea(came) : cliffs[came] && atSea(k))) return null;
      var t = tiles[k], c = ease.indexOf(t.terrain) >= 0 ? 1 : (S.rules.terrain[t.terrain] || {}).move;
      if (c >= 99) return (t.terrain === "coast" ? sail >= 2 : t.terrain === "ocean" && sail >= 3) ? (roads[k] && roads[came] ? Math.min(1, mv.seaLink || 1) : 1) : null;
      if (rivers && t.river && (t.river_sides === undefined || (tiles[came] || {}).river)) c = Math.min(c, mv.river);
      return roads[k] ? Math.min(c, roads[came] ? mv.roadLink : mv.roadOnto) : c;
    }
    // Every tile's quickest way (land wins a tie), or with `dry` the one with the least water
    // and unseen ground: moves, water tiles and unseen tiles on the way, as state.find_path.
    function weight(n, k, dry) {
      var c = cost(n, k), dark = seen[n] ? 0 : 1, wet = !dark && atSea(n) ? 1 : 0;
      return c === null ? null : { c: c, wet: wet, dark: dark, x: c + (dry ? 1000 * (wet + dark) + 1e-4 * dark : 1e-4 * wet + 1e-6 * dark) };
    }
    function search(dry) {
      var w = {}, done = {}, W = { d: {}, w: w, wet: {}, dark: {}, dry: dry };
      w[st] = W.d[st] = W.wet[st] = W.dark[st] = 0;
      heap = [[0, st]];
      while (heap.length) {
        var k = pop()[1];
        if (done[k]) continue;
        done[k] = 1;
        neighborKeys(k).forEach(function (n) {
          if (!tiles[n] || done[n]) return;
          var s = weight(n, k, dry), x = s && w[k] + s.x;
          if (s && (w[n] === undefined || x < w[n])) {
            w[n] = x; W.d[n] = W.d[k] + s.c; W.wet[n] = W.wet[k] + s.wet; W.dark[n] = W.dark[k] + s.dark; push([x, n]);
          }
        });
      }
      return W;
    }
    // A Scout laying a road keeps to land when that isn't much longer (state.unit_route).
    var ways = {}, fast = search(), land = lays && sail >= 2 ? search(true) : null;
    function by(k) {
      return land && land.wet[k] < fast.wet[k] && land.dark[k] <= fast.dark[k] &&
        land.d[k] <= Math.min(mv.landDetour * fast.d[k], u.steps_left == null ? Infinity : u.steps_left) + 1e-6 ? land : fast;
    }
    Object.keys(fast.d).forEach(function (k) { d[k] = by(k).d[k]; });
    var left = u.moves_left || 0, keys = Object.keys(d).filter(function (k) { return d[k] <= left; }), inside = {}, edges = [];
    keys.forEach(function (k) { inside[k] = 1; });
    keys.forEach(function (k) { neighborKeys(k).forEach(function (n, i) { if (!inside[n]) edges.push([k, [1, 0, 5, 4, 3, 2][i]]); }); });
    return reachMade = { S: S, id: u.id, st: st, d: d, now: inside, keys: keys, edges: edges, seen: seen,
      before: function (k) { var w = way(k); return by(k).d[w[w.length - 2]]; },      // moves spent when it reaches the last tile but one
      way: way };
    // The way it will walk: of all the equally quick ones the straightest, exactly as
    // the game picks it (state._straightest), so the line never changes once it's sent.
    function way(k) {
      if (d[k] === undefined) return [];
      if (ways[k]) return ways[k];
      var W = by(k), w = W.w, after = {}, todo = [k], path = [st], g = k.split(",").map(Number);
      after[k] = [];
      while (todo.length) {
        var cur = todo.pop();
        neighborKeys(cur).forEach(function (n) {
          if (w[n] === undefined || w[n] >= w[cur]) return;
          var s = weight(cur, n, W.dry);
          if (!s || Math.abs(w[n] + s.x - w[cur]) >= 1e-8) return;
          if (!after[n]) { after[n] = []; todo.push(n); }
          after[n].push(cur);
        });
      }
      function toward(n) {
        var p = n.split(","), q = +p[0], r = +p[1], dq = g[0] - q, dr = g[1] - r, wide = q >= 500 ? Math.round(q / 1000) : 0;
        function sq(x) { return x * x + x * dr + dr * dr; }
        return [wide ? Math.min(sq(dq), sq(dq - wide), sq(dq + wide)) : sq(dq), q, r];
      }
      while (path[path.length - 1] !== k) {
        var best = null, at = null;
        after[path[path.length - 1]].forEach(function (n) {
          var t = toward(n);
          if (!best || (t[0] - best[0] || t[1] - best[1] || t[2] - best[2]) < 0) { best = t; at = n; }
        });
        path.push(at);
      }
      return ways[k] = path;
    }
  }
  // "Arrives now", "In 32 reviews", or null when there's no way there.
  function arrival(u, k) {
    var R = reachOf(u), mv = S.movement || {}, left = u.moves_left || 0;
    if (R.d[k] === undefined) return null;
    var way = R.way(k);
    if (u.steps_left != null && way.length > 1 && R.before(k) >= u.steps_left) return T("move.wears_out");
    if (R.now[k]) return T("move.now");
    var ticks = (R.d[k] - left) / ((mv.perTick || {})[u.type] || 1);
    if (!mv.byCard) ticks = Math.ceil(ticks - 1e-9);      // 0.64+ games hand moves out card by card
    var n = Math.ceil(Math.max(0, ticks * mv.tickSize - (mv.banked || 0)));
    return T(way.some(function (w) { return !R.seen[w]; }) ? "move.in_fog" : "move.in", { reviews: Math.max(1, n) });
  }
  function pickedUnit() {
    return selectedUnit && S.empire && S.status === "active" && !pickSite && !landMode && !workCity
      ? (S.empire.units || []).filter(function (x) { return x.id === selectedUnit; })[0] || null : null;
  }
  // The way to the tile a unit is being sent to, while the right button is down.
  // A plain click never sends one: it only looks at the tile, and lets go of the unit.
  var march = null;      // {u, k}
  var sentOne = false;   // moved a unit before: no need to say how
  try { sentOne = localStorage.getItem("re_sent") === "1"; } catch (e) {}
  function newWay(u) {
    if (march && march.u === u.id) return march.k && march.k !== u.q + "," + u.r ? reachOf(u).way(march.k) : [];
    return [];
  }
  function routeDot(ctx, x, y, r, now) {
    ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283);
    ctx.fillStyle = now ? "#fff" : "rgba(10,13,18,.75)"; ctx.fill();
    ctx.lineWidth = r * 0.45; ctx.strokeStyle = now ? "rgba(8,12,18,.55)" : "#fff"; ctx.stroke();
  }
  function over3() {
    var canvas = $("map"), ctx = canvas.getContext("2d"), R = V3.R, W = V3.W, dpr = window.devicePixelRatio || 1;
    var known = V3.known, live = V3.live, city = V3.city, cw = canvas.width, ch = canvas.height;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, cw, ch);
    ctx.lineJoin = "round";
    hits3 = []; heads = []; grabs = [];
    // How big a tile looks mid-screen, in CSS pixels: decides what fits.
    var tile = rectScale(), near = tile > 58, mid = tile > 38, z = Math.max(0.72, Math.min(1.25, tile / 90));
    function rectScale() { return ch * 0.5 / Math.tan(R.cam.fov / 2) / R.cam.dist / dpr; }
    function pt(x, y, zz) { var s = R.project([x, y, zz]); return s[2] > 0 ? { x: s[0] * cw, y: s[1] * ch } : null; }
    function on(p, m) { return p && p.x > -m * dpr && p.x < cw + m * dpr && p.y > -m * dpr && p.y < ch + m * dpr; }
    // Draw something made for the flat map (in its units, around 0,0) standing at a point.
    function stand(p, k, fn) {
      if (!on(p, 60)) return;
      ctx.save(); ctx.setTransform(k * dpr, 0, 0, k * dpr, p.x, p.y); fn(); ctx.restore();
    }
    function outline(k, inset, fill, line, width, dash, alpha) {
      var o = W.tiles[k];
      if (!o || !ring3(ctx, o, inset)) return;
      ctx.save();
      if (alpha !== undefined) ctx.globalAlpha = alpha;
      if (fill) { ctx.fillStyle = fill; ctx.fill(); }
      if (line) {          // a dark edge under it, so it shows on sand as well as on forest
        if (dash) ctx.setLineDash([dash[0] * dpr, dash[1] * dpr]);
        ctx.strokeStyle = "rgba(8,12,18,.4)"; ctx.lineWidth = (width + 2) * dpr; ctx.stroke();
        ctx.strokeStyle = line; ctx.lineWidth = width * dpr; ctx.stroke();
      }
      ctx.restore();
    }
    function spot(k, dx, dz, up) {
      var o = W.tiles[k];
      return o ? pt(o.x + dx, Math.max(0, W.height(o.x + dx, o.z + dz)) + (up || 0), o.z + dz) : null;
    }
    if (yieldView) yieldHint(mid);

    // Citizens and yields.
    var worked = {}, reach = tile > 24 ? headKinds() : {};
    ((S.empire && S.empire.cities) || []).forEach(function (c) { (c.worked || []).forEach(function (k) { worked[k] = 1; }); });
    var marks = {}, mk;
    if (near) for (mk in worked) marks[mk] = 1;
    for (mk in reach) marks[mk] = 1;
    if (yieldView && mid) for (mk in known) marks[mk] = 1;
    for (mk in marks) {
      var mt = S.map.tiles[mk], mo = W.tiles[mk];
      if (!mt || city[mk]) continue;
      var mp = pt(mo.x, 0, mo.z);
      if (!on(mp, 90)) continue;
      var rk0 = reach[mk], mine = rk0 === "on" || rk0 === "locked";
      if (rk0) {
        outline(mk, 0.06, mine ? "rgba(255,255,255,.14)" : null, "rgba(255,255,255,.55)", 1.2, mine ? null : [6, 5]);
        stand(spot(mk, 0, -0.16, 0.05), 1, function () { drawHead(ctx, mk, rk0, 0, 0, Math.max(8, Math.min(15, tile * 0.17))); });
      } else if (live[mk] && worked[mk]) {
        stand(spot(mk, -0.46, -0.3, 0.05), 1.25 * z, function () { drawCitizen(ctx, HEX * 0.42, HEX * 0.42, HEX, false); });
      }
      if (reach[mk] || (yieldView && mid && !V3.btiles[mk] && !V3.wtiles[mk]))
        {
        // Your own land's a little larger than the rest.
        var own = reach[mk] || (S.empire && mt.owner === S.empire.uid);
        var ys = Math.max(0.62, Math.min(1.3, tile / 72));
        stand(spot(mk, 0, 0.42, 0.05), ys, function () { drawYields(ctx, mt, 0, 0, own ? 20 : 17, tile * 1.45 / ys); });
      }
    }

    // Resources: a small badge at the tile's near corner. Where the tile's yields are
    // shown it moves up out of their way, to the corner across from the citizen.
    if (tile > 26) for (var rk in known) {
      var rt = S.map.tiles[rk], ro = W.tiles[rk];
      if (!rt || !rt.resource || city[rk] || ro.u) continue;
      var pays = reach[rk] || (yieldView && mid && !V3.btiles[rk] && !V3.wtiles[rk]);
      var rp = pays ? spot(rk, 0.5, -0.4, 0.05) : pt(ro.x, 0, ro.z + 0.72);
      if (!on(rp, 30)) continue;
      ctx.globalAlpha = live[rk] ? 1 : pays ? 0.82 : 0.55;
      stand(rp, (near ? z * 1.1 : 0.72 * Math.max(0.8, tile / 58)) * (pays ? 0.86 : 1), function () {
        ctx.beginPath(); ctx.arc(0, 0, 11, 0, 6.283); ctx.fillStyle = "rgba(10,13,18,.86)"; ctx.fill();
        ctx.strokeStyle = RESOURCE_STYLE[rt.resource] || "#ffe9a8"; ctx.lineWidth = 1.3; ctx.stroke();
        drawResource(ctx, rt.resource, -22, 22, 50);
      });
      ctx.globalAlpha = 1;
    }

    function signs3() {
    // Buildings and wonders: once the models get small, a sign says which is which.
    if (tile < 64 && tile > 11) {
      var fade = Math.min(1, (64 - tile) / 8), signs = [], taken = hits3.slice();
      [[V3.btiles, false], [V3.wtiles, true]].forEach(function (m) {
        for (var k in m[0]) {
          var o = W.tiles[k], e = m[0][k];
          if (!o || !e.id || !V3.st.damaged[k] || city[k] || !(live[k] || (S.empire && e.uid === S.empire.uid))) continue;
          var p = pt(o.x, 0, o.z + 0.55);
          if (on(p, 30)) signs.push({ k: k, e: e, w: m[1], p: p, o: o });
        }
      });
      // Wonders choose first, then the nearest buildings. Under a name, a unit's badge or
      // another sign: elsewhere on the tile, or just beside what's in the way, or not at all.
      signs.sort(function (a, b) { return b.w - a.w || b.p.y - a.p.y; }).forEach(function (s) {
        var r = Math.max(s.w ? 9 : 6.5, Math.min(s.w ? 14 : 11.5, tile * (s.w ? 0.34 : 0.27))), m = (r + 1) * dpr;
        function hit(p) { return taken.filter(function (b) { return p.x + m > b.x && p.x - m < b.x + b.w && p.y + m > b.y && p.y - m < b.y + b.h; })[0]; }
        var spots = [[0, 0.55], [0, -0.05], [0.6, 0.3], [-0.6, 0.3], [0, -0.6], [0.6, -0.3], [-0.6, -0.3]].map(function (d) { return pt(s.o.x + d[0], 0, s.o.z + d[1]); }),
            b = hit(s.p), far = 1.3 * tile * dpr;
        if (b) spots = spots.concat([{ x: s.p.x, y: b.y - m - 1 }, { x: s.p.x, y: b.y + b.h + m + 1 }, { x: b.x - m - 1, y: s.p.y }, { x: b.x + b.w + m + 1, y: s.p.y }]
          .filter(function (p) { return Math.hypot(p.x - s.p.x, p.y - s.p.y) < far; }));
        s.p = spots.filter(function (p) { return p && !hit(p); })[0];
        if (!s.p) return;
        var box = { x: s.p.x - r * dpr, y: s.p.y - r * dpr, w: r * 2 * dpr, h: r * 2 * dpr, k: s.k };
        taken.push(box); hits3.push(box);
        ctx.globalAlpha = fade;
        stand(s.p, 1, function () { drawSign(ctx, s.e.id, s.w, r, s.e.done); });
        ctx.globalAlpha = 1;
      });
    }

    }
    // Claim land.
    if (landMode && S.land) {
      var budget = landBudget();
      Object.keys(S.land.tiles).forEach(function (k) {
        var info = S.land.tiles[k];
        if (!info.ok || !S.map.tiles[k] || (S.empire && !live[k])) return;
        var a = budget >= info.cost ? 1 : 0.45;
        outline(k, 0.09, info.take ? "rgba(255,110,110,.22)" : "rgba(240,178,58,.22)", info.take ? "#ff8a8a" : "#ffc44d", 2, [7, 5], a);
        if (!mid) return;
        var p = spot(k, 0, 0.1, 0.02);
        if (!on(p, 30)) return;
        ctx.save(); ctx.globalAlpha = a;
        ctx.font = "700 " + Math.round(13 * z * dpr) + "px system-ui"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
        var tw = ctx.measureText(String(info.cost)).width + 12 * dpr, bh = 19 * z * dpr;
        ctx.beginPath(); if (ctx.roundRect) ctx.roundRect(p.x - tw / 2, p.y - bh / 2, tw, bh, bh / 2); else ctx.rect(p.x - tw / 2, p.y - bh / 2, tw, bh);
        ctx.fillStyle = "rgba(10,13,18,.86)"; ctx.fill();
        ctx.fillStyle = info.take ? "#ffb3b3" : "#ffd88a"; ctx.fillText(String(info.cost), p.x, p.y + 0.5);
        ctx.restore();
      });
      (S.land.pending || []).forEach(function (k) { outline(k, 0.09, null, "#fff", 1.6, [2, 3]); });
      // Next to a planted outpost: land others can't claim.
      [{ uid: S.empire && S.empire.uid, list: (S.empire && S.empire.outposts) || [] }].concat(S.rivals || []).forEach(function (p) {
        (p.list || (S.empire && p.uid === S.empire.uid ? [] : p.outposts) || []).forEach(function (o) {
          if (!live[o.q + "," + o.r] && !p.list) return;
          neighborKeys(o.q + "," + o.r).forEach(function (nk) {
            var nt = S.map.tiles[nk];
            if (nt && !nt.owner && (live[nk] || !S.empire)) outline(nk, 0.13, null, colorForUid(p.uid) || PLAYER_COLORS[0], 1.6, [2, 3]);
          });
        });
      });
    }

    // Where the picked unit can go now, and its way to the picked tile.
    citySpots().forEach(function (k, i) {
      if (i) outline(k, 0.08, "rgba(255,214,60,.2)", "#ffe27a", 2.2, [7, 5]);
      else outline(k, 0.08, "rgba(255,226,110,.42)", "#fff6d0", 3);
      var p = spot(k, 0, 0, 0.05);
      if (tile > 16 && !flagged(k) && !W.tiles[k].u) stand(p, 1, function () { drawCityMark(ctx, Math.max(9, Math.min(18, tile * 0.21)) * (i ? 1 : 1.18), !i); });
    });
    var goer = pickedUnit();
    function route(keys, now, alpha) {
      ctx.save(); ctx.globalAlpha = alpha;
      for (var n = 1; n < keys.length; n++) {
        var a = W.tiles[keys[n - 1]], b = W.tiles[keys[n]];
        if (!a || !b) continue;
        b = { x: R.wide ? b.x + R.wide * Math.round((a.x - b.x) / R.wide) : b.x, z: b.z };
        for (var i = 1; i <= 4; i++) {
          if (i === 4 && n === keys.length - 1 && !now) continue;      // the flag stands there
          var x = a.x + (b.x - a.x) * i / 4, zz = a.z + (b.z - a.z) * i / 4, p = pt(x, Math.max(0, W.height(x, zz)) + 0.06, zz);
          if (on(p, 10)) routeDot(ctx, p.x, p.y, (now && now[keys[n]] ? 3.9 : 3.5) * z * dpr, now && now[keys[n]]);
        }
      }
      ctx.restore();
    }
    if (goer) {
      var RC = reachOf(goer);
      if (RC.keys.length > 1) {
        ctx.save(); ctx.lineCap = "round"; ctx.beginPath();
        RC.edges.forEach(function (e) {
          var o = W.tiles[e[0]], ring = o && W.ring(o, 0), open = false;
          if (ring) for (var i = 0; i <= 3; i++) {
            var v = ring[(e[1] * 3 + i) % 18], p = pt(v[0], v[1], v[2]);
            if (!on(p, 200)) { open = false; continue; }
            if (open) ctx.lineTo(p.x, p.y); else ctx.moveTo(p.x, p.y);
            open = true;
          }
        });
        ctx.strokeStyle = "rgba(8,12,18,.45)"; ctx.lineWidth = 4.4 * dpr; ctx.stroke();
        ctx.strokeStyle = "rgba(255,255,255,.95)"; ctx.lineWidth = 2.2 * dpr; ctx.stroke();
        ctx.restore();
      }
      route(newWay(goer), RC.now, 1);
    }

    // The route the picked unit is walking, and a pin where it ends. The others keep theirs
    // to themselves: every route at once was clutter.
    var goals = {};
    if (S.empire && S.unitInfo) (S.empire.units || []).forEach(function (u) {
      var info = S.unitInfo[u.id];
      if (u.id !== selectedUnit || !info || !info.path || info.path.length < 2 || (march && march.k)) return;
      var sel = u.id === selectedUnit, end = info.path[info.path.length - 1];
      route(info.path, null, 1);
      if (W.tiles[end]) goals[end] = goals[end] || sel;
    });
    Object.keys(goals).sort(function (a, b) { return W.tiles[a].z - W.tiles[b].z; }).forEach(function (k) { goalPin(k, goals[k]); });
    function goalPin(k, sel) {
      var o = W.tiles[k], p = spot(k, 0, 0, 0.02);
      if (!on(p, 60)) return;
      ctx.save();
      // a ring on the land, and the pin's small shadow
      [[0.27, 2, sel ? 1 : 0.8], [0.075, 0, 1]].forEach(function (g) {
        ctx.beginPath();
        for (var i = 0; i <= 28; i++) {
          var a = i * 6.28318 / 28, q = spot(k, Math.cos(a) * g[0], Math.sin(a) * g[0], 0.03);
          if (!q) return;
          if (i) ctx.lineTo(q.x, q.y); else ctx.moveTo(q.x, q.y);
        }
        ctx.closePath(); ctx.globalAlpha = g[2];
        if (!g[1]) { ctx.fillStyle = "rgba(8,12,18,.5)"; ctx.fill(); return; }
        ctx.fillStyle = "rgba(255,255,255,.16)"; ctx.fill();
        ctx.strokeStyle = "rgba(8,12,18,.5)"; ctx.lineWidth = (g[1] + 2) * dpr; ctx.stroke();
        ctx.strokeStyle = "#fff"; ctx.lineWidth = g[1] * dpr; ctx.stroke();
      });
      ctx.globalAlpha = sel ? 1 : 0.92;
      stand(p, 0.98 * z * (sel ? 1.12 : 0.94), function () {
        ctx.beginPath(); ctx.moveTo(0, 0);                         // the pin, its point on the land
        ctx.bezierCurveTo(-2.2, -6.5, -11.5, -11, -11.5, -20.5);
        ctx.arc(0, -20.5, 11.5, Math.PI, 0);
        ctx.bezierCurveTo(11.5, -11, 2.2, -6.5, 0, 0); ctx.closePath();
        ctx.fillStyle = "#fff"; ctx.fill();
        ctx.strokeStyle = "rgba(8,12,18,.55)"; ctx.lineWidth = 1.2; ctx.stroke();
        ctx.beginPath(); ctx.arc(0, -20.5, 9.2, 0, 6.283); ctx.fillStyle = "#0e1013"; ctx.fill();
        ctx.strokeStyle = ctx.fillStyle = "#fff"; ctx.lineWidth = 1.5; ctx.lineCap = "round";
        ctx.beginPath(); ctx.moveTo(-3.3, -26); ctx.lineTo(-3.3, -14.8); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(-3.3, -26); ctx.lineTo(5, -26); ctx.lineTo(2.7, -23.1); ctx.lineTo(5, -20.2); ctx.lineTo(-3.3, -20.2); ctx.closePath(); ctx.fill();
      });
      ctx.restore();
    }

    var picks = sitePicks(), best = bestPicks();
    if (picks) picks.forEach(function (k) {
      if (best.indexOf(k) >= 0) outline(k, 0.08, "rgba(255,226,110,.55)", "#fff6d0", 3.4);
      else outline(k, 0.08, best.length ? "rgba(255,214,60,.2)" : "rgba(255,214,60,.36)", "#ffe27a", 2.6, [7, 5]);
    });
    if (selected) outline(selected.q + "," + selected.r, 0.03, null, "#fff", 2.6);
    riskPulse((S.upkeepRisk || []).length > 0);

    // Unit badges float over their figures; far ones first.
    V3.units.map(function (u, i) { return { u: u, s: V3.spots[i] }; }).filter(function (e) { return e.s; })
      .sort(function (a, b) { return a.s[2] - b.s[2]; }).forEach(function (e) {
        var u = e.u, p = pt(e.s[0], e.s[1] + 0.62, e.s[2]);
        if (!on(p, 30)) return;
        var k = 0.98 * z * (u.sel ? 1.18 : 1), r = 12 * k * dpr;
        stand(p, k, function () {
          for (var b = Math.min(2, u.count - 1); b >= 1; b--) {
            ctx.beginPath(); ctx.arc(b * 3.4, -b * 2.6, 12, 0, 6.283);
            ctx.fillStyle = "rgba(11,16,24,.92)"; ctx.fill(); ctx.strokeStyle = u.color; ctx.lineWidth = 1.4; ctx.stroke();
          }
          drawUnit(ctx, u.type, 0, 0, HEX, u.color, u.sel);
          if (u.mine) drawCharges(ctx, 0, 0, Math.max(9, HEX * .46), u.charges);
          if (u.count > 1) {
            ctx.beginPath(); ctx.arc(11, -11, 6, 0, 6.283); ctx.fillStyle = u.color; ctx.fill();
            ctx.strokeStyle = "rgba(8,12,18,.9)"; ctx.lineWidth = 1.2; ctx.stroke();
            ctx.fillStyle = "#0b1018"; ctx.font = "bold 8px system-ui, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
            ctx.fillText(String(u.count), 11, -10.5);
          }
        });
        hits3.push({ x: p.x - r, y: p.y - r, w: r * 2, h: r * 2, k: u.k });
        if (u.mine) grabs.push({ x: p.x - r * 1.5, y: p.y - r, w: r * 3, h: r * 4.6, k: u.k });
      });
    if (march) marchMark();
    function marchMark() {
      var u = pickedUnit(), k = march.k;
      if (!u || !k || k === u.q + "," + u.r || !W.tiles[k]) return;
      var when = arrival(u, k), no = when === null;
      outline(k, 0.04, no ? "rgba(226,84,74,.30)" : "rgba(255,255,255,.22)", no ? "#ff8a7e" : "#fff", 2.6);
      var o = W.tiles[k], p = pt(o.x, Math.max(0, W.height(o.x, o.z)), o.z);
      if (!p) return;
      ctx.save();
      if (!no) { ctx.globalAlpha = .92; stand({ x: p.x, y: p.y - 4 * dpr }, 1.05 * z, function () { drawUnit(ctx, u.type, 0, 0, HEX, PLAYER_COLORS[0], true); }); ctx.globalAlpha = 1; }
      ctx.font = "600 " + 13 * dpr + "px system-ui"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      var t = no ? T("move.no_way") : when, w = ctx.measureText(t).width + 22 * dpr, h = 26 * dpr, y = p.y - 46 * dpr;
      ctx.beginPath(); ctx.roundRect(p.x - w / 2, y - h / 2, w, h, h / 2); ctx.fillStyle = "rgba(14,16,19,.95)"; ctx.fill();
      ctx.strokeStyle = no ? "#ff8a7e" : "rgba(255,255,255,.35)"; ctx.lineWidth = 1.2 * dpr; ctx.stroke();
      ctx.fillStyle = "#fff"; ctx.fillText(t, p.x, y + .5); ctx.restore();
    }

    // City names, over everything.
    var envoy = envoySelected();
    Object.keys(city).map(function (k) { return { k: k, c: city[k], o: W.tiles[k] }; }).filter(function (e) { return e.o; })
      .sort(function (a, b) { return a.o.z - b.o.z; }).forEach(function (e) {
        var p = pt(e.o.x, e.c.cap && e.c.pop > 8 ? 1.26 : 1.12, e.o.z);
        if (!on(p, 120)) return;
        var hh = 25 * Math.max(0.84, z) * dpr, col = colorForUid(e.c.uid), pop = String(e.c.pop || "");
        ctx.save();
        if (e.c.old) ctx.globalAlpha = 0.7;      // as last seen: may have grown since
        ctx.font = "600 " + Math.round(hh * 0.5) + "px system-ui"; ctx.textBaseline = "middle";
        var nm = e.c.name || "City", tw = ctx.measureText(nm).width, cr = hh * 0.38, w = cr * 2 + hh * 0.12 + hh * 0.28 + tw + hh * 0.42, x = p.x - w / 2, y = p.y - hh / 2;
        ctx.beginPath(); if (ctx.roundRect) ctx.roundRect(x, y, w, hh, hh / 2); else ctx.rect(x, y, w, hh);
        ctx.fillStyle = "rgba(10,13,18,.88)"; ctx.fill(); ctx.strokeStyle = col; ctx.lineWidth = 1.5 * dpr; ctx.stroke();
        ctx.beginPath(); ctx.arc(x + hh * 0.12 + cr, p.y, cr, 0, 6.283); ctx.fillStyle = col; ctx.fill();
        ctx.fillStyle = "#14100a"; ctx.textAlign = "center"; ctx.font = "700 " + Math.round(hh * 0.46) + "px system-ui"; ctx.fillText(pop, x + hh * 0.12 + cr, p.y + 0.5);
        ctx.fillStyle = "#fff"; ctx.textAlign = "left"; ctx.font = "600 " + Math.round(hh * 0.5) + "px system-ui"; ctx.fillText(nm, x + hh * 0.12 + cr * 2 + hh * 0.28, p.y + 0.5);
        ctx.restore();
        hits3.push({ x: x, y: y, w: w, h: hh, k: e.k });
        if (envoy && e.c.c && e.c.c.q != null) stand(p, 1.55, function () { drawMissionBadge(ctx, 0, 0, missionAt(e.c.uid, e.c.c.q, e.c.c.r)); });
      });
    signs3();
  }

  // The tile at a point of the canvas (its own pixels): a badge or name first, then the land.
  function tileAt3(px, py) {
    for (var i = hits3.length - 1; i >= 0; i--) {
      var b = hits3[i];
      if (px >= b.x && px <= b.x + b.w && py >= b.y && py <= b.y + b.h) return S.map.tiles[b.k];
    }
    var c = $("map"), o = V3.W.pick(px / c.width, py / c.height);
    return o ? o.t : null;
  }
  function under3(px, py) { var c = $("map"); V3.R.matrices(); return V3.R.ground(px / c.width, py / c.height); }
  // Keep the land that was under a point under it: dragging and zooming both work this way.
  function hold3(g, px, py) {
    var n = g && under3(px, py), cam = V3.R.cam;
    if (!n) return;
    cam.x += g[0] - n[0]; cam.z += g[1] - n[1];
    keepIn3();
  }

  function draw() {
    paint();
    if (coach) placeCoach();
    placeMarks();
  }

  function paint() {
    var canvas = $("map");
    if (!canvas || !S || !S.map) return;
    if (map3d()) {
      flat = null;
      try { draw3d(); } catch (err) { drop3d(err); }
      return;
    }
    var dpr = window.devicePixelRatio || 1;
    var rect = canvas.getBoundingClientRect();
    var W = Math.floor(rect.width * dpr), H = Math.floor(rect.height * dpr);
    if (canvas.width !== W || canvas.height !== H) {
      canvas.width = W;
      canvas.height = H;
      // Keep whatever the player has panned/zoomed to; only the first draw fits.
    }
    if (!view.inited) fitView(canvas);
    if (!W || !H) return;

    // The map is drawn into a picture a little bigger than the window, which is then
    // shown. Moving the map only slides that picture (slideFlat).
    var M = Math.round(320 * dpr);
    if (!flat || flat.w !== W || flat.h !== H || flat.m !== M) {
      var c = document.createElement("canvas");
      c.width = W + 2 * M; c.height = H + 2 * M;
      flat = { c: c, ctx: c.getContext("2d"), w: W, h: H, m: M, late: flat && flat.late, slow: flat && flat.slow };
    }
    if (flat.late) { clearTimeout(flat.late); flat.late = null; }
    // Does a whole drawing hold the computer up? (zoomFlat.) It's felt a frame or two later.
    var f = flat, t0 = performance.now(), n = 0;
    requestAnimationFrame(function felt() { if (++n < 4) requestAnimationFrame(felt); else f.slow = performance.now() - t0 > 160; });
    flat.x = view.x + M; flat.y = view.y + M; flat.scale = view.scale;
    flat.done = [M, M, M + W, M + H];
    heads = [];
    flatPart(M, M, M + W, M + H);
    showFlat();
    riskPulse((S.upkeepRisk || []).length > 0);
    flat.at = performance.now();
  }

  var flat = null;          // the flat map's picture: {c, ctx, w, h, m: spare edge, x, y, scale, done: the part drawn}
  function flatBack() {     // past the map's edge: the page's own dark, or a softer one in light mode
    return document.documentElement.getAttribute("data-t") === "light" ? "#1c242c" : "#0a0c0f";
  }
  function flatPart(x0, y0, x1, y1) {
    if (x1 <= x0 || y1 <= y0) return;
    var ctx = flat.ctx, s = flat.scale, half = Math.round((x0 + x1) / 2);
    // Close to a whole lap of a looping map: in two halves, as each tile is drawn once.
    if (lap() && (x1 - x0) / s > lap() - 8 * HEX) { flatPart(x0, y0, half, y1); flatPart(half, y0, x1, y1); return; }
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.beginPath(); ctx.rect(x0, y0, x1 - x0, y1 - y0); ctx.clip();
    ctx.fillStyle = flatBack();
    ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
    ctx.setTransform(s, 0, 0, s, flat.x, flat.y);
    paintFlat(ctx, (x0 - flat.x) / s, (y0 - flat.y) / s, (x1 - flat.x) / s, (y1 - flat.y) / s);
    ctx.restore();
  }
  function showFlat() {
    var ctx = $("map").getContext("2d");
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.drawImage(flat.c, Math.round(flat.x - view.x), Math.round(flat.y - view.y), flat.w, flat.h, 0, 0, flat.w, flat.h);
  }
  // The map moved and nothing else changed: slide the picture, and draw only the land
  // that comes into it.
  function slideFlat() {
    var r = $("map").getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    if (V3 || !flat || flat.scale !== view.scale || flat.w !== Math.floor(r.width * dpr) || flat.h !== Math.floor(r.height * dpr)) { draw(); return; }
    var ox = Math.round(flat.x - view.x), oy = Math.round(flat.y - view.y), W = flat.w, H = flat.h, M = flat.m, cw = W + 2 * M, ch = H + 2 * M, d = flat.done;
    if (ox + W <= d[0] || ox >= d[2] || oy + H <= d[1] || oy >= d[3]) { draw(); return; }
    if (ox < 0 || oy < 0 || ox > 2 * M || oy > 2 * M) {
      // Out of spare edge: put what's on screen back in the middle of the picture.
      var dx = M - ox, dy = M - oy, g = flat.ctx;
      g.save(); g.setTransform(1, 0, 0, 1, 0, 0); g.globalCompositeOperation = "copy"; g.drawImage(flat.c, dx, dy); g.restore();
      flat.x += dx; flat.y += dy; ox = M; oy = M;
      d = flat.done = [Math.max(0, d[0] + dx), Math.max(0, d[1] + dy), Math.min(cw, d[2] + dx), Math.min(ch, d[3] + dy)];
    }
    var P = M >> 1;
    if (ox < d[0]) { var l = Math.max(0, ox - P); flatPart(l, d[1], d[0], d[3]); d[0] = l; }
    if (ox + W > d[2]) { var q = Math.min(cw, ox + W + P); flatPart(d[2], d[1], q, d[3]); d[2] = q; }
    if (oy < d[1]) { var u = Math.max(0, oy - P); flatPart(d[0], u, d[2], d[1]); d[1] = u; }
    if (oy + H > d[3]) { var b = Math.min(ch, oy + H + P); flatPart(d[0], d[3], d[2], b); d[3] = b; }
    showFlat();
    if (coach) placeCoach();
    placeMarks();
  }
  // Zooming: stretch the picture at once and draw it sharp a moment later, or on a slow
  // computer once the zooming stops.
  function zoomFlat() {
    if (V3 || !flat || (!flat.slow && performance.now() - flat.at > 80)) { draw(); return; }
    var ctx = $("map").getContext("2d"), k = view.scale / flat.scale, d = flat.done;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = flatBack(); ctx.fillRect(0, 0, flat.w, flat.h);
    ctx.drawImage(flat.c, d[0], d[1], d[2] - d[0], d[3] - d[1], (d[0] - flat.x) * k + view.x, (d[1] - flat.y) * k + view.y, (d[2] - d[0]) * k, (d[3] - d[1]) * k);
    if (flat.slow && flat.late) { clearTimeout(flat.late); flat.late = null; }
    if (!flat.late) flat.late = setTimeout(function () { if (flat) flat.late = null; if (S && S.map) draw(); }, flat.slow ? 160 : 90);
    if (coach) placeCoach();
    placeMarks();
  }

  // Everything on the flat map inside this part of it.
  function paintFlat(ctx, vx0, vy0, vx1, vy1) {
    var detail = view.scale > 0.42;      // hide glyphs when zoomed far out
    var labels = view.scale > 0.62;

    if (yieldView) yieldHint(labels);
    var fog = fogMaps(), explored = fog.explored, visible = fog.visible, known = fog.known;
    var cityAt = {};
    if (S.empire) (S.empire.cities || []).forEach(function (c) {
      cityAt[c.q + "," + c.r] = { c: c, uid: S.empire.uid };
    });
    (S.rivals || []).forEach(function (rv) {
      if (S.empire && rv.uid === S.empire.uid) return;
      (rv.cities || []).forEach(function (c) {
        cityAt[c.q + "," + c.r] = { c: c, uid: rv.uid };
      });
    });
    var wtiles = wonderTileMap();
    var btiles = buildingTileMap();
    var fortified = {};
    if (S.empire) (S.empire.fortified || []).forEach(function (k) { fortified[k] = S.empire.uid; });
    (S.rivals || []).forEach(function (p) { (p.fortified || []).forEach(function (k) { fortified[k] = p.uid; }); });
    var worked = {}, naturalMarks = [];
    if (S.empire) (S.empire.cities || []).forEach(function (c) {
      (c.worked || []).forEach(function (wk) { worked[wk] = c; });
    });
    var reach = headKinds(), headTiles = [];      // the open city's tiles

    // Tiles outside this part are skipped. The three hexes of slack are for what
    // reaches past its own tile, like a city's name.
    flatMid = (vx0 + vx1) / 2;
    vx0 -= 3 * HEX; vy0 -= 3 * HEX; vx1 += 3 * HEX; vy1 += 3 * HEX;

    // Roads are yours alone; the payload only ever carries your own.
    var roadSet = {};
    (S.roads || []).forEach(function (k) { roadSet[k] = true; });
    var wallSet = {};
    (S.greatWall || []).forEach(function (k) { wallSet[k] = true; });
    var villageAt = {};
    (S.villages || []).forEach(function (vk) { villageAt[vk] = 1; });
    var damagedAt = damagedSites();
    var cityTiles = [];
    for (var k in S.map.tiles) {
      var t = S.map.tiles[k], c = hexAt(t);
      if (c.x < vx0 || c.x > vx1 || c.y < vy0 || c.y > vy1) continue;
      var seen = known[k] || !S.empire;
      var live = visible[k] || !S.empire;
      hexPath(ctx, c.x, c.y, HEX - 0.6);
      ctx.fillStyle = seen ? (TERRAIN_COLOR[t.terrain] || "#333") : "#121a24";
      ctx.fill();

      if (!seen) {
        ctx.strokeStyle = "rgba(0,0,0,.35)"; ctx.lineWidth = 1; ctx.stroke();
        continue;
      }
      if (live && detail && t.improvement) drawImprovement(ctx, t.improvement, c.x, c.y, HEX, t.upgraded);
      else if (detail && ((live && villageAt[k] && !btiles[k] && !wtiles[k])
                          || t.natural_wonder)) { /* drawn over below */ }
      else if (detail && t.volcano) drawVolcano(ctx, c.x, c.y, HEX, (S.volcanoes || {})[k]);
      else if (detail) {
        drawGlyph(ctx, t, c.x, c.y, HEX, k);
        if (live && t.chopped) drawStumps(ctx, c.x, c.y, HEX);
      }
      if (t.volcanic_soil && scorchedAt(t)) drawScorched(ctx, c.x, c.y, HEX, k, detail);
      else if (t.volcanic_soil && detail) drawSoil(ctx, c.x, c.y, HEX, k);
      if (t.ash_ring && ashfallAt(t)) drawAshfall(ctx, c.x, c.y, HEX, k, detail);
      else if (t.ash_ring && ashSoilAt(t) && detail) drawAshSoil(ctx, c.x, c.y, HEX, k);
      if (live && pillagedAt(t)) drawPillaged(ctx, c.x, c.y, HEX, k);
      if (t.river && !S.map.rivers) drawRiver(ctx, t, k, c.x, c.y, HEX);
      if (t.resource && detail) drawResource(ctx, t.resource, c.x, c.y, HEX);
      if (reach[k]) headTiles.push([k, c]);
      else if (live && worked[k] && !cityAt[k]) drawWorked(ctx, c.x, c.y, HEX);
      // A natural wonder's picture is drawn over its tiles afterwards, so their
      // citizen badges and yields go on again on top of it (below).
      if (t.natural_wonder && !cityAt[k] && ((live && worked[k]) || reach[k])) {
        naturalMarks.push({ t: t, c: c, worked: live && worked[k] && !reach[k], reach: reach[k] });
      }
      if (reach[k]) drawYields(ctx, t, c.x, c.y + HEX * 0.34, HEX * 0.4, HEX * 1.45);
      else if (yieldView && labels && !cityAt[k] && !btiles[k] && !wtiles[k]) drawYields(ctx, t, c.x, c.y + HEX * 0.34, HEX * 0.4, HEX * 1.45);
      if (btiles[k] && (live || (S.empire && btiles[k].uid === S.empire.uid))) {
        drawBuildingSite(ctx, c.x, c.y, HEX, btiles[k].done, btiles[k].id);
        if (damagedAt[k]) drawScorched(ctx, c.x, c.y, HEX * 0.55, k, true);   // knocked out by an eruption
      }
      if (wtiles[k] && (live || (S.empire && wtiles[k].uid === S.empire.uid))) {
        drawStructure(ctx, "wonder", wtiles[k].id, c.x, c.y, HEX, wtiles[k].done);
      }
      if (fortified[k] && (live || (S.empire && fortified[k] === S.empire.uid))) drawFort(ctx, c.x, c.y, HEX, colorForUid(fortified[k]));
      if (t.near_wonder) {
        // The land around a natural wonder gets its bonus: a faint wash marks it.
        hexPath(ctx, c.x, c.y, HEX - 0.6);
        ctx.fillStyle = "rgba(92,230,214,.10)"; ctx.fill();
      }
      if (!live) {
        hexPath(ctx, c.x, c.y, HEX - 0.6);
        ctx.fillStyle = "rgba(8,12,18,.52)"; ctx.fill();
      }
      if (live && villageAt[k] && !cityAt[k] && !btiles[k] && !wtiles[k]) {
        drawVillage(ctx, c.x, c.y, HEX);
      }

      // Your own roads: only you have them, so they are drawn from your empire
      // rather than from the shared world.
      if (roadSet[k]) drawRoad(ctx, k, c.x, c.y, HEX, roadSet);
      if (wallSet[k]) drawWall(ctx, k, c.x, c.y, HEX, wallSet, cityAt);

      // Every helper above calls beginPath(), which throws away the hexagon we
      // filled at the top of the loop -- so re-path it before stroking the border.
      hexPath(ctx, c.x, c.y, HEX - 0.6);
      var owner = live ? (t.owner || (S.claims && S.claims[k])) : null;
      var revealed = S.revealed && S.revealed.land && S.revealed.land[k];
      var memLand = !live && S.seen && S.seen.land && S.seen.land[k];
      if (owner) {
        ctx.strokeStyle = colorForUid(owner);
        ctx.lineWidth = 2.4; ctx.stroke();
      } else if (revealed) {
        // A Satellite watches this border live, so outline it solidly in their
        // colour rather than as the faded guess used for remembered land.
        ctx.strokeStyle = colorForUid(revealed);
        ctx.lineWidth = 2.2; ctx.stroke();
      } else if (memLand) {
        // Rival land as you last saw it: faded and dashed, since it may have changed.
        ctx.save();
        ctx.setLineDash([HEX * 0.22, HEX * 0.16]);
        ctx.globalAlpha = 0.55;
        ctx.strokeStyle = colorForUid(memLand[0]);
        ctx.lineWidth = 1.8; ctx.stroke();
        ctx.restore();
      } else {
        ctx.strokeStyle = "rgba(0,0,0,.28)";
        ctx.lineWidth = 1; ctx.stroke();
      }
      if (t.natural_wonder) {
        hexPath(ctx, c.x, c.y, HEX - 3.2);
        ctx.strokeStyle = live ? "rgba(92,230,214,.6)" : "rgba(92,230,214,.25)";
        ctx.lineWidth = 1.4; ctx.stroke();
      }

      if (live && cityAt[k]) cityTiles.push({ entry: cityAt[k], c: c });
      else if (!live && S.seen && S.seen.cities && S.seen.cities[k]) {
        var mc = S.seen.cities[k];
        cityTiles.push({ entry: { c: { name: mc.name, pop: mc.pop }, uid: mc.uid }, c: c, remembered: true });
      }
    }
    if (S.map.rivers) drawSideRivers(ctx, HEX, function (k) { return known[k] || !S.empire; });

    drawNaturalWonders(ctx, known, visible, vx0, vy0, vx1, vy1);
    naturalMarks.forEach(function (m) {
      if (m.worked) {
        // The worked tint is under the picture: a soft outline marks the hex instead.
        ctx.save();
        hexPath(ctx, m.c.x, m.c.y, HEX - 1.2);
        ctx.strokeStyle = "rgba(255,255,255,.55)"; ctx.lineWidth = Math.max(1.2, HEX * 0.05);
        ctx.stroke();
        drawCitizen(ctx, m.c.x, m.c.y, HEX, false);
        ctx.restore();
      }
      if (m.reach) drawYields(ctx, m.t, m.c.x, m.c.y + HEX * 0.34, HEX * 0.4, HEX * 1.45);
    });
    headTiles.forEach(function (h) {       // up in the corner when a unit stands there
      var u = myUnitsAt(S.map.tiles[h[0]].q, S.map.tiles[h[0]].r).length;
      drawHead(ctx, h[0], reach[h[0]], h[1].x - (u ? HEX * 0.5 : 0), h[1].y - HEX * (u ? 0.42 : 0.14), HEX * 0.25);
    });
    if (landMode && S.land) drawLand(ctx, labels, visible, vx0, vy0, vx1, vy1);

    // Cities go on top in their own pass. Drawn inside the tile loop, the name
    // label hung into the row below and the next tiles painted over it.
    // With an Envoy selected, each city says whether its Cultural Mission is
    // still open (gold badge, the renown it pays) or done already (grey tick).
    var envoyOn = envoySelected();
    cityTiles.forEach(function (ct) {
      var entry = ct.entry, c = ct.c;
      var ccol = colorForUid(entry.uid);
      ctx.save();
      if (ct.remembered) ctx.globalAlpha = 0.6;    // as last seen: may have grown since
      ctx.fillStyle = "#0b1018";
      ctx.beginPath(); ctx.arc(c.x, c.y, HEX * .44, 0, 6.283); ctx.fill();
      ctx.strokeStyle = ccol; ctx.lineWidth = 2.4; ctx.stroke();
      ctx.fillStyle = "#fff";
      ctx.font = "bold " + Math.round(HEX * .46) + "px system-ui";
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(String(entry.c.pop), c.x, c.y + 1);
      if (labels) {
        var nm = entry.c.name || "City";
        ctx.font = "600 " + Math.round(HEX * .34) + "px system-ui";
        var tw = ctx.measureText(nm).width;
        var bh = HEX * .5, by = c.y + HEX * .5;
        ctx.fillStyle = "rgba(8,12,18,.9)";
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(c.x - tw / 2 - 5, by, tw + 10, bh, 4);
        else ctx.rect(c.x - tw / 2 - 5, by, tw + 10, bh);
        ctx.fill();
        ctx.strokeStyle = ccol; ctx.lineWidth = 1; ctx.stroke();
        ctx.fillStyle = ccol;
        ctx.textBaseline = "middle";
        ctx.fillText(nm, c.x, by + bh / 2 + 0.5);
      }
      if (envoyOn && entry.c.q != null) drawMissionBadge(ctx, c.x, c.y, missionAt(entry.uid, entry.c.q, entry.c.r));
      ctx.restore();
    });

    function flatRoute(keys, now, alpha) {
      ctx.save(); ctx.globalAlpha = alpha;
      for (var n = 1; n < keys.length; n++) {
        var a = S.map.tiles[keys[n - 1]], b = S.map.tiles[keys[n]];
        if (!a || !b) continue;
        a = hexAt(a); b = hexNear(b, a.x);
        for (var i = 1; i <= 4; i++) if (now || i < 4 || n < keys.length - 1)
          routeDot(ctx, a.x + (b.x - a.x) * i / 4, a.y + (b.y - a.y) * i / 4, HEX * 0.075, now && now[keys[n]]);
      }
      ctx.restore();
    }
    citySpots().forEach(function (k, i) {
      var c = hexAt(S.map.tiles[k]);
      ctx.save(); ctx.beginPath();
      for (var a = 0; a < 6; a++) { var g = Math.PI / 180 * (60 * a - 90); ctx.lineTo(c.x + HEX * 0.92 * Math.cos(g), c.y + HEX * 0.92 * Math.sin(g)); }
      ctx.closePath(); ctx.fillStyle = i ? "rgba(255,214,60,.2)" : "rgba(255,226,110,.42)"; ctx.fill();
      if (i) ctx.setLineDash([HEX * 0.2, HEX * 0.14]);
      ctx.strokeStyle = i ? "#ffe27a" : "#fff6d0"; ctx.lineWidth = HEX * (i ? 0.07 : 0.1); ctx.stroke(); ctx.setLineDash([]);
      ctx.translate(c.x, c.y + HEX * 0.42); if (!flagged(k)) drawCityMark(ctx, HEX * (i ? 0.3 : 0.35), !i);
      ctx.restore();
    });
    var goer = pickedUnit();
    if (goer) {
      var RC = reachOf(goer);
      if (RC.keys.length > 1) {
        ctx.save(); ctx.lineCap = "round"; ctx.beginPath();
        RC.edges.forEach(function (e) {
          var t = S.map.tiles[e[0]], c = hexAt(t), a = Math.PI / 180 * (60 * e[1] - 90), b = a + Math.PI / 3;
          ctx.moveTo(c.x + HEX * Math.cos(a), c.y + HEX * Math.sin(a)); ctx.lineTo(c.x + HEX * Math.cos(b), c.y + HEX * Math.sin(b));
        });
        ctx.strokeStyle = "rgba(8,12,18,.45)"; ctx.lineWidth = HEX * 0.13; ctx.stroke();
        ctx.strokeStyle = "#fff"; ctx.lineWidth = HEX * 0.065; ctx.stroke();
        ctx.restore();
      }
      flatRoute(newWay(goer), RC.now, 1);
    }
    if (S.empire && S.unitInfo) {
      (S.empire.units || []).forEach(function (u) {
        var info = S.unitInfo[u.id];
        if (u.id !== selectedUnit || !info || !info.path || info.path.length < 2) return;
        ctx.save();
        flatRoute(info.path, null, 1);
        var gt = S.map.tiles[info.path[info.path.length - 1]];
        if (gt) {
          var gc = hexAt(gt);
          ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.6;
          ctx.beginPath();
          ctx.moveTo(gc.x, gc.y + HEX * 0.18); ctx.lineTo(gc.x, gc.y - HEX * 0.38);
          ctx.stroke();
          ctx.fillStyle = PLAYER_COLORS[0];
          ctx.beginPath();
          ctx.moveTo(gc.x, gc.y - HEX * 0.38);
          ctx.lineTo(gc.x + HEX * 0.30, gc.y - HEX * 0.27);
          ctx.lineTo(gc.x, gc.y - HEX * 0.16);
          ctx.closePath(); ctx.fill();
        }
        ctx.restore();
      });
    }

    // Rival units, in their owner's colour, only where you can actually see.
    // Drawn under your own so yours stay readable on a shared tile.
    (S.rivals || []).forEach(function (p) {
      if (S.empire && p.uid === S.empire.uid) return;
      (p.units || []).forEach(function (u) {
        var k = u.q + "," + u.r, t = S.map.tiles[k];
        if (!t || (S.empire && !visible[k])) return;
        var c = hexAt(t);
        // Nudged off centre so a rival sharing your tile still shows from
        // under your own unit, which is drawn over the top of it.
        drawUnit(ctx, u.type, c.x + HEX * .22, c.y - HEX * .18, HEX,
                 colorForUid(p.uid), false);
      });
    });

    if (S.empire) {
      // Units sharing a tile are drawn as a little stack: the selected one (or
      // the first) on top, plain discs peeking out behind it, and a count. On
      // a city they sit in the corner so the city still shows.
      var stacks = {};
      (S.empire.units || []).forEach(function (u) {
        (stacks[u.q + "," + u.r] = stacks[u.q + "," + u.r] || []).push(u);
      });
      var cityTiles = {};
      (S.empire.cities || []).forEach(function (cy) { cityTiles[cy.q + "," + cy.r] = true; });
      Object.keys(stacks).forEach(function (k) {
        var t = S.map.tiles[k];
        if (!t) return;
        var c = hexAt(t);
        var list = stacks[k].slice().sort(function (a, b) { return a.id < b.id ? -1 : 1; });
        var top = list.filter(function (u) { return u.id === selectedUnit; })[0] || list[0];
        var onCity = cityTiles[k];
        var size = onCity ? HEX * 0.68 : HEX;
        var bx = onCity ? c.x + HEX * 0.48 : c.x, by = onCity ? c.y + HEX * 0.4 : c.y;
        var r = Math.max(9, size * 0.46);
        for (var b = Math.min(2, list.length - 1); b >= 1; b--) {
          ctx.save();
          ctx.beginPath(); ctx.arc(bx + b * r * 0.28, by - b * r * 0.22, r, 0, 6.283);
          ctx.fillStyle = "rgba(11,16,24,.92)"; ctx.fill();
          ctx.strokeStyle = PLAYER_COLORS[0]; ctx.lineWidth = Math.max(1.4, size * 0.05); ctx.stroke();
          ctx.restore();
        }
        drawUnit(ctx, top.type, bx, by, size, PLAYER_COLORS[0], top.id === selectedUnit);
        if (top.type === "builder") drawCharges(ctx, bx, by, r, top.charges);
        if (list.length > 1) {
          var rr = Math.max(6, HEX * 0.19), tx = bx + r * 0.95, ty = by - r * 0.95;
          ctx.save();
          ctx.beginPath(); ctx.arc(tx, ty, rr, 0, 6.283);
          ctx.fillStyle = PLAYER_COLORS[0]; ctx.fill();
          ctx.strokeStyle = "rgba(8,12,18,.9)"; ctx.lineWidth = 1.2; ctx.stroke();
          ctx.fillStyle = "#0b1018";
          ctx.font = "bold " + Math.round(rr * 1.25) + "px system-ui, sans-serif";
          ctx.textAlign = "center"; ctx.textBaseline = "middle";
          ctx.fillText(String(list.length), tx, ty + 0.5);
          ctx.restore();
        }
      });
    }

    drawOutposts(ctx, visible);

    var picks = sitePicks(), best = bestPicks();
    if (picks) {
      picks.forEach(function (k) {
        var pt = S.map.tiles[k];
        if (!pt) return;
        var pc = hexAt(pt);
        hexPath(ctx, pc.x, pc.y, HEX - 4);
        var good = best.indexOf(k) >= 0;
        ctx.fillStyle = good ? "rgba(255,226,110,.55)" : "rgba(255,210,74,.16)"; ctx.fill();
        ctx.save(); ctx.setLineDash(good ? [] : [HEX * .16, HEX * .12]);
        ctx.strokeStyle = "#ffd24a"; ctx.lineWidth = 2; ctx.stroke(); ctx.restore();
      });
    }

    if (selected) {
      var st = S.map.tiles[selected.q + "," + selected.r];
      if (st) {
        var sc = hexAt(st);
        hexPath(ctx, sc.x, sc.y, HEX - 1);
        ctx.strokeStyle = "#fff"; ctx.lineWidth = 2.5; ctx.stroke();
      }
    }
  }

  // Small numbers keep one decimal: 0.6 gold shouldn't read as +1 or +0.
  // Whole numbers: yields are kept with their fractions, shown rounded.
  function fmtYield(v) { return String(Math.round(v || 0)); }

  // What you can put into land: gold in 0.39+ games (gold_land); otherwise
  // culture, which gold tops up when the rules allow.
  function goldLand() { return !!(S && S.empire && S.empire.gold_land); }
  function landCurrency() { return goldLand() ? "gold" : "culture"; }
  function landBudget() {
    var res = (S.empire && S.empire.resources) || {}, rate = S.rules && S.rules.landGoldPerCulture;
    if (goldLand()) return res.gold || 0;
    return (res.culture || 0) + (rate ? (res.gold || 0) / rate : 0);
  }

  // Tiles you could buy or take with culture, outlined when "Claim land" is on.
  function drawLand(ctx, labels, visible, vx0, vy0, vx1, vy1) {
    var culture = landBudget();
    ctx.save();
    Object.keys(S.land.tiles).forEach(function (k) {
      var info = S.land.tiles[k], t = S.map.tiles[k];
      if (!info.ok || !t || (S.empire && !visible[k])) return;
      var c = hexAt(t);
      if (c.x < vx0 || c.x > vx1 || c.y < vy0 || c.y > vy1) return;
      var afford = culture >= info.cost;
      hexPath(ctx, c.x, c.y, HEX - 4);
      ctx.fillStyle = info.take ? "rgba(255,120,120,.14)" : "rgba(240,178,58,.14)";
      ctx.fill();
      ctx.setLineDash([HEX * 0.16, HEX * 0.12]);
      ctx.strokeStyle = info.take ? "#ff8a8a" : "#f0b23a";
      ctx.globalAlpha = afford ? 1 : 0.45;
      ctx.lineWidth = 1.8; ctx.stroke();
      ctx.setLineDash([]);
      if (labels) {
        ctx.font = "bold " + Math.round(HEX * .3) + "px system-ui";
        ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillStyle = "rgba(8,12,18,.85)";
        ctx.fillText(String(info.cost), c.x + 1, c.y - HEX * .42 + 1);
        ctx.fillStyle = info.take ? "#ffb3b3" : "#ffd88a";
        ctx.fillText(String(info.cost), c.x, c.y - HEX * .42);
      }
      ctx.globalAlpha = 1;
    });
    (S.land.pending || []).forEach(function (k) {
      var t = S.map.tiles[k];
      if (!t) return;
      var c = hexAt(t);
      hexPath(ctx, c.x, c.y, HEX - 4);
      ctx.setLineDash([2, 3]);
      ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5; ctx.stroke();
      ctx.setLineDash([]);
    });
    ctx.restore();
  }

  // Planted outposts: a flag in the owner's colour, and (in Claim land mode) a dotted
  // edge on the open tiles next to it that other players can't claim.
  // A planted Outpost: a stone cairn, a wooden pole with a gold tip, and a
  // waving swallowtail banner in its owner's colour.
  function drawOutpostFlag(ctx, cx, cy, h, col) {
    var ink = "#0b1018", px = cx - h * .10;
    ctx.save();
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    ctx.fillStyle = "rgba(0,0,0,.32)";                                   // shadow
    ctx.beginPath(); ctx.ellipse(cx, cy + h * .40, h * .27, h * .07, 0, 0, 6.283); ctx.fill();
    ctx.strokeStyle = ink; ctx.lineWidth = 1;
    [[cx - h * .02, cy + h * .33, h * .21, h * .085, "#aab4c3"],          // cairn
     [cx - h * .06, cy + h * .23, h * .14, h * .07, "#c3cbd7"],
     [cx - h * .09, cy + h * .15, h * .08, h * .05, "#d9dee6"]].forEach(function (st) {
      ctx.beginPath(); ctx.ellipse(st[0], st[1], st[2], st[3], 0, 0, 6.283);
      ctx.fillStyle = st[4]; ctx.fill(); ctx.stroke();
    });
    ctx.beginPath(); ctx.moveTo(px, cy + h * .20); ctx.lineTo(px, cy - h * .46);   // pole
    ctx.strokeStyle = ink; ctx.lineWidth = Math.max(2.6, h * .12); ctx.stroke();
    ctx.strokeStyle = "#a9713f"; ctx.lineWidth = Math.max(1.4, h * .065); ctx.stroke();
    ctx.beginPath();                                                      // banner
    ctx.moveTo(px, cy - h * .44);
    ctx.quadraticCurveTo(px + h * .22, cy - h * .52, px + h * .46, cy - h * .40);
    ctx.lineTo(px + h * .33, cy - h * .29);
    ctx.lineTo(px + h * .46, cy - h * .17);
    ctx.quadraticCurveTo(px + h * .22, cy - h * .26, px, cy - h * .14);
    ctx.closePath();
    ctx.fillStyle = col; ctx.fill();
    ctx.strokeStyle = ink; ctx.lineWidth = 1; ctx.stroke();
    ctx.beginPath(); ctx.arc(px + h * .17, cy - h * .30, h * .055, 0, 6.283);   // emblem
    ctx.fillStyle = "rgba(255,255,255,.9)"; ctx.fill();
    ctx.beginPath(); ctx.arc(px, cy - h * .48, h * .055, 0, 6.283);            // finial
    ctx.fillStyle = "#ffd24a"; ctx.fill(); ctx.stroke();
    ctx.restore();
  }

  function drawOutposts(ctx, visible) {
    var sets = [];
    if (S.empire) sets.push({ uid: S.empire.uid, list: S.empire.outposts || [] });
    (S.rivals || []).forEach(function (p) {
      if (!S.empire || p.uid !== S.empire.uid) sets.push({ uid: p.uid, list: p.outposts || [] });
    });
    sets.forEach(function (set) {
      var col = colorForUid(set.uid) || PLAYER_COLORS[0];
      set.list.forEach(function (o) {
        var key = o.q + "," + o.r;
        var t = S.map.tiles[key];
        if (!t || (S.empire && set.uid !== S.empire.uid && !visible[key])) return;
        var c = hexAt(t);
        if (landMode) {
          neighborKeys(key).forEach(function (nk) {
            var nt = S.map.tiles[nk];
            if (!nt || nt.owner || (S.empire && !visible[nk])) return;
            var nc = hexNear(nt, c.x);
            hexPath(ctx, nc.x, nc.y, HEX - 5);
            ctx.save(); ctx.setLineDash([2, 3]); ctx.strokeStyle = col; ctx.lineWidth = 1.4;
            ctx.stroke(); ctx.restore();
          });
        }
        drawOutpostFlag(ctx, c.x, c.y, HEX, col);
      });
    });
  }

  function setLandMode(on) {
    landMode = on;
    if (on) workCity = null;
    var b = $("landBtn");
    if (b) {
      b.textContent = X(on ? "Done" : "Claim land");
      b.className = "small" + (on ? " primary" : " ghost");
    }
    renderHint(); draw();
  }

  // -- panels ---------------------------------------------------------------
  function renderYields() {
    var strip = $("yieldStrip");
    strip.innerHTML = "";
    if (!S.empire) return;
    var r = S.empire.resources || {};
    var today = S.empire.today || {};
    var banked = { prod: 0, food: 0 };
    (S.empire.cities || []).forEach(function (c) {
      banked.prod += c.prod_stored || 0;
      banked.food += c.food_stored || 0;
    });

    // Production, food and science are spent as fast as they arrive, so show
    // what the next tenth of your usual day will bring (hud.per_tick: reviews
    // and worked tiles together); gold and culture are real stockpiles.
    var tick = S.perTick;
    var halfNow = function (key) { return !!(tick && isHalf(tick.half, key)); };
    var TIPS = {
      Production: T("tip.production", { unspent: num(banked.prod) }),
      Food: T("tip.food", { unspent: num(banked.food) }),
      Science: T("tip.science"),
      Gold: (tick ? T("tip.gold_per_tick", { gold: fmtYield(tick.gold), cards: tick.cards }) + " " : "") +
            (S.goldAllowance ? T("tip.gold", { paid: S.goldAllowance.paid, total: S.goldAllowance.total })
                             : T("tip.gold_sources")) + " " +
            (S.treasuryLimit == null ? T("tip.gold_no_limit") : T("tip.gold_limit", { limit: S.treasuryLimit })),
      Culture: T(S.works ? "tip.culture_049" : goldLand() ? "tip.culture_gold" : "tip.culture",
                 { streak: S.empire.streak || 0, renown: num(S.empire.renown || 0) })
    };
    // The bar itself is icons and numbers only: what you hold, then (quieter)
    // what the next cards bring in food, production and science. Pointing at it
    // opens the list with the names, what each earns, and tonight's upkeep.
    var hold = el("div", "bar-group"), flow = el("div", "bar-group flow"), rows = [];
    var full = goldLand() && S.treasuryLimit != null && (r.gold || 0) >= S.treasuryLimit - 0.5;
    function item(group, kind, text, name, cls) {
      var y = el("span", "bar-item y-" + kind + (cls ? " " + cls : ""));
      y.setAttribute("aria-label", name + " " + text);
      y.appendChild(el("i", "ydot"));
      // "118/250": the limit or target is quieter than what you have.
      var cut = text.indexOf("/"), amount = y.appendChild(el("b", null, cut < 0 ? text : text.slice(0, cut)));
      if (cut >= 0) amount.appendChild(el("s", null, text.slice(cut)));
      group.appendChild(y);
      return y;
    }
    function line(kind, name, have, gain, half, tip) { rows.push({ kind: kind, name: name, have: have, gain: gain, half: half, tip: tip }); }
    var goldTip = (full ? T("tip.gold_full") + " " : "") + TIPS.Gold;
    // Gold you hold, and the most your treasury can (older games have no limit).
    var goldText = num(r.gold) + (goldLand() && S.treasuryLimit != null ? "/" + num(S.treasuryLimit) : "");
    item(hold, "gold", goldText, full ? T("bar.gold_full") : X("Gold"), full ? "full" : "");
    line("gold", X("Gold"), goldText, tick && tick.gold, halfNow("gold"), goldTip);
    item(hold, "culture", num(r.culture), X("Culture"));
    line("culture", X("Culture"), num(r.culture), tick && tick.culture, halfNow("culture"),
         (tick ? T("tip.culture_per_tick", { culture: fmtYield(tick.culture), cards: tick.cards }) + " " : "") + TIPS.Culture);
    if (S.works) {
      // 0.49+: Renown is the score, not a currency.
      var wShare = S.works.paceShare == null ? 1 : S.works.paceShare;
      // Works and worked tiles (Heritage Sites, National Parks, tiles by wonders).
      var wNext = S.perTick && S.perTick.renown != null ? S.perTick.renown : S.works.perTick * wShare;
      item(hold, "renown", num(S.empire.renown || 0), T("bar.renown"));
      line("renown", T("bar.renown"), num(S.empire.renown || 0), wNext || null, wShare > 0 && wShare < 1,
           T("tip.renown_049", { renown: num(wNext) }));
    }
    // Land you own, against the Frontier target (coast doesn't count).
    var lu = S.land && S.land.upkeep, active = S.status === "active";
    var youRow = (S.race && S.race.players || []).filter(function (p) { return p.you; })[0];
    var landHeld = lu ? lu.land : youRow ? youRow.land : null;
    var landGoal = lu ? lu.target : S.race && S.race.targets && S.race.targets.frontier;
    // Land upkeep: how many more reviews today, and gold tonight, keep all your land.
    var landShort = lu && active ? Math.max(0, lu.needReviews - lu.reviews) : 0;
    var landGoldShort = lu && active ? Math.max(0, lu.fee - lu.gold) : 0;
    if (landHeld != null) {
      var landText = landGoal ? landHeld + "/" + landGoal : String(landHeld);
      var ly = item(hold, "land", landText, T("bar.land"), landShort || landGoldShort ? "short" : "");
      line("land", T("bar.land"), landText, null, false,
           lu && active ? upkeepText(lu) : T(landGoal ? "tip.land" : "tip.land_plain", { land: landHeld, target: landGoal }));
      // Only a shortfall shows on the bar: gold you still need tonight, reviews you still need today.
      if (landGoldShort) {
        var fee = el("em", "lshort y-gold red", "\u2212" + Math.ceil(landGoldShort));
        fee.appendChild(el("i", "lico"));
        ly.appendChild(fee);
      }
      if (landShort) {
        var need = el("em", "lshort y-reviews", "\u2212" + landShort);
        need.appendChild(el("i", "lico"));
        ly.appendChild(need);
      }
    }
    // A finished game earns nothing more: only what you ended with.
    if (S.status === "finished") rows.forEach(function (x) { x.gain = null; });
    else [[X("Food"), "food", tick ? tick.food : today.food, "food"],
     [X("Production"), "prod", tick ? tick.prod : today.prod, "prod"],
     [X("Science"), "sci", tick ? tick.science : today.science, "science"]
    ].forEach(function (t) {
      var text = "+" + (tick ? fmtYield(t[2]) : num(t[2]));
      item(flow, t[1], text, t[0], halfNow(t[3]) ? "halved" : "");
      line(t[1], t[0], "", t[2], halfNow(t[3]),
           (tick ? T("tip.per_tick", { resource: t[0], cards: tick.cards }) : T("tip.earned_today", { resource: t[0] })) + " " + TIPS[{ food: "Food", prod: "Production", sci: "Science" }[t[1]]]);
    });
    strip.appendChild(hold);
    if (flow.firstChild) strip.appendChild(flow);
    barList(rows, tick, lu && active ? lu : null, landShort, landGoldShort);

    // The panel's top line: what's left of your usual day, and which day it is.
    var over = S.status === "finished", doneToday = S.empire.reviews_today || 0, usual = S.empire.baseline || 0;
    var leftToday = Math.max(0, usual - doneToday);
    $("leftToday").textContent = over ? T("panel.game_over") : !leftToday ? T("panel.target_reached")
                                      : T("panel.left_today", { count: leftToday.toLocaleString() });
    $("leftToday").setAttribute("data-tip", T("panel.left_tip", { done: doneToday.toLocaleString(), usual: usual.toLocaleString() }));
    $("dayRing").hidden = over;
    $("dayRing").className = leftToday ? "" : "full";
    $("dayRing").style.setProperty("--p", (usual ? Math.min(100, 100 * doneToday / usual) : 0) + "%");
    var db = $("dayBadge");
    var sr = S.sandboxRivals;
    // 0.55.4+ games have no last day: just the day, and the length as a pace.
    var open = !!S.pacedLengths;
    db.textContent = sr && sr.day > S.empire.day
      ? T(open ? "bar.day_rivals_open" : "bar.day_rivals", { day: S.empire.day, days: S.targetDays, rivals: sr.day })
      : T(open ? "bar.day_open" : "bar.day", { day: S.empire.day, days: S.targetDays });
    db.setAttribute("data-tip", T(open ? "tip.day_open" : "tip.day", { length: lengthName(S.targetDays) }));
    // To-dos sit on the tabs where you deal with them: cities with nothing to
    // build, and research with nothing picked.
    // (No tooltip at all when there's nothing to do: an empty one shows a blank box.)
    function todo(id, on, tip) {
      var mark = $(id);
      mark.hidden = !on;
      if (on) mark.parentNode.setAttribute("data-tip", tip);
      else mark.parentNode.removeAttribute("data-tip");
    }
    todo("citiesTodo", S.status === "active" && (S.idleCities || []).length > 0, T("tip.idle"));
    todo("researchTodo", S.status === "active" && needsResearch(), T("tip.pick_research"));
    bringStay();
    renderNext();
    fitBar();
  }

  // Units told to stay put (S.staying): id -> the tile they stay on. Moving one ends it.
  // The add-on keeps it, so the review screen doesn't ask about them either.
  function bringStay() {       // up to 0.68.0 this page kept it
    try {
      var old = JSON.parse(localStorage.getItem("re_stay") || "null");
      if (!old || S.practice || !S.empire) return;
      localStorage.removeItem("re_stay");
      Object.keys(S.staying || {}).forEach(function (k) { old[k] = S.staying[k]; });
      S.staying = old;
      send({ action: "stay", units: old });
    } catch (e) {}
  }
  function setStay(u) {
    var keep = {}, staying = S.staying || {};
    ((S.empire && S.empire.units) || []).forEach(function (x) { if (staying[x.id] === x.q + "," + x.r) keep[x.id] = staying[x.id]; });
    keep[u.id] = u.q + "," + u.r;
    S.staying = keep;
    send({ action: "stay", units: keep });
  }
  // Going nowhere, and not told to stay.
  function unitWaits(u) {
    return !u.goal && !u.auto && !u.mission && (S.staying || {})[u.id] !== u.q + "," + u.r;
  }
  function unitPlace(u) {
    var best = null, far = 1e9;
    (S.empire.cities || []).forEach(function (c) {
      var d = tilesApart(c, u);
      if (d < far) { far = d; best = c; }
    });
    return best ? T(far ? "next.near" : "next.in", { city: best.name }) : T("next.waiting");
  }
  function goToUnit(id) {
    var u = ((S.empire && S.empire.units) || []).filter(function (x) { return x.id === id; })[0];
    if (!u) return;
    selectedUnit = u.id; selected = { q: u.q, r: u.r };
    renderHint(); renderTileInfo(); centerOnTile(u.q + "," + u.r); draw();
  }

  // Everything that waits on you, in order: cities, research, then units, one entry
  // for each kind. The unit you have picked is already in hand.
  function waitingList() {
    var out = [], idle = S.idleCities || [], ids = {};
    var c = (S.empire.cities || []).filter(function (x) { return x.id === idle[0]; })[0];
    if (c) out.push({ kind: "prod", name: T("next.build"), why: idle.length > 1 ? T("next.build_more", { city: c.name, count: idle.length - 1 }) : T("next.build_why", { city: c.name }),
                      go: function () { openCityBuild(c.id); }, id: c.id });
    if (trialChoice()) out.push({ kind: "sci", sign: "trial", name: T("next.trial"), why: T("next.trial_why"), go: function () { prizeOpen = true; renderPrize(); } });
    if (needsResearch()) out.push({ kind: "sci", name: T("next.research"), why: T("next.research_why"), go: showResearchChoices });
    kitWaiting().forEach(function (x) { out.push(x); });
    var units = (S.empire.units || []).filter(unitWaits), rest = units.filter(function (u) { return u.id !== selectedUnit; });
    (rest.length || out.length ? rest : units).forEach(function (u) { (ids[u.type] = ids[u.type] || []).push(u); });
    ["settler", "builder", "scout", "spy", "warrior", "sentry", "outpost"].forEach(function (type) {
      var list = ids[type], u = list && list[0];
      if (!u) return;
      var ready = type === "builder" && (((S.unitInfo || {})[u.id] || {}).options || []).some(function (o) { return o.ok; });
      out.push({ unit: type, name: T(type === "spy" && espionageOn() ? "next.spy" : ready || type === "settler" ? "next.use" : "next.move", { unit: S.rules.units[type].name }),
                 why: list.length > 1 ? T("next.count", { count: list.length }) : unitPlace(u), go: function () { goToUnit(u.id); }, id: u.id });
    });
    return out;
  }

  // Bottom right: what needs you next, with a symbol above it for each other thing.
  // Gone while the side panel is open or you're in the middle of something on the map.
  var nextSaid = "";
  function renderNext() {
    var b = $("nextBtn"), more = $("nextMore"), list = [], say = null;
    if (S && S.empire && S.status === "active" && !S.lesson && !panelOpen && !pickSite && !landMode && !workCity) {
      list = waitingList();
      say = list[0] || allDone();
    }
    var key = JSON.stringify([say, list]);
    if (key === nextSaid && b.hidden === !say) return;       // the same: leave what the pointer is on
    nextSaid = key;
    b.hidden = !say;
    more.innerHTML = "";
    if (!say) return;
    b.className = "next-btn " + (say.calm ? "calm" : say.kind ? "y-" + say.kind : "");
    b.disabled = !!say.calm;
    b.innerHTML = "";
    if (say.calm) b.innerHTML = '<svg viewBox="0 0 20 20"><path d="M4 10.5l4 4 8-9"/></svg>';
    else b.appendChild(nextSign(say));
    var words = el("span");
    words.appendChild(el("b", null, say.name));
    if (say.why) words.appendChild(el("small", null, say.why));
    b.appendChild(words);
    b.onclick = say.go || null;
    list.slice(1).reverse().forEach(function (x) {
      var d = el("button", "next-dot" + (x.kind ? " y-" + x.kind : ""));
      d.appendChild(nextSign(x));
      d.setAttribute("data-tip", x.name); d.setAttribute("aria-label", x.name);
      d.onclick = x.go;
      more.appendChild(d);
    });
  }
  function nextSign(x) {
    var i = el("i", "unit-sign");
    if (x.sign) { i.className += " line"; i.innerHTML = '<svg viewBox="0 0 24 24"><path d="' + (KIT_SIGNS[x.sign] || TECH_ICONS[x.sign]) + '"/></svg>'; return i; }
    if (x.kind) return el("i", "ydot");
    i.innerHTML = '<svg viewBox="0 0 48 48">' + UNIT_SIGNS[x.unit].map(function (d) { return '<path fill-rule="evenodd" d="' + d + '"/>'; }).join("") + "</svg>";
    return i;
  }

  // Nothing waits on you: says so, and what the next cards are for.
  function allDone() {
    var up = S.land && S.land.upkeep, soon = S.nextDone || {}, left = soon.left, why = "";
    var short = up ? Math.ceil(up.fee) - Math.floor(up.gold) : 0;
    if (short > 0) why = T("next.set_upkeep", { gold: num(short) });
    else if (left === 1) why = T("next.set_" + soon.kind + "_one", { item: soon.name });
    else if (left) why = T("next.set_" + soon.kind, { item: soon.name, cards: num(left > 10 ? Math.ceil(left / 5) * 5 : left) });
    return { calm: true, name: T("next.set"), why: why };
  }

  // Long numbers in a narrow window: closer together first, then without the rates
  // (they stay in the list).
  function fitBar() {
    var bar = $("topbar"), room = bar.querySelector(".grow");
    bar.classList.remove("tight", "tighter");
    if (!bar.offsetWidth) return;
    if (room.offsetWidth < 8) bar.classList.add("tight");
    if (room.offsetWidth < 4 && bar.scrollWidth > bar.clientWidth) bar.classList.add("tighter");
  }

  // The side panel: shut until a tab (or something on the map) opens it.
  var panelOpen = false;
  try { panelOpen = localStorage.getItem("re_panel") === "1"; } catch (e) {}
  function setPanel(on) {
    if (on === panelOpen) return;
    panelOpen = on;
    try { localStorage.setItem("re_panel", on ? "1" : "0"); } catch (e) {}
    $("game").classList.toggle("fold", !on);
    if (!on && debugOpen) setDebugOpen(false);
    if (!on && workCity) setWorkCity(null);
    if (S && S.map && $("game").classList.contains("visible")) { renderNext(); renderTileInfo(); draw(); }
  }

  // The list under the resource bar (CSS shows it while the pointer is on either).
  function barList(rows, tick, lu, landShort, landGoldShort) {
    var box = $("barList");
    box.innerHTML = "";
    var mode = S.practice ? T("practice.bar_title") : S.sandbox ? "Sandbox" : "";
    var head = el("div", "bar-head");
    var left = el("span", null, mode || T("bar.you_have"));
    if (mode) left.setAttribute("data-tip", T("tip.game_mode"));
    head.appendChild(left);
    head.appendChild(el("span", null, tick ? T("bar.per_tick", { cards: tick.cards })
                                      : S.status === "finished" ? "" : T("bar.today")));
    box.appendChild(head);
    function row(kind, name, have, gain, half, tip) {
      var d = el("div", "bar-row y-" + kind);
      d.appendChild(el("i", "ydot"));
      d.appendChild(el("span", null, name));
      d.appendChild(el("b", null, have));
      d.appendChild(el("em", half ? "halved" : null, gain == null ? "" : "+" + (tick ? fmtYield(gain) : num(gain))));
      if (tip) d.setAttribute("data-tip", tip);
      (col || box).appendChild(d);
    }
    // What you hold on the left, what only comes in on the right.
    var cols = el("div", "bar-cols"), col = null;
    [["gold", "culture", "renown"], ["food", "prod", "sci"]].forEach(function (kinds) {
      col = cols.appendChild(el("div"));
      rows.filter(function (x) { return kinds.indexOf(x.kind) >= 0; }).forEach(function (x) { row(x.kind, x.name, x.have, x.gain, x.half, x.tip); });
    });
    col = null;
    box.appendChild(cols);
    if (tick && isHalf(tick.half)) box.appendChild(el("div", "bar-note halved", halfTip()));
    var land = rows.filter(function (x) { return x.kind === "land"; })[0];
    if (!land) return;
    box.appendChild(el("div", "bar-line"));
    cols = box.appendChild(el("div", "bar-cols"));
    col = cols.appendChild(el("div"));
    row("land", land.name, land.have, null, false, land.tip);
    col = cols.appendChild(el("div"));
    if (lu && lu.fee >= 1) row("gold", T("bar.upkeep"), num(Math.round(lu.fee)), null, false,
      landGoldShort ? null : T("bar.land_upkeep_tip", { gold: Math.round(lu.fee) }));
    col = null;
    if (landGoldShort) box.appendChild(el("div", "bar-note bad", T("bar.land_short_gold_tip", { count: Math.ceil(landGoldShort) })));
    if (landShort) box.appendChild(el("div", "bar-note bad", T("bar.land_short_reviews_tip", { count: landShort })));
  }

  // Nothing being researched, something to pick, and research not pointed at the Trial.
  function needsResearch() {
    var t = (S.empire && S.empire.techs) || {};
    return !t.current && (S.available || []).length > 0 && !(S.scienceTrial && S.scienceTrial.focused);
  }

  function showResearchChoices() {
    guideTab("research");
    setTimeout(function () {
      var list = $("researchStart");
      if (list) { list.scrollIntoView({ block: "start", behavior: "smooth" }); pulse(list, "#researchStart"); }
    }, 60);
  }

  function renderCities() {
    var box = $("tab-cities");
    box.innerHTML = "";
    if (!S.empire) return;
    var info = {};
    (S.cityInfo || []).forEach(function (i) { info[i.id] = i; });

    if (!S.empire.cities.length) {
      box.appendChild(el("p", "muted", T("city.none")));
      return;
    }
    // One city is shown in full at a time; the rest are two-line rows (what
    // they make, what they're building, anything that needs you). Any city can
    // be folded, even an only one. The open one is remembered; a city whose
    // build list is open is always the open one.
    var ids = S.empire.cities.map(function (x) { return x.id; });
    if (activeCity && ids.indexOf(activeCity) !== -1) openCity = activeCity;
    if (openCity !== "none" && ids.indexOf(openCity) === -1) openCity = rememberedCity(ids);
    kitRows(box);
    S.empire.cities.forEach(function (c) {
      var ci = info[c.id] || {};
      var idle = (S.idleCities || []).indexOf(c.id) !== -1;
      var open = c.id === openCity;
      var card = el("div", "card city-card " + (open ? "open" : "closed") + (idle ? " idle" : ""));
      card.setAttribute("data-city", c.id);
      if (!open) {
        card.appendChild(cityRow(c, ci));
        card.onclick = function () { setOpenCity(c.id); centerOnTile(c.q + "," + c.r); };
        box.appendChild(card);
        return;
      }
      // Focus only means something with a second city to compare against, and
      // only in games where cities share one pool (before 0.40).
      var canFocus = S.empire.cities.length > 1 && ci.canFocus !== false;
      var h = el("h3");
      var nameLine = el("span", "city-name-line");
      nameLine.appendChild(el("span", null, c.name));
      if (canFocus && ci.focused) {
        var badge = el("span", "focus-badge", T("city.focus_active"));
        badge.setAttribute("data-tip", T("city.focus_tip"));
        nameLine.appendChild(badge);
      }
      h.appendChild(nameLine);
      h.appendChild(el("span", "muted", X("pop {n}", { n: c.pop })));
      h.className = "city-open-head";
      var playing = S.status === "active", placed = (ci.locked || []).length;
      if (playing && placed) h.appendChild(unlockButton(c, placed));
      h.appendChild(el("span", "city-chevron", "\u25BE"));
      h.setAttribute("data-tip", T("city.fold_tip"));
      h.onclick = function () { setOpenCity("none"); };
      card.appendChild(h);

      // What the city's tiles pay at the next payout, in one row with the
      // resource dots: the same numbers the top bar adds up (so production and
      // culture show at half past your usual day). The tooltip has the full
      // rates and the city's nightly production.
      var ty = ci.tileTick || {}, tn = ci.tileNext || ty;
      var nightly = (ci.localProduction || 0) * (ci.productionMultiplier || 1);
      var day = { food: tn.food || 0, prod: tn.prod || 0, gold: tn.gold || 0,
                  culture: tn.culture || 0, renown: tn.renown || 0, science: tn.science || 0 };
      var row = el("div", "city-yields");
      var kinds = [["food", "y-food", "food"], ["prod", "y-prod", "prod"], ["gold", "y-gold", "gold"],
       ["culture", "y-culture", "culture"], ["renown", "y-renown", "renown"],
       ["science", "y-sci", "science"]].filter(function (k) {
        return day[k[0]] || k[0] === "food" || k[0] === "prod" || (playing && k[0] === "gold");
      });
      kinds.forEach(function (k) {
        var pick = playing && (k[0] === "food" || k[0] === "prod" || k[0] === "gold");
        var a = pick ? favourChip(c, ci, k[0]) : el("span", "bonus-amt");
        a.classList.add(k[1]);
        a.appendChild(el("i", "ydot"));
        a.appendChild(el("b", isHalf(tn.half, k[0]) ? "halved" : null, num(day[k[0]])));    // the icon names it; tinted at half
        a.setAttribute("aria-label", num(day[k[0]]) + " " + X(k[2] === "prod" ? "production" : k[2]));
        row.appendChild(a);
      });
      row.appendChild(el("span", "muted per-tick-note", T("city.per_payout", { cards: ci.payoutCards || 10 })));
      row.setAttribute("data-tip", T("city.yields_tip", {
        food: num(ty.food), prod: num(ty.prod), gold: num(ty.gold),
        percent: ci.tileTickPercent || 10, nightly: num(nightly) }) +
        (isHalf(tn.half) ? " " + halfTip() : "") +
        (ci.palace ? " " + T("city.palace_tip", { prod: ci.palace }) : ""));
      card.appendChild(row);

      if (canFocus && !ci.focused) {
        var focus = el("button", "small city-focus-btn", T("city.focus_button"));
        focus.setAttribute("data-tip", T("city.focus_tip"));
        focus.onclick = function () { send({ action: "focus_city", cityId: c.id }); };
        card.appendChild(focus);
      }

      var nw = (c.worked || []).length;
      if (nw < c.pop) card.appendChild(el("div", "muted", T("city.some_working", { working: nw, pop: c.pop })));

      var need = ci.growthNeed || 1;
      card.appendChild(meter(T("city.meter_food"), c.food_stored || 0, need, "food"));

      card.appendChild(buildBox(c, ci));

      var trades = tradeList(c);
      if (trades) card.appendChild(trades);

      // 0.49+ (works): the Works this city holds, and culture to buy more.
      if (S.works) { var wb = worksBox(c); if (wb) card.appendChild(wb); }
      box.appendChild(card);
    });
    fitYieldRows(box);
  }

  // A labelled bar on one line: "Food [=====   ] 34/100".
  // The queue, and under it the row that opens the build list in the same box.
  var ADD_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3v10M3 8h10"/></svg>',
      DOWN_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 6l4 4 4-4"/></svg>';
  function buildBox(c, ci) {
    var box = el("div", "build-box"), busy = c.queue && c.queue.length;
    function show(on) {
      activeCity = on ? c.id : null;
      renderCities();
      if (on) centerOnTile(c.q + "," + c.r);
    }
    if (busy) box.appendChild(queueList(c, ci));
    if (activeCity === c.id) { box.appendChild(buildList(c, ci, function () { show(false); })); return box; }
    var row = button("add-row" + (busy ? "" : " idle"), null, function () { show(true); }), plus = el("i"), t = el("span", "bq-text");
    plus.innerHTML = ADD_ICON;
    row.appendChild(el("span", "bq-pic")).appendChild(plus);
    t.appendChild(el("b", null, T(busy ? "queue.add" : "queue.choose")));
    if (!busy && (c.prod_stored || 0) >= 1) t.appendChild(el("small", null, T("city.idle_saved", { production: num(c.prod_stored) })));
    row.appendChild(t);
    row.insertAdjacentHTML("beforeend", DOWN_ICON);
    row.setAttribute("aria-expanded", "false");
    box.appendChild(row);
    return box;
  }
  // What the city is making, in order: the one being built with its progress, then the
  // rest. Each says how many cards away it is (ci.queueLeft, hud.queue_left).
  var FIRST_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 2.5h10M8 14V6M4.5 9.2 8 5.7l3.5 3.5"/></svg>',
      UP_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 13V3.500M4 7.300 8 3.300l4 4"/></svg>',
      GONE_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg>';
  // What a city makes: production each payout, and the cards a payout takes.
  function cityPace(ci) { return { rate: ((ci.tileNext || {}).prod != null ? ci.tileNext : ci.tileTick || {}).prod || 0, cards: ci.payoutCards || 10 }; }
  // About how many cards an amount of production takes in this city, or null.
  function cardsFor(ci, amount) { var p = cityPace(ci); return p.rate > 0 && amount > 0 ? Math.max(1, Math.ceil(amount / p.rate * p.cards)) : null; }
  function queueList(c, ci) {
    var ul = el("ul", "build-queue");
    c.queue.forEach(function (q, i) {
      var spec = specFor(q.kind, q.id) || {}, name = spec.name || q.id, turns = q.kind === "project" && spec.converts, left = (ci.queueLeft || [])[i];
      var li = el("li", i ? null : "now"), art = el("span", "bq-pic"), pic = modelPic(q.id), t = el("div", "bq-text");
      if (pic) art.appendChild(pic);
      else { art.classList.add(projectColor(spec, q.kind)); art.appendChild(el("i", "ydot")); }
      li.appendChild(art);
      t.appendChild(el("b", null, name));
      var when = left == null ? "" : left === 1 ? T(i ? "queue.next" : "queue.done_next") : T(i ? "queue.in" : "queue.done_in", { cards: num(left) });
      if (turns) {
        var makes = ((ci.buildable || []).filter(function (b) { return b.kind === q.kind && b.id === q.id; })[0] || {}).gain;
        when = i ? T("queue.after") : T(makes && makes[spec.converts] ? "queue.making_rate" : "queue.making",
          { rate: makes && makes[spec.converts], cards: num(cityPace(ci).cards), amount: num(q.progress || 0), unit: X(spec.converts) });
      }
      else {
        var cost = (ci.queueCosts || [])[i] != null ? ci.queueCosts[i] : spec.cost || 0, sci = paidInScience(q.kind, q.id);
        if (!i) {
          var bar = el("div", "bar " + (sci ? "sci" : "prod"));
          bar.appendChild(el("i")).style.width = Math.min(100, 100 * (q.progress || 0) / (cost || 1)) + "%";
          t.appendChild(bar);
        }
        if (!i || q.progress > 0) when = T("queue.made", { made: num(q.progress || 0), cost: num(cost) }) + (sci ? " " + T("build.science_unit") : "") + (when ? " \u00b7 " + when : "");
      }
      if (when) {
        var said = el("small", null, when), pace = cityPace(ci);
        if (turns && !i && makes && makes[spec.converts]) said.setAttribute("data-tip", T("queue.making", { amount: num(q.progress || 0), unit: X(spec.converts) }));
        if (!turns && !sci && left != null && pace.rate > 0)      // why it takes this many here
          said.setAttribute("data-tip", T(i ? "queue.why_after" : "queue.why", { left: num(Math.max(0, cost - (q.progress || 0))), city: c.name, rate: num(pace.rate), cards: num(pace.cards) }));
        t.appendChild(said);
      }
      li.appendChild(t);
      function act(icon, tip, action) {
        var b = button("bq-act", null, function () { send({ action: action, cityId: c.id, index: i }); });
        b.innerHTML = icon;
        b.setAttribute("aria-label", tip + ": " + name); b.setAttribute("data-tip", tip);
        li.appendChild(b);
      }
      if (i && !turns) act(FIRST_ICON, T("queue.first"), "queue_first");
      act(GONE_ICON, T("city.unqueue"), "unqueue");
      ul.appendChild(li);
    });
    return ul;
  }
  // What this city's buildings turn into something else when you ask: a row each, the trade
  // itself on the button. With nothing to trade it shows a usual one, grayed, and the row says why.
  function tradeList(c) {
    var ul = el("ul", "build-queue trades");
    function row(id, name, note, from, to, ok, tip, action) {
      var li = el("li"), art = el("span", "bq-pic"), t = el("div", "bq-text"), b = button("swap to-" + to[0], null, function () { send({ action: action }); });
      art.appendChild(modelPic(id) || el("i")); li.appendChild(art);
      t.appendChild(el("b", null, name)); t.appendChild(symbols("small", null, note)); li.appendChild(t);
      function amount(k) { var a = el("span", "bonus-amt " + k[0]); a.appendChild(el("i", "ydot")); a.appendChild(el("b", null, num(k[1]))); return a; }
      b.appendChild(amount(from));
      b.insertAdjacentHTML("beforeend", '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8h10M9.5 4.5 13 8l-3.5 3.5"/></svg>');
      b.appendChild(amount(to));
      b.disabled = !ok; b.setAttribute("data-tip", tip); b.setAttribute("aria-label", name + ": " + tip);
      li.appendChild(b); ul.appendChild(li);
    }
    var mint = S.mint, lab = S.lab, fund = S.fund;
    // Mints and Research Labs work for the whole empire: the row sits in the first city with one.
    var mintCity = mint && S.empire.cities.filter(function (x) { return (x.buildings || []).indexOf("mint") !== -1; })[0];
    if (mintCity && mintCity.id === c.id) {
      var give = mint.culture || mint.left || mint.perDay;
      row("mint", S.rules.buildings.mint.name,
          mint.left <= 0 ? T("trade.done") : mint.full ? T("trade.full") : mint.culture <= 0 ? T("trade.no_culture") : T("trade.left", { left: num(mint.left) }),
          ["y-culture", give], ["y-gold", mint.gold || Math.floor(give * mint.rate)], mint.culture > 0,
          mint.culture > 0 ? T("mint.tip", { per_day: mint.perDay, left: mint.left }) : mint.left <= 0 ? T("mint.used_up", { per_day: mint.perDay })
            : mint.full ? T("mint.treasury_full") : T("mint.no_culture"), "mint_gold");
    }
    if (lab && lab.cityId === c.id) {
      var pay = lab.gold || lab.left || lab.perDay;
      row("research_lab", S.rules.buildings.research_lab.name,
          lab.left <= 0 ? T("trade.done") : lab.gold <= 0 ? T("trade.no_gold") : T("trade.left", { left: num(lab.left) }),
          ["y-gold", pay], ["y-sci", lab.gold > 0 ? lab.science : pay / lab.rate * lab.each], lab.gold > 0,
          lab.gold > 0 ? T(lab.each > 1 ? "lab.tip_066" : "lab.tip", { left: lab.left, rate: lab.rate, each: lab.each })
            : lab.left <= 0 ? T("lab.used_up") : T("lab.no_gold"), "run_experiments");
    }
    if (fund && fund.cityId === c.id) {
      row("helix_institute", S.rules.wonders.helix_institute.name,
          fund.left === 0 ? T("trade.done") : !fund.ok ? T("trade.needs_culture", { culture: num(fund.culture) })
            : fund.left == null ? T("trade.no_limit") : T("trade.left", { left: num(fund.left) }),
          ["y-culture", fund.culture], ["y-sci", fund.science], fund.ok,
          fund.ok ? T("fund.tip", { culture: fund.culture, science: fund.science, city: fund.city }) : fund.why, "fund_research");
    }
    return ul.firstChild ? ul : null;
  }

  // The colour (and symbol) of something with no picture: what it makes.
  function projectColor(spec, kind) {
    return { gold: "y-gold", science: "y-sci", culture: "y-culture" }[spec.converts] || (kind === "project" ? "y-sci" : "y-prod");
  }
  // Whether something is being built already, so that what you add waits its turn.
  function cityBusy(city) {
    return (city.queue || []).some(function (q) { return !(specFor(q.kind, q.id) || {}).converts; });
  }

  function meter(label, have, need, kind, unit) {
    var m = el("div", "city-meter " + kind);
    m.appendChild(el("span", "meter-label", label));
    var bar = el("div", "bar " + kind);
    bar.appendChild(el("i")).style.width = Math.min(100, 100 * have / (need || 1)) + "%";
    m.appendChild(bar);
    m.appendChild(el("span", "meter-num", num(have) + "/" + num(need) + (unit || "")));
    return m;
  }

  // A closed city: name, size and what it makes on the first line; what it's
  // building (or that it's idle) and anything needing you on the second; its
  // food toward growing on the third.
  // The resources a payout lists as paid at half ("half": keys, from
  // hud.half_keys / _next_payout); with no key, whether any are.
  function isHalf(list, key) {
    if (!list || !list.length) return false;
    return key == null || list.indexOf(key) >= 0;
  }

  function halfTip() {
    if (S && S.perTick && S.perTick.quarter) return T("city.quarter_tip");
    return T(S && S.halfPastDay ? "city.half_tip_054" : "city.half_tip");
  }

  function cityRow(c, ci) {
    var wrap = el("div", "city-row");
    var top = el("div", "city-row-top");
    top.appendChild(el("b", "city-row-name", c.name));
    // Population as a small figure and its number, so the name keeps its room.
    var pop = el("span", "city-row-pop");
    pop.appendChild(el("i", "pop-ico"));
    pop.appendChild(document.createTextNode(String(c.pop)));
    pop.setAttribute("data-tip", T("city.pop_tip", { pop: c.pop }));
    top.appendChild(pop);
    var ty = ci.tileNext || ci.tileTick || {};       // the next payout, as the top bar and the open card
    var yl = el("span", "city-row-yields");
    var shown = [["food", "y-food", ty.food || 0], ["prod", "y-prod", ty.prod || 0],
     ["gold", "y-gold", ty.gold || 0], ["culture", "y-culture", ty.culture || 0],
     ["renown", "y-renown", ty.renown || 0], ["science", "y-sci", ty.science || 0]].filter(function (k) {
      return k[2] || k[0] === "food" || k[0] === "prod";     // only what the city makes
    });
    shown.forEach(function (k) {
      var a = el("span", "bonus-amt " + k[1]);
      a.appendChild(el("i", "ydot"));
      a.appendChild(el("b", isHalf(ty.half, k[0]) ? "halved" : null, num(k[2])));     // tinted at half
      yl.appendChild(a);
    });
    if (isHalf(ty.half)) yl.setAttribute("data-tip", halfTip());
    top.appendChild(yl);     // flush right: the whole row opens the city, so no arrow
    wrap.appendChild(top);
    var sub = el("div", "city-row-sub");
    var head = (c.queue || [])[0];
    var hs = head ? specFor(head.kind, head.id) || {} : null;
    if (head && !hs.converts) {
      var cost = (ci.queueCosts || [])[0] != null ? ci.queueCosts[0] : hs.cost;
      sub.appendChild(el("span", "city-row-item", hs.name || head.id));
      var bar = el("div", "bar prod mini");
      bar.appendChild(el("i")).style.width = Math.min(100, 100 * (head.progress || 0) / (cost || 1)) + "%";
      sub.appendChild(bar);
      if ((c.queue || []).length > 1) sub.appendChild(el("span", "muted", "+" + (c.queue.length - 1)));
    } else if (head) {
      sub.appendChild(el("span", "muted", hs.name || head.id));
    } else {
      sub.appendChild(el("span", "city-badge warn", T("city.idle_short")));
    }
    wrap.appendChild(sub);
    // Food toward the next citizen, under the build, as the open card's meters stack.
    var fneed = ci.growthNeed || 1, fhave = c.food_stored || 0;
    var food = el("div", "city-row-sub city-row-food");
    food.setAttribute("data-tip", T("city.meter_food") + " " + num(fhave) + "/" + num(fneed));
    food.appendChild(el("span", "city-row-item", T("city.meter_food")));
    var fbar = el("div", "bar food mini");
    fbar.appendChild(el("i")).style.width = Math.min(100, 100 * fhave / fneed) + "%";
    food.appendChild(fbar);
    wrap.appendChild(food);
    return wrap;
  }

  function rememberedCity(ids) {
    try {
      var k = window.localStorage.getItem("re.openCity");
      if (k && ids.indexOf(k) !== -1) return k;
    } catch (e) { /* no storage here: start with the capital */ }
    return ids[0];
  }

  // Which yield the city's citizens go for, and how many you placed yourself.
  // Food, production and gold on the open city's card are buttons: click one
  // and the city's citizens go for those tiles first; click again to stop.
  function favourChip(c, ci, kind) {
    var on = ci.tileFocus === kind, b = el("button", "bonus-amt favour" + (on ? " on" : ""));
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.setAttribute("data-tip", T(on ? "city.favour_off_tip" : "city.favour_" + kind));
    b.onclick = function () { send({ action: "tile_focus", cityId: c.id, focus: on ? null : kind }); };
    return b;
  }

  // In the city's heading, only while you have citizens placed by hand.
  function unlockButton(c, count) {
    var u = el("button", "small ghost unlock", T("city.unlock_button", { count: count }));
    u.setAttribute("data-tip", T("city.unlock_tip"));
    u.onclick = function (e) { e.stopPropagation(); send({ action: "auto_worked", cityId: c.id }); };
    return u;
  }

  function setOpenCity(id) {
    openCity = id;
    if (S.status === "active" && !landMode && !pickSite) setWorkCity(id === "none" ? null : id);
    if (activeCity && activeCity !== id) activeCity = null;     // its build list goes with it
    try { window.localStorage.setItem("re.openCity", id); } catch (e) { /* fine without */ }
    renderCities();
  }

  // Works (0.49+ games): one row per slot, grouped by kind. A filled slot
  // shows its Work; the first empty one carries the Buy button.
  // -- Works: a miniature of each piece ---------------------------------
  // Each title (rules.WORK_TITLES) gets its own little picture beside its name:
  // paintings in a gilt frame, statues on a plinth, books and scrolls by cover.
  // Titles past the list ("... II") draw as the one they repeat; anything else
  // (a title from an older list) gets a plain frame or cover in a colour of its own.
  var WORK_SCENES = {
    "The Weaver at Dawn": function () {
      return sky("#f2a65a", "#f7d9a0") + '<circle cx="7" cy="12.5" r="3.4" fill="#ffe7a8"/>' +
        '<rect x="1.5" y="12.5" width="21" height="4" fill="#9a6b3f"/>' +
        '<path d="M13 4v9M15 4v9M17 4v9M19 4v9" stroke="#6b4426" stroke-width=".7"/>' +
        '<path d="M12.3 4h7.4M12.3 13h7.4" stroke="#4a2e18" stroke-width="1.1"/>' +
        '<path d="M13 7.5h6M13 9.5h6" stroke="#c0392b" stroke-width=".9"/>';
    },
    "Storm over the Delta": function () {
      return sky("#2b3445", "#56627a") + '<rect x="1.5" y="12" width="21" height="4.5" fill="#3b6b82"/>' +
        '<path d="M2 15c3-1 4 0 6-1.5M10 16.5c2-2 5-1.5 6-3M16 14c2 0 4 1 6.5 0" stroke="#7fb6c9" stroke-width=".7" fill="none"/>' +
        '<path d="M14 2.5l-2.6 4.6h2.2l-2.4 4.4 5-5.6h-2.3l1.9-3.4z" fill="#ffe06b"/>' +
        '<ellipse cx="6" cy="4.5" rx="4.5" ry="2" fill="#1d2431" opacity=".8"/>';
    },
    "Portrait of a Scholar": function () {
      return sky("#3a2a20", "#5a4030") + '<path d="M5 17c0-4.5 3-6.5 7-6.5s7 2 7 6.5z" fill="#7b2d2d"/>' +
        '<circle cx="12" cy="7.6" r="3.1" fill="#e2b48c"/>' +
        '<path d="M8.6 6.4c.4-2.6 6.4-2.6 6.8 0z" fill="#1f1a16"/>' +
        '<path d="M10.2 12.2l1.8 2 1.8-2" stroke="#e8d9b0" stroke-width=".7" fill="none"/>';
    },
    "The Green Fresco": function () {
      return sky("#a9c49a", "#c9d9b4") + '<path d="M3 15c3-5 5-8 9-9s6 3 9 1" stroke="#4f7a45" stroke-width="1.1" fill="none"/>' +
        '<ellipse cx="7" cy="10" rx="1.6" ry=".8" transform="rotate(-35 7 10)" fill="#5f8f4f"/>' +
        '<ellipse cx="12.5" cy="6.4" rx="1.6" ry=".8" transform="rotate(20 12.5 6.4)" fill="#5f8f4f"/>' +
        '<ellipse cx="17.6" cy="7.6" rx="1.6" ry=".8" transform="rotate(-20 17.6 7.6)" fill="#5f8f4f"/>' +
        '<path d="M15 2l-1 3 1.5 2M4 4l2 1.5" stroke="#8a9a7a" stroke-width=".5" fill="none"/>';
    },
    "The Ash Garden": function () {
      return sky("#8d8d8d", "#b9b5ae") + '<rect x="1.5" y="13" width="21" height="3.5" fill="#55504a"/>' +
        '<path d="M6 13V7M6 9l-2-2M6 8.5l2-2M17 13V6M17 8l-2.2-2M17 7.5l2-1.8" stroke="#2f2b28" stroke-width=".9" fill="none"/>' +
        '<circle cx="11.5" cy="12.2" r="1.3" fill="#d2463a"/><path d="M11.5 13.4v1.6" stroke="#3d5a35" stroke-width=".6"/>' +
        '<g fill="#e8e4dc" opacity=".8"><circle cx="4" cy="4" r=".4"/><circle cx="10" cy="3" r=".35"/>' +
        '<circle cx="13.5" cy="7" r=".4"/><circle cx="20" cy="4.5" r=".35"/><circle cx="8.5" cy="9.5" r=".3"/></g>';
    },
    "Still Life with Lamps": function () {
      return sky("#241b16", "#3a2b22") + '<rect x="1.5" y="12.4" width="21" height="4.1" fill="#6b4a2e"/>' +
        '<circle cx="8" cy="7.2" r="3.6" fill="#ffcf6b" opacity=".25"/><circle cx="16" cy="8.2" r="3" fill="#ffcf6b" opacity=".2"/>' +
        '<path d="M6 12.4c0-2 1-2.6 2-2.6s2 .6 2 2.6z" fill="#c08a3e"/><path d="M8 9.6c-.7-1-.2-2.2 0-2.8.3.7.9 1.6 0 2.8z" fill="#ffd36a"/>' +
        '<path d="M14.4 12.4c0-1.6.8-2.1 1.6-2.1s1.6.5 1.6 2.1z" fill="#a8743a"/><path d="M16 10.2c-.6-.8-.2-1.8 0-2.3.3.6.8 1.3 0 2.3z" fill="#ffd36a"/>' +
        '<circle cx="11.6" cy="11.6" r=".9" fill="#b33a3a"/>';
    },
    "The Harbour at Night": function () {
      return sky("#101a33", "#22305a") + '<rect x="1.5" y="11" width="21" height="5.5" fill="#16264a"/>' +
        '<circle cx="17.5" cy="5" r="2.2" fill="#f3ecc8"/><path d="M17.5 11.5v4.5" stroke="#f3ecc8" stroke-width=".9" stroke-dasharray="1 .8" opacity=".7"/>' +
        '<path d="M5 11h6l-1 1.6H6z" fill="#0a0f1c"/><path d="M8 11V5.5l2.6 4.6H8" fill="#d9d2b8" stroke="#0a0f1c" stroke-width=".4"/>' +
        '<circle cx="3.5" cy="9.6" r=".5" fill="#ffcf6b"/>';
    },
    "Bridge in Autumn": function () {
      return sky("#9fc3d8", "#d7e6ea") + '<rect x="1.5" y="12" width="21" height="4.5" fill="#4f7f96"/>' +
        '<circle cx="4.5" cy="8.5" r="3" fill="#d9792b"/><circle cx="19.5" cy="8" r="3.2" fill="#c4502a"/><circle cx="21" cy="10.5" r="2" fill="#e4a33a"/>' +
        '<path d="M5 12.6c2-4.4 12-4.4 14 0" stroke="#7a6a5a" stroke-width="1.6" fill="none"/>' +
        '<path d="M8 15c2-1.6 6-1.6 8 0" stroke="#7a6a5a" stroke-width=".6" fill="none" opacity=".5"/>';
    },
    "The Gilded Map": function () {
      return sky("#e7d6a8", "#d9c38c") + '<path d="M3 5c3 0 4 2 7 1.5s3 3 6 2.6 3-2 6-1.6M3 12c4-1 5 1 8 .4s5 1 11-1" stroke="#b8862f" stroke-width="1" fill="none"/>' +
        '<circle cx="17" cy="12.5" r="2" fill="none" stroke="#7a4f1e" stroke-width=".6"/>' +
        '<path d="M17 10v5M14.5 12.5h5" stroke="#7a4f1e" stroke-width=".5"/><path d="M7 9l1 .9-1 .9-1-.9z" fill="#c0392b"/>';
    },
    "Dancer in Blue": function () {
      return sky("#1a1626", "#2a2340") + '<path d="M8 1.5h8l3 15H5z" fill="#fff4c8" opacity=".12"/>' +
        '<circle cx="12.4" cy="5" r="1.4" fill="#e2b48c"/>' +
        '<path d="M12.2 6.4l-.6 3.6c-3.4 1-5.4 3.4-5.6 5.6 3 .8 8.4.8 11.6-.6-1-2.2-2.8-4-5.2-5l.4-3.4" fill="#3d6fd1"/>' +
        '<path d="M11.8 7.4l-4.2-2.2M12.8 7.4l3.8-3.6" stroke="#e2b48c" stroke-width=".7"/>';
    },
    "The Old Orchard": function () {
      return sky("#9ccbe8", "#d8eef6") + '<path d="M1.5 13c5-3 9-1 12-2s6-1.6 9 .4v5.1h-21z" fill="#6f9e4a"/>' +
        '<g fill="#3f6e33"><circle cx="6" cy="9" r="2.6"/><circle cx="13" cy="8" r="2.8"/><circle cx="19.5" cy="9.2" r="2.4"/></g>' +
        '<path d="M6 11.4v1.8M13 10.6v2M19.5 11.4v1.6" stroke="#5a3d22" stroke-width=".9"/>' +
        '<g fill="#d94a3a"><circle cx="5" cy="8.4" r=".5"/><circle cx="7" cy="9.6" r=".5"/><circle cx="12.2" cy="7" r=".5"/>' +
        '<circle cx="14" cy="8.6" r=".5"/><circle cx="19" cy="8.4" r=".5"/></g>';
    },
    "Mosaic of the Four Winds": function () {
      var s = '<rect x="1.5" y="1.5" width="21" height="15" fill="#2a3a44"/>', c = ["#3f8a8c", "#c9a24a", "#2f6f8a", "#b86a3c"];
      for (var y = 0; y < 5; y++) for (var x = 0; x < 7; x++)
        s += '<rect x="' + (1.9 + x * 3) + '" y="' + (1.9 + y * 3) + '" width="2.4" height="2.4" fill="' + c[(x * 3 + y * 5 + x * y) % 4] + '" opacity=".55"/>';
      return s + '<path d="M12 2.6l1.3 5.1L18.4 9l-5.1 1.3L12 15.4l-1.3-5.1L5.6 9l5.1-1.3z" fill="#f1e2b0"/>' +
        '<circle cx="12" cy="9" r="1" fill="#2a3a44"/>';
    }
  };
  // Statues stand on a plinth in a niche rather than hang in a frame.
  var WORK_STATUES = {
    "Bronze Horse": '<path d="M5 12.6l1.4-4c.3-1.4 1.6-2.2 3-2l4.2.4 2-2.6 1.4.6-.4 1.6 1.2 1.6-1 .8-1.6-1-.8 2.2-.4 2.4h-1.2l.2-2.2-3.6-.2-1.2 2.4H7.8l.6-2.4-2 2.4z" fill="#b07a3c"/>' +
      '<path d="M9 7l4.2.4" stroke="#e0aa62" stroke-width=".6"/>',
    "The Sleeping Lion": '<path d="M4 12.6c0-2.4 2.4-3.6 5-3.6h5.6c.4-1.8 1.8-2.8 3.4-2.6 1.8.2 2.8 1.6 2.6 3.4-.1 1.4-.8 2.2-1.6 2.8z" fill="#cfc6b4"/>' +
      '<circle cx="17.6" cy="9.4" r="2.4" fill="#b7ad98"/><path d="M16.6 9.6h1.2" stroke="#6b6355" stroke-width=".5"/>' +
      '<path d="M4 11.4c-1.4-.2-2-1-1.8-2" stroke="#cfc6b4" stroke-width=".8" fill="none"/>',
    "Marble Muse": '<path d="M9.4 12.6l.6-3.2c-1.2-.6-1.8-1.6-1.6-2.8l1.8-.4c.2-1.6 1-2.6 2-2.6s1.8 1 2 2.6l1.8.4c.2 1.2-.4 2.2-1.6 2.8l.6 3.2z" fill="#eeeae2"/>' +
      '<circle cx="12.2" cy="3.4" r="1.5" fill="#f6f3ec"/><path d="M11 9.6c.8.4 1.6.4 2.4 0" stroke="#bdb6a8" stroke-width=".5" fill="none"/>'
  };
  // Books and scrolls: a cover colour and a small emblem, or a scroll's seal.
  var WORK_BOOKS = {
    "The Long Remembering": ["#8e2f2f", "knot"], "Notes on the River": ["#2f7a7a", "wave"],
    "A Ledger of Stars": ["#25335e", "star"], "The Quiet Almanac": ["#3f6b45", "moon"],
    "Letters from the Ford": ["scroll", "#b8322c"], "On Forgetting": ["#6a5c80", "feather"],
    "The Salt Road Chronicle": ["#a07a4a", "road"], "Verses for the Harvest": ["scroll", "#c9962f"],
    "The Lamplighter's Diary": ["#6b4528", "flame"], "A Treatise on Tides": ["#2f5f9a", "wave"],
    "The Book of Small Hours": ["#3a2f6a", "clock"], "Songs of the Hill Country": ["scroll", "#3f7a45"],
    "The Cartographer's Daughter": ["#7a2f4a", "compass"], "Marginalia": ["page", null],
    "The Hundred Days": ["#2a2224", "sun"]
  };
  var EMBLEMS = {
    knot: '<circle cx="7.6" cy="10" r="2" fill="none" stroke="#e3c46f" stroke-width=".8"/><circle cx="7.6" cy="10" r=".7" fill="#e3c46f"/>',
    wave: '<path d="M4.6 9.4c1-.8 2-.8 3 0s2 .8 3 0M4.6 11.4c1-.8 2-.8 3 0s2 .8 3 0" stroke="#e3c46f" stroke-width=".7" fill="none"/>',
    star: '<path d="M7.6 7.4l.7 1.7 1.8.1-1.4 1.1.5 1.8-1.6-1-1.6 1 .5-1.8-1.4-1.1 1.8-.1z" fill="#e3c46f"/>',
    moon: '<path d="M8.6 7.6a2.4 2.4 0 1 0 0 4.8 2 2 0 0 1 0-4.8z" fill="#e3c46f"/>',
    feather: '<path d="M9.6 7.2c-2.4.4-4 2.6-4 5 1.6-.2 3.6-1.6 4-5zM5.6 12.2l-.8 1" stroke="#e3c46f" stroke-width=".5" fill="#e3c46f"/>',
    road: '<path d="M5 12.6c1.6-.6 1.4-2 2.8-2.6s1.4-1.8 2.6-2.4" stroke="#e3c46f" stroke-width=".9" fill="none" stroke-dasharray="1.2 .7"/>',
    flame: '<path d="M7.6 12.4c-1.6 0-2.2-1.2-1.8-2.4.3-.9 1.1-1.4 1.2-2.6.9.7 2.4 2 2.2 3.4-.1.9-.7 1.6-1.6 1.6z" fill="#f2a43a"/><path d="M7.6 12c-.6 0-.9-.5-.7-1 .1-.4.5-.6.6-1.1.5.4.9.9.8 1.4 0 .4-.3.7-.7.7z" fill="#ffe08a"/>',
    clock: '<circle cx="7.6" cy="10" r="2.2" fill="none" stroke="#e3c46f" stroke-width=".7"/><path d="M7.6 8.6V10l1 .7" stroke="#e3c46f" stroke-width=".6" fill="none"/>',
    compass: '<path d="M7.6 7.4l.8 2.6-.8 2.6-.8-2.6z" fill="#e3c46f"/><path d="M5 10h5.2" stroke="#e3c46f" stroke-width=".5"/>',
    sun: '<circle cx="7.6" cy="10" r="1.3" fill="#d9573a"/><path d="M7.6 7.2v1M7.6 11.8v1M4.8 10h1M9.4 10h1M5.6 8l.7.7M8.9 11.3l.7.7M5.6 12l.7-.7M8.9 8.7l.7-.7" stroke="#d9573a" stroke-width=".6"/>'
  };

  function sky(top, bottom) {
    var id = "wg" + (sky.n = (sky.n || 0) + 1);
    return '<defs><linearGradient id="' + id + '" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="' + top +
           '"/><stop offset="1" stop-color="' + bottom + '"/></linearGradient></defs>' +
           '<rect x="1.5" y="1.5" width="21" height="15" fill="url(#' + id + ')"/>';
  }

  function workHue(name) {
    var h = 0;
    for (var i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) % 360;
    return h;
  }

  // The <svg> for a Work: 24x18 for Art, 14x18 for Writing.
  function workArtSvg(kind, name) {
    var base = String(name || "").replace(/ (II|\d+)$/, "");
    var svg = function (w, body) {
      return '<svg viewBox="0 0 ' + w + ' 18" width="' + w + '" height="18" aria-hidden="true">' + body + '</svg>';
    };
    if (kind === "art") {
      if (WORK_STATUES[base]) {
        return svg(24, '<rect x="1" y="0" width="22" height="18" rx="2" fill="#2a2f3a"/>' +
          '<path d="M5 18V6a7 5 0 0 1 14 0v12z" fill="#353b48"/>' + WORK_STATUES[base] +
          '<rect x="4" y="12.6" width="16" height="2.4" fill="#8f8a80"/><rect x="5.5" y="15" width="13" height="3" fill="#6f6a62"/>');
      }
      var scene = WORK_SCENES[base] ? WORK_SCENES[base]()
        : '<rect x="1.5" y="1.5" width="21" height="15" fill="hsl(' + workHue(base) + ',35%,45%)"/>' +
          '<circle cx="15" cy="6" r="2.4" fill="hsl(' + workHue(base) + ',50%,75%)"/>';
      return svg(24, '<rect x="0" y="0" width="24" height="18" rx="1.2" fill="#a8822f"/>' +
        '<rect x=".6" y=".6" width="22.8" height="16.8" rx=".8" fill="none" stroke="#e8c96a" stroke-width=".6"/>' +
        scene + '<rect x="1.5" y="1.5" width="21" height="15" fill="none" stroke="#5a4214" stroke-width=".6"/>');
    }
    var b = WORK_BOOKS[base] || ["hsl(" + workHue(base) + ",35%,35%)", "knot"];
    if (b[0] === "scroll") {
      return svg(14, '<rect x="2.4" y="2" width="9.2" height="14" fill="#e9dcb4"/>' +
        '<path d="M4 5.6h6M4 7.6h6M4 9.6h4.6M4 11.6h5.4" stroke="#a8946a" stroke-width=".6"/>' +
        '<rect x="1" y="1" width="12" height="2.2" rx="1.1" fill="#c9b078"/><rect x="1" y="14.8" width="12" height="2.2" rx="1.1" fill="#c9b078"/>' +
        '<circle cx="9.6" cy="13" r="1.5" fill="' + b[1] + '"/>');
    }
    if (b[0] === "page") {
      return svg(14, '<rect x="1.4" y="1" width="11.2" height="16" rx=".6" fill="#efe6cc"/>' +
        '<path d="M3 4h5.6M3 6h5.6M3 8h5.6M3 10h5.6M3 12h5.6M3 14h4" stroke="#9a8a66" stroke-width=".55"/>' +
        '<path d="M10.2 3.4c.8 2 .8 4.4 0 6.4M10.4 11c.6 1 .6 2.2 0 3.2" stroke="#b8322c" stroke-width=".5" fill="none"/>');
    }
    return svg(14, '<rect x="1.4" y="1" width="11.6" height="16" rx="1" fill="' + b[0] + '"/>' +
      '<rect x="1.4" y="1" width="2.4" height="16" rx="1" fill="#000" opacity=".28"/>' +
      '<rect x="12.4" y="2" width=".8" height="14" fill="#efe6cc"/>' +
      '<rect x="5" y="3.2" width="5.2" height="1.4" fill="#e3c46f" opacity=".85"/>' + (EMBLEMS[b[1]] || ""));
  }

  // Works fold to one row; which way they were left is remembered.
  var worksOpen = false;
  try { worksOpen = localStorage.getItem("re_works") === "1"; } catch (e) {}
  function setWorksOpen(on) {
    worksOpen = on;
    try { localStorage.setItem("re_works", on ? "1" : "0"); } catch (e) {}
    renderCities();
  }
  function worksBox(c) {
    var W = S.works, box = el("ul", "build-queue works-box");
    var slots = (W.slots || {})[c.id] || { writing: 0, art: 0 };
    var here = (W.works || []).filter(function (w) { return w.city === c.id; });
    // Works with no slot anywhere: shown once, in the capital's box.
    var capital = ((S.empire.cities || [])[0] || {}).id === c.id;
    var waiting = capital ? (W.works || []).filter(function (w) { return w.city == null; }) : [];
    // 0.56.19: no box at all in a city with no slots and nothing to show, so
    // Works stay out of sight until you build somewhere to keep them.
    if (!slots.writing && !slots.art && !here.length && !waiting.length) return null;
    var culture = Math.floor((S.empire.resources || {}).culture || 0);
    var free = Math.max(0, slots.writing - here.filter(function (w) { return w.kind === "writing"; }).length) +
               Math.max(0, slots.art - here.filter(function (w) { return w.kind === "art"; }).length);
    var li0 = el("li", "works-top"), head = button("works-head", null, function () { setWorksOpen(!worksOpen); }), label = el("span", "bq-text");
    label.appendChild(el("b", null, T("works.title")));
    if (!worksOpen) {
      var first = here[0] || waiting[0], art = el("span", "bq-pic work-" + (first ? first.kind : slots.writing ? "writing" : "art")), mark0 = el("i", "work-mark");
      if (first) mark0.innerHTML = workArtSvg(first.kind, first.name); else art.classList.add("empty");
      art.appendChild(mark0); head.appendChild(art);
      label.appendChild(el("small", null, [
        here.length ? T(here.length === 1 ? "works.one" : "works.count", { count: here.length }) : "",
        waiting.length ? T("works.count_waiting", { count: waiting.length }) : "",
        free ? T(free === 1 ? "works.free_one" : "works.free", { count: free }) : ""].filter(Boolean).join(" \u00b7 ")));
    }
    head.appendChild(label);
    head.setAttribute("aria-expanded", worksOpen ? "true" : "false");
    var pace = W.paceShare == null ? 1 : W.paceShare;
    var earn = here.reduce(function (n, w) { return n + (w.renown || 0); }, 0) * pace;
    if (earn) {
      var amt = el("span", "bonus-amt y-renown");
      amt.appendChild(el("i", "ydot"));
      amt.appendChild(el("b", pace > 0 && pace < 1 ? "halved" : null, "+" + (Math.round(earn * 10) / 10)));
      // Works earn on each tile payout, as the city's yields (every N cards).
      var ciW = (S.cityInfo || []).filter(function (i) { return i.id === c.id; })[0] || {};
      if (worksOpen) amt.appendChild(document.createTextNode(" " + T("city.per_payout", { cards: ciW.payoutCards || 10 })));
      head.appendChild(amt);
    }
    head.insertAdjacentHTML("beforeend", DOWN_ICON);
    head.setAttribute("data-tip", T("works.help"));
    li0.appendChild(head); box.appendChild(li0);
    if (!worksOpen) return box;
    function add(kind, name, note, art) {
      var li = el("li", "work-" + kind), pic = el("span", "bq-pic"), mark = el("i", "work-mark"), t = el("div", "bq-text");
      if (art) mark.innerHTML = workArtSvg(kind, name);
      pic.appendChild(mark); li.appendChild(pic);
      t.appendChild(el("b", null, name)); t.appendChild(symbols("small", null, note)); li.appendChild(t);
      box.appendChild(li);
      return li;
    }
    ["writing", "art"].forEach(function (kind) {
      var each = "+" + Math.round(W.renown[kind] * pace * 10) / 10, held = here.filter(function (w) { return w.kind === kind; });
      held.forEach(function (w) {
        var li = add(kind, w.name, T("works.kind_" + kind), true), gives = el("span", "bonus-amt y-renown");
        gives.appendChild(el("i", "ydot")); gives.appendChild(el("b", null, each)); li.appendChild(gives);
        if (w.stolen_from) li.setAttribute("data-tip", T("works.stolen_from", { player: w.stolen_from }));
      });
      waiting.filter(function (w) { return w.kind === kind; }).forEach(function (w) {
        var li = add(kind, w.name, T("works.waiting"), true);
        li.classList.add("waiting");
        li.setAttribute("data-tip", T("works.unhoused"));
      });
      var free = slots[kind] - held.length;
      if (free > 0) {
        var cost = ((W.costByCity || {})[c.id] || W.cost)[kind];     // 0.56.10: priced per city
        var li = add(kind, T((free === 1 ? "works.empty_" : "works.empties_") + kind, { count: free }), T(free === 1 ? "works.would_earn" : "works.would_earn_each", { renown: each })),
            b = button("swap to-y-culture", T("works.buy_short"), function () { send({ action: "commission_work", cityId: c.id, kind: kind }); }),
            price = el("span", "bonus-amt y-culture");
        li.classList.add("empty");
        price.appendChild(el("i", "ydot")); price.appendChild(el("b", null, String(cost))); b.appendChild(price);
        b.disabled = culture < cost;
        b.setAttribute("data-tip", culture < cost ? T("works.cant_afford", { cost: cost, have: culture })
                                                  : T("works.buy_tip", { renown: W.renown[kind] }));
        if (S.kit && S.kit.bank) {
          var worth = Math.floor(cost * S.kit.bank.rate), gold = Math.floor((S.empire.resources || {}).gold || 0),
              gb = button("swap to-y-gold", null, function () { send({ action: "commission_work", cityId: c.id, kind: kind, gold: true }); });
          gb.appendChild(kitAmount("gold", worth));
          gb.disabled = gold < worth;
          gb.setAttribute("aria-label", T("kit.buy_gold")); gb.setAttribute("data-tip", gold < worth ? T("kit.too_little_gold", { need: worth, have: gold }) : T("kit.buy_gold"));
          var pair = el("span", "swap-pair"); pair.appendChild(b); pair.appendChild(gb); li.appendChild(pair);
        } else li.appendChild(b);
      } else if (!slots[kind]) {
        box.appendChild(el("li", "works-none", T("works.no_slots_" + kind)));
      }
    });
    return box;
  }

  // A city's yields stay on one line. Past what fits, the text steps down a
  // little and the gaps close up; next the "every 10%" note gives way (the
  // row's tooltip still says it); then the text goes down to 10px. Only if
  // that still isn't enough does the row wrap.
  function fitYieldRows(root) {
    (root || document).querySelectorAll(".city-yields").forEach(function (row) {
      if (!row.clientWidth) return;              // a hidden tab: fitted when it's shown
      var note = row.querySelector(".per-tick-note");
      row.classList.remove("wrap");
      row.style.fontSize = ""; row.style.columnGap = "";
      if (note) note.hidden = false;
      var over = function () { return row.scrollWidth > row.clientWidth + 1; };
      var size = 12, gap = 14;
      var step = function (floor) {
        while (over() && size > floor) {
          size -= 0.5; gap = Math.max(6, gap - 1.5);
          row.style.fontSize = size + "px"; row.style.columnGap = gap + "px";
        }
      };
      step(10.5);
      if (over() && note) {
        // Without the note there may be room again: start over from full size.
        note.hidden = true;
        size = 12; gap = 12; row.style.fontSize = ""; row.style.columnGap = "";
      }
      step(10);
      if (over()) row.classList.add("wrap");
    });
  }

  var SECTION = said({ unit: "Units", building: "Buildings", wonder: "Wonders",
                  project: "Other" });

  // Show this city's build options: Cities tab, its list open, scrolled to it.
  function openCityBuild(cityId) {
    if (debugOpen) setDebugOpen(false);
    var tab = document.querySelector('#tabs button[data-tab="cities"]');
    if (tab && !tab.classList.contains("active")) tab.click();
    setPanel(true);
    activeCity = cityId;
    renderCities();
    var city = (S.empire.cities || []).filter(function (x) { return x.id === cityId; })[0];
    if (city && S.status === "active" && !landMode && !pickSite) setWorkCity(cityId);
    if (city) centerOnTile(city.q + "," + city.r);
    var card = document.querySelector('#tab-cities .card[data-city="' + cityId + '"]');
    if (card) card.scrollIntoView({ block: "start", behavior: "smooth" });
  }

  // The Global Clinical Trial is paid in science in games made from 0.36.
  function paidInScience(kind, id) {
    var sp = specFor(kind, id) || {};
    return kind === "project" && !!sp.victory && !!(S.empire && S.empire.science_trial);
  }

  // Roughly when an item becomes buildable: the science in its tech and every
  // tech before it (0 for items with no tech). Orders the build list.
  var unlockCache = {};
  function techTotal(id) {
    if (!id || !S.rules.techs[id]) return 0;
    if (unlockCache[id] != null) return unlockCache[id];
    var seen = {}, total = 0;
    (function visit(t) {
      if (seen[t] || !S.rules.techs[t]) return;
      seen[t] = 1; total += S.rules.techs[t].cost || 0;
      (S.rules.techs[t].reqs || []).forEach(visit);
    })(id);
    return (unlockCache[id] = total);
  }
  function unlockAt(item) {
    return techTotal((specFor(item.kind, item.id) || {}).tech);
  }

  function specFor(kind, id) {
    var table = kind === "unit" ? S.rules.units
      : kind === "wonder" ? S.rules.wonders
      : kind === "project" ? S.rules.projects : S.rules.buildings;
    return table ? table[id] : null;
  }

  var STRATEGY_ORDER = ["science", "renown", "frontier"];
  var STRATEGY_LABEL = said({ science: "Science|victory", renown: "Renown", frontier: "Frontier" });

  function orderedStrategies(values) {
    values = values || [];
    return STRATEGY_ORDER.filter(function (key) { return values.indexOf(key) !== -1; });
  }

  function strategyIndicator(values, compact) {
    var keys = orderedStrategies(values);
    if (!keys.length) return null;
    var wrap = el("span", compact ? "strategy-dots" : "strategy-tags");
    keys.forEach(function (key) {
      var node = el(compact ? "i" : "span",
                    compact ? "strategy-dot " + key : "strategy-tag " + key,
                    compact ? undefined : STRATEGY_LABEL[key]);
      node.title = X("Supports {victory}", { victory: VICTORY_NAMES[key] });
      wrap.appendChild(node);
    });
    return wrap;
  }

  function techStrategies(id) {
    var found = {}, spec = (S.rules.techs || {})[id] || {};
    (spec.victories || []).forEach(function (key) { found[key] = 1; });
    unlocksOf(id).forEach(function (item) {
      (item.victories || []).forEach(function (key) { found[key] = 1; });
    });
    return STRATEGY_ORDER.filter(function (key) { return found[key]; });
  }

  function placementText(value) {
    var text = String(value || "").replace(/^(Site|Lugar|Standort|位置|地点|地點|选址)\s*[:：]\s*/i, "").replace(/\.\s*$/, "");
    text = text.replace(/^adjacent to\s+/i, "Next to ");
    text = text.replace(/\s+adjacent to\s+/i, " · next to ");
    return text ? text.charAt(0).toUpperCase() + text.slice(1) : "";
  }

  function costAmt(cls, amount, tip) {
    var c = el("span", "bonus-amt build-cost " + cls);
    c.appendChild(el("i", "ydot"));
    c.appendChild(el("b", null, num(amount)));
    c.setAttribute("data-tip", tip);
    c.setAttribute("aria-label", tip);
    return c;
  }

  function buildList(city, ci, close) {
    var frag = document.createDocumentFragment(), wrap = el("div", "build-grid");
    var order = { unit: 0, building: 1, wonder: 2, project: 3 };
    // What you can build comes first, then what has no tile yet, then what needs a tech.
    var rank = function (it) { return it.ok ? 0 : it.noSite ? 1 : 2; };
    // Where an item is listed: the Spy is a project but sits with the units.
    var kindOf = function (it) { return it.section || it.kind; };
    var all = (ci.buildable || []).slice().sort(function (a, b) {
      return (order[kindOf(a)] - order[kindOf(b)]) || (rank(a) - rank(b)) || (unlockAt(a) - unlockAt(b)) || (a.cost - b.cost);
    });
    // The kinds as plain tabs, which are also the list's heading. What can't be
    // built yet waits behind a quiet toggle at the end.
    var bar = el("div", "build-tabs");
    // Projects (Trade goods, the science trial) are few and only listed under All.
    if (buildFilter === "project") buildFilter = "all";
    [["all", X("All")], ["unit", X("Units")], ["building", X("Buildings")], ["wonder", X("Wonders")]].forEach(function (f) {
      if (f[0] !== "all" && !all.some(function (it) { return kindOf(it) === f[0]; })) return;
      var n = all.filter(function (it) { return it.ok && (f[0] === "all" || kindOf(it) === f[0]); }).length;
      var seg = el("button", buildFilter === f[0] ? "on" : "", f[1]);
      seg.setAttribute("data-tip", T("build.filter_count", { count: n }));
      seg.setAttribute("aria-pressed", buildFilter === f[0] ? "true" : "false");
      seg.onclick = function () { buildFilter = f[0]; renderCities(); };
      bar.appendChild(seg);
    });
    var shut = button("bq-act build-close", null, close);
    shut.innerHTML = GONE_ICON;
    shut.setAttribute("aria-label", T("build.close"));
    bar.appendChild(shut);
    frag.appendChild(bar);
    // Unlocked but with no tile to stand on: always listed, apart from what
    // still needs a tech.
    var lockedCount = all.filter(function (it) { return !it.ok && !it.noSite && (buildFilter === "all" || kindOf(it) === buildFilter); }).length;
    var items = all.filter(function (it) {
      return (buildFilter === "all" || kindOf(it) === buildFilter) && (it.ok || it.noSite || showLocked);
    });
    if (!items.length) wrap.appendChild(el("div", "muted", T("build.nothing_here")));
    var lastKind = null, seen = {};
    items.forEach(function (it) {
      if (kindOf(it) !== lastKind && buildFilter === "all") {
        lastKind = kindOf(it);
        wrap.appendChild(el("div", "section-title", SECTION[lastKind] || lastKind));
      }
      wrap.appendChild(buildCard(city, ci, it, kindOf(it), seen));
    });
    if (lockedCount) {
      var lk = el("button", "lock-switch" + (showLocked ? " on" : ""));
      lk.appendChild(el("span", null, T("build.show_locked", { count: lockedCount })));
      lk.appendChild(el("i", "knob"));
      lk.setAttribute("aria-pressed", showLocked ? "true" : "false");
      lk.onclick = function () { showLocked = !showLocked; renderCities(); };
      wrap.appendChild(lk);
    }
    frag.appendChild(wrap);
    return frag;
  }

  // One thing to build: its picture, what it does, and its price on the button.
  // What can't be built yet is one short row. Clicking a card shows all of its text.
  var openCard = null;
  function buildCard(city, ci, it, section, seen) {
    var key = it.kind + ":" + it.id, spec = specFor(it.kind, it.id) || {};
    var picking = (it.kind === "wonder" && ci.wonderSites) || (it.kind === "building" && ci.buildingSites);
    var looking = !it.ok && isPlacing(city.id, it, true);
    var row = el("div", "build" + (it.ok ? "" : it.noSite ? " shut nosite" : " shut locked") +
                        (it.kind === "project" && !(it.cost > 0) ? " project" : "") + (openCard === key || looking ? " full" : ""));
    row.setAttribute("data-item", key);
    row.onclick = function (e) {
      if (e.target.closest("button,.term")) return;
      var was = row.classList.contains("full");
      document.querySelectorAll(".build.full").forEach(function (d) { d.classList.remove("full"); });
      row.classList.toggle("full", !was);
      openCard = was ? null : key;
    };

    var art = el("div", "build-art"), pic = modelPic(it.id);
    if (pic) art.appendChild(pic);
    else { art.classList.add(projectColor(spec, it.kind)); art.appendChild(el("i", "ydot")); }
    row.appendChild(art);

    // The price as its resource's icon and the amount; the words are the tooltip.
    var costEl = it.culture != null ? costAmt("y-culture", it.culture, T("build.culture_cost", { cost: num(it.culture) }))
      : (it.kind !== "project" || it.cost > 0)
        ? (paidInScience(it.kind, it.id)
           ? costAmt("y-sci", it.cost, T("build.science_cost", { cost: num(it.cost) }))
           : costAmt("y-prod", it.cost, T(it.kind === "project" ? "build.project_cost"
                                          : it.copy ? "build.line_copy" : "build.line", { cost: num(it.cost) })))
        : null;

    var needs = costEl && it.culture == null && !paidInScience(it.kind, it.id) && cardsFor(ci, it.cost - (it.saved || 0)), pace = needs && cityPace(ci);
    if (needs) {
      var why = T("build.takes", { cost: num(it.cost), city: city.name, rate: num(pace.rate), cards: num(pace.cards), left: num(needs) });
      costEl.setAttribute("data-tip", why); costEl.setAttribute("aria-label", why);
    }

    var info = el("div", "build-info");
    var title = el("div", "build-title-line");
    var called = el("div", "build-name", seen && wordsOn() ? null : it.name);
    if (seen && wordsOn()) called.appendChild(nameTerm(it.name, "item", itemInfo(it.kind, it.id)));
    title.appendChild(called);
    var tags = strategyIndicator(it.victories, false);
    if (tags) title.appendChild(tags);
    if (!it.ok && costEl) title.appendChild(costEl);
    info.appendChild(title);
    var own = replacesLine(it.kind, it.id);
    if (own) info.appendChild(own);
    if (it.desc) info.appendChild(yieldText(el("div", "build-desc"), it.desc));
    if (it.desc && seen && it.ok) explain(info.lastChild, false, seen);
    if (it.houses && it.houses.length && !it.built) {
      info.appendChild(el("div", "build-houses", T(it.houses.length === 1 ? "build.houses_waiting"
                                                    : "build.houses_waiting_many", { works: it.houses.join(comma()) })));
    }
    if (it.gain && Object.keys(it.gain).length) info.appendChild(spec.converts
      ? gainRow(it.gain, T("build.makes_every", { cards: num(cityPace(ci).cards) }), T("build.makes_tip", { city: city.name, rate: Math.round(cityPace(ci).rate * 10) / 10, cards: num(cityPace(ci).cards) }))
      : gainRow(it.gain, T("build.gain_here"), T("build.gain_tip")));
    // Where it goes, on one line behind a pin. The rule's tooltip says what to do about it.
    var placement = (it.kind === "building" || it.kind === "wonder") && placementText(it.placement);
    if (placement) {
      var rule = el("div", "placement-rule");
      rule.appendChild(el("i", "pin"));
      rule.appendChild(el("span", "placement-text", placement));
      if (it.noSite) rule.setAttribute("data-tip", it.kind === "building" ? T("build.no_site_building") : it.why);
      info.appendChild(rule);
    }
    if (it.beside) info.appendChild(symbols("div", "beside", it.beside));
    if (it.copy) info.appendChild(el("div", "meta", T("build.tip_wonder_copy")));
    if (!it.ok && !(it.noSite && placement)) info.appendChild(el("div", "build-lock", it.why));
    if (it.saved > 0) info.appendChild(el("div", "saved", T("build.saved_line", { production: num(it.saved) })));

    var acts = el("div", "acts");
    function main(label) {
      var b = el("button", "small build-main", label);
      if (costEl && label !== T("place.cancel")) b.appendChild(costEl);
      acts.appendChild(b);
      return b;
    }
    if (it.ok && it.culture != null) {
      // 0.49+: an Envoy is bought outright with culture.
      var have = Math.floor((S.empire.resources || {}).culture || 0);
      var cb = main(T("build.buy_culture"));
      cb.disabled = have < it.culture;
      if (cb.disabled) cb.setAttribute("data-tip", T("works.cant_afford", { cost: it.culture, have: have }));
      cb.onclick = function () { send({ action: "buy_envoy", cityId: city.id }); };
    } else if (it.ok && it.kind === "project") {
      main(cityBusy(city) ? T("build.queue") : section === "unit" ? T("build.build") : T("build.start")).onclick = function () {
        send({ action: "queue", cityId: city.id, kind: it.kind, id: it.id });
      };
    } else if (it.ok) {
      var placing = picking && isPlacing(city.id, it, false);
      main(placing ? T("place.cancel") : picking ? T("build.place") : T(cityBusy(city) ? "build.queue" : "build.build")).onclick = function () {
        if (placing) { stopPlacing(); return; }
        if (picking) {
          pickSite = { cityId: city.id, kind: it.kind, id: it.id, name: it.name };
          landMode = false;
          workCity = null;
          renderHint(); renderTileInfo(); renderCities(); draw();
          return;
        }
        send({ action: "queue", cityId: city.id, kind: it.kind, id: it.id });
      };
      var gold = (S.empire.resources || {}).gold || 0;
      var b = el("button", "small ghost buy-btn", T("build.buy_culture"));   // "Buy", then the coin and the price
      var price = el("span", "bonus-amt y-gold");
      price.appendChild(el("i", "ydot"));
      price.appendChild(el("b", null, num(it.gold)));
      b.appendChild(price);
      b.disabled = gold < it.gold;
      if (b.disabled) b.setAttribute("data-tip", T("build.buy_short", { cost: num(it.gold), have: num(gold) }));
      if (it.kind === "wonder" && S.race &&
          (it.progress || 0) < it.cost * S.race.goldMinProgress) {
        b.disabled = true;
        b.setAttribute("data-tip", T("build.tip_wonder_gold", { percent: Math.round(S.race.goldMinProgress * 100) }));
      }
      b.onclick = function () {
        send({ action: "purchase", cityId: city.id, kind: it.kind, id: it.id });
      };
      acts.appendChild(b);
    } else if (!it.built && picking) {
      // Not unlocked yet, but you can still see where it could go and plan for it.
      var look = el("button", "small ghost", looking ? T("place.done") : T("build.show_sites"));
      look.onclick = function () {
        if (looking) { stopPlacing(); return; }
        pickSite = { cityId: city.id, kind: it.kind, id: it.id, name: it.name, preview: true };
        landMode = false;
        workCity = null;
        renderHint(); renderTileInfo(); renderCities(); draw();
      };
      acts.appendChild(look);
    }
    if (acts.firstChild) info.appendChild(acts);
    row.appendChild(info);
    return row;
  }

  function renderUnits() {
    var box = $("tab-units");
    box.innerHTML = "";
    if (!S.empire) return;
    var mv = S.movement || {};
    var intro = el("div", "card");
    var top = el("h3"), rate = Math.round((mv.tickSize || 1) / ((mv.perTick || {}).settler || 1));
    top.appendChild(el("span", null, T("units.moves")));
    top.appendChild(el("span", "muted", T(rate > 1 ? "units.moves_rate" : "units.moves_rate_one", { reviews: rate })));
    intro.appendChild(top);
    intro.appendChild(el("div", "muted", T("units.intro", { moves: mv.perDay || 25 })));
    var costs = el("div", "move-costs");
    [["units.open", T("units.one_move")], ["units.slow", T("units.many_moves", { moves: 2 })], ["units.very_slow", T("units.many_moves", { moves: 3 })]]
      .concat((S.roads || []).length ? [["units.roads", T("units.tiles_a_move", { tiles: Math.round(1 / (mv.roadLink || 0.25)) })]] : [],
              (S.effects || {}).river_travel ? [["units.rivers", T("units.tiles_a_move", { tiles: Math.round(1 / (mv.river || 0.5)) })]] : [],
              mv.sail >= 2 ? [[mv.sail >= 3 ? "units.any_water" : "units.shallow", T("units.one_move")]] : [])
      .forEach(function (row) {
        var line = el("div");
        line.appendChild(el("span", "muted", T(row[0]))); line.appendChild(el("b", null, row[1]));
        costs.appendChild(line);
      });
    intro.appendChild(costs);
    box.appendChild(intro);

    var units = S.empire.units || [];
    if (!units.length) {
      box.appendChild(el("p", "muted",
        T("units.none")));
      return;
    }
    units.forEach(function (u) {
      var spec = S.rules.units[u.type];
      var info = (S.unitInfo || {})[u.id] || {};
      var card = el("div", "card" + (u.id === selectedUnit ? " selected" : ""));
      var h = el("h3");
      h.appendChild(el("span", null, spec.name));
      h.appendChild(el("span", "muted",
        movesText(u.moves_left)));
      card.appendChild(h);

      var status;
      if (u.auto) status = X("Exploring on its own.");
      else if (u.goal) status = info.eta
        ? X("On its way. About {n} more reviews to get there.", { n: info.eta })
        : "On its way.";
      else status = X("Waiting for orders.");
      card.appendChild(el("div", "muted", status));
      if (u.steps_left != null) {
        var most = Math.max(mv.scoutMoves || 0, u.steps_left), life = el("div", "move-costs"), lr = el("div"), track = el("div", "move-left"), fill = el("i");
        lr.appendChild(el("span", "muted", T("units.moves_left"))); lr.appendChild(el("b", null, T("units.left_of", { left: Math.ceil(Math.max(0, u.steps_left)), most: Math.ceil(most) })));
        fill.style.width = Math.max(0, Math.min(100, 100 * u.steps_left / (most || 1))) + "%"; track.appendChild(fill);
        life.appendChild(lr); life.appendChild(track); card.appendChild(life);
      }
      if (u.type === "builder") {
        card.appendChild(el("div", "muted", T("builder.charges", { charges: u.charges || 0, s: u.charges === 1 ? "" : "s" })));
      } else if (u.type === "warrior") {
        card.appendChild(el("div", "muted", T("envoy.charges", { charges: u.charges || 0, s: u.charges === 1 ? "" : "s" })));
      } else if (u.type === "sentry" && repairsCost()) {
        card.appendChild(el("div", "muted", T("pillage.charges", { charges: u.charges || 0, s: u.charges === 1 ? "" : "s" })));
      }

      var row = el("div", "row");
      row.style.marginTop = "8px";
      var sel = el("button", "small", X(u.id === selectedUnit ? "Selected" : "Select"));
      sel.onclick = function () {
        selectedUnit = u.id;
        selected = { q: u.q, r: u.r };
        renderTileInfo(); renderHint(); renderUnits(); draw();
      };
      row.appendChild(sel);
      if (u.type === "spy" && espionageOn()) {
        var em = el("button", "small primary", T("esp.open"));
        em.onclick = openEspionage;
        row.appendChild(em);
      }
      if (spec.role !== "settle" && spec.role !== "improve") {
        var ex = el("button", "small ghost", X(u.auto ? "Stop exploring" : "Explore on its own"));
        ex.onclick = function () { send({ action: "auto_explore", unitId: u.id, on: !u.auto }); };
        row.appendChild(ex);
      }
      if (u.goal && !u.auto) {
        var st = el("button", "small ghost", X("Stop"));
        st.onclick = function () { send({ action: "stop_unit", unitId: u.id }); };
        row.appendChild(st);
      }
      card.appendChild(row);
      box.appendChild(card);
    });
  }

  // -- research: shared helpers ---------------------------------------------
  function eurekaSet() {
    var got = {};
    (S.empire.eurekas || []).forEach(function (e) { got[e] = 1; });
    return got;
  }

  function isSpied(id) { return (S.spiedTechs || []).indexOf(id) >= 0; }

  function techCost(id, got) {
    var spec = S.rules.techs[id];
    var hasE = spec.eureka && got[spec.eureka.id];
    var off = S.eurekaDiscount != null ? S.eurekaDiscount : 0.4;
    var cost = Math.round(spec.cost * (hasE ? 1 - off : 1));
    // A rival's spy doubles what is left after the Eureka, so the Eureka is
    // still worth having on a spied tech.
    var spied = isSpied(id);
    if (spied) cost = Math.round(cost * (S.spyTechMult || 2));
    // 0.45+: a rival's spy adds science to whatever is being researched.
    var extra = (S.techSurcharge && S.empire && S.empire.techs.current === id) ? S.techSurcharge : 0;
    cost += extra;
    return { cost: cost, full: spec.cost, eureka: !!hasE, spied: spied || extra > 0, surcharge: extra };
  }

  // What a tech makes buildable, read off the items themselves.
  var KIND = said({ building: "Building", wonder: "Wonder", unit: "Unit", project: "Project", bonus: "Upgrade", improvement: "Improvement" });
  var STAND = { spy: "spy", covert_operation: "spy" };
  function unlockPic(u) {
    if (u.id) return modelPic(u.id);
    var m = bonusFor(u);
    return m && modelPic(m);
  }
  // What an extra upgrade is about: a unit, the Watchtower, or an improvement it lets Builders make. Read off its English words.
  function bonusFor(u) {
    var n = langNow() !== "en" && u.en || u.name;
    return /Wind Farm/.test(n) ? "wind_farm" : /Heritage Site/.test(n) ? "heritage" : /Watchtower/.test(n) ? "watchtower" : /Warrior/.test(n) ? "sentry" : /Envoy|mission/i.test(n) ? "warrior" : /Spies|Spy/.test(n) ? "spy" : /Scout|Units|unit/.test(n) ? "scout" : /Builder|chop|improve/i.test(n) ? "builder" : /Settler/.test(n) ? "settler" : null;
  }
  function unlockRows(box, un, tech, seen) {
    if (un.some(function (u) { return u.id === "covert_operation"; })) un = un.filter(function (u) { return u.kind !== "bonus"; });
    un.forEach(function (u) {
      var row = el("div", "ul-row"), pic = unlockPic(u), art = el("span", "ul-art" + (pic ? "" : " none"));
      if (pic) art.appendChild(pic);
      else { art.className = "ul-art"; art.appendChild(techIcon(tech || "mysticism")); }
      // An extra upgrade: whose it is, marked "Upgrade". More uses show as a number on the picture.
      var who = !u.id && u.kind === "bonus" && bonusFor(u), more = who && /(?:charge|mission)\b/.test(langNow() !== "en" && u.en || u.name) && /\d+/.exec(u.name);
      if (more) art.appendChild(el("i", "ul-more", "+" + more[0]));
      row.appendChild(art);
      var x = el("div", "ul-text");
      if (u.desc) { var h = el("div", "ul-name", seen && wordsOn() ? null : u.name); if (seen && wordsOn()) h.appendChild(nameTerm(u.name, "item", itemInfo(u.kind, u.id))); h.appendChild(el("span", null, u.id === "covert_operation" ? KIND.unit : KIND[u.kind] || "")); x.appendChild(h); var own = replacesLine(u.kind, u.id); if (own) x.appendChild(own); x.appendChild(yieldText(el("div", "ul-desc"), u.desc)); }
      else if (who) {
        var imp = (S.rules.improvements || {})[who], item = S.rules.units[who] || S.rules.buildings[who] || imp, all = who === "scout" && !/Scout/.test(langNow() !== "en" && u.en || u.name);
        var w = el("div", "ul-name", all || !item ? X("Units") : item.name); w.appendChild(el("span", null, imp ? KIND.improvement : KIND.bonus));
        x.appendChild(w); x.appendChild(yieldText(el("div", "ul-desc"), u.name + stop()));
      }
      else x.appendChild(yieldText(el("div", "ul-desc big"), u.name + stop()));
      if (seen) explain(x, false, seen);
      row.appendChild(x); box.appendChild(row);
    });
  }
  function unlocksOf(id) {
    var out = [];
    [["building", S.rules.buildings], ["unit", S.rules.units], ["wonder", S.rules.wonders],
     ["project", S.rules.projects]]
      .forEach(function (p) {
        Object.keys(p[1] || {}).forEach(function (k) {
          // A Spy comes from its project: listed once, as the project.
          if (p[1][k].tech === id && !p[1][k].from_project) {
            out.push({ kind: p[0], id: k, name: p[1][k].name, desc: p[1][k].desc || "",
                       victories: p[1][k].victories || [] });
          }
        });
      });
    if (S.rules.wonderHelpTech === id) {
      out.push({ kind: "ability", name: T("unlock.wonder_help", { production: S.rules.buildHelp || 30 }),
                 short: T("unlock.wonder_help_short") });
    }
    if (S.rules.techs[id] && S.rules.techs[id].desc) {
      out.push({ kind: "bonus", name: S.rules.techs[id].desc, short: S.rules.techs[id].short || null, en: S.rules.techs[id].desc_en });
    }
    return out;
  }

  // "Unlocks Library. +10% gold." Bonuses aren't things you unlock, so they read on their own.
  function unlockText(un) {
    var items = un.filter(function (u) { return u.kind !== "bonus"; }).map(function (u) { return u.name; });
    var bonus = un.filter(function (u) { return u.kind === "bonus"; }).map(function (u) { return u.name + stop(); });
    return (items.length ? T("research.unlocks", { items: items.join(comma()) }) + " " : "") + bonus.join(" ");
  }

  // Unresearched techs needed to reach id, prerequisites first (mirrors state.tech_path).
  function techPath(id) {
    var done = {};
    (S.empire.techs.researched || []).forEach(function (t) { done[t] = 1; });
    var order = [], seen = {};
    (function visit(t) {
      if (done[t] || seen[t]) return;
      seen[t] = 1;
      S.rules.techs[t].reqs.forEach(visit);
      order.push(t);
    })(id);
    return order;
  }

  function techStatus(id) {
    var t = S.empire.techs;
    if ((t.researched || []).indexOf(id) !== -1) return "done";
    if (t.current === id && !trialFocused()) return "current";
    if ((S.available || []).indexOf(id) !== -1) return "avail";
    return "locked";
  }

  // -- research tab ----------------------------------------------------------
  function trialFocused() { var st = S.scienceTrial; return !!(st && st.on && st.queued && st.focused); }
  // What the phase being worked on is called and brings.
  function trialPhase(st) {
    var n = st.unlocks ? Math.min(3, st.done + 1) : st.phase ? NUMERALS.indexOf(st.phase) : 0;
    return { n: n, name: n > 0 ? T("trial.phase", { phase: NUMERALS[n] }) : "",
             gives: !st.unlocks ? T("research.trial_win") : n === 3 ? T("trial.line_3") : n === 1 ? T("trial.line_1") : T(st.pick ? "trial.line_2_" + st.pick : "trial.line_2") };
  }
  function sciButton(label, cost, go) {
    var b = el("button", "small primary go sci", label), pr = el("span", "bonus-amt y-sci");
    pr.appendChild(el("i", "ydot")); pr.appendChild(el("b", null, num(cost))); b.appendChild(pr);
    b.onclick = function (e) { e.stopPropagation(); go(); };
    return b;
  }
  // What a phase can bring, one row per path: Phase I's three unlocks, or what Phase II makes of them.
  var WAYS = ["science", "renown", "frontier"];
  function trialRows(box, n, only) {
    (only ? [only] : WAYS).forEach(function (way) {
      var row = el("div", "ul-row"), art = el("span", "ul-art"), pic = modelPic("trial_" + way + (n === 2 ? "2" : "")), x = el("div", "ul-text"), nm = el("div", "ul-name", T("trial." + way + "_name"));
      if (pic) art.appendChild(pic);
      nm.appendChild(el("i", "strategy-dot " + way));
      row.appendChild(art); x.appendChild(nm);
      x.appendChild(symbols("div", "ul-desc", T("trial." + way + (n === 2 ? "_then" : "_short"))));
      row.appendChild(x); box.appendChild(row);
    });
  }
  function trialPicks(box) {
    var h = el("div", "tr-one"), b = el("button", "small ghost", T("trial.compare"));
    h.appendChild(el("span", null, T("trial.one_of")));
    b.onclick = function (e) { e.stopPropagation(); prizeLook = true; prizeShown = null; renderPrize(); };
    h.appendChild(b); box.appendChild(h);
    trialRows(box, 1);
  }
  function researchTrial() { send({ action: "science_focus", on: true }); }
  // The Trial while research goes into it: laid out like a technology.
  function currentTrial(st) {
    var p = trialPhase(st), card = el("div", "now-tech"), head = el("div", "nt-head"), art = el("span", "nt-pic"), text = el("div", "nt-text"), name = el("div", "nt-name");
    art.appendChild(techIcon("trial")); head.appendChild(art);
    name.appendChild(el("b", null, st.name));
    if (p.name) name.appendChild(el("span", "nt-phase", p.name));
    text.appendChild(name);
    var bar = el("div", "bar sci");
    bar.appendChild(el("i")).style.width = Math.min(100, 100 * st.progress / (st.cost || 1)) + "%";
    text.appendChild(bar);
    text.appendChild(el("small", null, X("{n} of {total}", { n: num(st.progress), total: num(st.cost) }) + (st.left == null ? "" : " \u00b7 " + (st.left === 1 ? T("queue.done_next") : T("queue.done_in", { cards: num(st.left) })))));
    head.appendChild(text); card.appendChild(head);
    var body = el("div", "nt-body"); if (st.unlocks && p.n === 1) trialPicks(body); else if (st.unlocks && p.n === 2 && st.pick) trialRows(body, 2, st.pick); else body.appendChild(symbols("div", null, p.gives + stop())); card.appendChild(body);
    if (st.unlocks) body.appendChild(el("div", "tr-told", T("trial.told")));
    if (st.unlocks) {
      if (researchOrder().length) art.appendChild(el("i", "tc-n", "1"));
      head.appendChild(researchAct(GONE_ICON, T("city.unqueue"), "research_drop", researchNow()));
      if (researchOrder().length) researchList(card, eurekaSet());
    }
    return card;
  }
  // Phase I is done: what you can choose from, above everything else until you do.
  function chooseTrial(st) {
    var card = el("div", "now-tech tr-choose"), head = el("div", "nt-head"), text = el("div", "nt-text"), body = el("div", "nt-body"), b = el("button", "primary", T("trial.choose_yours"));
    head.appendChild(el("span", "nt-pic", "\u2713"));
    text.appendChild(el("b", null, T("trial.phase_complete", { phase: "I" })));
    text.appendChild(el("small", null, st.name));
    head.appendChild(text); card.appendChild(head);
    trialRows(body, 1);
    b.onclick = function () { prizeOpen = true; renderPrize(); };
    body.appendChild(b); card.appendChild(body);
    return card;
  }
  // The Trial in the "You can start" list, while research goes elsewhere. `waits`: it needs something first.
  function startTrial(st) {
    if (!st || !st.on || st.complete || trialFocused() || S.status !== "active") return null;
    if (trialChoice()) return null;               // chooseTrial's card
    var waits = !st.queued, item = st.unlocks && "trial" + (st.done + 1);
    if (item && researchOrder().indexOf(item) !== -1) return null;
    if (waits && !(st.unlocks && st.done >= 1)) return null;
    var p = trialPhase(st), ph = st.unlocks ? st.phases[p.n - 1] : { cost: st.cost, progress: st.progress }, need = waits ? trialNeed(ph.need || [], p.n) : "";
    var d = el("div", "tech rich trial-start" + (waits ? " waits" : "")), head = el("div", "tech-head");
    d.waits = waits;
    head.appendChild(el("b", null, st.name));
    { var go = sciButton(item && (waits || researchBusy()) ? T("build.queue") : X("Research|button"), ph.cost, item ? function () { toggleResearch(item); } : researchTrial); go.setAttribute("aria-label", X("Research {tech}, {cost} science", { tech: st.name, cost: ph.cost })); go.disabled = waits && !item; head.appendChild(go); }
    d.appendChild(head);
    if (st.unlocks && p.n === 1) { trialPicks(d); if (ph.progress > 0) d.appendChild(el("div", "saved", X("{n} science already saved towards this", { n: num(ph.progress) }))); return d; }
    var row = el("div", "ul-row"), art = el("span", "ul-art"), x = el("div", "ul-text"), pic = p.n === 2 && st.pick && modelPic("trial_" + st.pick + "2");
    art.appendChild(pic || techIcon("trial")); row.appendChild(art);
    x.appendChild(el("div", "ul-name", p.name || st.name));
    x.appendChild(symbols("div", "ul-desc", p.n === 2 && st.pick ? T("trial." + st.pick + "_then") : p.gives));
    if (need) x.appendChild(el("div", "ul-need", need));
    row.appendChild(x); d.appendChild(row);
    if (ph.progress > 0) d.appendChild(el("div", "saved", X("{n} science already saved towards this", { n: num(ph.progress) })));
    return d;
  }

  // What's being researched: its symbol, how far along it is and how many cards are left,
  // then what it brings. An Insight already found shows as the lower price.
  function currentTech(t, got) {
    var id = t.current, spec = S.rules.techs[id], c = techCost(id, got), card = el("div", "now-tech"), left = S.techLeft;
    var head = el("div", "nt-head"), art = el("span", "nt-pic"), text = el("div", "nt-text"), name = el("div", "nt-name");
    art.appendChild(techIcon(id)); head.appendChild(art);
    var called = el("b", null, wordsOn() ? null : spec.name);
    if (wordsOn()) called.appendChild(nameTerm(spec.name, "tech", techInfo(id)));
    name.appendChild(called);
    var tags = strategyIndicator(techStrategies(id), false);
    if (tags) name.appendChild(tags);
    text.appendChild(name);
    var bar = el("div", "bar sci");
    bar.appendChild(el("i")).style.width = Math.min(100, 100 * (t.progress || 0) / (c.cost || 1)) + "%";
    text.appendChild(bar);
    var made = el("small", null, X("{n} of", { n: num(t.progress || 0) }) + " ");
    if (c.eureka && c.cost < c.full) { made.appendChild(el("s", null, num(c.full))); made.appendChild(document.createTextNode(" ")); }
    made.appendChild(el(c.eureka && c.cost < c.full ? "b" : "span", null, num(c.cost)));
    if (left != null) made.appendChild(document.createTextNode(" \u00b7 " + (left === 1 ? T("queue.done_next") : T("queue.done_in", { cards: num(left) }))));
    text.appendChild(made); head.appendChild(text); card.appendChild(head);

    var body = el("div", "nt-body"), un = unlocksOf(id);
    if (un.length) body.appendChild(symbols("div", null, unlockText(un)));
    if (spec.eureka && !c.eureka) {
      var tip = el("div"); tip.appendChild(el("b", null, X("Insight"))); yieldText(tip, " " + spec.eureka.desc); body.appendChild(tip);
    }
    if (c.surcharge) body.appendChild(el("div", "spied-note", T("research.surcharged", { science: c.surcharge })));
    else if (c.spied) body.appendChild(el("div", "spied-note", T("research.spied")));
    if (body.firstChild) card.appendChild(body);

    if (researchOrder().length) {
      art.appendChild(el("i", "tc-n", "1"));
      head.appendChild(researchAct(GONE_ICON, T("city.unqueue"), "research_drop", id));
      researchList(card, got);
    }
    return card;
  }

  // What's researched next, in order: each can move up a place or come off. A long list
  // is folded. all: the one being researched too, while the science goes elsewhere.
  var orderOpen = false;
  function researchOrder() { return (S.researchOrder || []).filter(function (id) { return S.rules.techs[id] || PHASES[id]; }); }
  // Medical Breakthroughs' phases can be on the list too, like any technology.
  var PHASES = { trial1: 1, trial2: 2, trial3: 3 };
  function phasesOn() { var st = S.scienceTrial; return !!(st && st.on && st.unlocks); }
  function researchNow() { return phasesOn() && trialFocused() ? "trial" + Math.min(3, S.scienceTrial.done + 1) : S.empire && S.empire.techs.current; }
  // One on the list: its name, what's in it and what it costs, and what has to come first.
  function researchItem(id, got) {
    var n = PHASES[id], t = S.empire.techs;
    if (!n) return { name: S.rules.techs[id].name, saved: id === t.current ? t.progress || 0 : (t.banked || {})[id] || 0, cost: techCost(id, got).cost, reqs: S.rules.techs[id].reqs };
    var st = S.scienceTrial, ph = st.phases[n - 1];
    return { name: st.name, phase: T("trial.phase", { phase: NUMERALS[n] }), saved: ph.progress, cost: ph.cost, reqs: phaseReqs(n), waits: st.done === n - 1 ? trialNeed(ph.need || [], n) : "" };
  }
  function phaseReqs(n) { return (n > 1 ? ["trial" + (n - 1)] : []).concat(n === 1 ? [S.rules.trialOpenTech] : n === 3 ? [S.rules.scienceFinalTech] : []); }
  // What a phase still needs, itself last (techPath for the phases).
  function phasePath(n) {
    var out = [];
    for (var k = S.scienceTrial.done + 1; k <= n; k++) {
      phaseReqs(k).forEach(function (r) { if (!PHASES[r]) techPath(r).forEach(function (t) { if (out.indexOf(t) === -1) out.push(t); }); });
      out.push("trial" + k);
    }
    return out;
  }
  // Its number in that order. The one being researched is 1 once others wait behind it.
  function researchPlace(id) {
    var on = researchOrder(), cur = researchNow();
    return on.length ? (cur ? [cur] : []).concat(on).indexOf(id) + 1 : 0;
  }
  function researchBusy() { return phasesOn() ? !!researchNow() : !!(S.empire && S.empire.techs.current) && !trialFocused(); }
  // Clicked in the tree: on the list, or off it again.
  function toggleResearch(id) {
    if (researchOrder().indexOf(id) !== -1) send({ action: "research_drop", id: id });
    else send({ action: "research", id: id, how: researchBusy() ? "add" : "now" });
  }
  function researchAct(icon, tip, action, id) {
    var b = button("bq-act", null, function () { send({ action: action, id: id }); });
    b.innerHTML = icon;
    b.setAttribute("aria-label", tip + ": " + researchItem(id, eurekaSet()).name); b.setAttribute("data-tip", tip);
    return b;
  }
  function researchList(card, got, all) {
    var t = S.empire.techs, ids = (all && t.current ? [t.current] : []).concat(researchOrder()), ul = el("ul", "build-queue nt-list"), most = 5, now = researchNow(), first = !all && now && researchItem(now, got), sum = first ? Math.max(0, first.cost - first.saved) : 0;
    ids.forEach(function (id, i) {
      var it = researchItem(id, got), saved = it.saved, cost = it.cost, above = i ? ids[i - 1] : all ? null : now;
      sum += Math.max(0, cost - saved);
      if (!orderOpen && ids.length > most + 1 && i >= most) return;
      var li = el("li"), x = el("div", "bq-text");
      li.setAttribute("data-tech", id);
      li.appendChild(el("span", "nt-n", String(researchPlace(id) || i + 1)));
      li.appendChild(techIcon(it.phase ? "trial" : id));
      x.appendChild(el("b", null, it.name));
      x.appendChild(el("small", null, (saved > 0 ? T("queue.made", { made: num(saved), cost: num(cost) }) : num(cost)) + " " + T("build.science_unit")));
      if (it.phase) { x.lastChild.textContent = it.phase + " \u00b7 " + x.lastChild.textContent; if (it.waits) x.appendChild(el("small", "bq-waits", it.waits)); }
      li.appendChild(x);
      if (above && !it.waits && it.reqs.indexOf(above) === -1) li.appendChild(researchAct(UP_ICON, T(i || all ? "research.up" : "research.now"), "research_up", id));
      li.appendChild(researchAct(GONE_ICON, T("city.unqueue"), "research_drop", id));
      ul.appendChild(li);
    });
    card.appendChild(ul);
    if (ids.length < 2) return;
    var foot = el("div", "nt-goal"), acts = el("span", "nt-acts");
    foot.appendChild(el("span", null, T("research.list_total", { science: num(sum) })));
    if (ids.length > most + 1) acts.appendChild(button("small ghost", T(orderOpen ? "research.show_less" : "research.show_all"), function () { orderOpen = !orderOpen; renderResearch(); }));
    acts.appendChild(button("small ghost", X("Clear"), function () { send({ action: "clear_goal" }); }));
    foot.appendChild(acts); card.appendChild(foot);
  }

  function renderResearch() {
    var box = $("tab-research");
    box.innerHTML = "";
    if (!S.empire) return;
    var t = S.empire.techs || {};
    var got = eurekaSet();

    var open = el("button", "primary research-tree-open", X("Open tech tree"));
    open.style.width = "100%";
    open.style.marginBottom = "10px";
    open.onclick = openTree;
    box.appendChild(open);

    // One card for what the science is going into; everything else is in the list below.
    var st = S.scienceTrial, onTrial = trialFocused();
    if (trialChoice()) box.appendChild(chooseTrial(st));
    if (onTrial) box.appendChild(currentTrial(st));
    else if (t.current) box.appendChild(currentTech(t, got));

    if (onTrial && !st.unlocks && (t.current || researchOrder().length)) {       // with one going, currentTech shows the list
      var after = el("div", "now-tech");
      researchList(after, got, true);
      box.appendChild(after);
    }

    if (needsResearch()) {
      var idleCard = el("div", "card goal-card");
      idleCard.appendChild(el("h3", null, T("research.none_title")));
      idleCard.appendChild(el("div", "muted", T("research.none_body", { science: num(S.empire.resources.science || 0) })));
      box.appendChild(idleCard);
    }

    if (!t.current && !(S.available || []).length) {
      var fin = el("div", "card goal-card");
      fin.appendChild(el("h3", null, T("research.all_done")));
      fin.appendChild(el("div", "muted", T("research.extra_science", { science: num(S.empire.future_science || 0) })));
      box.appendChild(fin);
    }

    box.appendChild(el("div", "section-title", X("You can start")));
    var startList = el("div"), seen = {};
    startList.id = "researchStart";
    box.appendChild(startList);
    var trialCard = startTrial(st);
    if (trialCard && !trialCard.waits) startList.appendChild(trialCard);
    (S.available || []).filter(function (id) { return S.rules.techs[id] && (onTrial || id !== t.current) && researchOrder().indexOf(id) === -1; }).forEach(function (id) {
      var spec = S.rules.techs[id];
      var c = techCost(id, got);
      var bankedSci = id === t.current ? t.progress || 0 : (t.banked || {})[id] || 0;
      var d = el("div", "tech");
      d.setAttribute("data-tech", id);
      d.className += " actionable";
      var chooseTech = function () { toggleResearch(id); };
      // In the tutorial only its button starts it: the card is full of things to click and read.
      if (!wordsOn()) {
        d.setAttribute("role", "button");
        d.setAttribute("tabindex", "0");
        d.setAttribute("aria-label", X("Research {tech}, {cost} science", { tech: spec.name, cost: c.cost }));
        d.onclick = chooseTech;
        d.onkeydown = function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); chooseTech(); } };
      } else d.classList.add("read");
      d.className += " rich" + (c.eureka ? " lit" : "");
      var head = el("div", "tech-head"), nm = el("b", null, wordsOn() ? null : spec.name);
      if (wordsOn()) nm.appendChild(nameTerm(spec.name, "tech", techInfo(id)));
      head.appendChild(nm);
      var dots = strategyIndicator(techStrategies(id), true);
      if (dots) nm.appendChild(dots);
      {
        var pick = el("button", "small primary go sci", researchBusy() ? T("build.queue") : X("Research|button"));
        pick.setAttribute("aria-label", X("Research {tech}, {cost} science", { tech: spec.name, cost: c.cost }));
        var pr = el("span", "bonus-amt y-sci"); pr.appendChild(el("i", "ydot")); if (c.eureka) pr.appendChild(el("s", null, String(spec.cost))); pr.appendChild(el("b", null, String(c.cost))); pick.appendChild(pr);
        pick.onclick = function (e) { e.stopPropagation(); chooseTech(); };
        head.appendChild(pick);
      }
      d.appendChild(head);
      unlockRows(d, unlocksOf(id), id, seen);
      if (spec.eureka) d.appendChild(eurekaRow(spec, c, seen));
      if (bankedSci > 0) d.appendChild(el("div", "saved", X("{n} science already saved towards this", { n: num(bankedSci) })));
      startList.appendChild(d);
    });
    if (trialCard && trialCard.waits) startList.appendChild(trialCard);

    var doneList = t.researched || [];
    box.appendChild(el("div", "section-title", X("Already researched ({n})", { n: doneList.length })));
    var dchips = el("div", "chips");
    doneList.forEach(function (id) {
      var chip = el("span", "chip done", wordsOn() ? null : S.rules.techs[id].name);
      if (wordsOn()) chip.appendChild(nameTerm(S.rules.techs[id].name, "tech", techInfo(id)));
      dchips.appendChild(chip);
    });
    box.appendChild(dchips);

    if ($("techTree").className.indexOf("visible") !== -1) renderTechTree();
  }

  // -- tech tree overlay -------------------------------------------------------
  var NODE_W = 272, NODE_H = 62, COL_GAP = 50, ROW_GAP = 11, PAD = 20;   // sizeTree() sets the heights

  // The tech a card hangs off in the layout. Its deepest prerequisite sets the
  // column, so that line always spans one gap; any other prerequisite gets a
  // lighter line routed around the cards.
  function techDepths() {
    var T = S.rules.techs, depth = {};
    function d(id) {
      if (depth[id] !== undefined) return depth[id];
      var r = T[id].reqs;
      depth[id] = r.length ? 1 + Math.max.apply(null, r.map(d)) : 0;
      return depth[id];
    }
    Object.keys(T).forEach(d);
    return depth;
  }

  function mainReq(id, depth) {
    var best = null;
    S.rules.techs[id].reqs.forEach(function (r) {
      if (best === null || depth[r] > depth[best]) best = r;
    });
    return best;
  }

  // Columns by depth, as compact as the fullest column allows (so the whole
  // tree fits without scrolling down). Each card sits as close as it can to
  // the row of the techs it needs, then to the ones that need it, then again
  // to its prerequisites, which keeps most lines short and straight.
  function techLayout() {
    var T = S.rules.techs, depth = techDepths(), ids = Object.keys(T), byCol = [], row = {};
    ids.forEach(function (id) { (byCol[depth[id]] = byCol[depth[id]] || []).push(id); });
    var R = Math.max.apply(null, byCol.map(function (c) { return c.length; }));
    var kids = {};
    ids.forEach(function (id) { T[id].reqs.forEach(function (r) { (kids[r] = kids[r] || []).push(id); }); });
    // Rows 0..R-1 for one column: in order of where each card wants to be,
    // nudged apart so no two share a row.
    function pack(col, want) {
      var order = col.slice().sort(function (a, b) {
        return (want[a] - want[b]) || ((row[a] || 0) - (row[b] || 0)) || (ids.indexOf(a) - ids.indexOf(b));
      });
      var n = order.length, r = [];
      order.forEach(function (id, i) { r[i] = Math.max(Math.round(want[id]), i ? r[i - 1] + 1 : 0); });
      for (var i = n - 1; i >= 0; i--) r[i] = Math.min(r[i], R - (n - i), i < n - 1 ? r[i + 1] - 1 : R - 1);
      order.forEach(function (id, i) { row[id] = r[i]; });
    }
    function fromReqs(id) {
      var main = mainReq(id, depth), sum = 0, w = 0;
      T[id].reqs.forEach(function (q) { var k = q === main ? 2 : 1; sum += k * row[q]; w += k; });
      return w ? sum / w : row[id];
    }
    function fromKids(id) {
      var ks = kids[id] || [];
      if (!ks.length) return row[id];
      return ks.reduce(function (a, k) { return a + row[k]; }, 0) / ks.length;
    }
    var first = {};
    byCol[0].forEach(function (id, i) { first[id] = byCol[0].length > 1 ? i * (R - 1) / (byCol[0].length - 1) : (R - 1) / 2; });
    pack(byCol[0], first);
    for (var c = 1; c < byCol.length; c++) {
      var w1 = {}; byCol[c].forEach(function (id) { w1[id] = fromReqs(id); }); pack(byCol[c], w1);
    }
    for (c = byCol.length - 2; c >= 0; c--) {
      var w2 = {}; byCol[c].forEach(function (id) { w2[id] = fromKids(id); }); pack(byCol[c], w2);
    }
    for (c = 1; c < byCol.length; c++) {
      var w3 = {}; byCol[c].forEach(function (id) { w3[id] = fromReqs(id); }); pack(byCol[c], w3);
    }
    var pos = {};
    ids.forEach(function (id) {
      pos[id] = { x: PAD + depth[id] * (NODE_W + COL_GAP),
                  y: PAD + row[id] * (NODE_H + ROW_GAP) };
    });
    return { pos: pos, depth: depth,
             width: PAD * 2 + byCol.length * NODE_W + (byCol.length - 1) * COL_GAP,
             height: PAD * 2 + R * (NODE_H + ROW_GAP) - ROW_GAP };
  }

  // A path through the given corner points, with the corners rounded off.
  function roundedPath(pts) {
    var d = "M" + pts[0][0] + " " + pts[0][1];
    for (var i = 1; i < pts.length - 1; i++) {
      var p = pts[i - 1], c = pts[i], n = pts[i + 1];
      var r = Math.min(7, Math.hypot(c[0] - p[0], c[1] - p[1]) / 2, Math.hypot(n[0] - c[0], n[1] - c[1]) / 2);
      if (r < 0.5) continue;
      var ux = Math.sign(c[0] - p[0]), uy = Math.sign(c[1] - p[1]);
      var vx = Math.sign(n[0] - c[0]), vy = Math.sign(n[1] - c[1]);
      d += " L" + (c[0] - ux * r) + " " + (c[1] - uy * r) +
           " Q" + c[0] + " " + c[1] + " " + (c[0] + vx * r) + " " + (c[1] + vy * r);
    }
    var last = pts[pts.length - 1];
    return d + " L" + last[0] + " " + last[1];
  }

  // Corner points for a line from req to id. The main line turns in the middle
  // of the gap. Other prerequisites run down their own lane in the gap and, when
  // they skip columns, along the free space between two rows of cards.
  function edgePoints(req, id, extra, L) {
    var a = L.pos[req], b = L.pos[id];
    var x1 = a.x + NODE_W, y1 = a.y + NODE_H / 2;
    if (!extra) {
      var xm = x1 + COL_GAP / 2, y2 = b.y + NODE_H / 2;
      return [[x1, y1], [xm, y1], [xm, y2], [b.x, y2]];
    }
    var OUT = Math.round(COL_GAP * 0.7), IN = Math.round(COL_GAP * 0.85);
    var ye = b.y + NODE_H - 13, xs = x1 + OUT;
    if (L.depth[id] === L.depth[req] + 1) return [[x1, y1], [xs, y1], [xs, ye], [b.x, ye]];
    var between = Object.keys(L.pos).filter(function (k) {
      return L.depth[k] > L.depth[req] && L.depth[k] < L.depth[id];
    });
    var best = null;
    Object.keys(L.pos).forEach(function (k) {
      [L.pos[k].y - ROW_GAP / 2, L.pos[k].y + NODE_H + ROW_GAP / 2].forEach(function (yc) {
        var blocked = between.some(function (o) {
          return yc > L.pos[o].y - 3 && yc < L.pos[o].y + NODE_H + 3;
        });
        if (blocked) return;
        var cost = Math.abs(yc - y1) + Math.abs(yc - ye) + Math.abs(yc - ye) * 0.01;
        if (!best || cost < best.cost) best = { y: yc, cost: cost };
      });
    });
    var yc = best ? best.y : y1, xt = b.x - COL_GAP + IN;
    return [[x1, y1], [xs, y1], [xs, yc], [xt, yc], [xt, ye], [b.x, ye]];
  }

  function techName(id) { return (S.rules.techs[id] || { name: id }).name; }

  // One line symbol per technology, drawn in a 24x24 box.
  var TECH_ICONS = {"pottery": "M9 3.5h6M10 3.5c0 2.5-4.5 4-4.5 9 0 4 2.5 7.500 4 8h5c1.500-.5 4-4 4-8 0-5-4.500-6.500-4.500-9M6 11h12", "agriculture": "M12 21V8M12 12c-3 0-5-1.500-5-4.500 3 0 5 1.500 5 4.500zM12 12c3 0 5-1.500 5-4.500-3 0-5 1.500-5 4.500zM12 17c-3 0-5-1.500-5-4.500 3 0 5 1.500 5 4.500zM12 17c3 0 5-1.500 5-4.500-3 0-5 1.500-5 4.500zM12 8c-1.800-1.500-1.800-3.500 0-5 1.800 1.500 1.800 3.500 0 5z", "mining": "M4 9c4.500-5 11.500-5 16 0M12 5.500V21", "sailing": "M12 3v13M12 4c4 2 6 6 6 9.500h-6M10 7c-2.500 2-3.500 4.500-3.500 6.500H10M3.500 17h17c-1 2.500-2.500 4-4.500 4H8c-2 0-3.500-1.500-4.500-4z", "writing": "M20 4c-7 0-11.500 4-13 12l-2.500 4.500M7 16c6 .5 11-3 13-12M9.500 11.500H15", "masonry": "M3.500 5h17v14h-17zM3.500 9.700h17M3.500 14.300h17M9 5v4.700M15 5v4.700M12 9.700v4.600M9 14.300V19M15 14.300V19", "animal_husbandry": "M14.3 5.4L18.3 8.7L18.9 8L21.9 10.4L17.7 15.3L14.8 12.9L15.5 12.1L11.5 8.8C10.3 6.7 8.5 5.8 6.1 5.8C8.8 3.6 11.8 3.4 14.3 5.4zM12.3 9.5L5.1 18A1.4 1.4 0 0 0 7.3 19.8L14.5 11.3", "the_wheel": "M12 3.500a8.500 8.500 0 1 0 .01 0M12 10a2 2 0 1 0 .01 0M12 3.500V10M12 14v6.500M3.500 12H10M14 12h6.500", "road_building": "M9 3.500L4 20.500M15 3.500l5 17M12 4v3M12 10.500v3.500M12 17.500v3", "surveying": "M12 3.500a3 3 0 1 0 .01 0M11 9.200L6 20.500M13 9.200l5 11.300M8.300 15.500h7.400", "literacy": "M12 6.500C9.500 4.500 6.500 4.300 3.500 5v13.500c3-.7 6-.5 8.500 1.500 2.500-2 5.500-2.200 8.500-1.500V5c-3-.7-6-.5-8.500 1.500zM12 6.500V20", "mysticism": "M12 3.500l2 6 6.500 2.500-6.500 2.500-2 6-2-6L3.500 12 10 9.500z", "construction": "M4 20.500V9l8-5.500L20 9v11.500zM9.500 20.500V14h5v6.500", "currency": "M12 3.500a8.500 8.500 0 1 0 .01 0M12 7.500a4.500 4.500 0 1 0 .01 0", "bronze_working": "M12 3.500c2.500 1.500 5 2 7.500 2 0 7-2 12-7.500 15-5.500-3-7.500-8-7.500-15 2.500 0 5-.5 7.500-2zM12 8v8M8.500 11h7", "irrigation": "M3.500 7c2.800-2 5.700-2 8.500 0s5.700 2 8.500 0M3.500 12.500c2.800-2 5.700-2 8.500 0s5.700 2 8.500 0M3.500 18c2.800-2 5.700-2 8.500 0s5.700 2 8.500 0", "cartography": "M3.500 6l5.500-2 6 2 5.500-2v14L15 20l-6-2-5.500 2zM9 4v14M15 6v14", "tactics": "M5 20.500V3.500M5 4.500h13l-3.500 4 3.500 4H5", "drama": "M5 4.500c4.500 1.500 9.500 1.500 14 0 .8 8-1.500 13.500-7 16-5.500-2.500-7.800-8-7-16zM8.500 9.500h2M13.500 9.500h2M8.500 14c2 2 5 2 7 0", "apprenticeship": "M13 6l5 5M9.500 9.500l5 5M11.200 7.800L15 4l5 5-3.800 3.800zM12 12l-7.500 7.500", "trade": "M4 8.500h14M14.500 5L18 8.500 14.500 12M20 15.500H6M9.500 12L6 15.500 9.500 19", "mathematics": "M12 3.500L8 20.500M12 3.500l4 17M12 3.500V2M6 14.500c3.500 2.500 8.500 2.500 12 0", "architecture": "M4 20.500h16M5.500 17.500h13M4 8.500L12 3.500l8 5zM7 8.500v9M12 8.500v9M17 8.500v9", "hydraulics": "M12 3.500c3.500 4.500 6 7.500 6 11a6 6 0 0 1-12 0c0-3.500 2.500-6.500 6-11zM9 15a3 3 0 0 0 3 3", "rhetoric": "M4 5h16v11h-8.500L7 20v-4H4zM8 9h8M8 12h5", "astronomy": "M4.500 15l11-6.500 2 3.500-11 6.500zM15.500 8.500L19 6.500l2 3.500-3.500 2M11 14.500L8 21M12.500 14l3.500 7", "espionage": "M3 11h18M6.500 11L8 5h8l1.500 6M7.500 14.500a2.500 2.500 0 1 0 .01 0M16.500 14.500a2.500 2.500 0 1 0 .01 0M10 17h4", "economics": "M4 20.500h16.500M6.500 20.500V14M11.500 20.500V10M16.500 20.500V5", "engineering": "M3.500 6h17M3.500 6v14.500M20.500 6v14.500M12 6v14.500M3.500 20.500v-6a4.200 4.200 0 0 1 8.500 0M12 14.500a4.200 4.200 0 0 1 8.500 0v6", "philosophy": "M12 3.500a6 6 0 0 0-6 6c0 1.500-1.500 3-2 4.500h2v3.500h3v3h7V16c1.500-1.500 2.500-3.500 2.500-6.500a6 6 0 0 0-6.500-6z", "pageantry": "M4 5c5 3 11 3 16 0M7 6.500l1.500 5 2.500-4M13 7.500l2.500 4 1.500-5M6 20.500l3-5M12 20.500v-6M18 20.500l-3-5", "heritage": "M12 21v-5M12 16c-4.500 0-7.500-2-7.500-5a4 4 0 0 1 4-4 3.800 3.800 0 0 1 7 0 4 4 0 0 1 4 4c0 3-3 5-7.500 5zM7 21h10", "satellites": "M9.500 9.500l5 5M10 14l4-4M3.500 7L7 3.500l5 5L8.500 12zM12 15.500l3.500-3.500 5 5L17 20.500zM4 16a4.500 4.500 0 0 0 4.500 4.500", "diplomacy": "M12 3.500a8.500 8.500 0 1 0 .01 0M3.500 12h17M12 3.500c-5 5-5 12 0 17M12 3.500c5 5 5 12 0 17", "machinery": "M12 6.300a5.700 5.700 0 1 0 .01 0M12 9.800a2.200 2.200 0 1 0 .01 0M17.9 12.0L20.6 12.0M16.2 16.2L18.1 18.1M12.0 17.9L12.0 20.6M7.8 16.2L5.9 18.1M6.1 12.0L3.4 12.0M7.8 7.8L5.9 5.9M12.0 6.1L12.0 3.4M16.2 7.8L18.1 5.9", "medicine": "M9.500 4h5v5.500H20v5h-5.500V20h-5v-5.500H4v-5h5.500z", "banking": "M4 9.500L12 4l8 5.500zM6 9.500v7.500M10 9.500v7.500M14 9.500v7.500M18 9.500v7.500M4 17h16M3.500 20.500h17", "wind_power": "M12 11.500V21M12 11.500c-1-4-.5-6.500 1.500-8.500 1.500 3 1 6-1.500 8.500zM12 11.500c4-1 6.500 0 8 2.500-3.500.8-6 0-8-2.500zM12 11.500c-3 3-5.500 3.500-8 2.500 1.500-3 4.500-3.800 8-2.500z", "counter_intelligence": "M12 3.500l7.500 3v5c0 4.500-3 7.500-7.500 9-4.500-1.500-7.500-4.500-7.500-9v-5zM8 11.500c2.500-3 5.500-3 8 0-2.500 3-5.500 3-8 0zM12 11.500v.01", "music_theory": "M9 17.500V5l10-1.500V16M9 9l10-1.500M6.500 15a2.500 2.500 0 1 0 .01 0M16.500 13.500a2.500 2.500 0 1 0 .01 0", "printing_press": "M5.500 3.500h9l4 4v13h-13zM14.500 3.500v4h4M8.500 11.500h7M8.500 14.500h7M8.500 17.500h4", "railroads": "M7 3.500h10a1.500 1.500 0 0 1 1.500 1.500v10a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2V5A1.500 1.500 0 0 1 7 3.500zM5.500 10.500h13M8.500 13.800v.01M15.500 13.800v.01M8.500 17L6 21M15.500 17l2.500 4", "finance": "M3.500 17l5.500-6 4 3.500 7.500-9M15.500 5.500h5v5", "sanitation": "M4 11.500h16v2a6 6 0 0 1-6 6h-4a6 6 0 0 1-6-6zM7 11.500V6a2.500 2.500 0 0 1 5 0M8 19.500l-1 2M16 19.500l1 2", "precision_oncology": "M9.500 3.500h5M10.500 3.500v6L5 18.500a1.500 1.500 0 0 0 1.500 2h11a1.500 1.500 0 0 0 1.500-2l-5.500-9v-6M7.500 15h9", "cryptography": "M6 10.500h12v10H6zM8.500 10.500V8a3.500 3.500 0 0 1 7 0v2.500M12 14.500v2.500", "acoustics": "M4 9.500v5M8 6v12M12 3.500v17M16 7v10M20 9.500v5", "trial": "M5.500 4.500h13v16h-13zM9 3h6v3H9zM8.500 12.500l2.500 2.500 4.500-5", "calendar": "M8 9.500h8L17.500 20.500h-11zM6.500 5h11v4.500h-11zM6.500 5V3M12 5V3M17.500 5V3M12 13.500v3"};
  function techIcon(id, share) {
    var w = el("span", "ti-well"), C = 2 * Math.PI * 21;
    w.innerHTML = (share != null ? '<svg class="ring" viewBox="0 0 46 46"><circle cx="23" cy="23" r="21"/><circle class="p" cx="23" cy="23" r="21" transform="rotate(-90 23 23)" stroke-dasharray="' + (C * share).toFixed(1) + ' 999"/></svg>' : "") +
      '<svg class="ic" viewBox="0 0 24 24"><path d="' + (TECH_ICONS[id] || TECH_ICONS.mysticism) + '"/></svg>';
    return w;
  }
  function sizeTree() {
    var sc = $("treeScroll"), d = techDepths(), cols = {}, n = 0;
    Object.keys(d).forEach(function (k) { cols[d[k]] = (cols[d[k]] || 0) + 1; n = Math.max(n, d[k] + 1); });
    if (S.scienceTrial && S.scienceTrial.on && !S.scienceTrial.unlocks) n++;
    var rows = Math.max.apply(null, Object.keys(cols).map(function (k) { return cols[k]; })), w = sc.clientWidth, h = sc.clientHeight;
    PAD = h < 560 ? 10 : 20; COL_GAP = 50; NODE_W = 272; ROW_GAP = h < 560 ? 6 : 11;
    NODE_H = Math.max(34, Math.min(66, Math.floor((h - 12 - 2 * PAD - (rows - 1) * ROW_GAP) / rows)));
    $("treeCanvas").classList.toggle("tiny", NODE_H < 50);
  }
  // The Insight bulb: lit once the Insight is found.
  function bulb(on) { var b = el("i", "bulb" + (on ? " on" : "")); b.innerHTML = '<svg viewBox="0 0 24 24"><path d="M12 2.6a6.9 6.9 0 0 0-4 12.5c.7.5 1 1.1 1 1.9h6c0-.8.3-1.4 1-1.9a6.9 6.9 0 0 0-4-12.5z"/><path class="b" d="M9.4 19h5.2M10.4 21.4h3.2"/></svg>'; return b; }
  function eurekaRow(spec, c, seen) {
    var off = S.eurekaDiscount != null ? S.eurekaDiscount : 0.4, low = Math.round(spec.cost * (1 - off));
    var d = el("div", "eu-row" + (c.eureka ? " on" : "")); d.appendChild(bulb(c.eureka));
    var x = el("div"); var said = x.appendChild(el("b", null, X(c.eureka ? "Insight found" : "Insight")));
    if (seen && !seen.eureka && wordsOn()) { seen.eureka = 1; said.className = "term"; said.setAttribute("role", "button"); said.tabIndex = 0; wordTap(said, "eureka"); }
    x.appendChild(symbols("span", null, spec.eureka.desc)); d.appendChild(x);
    var p = el("div", "eu-cost y-sci"); p.appendChild(el("i", "ydot")); p.appendChild(el("s", null, String(spec.cost))); p.appendChild(el("b", null, String(low))); d.appendChild(p);
    return d;
  }
  // What a click on this technology does.
  function researchClick(id) {
    var on = researchOrder(), at = on.indexOf(id), cur = researchNow(), busy = researchBusy();
    if (at !== -1) return T("research.listed", { place: researchPlace(id) });
    var more = (PHASES[id] ? phasePath(PHASES[id]) : techPath(id)).filter(function (k) { return k !== id && !(busy && (k === cur || on.indexOf(k) !== -1)); }).length;
    return more ? T(busy ? "research.click_add_needs" : "research.click_needs", { count: more }) : busy ? T("research.click_add") : X("Click to research");
  }
  function renderTechTree() {
    var canvas = $("treeCanvas");
    if (canvas && S && S.empire) { renderTrialStrip(); sizeTree(); }
    if (!canvas || !S || !S.empire) return;
    // Keep this named differently from T(), the translation helper. Locked
    // technologies often have no direct unlock, and their empty-state label
    // still needs to call T(). Shadowing it here stopped the render loop at the
    // first such technology and made every later card disappear.
    var techs = S.rules.techs, t = S.empire.techs, got = eurekaSet();
    var L = techLayout();
    var goalPath = researchOrder();
    // Redrawn while open (each review): keep the view where it was.
    var sc = $("treeScroll"), keep = sc ? [sc.scrollLeft, sc.scrollTop] : null;

    canvas.innerHTML = "";
    canvas.style.width = L.width + "px";
    canvas.style.height = L.height + "px";

    // connectors first, so cards sit on top of them
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("width", L.width);
    svg.setAttribute("height", L.height);
    svg.setAttribute("class", "tree-edges");
    Object.keys(techs).forEach(function (id) {
      var main = mainReq(id, L.depth);
      techs[id].reqs.forEach(function (req) {
        var extra = req !== main, P = L.pos[req], Q = L.pos[id], ax = P.x + NODE_W, ay = P.y + NODE_H / 2, bx = Q.x, by = Q.y + NODE_H / 2;
        var d = L.depth[id] === L.depth[req] + 1 ? "M" + ax + " " + ay + "C" + (ax + COL_GAP * .55) + " " + ay + " " + (bx - COL_GAP * .55) + " " + by + " " + bx + " " + by : roundedPath(edgePoints(req, id, extra, L));
        var p = document.createElementNS(ns, "path");
        p.setAttribute("d", d);
        var cls = "edge" + (extra ? " extra" : "");
        if (techStatus(req) === "done") cls += " done";
        if (goalPath.indexOf(id) !== -1 &&
            (goalPath.indexOf(req) !== -1 || req === t.current || (!extra && techStatus(req) === "done"))) cls += " path";
        p.setAttribute("class", cls);
        p.setAttribute("data-from", req);
        p.setAttribute("data-to", id);
        svg.appendChild(p);
      });
    });
    canvas.appendChild(svg);

    Object.keys(techs).forEach(function (id) {
      var spec = techs[id], st = techStatus(id), c = techCost(id, got);
      var n = el("div", "tnode " + st);
      if (goalPath.indexOf(id) !== -1 && st !== "current") n.className += " path";
      n.style.left = L.pos[id].x + "px";
      n.style.top = L.pos[id].y + "px";
      n.style.width = NODE_W + "px";
      n.style.height = NODE_H + "px";
      n.setAttribute("data-id", id);

      var progress = id === t.current ? t.progress : (t.banked || {})[id];
      n.className += " c";
      n.appendChild(techIcon(id, st === "current" || (progress > 0 && st !== "done") ? Math.min(1, progress / c.cost) : null));
      var mid = el("div", "tc-mid"), ul = unlocksOf(id), main = ul.filter(function (u) { return u.id; });
      var top = el("div", "tc-top"), dots = strategyIndicator(techStrategies(id), true);
      top.appendChild(el("b", "tc-name", spec.name)); if (dots) top.appendChild(dots);
      mid.appendChild(top);
      mid.appendChild(el("span", "tc-get", (main.length ? main.concat(ul.filter(function (u) { return u.kind === "bonus" && !main.some(function (m) { return m.id === "covert_operation"; }); })) : ul.slice(0, 1)).map(function (u) { return u.short || u.name; }).join(comma()) || T("research.no_unlocks")));
      n.appendChild(mid);
      var end = el("div", "tc-end");
      if (c.eureka) n.className += " lit";
      if (st === "done") { if (c.eureka) end.appendChild(bulb(true)); end.appendChild(el("i", "tc-tick")); }
      else { if (c.eureka || st === "avail" || st === "current") end.appendChild(bulb(c.eureka)); end.appendChild(el("b", c.eureka ? "low" : "", String(c.cost))); }
      n.appendChild(end);
      var place = researchPlace(id);
      if (place) n.appendChild(el("i", "tc-n", String(place)));
      n.setAttribute("data-v", techStrategies(id).join(" "));

      if (st !== "done" && st !== "current") {
        n.setAttribute("role", "button");
        n.setAttribute("tabindex", "0");
        n.setAttribute("aria-label", spec.name + ": " + researchClick(id));
        n.onclick = function () { toggleResearch(id); };
        n.onkeydown = function (e) {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            toggleResearch(id);
          }
        };
      }
      n.onmouseenter = function () { highlightChain(id); showTechInfo(id); popTech(n); };
      n.onmouseleave = function () { highlightChain(null); showTechInfo(null); };
      canvas.appendChild(n);
    });
    trialNode(canvas, svg, L);
    showTechInfo(null);
    if (keep && (sc.scrollLeft !== keep[0] || sc.scrollTop !== keep[1])) {
      sc.scrollLeft = keep[0]; sc.scrollTop = keep[1];
    }
  }

  // 0.68+ games: the Global Clinical Trial, a strip under the tree's heading. Each phase
  // says what it brings, what it costs and what it waits for.
  var NUMERALS = ["", "I", "II", "III"], prizeOpen = false, prizeShown = null, prizeLook = false;      // prizeLook: only looking, before Phase I is done
  function trialChoice() { var st = S.scienceTrial; return !!(st && st.unlocks && st.done >= 1 && !st.pick && S.status === "active"); }
  function trialNeed(rows, phase) {
    return rows.filter(function (n) { return !n.ok; }).slice(0, 1).map(function (n) {
      return T("trial.need_" + n.id, { have: n.have, want: n.want, tech: (S.rules.techs[phase > 1 ? S.rules.scienceFinalTech : S.rules.trialOpenTech] || {}).name });
    }).join("");
  }
  function renderTrialStrip() {
    var box = $("trialStrip"), st = S.scienceTrial;
    if (!box) return;
    box.hidden = !(st && st.unlocks);
    box.innerHTML = "";
    if (box.hidden) return;
    box.appendChild(el("div", "ts-name", st.name));
    st.phases.forEach(function (ph, i) {
      var n = i + 1, done = st.done >= n, now = st.done === i, open = now && st.open, run = open && st.focused, choose = n === 1 && trialChoice();
      var d = el("div", "ts-p" + (done ? " ok" : run ? " run" : open ? " open" : ""));
      var ring = el("div", "ts-n"); ring.appendChild(el("span", null, NUMERALS[n]));
      if (!done && ph.progress > 0) ring.style.background = "conic-gradient(var(--ts-on) 0 " + Math.round(100 * Math.min(1, ph.progress / ph.cost)) + "%,var(--ts-off) 0)";
      var m = el("div", "ts-m");
      m.appendChild(el("b", null, T(choose ? "trial.phase_complete" : "trial.phase", { phase: NUMERALS[n] })));
      m.appendChild(el("span", null, choose ? T("trial.choose_yours") : n === 3 ? T("trial.line_3") : n === 1 ? (st.pick ? T("trial.line_1_done", { item: T("trial." + st.pick + "_name") }) : T("trial.line_1"))
                                                                    : T(st.pick ? "trial.line_2_" + st.pick : "trial.line_2")));
      var e = el("div", "ts-e");
      if (choose) {
        var cb = el("button", "primary small", T("trial.choose")); cb.onclick = function () { prizeOpen = true; renderPrize(); }; e.appendChild(cb);
      } else {
        e.appendChild(el("b", null, done ? "\u2713" : ph.progress > 0 ? num(Math.round(ph.progress)) + " / " + num(ph.cost) : num(ph.cost)));
        var need = done ? "" : trialNeed(ph.need || [], n);
        e.appendChild(el("span", null, done ? T("trial.done_on", { day: ph.day || "?" }) : need ? need : run ? T("trial.running") : i === st.done ? T("trial.queued") : T("trial.after", { phase: NUMERALS[i] })));
      }
      d.appendChild(ring); d.appendChild(m); d.appendChild(e);
      d.onmouseenter = function () { showPhase(st, n, d); };
      d.onmouseleave = function () { showTechInfo(null); };
      var item = "trial" + n, place = researchPlace(item), listed = researchOrder().indexOf(item) !== -1;
      if (place) ring.appendChild(el("i", "tc-n", String(place)));
      if (!done && !run && !choose && S.status === "active") {
        d.className += " pick"; d.setAttribute("role", "button"); d.tabIndex = 0;
        d.setAttribute("aria-label", T("trial.phase", { phase: NUMERALS[n] }) + ": " + researchClick(item));
        d.onclick = function () { toggleResearch(item); };
        d.onkeydown = function (ev) { if (ev.target === d && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); toggleResearch(item); } };
      }
      if (open && !run && !choose && !listed) {           // the same button the technologies have
        e.innerHTML = ""; e.className += " tech-go";
        var go = sciButton(researchBusy() ? T("build.queue") : X("Research|button"), ph.cost, function () { toggleResearch(item); }); go.setAttribute("aria-label", X("Research {tech}, {cost} science", { tech: st.name, cost: ph.cost })); e.appendChild(go);
        if (ph.progress > 0) e.appendChild(el("span", null, X("{n} saved", { n: num(Math.round(ph.progress)) })));
      }
      box.appendChild(d);
    });
  }

  // The hovered phase's details, under it.
  function showPhase(st, n, at) {
    var f = $("treeInfo"), top = el("div", "ti-top"), a = at.getBoundingClientRect(), h = document.querySelector(".tree-card").getBoundingClientRect();
    f.innerHTML = "";
    top.appendChild(el("b", null, T("trial.phase", { phase: NUMERALS[n] })));
    f.appendChild(top);
    if (n < 3) {
      if (!st.pick) f.appendChild(el("div", "ti-line", T(n === 1 ? "trial.one_of_short" : "trial.two_of")));
      trialRows(f, n, st.pick);
      if (n === 2 && st.pick && st.done < 2) f.appendChild(el("div", "ti-foot", X("Needs: {what}", { what: T("trial." + st.pick + "_need") })));
    } else f.appendChild(el("div", "ti-line", T("trial.popup_next")));
    if (st.done < n && S.status === "active") f.appendChild(el("div", "ti-foot", T("trial.told")));
    if (st.done < n && researchNow() !== "trial" + n && S.status === "active") { var ft = el("div", "ti-foot"); ft.appendChild(el("div", "ti-do", researchClick("trial" + n))); f.appendChild(ft); }
    f.classList.add("pop");
    f.style.left = Math.max(8, Math.min(h.width - f.offsetWidth - 8, a.left - h.left + 12)) + "px"; f.style.top = (a.bottom - h.top + 8) + "px";
  }

  // What Phase I unlocks: three pictures to choose from, each with what Phase II makes of it.
  // -- what a country does its own way: its rows in Cities and its card (kits.py) --------
  var KIT_SIGNS = {
    great_wall: "M3 20.5V11h3V8.5h3V11h6V8.5h3V11h3v9.5zM9.5 20.5V17a2.5 2.5 0 0 1 5 0v3.5M3 14.5h5M16 14.5h5",
    gift_of_the_nile: "M3 17c2-1.6 4-1.6 6 0s4 1.6 6 0 4-1.6 6 0M3 20.5c2-1.6 4-1.6 6 0s4 1.6 6 0 4-1.6 6 0M12 14V4M12 7c-2.5 0-4-1.200-4-3.500 2.500 0 4 1.200 4 3.500zM12 7c2.500 0 4-1.200 4-3.500-2.500 0-4 1.200-4 3.500zM12 11.500c-2.500 0-4-1.200-4-3.500 2.500 0 4 1.200 4 3.500zM12 11.500c2.500 0 4-1.200 4-3.500-2.500 0-4 1.200-4 3.500z",
    olympic_games: "M9 11.500h6l-1 5h-4zM8 9.500h8v2H8zM12 9.500c-2.500-1.200-2.500-3.500 0-6.500 2.500 3 2.500 5.300 0 6.500zM11 16.500l.5 4.500h1l.5-4.500",
    kaizen: "M4 20.500v-4h4v-4h4v-4h4v-4h4M13 3.500h7.500V11",
    siberia: "M12 3v18M4.200 7.500l15.600 9M19.800 7.500l-15.600 9M9.500 4l2.500 2.200L14.500 4M9.500 20l2.500-2.200 2.500 2.200M4 11l3-1.600L6 6M20 13l-3 1.600 1 3.400M20 11l-3-1.600L18 6M4 13l3 1.600L6 18",
    grand_architects: "M4 20.500h16M6 20.500V12h12v8.500M6 12a6 6 0 0 1 12 0M12 6V3.500M10 20.500V17a2 2 0 0 1 4 0v3.500M3.500 20.500V8l1-2 1 2M18.500 8l1-2 1 2v12.500",
    steam_power: "M3 9h9v7H3zM12 11h5l2 2v3h-7M15 11V6.500h3M5 9V5h5v4M3.500 5h8M6 16.500a2 2 0 1 0 .01 0M15.500 16.500a2 2 0 1 0 .01 0M8 18.500h5.500M20.500 5.500a1.500 1.500 0 1 0 .01 0",
    patents: "M6 3h9l4 4v14H6zM15 3v4h4M9 10h6M9 13h4M14.500 14.500a2 2 0 1 0 .01 0M13.300 18v3l1.200-.8 1.200.8v-3",
    souk: "M4 10h16l-1.5-5h-13zM5 10v10h14V10M4 10a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0A2.7 2.7 0 0 0 20 10M10 20v-5h4v5",
    spice_fleet: "M3 16h18l-2.5 4.5h-13zM12 16V3M12 4c4 1.5 6 4.5 6 9h-6M10 6c-3 1.5-4.5 4-5 7h5",
    storehouses: "M4 20V11l8-6 8 6v9zM4 20h16M9 20v-6h6v6M9 10h6",
    tulip_market: "M12 13V21M12 13c-3.5 0-5.5-2.2-5.5-5.5V4l2.8 2L12 3l2.7 3 2.8-2v3.5C17.5 10.8 15.5 13 12 13zM12 20c-2.5 0-4.5-1.2-5.5-3.5M12 20c2.5 0 4.5-1.2 5.5-3.5",
    star_tower: "M8 20.5h8M9 20.5l1-9h4l1 9M8.5 11.5h7M12 2.5l1.2 2.6 2.8.4-2 2 .5 2.8-2.5-1.3-2.5 1.3.5-2.8-2-2 2.8-.4z",
    grand_palais: "M3.5 20.5h17M5 20.5V12h14v8.5M5 12a7 6.5 0 0 1 14 0M12 5.5V3M9.5 20.5V16a2.5 2.5 0 0 1 5 0v4.5",
    wilderness: "M8.5 3.5l4.5 7h-2.5l3.5 5.5H3L6.5 10.5H4zM8.5 16v4.5M16.5 9l3.5 5h-2l3 4.5h-6M16.5 18.5v2M3.5 20.5h17",
    grand_tour: "M4 4.5h16v15H4zM7 7.5h10v9H7zM7.5 16l3-4 2 2.5 1.5-1.5 2.5 3",
    hanseatic_league: "M12 3.5v17M8 20.5h8M5 6.5h14M5 6.5l-2.5 7h5zM19 6.5l-2.5 7h5zM2.5 13.5a2.5 2.5 0 0 0 5 0M16.5 13.5a2.5 2.5 0 0 0 5 0",
    silk_road: "M5 20a2 2 0 1 0 .01 0M7 19.5h8a3.5 3.5 0 0 0 0-7H9a3.5 3.5 0 0 1 0-7h7M19 3.5a2 2 0 1 0 .01 0",
    medici_bank: "M12 3.5a8.5 8.5 0 1 0 .01 0M12 7.5v9M12 8c-2 -1.5-4 0-3 2 .8 1.5 3 1.5 3 3.5M12 8c2-1.5 4 0 3 2-.8 1.5-3 1.5-3 3.5M9.5 14h5",
    hall_of_worthies: "M3 9.5c4-.5 7-2.5 9-5.5 2 3 5 5 9 5.5zM5.5 9.5v9M10 9.5v9M14 9.5v9M18.5 9.5v9M3.5 20.5h17M4 18.5h16",
    fire_mountains: "M3 20.5l6-10h6l6 10zM9 10.5l2 2.5 1.5-1.5L15 13v-2.5M12 7.5V3.5M8.5 7L6.5 4.5M15.5 7l2-2.5",
    sagas: "M12 6.5C9.5 4.5 6.5 4.3 3.5 5v13.5c3-.7 6-.5 8.5 1.5 2.5-2 5.5-2.2 8.5-1.5V5c-3-.7-6-.5-8.5 1.5zM12 6.5V20M6.5 9v6M6.5 9l2.5 2-2.5 1.5M15.5 9v6M15.5 12l2.5-2"
  };
  var KIT_KIND = { gold: "y-gold", prod: "y-prod", science: "y-sci", culture: "y-culture", renown: "y-renown", food: "y-food" };
  var kitOpen = null, kitShown = "", kitChoice = null;       // which card, as last drawn, what's picked on it

  function kitSign(id) {
    var i = el("i", "kt-sign");
    i.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + (KIT_SIGNS[id] || "") + '"/></svg>';
    return i;
  }
  function kitAmount(kind, n) {
    var a = el("span", "bonus-amt " + KIT_KIND[kind]);
    a.appendChild(el("i", "ydot")); a.appendChild(el("b", null, typeof n === "number" ? num(n) : n));
    return a;
  }
  // A text with an amount (its symbol and number) where {gold} or {prod} stands.
  function kitWords(node, key, kind, n, more) {
    var v = Object.assign({}, more); v[kind] = "\u0001";
    T(key, v).split("\u0001").forEach(function (part, i) {
      if (i) node.appendChild(kitAmount(kind, n));
      if (part) node.appendChild(document.createTextNode(part));
    });
    return node;
  }
  function kitName(id) { return (specialsOf(S.empire.uid).filter(function (x) { return x.id === id; })[0] || {}).name || ""; }
  function kitOffers() { return ((S.kit.souk || {}).offers || []).filter(function (o) { return !o.gone; }); }
  function kitDeal(o) {
    var d = el("span", "kt-swap");
    d.appendChild(kitAmount(o.give, o.pay)); d.appendChild(el("span", null, "\u2192")); d.appendChild(kitAmount(o.get, o.gain));
    return d;
  }

  // One row for the power, and one for a building with something to choose.
  function kitRows(box) {
    var k = S.kit;
    if (!k || S.status !== "active") return;
    function row(id, name, says) {
      var b = el("button", "kt-row"), t = el("span");
      b.appendChild(kitSign(id));
      t.appendChild(el("b", null, name)); t.appendChild(says);
      b.appendChild(t);
      b.insertAdjacentHTML("beforeend", '<svg class="kt-go" viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3.5l4.5 4.5L6 12.5"/></svg>');
      b.onclick = function () { openKit(id); };
      box.appendChild(b);
    }
    var id = k.power.id, says = el("small"), offers = kitOffers();
    if (k.souk) { if (offers.length) says.appendChild(kitDeal(offers[0])); else says.textContent = T("kit.souk_empty"); }
    else if (k.fleet) {
      if (!k.fleet.away) kitWords(says, "kit.send", "gold", k.fleet.stake);
      else says.textContent = k.fleet.away.cargo ? T("kit.fleet_cargo", { gold: num(k.fleet.away.cargo) }) : T("kit.fleet_due", { day: k.fleet.away.day });
    }
    else if (k.store) { says.appendChild(kitAmount("prod", k.store.amount)); says.appendChild(document.createTextNode(" " + T("kit.stored"))); }
    else if (k.tulips) { says.appendChild(kitAmount("gold", k.tulips.prices[k.tulips.prices.length - 1])); says.appendChild(document.createTextNode(" " + T("kit.price"))); }
    else if (k.games) { if (k.games.open) kitWords(says, "kit.games_hold", "gold", k.games.stake); else says.textContent = T("kit.games_wait", { day: k.games.day }); }
    else yieldText(says, k.wall && k.wall.sections ? T("kit.wall_now", { count: k.wall.sections, culture: k.wall.culture }) : k.league ? T("kit.league_now", { prod: k.league }) : k.power.desc);
    row(id, k.power.name, says);
    if (k.star && k.star.ready) row("star_tower", kitName("star_tower"), el("small", null, k.star.pick ? X(cap(k.star.pick)) : T("kit.star_pick")));
    if (k.palace && k.palace.ready) {
      says = el("small", null, T("kit.palace_pick") + " "); says.appendChild(kitAmount(k.palace.pick, "+" + k.palace.each));
      row("grand_palais", kitName("grand_palais"), says);
    }
  }

  // Of those, what's worth a place in the stack at the bottom right: until you've looked at it that day.
  function kitLooked(id) { try { return localStorage.getItem("re_kit") === S.code + ":" + S.kit.day + ":" + id; } catch (e) { return false; } }
  function kitWaiting() {
    var k = S.kit, out = [], gold = S.empire && S.empire.resources && S.empire.resources.gold || 0;
    if (!k) return out;
    function add(id, name) { if (!kitLooked(id)) out.push({ sign: id, name: name, go: function () { openKit(id); }, id: id }); }
    if (k.souk && kitOffers().some(function (o) { return ((S.empire.resources || {})[o.give] || 0) >= o.pay; })) add("souk", T("kit.souk_waits"));
    if (k.fleet && !k.fleet.away && gold >= k.fleet.stake) add("spice_fleet", T("kit.fleet_waits"));
    if (k.games && k.games.open && gold >= k.games.stake) add("olympic_games", T("kit.games_ready"));
    if (k.star && k.star.ready && !k.star.pick) add("star_tower", T("kit.star_waits"));
    return out;
  }

  function openKit(id) {
    kitOpen = id; kitShown = ""; kitChoice = null;
    try { localStorage.setItem("re_kit", S.code + ":" + S.kit.day + ":" + id); } catch (e) {}
    renderKit(); renderNext();
  }
  function closeKit() {
    if (!kitOpen) return;
    kitOpen = null; kitShown = "";
    $("kit").className = "overlay";
  }
  function renderKit() {
    var k = S && S.kit, box = $("kit"), card = $("kitCard");
    if (!kitOpen) return;
    if (!k || S.status !== "active") return closeKit();
    var gold = Math.floor((S.empire.resources || {}).gold || 0);
    var sig = JSON.stringify([kitOpen, kitChoice, k, gold, langNow()]);
    if (sig === kitShown) return;
    kitShown = sig;
    var was = card.scrollTop, held = card.contains(document.activeElement) && document.activeElement.getAttribute("data-k");
    card.innerHTML = "";
    var top = el("div", "kt-top"), body = el("div", "kt-body"), acts = el("div", "kt-acts"), power = kitOpen === k.power.id;
    top.appendChild(kitSign(kitOpen));
    top.appendChild(el("h2", null, power ? k.power.name : kitName(kitOpen)));
    var x = button("kt-x", null, closeKit);
    x.setAttribute("aria-label", X("Close")); x.setAttribute("data-k", "x");
    x.innerHTML = '<svg viewBox="0 0 16 16"><path d="M3.5 3.5l9 9M12.5 3.5l-9 9"/></svg>';
    top.appendChild(x);
    card.appendChild(top); card.appendChild(body);
    function act(cls, key, go, off) {
      var b = button(cls, null, go);
      b.setAttribute("data-k", key); b.disabled = !!off;
      acts.appendChild(b);
      return b;
    }
    function tell(cmd) { cmd.action = "kit"; send(cmd); }
    function note(text) { if (text) card.appendChild(el("p", "kt-note", text)); }
    function big(kind, n, text) {
      var d = el("div", "kt-big"); d.appendChild(kitAmount(kind, n)); d.appendChild(el("span", null, text)); body.appendChild(d);
    }
    function row(label, value) {
      var d = el("div", "kt-line"); d.appendChild(el("span", null, label)); d.appendChild(value); body.appendChild(d); return d;
    }
    // Things to pick from, one of them picked.
    function option(key, name, under, right, on, go, off) {
      var b = button("kt-opt" + (on ? " on" : ""), null, go), t = el("span");
      b.setAttribute("aria-pressed", !!on); b.setAttribute("data-k", key); b.disabled = !!off;
      t.appendChild(el("b", null, name)); if (under) t.appendChild(el("small", null, under));
      b.appendChild(t); if (right) b.appendChild(right);
      return b;
    }
    if (kitOpen === "souk") {
      var offers = kitOffers();
      if (!offers.length) body.appendChild(el("p", "kt-say", T("kit.souk_empty")));
      offers.forEach(function (o) {
        var deal = el("div", "kt-deal"), have = Math.floor((S.empire.resources || {})[o.give] || 0), two = el("div", "kt-acts");
        [["kit.give", o.give, o.pay], ["kit.get", o.get, o.gain]].forEach(function (s, i) {
          if (i) deal.appendChild(el("span", null, "\u2192"));
          var d = el("div"); d.appendChild(el("small", null, T(s[0]))); d.appendChild(kitAmount(s[1], s[2])); deal.appendChild(d);
        });
        body.appendChild(deal);
        acts = two;
        if (!o.haggled) act("", "h" + o.i, function () { tell({ "do": "souk", i: o.i, haggle: true }); }).textContent = T("kit.haggle");
        act("main", "t" + o.i, function () { tell({ "do": "souk", i: o.i }); }, have < o.pay).textContent = T("kit.take");
        body.appendChild(two);
        var says = have < o.pay ? T("kit.too_little_" + o.give, { need: num(o.pay), have: num(have) })
          : [o.haggled ? "" : T("kit.haggle_note", { amount: num(o.could) }), o.get === "prod" ? T("kit.goes_to", { city: o.city }) : ""].filter(Boolean).join(" ");
        if (says) body.appendChild(el("p", "kt-note", says));
      });
      acts = el("div");
    } else if (kitOpen === "spice_fleet") {
      var f = k.fleet;
      if (f.away) body.appendChild(el("p", "kt-say", f.away.cargo ? T("kit.fleet_cargo", { gold: num(f.away.cargo) }) : T("kit.fleet_due", { day: f.away.day })));
      else {
        if (!kitChoice) kitChoice = "near";
        ["near", "far", "unknown"].forEach(function (r) {
          var v = f.voyages[r];
          body.appendChild(option(r, T("kit." + r), T(r === "near" ? "kit.near_note" : "kit.far_note", { days: v[1], risk: Math.round(v[2] * 100) }),
                                  kitAmount("gold", v[0]), kitChoice === r, function () { kitChoice = r; renderKit(); }));
        });
        kitWords(act("main", "send", function () { tell({ "do": "fleet", route: kitChoice }); }, gold < f.stake), "kit.send", "gold", f.stake);
        note(gold < f.stake ? T("kit.too_little_gold", { need: f.stake, have: num(gold) }) : T("kit.fleet_note"));
      }
    } else if (kitOpen === "storehouses") {
      var st = k.store, cities = S.empire.cities || [], next = Math.min(st.limit, Math.floor(st.amount * (1 + st.grow / 100)));
      big("prod", st.amount, next > st.amount ? T("kit.stored_grows", { amount: num(next) }) : T("kit.stored"));
      var seg = el("div", "kt-seg");
      st.shares.forEach(function (n) {
        var b = button(n === st.share ? "on" : "", n + "%", function () { tell({ "do": "share", share: n }); });
        b.setAttribute("aria-pressed", n === st.share); b.setAttribute("data-k", "s" + n); seg.appendChild(b);
      });
      row(T("kit.share"), seg);
      if (!cities.some(function (c) { return c.id === kitChoice; })) kitChoice = (cities[0] || {}).id;
      body.appendChild(el("div", "kt-label", T("kit.spend_in")));
      var list = el("div", "kt-list");
      cities.forEach(function (c) {
        var q = (c.queue || [])[0], what = q ? (specFor(q.kind, q.id) || {}).name : T("city.idle_short");
        list.appendChild(option("c" + c.id, c.name, what, null, c.id === kitChoice, function () { kitChoice = c.id; renderKit(); }));
      });
      body.appendChild(list);
      kitWords(act("main", "spend", function () { tell({ "do": "store", cityId: kitChoice }); }, !st.open || st.amount < 1), "kit.spend", "prod", st.amount);
      note(!st.open ? T("kit.sent_today") : "");
    } else if (kitOpen === "tulip_market") {
      var tu = k.tulips, p = tu.prices, price = p[p.length - 1], before = p[p.length - 2], out = Math.min(tu.held, tu.room), room = Math.min(tu.most - tu.held, Math.floor(gold / price));
      big("gold", price, before == null || before === price ? T("kit.price") : T(price > before ? "kit.price_up" : "kit.price_down", { was: before }));
      body.appendChild(tulipChart(p, tu.held ? tu.paid / tu.held : 0));
      row(T("kit.held"), el("b", null, T("kit.of", { have: tu.held, most: tu.most })));
      row(T("kit.worth"), kitAmount("gold", tu.held * price));
      if (!(kitChoice > 0)) kitChoice = room;
      var n = Math.min(kitChoice, room), buy = act("", "buy", function () { tell({ "do": "tulips", n: n }); kitChoice = null; }, room < 1);
      if (room > 1) {
        var step = el("div", "kt-step");
        [["\u2212", -1], ["+", 1]].forEach(function (s, i) {
          if (i) step.appendChild(el("b", null, String(n)));
          var b = button("", s[0], function () { kitChoice = Math.max(1, Math.min(room, n + s[1])); renderKit(); });
          b.disabled = n + s[1] < 1 || n + s[1] > room; b.setAttribute("data-k", "n" + s[1]); step.appendChild(b);
        });
        row(T("kit.buy_none"), step);
      }
      if (room < 1) buy.textContent = T("kit.buy_none"); else kitWords(buy, "kit.buy", "gold", n * price, { count: n });
      var sell = act("main", "sell", function () { tell({ "do": "tulips", n: -out }); }, !out);
      if (out) kitWords(sell, "kit.sell", "gold", out * price, { count: out }); else sell.textContent = T("kit.sell_none");
      note(T(tu.held > out ? "kit.tulips_room" : "kit.price_note"));
    } else if (kitOpen === "star_tower" && k.star) {
      body.appendChild(el("div", "kt-label", T("kit.star_pick")));
      var all = el("div", "kt-list pair");
      Object.keys(k.star.choices).sort(function (a, b) { return k.star.choices[b] - k.star.choices[a] || X(cap(a)).localeCompare(X(cap(b))); }).forEach(function (r) {
        var pic = resourceIcon(r), o = option(r, X(cap(r)), k.star.choices[r] ? T("kit.star_worked", { count: k.star.choices[r] }) : "", null, k.star.pick === r,
                       function () { tell({ "do": "star", pick: r }); }, !k.star.open && k.star.pick !== r);
        if (pic) o.insertBefore(pic, o.firstChild);
        all.appendChild(o);
      });
      body.appendChild(all);
      note(T(k.star.open || !k.star.pick ? "kit.once" : "kit.tomorrow"));
    } else if (kitOpen === "grand_palais" && k.palace) {
      body.appendChild(el("div", "kt-label", T("kit.palace_pick")));
      k.palace.picks.forEach(function (r) {
        body.appendChild(option(r, X({ gold: "Gold", science: "Science", prod: "Production" }[r]), "", kitAmount(r, "+" + k.palace.each), k.palace.pick === r,
                                function () { tell({ "do": "palace", pick: r }); }, !k.palace.open && k.palace.pick !== r));
      });
      note(T(k.palace.open ? "kit.once" : "kit.tomorrow"));
    } else if (kitOpen === "olympic_games" && k.games) {
      var g = k.games;
      if (!g.open) body.appendChild(el("p", "kt-say", T("kit.games_wait", { day: g.day })));
      else {
        big("renown", "+" + g.renown, T("kit.games_brings"));
        kitWords(act("main", "games", function () { tell({ "do": "games" }); }, gold < g.stake), "kit.games_hold", "gold", g.stake);
      }
      note(g.open && gold < g.stake ? T("kit.too_little_gold", { need: g.stake, have: num(gold) }) : "");
      card.appendChild(yieldText(el("p", "kt-note"), k.power.desc));
    } else {
      body.appendChild(yieldText(el("p", "kt-say"), k.power.desc));
      if (k.wall && k.wall.sections) body.appendChild(yieldText(el("p", "kt-say"), T("kit.wall_now", { count: k.wall.sections, culture: k.wall.culture })));
      if (k.league) body.appendChild(yieldText(el("p", "kt-say"), T("kit.league_now", { prod: k.league })));
    }
    if (acts.firstChild) card.insertBefore(acts, body.nextSibling);
    box.className = "overlay visible";
    card.scrollTop = was;
    var f0 = held && card.querySelector('[data-k="' + held + '"]');
    if (f0 && !f0.disabled) f0.focus({ preventScroll: true });
  }
  function resourceIcon(r) {
    var c = document.createElement("canvas"), d = window.devicePixelRatio || 1, x;
    c.width = c.height = 26 * d;
    x = c.getContext("2d"); x.scale(d, d);
    drawResource(x, r, 13 - 0.44 * 58, 13 + 0.44 * 58, 58);
    return c;
  }
  // The price of a tulip so far, and what you paid for yours.
  function tulipChart(prices, paid) {
    var W = 372, H = 128, last = prices.length - 1, days = Math.max(last, 6), most = Math.max(16, paid, Math.max.apply(null, prices)) * 1.08;
    function x(i) { return 8 + i * (W - 70) / days; }
    function y(v) { return 100 - 92 * v / most; }
    var s = '<svg class="kt-chart" viewBox="0 0 ' + W + " " + H + '" role="img">';
    if (paid) s += '<path class="p" d="M8 ' + y(paid).toFixed(1) + "H" + (W - 62) + '"/><text x="' + W + '" y="' + (y(paid) + 4).toFixed(1) + '" text-anchor="end">' + esc(T("kit.paid", { gold: Math.round(paid) })) + "</text>";
    s += '<polyline points="' + prices.map(function (v, i) { return x(i).toFixed(1) + "," + y(v).toFixed(1); }).join(" ") + '"/><circle cx="' + x(last).toFixed(1) + '" cy="' + y(prices[last]).toFixed(1) + '" r="4.5"/>';
    s += '<text x="0" y="124">' + esc(T("kit.day", { day: 1 })) + "</text>";
    if (last > 1) s += '<text x="' + x(last).toFixed(1) + '" y="124" text-anchor="middle">' + esc(T("kit.day", { day: last + 1 })) + "</text>";
    var d = el("div"); d.innerHTML = s + "</svg>";
    return d.firstChild;
  }

  function renderPrize() {
    var box = $("prize");
    if (prizeLook && trialChoice()) { prizeLook = false; prizeShown = null; }     // Phase I finished meanwhile: now it's the real choice
    var look = prizeLook;
    if (!look && (!prizeOpen || !trialChoice())) { prizeLook = false; box.className = "overlay"; prizeOpen = false; prizeShown = null; return; }
    if (prizeShown) return;
    prizeShown = true;
    var card = $("prizeCard"), row = el("div", "pz-row");
    card.innerHTML = "";
    card.appendChild(el("div", "pz-k", S.scienceTrial.name + (look ? "" : " \u00b7 " + T("trial.phase_complete", { phase: "I" }))));
    card.appendChild(el("h2", null, T(look ? "trial.look" : "trial.choose_yours")));
    card.appendChild(el("p", "pz-s", T(look ? "trial.look_text" : "trial.choose_text")));
    ["science", "renown", "frontier"].forEach(function (way) {
      var c = el("div", "pz-c"), art = modelPic("trial_" + way), w = el("div", "pz-way"), nx = el("div", "pz-nx"), then = el("div");
      if (art) { art.className = "pz-art"; c.appendChild(art); }
      w.appendChild(el("i", "strategy-dot " + way)); w.appendChild(el("span", null, STRATEGY_LABEL[way]));
      c.appendChild(w);
      c.appendChild(el("h3", null, T("trial." + way + "_name")));
      c.appendChild(symbols("p", "pz-what", T("trial." + way + "_what")));
      art = modelPic("trial_" + way + "2"); if (art) nx.appendChild(art);
      then.appendChild(el("b", null, T("trial.phase", { phase: "II" }))); then.appendChild(el("span", null, T("trial." + way + "_need")));
      nx.appendChild(then); c.appendChild(nx);
      c.appendChild(symbols("p", "pz-then", T("trial." + way + "_then")));
      var b = el("button", "primary", T("trial.unlock_this", { item: T("trial." + way + "_name") }));
      b.onclick = function () { send({ action: "trial_pick", pick: way }); closePrize(); };
      if (!look) c.appendChild(b);
      row.appendChild(c);
    });
    card.appendChild(row);
    var later = el("button", "pz-later", look ? X("Close") : T("trial.later"));
    later.onclick = closePrize;
    card.appendChild(later);
    box.className = "overlay visible";
  }
  function closePrize() {
    var looking = prizeLook && !trialChoice();
    prizeOpen = prizeLook = false; prizeShown = null;
    $("prize").className = "overlay";
    if (looking) return;
    var p = S.empire && S.empire.popups && S.empire.popups[0];
    if (p && p.kind === "trial_phase" && p.phase === 1) closePopup();
  }

  // Science-trial games: the Global Clinical Trial sits after Precision
  // Oncology. Once that is researched, clicking it points research at it.
  function trialNode(canvas, svg, L) {
    var st = S.scienceTrial, fin = S.rules.scienceFinalTech;
    if (!st || !st.on || !L.pos[fin]) return;
    if (st.unlocks) {                          // 0.68+: the trial has a strip of its own; its two technologies are marked
      [[S.rules.trialOpenTech, 1], [fin, 3]].forEach(function (p) {
        var top = canvas.querySelector('[data-id="' + p[0] + '"] .tc-top');
        if (top) top.appendChild(el("span", "tc-ph", NUMERALS[p[1]]));
      });
      return;
    }
    var x = L.pos[fin].x + NODE_W + COL_GAP, y = L.pos[fin].y;
    var width = Math.max(L.width, x + NODE_W + PAD);
    canvas.style.width = width + "px";
    svg.setAttribute("width", width);
    var edge = document.createElementNS("http://www.w3.org/2000/svg", "path");
    edge.setAttribute("d", "M" + (L.pos[fin].x + NODE_W) + " " + (y + NODE_H / 2) + " H" + x);
    edge.setAttribute("class", "edge" + (st.queued || st.complete ? " done" : ""));
    svg.appendChild(edge);
    var status = st.complete ? "done" : st.focused ? "current" : st.queued ? "avail" : "locked";
    var n = el("div", "tnode trial " + status);
    n.style.left = x + "px"; n.style.top = y + "px";
    n.style.width = NODE_W + "px"; n.style.height = NODE_H + "px";
    n.setAttribute("data-id", "trial");
    n.className += " c";
    n.appendChild(techIcon("trial", st.queued ? Math.min(1, st.progress / st.cost) : null));
    var mid = el("div", "tc-mid"), top = el("div", "tc-top"), dots = strategyIndicator(["science"], true), end = el("div", "tc-end");
    top.appendChild(el("b", "tc-name", st.name)); if (dots) top.appendChild(dots);
    mid.appendChild(top);
    mid.appendChild(el("span", "tc-get", st.phase && st.queued ? T("research.trial_phase", { phase: st.phase }) : X("Finish it to win")));
    end.appendChild(status === "done" ? el("i", "tc-tick") : el("b", "", String(st.cost)));
    n.appendChild(mid); n.appendChild(end);
    n.title = T(st.queued ? "research.trial_tip_open" : "research.trial_tip_locked");
    if (status === "avail") n.onclick = function () { send({ action: "science_focus", on: true }); };
    canvas.appendChild(n);
  }

  // The hovered tech's details, beside its card.
  function popTech(n) {
    var f = $("treeInfo"), a = n.getBoundingClientRect(), h = document.querySelector(".tree-card").getBoundingClientRect();
    f.classList.add("pop"); var w = f.offsetWidth, hh = f.offsetHeight;
    var x = a.right + 10; if (x + w > h.right - 8) x = a.left - w - 10; if (x < h.left + 8) x = h.left + 8;
    f.style.left = (x - h.left) + "px"; f.style.top = Math.max(60, Math.min(h.height - hh - 10, a.top - h.top - 14)) + "px";
  }
  // The strip under the tree: details for the hovered tech, or how the tree works.
  function showTechInfo(id) {
    var box = $("treeInfo");
    if (!box) return;
    box.innerHTML = "";
    if (!id) { box.classList.remove("pop");
      box.appendChild(el("div", "ti-hint", X("Hover a tech for details. Click one to research it; " +
        "if it needs earlier techs, it becomes your goal and they are researched in order. " +
        "Use Earlier/Later or scroll sideways to see every column.")));
      return;
    }
    var spec = S.rules.techs[id], st = techStatus(id), t = S.empire.techs;
    var c = techCost(id, eurekaSet());
    var top = el("div", "ti-top");
    top.appendChild(el("b", null, spec.name));
    // The name, then what it costs or that it's done; the paths it helps get their own line.
    var cost = el("span", st === "done" ? "ti-state done" : "ti-cost y-sci", st === "done" ? X("Researched") : undefined);
    if (st !== "done") {
      cost.appendChild(el("i", "ydot"));
      if (c.eureka) cost.appendChild(el("s", null, String(c.full)));
      cost.appendChild(el("b", null, String(c.cost)));
    }
    top.appendChild(cost);
    box.appendChild(top);
    var paths = strategyIndicator(techStrategies(id), false);
    if (paths) box.appendChild(paths);
    var state = "";
    if (st === "done") state = "";
    else if (st === "current") state = X("Researching: {n} of {total}", { n: num(t.progress), total: c.cost });
    else {
      var saved = (t.banked || {})[id] || 0;
      state = researchClick(id) + (saved > 0 ? " (" + X("{n} saved", { n: num(saved) }) + ")" : "");
    }
    // Each unlock and extra upgrade on its own row, with its picture.
    var un = unlocksOf(id);
    if (un.length) unlockRows(box, un, id);
    else box.appendChild(el("div", "ti-line", T("research.no_unlocks")));
    if (spec.eureka && st !== "done") box.appendChild(eurekaRow(spec, c));
    var foot = el("div", "ti-foot");
    if (spec.reqs.length) foot.appendChild(el("div", null, X("Needs {what}", { what: spec.reqs.map(techName).join(" " + X("and") + " ") })));
    if (state) foot.appendChild(el("div", "ti-do", state));
    if (foot.firstChild) box.appendChild(foot);
  }

  // Hovering a tech lights up everything it needs and dims the rest.
  function highlightChain(id) {
    var canvas = $("treeCanvas");
    if (!id) {
      canvas.classList.remove("hovering");
      canvas.querySelectorAll(".hl").forEach(function (x) { x.classList.remove("hl"); });
      return;
    }
    var need = {};
    need[id] = 1;
    techPath(id).forEach(function (t) { need[t] = 1; });
    (function upstream(t) {   // include researched ancestors so the chain reads end to end
      S.rules.techs[t].reqs.forEach(function (r) { need[r] = 1; upstream(r); });
    })(id);
    canvas.classList.add("hovering");
    canvas.querySelectorAll(".tnode").forEach(function (n) {
      n.classList.toggle("hl", !!need[n.getAttribute("data-id")]);
    });
    canvas.querySelectorAll(".edge").forEach(function (e) {
      e.classList.toggle("hl", !!(need[e.getAttribute("data-from")] && need[e.getAttribute("data-to")]));
    });
  }

  function openTree(focus) {
    $("techTree").className = "overlay visible";
    renderTechTree();
    // start scrolled to whatever is being researched now (or the tech asked for)
    var cur = focus || S.empire.techs.current;
    var node = cur && $("treeCanvas").querySelector('[data-id="' + cur + '"]');
    if (node) {
      // From the screen, so it scrolls to the right place.
      var sc = $("treeScroll"), nr = node.getBoundingClientRect(), sr = sc.getBoundingClientRect();
      sc.scrollLeft = Math.max(0, nr.left - sr.left + sc.scrollLeft - sc.clientWidth / 3);
      sc.scrollTop = Math.max(0, nr.top - sr.top + sc.scrollTop - sc.clientHeight / 2 + nr.height / 2);
      if (focus) pulse(node, '#treeCanvas [data-id="' + focus + '"]');
    }
  }

  function closeTree() { $("techTree").className = "overlay"; }

  // -- victory race -----------------------------------------------------------
  function wonderName(id) { return (S.rules.wonders[id] || { name: id }).name; }

  var VICTORY_NAMES = said({ science: "Science Victory", wonders: "Legacy Wonder Victory", renown: "Renown Victory", frontier: "Frontier Victory" });

  function pctOf(v) { return Math.floor((v || 0) * 100); }

  // The best victory of theirs you are actually allowed to see. The Race tab
  // gates every rival number behind the matching intel building (Observatory,
  // Consulate, Watchtower); the race chip must not hand it over for free.
  function knownVictory(race, p) {
    var best = null;
    Object.keys(p.victories || {}).forEach(function (k) {
      if (!knowsVictory(race, p, k)) return;
      if (!best || p.victories[k] > best.value) best = { kind: k, value: p.victories[k] };
    });
    return best;
  }

  function closestVictory(p) {
    var best = null;
    Object.keys(p.victories || {}).forEach(function (k) {
      if (!best || p.victories[k] > best.value) best = { kind: k, value: p.victories[k] };
    });
    return best;
  }

  function progressBar(frac) {
    var hidden = frac == null;
    var bar = el("div", "race-bar" + (hidden ? " unknown" : ""));
    var seg = el("div", "race-seg");
    var fill = el("i");
    fill.style.width = hidden ? "100%" : Math.max(0, Math.min(1, frac || 0)) * 100 + "%";
    seg.appendChild(fill);
    bar.appendChild(seg);
    return bar;
  }

  // Where you've seen this rival: their capital if you know it, otherwise any of
  // their cities you've seen. Cities out of sight come from your own memory.
  function foundCity(uid) {
    var visible = fogMaps().visible, rival = (S.rivals || []).filter(function (r) { return r.uid === uid; })[0];
    var remembered = (S.seen && S.seen.cities) || {};
    var keys = ((rival && rival.cities) || []).map(function (c) { return c.q + "," + c.r; });
    var capital = keys[0];
    if (capital && (visible[capital] || remembered[capital])) return capital;
    var live = keys.filter(function (k) { return visible[k]; })[0];
    if (live) return live;
    return Object.keys(remembered).filter(function (k) { return remembered[k].uid === uid; })[0] || null;
  }

  function raceName(p) {
    var nm = el("span", "race-name", p.you ? T("race.you") : p.name);
    nm.style.color = colorForUid(p.uid) || "";
    if (p.country) nm.setAttribute("data-tip", X(p.country));
    var at = !p.you && S.status === "active" && foundCity(p.uid);
    if (at) {
      var find = el("button", "small ghost find-rival", T("race.show_on_map"));
      find.setAttribute("data-tip", T("race.show_on_map_tip"));
      find.onclick = function (ev) { ev.stopPropagation(); showTileOnMap(at); };
      nm.appendChild(find);
    }
    raceTags(p).forEach(function (t) { nm.appendChild(el("span", "race-tag", t)); });
    return nm;
  }

  function raceRow(p, count, frac, note) {
    var row = el("div", "race-row" + (p.you ? " you" : ""));
    var h = el("div", "race-row-head");
    h.appendChild(raceName(p));
    h.appendChild(el("span", "race-count", count));
    row.appendChild(h);
    row.appendChild(progressBar(frac));
    if (note) row.appendChild(el("div", "muted race-now", note));
    return row;
  }

  // A Race tab section that folds; one is open at a time (openRace, kept in
  // localStorage). Folded, its header still says where you stand. Returns the
  // section, whose contents go in .body when it's open (else into a detached
  // element nobody sees, so callers needn't check).
  function raceSection(title, desc, key, summary) {
    var open = !key || raceOpen() === key;
    var sec = el("div", "card race-section" + (key ? (open ? " open" : " folded") : ""));
    var h = el("h3", key ? "race-fold-head" : null);
    h.appendChild(el("span", null, title));
    if (key && summary) h.appendChild(el("span", "race-fold-sum muted", summary));
    if (key) {
      h.appendChild(el("span", "city-chevron", open ? "\u25BE" : "\u25B8"));
      h.onclick = function () { setRaceOpen(open ? "none" : key); };
    }
    sec.appendChild(h);
    var body = el("div", "race-body");
    if (desc) body.appendChild(el("div", "muted race-desc", desc));
    if (open) sec.appendChild(body);
    sec.body = body;
    return sec;
  }

  var openRace = null;
  function raceOpen() {
    if (openRace) return openRace;
    try { openRace = window.localStorage.getItem("re.openRace"); } catch (e) { /* none here */ }
    return openRace || (openRace = S && S.race && !S.race.scienceVictory ? "wonders_win" : "science");
  }
  function setRaceOpen(key) {
    openRace = key;
    try { window.localStorage.setItem("re.openRace", key); } catch (e) { /* fine without */ }
    renderRivals();
  }

  // Short labels after a name: "Easy bot", "sim", "away", "debug".
  function raceTags(p) {
    var tags = [];
    if (p.computer) tags.push(T("race.tag_bot", { level: computerLabelShort(p.computer) }));
    if (p.simulated) tags.push(T("race.tag_sim"));
    if (p.dormant) tags.push(T("race.tag_away"));
    if (p.debug) tags.push(T("race.tag_debug"));
    return tags;
  }
  function computerLabelShort(level) {
    return X({ easy: "Easy", normal: "Normal", hard: "Hard" }[level] || level);
  }

  // Everyone at a glance: two lines per player -- the name (full width) with
  // its tags, then a bar per victory with its icon -- "?" where you can't see
  // it yet, and one line saying what would show it.
  var STANDING_ICON = { science: "y-sci", renown: "y-renown", frontier: "y-land", wonders: "y-prod" };
  function standingsCard(race, kinds) {
    var card = el("div", "card race-standings");
    card.appendChild(el("div", "standings-title", T("race.standings_title")));
    var rows = race.players.slice().sort(function (a, b) {
      if (!!a.you !== !!b.you) return a.you ? -1 : 1;
      var best = function (p) { return Math.max.apply(null, kinds.map(function (k) {
        return knowsVictory(race, p, k) ? (p.victories[k] || 0) : 0; })); };
      return best(b) - best(a);
    });
    var hidden = {};
    rows.forEach(function (p) {
      var row = el("div", "standings-player" + (p.you ? " you" : ""));
      var top = el("div", "standings-top");
      var n = el("b", "standings-name", p.you ? T("race.you_named", { name: p.name }) : p.name);
      n.style.color = colorForUid(p.uid) || "";
      if (p.country) n.setAttribute("data-tip", X(p.country));
      top.appendChild(n);
      raceTags(p).forEach(function (t) { top.appendChild(el("span", "race-tag", t)); });
      var at = !p.you && S.status === "active" && foundCity(p.uid);
      if (at) {
        var find = el("button", "find-dot", "\u2316");
        find.setAttribute("data-tip", T("race.show_on_map_tip"));
        find.onclick = function (ev) { ev.stopPropagation(); showTileOnMap(at); };
        top.appendChild(find);
      }
      row.appendChild(top);
      var bars = el("div", "standings-bars");
      bars.style.gridTemplateColumns = "repeat(" + kinds.length + ", minmax(0, 1fr))";
      kinds.forEach(function (k) {
        var m = el("span", "standings-meter " + (STANDING_ICON[k] || ""));
        m.appendChild(el("i", "ydot"));
        if (!knowsVictory(race, p, k)) {
          hidden[k] = true;
          // An empty track with "?" where the number goes, so columns line up.
          m.appendChild(el("div", "bar mini standings-bar unknown"));
          m.appendChild(el("span", "standings-pct standings-unknown", "?"));
          m.setAttribute("data-tip", T("race.standings_hidden", { list: T("race.reveal_" + k) }));
        } else {
          var f = Math.max(0, Math.min(1, p.victories[k] || 0));
          var bar = el("div", "bar mini standings-bar " + k);
          bar.appendChild(el("i")).style.width = Math.round(100 * f) + "%";
          m.appendChild(bar);
          m.appendChild(el("span", "standings-pct", pctOf(f) + "%"));
          m.setAttribute("data-tip", T("race.col_" + k) + " " + pctOf(f) + "%");
        }
        bars.appendChild(m);
      });
      row.appendChild(bars);
      card.appendChild(row);
    });
    var unknown = kinds.filter(function (k) { return hidden[k]; });
    if (unknown.length) {
      card.appendChild(el("div", "muted standings-note", T("race.standings_hidden", {
        list: unknown.map(function (k) { return T("race.reveal_" + k); }).join(comma()) })));
    }
    return card;
  }

  function upkeepSafe(up) { return up.reviews >= up.needReviews && up.gold >= up.fee; }

  // Tonight's bill for the land you hold, and what you have against it.
  function upkeepLine(up) {
    var v = { tiles: up.land, reviews: up.needReviews, gold: up.fee, have_reviews: up.reviews, have_gold: up.gold };
    var support = up.structureDiscount > 0
      ? " " + T("race.upkeep_defenses", { tiles: num(up.structureDiscount) }) : "";
    return T(up.needReviews > 0 ? "race.upkeep" : "race.upkeep_gold", v) + support;
  }

  function upkeepText(up) {
    return upkeepLine(up) + " " + T(upkeepSafe(up) ? "race.upkeep_safe" : "race.upkeep_unsafe");
  }

  // Espionage. 0.45+: a Covert Operation trains a Spy that walks to a rival's
  // capital and acts when it arrives; each rival's row says what it would do
  // there (the server's rule, state.spy_outcome). Older games send a spy
  // straight from here.
  function spyPanel(race) {
    var spy = race.spy || {}, pending = race.spyPending || [];
    var wrap = el("div", "spy-panel");
    var how = el("div", "muted spy-how", T("race.spy_how"));
    how.setAttribute("data-tip", T(S.works && spy.walking ? "race.spy_desc_049"
      : spy.towersCatch ? "race.spy_desc_046" : spy.walking ? "race.spy_desc_walking" : "race.spy_desc"));
    wrap.appendChild(how);
    var ready = spy.ready || 0;
    var head = ready
      ? T(ready === 1 ? "race.spy_ready" : "race.spy_ready_plural", { count: ready })
      : T("race.spy_none");
    var count = el("div", "spy-count" + (ready ? " ok" : ""), head);
    if (spy.onTheWay) count.appendChild(el("span", "muted", " · " + T("race.spy_on_way", { count: spy.onTheWay })));
    wrap.appendChild(count);
    if (!ready && !spy.onTheWay) {
      wrap.appendChild(el("div", "muted", T(spy.researched ? "race.spy_build" : "race.spy_needs_tech")));
    }
    race.players.filter(function (p) { return !p.you; }).forEach(function (p) {
      var row = el("div", "spy-row");
      var who = el("div", "spy-who");
      who.appendChild(el("span", null, p.name));
      if (spy.walking) {
        var will = p.spyOutcome ? T("race.spy_will_" + p.spyOutcome, { science: S.rules.spySurcharge || 50 }) : T("race.spy_will_none");
        who.appendChild(el("div", "muted spy-will", will));
        if (p.spiesHeading) who.appendChild(el("div", "spy-heading", T("race.spy_heading", { count: p.spiesHeading })));
      }
      row.appendChild(who);
      var sent = !spy.walking && pending.indexOf(p.uid) >= 0;
      var b = el("button", "small", T(spy.walking ? "race.spy_send_walk" : "race.spy_send"));
      b.disabled = !ready || sent || (spy.walking && !p.spyOutcome);
      if (!spy.walking) {
        // Older games: the server picks by whichever victory they are closest to.
        var target = (S.race.targets || {}).renown || 0;
        var renownShare = target ? (p.renown || 0) / target : 0;
        b.setAttribute("data-tip", T(renownShare >= (p.victories && p.victories.science || 0)
                                     ? "race.spy_tip_renown" : "race.spy_tip", { player: p.name }));
      } else {
        b.setAttribute("data-tip", T(ready ? "race.spy_send_tip" : "race.spy_none", { player: p.name }));
      }
      b.onclick = function () { send({ action: "send_spy", uid: p.uid }); };
      row.appendChild(b);
      wrap.appendChild(row);
    });
    return wrap;
  }

  // 0.56+ (spy_missions): the Espionage window, over a darkened map. Rivals down
  // the left, the chosen rival's missions on the right: sabotage their research,
  // steal a Work from one of their buildings, or incite a revolt in a city.
  // Names of any length stay on one line, cut short with the full name in the tooltip.
  var spyRival = null;
  function espionageOn() { return !!(S && S.race && S.race.spy && S.race.spy.missions); }
  function espionageVisible() { return $("espionage").className.indexOf("visible") !== -1; }
  var espUnit = null;      // the Spy being re-tasked, when opened from one on a mission
  function openEspionage(unitId) {
    espUnit = typeof unitId === "string" ? unitId : null;
    $("espionage").className = "overlay visible";
    renderEspionage();
  }
  function closeEspionage() { espUnit = null; $("espionage").className = "overlay"; }
  function clipped(cls, text) {
    var s = el("span", "clip " + (cls || ""), text);
    s.setAttribute("data-tip", text);
    return s;
  }
  function spyCountText(spy) {
    var ready = spy.ready || 0;
    return ready ? T(ready === 1 ? "race.spy_ready" : "race.spy_ready_plural", { count: ready }) : T("race.spy_none");
  }
  function spyPlace(t) {
    return T("esp.target", { building: t.kind === "palace" ? T("esp.palace") : (S.rules.buildings[t.kind] || {}).name || t.kind,
                             city: t.city });
  }
  // `wrap`: the line wraps (the narrow tile panel) instead of clipping to one line.
  function spyAwayLine(race, m, wrap) {
    var who = race.players.filter(function (p) { return p.uid === m.to; })[0];
    var player = who ? who.name : "";
    var text = m.mission === "science" ? T("esp.away_science", { player: player })
      : m.mission === "revolt" ? T("esp.away_revolt", { city: m.city, player: player })
      : T("esp.away_work", { place: spyPlace(m), player: player });
    var line = el("div", "spy-heading esp-away" + (wrap ? " wrap" : ""));
    line.appendChild(wrap ? document.createTextNode(text) : clipped(null, text));
    return line;
  }

  // The Race tab keeps a short summary and the way in.
  function espionagePanel(race) {
    var spy = race.spy || {};
    var wrap = el("div", "spy-panel esp");
    wrap.appendChild(el("div", "spy-count" + (spy.ready ? " ok" : ""), spyCountText(spy)));
    if (!spy.ready && !(spy.away || []).length) {
      wrap.appendChild(el("div", "muted", T(spy.researched ? "race.spy_build" : "race.spy_needs_tech")));
    }
    (spy.away || []).forEach(function (m) { wrap.appendChild(spyAwayLine(race, m)); });
    var b = el("button", "small primary esp-open", T("esp.open_window"));
    b.onclick = openEspionage;
    wrap.appendChild(b);
    return wrap;
  }

  // Rivals down the left -- each with the victory progress your intel shows, its
  // cities and Bureaus, and your Spies heading there -- the chosen rival's
  // missions on the right.
  function espRivalEntry(race, p, away) {
    var b = el("button", "esp-rival" + (p.uid === spyRival ? " on" : ""));
    b.appendChild(clipped("esp-rname", p.name));
    var bars = el("div", "esp-vics");
    Object.keys(p.victories || {}).forEach(function (k) {
      var known = knowsVictory(race, p, k), v = (p.victories || {})[k] || 0;
      var line = el("div", "esp-vic");
      line.appendChild(el("span", "esp-vname " + (STANDING_ICON[k] || ""))).appendChild(el("i", "ydot"));
      line.setAttribute("data-tip", VICTORY_NAMES[k] || k);
      var bar = el("span", "esp-vbar" + (known ? "" : " unknown"));
      bar.appendChild(el("i")).style.width = (known ? Math.max(0, Math.min(1, v)) * 100 : 100) + "%";
      line.appendChild(bar);
      line.appendChild(el("span", "esp-vpct", known ? pctOf(v) + "%" : "?"));
      if (!known) line.setAttribute("data-tip", (VICTORY_NAMES[k] || k) + stop() + " " + T("esp.vic_hidden", {
        building: (S.rules.buildings[{ science: "observatory", renown: "consulate", frontier: "watchtower" }[k]] || {}).name || "" }));
      bars.appendChild(line);
    });
    b.appendChild(bars);
    var bureaus = {};
    (p.spyTargets || []).forEach(function (t) { if (t.bureau) bureaus[t.city] = 1; });
    var nb = Object.keys(bureaus).length;
    b.appendChild(el("span", "muted esp-rsub", T("esp.cities", { count: p.cities, ies: p.cities === 1 ? "y" : "ies" })
      + (nb ? " \u00b7 " + T(nb === 1 ? "esp.bureaus_one" : "esp.bureaus", { count: nb }) : "")));
    var heading = away.filter(function (m) { return m.to === p.uid; }).length;
    if (heading) b.appendChild(el("span", "spy-heading esp-rsub", T(heading === 1 ? "esp.heading_one" : "esp.heading", { count: heading })));
    b.onclick = function () {
      if (spyRival === p.uid) return;
      spyRival = p.uid;
      renderEspionage();
      var m = document.querySelector("#espBody .esp-missions");
      if (m) m.scrollTop = 0;
    };
    return b;
  }

  function renderEspionage() {
    if (!espionageVisible()) return;
    var race = S && S.race, body = $("espBody");
    if (!race || !race.spy || !race.spy.missions) { closeEspionage(); return; }
    var spy = race.spy, ready = espUnit ? 1 : spy.ready || 0;
    $("espCount").textContent = spyCountText(spy);
    // A sync redraws the window; keep both panes where they were scrolled.
    var oldList = body.querySelector(".esp-list"), oldSide = body.querySelector(".esp-missions");
    var keep = [oldList ? oldList.scrollTop : 0, oldSide ? oldSide.scrollTop : 0];
    body.innerHTML = "";
    var rivals = race.players.filter(function (p) { return !p.you && (p.spyTargets || []).length; });
    // Spies only go where you've been: rivals whose cities you haven't seen wait.
    var unseen = race.players.filter(function (p) { return !p.you && !(p.spyTargets || []).length; }).length;
    var unseenNote = unseen ? el("div", "muted esp-unseen",
      T(unseen === 1 ? "esp.unseen_one" : "esp.unseen", { count: unseen })) : null;
    if (!rivals.length) {
      body.appendChild(el("div", "esp-list"));
      var none = el("div", "esp-missions");
      none.appendChild(el("div", "muted esp-none", T("esp.none_found")));
      body.appendChild(none);
      return;
    }
    if (!rivals.some(function (p) { return p.uid === spyRival; })) spyRival = rivals[0].uid;
    var rival = rivals.filter(function (p) { return p.uid === spyRival; })[0];

    var list = el("div", "esp-list");
    rivals.forEach(function (p) { list.appendChild(espRivalEntry(race, p, spy.away || [])); });
    if (unseenNote) list.appendChild(unseenNote);
    body.appendChild(list);

    var side = el("div", "esp-missions");
    var anyBureau = false;
    function sendBtn(t) {
      var b = el("button", "small", T("esp.send"));
      b.disabled = !ready;
      b.setAttribute("data-tip", ready ? T("esp.send_tip") : T("race.spy_none"));
      b.onclick = function () {
        send({ action: "spy_mission", uid: rival.uid, mission: t.mission, site: t.site, unitId: espUnit });
        espUnit = null;
      };
      return b;
    }
    // The Pentagon: Bureaus can't catch your Spies, so the chip says so.
    var immune = ((S.empire && S.empire.wonders) || []).indexOf("pentagon") >= 0;
    function bureauChip(t) {
      if (!t.bureau) return null;
      anyBureau = true;
      var c = el("span", "esp-bureau" + (immune ? " immune" : ""), T("esp.bureau"));
      c.setAttribute("data-tip", T(immune ? "esp.bureau_pentagon" : "esp.bureau_tip"));
      return c;
    }
    function card(icon, title, desc) {
      var c = el("div", "esp-card");
      var h = el("div", "esp-head");
      if (icon) h.appendChild(el("span", icon + " esp-icon")).appendChild(el("i", "ydot"));
      h.appendChild(el("b", null, title));
      c.appendChild(h);
      c.appendChild(symbols("div", "muted esp-desc", desc));
      side.appendChild(c);
      return c;
    }
    // A city's name with its population (the person icon and number, as in your city list).
    function place(label, t, cls) {
      var w = el("span", "esp-place");
      w.appendChild(clipped("esp-where" + (cls === "esp-sub" ? "" : " muted"), label));
      if (t.pop) {
        var pop = el("span", "city-row-pop");
        pop.appendChild(el("i", "pop-ico"));
        pop.appendChild(document.createTextNode(String(t.pop)));
        pop.setAttribute("data-tip", T("city.pop_tip", { pop: t.pop }));
        w.appendChild(pop);
      }
      return w;
    }
    function row(c, label, t, cls) {
      var r = el("div", "esp-row" + (cls ? " " + cls : ""));
      r.appendChild(place(label, t, cls));
      var chip = bureauChip(t);
      if (chip) r.appendChild(chip);
      if (t.mission) r.appendChild(sendBtn(t));
      c.appendChild(r);
    }
    var targets = rival.spyTargets || [];
    var sci = targets.filter(function (t) { return t.mission === "science"; })[0];
    if (sci) row(card("y-sci", T("esp.science_title"), T("esp.science_desc", { science: S.rules.spySurcharge || 50 })),
                 sci.city, sci);
    var works = targets.filter(function (t) { return t.mission === "work"; });
    if (works.length) {
      // One line per city: its name (and Bureau), then a button per building
      // that holds Works there, so a city full of buildings stays one line.
      var wc = card("y-renown", T("esp.work_title"), T("esp.work_desc"));
      // No free slot for a kind: a Work of it stolen now waits, earning nothing.
      var room = spy.room || {}, full = ["art", "writing"].filter(function (k) { return room[k] === 0; });
      if (full.length) {
        wc.appendChild(el("div", "esp-noroom", T(full.length === 2 ? "esp.no_room_both"
                                                  : full[0] === "art" ? "esp.no_room_art" : "esp.no_room_writing")));
      }
      var cities = [], byCity = {};
      works.forEach(function (t) {
        if (!byCity[t.city]) { byCity[t.city] = []; cities.push(t.city); }
        byCity[t.city].push(t);
      });
      var order = { palace: 0, museum: 1, opera_house: 2, archive: 3 };
      cities.forEach(function (city) {
        var r = el("div", "esp-row");
        r.appendChild(place(city, byCity[city][0]));
        var chip = bureauChip(byCity[city][0]);
        if (chip) r.appendChild(chip);
        byCity[city].sort(function (x, y) {
          return (x.kind in order ? order[x.kind] : 3) - (y.kind in order ? order[y.kind] : 3);
        }).forEach(function (t) {
          var b = sendBtn(t);
          b.textContent = t.kind === "palace" ? T("esp.palace") : (S.rules.buildings[t.kind] || {}).name || t.kind;
          r.appendChild(b);
        });
        wc.appendChild(r);
      });
    }
    var revolts = targets.filter(function (t) { return t.mission === "revolt"; });
    if (revolts.length) {
      var rc = card("y-land", T("esp.revolt_title"),
                    T(S.rules.spyRevoltBuildings ? "esp.revolt_desc" : "esp.revolt_desc_land",
                      { tiles: S.rules.spyRevoltTiles || 5, pct: S.rules.spyRevoltUpkeep || 50,
                        buildings: S.rules.spyRevoltBuildings }));
      revolts.forEach(function (t) { row(rc, t.city, t); });
    }
    (spy.away || []).filter(function (m) { return m.to === rival.uid; })
      .forEach(function (m) { side.appendChild(spyAwayLine(race, m)); });
    if (anyBureau) side.appendChild(el("div", "muted esp-note", T(immune ? "esp.bureau_pentagon" : "esp.bureau_note")));
    body.appendChild(side);
    list.scrollTop = keep[0];
    side.scrollTop = keep[1];
  }

  // Advice on stopping whichever other player is furthest along this victory.
  function blockTip(race, kind, text) {
    var lead = race.players.filter(function (p) { return !p.you; })
      .sort(function (a, b) { return (b.victories[kind] || 0) - (a.victories[kind] || 0); })[0];
    var d = el("div", "block-tip");
    if (!lead || (lead.victories[kind] || 0) < 0.3) {
      d.appendChild(el("span", "muted", T("race.nobody_close")));
      return d;
    }
    d.appendChild(el("b", null, T("race.leader_there", { player: lead.name, percent: pctOf(lead.victories[kind]) }) + " "));
    d.appendChild(el("span", null, text(lead)));
    return d;
  }

  function knowsVictory(race, p, kind) {
    return !!p.you || !!(race.intel && race.intel[kind]);
  }

  function orderedVictoryPlayers(race, kind, field) {
    var rows = race.players.slice();
    if (race.intel && race.intel[kind]) {
      return rows.sort(function (a, b) { return (b[field] || 0) - (a[field] || 0); });
    }
    return rows.sort(function (a, b) {
      if (!!a.you !== !!b.you) return a.you ? -1 : 1;
      return String(a.name || "").localeCompare(String(b.name || ""));
    });
  }

  function hiddenVictoryNote(kind) {
    return T("race.intel_" + kind);
  }

  function renderRivals() {
    var box = $("tab-rivals");
    box.innerHTML = "";
    var race = S.race;
    if (!race) { box.appendChild(el("p", "muted", T("race.no_data"))); return; }
    var TG = race.targets || {}, txt = T;

    var ways = [race.scienceVictory ? txt("race.way_science") : txt("race.way_wonders", { count: race.target })];
    if (TG.renown) ways.push(txt("race.way_renown", { lead: race.renownLead }));
    if (TG.frontier) ways.push(txt(race.provinceFrontier ? "race.way_provinces" : "race.way_frontier",
                                    { tiles: TG.frontier, provinces: race.provinceTarget }));
    var intro = el("div", "card race-intro");
    intro.appendChild(el("h3", null, ways.length > 1 ? txt("race.ways_title", { count: ways.length }) : txt("race.way_title")));
    intro.appendChild(el("div", "muted",
      txt("race.intro", { ways: ways.length > 1 ? ways.slice(0, -1).join(comma()) + txt("race.or").replace(/^([a-z])/, " $1") + (langNow() === "zh" ? "" : " ") + ways[ways.length - 1]
                                                : ways[0] }) + " " +
      (S.pacedLengths ? txt("race.no_last_day")       // 0.55.4+: it runs until someone wins
       : (race.daysLeft > 0 ? txt("race.days_left", { days: race.daysLeft, s: race.daysLeft === 1 ? "" : "s" })
                            : txt("race.last_day")) + " " + txt("race.time_up"))));
    box.appendChild(intro);
    var kinds = (race.scienceVictory ? ["science"] : ["wonders"])
      .concat(TG.renown ? ["renown"] : []).concat(TG.frontier ? ["frontier"] : []);
    box.appendChild(standingsCard(race, kinds));
    var you = race.players.filter(function (p) { return p.you; })[0] || { victories: {} };
    var yourPct = function (k) { return T("race.you_pct", { percent: pctOf(you.victories[k] || 0) }); };

    // Science replaces the Wonder Victory in new games. Wonders remain useful
    // strategy bonuses and are still listed on each player's row elsewhere.
    if (race.scienceVictory) {
      var ss = raceSection(VICTORY_NAMES.science, txt("race.science_desc"), "science", yourPct("science"));
      orderedVictoryPlayers(race, "science", "science_progress")
        .forEach(function (p) {
          if (!knowsVictory(race, p, "science")) return;      // the standings show "?"
          var sci = p.science || {}, note;
          if (sci.complete) note = txt("race.science_complete");
          else if (sci.unlocked && sci.phase) note = txt("race.science_phase", {
            phase: ["", "I", "II", "III"][sci.phase] || sci.phase,
            progress: num(sci.project_progress || 0), cost: num(sci.project_cost || 0)
          });
          else if (sci.unlocked) note = txt("race.science_trial", {
            progress: num(sci.project_progress || 0), cost: num(sci.project_cost || 0),
            unit: X(S.scienceTrial && S.scienceTrial.on ? "science" : "production")
          });
          else note = txt("race.science_research", { percent: pctOf(sci.tech_fraction || 0) });
          ss.body.appendChild(raceRow(p, txt("race.science_count", { percent: pctOf(p.science_progress || 0) }),
                                 p.victories.science, note));
        });
      if (!race.spy && race.intel && race.intel.science) {
        ss.body.appendChild(blockTip(race, "science", function () { return txt("race.block_science"); }));
      }
      box.appendChild(ss);
    } else {
    var ws = raceSection(VICTORY_NAMES.wonders,
      txt("race.wonders_desc", { count: race.target }), "wonders_win", yourPct("wonders"));
    race.players.slice().sort(function (a, b) { return (b.progress || 0) - (a.progress || 0); })
      .forEach(function (p) {
        var w = p.working;
        var row = raceRow(p, txt("race.count_of", { count: (p.wonders || []).length, target: race.target }),
          (p.progress || 0) / race.target,
          w ? txt(w.shelved ? "race.wonder_paused" : "race.wonder_building",
                  { wonder: wonderName(w.id), progress: num(w.progress), cost: num(w.cost) })
            : txt("race.no_wonder"));
        if ((p.wonders || []).length) {
          var chips = el("div", "chips");
          p.wonders.forEach(function (id) {
            var first = race.firsts[id] === p.uid;
            var c = el("span", "chip " + (first ? "first" : "copy"), wonderName(id));
            c.setAttribute("data-tip", first
              ? txt("race.chip_first")
              : txt("race.chip_copy"));
            chips.appendChild(c);
          });
          row.appendChild(chips);
        }
        ws.body.appendChild(row);
      });
    ws.body.appendChild(blockTip(race, "wonders", function (lead) {
      var need = Object.keys(S.rules.wonders).filter(function (w) {
        return (lead.wonders || []).indexOf(w) === -1 && !race.firsts[w];
      }).map(wonderName);
      return txt("race.block_wonders", { percent: Math.round(race.copyPenalty * 100) }) +
        (need.length ? " " + txt("race.not_built_yet", { wonders: need.join(comma()) }) : "");
    }));
    box.appendChild(ws);
    }

    // Renown
    if (TG.renown) {
      var rs = raceSection(VICTORY_NAMES.renown,
        txt(S.works ? "race.renown_desc_049" : "race.renown_desc", { min: TG.renown, lead: race.renownLead }),
        "renown", yourPct("renown"));
      orderedVictoryPlayers(race, "renown", "renown")
        .forEach(function (p) {
          if (!knowsVictory(race, p, "renown")) return;       // the standings show "?"
          var need = p.renown_target || TG.renown;
          var rival = race.players.filter(function (o) { return o.uid !== p.uid && !o.dormant; })
            .sort(function (a, b) { return (b.renown || 0) - (a.renown || 0); })[0];
          var note = need > TG.renown && rival
            ? txt(rival.you ? "race.renown_needs_yours" : "race.renown_needs_theirs",
                  { need: need, lead: race.renownLead, player: rival.name, renown: rival.renown || 0 })
            : txt("race.renown_needs_min", { need: TG.renown });
          rs.body.appendChild(raceRow(p, txt("race.renown_count", { renown: p.renown || 0, need: need }),
                                 p.victories.renown, note));
        });
      if (race.intel && race.intel.renown) {
        rs.body.appendChild(blockTip(race, "renown", function (lead) {
          return txt(S.works ? "race.block_renown_049" : "race.block_renown", { renown: Math.floor((lead.renown || 0) / race.renownLead) });
        }));
      }
      box.appendChild(rs);
    }

    // Frontier
    if (TG.frontier) {
      var fs = raceSection(VICTORY_NAMES.frontier,
        txt(race.territoryFrontier ? "race.frontier_territory_desc" :
            race.pairedProvinces ? "race.frontier_paired_desc" : race.provinceFrontier ? "race.frontier_province_desc" :
            (race.sustainableFrontier ? "race.frontier_sustainable_desc" : "race.frontier_desc"),
            { tiles: TG.frontier, provinces: race.provinceTarget }), "frontier", yourPct("frontier"));
      orderedVictoryPlayers(race, "frontier", race.provinceFrontier ? "frontier_provinces" : "land")
        .forEach(function (p) {
          if (!knowsVictory(race, p, "frontier")) return;     // the standings show "?"
          var reached = race.provinceFrontier
            ? (p.frontier_provinces || 0) >= race.provinceTarget
            : (p.land || 0) >= TG.frontier;
          var frontierNote = race.sustainableFrontier && reached && !p.frontier_ready
            ? txt("race.frontier_unsecured") : null;
          var count = race.provinceFrontier
            ? txt("race.province_count", { count: p.frontier_provinces || 0, provinces: race.provinceTarget })
            : txt("race.land_count", { land: p.land || 0, tiles: TG.frontier });
          fs.body.appendChild(raceRow(p, count,
                                 p.victories.frontier, frontierNote));
        });
      if (race.intel && race.intel.frontier) {
        fs.body.appendChild(blockTip(race, "frontier", function (lead) {
          var carto = S.rules.techs.cartography;
          var haveIt = !carto || (S.empire.techs.researched || []).indexOf("cartography") !== -1;
          return (haveIt ? "" : txt("race.research_outposts", { tech: carto.name }) + " ") +
            txt(race.provinceFrontier ? "race.block_province" : "race.block_frontier");
        }));
      }
      if (race.provinceFrontier && S.status === "active" && S.land) {
        if (race.pairedProvinces && (S.empire.cities || []).length < race.provinceTarget * 2) {
          fs.body.appendChild(el("div", "province-next", txt("race.paired_need_cities", {
            count: race.provinceTarget * 2 - (S.empire.cities || []).length
          })));
        }
        (S.land.provinces || []).forEach(function (p) {
          var pc = el("div", "province-card" + (p.secured ? " secured" : p.disputed ? " disputed" : ""));
          var head = el("div", "province-head");
          head.appendChild(el("b", null, p.name));
          head.appendChild(el("span", "province-state",
            txt(p.secured ? "race.province_established" : p.disputed ? "race.province_disputed" : "race.province_forming")));
          pc.appendChild(head);
          pc.appendChild(el("div", "muted", race.pairedProvinces
            ? txt("race.paired_summary", { land: p.land, tiles: p.landTarget,
                population: p.population, target: p.populationTarget })
            : txt("race.province_summary", {
                land: p.land, tiles: p.landTarget,
                goal: txt("race.province_goal_" + p.goal, { progress: p.goalProgress, target: p.goalTarget })
              })));
          if (race.provinceObjectives && p.goal) {
            pc.appendChild(el("div", "muted", txt("race.paired_objective", {
              goal: txt("race.paired_goal_" + p.goal, { progress: p.goalProgress,
                                                       target: p.goalTarget })
            })));
          }
          var nextKey = race.pairedProvinces
            ? (!p.connected ? "race.paired_next_connect" : !p.landDone ? "race.province_next_land" :
               !p.goalDone ? "race.paired_next_population" :
               race.provinceObjectives && !p.objectiveDone ? "race.paired_next_" + p.goal :
               p.disputed ? "race.province_next_dispute" :
               "race.province_complete")
            : (!p.landDone ? "race.province_next_land" :
               !p.goalDone ? "race.province_next_" + p.goal :
               p.disputed ? "race.province_next_dispute" : "race.province_complete");
          pc.appendChild(el("div", "province-next", txt(nextKey, {
            count: Math.max(0, p.landTarget - p.land),
            progress: p.goalProgress, target: race.pairedProvinces ? p.populationTarget : p.goalTarget
          })));
          fs.body.appendChild(pc);
        });
        if (race.pairedProvinces && (S.land.provinces || []).length < race.provinceTarget &&
            (S.empire.cities || []).length >= race.provinceTarget * 2) {
          fs.body.appendChild(el("div", "province-next", txt("race.paired_unmatched")));
        }
      }
      if (S.status === "active" && S.land && S.land.upkeep) {
        var up = S.land.upkeep;
        var ok = upkeepSafe(up);
        var ub = el("div", "upkeep-box" + (ok ? " ok" : ""));
        ub.appendChild(el("b", null, txt(ok ? "race.land_safe" : "race.land_needs")));
        ub.appendChild(el("div", "muted", upkeepLine(up)));
        fs.body.appendChild(ub);
      }
      if (S.status === "active" && S.land) {
        var lb = el("button", "small" + (landMode ? " primary" : ""),
                    landMode ? txt("race.claim_done") : txt("race.claim_show"));
        lb.style.marginTop = "8px";
        lb.onclick = function () { setLandMode(!landMode); renderRivals(); };
        fs.body.appendChild(lb);
        fs.body.appendChild(el("div", "muted race-now",
          txt("race.next_tile", { cost: S.land.claimCost, take: S.land.takeCost, currency: X(landCurrency()) })));
      }
      box.appendChild(fs);
    }

    if (race.spy) {
      var sp = race.spy, ready = sp.ready || 0;
      var spSum = ready ? T(ready === 1 ? "race.spy_ready" : "race.spy_ready_plural", { count: ready })
                        : sp.onTheWay ? T("race.spy_on_way", { count: sp.onTheWay }) : T("race.spy_none");
      var es = raceSection(T("race.spy_title"), null, "spy", spSum);
      es.body.appendChild(sp.missions ? espionagePanel(race) : spyPanel(race));
      box.appendChild(es);
    }

    // Wonders: a line each (who has it), the trait in its tooltip.
    var wids = Object.keys(S.rules.wonders);
    var built = wids.filter(function (id) { return race.firsts[id]; }).length;
    var wsec = raceSection(txt("race.firsts_title"), null, "wonders",
                           T("race.wonders_built", { built: built, total: wids.length }));
    var list = el("div", "wonder-list");
    wids.forEach(function (id) {
      var spec = S.rules.wonders[id];
      var line = el("div", "wonder-line");
      line.appendChild(el("span", "wonder-line-name", spec.name));
      var firstUid = race.firsts[id];
      var first = firstUid && race.players.filter(function (p) { return p.uid === firstUid; })[0];
      var who = el("span", first ? "wonder-line-who" : "wonder-line-who muted",
                   first ? (first.you ? T("race.you") : first.name) : T("race.not_built"));
      if (first) who.style.color = colorForUid(first.uid) || "";
      line.appendChild(who);
      var others = race.players.filter(function (p) {
        return p.uid !== firstUid && (p.wonders || []).indexOf(id) !== -1;
      }).map(function (p) { return p.name; });
      line.setAttribute("data-tip", X(race.uniqueWonders ? "Exclusive trait: {what}" : "Trait: {what}", { what: spec.desc }) +
        (!race.uniqueWonders && others.length ? " " + X("Also built by {players}.", { players: others.join(comma()) }) : ""));
      list.appendChild(line);
    });
    wsec.body.appendChild(list);
    box.appendChild(wsec);
  }

  function renderLog() {
    var box = $("tab-log");
    box.innerHTML = "";
    var entries = (S.log || []).slice().reverse();
    if (!entries.length) { box.appendChild(el("p", "muted", X("Nothing has happened yet."))); return; }
    entries.forEach(function (e) {
      var d = new Date(e.t * 1000);
      box.appendChild(el("div", "log-line",
        d.getHours() + ":" + String(d.getMinutes()).padStart(2, "0") + "  " + e.m));
    });
  }

  // A tile action: what it does on the left, its cost or effect on the right,
  // so long labels don't wrap into a tall block.
  function actButton(label, detail, primary) {
    var b = el("button", "small tile-act" + (primary ? " primary" : ""));
    b.appendChild(el("span", "act-label", label));
    if (detail && typeof detail === "object") {      // what the tile gains (state.builder_gain), a loss with its minus
      var sum = el("span", "act-detail act-gets"), words = [];
      [["food", "food"], ["prod", "production"], ["gold", "gold"], ["science", "science"], ["culture", "culture"], ["renown", "renown"]].sort(function (a, b) { return (detail[a[0]] < 0) - (detail[b[0]] < 0); }).forEach(function (p) {
        var n = detail[p[0]];
        if (!n) return;
        var one = el("span", YIELD_WORDS[p[1]]), said = (n > 0 ? "+" : "\u2212") + Math.abs(n);
        one.appendChild(el("i", "ydot"));
        one.appendChild(el("b", null, said));
        sum.appendChild(one); words.push(said + " " + X(p[1]));
      });
      sum.setAttribute("aria-label", words.join(", "));
      if (words.length) b.appendChild(sum);
      return b;
    }
    var cost = yieldWords().cost.exec(detail || "");
    if (cost) {                       // "40 gold" as the coin and 40
      var pay = el("span", "act-detail act-cost " + yieldWords().kind(cost[2]));
      pay.setAttribute("aria-label", detail);
      pay.appendChild(el("i", "ydot"));
      pay.appendChild(el("b", null, cost[1]));
      b.appendChild(pay);
    } else if (/^\+\d/.test(detail || "")) {   // "+1 food, +1 gold": icons and numbers
      var gets = el("span", "act-detail act-gets");
      gets.setAttribute("aria-label", detail);
      detail.replace(yieldWords().gain, function (m, n, kind) {
        var g = el("span", yieldWords().kind(kind));
        g.appendChild(el("i", "ydot"));
        g.appendChild(el("b", null, "+" + n));
        gets.appendChild(g);
      });
      b.appendChild(gets.firstChild ? gets : el("span", "act-detail", detail));
    } else if (detail) b.appendChild(el("span", "act-detail", langNow() === "en" ? detail.replace(/ production\b/g, " prod") : detail));
    return b;
  }

  // Your units on a tile, in a fixed order so clicking steps through them.
  function myUnitsAt(q, r) {
    return ((S.empire && S.empire.units) || []).filter(function (u) { return u.q === q && u.r === r; })
      .sort(function (a, b) { return a.id < b.id ? -1 : 1; });
  }

  // When a tile holds more than one thing of yours (units, or a unit on a
  // city), a row of chips to pick any of them directly.
  function appendStackChips(box, tkey) {
    if (!S.empire || S.status !== "active") return;
    var q = selected.q, r = selected.r, here = myUnitsAt(q, r);
    var city = (S.empire.cities || []).filter(function (c) { return c.q === q && c.r === r; })[0];
    if (here.length + (city ? 1 : 0) < 2) return;
    var row = el("div", "stack-chips");
    row.setAttribute("data-tip", T("tile.stack_tip"));
    here.forEach(function (u) {
      var b = el("button", "chip" + (u.id === selectedUnit ? " on" : ""), S.rules.units[u.type].name);
      b.onclick = function () { selectedUnit = u.id; renderTileInfo(); renderHint(); draw(); };
      row.appendChild(b);
    });
    if (city) {
      var cb = el("button", "chip" + (!selectedUnit || here.every(function (u) { return u.id !== selectedUnit; }) ? " on" : ""),
                  city.name);
      cb.onclick = function () { selectedUnit = null; renderTileInfo(); renderHint(); draw(); openCityBuild(city.id); };
      row.appendChild(cb);
    }
    box.appendChild(row);
  }

  // A unit you're happy to leave where it is stops asking.
  function appendStay(box, u) {
    if (S.lesson || !unitWaits(u)) return;
    var stay = el("button", "small stay-act", T("next.stay"));
    stay.onclick = function () { setStay(u); selectedUnit = null; renderHint(); renderTileInfo(); draw(); };
    box.appendChild(stay);
  }

  // "2 charges left" beside the unit's symbol (the number alone where it's tight); null for units without any.
  var CHARGE_WORDS = { builder: "builder.charges", warrior: "envoy.charges", sentry: "pillage.charges" };
  function chargesLeft(u) {
    var n = u.charges, key = CHARGE_WORDS[u.type];
    if (!key || !n || (u.type === "sentry" && !repairsCost())) return null;
    var d = el("span", "unit-left");
    d.innerHTML = '<svg viewBox="0 0 48 48" fill-rule="evenodd" aria-hidden="true">' + (UNIT_SIGNS[u.type] || []).map(function (p) { return '<path d="' + p + '"/>'; }).join("") + "</svg>";
    d.appendChild(el("b", null, String(n)));
    var said = T(key, { charges: n, s: n === 1 ? "" : "s" }).replace(/[.\u3002]$/, "");
    d.appendChild(el("span", "said", said)); d.setAttribute("aria-label", said); d.setAttribute("data-tip", said);
    return d;
  }
  function appendUnitTileAction(box) {
    if (!(selectedUnit && S.empire)) return;
    var u = (S.empire.units || []).filter(function (x) { return x.id === selectedUnit; })[0];
    if (!u) return;
    var uname = S.rules.units[u.type].name;
    var here = u.q === selected.q && u.r === selected.r;
    if (here) box.left = chargesLeft(u);
    var act;
    if (here && u.type === "settler") {
      act = el("button", "small primary", X("Found city here"));
      act.onclick = function () { send({ action: "found_city", q: selected.q, r: selected.r }); };
    } else if (here && u.type === "builder") {
      // What the Builder can do here as buttons; what it can't, as one short
      // line (the reasons are usually the same, e.g. "already has a Camp").
      var opts = (((S.unitInfo || {})[u.id] || {}).options) || [];
      var can = opts.filter(function (o) { return o.ok; });
      if (!opts.length) box.appendChild(el("div", "muted tile-why", T("builder.nothing_here")));
      can.forEach(function (o) {
        var b = o.do === "repair"
          ? actButton(T("builder.do_repair"), T(o.free === false ? "builder.repair_detail_charge" : "builder.repair_detail"), true)
          : o.do === "upgrade"
          ? actButton(T("builder.upgrade_label", { improvement: o.to }), o.gain, true)
          : o.do === "chop"
          ? actButton(T("builder.chop_label"), T("builder.prod_detail", { production: num(o.amount) }), true)
          : o.do === "help"
          ? actButton(T("builder.help_label", { wonder: o.wonder }), T("builder.prod_detail", { production: num(o.amount) }), true)
          : actButton(T("builder.improve_label", { improvement: S.rules.improvements[o.do].name }),
                      (o.gain && Object.keys(o.gain).length ? o.gain : o.desc || S.rules.improvements[o.do].desc) || "", true);
        if (o.do === "chop" && o.city) b.setAttribute("data-tip", T("builder.chop_tip", { production: num(o.amount), city: o.city }));
        b.onclick = function () { send({ action: "use_builder", unitId: u.id, do: o.do }); };
        box.appendChild(b);
      });
      var whys = [];
      // The card's name line already says what's built here.
      var built = (S.map.tiles[u.q + "," + u.r] || {}).improvement;
      opts.forEach(function (o) { if (!o.ok && o.why && !(built && S.rules.improvements[o.do]) && whys.indexOf(o.why) === -1) whys.push(o.why); });
      if (whys.length) box.appendChild(el("div", "muted tile-why", whys.join(" ")));
    } else if (here && u.type === "sentry" && repairsCost()) {
      // 0.47+: a Warrior on a rival's tile can pillage it.
      var wopts = (((S.unitInfo || {})[u.id] || {}).options) || [];
      wopts.forEach(function (o) {
        if (o.ok) {
          var pb = actButton(T("pillage.button"), T("pillage.button_detail", { gold: o.gold }), true);
          pb.onclick = function () { send({ action: "pillage", unitId: u.id }); };
          box.appendChild(pb);
        } else if (o.why) {
          box.appendChild(el("div", "muted tile-why", o.why));
        }
      });
    } else if (here && u.type === "outpost") {
      act = el("button", "small primary", X("Plant outpost here"));
      act.setAttribute("data-tip", T("tile.outpost_tip"));
      act.onclick = function () { send({ action: "plant_outpost", unitId: u.id }); };
    } else if (here && u.type === "warrior" && (((S.unitInfo || {})[u.id] || {}).mission || {}).extra && S.unitInfo[u.id].mission.ok) {
      // Italy's Polymath: what the mission brings as well.
      var extra = S.unitInfo[u.id].mission.extra;
      ["renown", "science", "prod"].forEach(function (k) {
        var pb = actButton(T("kit.mission_" + k, { amount: extra[k] }), null, k === "renown");
        pb.onclick = function () { send({ action: "cultural_mission", unitId: u.id, extra: k }); };
        box.appendChild(pb);
      });
    } else if (here && u.type === "warrior") {
      var mission = (((S.unitInfo || {})[u.id] || {}).mission) || {};
      act = el("button", "small" + (mission.ok ? " primary" : ""),
               mission.ok ? T("envoy.button", { renown: mission.renown }) : X("Cultural Mission"));
      act.disabled = !mission.ok;
      if (!mission.ok) act.setAttribute("data-tip", mission.why || T("envoy.needs_city"));
      act.onclick = function () { send({ action: "cultural_mission", unitId: u.id }); };
    } else if (here && S.rules.units[u.type].role === "explore") {
      act = el("button", "small" + (u.auto ? "" : " primary"), X(u.auto ? "Stop exploring" : "Explore on its own"));
      act.onclick = function () { send({ action: "auto_explore", unitId: u.id, on: !u.auto }); };
    }
    var own = here && ((S.unitInfo || {})[u.id] || {}).own;
    if (own && own.ok) {
      var words = { trade_house: "open_house", paint: "paint", teach: "teach", wall: "wall", haiku: "haiku", film: "film" }[own["do"]];
      var ob = actButton(T("kit." + words), T("kit." + words + "_gives", { city: own.city, prod: own.prod, gold: own.gold, science: own.science, culture: own.culture, place: own.place }), true);
      ob.onclick = function () { send({ action: "kit", "do": "unit", unitId: u.id }); };
      box.appendChild(ob);
    }
    if (act) { act.classList.add("tile-act"); box.appendChild(act); }
    if (own && !own.ok && own.why) box.appendChild(el("div", "muted tile-why", own.why));
    if (here) appendStay(box, u);
    if (here && !sentOne && !box.querySelector(".tile-why,.tile-note,.risk-line")) box.appendChild(el("div", "muted tile-note", T("move.how", { unit: S.rules.units[u.type].name })));
  }

  // What you last saw of a rival here, for a tile that's out of sight now.
  function seenLines(key, cls) {
    var out = [], seen = S.seen || {};
    var city = seen.cities && seen.cities[key], land = seen.land && seen.land[key];
    if (city) {
      out.push(el("div", cls, T("fog.seen_city", { city: city.name || "A city", pop: city.pop, day: city.day })));
    }
    if (land) {
      var who = (S.rivals || []).filter(function (p) { return p.uid === land[0]; })[0];
      var line = el("div", cls, T("fog.seen_land", { player: who ? who.name : "A rival", day: land[1] }));
      line.style.color = colorForUid(land[0]);
      out.push(line);
    }
    return out;
  }

  // What you picked on the map, beside the corner map: one line for everything, until
  // you open it with the arrow. Whether you like it open is remembered.
  var cardOpen = false;
  try { cardOpen = localStorage.getItem("re_tile_open") === "1"; } catch (e) {}

  function renderTileInfo(narrow) {
    var box = $("tileInfo"), full = el("div", "tile-full");
    var kind = selected && S.map && S.map.tiles[selected.q + "," + selected.r] ? tileBody(full) : null;
    box.className = "tile-info" + (kind ? " visible" : "");
    box.innerHTML = "";
    renderNext();
    $("nextMore").classList.remove("off");
    if (!kind) return;
    // Room: from the corner map to the side panel or the next-step button; above the
    // corner map in a window too narrow for both.
    var wrap = $("mapWrap"), dock = $("mapDock"), next = $("nextBtn"), W = wrap.clientWidth,
        end = panelOpen ? $("panel").offsetLeft - 8 : next.offsetWidth ? next.offsetLeft - 10 : W - 10,
        left = dock.offsetLeft + dock.offsetWidth + 8, up = end - left < 300;
    $("nextMore").classList.toggle("off", up && !panelOpen);
    if (up) { left = 10; end = panelOpen ? end : W - 10; }
    box.style.left = left + "px";
    box.style.bottom = (up ? dock.offsetHeight + 18 : 10) + "px";
    box.style.maxWidth = Math.max(200, end - left) + "px";
    // Side panel closed: the box lies along the free row, wide and low.
    var bar = narrow !== true && !panelOpen && !up && end - left >= 520 && full.querySelector(".tile-head") && !full.querySelector(".spy-idle,.spy-heading") ? Math.min(960, end - left) : 0;
    box.style.width = "";
    // Only a choice opens it by itself: a Spy's mission, more than two actions.
    var acts = [].slice.call(full.children).filter(function (n) { return n.tagName === "BUTTON"; });
    var must = !full.querySelector(".tile-head") || acts.filter(function (n) { return !n.classList.contains("stay-act"); }).length > 2 || !!full.querySelector(".spy-idle,.spy-heading");
    var arrow = el("button", "tile-fold");
    arrow.innerHTML = '<svg viewBox="0 0 12 12"><path d="M2.5 7.5 6 4l3.5 3.5"/></svg>';
    function flip() {
      cardOpen = !cardOpen;
      try { localStorage.setItem("re_tile_open", cardOpen ? "1" : "0"); } catch (e) {}
      renderTileInfo();
    }
    arrow.onclick = flip;
    function whole(fixed) {
      box.innerHTML = "";
      box.className = "tile-info visible open" + (kind === "site" ? " site" : "");
      var row = el("div", "tile-acts"), left = full.left || null;
      if (left) full.appendChild(left);
      if (acts.length) {
        // The main ones first; two or more share an even grid.
        acts.sort(function (a, b) { return b.classList.contains("primary") - a.classList.contains("primary"); });
        acts.forEach(function (b) { row.appendChild(b); });
        if (acts.length > 1) row.className += " grid";
        if (acts.length > 2) full.classList.add("wide");
        full.appendChild(row);
      }
      arrow.setAttribute("aria-label", T("tile.less"));
      if (!fixed && full.querySelector(".tile-head")) full.querySelector(".tile-head").appendChild(arrow);
      box.appendChild(full);
      var rows = full.querySelector(".tile-rows");
      if (bar) {
        var info = el("div", "tile-info-side"), picks = full.querySelector(".stack-chips");
        [].slice.call(full.children).forEach(function (n) { if (n !== row && n !== rows && n !== picks && n !== left) info.appendChild(n); });
        [info, rows, picks, left, acts.length ? row : null, fixed ? null : arrow].forEach(function (n) { if (n) full.appendChild(n); });
        box.className += " across"; box.style.width = bar + "px";
        // What it makes stays where the closed bar has it; where that comes from is one
        // quiet line under it.
        if (rows) {
          var from = el("div", "tile-from");
          [].slice.call(rows.children).forEach(function (n) { if (n.classList.contains("sum") || rows.children.length < 2) return;
            [].forEach.call(n.querySelectorAll("b"), function (b) { b.textContent = b.textContent.replace("+", ""); });
            from.appendChild(n);
          });
          if (from.firstChild) rows.appendChild(from);
        }
        // One short note goes beside the name, so the words stay two lines.
        var notes = info.querySelectorAll(".tile-why,.tile-note"), named = info.querySelector(".tile-words h3");
        if (notes.length === 1 && named) {
          var top = el("div", "tile-top");
          named.parentNode.insertBefore(top, named);
          top.appendChild(named); top.appendChild(notes[0]);
        }
        // One line of buttons; two only if the words would be squeezed.
        var lines = function (n, count) { if (n) n.style.gridTemplateColumns = "repeat(" + Math.ceil(n.children.length / count) + ",auto)"; };
        lines(row, 1);
        if (left && info.offsetWidth < 230) left.classList.add("few");      // the number alone
        if (info.offsetWidth < 230) lines(row, 2);
        if (info.offsetWidth < 230 && rows) rows.classList.add("fold");
        if (info.offsetWidth < 170 && rows) { rows.classList.remove("fold"); info.appendChild(rows); }
        if (info.offsetWidth < 170) { renderTileInfo(true); return; }
        // The second line stays one line: who works it goes first (the map shows that), then the rest.
        var sub2 = info.querySelector(".tile-sub"), last = sub2 && sub2.lastChild;
        while (last && last.nodeType === 3 && sub2.offsetHeight > 20) {
          var said = last.data.split(" \u00b7 "), around = T("tile.worked_by").split("{city}"), works = said.map(function (x) { return x.indexOf(around[0]) === 0 && x.slice(-(around[1] || "").length || x.length).indexOf(around[1] || "") === 0; }).indexOf(true);
          if (said.length < 2) break;
          said.splice(works > 0 ? works : said.length - 1, 1);
          last.data = said.join(" \u00b7 ");
        }
        return;
      }
      if (acts.length < 2) return;
      // Side by side; if one doesn't fit, what each gives goes under its name. One still too
      // long for half the width gets a line of its own, as does one left over.
      var tight = function (b) { return b.scrollWidth > b.clientWidth + 1; };
      if (acts.some(tight)) row.classList.add("stack");
      acts.forEach(function (b) { if (tight(b)) b.classList.add("whole"); });
      var half = acts.filter(function (b) { return !b.classList.contains("whole"); });
      if (half.length % 2) half[half.length - 1].classList.add("whole");
    }
    if (must || cardOpen) { whole(must); return; }

    var line = el("div", "tile-line"), head = full.querySelector(".tile-head"), pic = head.querySelector("img"), words = el("div", "tile-words");
    if (pic) { var p = el("span", "tile-pic"); p.appendChild(pic.cloneNode()); line.appendChild(p); }
    words.appendChild(head.querySelector("h3").cloneNode(true));
    // A warning, or why you can't, takes the second line's place.
    var note = full.querySelector(".risk-line,.tile-note,.tile-why"), usual = full.short || head.querySelector(".tile-sub");
    var sub = note ? el("div", "tile-sub" + (note.classList.contains("risk-line") ? " risk" : ""), note.textContent) : usual;
    if (sub) words.appendChild(typeof sub === "string" ? symbols("div", "tile-sub", sub) : sub.cloneNode(true));
    words.onclick = flip;
    line.appendChild(words);
    var pays = full.pays ? full.pays.cloneNode(true) : null;
    if (pays) line.appendChild(pays);
    var chips = full.querySelector(".stack-chips");      // which of the things standing here
    if (chips) line.appendChild(chips);
    if (full.left) line.appendChild(full.left);
    // Fortify is on nearly every tile of yours, so it waits in the opened card.
    var shown = acts.filter(function (b) { return !b.hasAttribute("data-later"); });
    shown.forEach(function (b) { line.appendChild(b); });
    arrow.setAttribute("aria-label", T("tile.more"));
    line.appendChild(arrow);
    box.appendChild(line);
    if (bar) { box.className += " across"; box.style.width = bar + "px"; }
    var h = words.querySelector("h3"), small = words.querySelector(".tile-sub");
    function cut() { return h.scrollWidth > h.clientWidth + 1 || line.scrollWidth > line.clientWidth + 1; }
    function clipped() { return small && small.scrollWidth > small.clientWidth + 1; }
    // No room: what it pays goes first, then the lesser buttons. The arrow has them all.
    if (full.left && (cut() || (note && clipped()))) full.left.classList.add("few");
    if (pays && (cut() || (note && clipped()))) pays.remove();
    if (cut()) shown.forEach(function (b) { if (!b.classList.contains("primary")) b.remove(); });
    if (chips && cut()) { full.insertBefore(chips, full.children[1] || null); whole(true); return; }
    // A second line that doesn't fit says less (the city's name goes first), never half a word.
    if (note && clipped()) {
      small.remove(); small = null;
      arrow.classList.add("has-note");
      if (usual) { small = typeof usual === "string" ? el("div", "tile-sub", usual) : usual.cloneNode(true); words.appendChild(small); }
    }
    if (clipped()) {
      if (small.querySelector(".tile-owner")) while (small.childNodes.length > 1) small.lastChild.remove();
      else small.textContent = small.textContent.split(" \u00b7 ")[0];
    }
    if (clipped()) small.remove();
  }

  // Everything there is to say about the picked tile; "site" for a building or wonder.
  function tileBody(box) {
    var t = S.map.tiles[selected.q + "," + selected.r];
    var fog = fogMaps(), tkey = selected.q + "," + selected.r;
    if (S.empire && !fog.known[tkey]) {
      var fh = el("div", "tile-head"), fw = el("div", "tile-words");
      fw.appendChild(el("h3", null, T("fog.unexplored")));
      fw.appendChild(el("div", "tile-sub", T("fog.unexplored_tip")));
      fh.appendChild(fw); box.appendChild(fh);
      appendUnitTileAction(box);
      return "land";
    }
    if (S.empire && !fog.visible[tkey]) {
      tileHead(box, t, tkey, null, null, true);
      seenLines(tkey, "muted").forEach(function (n) { box.appendChild(n); });
      var remembered = Object.assign({}, t, { improvement: null, chopped: false });
      yieldRows(box, remembered, tileSummary(remembered));
      citySpotLine(box, tkey);
      naturalWonderLines(t, { about: true, near: !box.nearShown }).forEach(function (n) { box.appendChild(n); });
      appendUnitTileAction(box);
      return "land";
    }
    var site = siteHere(box, t, tkey);
    if (!site) tileHead(box, t, tkey);
    appendStackChips(box, tkey);
    if (spyPanelHere(box, tkey)) return site ? "site" : "land";
    if (!site) yieldRows(box, t, tileSummary(t));     // names the improvement among its sources
    if (t.chopped) {
      box.appendChild(el("div", "muted", T("tile.chopped")));
    }
    volcanoLines(t, tkey, "muted").forEach(function (n) { box.appendChild(n); });
    naturalWonderLines(t, { about: true, near: !box.nearShown }).forEach(function (n) { box.appendChild(n); });
    if ((S.villages || []).indexOf(tkey) !== -1) box.appendChild(el("div", "village-line", T("village.tile")));
    tileNotes(box, t, tkey);
    citySpotLine(box, tkey);
    appendWorkAction(box, tkey);

    var picks = sitePicks();
    if (picks && picks.indexOf(tkey) !== -1 && pickSite.preview) {
      box.appendChild(el("div", "muted", T("tile.site_preview", { item: pickSite.name })));
    } else if (picks && picks.indexOf(tkey) !== -1) {
      var pb = el("button", "small primary tile-act", X("Build the {item} here", { item: pickSite.name }));
      pb.onclick = function () {
        send({ action: "queue", cityId: pickSite.cityId, kind: pickSite.kind, id: pickSite.id, site: tkey });
        stopPlacing();
      };
      box.appendChild(pb);
    }
    if (S.empire && (S.empire.fortified || []).indexOf(tkey) !== -1) {
      box.appendChild(el("div", "muted", T(repairsCost() ? "tile.fortified_047" : "tile.fortified")));
    } else if (S.land && S.status === "active" && (S.land.fortifiable || []).indexOf(tkey) !== -1) {
      var gold = S.empire.resources.gold || 0;
      var fb = actButton(T("tile.fortify_label"), T("tile.cost", { cost: num(S.land.fortifyCost), currency: X("gold") }), false);
      fb.setAttribute("data-later", "");
      fb.disabled = gold < S.land.fortifyCost;
      fb.setAttribute("data-tip", T(repairsCost() ? "tile.fortify_tip_047" : "tile.fortify_tip"));
      fb.onclick = function () { send({ action: "fortify_tile", q: selected.q, r: selected.r }); };
      box.appendChild(fb);
    }

    var land = S.land && S.status === "active" ? S.land.tiles[selected.q + "," + selected.r] : null;
    if (land && land.ok) {
      var culture = S.empire.resources.culture || 0, gold = S.empire.resources.gold || 0;
      var rate = S.rules.landGoldPerCulture || 0;
      var cb = actButton(T(land.take ? "tile.take_label" : "tile.claim_label"),
                         T("tile.cost", { cost: land.cost, currency: X(landCurrency()) }), true);
      cb.disabled = landBudget() < land.cost;
      cb.onclick = function () { send({ action: "claim_tile", q: selected.q, r: selected.r }); };
      box.appendChild(cb);
      var note = "";
      if (goldLand()) {
        if (gold < land.cost) note = T("tile.gold_have", { gold: num(gold) });
      } else if (landBudget() < land.cost) {
        note = rate ? T("tile.budget_have", { culture: num(culture), gold: num(gold), rate: rate })
                    : T("tile.culture_have", { culture: num(culture) });
      } else if (culture < land.cost) {
        note = T("tile.uses_gold", { culture: num(culture), gold: num(Math.ceil((land.cost - culture) * rate)) });
      }
      if (land.take) note = T("tile.take_note") + (note ? " " + note : "");
      if (note) box.appendChild(el("div", "muted tile-note", note));
    }

    var before = box.children.length;
    appendUnitTileAction(box);
    // Why you can't buy it: only while buying land, and not over something a unit can do here.
    if (land && !land.ok && land.why && landMode && box.children.length === before) box.appendChild(el("div", "muted tile-why", land.why));
    return site ? "site" : "land";
  }

  // 0.56+: a selected Spy standing here gets the panel to itself -- where it is
  // headed (or that it is free) and the way into the Espionage window.
  function spyPanelHere(box, tkey) {
    if (!(selectedUnit && S.empire && espionageOn())) return false;
    var u = (S.empire.units || []).filter(function (x) { return x.id === selectedUnit; })[0];
    if (!u || u.type !== "spy" || u.q + "," + u.r !== tkey) return false;
    var m = ((S.race.spy || {}).away || []).filter(function (a) { return a.unit === u.id; })[0];
    if (m) box.appendChild(spyAwayLine(S.race, m, true));
    // No rival city seen yet, so no mission to choose: it can go and look for one.
    var look = !m && !((S.race || {}).players || []).some(function (p) { return !p.you && (p.spyTargets || []).length; });
    if (!m) box.appendChild(el("div", "muted spy-idle", T(look ? "esp.unfound" : "esp.idle")));
    var b = el("button", "small primary tile-act", look ? X(u.auto ? "Stop exploring" : "Explore on its own") : T(m ? "esp.change" : "esp.open"));
    b.onclick = look ? function () { send({ action: "auto_explore", unitId: u.id, on: !u.auto }); } : function () { openEspionage(m ? u.id : null); };
    box.appendChild(b);
    if (!m) appendStay(box, u);
    return true;
  }

  function workCityInfo() {
    return ((S && S.cityInfo) || []).filter(function (i) { return i.id === workCity; })[0] || null;
  }

  function myCityAt(key) {
    return ((S.empire && S.empire.cities) || []).filter(function (c) {
      return c.q + "," + c.r === key;
    })[0] || null;
  }

  // Choosing a tile for this item of this city right now (or, `preview`, only
  // showing where it could go).
  function isPlacing(cityId, it, preview) {
    return !!(pickSite && pickSite.cityId === cityId && pickSite.kind === it.kind &&
              pickSite.id === it.id && !!pickSite.preview === !!preview);
  }
  function stopPlacing() {
    pickSite = null;
    renderHint(); renderTileInfo(); renderCities(); draw();
  }

  // The banner over the map while you choose a tile: what for, the item's own
  // picture, and the way out.
  function renderPlaceBanner(text) {
    var banner = $("placeBanner");
    if (!banner) return;
    banner.hidden = !pickSite;
    if (!pickSite) return;
    $("placeText").textContent = text;
    $("placeCancel").textContent = pickSite.preview ? T("place.done") : T("place.cancel");
    var icon = $("placeIcon"), pic = modelPic(pickSite.id);
    icon.innerHTML = "";
    icon.className = pic ? "" : "none";
    if (pic) icon.appendChild(pic);
  }

  function setWorkCity(id) {
    workCity = id;
    if (id) { selectedUnit = null; pickSite = null; if (landMode) setLandMode(false); }
    else if (hotHead) setHot(null);
    renderTileInfo(); renderHint(); draw();
  }

  // The open city's tiles: the same as clicking the head on the map.
  function appendWorkAction(box, key) {
    var kind = S.status === "active" && headKinds()[key];
    if (!kind) return;
    var b = el("button", "small tile-act", T(kind === "locked" ? "city.work_release" : kind === "on" ? "city.work_keep" : "city.work_here"));
    b.onclick = function () { clickHead(key); };
    box.appendChild(b);
  }

  function setYieldView(on) {
    yieldView = on;
    try { localStorage.setItem("re.yieldView", on ? "1" : "0"); } catch (e) {}
    renderHint();
    draw();
  }

  // The yields view's hint, unless something else is using the hint line.
  function yieldHint(readable) {
    if (workCity || pickSite || landMode || selectedUnit) return;
    var h = $("hintText");
    if (h) { h.hidden = !!readable; h.textContent = readable ? "" : T("hint.yields_zoom"); }
  }

  var mapLearned = false;
  try { mapLearned = localStorage.getItem("re_moved") === "1"; } catch (e) {}
  function learnMap() {
    if (mapLearned) return;
    mapLearned = true;
    try { localStorage.setItem("re_moved", "1"); } catch (e) {}
    renderHint();
  }

  function renderHint() {
    renderNext();
    var h = $("hintText"), say = "";
    if (!pickSite) renderPlaceBanner("");
    var lb = $("landBtn");
    if (lb) lb.hidden = !(S && S.land && S.status === "active");
    var yb = $("yieldsBtn");
    if (yb) {
      yb.className = "small " + (yieldView ? "primary" : "ghost");
      yb.textContent = T("map.yields_button");
      yb.setAttribute("data-tip", T("tip.yields"));
    }
    var ub = $("undoBtn");
    if (ub) {
      ub.hidden = !(S && S.undoMove && S.status === "active");
      if (S && S.undoMove) ub.setAttribute("data-tip", T("undo.tip", { unit: S.undoMove }));
    }
    var cancel = $("pickCancel");
    if (workCity && (selectedUnit || !workCityInfo())) workCity = null;
    if (cancel) cancel.hidden = true;          // the banner over the map has the way out now
    if (workCity) {
      say = T("hint.work_heads");
    } else if (pickSite) {
      var n = (sitePicks() || []).length, near = bestPicks()[0];
      var nearW = near && S.map.tiles[near].near_wonder, wild = nearW && besideWonder(S.map.tiles[near], pickSite.id);
      renderPlaceBanner(near && !wild && !pickSite.preview ? T("place.choose_best", { item: pickSite.name })
        : near && !pickSite.preview
        ? T("place.choose_wonder", { item: pickSite.name, wonder: S.rules.naturalWonders[S.map.tiles[near].near_wonder].name })
        : n
        ? T(pickSite.preview ? "place.preview" : "place.choose", { item: pickSite.name })
        : T("hint.no_site", { requirement: ((((S.rules[pickSite.kind + "s"] || {})[pickSite.id]) || {}).placement_desc || "") }));
    } else if (landMode) {
      say = T("hint.claim");
    } else if (selectedUnit) {
      say = T("hint.unit_selected");
    } else if (!mapLearned) {
      say = T(S.empire && (S.empire.units || []).length ? "hint.units" : "hint.default");
    }
    // Only while something is going on, or until you've first moved the map.
    if (h) { h.textContent = say; h.hidden = !say; }
  }

  // Where the bonus on improved tiles comes from, for its row in the tile readout.
  function improvementBonusName() {
    var names = [];
    var done = ((S.empire && S.empire.techs) || {}).researched || [];
    if (done.indexOf("animal_husbandry") !== -1) names.push(S.rules.techs.animal_husbandry.name);
    if (((S.empire && S.empire.natural_wonders) || []).indexOf("crystal_caverns") !== -1 && !S.rules.wonderLand)
      names.push(S.rules.naturalWonders.crystal_caverns.name);
    return names.join(" + ") || T("tile.improvement_bonus");
  }

  // -- volcanoes (0.42+ games) ----------------------------------------
  // The page gets the scorched tiles every time (eruptions and repairs change
  // them); the volcanoes and their soil come with the map.
  function scorchedAt(t) {
    return !!(S && S.scorched && S.scorched[t.q + "," + t.r]);
  }
  // Pillaged by a rival's Warrior (0.47+): tile key -> who did it.
  function pillagedAt(t) {
    return !!(S && S.pillaged && (t.q + "," + t.r) in S.pillaged);
  }
  // Scorched or pillaged: the tile pays nothing until a Builder repairs it.
  function ruinedAt(t) {
    return scorchedAt(t) || pillagedAt(t);
  }
  // 0.47+ games: repairs use a Builder charge.
  function repairsCost() {
    return !!(S && S.rules && S.rules.pillageGold);
  }
  // Repaired ground around a volcano is fertile, and pays more than before.
  function fertileAt(t) {
    return ((S && S.fertile) || []).indexOf(t.q + "," + t.r) !== -1;
  }
  function soilYield(t) {
    return (fertileAt(t) ? S.rules.volcanoFertile : S.rules.volcanoSoil) || {};
  }
  // The ash ring two tiles out (0.48+): half yield on an eruption's day, then +food.
  function ashfallAt(t) {
    return !!(t.ash_ring && S && S.ashfall && S.ashfall.indexOf(t.q + "," + t.r) !== -1);
  }
  function ashSoilAt(t) {
    return !!(t.ash_ring && S && S.ashSoil && S.ashSoil.indexOf(t.q + "," + t.r) !== -1);
  }
  // 0.64+ games: under a river's flood today (it pays nothing), richer after one, or flooding tomorrow.
  function onList(list, t) { return !!list && list.indexOf(t.q + "," + t.r) !== -1; }
  function floodedAt(t) { return onList(S && S.flooded, t); }
  function siltAt(t) { return onList(S && S.silt, t); }
  // Your buildings knocked out by an eruption: site key -> building id.
  function damagedSites() {
    var out = {};
    ((S.empire && S.empire.cities) || []).forEach(function (c) {
      var d = c.damaged || {};
      for (var b in d) out[d[b]] = b;
    });
    return out;
  }
  function volcanoLines(t, key, cls) {
    var out = [];
    if (pillagedAt(t)) {
      var by = S.pillaged[key];
      var who = by && (S.rivals || []).filter(function (p) { return p.uid === by; })[0];
      out.push(el("div", cls + " risk-line",
                  by && by === S.uid ? T("tile.pillaged_you")
                  : who && who.name ? T("tile.pillaged", { player: who.name }) : T("tile.pillaged_anon")));
    }
    if (t.volcano) {
      // When it erupts next is a surprise: the page is never told.
      out.push(el("div", cls + " volcano-line", T(S.pacedLengths && S.rules.ashSoil ? "tile.volcano_paced" : S.rules.ashSoil ? "tile.volcano_048" : "tile.volcano")));
    } else if (ashfallAt(t)) {
      out.push(el("div", cls + " risk-line", T("tile.ashfall")));
    } else if (ashSoilAt(t)) {
      out.push(el("div", cls, T("tile.ash_soil")));
    } else if (t.ash_ring) {
      out.push(el("div", cls, T("tile.ash_ring")));
    } else if (scorchedAt(t)) {
      out.push(el("div", cls + " risk-line", T(repairsCost() ? "tile.scorched_047" : "tile.scorched")));
    } else if (t.volcanic_soil && fertileAt(t)) {
      out.push(el("div", cls, T("tile.fertile")));
    } else if (t.volcanic_soil) {
      out.push(el("div", cls, T("tile.volcanic_soil")));
    }
    if (floodedAt(t)) out.push(el("div", cls + " risk-line", T("tile.flooded")));
    else if (onList(S.floodSoon, t)) out.push(el("div", cls + " risk-line", T("tile.flood_soon")));
    else if (siltAt(t)) out.push(el("div", cls, T("tile.silt")));
    else if (t.floodplain) out.push(el("div", cls, T("tile.floodplain")));
    if (onList(S.walls, t)) out.push(el("div", cls, T("tile.wall")));
    else if (onList(S.cliffs, t)) out.push(el("div", cls, T("tile.cliff")));
    return out;
  }

  // Moves come in quarters; only whole ones are worth reading.
  function movesText(n) {
    var m = Math.floor((n || 0) + 1e-6);
    return T(m < 1 ? "units.ready_none" : m === 1 ? "units.ready_one" : "units.ready", { moves: m });
  }

  // -- hover readout, tooltips --------------------------------------
  // The yields Craftsmanship adds to (state.craft_kinds): each one the
  // improvement has, or in 0.52+ games one of a Homestead's, fixed per tile.
  function craftKinds(t, imp) {
    var kinds = ["food", "prod", "gold"].filter(function (k) { return imp[k]; });
    if (kinds.length > 1 && S.rules.craftOneKind) {
      var n = kinds.length, i = (((t.q || 0) * 7 + (t.r || 0) * 13) % n + n) % n;
      kinds = [kinds[i]];
    }
    return kinds;
  }

  function countsAs(imp) { return imp === "terrace" ? "farm" : imp; }       // rules.IMPROVEMENT_COUNTS_AS
  // Production a farmed tile makes from what's beside it: a Terrace Farm's mountains,
  // and India's Stepwells (state.tile_output).
  function besideProd(t) {
    var n = t.improvement === "terrace" && !t.chopped ? t.peaks || 0 : 0;
    var well = S.empire && t.owner === S.empire.uid && specialsOf(S.empire.uid).filter(function (x) { return x.id === "stepwell"; })[0];
    if (well && countsAs(t.improvement) === "farm" && !t.chopped &&
        neighborKeys(t.q + "," + t.r).some(function (k) { return (S.empire.building_tiles || {})[k] === "aqueduct"; })) n += well.farmProd || 1;
    return n;
  }

  // What a tile beside a natural wonder adds (state.wonder_land_bonus): in 0.64+
  // games by the wonder's own rule, before that its `near` yields.
  function wonderLand(t) {
    var nw = !t.natural_wonder && (S.rules.naturalWonders || {})[t.near_wonder];
    if (!nw) return null;
    var wl = (S.rules.wonderLand || {})[t.near_wonder];
    if (!wl) return S.rules.wonderLand ? {} : nw.near || {};
    if (wl["double"]) {
      var land = S.rules.terrain[t.terrain] || {}, vr = t.yield_var || {}, out = {};
      ["food", "prod", "gold"].forEach(function (k) { out[k] = Math.max(0, (land[k] || 0) + (vr[k] || 0)); });
      return out;
    }
    if ((wl.terrain && wl.terrain.indexOf(t.terrain) < 0) || (wl.improvement && wl.improvement.indexOf(countsAs(t.improvement)) < 0) ||
        (wl.standing && t.chopped)) return {};
    return wl.give || {};
  }

  // "Beside Grand Canyon: 50% more science": what a building gains on this tile (0.69+).
  function besideWonder(t, id) {
    var wl = (S.rules.wonderLand || {})[t && t.near_wonder];
    if (!wl || t.natural_wonder || !wl.building || wl.building.indexOf(id) < 0) return "";
    return T("natural.gain", { wonder: S.rules.naturalWonders[t.near_wonder].name, bonus: T("naturalgain." + id) });
  }

  // What a field station beside your Apothecary adds here (state.station_tiles).
  function stationAt(t) {
    return (S.stations || []).indexOf(t.q + "," + t.r) >= 0 ? S.rules.stationScience || 0 : 0;
  }

  // An improvement on this tile: a Wind Farm pays less at sea (rules.improvement_at).
  function improvementOn(t) {
    var imp = t && t.improvement ? (S.rules.improvements || {})[t.improvement] : null;
    if (!imp || !imp.sea || t.terrain !== "coast") return imp;
    var o = {};
    for (var k in imp) o[k] = imp[k];
    for (k in imp.sea) o[k] = imp.sea[k];
    return o;
  }

  function tileSummary(t) {
    var spec = S.rules.terrain[t.terrain] || {};
    var res = t.resource ? S.rules.resources[t.resource] : null;
    var imp = improvementOn(t);
    var nws = S.rules.naturalWonders || {};
    var nat = t.natural_wonder && nws[t.natural_wonder] ? nws[t.natural_wonder].tile
            : wonderLand(t);
    var vr = t.yield_var || {};
    function add(k) {
      // Terrain, resource, improvement and the tile's own twist never go below 0
      // (rules.tile_yields); a natural wonder's bonus goes on top.
      return Math.max(0, (spec[k] || 0) + (res && res[k] ? res[k] : 0) + (imp && imp[k] ? imp[k] : 0) + (vr[k] || 0)) +
             (nat && nat[k] ? nat[k] : 0);
    }
    // Mirrors state.tile_output plus the river extras in city_tile_yields, so
    // the hover, the side panel and the citizen badges all show what a worked
    // tile really pays.
    if (t.chopped || ruinedAt(t) || floodedAt(t)) return { food: 0, prod: 0, gold: 0, renown: 0 };
    var fx = (S && S.effects) || {};
    var out = { food: add("food"), prod: add("prod"), gold: add("gold") };
    var kit = (S && S.kit) || {}, wild = !t.chopped && t.improvement === "national_park" && t.wild || {};
    if (t.volcanic_soil) {
      var soil = soilYield(t);
      ["food", "prod", "gold"].forEach(function (k) { out[k] += (soil[k] || 0) * (kit.soil ? 2 : 1); });
    }
    out.prod += wild.prod || 0; out.food += wild.food || 0;
    if (ashSoilAt(t)) {
      var ash = S.rules.ashSoil || {};
      ["food", "prod", "gold"].forEach(function (k) { out[k] += ash[k] || 0; });
    }
    if (siltAt(t)) out.food += (S.rules.floodSoil || {}).food || 0;
    var up = t.upgraded && imp ? (S.rules.improvementUpgrades || {})[t.improvement] : null;
    if (up) ["food", "prod", "gold"].forEach(function (k) { out[k] += up[k] || 0; });
    if (imp && fx.improvement_bonus) {
      craftKinds(t, imp).forEach(function (k) { out[k] += fx.improvement_bonus; });
    }
    if (imp) out.prod += besideProd(t);
    if (ashfallAt(t)) {      // state.tile_output halves before the river extras
      ["food", "prod", "gold"].forEach(function (k) { out[k] *= S.rules.ashFallMult || 0.5; });
    }
    var twice = kit["double"] && t.resource === kit["double"] ? 2 : 1;      // Korea's Star Tower
    ["food", "prod", "gold"].forEach(function (k) { out[k] *= twice; });
    if (riverTile(t)) { out.gold += 1; out.food += fx.river_food || 0; }
    // 0.40+ games: tiles pay a multiple of these (state.tile_mults).
    var tm = (S && S.tileMult) || {};
    out.food *= tm.food || 1;
    out.prod *= tm.prod || 1;
    // Renown by wonders (state.tile_renown): beside or on a natural wonder,
    // and beside each of your own finished wonders, up to two.
    // Works games (state.tile_wonder_bonus): that's culture, until a Heritage
    // Site or National Park makes the whole tile renown.
    var tc = S.rules.tileRenown || {}, mine = (S.empire && S.empire.wonder_tiles) || {};
    var byLand = S.rules.wonderLand && !t.natural_wonder;      // 0.64+: each wonder pays its own thing
    var near = byLand ? (nat && nat.culture) || 0 : (t.natural_wonder || t.near_wonder) ? (tc.nature || 0) : 0;
    out.science = (byLand && nat && nat.science || 0) + (t.natural_wonder ? 0 : (res && res.science || 0) + (imp && imp.science || 0) + stationAt(t)) * twice;
    var beside = neighborKeys(t.q + "," + t.r).filter(function (k) { return mine[k]; }).length;
    near += (tc.wonder || 0) * Math.min(beside, tc.wonderMax || 0);
    var site = imp && imp.renown ? imp.renown : 0;          // Heritage Site, National Park
    if (byLand && t.improvement === "national_park") site += ((S.rules.wonderLand[t.near_wonder] || {}).park) || 0;
    site += wild.renown || 0;
    if (S.works && !site) { out.culture = near; out.renown = 0; }
    else { out.culture = 0; out.renown = near + site; }
    return out;
  }

  // A tile's whole Food / Production / Gold (/ Renown), bonuses included, then
  // a small "Bonuses" section with what its resource and improvement add of
  // that ("Gems  +3 gold").
  function yieldRows(box, t, y) {
    var fx = (S && S.effects) || {};
    var sources = [];
    var res = t.resource ? (S.rules.resources || {})[t.resource] : null;
    if (res) sources.push({ name: X(cap(t.resource)),
                            add: res, color: RESOURCE_STYLE[t.resource] });
    var imp = t.chopped ? null : improvementOn(t);
    if (imp) {
      var add = {};
      ["food", "prod", "gold", "renown"].forEach(function (k) { if (imp[k]) add[k] = imp[k]; });
      // Upgraded by a Builder (Hydraulics): its own name, and the extra yield.
      var upg = t.upgraded ? (S.rules.improvementUpgrades || {})[t.improvement] : null;
      if (upg) ["food", "prod", "gold"].forEach(function (k) { if (upg[k]) add[k] = (add[k] || 0) + upg[k]; });
      if (besideProd(t)) add.prod = (add.prod || 0) + besideProd(t);
      sources.push({ name: upg ? upg.name : imp.name, add: add, color: null });
      // Craftsmanship (or Zhangjiajie Pillars) on its own row, so the improvement's
      // row matches its description.
      if (fx.improvement_bonus) {
        var extra = {};
        craftKinds(t, imp).forEach(function (k) { extra[k] = fx.improvement_bonus; });
        sources.push({ name: improvementBonusName(), add: extra, color: null });
      }
    }
    if (t.volcanic_soil) sources.push({ name: T(fertileAt(t) ? "tile.fertile_name" : "tile.soil_name"),
                                        add: soilYield(t), color: "#d07a52" });
    if (siltAt(t)) sources.push({ name: T("tile.silt_name"), add: S.rules.floodSoil || {}, color: "#6fae8a" });
    if (ashSoilAt(t)) sources.push({ name: T("tile.ash_name"), add: S.rules.ashSoil || {}, color: "#9a9a9a" });
    var nws = S.rules.naturalWonders || {}, nw = nws[t.near_wonder], nature = (S.rules.tileRenown || {}).nature || 0;
    if (nw && !t.natural_wonder) sources.push({ name: T("tile.near_name", { wonder: nw.name }),
                                                add: S.rules.wonderLand ? Object.assign({}, wonderLand(t), S.works && y.culture ? {} : { culture: 0 })
                                                  : Object.assign({}, nw.near, S.works && y.culture ? { culture: nature } : {}) });
    if (ashfallAt(t)) {                    // ash falling today: every bonus pays half too
      sources = sources.map(function (src) {
        var half = {};
        for (var hk in src.add) half[hk] = (src.add[hk] || 0) * (S.rules.ashFallMult || 0.5);
        return { name: src.name, add: half, color: src.color };
      });
    }
    if (stationAt(t)) sources.push({ name: T("tile.station_name"), add: { science: stationAt(t) } });
    if (riverTile(t)) sources.push({ name: T("tile.river_name"), add: { gold: 1, food: fx.river_food || 0 } });
    if (ruinedAt(t) || floodedAt(t)) sources = [];         // scorched or pillaged: nothing pays until it's repaired
    // Bonuses at what they pay in this game (tileSummary applies the same multiples).
    var tm = (S && S.tileMult) || {};
    sources.forEach(function (src) {
      var a = {};
      for (var k in src.add) a[k] = (src.add[k] || 0) * (k === "food" ? tm.food || 1 : k === "prod" ? tm.prod || 1 : 1);
      src.add = a;
    });
    // What's left over is the land's own; culture and renown beyond that come from wonders beside it.
    var rest = {}, more = {};
    ["food", "prod", "gold", "culture", "science", "renown"].forEach(function (k) {
      var left = y[k] || 0;
      sources.forEach(function (src) { left -= src.add[k] || 0; });
      left = Math.round(left * 10) / 10;
      if (left > 0) (k === "culture" || k === "science" || k === "renown" ? more : rest)[k] = left;
    });
    var land = terrainName(t).split(" | ")[0], rows = [{ name: land.charAt(0).toUpperCase() + land.slice(1), add: rest }].concat(sources, [{ name: T("tile.wonders_name"), add: more }])
      .filter(function (src) { return YIELD_KINDS.some(function (k) { return src.add[k[0]]; }); });
    // A wonder next door with a row of its own needs no sentence saying the same.
    box.nearShown = rows.length > 1 && !!nw && rows.some(function (src) { return src.name === T("tile.near_name", { wonder: nw.name }); });
    box.pays = yieldChips(y);
    if (!box.pays) box.nearShown = false;
    if (!box.pays) { box.appendChild(el("div", "muted tile-none", T("tile.no_yields"))); return; }
    var list = el("div", "tile-rows");
    function row(name, chips, cls) {
      var d = el("div", "tile-row" + (cls ? " " + cls : ""));
      d.appendChild(el("span", null, name));
      d.appendChild(chips);
      list.appendChild(d);
    }
    if (rows.length > 1) row(T("tile.total"), box.pays, "sum");
    rows.forEach(function (src, i) { row(rows.length > 1 ? src.name : T("tile.total"), yieldChips(src.add, rows.length > 1 && i > 0), rows.length > 1 ? "" : "only"); });
    box.appendChild(list);
  }

  // Amounts as icon and number, side by side; one that's nothing is left out.
  var YIELD_KINDS = [["food", "y-food", "food"], ["prod", "y-prod", "production"], ["gold", "y-gold", "gold"],
                     ["science", "y-sci", "science"], ["culture", "y-culture", "culture"], ["renown", "y-renown", "renown"]];
  function yieldChips(y, plus) {
    var line = el("span", "tile-yields");
    YIELD_KINDS.forEach(function (p) {
      var n = Math.round((y[p[0]] || 0) * 10) / 10;
      if (n <= 0 && !(plus && n)) return;
      var amt = el("span", p[1]);
      amt.setAttribute("aria-label", n + " " + X(p[2]));
      amt.appendChild(el("i", "ydot"));
      amt.appendChild(el("b", null, (plus && n > 0 ? "+" : "") + (halfOf(p[0], n) || n)));
      line.appendChild(amt);
    });
    return line.firstChild ? line : null;
  }

  // The folded card's line for a building or wonder. In older games some do less than
  // their line says; those get the start of their description instead.
  function shortLine(spec) {
    var full = String(spec.desc || ""), line = spec.short || "";
    if (langNow() !== "en") return line || firstSentence(full);
    var fits = line && (line.match(/food|production|gold|culture|science|renown/g) || []).every(function (w) { return full.toLowerCase().indexOf(w) >= 0; });
    return fits ? line : firstSentence(full);
  }

  // A description with every resource it names marked by its symbol: before the amount when
  // the two sit together ("[flask] +1 science", "[coin] +10% gold"), else before the word
  // ("into [note] culture"). A bare "+4" after an amount is more of the same resource.
  var YIELD_WORDS = { food: "y-food", production: "y-prod", gold: "y-gold", culture: "y-culture",
                      science: "y-sci", renown: "y-renown" };
  // How this language writes the yields after their numbers: "food" unless lang/*.md has ~yield.food.
  var yieldKept = null;
  function yieldWords() {
    var text = (S && S.rules && S.rules.text) || {}, lang = langNow();
    if (yieldKept && yieldKept.lang === lang) return yieldKept;
    var kinds = {}, all = [];
    ["food", "production", "gold", "culture", "science", "renown"].forEach(function (k) {
      (text["~yield." + k] || k).split("|").forEach(function (w) { w = w.trim(); kinds[w.toLowerCase()] = YIELD_WORDS[k]; all.push(w); });
    });
    if (lang === "en") { kinds.prod = "y-prod"; }
    all.sort(function (a, b) { return b.length - a.length; });
    var any = all.join("|"), end = lang === "zh" ? "" : "(?![\\p{L}])", start = lang === "zh" ? "" : "(?<![\\p{L}])";
    return (yieldKept = { lang: lang, kind: function (w) { return kinds[w.toLowerCase()]; },
      any: new RegExp("(" + any + ")", lang === "en" ? "" : "i"),
      cost: new RegExp("^([\\d.,]+) ?(" + any + ")$"),
      gain: new RegExp("\\+([\\d.]+) ?(" + any + (lang === "en" ? "|prod" : "") + ")" + end, "gu"),
      named: new RegExp("([+-]?(?:\\d*\u00bd|\\d+(?:[.,]\\d+)?)%?)( ?" + start + "(?:" + any + ")" + end + ")|" + start + "(" + any + ")" + end +
        "|(?<![\\p{L}\\d.,])([+-]\\d+(?:[.,]\\d+)?)(?![\\d%]|[.,]\\d)", "gu") });
  }

  function yieldText(node, text) {
    var w = yieldWords(), re = w.named, last = 0, m, was = null, from = 0;
    re.lastIndex = 0;
    text = String(text || "");
    while ((m = re.exec(text))) {
      if (was && /[.!?;\u3002\uff1b](\s|$)|[\u3002\uff1b]/.test(text.slice(from, m.index))) was = null;
      var kind = m[1] ? w.kind(m[2].trim()) : m[3] ? w.kind(m[3]) : was;
      // "+1 more renown", "Homesteads +1 to one yield": not more of the last one.
      if (m[4] && kind && (w.any.test(text.slice(re.lastIndex).split(/[,.;(\u3001\u3002\uff0c]/)[0]) || /\p{Lu}\p{L}* $|\u4ea7\u51fa $/u.test(text.slice(from, m.index)))) kind = null;
      if (!kind) continue;
      if (m.index > last) node.appendChild(document.createTextNode(text.slice(last, m.index)));
      var amt = el("span", "bonus-amt inline-amt " + kind);
      amt.appendChild(el("i", "ydot"));
      // The mark after a word stays with it: a full stop never starts a line.
      var stop = m[3] ? (/^[.,;:!?)\u3001\u3002\uff0c\uff1b\uff1a]+/.exec(text.slice(re.lastIndex)) || [""])[0] : "";
      amt.appendChild(m[3] ? el("span", null, m[3] + stop) : el("b", null, m[1] || m[4]));
      node.appendChild(amt);
      if (m[2]) node.appendChild(document.createTextNode(m[2]));
      from = re.lastIndex;
      last = from + stop.length;
      if (m[1]) was = kind;
    }
    if (last < text.length) node.appendChild(document.createTextNode(text.slice(last)));
    return node;
  }
  function symbols(tag, cls, text) { return yieldText(el(tag, cls), text); }

  // "Turns 25% of this city's production into culture." from a longer description.
  // "[flask] +3 per 10% of reviews": what a building or wonder adds in this
  // city, amount first; the tooltip says where and when.
  function gainRow(gain, label, tip) {
    var row = el("div", "gain-row");
    [["food", "y-food"], ["prod", "y-prod"], ["gold", "y-gold"], ["science", "y-sci"], ["culture", "y-culture"]]
      .forEach(function (p) {
        if (!gain[p[0]]) return;
        var amt = el("span", "bonus-amt " + p[1]);
        amt.appendChild(el("i", "ydot"));
        amt.appendChild(el("b", null, (gain[p[0]] > 0 ? "+" : "") + gain[p[0]]));
        row.appendChild(amt);
      });
    row.appendChild(el("span", "gain-per", label));
    if (tip) row.setAttribute("data-tip", tip);
    return row;
  }

  function firstSentence(text) {
    var m = String(text || "").match(/^.*?(?:[.!?](\s|$)|[\u3002\uff01\uff1f])/);
    return (m ? m[0] : String(text || "")).trim();
  }

  // The city standing on q,r (yours or a rival's you know of): {uid, c}, or null.
  function cityOwnerAt(q, r) {
    var mine = ((S.empire && S.empire.cities) || []).filter(function (c) { return c.q === q && c.r === r; })[0];
    if (mine) return { uid: S.empire.uid, c: mine };
    var hit = null;
    (S.rivals || []).forEach(function (rv) {
      (rv.cities || []).forEach(function (c) { if (!hit && c.q === q && c.r === r) hit = { uid: rv.uid, c: c }; });
    });
    return hit;
  }

  // A building or wonder stands here: nobody works the tile, so its yields don't
  // matter. Name it and say what it does instead. False when there's none.
  function siteHere(box, t, key) {
    var wth = wonderTileMap()[key], dist = wth || buildingTileMap()[key];
    if (!dist) return false;
    var dspec = dist.id ? ((wth ? S.rules.wonders : S.rules.buildings) || {})[dist.id] : null;
    if (!wth && dspec && dspec.desc) dspec = Object.assign({}, dspec, { desc: buildingOf(dist.id, dist.uid).desc });
    var words = tileHead(box, t, key, (dist.name || T(wth ? "map.a_wonder" : "hover.a_building")) + (damagedSites()[key] ? " " + T("map.building_damaged") : ""), dist.id);
    if (dspec && dspec.desc) {
      words.appendChild(yieldText(el("div", "site-desc"), dspec.desc));
      box.short = dist.done ? shortLine(dspec) : wth ? wonderTileText(wth) : T("hover.building_underway");
    }
    var extra = !wth && besideWonder(t, dist.id);
    if (extra) { words.appendChild(symbols("div", "site-desc beside", extra)); box.nearShown = true; }
    var made = dist.done && S.districtYields ? S.districtYields[key] : null;
    var pays = made && yieldChips(made, true);
    if (pays) {
      box.pays = pays;
      var list = el("div", "tile-rows"), now = el("div", "tile-row");
      now.appendChild(el("span", null, T("hover.district_culture", { percent: (S.cityInfo || [{}])[0].tileTickPercent || 10 })));
      now.appendChild(pays);
      list.appendChild(now);
      box.appendChild(list);
    }
    if (!dist.done) box.appendChild(el("div", "site-line",
      wth ? wonderTileText(wth) : T("hover.building_underway")));
    else if (wth) box.appendChild(el("div", "muted", T("tile.wonder_safe")));
    return true;
  }

  // The card's top: the tile (or the building or city on it, with its picture) and one
  // quiet line under it: whose it is if it's a rival's, the land, who works it, the way in.
  function tileHead(box, t, key, name, id, seen) {
    var city = seen ? null : cityOwnerAt(t.q, t.r), land = terrainName(t).replace(" | ", ", "), sub = el("div", "tile-sub"), bits = [];
    var owner = (city && city.uid) || t.owner || (S.claims && S.claims[key]), mine = owner && owner === (S.empire && S.empire.uid);
    if (city && !name) name = city.c.name;
    var head = el("div", "tile-head"), words = el("div", "tile-words"), pic = id && modelPic(id, owner);
    if (pic) { var p = el("span", "tile-pic"); p.appendChild(pic); head.appendChild(p); }
    words.appendChild(el("h3", null, name || land.split(", ")[0] + (t.resource ? ", " + (langNow() === "en" ? t.resource : X(cap(t.resource))) : "")));
    var imp = !name && t.improvement && !t.chopped ? (S.rules.improvements || {})[t.improvement] : null;
    if (imp) bits.push(((t.upgraded && (S.rules.improvementUpgrades || {})[t.improvement]) || imp).name);
    if (name) bits.push(land); else if (land.indexOf(", ") > 0) bits.push(land.split(", ")[1]);
    var brief = imp ? [bits[0]] : [];
    ((S.empire && S.empire.cities) || []).forEach(function (ct) {
      if ((ct.worked || []).indexOf(key) !== -1 && !(city && city.c.id === ct.id)) { bits.push(T("tile.worked_by", { city: ct.name })); brief.push(imp ? ct.name : T("tile.worked_by", { city: ct.name })); }
    });
    var move = (S.rules.terrain[t.terrain] || {}).move;
    if (move >= 99 && atSeaTile(t) && (S.roads || []).indexOf(key) >= 0) bits.push(T("tile.trade_route"));
    if (move > 1 && move < 99 && (S.roads || []).indexOf(key) < 0) bits.push(T(move > 2 ? "tile.very_slow" : "tile.slow"));
    if (!name && mine && brief.length) box.short = brief.join(" · ");     // the folded line keeps to these
    if (owner && !mine) {
      var who = (S.rivals || []).filter(function (p) { return p.uid === owner; })[0], chip = el("span", "tile-owner", who ? who.name : T("tile.a_rival"));
      chip.style.color = colorForUid(owner);
      sub.appendChild(chip);
      if (bits.length) bits.unshift("");
    }
    if (bits.length) sub.appendChild(document.createTextNode(bits.join(" \u00b7 ")));
    if (sub.firstChild) words.appendChild(sub);
    head.appendChild(words);
    box.appendChild(head);
    return words;
  }

  // What the tile means for units and cities.
  function tileNotes(box, t, key) {
    var mcity = S.missions && cityOwnerAt(t.q, t.r);
    if (mcity) {
      var ms = missionAt(mcity.uid, t.q, t.r);
      if (ms.done) box.appendChild(el("div", "muted mission-done", T("hover.mission_done")));
      else {
        var mo = el("div", "mission-open y-renown"), words = el("div");
        mo.appendChild(el("i", "ydot"));
        words.appendChild(el("b", null, T("tile.mission")));
        words.appendChild(el("div", "muted", T("tile.mission_how", { renown: ms.renown })));
        mo.appendChild(words);
        box.appendChild(mo);
      }
    }
    var owner = t.owner || (S.claims && S.claims[key]);
    if ((S.upkeepRisk || []).indexOf(key) !== -1) box.appendChild(el("div", "risk-line", T("tile.upkeep_risk")));
    if (owner && (S.rivals || []).some(function (p) { return (p.fortified || []).indexOf(key) !== -1; }))
      box.appendChild(el("div", "muted", T(repairsCost() ? "tile.fortified_047" : "tile.fortified")));
    var tspec = S.rules.terrain[t.terrain] || {};
    if (tspec.move >= 99) {
      box.appendChild(el("div", "muted", X("Units can't enter this.")));
    } else if (tspec.move > 1 && t.terrain === "mountain") {
      box.appendChild(el("div", "muted", T("tile.see_further")));
    }
    if (tspec.settle === false) {
      box.appendChild(el("div", "muted", X("You cannot build a city here.")));
    }
  }

  // The floating tooltip follows one element at a time. It used to hide only
  // on mouseout, which never fires when that element is redrawn away from
  // under the mouse (folding a city, a Buy button, a sync), so tips were left
  // behind. Now it also goes on any click, scroll or blur, and as soon as the
  // element it belongs to is no longer on the page.
  function bindTips() {
    var tip = $("tip"), current = null, watch = null;
    function hide() {
      current = null;
      tip.className = "floating-tip";
      if (watch) { clearInterval(watch); watch = null; }
    }
    function show(host) {
      var text = host.getAttribute("data-tip");
      if (!text) { hide(); return; }                       // never an empty box
      current = host;
      tip.textContent = text;
      tip.className = "floating-tip visible";
      var r = host.getBoundingClientRect();
      var left = Math.min(r.left, window.innerWidth - tip.offsetWidth - 10);
      var top = r.bottom + 7;
      if (top + tip.offsetHeight > window.innerHeight) top = r.top - tip.offsetHeight - 7;
      tip.style.left = Math.max(6, left) + "px";
      tip.style.top = Math.max(6, top) + "px";
      if (!watch) {
        watch = setInterval(function () {
          if (!current || !current.isConnected) hide();     // redrawn away
        }, 150);
      }
    }
    document.addEventListener("mouseover", function (e) {
      var host = e.target.closest && e.target.closest("[data-tip]");
      if (!host) { if (current) hide(); return; }
      if (host !== current) show(host);
    });
    document.addEventListener("mouseout", function (e) {
      // Moving between the parts of one element isn't leaving it.
      if (current && !(e.relatedTarget && current.contains(e.relatedTarget))) hide();
    });
    document.addEventListener("mousedown", hide, true);
    document.addEventListener("wheel", hide, { capture: true, passive: true });
    document.addEventListener("scroll", hide, true);
    window.addEventListener("blur", hide);
  }

  // -- pointing at things ---------------------------------------------------
  function guideTab(name) {
    var tab = document.querySelector('#tabs button[data-tab="' + name + '"]');
    if (tab) tab.click();
  }

  // A short glow on what "Show me" points at. It survives a redraw and stops by itself.
  var pulsing = null, pulseEnd = null;
  function pulse(node, sel) {
    clearPulse();
    node.classList.add("guide-pulse");
    pulsing = sel;
    pulseEnd = setTimeout(clearPulse, 3400);
  }
  function clearPulse() {
    pulsing = null;
    clearTimeout(pulseEnd);
    document.querySelectorAll(".guide-pulse").forEach(function (n) { n.classList.remove("guide-pulse"); });
  }
  function keepPulse() {
    var node = pulsing && document.querySelector(pulsing);
    if (node && !node.classList.contains("guide-pulse")) node.classList.add("guide-pulse");
  }

  // A city's build list opened at one thing, whether or not it can be built yet.
  function itemRow(ref) {
    return panelOpen ? document.querySelector('#tab-cities.active [data-item="' + ref + '"]') : null;
  }
  function showItem(cityId, ref) {
    var ci = (S.cityInfo || []).filter(function (c) { return c.id === cityId; })[0] || {};
    var it = (ci.buildable || []).filter(function (x) { return x.kind + ":" + x.id === ref; })[0];
    buildFilter = ref.split(":")[0];
    if (["unit", "building", "wonder"].indexOf(buildFilter) < 0) buildFilter = "all";
    showLocked = !it || !(it.ok || it.noSite);
    openCityBuild(cityId);
    var row = itemRow(ref);
    if (!row) { buildFilter = "all"; renderCities(); row = itemRow(ref); }
    return row;
  }

  // A tile's outline on the page, and the box around it.
  function tileShape(k) {
    var t = S && S.map && S.map.tiles[k], c = $("map");
    if (!t || !c || !view.inited) return null;
    var r = c.getBoundingClientRect(), pts = [];
    if (V3 && V3.W.tiles[k]) {
      V3.W.ring(V3.W.tiles[k], 0).forEach(function (p) {
        var s = V3.R.project(p);
        if (s[2] > 0) pts.push([r.left + s[0] * r.width, r.top + s[1] * r.height]);
      });
    } else {
      var m = hexNear(t, midX()), sx = r.width / c.width, sy = r.height / c.height;
      for (var i = 0; i < 6; i++) {
        var a = Math.PI / 180 * (60 * i - 90);
        pts.push([r.left + ((m.x + HEX * Math.cos(a)) * view.scale + view.x) * sx,
                  r.top + ((m.y + HEX * Math.sin(a)) * view.scale + view.y) * sy]);
      }
    }
    if (pts.length < 4) return null;
    var xs = pts.map(function (p) { return p[0]; }), ys = pts.map(function (p) { return p[1]; });
    return { pts: pts, left: Math.min.apply(null, xs), right: Math.max.apply(null, xs),
             top: Math.min.apply(null, ys), bottom: Math.max.apply(null, ys) };
  }

  // Words for a card: plain text with **bold**.
  function rich(key, vars) {
    return T(key, vars).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
  }
  function richEl(tag, cls, key, vars) { var n = el(tag, cls); n.innerHTML = rich(key, vars); return n; }
  function button(cls, label, go) { var b = el("button", cls, label); b.onclick = go; return b; }
  function dot(kind) { var s = el("span", "bar-item y-" + kind); s.appendChild(el("i", "ydot")); return s; }

  // -- game words ---------------------------------------------------------------
  // The game's own words, dotted underneath: a click says what one means (word.* in
  // text.md). The first time each comes up on a card, and never inside **bold**.
  var WORDS = { production: "prod", food: "food", citizen: "", science: "sci", gold: "gold", upkeep: "land",
                culture: "culture", renown: "renown", eureka: "", wonder: "", yield: "", frontier: "land", work: "culture", envoy: "culture", day: "", trial: "sci", foxglove: "sci" };
  // As they're written on screen. Works and Envoys only with their capital: a citizen "works" a tile too.
  var SAID = { insight: "eureka", "usual day": "day" }, NAMED = { work: 1, envoy: 1 };
  var WORD_RE = new RegExp("\\b(" + Object.keys(WORDS).filter(function (w) { return w !== "day" && w !== "eureka"; }).concat(Object.keys(SAID)).join("|") + ")s?\\b", "i"), wordOpen = null;
  // The same words as another language writes them: ~say.<word> in lang/*.md, "form|form".
  var sayKept = null;
  function sayWords() {
    var text = (S && S.rules && S.rules.text) || {}, lang = langNow();
    if (sayKept && sayKept.lang === lang) return sayKept;
    if (lang === "en") return (sayKept = { lang: lang, re: WORD_RE, word: function (w) { w = w.toLowerCase(); return SAID[w] || w; } });
    var of = {}, all = [];
    Object.keys(WORDS).forEach(function (w) {
      (text["~say." + w] || "").split("|").forEach(function (f) { f = f.trim(); if (f) { of[f.toLowerCase()] = w; all.push(f); } });
    });
    all.sort(function (a, b) { return b.length - a.length; });
    var any = all.join("|") || "(?!)";
    return (sayKept = { lang: lang, word: function (w) { return of[w.toLowerCase()]; },
      re: new RegExp(lang === "zh" ? "(" + any + ")" : "(?<![\\p{L}])(" + any + ")(?![\\p{L}])", "iu") });
  }

  // few: only until a word has been on screen on three game days (the Advisor's cards).
  // seen: words already marked elsewhere in the same list.
  function explain(box, few, seen) {
    if (seen && !wordsOn()) return box;
    var done = seen || {}, walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT), n, texts = [];
    while ((n = walk.nextNode())) if (!n.parentNode.closest("b,button,h2,h3,h4,.term")) texts.push(n);
    texts.forEach(function (t) {
      var from = 0, m;
      while ((m = sayWords().re.exec(t.data.slice(from)))) {
        var w = sayWords().word(m[1]), at = from + m.index;
        if (done[w] || (NAMED[w] && langNow() !== "zh" && !/^[A-Z]/.test(m[0])) || (few && !stillNew(w))) { from = at + m[0].length; continue; }
        done[w] = 1;
        var rest = t.splitText(at), span = el("span", "term", m[0]);
        t = rest.splitText(m[0].length);
        from = 0;
        span.setAttribute("role", "button"); span.tabIndex = 0;
        wordTap(span, w);
        rest.parentNode.replaceChild(span, rest);
      }
    });
    return box;
  }
  function wordTap(span, w) {
    span.onclick = function (e) { e.stopPropagation(); if (wordOpen && wordOpen.at === span) closeWord(); else openWord(span, w); };
    span.onkeydown = function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); span.onclick(e); } };
  }
  function stillNew(w) {
    try {
      var all = JSON.parse(localStorage.getItem("re_words") || "{}"), row = all[w] || { n: 0 }, day = (S.code || "") + ":" + S.empire.day;
      if (row.d !== day && row.n < 4) { all[w] = row = { n: row.n + 1, d: day }; localStorage.setItem("re_words", JSON.stringify(all)); }
      return row.n <= 3;
    } catch (e) { return true; }
  }
  function openWord(span, w) {
    openPop(span, "word", function (box) {
      var head = el("b", null, T("word." + w));
      if (WORDS[w]) head.insertBefore(dot(WORDS[w]), head.firstChild);
      box.appendChild(head);
      box.appendChild(el("span", null, T("word." + w + "_is")));
    });
  }
  // A description beside what was clicked. In the side panel it opens next to the panel,
  // so the list stays readable; one opened from inside another takes its place, with a way back.
  function openPop(span, kind, fill, back) {
    var from = wordOpen && wordOpen.box.contains(span) ? wordOpen : null;
    if (from) back = function () { openPop(from.at, from.kind, from.fill, from.back); };
    var spot = from ? { left: from.box.style.left, top: from.box.style.top } : null, at = from ? from.at : span;
    if (!spot && wordOpen && wordOpen.at === span) spot = { left: wordOpen.box.style.left, top: wordOpen.box.style.top };
    closeWord();
    var panel = at.closest && at.closest("#panel"), box = el("div", "word-def" + (panel || from && from.side ? " side " + kind : ""));
    if (back) box.appendChild(button("pop-back", "\u2039 " + T("info.back"), function (e) { e.stopPropagation(); back(); }));
    fill(box);
    document.body.appendChild(box);
    var r = at.getBoundingClientRect(), h = box.offsetHeight, w = box.offsetWidth;
    if (spot) { box.style.left = spot.left; box.style.top = Math.min(parseFloat(spot.top), Math.max(8, window.innerHeight - h - 10)) + "px"; }
    else if (panel && panel.getBoundingClientRect().left >= w + 18) {
      var x = panel.getBoundingClientRect().left - w - 10, y = Math.max(56, Math.min(window.innerHeight - h - 10, r.top - 20));
      var card = coach && coach.card.getBoundingClientRect();      // the lesson's own card stays readable
      if (card && card.right > x - 10 && card.top < y + h + 10 && card.bottom > y - 10) {
        if (card.bottom + 10 + h < window.innerHeight - 8) y = card.bottom + 10;
        else if (card.top - 10 - h > 50) y = card.top - 10 - h;
        else if (card.left - 10 - w > 8) x = card.left - 10 - w;
      }
      box.style.left = Math.round(x) + "px"; box.style.top = Math.round(y) + "px";
    } else {
      var below = r.bottom + 8 + h < window.innerHeight - 8;
      box.style.left = Math.round(Math.max(8, Math.min(window.innerWidth - w - 8, r.left - 16))) + "px";
      box.style.top = Math.round(below ? r.bottom + 8 : Math.max(8, r.top - 8 - h)) + "px";
    }
    at.classList.add("open");
    wordOpen = { box: box, at: at, kind: kind, fill: fill, back: back, side: !!(panel || from && from.side) };
  }
  function closeWord() { if (wordOpen) { wordOpen.at.classList.remove("open"); wordOpen.box.remove(); wordOpen = null; } }

  // -- names that explain themselves ---------------------------------------------
  // Names in the Research and Cities lists are clickable in the tutorial only: in a real
  // game all that underlining gets in the way.
  function wordsOn() { return !!(S && S.lesson); }
  function nameTerm(text, kind, fill) {
    var s = el("span", "term", text);
    s.setAttribute("role", "button"); s.tabIndex = 0;
    s.onclick = function (e) { e.stopPropagation(); if (wordOpen && wordOpen.at === s) closeWord(); else openPop(s, kind, fill); };
    s.onkeydown = function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); s.onclick(e); } };
    return s;
  }
  function price(cls, amount) {
    var p = el("span", "bonus-amt " + cls); p.appendChild(el("i", "ydot")); p.appendChild(el("b", null, num(amount)));
    return p;
  }
  function infoRow(list, name, what) {
    if (!what) return;
    list.appendChild(el("dt", null, T("info." + name)));
    var d = el("dd"); if (typeof what === "string") yieldText(d, what); else d.appendChild(what);
    list.appendChild(d);
  }
  // How the build list has it now (its price and rules can differ from the plain ones).
  function offer(kind, id) {
    var got = null;
    (S.cityInfo || []).forEach(function (ci) { (ci.buildable || []).forEach(function (x) { if (!got && x.kind === kind && x.id === id) got = x; }); });
    return got || {};
  }
  function itemInfo(kind, id) {
    return function (box) {
      var spec = specFor(kind, id) || {}, it = offer(kind, id), said = it.desc || spec.desc, head = el("div", "pop-head"), pic = modelPic(id), t = el("div");
      if (pic) { var a = el("span", "pop-pic"); a.appendChild(pic); head.appendChild(a); }
      t.appendChild(el("b", null, spec.name)); t.appendChild(el("span", "pop-kind", id === "covert_operation" ? KIND.unit : KIND[kind] || ""));
      head.appendChild(t); box.appendChild(head);
      var own = replacesLine(kind, id);
      if (own) box.appendChild(own);
      if (said) box.appendChild(explain(yieldText(el("p"), said)));
      var list = el("dl"), where = (kind === "building" || kind === "wonder") && placementText(it.placement || spec.placement_desc);
      infoRow(list, "cost", it.built ? null : it.culture != null ? price("y-culture", it.culture) : it.cost > 0 ? price(paidInScience(kind, id) ? "y-sci" : "y-prod", it.cost) : null);
      infoRow(list, "where", where ? where.replace(/\.$/, "") : "");
      infoRow(list, "helps", (spec.victories || []).map(function (v) { return STRATEGY_LABEL[v]; }).filter(Boolean).join(comma()));
      if (list.firstChild) box.appendChild(list);
    };
  }
  function techInfo(id) {
    return function (box) {
      var spec = S.rules.techs[id], st = techStatus(id), c = techCost(id, eurekaSet()), list = el("dl"), un = unlocksOf(id);
      box.appendChild(el("b", null, spec.name)); box.appendChild(el("span", "pop-kind", T("info.tech")));
      function names(all, make) {
        if (!all.length) return null;
        var d = el("span"); all.forEach(function (x, i) { if (i) d.appendChild(document.createTextNode(", ")); d.appendChild(make(x)); });
        return d;
      }
      infoRow(list, "unlocks", names(un.filter(function (u) { return u.id; }), function (u) { return nameTerm(u.name, "item", itemInfo(u.kind, u.id)); }));
      infoRow(list, "gives", un.filter(function (u) { return !u.id; }).map(function (u) { return u.name; }).join(stop() + " "));
      infoRow(list, "leads", names(Object.keys(S.rules.techs).filter(function (k) { return S.rules.techs[k].reqs.indexOf(id) !== -1; }),
                                   function (k) { return nameTerm(S.rules.techs[k].name, "tech", techInfo(k)); }));
      if (st !== "done") {
        infoRow(list, "needs", names(spec.reqs.filter(function (k) { return techStatus(k) !== "done"; }), function (k) { return nameTerm(S.rules.techs[k].name, "tech", techInfo(k)); }));
        infoRow(list, "insight", spec.eureka && !c.eureka ? spec.eureka.desc.replace(/\.$/, "") : c.eureka ? T("info.found") : "");
        infoRow(list, "cost", price("y-sci", c.cost));
      }
      box.appendChild(list);
    };
  }
  document.addEventListener("mousedown", function (e) {
    if (wordOpen && !wordOpen.box.contains(e.target) && e.target !== wordOpen.at) closeWord();
  }, true);
  document.addEventListener("keydown", function (e) {
    if (wordOpen && e.key === "Escape") { closeWord(); e.stopPropagation(); }
  }, true);
  document.addEventListener("wheel", closeWord, { capture: true, passive: true });

  // -- lessons ----------------------------------------------------------------
  // Two lessons in a practice game (lesson.py keeps the step and ticks it off).
  // Each step is a card beside the thing it's about, with the rest of the screen
  // dimmed and out of reach, so the only thing to press is the right one.
  var AIM_KIND = { science: "sci", renown: "renown", frontier: "land" };
  var LESSON_CARDS = { choose: 1, plan: 1, done: 1 };

  function lessonDo(what, more) { send(Object.assign({ action: "lesson", what: what }, more || {})); }

  // What the current step says and points at: { k: its text, el() or tile, open(): get it on screen,
  // enter(): once when it starts, btn: a button's text and what it does }.
  function lessonStep(L) {
    var cap = L.capital, city = (S.empire.cities || []).filter(function (c) { return c.id === cap; })[0] || S.empire.cities[0];
    var on = selected && selected.q + "," + selected.r, sayTile = function (sel, last) {
      return function () {
        var all = document.querySelectorAll("#tileInfo " + sel);
        return all[last ? all.length - 1 : 0];
      };
    };
    function item(k, ref, more) {
      return Object.assign({ k: k, el: function () { return itemRow(ref); }, open: function () { showItem(cap, ref); } }, more);
    }
    function tab(k, name, sel, more) {
      return Object.assign({ k: k, el: function () { return panelOpen && document.querySelector("#tab-" + name + ".active " + sel); },
                             open: function () { guideTab(name); setPanel(true); } }, more);
    }
    function clearMap() { closeTree(); setPanel(false); if (landMode) setLandMode(false); if (workCity) setWorkCity(null); selected = null; selectedUnit = null; renderTileInfo(); }
    var answer = { btn: T("lesson.answer", { count: L.cards }), run: function () { lessonDo("cards"); } };
    var next = { btn: T(L.step === "watch" ? "lesson.done" : L.step === "win" || L.step === "upkeep" ? "lesson.got_it" : "lesson.next"),
                 run: function () { lessonDo("next", { step: L.step }); }, back: L.n === 2 && L.at > 0 };

    switch (L.step) {
    case "city":
      if (itemRow("unit:scout") && coach && !coach.sent) { coach.sent = true; lessonDo("next", { step: "city" }); }
      return { k: "city", tile: city.q + "," + city.r, vars: { city: city.name }, enter: function () { clearMap(); centerOnTile(city.q + "," + city.r); } };
    case "scout":
      var ci = (S.cityInfo || []).filter(function (c) { return c.id === cap; })[0] || {},
          sc = (ci.buildable || []).filter(function (x) { return x.id === "scout"; })[0] || {};
      return item("scout", "unit:scout", { vars: { cost: num(sc.cost || S.rules.units.scout.cost) } });
    case "settler": return item("settler", "unit:settler", { enter: function () { clearMap(); showItem(cap, "unit:settler"); } });
    case "tiles":        // the heads on the map, and what a Settler takes at this city's pace
      var ti = (S.cityInfo || []).filter(function (c) { return c.id === cap; })[0] || {},
          se = (ti.buildable || []).filter(function (x) { return x.id === "settler"; })[0] || {}, pays = cityPace(ti), costs = se.cost || S.rules.units.settler.cost;
      return Object.assign({ k: "tiles", tiles: [city.q + "," + city.r].concat(city.worked || [], ti.workable || []),
        vars: { city: city.name, prod: num(pays.rate), cards: num(pays.cards), cost: num(costs), left: num(cardsFor(ti, costs) || 0) },
        enter: function () { clearMap(); centerOnTile(city.q + "," + city.r); setWorkCity(cap); },
        extra: function (card) { card.appendChild(explain(richEl("p", null, "lesson.tiles.more"))); } }, next);
    case "cards1": case "cards2":
      return tab(L.step, "cities", ".city-card.open", Object.assign({ vars: { count: L.cards, city: city.name },
        enter: function () { activeCity = null; openCity = cap; guideTab("cities"); setPanel(true); renderCities(); } }, answer));
    case "earned":
      return tab("earned", "cities", ".city-card.open", Object.assign({ vars: { count: (L.earned || {}).count || L.cards }, noBody: true,
        enter: function () { activeCity = null; openCity = cap; guideTab("cities"); setPanel(true); renderCities(); },
        extra: function (card) { card.appendChild(earnedRows(L.earned || {}, city)); } }, next));
    case "research":
      return tab("research", "research", '.tech[data-tech="pottery"]', { enter: function () { if (workCity) setWorkCity(null); } });
    case "upkeep":
      return Object.assign({ k: "upkeep", el: function () { return document.querySelector("#yieldStrip .bar-item.y-land"); }, enter: clearMap,
        extra: function (card) {
          card.appendChild(upkeepSum());
          card.appendChild(explain(richEl("p", null, "lesson.upkeep.more")));
        } }, next);
    case "land":
      if (!landMode) return { k: "land", el: function () { return $("landBtn"); }, enter: clearMap };
      if (L.tile && on !== L.tile) return { k: "land_tile", tile: L.tile, enter: function () { centerOnTile(L.tile); } };
      return { k: "land_buy", el: sayTile("button.primary") };
    case "found":
      var u = (S.empire.units || []).filter(function (x) { return x.id === L.unit; })[0], at = u && u.q + "," + u.r;
      if (!u || !L.tile) return { k: "found_tile" };
      if (at !== L.tile)        // the player's own right-click sends it
        return { k: "found_tile", tile: L.tile, enter: function () { clearMap(); selectedUnit = u.id; renderHint(); centerOnTile(L.tile); },
          extra: function (card) { card.appendChild(richEl("p", "coach-more", "lesson.found_tile.more")); } };
      return { k: "found_city", el: sayTile("button.primary", true), enter: function () {
        var g = L.tile.split(","); selected = { q: +g[0], r: +g[1] }; selectedUnit = u.id; renderTileInfo(); renderHint(); draw(); } };
    case "win": return tab("win", "rivals", ".card", Object.assign({ enter: clearMap }, next));
    case "grow": return item("grow", "unit:settler", next);
    case "steady": return Object.assign({ k: "steady", el: function () { return $("mapDock"); }, enter: clearMap }, next);
    case "watch": return tab("watch", "rivals", ".race-standings", Object.assign({ enter: clearMap }, next));
    }
    // Lesson 2, "Show me where": three places for the plan you picked.
    var where = (L.aim || "science") + L.step.slice(-1);
    var shut = function () { closeTree(); if (landMode) setLandMode(false); };
    if (where === "science1") return item(where, "building:library", Object.assign({ enter: shut }, next));
    if (where === "science2") return Object.assign({ k: where, el: function () {
        return $("techTree").classList.contains("visible") && document.querySelector('#treeCanvas [data-id="precision_oncology"]'); },
      open: function () { openTree("precision_oncology"); clearPulse(); } }, next);
    if (where === "science3") return Object.assign({ k: where, el: function () { return $("techTree").classList.contains("visible") && $("trialStrip"); },
      open: function () { openTree(); clearPulse(); } }, next);
    if (where === "renown1") return item(where, "building:monument", Object.assign({ enter: shut }, next));
    if (where === "renown2") return item(where, "building:royal_gallery", Object.assign({ vars: { city: city.name } }, next));
    if (where === "renown3") return item(where, "unit:warrior", next);
    if (where === "frontier1") return Object.assign({ k: where, el: function () { return $("landBtn"); }, enter: clearMap }, next);
    if (where === "frontier2") return item(where, "building:survey_office", next);
    return Object.assign({ k: "frontier3", el: function () { return document.querySelector("#yieldStrip .bar-item.y-land"); }, enter: clearMap }, next);
  }

  var coach = null, placing = false;      // coach: { k, card, ring, walls, tries }

  // What the first cards earned, and what each thing is for.
  function earnedRows(got, city) {
    var box = el("div", "earned");
    [["prod", "prod"], ["food", "food"], ["sci", "science"], ["gold", "gold"]].forEach(function (k) {
      var row = el("div");
      row.appendChild(dot(k[0]));
      row.appendChild(el("b", null, "+" + num(got[k[1]] || 0)));
      row.appendChild(richEl("span", null, "lesson.earned." + k[1], { city: city.name, need: got.need || "" }));
      box.appendChild(row);
    });
    return box;
  }
  // Tonight's bill for your land against the gold you have.
  function upkeepSum() {
    var up = (S.land && S.land.upkeep) || { land: 0, fee: 0, gold: 0 }, fee = Math.ceil(up.fee), gold = Math.floor(up.gold), box = el("div", "up-sum");
    [["tonight", fee], ["have", gold], [fee > gold ? "short" : "over", Math.abs(fee - gold)]].forEach(function (k) {
      var row = el("div", k[0] === "short" ? "short" : null);
      row.appendChild(el("span", null, T("lesson.upkeep." + k[0], { tiles: num(up.land) })));
      row.appendChild(el("b", null, T("lesson.upkeep.gold", { gold: num(k[1]) })));
      box.appendChild(row);
    });
    return box;
  }

  function nodCoach() {
    if (!coach) return;
    var card = coach.card; card.classList.remove("nod"); void card.offsetWidth; card.classList.add("nod");
  }
  // The lesson's tile, while its Settler is still to be sent there.
  function lessonGoal() {
    var L = S && S.lesson, u = L && L.step === "found" && L.tile && pickedUnit();
    return u && u.id === L.unit && u.q + "," + u.r !== L.tile ? L.tile : null;
  }

  function dropCoach() {
    if (!coach) return;
    closeWord();
    [coach.card, coach.ring].concat(coach.walls).forEach(function (n) { n.remove(); });
    coach = null;
  }

  function buildCoach(L, s) {
    dropCoach();
    var card = el("div", "coach"), ring = el("div", "coach-ring"), walls = [0, 1, 2, 3].map(function () { return el("div", "coach-wall"); });
    card.appendChild(el("h3", null, T("lesson." + s.k + ".title", s.vars)));
    if (!s.noBody) card.appendChild(explain(richEl("p", null, "lesson." + s.k + ".body", s.vars)));
    if (s.extra) s.extra(card);
    var foot = el("div", "coach-foot"), dots = el("span", "coach-dots");
    for (var i = 0; i < L.total; i++) dots.appendChild(el("i", i <= L.at ? "on" : null));
    foot.appendChild(dots);
    foot.appendChild(button("plain", T("lesson.skip"), function () {
      if (L.n === 1) showCard("skip"); else lessonDo("stop");
    }));
    if (s.back) foot.appendChild(button("plain", T("lesson.back"), function () { lessonDo("back"); }));
    if (s.btn) {
      var go = button("go", s.btn, function () { go.disabled = true; s.run(); });
      foot.appendChild(go);
    }
    card.appendChild(foot);
    // A press anywhere else: the card gives a small nod, once.
    walls.forEach(function (w) {
      w.onmousedown = function (e) {
        e.preventDefault(); e.stopPropagation();
        nodCoach();
      };
    });
    walls.concat([ring, card]).forEach(function (n) { document.body.appendChild(n); });
    coach = { k: s.k + "|" + L.step + "|" + JSON.stringify(s.vars || 0) + (s.btn || ""), card: card, ring: ring, walls: walls, tries: 0 };
  }

  function placeCoach() {
    var L = S && S.lesson;
    if (!L || S.status !== "active" || LESSON_CARDS[L.step] || cardOpenNow) { dropCoach(); return; }
    if (placing) return;
    placing = true;
    try {
      var s = lessonStep(L), key = s.k + "|" + L.step + "|" + JSON.stringify(s.vars || 0) + (s.btn || ""), fresh = !coach || coach.k !== key;
      if (fresh) {
        buildCoach(L, s);
        if (s.enter) s.enter();
      }
      var node = s.el && s.el();
      if (s.el && !(node && node.offsetWidth) && s.open && coach.tries++ < 4) { s.open(); node = s.el(); fresh = true; }
      if (node && node.offsetWidth) {
        var home = node.closest(".tab-body");
        if (home) {
          var a = node.getBoundingClientRect(), b = home.getBoundingClientRect();
          if (fresh || a.top < b.top - 2 || (a.bottom > b.bottom + 2 && a.top > b.top + 30)) node.scrollIntoView({ block: a.height > b.height ? "start" : "nearest" });
        }
      }
      var r = s.tiles ? tilesShape(s.tiles) : s.tile ? tileShape(s.tile) : node && node.offsetWidth ? node.getBoundingClientRect() : null;
      if (r && node) {      // only the part of it that shows
        var box = node.closest(".tab-body,.tree-scroll,#treeScroll"), c = box && box.getBoundingClientRect();
        if (c) r = { left: Math.max(r.left, c.left), right: Math.min(r.right, c.right), top: Math.max(r.top, c.top), bottom: Math.min(r.bottom, c.bottom) };
      }
      setCoach(r, !!s.btn);
      if (fresh) [120, 420].forEach(function (ms) { setTimeout(placeCoach, ms); });      // once the list or map has settled
    } finally { placing = false; }
  }

  function tilesShape(keys) {
    var all = keys.map(tileShape).filter(Boolean), pick = function (f, k) { return f.apply(null, all.map(function (b) { return b[k]; })); };
    return all.length ? { left: pick(Math.min, "left"), right: pick(Math.max, "right"), top: pick(Math.min, "top"), bottom: pick(Math.max, "bottom") } : null;
  }
  // The card beside its target, on whichever side has room; in the middle without one.
  function setCoach(r, shutAll) {
    var W = window.innerWidth, H = window.innerHeight, card = coach.card, w = card.offsetWidth, h = card.offsetHeight, pad = 5, gap = 16, side = "", x, y;
    coach.ring.className = "coach-ring" + (r ? "" : " none");
    if (r) {
      var l = r.left - pad, t = r.top - pad, rr = r.right + pad, b = r.bottom + pad, mid = (t + b) / 2;
      coach.ring.style.cssText = "left:" + l + "px;top:" + t + "px;width:" + (rr - l) + "px;height:" + (b - t) + "px";
      var fits = { r: rr + gap + w < W - 8, l: l - gap - w > 8, d: b + gap + h < H - 8, u: t - gap - h > 8 };
      var order = rr > W * 0.7 ? ["l", "d", "u", "r"] : b - t < 60 && t < 60 ? ["d", "r", "l", "u"] : t > H * 0.75 ? ["u", "r", "l", "d"] : ["r", "l", "d", "u"];
      side = order.filter(function (k) { return fits[k]; })[0] || "";
      if (side === "r" || side === "l") { x = side === "r" ? rr + gap : l - gap - w; y = mid - 32; }
      else { x = l; y = side === "u" ? t - gap - h : side === "d" ? b + gap : H - h - 12; }
      if (!side) x = l > W / 2 ? 12 : W - w - 12;
    } else { x = (W - w) / 2; y = H * 0.36; }
    var x1 = Math.max(8, Math.min(W - w - 8, x)), y1 = Math.max(50, Math.min(H - h - 10, y));
    card.style.left = Math.round(x1) + "px"; card.style.top = Math.round(y1) + "px";
    card.setAttribute("data-side", side);
    if (r) {
      card.style.setProperty("--ay", Math.max(16, Math.min(h - 26, (r.top + r.bottom) / 2 - y1 - 6)) + "px");
      card.style.setProperty("--ax", Math.max(16, Math.min(w - 30, Math.min((r.left + r.right) / 2, r.left + 40) - x1)) + "px");
    }
    // Four walls around the hole; one over everything when the card has its own button.
    var walls = r && !shutAll ? [[0, 0, W, t], [0, b, W, H - b], [0, t, l, b - t], [rr, t, W - rr, b - t]] : [[0, 0, W, H], 0, 0, 0];
    coach.walls.forEach(function (n, i) {
      var q = walls[i] || [0, 0, 0, 0];
      n.style.cssText = "left:" + q[0] + "px;top:" + q[1] + "px;width:" + Math.max(0, q[2]) + "px;height:" + Math.max(0, q[3]) + "px";
    });
  }

  // -- cards in the middle of the screen ---------------------------------------
  // The welcome, the lessons' reading pages, the Advisor's settings and the help.
  var cardOpenNow = null, welcomed = false, asked = false, helpPage = 1;

  function showCard(name) {
    cardOpenNow = name;
    dropCoach();
    var box = $("helpCard");
    box.innerHTML = "";
    box.className = "help-card c-" + name;
    CARDS[name](box);
    $("tutorial").className = "overlay visible";
  }
  // The report form: what's typed, and what the page itself knows for its details.
  var report = { kind: "bug", text: "", details: true }, pageErrors = [];
  window.addEventListener("error", function (e) {
    if (e.message) pageErrors.push(e.message + (e.lineno ? " (line " + e.lineno + ")" : ""));
    pageErrors = pageErrors.slice(-3);
  });
  function pageView() {
    var v = { errors: pageErrors, screen: window.innerWidth + " by " + window.innerHeight + " at " + (Math.round((window.devicePixelRatio || 1) * 100) / 100) + "x" };
    try {
      var gl = V3 && V3.canvas.getContext("webgl2"), x = gl && gl.getExtension("WEBGL_debug_renderer_info");
      v.screen += ", " + (x ? gl.getParameter(x.UNMASKED_RENDERER_WEBGL) : gl ? "3D map" : "flat map");
    } catch (e) { /* fine without */ }
    if (S.status === "active" && S.map && selected) {
      var k = selected.q + "," + selected.r, t = S.map.tiles[k], u = (S.empire.units || []).filter(function (n) { return n.id === selectedUnit; })[0];
      v.selected = [t && t.terrain, t && t.improvement, (S.empire.cities || []).some(function (c) { return c.q === selected.q && c.r === selected.r; }) && "your city", u && u.type]
        .filter(Boolean).join(", ").replace(/_/g, " ") + " (" + k + ")";
    }
    return v;
  }
  function askDetails() { send({ action: "feedback_info", kind: report.kind, view: report.view }); }
  function openFeedback() {
    if (!report.busy) { report.error = null; report.open = false; report.rows = null; report.view = pageView(); }
    $("moreMenu").hidden = true;
    showCard("feedback");
    if (!report.busy) askDetails();
  }
  function closeCard() {
    if (!cardOpenNow) return;
    closeWord();
    cardOpenNow = null;
    $("tutorial").className = "overlay";
    if (S && S.status === "active") placeCoach();
  }
  function cardFoot(box, buttons) {
    var f = el("div", "help-foot");
    buttons.forEach(function (b, i) { f.appendChild(button(i === buttons.length - 1 ? "go" : "plain", b[0], b[1])); });
    box.appendChild(f);
    return f;
  }
  function startLesson(n, again) {
    closeCard();
    send({ action: "practice_start", lesson: n, fresh: !!again, name: myName() });
  }
  function leaveLesson() { closeCard(); send({ action: "practice", what: "end", quiet: true }); }
  function realGame() { return [T(S.parkedGame ? "lesson.to_real_back" : "lesson.to_real"), leaveLesson]; }
  function pictures(ids) {
    var p = el("div", "help-pics");
    ids.forEach(function (id) { var m = modelPic(id); if (m) p.appendChild(m); });
    return p;
  }

  var CARDS = {
    welcome: function (box) {
      box.appendChild(el("h2", null, T("welcome.title")));
      box.appendChild(el("p", "lead", T("welcome.body")));
      var g = el("div", "help-three");
      [1, 2, 3].forEach(function (n) {
        var d = el("div"), pic = el("span", "wel wel" + n);
        if (n === 1) { pic.appendChild(el("i", "fc back")); pic.appendChild(el("i", "fc", T("welcome.card"))); }
        if (n === 2) ["library", "settler", "monument"].forEach(function (id) { var m = modelPic(id); if (m) pic.appendChild(m); });
        if (n === 3) [["welcome.you", 68], ["welcome.rival", 41]].forEach(function (r, i) {
          var row = el("div", "wel-row"), bar = el("u");
          row.appendChild(el("b", null, T(r[0]))); row.appendChild(el("b", null, r[1] + "%"));
          bar.appendChild(el("s", i ? "other" : null)).style.width = r[1] + "%";
          pic.appendChild(row); pic.appendChild(bar);
        });
        d.appendChild(pic);
        d.appendChild(el("h4", null, T("welcome." + n + ".title")));
        d.appendChild(el("p", null, T("welcome." + n + ".body")));
        g.appendChild(d);
      });
      box.appendChild(g);
      cardFoot(box, [[T("welcome.skip"), function () { closeCard(); send({ action: "tutorial_done" }); }],
                     [T("welcome.show"), function () { startLesson(1); }]]);
    },
    done1: function (box) {
      box.appendChild(el("h2", null, T("lesson.first_done.title")));
      box.appendChild(el("p", "lead", T("lesson.first_done.body")));
      var d = el("div", "help-pairs");
      ["day", "visit", "stuck"].forEach(function (k) {
        d.appendChild(el("b", null, T("lesson.first_done." + k)));
        d.appendChild(el("span", null, T("lesson.first_done." + k + "_text")));
      });
      box.appendChild(d);
      cardFoot(box, [[T("lesson.keep"), function () { closeCard(); lessonDo("stop"); }], realGame(),
                     [T("lesson.to_plan"), function () { closeCard(); lessonDo("start", { n: 2 }); }]]);
    },
    done2: function (box) {
      box.appendChild(el("h2", null, T("lesson.plan_done.title")));
      box.appendChild(el("p", "lead", T("lesson.plan_done.body")));
      cardFoot(box, [realGame(), [T("lesson.play_on"), function () { closeCard(); lessonDo("stop"); }]]);
    },
    // A practice day's cards are done, or they pay less still.
    dayfull: function (box) {
      var D = S.practiceDay || {}, quarter = D.level === 2;
      function told() { closeCard(); lessonDo("told"); }
      box.appendChild(el("h2", null, T(quarter ? "practice.quarter" : "practice.full")));
      box.appendChild(el("p", "lead", T(quarter ? "practice.quarter_body" : "practice.full_body", { done: num(D.done), usual: num(D.usual) })));
      var up = S.land && S.land.upkeep, short = up ? Math.ceil(up.fee) - Math.floor(up.gold) : 0;
      var rows = waitingList().filter(function (x) { return x.kind || x.unit === "settler" || x.unit === "builder"; }).slice(0, 4);
      if (short > 0) rows.unshift({ kind: "gold", name: T("practice.short", { gold: num(short) }), why: T("practice.short_why") });
      if (rows.length) {
        var g = el("div", "day-todo");
        g.appendChild(el("h4", null, T("practice.before")));
        rows.forEach(function (x) {
          var b = el(x.go ? "button" : "div", "day-row" + (x.kind ? " y-" + x.kind : "")), words = el("span");
          b.appendChild(nextSign(x));
          words.appendChild(el("b", null, x.name));
          if (x.why) words.appendChild(el("small", null, x.why));
          b.appendChild(words);
          if (x.go) b.onclick = function () { told(); x.go(); };
          g.appendChild(b);
        });
        box.appendChild(g);
      }
      cardFoot(box, [[T("practice.go_on"), told], [T("lesson.next_day"), function () { told(); lessonDo("day"); }]]);
    },
    skip: function (box) {
      box.appendChild(el("h2", null, T("lesson.leave.title")));
      box.appendChild(el("p", "lead", T("lesson.leave.body")));
      cardFoot(box, [realGame(), [T("lesson.leave.practice"), function () { closeCard(); lessonDo("stop"); }],
                     [T("lesson.leave.stay"), closeCard]]);
    },
    choose: function (box) {
      box.appendChild(el("h2", null, T("lesson.choose.title")));
      box.appendChild(el("p", "lead", T("lesson.choose.body")));
      var g = el("div", "help-three cards"), pics = { science: ["library", "observatory"], renown: ["royal_gallery", "museum"], frontier: ["settler", "survey_office"] };
      ["science", "renown", "frontier"].forEach(function (a) {
        var d = el("div"), h = el("h4"), dl = el("dl");
        d.appendChild(pictures(pics[a]));
        h.appendChild(dot(AIM_KIND[a])); h.appendChild(document.createTextNode(STRATEGY_LABEL[a])); d.appendChild(h);
        d.appendChild(el("p", null, T("lesson.choose." + a + ".goal")));
        ["build", "spend", "watch"].forEach(function (k) {
          dl.appendChild(el("dt", null, T("lesson.choose." + k)));
          dl.appendChild(el("dd", null, T("lesson.choose." + a + "." + k)));
        });
        d.appendChild(dl);
        d.appendChild(button("pick", T("lesson.choose.learn_" + a), function () { lessonDo("aim", { aim: a }); }));
        g.appendChild(d);
      });
      box.appendChild(g);
      cardFoot(box, [[T("lesson.skip"), function () { closeCard(); lessonDo("stop"); }]]).firstChild.className = "plain";
    },
    plan: function (box) {
      var a = S.lesson.aim || "science", key = "lesson.plan." + a, h = el("h2", "with-dot");
      h.appendChild(dot(AIM_KIND[a])); h.appendChild(document.createTextNode(T(key + ".title")));
      box.appendChild(h);
      box.appendChild(el("p", "lead", T(key + ".body")));
      var g = el("div", "help-three cards");
      ["early", "middle", "finish"].forEach(function (k) {
        var d = el("div", null);
        d.innerHTML = markup(key + "." + k);
        d.insertBefore(el("b", "when", T("lesson.plan." + k)), d.firstChild);
        g.appendChild(d);
      });
      box.appendChild(g);
      var w = el("p", "watch-out");
      w.appendChild(el("b", null, T("lesson.plan.watch") + " "));
      w.appendChild(document.createTextNode(T(key + ".watch", { spy: S.rules.spySurcharge || 50, lead: (S.race || {}).renownLead || 1.5 })));
      box.appendChild(w);
      cardFoot(box, [[T("lesson.back"), function () { lessonDo("back"); }],
                     [T("lesson.plan.show"), function () { closeCard(); lessonDo("next", { step: "plan" }); }]]);
    },
    ask: function (box) {
      var A = S.advisor || {}, pick = A.mode || "full", aim = A.aim;
      // One slim switch: the choices side by side, the picked one filled in.
      function choose(items, on, set) {
        var g = el("div", "sw");
        g.setAttribute("role", "radiogroup");
        items.forEach(function (it) {
          var b = button("sw-b", null, function () { set(it.id); mark(it.id); });
          if (it.icon) b.appendChild(dot(it.icon));
          b.appendChild(el("span", null, it.name));
          b.setAttribute("role", "radio");
          b.setAttribute("data-id", it.id);
          g.appendChild(b);
        });
        function mark(id) {
          [].forEach.call(g.children, function (n) {
            var yes = n.getAttribute("data-id") === id;
            n.classList.toggle("on", yes);
            n.setAttribute("aria-checked", yes);
          });
        }
        mark(on);
        return g;
      }
      box.appendChild(el("h2", null, T(A.mode ? "advice.title" : "advice.ask")));
      var about = el("p", "ask-about", about1(pick)), aims = null;
      function about1(m) { return T("advice.mode." + m + (m === "full" && S.practice ? "_practice" : "_body")); }
      box.appendChild(choose(["full", "warn", "off"].map(function (m) { return { id: m, name: T("advice.mode." + m) }; }), pick, function (m) {
        pick = m;
        about.textContent = about1(m);
        if (aims) aims.classList.toggle("idle", m !== "full");
      }));
      box.appendChild(about);
      if (A.mode) {
        aims = el("div", "ask-aim" + (pick === "full" ? "" : " idle"));
        aims.appendChild(el("h4", null, T("advice.pick_aim")));
        aims.appendChild(choose(["science", "renown", "frontier"].map(function (a) { return { id: a, name: STRATEGY_LABEL[a], icon: AIM_KIND[a] }; }), aim, function (a) { aim = a; }));
        box.appendChild(aims);
      }
      cardFoot(box, [[T(A.mode ? "lesson.done" : "advice.start"), function () {
        closeCard();
        if (aim && aim !== A.aim) send({ action: "advisor", what: "aim", aim: aim });
        send({ action: "advisor", what: "mode", mode: pick });
      }]]);
    },
    // A bug report or an idea. What's typed is kept until it's sent.
    feedback: function (box) {
      if (report.sent) {
        report = { kind: "bug", text: "", details: true };
        box.appendChild(el("h2", null, T("feedback.sent")));
        cardFoot(box, [[T("lesson.done"), closeCard]]);
        return;
      }
      box.appendChild(el("h2", null, T("feedback.title")));
      var kinds = el("div", "sw"), area = el("textarea"), inc = el("div", "fb-inc");
      kinds.setAttribute("role", "radiogroup");
      ["bug", "idea", "other"].forEach(function (k) {
        var b = button("sw-b" + (k === report.kind ? " on" : ""), T("feedback." + k), function () {
          report.kind = k; report.error = null; report.rows = null; showCard("feedback"); askDetails();
        });
        b.setAttribute("role", "radio"); b.setAttribute("aria-checked", k === report.kind);
        kinds.appendChild(b);
      });
      box.appendChild(kinds);
      area.maxLength = 4000;
      area.placeholder = T("feedback.ask_" + report.kind);
      area.setAttribute("aria-label", area.placeholder);
      area.value = report.text;
      area.oninput = function () { report.text = area.value; go.disabled = !ready(); };
      box.appendChild(area);
      var sw = button("fb-sw" + (report.details ? " on" : ""), null, function () {
        report.details = !report.details; if (!report.details) report.open = false; showCard("feedback");
      });
      sw.setAttribute("role", "switch"); sw.setAttribute("aria-checked", report.details);
      sw.appendChild(el("i")); sw.appendChild(el("span", null, T("feedback.details")));
      inc.appendChild(sw);
      if (report.details) inc.appendChild(button("plain", T(report.open ? "feedback.hide" : "feedback.show"), function () {
        report.open = !report.open; showCard("feedback");
      }));
      box.appendChild(inc);
      if (report.open) {
        var list = el("div", "fb-list");
        (report.rows || []).forEach(function (r) { list.appendChild(el("b", null, r[0])); list.appendChild(el("span", null, r[1])); });
        box.appendChild(list);
      }
      if (report.error) box.appendChild(el("div", "fb-err", T(report.error === "many" ? "feedback.many" : "feedback.failed")));
      function ready() { return report.text.trim().length > 2 && !report.busy; }
      var foot = cardFoot(box, [[T("feedback.cancel"), closeCard],
                                [T(report.busy ? "feedback.sending" : report.error ? "feedback.again" : "feedback.send"), function () {
        if (!ready()) return;
        report.busy = true; report.error = null;
        send({ action: "feedback_send", kind: report.kind, message: report.text, details: report.details, view: report.view });
        showCard("feedback");
      }]]), go = foot.lastChild;
      go.disabled = !ready();
      area.disabled = !!report.busy;
      if (!report.busy) { area.focus(); area.selectionStart = area.selectionEnd = area.value.length; }
    },
    help: function (box) {
      var text = S.rules.text || {}, nav = el("div", "help-nav"), page = el("div", "help-page"), foot = el("div", "help-foot"), body = el("div", "help-body");
      nav.appendChild(el("b", null, T("help.title")));
      function show(n) {
        helpPage = n;
        nav.querySelectorAll("button").forEach(function (b, i) { b.classList.toggle("on", i === n - 1); });
        body.innerHTML = "<h2></h2>" + markup("help." + n + (S.scienceTrial && S.scienceTrial.unlocks && text["help." + n + ".body_068"] != null ? ".body_068" : ".body"));
        body.firstChild.textContent = T("help." + n + ".title");
        if (n === 1) body.querySelectorAll("li").forEach(function (li, i) { li.className = "res"; li.insertBefore(dot(["prod", "food", "sci", "gold", "culture"][i]), li.firstChild); });
        explain(body);
        closeWord();
        body.scrollTop = 0;
      }
      for (var i = 1; text["help." + i + ".title"] != null; i++) (function (n) {
        nav.appendChild(button(null, T("help." + n + ".title"), function () { show(n); }));
      })(i);
      foot.appendChild(button("plain", T("help.lesson"), function () { startLesson(1, true); }));
      foot.appendChild(button("plain", T("help.plan"), function () { startLesson(2); }));
      var x = button("help-x", "\u00d7", closeCard);
      x.setAttribute("aria-label", X("Close"));
      page.appendChild(body); page.appendChild(foot);
      box.appendChild(nav); box.appendChild(page); box.appendChild(x);
      show(helpPage);
    }
  };

  function aimChips(on, pick) {
    var d = el("div", "aim-chips");
    d.appendChild(el("span", null, T("advice.pick_aim")));
    ["science", "renown", "frontier"].forEach(function (a) {
      var b = button("chip-btn" + (a === on ? " on" : ""), null, function () {
        d.querySelectorAll("button").forEach(function (n) { n.classList.toggle("on", n === b); });
        pick(a);
      });
      b.appendChild(dot(AIM_KIND[a])); b.appendChild(document.createTextNode(STRATEGY_LABEL[a]));
      d.appendChild(b);
    });
    return d;
  }

  // Runs with every update from the game: the right card, coach and advice for now.
  function renderGuides() {
    var L = S.status === "active" ? S.lesson : null, want = L && LESSON_CARDS[L.step] ? (L.step === "done" ? "done" + L.n : L.step) : null;
    var was = $("game").getAttribute("data-lesson"), now = !L ? "" : L.n === 1 ? L.step : "plan";
    $("game").setAttribute("data-lesson", now);
    if (was !== now) fitBar();      // the bar has more or fewer things in it
    if (want) {
      if (cardOpenNow !== want || cardAim !== L.aim) { closeTree(); showCard(want); }
      cardAim = L.aim;
    } else if (/^(done|choose|plan|skip)/.test(cardOpenNow || "") && !(L && cardOpenNow === "skip")) closeCard();
    if (!L && !cardOpenNow && S.status === "active" && S.tutorialSeen && S.advisor && !S.advisor.mode && !asked &&
        !document.querySelector(".overlay.visible")) { asked = true; showCard("ask"); }
    if (S.practiceDay && S.practiceDay.tell && !cardOpenNow && !((S.empire || {}).popups || []).length &&
        !document.querySelector(".overlay.visible")) showCard("dayfull");
    renderAdvisor();
    placeCoach();
  }
  var cardAim = null;

  // Outside a game: nothing points at anything, and a first visit gets the welcome.
  function quietGuides() {
    dropCoach(); dropMarks();
    if (/^(done|choose|plan|skip|ask)/.test(cardOpenNow || "")) closeCard();
    asked = false;
  }
  function welcome() {
    if (S.tutorialSeen || welcomed) return;
    welcomed = true;
    showCard("welcome");
  }

  // -- the Advisor --------------------------------------------------------------
  // One next move and why (advisor.py), at the top left of the map. "Do it" sends
  // what your own click would; "Show me" opens the place and marks the tiles.
  var advFold = false, marks = null;
  try { advFold = localStorage.getItem("re_adv_fold") === "1"; } catch (e) {}

  function moveKey(m) { return m.kind + "|" + m.title; }

  function renderAdvisor() {
    var box = $("guideCard"), A = S.advisor, live = S.status === "active" && !S.lesson;
    if (wordOpen && box.contains(wordOpen.at)) closeWord();
    box.innerHTML = "";
    box.hidden = true;
    if (!live) { dropMarks(); return; }
    if (S.practice) {
      var bar = el("div", "practice-bar"), cards = button("go", T("lesson.answer", { count: 25 }), function () { cards.disabled = true; lessonDo("cards"); }),
          day = button("plain", T("lesson.next_day"), function () { day.disabled = true; lessonDo("day"); });
      cards.setAttribute("data-tip", T("lesson.answer_tip"));
      day.setAttribute("data-tip", T("lesson.day_tip"));
      var D = S.practiceDay;
      if (D) {
        var line = el("div", "practice-day");
        line.appendChild(el("b", null, T("practice.day", { day: D.day })));
        line.appendChild(el("span", null, T("practice.cards" + (D.level || ""), { done: num(D.done), usual: num(D.usual) })));
        bar.appendChild(line);
        if (D.level) { cards.className = "plain"; day.className = "go"; }      // a full day: on to the next
      }
      if (A && A.goal && !D.level && (A.moves || []).length) cards.className = "plain";      // the Advisor's move comes first
      var acts2 = el("div", "practice-acts");
      acts2.appendChild(cards); acts2.appendChild(day);
      bar.appendChild(acts2);
      box.appendChild(bar);
      box.hidden = false;
    }
    if (!A || !A.mode || A.mode === "off") { dropMarks(); return; }
    var main = (A.warn || [])[0] || (A.moves || [])[0] || null, list1 = !(A.warn || []).length && A.day1, G = A.goal;
    if (!main && !list1 && G) main = nextCards();       // the walkthrough always has a next thing
    if (!main && !list1) { dropMarks(); return; }       // nothing worth saying: no card
    if (marks && !(A.hints || []).concat(main || []).some(function (m) { return moveKey(m) === marks.key; })) dropMarks();
    box.hidden = false;
    var title = list1 ? T("advice.day1") : main.title;
    var card = el("div", "adv" + (main && main.warn ? " warn" : "") + (advFold ? " fold" : "")), head = el("div", "adv-head");
    head.appendChild(dot(main ? main.icon : "prod"));
    head.appendChild(el("b", null, T("advice.title")));
    if (advFold) head.appendChild(el("span", "adv-now", title));
    else {
      var aim = button("adv-aim", A.aim ? T("advice.aiming", { victory: T("advice.aim." + A.aim) }) : T("advice.no_aim"), function () { showCard("ask"); });
      aim.setAttribute("aria-label", T("advice.settings"));
      head.appendChild(aim);
    }
    var fold = button("adv-fold", null, function () {
      advFold = !advFold;
      try { localStorage.setItem("re_adv_fold", advFold ? "1" : "0"); } catch (e) {}
      renderAdvisor();
    });
    fold.innerHTML = '<svg viewBox="0 0 12 12"><path d="' + (advFold ? "M2.5 4.5 6 8l3.5-3.5" : "M2.5 7.5 6 4l3.5 3.5") + '"/></svg>';
    fold.setAttribute("aria-label", T(advFold ? "advice.unfold" : "advice.fold"));
    head.appendChild(fold);
    card.appendChild(head);
    box.appendChild(card);
    if (advFold) { head.onclick = function (e) { if (!e.target.closest("button")) fold.click(); }; return; }

    if (G) card.appendChild(goalBox(G));
    if (list1) {
      var top = el("div", "adv-day");
      top.appendChild(el("h3", null, title));
      top.appendChild(button("plain", T("advice.day1_hide"), function () { send({ action: "advisor", what: "day1" }); }));
      card.appendChild(top);
      list1.forEach(function (r) {
        // Where it's something in the game, the line itself shows you where.
        var hint = !r.done && (A.hints || []).filter(function (m) { return m.kind === r.id; })[0];
        var row = hint ? button("tick", null, function () { showMove(hint); }) : el("div", "tick" + (r.done ? " done" : ""));
        row.appendChild(el("i"));
        row.appendChild(el("span", null, T("advice.day1." + r.id, { city: ((S.empire.cities || [])[0] || {}).name || "" })));
        card.appendChild(row);
      });
      return;
    }
    card.appendChild(el("h3", null, title));
    if (main.why) card.appendChild(explain(el("p", null, main.why), true));
    var acts = el("div", "adv-acts");
    if (main.kind === "aim") {
      var chips = aimChips(null, function (a) { send({ action: "advisor", what: "aim", aim: a }); });
      chips.firstChild.remove();                        // the title has asked already
      card.appendChild(chips);
    } else if (main.wait) return;
    else acts.appendChild(button("go", T("advice.show"), function () { showMove(main); }));
    acts.appendChild(button("plain", T(main.warn ? "advice.ignore" : "advice.later"), function () {
      dropMarks();
      send({ action: "advisor", what: main.warn ? "ignore" : "later", key: main.key });
    }));
    if (main.key) card.appendChild(acts);
    else if (main.kind !== "aim") { acts.lastChild.remove(); card.appendChild(acts); }
  }

  // The goal a practice game is on, how far along it is, and the one just reached.
  function goalBox(G) {
    var box = el("div", "adv-goal"), top = el("div", "adv-goal-top"), bar = el("u");
    if (G.done) box.appendChild(el("div", "adv-goal-done", T("goal.done", { goal: T("goal." + G.done, { need: num(G.doneNeed) }) })));
    top.appendChild(el("span", null, T("goal.step", { at: G.at, total: G.total })));
    if (G.need > 1) top.appendChild(el("span", null, G.id === "trial" ? G.have + "%" : T("goal.count", { have: num(G.have), need: num(G.need) })));
    box.appendChild(top);
    box.appendChild(el("h3", null, T("goal." + G.id, { need: num(G.need) })));
    box.appendChild(explain(el("p", null, T("goal." + (G.why || G.id) + "_why")), true));
    if (G.need > 1) {
      bar.appendChild(el("s")).style.width = Math.min(100, 100 * G.have / G.need) + "%";
      box.appendChild(bar);
    }
    if (G.spy) box.appendChild(el("div", "adv-goal-extra", T("goal.spy")));
    return box;
  }
  // Everything is busy: the next cards, or the next day, are the next move.
  function nextCards() {
    var full = (S.practiceDay || {}).level;
    return { wait: true, kind: "wait", icon: full ? "gold" : "prod", title: T(full ? "goal.next_day" : "goal.cards"),
             why: T(full ? "goal.next_day_why" : "goal.cards_why") + (allDone().why && !full ? " " + allDone().why.replace(/\.?$/, ".") : "") };
  }

  function showMove(m) {
    var w = m.show || {}, tiles = w.tiles || [];
    dropMarks();
    if (w.unit) { selectedUnit = w.unit; }
    if (w.item) {
      var row = showItem(w.city, w.item);
      if (row) { row.scrollIntoView({ block: "center" }); pulse(row, '#tab-cities [data-item="' + w.item + '"]'); }
    } else if (w.works && w.city) {
      guideTab("cities"); setPanel(true);
      if (openCity !== w.city) setOpenCity(w.city);
      if (!worksOpen) setWorksOpen(true);
      var sel = '#tab-cities .card[data-city="' + w.city + '"] .works-box', box = document.querySelector(sel);
      if (box) { box.scrollIntoView({ block: "center" }); pulse(box, sel); }
    } else if (w.city) {
      guideTab("cities"); setPanel(true); setOpenCity(w.city);
    } else if (w.tech) {
      // Its line in the side panel; the whole tree only for one further off.
      guideTab("research"); setPanel(true);
      var ts = '#panel [data-tech="' + w.tech + '"]', line = document.querySelector(ts);
      if (line && line.offsetWidth) { line.scrollIntoView({ block: "center" }); pulse(line, ts); }
      else openTree(w.tech);
    }
    else if (w.prize) { prizeOpen = true; renderPrize(); }
    else if (w.trial) { openTree(); pulse($("trialStrip").querySelector(".open") || $("trialStrip"), "#trialStrip .open"); }
    else if (w.race) guideTab("rivals");
    else if (w.spies) openEspionage();
    if (w.land && !landMode) setLandMode(true);
    if (tiles.length) {
      var goer = w.unit && ((S.empire && S.empire.units) || []).filter(function (u) { return u.id === w.unit; })[0];
      var there = goer && goer.q + "," + goer.r === tiles[0];
      // Already there: what it can do comes up. Otherwise the mark says how to send it.
      if (!w.item) { selected = there ? { q: goer.q, r: goer.r } : null; renderTileInfo(); renderHint(); }
      marks = { key: moveKey(m), tiles: tiles, label: [w.label, goer && !there ? T("move.mark") : ""].filter(Boolean).join(" \u00b7 ") };
      centerOnTile(tiles[0]);
      placeMarks();
    }
  }

  function dropMarks() {
    marks = null;
    var n = $("advMarks");
    if (n) n.remove();
  }

  // White outlines over the tiles the Advisor means, kept in place as the map moves.
  function placeMarks() {
    if (!marks) return;
    var n = $("advMarks"), wrap = $("mapWrap"), o = wrap.getBoundingClientRect();
    if (!n) { n = el("div", "adv-marks"); n.id = "advMarks"; wrap.appendChild(n); }
    var svg = "", label = "";
    marks.tiles.forEach(function (k, i) {
      var s = tileShape(k);
      if (!s) return;
      svg += '<polygon points="' + s.pts.map(function (p) { return (p[0] - o.left).toFixed(1) + "," + (p[1] - o.top).toFixed(1); }).join(" ") + '"/>';
      if (!i) label = '<b style="left:' + ((s.left + s.right) / 2 - o.left).toFixed(1) + "px;top:" + (s.top - o.top - 8).toFixed(1) + 'px"></b>';
    });
    n.innerHTML = "<svg>" + svg + "</svg>" + (marks.label ? label : "");
    if (n.lastChild.tagName === "B") n.lastChild.textContent = marks.label;
  }

  // Bound before every other key handler: they'd have shut it by the time this looked.
  function bindEscape() {
    // Noted before anything acts on it: is there something here for Escape to shut?
    // If not, it leaves full screen or closes the window (_on_escape in __init__.py).
    window.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      var lesson = S && S.lesson && S.status === "active", typing = /^(INPUT|TEXTAREA|SELECT)$/.test((e.target || {}).tagName || "");
      RE.escUsed = !!(wordOpen || march || !$("news").hidden || !$("settings").hidden || landOver() || typing || (!lesson &&
        (document.querySelector(".overlay.visible") || pickSite || workCity || (panelOpen && S && S.status === "active"))));
    }, true);
  }

  function bindGuides() {
    $("helpBtn").onclick = function () { showCard("help"); };
    $("feedbackBtn").onclick = $("feedbackBtn2").onclick = openFeedback;
    $("thumbBtn").onclick = $("resThumbBtn").onclick = function () { send({ action: "thumbs_up" }); };
    $("tutorialBtn2").onclick = function () { showCard("help"); };
    $("tutorial").onmousedown = function (e) { if (e.target === $("tutorial") && cardOpenNow === "help") closeCard(); };
    window.addEventListener("resize", function () { placeCoach(); placeMarks(); });
    $("treeScroll").addEventListener("scroll", function () { if (coach) placeCoach(); });
    $("treeClose").onclick = closeTree;
    document.querySelectorAll(".tree-key .k").forEach(function (k) {
      var i = k.querySelector(".strategy-dot"), v = i && i.className.replace(/strategy-dot|\s/g, "");
      if (!v) { k.innerHTML = ""; k.appendChild(bulb(true)); k.appendChild(document.createTextNode(X("Insight found"))); k.appendChild(el("span", "long", X("(cheaper)"))); return; }
      k.classList.add("pickable"); k.appendChild(el("span", "long way", "path"));
      k.onclick = function () { var c = $("treeCanvas"), on = c.getAttribute("data-show") !== v; if (on) c.setAttribute("data-show", v); else c.removeAttribute("data-show"); document.querySelectorAll(".tree-key .k").forEach(function (o) { o.classList.toggle("on", on && o === k); }); };
    });
    window.addEventListener("resize", function () { if ($("techTree").className.indexOf("visible") !== -1) renderTechTree(); });
    $("treeEarlier").onclick = function () {
      var sc = $("treeScroll");
      sc.scrollBy({ left: -Math.max(240, sc.clientWidth * 0.7), behavior: "smooth" });
    };
    $("treeLater").onclick = function () {
      var sc = $("treeScroll");
      sc.scrollBy({ left: Math.max(240, sc.clientWidth * 0.7), behavior: "smooth" });
    };
    // A mouse wheel scrolls the tree sideways. Only a purely vertical wheel: a
    // trackpad's swipe has its own sideways part, and its little up-and-down
    // drift (at the end of a swipe, say) pulled the tree back from its right edge.
    $("treeScroll").addEventListener("wheel", function (e) {
      var sc = e.currentTarget;
      if (e.deltaX === 0 && e.deltaY !== 0 && sc.scrollHeight <= sc.clientHeight + 2 &&
          sc.scrollWidth > sc.clientWidth) {
        sc.scrollLeft += e.deltaY;
        e.preventDefault();
      }
    }, { passive: false });
    $("techTree").onclick = function (e) { if (e.target === $("techTree")) closeTree(); };
    $("espionage").onclick = function (e) { if (e.target === $("espionage")) closeEspionage(); };
    $("espClose").onclick = closeEspionage;
    $("kit").onclick = function (e) { if (e.target === $("kit")) closeKit(); };
    document.addEventListener("keydown", function (e) {
      if (S && S.lesson && S.status === "active") return;      // a lesson is steered by its cards
      if (e.key === "Escape") {
        // Escape shuts whatever is on top; the side panel when nothing else is open.
        var over = document.querySelector(".overlay.visible") || pickSite || workCity;
        if (!over && panelOpen && !/^(INPUT|TEXTAREA|SELECT)$/.test((e.target || {}).tagName || "")) setPanel(false);
        if (cardOpenNow === "help" || cardOpenNow === "feedback") closeCard();
        closeTree(); closeEspionage(); closeConfirm(); closeKit(); if (workCity) setWorkCity(null);
        if (pickSite) stopPlacing();
      }
      // Y shows or hides every tile's yields.
      if ((e.key === "y" || e.key === "Y") && !e.ctrlKey && !e.metaKey && !e.altKey && S && S.map &&
          !/^(INPUT|TEXTAREA)$/.test((e.target || {}).tagName || "")) {
        setYieldView(!yieldView);
      }
      // Ctrl/Cmd+Z takes back the last move, while the Undo button is offered.
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && (e.key === "z" || e.key === "Z") &&
          S && S.undoMove && !/^(INPUT|TEXTAREA)$/.test((e.target || {}).tagName || "")) {
        e.preventDefault();
        send({ action: "undo_move" });
      }
    });
  }

  function bindSegs() {
    document.querySelectorAll(".seg").forEach(function (seg) {
      seg.querySelectorAll("button").forEach(function (b) {
        b.onclick = function () {
          setSeg(seg, b.dataset.v);
          if (["botLevel", "gameDays", "gameVisibility"].indexOf(seg.id) !== -1) syncNewGame();
        };
      });
    });
  }

  function setSeg(seg, v) {
    seg.setAttribute("data-value", v);
    seg.querySelectorAll("button").forEach(function (x) {
      x.className = x.dataset.v === String(v) ? "on" : "";
    });
  }

  function segValue(id) { return +$(id).getAttribute("data-value"); }
  function segText(id) { return $(id).getAttribute("data-value"); }

  function computerLabel(level) {
    var names = said({ easy: "Easy", normal: "Normal", hard: "Hard" });
    return T("lobby.computer_tag", { level: names[level] || level });
  }

  // -- what's new ------------------------------------------------------------------
  // A full page once after an update (S.news, from updates.py), over whatever is
  // open; again from the menu or the start page, with every earlier update behind it.
  var newsNow = null, newsOld = false, newsDone = false;

  function newsPart(r) {
    var cols = el("div", "nw-cols"), n = 0;
    ["new", "balance", "better"].forEach(function (part) {
      if (!(r[part] || []).length) return;
      var box = el("section", "hm-panel");
      box.appendChild(el("h3", null, T("updates." + part)));
      r[part].forEach(function (x) {
        var row = el("div", part === "balance" ? "nw-row" : "nw-note");
        if (part === "balance") {
          row.appendChild(document.createTextNode(x[0]));
          var v = el("span");
          if (x[1]) { v.appendChild(document.createTextNode(x[1])); v.appendChild(el("i", null, "\u2192")); }
          v.appendChild(el("b", null, x[2]));
          row.appendChild(v);
        } else {
          row.appendChild(el("b", null, x[0]));
          if (x[1]) row.appendChild(el("p", null, x[1]));
        }
        box.appendChild(row);
      });
      cols.appendChild(box);
      n++;
    });
    cols.setAttribute("data-n", n);
    return cols;
  }

  function newsList() { return (S.rules && S.rules.updates) || []; }

  function renderNews() {
    var body = $("newsBody"), all = newsList().filter(function (r) { return r.version !== newsNow.version; });
    body.innerHTML = "";
    if (newsOld) all.forEach(function (r) {
      body.appendChild(el("h3", "nw-ver", T("updates.version", { version: r.version })));
      body.appendChild(newsPart(r));
    });
    else body.appendChild(newsPart(newsNow));
    $("news").classList.toggle("old", newsOld);
    $("newsTitle").textContent = T(newsOld ? "updates.earlier" : "updates.title");
    $("newsVer").textContent = newsOld ? "" : T("updates.version", { version: newsNow.version });
    $("newsOld").textContent = T(newsOld ? "updates.back" : "updates.earlier");
    $("newsOld").style.visibility = all.length ? "" : "hidden";
    body.scrollTop = 0;
    fitNews();
  }

  // Too much for the window: a smaller title first, and then the notes scroll.
  function fitNews() {
    var page = $("news").querySelector(".nw"), body = $("newsBody");
    if ($("news").hidden) return;
    page.classList.remove("tight");
    if (newsOld || body.scrollHeight > body.clientHeight + 1) page.classList.add("tight");
  }

  function openNews(r) {
    newsNow = r || newsList()[0];
    if (!newsNow) return;
    newsOld = false;
    $("moreMenu").hidden = true;
    $("news").hidden = false;
    renderNews();
    $("newsOk").focus({ preventScroll: true });
  }

  function closeNews() {
    $("news").hidden = true;
    if (S.news && !newsDone) { newsDone = true; send({ action: "news_seen" }); }
  }

  function bindNews() {
    $("newsBtn").onclick = $("newsBtn2").onclick = function () { openNews(); };
    $("newsOk").onclick = closeNews;
    $("newsOld").onclick = function () { newsOld = !newsOld; renderNews(); };
    window.addEventListener("resize", fitNews);
    // Its own keys come first, and none reach the map or the cards underneath.
    window.addEventListener("keydown", function (e) {
      if ($("news").hidden) return;
      e.stopPropagation();
      if (e.key === "Escape") { if (newsOld) { newsOld = false; renderNews(); } else closeNews(); }
      else if (e.key === "Tab") {
        e.preventDefault();
        (document.activeElement === $("newsOk") && $("newsOld").style.visibility === "" ? $("newsOld") : $("newsOk")).focus();
      }
    }, true);
  }

  // -- settings --------------------------------------------------------------------
  // Everything there is to choose, on one page from the start page or a game's menu.
  // Each choice counts straight away. What to aim for stays on the Advisor's own card.
  var menuOpen = "", setSeen = "";

  function setting(name, value) { S.settings[name] = value; send({ action: "setting", name: name, value: value }); renderSettings(); }

  function renderSettings(force) {
    var body = $("setBody"), P = S.settings || {}, L = (S.rules || {}).language || {}, flat = flatMap(), mode = P.advisor || "full";
    // The state comes every few seconds: draw again only when a choice or the words changed.
    var now = JSON.stringify([P, L.now, L.chosen, flat, no3d, window.RE_MAPSTYLE, menuOpen, S.practice]), had = (document.activeElement || {}).id || "";
    if (!force && now === setSeen) return;
    setSeen = now;
    body.innerHTML = "";

    function group(key) { body.appendChild(el("h3", "st-g", T(key))); return body.appendChild(el("section", "hm-panel hm-rows")); }
    function row(box, name, note, control) {
      var r = box.appendChild(el("div", "hm-r")), t = r.appendChild(el("div"));
      t.appendChild(el("h3", null, name));
      if (note) t.appendChild(el("p", null, note));
      control.setAttribute("aria-label", name);
      r.appendChild(control);
    }
    function pick(id, items, on, set, cls) {
      var g = el("div", cls || "seg");
      g.setAttribute("role", "radiogroup");
      items.forEach(function (it) {
        var b = button(it.id === on ? "on" : "", null, function () { if (it.id !== on || it.again) set(it.id); });
        b.id = id + it.id; b.disabled = !!it.off;
        if (it.label) { b.setAttribute("aria-label", it.label); b.appendChild(el("i", it.id)); } else b.textContent = it.name;
        b.setAttribute("role", "radio"); b.setAttribute("aria-checked", it.id === on);
        g.appendChild(b);
      });
      return g;
    }
    function toggle(id, on, set) {
      var b = button("st-on" + (on ? " on" : ""), null, function () { set(!on); });
      b.id = id; b.appendChild(el("i"));
      b.setAttribute("role", "switch"); b.setAttribute("aria-checked", on);
      return b;
    }
    // A list that opens under its button. names: id -> what it's called.
    function menu(id, title, names, on, set) {
      var box = el("div", "st-lang"), open = menuOpen === id;
      var top = box.appendChild(button("st-pick", null, function (e) { e.stopPropagation(); menuOpen = open ? "" : id; renderSettings(); }));
      top.id = id;
      top.appendChild(el("span", null, names[on] || names[Object.keys(names)[0]]));
      top.insertAdjacentHTML("beforeend", '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6l4 4 4-4"/></svg>');
      top.setAttribute("aria-label", title); top.setAttribute("aria-haspopup", "true"); top.setAttribute("aria-expanded", open);
      if (open) {
        var list = box.appendChild(pick(id + "_", Object.keys(names).map(function (k) { return { id: k, name: names[k], again: true }; }), on, function (k) {
          menuOpen = "";
          if (k !== on) set(k);
          renderSettings();
          $(id).focus({ preventScroll: true });
        }, "st-list"));
        if (id === "setLang") [].forEach.call(list.children, function (b) { if (b.id !== "setLang_auto") b.lang = b.id.slice(8); });
      }
      return box;
    }
    function languages() {
      var names = { auto: T("language.auto") };
      Object.keys(L.all || {}).forEach(function (k) { names[k] = L.all[k]; });
      return menu("setLang", T("language.title"), names, L.chosen, function (k) { send({ action: "language", code: k }); });
    }

    var game = group("settings.game"), anki;
    row(game, T("mapview.title"), T(no3d ? "mapview.cant" : "settings.map_note"),
        pick("setMap_", [{ id: "full", name: T("mapview.full"), off: no3d }, { id: "strategy", name: T("mapview.strategy") }], flat ? "strategy" : "full",
             function (v) { setStrategy(v === "strategy"); renderSettings(); }));
    if (!flat && !(V3 && !V3.R.paints())) {
      var looks = {};
      ["original", "hires", "watercolor", "parchment", "woodblock", "night"].forEach(function (k) { looks[k] = T("mapstyle." + k); });
      row(game, T("mapstyle.title"), "", menu("setStyle", T("mapstyle.title"), looks, window.RE_MAPSTYLE || "original", setMapStyle));
    }
    row(game, T("advice.title"), T(mode === "off" ? "settings.advisor_off" : "advice.mode." + mode + (mode === "full" && S.practice ? "_practice" : "_body")),
        pick("setAdv_", ["full", "warn", "off"].map(function (m) { return { id: m, name: T("advice.mode." + m), again: !P.advisor }; }), mode,
             function (m) { P.advisor = m; send({ action: "advisor", what: "mode", mode: m }); renderSettings(); }));
    row(game, T("language.title"), "", languages());

    anki = group("settings.anki");
    row(anki, T("settings.review"), T("settings.review_note"), toggle("setReview", P.review, function (on) { setting("review", on); }));
    if (P.review && !P.inside) row(anki, T("settings.position"), "",
        pick("setPos_", ["bottom-left", "bottom-right", "top-left", "top-right"].map(function (c) { return { id: c, label: X(c.replace("-", " ")) }; }), P.corner,
             function (c) { setting("corner", c); }, "st-pos"));
    row(anki, T("settings.home"), T("settings.home_note"), toggle("setHome", P.home, function (on) { setting("home", on); }));

    if (had && $(had) && $("settings").contains($(had))) $(had).focus({ preventScroll: true });
  }

  function openSettings() {
    closeWord();
    $("moreMenu").hidden = true;
    menuOpen = "";
    $("settings").hidden = false;
    renderSettings(true);
    $("setBack").focus({ preventScroll: true });
  }

  function bindSettings() {
    $("settingsBtn").onclick = $("settingsBtn2").onclick = openSettings;
    $("setBack").onclick = function () { $("settings").hidden = true; };
    $("settings").addEventListener("click", function () { if (menuOpen) { menuOpen = ""; renderSettings(); } });
    // Like What's new: its keys come first, and none reach what's underneath.
    window.addEventListener("keydown", function (e) {
      if ($("settings").hidden || !$("news").hidden) return;
      e.stopPropagation();
      if (e.key === "Escape") { if (menuOpen) { var was = menuOpen; menuOpen = ""; renderSettings(); $(was).focus({ preventScroll: true }); } else $("settings").hidden = true; }
      else if (e.key === "Tab") {
        var all = [].filter.call($("settings").querySelectorAll("button"), function (b) { return !b.disabled; }), at = all.indexOf(document.activeElement);
        e.preventDefault();
        all[(at + (e.shiftKey ? -1 : 1) + all.length) % all.length].focus();
      }
    }, true);
  }

  // -- the start page ------------------------------------------------------------
  // Three pages in one screen: home, a new game, joining one. Which one is open
  // and what's been picked live here, so the 5-second state push changes neither.
  var lobbyAt = "hmHome", friends = 0, bots = 2, naming = false, lobbyBusy = false, addAt = -1;

  function myName() {
    return ($("playerName").value || "").trim() || (S && S.name) || X("Player");
  }

  function openLobby(id) {
    lobbyAt = id;
    ["hmHome", "hmNew", "hmJoin"].forEach(function (p) { $(p).hidden = p !== id; });
    $("lobby").setAttribute("data-at", id === "hmHome" ? "home" : "sub");
    $("lobby").querySelector(".hm").scrollTop = 0;
  }

  function seatRow(color, name, right) {
    var row = el("div", "hm-seat" + (color ? "" : " none")), dot = el("i", "hm-dot");
    if (color) dot.style.background = color;
    row.appendChild(dot);
    row.appendChild(el("span", null, name));
    if (right) row.appendChild(el("em", null, right));
    return row;
  }

  function levelName(level) { return T("new." + (level || "normal")); }

  // -- choosing a country ----------------------------------------------------------
  // One page used four ways: for a new game, on the way into one, from the waiting room,
  // and over a game ("game"), to look and unlock, where there's nothing to pick. The server says which countries are taken or closed to you (S.countries).
  var LANDS = ["Greece", "Korea", "China", "India", "Germany", "United Kingdom", "France", "Egypt", "Italy", "Japan", "Mexico", "Russia", "United States", "Norway", "Turkey", "Morocco", "Peru", "Netherlands", "Canada", "Iran"];
  var land = null, landAt = null, landPick = null, landSig = "";     // land: for your next game (null: dealt at random)

  function landTable() { return (S && S.rules && S.rules.specials) || null; }
  function landPic(name) {
    var i = LANDS.indexOf(name), pic = el("i", "ld-pic");
    pic.style.backgroundPosition = (i % 5) * 25 + "% " + Math.floor(i / 5) * 100 / 3 + "%";
    return pic;
  }
  function landNews() { return landAt && S.countries && S.countries["for"] === landAt.code ? S.countries : null; }
  function openLands(how, code) {
    landAt = { how: how, code: code || "" };
    landPick = how === "wait" ? (rosterMe() || {}).country : how === "game" ? landMine() : land;
    landSig = "";
    S.countries = null;
    send({ action: "list_countries", code: landAt.code });
    renderLands();
    showScreen("lands");
    $("lands").querySelector(".hm").scrollTop = 0;
  }
  function closeLands() {
    var how = landAt && landAt.how;
    landAt = null;
    shop = null; clearInterval(shopTimer); shopTimer = 0;
    $("landAsk").hidden = true; shopSig = "";
    showScreen(how === "game" ? "game" : how === "wait" ? "waiting" : "lobby");
  }
  function landOver() { return !!landAt && landAt.how === "game"; }
  function landMine() { var n = (S.empire || {}).country || (rosterMe() || {}).country; return (landTable() || {})[n] ? n : null; }
  function rosterMe() { return (S.rivals || []).filter(function (p) { return p.uid === S.uid; })[0]; }
  function landFree(name) {
    var news = landNews() || {};
    return !(news.taken || {})[name] && (news.locked || []).indexOf(name) < 0;
  }
  function playLand(name) {
    var at = landAt;
    if (at.how === "wait") {
      if (!name) { var left = LANDS.filter(landFree); name = left[Math.floor(Math.random() * left.length)]; }
      lobbyBusy = true;
      send({ action: "choose_country", country: name });
      closeLands();
      renderWaiting2();
      return;
    }
    land = name;
    closeLands();
    if (at.how === "join") sendJoin(at.code); else syncNewGame();
  }
  function landLocked(name) { return ((landNews() || {}).locked || []).indexOf(name) >= 0; }
  function renderLands() {
    var news = landNews(), table = landTable(), box = $("landGrid"), side = $("landSide");
    if (!landAt || !table) return;
    if (news && news.error) return closeLands();
    if (news && news.choose === false) { landAt = null; showScreen("lobby"); return sendJoin(news["for"]); }    // a game that only names cities
    var all = LANDS.filter(function (n) { return table[n]; }).sort(function (a, b) {
      return !!table[a].paid - !!table[b].paid || X(a).localeCompare(X(b));      // the free ones first
    });
    if (news && !landPick) landPick = all.filter(landFree)[0] || all[0];
    $("landRandom").disabled = !news;
    $("landRandom").hidden = landOver();
    $("landTitle").textContent = T(landOver() ? "land.countries" : "land.title");
    renderShop();
    var sig = JSON.stringify([news, landPick, langNow(), landAt.how]);
    if (sig === landSig) return;
    landSig = sig;
    var held = box.contains(document.activeElement);
    box.innerHTML = side.innerHTML = "";
    all.forEach(function (name) {
      var who = ((news || {}).taken || {})[name], card = el("button", "ld-cell" + (name === landPick ? " on" : "") + (landFree(name) ? "" : " off"));
      card.setAttribute("aria-pressed", name === landPick);
      card.appendChild(landPic(name));
      card.appendChild(el("b", null, X(name)));
      if (who) card.appendChild(el("em", null, who));
      else if (landLocked(name)) { var lock = el("i", "ld-lock"); lock.innerHTML = LOCK_SVG; lock.title = T("land.locked"); card.appendChild(lock); }
      card.onclick = function () { landPick = name; renderLands(); };
      box.appendChild(card);
      if (held && name === landPick) card.focus();
    });
    if (!landPick) return;
    var spec = table[landPick], taken = ((news || {}).taken || {})[landPick], row, list = el("div", "ld-things"), foot = el("div", "ld-foot"), go = el("button", "hm-btn main");
    side.appendChild(landPic(landPick));
    side.appendChild(el("h3", null, X(landPick)));
    side.classList.toggle("three", spec.own.length > 1);
    spec.own.forEach(function (x) {
      row = el("div", "ld-own");
      var src = (window.MODEL_PICS || {})[x.id], pic = x.kind === "power" ? kitSign(x.id) : el("img");
      if (x.kind !== "power") { pic.src = src || ""; pic.alt = ""; pic.draggable = false; }
      row.appendChild(pic);
      var t = el("div");
      t.appendChild(el("b", null, x.name));
      if (spec.own.length > 1) t.appendChild(yieldText(el("p"), x.desc));
      row.appendChild(t);
      list.appendChild(row);
      if (spec.own.length === 1) list.appendChild(yieldText(el("p"), x.desc));
    });
    side.appendChild(list);
    foot.appendChild(go);
    if (!taken && landLocked(landPick)) {
      var free = news.shop && news.shop.free;
      go.textContent = free ? T("land.unlock_free") : news.shop ? T("land.unlock", { price: news.shop.price }) : T("land.locked");
      go.disabled = !news.shop;
      go.onclick = free ? claimLand : openShop;
      if (free) foot.appendChild(el("p", null, T("land.beta")));
    } else if (landOver()) {
      foot.removeChild(go);
      if (news) foot.appendChild(el("p", null, T(landPick === landMine() ? "land.now" : "land.next")));
    } else {
      go.id = "landPlay";
      go.textContent = taken ? T("land.taken", { player: taken }) : T("land.play", { country: X(landPick) });
      go.disabled = !news || !!taken;
      go.onclick = function () { playLand(landPick); };
    }
    side.appendChild(foot);
  }

  // Unlocking a country. The server alone says what's open; this asks and shows.
  var LOCK_SVG = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="7" width="10" height="7" rx="1.6"/><path d="M5.2 7V5a2.8 2.8 0 0 1 5.6 0v2"/></svg>';
  var shop = null, shopSig = "", shopTimer = 0;      // {step: buy | wait | got, or free: nothing to pay, so nothing to show until it's open, item, was: locked when it opened, got}
  function openShop() {
    shop = { step: "buy", item: landPick, name: landPick, was: landNews().locked.slice() };
    shopSig = "";
    renderShop();
  }
  function claimLand() {
    shop = { step: "free", item: landPick, name: landPick, was: landNews().locked.slice() };
    send({ action: "buy_country", item: landPick });
  }
  function closeShop() { shop = null; clearInterval(shopTimer); shopTimer = 0; renderShop(); }
  function askAgain() {      // has it been paid? for a quarter of an hour
    var left = 180;
    clearInterval(shopTimer);
    shopTimer = setInterval(function () {
      if (!shop || !landAt || shop.step !== "wait" || !left--) { clearInterval(shopTimer); shopTimer = 0; return; }
      send({ action: "list_countries", code: landAt.code, quiet: true });
    }, 5000);
  }
  function renderShop() {
    var box = $("landAsk"), news = landNews();
    if (shop && (!landAt || !news)) { shop = null; clearInterval(shopTimer); shopTimer = 0; }
    if (shop && shop.step !== "got") {
      var got = shop.was.filter(function (n) { return news.locked.indexOf(n) < 0; });
      if (got.length) { shop.step = "got"; shop.got = got; landPick = got.indexOf(shop.name) >= 0 ? shop.name : got[0]; }
    }
    box.hidden = !shop || shop.step === "free";
    var sig = shop ? JSON.stringify([shop, langNow()]) : "";
    if (sig === shopSig) return;
    shopSig = sig;
    box.innerHTML = "";
    if (box.hidden) return;
    var card = el("div", "ld-ask hm-panel"), row = el("div", "ld-acts"), many = shop.was.length, go;
    function button(words, main, fn) { var b = el("button", "hm-btn" + (main ? " main" : ""), words); b.onclick = fn; row.appendChild(b); return b; }
    function offer(name, price, id) {
      var b = el(id ? "button" : "div", "ld-offer" + (id && shop.item === id ? " on" : ""));
      if (name) b.appendChild(landPic(name));
      else { var pile = el("div", "ld-pile"); shop.was.filter(function (n) { return n !== shop.name; }).slice(0, 3).forEach(function (n) { pile.appendChild(landPic(n)); }); b.appendChild(pile); }
      b.appendChild(el("b", null, name ? X(name) : T("land.all", { count: many })));
      b.appendChild(el("strong", null, price));
      if (id) { b.setAttribute("aria-pressed", shop.item === id); b.onclick = function () { shop.item = id; renderShop(); }; }
      card.appendChild(b);
    }
    card.setAttribute("role", "dialog");
    if (shop.step === "buy") {
      card.appendChild(el("h3", null, T("land.unlock_name", { country: X(shop.name) })));
      offer(shop.name, news.shop.price, shop.name);
      if (many > 1) offer(null, news.shop.all, "all");
      button(T("land.cancel"), false, closeShop);
      go = button(T("land.browser"), true, function () { send({ action: "buy_country", item: shop.item }); shop.step = "wait"; renderShop(); askAgain(); });
    } else if (shop.step === "wait") {
      card.appendChild(el("h3", null, T("land.finish")));
      card.appendChild(el("p", null, T("land.finish_note")));
      offer(shop.item === "all" ? null : shop.item, shop.item === "all" ? news.shop.all : news.shop.price);
      button(T("land.cancel"), false, closeShop);
      go = button(T("land.again"), true, function () { send({ action: "buy_country", item: shop.item }); askAgain(); });
    } else {
      var one = shop.got.length === 1;
      card.appendChild(landPic(landPick));
      card.appendChild(el("h3", null, one ? T("land.got", { country: X(landPick) }) : T("land.got_all", { count: shop.got.length })));
      if (landOver()) card.appendChild(el("p", null, T(one ? "land.next" : "land.next_all")));
      card.appendChild(el("p", null, T("land.synced")));
      go = button(T("esp.close"), landOver(), closeShop);
      if (!landOver()) go = button(T("land.play", { country: X(landPick) }), true, function () { var n = landPick; closeShop(); playLand(n); });
    }
    card.appendChild(row);
    box.appendChild(card);
    go.focus();
  }

  function syncNewGame() {
    var level = segText("botLevel"), days = segValue("gameDays"), open = segText("gameVisibility") === "public";
    document.querySelectorAll(".hm-step").forEach(function (s) {
      var n = s.dataset.k === "friends" ? friends : bots;
      s.children[1].textContent = n;
      s.children[0].disabled = n === 0 || friends + bots <= 1;
      s.children[2].disabled = friends + bots >= 5;
    });
    // A row that doesn't apply fades but keeps its place, so nothing below it moves.
    [["rowLevel", bots], ["rowOpen", friends]].forEach(function (r) {
      $(r[0]).classList.toggle("off", !r[1]);
      $(r[0]).querySelectorAll("button").forEach(function (b) { b.tabIndex = r[1] ? 0 : -1; });
    });
    $("levelHint").textContent = T("new." + level + "_sub");
    $("lengthHint").textContent = T("new.days_" + days);
    $("openHint").textContent = T(open ? "new.anyone_sub" : "new.invite_sub");
    var box = $("newSeats"), n = 1, i, colors = [0, 2, 3, 4, 5, 1].map(function (k) { return PLAYER_COLORS[k]; });   // as the seats get them
    box.innerHTML = "";
    box.appendChild(seatRow(PLAYER_COLORS[0], myName(), T("new.you")));
    for (i = 0; i < friends; i++) box.appendChild(seatRow(colors[n++], T(open ? "new.open_seat" : "new.friend"), T("new.later")));
    for (i = 0; i < bots; i++) box.appendChild(seatRow(colors[n++], T("new.computer"), levelName(level)));
    for (; n < 6; n++) box.appendChild(seatRow(null, T("new.empty")));
    $("createSummary").textContent = T(!friends ? "new.starts_now" : open ? "new.starts_full" : "new.starts_you");
    $("createBtn").textContent = T(lobbyBusy ? "new.making" : friends ? "lobby.create" : "new.start");
    $("createBtn").disabled = lobbyBusy;
    var table = landTable();
    $("rowLand").hidden = !table;
    $("landHint").textContent = land && table ? X(land) + " \u00b7 " + table[land].own.map(function (x) { return x.name; }).join(comma()) : T("land.random");
    $("landPickBtn").textContent = T(land ? "land.change" : "land.choose");
  }

  function joinCode() {
    return [].map.call($("joinCode").children, function (i) { return i.value; }).join("").toUpperCase();
  }

  function syncJoin() {
    $("joinBtn").disabled = lobbyBusy || !/^[A-Z0-9]{5}$/.test(joinCode());
    $("publicGameList").querySelectorAll("button").forEach(function (b) { b.disabled = lobbyBusy; });
  }

  function joinGame(code) { if (landTable()) openLands("join", code); else sendJoin(code); }
  function sendJoin(code) {
    lobbyBusy = true;
    syncJoin();
    send({ action: "join_game", code: code, name: myName(), country: landTable() ? land : undefined });
  }

  function findPublic() {
    S.publicGames = null;
    renderPublicGames();
    send({ action: "list_public_games" });
  }

  var publicSig = "";
  function renderPublicGames() {
    var box = $("publicGameList"), sig = JSON.stringify(S.publicGames);
    if (sig === publicSig) return;
    publicSig = sig;
    box.innerHTML = "";
    if (S.publicGames == null || !S.publicGames.length) {
      box.appendChild(el("p", null, T(S.publicGames ? "lobby.public_empty" : "lobby.public_loading")));
      return;
    }
    S.publicGames.forEach(function (g) {
      var row = el("div", "hm-pg"), copy = el("div"), pips = el("div", "hm-pips"), join = el("button", "hm-btn s", T("join.join"));
      copy.appendChild(el("b", null, T("join.game_of", { host: g.host })));
      var length = { 7: "short", 10: "medium", 14: "long" }[g.days];
      copy.appendChild(el("p", null, T("lobby.public_game", { length: length ? T("new." + length) : lengthName(g.days), seats: g.seats, players: g.players })));
      for (var i = 0; i < g.players; i++) pips.appendChild(el("i", i < g.seats ? "" : "o"));
      join.onclick = function () { joinGame(g.code); };
      row.appendChild(copy); row.appendChild(pips); row.appendChild(join);
      box.appendChild(row);
    });
  }

  function setNaming(on) {
    naming = on;
    $("playerName").hidden = !on;
    $("hmName").hidden = on;
    $("nameBtn").textContent = T(on ? "home.save" : S.name ? "home.rename" : "home.add_name");
    if (on) { $("playerName").value = S.name || ""; $("playerName").focus(); $("playerName").select(); }
  }

  function saveName() {
    var name = $("playerName").value.trim();
    if (name && name !== S.name) { S.name = name; send({ action: "set_name", name: name }); }
    setNaming(false);
    renderLobby();
  }

  function renderHistory() {
    var games = S.history || [], box = $("hmGames");
    var won = games.filter(function (g) { return g.won; }).length;
    $("hmTally").textContent = games.length ? T("home.tally", { played: games.length, won: won }) : "";
    box.innerHTML = "";
    if (!games.length) box.appendChild(el("p", null, T("home.no_games")));
    games.forEach(function (g) {
      var row = el("div", "hm-game");
      var kind = /^(science|renown|frontier)$/.test(g.reason) ? T("home." + g.reason) : "";
      row.appendChild(el("span", null, !g.won ? T("home.placed", { place: ordinal(g.rank), players: g.players }) :
                                       kind ? T("home.won_by", { victory: kind }) : T("home.won")));
      var day = new Date(g.at * 1000).toLocaleDateString({ en: "en-US", es: "es", zh: "zh-CN", de: "de" }[langNow()], { month: "short", day: "numeric" });
      row.appendChild(el("span", null, g.country ? T("home.where", { country: X(g.country), day: day }) : day));
      box.appendChild(row);
    });
  }

  function bindHome() {
    bindNews(); bindSettings();
    document.querySelectorAll(".hm-back-btn").forEach(function (b) { b.onclick = function () { openLobby("hmHome"); }; });
    $("landBack").onclick = closeLands;
    $("landsBtn").onclick = function () { closeWord(); $("moreMenu").hidden = true; openLands("game"); $("landBack").focus({ preventScroll: true }); };
    // Over a game, Escape goes back to it, and no key reaches the map.
    window.addEventListener("keydown", function (e) {
      if (!landOver() || !$("news").hidden || !$("settings").hidden) return;
      e.stopPropagation();
      if (e.key === "Escape") { if (shop) closeShop(); else closeLands(); }
    }, true);
    $("landPickBtn").onclick = function () { openLands("new"); };
    $("landRandom").onclick = function () { playLand(null); };
    $("landGrid").ondblclick = function (e) { if (e.target.closest(".ld-cell") && landNews() && landFree(landPick)) playLand(landPick); };
    $("lands").addEventListener("keydown", function (e) { if (e.key === "Escape" && shop) { e.stopPropagation(); closeShop(); } });
    $("playPc").onclick = function () { friends = 0; bots = 2; syncNewGame(); openLobby("hmNew"); };
    $("playPpl").onclick = function () { friends = 1; bots = 0; syncNewGame(); openLobby("hmNew"); };
    if (window.RE_NO_CITY) $("playCity").remove();
    else $("playCity").onclick = function () { send({ action: "open_city" }); };
    $("playJoin").onclick = function () { openLobby("hmJoin"); findPublic(); $("joinCode").children[0].focus(); };
    $("refreshBtn").onclick = findPublic;
    $("nameBtn").onclick = function () { if (naming) saveName(); else setNaming(true); };
    $("playerName").onkeydown = function (e) {
      if (e.key === "Enter") saveName();
      else if (e.key === "Escape") { e.stopPropagation(); e.preventDefault(); $("playerName").value = S.name || ""; setNaming(false); }
    };
    document.querySelectorAll(".hm-step").forEach(function (s) {
      [[0, -1], [2, 1]].forEach(function (c) {
        s.children[c[0]].onclick = function () {
          if (s.dataset.k === "friends") friends += c[1]; else bots += c[1];
          syncNewGame();
        };
      });
    });
    // Five boxes, one letter each: typing moves on, Backspace goes back, and a
    // pasted code fills them all.
    var boxes = [].slice.call($("joinCode").children);
    boxes.forEach(function (box, i) {
      box.oninput = function () {
        var letters = box.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
        if (letters.length === 2 && i < 5) letters = letters.charAt(1);     // typed over a filled box
        box.value = letters.charAt(0);
        for (var k = 1; k < letters.length && i + k < 5; k++) boxes[i + k].value = letters.charAt(k);
        if (letters) boxes[Math.min(4, i + letters.length)].focus();
        syncJoin();
      };
      box.onpaste = function (e) {
        var text = ((e.clipboardData && e.clipboardData.getData("text")) || "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 5);
        e.preventDefault();
        if (!text) return;
        boxes.forEach(function (b, k) { b.value = text.charAt(k); });
        boxes[Math.min(4, text.length)].focus();
        syncJoin();
      };
      box.onfocus = function () { box.select(); };
      box.onkeydown = function (e) {
        if (e.key === "Backspace" && !box.value && i) { boxes[i - 1].value = ""; boxes[i - 1].focus(); syncJoin(); e.preventDefault(); }
        else if (e.key === "ArrowLeft" && i) { boxes[i - 1].focus(); e.preventDefault(); }
        else if (e.key === "ArrowRight" && i < 4) { boxes[i + 1].focus(); e.preventDefault(); }
        else if (e.key === "Enter" && !$("joinBtn").disabled) $("joinBtn").onclick();
      };
    });
    $("copyBtn").onclick = function () {
      send({ action: "copy_code" });
      $("copyBtn").textContent = T("wait.copied");
      setTimeout(function () { $("copyBtn").textContent = T("wait.copy"); }, 1500);
    };
  }

  // -- debug tools -------------------------------------------------------------
  // Built once when opened and refreshed in place, so the 5-second state push
  // never wipes a number you're in the middle of typing.
  var DBG = {
    n: "", young: 30, correct: 90, relearn: 5, fast: 0, cram: 0,
    streak: "", days: 3, perDay: "", day: "", target: "", baseline: "", revToday: "",
    gold: 500, science: 0, culture: 0, renown: 0,
    city: null, pop: "", food: "", prod: "", itemKind: "building", item: null,
    tech: null, eureka: null, unitType: "scout", steps: 10, radius: 1,
    rival: null, rivalScore: "", rivalCulture: "", focus: null, wonder: null, rivalDays: 1,
    snapLabel: "", snap: null
  };
  var debugOpen = false, debugBuilt = false, debugKey = null, pickers = [], dbgRefreshers = [];

  function dsend(op, args) { send({ action: "debug", op: op, args: args || {} }); }
  function selTile() { return selected ? { q: selected.q, r: selected.r } : {}; }
  function pct(key) { return (+DBG[key] || 0) / 100; }
  function closePickers() {
    pickers.forEach(function (p) { p.list.className = "picker-list"; });
  }

  function picker(key, getOptions, placeholder) {
    var wrap = el("div", "picker");
    var btn = el("button", "picker-btn");
    var list = el("div", "picker-list");
    function refresh() {
      var opts = getOptions();
      if (DBG[key] == null && opts.length) DBG[key] = opts[0].value;
      var cur = opts.filter(function (o) { return o.value === DBG[key]; })[0];
      btn.textContent = cur ? cur.label : placeholder;
    }
    btn.onclick = function (e) {
      e.stopPropagation();
      var wasOpen = list.className.indexOf("open") !== -1;
      closePickers();
      if (wasOpen) return;
      list.innerHTML = "";
      var opts = getOptions();
      if (!opts.length) list.appendChild(el("div", "picker-item", placeholder));
      opts.forEach(function (o) {
        var it = el("div", "picker-item" + (o.value === DBG[key] ? " on" : ""), o.label);
        it.onclick = function (ev) {
          ev.stopPropagation();
          DBG[key] = o.value; refresh(); closePickers();
        };
        list.appendChild(it);
      });
      list.className = "picker-list open";
    };
    wrap.appendChild(btn); wrap.appendChild(list);
    pickers.push({ list: list });
    dbgRefreshers.push(refresh);
    refresh();
    return wrap;
  }

  function numField(key, label, placeholder) {
    var w = el("label", "dbg-num");
    w.appendChild(document.createTextNode(label));
    var inp = document.createElement("input");
    inp.type = "number";
    inp.value = DBG[key];
    if (placeholder != null) inp.placeholder = placeholder;
    inp.oninput = function () { DBG[key] = inp.value; };
    w.appendChild(inp);
    return w;
  }

  function btn(label, fn, cls) {
    var b = el("button", cls || "small");
    b.textContent = label;
    b.onclick = fn;
    return b;
  }

  function row() {
    var r = el("div", "dbg-row");
    for (var i = 0; i < arguments.length; i++) r.appendChild(arguments[i]);
    return r;
  }

  function section(title, open, children) {
    var d = document.createElement("details");
    d.className = "dbg-sec";
    if (open) d.open = true;
    d.appendChild(el("summary", null, title));
    var body = el("div", "dbg-body");
    children.forEach(function (c) { body.appendChild(c); });
    d.appendChild(body);
    return d;
  }

  function note(text) { return el("div", "dbg-note", text); }
  function val(key) { return DBG[key] === "" ? undefined : DBG[key]; }

  function buildDebug() {
    var box = $("debugPanel");
    box.innerHTML = "";
    pickers = []; dbgRefreshers = [];
    if (!S.empire) { box.appendChild(note("Start a game or a sandbox first.")); return; }

    var ctx = el("div", "dbg-context");
    ctx.id = "dbgContext";
    box.appendChild(ctx);

    var cityOpts = function () {
      return (S.empire.cities || []).map(function (c) { return { value: c.id, label: c.name + " (size " + c.pop + ")" }; });
    };
    var itemOpts = function () {
      var t = DBG.itemKind === "wonder" ? S.rules.wonders
            : DBG.itemKind === "unit" ? S.rules.units : S.rules.buildings;
      return Object.keys(t).map(function (k) { return { value: k, label: t[k].name }; });
    };
    var techOpts = function () {
      return Object.keys(S.rules.techs).map(function (k) { return { value: k, label: S.rules.techs[k].name }; });
    };
    var eurekaOpts = function () {
      return Object.keys(S.rules.techs).filter(function (k) { return S.rules.techs[k].eureka; })
        .map(function (k) {
          var e = S.rules.techs[k].eureka;
          return { value: e.id, label: S.rules.techs[k].name + ": " + e.desc };
        });
    };
    var unitOpts = function () {
      return Object.keys(S.rules.units).map(function (k) { return { value: k, label: S.rules.units[k].name }; });
    };
    var rivalOpts = function () {
      return (S.rivals || []).filter(function (p) { return p.uid !== S.uid; })
        .map(function (p) {
          return { value: p.uid, label: p.name + " (" + (p.focus ? "going for " + p.focus : p.score + " pts") + ")" +
                                        (p.dormant ? ", inactive" : "") };
        });
    };
    var focusOpts = function () {
      var paths = S.race && S.race.scienceVictory
        ? ["science", "renown", "frontier"]
        : ["wonders", "renown", "frontier"];
      return paths.map(function (k) { return { value: k, label: VICTORY_NAMES[k] }; });
    };
    var wonderOpts = function () {
      return Object.keys(S.rules.wonders).map(function (k) { return { value: k, label: S.rules.wonders[k].name }; });
    };
    var snapOpts = function () {
      return (S.snapshots || []).map(function (n) { return { value: n, label: n }; });
    };

    // Reviews
    box.appendChild(section("Reviews", true, [
      note("Fake reviews go through exactly the same scoring as real ones, including movement and Insights."),
      row(numField("n", "How many", S.empire.baseline), numField("young", "Young %"), numField("correct", "Correct %")),
      row(numField("relearn", "Relearn %"), numField("fast", "Too fast %"), numField("cram", "Cram %")),
      row(btn("Run", function () {
            dsend("reviews", { n: +DBG.n || S.empire.baseline, young: pct("young"), correct: pct("correct"),
                               relearn: pct("relearn"), fast: pct("fast"), cram: pct("cram") });
          }, "small primary"),
          btn("Half day", function () { dsend("reviews", { n: Math.round(S.empire.baseline / 2), young: pct("young"), correct: pct("correct"), relearn: pct("relearn") }); }),
          btn("Normal day", function () { dsend("reviews", { n: S.empire.baseline, young: pct("young"), correct: pct("correct"), relearn: pct("relearn") }); }),
          btn("Double day", function () { dsend("reviews", { n: S.empire.baseline * 2, young: pct("young"), correct: pct("correct"), relearn: pct("relearn") }); }))
    ]));

    // Days and the game
    box.appendChild(section("Days and the game", true, [
      row(numField("streak", "Set game streak first", "keep"),
          btn("End day now", function () { dsend("end_day", { streak: val("streak") }); }, "small primary")),
      row(numField("days", "Days to skip"), numField("perDay", "Reviews each day", S.empire.baseline),
          btn("Skip", function () {
            dsend("skip_days", { days: +DBG.days || 1,
                                 reviews_per_day: DBG.perDay === "" ? S.empire.baseline : +DBG.perDay,
                                 young: pct("young"), correct: pct("correct"), streak: val("streak") });
          })),
      row(numField("day", "Day", S.empire.day), numField("target", "Game length", S.targetDays),
          numField("baseline", "Usual reviews", S.empire.baseline)),
      row(numField("revToday", "Reviews today", S.empire.reviews_today || 0),
          btn("Apply", function () {
            dsend("set_game", { day: val("day"), target_days: val("target"),
                                baseline: val("baseline"), reviews_today: val("revToday") });
          })),
      row(btn("Mark game finished", function () { dsend("set_game", { status: "finished" }); }),
          btn("Make active again", function () { dsend("set_game", { status: "active" }); }))
    ]));

    // Resources
    box.appendChild(section("Resources", false, [
      note("Negative numbers take away. Science goes into research and can finish techs."),
      row(numField("gold", "Gold"), numField("science", "Science"),
          numField("culture", "Culture"), numField("renown", "Renown")),
      row(btn("Add", function () {
        dsend("add_resources", { gold: +DBG.gold || 0, science: +DBG.science || 0,
                                 culture: +DBG.culture || 0,
                                 renown: +DBG.renown || 0 });
      }, "small primary"))
    ]));

    // Cities and building
    var kindSeg = el("div", "seg");
    ["building", "wonder", "unit"].forEach(function (k) {
      var b = el("button", DBG.itemKind === k ? "on" : "", k);
      b.onclick = function () {
        DBG.itemKind = k; DBG.item = null;
        kindSeg.querySelectorAll("button").forEach(function (x) { x.className = x === b ? "on" : ""; });
        dbgRefreshers.forEach(function (f) { f(); });
      };
      kindSeg.appendChild(b);
    });
    box.appendChild(section("Cities and building", false, [
      row(picker("city", cityOpts, "No cities")),
      row(numField("pop", "Size"), numField("food", "Food stored"), numField("prod", "Production stored"),
          btn("Set", function () { dsend("city_set", { city_id: DBG.city, pop: val("pop"), food: val("food"), prod: val("prod") }); })),
      row(btn("Finish what every city is building", function () { dsend("finish_builds"); })),
      kindSeg,
      row(picker("item", itemOpts, "Pick an item"),
          btn("Add to city", function () { dsend("grant_item", { city_id: DBG.city, kind: DBG.itemKind, id: DBG.item }); })),
      note("Adds it straight away, ignoring tech and cost."),
      row(btn("Found city on selected tile", function () { dsend("found_city", selTile()); }),
          numField("radius", "Radius"),
          btn("Claim tiles for me", function () { dsend("claim", Object.assign(selTile(), { radius: +DBG.radius || 0 })); }))
    ]));

    // Research
    box.appendChild(section("Research", false, [
      row(picker("tech", techOpts, "Pick a tech"),
          btn("Research it", function () { dsend("research", { what: "grant", id: DBG.tech }); })),
      note("Also researches everything it needs."),
      row(btn("Research everything", function () { dsend("research", { what: "all" }); }),
          btn("Reset research", function () { dsend("research", { what: "reset" }); })),
      row(picker("eureka", eurekaOpts, "Pick an Insight"),
          btn("Grant", function () { dsend("research", { what: "eureka", id: DBG.eureka }); })),
      row(btn("Grant every Insight", function () { dsend("research", { what: "all_eurekas" }); }),
          btn("Clear Insights", function () { dsend("research", { what: "clear_eurekas" }); }))
    ]));

    // Units and the map
    box.appendChild(section("Units and the map", false, [
      row(picker("unitType", unitOpts, "Pick a unit"),
          btn("Spawn", function () { dsend("spawn_unit", Object.assign({ type: DBG.unitType }, selTile())); })),
      note("Spawns on the selected tile, or in your capital if none is selected."),
      row(numField("steps", "Moves"),
          btn("Give every unit moves", function () { dsend("units", { what: "steps", n: +DBG.steps || 0 }); })),
      row(btn("Move selected unit to selected tile", function () {
            dsend("units", Object.assign({ what: "teleport", unit_id: selectedUnit }, selTile()));
          }),
          btn("Remove selected unit", function () { dsend("units", { what: "remove", unit_id: selectedUnit }); })),
      row(btn("Reveal whole map", function () { dsend("fog", { what: "reveal" }); }),
          btn("Put fog back", function () { dsend("fog", { what: "reset" }); }))
    ]));

    // Rivals
    var rivalChildren = [];
    if (S.sandbox) {
      rivalChildren = [
        row(numField("rivalDays", "Days"),
            btn("Simulate rivals", function () { dsend("rival_turns", { days: +DBG.rivalDays || 1 }); }, "small primary"),
            btn("Add rival", function () { dsend("add_rival"); })),
        note(S.sandboxRivals
          ? (S.sandboxRivals.day > S.empire.day
             ? T("debug.rivals_ahead", { day: S.sandboxRivals.day, ahead: S.sandboxRivals.day - S.empire.day,
                                         simulated: S.sandboxRivals.simulated })
             : T("debug.rivals_level", { day: S.sandboxRivals.day, simulated: S.sandboxRivals.simulated }))
          : "Rivals also move on by a day whenever you end a day."),
        row(picker("rival", rivalOpts, "No rivals")),
        row(numField("rivalScore", "Score"),
            btn("Set score", function () { dsend("rival_set", { uid: DBG.rival, score: val("rivalScore") }); }),
            btn("Toggle inactive", function () { dsend("rival_set", { uid: DBG.rival, toggle_dormant: true }); })),
        row(numField("rivalCulture", "Renown"),
            btn("Set renown", function () { dsend("rival_set", { uid: DBG.rival, renown: val("rivalCulture") }); }),
            picker("focus", focusOpts, "Goal"),
            btn("Set goal", function () { dsend("rival_set", { uid: DBG.rival, focus: DBG.focus }); })),
        row(picker("wonder", wonderOpts, "Pick a wonder"),
            btn("Give them it", function () { dsend("rival_set", { uid: DBG.rival, wonder: DBG.wonder }); })),
        row(btn("Give them the selected tile", function () {
          dsend("rival_set", Object.assign({ uid: DBG.rival, claim: true, radius: +DBG.radius || 0 }, selTile()));
        }))
      ];
    } else {
      rivalChildren = [note("Simulated rivals only exist in a sandbox. In an online game your rivals come from the server.")];
    }
    box.appendChild(section("Rivals", false, rivalChildren));

    // Snapshots
    var labelField = el("label", "dbg-num grow");
    labelField.appendChild(document.createTextNode("Label"));
    var labelInput = document.createElement("input");
    labelInput.value = DBG.snapLabel;
    labelInput.oninput = function () { DBG.snapLabel = labelInput.value; };
    labelField.appendChild(labelInput);
    box.appendChild(section("Snapshots", false, [
      note("Save the whole game and jump back to it later."),
      row(labelField, btn("Save", function () { dsend("snapshot", { label: DBG.snapLabel }); }, "small primary")),
      row(picker("snap", snapOpts, "No snapshots yet"),
          btn("Restore", function () { dsend("restore", { name: DBG.snap }); })),
      row(btn("Leave this game", askLeave))
    ]));

    debugBuilt = true;
    refreshDebug();
  }

  function refreshDebug() {
    var ctx = $("dbgContext");
    if (!ctx || !S.empire) return;
    var parts = [];
    if (selected && S.map) {
      var t = S.map.tiles[selected.q + "," + selected.r];
      parts.push("Tile <b>" + selected.q + "," + selected.r + "</b> " + (t ? t.terrain : ""));
    } else {
      parts.push("No tile selected");
    }
    var u = selectedUnit && (S.empire.units || []).filter(function (x) { return x.id === selectedUnit; })[0];
    parts.push(u ? "Unit <b>" + S.rules.units[u.type].name + "</b>" : "no unit selected");
    parts.push((S.sandbox ? "<b>sandbox</b>" : "<b>online game</b>") + ", day " + S.empire.day);
    ctx.innerHTML = parts.join(" &middot; ");
    dbgRefreshers.forEach(function (f) { f(); });
  }

  function renderDebug() {
    var show = !!S.debug;
    $("debugBtn").hidden = !show || !S.empire;
    if (!show) { setDebugOpen(false); return; }
    // Rebuild only if the game itself changed; otherwise refresh in place.
    var key = (S.code || "") + "|" + (S.sandbox ? 1 : 0) + "|" + (S.empire ? 1 : 0);
    if (debugOpen && (!debugBuilt || key !== debugKey)) { debugKey = key; buildDebug(); }
    else if (debugOpen) refreshDebug();
  }

  function setDebugOpen(on) {
    debugOpen = on;
    if (on) setPanel(true);
    $("panel").classList.toggle("debug-open", on);
    $("debugBtn").classList.toggle("on", on);
    $("debugBtn").textContent = on ? "Close debug" : "Debug";
    if (on) { debugBuilt = false; renderDebug(); }
  }

  // -- screens --------------------------------------------------------------
  // -- leaving, confirming, results -------------------------------------------
  var viewFinalMap = false;
  var confirmFor = null;   // the status the open dialog was about

  function confirmDialog(opts) {
    $("confirmTitle").textContent = opts.title;
    $("confirmBody").textContent = opts.body;
    $("confirmOk").textContent = opts.ok;
    $("confirmOk").onclick = function () { closeConfirm(); opts.onOk(); };
    confirmFor = S ? S.status : null;
    $("confirm").className = "overlay visible";
    $("confirmCancel").focus();
  }

  function closeConfirm() {
    $("confirm").className = "overlay";
    confirmFor = null;
  }

  // If the game changes underneath an open dialog (it finished, or you left
  // from another window), the question no longer applies.
  function closeConfirmIfStale() {
    if (confirmFor !== null && S && S.status !== confirmFor) closeConfirm();
  }

  function askLeave() {
    var copy;
    if (S.status === "lobby") {
      copy = { title: T("leave.lobby_title"), body: T("leave.lobby_body"), ok: T("leave.lobby_ok") };
    } else if (S.practice) {
      copy = { title: T("leave.practice_title"),
               body: T(S.parkedGame ? "leave.practice_body_back" : "leave.practice_body"),
               ok: T(S.parkedGame ? "practice.back_button" : "practice.end_button") };
    } else if (S.sandbox) {
      copy = { title: T("leave.sandbox_title"), body: T("leave.sandbox_body"), ok: T("leave.sandbox_ok") };
    } else {
      copy = { title: T("leave.game_title"), body: T("leave.game_body"), ok: T("leave.game_ok") };
    }
    copy.onOk = function () { send({ action: "leave_game" }); };
    confirmDialog(copy);
  }

  function ordinal(n) {
    var lang = langNow();
    if (lang !== "en") return n + (lang === "de" ? "." : lang === "es" ? ".\u00ba" : "");
    var s = ["th", "st", "nd", "rd"], v = n % 100;
    return n + (s[(v - 20) % 10] || s[v] || s[0]);
  }

  function renderResults() {
    var R = S.results, rows = R.standings || [];
    if (!S.resultsSeen) { S.resultsSeen = true; send({ action: "results_seen" }); }
    var TG = R.targets || {};
    var me = rows.filter(function (r) { return r.you; })[0];
    var winner = rows.filter(function (r) { return r.uid === R.winner; })[0] || rows[0];
    var title = $("resTitle");
    title.className = "";
    if (winner && winner.you) {
      title.textContent = VICTORY_NAMES[R.reason] ? T("results.you_won_victory", { victory: VICTORY_NAMES[R.reason] })
                                                  : T("results.you_won");
      title.className = "won";
    } else if (me) {
      title.textContent = T("results.you_placed", { place: ordinal(me.rank), players: rows.length });
    } else {
      title.textContent = T("results.over");
    }
    $("resKicker").textContent = S.practice ? T("practice.bar_title") : R.sandbox ? T("results.sandbox") : T("results.game", { code: R.code || "" });
    var days = T("results.days", { days: R.daysPlayed, s: R.daysPlayed === 1 ? "" : "s" });
    var who = winner.you ? T("results.you_were") : T("results.player_was", { player: winner.name });
    var sub, close = closestVictory(winner);
    var rv = { who: who, days: days, count: R.target, tiles: TG.frontier,
               percent: close ? pctOf(close.value) : 0, victory: close ? VICTORY_NAMES[close.kind] : "" };
    if (R.reason === "science" || R.reason === "wonders" || R.reason === "renown" || R.reason === "frontier") {
      sub = T(R.reason === "frontier" && R.provinceFrontier
              ? "results.won_frontier_provinces" : "results.won_" + R.reason, rv);
    } else {
      sub = T(R.reason === "idle" ? "results.won_idle" : "results.won_time", rv);
    }
    $("resSub").textContent = S.practice && winner && winner.you ? T("practice.won") : sub;

    var list = $("resStandings");
    list.innerHTML = "";
    rows.forEach(function (r) {
      var li = el("li", (r.you ? "you " : "") + (r.rank === 1 ? "first" : ""));
      li.appendChild(el("span", "place", ordinal(r.rank)));
      var box = el("div", "who");
      var nm = el("b", null, r.name + (r.you ? " " + X("(you)") : ""));
      nm.style.color = colorForUid(r.uid) || "";
      if (r.country) nm.appendChild(el("span", "country-tag", X(r.country)));
      if (r.simulated) nm.appendChild(el("span", "rival-flag", X("simulated")));
      if (r.computer) nm.appendChild(el("span", "rival-flag computer", computerLabel(r.computer)));
      if (r.debug) nm.appendChild(el("span", "rival-flag", "used debug tools"));
      box.appendChild(nm);
      var bits = [T(r.wonders.length === 1 ? "results.one_wonder" : "results.wonders", { count: r.wonders.length })];
      if (TG.renown) bits.push(T("results.renown", { renown: r.renown || 0 }));
      if (TG.frontier) bits.push(T("results.land", { land: r.land || 0 }));
      bits.push(T(r.cities === 1 ? "results.one_city" : "results.cities", { count: r.cities }));
      box.appendChild(el("span", null, bits.join(" \u00b7 ")));
      li.appendChild(box);
      var best = closestVictory(r);
      var pts = el("span", "pts", best ? pctOf(best.value) + "%" : "");
      pts.appendChild(el("small", null, best ? STRATEGY_LABEL[best.kind] : ""));
      pts.setAttribute("data-tip", T("results.closest_tip"));
      li.appendChild(pts);
      list.appendChild(li);
    });

    var stats = $("resStats");
    stats.innerHTML = "";
    var m = R.me || {};
    [[X("Reviews counted"), m.reviews], [X("Cities"), m.cities], [X("Total size"), m.pop],
     [X("Techs"), m.techs], [X("Buildings"), m.buildings], [X("Insights"), m.eurekas],
     [X("Culture"), m.culture], [X("Land tiles"), m.land], [X("Wonders"), (m.wonders || []).length],
     [X("Natural wonders"), m.naturalWonders], [X("Villages"), m.villages]
    ].forEach(function (p) {
      var box = el("div", "res-stat");
      box.appendChild(el("b", null, String(p[1] == null ? 0 : p[1])));
      box.appendChild(el("span", null, p[0]));
      stats.appendChild(box);
    });
    if (m.wonders && m.wonders.length) {
      stats.appendChild(el("div", "res-wonders", X("Wonders built: {names}", { names: m.wonders.join(comma()) })));
    }

    $("resThumb").hidden = !!(S.practice || S.rules.thumbed);

    var dbgBack = $("resDebugActive");
    if (S.debug && !dbgBack) {
      dbgBack = el("button", "ghost debug-btn", "Make active again (debug)");
      dbgBack.id = "resDebugActive";
      dbgBack.onclick = function () { dsend("set_game", { status: "active" }); };
      $("resHome").parentNode.appendChild(dbgBack);
    }
    if (dbgBack) dbgBack.hidden = !S.debug;
  }

  function showScreen(id) {
    // Over a game, the game stays drawn underneath: the way back is just taking this off.
    var over = landOver() && (id === "game" || id === "lands");
    if (over) id = "game";
    else if (landAt && !landOver() && (id === "lobby" || id === "waiting")) id = "lands";
    else if (id !== "lands") landAt = null;
    $("game").inert = over;
    ["lobby", "waiting", "lands", "results", "game"].forEach(function (s) {
      $(s).className = "screen" + (s === id || (over && s === "lands") ? " visible" : "") + (over && s === "lands" ? " over" : "") + (s === "game" && !panelOpen ? " fold" : "");
    });
  }

  function renderLobby() {
    var snap = S.snapshot || {};
    if (!S.netBusy) lobbyBusy = false;
    if (!$("lobby").getAttribute("data-at")) openLobby(lobbyAt);
    $("baselineNote").textContent = snap.baseline ? T("home.usual", { reviews: snap.baseline }) : "";
    $("hmName").textContent = S.name || "";
    if (!naming) { $("playerName").value = S.name || ""; setNaming(false); }
    // On a first visit the lesson comes first; after that it sits at the bottom.
    $("hmNew1").hidden = !!S.tutorialSeen;
    $("hmLearn").hidden = !S.tutorialSeen;
    $("playPc").classList.toggle("first", !!S.tutorialSeen);
    $("sandboxSection").hidden = !S.debug;
    $("lobbyError").textContent = S.syncError || "";
    $("lobbyError").hidden = !S.syncError;
    renderHistory();
    syncNewGame();
    renderPublicGames();
    syncJoin();
  }

  function renderWaiting() {
    if (!S.netBusy) lobbyBusy = false;
    $("waitCode").textContent = S.code || "";
    var box = $("waitRoster"), host = !S.host || S.host === S.uid, roster = S.rivals || [];
    var open = Math.max(0, (S.maxPlayers || 0) - roster.length), lands = !!landTable();
    box.innerHTML = "";
    box.classList.toggle("tall", lands);
    roster.forEach(function (p) {
      var mine = p.uid === S.uid;
      var row = seatRow(mine ? PLAYER_COLORS[0] : colorForUid(p.uid), p.bot ? T("new.computer") : p.name,
                        mine ? T("new.you") : p.bot ? levelName(p.bot) : p.baseline ? T("wait.cards", { reviews: p.baseline }) : "");
      if (p.country && lands) {
        var nm = row.children[1], change;
        nm.className = "nm";
        nm.appendChild(el("small", null, X(p.country)));
        row.insertBefore(landPic(p.country), nm);
        if (mine) {
          change = el("div");
          change.appendChild(el("button", "hm-btn s", T("land.change"))).onclick = function () { openLands("wait", S.code); };
          change.firstChild.disabled = lobbyBusy;
          row.appendChild(change);
        }
      }
      if (p.bot && host) {
        var side = el("div"), rm = el("button", "hm-btn s", T("wait.remove"));
        rm.disabled = lobbyBusy;
        rm.onclick = function () { lobbyBusy = true; send({ action: "remove_bot", bot: p.uid }); renderWaiting2(); };
        side.appendChild(rm);
        row.appendChild(side);
      }
      box.appendChild(row);
    });
    if (addAt >= open) addAt = -1;
    for (var i = 0; i < open; i++) (function (i) {
      var row = seatRow(null, T("new.open_seat"));
      if (host) {
        var side = el("div");
        // "Add a computer" turns into the three difficulties, in the same row.
        (addAt === i ? ["easy", "normal", "hard"] : [null]).forEach(function (level) {
          var b = el("button", "hm-btn s", level ? levelName(level) : T("wait.add"));
          b.disabled = lobbyBusy;
          b.onclick = function () {
            if (level) { addAt = -1; lobbyBusy = true; send({ action: "add_bot", level: level }); } else addAt = i;
            renderWaiting2();
          };
          side.appendChild(b);
        });
        row.appendChild(side);
      }
      box.appendChild(row);
    })(i);
    var start = host && !S.publicGame;
    $("startBtn").hidden = !start;
    $("startBtn").disabled = lobbyBusy || roster.length < 2;
    $("startBtn").textContent = open && roster.length > 1 ? T(open === 1 ? "wait.start_one" : "wait.start_without", { count: open }) : T("new.start");
    $("waitNote").textContent = start ? "" : T(S.publicGame ? "new.starts_full" : "wait.not_host");
  }
  // A click here redraws at once, without the push that would clear lobbyBusy.
  function renderWaiting2() { var was = S.netBusy; S.netBusy = lobbyBusy; renderWaiting(); S.netBusy = was; }

  // -- entry point ----------------------------------------------------------
  var staticCache = { rules: null, map: null };

  // A message under the top bar for a few seconds: [text | {text, who, color}]. `own` is what
  // came of something you did: a newer one takes its place. The rest is news from other players.
  function tell(list, own) {
    var box = $("tells");
    if (!box) { box = el("div"); box.id = "tells"; box.setAttribute("role", "status"); $("re-root").appendChild(box); }
    if (own) box.querySelectorAll(".own").forEach(function (b) { box.removeChild(b); });
    list.forEach(function (m) {
      var text = m.text || m, b = el("button", "tell" + (own ? " own" : "")), line = el("span"), at = m.who ? text.indexOf(m.who) : -1;
      if (m.who) b.appendChild(techIcon("trial"));
      if (at < 0) line.textContent = text;
      else {
        line.appendChild(document.createTextNode(text.slice(0, at)));
        line.appendChild(el("b", null, m.who)).style.color = m.color;
        line.appendChild(document.createTextNode(text.slice(at + m.who.length)));
      }
      b.appendChild(line);
      function gone() { if (b.parentNode) b.parentNode.removeChild(b); }
      b.onclick = gone;
      box.appendChild(b);
      while (box.children.length > 3) box.removeChild(box.firstChild);
      setTimeout(gone, own ? Math.max(4000, 55 * text.length) : 8000);
    });
  }

  window.RE = {
    hires: function (text) { window.RE_HIRES = text; if (fineMap()) swapPainter(); },
    tell: tell,
    // The report form's details list, or how sending went.
    feedback: function (m) {
      if (m.rows) { if (m.kind !== report.kind) return; report.rows = m.rows; if (!report.open) return; }
      else { report.busy = false; report.sent = m.sent; report.error = m.error; if (m.sent) report.text = ""; }
      if (cardOpenNow === "feedback") showCard("feedback");
      else if (report.sent) report = { kind: "bug", text: "", details: true };
    },
    // The look changed (dark or light, the accent): the map's edge is drawn, not CSS.
    redraw: function () { if (S && S.map && $("game").classList.contains("visible")) draw(); },
    setState: function (payload) {
      // Static halves (rules tables, map tiles) are sent only on the first push
      // for a given game; later pushes carry just the mutable parts.
      if (payload.rules) { staticCache.rules = payload.rules; unlockCache = {}; }
      else payload.rules = staticCache.rules;
      var newText = !!(payload.rules && payload.rules.text && (!S || !S.rules || S.rules.text !== payload.rules.text));
      if (payload.map) {
        staticCache.map = payload.map;
        view.inited = false;      // a new game's map: reopen on its capital
        if (panFrame) { cancelAnimationFrame(panFrame); panFrame = null; }   // no glide left over from the old map
      }
      else if (staticCache.map) {
        payload.map = staticCache.map;
        var owners = payload.tileOwners || {};
        for (var mk in staticCache.map.tiles) {
          staticCache.map.tiles[mk].owner = owners[mk] || null;
        }
        var changes = payload.tileChanges || {};
        for (var ck in changes) {
          var ct = staticCache.map.tiles[ck];
          if (ct) { ct.peaks = changes[ck].peaks; ct.terrain = changes[ck].terrain; ct.improvement = changes[ck].improvement; ct.chopped = changes[ck].chopped; ct.upgraded = changes[ck].upgraded; ct.wild = changes[ck].wild; }
        }
      }
      S = payload;
      if (!S.rules) return;
      if (newText) applyStaticText();
      if (!$("settings").hidden) renderSettings();
      closeConfirmIfStale();
      if (S.status !== "finished") viewFinalMap = false;
      if (S.news && !newsDone && !S.lesson && $("news").hidden) openNews(S.news);
      if (S.status !== "active") quietGuides();
      if (S.status !== "none" && lobbyAt !== "hmHome") openLobby("hmHome");
      if (S.status === "none") { showScreen("lobby"); renderLobby(); renderLands(); welcome(); return; }
      if (S.status === "lobby") { showScreen("waiting"); renderWaiting(); renderLands(); return; }
      if (S.status === "finished" && !viewFinalMap && S.results) {
        showScreen("results"); renderResults(); return;
      }
      showScreen("game");
      if (landOver()) renderLands();
      $("landsBtn").hidden = !landTable() || !!S.lesson;
      $("overBanner").hidden = S.status !== "finished";
      $("leaveBtn").hidden = S.status === "finished";
      renderDebug();
      var fu = S.focusUnit && (S.empire.units || []).filter(function (u) { return u.id === S.focusUnit; })[0];
      if (fu) { selectedUnit = fu.id; selected = { q: fu.q, r: fu.r }; }
      welcome();
      // Each panel on its own, so an error in one can't leave the map and the
      // rest of the panel unpainted.
      [renderYields, renderCities, renderUnits, renderResearch, renderRivals, renderLog, renderGuides,
       renderTileInfo, renderHint, draw, renderPopup, keepPulse, renderEspionage, sendMapPicture].forEach(function (fn) {
        try { fn(); } catch (err) { if (window.console) console.error(err); }
      });
      if (S.uiFocus) {
        var f = S.uiFocus;
        S.uiFocus = null;
        try { goToFocus(f); } catch (err) { if (window.console) console.error(err); }
      }
    }
  };

  // -- discovery popups --------------------------------------------------------
  // Natural wonders and villages queue a popup in the empire. The first one shows
  // until it's closed; closing it asks for the next.
  var popupShown = null;

  function renderPopup() {
    renderPrize();
    renderKit();
    var box = $("discovery");
    var list = (S.empire && S.status === "active" && S.empire.popups) || [];
    var p = list[0];
    if (!p || document.querySelector(".overlay.visible:not(#discovery)")) {
      if (!p) { box.className = "overlay"; popupShown = null; }
      return;
    }
    if (p.kind === "trial_phase" && p.phase === 1 && S.scienceTrial && S.scienceTrial.unlocks) {
      box.className = "overlay";
      if (trialChoice()) { prizeOpen = true; renderPrize(); } else closePopup();
      return;
    }
    var id = JSON.stringify(p);
    if (popupShown === id && box.className.indexOf("visible") !== -1) return;
    popupShown = id;
    var card = $("discoveryCard");
    card.className = "discovery-card " + p.kind;
    var icon = $("discoveryIcon");
    if (p.kind === "village") {
      icon.innerHTML = '<svg width="54" height="54" viewBox="0 0 18 18">' + villageSvg() + '</svg>';
    } else if (p.kind === "trial_phase" && S.scienceTrial && S.scienceTrial.unlocks) {
      icon.innerHTML = "";
      var tp = modelPic("trial_" + p.pick + "2");
      if (tp) { tp.className = "wide"; icon.appendChild(tp); }
    } else if (p.kind === "trial_phase") {
      icon.innerHTML = "";
      var tv = document.createElement("canvas"), tdpr = window.devicePixelRatio || 1;
      tv.width = 170 * tdpr; tv.height = 124 * tdpr;
      tv.style.width = "170px"; tv.style.height = "124px";
      var tx = tv.getContext("2d");
      tx.scale(tdpr, tdpr);
      drawTrialArt(tx, 85, 62, p.phase || 1);
      icon.appendChild(tv);
    } else if (p.kind === "pillage") {
      icon.innerHTML = "";
      var pv = document.createElement("canvas"), pdpr = window.devicePixelRatio || 1;
      pv.width = 170 * pdpr; pv.height = 124 * pdpr;
      pv.style.width = "170px"; pv.style.height = "124px";
      var px = pv.getContext("2d");
      px.scale(pdpr, pdpr);
      drawPillageArt(px, 85, 64, 52);
      icon.appendChild(pv);
    } else if (p.kind === "spy") {
      icon.innerHTML = "";
      var spyPic = modelPic("spy");
      if (spyPic) { spyPic.className = "small"; icon.appendChild(spyPic); }
    } else if (p.kind === "flood") {
      icon.innerHTML = "";
      var wet = modelPic(p.held ? "flood_held" : "flood");      // a river valley from the game's own map
      if (wet) { wet.className = "wide"; icon.appendChild(wet); }
    } else if (p.kind === "eruption") {
      icon.innerHTML = "";
      var ev = document.createElement("canvas"), edpr = window.devicePixelRatio || 1;
      ev.width = 170 * edpr; ev.height = 124 * edpr;
      ev.style.width = "170px"; ev.style.height = "124px";
      var ex = ev.getContext("2d");
      ex.scale(edpr, edpr);
      drawEruptionArt(ex, 85, 66, 54);
      icon.appendChild(ev);
    } else if (p.kind !== "eruption" && p.kind !== "spy" && modelPic(p.id)) {
      icon.innerHTML = "";
      icon.appendChild(modelPic(p.id));
    } else {
      // The wonder's own picture, on a tile of its ground.
      icon.innerHTML = "";
      var cv = document.createElement("canvas"), dpr = window.devicePixelRatio || 1;
      cv.width = 150 * dpr; cv.height = 112 * dpr;
      cv.style.width = "150px"; cv.style.height = "112px";
      var cx = cv.getContext("2d");
      cx.scale(dpr, dpr);
      var tile = S.map && S.map.tiles[p.key];
      hexPath(cx, 75, 58, 52);
      cx.fillStyle = tile ? (TERRAIN_COLOR[tile.terrain] || "#333") : "#2b3a52"; cx.fill();
      cx.strokeStyle = "rgba(92,230,214,.7)"; cx.lineWidth = 2; cx.stroke();
      drawNaturalArt(cx, p.id, 75, 60, 44);
      icon.appendChild(cv);
    }
    $("discoveryOk").textContent = T(p.kind === "eruption" || p.kind === "flood" ? "popup.ok_eruption" :
                                     p.kind === "pillage" ? "popup.ok_pillage" :
                                     p.kind === "trial_phase" ? "popup.ok_trial" :
                                     p.kind === "spy" ? "popup.ok_spy" : "popup.ok");
    if (p.kind === "trial_phase" && S.scienceTrial && S.scienceTrial.unlocks) {
      $("discoveryKicker").textContent = S.scienceTrial.name;
      $("discoveryTitle").textContent = T("trial.phase_complete", { phase: NUMERALS[p.phase] || p.phase });
      $("discoveryAbout").textContent = T("trial.popup_2_" + p.pick);
      $("discoveryBonus").textContent = "";
      $("discoveryNote").textContent = T("trial.popup_next");
      $("discoveryExtra").innerHTML = "";
    } else if (p.kind === "trial_phase") {
      $("discoveryKicker").textContent = T("trial.popup_title", { trial: (S.scienceTrial || {}).name || "" });
      $("discoveryTitle").textContent = T("trial.popup_name", { phase: ["", "I", "II", "III"][p.phase] || p.phase });
      $("discoveryAbout").textContent = T("trial.popup_about");
      $("discoveryBonus").textContent = p.reward || "";
      $("discoveryNote").textContent = "";
      $("discoveryExtra").innerHTML = "";
    } else if (p.kind === "pillage") {
      $("discoveryKicker").textContent = T("pillage.popup_title");
      $("discoveryTitle").textContent = T("pillage.popup_name", { player: p.player || "A rival" });
      $("discoveryAbout").textContent = T("pillage.popup_about");
      $("discoveryBonus").textContent = "";
      $("discoveryNote").textContent = "";
      var lost = $("discoveryExtra");
      lost.innerHTML = "";
      if (p.damaged && p.damaged.length) {
        lost.appendChild(el("li", null, T("volcano.popup_damaged", { buildings: p.damaged.join(comma()) })));
      }
      if (p.wonder) lost.appendChild(el("li", null, T("pillage.popup_wonder", { wonder: p.wonder })));
    } else if (p.kind === "flood") {
      $("discoveryKicker").textContent = T("flood.popup_title");
      $("discoveryTitle").textContent = T(p.held ? "flood.popup_held" : "flood.popup_came");
      $("discoveryAbout").textContent = T(p.held ? "flood.popup_about_held" : "flood.popup_about", { tiles: p.tiles });
      $("discoveryBonus").textContent = "";
      $("discoveryNote").textContent = p.held ? "" : T("flood.popup_tip");
      $("discoveryExtra").innerHTML = "";
    } else if (p.kind === "eruption") {
      $("discoveryKicker").textContent = T("volcano.popup_title");
      $("discoveryTitle").textContent = T("volcano.popup_name", { day: p.day || "" });
      $("discoveryAbout").textContent = p.tiles ? T(repairsCost() ? "volcano.popup_mine_047" : "volcano.popup_mine", { tiles: p.tiles })
                                      : p.ash ? T("volcano.popup_ash_only") : T("volcano.popup_other");
      $("discoveryBonus").textContent = "";
      $("discoveryNote").textContent = "";
      var dmg = $("discoveryExtra");
      dmg.innerHTML = "";
      if (p.damaged && p.damaged.length) {
        dmg.appendChild(el("li", null, T("volcano.popup_damaged", { buildings: p.damaged.join(comma()) })));
      }
      if (p.ash) dmg.appendChild(el("li", null, T("volcano.popup_ash", { tiles: p.ash })));
    } else if (p.kind === "spy") {
      var lines = p.lines || [];
      $("discoveryKicker").textContent = T("spy.popup_kicker");
      $("discoveryTitle").textContent = T(p.mine ? "spy.popup_mine" : "spy.popup_theirs");
      $("discoveryAbout").textContent = lines[0] || "";
      $("discoveryBonus").textContent = "";
      $("discoveryNote").textContent = "";
      var more = $("discoveryExtra");
      more.innerHTML = "";
      lines.slice(1).forEach(function (line) { more.appendChild(el("li", null, line)); });
    } else if (p.kind === "village") {
      $("discoveryKicker").textContent = T("village.popup_title");
      $("discoveryTitle").textContent = T("village.found");
      $("discoveryAbout").textContent = p.text || "";
      $("discoveryBonus").textContent = "";
      $("discoveryNote").textContent = "";
      $("discoveryExtra").innerHTML = "";
    } else {
      var nw = S.rules.naturalWonders[p.id] || { name: p.id };
      $("discoveryKicker").textContent = T("natural.popup_title");
      $("discoveryTitle").textContent = nw.name;
      $("discoveryAbout").textContent = nw.about || "";
      $("discoveryBonus").textContent = ""; yieldText($("discoveryBonus"), nw.desc);
      $("discoveryNote").textContent = "";
      yieldText($("discoveryNote"), T("natural.popup_inspiration", { culture: p.culture || 0 }) + (nw.how === "once" ? "" : " " +
        T(nw.how && nw.how !== "land" ? "natural.popup_" + nw.how : nw.land ? "natural.popup_land" : "natural.popup_bonus")));
      $("discoveryExtra").innerHTML = "";       // just the one bonus: the tile bar has the rest
    }
    $("discoveryShow").hidden = !p.key;          // a Trial phase has no place on the map
    $("discoveryShow").onclick = function () { closePopup(); showTileOnMap(p.key); };
    $("discoveryOk").onclick = closePopup;
    box.className = "overlay visible";
  }

  // Working its tiles, the tiles next to it, and what it does for units.
  function naturalDetails(nw) {
    var out = [];
    if (nw.tile_desc && !S.rules.wonderLand) out.push(T("natural.working", { bonus: nw.tile_desc }));
    if (nw.near_desc && !nw.land) out.push(T("natural.near", { bonus: nw.near_desc }));
    if (nw.unit_desc) out.push(T("natural.units", { bonus: nw.unit_desc }));
    return out;
  }

  // What a tile's natural wonder does, for the tile panel.
  //
  // Shown on a remembered tile as well as one you can see right now: finding a
  // wonder is what grants its bonus, and the bonus lasts the rest of the game,
  // so a wonder you can remember is one you already own. Hiding what it does
  // behind current line of sight only hid it from the player it belongs to.
  // A tile you have never explored still says nothing.
  function naturalWonderLines(t, opts) {
    opts = opts || {};
    // The hover tip styles its own notes; the tile panel wants "muted".
    function line(extra, text) {
      return symbols("div", [opts.cls, extra].filter(Boolean).join(" "), text);
    }
    var note = opts.cls ? "" : "muted";
    var out = [], nws = S.rules.naturalWonders || {};
    var nw = t.natural_wonder && nws[t.natural_wonder];
    if (nw) {
      out.push(line("natural-line", T("natural.tile", { wonder: nw.name })));
      if (opts.about && nw.about) out.push(line(note, nw.about));
      var mine = S.empire && (S.empire.natural_wonders || []).indexOf(t.natural_wonder) !== -1;
      out.push(line(note, mine && !nw.land ? T("natural.tile_found", { bonus: nw.desc }) : nw.desc));
      naturalDetails(nw).forEach(function (d) { out.push(line(note, d)); });
      return out;
    }
    var nn = t.near_wonder && nws[t.near_wonder];
    if (nn) {
      if (opts.near !== false && nn.near_desc) out.push(line("natural-line", T(nn.built ? "natural.beside_tile" : "natural.near_tile", { wonder: nn.name, bonus: nn.near_desc })));
      if (nn.unit_desc) out.push(line(note, T("natural.units", { bonus: nn.unit_desc })));
    }
    return out;
  }

  function closePopup() {
    $("discovery").className = "overlay";
    if (S.empire && S.empire.popups) S.empire.popups.shift();
    popupShown = null;
    send({ action: "dismiss_popup" });
  }

  // Glide the map so this tile sits in the middle of it.
  var panFrame = null;
  function centerOnTile(k) {
    var t = S.map && S.map.tiles[k], canvas = $("map");
    if (!t || !canvas || !view.inited) return;
    var c = hexNear(t, midX()), o = V3 && V3.W.tiles[k], cam = V3 && V3.R.cam, a = o && aim3(o.x, o.z);
    var x0 = o ? cam.x : view.x, y0 = o ? cam.z : view.y;
    var x1 = o ? a.x : openWidth(canvas) / 2 - c.x * view.scale, y1 = o ? a.z : canvas.height / 2 - c.y * view.scale;
    var start = null;
    if (panFrame) cancelAnimationFrame(panFrame);
    function step(now) {
      if (start === null) start = now;
      var f = Math.min(1, (now - start) / 280), e = 1 - Math.pow(1 - f, 3);
      if (o && V3) { cam.x = x0 + (x1 - x0) * e; cam.z = y0 + (y1 - y0) * e; }
      else if (!o) { view.x = x0 + (x1 - x0) * e; view.y = y0 + (y1 - y0) * e; }
      if (V3) draw(); else slideFlat();
      panFrame = f < 1 ? requestAnimationFrame(step) : null;
    }
    panFrame = requestAnimationFrame(step);
  }

  // Opened from the review readout on a message: go to what it's about.
  function goToFocus(f) {
    if (!f || !S.empire) return;
    if (f.kind === "unit") {
      var u = (S.empire.units || []).filter(function (x) { return x.id === f.id; })[0];
      if (!u) return;
      selectedUnit = u.id;
      selected = { q: u.q, r: u.r };
      renderTileInfo(); renderHint(); renderUnits();
      centerOnTile(u.q + "," + u.r);
    } else if (f.kind === "city") {
      if ((S.empire.cities || []).some(function (c) { return c.id === f.id; })) openCityBuild(f.id);
    } else if (f.kind === "research") {
      var tab = document.querySelector('#tabs button[data-tab="research"]');
      if (tab) tab.click();
      if (!S.empire.techs.current && (S.available || []).length) showResearchChoices();
    } else if (f.kind === "espionage") {
      if (espionageOn()) openEspionage();
    } else if (f.kind === "tile" && f.key) {
      showTileOnMap(f.key);
    }
  }

  function showTileOnMap(k) {
    var t = S.map && S.map.tiles[k], canvas = $("map");
    if (!t || !canvas) return;
    if (panFrame) { cancelAnimationFrame(panFrame); panFrame = null; }
    var c = hexNear(t, midX());
    if (V3 && V3.map === S.map) {
      var a = aim3(V3.W.tiles[k].x, V3.W.tiles[k].z);
      V3.R.cam.x = a.x; V3.R.cam.z = a.z;
    }
    view.x = openWidth(canvas) / 2 - c.x * view.scale;
    view.y = canvas.height / 2 - c.y * view.scale;
    selected = { q: t.q, r: t.r };
    renderTileInfo();
    draw();
  }

  function bindTabs() {
    // Scope tab switching to the match panel so overlays can use their own
    // navigation without changing the game's active tab.
    document.querySelectorAll("#tabs button[data-tab]").forEach(function (b) {
      b.onclick = function (ev) {
        // The open tab again: the panel goes away.
        if (panelOpen && !debugOpen && b.className === "active" && ev && ev.isTrusted) { setPanel(false); return; }
        if (debugOpen) setDebugOpen(false);
        setPanel(true);
        document.querySelectorAll("#tabs button[data-tab]").forEach(function (x) {
          x.className = x === b ? "active" : "";
        });
        document.querySelectorAll("#panel .tab").forEach(function (t) {
          t.className = "tab" + (t.id === "tab-" + b.dataset.tab ? " active" : "");
        });
        // Opened by hand, the Cities tab starts with every city folded; opened to
        // show a build list (openCityBuild), that city stays open.
        if (b.dataset.tab === "cities" && ev && ev.isTrusted && S && S.empire) {
          openCity = "none"; activeCity = null;
          renderCities();
        }
        if (b.dataset.tab === "cities") fitYieldRows($("tab-cities"));
        if (b.dataset.tab === "cities" && S && (S.idleCities || []).length) {
          var card = document.querySelector('#tab-cities .card[data-city="' + S.idleCities[0] + '"]');
          if (card) card.scrollIntoView({ block: "start", behavior: "smooth" });
        } else if (b.dataset.tab === "research" && S && S.status === "active" && needsResearch()) {
          var list = $("researchStart");
          if (list) list.scrollIntoView({ block: "start", behavior: "smooth" });
        }
      };
    });
  }

  function bindMap() {
    var canvas = $("map");
    var drag = null, moved = 0;
    function mapPoint(e) {        // a mouse position in the canvas's own pixels
      var rect = canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
      return { x: (e.clientX - rect.left) * dpr, y: (e.clientY - rect.top) * dpr };
    }
    function grabAt(p) {
      for (var i = grabs.length - 1; i >= 0; i--) { var b = grabs[i]; if (p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h) return b.k; }
      return null;
    }
    function canMarch() { return S && S.empire && S.status === "active" && !pickSite && !landMode && !workCity; }
    canvas.addEventListener("contextmenu", function (e) { e.preventDefault(); });
    canvas.addEventListener("mousemove", function (e) { if (!drag && !march) canvas.classList.toggle("over-unit", !!(canMarch() && grabAt(mapPoint(e)))); });
    canvas.addEventListener("mousedown", function (e) {
      var right = e.button === 2 || (e.button === 0 && e.ctrlKey && /Mac/.test(navigator.platform));     // Control-click on a Mac
      if (right && canMarch() && pickedUnit()) {
        var mp = mapPoint(e), t0 = tileAt(mp.x, mp.y);
        march = { u: selectedUnit, k: t0 && t0.q + "," + t0.r };
        draw();
        return;
      }
      if (e.button || right) return;
      if (panFrame) { cancelAnimationFrame(panFrame); panFrame = null; }
      drag = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y };
      if (V3) { var p = mapPoint(e); drag.g = under3(p.x, p.y); }
      moved = 0;
      canvas.className = "dragging";
    });
    canvas.addEventListener("mousemove", function (e) {      // light up the head under the pointer
      if (!workCity || (drag && moved >= 4)) { if (hotHead) setHot(null); return; }
      var p = mapPoint(e);
      setHot(headAt(p.x, p.y));
    });
    canvas.addEventListener("mouseleave", function () { if (hotHead) setHot(null); });
    function endMarch(go) {
      var goal = lessonGoal(), m = march, u = m && pickedUnit(); march = null;
      if (go && goal && m.k !== goal) { go = false; nodCoach(); }
      if (go && u && m.k && m.k !== u.q + "," + u.r && arrival(u, m.k) !== null) {
        var g = m.k.split(","); selected = null;
        if (!sentOne) { sentOne = true; try { localStorage.setItem("re_sent", "1"); } catch (e) {} }
        send({ action: "move_unit", unitId: u.id, q: +g[0], r: +g[1] });
      }
      renderTileInfo(); renderHint(); draw();
    }
    window.addEventListener("keydown", function (e) { if (e.key === "Escape" && march) { drag = null; endMarch(false); } });
    window.addEventListener("mousemove", function (e) {
      if (march) {
        var mp = mapPoint(e), t = tileAt(mp.x, mp.y), k = t && t.q + "," + t.r;
        if (k !== march.k) { march.k = k; draw(); }
        return;
      }
      if (!drag) return;
      var dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      moved = Math.max(moved, Math.abs(dx) + Math.abs(dy));
      if (moved >= 4) learnMap();
      if (V3) {
        if (moved < 4) return;
        var p = mapPoint(e);
        V3.moved = performance.now();
        hold3(drag.g, p.x, p.y);
        drawSoon3();
        return;
      }
      var dpr = window.devicePixelRatio || 1;
      view.x = drag.vx + dx * dpr;
      view.y = drag.vy + dy * dpr;
      slideFlat();
    });
    $("landBtn").onclick = function () { setLandMode(!landMode); if (S.race) renderRivals(); };
    $("yieldsBtn").onclick = function () { setYieldView(!yieldView); };
    $("undoBtn").onclick = function () { send({ action: "undo_move" }); };
    $("pickCancel").onclick = stopPlacing;
    $("placeCancel").onclick = function () {
      stopPlacing();
    };
    window.addEventListener("mouseup", function (e) {
      if (march) { drag = null; endMarch(true); return; }
      if (!drag) return;
      canvas.className = "";
      if (moved < 4) {
        var rect = canvas.getBoundingClientRect();
        var dpr = window.devicePixelRatio || 1;
        var t = tileAt((e.clientX - rect.left) * dpr, (e.clientY - rect.top) * dpr);
        var hk = workCity && headAt((e.clientX - rect.left) * dpr, (e.clientY - rect.top) * dpr);
        if (hk) { clickHead(hk); drag = null; return; }
        if (lessonGoal()) { nodCoach(); drag = null; return; }      // the card asks for a right-click
        if (t) {
          // Clicking a tile again steps through your units on it; past the
          // last one it lets go, which on a city opens the city instead. Clicking
          // anywhere else lets go too: only a right-click moves a unit.
          var here = myUnitsAt(t.q, t.r), unit = null;
          var at = here.map(function (u) { return u.id; }).indexOf(selectedUnit);
          if (here.length) {
            unit = at === -1 ? here[0] : here[at + 1] || null;
          }
          selectedUnit = unit ? unit.id : null;
          selected = { q: t.q, r: t.r };
          // A unit, or land the open city can't work: done with its citizens.
          if (workCity && (unit || !headKinds()[t.q + "," + t.r])) setWorkCity(null);
          renderTileInfo(); renderHint(); draw();
          var myCity = !unit && !pickSite && S.empire && S.status === "active" &&
            (S.empire.cities || []).filter(function (c) { return c.q === t.q && c.r === t.r; })[0];
          if (myCity) openCityBuild(myCity.id);
          if (debugOpen) refreshDebug();
        }
      }
      drag = null;
    });
    canvas.addEventListener("wheel", function (e) {
      e.preventDefault();
      learnMap();
      if (panFrame) { cancelAnimationFrame(panFrame); panFrame = null; }
      var rect = canvas.getBoundingClientRect();
      var dpr = window.devicePixelRatio || 1;
      var mx = (e.clientX - rect.left) * dpr, my = (e.clientY - rect.top) * dpr;
      if (V3) {
        var g = under3(mx, my);
        V3.moved = performance.now();
        setDist3(V3.R.cam.dist * Math.exp(Math.max(-60, Math.min(60, e.deltaY)) * 0.0022));
        hold3(g, mx, my);
        drawSoon3();
        return;
      }
      var factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      // Zooming out stops just past the point where the whole map is visible.
      var ns = Math.max(fitScale(canvas) * (lap() ? 1 : 0.85), Math.min(3 * dpr, view.scale * factor));
      view.x = mx - (mx - view.x) * (ns / view.scale);
      view.y = my - (my - view.y) * (ns / view.scale);
      view.scale = ns;
      zoomFlat();
    }, { passive: false });
    window.addEventListener("resize", draw);
    bindOverview();
    window.addEventListener("resize", function () { fitBar(); renderTileInfo(); });
    window.addEventListener("resize", function () { fitYieldRows($("tab-cities")); });
    $("recentreBtn").onclick = function () {
      view.inited = false;
      draw();
    };
  }

  function bindLobby() {
    bindHome();
    $("createBtn").onclick = function () {
      lobbyBusy = true;
      send({ action: "create_game", name: myName(),
             players: 1 + friends + bots, days: segValue("gameDays"),
             bots: bots, level: segText("botLevel"), country: landTable() ? land : undefined,
             public: friends > 0 && segText("gameVisibility") === "public" });
      syncNewGame();
    };
    $("joinBtn").onclick = function () { joinGame(joinCode()); };
    $("startBtn").onclick = function () { lobbyBusy = true; send({ action: "start_game" }); renderWaiting2(); };
    $("practiceBtn").onclick = $("practiceBtn2").onclick = function () { startLesson(1); };
    $("sandboxBtn").onclick = function () {
      send({ action: "debug", op: "sandbox_new",
             args: { players: segValue("sbPlayers"), days: segValue("sbDays"),
                     name: myName() } });
    };
    $("debugBtn").onclick = function () { setDebugOpen(!debugOpen); };

    document.addEventListener("click", closePickers);
    $("game").classList.toggle("fold", !panelOpen);
    $("panelClose").onclick = function () { setPanel(false); };
    $("moreBtn").onclick = function (e) { e.stopPropagation(); $("moreMenu").hidden = !$("moreMenu").hidden; };
    document.addEventListener("click", function () { $("moreMenu").hidden = true; });
    $("leaveBtn1").onclick = askLeave;
    $("leaveBtn").onclick = askLeave;
    $("confirmCancel").onclick = closeConfirm;
    $("confirm").onclick = function (e) { if (e.target === $("confirm")) closeConfirm(); };
    $("resHome").onclick = function () { send({ action: "leave_game" }); };
    $("overHome").onclick = function () { send({ action: "leave_game" }); };
    $("resMap").onclick = function () { viewFinalMap = true; RE.setState(S); };
    $("overResults").onclick = function () { viewFinalMap = false; RE.setState(S); };
  }

  function bindAll() {
    bindEscape(); bindTabs(); bindMap(); bindLobby(); bindTips(); bindGuides(); bindSegs();
  }
  document.addEventListener("DOMContentLoaded", bindAll);
  if (document.readyState !== "loading") bindAll();
})();
