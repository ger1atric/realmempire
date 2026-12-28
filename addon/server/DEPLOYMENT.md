# Deploying the Realm Empires server

Same shape as the Realm Battle server. Nothing auto-syncs  -  you upload and reload.

## PythonAnywhere

1. Upload `server.py` to `/home/<user>/mysite/realm_empires/`.
2. Point the WSGI config at it:
   ```python
   import sys
   sys.path.insert(0, "/home/<user>/mysite/realm_empires")
   from server import app as application
   ```
3. Set env vars in the Web tab (or above the import):
   - `REALM_EMPIRES_DB`  -  absolute path, e.g. `/home/<user>/mysite/empires.db`
   - `REALM_EMPIRES_ADMIN`  -  token for `/reset`
4. Reload the web app.
5. Point every player's `server_url` config at `https://<user>.pythonanywhere.com`.

## Google Cloud (free e2-micro)

`realm_empires_deploy/google_cloud/` (next to the add-on folder) has `setup.sh`,
`make_bundle.sh` (packs setup.sh, server.py and the game rules into
`realm-server.tar.gz` to upload) and `deploy_server.sh` (the same, via gcloud),
which installs gunicorn behind Caddy (HTTPS via sslip.io), a systemd service,
daily backups and swap, and `STEPS.md` with the console clicks. The server uses
WAL mode with a 15 s busy timeout so several gunicorn workers can write safely.

## Local testing

```bash
python3 server.py
```

Serves on `http://127.0.0.1:5001`, which is the add-on's default `server_url`.

## Version gating

`MIN_CLIENT_VERSION` is checked at `/create` and `/join` only, never at `/sync`  - 
players mid-game are never kicked by a deploy. `LATEST_CLIENT_VERSION` is
advertised back on every sync so clients can nudge users to update.

Deploy order, same as Realm Battle: **server first** (it stays backward
compatible), then the add-on, then raise `MIN_CLIENT_VERSION` once stragglers
have updated.

## Admin

- `GET /health`  -  liveness plus the advertised client version
- `GET /reset?token=<REALM_EMPIRES_ADMIN>`  -  wipes every game

## Schema notes

`claims` and `wonders` both have a primary key that makes first-write-wins
automatic: `INSERT OR IGNORE` means the first player to report a tile or a
wonder keeps it, and later claimants are silently dropped. That is the whole
contested-resource mechanic.

## 0.4.0 notes

- New `games.map_w` / `games.map_h` columns are added automatically on first
  request (see `_migrate`), so an existing `empires.db` needs no manual step.
- Deploy the server before shipping the 0.4.0 add-on. Old clients can still
  create and join old-style games; they get a 426 only when joining a game
  created by a 0.4.0 client, since they would build a different map.

## 0.5.0 notes

- New `games.win_wonders`, `games.winner`, `games.win_reason` columns are added
  automatically. Games created earlier use the default of 5 wonders.
- The server ends a game when a player's synced empire has enough wonders, and
  picks the time-limit winner by wonder count, then wonder production.

## 0.6.0 notes

- New `games.win_culture` and `games.win_tiles` columns are added automatically.
  Games created earlier have them empty, which leaves Renown and Frontier out.
- `/sync` accepts `tile_requests` (tiles bought or taken with culture) and
  answers with `tile_results`, plus `fresh_claims` for tiles that changed hands
  in the last 24 hours. The guard rules in `_guard` mirror `state.guard_reason`.
- `/sync` also accepts `released_tiles` (land a player's upkeep let go); those
  claims are deleted and the keys are echoed back as `released`.
- `_check_result` now checks all three victories; the time-limit winner is
  whoever is closest to any of them.
- `games.wonder_sites` marks games where wonders are built on a chosen tile.
  Empires sync `fortified`, `wonder_tiles` (finished) and `wonder_building`;
  `_guard` treats fortified and finished-wonder tiles as untakeable and lets a
  tile with a wonder being built be taken even inside Walls.
- A client older than 0.6.0 gets a 426 when joining a game that has the new
  victories. Deploy the server before shipping the 0.6.0 add-on.

## 0.7.0 notes: computer players

- The server needs the add-on's pure game modules next to `server.py`:
  `ai.py countries.py mapgen.py net.py rules.py state.py texts.py yields.py text.md`. Run from inside the
  add-on it finds them one folder up. Without them it still serves games, and
  `/add_bot` or a create with `bots` answers 501.
- New `bots` table (the full empire of each computer player) and
  `players.bot` column (its difficulty, NULL for people), both added
  automatically. Computer players are ordinary rows in `players`, so older
  clients see them as normal rivals.
- `/create` accepts `bots`, `bot_level` and `start` (start at once when every
  other seat is a computer). New host-only lobby routes: `/add_bot`
  (`level`) and `/remove_bot` (`bot`). Responses now include `host`.
- Computer players' difficulty follows the people: `_note_paces` records each
  person's share of their usual reviews per day (`last_day_pace` from 0.7.0
  clients settles a finished day exactly; older clients fall back to the most seen).
- `/sync` calls `_advance_bots` before checking for a winner. A `busy_until`
  claim stops two gunicorn workers from playing the same computer at once.
