/* Per-structure tile art.
 *
 * Every building used to draw the same little house and every wonder the same
 * star, so a glance at the map told you a tile was built on but never what
 * stood there. Each entry here draws one structure, centred on the tile and
 * sized to fill it: buildings to about 0.45 of the hex radius, wonders larger
 * still, because a wonder is meant to change the look of its tile.
 *
 * Drawing conventions, to keep twenty-five pictures looking like one set:
 *   - the caller sets a dark ink stroke, round joins and the line width; a
 *     shape that wants a hairline uses thin().
 *   - everything is expressed in units of `s`, the hex radius, so the art
 *     scales with the zoom.
 *   - the top two corners of a tile carry the resource and worked-tile
 *     markers, so art keeps clear of them by sitting a little low.
 */
(function (global) {
  var STONE = "#d9dee6", WARM = "#e3c78a", DEEP = "#8e9bb0", TEAL = "#5ce6d6",
      PAPER = "#f4f7fb", PAGE = "#e2e8f1", WOOD = "#a9713f", MIDWOOD = "#c08a52",
      DARKWOOD = "#7d5330", RED = "#c96a6a", GOLD = "#ffd24a", WATER = "#7fc4e8",
      BRONZE = "#c9a227", SHADOW = "#b3bcca", GLASS = "#b9c8dc", DARK = "#2b3444",
      HELIX_A = "#e05a5a", HELIX_B = "#5a9fe0", VERDIGRIS = "#7fb3a3",
      TILE = "#b5653a", TEAL_D = "#4f9e94", THATCH = "#d9b45a", BURLAP = "#d8c49a",
      WHEAT = "#f0c24b", BRICK = "#b0624a", SLATE = "#6b7486";

  function P(c, pts, fill) {
    c.beginPath();
    pts.forEach(function (p, i) { i ? c.lineTo(p[0], p[1]) : c.moveTo(p[0], p[1]); });
    c.closePath();
    if (fill) { c.fillStyle = fill; c.fill(); }
    c.stroke();
  }
  function R(c, x, y, w, h, fill) {
    c.beginPath(); c.rect(x - w / 2, y - h / 2, w, h);
    if (fill) { c.fillStyle = fill; c.fill(); }
    c.stroke();
  }
  function L(c, a, b, d, e) {
    c.beginPath(); c.moveTo(a, b); c.lineTo(d, e); c.stroke();
  }
  function C(c, x, y, r, fill) {
    c.beginPath(); c.arc(x, y, r, 0, 6.283);
    if (fill) { c.fillStyle = fill; c.fill(); }
    c.stroke();
  }
  function dome(c, x, y, r, fill) {
    c.beginPath(); c.arc(x, y, r, Math.PI, 0, false); c.closePath();
    if (fill) { c.fillStyle = fill; c.fill(); }
    c.stroke();
  }
  function arch(c, x, y, r) {
    c.beginPath(); c.arc(x, y, r, Math.PI, 0, false); c.stroke();
  }
  // An arched opening (window, door, arcade): bottom centre at (x, y).
  function arched(c, x, y, w, h, fill) {
    c.beginPath();
    c.moveTo(x - w/2, y); c.lineTo(x - w/2, y - h + w/2);
    c.arc(x, y - h + w/2, w/2, Math.PI, 0, false);
    c.lineTo(x + w/2, y); c.closePath();
    if (fill) { c.fillStyle = fill; c.fill(); }
    c.stroke();
  }
  function thin(c, f) {
    c.save(); c.lineWidth = Math.max(0.7, c.lineWidth * 0.55); f(); c.restore();
  }
  var BUILDINGS = {
    monument: function (c, x, y, s) {
      // An obelisk with a gilt tip and a carved band on a stepped plinth, a
      // laurel wreath on its face, low stone posts either side.
      R(c, x, y + s*.39, s*.56, s*.045, SHADOW);                           // steps
      R(c, x, y + s*.35, s*.46, s*.045, STONE);
      R(c, x, y + s*.27, s*.30, s*.12, STONE);                            // plinth
      R(c, x, y + s*.205, s*.34, s*.03, WARM);                            // its cornice
      [-1, 1].forEach(function (i) {                                       // posts
        var px = x + i * s*.25;
        R(c, px, y + s*.29, s*.05, s*.10, STONE);
        C(c, px, y + s*.235, s*.025, GOLD);
      });
      P(c, [[x - s*.085, y + s*.19], [x - s*.06, y - s*.20], [x + s*.06, y - s*.20], [x + s*.085, y + s*.19]], STONE);
      F(c, [[x + s*.005, y - s*.20], [x + s*.06, y - s*.20], [x + s*.085, y + s*.19], [x + s*.01, y + s*.19]], "rgba(20,28,40,.16)");
      thin(c, function () {                                                // carved band
        L(c, x - s*.071, y - s*.03, x + s*.071, y - s*.03);
        L(c, x - s*.073, y - s*.005, x + s*.073, y - s*.005);
      });
      P(c, [[x - s*.06, y - s*.20], [x, y - s*.32], [x + s*.06, y - s*.20]], GOLD);
      var wx = x, wy = y + s*.275, wr = s*.042;                            // the wreath
      c.save(); c.strokeStyle = "#3f6a2a"; c.lineWidth *= 1.4;
      c.beginPath(); c.arc(wx, wy, wr, Math.PI * 0.62, Math.PI * 2.38); c.stroke();
      c.restore();
      c.save(); c.lineWidth *= 0.5;
      for (var k = 0; k < 9; k++) {
        var t = Math.PI * (0.70 + k * 0.205);
        c.save(); c.translate(wx + Math.cos(t) * wr, wy + Math.sin(t) * wr); c.rotate(t + Math.PI / 2);
        E(c, 0, 0, s*.019, s*.010, "#7fb35a");
        c.restore();
      }
      c.restore();
    },
    granary: function (c, x, y, s) {
      // A plank storehouse raised on staddle stones (to keep the grain dry and
      // the mice out) under a thatched roof; sacks and a sheaf of wheat by it.
      [-1, 0, 1].forEach(function (i) {                                    // staddle stones
        var sx = x + i * s*.17;
        P(c, [[sx - s*.025, y + s*.37], [sx + s*.025, y + s*.37], [sx + s*.02, y + s*.30], [sx - s*.02, y + s*.30]], STONE);
        E(c, sx, y + s*.295, s*.05, s*.018, STONE);
      });
      R(c, x, y + s*.27, s*.52, s*.04, DARKWOOD);                         // floor beam
      R(c, x, y + s*.13, s*.46, s*.24, MIDWOOD);                          // plank walls
      thin(c, function () {
        [-3, -2, -1, 1, 2, 3].forEach(function (i) { L(c, x + i * s*.066, y + s*.01, x + i * s*.066, y + s*.25); });
      });
      R(c, x, y + s*.15, s*.11, s*.18, DARKWOOD);                         // door
      P(c, [[x - s*.32, y + s*.02], [x + s*.32, y + s*.02],
            [x + s*.16, y - s*.25], [x - s*.16, y - s*.25]], THATCH);       // thatch
      thin(c, function () {
        [-0.6, -0.2, 0.2, 0.6].forEach(function (f) {
          L(c, x + f * s*.30, y + s*.015, x + f * s*.15, y - s*.24);
        });
        L(c, x - s*.25, y - s*.08, x + s*.25, y - s*.08);
      });
      [[-.37, .33], [-.29, .35]].forEach(function (p) {                    // sacks
        c.beginPath();
        c.moveTo(x + s*(p[0] - .045), y + s*(p[1] + .04));
        c.quadraticCurveTo(x + s*(p[0] - .055), y + s*(p[1] - .04), x + s*p[0], y + s*(p[1] - .05));
        c.quadraticCurveTo(x + s*(p[0] + .055), y + s*(p[1] - .04), x + s*(p[0] + .045), y + s*(p[1] + .04));
        c.closePath(); c.fillStyle = BURLAP; c.fill(); c.stroke();
      });
      thin(c, function () {                                                // a sheaf of wheat
        var wx = x + s*.35, wy = y + s*.38;
        c.save(); c.strokeStyle = "#8a6a1e";
        [-0.35, -0.15, 0, 0.15, 0.35].forEach(function (a) {
          L(c, wx, wy, wx + Math.sin(a) * s*.15, wy - Math.cos(a) * s*.15);
        });
        c.restore();
        [-0.35, -0.15, 0, 0.15, 0.35].forEach(function (a) {
          E(c, wx + Math.sin(a) * s*.15, wy - Math.cos(a) * s*.15, s*.016, s*.032, WHEAT, true);
        });
        L(c, wx - s*.04, wy - s*.06, wx + s*.04, wy - s*.06);
      });
    },
    intel_bureau: function (c, x, y, s) {
      // A ministry in pale stone under a slate mansard roof: shutters drawn on
      // all but one lit window, and a radio mast on the roof sending its signal.
      R(c, x, y + s*.395, s*.60, s*.05, SHADOW);
      R(c, x, y + s*.20, s*.50, s*.34, STONE);
      F(c, [[x + s*.10, y + s*.03], [x + s*.25, y + s*.03], [x + s*.25, y + s*.37], [x + s*.10, y + s*.37]], "rgba(20,28,40,.14)");
      P(c, [[x - s*.28, y + s*.03], [x + s*.28, y + s*.03], [x + s*.22, y - s*.10], [x - s*.22, y - s*.10]], SLATE);
      R(c, x, y + s*.03, s*.58, s*.035, DEEP);                            // cornice
      thin(c, function () {
        [-1, 1].forEach(function (i) { R(c, x + i * s*.11, y - s*.03, s*.06, s*.06, DARK); });   // dormers
        [-1, 0, 1].forEach(function (i) {
          R(c, x + i * s*.15, y + s*.13, s*.08, s*.09, i === 1 ? GOLD : DARK);
          if (i !== 1) L(c, x + i * s*.15, y + s*.085, x + i * s*.15, y + s*.175);   // shutters
        });
        L(c, x - s*.25, y + s*.215, x + s*.25, y + s*.215);
      });
      arched(c, x, y + s*.37, s*.10, s*.13, DARKWOOD);                     // the door
      [-1, 1].forEach(function (i) { arched(c, x + i * s*.15, y + s*.33, s*.07, s*.09, GLASS); });
      var mx = x + s*.13, top = y - s*.42;                                  // radio mast
      L(c, mx, y - s*.10, mx, top);
      thin(c, function () {
        L(c, mx, y - s*.27, mx - s*.04, y - s*.10);
        L(c, mx, y - s*.27, mx + s*.04, y - s*.10);
        [0.065, 0.12].forEach(function (r) {
          c.beginPath(); c.arc(mx, top, s*r, -1.0, -0.2); c.stroke();
          c.beginPath(); c.arc(mx, top, s*r, Math.PI + 0.2, Math.PI + 1.0); c.stroke();
        });
      });
      C(c, mx, top, s*.024, RED);                                           // its light
    },
    survey_office: function (c, x, y, s) {
      // A land office with a theodolite set up outside on its tripod.
      R(c, x - s*.05, y + s*.39, s*.52, s*.05, SHADOW);
      R(c, x - s*.07, y + s*.19, s*.40, s*.34, PAPER);
      P(c, [[x - s*.30, y + s*.02], [x + s*.16, y + s*.02], [x - s*.07, y - s*.17]], DEEP);
      thin(c, function () {
        R(c, x - s*.16, y + s*.14, s*.10, s*.09, GLASS);
        R(c, x + s*.04, y + s*.12, s*.10, s*.08, PAGE);                    // a map in the window
        L(c, x + s*.005, y + s*.12, x + s*.075, y + s*.12);
      });
      R(c, x + s*.04, y + s*.29, s*.09, s*.16, DARKWOOD);
      var tx = x + s*.29;                                                  // the tripod
      L(c, tx, y + s*.03, tx - s*.08, y + s*.38);
      L(c, tx, y + s*.03, tx + s*.08, y + s*.38);
      L(c, tx, y + s*.03, tx + s*.01, y + s*.38);
      R(c, tx, y - s*.01, s*.13, s*.06, BRONZE);
      thin(c, function () { C(c, tx - s*.065, y - s*.01, s*.025, GLASS); });
    },
    watchtower: function (c, x, y, s) {
      // A tall stone tower, a lookout under a roof at the top, its beacon lit.
      R(c, x, y + s*.395, s*.36, s*.05, SHADOW);
      P(c, [[x - s*.14, y + s*.37], [x - s*.10, y - s*.07], [x + s*.10, y - s*.07], [x + s*.14, y + s*.37]], STONE);
      F(c, [[x + s*.02, y - s*.07], [x + s*.10, y - s*.07], [x + s*.14, y + s*.37], [x + s*.03, y + s*.37]], "rgba(20,28,40,.16)");
      thin(c, function () {
        L(c, x - s*.13, y + s*.20, x + s*.13, y + s*.20);
        L(c, x - s*.11, y + s*.04, x + s*.11, y + s*.04);
        R(c, x, y + s*.12, s*.025, s*.07, DARK);
      });
      arched(c, x, y + s*.37, s*.08, s*.13, DARKWOOD);
      R(c, x, y - s*.095, s*.32, s*.05, WOOD);                             // lookout floor
      [-1, 1].forEach(function (i) { L(c, x + i * s*.13, y - s*.12, x + i * s*.13, y - s*.25); });
      flame(c, x, y - s*.12, s*.12, FLAME, GOLD);                          // the beacon
      P(c, [[x - s*.19, y - s*.25], [x + s*.19, y - s*.25], [x, y - s*.38]], TILE);
    },
    walls: function (c, x, y, s) {
      // A curtain wall between two towers, an arched gate with its portcullis.
      var top = y - s*.02, bot = y + s*.36;
      R(c, x, (top + bot) / 2, s*.52, bot - top, STONE);
      [-1.5, -0.5, 0.5, 1.5].forEach(function (i) { R(c, x + i * s*.11, top - s*.035, s*.06, s*.07, STONE); });
      [-1, 1].forEach(function (i) {
        var tx = x + i * s*.28, tt = y - s*.14;
        R(c, tx, (tt + bot) / 2, s*.17, bot - tt, i < 0 ? STONE : SHADOW);
        [-1, 1].forEach(function (j) { R(c, tx + j * s*.05, tt - s*.035, s*.05, s*.07, i < 0 ? STONE : SHADOW); });
        thin(c, function () { R(c, tx, y + s*.06, s*.025, s*.08, DARK); });
      });
      thin(c, function () {
        L(c, x - s*.20, y + s*.12, x + s*.20, y + s*.12);
        L(c, x - s*.20, y + s*.24, x + s*.20, y + s*.24);
      });
      arched(c, x, bot, s*.14, s*.22, DARK);
      thin(c, function () {
        c.save(); c.strokeStyle = BRONZE_D;
        [-1, 0, 1].forEach(function (i) { L(c, x + i * s*.04, bot - s*.18, x + i * s*.04, bot); });
        L(c, x - s*.07, bot - s*.10, x + s*.07, bot - s*.10);
        c.restore();
      });
    },
    // A domed reading room (after the Radcliffe Camera): a rotunda under a
    // lead dome with a gilt lantern, low wings either side with tall windows
    // lit warm, a lit doorway with an open book above it, steps, and a lamp
    // at each corner.
    library: function (c, x, y, s) {
      var LIT = "#f3cf7a", DOME = "#a9bdd2", RIB = "rgba(52,66,92,.55)";
      scaled(c, x, y + s*.40, 0.92, function () {
        R(c, x, y + s*.385, s*.72, s*.045, SHADOW);                       // steps
        R(c, x, y + s*.345, s*.62, s*.04, STONE);
        [-1, 1].forEach(function (i) {                                     // the wings
          var wx = x + i * s*.21;
          R(c, wx, y + s*.20, s*.19, s*.25, STONE);
          F(c, [[wx + i * s*.095, y + s*.075], [wx + i * s*.05, y + s*.075],
                [wx + i * s*.05, y + s*.325], [wx + i * s*.095, y + s*.325]], "rgba(20,28,40,.10)");
          thin(c, function () {
            R(c, wx, y + s*.062, s*.215, s*.034, WARM);                    // cornice
            L(c, wx - s*.095, y + s*.036, wx + s*.095, y + s*.036);        // balustrade
          });
          arched(c, wx, y + s*.29, s*.075, s*.17, LIT);                    // a tall lit window
          thin(c, function () { L(c, wx, y + s*.29, wx, y + s*.16); });   // its glazing bar
        });
        R(c, x, y + s*.175, s*.25, s*.32, PAPER);                          // the rotunda's front
        thin(c, function () {                                              // pilasters
          L(c, x - s*.105, y + s*.03, x - s*.105, y + s*.325);
          L(c, x + s*.105, y + s*.03, x + s*.105, y + s*.325);
        });
        arched(c, x, y + s*.33, s*.09, s*.165, LIT);                       // lit doorway
        thin(c, function () {
          P(c, [[x - s*.075, y + s*.15], [x, y + s*.105], [x + s*.075, y + s*.15]], WARM);   // its pediment
          C(c, x, y + s*.06, s*.03, GLASS);                                // a round window above
          R(c, x, y + s*.005, s*.29, s*.035, WARM);                        // cornice
        });
        R(c, x, y - s*.06, s*.22, s*.095, STONE);                          // the drum
        thin(c, function () {
          [-0.065, 0, 0.065].forEach(function (f) { arched(c, x + f * s, y - s*.025, s*.03, s*.06, GLASS); });
        });
        thin(c, function () { R(c, x, y - s*.115, s*.245, s*.02, WARM); });
        dome(c, x, y - s*.125, s*.12, DOME);                               // the dome
        F(c, [[x + s*.03, y - s*.128], [x + s*.117, y - s*.128], [x + s*.09, y - s*.195], [x + s*.035, y - s*.235]],
          "rgba(30,44,70,.18)");
        c.save(); c.strokeStyle = RIB; c.lineWidth *= 0.45;               // its ribs
        [-0.55, 0, 0.55].forEach(function (f) {
          c.beginPath(); c.moveTo(x + f * s*.12, y - s*.127);
          c.quadraticCurveTo(x + f * s*.10, y - s*.21, x, y - s*.243); c.stroke();
        });
        c.restore();
        R(c, x, y - s*.262, s*.04, s*.04, PAPER);                          // the lantern
        dome(c, x, y - s*.282, s*.024, GOLD);
        thin(c, function () { L(c, x, y - s*.306, x, y - s*.335); C(c, x, y - s*.34, s*.011, GOLD); });
        [-1, 1].forEach(function (i) {                                     // lamps
          var lx = x + i * s*.345;
          thin(c, function () { L(c, lx, y + s*.36, lx, y + s*.245); });
          C(c, lx, y + s*.235, s*.02, LIT);
        });
      });
    },
    workshop: function (c, x, y, s) {
      // A timber-framed workshop, its big door open on the anvil, a cog sign.
      R(c, x, y + s*.39, s*.64, s*.05, SHADOW);
      R(c, x, y + s*.18, s*.56, s*.36, PAGE);
      c.save(); c.strokeStyle = DARKWOOD; c.lineWidth *= 1.2;              // the timber frame
      L(c, x - s*.28, y + s*.00, x - s*.28, y + s*.36); L(c, x + s*.28, y + s*.00, x + s*.28, y + s*.36);
      L(c, x - s*.28, y + s*.03, x + s*.28, y + s*.03);
      L(c, x + s*.10, y + s*.03, x + s*.10, y + s*.36);
      L(c, x + s*.10, y + s*.20, x + s*.28, y + s*.03);
      c.restore();
      P(c, [[x - s*.34, y + s*.01], [x + s*.34, y + s*.01], [x, y - s*.23]], TILE);
      R(c, x - s*.08, y + s*.235, s*.26, s*.25, DARK);                    // open door
      P(c, [[x - s*.17, y + s*.27], [x - s*.04, y + s*.27], [x - s*.06, y + s*.30], [x + s*.01, y + s*.30],
            [x + s*.01, y + s*.33], [x - s*.14, y + s*.33], [x - s*.14, y + s*.30], [x - s*.12, y + s*.30]], SHADOW);
      c.save(); c.translate(x + s*.19, y + s*.16);                         // cog sign
      for (var k = 0; k < 8; k++) {
        c.save(); c.rotate(k * Math.PI / 4); R(c, 0, -s*.065, s*.03, s*.03, DEEP); c.restore();
      }
      C(c, 0, 0, s*.055, DEEP); thin(c, function () { C(c, 0, 0, s*.02, PAGE); });
      c.restore();
    },
    market: function (c, x, y, s) {
      // A market hall: an arcade under a tiled roof with a coin sign, and
      // two striped stalls in front with their produce.
      R(c, x, y + s*.40, s*.68, s*.04, SHADOW);
      R(c, x, y + s*.13, s*.58, s*.28, STONE);
      P(c, [[x - s*.35, y - s*.01], [x + s*.35, y - s*.01],
            [x + s*.26, y - s*.17], [x - s*.26, y - s*.17]], TILE);        // roof
      thin(c, function () { L(c, x - s*.30, y - s*.09, x + s*.30, y - s*.09); });
      [-1, 0, 1].forEach(function (i) { arched(c, x + i * s*.18, y + s*.27, s*.10, s*.18, DARK); });
      thin(c, function () { C(c, x, y + s*.04, s*.035, GOLD); });          // the coin sign
      [-1, 1].forEach(function (i) {
        var ax = x + i * s*.21, top = y + s*.23, bot = y + s*.30;
        [0, 1, 2, 3].forEach(function (k) {                                // striped awning
          var u0 = -0.5 + k / 4, u1 = u0 + 0.25;
          P(c, [[ax + u0 * s*.21, bot], [ax + u1 * s*.21, bot],
                [ax + u1 * s*.16, top], [ax + u0 * s*.16, top]], k % 2 ? PAPER : (i < 0 ? RED : TEAL_D));
        });
        R(c, ax, y + s*.35, s*.18, s*.065, WOOD);                          // the counter
        thin(c, function () {
          [["#e8955a", -.06], ["#7cc96b", 0], [GOLD, .06]].forEach(function (f) {
            C(c, ax + s*f[1] * .8, y + s*.31, s*.022, f[0]);
          });
        });
      });
    },
    consulate: function (c, x, y, s) {
      // An embassy: two storeys, a balcony over the door, the flag on the roof.
      R(c, x, y + s*.39, s*.62, s*.05, SHADOW);
      R(c, x, y + s*.16, s*.52, s*.40, PAPER);
      P(c, [[x - s*.28, y - s*.06], [x + s*.28, y - s*.06], [x + s*.20, y - s*.16], [x - s*.20, y - s*.16]], SHADOW);
      R(c, x, y - s*.045, s*.58, s*.04, WARM);                            // cornice
      thin(c, function () {
        L(c, x - s*.26, y + s*.15, x + s*.26, y + s*.15);
        [-1, 0, 1].forEach(function (i) { R(c, x + i * s*.16, y + s*.05, s*.08, s*.11, GLASS); });
        [-1, 1].forEach(function (i) { arched(c, x + i * s*.16, y + s*.33, s*.08, s*.14, GLASS); });
      });
      arched(c, x, y + s*.36, s*.11, s*.19, DARKWOOD);                    // door
      R(c, x, y + s*.15, s*.22, s*.03, DEEP);                             // balcony
      thin(c, function () { [-2, -1, 0, 1, 2].forEach(function (i) { L(c, x + i * s*.05, y + s*.135, x + i * s*.05, y + s*.10); }); });
      L(c, x, y - s*.16, x, y - s*.44);                                   // the flag
      P(c, [[x, y - s*.44], [x + s*.19, y - s*.39], [x, y - s*.33]], TEAL);
    },
    amphitheater: function (c, x, y, s) {
      // A bowl of tiered seats seen from above at an angle, its outer wall
      // pierced by two rows of arches, the sand of the arena in the middle.
      var rx = s*.38, ry = s*.15, top = y - s*.02, h = s*.30;
      c.beginPath();                                                     // the outer wall
      c.moveTo(x - rx, top); c.lineTo(x - rx, top + h);
      c.ellipse(x, top + h, rx, ry, 0, Math.PI, 0, true);
      c.lineTo(x + rx, top);
      c.ellipse(x, top, rx, ry, 0, 0, Math.PI, false);
      c.closePath(); c.fillStyle = SHADOW; c.fill(); c.stroke();
      thin(c, function () {
        [0.10, 0.21].forEach(function (row) {
          for (var i = 1; i < 8; i++) {
            var t = Math.PI * i / 8, ax = x - rx * Math.cos(t), base = top + Math.sin(t) * ry + s * row + s*.06;
            arched(c, ax, base, s*.045 * (0.55 + 0.45 * Math.sin(t)), s*.07, DARK);
          }
        });
      });
      E(c, x, top, rx, ry, STONE);                                       // the rim
      thin(c, function () {
        E(c, x, top + s*.01, rx * .78, ry * .74, "#c8cfda");             // tiers
        E(c, x, top + s*.02, rx * .55, ry * .50, PAGE);
        E(c, x, top + s*.025, rx * .32, ry * .28, SAND);                 // the arena
      });
    },
    observatory: function (c, x, y, s) {
      // A stone tower under a white dome, its slit open and a brass
      // telescope pointed at the sky.
      R(c, x, y + s*.39, s*.46, s*.05, SHADOW);                          // step
      R(c, x, y + s*.20, s*.38, s*.34, STONE);
      arched(c, x, y + s*.36, s*.10, s*.18, DARKWOOD);                   // door
      thin(c, function () { arched(c, x - s*.12, y + s*.15, s*.06, s*.10, GLASS);
                            arched(c, x + s*.12, y + s*.15, s*.06, s*.10, GLASS); });
      R(c, x, y + s*.03, s*.44, s*.05, WARM);                            // cornice
      dome(c, x, y, s*.21, PAPER);
      c.save();
      c.beginPath(); c.arc(x, y, s*.21, Math.PI, 0, false); c.clip();
      P(c, [[x - s*.035, y], [x + s*.035, y], [x + s*.035, y - s*.22], [x - s*.035, y - s*.22]], DARK);
      c.restore();
      c.save(); c.translate(x + s*.03, y - s*.10); c.rotate(-0.85);     // the telescope
      R(c, s*.05, 0, s*.20, s*.07, BRONZE);
      R(c, s*.155, 0, s*.035, s*.09, BRONZE_D);
      c.restore();
      sparkle(c, x + s*.27, y - s*.30, s*.055, GOLD);
    },
    research_lab: function (c, x, y, s) {
      // A modern lab: two floors of glass behind white sunshade fins, a glazed
      // atrium stepped back on top under a sloping glass roof, a white tower
      // with a lit glass strip and a benzene-ring sign, a green roof.
      var CURTAIN = "#a8cde6", LAB = "rgba(142,240,228,.85)", SHEEN = "rgba(255,255,255,.32)",
          GREEN = "#7fb069", GREEN_D = "#5b8f4a";
      function soft(f) {                       // glazing bars: light ink, so the glass stays bright
        c.save(); c.strokeStyle = "rgba(52,66,92,.45)"; c.lineWidth *= 0.45; f(); c.restore();
      }
      R(c, x, y + s*.39, s*.76, s*.045, SHADOW);                         // plaza
      R(c, x, y + s*.355, s*.68, s*.03, STONE);
      // The atrium on the roof: glass under a roof that slopes up to the right.
      var al = x - s*.25, ar = x + s*.10;
      P(c, [[al, y - s*.035], [ar, y - s*.035], [ar, y - s*.215], [al, y - s*.135]], CURTAIN);
      F(c, [[al + s*.06, y - s*.035], [al + s*.14, y - s*.035], [al + s*.20, y - s*.175], [al + s*.12, y - s*.16]], LAB);
      F(c, [[al, y - s*.07], [al + s*.07, y - s*.148], [al + s*.11, y - s*.155], [al, y - s*.035]], SHEEN);
      soft(function () {
        for (var m = 1; m < 5; m++) {
          var mx = al + (ar - al) * m / 5;
          L(c, mx, y - s*.035, mx, y - s*.135 - (s*.08) * m / 5);
        }
        L(c, al, y - s*.085, ar, y - s*.125);                             // a transom
      });
      c.save(); c.lineWidth *= 1.25;
      L(c, al - s*.015, y - s*.13, ar + s*.015, y - s*.222);              // the glass roof's edge
      c.restore();
      // Green roof on the right of the lower block.
      thin(c, function () {
        [[0.15, 0.035], [0.205, 0.03], [0.255, 0.032]].forEach(function (b) {
          dome(c, x + s*b[0], y - s*.035, s*b[1], b[0] > 0.2 ? GREEN_D : GREEN);
        });
      });
      // The lower block: two floors of glass, two labs lit.
      var gl = x - s*.31, gr = x + s*.30, gt = y - s*.035, gb = y + s*.34;
      P(c, [[gl, gt], [gr, gt], [gr, gb], [gl, gb]], CURTAIN);
      var mid = (gt + gb) / 2;
      F(c, [[x - s*.24, gt], [x - s*.12, gt], [x - s*.12, mid], [x - s*.24, mid]], LAB);
      F(c, [[x + s*.0, mid], [x + s*.12, mid], [x + s*.12, gb], [x + s*.0, gb]], LAB);
      F(c, [[gl, gt + s*.16], [gl + s*.16, gt], [gl + s*.25, gt], [gl, gt + s*.25]], SHEEN);   // reflections
      F(c, [[x + s*.04, gb], [gr, gt + s*.12], [gr, gt + s*.18], [x + s*.10, gb]], SHEEN);
      R(c, (gl + gr) / 2, gt, gr - gl + s*.03, s*.028, PAPER);           // roof edge
      R(c, (gl + gr) / 2, mid, gr - gl + s*.01, s*.02, PAPER);           // floor slab
      soft(function () { L(c, gl, (gt + mid) / 2, gr, (gt + mid) / 2); L(c, gl, (mid + gb) / 2, gr, (mid + gb) / 2); });
      for (var f = 1; f < 10; f++) {                                     // slim pale fins
        var fx = gl + (gr - gl) * f / 10;
        if (f === 5) continue;                                           // the entrance
        F(c, [[fx - s*.006, gt], [fx + s*.006, gt], [fx + s*.006, gb], [fx - s*.006, gb]], "rgba(228,236,244,.6)");
      }
      // The entrance: a glass atrium under a thin canopy.
      R(c, x - s*.01, y + s*.29, s*.12, s*.10, "#d8ecf8");
      thin(c, function () { L(c, x - s*.01, y + s*.24, x - s*.01, y + s*.34); });
      R(c, x - s*.01, y + s*.235, s*.18, s*.016, PAPER);
      // The tower: white, a lit glass strip, the sign on top.
      R(c, x + s*.235, y + s*.125, s*.13, s*.43, PAPER);
      R(c, x + s*.235, y + s*.17, s*.03, s*.24, LAB);
      soft(function () {
        [0.10, 0.17, 0.24].forEach(function (f) { L(c, x + s*.22, y + s*f, x + s*.25, y + s*f); });
        c.beginPath();                                                    // the benzene ring
        for (var h = 0; h < 6; h++) {
          var a = Math.PI / 3 * h + Math.PI / 6;
          c[h ? "lineTo" : "moveTo"](x + s*.235 + s*.034 * Math.cos(a), y - s*.025 + s*.034 * Math.sin(a));
        }
        c.closePath(); c.fillStyle = TEAL; c.fill(); c.stroke();
        C(c, x + s*.235, y - s*.025, s*.016, PAPER);
      });
      [-1, 1].forEach(function (i) {                                     // bollard lights
        var lx = x + i * s*.365;
        thin(c, function () { L(c, lx, y + s*.37, lx, y + s*.30); });
        C(c, lx, y + s*.295, s*.016, PAPER);
      });
    },
    aqueduct: function (c, x, y, s) {
      // Two tiers of arches carrying the water channel across the tile.
      R(c, x, y + s*.20, s*.70, s*.34, STONE);                            // lower tier
      [-1, 0, 1].forEach(function (i) { arched(c, x + i * s*.22, y + s*.37, s*.15, s*.28, DARK); });
      R(c, x, y - s*.07, s*.70, s*.20, STONE);                            // upper tier
      [-1.5, -0.5, 0.5, 1.5].forEach(function (i) { arched(c, x + i * s*.16, y + s*.03, s*.09, s*.13, DARK); });
      F(c, [[x + s*.35, y - s*.17], [x + s*.35, y + s*.37], [x + s*.31, y + s*.37], [x + s*.31, y - s*.17]], "rgba(20,28,40,.16)");
      R(c, x, y - s*.19, s*.74, s*.05, SHADOW);                           // the channel
      c.save(); c.fillStyle = WATER; c.fillRect(x - s*.35, y - s*.215, s*.70, s*.025); c.restore();
    },
    satellite: function (c, x, y, s) {
      // It goes up on a Watchtower, so the tower is drawn with it: a big dish
      // on a platform where the lookout was, a red light by the feed.
      R(c, x, y + s*.395, s*.34, s*.05, SHADOW);
      P(c, [[x - s*.13, y + s*.37], [x - s*.09, y + s*.02], [x + s*.09, y + s*.02], [x + s*.13, y + s*.37]], STONE);
      F(c, [[x + s*.02, y + s*.02], [x + s*.09, y + s*.02], [x + s*.13, y + s*.37], [x + s*.03, y + s*.37]], "rgba(20,28,40,.16)");
      thin(c, function () { L(c, x - s*.11, y + s*.20, x + s*.11, y + s*.20); });
      arched(c, x, y + s*.37, s*.08, s*.13, DARKWOOD);
      R(c, x, y + s*.005, s*.30, s*.05, DEEP);                             // platform
      P(c, [[x - s*.04, y - s*.02], [x + s*.04, y - s*.02], [x + s*.02, y - s*.11], [x - s*.02, y - s*.11]], DEEP);
      c.save(); c.translate(x - s*.02, y - s*.17); c.rotate(-0.45);        // the dish
      c.beginPath(); c.ellipse(0, 0, s*.27, s*.12, 0, 0, 6.283);
      c.fillStyle = PAPER; c.fill(); c.stroke();
      thin(c, function () {
        c.beginPath(); c.ellipse(0, s*.01, s*.17, s*.07, 0, 0, 6.283); c.fillStyle = PAGE; c.fill(); c.stroke();
        L(c, -s*.22, -s*.02, 0, -s*.17); L(c, s*.22, -s*.02, 0, -s*.17); L(c, 0, s*.10, 0, -s*.17);
      });
      C(c, 0, -s*.17, s*.025, GOLD);
      c.restore();
      C(c, x + s*.13, y - s*.03, s*.02, RED);
    },
    hospital: function (c, x, y, s) {
      // A white hospital: a tall centre block with the red cross, a wing on
      // each side, rows of windows.
      R(c, x, y + s*.39, s*.68, s*.05, SHADOW);
      [-1, 1].forEach(function (i) {
        R(c, x + i * s*.24, y + s*.22, s*.18, s*.30, PAGE);
        R(c, x + i * s*.24, y + s*.06, s*.20, s*.03, SHADOW);
        thin(c, function () {
          [0.14, 0.26].forEach(function (f) { R(c, x + i * s*.24, y + s*f, s*.09, s*.06, GLASS); });
        });
      });
      R(c, x, y + s*.15, s*.30, s*.44, PAPER);
      R(c, x, y - s*.075, s*.34, s*.04, SHADOW);
      var a = s*.03, b = s*.085, cy2 = y + s*.04;                          // the cross
      P(c, [[x - a, cy2 - b], [x + a, cy2 - b], [x + a, cy2 - a], [x + b, cy2 - a],
            [x + b, cy2 + a], [x + a, cy2 + a], [x + a, cy2 + b], [x - a, cy2 + b],
            [x - a, cy2 + a], [x - b, cy2 + a], [x - b, cy2 - a], [x - a, cy2 - a]], RED);
      thin(c, function () { [-1, 1].forEach(function (i) { R(c, x + i * s*.08, y + s*.22, s*.06, s*.07, GLASS); }); });
      arched(c, x, y + s*.37, s*.10, s*.10, GLASS);
    },
    bank: function (c, x, y, s) {
      // A strongroom of a building: pillars, a coin in the pediment, and a
      // round vault door where a front door would be.
      R(c, x, y + s*.39, s*.66, s*.05, SHADOW);
      R(c, x, y + s*.16, s*.58, s*.40, STONE);
      thin(c, function () {                                               // rusticated base
        L(c, x - s*.29, y + s*.30, x + s*.29, y + s*.30);
        [-0.2, 0, 0.2].forEach(function (f) { L(c, x + f * s, y + s*.30, x + f * s, y + s*.36); });
      });
      [-1, 1].forEach(function (i) { R(c, x + i * s*.22, y + s*.13, s*.07, s*.30, PAGE); });
      R(c, x, y - s*.05, s*.64, s*.05, WARM);
      P(c, [[x - s*.24, y - s*.075], [x, y - s*.21], [x + s*.24, y - s*.075]], WARM);
      C(c, x, y - s*.12, s*.04, GOLD);
      C(c, x, y + s*.17, s*.12, DEEP);                                    // vault door
      C(c, x, y + s*.17, s*.085, SHADOW);
      thin(c, function () {
        [0, 1, 2].forEach(function (k) {
          var a = k * Math.PI / 3;
          L(c, x - Math.cos(a) * s*.075, y + s*.17 - Math.sin(a) * s*.075,
               x + Math.cos(a) * s*.075, y + s*.17 + Math.sin(a) * s*.075);
        });
        C(c, x, y + s*.17, s*.022, GOLD);
      });
    },
    stock_exchange: function (c, x, y, s) {
      // A broad exchange hall: six columns under a pediment, a board in the
      // gable with a rising gold line, wide steps up to it.
      R(c, x, y + s*.39, s*.72, s*.05, SHADOW);
      R(c, x, y + s*.345, s*.66, s*.04, PAGE);                            // steps
      R(c, x, y + s*.31, s*.60, s*.03, PAGE);
      R(c, x, y + s*.15, s*.58, s*.30, STONE);
      for (var i = 0; i < 6; i++) R(c, x - s*.25 + i * s*.10, y + s*.15, s*.05, s*.29, PAGE);
      R(c, x, y - s*.02, s*.64, s*.05, WARM);
      P(c, [[x - s*.32, y - s*.045], [x, y - s*.22], [x + s*.32, y - s*.045]], WARM);
      R(c, x, y - s*.095, s*.22, s*.075, DARK);                            // the board
      c.save(); c.strokeStyle = GOLD; c.lineWidth = Math.max(1, s*.018);
      c.beginPath(); c.moveTo(x - s*.09, y - s*.07); c.lineTo(x - s*.04, y - s*.09);
      c.lineTo(x, y - s*.08); c.lineTo(x + s*.08, y - s*.12); c.stroke(); c.restore();
      thin(c, function () { arched(c, x, y + s*.30, s*.09, s*.13, DARKWOOD); });
    },
    mint: function (c, x, y, s) {
      // A stone mint: a great square-holed coin in its gable, new coins
      // stacked by the door, a short furnace chimney glowing at the top.
      R(c, x, y + s*.39, s*.62, s*.05, SHADOW);
      R(c, x + s*.24, y - s*.06, s*.08, s*.18, SHADOW);                   // chimney
      thin(c, function () { E(c, x + s*.24, y - s*.15, s*.03, s*.012, FLAME, true); });
      R(c, x, y + s*.20, s*.54, s*.34, STONE);
      P(c, [[x - s*.32, y + s*.03], [x, y - s*.20], [x + s*.32, y + s*.03]], SLATE);
      C(c, x, y + s*.02, s*.10, GOLD);                                    // the coin, square-holed
      thin(c, function () { C(c, x, y + s*.02, s*.075, GOLD); });
      R(c, x, y + s*.02, s*.04, s*.04, DEEP);
      [0, 1, 2].forEach(function (k) { E(c, x + s*.33, y + s*.375 - k * s*.03, s*.055, s*.018, GOLD); });   // new coins
      arched(c, x, y + s*.37, s*.11, s*.18, DARKWOOD);
      thin(c, function () { [-1, 1].forEach(function (i) { R(c, x + i * s*.16, y + s*.25, s*.08, s*.10, GLASS); }); });
    },
    hall_of_records: function (c, x, y, s) {
      // A stone hall of records: a stepped attic, tall barred windows, and the
      // state seal over the door.
      R(c, x, y + s*.39, s*.64, s*.05, SHADOW);
      R(c, x, y + s*.18, s*.56, s*.38, STONE);
      R(c, x, y - s*.03, s*.46, s*.07, WARM);
      R(c, x, y - s*.10, s*.28, s*.06, WARM);
      thin(c, function () {
        [-1, 1].forEach(function (i) { R(c, x + i * s*.245, y + s*.18, s*.04, s*.38, SHADOW); });
        [-1, 1].forEach(function (i) {
          R(c, x + i * s*.13, y + s*.20, s*.08, s*.22, GLASS);
          L(c, x + i * s*.13, y + s*.09, x + i * s*.13, y + s*.31);
          L(c, x + i * s*.13 - s*.04, y + s*.20, x + i * s*.13 + s*.04, y + s*.20);
        });
      });
      arched(c, x, y + s*.37, s*.10, s*.18, DARKWOOD);
      C(c, x, y + s*.07, s*.05, GOLD);                                    // the seal
      thin(c, function () { C(c, x, y + s*.07, s*.025, RED); });
    },
    // 0.49+: an Archive -- a stone hall whose open front is racked with scrolls.
    archive: function (c, x, y, s) {
      R(c, x, y + s*.37, s*.62, s*.06, SHADOW);                          // step
      R(c, x, y + s*.12, s*.54, s*.44, STONE);
      P(c, [[x - s*.32, y - s*.10], [x + s*.32, y - s*.10],
            [x + s*.27, y - s*.19], [x - s*.27, y - s*.19]], WARM);         // cornice
      R(c, x, y + s*.15, s*.40, s*.30, DARKWOOD);                        // the racks
      thin(c, function () {
        L(c, x - s*.20, y + s*.05, x + s*.20, y + s*.05);
        L(c, x - s*.20, y + s*.15, x + s*.20, y + s*.15);
        L(c, x - s*.20, y + s*.25, x + s*.20, y + s*.25);
        [0, 1, 2].forEach(function (row) {
          [-2, -1, 0, 1, 2].forEach(function (col) {
            if ((row + col) % 3 === 0) return;                            // a gap or two
            C(c, x + col * s*.075, y + s*.01 + row * s*.10, s*.03, PAPER);
          });
        });
      });
    },
    // The Royal Gallery: a long palace hall under a red roof with a gilt crown,
    // a great framed painting at its centre between two tall windows, and a
    // short flight of steps.
    royal_gallery: function (c, x, y, s) {
      var ROOF = "#a94a4a", CANVAS = "#5b8fb8";
      R(c, x, y + s*.385, s*.70, s*.045, SHADOW);                         // steps
      R(c, x, y + s*.345, s*.62, s*.04, STONE);
      R(c, x, y + s*.18, s*.60, s*.29, PAPER);                            // the hall
      F(c, [[x + s*.22, y + s*.04], [x + s*.30, y + s*.04], [x + s*.30, y + s*.325], [x + s*.22, y + s*.325]],
        "rgba(20,28,40,.10)");
      thin(c, function () { R(c, x, y + s*.035, s*.64, s*.03, WARM); });   // cornice
      P(c, [[x - s*.33, y + s*.02], [x + s*.33, y + s*.02], [x + s*.25, y - s*.09], [x - s*.25, y - s*.09]], ROOF);
      thin(c, function () {                                                // roof seams
        [-0.16, -0.05, 0.06, 0.17].forEach(function (f) { L(c, x + f * s, y + s*.02, x + f * s * 0.85, y - s*.09); });
      });
      [-1, 1].forEach(function (i) { arched(c, x + i * s*.21, y + s*.28, s*.07, s*.16, GLASS); });   // windows
      R(c, x, y + s*.17, s*.21, s*.19, GOLD);                             // the gilt frame...
      R(c, x, y + s*.17, s*.15, s*.13, CANVAS);                           // ...and its painting
      F(c, [[x - s*.075, y + s*.235], [x - s*.02, y + s*.17], [x + s*.02, y + s*.205],
            [x + s*.045, y + s*.185], [x + s*.075, y + s*.235]], "#4f7d3a");   // hills in it
      thin(c, function () { C(c, x + s*.04, y + s*.14, s*.018, "#f3cf7a"); });   // its sun
      // A gilt crown on the ridge.
      P(c, [[x - s*.065, y - s*.10], [x - s*.075, y - s*.175], [x - s*.035, y - s*.135], [x, y - s*.19],
            [x + s*.035, y - s*.135], [x + s*.075, y - s*.175], [x + s*.065, y - s*.10]], GOLD);
      thin(c, function () { C(c, x, y - s*.20, s*.014, RED); });
    },
    // A Museum: a columned front under a pediment, a gilt frame in its gable.
    // A classical museum: three steps, four columns with bases and capitals
    // before a shaded hall and its doorway, exhibition banners hung between
    // them, a stone beam across the capitals and the pediment resting on it,
    // a gilt plaque in its face.
    // A Healing temple: steps, four columns and a pediment with a green cross.
    healing_temple: function (c, x, y, s) {
      R(c, x, y + s*.375, s*.72, s*.05, SHADOW);
      R(c, x, y + s*.33, s*.64, s*.045, STONE);
      R(c, x, y + s*.15, s*.44, s*.31, PAGE);
      R(c, x, y + s*.21, s*.12, s*.19, DARK);
      [-0.25, -0.13, 0.13, 0.25].forEach(function (f) { R(c, x + f * s, y + s*.15, s*.055, s*.31, PAPER); });
      R(c, x, y - s*.03, s*.64, s*.05, STONE);
      P(c, [[x - s*.35, y - s*.055], [x, y - s*.27], [x + s*.35, y - s*.055]], TILE);
      thin(c, function () { R(c, x, y - s*.12, s*.035, s*.1, PAPER); R(c, x, y - s*.12, s*.1, s*.035, PAPER); });
    },
    museum: function (c, x, y, s) {
      scaled(c, x, y + s*.42, 1.05, function () {
        R(c, x, y + s*.395, s*.68, s*.045, SHADOW);                       // steps
        R(c, x, y + s*.355, s*.60, s*.04, STONE);
        R(c, x, y + s*.318, s*.52, s*.035, PAGE);
        R(c, x, y + s*.115, s*.44, s*.37, "#c4ccd8");                     // the hall behind
        arched(c, x, y + s*.30, s*.09, s*.17, DARK);                      // doorway
        [-0.20, -0.07, 0.07, 0.20].forEach(function (f) {                 // columns
          var cx = x + f * s;
          R(c, cx, y + s*.12, s*.05, s*.34, PAPER);
          F(c, [[cx + s*.006, y - s*.05], [cx + s*.025, y - s*.05], [cx + s*.025, y + s*.29], [cx + s*.006, y + s*.29]],
            "rgba(80,90,110,.18)");
          R(c, cx, y + s*.29, s*.07, s*.02, STONE);                       // base
          R(c, cx, y - s*.055, s*.075, s*.022, STONE);                    // capital
        });
        // Exhibition banners, hung from the beam between the outer columns.
        [[-0.135, "#b8433a"], [0.135, "#3f7fa8"]].forEach(function (bn) {
          var bx = x + bn[0] * s, top = y - s*.064, bot = y + s*.21, hw = s*.034;
          P(c, [[bx - hw, top], [bx + hw, top], [bx + hw, bot], [bx, bot - s*.03], [bx - hw, bot]], bn[1]);
          F(c, [[bx + hw * .2, top], [bx + hw, top], [bx + hw, bot], [bx + hw * .2, bot - s*.024]], "rgba(0,0,0,.16)");
          thin(c, function () {
            R(c, bx, top + s*.035, hw * 1.6, s*.012, GOLD);                // gold band
            C(c, bx, top + s*.09, s*.014, GOLD);                          // the emblem
            L(c, bx - hw * .6, top + s*.125, bx + hw * .6, top + s*.125);
            L(c, bx - hw * .6, top + s*.14, bx + hw * .4, top + s*.14);
          });
        });
        R(c, x, y - s*.09, s*.54, s*.05, STONE);                          // the beam on the capitals
        thin(c, function () { L(c, x - s*.26, y - s*.08, x + s*.26, y - s*.08); });
        P(c, [[x - s*.30, y - s*.115], [x, y - s*.27], [x + s*.30, y - s*.115]], WARM);   // pediment
        thin(c, function () {
          P(c, [[x - s*.22, y - s*.128], [x, y - s*.235], [x + s*.22, y - s*.128]], null);
          R(c, x, y - s*.165, s*.10, s*.04, GOLD);
          R(c, x, y - s*.165, s*.055, s*.02, RED);
        });
      });
    },
    // An Opera House: an arcade hung with red curtains, a gilt cornice, and a
    // verdigris barrel roof with a gilt statue on top.
    opera_house: function (c, x, y, s) {
      R(c, x, y + s*.39, s*.72, s*.05, SHADOW);                          // steps
      R(c, x, y + s*.20, s*.64, s*.34, STONE);
      [-1, 0, 1].forEach(function (i) { arched(c, x + i * s*.20, y + s*.37, s*.13, s*.25, RED); });
      thin(c, function () {                                                // curtain folds
        [-1, 0, 1].forEach(function (i) {
          var ax = x + i * s*.20;
          L(c, ax, y + s*.17, ax, y + s*.37);
        });
      });
      c.beginPath();                                                       // barrel roof
      c.moveTo(x - s*.29, y + s*.02);
      c.quadraticCurveTo(x, y - s*.38, x + s*.29, y + s*.02);
      c.closePath(); c.fillStyle = VERDIGRIS; c.fill(); c.stroke();
      thin(c, function () {
        [-0.5, 0, 0.5].forEach(function (f) {
          L(c, x + f * s*.29, y + s*.02, x + f * s*.13, y - s*.13);
        });
      });
      R(c, x, y + s*.03, s*.70, s*.05, GOLD);                             // gilt cornice
      L(c, x, y - s*.18, x, y - s*.24);                                   // the statue
      C(c, x, y - s*.27, s*.035, GOLD);
    }
  };

  /* Wonders: the most detailed art in the set. Each fills most of its tile,
   * stands on a base with a soft shadow, and has a lit and a shaded side
   * (light from the upper left), so a finished wonder reads as a landmark
   * rather than an icon.
   */
  var SAND = "#e8cf9c", SAND_D = "#c9a96a", BRONZE_D = "#9c7a17", FLAME = "#ff9f3a",
      SHADE = "rgba(20,28,40,.22)", DOME = "#9fb3c8";

  function F(c, pts, fill) {                  // fill only: shading, glows
    c.beginPath();
    pts.forEach(function (p, i) { i ? c.lineTo(p[0], p[1]) : c.moveTo(p[0], p[1]); });
    c.closePath(); c.fillStyle = fill; c.fill();
  }
  function E(c, x, y, rx, ry, fill, bare) {
    c.beginPath(); c.ellipse(x, y, rx, ry, 0, 0, 6.283);
    if (fill) { c.fillStyle = fill; c.fill(); }
    if (!bare) c.stroke();
  }
  function ground(c, x, y, s, w) {            // soft shadow under a wonder
    E(c, x, y + s*.50, s*w, s*.07, "rgba(0,0,0,.20)", true);
  }
  function sparkle(c, x, y, r, fill) {        // a four-point star
    P(c, [[x, y - r], [x + r*.28, y - r*.28], [x + r, y], [x + r*.28, y + r*.28],
          [x, y + r], [x - r*.28, y + r*.28], [x - r, y], [x - r*.28, y - r*.28]], fill);
  }
  function flame(c, x, y, h, outer, inner) {  // a teardrop flame, base at (x, y)
    c.beginPath();
    c.moveTo(x, y);
    c.bezierCurveTo(x - h*.45, y - h*.2, x - h*.25, y - h*.65, x, y - h);
    c.bezierCurveTo(x + h*.25, y - h*.65, x + h*.45, y - h*.2, x, y);
    c.fillStyle = outer; c.fill(); c.stroke();
    c.beginPath();
    c.moveTo(x, y - h*.08);
    c.bezierCurveTo(x - h*.22, y - h*.25, x - h*.1, y - h*.55, x, y - h*.7);
    c.bezierCurveTo(x + h*.1, y - h*.55, x + h*.22, y - h*.25, x, y - h*.08);
    c.fillStyle = inner; c.fill();
  }
  // Draw f() larger by k about the point (ax, ay), keeping the line weight.
  function scaled(c, ax, ay, k, f) {
    c.save();
    c.translate(ax, ay); c.scale(k, k); c.translate(-ax, -ay);
    c.lineWidth = c.lineWidth / k;
    f();
    c.restore();
  }
  function archway(c, x, y, w, h, fill) {     // an arched opening, bottom centre at (x, y)
    c.beginPath();
    c.moveTo(x - w/2, y); c.lineTo(x - w/2, y - h + w/2);
    c.arc(x, y - h + w/2, w/2, Math.PI, 0, false);
    c.lineTo(x + w/2, y); c.closePath();
    c.fillStyle = fill; c.fill();
  }

  var WONDERS = {
    // A marble temple of learning: stepped base, six shaded columns before a
    // lit doorway, a triglyph frieze and a pediment with an open book.
    great_library: function (c, x, y, s) {
      // After the Library of Celsus at Ephesus: a two-storey marble front of
      // paired columns with gilt capitals, three lit doorways with statues in
      // niches between, little pediments over the bays, lit upper windows, and
      // one wide pediment across the top with gilt finials. A bronze fire bowl
      // stands at each side of the steps.
      var LIT = "#f3cf7a", MARBLE = "#efe6d4", SHADE = "rgba(20,28,40,.22)";
      ground(c, x, y, s, .54);
      R(c, x, y + s*.45, s*.92, s*.07, "#c3cbd7");                         // steps
      R(c, x, y + s*.385, s*.80, s*.065, STONE);
      R(c, x, y + s*.07, s*.70, s*.58, MARBLE);                            // the facade
      F(c, [[x + s*.30, y - s*.22], [x + s*.35, y - s*.22], [x + s*.35, y + s*.36], [x + s*.30, y + s*.36]], SHADE);
      // Lower storey: three lit doorways, the middle one tallest, a niche with a statue between.
      arched(c, x, y + s*.355, s*.11, s*.24, LIT);
      [-1, 1].forEach(function (i) {
        arched(c, x + i * s*.20, y + s*.355, s*.08, s*.19, LIT);
        var nx = x + i * s*.105;                                           // niches with statues
        arched(c, nx, y + s*.30, s*.045, s*.10, DARK);
        thin(c, function () {
          P(c, [[nx - s*.012, y + s*.30], [nx - s*.009, y + s*.235], [nx + s*.009, y + s*.235], [nx + s*.012, y + s*.30]], PAPER);
          C(c, nx, y + s*.225, s*.011, PAPER);
        });
      });
      [-0.30, -0.255, -0.06, 0.06, 0.255, 0.30].forEach(function (f) {     // paired columns
        thin(c, function () { R(c, x + f * s, y + s*.245, s*.028, s*.24, PAPER); R(c, x + f * s, y + s*.12, s*.04, s*.015, GOLD); });
      });
      R(c, x, y + s*.09, s*.74, s*.04, STONE);                            // the cornice between storeys
      [-1, 0, 1].forEach(function (i) {                                    // little pediments over the bays
        var px = x + i * s*.20;
        P(c, [[px - s*.075, y + s*.07], [px, y + s*.025], [px + s*.075, y + s*.07]], WARM);
      });
      // Upper storey: three windows between paired columns.
      [-1, 0, 1].forEach(function (i) { arched(c, x + i * s*.20, y - s*.02, s*.07, s*.15, LIT); });
      [-0.30, -0.10, 0.10, 0.30].forEach(function (f) {
        thin(c, function () { R(c, x + f * s, y - s*.07, s*.026, s*.18, PAPER); R(c, x + f * s, y - s*.165, s*.036, s*.014, GOLD); });
      });
      [-1, 1].forEach(function (i) {                                       // fire bowls
        var bx = x + i * s*.44, by = y + s*.33;
        R(c, bx, by + s*.04, s*.03, s*.10, STONE);
        P(c, [[bx - s*.05, by - s*.03], [bx + s*.05, by - s*.03], [bx + s*.03, by + s*.0], [bx - s*.03, by + s*.0]], BRONZE);
        flame(c, bx, by - s*.03, s*.10, "#ff9a3c", "#ffe08a");
      });

      R(c, x, y - s*.20, s*.76, s*.045, STONE);
      P(c, [[x - s*.38, y - s*.225], [x, y - s*.36], [x + s*.38, y - s*.225]], WARM);
      F(c, [[x, y - s*.36], [x + s*.38, y - s*.225], [x, y - s*.225]], "rgba(20,28,40,.18)");
      thin(c, function () {
        P(c, [[x - s*.30, y - s*.235], [x, y - s*.33], [x + s*.30, y - s*.235]], null);
        C(c, x, y - s*.27, s*.025, GOLD);
      });
      [[-0.38, -0.225], [0, -0.36], [0.38, -0.225]].forEach(function (a) {
        thin(c, function () { C(c, x + a[0] * s, y + a[1] * s - s*.025, s*.025, GOLD); });
      });
    },
    // The pyramids of Giza: smooth sides with a pale cap, and the Sphinx in front.
    pyramid_of_retention: function (c, x, y, s) {
      ground(c, x, y, s, .60);
      P(c, [[x - s*.66, y + s*.48], [x + s*.66, y + s*.48], [x + s*.56, y + s*.36], [x - s*.56, y + s*.36]], "#e3cf9f");
      [[-.36, .40, .27, .40], [.12, .41, .46, .74], [-.14, .44, .16, .22]].forEach(function (p) {
        var px = x + s*p[0], py = y + s*p[1], w = s*p[2], h = s*p[3];
        P(c, [[px - w, py], [px, py - h], [px + w, py]], "#e4c17c");
        F(c, [[px, py - h], [px + w, py], [px + w*.24, py]], "rgba(130,86,30,.36)");
        thin(c, function () { [.2, .4, .6, .78].forEach(function (u) { c.save(); c.globalAlpha *= .4; L(c, px - w*(1 - u), py - h*u, px + w*(1 - u), py - h*u); c.restore(); }); });
      });
      P(c, [[x + s*.12 - s*.10, y + s*.41 - s*.58], [x + s*.12, y - s*.33], [x + s*.12 + s*.10, y + s*.41 - s*.58], [x + s*.12, y - s*.14]], "#f6ead0");
      P(c, [[x + s*.24, y + s*.47], [x + s*.24, y + s*.36], [x + s*.44, y + s*.34], [x + s*.44, y + s*.24], [x + s*.53, y + s*.24], [x + s*.55, y + s*.38], [x + s*.64, y + s*.42], [x + s*.64, y + s*.47]], "#cfa35e");
      thin(c, function () { L(c, x + s*.30, y + s*.42, x + s*.52, y + s*.42); });
    },
    // Hanging Gardens: three stone terraces stepping up, each planted along
    // its edge with greenery spilling over, trees crowning the top, and a
    // stream falling down one side into a pool.
    hanging_gardens: function (c, x, y, s) {
      ground(c, x, y, s, .58);
      var LEAF = "#5fa84a", LEAF2 = "#3f8a3a", VINE = "#4f9a44";
      var tiers = [[.56, .40, .22], [.42, .18, .20], [.28, -.02, .18]];   // half-width, base y, height
      tiers.forEach(function (t, i) {
        var hw = s * t[0], by = y + s * t[1], h = s * t[2];
        R(c, x, by - h / 2, hw * 2, h, i % 2 ? "#e6d6b4" : STONE);        // stone face
        thin(c, function () {                                             // arches along it
          var n = 4 - i;
          for (var k = 0; k < n; k++) {
            var ax = x - hw + hw * 2 * (k + 0.5) / n;
            archway(c, ax, by, s * .035, h * .55, "rgba(60,48,30,.55)");
          }
        });
        // Vines spilling down the face, then a dense hedge along the top edge.
        c.save(); c.strokeStyle = VINE; c.lineWidth = Math.max(0.9, s * .032); c.lineCap = "round";
        for (var v = 0; v < 6; v++) {
          var vx2 = x - hw * .85 + hw * 1.7 * v / 5;
          c.beginPath(); c.moveTo(vx2, by - h); c.quadraticCurveTo(vx2 + s * .02, by - h * .5, vx2 - s * .005, by - h * (v % 2 ? .2 : .35)); c.stroke();
        }
        c.restore();
        var n2 = 8 - i * 2;
        for (var j = 0; j <= n2; j++) {
          var vx = x - hw + hw * 2 * j / n2;
          c.save(); c.fillStyle = j % 2 ? LEAF2 : LEAF; c.strokeStyle = "rgba(30,60,30,.55)"; c.lineWidth = Math.max(0.6, s * .015);
          c.beginPath(); c.arc(vx, by - h - s * .01, s * .062, 0, 6.283); c.fill(); c.stroke(); c.restore();
        }
      });
      // Trees crowning the top terrace.
      [[-.14, .26], [0, .32], [.14, .26]].forEach(function (p) {
        var tx = x + s * p[0], ty = y - s * .22, th = s * p[1];
        c.save(); c.strokeStyle = WOOD; c.lineWidth = Math.max(1, s * .03);
        c.beginPath(); c.moveTo(tx, ty); c.lineTo(tx, ty - th * .5); c.stroke(); c.restore();
        c.save(); c.strokeStyle = "rgba(30,60,30,.6)"; c.lineWidth = Math.max(0.6, s * .015);
        [[0, -.62, .085, LEAF2], [-.05, -.52, .06, LEAF], [.05, -.52, .06, LEAF]].forEach(function (b) {
          c.fillStyle = b[3];
          c.beginPath(); c.arc(tx + s * b[0], ty + th * b[1], s * b[2], 0, 6.283); c.fill(); c.stroke();
        });
        c.restore();
      });
      // The stream down the right side and its pool.
      c.save();
      c.strokeStyle = WATER; c.lineWidth = Math.max(1.2, s * .05);
      c.beginPath();
      c.moveTo(x + s * .24, y - s * .14);
      c.quadraticCurveTo(x + s * .40, y - s * .02, x + s * .44, y + s * .14);
      c.quadraticCurveTo(x + s * .50, y + s * .30, x + s * .56, y + s * .40);
      c.stroke(); c.restore();
      c.beginPath(); c.ellipse(x + s * .56, y + s * .44, s * .12, s * .045, 0, 0, 6.283);
      c.fillStyle = WATER; c.fill(); c.stroke();
    },
    // Angkor Wat: five towers like lotus buds over long stone galleries, seen across the moat.
    the_metronome: function (c, x, y, s) {
      ground(c, x, y, s, .60);
      var ST = "#b9ab8c", SD = "#9c8e72";
      E(c, x, y + s*.44, s*.62, s*.09, "#5f9f98");
      function bud(bx, by, w, h) {
        c.beginPath(); c.moveTo(bx - w*.8, by);
        c.bezierCurveTo(bx - w*1.25, by - h*.45, bx - w*.55, by - h*.8, bx, by - h);
        c.bezierCurveTo(bx + w*.55, by - h*.8, bx + w*1.25, by - h*.45, bx + w*.8, by); c.closePath();
        c.fillStyle = ST; c.fill(); c.stroke();
        c.save(); c.clip(); F(c, [[bx + w*.1, by - h], [bx + w*1.2, by - h], [bx + w*1.2, by], [bx + w*.1, by]], "rgba(60,46,26,.28)"); c.restore();
        thin(c, function () { [.2, .4, .6, .77].forEach(function (u) { var q = w * (u < .5 ? 1 : 1.35 - u); L(c, bx - q*.9, by - h*u, bx + q*.9, by - h*u); }); });
      }
      bud(x - s*.25, y + s*.10, s*.075, s*.34); bud(x + s*.25, y + s*.10, s*.075, s*.34);
      R(c, x, y + s*.12, s*.62, s*.14, SD);
      bud(x, y + s*.08, s*.105, s*.62);
      bud(x - s*.42, y + s*.24, s*.06, s*.26); bud(x + s*.42, y + s*.24, s*.06, s*.26);
      R(c, x, y + s*.28, s*.98, s*.14, ST);
      P(c, [[x - s*.50, y + s*.21], [x - s*.46, y + s*.16], [x + s*.46, y + s*.16], [x + s*.50, y + s*.21]], "#7d705a");
      for (var i = 0; i < 11; i++) if (i !== 5) archway(c, x - s*.42 + i*s*.084, y + s*.34, s*.04, s*.09, DARK);
      P(c, [[x - s*.10, y + s*.36], [x - s*.10, y + s*.20], [x, y + s*.10], [x + s*.10, y + s*.20], [x + s*.10, y + s*.36]], ST);
      archway(c, x, y + s*.36, s*.08, s*.13, DARK);
      P(c, [[x - s*.05, y + s*.36], [x + s*.05, y + s*.36], [x + s*.09, y + s*.52], [x - s*.09, y + s*.52]], "#d3c6a6");
    },
    // The bronze giant of the harbour: a robed figure with a crown of rays and
    // a lit torch held high, on a stepped pedestal above the sea.
    colossus: function (c, x, y, s) {
      P(c, [[x - s*.62, y + s*.36], [x + s*.62, y + s*.36],
            [x + s*.58, y + s*.50], [x - s*.58, y + s*.50]], WATER);        // the sea
      thin(c, function () {
        [-.40, -.02, .36].forEach(function (f) {
          c.beginPath(); c.moveTo(x + s*(f - .10), y + s*.44);
          c.quadraticCurveTo(x + s*f, y + s*.39, x + s*(f + .10), y + s*.44); c.stroke();
        });
      });
      scaled(c, x, y + s*.39, 1.25, function () {
      R(c, x, y + s*.35, s*.44, s*.08, "#c3cbd7");                        // pedestal
      R(c, x, y + s*.26, s*.32, s*.10, STONE);
      F(c, [[x + s*.06, y + s*.21], [x + s*.16, y + s*.21], [x + s*.16, y + s*.31],
            [x + s*.06, y + s*.31]], SHADE);
      P(c, [[x - s*.15, y + s*.21], [x - s*.10, y - s*.14],
            [x + s*.10, y - s*.14], [x + s*.15, y + s*.21]], BRONZE);       // robe
      F(c, [[x + s*.02, y - s*.14], [x + s*.10, y - s*.14], [x + s*.15, y + s*.21],
            [x + s*.04, y + s*.21]], "rgba(110,80,10,.35)");
      thin(c, function () {
        c.save(); c.strokeStyle = BRONZE_D;
        L(c, x - s*.05, y - s*.08, x - s*.08, y + s*.19);
        L(c, x + s*.01, y - s*.06, x, y + s*.20);
        c.restore();
      });
      R(c, x - s*.15, y + s*.02, s*.07, s*.12, BRONZE_D);                 // tablet
      c.save(); c.lineWidth *= 1.6;
      L(c, x + s*.08, y - s*.10, x + s*.22, y - s*.38); c.restore();      // raised arm
      c.save(); c.strokeStyle = BRONZE; c.lineWidth *= 0.8;
      L(c, x + s*.08, y - s*.10, x + s*.22, y - s*.38); c.restore();
      R(c, x + s*.23, y - s*.41, s*.06, s*.07, BRONZE_D);                 // torch
      flame(c, x + s*.23, y - s*.44, s*.18, FLAME, GOLD);
      C(c, x, y - s*.22, s*.085, BRONZE);                                 // head
      thin(c, function () {
        for (var k = -2; k <= 2; k++) {
          var ang = -Math.PI/2 + k * 0.42;
          P(c, [[x + Math.cos(ang - .12) * s*.08, y - s*.22 + Math.sin(ang - .12) * s*.08],
                [x + Math.cos(ang) * s*.17, y - s*.22 + Math.sin(ang) * s*.17],
                [x + Math.cos(ang + .12) * s*.08, y - s*.22 + Math.sin(ang + .12) * s*.08]], GOLD);
        }
      });
      });
    },
    // Delphi: the round tholos under its tiled roof, broken columns and cypresses beside it.
    oracle_of_recall: function (c, x, y, s) {
      ground(c, x, y, s, .54);
      [[-.50, .40, .60], [.52, .40, .50]].forEach(function (t) {           // cypresses
        c.beginPath(); c.moveTo(x + s*t[0], y + s*(t[1] - t[2]));
        c.bezierCurveTo(x + s*(t[0] + .10), y + s*(t[1] - t[2]*.4), x + s*(t[0] + .07), y + s*t[1], x + s*t[0], y + s*t[1]);
        c.bezierCurveTo(x + s*(t[0] - .07), y + s*t[1], x + s*(t[0] - .10), y + s*(t[1] - t[2]*.4), x + s*t[0], y + s*(t[1] - t[2]));
        c.fillStyle = "#3f7046"; c.fill(); c.stroke();
      });
      E(c, x, y + s*.42, s*.46, s*.08, "#cdbf9c"); E(c, x, y + s*.37, s*.41, s*.07, "#ddd0ae"); E(c, x, y + s*.33, s*.37, s*.06, "#e9dfc4");
      R(c, x, y + s*.10, s*.38, s*.42, "#b8a982");                         // the round wall inside
      archway(c, x, y + s*.32, s*.12, s*.28, DARK);
      [-.31, -.19, -.075, .075, .19, .31].forEach(function (f) {
        var d = Math.abs(f) > .3 ? .29 : .33;
        R(c, x + s*f, y + s*(d - .21), s*.055, s*.42, "#efe6cf");
        F(c, [[x + s*(f + .008), y + s*(d - .42)], [x + s*(f + .027), y + s*(d - .42)], [x + s*(f + .027), y + s*d], [x + s*(f + .008), y + s*d]], "rgba(80,60,30,.22)");
        R(c, x + s*f, y - s*.10, s*.085, s*.025, "#e9dfc4");
      });
      R(c, x, y - s*.14, s*.76, s*.06, "#e9dfc4");
      P(c, [[x - s*.42, y - s*.17], [x + s*.42, y - s*.17], [x + s*.03, y - s*.46], [x - s*.03, y - s*.46]], "#c4684a");
      F(c, [[x, y - s*.46], [x + s*.03, y - s*.46], [x + s*.42, y - s*.17], [x + s*.08, y - s*.17]], "rgba(80,24,10,.28)");
      thin(c, function () { [-.28, -.14, 0, .14, .28].forEach(function (f) { L(c, x + s*f*.08, y - s*.45, x + s*f, y - s*.17); }); });
      C(c, x, y - s*.48, s*.03, "#e9dfc4");
      [[-.40, .47, .18], [.36, .47, .11]].forEach(function (p) { R(c, x + s*p[0], y + s*(p[1] - p[2]/2), s*.06, s*p[2], "#efe6cf"); R(c, x + s*p[0], y + s*p[1], s*.10, s*.03, "#cdbf9c"); });
    },
    // The clock tower: a shaded shaft with windows, the clock stage with a
    // full face, an arched belfry, and a spire with pinnacles.
    big_ben: function (c, x, y, s) {
      ground(c, x, y, s, .34);
      scaled(c, x, y + s*.46, 1.13, function () {
      R(c, x, y + s*.42, s*.40, s*.09, "#c9b68c");
      P(c, [[x - s*.15, y + s*.38], [x - s*.14, y - s*.10],
            [x + s*.14, y - s*.10], [x + s*.15, y + s*.38]], "#d8c7a0");   // shaft
      F(c, [[x + s*.04, y - s*.10], [x + s*.14, y - s*.10], [x + s*.15, y + s*.38],
            [x + s*.04, y + s*.38]], "rgba(90,70,30,.25)");
      thin(c, function () {
        for (var row = 0; row < 3; row++) {
          [-1, 1].forEach(function (d) {
            archway(c, x + d * s*.06, y + s*.30 - row * s*.13, s*.05, s*.09, "#5b6f8d");
          });
        }
      });
      R(c, x, y - s*.21, s*.36, s*.24, "#e3d3ad");                         // clock stage
      F(c, [[x + s*.06, y - s*.33], [x + s*.18, y - s*.33], [x + s*.18, y - s*.09],
            [x + s*.06, y - s*.09]], "rgba(90,70,30,.22)");
      C(c, x, y - s*.21, s*.13, BRONZE);
      C(c, x, y - s*.21, s*.105, "#fff8e0");
      thin(c, function () {
        for (var k = 0; k < 12; k++) {
          var a = k * Math.PI / 6, r0 = s*(k % 3 ? .085 : .07);
          L(c, x + Math.cos(a) * r0, y - s*.21 + Math.sin(a) * r0,
               x + Math.cos(a) * s*.1, y - s*.21 + Math.sin(a) * s*.1);
        }
        L(c, x, y - s*.21, x, y - s*.285); L(c, x, y - s*.21, x + s*.055, y - s*.18);
      });
      R(c, x, y - s*.38, s*.30, s*.10, "#d8c7a0");                         // belfry
      thin(c, function () {
        [-1, 0, 1].forEach(function (d) { archway(c, x + d * s*.085, y - s*.34, s*.05, s*.08, DARK); });
      });
      P(c, [[x - s*.17, y - s*.43], [x, y - s*.70], [x + s*.17, y - s*.43]], DEEP);   // spire
      F(c, [[x, y - s*.70], [x + s*.17, y - s*.43], [x, y - s*.43]], "rgba(20,30,50,.25)");
      [-1, 1].forEach(function (d) {
        P(c, [[x + d*s*.17, y - s*.43], [x + d*s*.13, y - s*.43], [x + d*s*.15, y - s*.53]], GOLD);
      });
      C(c, x, y - s*.72, s*.03, GOLD);
      });
    },
    // Stanford University: Hoover Tower rising over the Main Quad. A tall
    // sandstone shaft with a ring of belfry arches and a red tile cap, and
    // Romanesque arcades either side under red tile roofs, a palm before them.
    helix_institute: function (c, x, y, s) {
      ground(c, x, y, s, .56);
      scaled(c, x, y + s*.46, 1.28, function () {
        var SAND = "#e2c99a", SAND_D = "#c9ad7a", TILE_R = "#b9573c";
        // The arcades: a sandstone block, a row of round arches, a tile roof.
        [-1, 1].forEach(function (d) {
          var ax = x + d * s*.27;
          R(c, ax, y + s*.30, s*.36, s*.20, SAND);
          F(c, [[ax + s*.04, y + s*.20], [ax + s*.18, y + s*.20], [ax + s*.18, y + s*.40], [ax + s*.04, y + s*.40]],
            "rgba(110,80,40,.18)");
          for (var k2 = -1; k2 <= 1; k2++) archway(c, ax + k2 * s*.105, y + s*.39, s*.07, s*.12, "#6b4f34");
          P(c, [[ax - s*.20, y + s*.205], [ax + s*.20, y + s*.205], [ax + s*.16, y + s*.15], [ax - s*.16, y + s*.15]], TILE_R);
          thin(c, function () {
            c.save(); c.strokeStyle = "rgba(90,30,15,.45)";
            for (var t = -0.14; t <= 0.141; t += 0.035) L(c, ax + s*t, y + s*.155, ax + s*t * 1.15, y + s*.20);
            c.restore();
          });
        });
        // Hoover Tower.
        R(c, x, y + s*.17, s*.17, s*.46, SAND);                             // the shaft
        F(c, [[x + s*.02, y - s*.06], [x + s*.085, y - s*.06], [x + s*.085, y + s*.40], [x + s*.02, y + s*.40]],
          "rgba(110,80,40,.20)");
        thin(c, function () {                                               // tall slit windows
          [-0.04, 0.04].forEach(function (f) { R(c, x + s*f, y + s*.04, s*.018, s*.12, "#8c6a44"); });
          R(c, x, y + s*.19, s*.15, s*.012, SAND_D);                         // a string course
        });
        archway(c, x, y + s*.40, s*.07, s*.10, "#5a4029");                  // the door
        R(c, x, y - s*.10, s*.20, s*.08, SAND_D);                           // the belfry
        thin(c, function () {
          [-0.06, 0, 0.06].forEach(function (f) { archway(c, x + s*f, y - s*.065, s*.035, s*.06, DARK); });
        });
        R(c, x, y - s*.15, s*.22, s*.025, SAND);                            // cornice
        dome(c, x, y - s*.16, s*.085, TILE_R);                              // the red tile cap
        F(c, [[x + s*.01, y - s*.245], [x + s*.085, y - s*.16], [x + s*.01, y - s*.16]], "rgba(90,30,15,.25)");
        L(c, x, y - s*.245, x, y - s*.30);
        C(c, x, y - s*.30, s*.015, GOLD);
        // A Canary Island date palm before the west arcade, as on Palm Drive:
        // a tapered, gently curved trunk ringed with old leaf scars, a round
        // crown of arching fronds (a darker layer behind), dates beneath.
        var px = x - s*.40, pb = y + s*.42, top = [px + s*.02, pb - s*.34];
        var tw0 = s*.032, tw1 = s*.022;
        c.beginPath();
        c.moveTo(px - tw0, pb);
        c.quadraticCurveTo(px - s*.035 - tw0 * .6, pb - s*.18, top[0] - tw1, top[1]);
        c.lineTo(top[0] + tw1, top[1]);
        c.quadraticCurveTo(px - s*.035 + tw0 * .9, pb - s*.18, px + tw0, pb);
        c.closePath(); c.fillStyle = "#a07a4c"; c.fill();
        c.save(); c.clip();
        F(c, [[px + s*.004, pb], [top[0] + s*.004, top[1]], [top[0] + s*.05, top[1]], [px + s*.05, pb]], "rgba(70,45,20,.28)");
        thin(c, function () {                                               // leaf scars
          c.strokeStyle = "rgba(70,45,20,.55)";
          for (var f = 0.06; f < 0.98; f += 0.075) {
            var ty2 = pb - (pb - top[1]) * f, tx2 = px - s*.035 * Math.sin(Math.PI * f) * .9 + (top[0] - px) * f;
            c.beginPath(); c.moveTo(tx2 - s*.03, ty2 - s*.006); c.lineTo(tx2, ty2 + s*.006); c.lineTo(tx2 + s*.03, ty2 - s*.006); c.stroke();
          }
        });
        c.restore();
        c.beginPath();
        c.moveTo(px - tw0, pb);
        c.quadraticCurveTo(px - s*.035 - tw0 * .6, pb - s*.18, top[0] - tw1, top[1]);
        c.lineTo(top[0] + tw1, top[1]);
        c.quadraticCurveTo(px - s*.035 + tw0 * .9, pb - s*.18, px + tw0, pb);
        c.closePath(); c.stroke();
        // A frond: a long curved leaf from the crown, drooping at its end,
        // with leaflet notches along its spine.
        function frond(ang, len, droop, fill, notches) {
          var ex = top[0] + Math.cos(ang) * len, ey = top[1] + Math.sin(ang) * len + droop;
          var cx2 = top[0] + Math.cos(ang) * len * .55, cy2 = top[1] + Math.sin(ang) * len * .55 - s*.03;
          var nx = -(ey - top[1]), ny = ex - top[0], nl = Math.hypot(nx, ny) || 1, w2 = s*.036;
          nx /= nl; ny /= nl;
          c.beginPath(); c.moveTo(top[0], top[1]);
          c.quadraticCurveTo(cx2 + nx * w2, cy2 + ny * w2, ex, ey);
          c.quadraticCurveTo(cx2 - nx * w2, cy2 - ny * w2, top[0], top[1]);
          c.closePath(); c.fillStyle = fill; c.fill();
          c.save(); c.lineWidth = c.lineWidth * .65; c.stroke(); c.restore();
          if (!notches) return;
          thin(c, function () {
            c.strokeStyle = "rgba(30,70,30,.6)";
            c.beginPath(); c.moveTo(top[0], top[1]); c.quadraticCurveTo(cx2, cy2, ex, ey); c.stroke();   // the spine
            for (var t2 = 0.25; t2 < 0.95; t2 += 0.14) {
              var qx = (1 - t2) * (1 - t2) * top[0] + 2 * (1 - t2) * t2 * cx2 + t2 * t2 * ex;
              var qy = (1 - t2) * (1 - t2) * top[1] + 2 * (1 - t2) * t2 * cy2 + t2 * t2 * ey;
              var k3 = w2 * (1.1 - t2 * .6);
              L(c, qx, qy, qx + nx * k3 + (ex - top[0]) * .04, qy + ny * k3 + (ey - top[1]) * .04);
              L(c, qx, qy, qx - nx * k3 + (ex - top[0]) * .04, qy - ny * k3 + (ey - top[1]) * .04);
            }
          });
        }
        [[-2.75, .19, .08], [-0.40, .19, .08], [-1.95, .15, .03], [-1.20, .15, .03]].forEach(function (f2) {
          frond(f2[0], s*f2[1], s*f2[2], "#3d7a3b", false);                // the back layer
        });
        thin(c, function () {                                               // dates under the crown
          [[-0.012, .018], [0.008, .024], [0.022, .014], [-0.004, .03]].forEach(function (d2) {
            C(c, top[0] + s*d2[0], top[1] + s*d2[1], s*.009, "#d68a3a");
          });
        });
        [[-3.0, .20, .09], [-2.45, .19, .06], [-1.85, .16, .02], [-1.30, .16, .02], [-0.70, .19, .06], [-0.15, .20, .09]].forEach(function (f2) {
          frond(f2[0], s*f2[1], s*f2[2], "#62a24c", true);
        });
      });
    },
    // A grand arena: a curved facade of three tiers of arches, shaded on the
    // right, on a stepped base with banners on top.
    grand_forum: function (c, x, y, s) {
      ground(c, x, y, s, .62);
      R(c, x, y + s*.44, s*1.08, s*.08, "#c3cbd7");
      var lift = function (xx) { var f = (xx - x) / (s*.52); return s*.14 * (1 - f*f); };
      var edge = function (yy) {                                          // a tier line following the curve
        c.beginPath(); c.moveTo(x - s*.52, yy); c.quadraticCurveTo(x, yy - s*.28, x + s*.52, yy); c.stroke();
      };
      c.beginPath();
      c.moveTo(x - s*.52, y + s*.40); c.lineTo(x - s*.52, y - s*.18);
      c.quadraticCurveTo(x, y - s*.46, x + s*.52, y - s*.18);
      c.lineTo(x + s*.52, y + s*.40); c.closePath();
      c.fillStyle = "#e6ddc8"; c.fill(); c.stroke();
      F(c, [[x + s*.20, y - s*.29], [x + s*.52, y - s*.18], [x + s*.52, y + s*.40],
            [x + s*.20, y + s*.40]], "rgba(90,70,40,.18)");
      thin(c, function () { edge(y + s*.20); edge(y + s*.01); });
      [[y + s*.38, .17, 7], [y + s*.18, .15, 7], [y - s*.01, .12, 7]].forEach(function (tier) {
        for (var i = 0; i < tier[2]; i++) {
          var ax = x - s*.42 + i * s*.14;
          archway(c, ax, tier[0] - lift(ax) * (tier[0] < y + s*.30 ? 1 : 0), s*.075, s*tier[1], DARK);
        }
      });
      [-1, 1].forEach(function (d) {                                      // banners
        var bx = x + d * s*.30, by = y - s*.18 - lift(bx);
        L(c, bx, by, bx, by - s*.26);
        P(c, [[bx, by - s*.26], [bx + d*s*.16, by - s*.21], [bx, by - s*.15]], RED);
      });
    },
    // The world map on an easel: parchment with a graticule, two continents,
    // a ship and a compass rose, between turned wooden rods.
    // From across the harbour, three-quarters on: a long low podium with a
    // strip of lit windows, and two halls of white sails. Each sail is split
    // by its ridge into a lit face and a shaded one, with warm light in the
    // glazed mouth beneath it. The main hall's sails open to the left, the
    // smaller hall's to the right, as they do on the real building.
    sydney_opera_house: function (c, x, y, s) {
      ground(c, x, y, s, .54);
      scaled(c, x, y + s*.46, 1.28, function () {
        var by = y + s*.20;
        F(c, [[x - s*.52, y + s*.33], [x + s*.52, y + s*.33], [x + s*.49, y + s*.47], [x - s*.49, y + s*.47]], "#4f8fc0");
        thin(c, function () {                                               // ripples and the lights' reflections
          c.save();
          c.strokeStyle = "rgba(255,255,255,.45)";
          [[-0.36, .43], [0.02, .45], [0.32, .42]].forEach(function (w) {
            L(c, x + s*w[0] - s*.06, y + s*w[1], x + s*w[0] + s*.06, y + s*w[1]);
          });
          c.strokeStyle = "rgba(242,190,100,.55)";
          [-0.28, -0.12, 0.06, 0.24].forEach(function (f) { L(c, x + s*f - s*.025, y + s*.37, x + s*f + s*.025, y + s*.37); });
          c.restore();
        });
        // The podium: its deck, a stone face and a row of lit windows.
        P(c, [[x - s*.48, by], [x + s*.48, by], [x + s*.47, y + s*.33], [x - s*.47, y + s*.33]], "#d2c2a6");
        F(c, [[x - s*.47, by + s*.05], [x + s*.47, by + s*.05], [x + s*.47, y + s*.33], [x - s*.47, y + s*.33]], "rgba(70,55,35,.20)");
        thin(c, function () {
          for (var k = 0; k < 11; k++) F(c, [[x - s*.41 + k * s*.082, by + s*.07], [x - s*.385 + k * s*.082, by + s*.07],
                                          [x - s*.385 + k * s*.082, by + s*.095], [x - s*.41 + k * s*.082, by + s*.095]], "#f0c06c");
        });
        // A sail: its back on the deck at bk, its tip t out over fr. The open
        // front edge sweeps up from the deck at mb to the tip, and under it
        // the glazed mouth glows.
        function sail(bk, fr, h, over) {
          var t = [fr + (fr - bk) * (over || .06), by - h], dir = fr > bk ? 1 : -1, w = Math.abs(fr - bk);
          var mb = fr - (fr - bk) * .30, m = bk + (fr - bk) * .42;
          var gl = c.createLinearGradient(0, by - h * .55, 0, by);
          gl.addColorStop(0, "#b9772f"); gl.addColorStop(1, "#ffd683");
          P(c, [[mb - dir * w * .04, by], [t[0] - dir * w * .02, by - h * .52], [t[0] + dir * w * .01, by]], gl);   // lit glass
          thin(c, function () {                                             // its mullions
            c.save(); c.strokeStyle = "rgba(120,70,20,.55)";
            [.35, .65].forEach(function (f) {
              var gx = mb + (t[0] - mb) * f;
              L(c, gx, by, gx, by - h * .52 * (0.35 + f * .55));
            });
            c.restore();
          });
          function outer() {
            c.beginPath(); c.moveTo(bk, by);
            c.quadraticCurveTo(bk + (fr - bk) * .05, t[1] - h * .02, t[0], t[1]);
            c.quadraticCurveTo(mb + (t[0] - mb) * .15, by - h * .40, mb, by);
            c.closePath();
          }
          outer(); c.fillStyle = "#fbfaf6"; c.fill();
          c.save(); outer(); c.clip();
          c.beginPath(); c.moveTo(m, by);                                   // the shaded face, ridge to mouth
          c.quadraticCurveTo(m + (t[0] - m) * .10, t[1] + h * .30, t[0], t[1]);
          c.lineTo(t[0] + dir * s, t[1]); c.lineTo(fr + dir * s, by); c.closePath();
          c.fillStyle = "#cfd6e0"; c.fill();
          thin(c, function () {
            c.strokeStyle = "rgba(90,100,120,.45)";
            c.beginPath(); c.moveTo(m, by); c.quadraticCurveTo(m + (t[0] - m) * .10, t[1] + h * .30, t[0], t[1]); c.stroke();
          });
          c.restore();
          outer(); c.stroke();
        }
        // The lit glass walls the sails stand on, one run under each hall.
        var deck = by;
        by = deck - s*.05;
        [[-0.46, 0.12], [0.10, 0.47]].forEach(function (run) {
          var gl2 = c.createLinearGradient(0, by, 0, deck);
          gl2.addColorStop(0, "#ffd683"); gl2.addColorStop(1, "#c98a3e");
          P(c, [[x + s*run[0], deck], [x + s*run[0] + s*.01, by], [x + s*run[1] - s*.01, by], [x + s*run[1], deck]], gl2);
          thin(c, function () {
            c.save(); c.strokeStyle = "rgba(110,64,20,.55)";
            for (var gx = run[0] + .04; gx < run[1] - .01; gx += .045) L(c, x + s*gx, by, x + s*gx, deck);
            c.restore();
          });
        });
        // Main hall, back to front, opening left; then the smaller hall, opening right.
        sail(x - s*.02, x - s*.24, s*.50, .10);
        sail(x - s*.14, x - s*.34, s*.38, .10);
        sail(x - s*.26, x - s*.44, s*.26, .10);
        sail(x - s*.12, x + s*.12, s*.30, .04);
        // The smaller hall turned to face you: nested pointed shells, each a
        // white rim around its glowing glazed opening, the taller ones behind.
        function arch(cx, w, h, k) {
          c.beginPath(); c.moveTo(cx - w/2, by);
          c.quadraticCurveTo(cx - w/2, by - h*k, cx, by - h);
          c.quadraticCurveTo(cx + w/2, by - h*k, cx + w/2, by);
          c.closePath();
        }
        function facing(cx, w, h) {
          var sg = c.createLinearGradient(cx - w/2, 0, cx + w/2, 0);
          sg.addColorStop(0, "#fbfaf6"); sg.addColorStop(0.55, "#eef0f2"); sg.addColorStop(1, "#cfd6e0");
          arch(cx, w, h, .78); c.fillStyle = sg; c.fill();
          var iw = w * .64, ih = h * .70;
          var gl3 = c.createLinearGradient(0, by - ih, 0, by);
          gl3.addColorStop(0, "#8a5a26"); gl3.addColorStop(0.45, "#d99a48"); gl3.addColorStop(1, "#ffd683");
          arch(cx, iw, ih, .72); c.fillStyle = gl3; c.fill();
          c.save(); arch(cx, iw, ih, .72); c.clip();
          thin(c, function () {
            c.strokeStyle = "rgba(110,64,20,.55)";
            [-0.25, 0, 0.25].forEach(function (f) { L(c, cx + iw * f, by, cx + iw * f, by - ih); });
            L(c, cx - iw/2, by - ih * .45, cx + iw/2, by - ih * .45);
          });
          c.restore();
          arch(cx, iw, ih, .72); c.stroke();
          arch(cx, w, h, .78); c.stroke();
        }
        facing(x + s*.30, s*.20, s*.34);
        facing(x + s*.29, s*.24, s*.26);
        facing(x + s*.28, s*.28, s*.18);
      });
    },
    // A five-sided headquarters seen from above and in front: thick outer
    // walls, rings of offices with corridors, a green courtyard at the heart
    // and a slim mast with a pennant.
    pentagon: function (c, x, y, s) {
      ground(c, x, y, s, .56);
      scaled(c, x, y + s*.46, 1.3, function () {
        function pent(r, dy, fill, bare) {
          var pts = [];
          for (var k = 0; k < 5; k++) {
            var a = -Math.PI / 2 + k * 2 * Math.PI / 5;
            pts.push([x + Math.cos(a) * r, y + dy + Math.sin(a) * r * .62]);
          }
          if (bare) F(c, pts, fill); else P(c, pts, fill);
          return pts;
        }
        pent(s*.50, s*.10, "#8e98a8");                                        // the walls' outer face
        var top = pent(s*.50, s*.02, "#dfe3ea");
        pent(s*.40, s*.02, "#cfd5de");
        pent(s*.30, s*.02, "#e6e9ee");
        var inner = pent(s*.20, s*.02, "#c2c9d3");
        pent(s*.13, s*.02, "#7fae5a");                                        // courtyard
        thin(c, function () {
          c.save(); c.strokeStyle = "rgba(40,48,60,.45)";
          top.forEach(function (p, k) { L(c, inner[k][0], inner[k][1], p[0], p[1]); });   // corridors
          c.restore();
          C(c, x, y + s*.02, s*.025, "#e9e2c8");                              // the courtyard pavilion
        });
        var mx = x + s*.30, my = y - s*.20;                                   // the mast
        L(c, mx, my + s*.12, mx, my - s*.20);
        P(c, [[mx, my - s*.20], [mx + s*.12, my - s*.16], [mx, my - s*.12]], GOLD);
      });
    },
    // A steam locomotive on a long run of track: dark boiler with a brass band,
    // a red cab, red driving wheels, a cowcatcher and a trail of smoke.
    transcontinental_railway: function (c, x, y, s) {
      ground(c, x, y, s, .56);
      scaled(c, x, y + s*.46, 1.3, function () {
        thin(c, function () {                                                 // sleepers
          for (var k = -5; k <= 5; k++) R(c, x + k * s*.09, y + s*.40, s*.035, s*.10, DARKWOOD);
        });
        c.save(); c.strokeStyle = "#5b6472"; c.lineWidth = c.lineWidth * 1.2;
        L(c, x - s*.52, y + s*.37, x + s*.52, y + s*.37); L(c, x - s*.52, y + s*.43, x + s*.52, y + s*.43);
        c.restore();
        [-0.06, 0.03].forEach(function (d, i) {                               // smoke
          E(c, x - s*.15 + i * s*.10, y - s*.12 - i * s*.10, s*(.07 + i*.02), s*(.05 + i*.015), "rgba(240,240,240,.85)", true);
        });
        E(c, x + s*.08, y - s*.30, s*.11, s*.07, "rgba(240,240,240,.65)", true);
        P(c, [[x - s*.20, y + s*.06], [x - s*.12, y + s*.06], [x - s*.10, y - s*.07], [x - s*.22, y - s*.07]], DARK);   // chimney
        R(c, x - s*.03, y + s*.17, s*.36, s*.18, "#3a4150");                  // boiler
        F(c, [[x - s*.21, y + s*.09], [x + s*.15, y + s*.09], [x + s*.15, y + s*.12], [x - s*.21, y + s*.12]],
          "rgba(255,255,255,.18)");
        R(c, x + s*.02, y + s*.17, s*.03, s*.18, BRONZE);                     // brass band
        dome(c, x + s*.06, y + s*.08, s*.05, BRONZE);
        C(c, x - s*.22, y + s*.17, s*.085, "#2b313d");                        // smokebox door
        C(c, x - s*.22, y + s*.17, s*.025, GOLD);
        R(c, x + s*.24, y + s*.15, s*.18, s*.26, "#b04a3a");                  // cab
        R(c, x + s*.24, y + s*.01, s*.24, s*.04, "#7a2e24");
        R(c, x + s*.24, y + s*.11, s*.10, s*.07, GLASS);
        P(c, [[x - s*.30, y + s*.34], [x - s*.24, y + s*.24], [x - s*.24, y + s*.34]], "#7a2e24");   // cowcatcher
        [[-0.14, .065], [0.01, .065], [0.16, .065], [0.30, .045]].forEach(function (w) {
          C(c, x + s*w[0], y + s*.33, s*w[1], "#c0392b");
          thin(c, function () { C(c, x + s*w[0], y + s*.33, s*w[1] * .35, DARK); });
        });
        thin(c, function () { L(c, x - s*.14, y + s*.33, x + s*.16, y + s*.33); });   // the coupling rod
      });
    },
    // The space center: a rocket on its pad beside the red tower, the assembly building behind.
    mappa_mundi: function (c, x, y, s) {
      ground(c, x, y, s, .56);
      R(c, x - s*.31, y + s*.15, s*.40, s*.56, "#dfe3e8");                 // assembly building
      F(c, [[x - s*.19, y - s*.13], [x - s*.11, y - s*.13], [x - s*.11, y + s*.43], [x - s*.19, y + s*.43]], "rgba(30,40,60,.18)");
      thin(c, function () {
        R(c, x - s*.41, y + s*.20, s*.09, s*.46, "#8f9cb0"); R(c, x - s*.27, y + s*.20, s*.09, s*.46, "#8f9cb0"); R(c, x - s*.34, y + s*.06, s*.03, s*.18, "#4a78b8");
      });
      P(c, [[x - s*.12, y + s*.48], [x + s*.56, y + s*.48], [x + s*.46, y + s*.37], [x - s*.02, y + s*.37]], "#b9bdc4");   // pad
      c.save(); c.strokeStyle = "#b8402e"; c.lineWidth *= 1.3;             // tower
      L(c, x + s*.01, y + s*.37, x + s*.01, y - s*.46); L(c, x + s*.12, y + s*.37, x + s*.12, y - s*.46);
      c.lineWidth *= .6;
      for (var i = 0; i < 8; i++) { var yy = y + s*(.37 - i*.104); L(c, x + s*.01, yy, x + s*.12, yy - s*.104); L(c, x + s*.01, yy - s*.104, x + s*.12, yy - s*.104); }
      c.lineWidth *= 2; [-.28, -.05, .16].forEach(function (f) { L(c, x + s*.12, y + s*f, x + s*.24, y + s*f); });
      c.restore();
      var rx = x + s*.31;                                                 // rocket
      P(c, [[rx - s*.09, y + s*.20], [rx - s*.16, y + s*.37], [rx - s*.08, y + s*.33]], DARK);
      P(c, [[rx + s*.09, y + s*.20], [rx + s*.16, y + s*.37], [rx + s*.08, y + s*.33]], DARK);
      P(c, [[rx - s*.09, y + s*.35], [rx - s*.09, y - s*.06], [rx - s*.065, y - s*.12], [rx - s*.065, y - s*.32], [rx, y - s*.50],
            [rx + s*.065, y - s*.32], [rx + s*.065, y - s*.12], [rx + s*.09, y - s*.06], [rx + s*.09, y + s*.35]], PAPER);
      F(c, [[rx + s*.02, y - s*.44], [rx + s*.065, y - s*.32], [rx + s*.065, y - s*.12], [rx + s*.09, y - s*.06], [rx + s*.09, y + s*.35], [rx + s*.02, y + s*.35]], "rgba(30,40,60,.2)");
      R(c, rx, y + s*.20, s*.18, s*.05, DARK); R(c, rx, y - s*.09, s*.15, s*.04, DARK); R(c, rx, y - s*.31, s*.13, s*.025, DARK);
      L(c, rx, y - s*.50, rx, y - s*.60);
    },
    // A domed observatory: a stone hall with arched windows and a gold
    // meridian line, the dome open along its slit with a telescope out of it,
    // and stars overhead.
    meridian_observatory: function (c, x, y, s) {
      ground(c, x, y, s, .58);
      scaled(c, x, y + s*.45, 1.22, function () {
      R(c, x, y + s*.30, s*.76, s*.30, STONE);                             // hall
      F(c, [[x + s*.14, y + s*.15], [x + s*.38, y + s*.15], [x + s*.38, y + s*.45],
            [x + s*.14, y + s*.45]], SHADE);
      thin(c, function () {
        [-.26, -.13, .13, .26].forEach(function (f) { archway(c, x + s*f, y + s*.38, s*.06, s*.14, "#5b6f8d"); });
        archway(c, x, y + s*.45, s*.09, s*.18, DARKWOOD);
        c.save(); c.strokeStyle = GOLD; c.lineWidth *= 2;
        L(c, x - s*.38, y + s*.465, x + s*.38, y + s*.465); c.restore();
      });
      R(c, x, y + s*.115, s*.56, s*.07, "#c3cbd7");                        // drum
      dome(c, x, y + s*.08, s*.30, DOME);
      F(c, [[x, y - s*.22], [x + s*.30, y + s*.08], [x, y + s*.08]], "rgba(20,30,50,.2)");
      F(c, [[x - s*.035, y - s*.215], [x + s*.035, y - s*.215],
            [x + s*.05, y + s*.08], [x - s*.05, y + s*.08]], DARK);        // the slit
      c.save(); c.translate(x, y - s*.04); c.rotate(-0.75);               // telescope
      R(c, 0, -s*.20, s*.09, s*.34, DEEP);
      R(c, 0, -s*.38, s*.11, s*.04, GOLD);
      c.restore();
      sparkle(c, x - s*.40, y - s*.36, s*.07, GOLD);
      sparkle(c, x + s*.42, y - s*.48, s*.05, GOLD);
      thin(c, function () { sparkle(c, x - s*.18, y - s*.56, s*.035, PAPER); });
      });
    }
  };

  /* Units. Drawn much smaller than a district -- a marker in the corner of a
   * tile, not the tile's subject -- so these are silhouettes with one or two
   * accents and almost no interior line. The id is what the code calls them:
   * "warrior" is the Envoy, and the unit the player knows as the Warrior is
   * "sentry" (the id was taken years before that unit existed).
   */
  var SKIN = "#e8c39a", CLOTH = "#5b7fb0", LEATHER = "#8a5a33", STEEL = "#dfe5ee",
      CANVAS_ = "#eef1f6", HORSE = "#9a6b45";

  function figure(c, x, y, s, body) {
    C(c, x, y - s*.46, s*.16, SKIN);                       // head
    P(c, [[x - s*.20, y + s*.34], [x - s*.17, y - s*.22],
          [x + s*.17, y - s*.22], [x + s*.20, y + s*.34]], body);   // torso
  }

  var UNITS = {
    // A rider: horse in profile, rider leaning forward.
    scout: function (c, x, y, s) {
      P(c, [[x - s*.52, y + s*.10], [x - s*.30, y - s*.06], [x + s*.16, y - s*.08],
            [x + s*.40, y + s*.02], [x + s*.44, y + s*.16], [x + s*.30, y + s*.14],
            [x + s*.26, y + s*.42], [x + s*.12, y + s*.42], [x + s*.16, y + s*.16],
            [x - s*.16, y + s*.16], [x - s*.12, y + s*.42], [x - s*.26, y + s*.42],
            [x - s*.24, y + s*.14], [x - s*.46, y + s*.22]], HORSE);
      thin(c, function () {
        P(c, [[x + s*.34, y - s*.02], [x + s*.50, y - s*.26], [x + s*.40, y - s*.30],
              [x + s*.26, y - s*.10]], HORSE);              // neck and head
      });
      C(c, x - s*.06, y - s*.40, s*.15, SKIN);              // rider
      P(c, [[x - s*.22, y - s*.02], [x - s*.14, y - s*.30],
            [x + s*.08, y - s*.28], [x + s*.06, y - s*.02]], CLOTH);
    },
    // A swordsman: raised blade, round shield.
    sentry: function (c, x, y, s) {
      figure(c, x - s*.06, y, s, CLOTH);
      c.save(); c.translate(x + s*.20, y - s*.16); c.rotate(-0.5);
      P(c, [[0, -s*.46], [s*.07, -s*.30], [s*.07, s*.06], [-s*.07, s*.06],
            [-s*.07, -s*.30]], STEEL);                      // blade
      R(c, 0, s*.12, s*.22, s*.06, LEATHER);                // guard
      c.restore();
      C(c, x - s*.26, y + s*.02, s*.20, LEATHER);           // shield
      thin(c, function () { C(c, x - s*.26, y + s*.02, s*.08, STEEL); });
    },
    // A covered wagon.
    settler: function (c, x, y, s) {
      P(c, [[x - s*.46, y + s*.10], [x - s*.40, y - s*.14], [x - s*.10, y - s*.32],
            [x + s*.24, y - s*.26], [x + s*.34, y + s*.10]], CANVAS_);   // tilt
      thin(c, function () {
        [-.22, -.02, .18].forEach(function (f) {
          L(c, x + s*f, y + s*.08, x + s*(f + .06), y - s*.26);
        });
      });
      R(c, x - s*.06, y + s*.18, s*.80, s*.16, LEATHER);    // bed
      C(c, x - s*.30, y + s*.34, s*.15, DEEP);              // wheels
      C(c, x + s*.20, y + s*.34, s*.15, DEEP);
      thin(c, function () {
        C(c, x - s*.30, y + s*.34, s*.05, STONE);
        C(c, x + s*.20, y + s*.34, s*.05, STONE);
      });
    },
    // A worker shouldering a hammer.
    builder: function (c, x, y, s) {
      figure(c, x - s*.04, y, s, "#c98f3f");
      c.save(); c.translate(x + s*.22, y - s*.20); c.rotate(-0.9);
      R(c, -s*.10, 0, s*.34, s*.07, WOOD);                  // haft
      P(c, [[s*.10, -s*.18], [s*.24, -s*.18], [s*.24, s*.18], [s*.10, s*.18]], DEEP);
      c.restore();
      thin(c, function () { L(c, x + s*.04, y - s*.14, x + s*.18, y - s*.28); });  // arm
    },
    // The Envoy: a robed figure carrying a sealed scroll.
    warrior: function (c, x, y, s) {
      P(c, [[x - s*.24, y + s*.36], [x - s*.16, y - s*.24],
            [x + s*.16, y - s*.24], [x + s*.24, y + s*.36]], TEAL);
      C(c, x, y - s*.44, s*.16, SKIN);
      thin(c, function () { L(c, x, y - s*.20, x, y + s*.30); });
      R(c, x + s*.26, y + s*.02, s*.14, s*.34, PAPER);      // scroll
      thin(c, function () { C(c, x + s*.26, y + s*.20, s*.05, RED); });
    },
    // The Spy: a trench coat with its collar up, a wide-brimmed hat low over
    // the eyes, and a briefcase. No hood, no robe, nothing pointed.
    spy: function (c, x, y, s) {
      var COAT = "#a48a63", HAT = "#2f3542";
      R(c, x - s*.09, y + s*.40, s*.11, s*.14, HAT);                      // legs
      R(c, x + s*.09, y + s*.40, s*.11, s*.14, HAT);
      P(c, [[x - s*.25, y + s*.36], [x - s*.17, y + s*.06], [x - s*.23, y - s*.18],
            [x + s*.23, y - s*.18], [x + s*.17, y + s*.06], [x + s*.25, y + s*.36]], COAT);
      C(c, x, y - s*.32, s*.14, SKIN);                                     // face
      P(c, [[x - s*.21, y - s*.31], [x, y - s*.16], [x + s*.21, y - s*.31],
            [x + s*.17, y - s*.12], [x, y - s*.02], [x - s*.17, y - s*.12]], "#bda37a");   // collar
      thin(c, function () {
        L(c, x, y - s*.02, x, y + s*.36);                                  // the coat's front
        R(c, x, y + s*.07, s*.36, s*.07, "#5b4030");                       // belt
        R(c, x, y + s*.07, s*.08, s*.09, GOLD);
      });
      P(c, [[x - s*.17, y - s*.42], [x - s*.15, y - s*.60], [x - s*.04, y - s*.57],
            [x + s*.04, y - s*.57], [x + s*.15, y - s*.60], [x + s*.17, y - s*.42]], HAT);   // crown
      thin(c, function () { R(c, x, y - s*.455, s*.33, s*.07, RED); });    // band
      c.beginPath(); c.ellipse(x, y - s*.40, s*.33, s*.065, 0, 0, 6.283);  // brim
      c.fillStyle = HAT; c.fill(); c.stroke();
      R(c, x + s*.34, y + s*.26, s*.20, s*.17, LEATHER);                   // briefcase
      thin(c, function () { R(c, x + s*.34, y + s*.155, s*.08, s*.04, LEATHER); });
    },
    // The flag it plants, as on the map: a stone cairn, a wooden pole with a
    // gold tip, and a waving swallowtail banner with a white emblem.
    outpost: function (c, x, y, s) {
      var px = x - s*.14;
      [[x - s*.04, y + s*.40, s*.26, s*.10, "#aab4c3"],                     // cairn
       [x - s*.09, y + s*.28, s*.17, s*.08, "#c3cbd7"],
       [x - s*.12, y + s*.18, s*.10, s*.06, STONE]].forEach(function (st) {
        c.beginPath(); c.ellipse(st[0], st[1], st[2], st[3], 0, 0, 6.283);
        c.fillStyle = st[4]; c.fill(); c.stroke();
      });
      R(c, px, y - s*.14, s*.08, s*.76, WOOD);                             // pole
      c.beginPath();                                                        // banner
      c.moveTo(px + s*.04, y - s*.50);
      c.quadraticCurveTo(px + s*.30, y - s*.60, px + s*.58, y - s*.46);
      c.lineTo(px + s*.42, y - s*.33);
      c.lineTo(px + s*.58, y - s*.19);
      c.quadraticCurveTo(px + s*.30, y - s*.30, px + s*.04, y - s*.16);
      c.closePath();
      c.fillStyle = GOLD; c.fill(); c.stroke();
      thin(c, function () { C(c, px + s*.22, y - s*.34, s*.065, PAPER); });   // emblem
      C(c, px, y - s*.54, s*.065, GOLD);                                    // finial
    }
  };

  // Small marks that sit in a corner of a tile rather than filling it. (x, y)
  // is the mark's own centre; s is still the hex radius.
  var MARKS = {
    // A fortified tile: a gatehouse -- curtain wall between two towers, an
    // arched gate, arrow slits, and a pennant in the owner's colour.
    fort: function (c, x, y, s, colour) {
      c.save();                                                             // ground shadow
      c.globalAlpha = 0.28; c.fillStyle = "#000";
      c.beginPath(); c.ellipse(x, y + s*.13, s*.27, s*.05, 0, 0, 6.283); c.fill();
      c.restore();
      var wt = y - s*.04, wb = y + s*.13;
      P(c, [[x - s*.14, wb], [x - s*.14, wt], [x + s*.14, wt], [x + s*.14, wb]], STONE);   // curtain wall
      [-1, 0, 1].forEach(function (i) { R(c, x + i*s*.09, wt - s*.03, s*.05, s*.05, STONE); });
      [[-1, STONE], [1, SHADOW]].forEach(function (d) {                    // towers, the right one in shade
        var tx = x + d[0]*s*.17, tt = y - s*.12;
        P(c, [[tx - s*.065, wb], [tx - s*.065, tt], [tx + s*.065, tt], [tx + s*.065, wb]], d[1]);
        R(c, tx - s*.04, tt - s*.03, s*.035, s*.05, d[1]);
        R(c, tx + s*.04, tt - s*.03, s*.035, s*.05, d[1]);
        thin(c, function () { R(c, tx, y - s*.03, s*.02, s*.06, DARK); });    // arrow slit
      });
      c.beginPath();                                                        // gate
      c.moveTo(x - s*.045, wb); c.lineTo(x - s*.045, y + s*.06);
      c.arc(x, y + s*.06, s*.045, Math.PI, 0, false);
      c.lineTo(x + s*.045, wb); c.closePath();
      c.fillStyle = DARK; c.fill(); c.stroke();
      var px = x - s*.17, pt = y - s*.34;                                   // pennant
      L(c, px, y - s*.15, px, pt);
      c.beginPath();
      c.moveTo(px, pt);
      c.quadraticCurveTo(px + s*.09, pt - s*.01, px + s*.17, pt + s*.045);
      c.quadraticCurveTo(px + s*.09, pt + s*.07, px, pt + s*.09);
      c.closePath();
      c.fillStyle = colour || GOLD; c.fill(); c.stroke();
      thin(c, function () { C(c, px, pt - s*.01, s*.022, GOLD); });          // finial
    }
  };

  global.STRUCTURE_ART = { buildings: BUILDINGS, wonders: WONDERS, units: UNITS, marks: MARKS };
})(window);
