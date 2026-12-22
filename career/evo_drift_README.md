# ChilledDVS AC EVO app 6.1 - drift score, DRAG, the HUD bar, the F7 career menu and EVO Roleplay

Runs on the machine where the **game client** runs (your gaming PC), next to AC EVO. AC EVO has no
server-side plugins and no mod support, so everything here comes from the game's own shared-memory
telemetry on your PC plus the chilleddvs.com website:

* **Drift** (1.0): scores your drifts per lap and sends your best runs to the drift board.
* **Drag** (3.0): times standing starts (60 ft, 1/8, 1/4 mile, 0-100, 0-200) and runs 1v1 drag duels
  through the website relay (each PC times its own car from its own green light). 4.0 sends your own
  **drag token** (since 6.0: your sign-in), so duel wins can pay into your EVO Career.
* **EVO Career** (4.0): your EVO Career from chilleddvs.com on screen: rank, wallet, XP, today's contracts, and a
  flash when a payout, a rank-up or a finished contract comes in. Read only. Since 6.1 on the **HUD bar**.
* **EVO Career menu** (5.0): press **F7** while parked for your whole career over the game: contracts and the
  weekly challenge, medals per route, story chapters, garage / dealer / titles / plate, club races, bets,
  sponsors, badges and pay history. Signed in you can also buy, sell, bet and enter races from there (each after
  a confirm box). While driving F7 only shows a small read-only card.
* **5.1 / 5.2** (2026-12-17): Crew screens, My bets, bet offers, keyboard use, Back a driver (see below).
* **6.0** (2026-12-20): **zero config** (no config.json: the relay settings are built in, the driver name comes
  from AC EVO, **Sign in with Steam** in F7 > Settings) and **EVO Roleplay** for everyone (jobs, GPS, fuel,
  speed cameras, licence, police, map driven; F7 > Settings can switch it off).
* **6.1** (2026-12-20): the **HUD bar** (one centred bar instead of three panels), a drag timer that arms only
  when you **stand on the brake (or have a gear in) and hold the revs**, F7 > Settings "HUD position" and
  "Drag timer", a sign-in where you **type the app's code** on the website, a roleplay **outbox** (no job, fuel or
  fine is lost when chilleddvs.com does not answer), one copy of the app at a time (see "6.1" below).

Player download: `ChilledDVS-Drift-v<N>.zip` = `ChilledDVS-Drift.exe` (the relay settings built in) +
`eifel_world.json` + `eifel_cells.json` (the roleplay map) + `READ ME.txt`. **No config.json since 6.0.**
Developers can run `python evo_drift.py` with the same arguments (Python 3, stdlib only; a source run needs a
`config.json` with `relay_url` / `relay_secret`, because only the built exe has them built in).

