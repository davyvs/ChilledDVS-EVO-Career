# EVO 6.2: own, rent or borrow a car (final spec, 2026-12-20)

Status: builder-ready spec for the 6.2 integration pass. It ships in **6.2, after the 6.1 release** (DECISIONS D3).
Sources:
- DECISIONS.md D1, D2, D3 (binding), D5, D6, D7;
- the draft CARS_RENT_DESIGN.md;
- the player review and the code review of that draft;
- Progression 2.0 (progression2/SCENES.md section 6, USAGE_MAP.md 8.9). It owns the realism-bonus numbers.

Code anchors are line numbers in **pre61** (the frozen 6.0 sources). Stage (6.1) has moved them, so match by function name.

**For players, in two sentences:** "Every car is free to drive. A car you own (or your free starter car) or rent for
the day earns the realism bonus on your driving pay; any other car is borrowed and earns standard pay."

---

## 0. What changed against the draft, and why

1. **The car comes from the app, not the server log.**
   - Draft verified fact 1 holds for the 0.9.x samples it was built on (carscan/sessscan, Aug to Nov 2026).
   - It is stale on the running server. EVO 0.10 (since 2026-12-09) writes no car model or preset for an accepted
     connection. Five independent checks agree:
     - pre61 `freeroam_board.py:338` already says "0.10 no longer logs the car model at join";
     - the code review's masked scan: the last `connected (true) on car` line is 2026-12-08 09:48 (0.9.1);
     - Progression 2.0 SCENES 1.1: 2 lines in 80 MB, 0 on Spa and Suzuka;
     - crews2 MEASURE 1.4;
     - my masked scan of the last 42 MB (2026-12-06 to 12-20). It found 2 `RequestPlayerCar preset_…` lines, both
       from 0.9.x, and no car or preset line for any accepted connection on 0.10.
   - So the only per-driver car signal is the car name that the app reads from the game (graphics @3086) and sends
     in every roleplay position post.
   - The log still gives presence by Steam ID: join, garage swap and leave.
2. **Nothing is ever charged automatically (D1).**
   - Renting is a day pass the driver buys by clicking Rent.
   - The test drive, trial, 2 % price, rental debt and the "ownership at session start" rule are gone.
3. **Owning or renting pays through one realism component**, judged at each pay's own time. Borrowed means standard
   pay. Evidence that arrives late can only ever add the bonus.
4. **Resolver: exact normalised name or an admin alias, nothing else.** No prefix match and no similarity score.
   Unknown names go to an admin list. An alias added later also applies to earlier pays, which can only add a bonus.
5. **Exports carry only stable data.** The live car state comes in the position answer (`me.car`) and drives the
   6.2 HUD pill. The website serves the texts, the badge caps go, and car badges need a paid finish.

---

## 1. Final rules (with numbers)

### 1.1 The three states (D1)
At the moment of each pay, the car the driver is in is exactly one of these:

| State | When | Effect |
|---|---|---|
| **owned** (`own`, or `starter` for the free starter car) | the dealer id is in the garage (`p["cars"]`) at that moment | registered: realism component on |
| **rented** (`rented`) | a day pass for that dealer id covers the pay (1.2) | registered: realism component on |
| **borrowed** (`borrowed`) | a resolved dealer car that is neither owned nor rented | standard pay. Never charged. Allowed everywhere |
| `unknown` | no car evidence at that time, two different cars within the window, or a name that does not resolve | standard pay |
| `off` | `rent.enabled` is false, or the pay is before `rent.start` | nothing changes (6.1 behaviour) |

- "Registered" means `own`, `starter` or `rented`.
- Registered is the D1 component of the D2 realism bonus. Progression 2.0 sets it at **+5 % of driving pay**. That
  is inside the 20 % realism cap and €1,000 a day, and never negative.
- This spec does not define the %. It defines the state and the hook (1.6).

### 1.2 Day pass ("rent")
1. **Bought only by the driver**, by clicking Rent in F7 > Garage/Dealer or on /evo/me. It is the ledger action
   `rent_car`. Nothing else ever creates a pass.
2. **Price:** `rent.pct` = 1 % of the car's price, integer maths (`price * pct // 100`):

   | Class | Buy | Day pass |
   |---|---|---|
   | Street | €5,000 | €50 |
   | Sports | €15,000 | €150 |
   | Super | €40,000 | €400 |
   | Race | €60,000 | €600 |
   | Formula and prototype | €100,000 | €1,000 |

   - A class may override this with `shop.classes[cls].rent`.
   - The price is **copied into the entry** when it is bought, so a later price edit never rewrites a past pass.
3. **Paid from the wallet at purchase.**
   - `check_action` refuses when money < price, so a pass never creates debt.
   - It is a private history row: "day pass: <car> (until midnight)", route "Rental".
4. **Valid from the moment it is applied (the ledger ts) until local midnight** of that day (`until` =
   `day_end_epoch(day)`).
   - A drive you **start** before midnight is covered to its finish. For a run the start is ts − ms; for a race it
     is the race start when the journal has it; for a job it is `t_start`.
   - A pass bought after a pay does not cover that pay.
5. **One pass per driver, dealer car and local day.**
   - A pass for a car you own is refused ("it is yours already").
   - A pass covers every variant of the model (1.10).
6. **Bought the car on a day you rented it:** today's pass is taken off the price (after the club voucher). The pass
   is then marked used, so selling the car later that day leaves it borrowed.
7. **No refunds.** Passes are career-wide: one pass covers every career server (`rent.servers`).
8. A pass needs a career (`name_ts`), `rent.enabled`, now ≥ `rent.start`, and the registered-car component on in
   the Progression 2.0 realism config. If the component is off, a pass would buy nothing, so check_action refuses
   ("day passes open with the realism bonus").

### 1.3 Car evidence (the 6.2 car link)
1. **Source.** The position post (`POST /api/evo-app/pos`, every 2 s moving and 10 s parked) already carries `car`.
   That is the app's graphics-page model name, cleaned to 48 characters or fewer.
2. **Who counts.** Posts count when all of these hold:
   - `rent.enabled` is true and now ≥ `rent.start`;
   - the app key has a career. A pk without one is **dropped, never kept for later**;
   - the app version taken from the **User-Agent** `ChilledDVS-EVO-Drift/<x.y>` is ≥ `rent.min_app`. The default
     is "6.0" (see 9, CR-2). It is never read from the body;
   - presence does not put the driver on a non-career server.
     - Box, soft check: a post is dropped only when `_evo_server_of(name)` returns a server key outside
       `rent.servers`. Offline or unknown keeps it.
     - Home, authoritative check, by Steam ID: `rp_on_nords(sid, piece.to)` is False → the piece is dropped.
       This needs the ZC-01 join fix, see 3.10.
3. **Spans → pieces (site).** Per app key, the site keeps one open span {car name, car_id, from, to, moving
   seconds}.
   - A post with the same name within `rent.gap_s` (120 s) extends the span.
   - Moving seconds count when v ≥ 5 km/h. Each gap counts for at most 30 s.
   - A new name, a gap over 120 s, or a span length of `rent.piece_s` (600 s) closes the span as a **piece**. Same
     name → the next piece starts where it ended.
   - Pieces shorter than 10 s are dropped (swap noise).
   - The 60 s flush sends the closed pieces of a driver as **one** system item `rp_car_use`, at most 6 pieces. That
     is at most about 6 ledger entries per driver per hour of driving, and nothing while parked for more than 10
     minutes.
4. **No per-session "car report at spawn"** (Progression open point 10).
   - The name is read on every sample, so a report at spawn adds nothing. It is the same app-grade source.
   - Car session = server-log presence (S, checked per piece by Steam ID) + the app's name (A). Grade C-.
   - It may scale a capped bonus and pay modest one-off badges. It never decides a charge (there are none).
