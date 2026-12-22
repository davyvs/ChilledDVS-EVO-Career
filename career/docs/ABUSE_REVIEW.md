# Cheating and griefing review (21/12/2026)

What can a stranger do to the career, the site, the app and Discord now that 500 can join? This lists what was
checked, what was fixed, and what stays open. Open points are described without steps.
The rules live in `evo_abuse.py`; the hooks are marked `# -- abuse --`. Tests: `test_abuse.py`, `test_abuse_site.py`.

## Fixed

| Problem | Now |
|---|---|
| A driver name could carry another driver's Steam ID or a piece of another log line, so runs could land on somebody else's career. | The ID is the last bracket of the server's own line. A message counts only right after the server's own tags, so a name in any other line is never read as one. Free-roam board, lap board and website. |
| Names were shown raw in Discord: links, formatting, pings. | Names are plain text. No post can ping. |
| Long names or many boards could make a Discord post too big, and then the board stopped updating. | Posts are cut to Discord's limits; the leaders stay. |
| One driver could fill the drift board with spellings of his own name. | One row per driver. |
| The drift and drag addresses had no limit. | Per address: 30 drift runs a minute, 1,500 drag requests a minute, 12 different names a minute. Drivers who arrive through one Cloudflare or proxy address are counted by their own address; if that is unknown, nobody is limited. |
| The drag list was full at 400 apps. | 1,000. |
| Police could not bust or check a driver when another driver used the same name. | The nearest one is taken; for a bust, the nearest wanted one. |
| The app's own text (car name, job kind) went to the public map unchecked. | Links and slurs are left out. |
| Hate names were shown on public pages. | They are in no public list and read "(name hidden)" in Discord. The list is short on purpose: real names pass. |

## Fixed, but OFF until you set a date

`career_config.json`: `"abuse": {"from": "YYYY-MM-DD HH:MM:SS"}`. Empty means off. The rules are looked at only when a
new bet, back, club entry or job comes in. Nothing already in the ledger changes, on or off.

| Key | Default | What it does |
|---|---|---|
| `pair_net_7d` | 30000 | Most one driver can win from another in 7 days with bets. |
| `recv_net_7d` | 100000 | Most one driver can win from all others in 7 days: bets, backs, club races and challenges together. A driver at the cap cannot start a new one; a race that is already entered still pays. |
| `end_m` | 600 | A job's drive must end this close (metres) to its last stop, on the website's own position feed. |
| `start_m` | 1500 | And start this close to its pickup. |

A dropped connection adds the missing km to the distance allowed. A stamp without points is not judged.

Other switch: the environment variable `EVO_NAME_FILTER=0` on the website turns the public name filter off.

## Checked by reading, no change needed

- Selling, vouchers and day passes: no way found to get back more than was paid.
- Bets, backs and club races when nobody finishes: stakes go back once.
- Challenge prizes, duels, crew versus stakes and bounty pots: held money, weekly caps per pair and per receiver,
  refund when a cap is hit. There is no direct gift of money between drivers.
- Police pay: limited to what the other driver can really pay, with day and pair caps.
- Fines and fuel can only cost money, never bring it.
- Drag money: only duels signed by both drivers' own keys, 5 paid a day.
- The app cannot send the website's own actions (map cells, teleports, busts, the job stamp).
- The same action sent twice is answered from the ledger, not paid twice.
- Career pages: the places that build HTML from names escape them; the live map uses text only.
- Crew names, tags and texts already have a word and link filter.

## Still open

1. **A changed app can lie about where a car is.** The game server's log has no positions, so the site can only check
   that a drive is plausible and that the driver is on the server. The daily job cap and pay limits bound it.
2. **A changed app can leave out its own fines and fuel.** Same reason.
3. **Second accounts.** Each needs its own copy of the game. The weekly caps make them slow, not impossible.
   Club races and backs have the cap per receiver only, not per pair.
4. **Exact copies of a name.** Bets, backs and invites refuse a name two drivers use, so a copy can block them.
   Police are fixed. A real fix lets players pick a driver from a list by a hidden id.
5. **Drift scores** are reported by the app. Turning on "signed runs only" stops scores under another name, not
   invented ones.
6. **`evo_presence.py`** is only in the live website folder, not in this branch. It reads driver lines the old way and
   needs the same change as `_EVO_CAR_RE`, `_EVO_CONN_RE` and `_EVO_DISC_RE` in `server.py`.
7. **The per-server copies of `evo_leaderboard.py`** each need the new file.
8. **The name filter is a word list.** It misses new spellings and other languages. The owner can still hide a driver.
