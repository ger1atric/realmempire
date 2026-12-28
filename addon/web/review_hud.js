/* Realm Empires readout for Anki's review screen.
 *
 * A small pill in one corner: today's reviews against your usual amount, and the
 * one thing most worth knowing. Hover it for a little more; click it to open the
 * game. When something happens (a build finishes, you reach your usual day) the
 * pill says so for a few seconds, then goes back to being quiet.
 *
 * It lives in a shadow root, so card templates can't restyle it and it can't
 * restyle them. Python drives it with REHud.update(summary, events, corner, text, accent).
 * With Elemental's Live Stats on, the game joins that pill instead (readout.py).
 */
(function () {
  if (window.REHud) return;

  // The same glass as Elemental's Live Stats pill, so the two look alike.
  var CSS = [
    ":host { all: initial; }",
    ".hud { --fg: rgba(255,255,255,.93); --fg2: rgba(255,255,255,.68); --fg3: rgba(255,255,255,.5);",
    "  --tr: rgba(255,255,255,.14); --ln: rgba(255,255,255,.08); --ok: #4fc597; --am: #ffcc4d; --sci: #7db8ff;",
    "  --glass: rgba(22,20,30,.6); --glass2: rgba(24,24,30,.88); --edge: rgba(255,255,255,.08);",
    "  position: relative; font: 13px/1.35 -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;",
    "  color: var(--fg); -webkit-font-smoothing: antialiased; text-align: left; direction: ltr;",
    /* Text properties inherit into a shadow root, so undo whatever the card set. */
    "  letter-spacing: normal; word-spacing: normal; text-transform: none; font-style: normal;",
    "  font-weight: 400; text-indent: 0; text-shadow: none; white-space: normal; font-variant-numeric: tabular-nums; }",
    ":host(.light) .hud { --fg: #1a1e26; --fg2: #555d6b; --fg3: #717986; --tr: rgba(20,26,40,.13); --ln: rgba(20,26,40,.09);",
    "  --ok: #1f8a5f; --am: #8f6700; --sci: #2465b0; --glass: rgba(255,255,255,.72); --glass2: rgba(255,255,255,.93); --edge: rgba(20,26,40,.09); }",
    ".pill { display: flex; align-items: center; gap: 8px; height: 34px; padding: 0 12px 0 9px; box-sizing: border-box;",
    "  border-radius: 12px; background: var(--glass); border: 1px solid var(--edge); font-size: 12.5px; font-weight: 500; color: var(--fg2);",
    "  -webkit-backdrop-filter: blur(16px) saturate(1.3); backdrop-filter: blur(16px) saturate(1.3);",
    "  box-shadow: 0 3px 10px rgba(0,0,0,.16); cursor: pointer; max-width: 340px; user-select: none; -webkit-user-select: none; }",
    ".pill.flash { height: auto; min-height: 34px; max-width: min(460px, calc(100vw - 28px)); padding-top: 7px; padding-bottom: 7px; }",
    ".ring { flex: 0 0 auto; display: block; }",
    ".count { font-weight: 600; color: var(--fg); white-space: nowrap; }",
    ".sep { width: 1px; height: 14px; flex: none; background: var(--tr); }",
    ".head { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }",
    ".head.warn, .warn { color: var(--am); } .head.win, .good { color: var(--ok); }",
    /* Nothing being researched: science's blue, beside the count. */
    ".sci { color: var(--sci); font-weight: 600; white-space: nowrap; }",
    ".pill.flash .head { color: var(--fg); font-weight: 600; white-space: normal; overflow: visible; text-overflow: clip; overflow-wrap: anywhere; }",
    ".panel { position: absolute; right: 0; bottom: 42px; width: 316px; padding: 14px; box-sizing: border-box;",
    "  max-width: calc(100vw - 28px); max-height: calc(100vh - 64px); overflow-y: auto; scrollbar-width: none;",
    "  border-radius: 14px; background: var(--glass2); border: 1px solid var(--edge); box-shadow: 0 10px 30px rgba(0,0,0,.3);",
    "  -webkit-backdrop-filter: blur(24px) saturate(1.3); backdrop-filter: blur(24px) saturate(1.3);",
    "  opacity: 0; visibility: hidden; transform: translateY(4px);",
    "  transition: opacity .15s, transform .15s, visibility 0s linear .15s; pointer-events: none; }",
    ":host(.light) .pill { box-shadow: 0 3px 10px rgba(20,26,40,.1); } :host(.light) .panel { box-shadow: 0 10px 30px rgba(20,26,40,.14); }",
    ".hud:hover .panel { opacity: 1; visibility: visible; transform: none; pointer-events: auto;",
    "  transition: opacity .15s .12s, transform .15s .12s, visibility 0s linear .12s; }",
    ":host(.left) .panel { right: auto; left: 0; }",
    ":host(.top) .panel { bottom: auto; top: 42px; transform: translateY(-4px); }",
    /* The gap between the pill and its panel: crossing it keeps the panel open. */
    ".panel::before { content: ''; position: absolute; left: 0; right: 0; bottom: -10px; height: 10px; }",
    ".title { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px; }",
    ".title b { font-weight: 600; } .title span { color: var(--fg3); font-size: 11.5px; }",
    ".bar { height: 4px; border-radius: 2px; background: var(--tr); overflow: hidden; margin: 5px 0 2px; }",
    ".bar i { display: block; height: 100%; background: var(--acc, #8199f7); border-radius: 2px; }",
    ".bar.full i { background: var(--ok); }",
    ".sec { margin-top: 11px; padding-top: 11px; border-top: 1px solid var(--ln); }",
    ".label { color: var(--fg3); font-size: 11.5px; margin-bottom: 2px; }",
    ".row { display: grid; grid-template-columns: minmax(0,1fr) auto; align-items: start; gap: 10px; padding: 2px 0; font-size: 12.5px; }",
    ".row .l { min-width: 0; white-space: normal; overflow-wrap: anywhere; color: var(--fg2); }",
    ".row .r { color: var(--fg); white-space: nowrap; text-align: right; }",
    ".row .r.warn { color: var(--am); } .row .r.good { color: var(--ok); } .row .r.sci { color: var(--sci); }",
    /* Spread edge to edge, so the gaps between amounts are equal whatever the
       digits, and the row lines up with the text above. */
    ".yields { display: flex; justify-content: space-between; gap: 3px 4px; color: var(--fg2); padding: 5px 0 2px; }",
    ".yields b { color: var(--fg); font-weight: 600; }",
    /* Each amount with its resource's icon (the game page's, from style.css). */
    ".yields .y { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; }",
    ".ico { width: 13px; height: 13px; flex: 0 0 auto; background: transparent no-repeat center / contain; }",
    /* Past the usual day: halved amounts tinted, and one chip says so. */
    ".yields b.halved { color: var(--am); }",
    ".half { display: inline-block; margin-left: 6px; padding: 0 5px; border-radius: 5px; font-size: 10px; font-weight: 600;",
    "  line-height: 15px; color: var(--am); background: color-mix(in srgb, var(--am) 15%, transparent); vertical-align: 1px; }",
    ".pill .half { margin-left: -2px; }",
    ".foot { display: flex; justify-content: space-between; margin-top: 11px; padding-top: 9px;",
    "  border-top: 1px solid var(--ln); color: var(--fg3); font-size: 11.5px; }",
    ".foot a { color: var(--fg2); cursor: pointer; text-decoration: none; } .foot a:hover { color: var(--fg); }",
    ".corners { display: flex; align-items: center; gap: 5px; }",
    /* Four little squares, each with a dot in the corner it moves the readout to. */
    ".corner { position: relative; width: 14px; height: 11px; border: 1px solid var(--fg3); border-radius: 3px;",
    "  cursor: pointer; box-sizing: border-box; }",
    ".corner i { position: absolute; width: 4px; height: 4px; border-radius: 1px; background: var(--fg3); }",
    ".corner:hover { border-color: var(--fg); } .corner:hover i { background: var(--fg); }",
    ".corner.on { border-color: var(--acc, #8199f7); cursor: default; } .corner.on i { background: var(--acc, #8199f7); }",
    /* The game is over: who won, until you've seen the results. */
    ".pill.over { padding: 0 12px; } .pill.over .head { color: var(--fg); font-weight: 600; }",
    ".pill.over .go { white-space: nowrap; }"
  ].join("\n");

  var host = null, root = null, pill = null, panel = null, where = "bottom-left";
  var queue = [], current = null, last = null, gone = false;
  var NAMES = { science: "Science", wonders: "Wonders", renown: "Renown", frontier: "Frontier" };
  var TEXT = {};
  function names() {
    var out = {};
    Object.keys(NAMES).forEach(function (k) { out[k] = TEXT["= " + (k === "science" ? "Science|victory" : NAMES[k])] || NAMES[k]; });
    return out;
  }

  // Text comes from text.md, sent by the add-on with each update.
  function tx(key, vars) {
    var s = TEXT[key];
    if (s == null) return "[" + key + "]";
    s = s.replace(/\{([a-zA-Z_][a-zA-Z0-9_]*):([^|{}]*)\|([^{}]*)\}/g, function (m, k, one, many) {     // {count:tile|tiles}
      return !vars || vars[k] == null ? m : /^(1|y|)$/.test(String(vars[k])) ? one : many;
    });
    return s.replace(/\{([a-zA-Z_][a-zA-Z0-9_]*)\}/g, function (m, k) {
      return vars && vars[k] != null ? vars[k] : m;
    });
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  function send(cmd) { if (window.pycmd) window.pycmd("realm_empires:" + cmd); }

  function place(corner) {
    var top = corner.indexOf("top") === 0, left = corner.indexOf("left") !== -1;
    host.setAttribute("style",
      "position:fixed !important; z-index:2147483000 !important; margin:0 !important;" +
      (top ? "top:12px !important;" : "bottom:12px !important;") +
      (left ? "left:14px !important;" : "right:14px !important;"));
    host.classList.toggle("top", top);
    host.classList.toggle("left", left);
  }

  function ensure(corner) {
    if (!host || !host.isConnected) {
      host = document.createElement("realm-hud");
      root = host.attachShadow({ mode: "open" });
      var style = el("style");
      style.textContent = CSS;
      var hud = el("div", "hud");
      panel = el("div", "panel");
      pill = el("div", "pill");
      pill.title = tx("review.pill_tip");
      pill.onclick = function () { send("open"); };
      hud.appendChild(panel);
      hud.appendChild(pill);
      root.appendChild(style);
      root.appendChild(hud);
      document.body.appendChild(host);
    }
    where = corner || "bottom-left";
    place(where);
    var b = document.body, h = document.documentElement;
    var night = b.classList.contains("nightMode") || b.classList.contains("night_mode") ||
                h.classList.contains("night-mode");
    host.classList.toggle("light", !night);
  }

  function ring(frac) {
    var ns = "http://www.w3.org/2000/svg", r = 9, c = 2 * Math.PI * r;
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("width", "17"); svg.setAttribute("height", "17");
    svg.setAttribute("viewBox", "0 0 22 22");
    svg.setAttribute("class", "ring");
    function circle(color, dash) {
      var k = document.createElementNS(ns, "circle");
      k.setAttribute("cx", "11"); k.setAttribute("cy", "11"); k.setAttribute("r", String(r));
      k.setAttribute("fill", "none"); k.style.stroke = color; k.setAttribute("stroke-width", "3.2");
      if (dash !== undefined) {
        k.setAttribute("stroke-dasharray", dash + " " + c);
        k.setAttribute("stroke-linecap", "round");
        k.setAttribute("transform", "rotate(-90 11 11)");
      }
      svg.appendChild(k);
    }
    circle("var(--tr)");
    var f = Math.max(0, Math.min(1, frac));
    if (f > 0) circle(f >= 1 ? "var(--ok)" : "var(--acc, #8199f7)", (f * c).toFixed(2));
    return svg;
  }

  function reviewsText(n) {
    return tx(n === 1 ? "review.one_review" : "review.reviews", { count: n.toLocaleString() });
  }

  // A message is its text, or {text, focus}: what it's about, so a click opens
  // the game there (as does the headline's focus, when it has one).
  function msgText(m) { return m && typeof m === "object" ? m.text : m; }
  function renderPill(s, message) {
    pill.innerHTML = "";
    pill.className = "pill";
    pill.title = tx("review.pill_tip");
    var focus = message ? (typeof message === "object" ? message.focus : null)
                        : (s.headline && s.headline.focus) || null;
    pill.onclick = function () { send(focus ? "focus:" + JSON.stringify(focus) : "open"); };
    var whose = message && message.who ? message : null;       // another player's news: their name in their colour
    message = msgText(message);
    pill.appendChild(ring(s.usual ? s.reviews / s.usual : 0));
    pill.appendChild(el("span", "count", s.reviews + "/" + s.usual));
    if (isHalf(s)) {
      var hp = el("span", "half", isQuarter(s) ? "\u00BC" : "\u00BD");
      hp.title = halfTip(s);
      pill.appendChild(hp);
    }
    if (!message && s.research && s.research.none) {
      pill.appendChild(el("i", "sep"));
      pill.appendChild(el("span", "sci", tx("review.pick_research")));
    }
    var text = message || (s.headline && s.headline.text) || "";
    if (text) {
      pill.appendChild(el("i", "sep"));
      var tone = !message && s.headline.tone;
      var head = el("span", "head" + (tone === "warn" ? " warn" : tone === "win" ? " win" : ""), text);
      head.title = text;
      var at = whose ? text.indexOf(whose.who) : -1;
      if (at >= 0) {
        head.textContent = text.slice(0, at);
        head.appendChild(el("span", null, whose.who)).style.color = whose.color;
        head.appendChild(document.createTextNode(text.slice(at + whose.who.length)));
      }
      pill.appendChild(head);
    }
    pill.classList.toggle("flash", !!message);
  }

  // Empty space either side of each icon's drawing, in its 16-unit viewBox
  // (measured from the style.css icons); see renderPanel.
  var ICON_RIGHT_PAD = { gold: 1.9, culture: 1.8, renown: 0.6, prod: 0.4, food: 3.6, science: 2.2 };

  // Whether the next cards pay any resource at half (hud.half_keys), or this one.
  function isHalf(s, key) {
    var h = (s && s.perTick && s.perTick.half) || [];
    return key == null ? h.length > 0 : h.indexOf(key) >= 0;
  }

  // Past 2.5 times the usual day everything pays a quarter (hud.quarter_now).
  function isQuarter(s) { return !!(s && s.perTick && s.perTick.quarter); }
  function halfTip(s) {
    if (isQuarter(s)) return tx("review.quarter_tip");
    return tx(s.halfPastDay ? "review.half_tip_054" : "review.half_tip");
  }

  // Small numbers keep one decimal (0.6 gold shouldn't read as +1 or +0).
  function fmtYield(v) { return String(Math.round(v || 0)); }

  function row(parent, left, right, rightCls) {
    var r = el("div", "row");
    r.appendChild(el("span", "l", left));
    r.appendChild(el("span", "r" + (rightCls ? " " + rightCls : ""), right));
    parent.appendChild(r);
  }

  function section(label) {
    var sec = el("div", "sec");
    sec.appendChild(el("div", "label", label));
    panel.appendChild(sec);
    return sec;
  }

  function renderPanel(s) {
    panel.innerHTML = "";
    panel.style.display = "";
    var t = el("div", "title");
    t.appendChild(el("b", null, tx("review.title")));
    t.appendChild(el("span", null, s.days ? tx("review.day", { day: s.day, days: s.days })
                                          : tx("review.day_open", { day: s.day })));
    panel.appendChild(t);

    var frac = s.usual ? s.reviews / s.usual : 0;
    row(panel, tx("review.today"), tx("review.today_count", { done: s.reviews, usual: s.usual }));
    var bar = el("div", "bar" + (frac >= 1 ? " full" : ""));
    bar.appendChild(el("i")).style.width = Math.min(100, frac * 100) + "%";
    panel.appendChild(bar);

    // What the next tenth of the usual day brings in, reviews and tiles together.
    if (s.perTick) {
      var p = section(tx("review.per_tick", { cards: s.perTick.cards }));
      if (isHalf(s)) {
        var chip = el("span", "half", (isQuarter(s) ? "\u00BC " : "\u00BD ") + tx("review.half_pay"));
        chip.title = halfTip(s);
        p.firstChild.appendChild(chip);
      }
      var line = el("div", "yields");
      var icons = window.RE_HUD_ICONS || {};
      // The top bar's order: what you hold (gold, culture, renown), then what
      // the cards bring (production, food, science).
      [["gold", "review.y_gold"], ["culture", "review.y_culture"], ["renown", "review.y_renown"],
       ["prod", "review.y_prod"], ["food", "review.y_food"], ["science", "review.y_sci"]].forEach(function (y) {
        var v = s.perTick[y[0]] || 0;
        if ((y[0] === "culture" || y[0] === "renown") && v <= 0) return;
        var item = el("span", "y");
        // The icon names the resource; the word stays only if the icon is missing.
        item.title = tx(y[1]);
        if (icons[y[0]]) {
          var ic = item.appendChild(el("i", "ico"));
          ic.style.backgroundImage = icons[y[0]];
          // Crop the box to the drawing (they leave different margins, the same on
          // both sides), so every gap, before and after an icon, is a real gap.
          ic.style.width = (13 * (16 - 2 * (ICON_RIGHT_PAD[y[0]] || 0)) / 16).toFixed(2) + "px";
          ic.style.backgroundSize = "13px 13px";
          ic.style.backgroundPosition = "center";
        }
        item.appendChild(el("b", isHalf(s, y[0]) ? "halved" : null, "+" + fmtYield(v)));
        if (!icons[y[0]]) item.appendChild(document.createTextNode(tx(y[1])));
        line.appendChild(item);
      });
      p.appendChild(line);
    }

    if ((s.builds || []).length) {
      var b = section(tx("review.building"));
      s.builds.forEach(function (x) {
        if (x.idle) { row(b, x.city, tx("review.nothing_to_build"), "warn"); return; }
        row(b, tx("review.build_item", { item: x.name, city: x.city }),
            x.left === null || x.left === undefined ? ""
                                                    : x.left <= 1 ? tx("review.soon") : tx("review.in_reviews", { reviews: reviewsText(x.left) }));
      });
    }
    if (s.research && s.research.none) {
      row(section(tx("review.research")), tx("review.nothing_researching"), tx("review.pick_research"), "sci");
    } else if (s.research) {
      var r = section(tx("review.research"));
      row(r, s.research.name, s.research.left === null || s.research.left === undefined
        ? "" : s.research.left <= 1 ? tx("review.soon") : tx("review.about_reviews", { reviews: reviewsText(s.research.left) }));
    }
    if ((s.idleUnits || []).length) {
      var w = section(tx("review.units"));
      s.idleUnits.forEach(function (x) {
        row(w, x.name, tx(x.count === 1 ? "review.unit_waiting" : "review.units_waiting", { count: x.count }), "warn");
      });
    }
    if ((s.units || []).length) {
      var u = section(tx("review.on_the_move"));
      s.units.forEach(function (x) { row(u, x.name, x.left <= 1 ? tx("review.arrives_soon") : tx("review.arrives_in", { reviews: reviewsText(x.left) })); });
    }
    if (s.land) {
      var l = section(tx("review.land"));
      var tiles = tx("review.tiles", { count: s.land.tiles });
      if (s.land.short > 0) row(l, tiles, tx("review.to_keep", { reviews: reviewsText(s.land.short) }), "warn");
      else row(l, tiles, tx("review.safe"), "good");
      if (s.land.goldShort > 0) row(l, tx("review.upkeep"), tx("review.gold_short", { gold: s.land.goldShort }), "warn");
    }
    if (s.race && s.race.mine) {
      var g = section(tx("review.race"));
      var mineName = names()[s.race.mine.kind];
      if (mineName) row(g, tx("review.you"), mineName + " " + s.race.mine.pct + "%");
      if (s.race.leader && s.race.leader.kind) {
        var leaderName = names()[s.race.leader.kind];
        if (leaderName) row(g, s.race.leader.name, leaderName + " " + s.race.leader.pct + "%",
                            s.race.leader.pct > s.race.mine.pct ? "warn" : "");
      }
    }
    var foot = el("div", "foot");
    var picker = el("span", "corners");
    picker.appendChild(el("span", null, tx("review.move")));
    ["top-left", "top-right", "bottom-left", "bottom-right"].forEach(function (c) {
      var box = el("span", "corner" + (c === where ? " on" : ""));
      box.title = tx("review.corner_tip", { corner: TEXT["= " + c.replace("-", " ")] || c.replace("-", " ") });
      var dot = el("i");
      dot.style[c.indexOf("top") === 0 ? "top" : "bottom"] = "1px";
      dot.style[c.indexOf("left") !== -1 ? "left" : "right"] = "1px";
      box.appendChild(dot);
      if (c !== where) box.onclick = function (e) { e.stopPropagation(); send("corner:" + c); };
      picker.appendChild(box);
    });
    foot.appendChild(picker);
    var hide = el("a", null, tx("review.hide"));
    hide.title = tx("review.hide_tip");
    hide.onclick = function (e) { e.stopPropagation(); send("hide_hud"); window.REHud.remove(); };
    foot.appendChild(hide);
    panel.appendChild(foot);
  }

  // The game ended: a result pill that opens the results screen.
  function renderOver(o) {
    queue = []; current = null; last = null;
    panel.innerHTML = "";
    panel.style.display = "none";            // nothing to hover for; the pill says it all
    pill.innerHTML = "";
    pill.className = "pill over" + (o.won ? " won" : "");
    var name = names()[o.reason];
    var text = o.won ? (name ? tx("review.over_won", { victory: name }) : tx("review.over_won_plain"))
                     : (name ? tx("review.over_lost", { player: o.winner, victory: name })
                             : tx("review.over_lost_plain", { player: o.winner }));
    var head = el("span", "head", text);
    head.title = text;
    pill.appendChild(head);
    pill.appendChild(el("i", "sep"));
    pill.appendChild(el("span", "go", tx("review.over_open")));
    pill.title = tx("review.over_tip");
    pill.onclick = function () { send("results"); };
  }

  function nextFlash() {
    current = queue.length ? queue.shift() : null;
    if (host && last) renderPill(last, current);
    if (current) setTimeout(nextFlash, 5000);
  }

  function detach() {
    if (host && host.parentNode) host.parentNode.removeChild(host);
    host = null;
  }

  window.REHud = {
    update: function (s, events, corner, text, accent) {
      if (gone) return;
      if (text) TEXT = text;
      if (!s) { detach(); return; }          // no game on right now
      ensure(corner);
      if (accent) host.style.setProperty("--acc", accent);
      if (s.over) { renderOver(s.over); return; }
      last = s;
      renderPanel(s);
      (events || []).forEach(function (m) { queue.push(m); });
      queue = queue.slice(-3);               // a burst of news shows its latest few, not a backlog
      if (current) renderPill(s, current);   // keep today's count current under a notice
      else if (queue.length) nextFlash();
      else renderPill(s);
    },
    remove: function () {                    // "Hide": gone until the review screen reloads
      gone = true;
      detach();
    }
  };
})();