5. **Garage swaps** in EVO end the timed activity, and the name changes, so spans close naturally. Journaled log
   sessions (crews2 MEASURE 5.D) are **not needed** by the car link. If Crews 2.0 journals them, `car_at` may later
   use them to cut pieces exactly at a swap.

### 1.4 Which car a pay belongs to (deterministic)
- `car_at(sid, t)` looks at the pieces of that Steam ID that overlap [t − `rent.grace_s`, t + `rent.grace_s`]
  (60 s). It resolves every piece name.
  - Exactly one resolved dealer id → that car.
  - None, an unresolved name, or two different cars → `unknown`.
- The pay time t is the entry's own time:
  - run: ts (log time);
  - race: ts;
  - drag: ts;
  - job: `t_end`, the site's drive end.

  The time is that of the **end**. A car swap during a run: the car at the finish decides, as Progression 6.5 says.
- Pieces are ledger entries, read in a pre-pass (like `_activity_intervals`). The fold never looks at `now`, open
  spans or session length.
- A piece that arrives after the pay changes the result on the next recompute. It can only switch `unknown` → a
  state, so it can only **add** a bonus. It can never lower a wallet or undo a checked purchase. Passes, buys and
  sells are folded at their own ts.

### 1.5 Resolver (pure, `evo_career.resolve_car(c, name, car_id="")`)
1. `car_key(name)`:
   - NFKD;
   - drop combining marks, so "Huracán" → "Huracan";
   - casefold;
   - keep letters and digits only.

   So "KTM X Bow GT2" == "KTM X-Bow GT2".
2. The map is {car_key(dealer name): dealer id} for every `shop.cars` row, plus `shop.car_names` {app name: dealer
   id}, the admin aliases.
   - An alias wins over a dealer name.
   - An alias pointing at an id that is not in the dealer list is ignored.
   - Two dealer cars with the same key: neither maps (checked: no collision among the 77 names today).
3. Anything else is **unknown**.
   - It is never a prefix match, a token similarity or a cross-class guess.
   - Unknown names (from `car_use` pieces and the 6.0 `rp_cars` names) go to a private admin list,
     `cars_unknown.json` (2.4.5), with a *suggestion only*.
4. **Dealer ids are never renamed.** Garages, sponsor terms and badges key on them. A new name gets an alias.
   Owning a model covers every name mapped to its id.
5. **Aliases apply to past pays.** They only ever add a bonus the driver earned in a car they owned or rented.
   - Removing an alias can lower wallets. `config_diff` shows it (2.3), so aliases are add-only in practice.
   - Live data: of the 3 app names in the public roleplay cards, "KTM X Bow GT2" and "Audi RS 3 Sportback" resolve.
     "Mercedes 190E 2.5-16 Evo II" needs the alias → `ks_mercedes_190e_evo_ii`. Ship that alias in the 6.2 config.

### 1.6 Hook for Progression 2.0 (registered-car component)
The `compute()` closure `car_state(p, sid, t_pay, t_start=None)` returns:
```
{"state": "own"|"starter"|"rented"|"borrowed"|"unknown"|"off", "registered": bool,
 "car": dealer id|None, "name": str, "cls": class id|None, "variant": key|None}
```
- Progression 2.0's realism function reads `registered` for every driving pay it covers: run, race, club finish,
  drag, job, convoy and bust share. It then adds the % to the same pay row, "(car, licence, clean)".
- "Right car for the job" uses `car_state(...)["cls"]` at `t_end`. No separate site stamp on `rp_job` is needed:
  one mechanism.
- If the integration pass still wants the stamp, it must be the raw name, resolved in the fold.
- Owned is judged at the pay's position in the fold, from `p["cars"]` then. A car bought or claimed mid-drive
  counts from that moment; a car sold mid-drive does not.

### 1.7 Starter, buying, selling
- The free starter (Street class, one per driver, never sold) is owned from its ledger ts.
- **No "Street cars are free until you pick a starter" rule.** Under D1 nothing is charged anyway, and the rule
  would reward never claiming (every Street car registered). Instead:
  - the pill says "take it as your free starter car (F7)" when a driver without a starter sits in a Street car;
  - the page says the same.
- Buy and sell are unchanged: purchases keep the price paid; sell-back is 60 %. After a sale the car is borrowed
  unless rented.

### 1.8 Never
- No automatic charge, test drive, countdown, trial or debt.
- No change to XP, fines, fuel ("changing car is never charged" stays true), jobs, police, bets, backs, club or
  crews.
- No car rule that locks anything (D2).
- No car state in public rows. The live map's existing `car` name is unchanged; the Discord embed and
  `_evo_freeroam_rows` stay car-free; run `car` stays "".

### 1.9 Start
- `rent.start` is a **timestamp**, "YYYY-MM-DD HH:MM:SS" local (home) time. "" = never.
- Before it, the site sends no pieces and check_action refuses `rent_car` and `rp_car_use`, so the ledger and
  every wallet stay as in 6.1.
- Set it to the 6.2 economy start, one moment shared with the Progression 2.0 realism start. It must be **≥ 7 days
  after the 6.1 notice** (the 6.1 F7 note "cars get linked in 6.2" plus the 6.1 changelog) and **≥ 24 h after the
  6.2 deploy**, which gives time for replay check B (6.2).

### 1.10 Physics packs (hook only, D6)
- **How a variant is identified per session today: it is not.**
  - Log: on 0.10 no accepted-connection line names a car or preset. Only rejected connections name a preset
    ("incorrect car content preset_…"). On 0.9.x it was `RequestPlayerCar preset_<x>_mech_N` / `connected (true)
    on car ks_…`.
  - App: @3086 is the model name. None of the 4 names seen carries a variant suffix, and whether it differs per
    variant is **unverified**.
- **6.2 rule:** variant unknown → the model counts. A driver owning or renting the model is registered in any
  variant. Per D6, an unproven variant is neither charged nor rewarded.
- **Hook, so that per-variant ownership is possible without a migration:**
  - position post: optional `car_id`, regex `^[A-Za-z0-9_]{1,60}$`. The app fills it only if the packs probe
    proves a static/graphics field with the preset name. Pieces carry it as `id`;
  - config `shop.cars[].variants`: [{"key", "name", "presets": ["preset_…_mech_N"], "pack": bool}], generated from
    the dedicated server's cars.json (`name` → `display_name` "Model - Variant");
  - `resolve_car(c, name, car_id)` returns `variant` when `car_id` matches a preset of that car;
  - `car_state` passes `variant` on. The packs spec adds the rule, e.g. a `pack: true` variant is registered only
    with a pack owned in `p["packs"]`;
  - optional board health counter for 0.9-style car lines (3.4), so we notice when EVO logs the car again.

### 1.11 D5 hooks (fake plates, impound: the 6.2 police scene designs them)
- Impound: an impounded car is not owned. The police scene either removes it from `p["cars"]` or sets
  `p["impounded"][car]`; `car_state` treats either as not owned, so the car is borrowed unless rented.
- Fake plate: Progression 2.0 zeroes the whole realism bonus while a fake plate is on. `car_state` needs nothing.

