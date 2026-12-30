/* The Realm Empires card under the heatmap on Anki's home screen. readout.card()
 * says what goes in it. It copies the heatmap card's own surface (width, glass,
 * edge, corners), so it matches whatever Elemental is set to; without Elemental it
 * has a plain surface of its own. In a shadow root, so neither page restyles the other. */
(function () {
  if (window.REDeckPreview) return;

  var CSS = [
    ":host{all:initial;display:block;margin:14px auto 24px;box-sizing:border-box;max-width:calc(100% - 24px);container-type:inline-size;",
    "  --fg:#1a1e26;--fg2:#555d6b;--fg3:#717986;--tr:rgba(20,26,40,.13);--edge:rgba(20,26,40,.12);--hov:rgba(20,26,40,.06);--warn:#8f6700;--good:#1f8a5f;--bg:#fff}",
    ":host(.dark){--fg:rgba(255,255,255,.93);--fg2:rgba(255,255,255,.68);--fg3:rgba(255,255,255,.52);--tr:rgba(255,255,255,.15);",
    "  --edge:rgba(255,255,255,.13);--hov:rgba(255,255,255,.08);--warn:#ffcc4d;--good:#4fc597;--bg:#1b1d21}",
    ".card{box-sizing:border-box;position:relative;display:block;height:92px;overflow:hidden;border-radius:14px;cursor:pointer;",
    "  background-color:var(--bg);border:1px solid var(--edge);color:var(--fg2);text-align:left;",
    "  font:12.5px/19px -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;-webkit-font-smoothing:antialiased}",
    ".card:focus-visible{outline:2px solid var(--acc);outline-offset:2px}",
    // Your land, fading into the card where the words are.
    ".map{position:absolute;top:0;right:0;bottom:0;width:72%;background:right center/cover;transition:filter .15s;",
    "  -webkit-mask-image:var(--fade);mask-image:var(--fade);--fade:linear-gradient(90deg,transparent 14%,rgba(0,0,0,.12) 27%,rgba(0,0,0,.6) 45%,#000 60%)}",
    ".card:hover .map{filter:brightness(1.08)}",
    ".words{position:absolute;left:18px;top:0;bottom:3px;width:51%;display:flex;flex-direction:column;justify-content:center}",
    ":host(.dark) .words{text-shadow:0 1px 3px rgba(0,0,0,.55)}",
    ".top{display:flex;gap:9px;align-items:baseline;margin-bottom:3px;white-space:nowrap}",
    ".top b{flex:none;font-size:14.5px;font-weight:600;color:var(--fg)}.top span{min-width:0;overflow:hidden;text-overflow:ellipsis;color:var(--fg3)}",
    ".top svg{width:8px;height:8px;margin-left:5px;opacity:.55;transition:transform .15s}.card:hover .top svg{transform:translateX(2px);opacity:.9}",
    ".line{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.line+.line{color:var(--fg3)}",
    ".line b{font-weight:600;color:var(--fg);font-variant-numeric:tabular-nums}.line+.line b{font-weight:500;color:var(--fg2)}",
    ".line.warn{color:var(--warn)}.line.win{color:var(--good)}.line.warn+.line,.line.win+.line{color:var(--fg2)}",
    ".race{position:absolute;left:0;right:0;bottom:0;height:3px;background:rgba(20,26,40,.18)}:host(.dark) .race{background:rgba(0,0,0,.4)}",
    ".race i{position:absolute;left:0;top:0;bottom:0;border-radius:0 2px 2px 0;background:var(--acc)}",
    ".race u{position:absolute;top:0;bottom:0;width:3px;margin-left:-1px;background:#1a1e26;box-shadow:0 0 0 1px rgba(255,255,255,.7)}",
    ":host(.dark) .race u{background:#fff;box-shadow:0 0 0 1px rgba(0,0,0,.5)}",
    // No game on: the logo and a Play button (the whole card opens the start page).
    ".start .words{left:84px;bottom:0}.logo{position:absolute;left:18px;top:50%;width:52px;height:52px;margin-top:-26px}",
    ".start .top{margin-bottom:0}.start .top svg{display:none}",
    ".play{position:absolute;right:16px;top:50%;height:34px;margin-top:-17px;padding:0 20px;border-radius:9px;background:#f2f3f5;color:#0b0c0e;",
    "  font-size:13px;font-weight:600;line-height:34px;box-shadow:0 2px 10px rgba(0,0,0,.35);transition:background .12s}.card:hover .play{background:#fff}",
    // You also have a city of your own: its button, on the picture. The card itself opens the game.
    ".city{all:unset;box-sizing:border-box;position:absolute;right:14px;top:50%;height:32px;margin-top:-17px;padding:0 13px 0 10px;border-radius:9px;display:flex;align-items:center;gap:7px;",
    "  cursor:pointer;background:#f2f3f5;color:#0b0c0e;font-size:12.5px;font-weight:600;white-space:nowrap;box-shadow:0 2px 10px rgba(0,0,0,.35);transition:background .12s}",
    ".city:hover{background:#fff}.city:focus-visible{outline:2px solid var(--acc);outline-offset:2px}.city svg{width:16px;height:16px}",
    // Now and then: a thumbs up on AnkiWeb.
    ".ask{box-sizing:border-box;display:flex;align-items:center;gap:8px;width:fit-content;max-width:100%;margin:10px auto 0;padding:5px 6px 5px 12px;",
    "  border-radius:10px;background-color:var(--bg);border:1px solid var(--edge);color:var(--fg2);font:12.5px/20px -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif}",
    ".ask svg{flex:none;width:15px;height:15px;color:var(--fg3)}.ask button{all:unset;cursor:pointer;border-radius:6px;padding:0 6px;font-weight:600;color:var(--fg)}",
    ".ask button:hover{background:var(--hov)}.ask button:focus-visible{outline:2px solid var(--acc)}.ask .x{width:20px;padding:0;text-align:center;font-weight:400;color:var(--fg3)}",
    "@container (max-width:560px){.words{width:auto;right:18px}.start .words{right:100px}.two .words{right:130px}.map{opacity:.45}}",
    "@media (prefers-reduced-motion:reduce){.map,.top svg{transition:none}}"
  ].join("\n");

  var host = null, card = null, ask = null;

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  function isDark() {
    return /night/i.test((document.documentElement.className || "") + " " + (document.body.className || ""));
  }

  // The heatmap card's surface, as it is on the page now.
  function match() {
    if (!host || !host.isConnected) return;
    var hud = document.querySelector("#heatmap-root .hud"), wide = hud && hud.offsetWidth;
    host.style.width = (wide || 740) + "px";
    if (!wide) return;
    var s = getComputedStyle(hud), blur = s.backdropFilter || s.webkitBackdropFilter;
    card.style.backgroundColor = s.backgroundColor;
    card.style.backgroundImage = s.backgroundImage;
    card.style.border = s.borderTopWidth + " " + s.borderTopStyle + " " + s.borderTopColor;
    card.style.borderRadius = s.borderTopLeftRadius;
    card.style.boxShadow = s.boxShadow;
    if (blur) card.style.webkitBackdropFilter = card.style.backdropFilter = blur;
    if (!ask) return;
    ["backgroundColor", "backgroundImage", "border", "webkitBackdropFilter", "backdropFilter"].forEach(function (k) { ask.style[k] = card.style[k]; });
  }

  function line(l) {
    var n = el("div", "line" + (l.tone ? " " + l.tone : ""));
    var at = l.bold ? l.text.indexOf("{bold}") : -1;
    if (at < 0) { n.textContent = l.text; return n; }
    n.appendChild(document.createTextNode(l.text.slice(0, at)));
    n.appendChild(el("b", null, l.bold));
    n.appendChild(document.createTextNode(l.text.slice(at + 6)));
    return n;
  }

  // data: readout.card(), plus accent, dark (null: ask the page) and map (a picture)
  function mount(data, target) {
    if (host) host.remove();
    host = card = ask = null;
    var slot = document.querySelector(target);
    if (!data || !slot) return;
    host = el("realm-empires-card");
    host.classList.toggle("dark", data.dark === null || data.dark === undefined ? isDark() : data.dark);
    host.style.setProperty("--acc", data.accent);
    var root = host.attachShadow({ mode: "open" });
    root.appendChild(el("style", null, CSS));
    card = root.appendChild(el("div", "card" + (data.play ? " start" : "") + (data.city ? " two" : "")));
    if (data.map) card.appendChild(el("div", "map")).style.backgroundImage = 'url("' + data.map + '")';
    if (data.logo) { var logo = card.appendChild(el("img", "logo")); logo.src = data.logo; logo.alt = ""; }
    var words = card.appendChild(el("div", "words")), top = words.appendChild(el("div", "top"));
    top.appendChild(el("b", null, data.title)).insertAdjacentHTML("beforeend",
      '<svg viewBox="0 0 8 8" aria-hidden="true"><path d="M2.4 1l3 3-3 3" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg>');
    if (data.side) top.appendChild(el("span", null, data.side)).title = data.side;
    data.lines.forEach(function (l) { words.appendChild(line(l)); });
    if (data.play) card.appendChild(el("span", "play", data.play));
    if (data.city) {
      var city = card.appendChild(el("button", "city"));
      city.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.500 20h17M5.500 20v-8.500l4-3 4 3V20M13.500 20V5h5v15M9.500 20v-4"/></svg>';
      city.appendChild(el("span", null, data.city));
      city.onclick = function (e) { e.stopPropagation(); if (window.pycmd) window.pycmd("realm_empires:city"); };
      city.onkeydown = function (e) { if (e.key === "Enter" || e.key === " ") e.stopPropagation(); };
    }
    if (data.race.length) {
      var race = card.appendChild(el("div", "race"));
      data.race.forEach(function (r) {
        var at = Math.max(0, Math.min(100, r.pct)) + "%", n = race.appendChild(el(r.you ? "i" : "u"));
        if (r.you) n.style.width = at; else n.style.left = "min(" + at + ",100% - 3px)";
      });
    }
    function open() { if (window.pycmd) window.pycmd("realm_empires:open"); }
    card.tabIndex = 0;
    card.setAttribute("role", "button");
    card.setAttribute("aria-label", data.open + ": " + words.innerText);
    card.onclick = open;
    card.onkeydown = function (e) { if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); open(); } };
    if (data.ask) {
      ask = root.appendChild(el("div", "ask"));
      ask.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="M7.500 11v9H4v-9zM7.500 11l4-8c1.700 0 2.700 1.300 2.400 2.900L13.200 9.500h5.100a2 2 0 0 1 2 2.400l-1.300 6.500a2 2 0 0 1-2 1.600H7.500"/></svg>';
      ask.appendChild(el("span", null, data.ask.text));
      ask.appendChild(el("button", null, data.ask.button)).onclick = function () { window.pycmd("realm_empires:thumb:up"); };
      var x = ask.appendChild(el("button", "x", "\u00d7"));
      x.setAttribute("aria-label", data.ask.close);
      x.onclick = function () { window.pycmd("realm_empires:thumb:no"); };
    }
    slot.appendChild(host);
    match();
    requestAnimationFrame(match);        // Elemental puts its cards together as the page loads
  }

  window.addEventListener("resize", match);
  window.addEventListener("load", match);
  window.REDeckPreview = { mount: mount };
})();
