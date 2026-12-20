# EVO Career crews: data and actions (2026-12-17)

the owner's choices (17/12): crews live in the EVO Career (not SDC); the leader chooses all or any for the test; a time test
compares with the slowest member only; a driver who passes joins by themselves (no approval step).

Backend is done and tested in this folder (`evo_career.py`, `evo_actions.py`, `server.py`, `test_evo_crews.py`, 25 tests).
Real shapes with made-up drivers: `CREWS_SAMPLE.json` (next to this file). Everything is OFF until
`career_config.json` has `"crews": {"enabled": true}`; while off, no crews key exists anywhere and every export is
byte-for-byte the old one.

## Rules (config `crews`, defaults)
max_members 8 · create_fee 0 (free) · max_requirements 3 · apply_days 7 · invite_hours 48.
One crew per driver. One open application per driver (applying elsewhere withdraws the old one).

## Who can join (the leader picks, `mode`)
* `open`: anyone joins at once (if not full).
* `invite`: only drivers the leader invited (an invite lasts invite_hours). Going invite-only closes open applications.
* `test`: drivers who meet the requirements join BY THEMSELVES. `gate` = `all` or `any` (only matters with 2+).
  A driver who does not pass yet "applies": the application waits up to apply_days and the driver joins the moment a
  run (or any other career entry) makes them pass and there is a free place. Oldest application first.
* An invite works in every mode and skips the test. A driver the leader removed can only come back with an invite.

## Requirement codes (max 3)
* `time:<KIND>:<route id>` e.g. `time:TIMEATTACK:8122`: the driver's best on that route must be FASTER than the
  slowest member's best there (members without a time are ignored; no member has a time = any finish passes). The
  benchmark moves: a slow member leaving makes it harder, a slower member joining makes it easier.
  Only routes in `shop.crews.routes` / `career_board.crews.rules.routes` can be picked (somebody has a time there).
* `stat:<total>:<n>` with total one of `routes finishes pbs records race_finishes wins drag_wins contracts days rank`
  (rank = XP; units in `rules.stats`). EVO has no deliveries/taxi jobs: daily contracts are the "jobs".

## Actions (POST /api/evo-action on /evo/me; POST /api/evo-app/action from the app; same names, same params)
| action | params | who | result |
|---|---|---|---|
| crew_create | name (3-24: letters digits space ' & . ! -), tag (0-4 A-Z0-9, optional) | not in a crew | founds it, you lead, mode open |
| crew_rules | mode open/invite/test, gate all/any, reqs [codes] (test needs 1+) | leader | saves rules (reqs are dropped unless test) |
| crew_join | crew (10 hex id) | not in a crew | joins (open / invited / passes) or applies (test, not passing or full) |
| crew_withdraw | crew | has an open application there | withdraws it |
| crew_invite | to (driver name) | leader | invite for invite_hours |
| crew_leave | (none) | member | leaves; a leaving leader hands the lead to the member who joined first; the last one out closes the crew (name free again) |
| crew_kick | to (member name) | leader | removes the member (they need an invite to come back) |

Every action answers a message string (show it as-is). Refusals are plain sentences (ValueError text), e.g.
"you are in the crew Night Owls: leave it first", "Night Owls is full (8 drivers)", "only the crew's leader can invite".
History rows (route "Crew") are written for every step (private, no money).

## Data
* Public `career_board.json` → site `/api/evo-career` (or whatever leaderboards.html already reads for the EVO
  career block) key `crews`: `{rules: {max_members, create_fee, max_requirements, apply_days, invite_hours,
  stats:[{id,unit}], routes:[{key,name,kind}]}, list: [{id,name,tag,leader,founded,mode,gate,members:[names],size,max,
  xp,reqs:[{code,type,text,route?,bench?,bench_ms?}]}]}` sorted by total XP. Driver rows get `crew`, `crew_tag`.
* Own page `/api/evo-me` → `me.crew`: `{mine, application, invites, finder}` (see CREWS_SAMPLE.json) and `shop.crews`
  = the rules block above.
  * `mine`: `{id,name,tag,lead,leader,founded,mode,gate,max,size,reqs,members:[{driver,since,leader,xp}]}`; only the
    leader also gets `invited:[{driver,until}]` and `applying:[{driver,since,until}]`.
  * `application`: `{crew,name,state(pending|joined|withdrawn|expired|closed),since,until,ended,gate,full,
    reqs:[{text,ok,have,need|have_ms,bench...}]}` (shown while pending and for a day after it ended).
  * `invites`: `[{crew,name,tag,from,until}]` (accept = crew_join with that crew id; ignoring it lets it run out).
  * `finder`: up to 40 other crews `{id,name,tag,leader,size,max,mode,gate,invited,can,reqs}`; `can` =
    `join` (click joins at once), `apply` (test not passed yet / full test crew), `invite_only`, `full`.
    `reqs` (test crews only) carry this driver's progress (`ok`, `have`, `need`/bench). A driver who is in a crew sees
    the finder too: joining needs leaving first (the action says so).
* App `/api/evo-app/me` → `private.crew` (same block) and `features.crews` = `{enabled: bool, ...same block}`;
  `private.shop.crews` = rules.

Hidden drivers are filtered by server.py everywhere (members, leader, invites, applicants, finder).