### 1.12 Other systems
| System | Rule |
|---|---|
| Sponsors (garage term) | Unchanged: it checks owned cars only. From rent.start the texts say "(a rental does not count)" |
| Club voucher | Buy only, applied before the pass credit |
| Jobs | No car rule (D2). Right-car is a Progression bonus component |
| Police | Any car may patrol. The pill and the bonus work as for everyone. No police text about rentals |
| Crews | No shared cars yet (FAQ). Car themes on crew events stay unenforced and unpaid (crews2 3.A) |
| Challenges 2.0 | May read `car_at` (C-). Its own rule 4.1 decides payouts |
| Car of the Week, fleet listing (Progression LATER) | The price is computed at check time and copied into the pass, so a dated discount is safe. `rent_car` reserves an optional `owner` field for a player fleet |
| Showcase garage (D7.6) | Data in `car_stats` and garage `finishes`; Progression 5.9 designs the page |

---

## 2. Data formats

### 2.1 Ledger entries (new)
`rent_car`: a driver action, applied at home by `apply_once` → `check_action`.
```json
{"sig": "web|rent_car|<SID>|2026-12-27 20:15:02|<ns>", "ts": "2026-12-27 20:15:02", "seq": <ns>, "sid": "<SID>",
 "t": <epoch>, "type": "rent_car", "car": "ks_bmw_m4_gt3", "name": "BMW M4 GT3 Evo", "cls": "race",
 "price": 600, "day": "2026-12-27", "until": <epoch of local midnight>, "ref": "box|<id>|<at>", "msg": "...", "via": "app"}
```
`car_use`: from the website's system action `rp_car_use`. `car` is the raw app name; it is resolved in the fold.
```json
{"sig": "web|rp_car_use|<SID>|<ts>|<ns>", "ts": "<apply time>", "seq": <ns>, "sid": "<SID>", "t": <epoch>,
 "type": "car_use", "pieces": [{"car": "BMW M4 GT3 Evo", "from": <epoch>, "to": <epoch>, "mv": 412, "id": ""}],
 "ref": "box|<id>|<at>", "msg": "car seen: BMW M4 GT3 Evo (10 min)", "via": "site"}
```
- `buy_car` gains an optional `"pass_credit": <int>`. `price` stays the price paid, after the voucher and the
  credit.
- `_NEEDS`: `"rent_car": ("sid", "car", "price", "day")` and `"car_use": ("sid", "pieces")`.

### 2.2 Journal entries
**None.** The board writes no `car`, `car_end` or `seat` entries for this feature, and `run["car"]` stays "". The
0.10 log has no car, and presence is checked per piece at home.

### 2.3 Config (career_config.json)
`DEFAULTS["rent"]`. `merged_config` merges one level, so keep every key flat; `texts` is replaced as a whole.
```json
"rent": {"enabled": false, "start": "", "pct": 1, "grace_s": 60, "gap_s": 120, "piece_s": 600,
         "min_app": "6.0", "servers": ["nords"], "texts": {}}
```
- `shop.classes[cls].rent`: optional int override. Default `price * rent.pct // 100`.
  - `shop()` must carry it: today it keeps only name and price.
  - Add the key only while `rent.enabled`, so 6.1 exports stay byte-identical.
- `shop.car_names`: {app name: dealer id}, the aliases. 6.2 ships `{"Mercedes 190E 2.5-16 Evo II":
  "ks_mercedes_190e_evo_ii"}`.
- `shop.cars[].variants`: the packs hook (1.10). Absent in 6.2.
- `rent.texts`: overrides of the default texts in 4.
- Bounds in `rent_rules(c)`:

  | Key | Bounds |
  |---|---|
  | pct | 0..10 |
  | grace_s | 10..600 |
  | gap_s | 30..600 |
  | piece_s | 120..1800 |
  | min_app | "x.y" |
  | servers | list of str, 1..8 |
  | each text | ≤ 200 chars |

- `config_diff`: wallets that go down already show, because both results are computed. Also print "CAR NAMES
  REMOVED: <n> (pays in those cars lose the registered-car bonus)" when an alias key disappears.

### 2.4 Exports
1. **Shop doc** (`shop_doc`). Only while `rent.enabled` (any time, so apps can show the start date):
   - `classes[].rent` and `cars[].rent`;
   - `rent_rules`:
     `{"start", "start_t", "pct", "grace_s", "gap_s", "piece_s", "min_app", "servers", "bonus_pct"}`.
     `bonus_pct` is the registered-car % from the Progression 2.0 realism block, or null;
   - `car_names`: {car_key: dealer id}, names plus aliases;
   - `texts`: the defaults merged with `rent.texts`.
2. **Private, per driver** (`private_doc`). Only while enabled and now ≥ start:
   - `"rent": {"passes": [{"car", "name", "cls", "price", "day", "until"}]}`: today's unused passes; `until` is an
     absolute epoch, never a countdown;
   - `"car_stats": {"driven": n, "classes": [cls…], "rent_days": n, "last": {"car", "name", "cls", "state", "at"}}`.
     `last` is the newest pay that had car evidence; it changes only when a pay happens;
   - garage rows gain `"finishes": n`: paid finishes and jobs in that car since start.
3. **Position answer** (`_evo_rp_pos`): `me.car`, the only live car state:
```json
"car": {"name": "BMW M4 GT3 Evo", "id": "ks_bmw_m4_gt3", "cls": "race",
        "state": "own"|"starter"|"rented"|"borrowed"|"unknown",
        "until": <epoch>|null, "rent": 600|null, "price": 60000|null, "starter_free": false, "pct": 5|null}
```
   - It is omitted when:
     - rent is off;
     - now < start;
     - the driver has no career;
     - the post has no car name;
     - the post is not counted: an older app, or presence on another server.
   - The box computes it from the shop doc (`car_names`, `rent`) and the driver's private block (garage ids,
     starter, `rent.passes`), compared with `now`. The pass end therefore flips at midnight with no export.
   - `name` is the dealer name when resolved, else the app name.
   - `rent` and `price` are set only when the state is borrowed.
4. **`/api/evo-app/me`:**
   - add `rent` and `car_stats` to `_EVO_APP_ME_KEYS`;
   - add `features.rent = {"enabled", "start_t", "min_app"}`, built from `shop.rent_rules` in `_evo_app_features`.
   - There is no `car_now` in the export. The code review's own export-volatility finding moves it to `me.car`.
5. **`cars_unknown.json`** (home, private, written by the export step; not needed on the box):
   `{"updated", "names": [{"name", "n", "last", "suggest": dealer id|null}]}`, at most 200 rows.
   - The suggestion is the dealer car with the most shared leading words. Ties and cross-class matches → null.
   - It is never applied automatically.
6. **Public:** nothing new. The new badge rows show in the existing achievements catalogue.

---

## 3. Changes per file

