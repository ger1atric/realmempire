/* Terrain art, with variants.
 *
 * Every tile of a biome used to draw exactly the same glyph in exactly the same
 * place, so a stretch of forest was a repeating stamp. Each biome here has three
 * arrangements, and the one a tile uses is picked from its own coordinates --
 * stable across redraws and pans, different between neighbours.
 *
 * Quality comes from three things the old art didn't do:
 *   - a mottle: two soft blobs of a darker ground tone, so the flat fill breaks up
 *   - shading: the sunlit side of a mass is a lighter tone than the shadow side
 *   - jitter: positions and scales wobble per tile, so even the same variant
 *     doesn't line up with its neighbour
 */
(function (global) {
  // Stable per-tile randomness. The same key always gives the same sequence,
  // so nothing shimmers when the map redraws.
  function hash32(str) {
    var h = 2166136261;
    for (var i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }
  function rngFor(key) {
    var h = hash32(key) || 1;
    return function () {
      h ^= h << 13; h >>>= 0; h ^= h >>> 17; h ^= h << 5; h >>>= 0;
      return h / 4294967296;
    };
  }
  function jit(rnd, amount) { return (rnd() - 0.5) * 2 * amount; }

  function tri(c, x, y, w, h, fill) {
    c.beginPath(); c.moveTo(x - w, y); c.lineTo(x, y - h); c.lineTo(x + w, y);
    c.closePath(); c.fillStyle = fill; c.fill();
  }
  function blob(c, x, y, rx, ry, fill, rot) {
    c.beginPath(); c.ellipse(x, y, rx, ry, rot || 0, 0, 6.283);
    c.fillStyle = fill; c.fill();
  }
  function stalk(c, x, y, h, w, col) {
    c.strokeStyle = col; c.lineWidth = w;
    c.beginPath(); c.moveTo(x, y); c.lineTo(x, y - h); c.stroke();
  }

  // A conifer with a trunk and a shaded side.
  function conifer(c, x, y, s, k, dark, light) {
    c.fillStyle = "#3a2a18";
    c.fillRect(x - s * .022 * k, y - s * .05 * k, s * .045 * k, s * .10 * k);
    for (var i = 0; i < 3; i++) {
      var w = s * (.20 - i * .045) * k, h = s * .20 * k, by = y - i * s * .14 * k;
      tri(c, x, by, w, h, dark);
      c.beginPath(); c.moveTo(x, by - h); c.lineTo(x + w, by); c.lineTo(x, by);
      c.closePath(); c.fillStyle = light; c.fill();
    }
  }
  // A rounded broadleaf.
  function broadleaf(c, x, y, s, k, dark, light) {
    c.fillStyle = "#3a2a18";
    c.fillRect(x - s * .025 * k, y - s * .10 * k, s * .05 * k, s * .14 * k);
    blob(c, x, y - s * .20 * k, s * .19 * k, s * .17 * k, dark);
    blob(c, x - s * .05 * k, y - s * .24 * k, s * .12 * k, s * .10 * k, light);
  }
  function peak(c, x, y, w, h, rock, lit, snow) {
    tri(c, x, y, w, h, rock);
    c.beginPath(); c.moveTo(x, y - h); c.lineTo(x + w, y); c.lineTo(x, y);
    c.closePath(); c.fillStyle = lit; c.fill();
    if (snow) {
      var f = 0.34;
      c.beginPath();
      c.moveTo(x, y - h);
      c.lineTo(x + w * f, y - h * (1 - f));
      c.lineTo(x + w * f * .45, y - h * (1 - f * .55));
      c.lineTo(x - w * f * .30, y - h * (1 - f * .85));
      c.lineTo(x - w * f, y - h * (1 - f));
      c.closePath(); c.fillStyle = "#eef3f9"; c.fill();
    }
  }
  function ripples(c, x, y, s, rows, col, w) {
    c.strokeStyle = col; c.lineWidth = w;
    rows.forEach(function (oy) {
      c.beginPath();
      for (var i = -1; i <= 1.001; i += 0.25) {
        var wx = x + i * s * .34, wy = y + oy * s + Math.sin(i * 3.4) * s * .055;
        i === -1 ? c.moveTo(wx, wy) : c.lineTo(wx, wy);
      }
      c.stroke();
    });
  }

  // Two soft patches of a darker ground tone, to break the flat fill.
  function mottle(c, x, y, s, rnd, col) {
    c.save(); c.globalAlpha = 0.5;
    for (var i = 0; i < 2; i++) {
      blob(c, x + jit(rnd, s * .34), y + jit(rnd, s * .30),
           s * (.26 + rnd() * .16), s * (.16 + rnd() * .12), col, rnd() * 3);
    }
    c.restore();
  }

  var T = {
    mountain: [
      function (c, x, y, s, r) {                       // twin peaks
        peak(c, x - s * (.26 + jit(r, .04)), y + s * .22, s * .30, s * .46, "#54504c", "#6d6864", false);
        peak(c, x + s * (.18 + jit(r, .04)), y + s * .28, s * .36, s * .62, "#4a4744", "#63605c", true);
      },
      function (c, x, y, s, r) {                       // one massif
        peak(c, x + jit(r, s * .05), y + s * .30, s * .48, s * .72, "#4a4744", "#67635f", true);
        blob(c, x - s * .34, y + s * .28, s * .16, s * .09, "#54504c");
      },
      function (c, x, y, s, r) {                       // a ridge
        [-.34, -.02, .30].forEach(function (ox, i) {
          peak(c, x + s * (ox + jit(r, .03)), y + s * .28,
               s * (.22 + i * .03), s * (.36 + i * .10), i === 1 ? "#4a4744" : "#565250",
               "#6b6763", i === 1);
        });
      }
    ],
    hills: [
      function (c, x, y, s, r) {                       // two rounded hills
        hill(c, x + s * (-.22 + jit(r, .03)), y + s * .30, s * .34, s);
        hill(c, x + s * (.24 + jit(r, .03)), y + s * .26, s * .28, s);
      },
      function (c, x, y, s, r) {                       // one big, one shoulder
        hill(c, x + s * (.06 + jit(r, .04)), y + s * .32, s * .46, s);
        hill(c, x - s * .30, y + s * .32, s * .22, s);
        blob(c, x + s * .30, y + s * .12, s * .05, s * .035, "rgba(74,66,40,.8)");
      },
      function (c, x, y, s, r) {                       // a low range
        [-.32, -.02, .30].forEach(function (ox, i) {
          hill(c, x + s * (ox + jit(r, .02)), y + s * .30, s * (.20 + i * .04), s);
        });
      }
    ],
    forest: [
      function (c, x, y, s, r) {
        [[-.30, .26, .95], [.06, .36, 1.1], [.30, .16, .85]].forEach(function (t) {
          conifer(c, x + s * (t[0] + jit(r, .03)), y + s * t[1], s, t[2], "#1c4529", "#2c6139");
        });
      },
      function (c, x, y, s, r) {                       // mixed wood
        conifer(c, x - s * .28, y + s * .30, s, 1.0, "#1c4529", "#2c6139");
        broadleaf(c, x + s * .08, y + s * .34, s, 1.05, "#245434", "#347045");
        conifer(c, x + s * .32, y + s * .20, s, .8, "#1c4529", "#2c6139");
      },
      function (c, x, y, s, r) {                       // dense stand
        [[-.34, .22, .8], [-.10, .34, 1.0], [.14, .22, .85], [.34, .34, .9]]
          .forEach(function (t) {
            conifer(c, x + s * (t[0] + jit(r, .02)), y + s * t[1], s, t[2], "#173d24", "#286034");
          });
      }
    ],
    desert: [
      function (c, x, y, s, r) {
        blob(c, x - s * .20, y + s * .30, s * .36, s * .17, "rgba(158,127,58,.75)");
        blob(c, x + s * .24, y + s * .36, s * .28, s * .13, "rgba(158,127,58,.6)");
        ripples(c, x, y, s, [.06], "rgba(226,204,150,.5)", Math.max(1, s * .035));
      },
      function (c, x, y, s, r) {
        blob(c, x + jit(r, s * .08), y + s * .32, s * .46, s * .20, "rgba(158,127,58,.72)");
        ripples(c, x, y, s, [-.06, .12], "rgba(226,204,150,.45)", Math.max(1, s * .032));
      },
      function (c, x, y, s, r) {                       // dunes with scattered stones
        blob(c, x - s * .24, y + s * .34, s * .34, s * .15, "rgba(158,127,58,.7)");
        blob(c, x + s * .22, y + s * .28, s * .26, s * .12, "rgba(158,127,58,.55)");
        [[-.06, .10], [.26, -.02]].forEach(function (p) {
          blob(c, x + s * p[0], y + s * p[1], s * .055, s * .04, "rgba(120,96,50,.8)");
        });
      },
      function () { }                                  // open sand: nothing but the mottle
    ],
    tundra: [
      function (c, x, y, s, r) {
        [[-.26, .06], [.04, .28], [.28, -.08]].forEach(function (p) {
          blob(c, x + s * (p[0] + jit(r, .03)), y + s * p[1], s * .12, s * .07,
               "rgba(255,255,255,.62)");
        });
      },
      function (c, x, y, s, r) {                       // frost tufts
        [-.28, 0, .28].forEach(function (ox) {
          var bx = x + s * (ox + jit(r, .03)), by = y + s * .28;
          stalk(c, bx, by, s * .18, Math.max(1, s * .04), "rgba(226,238,240,.75)");
          stalk(c, bx - s * .06, by, s * .11, Math.max(1, s * .035), "rgba(226,238,240,.55)");
        });
        blob(c, x + s * .10, y + s * .08, s * .13, s * .07, "rgba(255,255,255,.5)");
      },
      function (c, x, y, s, r) {                       // cracked ice
        c.strokeStyle = "rgba(255,255,255,.5)"; c.lineWidth = Math.max(1, s * .035);
        [[-.34, .10, .10, .34], [.06, -.06, .32, .18]].forEach(function (p) {
          c.beginPath(); c.moveTo(x + s * p[0], y + s * p[1]);
          c.lineTo(x + s * p[2], y + s * p[3]); c.stroke();
        });
        blob(c, x - s * .12, y + s * .28, s * .16, s * .08, "rgba(255,255,255,.55)");
      }
    ],
    marsh: [
      // The original look: cattails over two soft ripples. The variants move
      // the reeds about rather than changing what a marsh is -- open water and
      // lily pads read as a different biome altogether.
      function (c, x, y, s, r) { cattails(c, x, y, s, [-.28, 0, .27], [.22, .38]); },
      function (c, x, y, s, r) { cattails(c, x, y, s, [-.22, .06, .30], [.18, .34]); },
      function (c, x, y, s, r) { cattails(c, x, y, s, [-.30, -.06, .16, .34], [.26]); }
    ],
    savanna: [
      function (c, x, y, s, r) { acacia(c, x + jit(r, s * .05), y, s, 1); },
      function (c, x, y, s, r) {                       // two small ones
        acacia(c, x - s * .24, y + s * .06, s, .68);
        acacia(c, x + s * .26, y - s * .02, s, .56);
      },
      function (c, x, y, s, r) {                       // grass with one tree
        acacia(c, x + s * .22, y + s * .02, s, .74);
        [-.34, -.18, -.02].forEach(function (ox) {
          var bx = x + s * (ox + jit(r, .02)), by = y + s * .34;
          c.strokeStyle = "rgba(122,108,44,.9)"; c.lineWidth = Math.max(1, s * .04);
          c.beginPath(); c.moveTo(bx, by); c.lineTo(bx - s * .05, by - s * .16);
          c.moveTo(bx, by); c.lineTo(bx + s * .06, by - s * .14); c.stroke();
        });
      }
    ],
    badlands: [
      function (c, x, y, s, r) {                       // mesa
        var w = s * .40, h = s * .34, by = y + s * .28;
        c.beginPath();
        c.moveTo(x - w, by); c.lineTo(x - w * .78, by - h);
        c.lineTo(x + w * .70, by - h); c.lineTo(x + w, by);
        c.closePath(); c.fillStyle = "#8a5a3f"; c.fill();
        c.beginPath();
        c.moveTo(x + w * .70, by - h); c.lineTo(x + w, by); c.lineTo(x + w * .30, by);
        c.closePath(); c.fillStyle = "#6f4630"; c.fill();
        c.strokeStyle = "rgba(60,36,24,.5)"; c.lineWidth = Math.max(1, s * .03);
        c.beginPath(); c.moveTo(x - w * .8, by - h * .5); c.lineTo(x + w * .7, by - h * .5); c.stroke();
      },
      function (c, x, y, s, r) {                       // spires
        [[-.26, .40], [.02, .58], [.28, .34]].forEach(function (p, i) {
          var bx = x + s * (p[0] + jit(r, .03)), by = y + s * .30, h = s * p[1];
          c.beginPath();
          c.moveTo(bx - s * .10, by); c.lineTo(bx - s * .05, by - h);
          c.lineTo(bx + s * .05, by - h); c.lineTo(bx + s * .11, by);
          c.closePath(); c.fillStyle = i === 1 ? "#8a5a3f" : "#7a4e36"; c.fill();
        });
      },
      function (c, x, y, s, r) {                       // cracked flats
        c.strokeStyle = "rgba(91,49,35,.75)"; c.lineWidth = Math.max(1.1, s * .045);
        [[-.36, .08, -.06, .30], [-.06, .30, .26, .16], [-.06, .30, .04, .40]]
          .forEach(function (p) {
            c.beginPath(); c.moveTo(x + s * p[0], y + s * p[1]);
            c.lineTo(x + s * p[2], y + s * p[3]); c.stroke();
          });
        blob(c, x + s * .26, y + s * .34, s * .12, s * .06, "rgba(122,78,54,.8)");
      }
    ],
    plains: [
      function (c, x, y, s, r) {
        [[-.26, .12], [.02, .28], [.26, .04]].forEach(function (p) {
          var bx = x + s * (p[0] + jit(r, .03)), by = y + s * p[1] + s * .12;
          stalk(c, bx, by, s * .22, Math.max(1.2, s * .055), "rgba(104,104,38,.85)");
        });
      },
      function (c, x, y, s, r) {                       // wheat
        [-.28, -.08, .12, .32].forEach(function (ox) {
          var bx = x + s * (ox + jit(r, .02)), by = y + s * .34;
          stalk(c, bx, by, s * .30, Math.max(1, s * .04), "rgba(140,128,48,.9)");
          blob(c, bx, by - s * .32, s * .045, s * .08, "rgba(190,172,74,.95)");
        });
      },
      function (c, x, y, s, r) {                       // tufts and a stone
        [[-.30, .24], [-.04, .32]].forEach(function (p) {
          stalk(c, x + s * p[0], y + s * p[1] + s * .10, s * .20,
                Math.max(1.2, s * .05), "rgba(104,104,38,.85)");
        });
        blob(c, x + s * .26, y + s * .28, s * .11, s * .07, "rgba(150,146,116,.85)");
      }
    ],
    grassland: [
      function (c, x, y, s, r) {
        [[-.22, .18], [.14, .26]].forEach(function (p) {
          var bx = x + s * (p[0] + jit(r, .03)), by = y + s * p[1];
          c.strokeStyle = "rgba(34,84,24,.82)"; c.lineWidth = Math.max(1.2, s * .06);
          c.beginPath(); c.moveTo(bx - s * .10, by); c.lineTo(bx, by - s * .20);
          c.lineTo(bx + s * .10, by); c.stroke();
        });
      },
      function (c, x, y, s, r) {                       // clover
        [[-.24, .22, .07], [.02, .30, .06], [.24, .16, .055]].forEach(function (p) {
          blob(c, x + s * (p[0] + jit(r, .02)), y + s * p[1], s * p[2], s * p[2] * .8,
               "rgba(46,104,34,.75)");
        });
      },
      function (c, x, y, s, r) {                       // meadow flowers
        [[-.26, .26], [.10, .32], [.28, .18]].forEach(function (p, i) {
          var bx = x + s * p[0], by = y + s * p[1];
          stalk(c, bx, by, s * .16, Math.max(1, s * .04), "rgba(34,84,24,.8)");
          blob(c, bx, by - s * .18, s * .05, s * .05,
               i === 1 ? "rgba(240,226,140,.9)" : "rgba(232,238,244,.85)");
        });
      }
    ],
    highland: [
      function (c, x, y, s, r) {                       // open rolling ground
        c.save(); c.globalAlpha = .55;
        blob(c, x - s * .18, y + s * .30, s * .42, s * .16, "rgba(108,116,74,.8)");
        blob(c, x + s * .26, y + s * .24, s * .30, s * .12, "rgba(126,132,86,.8)");
        c.restore();
        [[-.28, .16], [.04, .26], [.28, .06]].forEach(function (p) {
          var bx = x + s * (p[0] + jit(r, .03)), by = y + s * p[1] + s * .10;
          c.strokeStyle = "rgba(74,92,48,.8)"; c.lineWidth = Math.max(1, s * .045);
          c.beginPath(); c.moveTo(bx, by); c.lineTo(bx - s * .05, by - s * .15);
          c.moveTo(bx, by); c.lineTo(bx + s * .05, by - s * .16); c.stroke();
        });
      },
      function (c, x, y, s, r) {                       // grazed slope with outcrops
        c.save(); c.globalAlpha = .5;
        blob(c, x + jit(r, s * .06), y + s * .28, s * .46, s * .18, "rgba(112,120,78,.85)");
        c.restore();
        [[-.22, .24, .07], [.16, .30, .055]].forEach(function (p) {
          blob(c, x + s * p[0], y + s * p[1], s * p[2], s * p[2] * .7, "rgba(128,122,96,.9)");
        });
        stalk(c, x + s * .30, y + s * .26, s * .16, Math.max(1, s * .04), "rgba(74,92,48,.75)");
      },
      function (c, x, y, s, r) {                       // heath
        [[-.30, .28], [-.08, .18], [.14, .30], [.32, .18]].forEach(function (p) {
          blob(c, x + s * (p[0] + jit(r, .02)), y + s * p[1], s * .085, s * .05,
               "rgba(92,104,60,.8)");
        });
        c.save(); c.globalAlpha = .45;
        blob(c, x, y + s * .06, s * .36, s * .14, "rgba(120,128,84,.8)");
        c.restore();
      }
    ],
    coast: [
      function (c, x, y, s) { ripples(c, x, y, s, [-.16, .16], "rgba(190,225,255,.45)", Math.max(1.1, s * .05)); },
      function (c, x, y, s) { ripples(c, x, y, s, [-.24, 0, .24], "rgba(190,225,255,.36)", Math.max(1, s * .042)); },
      function (c, x, y, s) { ripples(c, x, y, s, [.02], "rgba(190,225,255,.5)", Math.max(1.2, s * .055)); }
    ],
    ocean: [
      function (c, x, y, s) { ripples(c, x, y, s, [0], "rgba(150,190,230,.22)", Math.max(1.1, s * .05)); },
      function (c, x, y, s) { ripples(c, x, y, s, [-.18, .18], "rgba(150,190,230,.18)", Math.max(1, s * .042)); },
      function (c, x, y, s) { ripples(c, x, y, s, [.10], "rgba(150,190,230,.26)", Math.max(1.1, s * .05)); }
    ]
  };

  // A hill: an outlined landform with a lit crown and a shadowed foot. The
  // outline is what separates it from a desert dune, which has none.
  function hill(c, x, y, w, s) {
    c.beginPath();
    c.moveTo(x - w, y);
    c.bezierCurveTo(x - w * .72, y - w * 1.05, x + w * .72, y - w * 1.05, x + w, y);
    c.closePath();
    c.fillStyle = "#7d7148"; c.fill();
    c.strokeStyle = "rgba(52,46,28,.55)"; c.lineWidth = Math.max(1, s * .025);
    c.stroke();
    c.save(); c.clip();
    blob(c, x - w * .26, y - w * .34, w * .60, w * .34, "#9d8f66");
    blob(c, x + w * .44, y - w * .04, w * .46, w * .26, "#6b6140");
    c.restore();
  }

  // Reeds with seed heads over ripple lines: the marsh motif, arranged to taste.
  function cattails(c, x, y, s, stems, rows) {
    c.strokeStyle = "rgba(218,242,220,.88)";
    c.lineWidth = Math.max(1.2, s * .055);
    stems.forEach(function (ox, i) {
      var tall = (i % 3 === 1), top = y + (tall ? -.34 : -.20) * s, bx = x + ox * s;
      c.beginPath(); c.moveTo(bx, y + s * .30); c.lineTo(bx, top); c.stroke();
      c.fillStyle = "#6f4b2b";
      c.beginPath();
      if (c.roundRect) c.roundRect(bx - s * .045, top - s * .14, s * .09, s * .18, s * .04);
      else c.rect(bx - s * .045, top - s * .14, s * .09, s * .18);
      c.fill();
    });
    c.strokeStyle = "rgba(186,232,226,.85)";
    rows.forEach(function (oy) {
      c.beginPath();
      c.moveTo(x - s * .42, y + s * oy);
      c.quadraticCurveTo(x - s * .20, y + s * (oy - .09), x, y + s * oy);
      c.quadraticCurveTo(x + s * .20, y + s * (oy + .09), x + s * .42, y + s * oy);
      c.stroke();
    });
  }

  function acacia(c, x, y, s, k) {
    c.strokeStyle = "#5c451f"; c.lineWidth = Math.max(1.3, s * .07 * k);
    c.beginPath();
    c.moveTo(x, y + s * .36); c.lineTo(x, y - s * .06 * k);
    c.moveTo(x, y + s * .04 * k); c.lineTo(x - s * .18 * k, y - s * .18 * k);
    c.moveTo(x, y); c.lineTo(x + s * .20 * k, y - s * .19 * k);
    c.stroke();
    [[-.25, -.23, .28], [0, -.32, .34], [.27, -.22, .27]].forEach(function (p) {
      blob(c, x + s * p[0] * k, y + s * p[1] * k, s * p[2] * k, s * p[2] * k * .46,
           "rgba(69,91,35,.95)");
    });
    blob(c, x - s * .06 * k, y - s * .36 * k, s * .20 * k, s * .10 * k, "rgba(96,122,48,.9)");
  }

  var MOTTLE = {
    desert: "rgba(150,120,54,.45)", plains: "rgba(120,128,56,.40)",
    grassland: "rgba(52,110,44,.40)", savanna: "rgba(130,118,46,.42)",
    tundra: "rgba(150,164,164,.40)", badlands: "rgba(120,66,44,.40)",
    hills: "rgba(110,98,60,.38)", highland: "rgba(96,106,66,.40)", forest: "rgba(30,74,44,.38)",
    marsh: "rgba(52,96,80,.40)", mountain: "rgba(80,76,72,.32)"
  };

  global.TERRAIN_ART = {
    draw: function (ctx, tile, key, cx, cy, s) {
      var set = T[tile.terrain];
      if (!set) return;
      var rnd = rngFor(key || (tile.q + "," + tile.r));
      var pick = Math.floor(rnd() * set.length);
      ctx.save();
      ctx.lineCap = "round"; ctx.lineJoin = "round";
      if (MOTTLE[tile.terrain]) mottle(ctx, cx, cy, s, rnd, MOTTLE[tile.terrain]);
      set[pick](ctx, cx, cy, s, rnd);
      ctx.restore();
    }
  };
})(window);
