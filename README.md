# ChilledDVS EVO Career

A free online career for **Assetto Corsa EVO** free roam on the Nordschleife (Eifel map).
Drive, earn money and XP, buy or rent cars, take jobs, race challenges, join a crew, and watch out for speed cameras.
Made for the ChilledDVS server, now open for anyone to improve.

- Play: join the ChilledDVS EVO server and get the free app at https://chilleddvs.com/evo/guide
- Your career page: https://chilleddvs.com/evo/me

## Why this is open

Imagine if we all built an EVO career together with the same energy people put into getting GTA 6 on PC. XD

That's the idea. Anyone can pick something from [OPEN_ISSUES.md](OPEN_ISSUES.md), add a feature, or fix a bug.
Open an issue to say what you're working on, then send a pull request. — ChilledDvs

## How it works

| Part | Files | What it does |
|---|---|---|
| Board | `career/freeroam_board.py` | Runs next to the EVO dedicated server. Reads its log (laps, races, joins) and keeps the boards. |
| Career engine | `career/evo_career.py` with `evo_challenges.py`, `evo_crews.py`, `evo_progress.py`, `evo_rp.py`, `evo_police2.py`, `evo_cars.py`, `evo_world.py` | Turns the journal (from the log) + the ledger (what players did) + the config into money, XP, badges, crews and challenges. Same input, same output. Writes `career_board.json` (public) and `evo_private.json` (per player). |
| Rules | `career/career_config.json` | All amounts, prices and rules. The salts are `CHANGE-ME` here: set your own. |
| Relay | `career/evo-relay.py` | Runs every minute: moves player actions from the website queue into the ledger and pushes the exports to the website. |
| App | `career/evo_drift.py`, `evo_menu2.py` (F7 menu), `evo_window.py` (the window), `evo_rp_app.py` (roleplay), `evo_world.py` | Windows overlay players run next to the game: HUD, drift and drag timing, jobs, police, the F7 career menu. Built with PyInstaller (see `app/`). |
| Pages | `career/evo-me.html`, `evo-guide.html`, `evo-crew.html`, `evo-map.html`, ... | The player page, the guide and the other pages. The website server that serves them is not in this repo. |

The paths in `app/build_app74.py` point at the ChilledDVS server PC: change them for your own machine.

## New in 7.3

An Update button: the app gets a new version itself, after a click (`evo_update.py`). It checks the size and SHA-256 and
puts the old files back when something goes wrong.

## New in 7.2.1

Jobs are less strict: passengers (`evo_rp.py`, `jobs.comfort`) and cargo (`evo_passengers.py`, `LOADS`) accept normal quick
driving. The app window has a News tab with the whole changelog (`evo_window.py`, `CHANGES`).

## New in 7.2

App only. The app is now called **ChilledDVS EVO** and has a real window instead of the black one (`evo_window.py`):
green is good, red says what to do, and drag has its own tab. On a server that is not ours it says that jobs do not pay
there (`evo_where.py`). Tested outside the game, not driven yet.

## New in 7.1

App only: a full-screen map with the game's own places, a GPS that takes the fast way, the short way or small roads,
a tip which place to teleport to on the game's map (`evo_nav.py`, `evo_nav_data.py`, `evo_world.py`), and parking help
with a passenger who gets in and out (`evo_passengers.py`). Tested outside the game, not driven yet. The start places
stand at their village: the exact spots are welcome.

## New in 7.0

On for everyone: an in-game phone (`evo_phone.py`), a GPS page with a big map (`evo_nav.py`), passengers who talk
(`evo_passengers.py`), voice and voice control (`evo_voice.py`), a guided first day and a help page (`evo_appstart.py`),
and saved states so the engine does not recount everything on each action (`evo_ckpt.py`, tested with 500 made-up drivers).

In the code but **off** until switched on in `career_config.json` (or on the website): car damage (`evo_condition.py`),
police stops (`evo_stops.py`), paying off stars (`evo_stars.py`), cruise control (`evo_speedrules.py`), new trades
(`evo_newjobs.py`), group jobs (`evo_groups.py`), Ring laps and tickets (`evo_ring.py`), houses and businesses
(`evo_property.py`), a story (`evo_story.py`), missions (`evo_missions.py`), public driver pages (`evo_showcase.py`),
messages and roadside help (`evo_social.py`), a map editor (`evo_mapedit.py`), speed traps (`evo_traps.py`). Most were tested by code only: driving
them in the game and reporting what feels wrong is the best help you can give.

Tests that need the website server are not in this repo, because the server is not either.

## Code signing policy

The app is not signed yet, so Windows can show a warning. The plan: [CODE_SIGNING.md](CODE_SIGNING.md).
What the app reads and sends: [PRIVACY.md](PRIVACY.md).

## Languages

The app speaks English and Español (F7 > Settings > Language; auto follows Windows). How it works and how to
add a language: [career/i18n/README.md](career/i18n/README.md). The Spanish was written by machine: native speakers,
please fix lines and send a pull request.

## Run the tests

```
cd career
python -m unittest test_evo_career -q
```

Run one module at a time. App tests want `EVO_APP_HOME` set to an empty temp folder.

## Not in this repo

- The website server (`server.py`) and the 18 site tests that need it.
- Secrets: the relay secret, salts, keys and passwords (the examples say `CHANGE-ME`).
- Real player data: names and Steam IDs in the tests are made up.

## Help wanted

Start with [OPEN_ISSUES.md](OPEN_ISSUES.md), and read [CONTRIBUTING.md](CONTRIBUTING.md) first. Rule one: nobody reads manuals.

## Licence

GPL-3.0: free to use and change. If you share a changed version, share its source too.