### 3.1 evo_career.py
| Where (pre61) | Change |
|---|---|
| constants near `ACH_METRICS` (484) | `ACH_METRICS += ("cars_driven", "classes_driven", "rent_days")`; `ACH_UNITS` gets "cars driven", "classes driven", "rent days"; `CAR_KINDS = ("car_use",)`; `REGISTERED = ("own", "starter", "rented")`; `CAR_PIECES_MAX = 6`; `RENT_TEXTS` (section 4 defaults) |
| `DEFAULTS` (147) | the `rent` block (2.3) |
| `LEDGER_ACTIONS` / `_NEEDS` (518-536) | add `rent_car`; `_NEEDS` for `rent_car` and `car_use` |
| new, next to `shop()` (1268) | `rent_rules(c)` (bounded, as 2.3); `car_key(name)`; `car_map(c)`; `resolve_car(c, name, car_id="", cmap=None)` → `{"id", "name", "cls", "variant"}` or None |
| `shop()` (1268) | while enabled: `classes[k]["rent"] = _int(v.get("rent"), price * pct // 100)`; each car's `"rent"` (the class rent; a car with its own price → `price * pct // 100`); pass `variants` through |
| `ach_defs()` (1287) | `alls["classes_driven"] = len(classes)` |
| new pre-pass next to `_activity_intervals` (1749) | `_car_pieces(entries)` → {sid: (from-list, rows)}. It reads valid `car_use` entries only, deduped by sig, sorted by `from`. Call it in `compute()` beside `_activity_intervals` (1826) |
| `compute()` closures | `car_at(sid, t)` (1.4), `car_state(p, sid, t_pay, t_start=None)` (1.6), `pass_for(p, cid, t_pay, t_start)` (1.2.4) and `car_mark(p, cs, t_pay, paid)`. `car_mark` updates `car_paid`, `rent_days` and `car_last` only when ts ≥ start, the car resolved and the pay was > 0 in money or XP. Collect unresolved names for `cars_unknown` |
| `person()` (1828) | new keys `"rent": {}` ({day: {car: {price, t, name, cls, used}}}), `"car_paid": {}` ({car: n}), `"rent_days": set()` and `"car_last": None` |
| fold, run branch (2710) | after the run's `pay(...)`: `cs = car_state(p, sid, _epoch(ts), _epoch(ts) - ms / 1000)`, then `car_mark`. Progression's realism code uses the same `cs` *before* `pay` for the bonus |
| fold, race branch (2773) | the same per paid player; `t_start` = the race start when journaled |
| `rp_fold` rp_job (2540) | after a paid job: `car_state(p, sid, te, t0)`, then `car_mark` |
| fold, ledger branch (2902) | `rent_car`: store the pass, then `pay(p, ts, f"day pass: {name} (until midnight)", "Rental", -price, 0, public=False)`. `buy_car`: when `pass_credit` is set, mark today's pass `used` and add " (today's €X day pass taken off)" to the row. `car_use`: **no-op**. Never call `person()` for it, because `p["last"]` would change |
| sort/dedupe (3030) | `max_ledger_ts` also over `CAR_KINDS` |
| `ach_value()` (1981) | `cars_driven` → `len(p["car_paid"])`; `classes_driven` → distinct `sh["cars"][id]["class"]` over `car_paid`; `rent_days` → `len(p["rent_days"])` |
| sponsor texts (1203, 1234, 1260, 3653) | while enabled **and** now ≥ start, append " (a rental does not count)". Before start the exports stay as in 6.1 (replay B) |
| `check_action()` (3845) | `rent_car` branch (1.2): refusals "renting opens on <date>", "pick a car from the list", "the <car> is yours already: it earns the bonus without a pass", "you rented the <car> for today already (until midnight)", "not enough money: a day pass for the <car> costs €X", "day passes open with the realism bonus". `buy_car` (3861-3882): after the voucher, `credit = min(price, today's unused pass price)`, then `extra["pass_credit"]` and a note. New `rp_car_use` branch **before** the `RP_KINDS` dispatch (4042). It must not go through `rp_action` |
| new `car_use_action(result, c, sid, p, params, base)` | refuse while off or before start. Keep a piece only when: 1 ≤ pieces ≤ 6; name printable, 1..48; `0 < to-from ≤ piece_s+120`; `to ≤ t+120`; `from ≥ max(start_t, t-36 h)`; `mv ≤ to-from+30`; `id` empty or matches the regex. Then drop pieces with `rp_on_nords(sid, to) is False` (None keeps). No piece left → ValueError("no car time to record"). Entry `car_use` |
| `shop_doc()` (3705) | the rent fields of 2.4.1 while enabled |
| `private_doc()` (3768) | `rent` and `car_stats`, plus garage `finishes`, while enabled and now ≥ start |
| export step | write `cars_unknown.json` (2.4.5) beside the other exports, home only |
| `config_diff()` (679) | the alias-removal line (2.3) |

Determinism notes:
- `car_use` entries never touch a person.
- Pieces are read only by the pre-pass.
- Passes and buys are folded at their own ts.
- No `now` inside the fold for cars. `private_doc` filters today's passes by `result["today"]` as other exports do.

### 3.2 evo_actions.py
- `ACTIONS["rent_car"] = "Rent a car for today"`. `validate()` takes `{car}` with `_ID`, like `buy_car`.
- `SYSTEM_ACTIONS["rp_car_use"] = "Car driven"`. `is_rp` then trims it with the roleplay items.
  `validate_user`/`_evo_app_action_allowed` already refuse system kinds from drivers.
- `_rp_validate()` (126): an **explicit** `rp_car_use` branch. An unknown system kind would otherwise fall into the
  `rp_bust` shape.
  - `pieces`: a list of 1..6;
  - `car`: `clean_name` ≤ 48, not empty;
  - `from` and `to`: ints with 1.7e9 < from < to ≤ from + 1800;
  - `mv`: int, 0..1830;
  - `id`: "" or `^[A-Za-z0-9_]{1,60}$`.
- `describe()` (327): `rent_car` → "Rent the <id> for today"; `rp_car_use` → "Car seen: <car> (<min> min)" plus
  " +N more".
- `apply_once`, `submit_system` and evo-relay.py: no change. The new ops flow through them as soon as home has the
  new evo_actions and evo_career. Deploy evo_actions to the **box too**, because it validates the shape.