- A game is deleted when its last person leaves, even with computers seated.
- A person leaving a game under way (`/leave`, joining another game, or the
  one-game cleanup) hands their seat to a Normal computer player (`_leave` ->
  `_replace_with_bot`): same uid, name, land and claims, `players.bot` set.
  Clients from this version send their whole save's empire with `/leave`;
  otherwise `_empire_from_public` rebuilds one from the synced empire (cities,
  land, techs, wonders, buildings; no queues, stores or research progress).
  A seat taken over is no longer the person's: `/sync` answers "not in this
  game" and `/join` won't reseat them.
- Seats are now the lowest free slot, not the player count (which reused a
  taken start position after someone left).
- New `games.made_with` column (the creating client's version). `/join`
  answers 426 to a client with an older major.minor, so everyone in a game
  plays by the same rules. Games made before this have no value and accept anyone.
- The score tripwire allows one jump of `SCORE_JUMP_ALLOWANCE` (600) on top of
  400/hour. The old 200 refused syncs after a day of phone reviews arrived at
  once, which also held up that player's tile requests.
- Builders: rosters carry each player's `improvements` (tile -> farm/mine/camp)
  and `chopped` (forest tiles cut down), capped at 300 each, so every client and
  computer player can put them on its map (`state.apply_tile_changes`).
- Client side (0.7.0): land a sync reported that the server's claims don't give
  back to you is dropped from your map (`_drop_refused_land`). A refused tile
  used to stay yours locally and was granted for free once nothing blocked it.

## 0.8.0 notes: natural wonders and villages

- Maps place natural wonders and villages from the seed (`mapgen.place_features`,
  its own random stream, so existing maps keep their terrain). Deploy the new
  game modules with `server.py`.
- New `villages` table (`code`, `qr`, `uid`, `taken_at`), created automatically
  and removed with the game.
- `/sync` accepts `village_claims` (tiles the player's units reached, up to 50)
  and answers `village_results` (`ok` for the first claimant, else `taken`) and
  `villages` (every taken village -> uid). With the game modules present, a
  claim on a tile that isn't a village is refused.
- Computer players' units take villages through the same path (`_step_bot`).
- `LATEST_CLIENT_VERSION` is 0.8.0; `/join` refuses 0.7 clients in games made
  with 0.8.


## 0.37.0 notes: tiered Eureka goals

- `tiered_eurekas_game(game)`: games made with 0.37+ (and created after
  `TIERED_EUREKAS_FROM`, when the 0.37 server went live) draw their Eureka goals
  from `rules.EUREKA_POOLS_037`. `/create`, `/join` and `/sync` send the flag;
  older games keep `EUREKA_POOLS`.
- Set `TIERED_EUREKAS_FROM` to the deploy time when deploying the 0.37 server.
- `LATEST_CLIENT_VERSION` is 0.37.0; `/join` refuses 0.36 clients in games made
  with 0.37.

## Developer notes: debug mode

Debug tools are off for players and have no setting in the add-on's Config
screen. To turn them on for yourself, create an empty file named `debug_on` in
the add-on's `user_files` folder (Anki keeps that folder through updates), or
start Anki with `REALM_EMPIRES_DEBUG=1`. Delete the file to turn them off.

With them on, the lobby offers a sandbox game that runs locally with computer
rivals and never touches the server, and a Debug button in the game opens tools
for fake reviews, ending or skipping days, resources, city size and stores,
instant buildings and wonders, research and eurekas, units, fog, rivals and
save snapshots. The permission check is in Python, not just the page. Using the
tools in an online game marks your empire, and other players see "used debug
tools". A config from before this change that had `"debug": true` is turned
into the file on the next profile load, and the entry is removed.

## Player keys

Everyone in a game sees everyone's player id, so each add-on also has a private key (in its
save, sent with every request). The server keeps a hash of the first one it hears from a player
and refuses anyone else (`player_keys`). Add-ons older than this send none and play on until they
update. If someone is locked out, delete their row and their next request sets it again.

## The shop (paid countries)

Off until the server's environment has both `REALM_SHOP_KEY` (Stripe's secret key) and
`REALM_SHOP_SECRET` (the webhook's signing secret). With both, the countries in
`rules.PAID_COUNTRIES` lock. Keep the keys out of this folder.

`REALM_SHOP_FREE=1` is the beta: the paid countries unlock for nothing, and stay unlocked for
whoever took them when that line is removed. `REALM_SHOP_PAYERS` lists player ids (commas)
who still pay, to try the real shop. Restart the server after changing either.

In Stripe, point a webhook at `https://<server>/shop/hook` for `checkout.session.completed`,
`checkout.session.async_payment_succeeded` and `charge.refunded`.

Before a release run `tools/shop_test.py` (ends with ALL PASS). `tools/practice_shop.py`
is the same shop to click through by hand.

A purchase belongs to a random id kept in the buyer's Anki collection, so Anki's sync
carries it to their other computers (5 at a time). Someone who lost their collection:
find their payment in Stripe, then
`python tools/shop_restore.py DATABASE pi_... GAMECODE "Their name"`.
