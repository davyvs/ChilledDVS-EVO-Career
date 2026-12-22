# Open issues

Pick one, say in a GitHub issue that you're on it, and open a pull request.

1. **Player texts are too long and unclear.** Partly done 20/12 (app 6.2.3/6.2.4): 26 long menu, help and car texts cut to one line. Also done 20/12: the longest engine replies and 15 explanations on `evo-me.html`. Left: the guide page and shorter tooltips. The main complaint from players. Make every line pass the 3-second rule in
   [CONTRIBUTING.md](CONTRIBUTING.md). Where: `evo_menu2.py` (F7 menu), `evo_drift.py` (HUD, pop-ups), `evo_rp_app.py`
   (roleplay prompts), the reply and notice texts in the engine modules, `evo-me.html`.
   Example: "+5 % for the car" should be "+5 % more pay in your own car".

2. **Route names.** The EVO server log only has route ids. Names are learned from map teleports (2 samples needed) and
   matched to the official start and finish villages; some routes stay ambiguous, so they get named by hand in
   `route_names.json`. Wanted: a name from one sample, or the app reading the activity name from the game.

3. ~~**New sponsor deals are off.**~~ Fixed 20/12: the engine reads `requires.any` (rank before a moment, or a scene level), the P2 terms via `week_count`, and keeps a deal's signing-day terms (`test_sponsor_any.py`). Six 6.2 deals use new rules (`requires.any`, and the terms `drive_days`, `models_week`,
   `jobs`, `villages`, `squares_week`). The engine drops some of these deals and ignores those fields, so a deal would be
   open to everyone at the wrong pay. Teach the engine these fields, with tests, before the deals can go on.

4. ~~**The guide hides its police parts.**~~ Fixed 20/12: the export now has `police2 {warning, plates}`; the website passes it on. The guide shows a part once `career.police2` is in `/api/evo-leaderboard`, but
   police2 only goes into the private shop doc (`shop_doc_ext` in `evo_career.py`). Put `{warning, plates}` in the
   public export.

5. ~~**Driving course.**~~ Fixed in app 6.2.1: the app refuses to start the course when it cannot help. It only counts while your licence is under 6 points or suspended. Players don't know that, so
   they drive it for nothing. The app should say so when you start it.

6. **Wanted stars.** (7.0: `evo_stars.py` lets you pay them off at a police station; off until driven in the game.) App 6.2.1 shows "a star fades every 10 min". Still open: paying off stars at a police station. Players think stars never go away. Each star fades 10 minutes after its fine, and a police bust
   clears them. Show that in the app. Idea: pay off your stars at a police station.

7. **Cruise control.** (7.0: `evo_speedrules.py` has a cruise switch; off until driven in the game.) Players want it (SDC Underground on Assetto Corsa 1 has it). EVO has no mod API; needs research,
   for example a virtual controller from the app.

8. **Medal texts.** Routes without medal times showed "133.521 s to go". Fixed in `evo_drift.py` (`medal_wait`,
   `medal_beaten`), not in a released app yet.

9. ~~**The admin routes page returns 503.**~~ Fixed 20/12: `load_routes`/`assign_route`/`unassign_route` + `evo-routes-admin.html`. The site calls `load_routes`, `assign_route` and `unassign_route`, which the
   engine does not have. Build them or remove the page.

10. **6.2 went live without its last review round.** Review crews 2.0 (closed-crew page, prize share, heartbeat),
    challenges 2.0, police 2.0 and progression. Fixed 20/12 (app 6.2.4): the "YOU / YOU" header and the long dealer footer.

11. **Timing board.** Add a car column. The free-roam board sometimes posts a result twice.
    Checked 20/12: the last 200 MB of the server log has no lap logged twice, and `freeroam_board.py` drops repeats
    by signature (time|car|lap). Not reproduced; if you see it again, note the route, driver and time. The car column
    needs the app's car name (EVO 0.10 logs no car model), see `docs/CARS_RENT_SPEC.md`.

12. ~~**Drag pay fails open.**~~ Fixed 20/12: a 404 now pays nothing. `drag_pay()` in `evo-relay.py` pays drag wins by driver name when the website answers 404
    on `/api/drag-verified`. It should pay nothing on a 404.

14. **Review 20/12 of police 2.0 and crews 2.0 money paths.** Fixed: a crew event cancelled by the crew itself
    (organiser left, crew closed) no longer pays out; the crew "top" prize share now works; a plates-off refund can
    no longer be paid twice; a queued versus decline re-checks the "versus" right. Fixed 21/12 too: attend-pay limits get back
    what Challenges did not pay (money paused, weekly mint cap, no career); a fake plate is charged only while
    police2 plates are on; `plate_pairs` / `plate_seen` keep 7 older days like `plate_days`. Nothing left open here. Owner decision 21/12: in a
    "split" versus win the whole pot, winners' own stakes included, is shared by the team (one team pot). Intended.
    Second round (challenges 2.0 player rows + progression): fixed a staked duel that could be accepted after money
    was paused and back on (the maker's stake had gone back, so the maker could win the other stake risking nothing);
    picks can no longer be set to pay money; the realism cap can no longer be set above 20 %. A realism bonus decided
    after the last journal entry of a compute (by the clock-only steps) is now paid in that same compute.

15. **Security review 21/12 of the action queue** (`evo_actions.py`, `evo-relay.py`): no way to act as another
    player or to raise money was found. Fixed: at most 30 refuels a driver a day (tiny refuels could flood the ledger,
    because the queue's 150-a-day roleplay count only sees items still in the trimmed queue file); a 400-digit number
    or `Infinity` gives a 400, not a 500; a corrupt queue item no longer stops a relay round. Fixed in 7.0:
    the queue keeps the submit times of the last day apart from the trimmed items.

13. **The app's relay secret is the same in every download**, so anyone can post fake drift runs (`--simulate`).
    Drift pays no money, but the board can be spammed. Per-player tokens or rate limits would fix it.
    Step 1 done 20/12 (app 6.2.5): every drift run carries `proof = {pk, ts, mac}`. pk is the first half of the
    player's token; mac = HMAC-SHA256(key = the token's second half, msg = "drift|player|score|ts")[:32]. The token
    itself never travels on the drift path (it can spend money). Step 2, still open: in `_post_drift_webhook`
    (website `server.py`) rebuild the second half with `_evo_drag_mac(pk, _evo_token_gen(pk))`, check the mac and a
    fresh ts (10 min), check that pk's driver name is `player`, then accept. Log the verdict first; refuse runs
    without a valid proof once most players run 6.2.5. `test_drift_proof.py` has the reference check.