### 3.3 server.py
| Where (pre61) | Change |
|---|---|
| new helper | `_EVO_APP_UA_RE = re.compile(r"^ChilledDVS-EVO-Drift/(\d{1,2})\.(\d{1,2})\b")`; `_evo_app_ver(ua)` → (6, 2) or None |
| new helper | `_evo_rent_rules()`: `rent_rules` from the private export's shop, cached 30 s; None when off |
| `_post_evo_app_pos` (~4472) | read the version from `self.headers` and pass `ver=` to `_evo_rp_pos` |
| `_evo_rp_clean_pos` (2426) | keep `car`; add optional `car_id` (regex above, else "") |
| `_evo_rp_pos` (2593) | under `_EVO_RP_LOCK`, after `_EVO_RP_LIVE[pk] = st`: `_evo_car_track(pk, st, owner, ver, now)`; in the answer, `ans["me"]["car"] = _evo_car_me(pk, st, owner, now)` when not None |
| new `_EVO_CAR_SPAN = {}` + `_evo_car_track` | the span logic of 1.3.3 with the gates of 1.3.2. Closed pieces go to `_EVO_RP_PENDING[pk]["pieces"]`, a list capped at 30; the oldest drop first |
| new `_evo_car_me` | the state of 2.4.3. It needs `car_key` on the box, which may not have evo_career.py, so keep a 3-line copy in server.py. A test pins it equal to the engine's |
| `_evo_rp_flush` (2847) | 1. Close spans idle for more than `gap_s`. 2. For each pk with pieces: a pk with `known is False` has its pieces **dropped**, not kept; otherwise `_evo_rp_system(pk, "rp_car_use", {"pieces": pieces[:6]})`. On ValueError drop them; on other errors keep them for the next round |
| `_EVO_APP_ME_KEYS` (2204) | add `"rent", "car_stats"` |
| `_evo_app_features` (2291) | `feats["rent"]` (2.4.4) |
| app action results (`_evo_app_pending` and wherever an app item's `result` is served) | when the request UA version is < (6, 2) and the action is `buy_car`/`sell_car`/`starter_car`/`rent_car`, append `texts.update_note` to `result`. The stored item is never changed |
| `/api/evo-me` (page view) | optional `car_live` = `_evo_car_me(...)` of the driver's private key while `_EVO_RP_LIVE` has a fresh record. It feeds the page's "Driving now" strip |
| `_evo_achievements` (6253) | drop `ach[:40]`, if 6.1 did not already |
| `_evo_freeroam_rows`, Discord embed, `/api/evo-phone` | no change |

### 3.4 freeroam_board.py
No functional change: `run["car"]` stays "" and there are no car entries.
Optional: a health counter `car_lines` in freeroam_health.json. It counts 0.9-style lines (`connected (true) on
car`, `RequestPlayerCar preset_`) seen in the last read, so we notice when EVO logs the car again.

### 3.5 evo_drift.py (app 6.2)
- `APP_VERSION = "6.2"`. The UA follows.
- Normalizer (1972-1984):
  - pass `classes[].rent` and `cars[].rent`;
  - `rent_rules`, `car_names` (≤ 300) and `texts` (each ≤ 200);
  - private `rent.passes` (≤ 20) and `car_stats`;
  - garage `finishes`;
  - `features.rent`;
  - drop the badge cap `[:40]` (2022) if 6.1 did not.
- `confirm_for` (2114):
  - a new `rent_car` box: rows Price, Wallet now, Wallet after and "Valid until midnight"; note `texts.rent_note`;
    button "Rent · €X";
  - buy: note `texts.buy_note`; when today's pass exists, the row "Day pass taken off −€X";
  - sell: `texts.sell_note`;
  - starter: `texts.starter_note`.
- `scr_garage` (4664):
  - my-cars note (4709-4710) → `texts.garage_note`;
  - a **"This car"** strip at the top from `me.car`: name, state, [Rent today €X] [Buy €Y];
  - today's passes as rows "rented · until midnight";
  - dealer cards (4725-4740): the line `texts.dealer_line`; a second button **Rent** next to Buy (not on owned
    cars; a "rented" pill when rented today); the footer `texts.dealer_foot`.
- Texts:
  - hint `vehicles` (4305);
  - page lines (4317, 4319);
  - "Sign in to see all 25 badges" (5619) → "Sign in to see all badges";
  - the "Spend it" text (5812).

  Section 4 gives the replacements.
- CareerView (1243-1245): a drop whose newest private row has route "Rental" flashes "DAY PASS · <car> · −€X",
  not "spent on chilleddvs.com".
- **HUD B car pill:**
  - a fifth pill kind in the 6.1 HudBar, fed by `RPMode.car_pill()` through `wire_hud()`;
  - right of Next, cut at 420 px. The car name inside is cut to 24 characters + "…";
  - hidden while the menu is open, while the drag pill shows, and when `me.car` is absent;
  - colours: own/rented `ok` green, borrowed neutral `fg`, unknown `muted`. Never amber or red: D2 is never a
    warning.
- Borrowed toast (4.1), at most once per car per day and 3 a day.
- F7 Settings: under "Turn roleplay off", the line `texts.settings_rp_off`.

### 3.6 evo_rp_app.py
- `RP_VERSION = "6.2"`.
- `on_pos` (848): store `self.car = _clean_car(j["me"].get("car"))`:
  - state in the enum, else None;
  - name ≤ 48;
  - ints for rent, price, until and pct (0..100).

  An absent car → None.
- New `car_pill()` → (text, colour key) from the texts with built-in fallbacks (4.1).
- `_cstr` (293): decode UTF-8 strictly, else cp1252, instead of dropping bytes. Then "Huracán" survives either
  encoding.
- `pos_body` (1557): unchanged except the optional `car_id` hook (1.10). Send it only when the packs probe proved
  the field.

### 3.7 evo-me.html
- 657, car term: "A car term checks your garage: a car you own counts, a rented one does not."
- 895, the garage note: `shop.texts.garage_note`, with the fallback of 4.1.
- Starter card (897-901) and confirm (1102): `texts.starter_note`, and the starter confirm in 4.2.
- Dealer (916-927):
  - a "Rent today €X" button (`data-act="rent_car"`, confirm `texts.rent_note`) on cars that are not owned;
  - a "Rented until midnight" tag when rented;
  - the dealer footer `texts.dealer_foot`.
- Garage: today's passes. A "Driving now" strip from `car_live` with Rent/Buy.
- Banner from the 6.2 deploy until start + 7 days: `texts.banner`.
- Buy and sell confirms: `texts.buy_note`, `texts.sell_note`.
- Rent confirm: if the page has not seen the car from the app (no `car_live`, and `car_stats.last` empty), add:
  "We have not seen your car from the app yet: the bonus only counts while the app (roleplay on) shows your car."

### 3.8 evo-guide.html
- New section "Own, rent or borrow" after `#garage`, linked from the table of contents (158). Text in 4.6.
- Line 189 → 4.6a.
- Line 294 ("26 cars") and the table: if 6.1 did not update them, 77 models (22/24/10/18/3) plus a "Day pass"
  column.
- Line 305 → 4.6b.
- 586 → 4.6c.
- 591-592 → 4.6d.
- 619 → 4.6e.
- 524 (fuel, "Changing car is never charged"): **unchanged**, it stays true.

### 3.9 Other files
- evo_rp.py, evo_world.py, evo-phone.html: no change.
- leaderboards.html:567 ("the 0.10 log has no car") stays true.

### 3.10 Prerequisite: the ZC-01 join line (URGENT, live, and in stage)
- `_RP_JOIN_RE` / `_rp_nords_events` (live engine line 4407, stage about 4874) only accept the 0.9 line
  `<SID> connected (true) on car`.
- On 0.10 that line never appears, so `rp_on_nords` returns False for a driver who is **still connected**:
  - no events → False;
  - leave lines only → False once t is past the last leave + 300 s.
- Every roleplay action of an online driver is then refused: cells, cars, jobs, fines, fuel, course and busts.
  `car_use_action` would drop every piece in the same way.
- Fix, before 6.1 ships and ideally live now:
  - also treat `[ServerVehicleSystem][<guid>] Creating Car (<name>\t<SID>)` and `Car [<guid>] #N for driver
    <name> [<SID>]` as joins;
  - keep `By ConnectionID (` as the leave. `By ID` is a garage swap, not a leave;
  - let `Build release` end every open session;
  - add a 0.10 case to test_zc01.py.
- State of the evidence:
  - the relay log has no entries since 04:31, so nothing has been refused yet as far as the log shows;
  - Progression 2.0 SCENES 1.2 reached the same conclusion independently.

---

## 4. Player-facing texts (defaults in `RENT_TEXTS`, served as `shop.texts`)

### 4.1 HUD pill (6.2) and toasts

Pill states:

| State | Text | Colour |
|---|---|---|
| own, starter | "YOUR CAR · {name} · +{pct} %". Without pct: "YOUR CAR · {name} · realism bonus" | green |
| rented | "RENTED · {name} · +{pct} % until midnight" | green |
| borrowed (D1 text) | "BORROWED · standard pay · rent it for €{rent} today" | neutral |
| borrowed, no starter yet, Street car | "BORROWED · standard pay · take it as your free starter car (F7)" | neutral |
| unknown | "CAR NOT RECOGNISED · standard pay" | grey |

No pill:
- before start;
- with roleplay off;
- while not signed in;
- on another server;
- without `me.car`.

Toasts:
- Borrowed toast: "Borrowed car: standard pay. Rent the {name} until midnight for €{rent} (F7 > Garage), or buy it
  for €{price}."
- Rent confirmed: "Rented: {name} until midnight · +{pct} %".

### 4.2 Garage, dealer, confirms (F7 and /evo/me)
| Key | Text |
|---|---|
| `garage_note` | "Your car is linked while the app runs with roleplay on. Cars you own (your free starter too) or rent for the day earn the realism bonus; any other car is borrowed: free to drive, standard pay." |
| `dealer_line` | "€{price} · or rent today €{rent}" |
| `dealer_foot` | "A day pass costs 1 % of the price and lasts until midnight (a drive you start before midnight counts to its finish). Sell back for {sell_back} % of what you paid. One free starter car per driver ({starter_class} class)." |
| `rent_note` | "Earns the realism bonus (+{pct} %) on driving pay in the {name} until midnight. Not refunded. The app (roleplay on) has to see your car." |
| `buy_note` | "Yours for good: every drive in it earns the realism bonus. Sells back for {sell_back} % ({back})." |
| `buy_note_credit` | "Today's day pass (€{rent}) is taken off the price." |
| `sell_note` | "After selling, the {name} is borrowed (standard pay) unless you rent it. Buying it back costs the full price." |
| `starter_note` | "Your one free starter car: yours for good, earns the realism bonus, cannot be sold." |
| `settings_rp_off` | "With roleplay off the server cannot see your car: every car pays standard (no realism bonus)." |
| `update_note` (apps below 6.2) | "Cars are linked from {date}: own or rent a car for +{pct} % pay. Update the app: chilleddvs.com/evo" |
| `banner` | "From {date} {time}: own it or rent it. Every car stays free to drive; cars you own or rent for the day earn +{pct} % on driving pay. How it works" |

- Starter confirm (/evo/me 1102): "Take the {name} as your free starter car? It is yours for good, earns the realism
  bonus whenever you drive it, and cannot be sold. You can only pick one."
- F7 page lines:
  - 4317 → "{n} car(s) in your garage";
  - 4319 → "{n} EVO cars in {k} classes · buy or rent";
  - 4305 hint → "Cars you own or rent earn the realism bonus while the app sees you drive them; every other car is
    free to drive (standard pay).";
  - 5812 → "Buy or rent cars, titles and a number plate, bet on a race or back a driver: here (signed in) or on
    chilleddvs.com/evo/me."

### 4.3 History rows (private)
- "day pass: BMW M4 GT3 Evo (until midnight)": −€600, route "Rental".
- "bought a BMW M4 GT3 Evo (today's €600 day pass taken off)": −€59,400, route "Garage".
- Pay rows: Progression's format "Finish Adenau Bergab €400 + realism €60 (car, licence, clean)". "car" appears
  only when `registered`.

### 4.4 Sponsors (while enabled, from rent.start)
- Term: "keep a Sports, Super, Race or Formula and prototype car in your garage (a rental does not count)".
- Status: "no such car in the garage (a rental does not count)".

### 4.5 Discord and changelog (posted at the 6.2 deploy, signed ChilledDvs)
"EVO 6.2: own, rent or borrow. Every car stays free to drive. From {date} {time}, a car you own (or your free
starter) or rent for the day earns +{pct} % on your driving pay, shown on the in-game HUD. A day pass is 1 % of the
car's price (Street €50 up to Formula €1,000), lasts until midnight and is only bought when you click Rent. Any other
car is borrowed: standard pay. Needs the drift & drag app with roleplay on: chilleddvs.com/evo. ChilledDvs"