## Setup (6.0 / 6.1)
1. Unzip anywhere and start `ChilledDVS-Drift.exe`. There is nothing to set up.
2. Run AC EVO in BORDERLESS or WINDOWED mode (the on-screen windows can't show over exclusive fullscreen) and join
   a ChilledDVS EVO server. The app waits for the game and takes your driver name from AC EVO.
3. To get paid (drag duels, jobs, the F7 menu that buys, bets and runs your crew): **F7 > Settings > Sign in with
   Steam**. The app shows a code (`XXXX-XXXX`) in big letters and opens chilleddvs.com/evo/link in your browser:
   sign in with Steam, **type that code** on the page and press "Link this app". The app signs in and restarts
   once. Once per PC and Windows user; Sign out is in the same place (see "Sign in with Steam" below).
4. An old `config.json` next to the exe still works (it can override any key below), but nobody needs it.

## Modes
    ChilledDVS-Drift.exe                 # IN-GAME: drift + drag + HUD bar + F7 menu + roleplay
    ChilledDVS-Drift.exe --probe         # IN-GAME: confirm telemetry connects + values
    ChilledDVS-Drift.exe --simulate      # fake drift run (no game)
    ChilledDVS-Drift.exe --overlay       # the drift HUD for 20 s (no game)
    ChilledDVS-Drift.exe --drag-demo     # the drag windows with made-up data (no game, no network)
    ChilledDVS-Drift.exe --career-demo   # the career on the HUD bar with made-up data, ~40 s (no game, no network)
    ChilledDVS-Drift.exe --career-check  # one GET of your public career card, printed (no game, no window)
    ChilledDVS-Drift.exe --menu-demo     # the F7 menu with made-up data (no game, no network, nothing saved);
                                         # F7 opens/closes, F8 pretends to drive; --signed-out, --seconds N,
                                         # --no-crew (the demo driver is not in a crew: Join / Apply buttons)
    ChilledDVS-Drift.exe --rp-demo       # 6.0: EVO Roleplay on a made-up delivery drive: the roleplay HUD and
                                         # its F7 pages (no game, no network, nothing saved); F8 stops / starts
                                         # the car, --seconds N closes it
    ChilledDVS-Drift.exe --hud-demo      # 6.1: the HUD bar in every state, F7 > Sponsors / Settings and the small
                                         # card beside a stand-in roleplay overlay, ~15 s, closes by itself (no
                                         # config.json read, nothing sent or saved); --part hud|menu|all,
                                         # --scale S, --shots DIR (each state as a PNG, needs Pillow)

## On screen
| window | where | what |
|---|---|---|
| HUD bar (6.1) | centre of the screen, top (default) or bottom: F7 > Settings > HUD position | main pill (drift score with the multiplier while drifting, else the session best; wallet, career place, XP bar), "Next" pill (the next contract or medal; offline / no career / old data), drag pill (lights + text, only while the solo timer is armed, running or shows a result, and in duels), toasts (drag results, challenges, payouts, rank-ups) |
| "ChilledDVS Drag" window | fixed +60+420 (alt-tab or 2nd screen) | drivers with the app on your server, challenge / accept, whether your duels pay |
| career menu (F7) | centred, 1280x720 at 1080p (scaled for 720p .. 4K) | the whole career; takes the keyboard while open; the HUD bar is empty meanwhile |
| small career card (F7 while driving) | right edge, or left (`menu_peek_pos`); never over the roleplay overlay or the HUD bar | rank, wallet, XP, contracts, week, next medal |
| roleplay HUD (6.0) | a corner, top left by default (F7 > Driver > Settings) | minimap, speed limit, next turn, job, fuel, licence, wanted stars |

All overlays are click-through and always on top. The F7 menu is the one window that takes clicks and keys.
The HUD bar moves to the other edge only when the roleplay overlay would reach the place its pills can fill, and
it puts itself back on top twice a second (6.1 round 2: after the F7 menu closed, the window that had the focus
before could cover it). Lifting it never takes the focus from the game.
The old position keys `overlay_pos`, `drag_overlay_pos` and `career_overlay_pos` are still read but do nothing.

## Where the app keeps its files (6.0 / 6.1)
Per Windows user in `%LOCALAPPDATA%\ChilledDVS\EVO-App` (`EVO_APP_HOME` overrides it), so the app works from a
read-only folder (Downloads, Program Files) and two Windows users on one PC keep their own sign-in:

| file | what |
|---|---|
| `signin.json` | the token "Sign in with Steam" stored (6.0); Sign out deletes it |
| `config_token_off.json` | 6.1: fingerprints (sha256, 16 characters, never the token) of config.json tokens this Windows user signed out of |
| `menu_settings.json` | 6.1: what F7 > Settings changes (look, HUD position, drag timer, roleplay on/off). The 6.0 file next to the app is read once when this one does not exist yet; `config.json` is never rewritten |
| `rp_outbox.json` | 6.1: roleplay actions the website has not taken yet (see "Roleplay outbox"); the token fingerprint, never the token |
| `rp_settings.json`, `rp_state.json`, `rp_world_cache.json.gz` | 6.1 round 3: EVO Roleplay's settings, state and downloaded map (see "EVO Roleplay"); 6.0 kept them next to the app, and that copy is read while the new one does not exist yet (it is never changed or deleted) |

**One copy at a time (6.1):** a second start says "ChilledDVS Drift is already running", waits 10 s (or Enter)
and closes; the copy a restart starts (after Sign in / Sign out / roleplay on-off) waits up to 10 s for the old
one to end. Closing the console window saves first (the roleplay state, the outbox), as Ctrl+C always did.
6.1 round 3: logging off or shutting Windows down saves first too. Windows tells a console program that uses
windows of its own (this app: the HUD bar, the menu) about that only through a window, so the app keeps one hidden
window for it (no taskbar button, nothing on screen); it never stops or delays a logoff beyond that save (4 s at
most). Not tried on a real logoff yet.

## Sign in with Steam (6.0, typed code 6.1)
F7 > Settings > **Sign in with Steam** (also on the F7 sign-in page):
1. The app makes a random one-time link code and opens `chilleddvs.com/evo/link#<code>` in your browser. The first
   8 characters of that code, shown as `XXXX-XXXX`, are the **check code**: the app shows it in big letters (F7
   sign-in page and Settings) the whole time it waits.
2. On the page: sign in with Steam, **type the check code** (upper or lower case, the dash may be left out) and
   press "Link this app". Typing it proves the page and the app are the same sign-in: a link someone else sent you
   does not show your app's code. Did not ask for a sign-in? Do not type a code anywhere.
3. The app asks the website every 4 s whether the page was confirmed, signs in, saves the token in `signin.json`
   and restarts once. The sign-in runs out after 10 minutes; the app asks once more after that (a confirm in the
   last seconds still counts), and keeps asking for 60 s after an answer got lost on the way (the website keeps a
   confirmed sign-in about a minute for that). Then: "the sign-in ran out: press Sign in with Steam again".

* **Which token counts (6.1):** the Steam sign-in of this Windows user first; else `drag_token` in `config.json`,
  unless this Windows user signed out of it. (6.0 let an old config.json token win over a new Steam sign-in, so a refused or
  a friend's token could not be replaced from the app.)
* **Sign out** deletes `signin.json`. When the token came from `config.json`, Sign out switches that token off for
  this Windows user (`config_token_off.json` in %LOCALAPPDATA%; another Windows user on the PC still signs in with
  it) and restarts; `config.json` itself is not touched. If a file cannot be written
  the app says so ("Could not sign out: ...") instead of pretending.
* **Refused sign-in:** when chilleddvs.com refuses the token (HTTP 401), Settings and the F7 pages say "the website
  refused this PC's sign-in: F7 > Settings > Sign in with Steam" and offer Sign in with Steam again. 6.1 round 3:
  from then on the menu stops asking the website and the roleplay outbox re-sends nothing (an action you start is
  still tried once; a roleplay action the website refuses that way is held too, never lost): waiting roleplay
  actions say "held: sign in again (F7 > Settings)" and stay in `rp_outbox.json` (dropped after 2 days as always).
  The outbox sends an entry only for the driver it was made for: under the sign-in that made it, or another
  sign-in of the same driver (Sign in with Steam again sends what the refused one held). Another driver signing
  in on the PC never sends them. What you drive after the refusal (a job or the licence course you finish, a
  speed camera, a refill) is held the same way; new jobs are not handed out until you sign in again.

## Drag token (4.0; since 6.0 the sign-in)
The relay secret is the same in every copy of this app, so it cannot prove WHO sends a drag duel. Your token can.
Since 6.0 the app gets it by itself with **Sign in with Steam** (see above). The 4.0 way still works: chilleddvs.com/
evo/me (Steam login) -> "Drift & drag app" -> "Show my drag token" (64 characters) -> `"drag_token"` in a
`config.json` next to the app, restart. A Steam sign-in of this Windows user wins over it (6.1).

* A duel pays into the EVO Career (EUR 150 + 5 XP per win, 5 paid wins per day) only when BOTH drivers' apps
  send their own token and the token fits the driver name (the name of your career).
* The token goes ONLY with drag requests to `drag_url` and (5.0) in the `X-EVO-Token` header of the F7 menu's
  and roleplay's POSTs to chilleddvs.com (see "Privacy" below). It is never sent with a drift run, never with the
  career card GET, never in a URL, never printed, and never written into the roleplay outbox (6.1).
* Keep it to yourself: with it, anyone can race drag duels under your name and spend your career money from the
  F7 menu. Once your name was used with its token, the website refuses that name without it, so nobody else can
  cancel or report your duels.
* A leaked token: chilleddvs.com/evo/me -> "Make a new token" (POST /api/evo-token/reset, R23): the old one stops
  at once; then Sign in with Steam again in the app. (Before R23 there was no per-driver reset, checked
  2026-12-16.)
* Each relay answer says what the website made of your token; the console says it once per session and the
  "ChilledDVS Drag" window shows it under your name:

| console / window | meaning | fix |
|---|---|---|
| `drag token OK` | your token is fine; wins pay when your opponent's app sends a token too | - |
| `drag duels are NOT paid: the app is not signed in` | duels run but are NOT paid | F7 > Settings > Sign in with Steam |
| `... the website did not take this app's sign-in` | not a token from chilleddvs.com (old, reset, cut off) | Sign in with Steam again |
| `... signed in to another career than "<name>"` | the token belongs to another career, or you have no career yet | sign in with the Steam account you play with; no career yet: finish a route on Nords first |
| `the website refused this driver name: ...` | the name was used with its token; requests without it are refused (no drag at all) | Sign in with Steam. 6.1: a 6.0 website's "put your drag_token ... in config.json" shows as "this name is protected: sign in with Steam in the app (F7 > Settings)" |
| `the drift relay refused this app: update the app` | 6.1: the relay key built into this copy was refused (HTTP 401) | download the app again |

With an older website that does not check tokens nothing is said, and duels pay as before.

## Drag timer (3.0; arming rule 6.1)
* **Duels** arm as before: both cars stand still, the tree counts down, each PC times its own car from its green.
* **Solo runs** arm by themselves (F7 > Settings > **Drag timer**: auto, the default, or off; it applies at once).
  6.1 rule (round 2, from the 19/12 EVO probe, where every brisk pull-away free-revs to ~7,900 rpm in neutral
  before 1st engages):
  1. The car stands (< 1 km/h) and the engine runs: rpm under 600 counts as no engine speed (EVO reports 1-37 rpm
     with the engine off and 115-590 while it cranks).
  2. The idle is learned only from settled samples: rpm under 3,000 that stayed within 5 % for 0.3 s (so a
     falling or climbing rpm, a crank or a limiter is never "idle"). Unknown idle = 1,000 for the disarm rule.
  3. The hold counts only while the revs are at or above max(3,000, 2.5 x idle) AND you stand on the brake
     (brake @8 >= 0.2) or have a forward gear in (gear @16 >= 2; 0 = R, 1 = N). **Free-revving in neutral with
     the brake off never arms**, so pulling away at a junction is not timed. How long (6.1 round 3, D8c):
     **0.5 s on the brake** (in neutral or in gear); **1.0 s in gear with the brake off** (a clutch launch, or the
     brake let go during the hold). On the 19/12 probe a slow clutch had 0.3 s of 1st-gear revs under 1 km/h
     before the car rolled (the longest such moment in the whole probe: 0.4 s), so round 2's 0.5 s left too little
     margin before a pull-away would be timed as a launch. Replayed through the round-3 rule, the whole probe arms
     once: the brake-held launch at 183.73 s, timed from 186.14 s.
  4. Armed: the lights show "armed · launch when you want"; the run starts when the car moves and is timed from
     the first movement. Disarm: rolling away without the revs, 30 s armed (the revs must drop before it re-arms),
     or revs under 1.5 x idle for 2 s.
  The physics page offsets: brake @8 (float 0..1: 1.00 stopping, 0.68 held + revved, 0.00 driving on the probe),
  gear @16 (int), rpm @20 (int), speed @28. Not checked in game yet: cars with no engine rpm at a standstill (EVs)
  never arm; an engine idling above 3,000 rpm with the brake held would arm.

## EVO Career on screen (4.0; on the HUD bar since 6.1)
The EVO Career is computed by chilleddvs.com from the EVO server log (route finishes, races, drag duel wins);
spending happens on chilleddvs.com/evo/me or in F7. The app only SHOWS it. 4.0-6.0 drew a strip of its own;
since 6.1 the same data sits on the HUD bar: the main pill has the wallet, the career place (`P2/9`) and an XP
bar; the "Next" pill has the next contract (`Next · Beat 2:31.400 on Sprint #1111 · 0/1`), the closest medal once
the contracts are done, or `Done · Contracts 3/3 · new in 6 h 54 m`. The 4.0 strip looked like this:

    WEEKEND DRIVER · €5,150 · P2 of 9          rank · wallet · place on the career board
    [=======   ] 160/300 XP → Local            XP towards the next rank
    Contracts 1/3 · Beat 2:31.400 on Sprint #1111

Flashes (toasts on the HUD bar since 6.1, also printed in the console window):
* `+€650  +20 XP  finish + new route` (green, 8 s) when money or XP came in;
* `RANK UP → Local` (gold, 10 s, on the top line, so it can show together with the payout);
* `CONTRACT DONE: <contract>  +€250` (gold, 8 s);
* `-€5,000  bought a BMW M2 Coupe` / `spent on chilleddvs.com` (grey, 5 s) after a purchase on the website.

Other line-3 texts (6.1: the Next pill, e.g. `Offline · chilleddvs.com did not answer · last 4 m ago`): `Contracts 3/3 done · new in 6 h 54 m`, `Routes 4/17 · drag wins 1` (no contracts),
`offline: website unreachable · last 4 m ago` (orange, from the 2nd failed poll in a row; the last values stay,
dimmed), `career not on the website yet` (the website does not serve the card yet: HTTP 404),
`career data 12 m old` (the website's data stopped updating), and when the website has no career for your name:
`No career yet: finish a route on Nords` / `2 drivers use this name: pick a unique one` /
`Default name: set your own in config.json` (your name is then on the top line).
If the website finds you only by a looser spelling, the console says once which exact name to put in
`driver_name` (drag duel pay only matches the exact name).

How it works:
* A background thread GETs `<career_url>?name=<driver_name>&server=<career_server>` (public data only, about
  1.3 KB). **No secret, no cookie, nothing else is sent**; neither the relay secret nor your drag token is
  ever used for the career.
  The app sends nothing to the career, so it cannot change your wallet.
* One GET 2 s after start (shows your wallet even before you join), then every 60 s (`career_poll_s`, ±8 %)
  only while you are on a ChilledDVS EVO server: with drag on, the drag relay's "who is online" decides; with
  drag off, the game counts as live while its telemetry packet counter moves. Joining a server fetches at once.
* The website may ask for slower polls (`next_poll_s`, e.g. 300 s for an unknown name). Failures back off
  60 / 120 / 240 / 480 / 600 s. HTTP 400 (empty or too long name, unknown `career_server`) stops the polls
  until you fix config.json and restart.
* A payout shows about 1-2 minutes after the finish (worst case ~3.5 min): server log -> board (1 min) ->
  push to the website (1 min) -> card cache (30 s) -> this app (1 min).
* The game loop only reads a snapshot (a few microseconds); the strip is redrawn at most 4x a second and
  only when something changed. If anything in the career part fails, drift and drag keep running.
* Turn it off: `"career": false` in a config.json (no thread, no polls, no career on the bar).
  `"career_overlay": false` keeps the console lines only.

## EVO Career menu (5.0, F7)
F7 (`menu_key`) opens the menu over the game while you are parked (5 km/h or less); F7 again or the X closes
it, Esc goes back one screen (Home, then closed). Click the dimmed game around it to close it too.

    rail: DRIVE (contracts & weekly, medals, races/bets/sponsors, crew*, jobs**, GPS**) · VEHICLES (my garage,
          dealer, titles & plate) · STORY (chapters, badges, pay history) · DRIVER** (fuel, licence, map driven,
          roleplay settings) · POLICE** (duty & wanted) · MORE (settings, how it works, my page on chilleddvs.com)
    Home: name, rank, title, plate, wallet, XP, career-board place, routes, four picture tiles, "next up"
    * Crew shows only when the website sends features.crews.enabled = true; otherwise the menu is as before
    ** only while roleplay is on (6.0; 6.1 has no "Roleplay" section of its own any more)

* **While driving** (above 5 km/h) F7 never opens the full menu: it shows a small read-only card (rank,
  wallet, XP, today's contracts, this week, the nearest medal); F7 hides it. An open menu closes to that card
  after 1 s above 5 km/h, so it is never in the way when you set off.
* **Signed out** (no sign-in, no `drag_token`): the menu shows your public career card, read only. Garage, bets,
  club races, chapters and pay history need a sign-in; those pages say how (F7 > Settings > Sign in with Steam).
* **Signed in** (Sign in with Steam, or a `drag_token`): the menu POSTs `/api/evo-app/me` for your own career (refreshed every 15 s
  while the menu or the card is on screen, 60 s when the website's data is old, every 5 s while an action
  waits; while closed only the 5.1 bet-offer check below). Buy / sell
  cars, buy / show titles, a new plate, offer / accept / decline / cancel bets, enter / leave club races, sign
  / end sponsor deals: each button opens a confirm box with the price and your wallet after; only "OK" (or
  Enter) sends it to `/api/evo-app/action`. The website checks it exactly like the /evo/me page and the career
  server at home applies it within about a minute; the menu shows "waiting", then the result. Contracts,
  weekly challenges, medals and chapters pay by themselves from the server log: there is nothing to click.
* **Crew** (Drive > Crew, only when the website switches crews on). Three tabs. *My crew*: name, [TAG], leader,
  who can join (open / invite only / entry test) in words, the requirements with their benchmark (time
  requirements move with the slowest member), the members (leader and you marked, XP) and Leave crew. Its confirm
  box says what happens: a leader who leaves hands the lead to the member who joined first; the last member out
  closes the crew. *Invites & application*: your application with progress per requirement (Withdraw), and the
  invites to you (Join). *Find a crew*: every other crew with its size, mode and your progress on its entry test;
  the button follows the website's verdict: Join (open, invited or you pass), Apply (you do not pass yet: you
  join by yourself the moment a run makes you pass), none for invite-only or full crews. In a crew, the finder
  and invites say "leave your crew first". Since 5.2 founding a crew and the leader's tools (rules, invites,
  removing members) are in the app too (see "5.2"). The same `crew_*` actions and checks as the website; results
  come back as the usual toast and in Pay history.
* **Website switches.** In-app actions only work once the website turns them on (`EVO_APP_ACTIONS`); until then
  the buttons are grey with "buying in the app is not switched on yet: use chilleddvs.com/evo/me". If the website
  does not take app sign-ins at all (`EVO_APP_ME` off: HTTP 404/403) the menu falls back to the public card
  and says so; 503 / offline / 429 are retried later; HTTP 401 (sign-in refused) stops until you sign in again
  (6.1: "the website refused this PC's sign-in: F7 > Settings > Sign in with Steam").
* **Look.** EVO amber by default, Racing red in Settings; size auto / small / large; dimmed game on/off; card
  left or right; 6.1: HUD position (top / bottom) and Drag timer (auto / off). Settings are saved in
  `menu_settings.json` (6.1: in the app's folder under %LOCALAPPDATA%, see above; 5.0-6.0 next to the app);
  `config.json` is never rewritten. A setting that cannot be saved says so in a toast.
* **Never in the way of the scorer.** Every request runs on the menu's own thread; the game loop only reads a
  snapshot and the menu redraws at most 4x a second. If anything in the menu fails, drift, drag and the strip
  keep running (the console says `[menu] error` at most every 10 s). `"menu": false` turns it off completely.
* **The key.** F7 is registered with Windows (`RegisterHotKey`) so it works while EVO has the keyboard; while
  the app runs no other program gets F7. If another program already owns it, the app reads the key itself
  instead. Choose another key with `"menu_key": "F6"` (F1 .. F12). Drag duels keep F9 / F10.

### 6.1 (2026-12-20)
* **HUD bar** (design B): one click-through bar in the centre half of the screen, 150 px tall at 1080p, at the top
  or the bottom (F7 > Settings > HUD position), with the main, Next, drag and toast pills (see "On screen").
  It replaces the drift HUD, the drag overlay and the career strip; the angle in degrees is no longer shown.
  Empty while the F7 menu is open. `--hud-demo` shows every state.
* **Drag timer** arms only on a deliberate launch at a standstill: revs held 0.5 s on the brake, or 1.0 s with a
  gear in and the brake off (round 3, D8c; see "Drag timer"); F7 > Settings > Drag timer auto / off.
* **Sign in with Steam** with a typed check code; a Steam sign-in wins over an old config.json token; Sign out
  switches a config.json token off for this Windows user; refused sign-ins point at Sign in with Steam (see above).
* **Roleplay outbox.** A roleplay action (`rp_*`: job done, refuel, fine, course...) that gets no answer (network
  error, timeout, HTTP 429, HTTP 5xx, or "wait for your last roleplay actions to finish") is not "failed": it stays
  "waiting" in Pay history and the app sends it again with the same id (5 s, then doubling up to 5 minutes; after
  a 429 it waits at least 60 s). While the website's queue still holds that action it answers a repeated id with
  the first answer, so these re-sends do not pay twice. Entries the website has not taken yet are kept in
  `rp_outbox.json` and sent again after a restart (with the same id; at most 100, dropped after 2 days, only for
  the driver they were made for, another sign-in of that driver included). One it already took ("waiting for the career server") is not written there and
  never sent again after a restart (its result shows in Pay history), because by then the queue may have dropped
  its id and would apply it a second time. A definite no from the website (another 4xx, with its words) ends as
  "failed" as before. Other actions (buy, bet...) are unchanged: never re-sent. Pay history keeps your last 10 of
  those plus every roleplay action still waiting (round 3: 10 waiting roleplay actions no longer push a new
  purchase out of the list before its answer shows).
* **Your name from AC EVO** is read as UTF-8 first; a cut-off or non-UTF-8 name is read with the Windows code page
  and the console says once how it was read ("If it looks wrong, tell us on Discord").
* **One copy at a time**, settings and sign-in in %LOCALAPPDATA%, closing the window saves first (see "Where the
  app keeps its files"). A restart that cannot start the new copy says so and keeps the window open 10 s.
* **Garage**: "Your garage is your collection for now. From 6.2 the server links the car you drive (own, rent or
  borrowed)."
* **Badges** (round 3): the app reads up to 400 badges from the website (6.0 cut the list at 40; 6.1 has 110) and
  the Badges page shows them 25 a page.

### 5.2 (2026-12-17)
* **Back a driver** (Drive > Races, bets & sponsors, tab "Back a driver", shown while the website has backing on or
  you have backs of your own). Left: the money on each driver right now (total, backers, until when; never who),
  "you too" where you backed them, My backs (open / missed race / won / lost / stake back, with the reason) and the
  last pools. Right: driver picker, stake -/+ 500 between the minimum and min(maximum, your wallet), and the Back
  button, which says why when it is grey (signed out, switched off, money, 3 open, 10 a day, yourself, already
  backed). The confirm box starts with "There is no cancel." The website and the career decide, as for any action:
  `back {to, stake}`. Reads `features.backs.enabled`, `private.backs` and `private.shop.backs`.
* **Crews in the game.** Not in a crew: "Found a crew" opens a confirm box with a name box and a tag box (typing is
  filtered to the career's rules; Tab moves between them; a hint says what is wrong). The leader gets a
  "Leader tools" tab: who can join (open / invite only / entry test), all or any, up to the career's number of
  requirements (a time on a route somebody has a time on, or a total), Save / Undo; Invite a driver (only drivers
  not in the crew, not invited, not you) with the open invites and applicants listed. My crew has a red Remove on
  every member but the leader and you. Actions: `crew_create {name, tag}`, `crew_rules {mode, gate, reqs}`,
  `crew_invite {to}`, `crew_kick {to}`.
* **Demo.** `--menu-demo` now shows the demo driver leading his crew and a full backs screen; `--crew-member` shows
  a plain member, `--no-crew` no crew (with "Found a crew").

### 5.1 (2026-12-17)
* **Bets you accepted** stay under My bets as "accepted: open a new race lobby together", with the time the race
  window ends (the career engine calls them "active"; 5.0 looked for "accepted" and hid every one).
* **Bet offers for you** last 30 minutes. A new one is said once: on the console, on the career strip (line 3,
  20 s: `BET OFFER: <name> <stake> · F7 by <time>`), as a toast when the menu is open, and on the small card while
  it lasts. For that the app checks `/api/evo-app/me` every 2 minutes while the menu is closed, only when signed in
  and on a ChilledDVS EVO server. `"menu_offer_alerts": false` turns the check and the alerts off.
* **The lobby catch.** Only a race whose lobby opened AFTER the bet was accepted counts (the same for a club
  entry). The confirm boxes, the bet form and How it works say so.
* **Keyboard.** Tab / Shift+Tab / Up / Down move a focus ring over everything you can click, Enter or Space
  presses it, Enter with nothing focused confirms an open confirm box, Left / Right turn pages (on the chapters
  page: the previous / next chapter; elsewhere they move like Tab), Esc goes back. A confirm box keeps the focus
  inside it (Cancel first) and gives the old one back when it closes.
* **Drag token guard.** The token goes to `drag_url` only over https (or http to 127.0.0.1 / localhost), never
  to a URL with a query; otherwise it is left out and the console says why.

### Privacy (5.0)
* The drag token goes only to chilleddvs.com (the `menu_url` / `menu_action_url`, https only; a test server on
  127.0.0.1 / localhost may use http), in the `X-EVO-Token` header of a POST: never in a URL or query string
  (the website refuses a query string on these routes and blanks it in its log), never in a request body,
  never printed, never in an error text.
* Each request carries only that header plus a User-Agent; an action carries the action, its parameters and a
  random 16-character id (so a retried request is never applied twice). No Steam ID, no relay secret.
* The website answers with your own career only: wallet, garage, history, bets, contracts, badges, plus the
  public driver names you can bet against.

## config.json keys (all optional since 6.0)
Only for overrides: the exe has `relay_url` / `relay_secret` built in, the name comes from AC EVO and F7 > Settings
saves the look. A key in a config.json next to the app wins over the built-in value.

| key | default | |
|---|---|---|
| `relay_url` / `relay_secret` | built in | the website relay (drift runs, drag duels) |
| `driver_name` | from AC EVO | your EVO name, exactly (6.0: taken from the game when empty or "YourName") |
| `invert_angle` | false | flip the drift angle sign if --probe shows it inverted |
| `per_lap` | true | drift score banks at the start/finish line (needs the graphics page) |
| `overlay`, `overlay_pos`, `overlay_clickthrough` | true, "+40+40", true | drift score on the HUD bar (6.1: `overlay_pos` unused) |
| `drag`, `drag_overlay`, `drag_window` | true | drag timing, its pill on the HUD bar, the duel window |
| `drag_overlay_pos` | "+40+175" | 6.1: unused |
| `drag_timer` | "auto" | 6.1: auto = the solo timer arms on brake (or gear) + revs at a standstill; off (F7 > Settings) |
| `hud_pos` | "top" | 6.1: the HUD bar at the top or bottom centre (F7 > Settings) |
| `drag_accept_key`, `drag_decline_key` | "F9", "F10" | answer a challenge in the game |
| `drag_distance` | 402 | your challenges: 402 = 1/4 mile, 201 = 1/8 mile |
| `drag_url` | relay_url base + /webhook/drag | |
| `drag_token` | "" | your own drag token from chilleddvs.com/evo/me (4.0); since 6.0 Sign in with Steam does it, and (6.1) a Steam sign-in on the PC wins. Keep it private |
| `career` | true | the EVO Career on screen on/off (4.0) |
| `career_url` | relay_url base + /api/evo-career-card | point it at a test server to try the strip |
| `career_server` | "nords" | which EVO server's career (nords, suzuka, spa) |
| `career_overlay`, `career_overlay_pos` | true, "+40+290" | the career on the HUD bar (false = console only; 6.1: `career_overlay_pos` unused) |
| `career_poll_s` | 60 | seconds between polls, 30..600 |
| `menu` | true | the F7 career menu on/off (5.0); false = no hotkey, no window, no requests |
| `menu_key` | "F7" | F1 .. F12 |
| `menu_accent`, `menu_size`, `menu_dim`, `menu_peek_pos` | "amber", "auto", true, "right" | the look (also in the menu's Settings, saved in menu_settings.json) |
| `menu_url`, `menu_action_url`, `menu_web_url` | relay_url base + /api/evo-app/me, /api/evo-app/action, /evo/me | https only (the token is not sent otherwise) |
| `menu_offer_alerts` | true | 5.1: signed in and on a server, check for bet offers every 2 min while the menu is closed and announce new ones |
| `roleplay_off` | false | 6.0: EVO Roleplay is on for everyone; `true` (or F7 > Settings > Turn roleplay off) switches it off. The old `"roleplay": false` is ignored |
| `rp_overlay`, `rp_overlay_pos`, `rp_overlay_size` | true, "" (top right), "normal" | the roleplay HUD; "+X+Y" from the top-left corner; small / normal / large |
| `rp_minimap` | "north" | north (north up) or heading (your direction up) |
| `rp_voice` | false | spoken instructions, camera warnings and job news (Windows voice, offline) |
| `rp_vol_gps`, `rp_vol_app`, `rp_voice_gps`, `rp_voice_app` | 100, 100, "", "" | volume (0 / 40 / 70 / 100) and Windows voice of the GPS and of the rest of the app (F7 > Driver > Settings > Voice control) |
| `rp_vc_on`, `rp_vc_key`, `rp_vc_lang` | false, "k:119" (F8), "auto" | voice control: on / off, the button you hold to talk (a key or a wheel button, picked in F7), the language of the phrases (auto = the app's, en, es) |
| `rp_show_on_map` | false | show your name and car on the website's live map (chilleddvs.com/evo/map) |
| `rp_world_file` | "" | "" = `eifel_world.json` next to the app |
| `rp_world_url`, `rp_pos_url`, `rp_police_url` | relay_url base + /evo/world.json, /api/evo-app/pos, /api/evo-app/police | https only (the token is not sent otherwise) |

## EVO Roleplay (6.0, on for everyone)
Driving jobs, a GPS, speed cameras, a fuel tank, a driving licence, police duty and "% of the map driven" on the
Eifel free roam, paid in your EVO Career. On for everyone since the public 6.0 (20/12); F7 > Settings > Turn
roleplay off (saved in menu_settings.json, the app restarts) or `"roleplay_off": true` switches it off, and then
the app never loads the roleplay part.

* **Jobs** (F7 > Drive > Jobs): today's deliveries, taxi fares (day 06:00-20:00 or night, Brussels time) and
  convoys. Accept one, drive to the pickup, stop there (walking pace, about 3 s), then every drop the same way.
  The clock runs from the pickup; taxi passengers rate your driving (hard braking, fast corners, speeding).
  A card under the HUD shows who rides with you and what they say, and why you got your stars and tip. On a
  delivery it shows the load, which slides when you brake or turn hard (it does not change the pay). After a job
  the next one nearby is offered: Ctrl+F11 takes it (`rp_next_key`), and jobs in a row pay up to 25 % more.
  F7 > Driver > Settings > Passengers and load (`rp_passengers`) switches all of this off.
  Convoys pay a bonus when 2 or 3 drivers finish the same convoy job with the same 4-character convoy code.
* **GPS**: search a village, a fuel station or a kind of place (bakery, hotel...), or follow your job. The HUD
  shows the next turn and the distance; with `rp_voice` on a Windows voice says it.
* **Speed cameras**: the HUD warns 300 m ahead and shows the speed limit of the road. A flash costs money and
  licence points; far too fast makes you wanted (stars) and the police can pull you over.
* **Fuel**: the game's own tank. Refuel at a petrol station in the game: the app sees the fuel go up and your
  career is charged per litre (short of money = debt). Changing car is never charged. Running dry is the game's
  empty tank: a job then fails by its time limit. F7 > Driver > Fuel shows the tank, the nearest station and
  your last refuels.
* **Licence**: 12 points. At 0 your licence is suspended (no jobs, no police duty) until you pass the driving
  course (F7 > Driver > Licence > Start the course).
* **Police**: with enough career XP and a clean record, go on duty; wanted drivers near you show on your map.
  Stop behind one until they stand still, then Bust (the website checks it all again).
* **Map driven**: every 50 m square of public road you drive counts once; titles at 10 / 25 / 50 / 75 / 90 %.
* **Money**: jobs, fines, refuels and the course go through the F7 menu's action path (your sign-in, the same
  "waiting / done" toasts as buying a car). The career on chilleddvs.com
  decides every amount and can refuse; the numbers in the app are estimates. Not signed in, or while the
  website's roleplay is off, everything works as **practice**: nothing is sent or paid. 6.1: a roleplay action
  that gets no answer waits in the outbox and is sent again (see "6.1"), so a short outage loses nothing.
* **Map data**: `eifel_world.json` (+ `eifel_cells.json`) next to the app; without them the app downloads the
  website's `/evo/world.json` once and keeps `rp_world_cache.json.gz` (6.1 round 3: in the app's folder under
  %LOCALAPPDATA%, see "Where the app keeps its files"). Map data © OpenStreetMap contributors
  (ODbL). The file has roads, villages, kinds of places and fuel stations, no business names.
* **Files it writes** (6.1 round 3: in the app's folder under %LOCALAPPDATA%; 6.0: next to the app, still read
  while the new file is missing): `rp_settings.json` (what F7 > Driver > Settings changes; config.json is
  never rewritten) and `rp_state.json` (your last refuels, the map squares you drove, today's done jobs, the convoy code,
  the last day's fines).

| window | where | what |
|---|---|---|
| roleplay HUD | a corner, top left by default (`rp_hud_corner`; 6.1: pick the corner or drag it in F7 > Driver > Settings, `rp_hud_pos`; 6.0's `rp_overlay_pos` is no longer read) | minimap (route, fuel stations, cameras, other drivers), speed limit, speed, next turn, the job, fuel, licence, wanted stars |

### Privacy (6.0)
* With your drag token, your position goes to chilleddvs.com (`rp_pos_url`, https, the token in the `X-EVO-Token`
  header like the menu) every 2 s while you drive and every 10 s while parked, only while the game is live
  (without a token nothing is sent: practice). It carries the
  position, speed, car name, fuel %, duty / wanted, your job's kind / next stop and new map squares. No Steam ID.
* Other players see you (the website's live map and their roleplay minimap) only with `"rp_show_on_map": true`
  (off by default). One exception: while you are wanted, police officers on duty see you on their minimap.
* The voice is Windows' own (System.Speech, offline) in one hidden PowerShell process; nothing is started while
  `rp_voice` and voice control are off, and the text never leaves your PC.
* Voice control (off by default) uses Windows' own offline speech recognition in a second hidden PowerShell process.
  The microphone is open only while you hold the talk button, and only while the game runs or the F7 menu is open.
  It knows a fixed list of phrases (English or Spanish). No sound and no words are saved, printed or sent. It needs
  Windows' speech recognition for that language; without it the F7 page says how to add it.

## First day, help, report (21/12/2026)

* `evo_appstart.py`: a new driver (no career yet, or `private.first_day` from the engine) gets a guided taxi, delivery
  and refuel on a card at the roleplay overlay and on F7 (page `firstday`). Skippable, goes on after a restart. Without
  sign-in there is no first day: the app cannot know whether that driver has a career.
* Reward: `career_config.json` `"first_day": {"enabled": true, "from": "YYYY-MM-DD", "reward": 300, "days": 14}`
  (`evo_firstday.py`, default off). Only drivers whose first career entry is on or after `from`; once. `from`, `reward`
  and `days` never change after going live.
* F7 > More > Help: what is wrong and what to do, the "Something is wrong" button and what is new. `NEWS` in
  `evo_appstart.py`: a release adds its own row on top.
* The button writes `reports\EVO-app-report-*.zip` in the app's folder (`evo_report.py`; the last 5 are kept): app.log,
  app_prev.log, settings, what the app sees. Sign-in, keys, Steam IDs, IP and mail addresses, Windows names and the
  driver names the app knows are taken out. Nothing is uploaded. `--report` makes it without the game.
* `app.log` (new): what the console shows, at most 400 KB for this start and 400 KB for the one before.

## Testing without the game
    python test_evo_drift_career.py      # career + drag token + F7 menu: HTTP mocked, fake clock, fake HUD; the menu
                                         # screens are drawn into a hidden Tk window (no network, nothing on screen)
    python test_evo_hud61.py             # 6.1: HUD bar, drag arming, small card, settings (hidden Tk windows)
    python test_evo_fix61_app.py         # 6.1 rounds 2-3: drag arming on a cut of the real 19/12 EVO probe (194
                                         # samples; r3: 1.0 s in gear, a slow clutch), sign-in precedence / sign
                                         # out, one copy at a time, the name decode, the roleplay outbox (r3: held
                                         # on a 401, the Pay-history trim), the typed-code sign-in, files in
                                         # APP_HOME, the hidden logoff window (r3: in a child Python, ~1 s)
    python evo_drift.py --hud-demo       # look at the HUD bar (Tk, no network, nothing read or saved)
    python evo_drift.py --career-demo    # look at the career on the bar (Tk, no network)
    python evo_drift.py --menu-demo      # look at the F7 menu (Tk, no network, nothing saved)
    python test_evo_rp_app.py            # 6.0 roleplay: telemetry, position feed, actions, jobs, fuel, voice, the
                                         # Roleplay pages and the HUD in hidden windows, run_live with it off / broken
    python test_evo_voice.py             # the spoken queue, the talk button, the phrases, the Voice page; two hidden
                                         # PowerShell children (no sound, no microphone)
    python evo_drift.py --rp-demo        # look at the roleplay HUD + its F7 pages (Tk, no network, nothing saved)
    python scratch\app-v5\shoot.py 1080 # every menu screen as a PNG (1080 or 720), windows close by themselves
    python scratch\crews-app\shoot_crew.py 1080   # the Crew screens, crews off and the crew confirm boxes as PNGs
    python evo_drift.py --career-check   # one real GET; set career_url to a test server first, e.g.
                                         # http://127.0.0.1:8098/api/evo-career-card (sandbox_harness.py)
Drag: `tmp\evo-drag-20261214\test_drag_client.py` (local relay) and `--drag-demo`. Drag token end to end (two
apps with tokens, one without, one forging a protected name, against the website's `_DragAuthHub` on 127.0.0.1):
`tmp\evo-career-20261216\stage\scratch\app-token\e2e_drag_token.py`.

## First time in-game: run --probe
It prints live speed / heading / velocity / drift angle. Drive and check:
- speed/heading change as expected
- "drift" angle is ~0 going straight, rises when you slide
If the angle looks inverted, set "invert_angle": true in config.json.
If "No Evo shared memory found", Evo uses a different memory-map name - tell the owner's
assistant and we'll find the right one.

## Tuning (top of evo_drift.py)
  MIN_ANGLE / MIN_SPEED  - what counts as a scoring drift
  BASE / MULT_RATE / CAP - point magnitude + combo growth
  SPIN_ANGLE / DROP_GRACE- when a run ends (spin / straighten)
  CAREER_*               - career poll timing, backoff, line length (the website's numbers are not here)

## READ ME.txt for the v4 / v5 zip (proposed addition, after the DRAG part)
    DRAG TOKEN (new in 4.0) - needed to get PAID for drag duels
     - Log in with Steam on chilleddvs.com/evo/me, find "Drift & drag app" and
       click "Show my drag token". Copy it.
     - Open config.json and paste it between the quotes of "drag_token", e.g.
         "drag_token": "<your 64 characters>",
       Save and restart the app.
     - A duel win pays into your EVO Career only when BOTH drivers' apps send
       their own drag token. Without one you can still race, just not for money.
     - The console says once if your duels are NOT paid and why (no token, token
       not valid, token for another name). The Drag window shows it under your name.
     - KEEP YOUR TOKEN PRIVATE: do not post it, do not share your config.json.
       With it, anyone can race drag duels under your name. It is only sent to
       the chilleddvs.com drag relay, never anywhere else.
     - "this driver name is protected": that name was used with its token, so the
       website wants the token. Put your own drag_token in config.json.

    EVO CAREER MENU (new in 5.0) - press F7
     - Parked (5 km/h or less): F7 opens your whole EVO Career over the game. Esc goes
       back, F7 closes it. Driving: F7 shows a small card only (F7 hides it).
     - Without a drag token you see your public career. With your drag_token in
       config.json (see DRAG TOKEN above) you also see your garage, bets, club races and
       chapters, and can buy, sell, bet and enter races from the menu: every purchase
       asks first, the website checks it, and it is done within about a minute.
     - Your token only goes to chilleddvs.com, hidden in the request, never in a link.
       Anyone with your token can spend your career money: keep config.json private.
       If yours leaks: chilleddvs.com/evo/me -> Drift & drag app -> Make a new token
       (the old one stops at once). No such button on your page yet? Tell ChilledDvs on Discord.
     - F7 belongs to the app while it runs. Another key: "menu_key": "F6" in config.json.
       No menu at all: "menu": false.
     - 5.1: works from the keyboard too: Tab or the arrow keys move, Enter picks, Esc
       goes back. A bet offer for you shows on the strip; answer it in F7 (30 minutes).
       A bet race counts only if you open the race lobby AFTER the bet was accepted.
     - Try it without the game: ChilledDVS-Drift.exe --menu-demo

    EVO CAREER (new in 4.0)
     - The small strip under the drag lights shows your EVO Career from chilleddvs.com:
       rank, money, XP to the next rank and today's contracts. Money and XP come from
       driving on our EVO servers (route finishes, races, drag duel wins); spend it on
       chilleddvs.com/evo/me (log in with Steam).
     - Payouts flash on the strip about 1-2 minutes after you finish (the website reads
       the server log once a minute).
     - It only reads public career data: no password, secret or drag token is sent.
     - Not on screen? Your driver_name must match your EVO name exactly.
       Turn it off with "career": false in config.json.
     - Try it without the game: ChilledDVS-Drift.exe --career-demo