### 4.6 Guide (evo-guide.html)

**New section "Own, rent or borrow":**
- Lead: "Every car is free to drive. A car you own (or your free starter car) or rent for the day earns the realism
  bonus on your driving pay; any other car is borrowed and earns standard pay."
- Bullets:
  - **Owned:** bought at the dealer, or your free starter car. Yours for good; sells back for 60 % of what you paid.
  - **Rented:** a day pass you buy yourself in F7 > Garage or on your page: 1 % of the car's price. It lasts until
    midnight, and a drive you start before midnight counts to its finish. Buy the car the same day and the pass is
    taken off the price.
  - **Borrowed:** every other car. Allowed everywhere, never charged, standard pay.
  - **How the server knows your car:** the drift & drag app (signed in, roleplay on) reads the car name from the
    game and sends it with your position. Without the app, or with roleplay off, every car counts as borrowed. The
    HUD shows YOUR CAR, RENTED, BORROWED or CAR NOT RECOGNISED.
  - **Nothing is ever taken for the car you drive.** A day pass is only bought when you click Rent.
- Table: Class | Buy | Day pass (1.2).

**FAQ:**
- "My HUD says CAR NOT RECOGNISED": "Some game names differ from the dealer's. We add them within a day, and the
  bonus is then added to your pays in that car since the start."
- "Can my crew share cars?": "Not yet: crew members cannot share cars."

**Replacements:**
- a. 189: "**Every car is allowed.** All 110 cars of the game can drive on the server (77 models, some in more than
  one version). Every car is free to drive; a car you own or rent for the day also earns the realism bonus: see
  own, rent or borrow."
- b. 305: "Selling a car gives back **60%** of what you paid. The free starter car cannot be sold. Cars you own earn
  the realism bonus whenever the app sees you drive them; every other car stays free to drive as a borrowed car."
- c. 586, appended: "The app is needed for roleplay and for the realism bonus: it tells the server which car you
  drive."
- d. FAQ 591-592: the question becomes "Does it matter which car I drive?", with the answer "Every car is free to
  drive. With the drift & drag app running (roleplay on), the server links the car you drive: a car you own or
  rented today earns the realism bonus; any other car is borrowed and earns standard pay. Without the app every car
  counts as borrowed."
- e. 619: "Only by spending it (cars, day passes, titles, a plate, roleplay costs), by losing a race bet you agreed
  to, or by backing a driver who did not win. Nothing is ever taken for the car you drive: a day pass is only bought
  when you click Rent. Your XP never goes down."

---

## 5. Badge metrics (new)

The cars counted are resolved dealer cars, with pays on or after `rent.start`. A "paid finish" is a run finish,
race finish or job that paid money or XP > 0 (`car_mark`). Drag duels do not count; their times are app-reported.

| Metric | Exact definition |
|---|---|
| `cars_driven` | number of different dealer ids with at least one paid finish, in any state (own, starter, rented or borrowed) |
| `classes_driven` | number of different classes among those ids. The class comes from the current shop, like the existing `classes` metric. Target "all" = number of shop classes |
| `rent_days` | number of different days (the pass's `day`) with at least one paid finish in the rented car |
| own every class | **the existing `classes` metric, target "all"** ("Full Spectrum", `garage_classes`). No new metric: the duplicate is dropped |

Proposed rows for the 6.2 config (group "Garage"; the integration pass may rescale; Progression 7: "pay modestly"):

| id | name | desc | metric | target | money | xp | hidden |
|---|---|---|---|---|---|---|---|
| drive_cars_10 | Test Bench | Finish a paid route, race or job in 10 different cars | cars_driven | 10 | 1,500 | 15 | |
| drive_cars_25 | Road Tester | Finish a paid route, race or job in 25 different cars | cars_driven | 25 | 4,000 | 30 | yes |
| drive_classes_3 | Class Act | Finish a paid route, race or job in cars of 3 different classes | classes_driven | 3 | 1,000 | 10 | |
| drive_classes_all | Every Class Driven | Finish a paid route, race or job in a car of every class | classes_driven | all | 3,000 | 20 | yes |
| rent_day_1 | Day Pass | Drive a rented car to a paid finish | rent_days | 1 | 250 | 5 | |
| rent_days_7 | Regular Renter | Drive a rented car to a paid finish on 7 different days | rent_days | 7 | 1,500 | 15 | yes |

- The existing `rp_cars_5` "Test Driver" (6.1) stays: never change a metric that already paid.
- Garage badges and the resale loop: set `garage_10` and `garage_15` to €9,000 each and `garage_25` to €19,000.
  That is config only. Apply it only when `config_diff` prints no LESS line: the public board shows `garage_10`
  earned by 0, and the hidden ones are checked with `config_diff`.

---

## 6. Tests and the replay check

Run single files only, at low priority, never the full suite, and never while players are online.

1. **test_rent62_engine.py:**
   - the resolver: exact, accents, alias wins, alias to an unknown id ignored, unknown, no prefix/fuzzy, no
     collision among the 77 names;
   - `car_at`: one piece, the grace edge at ±60 s, two names → unknown, an unresolved name → unknown;
   - `car_state`:
     - own, starter, rented;
     - a pass bought after the pay → borrowed;
     - a drive started 23:58 and finished 00:03 → rented;
     - a used pass after a buy plus sell → borrowed;
     - unknown;
     - off before start;
   - `rent_car`: every refusal of 1.2/3.1; price = class rent and the override; `until` = local midnight; the wallet
     goes down by the price and the row is private;
   - buy with a pass credit after the voucher;
   - `car_use_action`:
     - bounds;
     - `rp_on_nords` False drops a piece, None keeps it;
     - before start → refused;
   - a `car_use` entry changes no person, history, `last` or export;
   - metrics: a paid finish only; unknown not counted; before start not counted; jobs count; drag does not;
   - `ach_defs` keeps the new metrics and resolves "all";
   - every metric in badges61.json and section 5 is in `ACH_METRICS`;
   - **property:** shuffled entries → the same result. Adding any `car_use` entry never lowers any wallet or history
     row, tested with a stub realism of +5 % on `registered`;
   - `config_diff` prints the alias-removal line.
2. **test_rent62_actions.py:**
   - `validate` for `rent_car` and `rp_car_use` (shapes and limits);
   - `validate_user` refuses `rp_car_use`;
   - `describe`;
   - `submit_system` accepts `rp_car_use` for "pk:" only.
3. **test_rent62_site.py:**
   - spans:
     - the same name extends;
     - a new name closes;
     - a gap over 120 s closes;
     - a split at 600 s, contiguous;
     - under 10 s dropped;
     - `mv` counts only v ≥ 5, with gaps capped at 30 s;
   - the UA parse for 6.0, 6.1, 6.2, garbage and none; `min_app`;
   - presence: unknown keeps, another server drops;
   - a no-career pk: pieces dropped, not kept;
   - the flush sends at most 6 per item; ValueError drops, other errors keep;
   - the `me.car` shape and every state from a fake shop and private doc, including the pass expiring at `until`;
   - `_EVO_APP_ME_KEYS` keeps `rent` and `car_stats`; `features.rent`;
   - server.py's `car_key` copy equals the engine's on the 77 dealer names and the known app names;
   - the update note on buy/sell/starter/rent results for UA < 6.2 only;
   - the badge cap is gone.
4. **test_board_010.py:**
   - synthetic 0.10 lines: `Creating Car`, `Car [guid] #N for driver`, garage START + `Destroying Car(N) By ID` +
     a new guid, `By ConnectionID`, `Build release`;
   - runs unchanged, `car` stays "", no new entry types;
   - the optional health counter.
5. **App:**
   - test_evo_drift_career.py: the normalizer passes the new keys with their caps; badges are uncapped;
     `confirm_for` handles `rent_car`, buy with credit and sell; the pill text for each state; the dealer line and
     the Rent button;
   - test_evo_rp_app.py: `on_pos` stores and cleans `me.car`; unknown keys are ignored; the `_cstr` cp1252
     fallback.
6. **6.0 compatibility:** run pre61 evo_drift.py's normalizer and pre61 evo_rp_app `on_pos` on a 6.2 shop doc,
   private block and position answer. No crash, and the new keys are ignored.
7. **ZC-01 (prerequisite):** 0.10 join lines count as joins; a connected driver → True.
8. **Replay check.** Work on a copy in a temp dir, never the live folder. Never print the config's roleplay block.
   - **A:** the 6.2 engine with `rent.enabled` false against the 6.1 engine, on the live journal, ledger and config
     → every export is **byte-identical**.
   - **B:** `rent.enabled` true and `start` = now + 1 day →
     - career_board.json and every private per-driver block are byte-identical;
     - the shop doc differs **only** in `classes[].rent`, `cars[].rent`, `rent_rules`, `car_names` and `texts`;
     - every wallet, XP and history row is identical. These are the "identical wallets before rent.start".
   - **C:** in the copy, set start in the past and append synthetic `rp_car_use` + `rent_car` entries →
     - only those drivers change;
     - no wallet or history row is lower than in B;
     - `config_diff` with an alias removed prints WALLET GOES DOWN.

---

## 7. What old apps show

| | 6.0 app | 6.1 app |
|---|---|---|
| Counts for the bonus | yes, when it posts the car and is signed in with roleplay on (`min_app` "6.0", the same as Progression 6.5) | yes |
| HUD | no car pill (old panels); pay flashes include the realism money | HUD B with no car pill |
| F7 garage text | "AC EVO does not tell our server which car you drive… owning a car changes nothing in the game" (4709-4710), plus 2129-2130, 4305, 4317, 4319 and 5812. Now outdated in the player's favour. The server adds `update_note` to buy, sell and starter results | "cars get linked in 6.2" (D3): true by then. It also gets `update_note` |
| Dealer | Buy and Take it only; no Rent button. Renting works on /evo/me | the same |
| Badges in F7 | at most 40 (normalizer cap). The site shows all | uncapped if 6.1 removed it |
| A day pass bought on the site | the strip flashes the row's text when the export carries it, else "spent on chilleddvs.com" | the same |
| New keys (`rent`, `car_stats`, `car_names`, `texts`, `rent_rules`, `me.car`) | ignored. The normalizer whitelists fields; `on_pos` reads known `me` keys only | ignored |

A 6.0 or 6.1 driver loses nothing. The texts understate a bonus and never hide a charge, because there is none.

---

## 8. Rollout order (6.2, after 6.1)

0. **Before or with 6.1** (not 6.2 code):
   - a. the ZC-01 join fix (3.10). URGENT on the live engine; also in stage before the 6.1 kit;
   - b. 6.1 ships its F7 note "cars get linked in 6.2", plus a 6.1 changelog line. This starts the ≥ 7-day notice;
   - c. site-only text fixes that are true in both 6.1 and 6.2. Patch evo-guide.html and evo-me.html with anchors
     and re-hash right before writing (memory site-files-patch-not-copy):
     - guide 189, 305 and 591-592: "every car is free to drive; from 6.2 a car you own or rent earns a bonus";
     - evo-me.html 895: the same;
   - d. the garage badge money (section 5), only if `config_diff` shows no LESS.
1. **Build 6.2** in the integration pass: sections 3.1-3.8, with Progression 2.0 (the realism bonus reads
   `car_state`), Crews 2.0 and Challenges 2.0. Files are disjoint per the build plan.
2. **Tests** (section 6, single files) and **replay A and B** on a temp copy.
3. **Deploy the code with `rent.enabled` false**, home and box (evo_actions and server on both; engine at home).
   - The relay picks up the new ops on its next scheduled run.
   - Check that a fresh `rp_car_use` item is refused cleanly ("car link is off") and does not crash the relay.
4. **Config:**
   - `rent.enabled` true;
   - `rent.start` = the 6.2 economy start (one timestamp with the realism start; ≥ 24 h ahead; ≥ 7 days after 0.b);
   - the alias for the Mercedes 190E;
   - the section 5 badge rows.

   Run replay B again on this exact config. Announce (4.5), turn on the /evo/me banner, update the guide (4.6).
5. **Release the 6.2 app** (zip and links) before start. Old apps keep working (section 7).
6. **At start:**
   - watch `cars_unknown.json` and add aliases the same day (they apply to earlier pays);
   - watch the relay log for `rp_car_use` refusals;
   - spot-check one driver's `me.car` against what they drive;
   - check that `car_stats` moves after a paid finish.
7. **Later:**
   - physics packs (1.10, D6 spec);
   - the D5 impound and fake plate (police scene);
   - Car of the Week and fleet listing (Progression LATER);
   - optional re-class (9, PR-14) through `config_diff`.

---

## 9. Review findings: what was applied

PR = player review, CR = code review. "Moot" means D1 removed the problem the finding was about.

| # | Finding | Severity | Decision |
|---|---|---|---|
| PR-1 | Rent from pay, never the wallet | must | **Rejected as written:** taking part of each pay automatically is an automatic charge, which D1 forbids. Its goal is met: nothing is ever taken unasked, and a pass is a purchase the driver clicks |
| PR-2 | Stale 6.0 / me / guide texts; serve texts from the site; 6.0 UA note; notice ≥ 7 days | must | **Accepted:** 3.7, 3.8, 4 and `shop.texts`; `update_note` for UA < 6.2; start ≥ 7 days after the 6.1 notice (1.9) |
| PR-3 | No career, no rent; trial keyed on the Steam ID; start a timestamp | must | **Accepted:** passes need a career; pieces of a pk with no career are dropped; start is a timestamp. The trial is moot |
| PR-4 | Test-drive clock | must | **Moot:** there is no test drive |
| PR-5 | Determinism, open sessions, log restarts | must | **Accepted:** only closed pieces count; no `now` in the fold for cars; restarts can only lose evidence, never charge (1.4) |
| PR-6 | Fuzzy resolver; aliases; never rename ids; owning covers all mapped ids | must | **Accepted** (1.5). The 13 provisional ids need no confirming: names map to ids by name or alias |
| PR-7 | Dated "from" for all rental inputs | must | **Accepted where it protects money:** prices are copied into each pass; start is dated. **Not for aliases:** an alias can only add a bonus the driver earned, so applying it backwards is the fair choice; removals show in `config_diff` |
| PR-8 | Debt | must | **Moot:** a pass needs the money; there is no debt |
| PR-9 | Leave at 4:59 | should | Moot |
| PR-10 | Ownership at session start | should | **Accepted in a new form:** judged at each pay; today's pass is taken off a same-day buy |
| PR-11 | Midnight | should | **Accepted:** valid until midnight (D1), plus "a drive started before midnight counts to its finish" |
| PR-12 | Late debits | should | Moot: a pass is checked at purchase and lands after all checked entries |
| PR-13 | Unclaimed starter: Street cars free | should | **Rejected:** it would reward never claiming. Replaced by the pill and page prompt (1.7) |
| PR-14 | Prices / re-class by pace | should | Prices: D1's 1 % (the review's own fallback). Re-class is optional, guarded by `config_diff`, and by pace only: Stradale (pi 20.8) super → race, Exige V6 Cup (13.4) sports → super, Countach, 288 GTO and Purosangue super → sports. M2 CS Racing and ND Cup stay sports (their pi is mid-sports). No new class: it would change "all" targets |
| PR-15 | Garage badge resale | should | **Accepted** (section 5) |
| PR-16 | Car badges need a paid finish; drop the duplicate | should | **Accepted** (section 5) |
| PR-17 | Police | should | Moot: no charges, no police car rule |
| PR-18 | Schotterfrei term text | nice | **Accepted** (4.4) |
| PR-19 | Medal targets from formula records | nice | Not here: borrowed F1 cars are free under D1. Progression and Challenges own the targets |
| PR-20 | Privacy of rental rows | nice | **Accepted:** passes are private; no car state in public rows |
| PR-21 | HUD from the server's verdict | nice | **Accepted:** the pill is drawn only from `me.car`, which the site resolves; the app never resolves names |
| PR-22 | Jobs and crews | nice | **Accepted:** no car rule for jobs; FAQ "crew members cannot share cars yet" |
| PR-23 | Two servers | nice | **Accepted:** pieces only while on a career server (1.3); passes are career-wide |
| CR-1 | Verified fact 1 stale; car from the app; log for boundaries | must | **Accepted** (section 0). It does not contradict the fact as verified, which was for 0.9.x. The pre61 code, three scans and Progression 1.1 all show 0.10 dropped the line. A dormant 0.9 parser is reduced to an optional health counter |
| CR-2 | Only 6.1+ posts; only on rent servers; owner bonus | must | **Accepted, with the default changed:** the version comes from the UA via `rent.min_app`, but the default is "6.0". The gate existed to avoid *charging* players whose app says cars do not matter, and D1 has no charges. Counting 6.0 matches Progression 6.5. Presence: accepted, box soft check plus home check by Steam ID. Owner bonus: that is D1/D2 |
| CR-3 | Decide outside the fold; pass 24 h; ts = apply time | must | **Accepted**, except the 24 h: D1 binds "until local midnight". The start-before-midnight rule handles the evening case |
| CR-4 | Resolver exact/alias, `resolve_car`, map in the shop doc | must | **Accepted**, plus accent folding |
| CR-5 | Trial in the ledger; drop items with no career; `first_ts` | must | Drop: **accepted**. Trial and `first_ts`: moot |
| CR-6 | Whitelist, features, `me.car`, remove caps | must | **Accepted:** `rent` and `car_stats` whitelisted. `car_now` is served as `me.car` (CR export-volatility finding) |
| CR-7 | Cumulative moving time | should | Adapted: pieces carry moving seconds (stats only) |
| CR-8 | Ownership at charge or drive start | should | Adapted: at each pay, plus the pass credit |
| CR-9 | Separate `rent_debt` | should | Moot |
| CR-10 | Old 6.0 texts | should | **Accepted** (3.5, 3.7, 3.8, section 7) |
| CR-11 | Export volatility | should | **Accepted** (2.4) |
| CR-12 | `DEFAULTS["rent"]`; `shop()` carries rent | should | **Accepted** (2.3, 3.1) |
| CR-13 | Badges registered in `ACH_METRICS` | should | **Accepted** (section 5, 3.1) |
| CR-14 | Box-to-home via `SYSTEM_ACTIONS`; clocks bounded | should | **Accepted** (3.2, `car_use_action` bounds) |
| CR-15 | Do not fill `run["car"]` | nice | **Accepted** |
| CR-16 | Journal growth | nice | **Accepted:** no journal entries; at most about 6 ledger entries per driver-hour |
| CR-17 | Price level | nice | Moot (D1 1 %) |

---

## 10. Risks and open points
1. **Spoofing:** a modified app can report any name.
   - The gain is bounded: at most the registered-car % of driving pay, inside the 20 % / €1,000-a-day realism cap.
     The free starter already gives every honest driver that much in one car.
   - Accepted, as Progression 6.5 does. A later physics or variant fingerprint can harden it (1.10).
2. **Unknown app names at start.**
   - Only 4 app names are known (the 3 public ones plus the probe's Supra).
   - Mitigations: the admin list, aliases applied to earlier pays, and `rp_cars` names collected before start.
3. **Box clock against home clock.** Attribution needs them within about 60 s (`grace_s`).
   - Both are NTP-synced. If they drift, pays fall back to standard, never lower.
   - Optional: the relay logs the skew (box item `at` against apply time).
4. **Accent encoding of @3086** ("Huracán") is unverified. Handled by the `_cstr` fallback plus an alias.
5. **Progression 2.0 must expose `bonus_pct`** and switch the registered-car component on together with
   `rent.enabled`. Otherwise `rent_car` refuses, because a pass would buy nothing.
6. If Crews 2.0 journals log sessions (MEASURE 5.D), `car_at` may use them to cut pieces at swaps. Not required.
